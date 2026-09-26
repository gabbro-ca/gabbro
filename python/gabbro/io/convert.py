# the converter: one tool, the format pair named explicitly.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md
'''
the converter: one tool, the format pair named explicitly.

This is the python behind the convert tool: the C shim in
tools/convert/main.c validates the arguments against the registry,
then hands the call here, where the storage modules live. Each
direction is one function; the pair grammar refuses anything the
table below does not name, so a format nobody wrote is an error,
never a guess from a file extension.

The conversion decisions themselves live in docs/specs/segy-v1.md;
this module only routes bytes between gabbro.io.segy and
gabbro.io.rsf and derives the axes the spec states.
'''
import os
import re
import sys
from pathlib import Path

import numpy as np

from . import rsf, segy, su, zarr_store

PROG = 'convert'

## the rsf data_format each segy format code converts to, and the
## refusals, per the spec's sample-formats table.
FORMAT_TO_RSF = {
    1:  'native_float', 2: 'native_int', 3: 'native_int',
    5:  'native_float', 7: 'native_int', 8: 'native_int',
    11: 'native_int', 15: 'native_int', 16: 'native_uchar',
}
FORMAT_REFUSED = {
    4:  'obsolete since rev 1, no lossless meaning',
    6:  'RSF has no 8-byte float; convert to zarr instead',
    9:  'an 8-byte integer does not fit int32; convert to zarr instead',
    10: 'a 4-byte unsigned does not fit int32; convert to zarr instead',
    12: 'an 8-byte unsigned does not fit int32; convert to zarr instead',
}


class ConvertError(Exception):
    pass


def fail(msg):
    raise ConvertError(msg)


## ---- the little argument grammar ------------------------------------

BOOL_PARAMS = {'pack', 'verbose'}
VALUE_PARAMS = {'from', 'to', 'hdr', 'text', 'xtext', 'bin', 'format',
                'endian', 'd1', 'chunk', 'binary', 'input', 'output',
                'out'}


def parse_args(argv):
    '''key=value and --key value into a dict, the rest positional.

    The C shim already refused unknown names and printed the help;
    this parse only has to bind what it forwarded.
    '''
    opt, pos = {}, []
    k = 0
    while k < len(argv):
        tok = argv[k]
        if tok == '-i' or tok == '--input':
            k += 1
            opt['input'] = argv[k] if k < len(argv) else fail(
                f'{tok} needs a file')
        elif tok == '-o' or tok == '--output':
            k += 1
            opt['output'] = argv[k] if k < len(argv) else fail(
                f'{tok} needs a file')
        elif tok.startswith('--'):
            name = tok[2:]
            if name in BOOL_PARAMS:
                opt[name] = 'y'
            elif name in VALUE_PARAMS and k + 1 < len(argv):
                k += 1
                opt[name] = argv[k]
            else:
                fail(f'unknown option {tok}')
        elif '=' in tok and tok[0].isalpha():
            name, _, val = tok.partition('=')
            opt[name] = val
        else:
            pos.append(tok)
        k += 1
    return opt, pos


def truthy(val, name):
    if val in ('y', '1', 'true', 'yes'):
        return True
    if val in ('n', '0', 'false', 'no'):
        return False
    fail(f'{name}= takes y or n, not {val!r}')


def stamp(opt, inputs):
    '''the history line the C tools write: params with = turned to :,
    so nothing in the line parses as a key binding.'''
    ver = os.environ.get('GB_TOOL_VERSION', '0.0.0')
    parts = [f'# {PROG} {ver}']
    for name, val in opt.items():
        if name in ('input', 'output', 'out', 'pack'):
            continue
        parts.append(f'{name}:{val}'.replace('=', ':'))
    if inputs:
        parts.append('<')
        parts += [str(p) for p in inputs]
    return ' '.join(parts)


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


def _segy_to_store(src, dst, opt, kind):
    hdr_dst = opt.get('hdr')
    if hdr_dst is None:
        fail(f'reading SEG-Y drops nothing quietly: name a header '
             f'table destination with hdr=table.{kind}, or hdr=none '
             f'to state that the trace headers are dropped')
    f = segy.open(src, endian=opt.get('endian'))
    if f.endian_from == 'format':
        print(f'{PROG}: {src}: no byte-order constant in the reel '
              f'header; read as {"little" if f.little else "big"}-endian, '
              f'settled by the format code (endian= overrides)',
              file=sys.stderr)
    if kind == 'rsf' and f.format in FORMAT_REFUSED:
        fail(f'format code {f.format}: {FORMAT_REFUSED[f.format]}')
    table = f.headers
    data = f.data
    if f.ibm_irregular:
        print(f'{PROG}: {src}: {f.ibm_irregular} IBM words the '
              f'standard forbids (dirty zeros or unnormalized '
              f'fractions); they read at face value and will be '
              f'written back corrected, not preserved',
              file=sys.stderr)

    ## the time axis, per the spec: hdt in microseconds, delrt in
    ## milliseconds scaled by a uniform tscal, else o1 = 0 and the
    ## delays stay in the table.
    if opt.get('d1') is not None:
        d1 = float(opt['d1'])
    else:
        usec = (f.reel['xhdt'] if f.rev2 else 0) or f.reel['hdt'] \
            or uniform(table[:, segy.TRACE_NAMES['dt'] - 1]) or 0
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

    line = stamp(opt, [src])
    axes = (rsf.Axis(f.ns, d1, o1, 'Time', 's'),
            rsf.Axis(f.ntraces, 1.0, 0.0, 'Trace', None))
    with _cube_sink(kind, dst, axes, data.dtype, keys, line, opt) as g:
        g.array[:] = data

    if hdr_dst != 'none':
        _write_table(kind, hdr_dst, table, line, opt)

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
        print(f'{PROG}: {src}: {f.ntraces} traces of {f.ns} samples, '
              f'format {f.format}, rev '
              f'{f.revision[0]}.{f.revision[1]}, '
              f'{"little" if f.little else "big"}-endian '
              f'-> {dst} ({data.dtype})', file=sys.stderr)


def segy_to_rsf(src, dst, opt):
    _segy_to_store(src, dst, opt, 'rsf')


def segy_to_zarr(src, dst, opt):
    _segy_to_store(src, dst, opt, 'zarr')


def _write_table(kind, dst, table, line, opt):
    '''the header table, one row per byte-assigned field, named by
    key1..key92, to either
    backend.'''
    haxes = (rsf.Axis(len(segy.TRACE_ROWS), 1.0, 0.0, 'Header', None),
             rsf.Axis(table.shape[0], 1.0, 0.0, 'Trace', None))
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
                fail(f'segy_binhdr= is the raw reel block in hex and '
                     f'this one does not parse')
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


def _table_from_file(path, kind='rsf'):
    h = _cube_source(kind, path)
    if h.rsf_shape[0] != len(segy.TRACE_ROWS):
        fail(f'{path}: a full header table has '
             f'{len(segy.TRACE_ROWS)} rows on axis 1, not '
             f'{h.rsf_shape[0]}; windowed tables cannot rebuild a '
             f'trace header')
    for k, (name, _, _) in enumerate(segy.TRACE_ROWS, start=1):
        stated = h.header.get(f'key{k}')
        if stated is not None and stated != name:
            fail(f'{path}: row {k} is named {stated}, the trace '
                 f'header table calls it {name}; reorder the table '
                 f'to the standard order before writing')
    table = np.asarray(h.array[:])
    if table.ndim == 1:
        table = table.reshape(1, -1)
    return table.reshape(-1, len(segy.TRACE_ROWS))


def _store_to_segy(src, dst, opt, kind):
    f = _cube_source(kind, src)
    arr = np.asarray(f.array[:])
    ns = f.rsf_shape[0]
    data = arr.reshape(-1, ns)
    ntraces = data.shape[0]

    reel, binhdr = _reel_from_keys(f.header)
    fmt = opt.get('format')
    if fmt is not None:
        fmt = int(fmt)
    else:
        stated = f.header.get('segy_format')
        fmt = int(stated) if stated is not None else None
    ## the default for fresh float data is code 1, which rounds (spec,
    ## sample formats; the default itself is a pending ruling), so the
    ## write says so and names the exact one.
    if fmt is None and np.issubdtype(data.dtype, np.floating):
        print(f'{PROG}: {dst}: no segy_format= on the cube, so the samples '
              f'are written as format 1 (IBM float), which rounds a float32 '
              f'to 24 fraction bits after hex alignment; format=5 (IEEE) '
              f'is exact', file=sys.stderr)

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
DTYPE_TO_RSF = {'float32', 'int32', 'uint8', 'complex64'}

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


def rsf_to_su(src, dst, opt):
    f = rsf.open(src)
    if f.data_format not in ('native_float', 'xdr_float',
                             'ascii_float'):
        fail(f'{src} is {f.data_format}; SU holds 4-byte floats only. '
             f'run dd first')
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
}
KNOWN = ('rsf', 'segy', 'su', 'zarr')


def main(argv):
    try:
        opt, pos = parse_args(argv)
        frm = opt.get('from')
        to = opt.get('to')
        if frm is None or to is None:
            fail('the pair is named explicitly: from= and to=, each '
                 'one of ' + ', '.join(KNOWN))
        for end, val in (('from', frm), ('to', to)):
            if val not in KNOWN:
                fail(f'{end}={val} is not a format this tool knows; '
                     f'the formats are ' + ', '.join(KNOWN))
        fn = PAIRS.get((frm, to))
        if fn is None:
            fail(f'from={frm} to={to} is not a conversion; the pairs '
                 f'are ' + ', '.join(f'{a} to {b}' for a, b in PAIRS))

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
    except (ConvertError, segy.SegyError, rsf.RsfError) as exc:
        print(f'{PROG}: {exc}', file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f'{PROG}: {exc.filename}: no such file', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
