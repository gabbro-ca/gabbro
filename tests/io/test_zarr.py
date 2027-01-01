#!/usr/bin/env python3
# the chunkstore suite: rsf to zarr to rsf, nothing lost, and the segy legs.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements ChunkStore v1, see docs/specs/chunkstore-v1.md
'''
the chunkstore suite: rsf to zarr to rsf preserving values, axes,
keys, and history; the segy legs including the formats RSF refuses;
and every refusal by name. skipped out loud when zarr is absent,
since zarr is an optional dependency by design.

    python3 -B tests/io/test_zarr.py
'''
import contextlib
import io
import json
import math
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.header import SEPARATOR, Bare  # noqa: E402
from gabbro.io import convert, info, rsf, segy, store, zarr_store  # noqa: E402

CHECKS = 0
FAILED = 0

## free keys as an rsf header holds them, what the store holds of
## each, and what comes back (spec, The mapping and Round trip; issue
## #724): a bare number in the writer's spelling is a json number and
## comes back bare, anything else is a string and comes back quoted.
## a float that holds a whole number keeps its .0, so it stays a float
## on every later trip.
INT64_MAX = (1 << 63) - 1
PAST      = str(INT64_MAX + 1)
FREE_KEYS = [
    ('z',    '42',                  42,                    '42'),
    ('q',    '"42"',                '42',                  '"42"'),
    ('neg',  '-5',                  -5,                    '-5'),
    ('dt',   '0.004',               0.004,                 '0.004'),
    ('tiny', '0.0000001',           1e-07,                 '0.0000001'),
    ('gain', '2.0',                 2.0,                   '2.0'),
    ('m',    '-0.0',                -0.0,                  '-0.0'),
    ('big',  str(INT64_MAX),        INT64_MAX,             str(INT64_MAX)),
    ('past', PAST,                  PAST,                  f'"{PAST}"'),
    ('key1', '0.50',                '0.50',                '"0.50"'),
    ('e5',   '1e5',                 '1e5',                 '"1e5"'),
    ('id',   '007',                 '007',                 '"007"'),
    ('plus', '+5',                  '+5',                  '"+5"'),
    ('mz',   '-0',                  '-0',                  '"-0"'),
    ('many', '1.00000000000000001', '1.00000000000000001', '"1.00000000000000001"'),
    ('inf',  'inf',                 'inf',                 '"inf"'),
    ('flag', 'y',                   'y',                   '"y"'),
]


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def header_lines(path):
    '''the key=value lines of a packed rsf file's header, as text, by
    key, the last line of each key winning.'''
    text = Path(path).read_bytes().split(SEPARATOR)[0].decode('utf-8')
    return {line.split('=', 1)[0]: line for line in text.splitlines()
            if '=' in line and not line.startswith('#')}


def run(*argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = convert.main(list(argv))
    return rc, err.getvalue()


def ok(what, *argv):
    rc, err = run(*argv)
    check(rc == 0, f'{what}: rc={rc}, stderr={err.strip()!r}')


def refuses(what, needle, *argv):
    rc, err = run(*argv)
    check(rc == 1 and needle in err,
          f'{what}: rc={rc}, stderr={err.strip()!r} lacks {needle!r}')


def main():
    try:
        import zarr                                           # noqa: F401
    except ImportError:
        print('test_zarr: SKIPPED (zarr not installed; it is an '
              'optional dependency, pip install zarr to run this)')
        return 0

    with tempfile.TemporaryDirectory(prefix='gb-zarr-') as td:
        tmp = Path(td)

        ## an rsf cube with keys, labels, an awkward interval, and a
        ## history line of its own.
        cube = tmp / 'c.rsf'
        axes = (rsf.Axis(5, 0.0000001, -0.25, 'Time', 's'),
                rsf.Axis(4, 12.5, 100.0, 'Offset', 'm'),
                rsf.Axis(3, 1.0, 0.0, None, None))
        vals = np.arange(60, dtype=np.float32).reshape(3, 4, 5) / 7
        with rsf.create(cube, axes, dtype='float32',
                        keys={'flag': 'on', 'segy_lino': '9'},
                        pack=True, history='# spike 1.2 n1:5') as w:
            w.array[:] = vals

        ## rsf -> zarr: everything carried, history appended to.
        z = tmp / 'c.zarr'
        ok('rsf to zarr', 'from=rsf', 'to=zarr', str(cube), str(z))
        f = zarr_store.open(z)
        check(isinstance(f, store.Store), 'ChunkStore is not a Store')
        check(f.rsf_shape == (5, 4, 3), f'shape {f.rsf_shape}')
        check(f.axes[0].d == 0.0000001 and f.axes[0].o == -0.25,
              f'axis 1 {f.axes[0]}')
        check(f.axes[1].label == 'Offset' and f.axes[1].unit == 'm',
              'axis 2 label lost')
        check(f.axes[2].label is None, 'axis 3 grew a label')
        check(f.header.get('flag') == 'on'
              and f.header.get('segy_lino') == '9', 'keys lost')
        check(f.header.get('in') is None
              and f.header.get('n1') is None, 'own keys leaked')
        check(f.history[0] == '# spike 1.2 n1:5'
              and f.history[1].startswith('# convert'),
              f'history wrong: {f.history}')
        check((np.asarray(f.array[:]) == vals).all(), 'values differ')

        ## a version 2 store: the axis numbers are json numbers that
        ## read back as the same double (#724)
        attr = json.loads((z / 'zarr.json').read_text())
        attr = attr['attributes'][zarr_store.PKG]
        ax = [(e['d'], e['o']) for e in attr['axes']]
        check(attr['store'] == 2
              and ax == [(0.0000001, -0.25), (12.5, 100.0), (1.0, 0.0)]
              and all(type(x) is float for pair in ax for x in pair),
              f'store {attr["store"]}, axis numbers {ax}')

        ## zarr -> rsf: back with nothing lost.
        back = tmp / 'back.rsf'
        ok('zarr to rsf', 'from=zarr', 'to=rsf', str(z), str(back),
           'pack=y')
        g = rsf.open(back)
        check(g.axes[0].d == 0.0000001 and g.axes[0].o == -0.25
              and g.axes[1].label == 'Offset',
              'axes lost on the way back')
        check(g.header.get('flag') == 'on', 'keys lost on the way back')
        check((np.asarray(g) == vals).all(), 'values lost')
        check(g.history[0] == '# spike 1.2 n1:5'
              and len(g.history) == 3,
              f'history lost on the way back: {g.history}')

        ## a free key comes back through the store as FREE_KEYS says
        ## (issue #724): the bare z=42 came back z="42", since the
        ## store held every key as a string.
        kin = tmp / 'keys.rsf'
        with rsf.create(kin, (rsf.Axis(3),), dtype='float32', pack=True,
                        keys={k: v[1:-1] if v[:1] == '"' else Bare(v)
                              for k, v, _, _ in FREE_KEYS}) as w:
            w.array[:] = 1.0
        lines = header_lines(kin)
        check(all(lines.get(k) == f'{k}={v}' for k, v, _, _ in FREE_KEYS),
              f'the source header: {lines}')
        kz, kb = tmp / 'keys.zarr', tmp / 'keys_back.rsf'
        ok('free keys to zarr', 'from=rsf', 'to=zarr', str(kin), str(kz))
        kept = json.loads((kz / 'zarr.json').read_text())
        kept = kept['attributes'][zarr_store.PKG]['keys']
        for k, _, want, _ in FREE_KEYS:
            got = kept.get(k)
            check(type(got) is type(want) and got == want
                  and (not isinstance(want, float)
                       or math.copysign(1, got) == math.copysign(1, want)),
                  f'{k}: the store holds {got!r}, want {want!r}')
        ok('free keys back', 'from=zarr', 'to=rsf', str(kz), str(kb),
           'pack=y')
        lines = header_lines(kb)
        for k, _, _, want in FREE_KEYS:
            check(lines.get(k) == f'{k}={want}',
                  f'{k}: back as {lines.get(k)!r}, want {k}={want}')
        fk = zarr_store.open(kz)
        check(isinstance(fk.header['z'], Bare) and fk.header['z'] == '42'
              and not isinstance(fk.header['q'], Bare)
              and fk.header['q'] == '42',
              f'ChunkStore.header gives z={fk.header["z"]!r}, '
              f'q={fk.header["q"]!r}')
        ## and a second trip gives the same store and the same header
        kz2, kb2 = tmp / 'keys2.zarr', tmp / 'keys2_back.rsf'
        ok('free keys to zarr again', 'from=rsf', 'to=zarr', str(kb),
           str(kz2))
        ok('free keys back again', 'from=zarr', 'to=rsf', str(kz2),
           str(kb2), 'pack=y')
        again = json.loads((kz2 / 'zarr.json').read_text())
        again = again['attributes'][zarr_store.PKG]['keys']
        lines2 = header_lines(kb2)
        check(json.dumps(again) == json.dumps(kept)
              and all(lines2.get(k) == lines.get(k)
                      for k, _, _, _ in FREE_KEYS),
              f'a second trip: {again} and {lines2}')

        ## a float a tool set that is not finite, and such an axis
        ## number, are the strings zarr uses; a reader takes those and
        ## the decimal strings of version 1 (spec, The mapping)
        nf = tmp / 'nonfinite.zarr'
        with zarr_store.create(nf, (rsf.Axis(3, float('inf'), float('nan')),
                                    rsf.Axis(2, 1.0, float('-inf'))),
                               keys={'up': float('inf'), 'nn': float('nan'),
                                     'g': 2.0, 'n': 7}) as w:
            w.array[:] = 1.0
        attr = json.loads((nf / 'zarr.json').read_text())
        attr = attr['attributes'][zarr_store.PKG]
        check(attr['axes'][0]['d'] == 'Infinity'
              and attr['axes'][0]['o'] == 'NaN'
              and attr['axes'][1]['o'] == '-Infinity'
              and attr['keys'] == {'up': 'Infinity', 'nn': 'NaN', 'g': 2.0,
                                   'n': 7},
              f'the non-finite spellings: {attr}')
        fn = zarr_store.open(nf)
        check(fn.axes[0].d == math.inf and math.isnan(fn.axes[0].o)
              and fn.axes[1].o == -math.inf
              and fn.header == {'up': 'Infinity', 'nn': 'NaN', 'g': '2.0',
                                'n': '7'}
              and isinstance(fn.header['g'], Bare)
              and not isinstance(fn.header['up'], Bare),
              f'read back as {fn.axes} and {fn.header}')

        ## gbin's store report (the io.info module the C tool runs):
        ## the axes in the C report's columns, the chunk grid, and
        ## --json carrying keys and history.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = info.main([str(z)])
        text = out.getvalue()
        check(rc == 0 and 'zarr v3 array' in text
              and 'n1=5' in text and 'd1=0.0000001' in text
              and 'esize=4 type=float' in text
              and '60 elements 240 bytes' in text,
              f'info text report wrong: {text!r}')
        check('e-07' not in text.replace(str(tmp), ''),
              'info report carries exponent form')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = info.main(['--json', str(z)])
        import json as _json
        doc = _json.loads(out.getvalue())
        check(rc == 0 and doc['keys'].get('flag') == 'on'
              and doc['history'][0].startswith('# spike')
              and doc['chunks'] and doc['dtype'] == 'float32',
              f'info json report wrong: {doc}')
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            rc = info.main([str(tmp / 'nothere.zarr')])
        check(rc == 1 and 'no store there' in err.getvalue(),
              'missing store did not fail by name')

        ## chunk= in rsf axis order; oversize chunks clip.
        zc = tmp / 'chunked.zarr'
        ok('chunked write', 'from=rsf', 'to=zarr', str(cube), str(zc),
           'chunk=5,2,999')
        fc = zarr_store.open(zc)
        check(tuple(fc.array.chunks) == (3, 2, 5),
              f'chunks {fc.array.chunks}, want (3, 2, 5)')
        refuses('chunk count', 'axes', 'from=rsf', 'to=zarr',
                str(cube), str(tmp / 'x.zarr'), 'chunk=5,2')
        refuses('chunk of zero', 'no chunk', 'from=rsf', 'to=zarr',
                str(cube), str(tmp / 'x.zarr'), 'chunk=0,1,1')

        ## a table of no rows, as pickphase none=empty writes one, goes
        ## to zarr and back with its axes, chunk= given or not; a chunk
        ## on the axis of none clips to one sample. a negative n is
        ## refused (rsf-v1.md, a shape with an axis of zero samples).
        empty = tmp / 'empty.rsf'
        with rsf.create(empty, (rsf.Axis(5, 1.0, 0.0, None, None),
                                rsf.Axis(0, 1.0, 0.0, 'Pick', None)),
                        dtype='float32', pack=True):
            pass
        for k, extra in enumerate(((), ('chunk=5,4',))):
            ze, be = tmp / f'empty{k}.zarr', tmp / f'empty{k}.rsf'
            what = 'no rows' + (f', {extra[0]}' if extra else '')
            ok(f'{what}, rsf to zarr', 'from=rsf', 'to=zarr',
               str(empty), str(ze), *extra)
            if not (ze / 'zarr.json').exists():
                continue
            fe = zarr_store.open(ze)
            check(fe.rsf_shape == (5, 0) and fe.axes[1].label == 'Pick'
                  and np.asarray(fe.array[:]).shape == (0, 5)
                  and tuple(fe.array.chunks) == (1, 5),
                  f'{what}: shape {fe.rsf_shape}, chunks {fe.array.chunks}')
            ok(f'{what}, zarr to rsf', 'from=zarr', 'to=rsf',
               str(ze), str(be), 'pack=y')
            ge = rsf.open(be)
            check(ge.axes[1].n == 0 and ge.axes[1].label == 'Pick'
                  and np.asarray(ge).shape == (0, 5),
                  f'{what}: back as {ge.axes}')
        try:
            zarr_store.create(tmp / 'neg.zarr',
                              (rsf.Axis(5, 1.0, 0.0, None, None),
                               rsf.Axis(-1, 1.0, 0.0, None, None)))
            check(False, 'a negative n was written')
        except rsf.RsfError as exc:
            check('zero samples or more' in str(exc),
                  f'a negative n refused as {exc}')

        ## complex and int cubes ride along exactly.
        for dtype, dfmt in [('complex64', 'native_complex'),
                            ('int32', 'native_int'),
                            ('uint8', 'native_uchar'),
                            ('float64', 'native_double'),
                            ('int16', 'native_short')]:
            c2 = tmp / f'{dtype}.rsf'
            with rsf.create(c2, (rsf.Axis(4), rsf.Axis(2)),
                            dtype=dtype, pack=True) as w:
                w.array[:] = np.ones((2, 4), dtype=dtype)
            z2 = tmp / f'{dtype}.zarr'
            ok(f'{dtype} to zarr', 'from=rsf', 'to=zarr', str(c2),
               str(z2))
            b2 = tmp / f'{dtype}_back.rsf'
            ok(f'{dtype} back', 'from=zarr', 'to=rsf', str(z2),
               str(b2), 'pack=y')
            r2 = rsf.open(b2)
            check(r2.data_format == dfmt
                  and (np.asarray(r2) == 1).all(),
                  f'{dtype} did not survive the round trip')

        ## segy -> zarr keeps an 8-byte float line exactly.
        f6 = tmp / 'f6.sgy'
        d64 = np.arange(6, dtype=np.float64).reshape(2, 3) / 3
        segy.write(f6, d64, reel={'hdt': 1000}, fmt=6)
        z6, h6 = tmp / 'f6.zarr', tmp / 'f6h.zarr'
        ok('float64 segy to zarr', 'from=segy', 'to=zarr', str(f6),
           str(z6), f'hdr={h6}')
        s6 = zarr_store.open(z6)
        check(s6.dtype == np.float64
              and (np.asarray(s6.array[:]) == d64).all(),
              'float64 line lost precision')
        check(s6.header.get('segy_format') == '6', 'segy_format lost')
        ## a number a reader sets is a json number in the store (#724)
        k6 = json.loads((z6 / 'zarr.json').read_text())
        k6 = k6['attributes'][zarr_store.PKG]['keys']['segy_format']
        check(type(k6) is int and k6 == 6,
              f'the store holds segy_format as {k6!r}, not the number 6')
        t6 = zarr_store.open(h6)
        check(t6.rsf_shape == (92, 2)
              and t6.header.get('key12') == 'offset',
              'zarr header table wrong')

        ## and back to segy, byte for byte.
        b6 = tmp / 'f6_back.sgy'
        ok('zarr to segy', 'from=zarr', 'to=segy', str(z6), str(b6),
           f'hdr={h6}')
        check(b6.read_bytes() == f6.read_bytes(),
              'segy -> zarr -> segy is not byte-identical')

        ## the refusals: int64 toward rsf names segy; a plain file
        ## in the way of a store is not overwritten.
        f9 = tmp / 'f9.sgy'
        segy.write(f9, np.arange(6, dtype=np.int64).reshape(2, 3),
                   reel={'hdt': 1000}, fmt=9)
        z9 = tmp / 'f9.zarr'
        ok('int64 segy to zarr', 'from=segy', 'to=zarr', str(f9),
           str(z9), 'hdr=none')
        refuses('int64 to rsf', 'SEG-Y', 'from=zarr', 'to=rsf',
                str(z9), str(tmp / 'x.rsf'), 'pack=y')
        plain = tmp / 'plain.dir'
        plain.mkdir()
        (plain / 'keep.txt').write_text('mine\n')
        refuses('not a zarr array', 'refusing to replace',
                'from=rsf', 'to=zarr', str(cube), str(plain))
        check((plain / 'keep.txt').read_text() == 'mine\n',
              'the refusal did not leave the directory alone')
        ## nor is a zarr group, which may hold other arrays.
        held = tmp / 'held.zarr'
        zarr.create_group(str(held), overwrite=True).create_array(
            'vx', shape=(2,), dtype='f4')[:] = 1.0
        refuses('a zarr group as the output', 'zarr group',
                'from=rsf', 'to=zarr', str(cube), str(held))
        check((held / 'vx' / 'zarr.json').exists(),
              'the refusal did not leave the group alone')

        ## the full exit chain in miniature: segy -> rsf -> zarr ->
        ## rsf -> segy, byte-identical at the end.
        line = tmp / 'line.sgy'
        table = segy._minimal_headers(4, 6, 2000, delrt=0)
        segy.write(line, np.linspace(-1, 1, 24,
                                     dtype=np.float32).reshape(4, 6),
                   headers=table, reel={'hdt': 2000, 'lino': 3})
        r1, h1 = tmp / 's1.rsf', tmp / 's1h.rsf'
        ok('leg 1', 'from=segy', 'to=rsf', str(line), str(r1),
           f'hdr={h1}', 'pack=y', f'text={tmp / "t.txt"}')
        z1, zh1 = tmp / 's1.zarr', tmp / 's1h.zarr'
        ok('leg 2', 'from=rsf', 'to=zarr', str(r1), str(z1))
        ok('leg 2h', 'from=rsf', 'to=zarr', str(h1), str(zh1))
        r2b, h2b = tmp / 's2.rsf', tmp / 's2h.rsf'
        ok('leg 3', 'from=zarr', 'to=rsf', str(z1), str(r2b), 'pack=y')
        ok('leg 3h', 'from=zarr', 'to=rsf', str(zh1), str(h2b),
           'pack=y')
        end = tmp / 'end.sgy'
        ok('leg 4', 'from=rsf', 'to=segy', str(r2b), str(end),
           f'hdr={h2b}', f'text={tmp / "t.txt"}')
        check(end.read_bytes() == line.read_bytes(),
              'the four-leg chain is not byte-identical')

        ## a chunk never written reads as the fill value, as zarr has
        ## it: zarr-python leaves out a chunk of zeros and keeps one of
        ## negative zeros, and the store converts back bit for bit
        ## (spec, 2026-12-23; the reader refused it before, the
        ## 2026-09-26 review's F7). a group, and an attribute value
        ## that is not a string, are refusals by name rather than
        ## tracebacks (F8).
        sparse = tmp / 'sparse.rsf'
        svals = vals.copy()
        svals[0:2, 0:2, 0:2] = 0.0
        svals[0:2, 2:4, 0:2] = -0.0
        with rsf.create(sparse, axes, dtype='float32', pack=True) as w:
            w.array[:] = svals
        part = tmp / 'part.zarr'
        ok('rsf to zarr, chunked', 'from=rsf', 'to=zarr', 'chunk=2,2,2',
           str(sparse), str(part))
        pz = zarr.open_array(str(part), mode='r')
        check(pz.nchunks_initialized == pz.nchunks - 1,
              f'{pz.nchunks_initialized} of {pz.nchunks} chunks stored; '
              f'one, of zeros, should be left out')
        pr = tmp / 'part.rsf'
        ok('a chunk never written', 'from=zarr', 'to=rsf', str(part),
           str(pr), 'pack=y')
        check(pr.exists() and np.asarray(rsf.open(pr).array[:]).tobytes()
              == svals.tobytes(),
              'a store with a chunk left out did not come back bit for bit')

        ## a chunk lost after the store was finished (a partial copy, an
        ## object store's loss) is said on stderr against the count its
        ## writer stored, never read as zeros without a word (F7, the
        ## ultrareview of 2026-12-24); a chunk left out because it was
        ## all zeros is not. a warning, not a refusal: zarr-python drops
        ## a chunk another writer fills with zeros, and the count cannot
        ## tell the two apart.
        chunks = sorted(q for q in part.glob('c/**/*') if q.is_file())
        chunks[len(chunks) // 2].unlink()
        rc, err = run('from=zarr', 'to=rsf', str(part), str(tmp / 'lost.rsf'),
                      'pack=y')
        check(rc == 0 and f'1 of the {len(chunks)} chunks its writer stored '
              f'are not there, and read as zeros' in err,
              f'a chunk lost since: rc={rc}, stderr={err.strip()!r}')
        muted = tmp / 'muted.zarr'
        with zarr_store.create(muted, axes, dtype='float32',
                               chunks=(2, 2, 2)) as w:
            w.array[:] = vals
        za = zarr.open_array(str(muted), mode='r+')
        za[0:2, 0:2, 0:2] = 0.0
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter('always')
            fm = zarr_store.open(muted)
            mv = np.asarray(fm.array[:])
        want = vals.copy()
        want[0:2, 0:2, 0:2] = 0.0
        check(mv.tobytes() == want.tobytes() and len(said) == 1
              and 'filled them with zeros' in str(said[0].message),
              f'a store another writer zeroed a chunk of: {[str(x.message) for x in said]}')

        ## a store whose writer never closed (a run killed part way)
        ## keeps finished: false and is refused; so is one whose write
        ## raised. written whole, it reads. the state is not in the
        ## history, so a last line that ends in ' (unfinished)' is
        ## only a line (the ultrareview of 2026-12-24).
        died = tmp / 'died.zarr'
        w = zarr_store.create(died, axes, dtype='float32',
                              history='# spike 1.2 n1:5', chunks=(2, 2, 2))
        w.array[0:1] = vals[0:1]
        refuses('a run that died', f"didn't finish (its {zarr_store.PKG} "
                "attribute says finished: false), so samples it had not "
                "written yet would read as zeros", 'from=zarr', 'to=rsf', str(died),
                str(tmp / 'died.rsf'), 'pack=y')
        bare = tmp / 'bare.zarr'
        try:
            with zarr_store.create(bare, axes, dtype='float32'):
                raise RuntimeError('a write that fails')
        except RuntimeError:
            pass
        refuses('a write that raised', "didn't finish", 'from=zarr',
                'to=rsf', str(bare), str(tmp / 'bare.rsf'), 'pack=y')
        with zarr_store.create(bare, axes, dtype='float32') as w:
            w.array[:] = vals
        fb = zarr_store.open(bare)
        check(fb.history == [] and (np.asarray(fb.array[:]) == vals).all(),
              f'a store written whole after a failed write: {fb.history}')
        named = tmp / 'named.zarr'
        line = '# convert from=rsf to=zarr < shots (unfinished)'
        with zarr_store.create(named, axes, dtype='float32',
                               history=[line]) as w:
            w.array[:] = vals
        fn = zarr_store.open(named)
        check(fn.history == [line] and (np.asarray(fn.array[:]) == vals).all(),
              f'a finished store whose last line ends in (unfinished): '
              f'{fn.history}')
        grp = tmp / 'grp.zarr'
        zarr.create_group(str(grp), overwrite=True)
        refuses('a zarr group', 'not a zarr array',
                'from=zarr', 'to=rsf', str(grp), str(tmp / 'grp.rsf'),
                'pack=y')
        lst = tmp / 'lst.zarr'
        za = zarr.create_array(store=str(lst), shape=(3, 4), dtype='f4',
                               overwrite=True)
        za[:] = 1.0
        za.attrs[zarr_store.PKG] = {'store': 1,
                                    'axes': [{'d': '0.5', 'o': '0'}],
                                    'keys': {'tags': ['a', 'b']},
                                    'history': []}
        refuses('a list-valued key', 'not a string or a number',
                'from=zarr', 'to=rsf', str(lst), str(tmp / 'lst.rsf'),
                'pack=y')

        ## a version 1 store, as the old writer made it, holds its axis
        ## numbers as decimal strings and every key as a string, so each
        ## comes back quoted: it never recorded which were bare. a
        ## version 2 store as the rust spec's examples write one reads,
        ## a key that is a number bare. an integer past a signed 64-bit
        ## one is refused by name.
        time = {'label': 'Time', 'unit': 's'}
        made = [('old', {'store': 1, 'axes': [{'d': '0.004', 'o': '0', **time}],
                         'keys': {'z': '42', 'q': '42'}, 'history': []},
                 {'z': 'z="42"', 'q': 'q="42"'}),
                ('rust', {'store': 2, 'axes': [{'d': 0.004, 'o': 0, **time}],
                          'keys': {'fft1_n': 500, 'segy_lino': '41',
                                   'line': 7, 'scale': 2.0,
                                   'survey': '41'}, 'history': []},
                 {'fft1_n': 'fft1_n=500', 'segy_lino': 'segy_lino="41"',
                  'line': 'line=7', 'scale': 'scale=2.0',
                  'survey': 'survey="41"'})]
        for name, attr, want in made:
            zo, ro = tmp / f'{name}.zarr', tmp / f'{name}.rsf'
            za = zarr.create_array(store=str(zo), shape=(3, 4), dtype='f4',
                                   overwrite=True)
            za[:] = 1.0
            za.attrs[zarr_store.PKG] = attr
            ok(f'a store the {name} writer made', 'from=zarr', 'to=rsf',
               str(zo), str(ro), 'pack=y')
            lines = header_lines(ro) if ro.exists() else {}
            a1 = rsf.open(ro).axes[0] if ro.exists() else None
            check(all(lines.get(k) == v for k, v in want.items())
                  and a1 is not None and (a1.d, a1.o, a1.label, a1.unit)
                  == (0.004, 0.0, 'Time', 's'),
                  f'a store the {name} writer made: back as {lines}, {a1}')
        old = tmp / 'old_inf.zarr'
        za = zarr.create_array(store=str(old), shape=(3, 4), dtype='f4',
                               overwrite=True)
        za[:] = 1.0
        za.attrs[zarr_store.PKG] = {'store': 1,
                                    'axes': [{'d': 'inf', 'o': 'nan'},
                                             {'d': '1', 'o': '-inf'}]}
        fo = zarr_store.open(old)
        check(fo.axes[0].d == math.inf and math.isnan(fo.axes[0].o)
              and fo.axes[1].o == -math.inf,
              f'a version 1 store with inf and nan: {fo.axes}')
        za = zarr.create_array(store=str(lst), shape=(3, 4), dtype='f4',
                               overwrite=True)
        za[:] = 1.0
        za.attrs[zarr_store.PKG] = {'store': 1, 'keys': {'n': INT64_MAX + 1}}
        refuses('an integer past int64', 'past a signed 64-bit one',
                'from=zarr', 'to=rsf', str(lst), str(tmp / 'lst.rsf'),
                'pack=y')

    print(f'test_zarr: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
