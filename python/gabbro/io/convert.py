# the converter: one tool, the format pair named explicitly.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md; miniSEED, see docs/specs/mseed-v1.md; SEG-D rev 1 to rev 3.1, see docs/specs/segd-v1.md; HDF5, the first file layout, see docs/specs/hdf5-v1.md
'''
the converter: one tool, the format pair named explicitly.

This is the python behind the convert tool: the C shim in
tools/convert/main.c validates the arguments against the registry,
then hands the call here, where the storage modules live. Each
direction is one function; the pair grammar refuses anything the
table below does not name, so a format nobody wrote is an error,
never a guess from a file extension.

The conversion decisions themselves live in docs/specs/segy-v1.md
and, for miniSEED, SEG-D and HDF5, docs/specs/mseed-v1.md,
docs/specs/segd-v1.md and docs/specs/hdf5-v1.md; this module only routes
bytes between the format modules and gabbro.io.rsf and derives the
axes the specs state.
'''
import re
import sys
from pathlib import Path

import numpy as np

from .. import cliargs
from . import hdf5, mseed, rsf, segd, segy, su, zarr_store

PROG = 'convert'

## the rsf data_format each segy format code converts to, and the
## refusals, per the spec's sample-formats table.
FORMAT_TO_RSF = {
    1:  'native_float', 2: 'native_int', 3: 'native_int',
    5:  'native_float', 6: 'native_double', 7: 'native_int',
    8:  'native_int', 11: 'native_int', 15: 'native_int',
    16: 'native_uchar',
}
FORMAT_REFUSED = {
    4:  'obsolete since rev 1, no lossless meaning',
    9:  'an 8-byte integer does not fit int32; convert to zarr instead',
    10: 'a 4-byte unsigned does not fit int32; convert to zarr instead',
    12: 'an 8-byte unsigned does not fit int32; convert to zarr instead',
}


class ConvertError(Exception):
    pass


def fail(msg):
    raise ConvertError(msg)


## ---- the little argument grammar ------------------------------------

BOOL_PARAMS  = set()
VALUE_PARAMS = {'from', 'to', 'hdr', 'text', 'xtext', 'bin', 'format',
                'endian', 'd1', 'ns', 'chunk', 'channel', 'fill',
                'chanset', 'dataset', 'f2', 'n2', 'start', 'end'}
## the parameters that read part of a SEG-Y file (spec, reading part
## of a file): traces by number as gbwindow names them, or by time
PART_PARAMS = ('f2', 'n2', 'start', 'end')


def parse_args(argv):
    '''the C front end's grammar, bound once for every python tool
    (gabbro.cliargs); an unknown option is refused here too, since
    this module also runs on its own.'''
    return cliargs.parse_args(argv, bools=BOOL_PARAMS, known=VALUE_PARAMS,
                              fail=fail, doc=__doc__, tool=PROG)


def truthy(val, name):
    if val in ('y', '1', 'true', 'yes'):
        return True
    if val in ('n', '0', 'false', 'no'):
        return False
    fail(f'{name}= takes y or n, not {val!r}')


def stamp(opt, inputs):
    '''the history line the C tools write, with their skip list.'''
    return cliargs.stamp(PROG, opt, inputs)


## ---- the backend-neutral sinks and sources --------------------------

def _chunks(opt):
    raw = opt.get('chunk')
    if raw is None:
        return None
    try:
        return [int(x) for x in raw.split(',')]
    except ValueError:
        fail(f'chunk= takes a comma list of samples per axis, in RSF '
             f'axis order, not {raw!r}')


def _cube_sink(kind, dst, axes, dtype, keys, history, opt):
    '''a writer whose .array the caller fills: rsf or zarr, the
    datapath rules or the chunking rules per the destination.'''
    if kind == 'zarr':
        return zarr_store.create(dst, axes, dtype=dtype, keys=keys,
                                 history=history, chunks=_chunks(opt))
    pack = truthy(opt.get('pack', 'n'), 'pack') or None
    return rsf.create(dst, axes, dtype=dtype, keys=keys, pack=pack,
                      binary=opt.get('binary'), history=history)


def _cube_source(kind, src):
    return zarr_store.open(src) if kind == 'zarr' else rsf.open(src)


## ---- segy to a store -------------------------------------------------

def uniform(col):
    '''the single value of a column, or None when it varies.'''
    return int(col[0]) if (col == col[0]).all() else None


def _whole(opt, name):
    '''a whole-number parameter, or None when unset.'''
    raw = opt.get(name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        fail(f'{name}= takes a whole number, not {raw!r}')


def _instant(opt, name):
    '''an instant of UTC as nanoseconds since 1970, from the epoch<i>
    form (rsf-v1.md, absolute time).'''
    raw = opt[name]
    m = rsf._EPOCH.fullmatch(raw)
    try:
        if m is None:
            raise ValueError
        sec = np.datetime64(m.group(1), 's')
    except ValueError:
        fail(f'{name}={raw} is not an instant of UTC written as epoch1 is, '
             f'YYYY-MM-DDTHH:MM:SS with up to nine digits of fraction '
             f'and a Z, as {name}=2025-08-15T16:57:42.5Z')
    frac = int((m.group(2) or '').ljust(9, '0'))
    return int(sec.astype(np.int64)) * 1000000000 + frac


def _part(opt):
    '''the part of a SEG-Y file asked for (spec, reading part of a
    file): None, ('traces', f2, n2) or ('time', t0, t1).'''
    given = [p for p in PART_PARAMS if opt.get(p) is not None]
    if not given:
        return None
    if {'f2', 'n2'} & set(given) and {'start', 'end'} & set(given):
        fail('f2= and n2= pick traces by number, start= and end= by time; '
             'give the one pair or the other')
    if 'start' in given or 'end' in given:
        if len(given) != 2:
            fail('start= and end= are given together: the window is the '
                 'samples at or after start= and before end=')
        t0, t1 = _instant(opt, 'start'), _instant(opt, 'end')
        if t1 <= t0:
            fail(f'end={opt["end"]} is not after start={opt["start"]}; the '
                 f'window is the samples at or after start= and before end=')
        return ('time', t0, t1)
    return ('traces', _whole(opt, 'f2'), _whole(opt, 'n2'))


def _trace_range(f2, n2, ntraces, src):
    '''the first trace and the count f2= and n2= keep, as gbwindow
    reads them: f2 from 0 and from the end when negative, n2 to the
    last trace when unset.'''
    first = 0 if f2 is None else (f2 + ntraces if f2 < 0 else f2)
    if not 0 <= first < ntraces:
        fail(f'f2={f2} names no trace of {src}, which holds {ntraces}: '
             f'f2= counts them from 0, so 0 to {ntraces - 1}, and from the '
             f'end when negative')
    count = ntraces - first if n2 is None else n2
    if count < 1:
        fail(f'n2={n2} keeps no trace; n2= is the count of traces kept, 1 '
             f'or more')
    if first + count > ntraces:
        fail(f'f2={first} n2={count} runs past the {ntraces} traces {src} '
             f'holds; from f2={first} n2= is at most {ntraces - first}')
    return first, count


def _interval(f, opt, src, dt_col):
    '''the sample interval in seconds: d1=, else the reel's, else the
    dt rows of the traces read, when they agree.'''
    if opt.get('d1') is not None:
        return float(opt['d1'])
    usec = (f.reel['xhdt'] if f.rev2 else 0) or f.reel['hdt'] \
        or uniform(dt_col) or 0
    if usec <= 0:
        fail(f'{src} states no sample interval anywhere; give '
             f'one with d1= (seconds)')
    return usec * 1e-6


def _segy_to_store(src, dst, opt, kind):
    hdr_dst = opt.get('hdr')
    if hdr_dst is None:
        fail(f'reading SEG-Y drops nothing quietly: name a header '
             f'table destination with hdr=table.{kind}, or hdr=none '
             f'to state that the trace headers are dropped')
    ns = opt.get('ns')
    if ns is not None:
        try:
            ns = int(ns)
        except ValueError:
            fail(f'ns= takes a whole number of samples a trace, not '
                 f'{ns!r}')
    part = _part(opt)
    f = segy.open(src, endian=opt.get('endian'), ns=ns)
    if f.endian_from == 'format':
        print(f'{PROG}: {src}: no byte-order constant in the reel '
              f'header; read as {"little" if f.little else "big"}-endian, '
              f'settled by the format code (endian= overrides)',
              file=sys.stderr)
    if kind == 'rsf' and f.format in FORMAT_REFUSED:
        fail(f'format code {f.format}: {FORMAT_REFUSED[f.format]}')

    ## the whole file, or only the traces a part asks for: a time
    ## window's traces are joined into one, its first sample's UTC
    ## time bound as epoch1 (spec, reading part of a file)
    first, epoch = 0, None
    if part is None:
        table = f.headers
        data = f.data
    elif part[0] == 'traces':
        first, count = _trace_range(part[1], part[2], f.ntraces, src)
        table, data = f.read(first, count)
    else:
        ## the interval joins the traces, so it is settled before any
        ## is read: d1=, the reel's, or the first trace's dt row
        d1 = _interval(f, opt, src, np.array([f.row(0, 'dt')]))
        first, table, flat, epoch = f.time_window(part[1], part[2], d1)
        col = table[:, segy.TRACE_NAMES['dt'] - 1]
        usec = int(round(d1 * 1e6))
        bad = (col != 0) & (col != usec)
        if bad.any():
            k = int(np.flatnonzero(bad)[0])
            fail(f'{src}: trace {first + k + 1} (f2={first + k}) states a '
                 f'sample interval of {int(col[k])} microseconds where '
                 f'the window is read at {rsf._fmt(d1)} s; traces of two '
                 f'intervals cannot be joined into one')
        ## one channel: the start times already refuse traces of
        ## several channels interleaved (they overlap); a component
        ## code that differs refuses too, and positions that differ
        ## are said, since a node's may be its GPS fix of each trace
        col = table[:, segy.TRACE_NAMES['trid'] - 1]
        if (col != col[0]).any():
            k = int(np.flatnonzero(col != col[0])[0])
            fail(f'{src}: trace {first + k + 1} (f2={first + k}) states '
                 f'trace identification code {int(col[k])} and trace '
                 f'{first + 1} (f2={first}) {int(col[0])}; a time window '
                 f'joins the traces of one channel, and these are two')
        moved = [name for name in ('gx', 'gy', 'gelev') if uniform(
            table[:, segy.TRACE_NAMES[name] - 1]) is None]
        if moved:
            print(f'{PROG}: {src}: the traces joined state different '
                  f'receiver positions ({", ".join(moved)}); they are '
                  f'joined as one channel by their start times, and hdr= '
                  f'keeps each trace\'s', file=sys.stderr)
        data = flat.reshape(1, -1)
    if f.wrapped:
        print(f'{PROG}: {src}: {f.wrapped[0]} {f.wrapped[1]} '
              f'samples a trace, the low 16 bits of the {f.ns} it '
              f'holds: its writer wrapped the longer count where one '
              f'of rev 0 or rev 1 clips it at 65535; read as {f.ns} '
              f'samples ("Sample counts above 65535" in the SEG-Y '
              f'header convention)', file=sys.stderr)
    if f.ibm_irregular:
        print(f'{PROG}: {src}: {f.ibm_irregular} IBM words the '
              f'standard forbids (dirty zeros or unnormalized '
              f'fractions); they read at face value and will be '
              f'written back corrected, not preserved',
              file=sys.stderr)

    ## the time axis, per the spec: hdt in microseconds, delrt in
    ## milliseconds scaled by a uniform tscal, else o1 = 0 and the
    ## delays stay in the table. a time window has no delay (it is
    ## refused) and its time is epoch1.
    d1 = _interval(f, opt, src, table[:, segy.TRACE_NAMES['dt'] - 1])
    o1 = 0.0
    delrt = uniform(table[:, segy.TRACE_NAMES['delrt'] - 1])
    tscal = uniform(table[:, segy.TRACE_NAMES['tscal'] - 1])
    if delrt is not None and tscal is not None:
        scale = 1.0 if tscal == 0 else \
            (tscal if tscal > 0 else -1.0 / tscal)
        o1 = delrt * scale * 1e-3

    keys = {}
    for name, _, _, _ in segy.REEL_ROWS:
        if f.reel[name]:
            keys[f'segy_{name}'] = f.reel[name]
    ## the revision rides always, zero or not, so a rev 0 file comes
    ## back rev 0; and vendor content in the rowless reel ranges
    ## rides as the raw block, so nothing can be dropped (spec).
    keys['segy_rmajor'] = f.reel['rmajor']
    keys['segy_rminor'] = f.reel['rminor']
    if f.binhdr_needed:
        keys['segy_binhdr'] = f.binhdr.hex()
    keys['segy_format'] = f.format
    keys['segy_text'] = 'ebcdic' if f.ebcdic else 'ascii'
    if epoch is not None:
        keys['epoch1'] = mseed.iso(epoch)

    ## axis 2 counts the traces of the file, so a range starts at its
    ## f2; the table's axis 2 does too, a time window's included
    line = stamp(opt, [src])
    axes = (rsf.Axis(data.shape[1], d1, o1, 'Time', 's'),
            rsf.Axis(data.shape[0], 1.0, 0.0 if epoch is not None
                     else float(first), 'Trace', None))
    with _cube_sink(kind, dst, axes, data.dtype, keys, line, opt) as g:
        g.array[:] = data

    if hdr_dst != 'none':
        _write_table(kind, hdr_dst, table, line, opt, first)

    ## the prose, dumped only when the user asks (spec).
    if opt.get('text') is not None:
        Path(opt['text']).write_text(f.text() + '\n')
    if opt.get('xtext') is not None:
        if not f.xtext_bytes:
            fail(f'xtext= asked for the extended textual records, '
                 f'but {src} has none')
        Path(opt['xtext']).write_text('\n'.join(f.xtext()) + '\n')
    if opt.get('bin') is not None:
        lines = [f'{name}={rsf._fmt(f.reel[name])}'
                 for name, _, _, _ in segy.REEL_ROWS]
        Path(opt['bin']).write_text('\n'.join(lines) + '\n')

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        what = '' if part is None else \
            f'traces {first} to {first + table.shape[0] - 1} (from 0) ' + \
            ('read, ' if epoch is None else
             f'joined, {data.shape[1]} samples from {keys["epoch1"]}, ')
        print(f'{PROG}: {src}: {what}{f.ntraces} traces of {f.ns} samples, '
              f'format {f.format}, rev '
              f'{f.revision[0]}.{f.revision[1]}, '
              f'{"little" if f.little else "big"}-endian '
              f'-> {dst} ({data.dtype})', file=sys.stderr)


def segy_to_rsf(src, dst, opt):
    _segy_to_store(src, dst, opt, 'rsf')


def segy_to_zarr(src, dst, opt):
    _segy_to_store(src, dst, opt, 'zarr')


def _write_table(kind, dst, table, line, opt, first=0):
    '''the header table, one row per byte-assigned field, named by
    key1..key92, to either backend; axis 2 starts at the first trace
    read.'''
    haxes = (rsf.Axis(len(segy.TRACE_ROWS), 1.0, 0.0, 'Header', None),
             rsf.Axis(table.shape[0], 1.0, float(first), 'Trace', None))
    hkeys = {f'key{k}': name
             for k, (name, _, _) in enumerate(segy.TRACE_ROWS,
                                              start=1)}
    hopt = dict(opt)
    hopt.pop('chunk', None)         # chunking is the cube's business
    with _cube_sink(kind, dst, haxes, 'int32', hkeys, line, hopt) as g:
        g.array[:] = table


## ---- a store to segy -------------------------------------------------

def _reel_from_keys(header):
    '''(reel field dict, carried raw block or None) from segy_ keys.'''
    reel, binhdr = {}, None
    for key, raw in header.items():
        if not key.startswith('segy_'):
            continue
        name = key[5:]
        if name in ('format', 'text'):
            continue
        if name == 'binhdr':
            try:
                binhdr = bytes.fromhex(raw)
            except ValueError:
                fail('segy_binhdr= is the raw reel block in hex and '
                     'this one does not parse')
            continue
        if name not in segy.REEL_NAMES:
            fail(f'{key}= names no binary reel header field the '
                 f'spec knows')
        reel[name] = float(raw) if name in ('xhdt', 'xdto') \
            else int(raw)
    return reel, binhdr


## the delrt scalars a trace header can carry (rev 1, bytes 215-216):
## 0 means whole milliseconds; a negative tscal divides. the coarsest
## scalar that carries the origin exactly is the one written, so the
## common case keeps its bytes.
TSCALS = (0, -10, -100, -1000, -10000)


def _delrt_tscal(o1, src):
    '''delrt and tscal carrying the time origin o1 (seconds) exactly,
    or a refusal by name: the phase 6 rule is carried or refused,
    never rounded to whole milliseconds.'''
    ms = o1 * 1e3
    for tscal in TSCALS:
        scaled = ms * (1 if tscal == 0 else -tscal)
        whole  = round(scaled)
        if (abs(scaled - whole) <= 1e-6 * max(1.0, abs(scaled))
                and -0x8000 <= whole <= 0x7fff):
            return int(whole), tscal
    fail(f'{src}: o1={rsf._fmt(o1)} s cannot be carried by delrt and '
         f'tscal (whole milliseconds down to 0.0001 ms, within two '
         f'bytes); give a header table with hdr= or shift the origin')


def _row_list(rows):
    '''row numbers in prose: "row 92", "rows 1 and 12 to 14".'''
    runs, k = [], 0
    while k < len(rows):
        j = k
        while j + 1 < len(rows) and rows[j + 1] == rows[j] + 1:
            j += 1
        runs.append(str(rows[k]) if j == k else f'{rows[k]} to {rows[j]}')
        k = j + 1
    head = ', '.join(runs[:-1])
    return ('row ' if len(rows) == 1 else 'rows ') \
        + (f'{head} and {runs[-1]}' if head else runs[-1])


def _table_from_file(path, kind='rsf'):
    '''the header table a write is given, [trace, row] in the fixed
    order of segy.TRACE_ROWS. each row is placed by its key<k> name
    (spec, the three header kinds), so named rows may come in any
    order; a table with no names at all is taken in the fixed order,
    and says so; one with some names missing is refused.'''
    h    = _cube_source(kind, path)
    nrow = len(segy.TRACE_ROWS)
    if h.rsf_shape[0] != nrow:
        fail(f'{path}: a full header table has '
             f'{nrow} rows on axis 1, not '
             f'{h.rsf_shape[0]}; windowed tables cannot rebuild a '
             f'trace header')
    table = np.asarray(h.array[:])
    if table.ndim == 1:
        table = table.reshape(1, -1)
    table = table.reshape(-1, nrow)

    names = [h.header.get(f'key{k}') for k in range(1, nrow + 1)]
    bare  = [k for k, name in enumerate(names, start=1) if name is None]
    if len(bare) == nrow:
        print(f'{PROG}: {path}: no row of the header table is named '
              f'(key1= to key{nrow}=); the rows are taken in the fixed '
              f'order of the trace header table, {segy.TRACE_ROWS[0][0]} '
              f'first', file=sys.stderr)
        return table
    if bare:
        fail(f'{path}: {_row_list(bare)} of the header table '
             f'{"has" if len(bare) == 1 else "have"} no name; name every '
             f'row (key<k>=, through keys= of rsf.create or with put) so '
             f'that each is placed by its name, or none to have the rows '
             f'taken in the fixed order')
    at = {}
    for k, name in enumerate(names, start=1):
        if name not in segy.TRACE_NAMES:
            fail(f'{path}: row {k} is named {name}, a name the trace '
                 f'header table does not hold; a table written back '
                 f'carries the {nrow} names of the SEG-Y specification, '
                 f'each once')
        if name in at:
            fail(f'{path}: rows {at[name]} and {k} are both named '
                 f'{name}; a table written back carries the {nrow} names '
                 f'of the SEG-Y specification, each once')
        at[name] = k
    order = [at[name] - 1 for name, _, _ in segy.TRACE_ROWS]
    if order == list(range(nrow)):
        return table
    return table[:, order]


def _store_to_segy(src, dst, opt, kind):
    f = _cube_source(kind, src)
    arr = np.asarray(f.array[:])
    ns = f.rsf_shape[0]
    data = arr.reshape(-1, ns)
    ntraces = data.shape[0]

    ## the format: format= when asked, else the segy_format= a SEG-Y
    ## read left on the cube, else the writer's default, code 5 (IEEE,
    ## exact) for float data (spec, sample formats; the ruling of
    ## 2026-09-26 on F1): code 1 rounds a float32 no IBM word holds.
    reel, binhdr = _reel_from_keys(f.header)
    fmt = opt.get('format')
    if fmt is not None:
        fmt = int(fmt)
    else:
        stated = f.header.get('segy_format')
        fmt = int(stated) if stated is not None else None

    ## the sample interval moves to hdt, or to the rev 2 field when
    ## its microsecond count does not fit two bytes (spec, axes). a
    ## stale extended interval is cleared only under rev 2; below
    ## that, xhdt is vendor content and rides untouched. zero or a
    ## negative interval is refused first: the file it would make
    ## reads back as "no sample interval".
    d1 = f.axes[0].d
    if not d1 > 0:
        fail(f'{src}: d1={rsf._fmt(d1)} s is not a positive sample '
             f'interval; refusing to write a file nothing can read')
    usec = d1 * 1e6
    h = int(round(usec))
    if 0 < h <= 0xffff and abs(usec - h) < 1e-6 * max(1.0, usec):
        reel['hdt'] = h
        if reel.get('rmajor', 1) >= 2:
            reel.pop('xhdt', None)
    else:
        reel['hdt'] = 0
        reel['xhdt'] = usec
        reel.setdefault('rmajor', 2)
        print(f'{PROG}: d1={rsf._fmt(d1)} s does not fit the two-byte '
              f'microsecond field; written to the rev 2 extended '
              f'interval, which promotes the file to rev 2',
              file=sys.stderr)

    hdr_src = opt.get('hdr')
    if hdr_src in (None, 'none'):
        delrt, tscal = _delrt_tscal(f.axes[0].o, src)
        headers = segy._minimal_headers(ntraces, ns, reel.get('hdt', 0),
                                        delrt=delrt, tscal=tscal)
    else:
        headers = _table_from_file(hdr_src, kind)

    text = None
    if opt.get('text') is not None:
        text = Path(opt['text']).read_text().rstrip('\n')
    xtext = None
    if opt.get('xtext') is not None:
        lines = Path(opt['xtext']).read_text().rstrip('\n').split('\n')
        xtext = ['\n'.join(lines[k:k + 40])
                 for k in range(0, len(lines), 40)]
    ebcdic = f.header.get('segy_text', 'ebcdic') == 'ebcdic'

    segy.write(dst, data, headers=headers, reel=reel, text=text,
               xtext=xtext, fmt=fmt, ebcdic=ebcdic, binhdr=binhdr)

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        g = segy.open(dst)
        print(f'{PROG}: {src}: {ntraces} traces of {ns} samples '
              f'-> {dst} (format {g.format}, rev '
              f'{g.revision[0]}.{g.revision[1]})', file=sys.stderr)


def rsf_to_segy(src, dst, opt):
    _store_to_segy(src, dst, opt, 'rsf')


def zarr_to_segy(src, dst, opt):
    _store_to_segy(src, dst, opt, 'zarr')


## ---- rsf and zarr, store to store -----------------------------------

## what a zarr element type becomes in an rsf file; anything absent
## is a refusal naming the type (chunkstore spec, refusals).
DTYPE_TO_RSF = {'float32', 'int32', 'uint8', 'complex64', 'float64',
                'int16'}

## keys the destination derives for itself; carrying them across
## would point a header at the wrong shape or the wrong binary.
_OWN_KEY = re.compile(r'^(in|esize|data_format|(n|d|o|label|unit)[1-9])$')


def _free_keys(header):
    return {k: v for k, v in header.items() if not _OWN_KEY.match(k)}


def _store_to_store(src, dst, opt, skind, dkind):
    f = _cube_source(skind, src)
    arr = f.array
    dtype = np.dtype(f.dtype).newbyteorder('=')
    if dkind == 'rsf' and dtype.name not in DTYPE_TO_RSF:
        fail(f'{src} holds {dtype.name}, which RSF has no format for; '
             f'it converts to SEG-Y where a format code exists')
    line = stamp(opt, [src])
    history = list(f.history) + [line]
    keys = _free_keys(f.header)
    with _cube_sink(dkind, dst, f.axes, dtype, keys, history, opt) as g:
        g.array[:] = arr[:]
    if truthy(opt.get('verbose', 'n'), 'verbose'):
        print(f'{PROG}: {src}: shape {f.rsf_shape} {dtype.name} '
              f'-> {dst}', file=sys.stderr)


def rsf_to_zarr(src, dst, opt):
    _store_to_store(src, dst, opt, 'rsf', 'zarr')


def zarr_to_rsf(src, dst, opt):
    _store_to_store(src, dst, opt, 'zarr', 'rsf')


## ---- su, the reel-less trace format ---------------------------------

def _time_axis_from_table(table, opt, src):
    '''d1 and o1 from the table's dt, delrt, and tscal rows, or the
    d1= escape (spec, SU files).'''
    if opt.get('d1') is not None:
        d1 = float(opt['d1'])
    else:
        usec = uniform(table[:, segy.TRACE_NAMES['dt'] - 1]) or 0
        if usec <= 0:
            fail(f'{src} states no sample interval anywhere; give '
                 f'one with d1= (seconds)')
        d1 = usec * 1e-6
    o1 = 0.0
    delrt = uniform(table[:, segy.TRACE_NAMES['delrt'] - 1])
    tscal = uniform(table[:, segy.TRACE_NAMES['tscal'] - 1])
    if delrt is not None and tscal is not None:
        scale = 1.0 if tscal == 0 else \
            (tscal if tscal > 0 else -1.0 / tscal)
        o1 = delrt * scale * 1e-3
    return d1, o1


def su_to_rsf(src, dst, opt):
    hdr_dst = opt.get('hdr')
    if hdr_dst is None:
        fail('reading SU drops nothing quietly: name a header table '
             'destination with hdr=table.rsf, or hdr=none to state '
             'that the trace headers are dropped')
    pack   = truthy(opt.get('pack', 'n'), 'pack') or None
    beside = opt.get('binary')

    f = su.open(src, endian=opt.get('endian'))
    table = f.headers
    d1, o1 = _time_axis_from_table(table, opt, src)

    keys = {'su_endian': 'little' if f.little else 'big'}
    line = stamp(opt, [src])
    axes = (rsf.Axis(f.ns, d1, o1, 'Time', 's'),
            rsf.Axis(f.ntraces, 1.0, 0.0, 'Trace', None))
    with rsf.create(dst, axes, dtype='float32', keys=keys, pack=pack,
                    binary=beside, history=line) as g:
        g.array[:] = f.data

    if hdr_dst != 'none':
        haxes = (rsf.Axis(len(segy.TRACE_ROWS), 1.0, 0.0,
                          'Header', None),
                 rsf.Axis(f.ntraces, 1.0, 0.0, 'Trace', None))
        hkeys = {f'key{k}': name
                 for k, (name, _, _) in enumerate(segy.TRACE_ROWS,
                                                  start=1)}
        with rsf.create(hdr_dst, haxes, dtype='int32', keys=hkeys,
                        pack=pack, binary=beside, history=line) as g:
            g.array[:] = table

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        print(f'{PROG}: {src}: {f.ntraces} traces of {f.ns} samples, '
              f'{"little" if f.little else "big"}-endian su '
              f'-> {dst}', file=sys.stderr)


def _dd_advice(fmt):
    '''what a file of an element type that is not taken is told, as
    the C tools say it (gb_dd_advice in src/cli/gbutil.c, issue #260):
    for complex data no dd call keeps the data.'''
    if fmt != 'native_complex':
        return 'run dd first'
    from ..tools import CLI_PREFIX
    return (f'complex data is not taken, and {CLI_PREFIX}dd type=float '
            f'would keep only the real part')


def rsf_to_su(src, dst, opt):
    f = rsf.open(src)
    if f.data_format not in ('native_float', 'xdr_float',
                             'ascii_float'):
        fail(f'{src} is {f.data_format}; SU holds 4-byte floats only. '
             f'{_dd_advice(f.data_format)}')
    arr = np.asarray(f).astype(np.float32)
    ns = f.rsf_shape[0]
    data = arr.reshape(-1, ns)
    ntraces = data.shape[0]

    hdr_src = opt.get('hdr')
    if hdr_src in (None, 'none'):
        ## dt is an unsigned two-byte row and SU has no wider field:
        ## an interval it cannot hold is refused, never written as 0.
        d1   = f.axes[0].d
        usec = d1 * 1e6
        dt   = int(round(usec))
        if not (0 < dt <= 0xffff and abs(usec - dt) < 1e-6 * max(1.0, usec)):
            fail(f'{src}: d1={rsf._fmt(d1)} s does not fit the two-byte '
                 f'unsigned dt row of an SU trace header (1 to 65535 '
                 f'microseconds, whole); SU has no wider field')
        delrt, tscal = _delrt_tscal(f.axes[0].o, src)
        headers = segy._minimal_headers(ntraces, ns, dt, delrt=delrt,
                                        tscal=tscal)
    else:
        headers = _table_from_file(hdr_src)

    stated = f.header.get('su_endian')
    if stated not in (None, 'big', 'little'):
        fail(f'{src}: su_endian={stated}; the key takes big or little')
    little = {None: None, 'big': False, 'little': True}[stated]
    su.write(dst, data, headers=headers, little=little)

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        print(f'{PROG}: {src}: {ntraces} traces of {ns} samples '
              f'-> {dst} (su)', file=sys.stderr)


## ---- miniseed to rsf -------------------------------------------------

def _break_line(src, sid, pieces, fill):
    '''the sentence that refuses a channel read as more than one
    series: the first gap or overlap, and how many more there are.
    with fill= set only an overlap breaks a series.'''
    a, b  = pieces[0], pieces[1]
    jump  = int((b.start - a.after) / np.timedelta64(1, 'ns')) * 1e-9  # [s]
    what  = 'a gap' if jump > 0 else 'an overlap'
    hint  = ' or, with fill=, across a gap, never an overlap' \
        if fill is not None else \
        ' (fill= writes a value into the samples of a gap)'
    more  = len(pieces) - 2
    tail  = '' if more == 0 else \
        f', and {more} more gap{"s" if more > 1 else ""} or overlap' \
        f'{"s" if more > 1 else ""} after it'
    fail(f'{src}: {sid} is not one continuous series: {what} of '
         f'{rsf._fmt(round(abs(jump), 9))} s '
         f'({rsf._fmt(round(abs(jump) / a.d, 1))} samples) before the '
         f'record that starts at {mseed.iso(b.start)}'
         f'{tail}; records are joined only where each starts within half '
         f'a sample of the end of the one before{hint}, and '
         f'gabbro.io.mseed.read returns the pieces')


def _stray_line(src, tr):
    '''the sentence that refuses a channel whose record times stray
    more than one sample from the grid of its first sample: the first
    record that far off, and how far, with the digits that show it is
    past one sample.'''
    pos, t0, off = tr.stray
    smp = abs(off) / tr.d
    nd  = next((k for k in range(1, 10) if round(smp, k) > 1), 9)
    fail(f'{src}: the record times of {tr.id} stray from the grid of its '
         f'first sample by more than one sample, first by '
         f'{rsf._fmt(round(abs(off), 9))} s ({rsf._fmt(round(smp, nd))} '
         f'samples) at the record at byte {pos} that starts at '
         f'{mseed.iso(t0)}; written on that grid, which epoch1 and d1 '
         f'state, its samples would be off their times by more than a '
         f'sample, so the conversion is refused: cut the file at that '
         f'record and convert the parts apart (channel= converts this '
         f'channel apart from the others), or read the series from '
         f'python with gabbro.io.mseed.read')


def _fill(opt):
    '''the value fill= writes into the samples of a gap, or None.'''
    raw = opt.get('fill')
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        fail(f'fill= takes a number (nan too), the value written into '
             f'the samples of a gap, not {raw!r}')


def mseed_to_rsf(src, dst, opt):
    fill   = _fill(opt)
    traces = mseed.read(src, select=opt.get('channel'), fill=fill)
    if not traces:
        fail(f'{src}: no record holds a sample')
    byid = {}
    for tr in traces:
        byid.setdefault(tr.id, []).append(tr)
    for sid, pieces in byid.items():
        if len(pieces) > 1:
            _break_line(src, sid, pieces, fill)
    for tr in traces:
        if tr.stray is not None:
            _stray_line(src, tr)

    ## one axis 2 of channels, in id order, when they share the time
    ## axis; anything else is refused by name (spec, channels)
    ref = traces[0]
    for tr in traces[1:]:
        if not mseed.same_rate(tr.d, ref.d):
            what = f'a sample interval of {rsf._fmt(tr.d)} s, not ' \
                   f'{rsf._fmt(ref.d)} s'
        elif tr.start != ref.start:
            what = f'a first sample at {mseed.iso(tr.start)}, ' \
                   f'not {mseed.iso(ref.start)}'
        elif tr.data.size != ref.data.size:
            what = f'{tr.data.size} samples, not {ref.data.size}'
        else:
            continue
        fail(f'{src}: {tr.id} has {what} as {ref.id} has; channels share '
             f'axis 2 only with one interval, one first sample and one '
             f'length, so name the ones to convert with channel=')

    for tr in traces:
        for note in tr.notes:
            print(f'{PROG}: {src}: {note}', file=sys.stderr)
        if tr.gaps:
            ngap = len(tr.gaps)
            nsmp = sum(c for _, c in tr.gaps)
            print(f'{PROG}: {src}: {ngap} gap{"s" if ngap > 1 else ""} of '
                  f'{tr.id}, {nsmp} sample{"s" if nsmp > 1 else ""}'
                  f'{" in all" if ngap > 1 else ""}, filled with '
                  f'{rsf._fmt(fill)} as fill= asks; '
                  f'mseed_gaps lists them', file=sys.stderr)
        if tr.drift > 0.5 * tr.d:
            print(f'{PROG}: {src}: the record times of {tr.id} stray from '
                  f'the grid of its first sample by up to '
                  f'{rsf._fmt(round(tr.drift, 9))} s '
                  f'({rsf._fmt(round(tr.drift / tr.d, 1))} sample'
                  f'{"" if round(tr.drift / tr.d, 1) == 1 else "s"}), each '
                  f'record within half a sample of the one before; the '
                  f'samples are written on the grid', file=sys.stderr)

    dtype = np.result_type(*[tr.data.dtype for tr in traces])
    axes  = (rsf.Axis(ref.data.size, ref.d, 0.0, 'Time', 's'),
             rsf.Axis(len(traces), 1.0, 0.0, 'Channel', None))
    keys  = {'epoch1': mseed.iso(ref.start),
             'mseed_ids': ','.join(tr.id for tr in traces)}
    gaps  = [f'{i}+{c}@{tr.id}' for tr in traces for i, c in tr.gaps]
    if gaps:
        keys['mseed_fill'] = fill
        keys['mseed_gaps'] = ','.join(gaps)
    line  = stamp(opt, [src])
    with _cube_sink('rsf', dst, axes, dtype, keys, line, opt) as g:
        for k, tr in enumerate(traces):
            g.array[k] = tr.data

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        print(f'{PROG}: {src}: {len(traces)} channel'
              f'{"s" if len(traces) > 1 else ""} of {ref.data.size} '
              f'samples from {keys["epoch1"]}, miniSEED {ref.version} '
              f'{ref.encoding} -> {dst} ({np.dtype(dtype).name})',
              file=sys.stderr)


## ---- segd to rsf -----------------------------------------------------

def _chansets(opt, rec, src):
    '''the channel set numbers chanset= names, or every one.'''
    held = [cs['number'] for cs in rec.chansets]
    raw  = opt.get('chanset')
    if raw is None:
        return held
    try:
        want = [int(x) for x in raw.split(',')]
    except ValueError:
        fail(f'chanset= takes a comma list of channel set numbers, not '
             f'{raw!r}')
    for k in want:
        if k not in held:
            fail(f'chanset={k} names no channel set of {src}; it holds '
                 + ', '.join(str(x) for x in held))
    return want


def _set_text(tr, rec):
    '''a channel set, its type and its axis 1, for a refusal.'''
    cs   = tr.row['chanset']
    kind = rec.type_name(tr.row['chantype'])
    return (f'channel set {cs} ({kind}) has {tr.ns} samples at '
            f'{rsf._fmt(tr.d)} s')


def segd_to_rsf(src, dst, opt):
    hdr_dst = opt.get('hdr')
    if hdr_dst is None:
        fail('reading SEG-D drops nothing quietly: name a header table '
             'destination with hdr=table.rsf, or hdr=none to state that '
             'the trace headers are dropped')
    rec = segd.open(src)
    for note in rec.notes:
        print(f'{PROG}: {note}', file=sys.stderr)
    pick   = _chansets(opt, rec, src)
    traces = [tr for tr in rec.traces if tr.row['chanset'] in pick]
    if not traces:
        fail(f'{src}: channel set{"s" if len(pick) > 1 else ""} '
             + ', '.join(str(k) for k in pick) + ' hold no trace')

    ## one axis 1 for every trace (spec sect. 6): one count and one
    ## interval, or refused; o1 the first sample most traces share, and
    ## the traces that start elsewhere said in one line
    ref = traces[0]
    for tr in traces[1:]:
        if tr.ns != ref.ns or not mseed.same_rate(tr.d, ref.d):
            fail(f'{src}: {_set_text(tr, rec)}, and '
                 f'{_set_text(ref, rec)}; traces share axis 1 only with '
                 f'one count and one interval, so name the channel sets '
                 f'to convert with chanset=')
    if ref.ns == 0:
        fail(f'{src}: {_set_text(ref, rec)}, a trace of no samples '
             f'(revision 3 allows one), so there is no axis 1 to write; '
             f'name the channel sets that hold samples with chanset=')
    starts = [round(tr.t, 9) for tr in traces]
    o1     = max(set(starts), key=lambda t: (starts.count(t), -t))
    off    = [(abs(t - o1), k) for k, t in enumerate(starts) if t != o1]
    if off:
        far, k = max(off)
        tr     = traces[k]
        half = sum(1 for d, _ in off if d > 0.5 * ref.d)
        print(f'{PROG}: {src}: {len(off)} of {len(traces)} traces start '
              f'off the first sample most share ({rsf._fmt(o1)} s after '
              f'time zero), {half} of them by more than half a sample, '
              f'by up to {rsf._fmt(round(far, 9))} s '
              f'({rsf._fmt(round(far / ref.d, 3))} samples) at trace '
              f'{k + 1} (receiver line {tr.row["rline"]}, point '
              f'{tr.row["rpoint"]}); all are written on that one grid, and '
              f'the table\'s tw256 and skew256 give each trace\'s own first '
              f'sample', file=sys.stderr)

    dtype = segd.FORMATS[rec.format][1]
    keys  = rec.keys(pick)
    if rec.t0 is not None:
        keys['epoch1'] = mseed.iso(rec.t0)
    line  = stamp(opt, [src])
    axes  = (rsf.Axis(ref.ns, ref.d, o1, 'Time', 's'),
             rsf.Axis(len(traces), 1.0, 0.0, 'Trace', None))
    with _cube_sink('rsf', dst, axes, dtype, keys, line, opt) as g:
        for k, tr in enumerate(traces):
            g.array[k] = rec.samples(tr)

    if hdr_dst != 'none':
        table = np.array([[tr.row[name] for name in segd.TRACE_ROWS]
                          for tr in traces], dtype=np.int32)
        haxes = (rsf.Axis(len(segd.TRACE_ROWS), 1.0, 0.0, 'Header', None),
                 rsf.Axis(len(traces), 1.0, 0.0, 'Trace', None))
        hkeys = {f'key{k}': name
                 for k, name in enumerate(segd.TRACE_ROWS, start=1)}
        with _cube_sink('rsf', hdr_dst, haxes, 'int32', hkeys, line,
                        opt) as g:
            g.array[:] = table

    if truthy(opt.get('verbose', 'n'), 'verbose'):
        print(f'{PROG}: {src}: {len(traces)} traces of {ref.ns} samples '
              f'from {keys.get("epoch1", "its own time zero")}, SEG-D '
              f'{keys["segd_rev"]} format '
              f'{rec.format} -> {dst} ({dtype})', file=sys.stderr)


## ---- hdf5 to rsf -----------------------------------------------------

## the sample types an rsf file holds, by numpy's kind and bytes
HDF5_TYPES = {('f', 4): 'float32', ('f', 8): 'float64', ('i', 4): 'int32',
              ('i', 2): 'int16', ('u', 1): 'uint8'}


def _listing(f):
    '''the datasets of an hdf5 file, each with its shape and type or
    why it is not read, for a refusal.'''
    out = []
    for name in f.names:
        d = f[name]
        if d.why:
            out.append(f'{name} (not read: {d.why})')
        else:
            dims = ' by '.join(str(n) for n in d.shape) or 'one value'
            out.append(f'{name} ({dims}, {d.dtype.name})')
    return '; '.join(out) or 'none'


def hdf5_to_rsf(src, dst, opt):
    with hdf5.open(src) as f:
        for note in f.notes:
            print(f'{PROG}: {note}', file=sys.stderr)
        name = opt.get('dataset')
        if name is None:
            can = [n for n in f.names if f[n].why is None]
            if len(can) != 1:
                fail(f'{src} holds {len(can)} datasets that can be read, '
                     f'so dataset= must name the one to convert; its '
                     f'datasets are: {_listing(f)} (docs/specs/hdf5-v1.md '
                     f'sect. 5)')
            name = can[0]
        d = f[name]
        if d.why:
            fail(d._refusal())
        kind = HDF5_TYPES.get((d.dtype.kind, d.dtype.itemsize))
        if kind is None:
            fail(f'{src}: dataset {d.name} holds {d.dtype.name} samples, '
                 f'and an rsf file holds float32, float64, int32, int16 or '
                 f'uint8; read it in python with gabbro.io.hdf5 and write '
                 f'the type you choose (docs/specs/hdf5-v1.md sect. 5)')
        if d.ndim == 0 or 0 in d.shape:
            fail(f'{src}: dataset {d.name} has shape {d.shape}, no cube to '
                 f'write; gabbro.io.hdf5 reads its value in python')
        if d.ndim > rsf.MAX_DIM:
            fail(f'{src}: dataset {d.name} has {d.ndim} axes and an rsf '
                 f'file holds {rsf.MAX_DIM} at most')

        ## the dataset's last axis is its fastest, which is axis 1; the
        ## file states no sampling, so every axis is d=1, o=0, unnamed
        axes = tuple(rsf.Axis(n, 1.0, 0.0, None, None)
                     for n in reversed(d.shape))
        keys = {'hdf5_dataset': d.name}
        if isinstance(d.attrs.get('MATLAB_class'), str):
            keys['matlab_class'] = d.attrs['MATLAB_class']
        line = stamp(opt, [src])
        with _cube_sink('rsf', dst, axes, kind, keys, line, opt) as g:
            for box in d.boxes():
                cut = tuple(slice(None) if b is None else slice(*b)
                            for b in box)
                g.array[cut] = d.read(box)
        size = ' '.join(f'n{k}={a.n}' for k, a in enumerate(axes, start=1))
        print(f'{PROG}: {src}: dataset {d.name} ({d.dtype.name}) -> {dst} '
              f'({size}); the file states no sampling, so every axis is '
              f'written with d=1 and o=0 and no label: set them with put',
              file=sys.stderr)


## ---- the pair table --------------------------------------------------

PAIRS = {
    ('segy', 'rsf'): segy_to_rsf,
    ('rsf', 'segy'): rsf_to_segy,
    ('su', 'rsf'): su_to_rsf,
    ('rsf', 'su'): rsf_to_su,
    ('rsf', 'zarr'): rsf_to_zarr,
    ('zarr', 'rsf'): zarr_to_rsf,
    ('segy', 'zarr'): segy_to_zarr,
    ('zarr', 'segy'): zarr_to_segy,
    ('mseed', 'rsf'): mseed_to_rsf,
    ('segd', 'rsf'): segd_to_rsf,
    ('hdf5', 'rsf'): hdf5_to_rsf,
}
KNOWN = ('rsf', 'segy', 'su', 'zarr')
## the formats read; mseed, segd and hdf5 are only read
READ  = KNOWN + ('mseed', 'segd', 'hdf5')


def main(argv):
    try:
        opt, pos = parse_args(argv)
        frm = opt.get('from')
        to = opt.get('to')
        if frm is None or to is None:
            fail('the pair is named explicitly: from= and to=, the '
                 'input one of ' + ', '.join(READ) + ' and the output '
                 'one of ' + ', '.join(KNOWN))
        for end, val, names in (('from', frm, READ), ('to', to, KNOWN)):
            if val not in names:
                fail(f'{end}={val} is not a format this tool '
                     f'{"reads" if end == "from" else "writes"}; '
                     f'the formats are ' + ', '.join(names))
        fn = PAIRS.get((frm, to))
        if fn is None:
            fail(f'from={frm} to={to} is not a conversion; the pairs '
                 f'are ' + ', '.join(f'{a} to {b}' for a, b in PAIRS))
        if opt.get('chanset') is not None and frm != 'segd':
            fail(f'chanset= picks the channel sets of a SEG-D record, so '
                 f'it is read with from=segd only, not from={frm}')
        if opt.get('dataset') is not None and frm != 'hdf5':
            fail(f'dataset= names the dataset of an HDF5 file, so it is '
                 f'read with from=hdf5 only, not from={frm}')
        if opt.get('ns') is not None and frm != 'segy':
            fail(f'ns= gives the samples of each trace of a SEG-Y file '
                 f'whose 16-bit counts are clipped at 65535, so it is '
                 f'read with from=segy only, not from={frm}')
        for name in PART_PARAMS:
            if opt.get(name) is not None and frm != 'segy':
                from ..tools import CLI_PREFIX
                fail(f'{name}= reads part of a SEG-Y file, so it is read '
                     f'with from=segy only, not from={frm}; '
                     f'{CLI_PREFIX}window cuts the converted file')

        files = [opt.get('input')] if opt.get('input') else []
        files += pos
        if opt.get('output'):
            files.append(opt['output'])
        elif opt.get('out'):
            files.append(opt['out'])
        if len(files) != 2:
            fail(f'a conversion is one input file and one output '
                 f'file; got {len(files)}')
        src, dst = files
        for name in (src, dst):
            if name in ('-', ''):
                fail('conversion needs seekable named files, not a '
                     'pipe; name both the input and the output')
        if Path(src).resolve() == Path(dst).resolve():
            fail(f'{dst} names the input; refusing to overwrite it')
        hdr = opt.get('hdr')
        if hdr not in (None, 'none'):
            for name, what in ((src, 'input'), (dst, 'output')):
                if Path(hdr).resolve() == Path(name).resolve():
                    fail(f'hdr={hdr} names the {what}; the header table '
                         f'is its own file')

        fn(src, dst, opt)
        return 0
    except (ConvertError, segy.SegyError, rsf.RsfError,
            mseed.MseedError, segd.SegdError, hdf5.Hdf5Error) as exc:
        print(f'{PROG}: {exc}', file=sys.stderr)
        return 1
    except OSError as exc:
        print(f'{PROG}: {cliargs.os_line(exc)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
