#!/usr/bin/env python3
# the price of having two implementations of RSF, paid.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
the price of having two implementations of RSF, paid.

`src/libgb/` reads and writes the format in C; `python/gabbro/io/rsf.py`
does it again in Python so that array access is a memmap rather than a
round trip through a compiled extension. ADR 0009 records why. The
whole risk of that decision is drift, and this is what makes drift a
failed build instead of a silent disagreement.

Three directions, because a bug can hide in any of them:

  C writes    -> Python reads      values and metadata must agree
  Python writes -> C reads         the C tools must accept our output
  both read the same corpus        the two must agree with each other

And a fourth, optional, because two implementations by one pair of
hands agree about their shared assumptions as readily as about the
format:

  a third reader reads them too    an outside implementation agrees

The third reader is Ahmed Ahmed's `rsf_io.py`, written from the
published format description, audited and cleared 2026-09-24
(`docs/design/cwp-cteam-audit.md`, the `m8r_specfem2d/` section).
Behaviour only. Its own docstring traces its understanding of the
format to m8r's README, so it informs these tests and never
`docs/specs/rsf-v1.md`, whose prose stays empirically derived: PLAN
sect. 7.4 gate 10.

Generated files only by default, so this runs in CI. Point --corpus at
a directory of real files to include them; that half is local, since
the corpus is user data and is never committed (PLAN sect. 5.5).
--rsf-io is local in the same way and for the same reason: the module
lives outside this tree.

    tests/io/crosscheck.py --build build-make
    tests/io/crosscheck.py --rsf-io ~/CWP_CTEAM/m8r_specfem2d/m8r
'''
import argparse
import atexit
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tracemalloc
import warnings
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'crosscheck: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'python'))

import synth                                                  # noqa: E402

import numpy as np                                            # noqa: E402

import gabbro                                                 # noqa: E402
from gabbro.io import rsf                                     # noqa: E402
from gabbro.io import store                                   # noqa: E402

FORMATS = ['native_float', 'native_int', 'native_complex',
           'native_uchar', 'xdr_float', 'native_double', 'native_short']

fails = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(f'{name}: {detail}')
        print(f'  FAIL {name}: {detail}')


def same_num(a, b):
    '''equality that a tolerance test gets wrong three ways: nan
    compares false against itself, so a tolerance can never accept it;
    inf minus inf is nan, so a tolerance can never compare it; and
    |0 - (-0.0)| is 0 under every tolerance, so a lost sign passes.
    both implementations parse the same stored token, so the doubles
    must be identical, sign of zero included.'''
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b and math.copysign(1.0, a) == math.copysign(1.0, b)


def payload_ok(f):
    '''our python reader is lazy: open() parses the header and the
    binary is not touched until .array. a check that compares open()
    against another implementation's read() compares a header parse
    against a payload read, and calls a file readable that is not.'''
    try:
        f.array
        return True
    except Exception:
        return False


def run(build, tool, *args, stdin=None):
    exe = Path(build) / f'gb{tool}'
    p = subprocess.run([str(exe), *args], capture_output=True,
                       stdin=stdin, env={'GB_DATAPATH': GB_DATAPATH_DIR, 'PATH': '/usr/bin:/bin'})
    ## replace, not raise: a latin-1 label reaches gbin --json's output
    ## as one byte, and the verdict on that is a check, not a crash.
    return (p.returncode, p.stdout.decode(errors='replace'),
            p.stderr.decode(errors='replace'))


def sample(fmt, shape):
    '''values chosen so a byte-order or width mistake cannot survive.'''
    n = int(np.prod(shape))
    if fmt == 'native_int':
        return np.arange(-n // 2, n - n // 2, dtype='=i4').reshape(shape)
    if fmt == 'native_uchar':
        return (np.arange(n, dtype='=u1') * 7).reshape(shape)
    if fmt == 'native_short':
        return (np.arange(-n // 2, n - n // 2, dtype='=i2') * 1009).reshape(shape)
    if fmt == 'native_double':
        return (1505692800.0 + np.arange(n, dtype='=f8') * 1e-7).reshape(shape)
    if fmt == 'native_complex':
        re_ = np.arange(n, dtype='=f4') * 0.5
        im_ = np.arange(n, dtype='=f4') * -0.25
        return (re_ + 1j * im_).astype('=c8').reshape(shape)
    base = (np.arange(n, dtype='=f4') - n / 2) * 0.125
    return base.astype(rsf.DTYPES[fmt]).reshape(shape)


## ---- direction 1: the C tools write, python reads -----------------------

def zero_axis_written(build, work):
    '''an axis of zero samples is written, a file of no samples, as the
    C writer writes one (no_samples_read_empty): a table of no rows,
    which pickphase none=empty writes for a record with no event. each
    layout reads back, in python and C, as an empty array of its shape
    and type; a negative n is still refused.'''
    dp  = work / 'zero-dp'
    was = os.environ.get('GB_DATAPATH')
    os.environ['GB_DATAPATH'] = str(dp)
    try:
        for how, kw in (('packed', {'pack': True}), ('split', {}),
                        ('beside', {'binary': 'beside'})):
            path = work / f'zero_{how}.rsf'
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
                    with rsf.create(path, axes=[5, 0], data_format='native_double', **kw) as w:
                        w.array[:] = np.empty((0, 5))
                a   = rsf.open(path).array
                got = (a.shape, a.dtype.str)
            except Exception as exc:
                got = f'{type(exc).__name__}: {exc}'
            check(f'a {how} file of no samples is written and read back', got == ((0, 5), np.dtype('=f8').str),
                  str(got))
            rc, out_, err = run(build, 'in', '--json', str(path))
            check(f'C reads the {how} file of no samples', rc == 0
                  and json.loads(out_)['elements'] == 0, err.strip())
    finally:
        if was is None:
            os.environ.pop('GB_DATAPATH', None)
        else:
            os.environ['GB_DATAPATH'] = was
    try:
        rsf.create(work / 'zero.rsf', axes=[rsf.Axis(-1, 1.0, 0.0), 4], pack=True)
        check('[control] a negative n is refused', False, 'no error')
    except rsf.RsfError as exc:
        check('[control] a negative n is refused', 'zero samples or more' in str(exc), str(exc))


def failed_block_discarded(work):
    '''a `with rsf.create(...)` block that raises leaves no header and
    no binary behind, in each layout: a full-size file of zeros with a
    healthy header would read as data.'''
    dp  = work / 'discard-dp'
    was = os.environ.get('GB_DATAPATH')
    os.environ['GB_DATAPATH'] = str(dp)
    try:
        for how, kw in (('packed', {'pack': True}), ('split', {}),
                        ('beside', {'binary': 'beside'})):
            path = work / f'discard_{how}.rsf'
            made = []
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
                    with rsf.create(path, axes=[64, 32], **kw) as w:
                        made = [path] + ([w.binary] if w.binary else [])
                        w.array[:2] = 1.0
                        raise RuntimeError('the block failed')
            except RuntimeError:
                pass
            left = [str(q) for q in made if q.exists()]
            check(f'a failed {how} block leaves nothing behind',
                  len(made) >= 1 and not left, f'left {left}')
    finally:
        if was is None:
            os.environ.pop('GB_DATAPATH', None)
        else:
            os.environ['GB_DATAPATH'] = was


def create_onto_its_reader(work):
    '''a write onto a file a reader of this process still reads leaves
    the reader the bytes it opened (the outside review of 2026-12-01,
    issue #157): the writer emptied its target in place, so a reader
    opened on it read zeros where its values had been, and rewriting
    a file from its own reader wrote zeros. packed or split, the
    target is still written under its own name; a file nothing here
    reads is still emptied in place, the same file as before.'''
    from gabbro.io import store
    here = work / 'inplace'
    here.mkdir(exist_ok=True)

    def vals(path):
        return np.asarray(rsf.open(path).array).tolist()

    def write(path, v, **kw):
        with rsf.create(path, [len(v)], **kw) as w:
            w.array[:] = v

    for how, kw in (('packed', {'pack': True}), ('split', {})):
        p = here / f'ip_{how}.rsf'
        write(p, np.arange(1, 5), **kw)
        f = rsf.open(p)
        with rsf.create(p, f.axes, **kw) as w:
            w.array[:] = np.asarray(f.array) * 2
        check(f'a {how} file rewritten from its open reader holds what '
              f'the reader read', vals(p) == [2, 4, 6, 8], str(vals(p)))
        check(f'and the {how} reader still reads what it opened',
              np.asarray(f.array).tolist() == [1, 2, 3, 4])
        f.close()

        g = rsf.open(p)
        store.write(p, g, **kw)
        check(f'a {how} file written from its own store keeps its values',
              vals(p) == [2, 4, 6, 8], str(vals(p)))
        g.close()

        a = rsf.open(p).array
        write(p, np.full(4, 5.0), **kw)
        check(f'a map that outlives its {how} reader keeps its values',
              np.asarray(a).tolist() == [2, 4, 6, 8]
              and vals(p) == [5, 5, 5, 5], str(np.asarray(a)))
        del a

        on   = rsf.open(p).binary_path
        ino  = os.stat(on).st_ino
        write(p, np.full(4, 6.0), **kw)
        check(f'[control] a {how} file nothing here reads is written in '
              f'place, the same file', os.stat(on).st_ino == ino
              and vals(p) == [6, 6, 6, 6], str(vals(p)))

    ## a split file's header is read once, at open: a packed write over
    ## a header whose binary lies elsewhere takes nothing the reader
    ## still reads, and is written in place.
    s = here / 'ip_beside.rsf'
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
        write(s, np.arange(1, 4), binary='beside')
    k   = rsf.open(s)
    ino = os.stat(s).st_ino
    write(s, np.zeros(3), pack=True)
    check('[control] a header whose binary is elsewhere is rewritten in '
          'place', os.stat(s).st_ino == ino
          and np.asarray(k.array).tolist() == [1, 2, 3] and vals(s) == [0] * 3)
    k.close()


def packed_open_reads_the_header(work):
    '''opening a packed file reads its header and not its binary
    (review 2026-10-08: an 800 MB file took 789 MB to open), and the
    map it then gives holds the values written.'''
    path = work / 'big_packed.rsf'
    n1   = 1 << 23                  # [samples] 32 MiB of float32
    with rsf.create(path, axes=[n1], pack=True) as w:
        w.array[:] = 1.5
        w.array[-1] = 7.0
    tracemalloc.start()
    f = rsf.open(path)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    check('opening a 32 MiB packed file reads only its header',
          peak < 4 << 20, f'peak {peak} bytes')
    check('its map holds the values written',
          f.array[0] == 1.5 and f.array[-1] == 7.0,
          f'{f.array[0]}, {f.array[-1]}')
    f.close()


def array_protocol(work):
    '''np.asarray of a file is its read-only map; np.array(f,
    copy=True) and a new dtype give new, writable memory, and
    copy=False refuses a conversion (review 2026-10-08).'''
    path = work / 'protocol.rsf'
    with rsf.create(path, axes=[4, 2], pack=True) as w:
        w.array[:] = 2.0
    f = rsf.open(path)
    view = np.asarray(f)
    check('np.asarray gives the read-only map', not view.flags.writeable)
    a = np.array(f, copy=True)
    a *= 2
    check('np.array(copy=True) is writable and independent',
          a.flags.writeable and float(f.array[0, 0]) == 2.0
          and float(a[0, 0]) == 4.0)
    d = np.array(f, dtype='f8')
    check('a new dtype converts', d.dtype == np.float64 and d[0, 0] == 2.0)
    try:
        f.__array__(dtype='f8', copy=False)
        check('copy=False refuses a conversion', False, 'no error')
    except ValueError:
        check('copy=False refuses a conversion', True)
    f.close()


def no_samples_read_empty(build, work):
    '''a file whose axes hold no samples reads as an empty array of its
    shape and type (the outside review of 2026-12-01, issue #159), as
    the C tools read it: split with an empty binary, packed, and as a
    tool writes one. the map raised "cannot mmap an empty file". a
    binary holding bytes for no samples is still refused.'''
    here = work / 'nosamples'
    here.mkdir(exist_ok=True)
    z = here / 'z.rsf'
    z.write_bytes(b'n1=0 n2=3 esize=4 data_format="native_float" '
                  b'in="z.bin"\n')
    (here / 'z.bin').write_bytes(b'')
    zc = here / 'zc.rsf'
    zc.write_bytes(b'n1=4 n2=0 esize=8 data_format="native_complex" '
                   b'in="stdin"\n\n' + rsf.SEPARATOR)
    out = here / 'zw.rsf'
    rc, _o, err = run(build, 'window', str(z), str(out), 'pack=y')
    check('C reads a file of no samples and writes one', rc == 0, err.strip())
    for path, shape, dtype in ((z, (3, 0), '=f4'), (zc, (0, 4), '=c8'),
                               (out, (3, 0), '=f4')):
        try:
            a = rsf.open(path).array
            got = (a.shape, a.dtype.str, a.size)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(f'python reads {path.name} as an empty {shape} array',
              got == (shape, np.dtype(dtype).str, 0), str(got))
        rc, out_, err = run(build, 'in', '--json', str(path))
        check(f'C reads {path.name} as no samples',
              rc == 0 and json.loads(out_)['elements'] == 0, err.strip())
    (here / 'z.bin').write_bytes(bytes(4))
    try:
        rsf.open(z).array
        check('[control] a binary of 4 bytes for no samples is refused',
              False, 'read')
    except rsf.RsfError as exc:
        check('[control] a binary of 4 bytes for no samples is refused',
              'holds 4 bytes' in str(exc), str(exc))


def stdin_relative_in(work):
    '''a header read from stdin resolves a relative in= against the
    folder of the file redirected in, as the C reader does (the second
    audit, issue #129): the python-backed tools spooled stdin to a
    temporary folder and looked for the binary there. stdin_folder
    finds that folder, the reader takes it as base=, and spool_stdin
    joins the two. a packed stream and an absolute in= read as before;
    a pipe has no folder, and a relative in= on one is refused in one
    line. the spool runs in a python of its own, from a folder that
    does not hold the binary, so a binary found in the working folder
    cannot pass it.'''
    here = (work / 'stdin_in').resolve()
    sub, away = here / 'sub', here / 'away'
    sub.mkdir(parents=True)
    away.mkdir()
    vals = (np.arange(12, dtype='=f4') * 0.5).reshape(3, 4)
    xs   = np.array([0.0, 10.0, 25.0, 45.0], dtype='=f4')
    with rsf.create(sub / 'x.rsf', axes=[4], pack=True) as w:
        w.array[:] = xs
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
        with rsf.create(sub / 'b.rsf', axes=[rsf.Axis(4, 1.0, 0.0, 'x', 'm'), 3],
                        keys={'coord1': 'x.rsf'}, binary='beside') as w:
            w.array[:] = vals
    with rsf.create(sub / 'p.rsf', axes=[4, 3], pack=True) as w:
        w.array[:] = vals
    with rsf.create(sub / 's.rsf', axes=[4, 3]) as w:
        w.array[:] = vals

    def attempt(fn):
        try:
            return fn()
        except Exception as exc:
            return f'{type(exc).__name__}: {exc}'

    ## the helper: the real folder of a file, nothing for a pipe or a
    ## device
    with open(sub / 'b.rsf', 'rb') as fh:
        got = attempt(lambda: rsf.stdin_folder(fh.fileno()))
    want = Path(os.path.realpath(sub))
    check('stdin_folder of a file is its folder', got == want, f'{got} != {want}')
    r, w_ = os.pipe()
    got   = attempt(lambda: rsf.stdin_folder(r))
    os.close(r)
    os.close(w_)
    check('stdin_folder of a pipe is None (a pipe only)', got is None, str(got))
    fd  = os.open(os.devnull, os.O_RDONLY)
    got = attempt(lambda: rsf.stdin_folder(fd))
    os.close(fd)
    check('stdin_folder of a device is None', got is None, str(got))

    ## the reader: a header apart from its binary, as a spool is
    hdr = away / 'h.rsf'
    hdr.write_bytes((sub / 'b.rsf').read_bytes())
    got = attempt(lambda: np.asarray(rsf.open(hdr, base=sub).array).tolist())
    check('a header read with base= finds its relative in= there',
          got == vals.tolist(), str(got))
    got = attempt(lambda: rsf.open(hdr, base=sub).coords[0].tolist())
    check('and its relative coord1= there', got == xs.tolist(), str(got))
    got = attempt(lambda: rsf.open(hdr).array)
    check('[control] without base= the header looks in its own folder, '
          'which does not hold the binary',
          isinstance(got, str) and 'No such file' in got, str(got)[:200])
    got = attempt(lambda: str(rsf.open(sub / 'b.rsf').binary_path))
    check('[control] a named header finds its binary beside it, as before',
          got == str(sub / 'b.rsf@'), str(got))

    ## the spool, in a python of its own with stdin redirected or piped
    code = ('import tempfile\n'
            'import numpy as np\n'
            'from gabbro.io import rsf\n'
            'with tempfile.TemporaryDirectory() as t:\n'
            '    try:\n'
            '        print(np.asarray(rsf.spool_stdin(t).array).tolist())\n'
            '    except rsf.RsfError as e:\n'
            '        print(f"RsfError: {e}")\n')
    env = dict(os.environ, PYTHONPATH=str(HERE.parent.parent / 'python'))

    def spooled(name, pipe):
        src = sub / name
        cmd = [sys.executable, '-B', '-c', code]
        if pipe:
            p = subprocess.run(cmd, input=src.read_bytes(), capture_output=True,
                               cwd=away, env=env)
        else:
            with open(src, 'rb') as fh:
                p = subprocess.run(cmd, stdin=fh, capture_output=True, cwd=away,
                                   env=env)
        said = p.stdout.decode(errors='replace').strip()
        return said or p.stderr.decode(errors='replace').strip()[-300:]

    want = str(vals.tolist())
    got  = spooled('b.rsf', False)
    check('spool_stdin reads a file redirected in whose in= is relative, '
          'from another folder', got == want, got)
    for name, how in (('p.rsf', 'a packed file'), ('s.rsf', 'a file whose in= is absolute')):
        got = spooled(name, False)
        check(f'[control] spool_stdin reads {how} redirected in', got == want, got)
        got = spooled(name, True)
        check(f'[control] spool_stdin reads {how} on a pipe (a pipe only)',
              got == want, got)
    got = spooled('b.rsf', True)
    check('a relative in= on a pipe is refused in one line that names it '
          '(a pipe only)', got.startswith('RsfError: stdin: in="b.rsf@" is '
                                          'relative') and '\n' not in got, got)


def c_writes_python_reads(build, work):
    '''gbdd converts a file we hand it; python must see the same values.'''
    src = work / 'seed.rsf'
    vals = sample('native_float', (4, 3))
    with rsf.create(src, axes=[rsf.Axis(3, 0.004, -0.5, 'Time', 's'),
                               rsf.Axis(4, 25.0, 100.0, 'Offset', 'm')]) as w:
        w.array[:] = vals

    for fmt in FORMATS:
        out = work / f'c_{fmt}.rsf'
        rc, _o, err = run(build, 'dd', f'data_format={fmt}', str(src), str(out))
        if rc != 0:
            check(f'C writes {fmt}', False, err.strip())
            continue
        f = gabbro.open(out)
        check(f'C writes {fmt}: format', f.data_format == fmt,
              f'got {f.data_format}')
        check(f'C writes {fmt}: shape', f.shape == (4, 3), f'got {f.shape}')
        ## uchar clamps and int truncates, so compare through the same
        ## conversion the tool documents rather than against the source.
        want = vals.astype(rsf.DTYPES[fmt].newbyteorder('='))
        if fmt == 'native_uchar':
            want = np.clip(vals, 0, 255).astype('=u1')
        got = np.asarray(f.array).astype(want.dtype)
        check(f'C writes {fmt}: values', np.array_equal(got, want),
              f'{got.ravel()[:4]} vs {want.ravel()[:4]}')
        ## axis metadata must survive the trip
        check(f'C writes {fmt}: axis 1', f.axes[0].n == 3 and
              abs(f.axes[0].d - 0.004) < 1e-9 and f.axes[0].label == 'Time',
              str(f.axes[0]))


## ---- direction 2: python writes, the C tools read -----------------------

def python_writes_c_reads(build, work):
    '''our header must be one the C reader accepts, and gbattr's
    statistics must match what numpy computes over the same values.'''
    for fmt in ['native_float', 'native_int', 'native_complex',
                'native_double', 'native_short']:
        path = work / f'py_{fmt}.rsf'
        vals = sample(fmt, (5, 4))
        with rsf.create(path, axes=[rsf.Axis(4, 0.5, -1.0, 'a', 'm'),
                                    rsf.Axis(5, 2.0, 0.0, 'b', 'km')],
                        data_format=fmt) as w:
            w.array[:] = vals

        rc, out, err = run(build, 'in', '--json', str(path))
        check(f'python writes {fmt}: C accepts it', rc == 0, err.strip())
        if rc != 0:
            continue
        meta = json.loads(out)
        check(f'python writes {fmt}: C agrees on format',
              meta['data_format'] == fmt, meta['data_format'])
        check(f'python writes {fmt}: C agrees on element count',
              meta['elements'] == 20, str(meta['elements']))
        check(f'python writes {fmt}: C agrees on axis 1',
              meta['axes'][0]['n'] == 4 and meta['axes'][0]['label'] == 'a',
              str(meta['axes'][0]))

        rc, out, err = run(build, 'attr', 'want=total', str(path))
        check(f'python writes {fmt}: C counts the elements',
              rc == 0 and out.strip() == '20', out.strip() or err.strip())

        if fmt != 'native_complex':
            rc, out, _e = run(build, 'attr', 'want=mean', str(path))
            want = float(np.asarray(vals, dtype='f8').mean())
            got  = float(out.strip())
            check(f'python writes {fmt}: C agrees on the mean',
                  abs(got - want) <= 1e-5 * max(1.0, abs(want)),
                  f'{got} vs {want}')

        ## dd passes values through a double, so a double copy is exact.
        if fmt == 'native_double':
            again = work / 'py_double_again.rsf'
            rc, _o, err = run(build, 'dd', 'data_format=native_double',
                              str(path), str(again))
            check('C copies native_double exactly', rc == 0 and
                  np.array_equal(np.asarray(gabbro.open(again).array), vals),
                  err.strip())


## ---- quotes, backslashes and one line -------------------------------------

def quotes_and_one_line(build, work):
    '''what the reference reader takes, black-box (rsf-v1.md, escapes):
    a plain value is written verbatim by both writers, a tool refuses a
    value it would read otherwise, a history line carries no double
    quote, and a value with a newline is refused before anything is
    written, which the python writer once wrote raw.'''
    path = work / 'q_plain.rsf'
    with rsf.create(path, axes=[rsf.Axis(4, 1.0, 0.0, '\\gamma', 'it\'s')],
                    keys={'where': 'C:\\data\\a'},
                    history='# probe 0.0.0 t:5" < x"y.rsf', pack=True) as w:
        w.array[:] = 0
    text = path.read_bytes().split(rsf.SEPARATOR)[0].decode()
    check('python writes a plain value verbatim',
          'label1="\\gamma"' in text and 'unit1="it\'s"' in text and
          'where="C:\\data\\a"' in text, text)
    check('python writes a history quote as a single quote',
          "# probe 0.0.0 t:5' < x'y.rsf" in text, text)
    rc, out, err = run(build, 'in', '--json', str(path))
    check('C reads the plain values alike',
          rc == 0 and json.loads(out)['axes'][0]['label'] == '\\gamma',
          err.strip() or out)

    for keys, axis in (({'title': 'a\nn1=1'}, rsf.Axis(4)),
                       ({}, rsf.Axis(4, label='a\nb'))):
        bad = work / 'q_newline.rsf'
        try:
            rsf.create(bad, axes=[axis], keys=keys, pack=True)
            refused = False
        except rsf.RsfError:
            refused = True
        check('python refuses a newline in a value, writing nothing',
              refused and not bad.exists(), str(keys or axis))

    for val in ('5" casing', 'a\\', 'a\\\\b'):
        rc, _o, err = run(build, 'put', f'label1={val}', '-i', str(path),
                          '-o', str(work / 'q_put.rsf'), 'pack=y')
        check(f'a tool refuses label1={val!r}',
              rc != 0 and 'double quote' in err, err.strip())

    ## a value an older writer escaped is still read, and carried.
    old = work / 'q_old.rsf'
    old.write_bytes(b'n1=4 esize=4 data_format="native_float" in="stdin"\n'
                    b'label1="5\\" casing"\n' + rsf.SEPARATOR + bytes(16))
    rc, _o, err = run(build, 'put', 'title=x', '-i', str(old),
                      '-o', str(work / 'q_carried.rsf'), 'pack=y')
    check('an escaped quote from an older file reads and carries',
          rc == 0 and rsf.open(work / 'q_carried.rsf').axes[0].label ==
          '5" casing', err.strip())


## ---- a key is a key, and a binary is never written through a link -------

def keys_are_keys(build, work):
    '''a key the reader would not bind as that one key is refused by
    both writers before anything is written (outside review
    2026-12-01): with a newline, a blank, a quote or a leading digit
    in it the line binds something else, and put given the name
    "x<newline>n2" with the value 9 wrote n2=9 into the header.'''
    here = work / 'guards'
    here.mkdir(exist_ok=True)
    src = here / 'k_src.rsf'
    with rsf.create(src, axes=[4], pack=True) as w:
        w.array[:] = 0
    for bad in ('x\nn2', 'foo n2', 'a"b', '1x'):
        out = here / 'k_put.rsf'
        rc, _o, err = run(build, 'put', f'--{bad}=9', '-i', str(src),
                          '-o', str(out), 'pack=y')
        check(f'put refuses the name {bad!r}, writing nothing',
              rc != 0 and 'parameter name' in err and not out.exists(),
              err.strip())
        py = here / 'k_py.rsf'
        try:
            rsf.create(py, axes=[4], keys={bad: 9}, pack=True)
            refused = False
        except rsf.RsfError:
            refused = True
        check(f'python refuses the key {bad!r}, writing nothing',
              refused and not py.exists())
    out = here / 'k_kept.rsf'
    rc, _o, err = run(build, 'put', '--note=kept', '-i', str(src),
                      '-o', str(out), 'pack=y')
    text = out.read_bytes().split(rsf.SEPARATOR)[0].decode() if rc == 0 else ''
    check('put still writes a name that is a key',
          rc == 0 and 'note="kept"' in text, err.strip() or text)


def an_axis_key_in_keys(work):
    '''an axis key given in keys= of rsf.create (issue #441) is not
    written beside the line of axes=, which won without a word: one
    warning names each such key, the value given and the value
    written, and the header holds each axis key once. a label<i> of an
    axis that has none and a key of an axis the file does not have
    are free keys as before. [control] a call with no axis key in
    keys= warns of nothing and writes the bytes it always wrote.'''
    here = work / 'axiskeys'
    here.mkdir(exist_ok=True)

    def made(name, axes, keys):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            with rsf.create(here / name, axes, keys=keys, pack=True) as w:
                w.array[...] = 0
        text = (here / name).read_bytes().split(b'\n' + rsf.SEPARATOR)[0].decode()
        return [str(c.message) for c in caught], text.split('\n')

    said, lines = made('issue.rsf', (500,), {'d1': 0.004, 'o1': 0.5,
                                             'label1': 'time', 'n1': 7})
    pairs = [('d1=0.004', 'd1=1'), ('o1=0.5', 'o1=0'), ('n1=7', 'n1=500')]
    ## a warning begins with the file's path, which may hold any word, so
    ## a key it must not name is looked for past the path
    check('d1, o1 and n1 in keys=: one warning names each, the value '
          'given and the value written',
          len(said) == 1 and '\n' not in said[0]
          and 'label1' not in said[0].removeprefix(f"{here / 'issue.rsf'}: ")
          and said[0].startswith(f"{here / 'issue.rsf'}: keys= gives ")
          and all(g in said[0].split('so the header has')[0]
                  and w in said[0].split('so the header has')[-1]
                  for g, w in pairs), str(said))
    check('d1, o1 and n1 in keys=: the header holds each once, and the '
          'label of an axis that has none is kept',
          lines == ['label1="time"', 'n1=500', 'd1=1', 'o1=0', 'esize=4',
                    'data_format="native_float"', 'in="stdin"', ''],
          str(lines))
    got = rsf.open(here / 'issue.rsf').axes[0]
    check('d1, o1 and n1 in keys=: the file reads as its axes= said',
          got == rsf.Axis(n=500, d=1.0, o=0.0, label='time'), str(got))

    axes = [rsf.Axis(n=4, d=0.004, o=0.5, label='Time', unit='s'), 3]
    said, lines = made('label.rsf', axes, {'label1': 'Depth', 'unit2': 'm',
                                           'unit1': 's', 'd1': '4e-3'})
    check('a label1 the axis sets too: warned of, and written once; a '
          'unit1 and a d1 that say what the axis says: not a word, and '
          'written once',
          len(said) == 1 and 'label1="Depth"' in said[0]
          and 'label1="Time"' in said[0]
          and 'unit1=' not in said[0].removeprefix(f"{here / 'label.rsf'}: ")
          and 'd1=' not in said[0].removeprefix(f"{here / 'label.rsf'}: ")
          and lines == ['unit2="m"', 'n1=4', 'd1=0.004', 'o1=0.5',
                        'label1="Time"', 'unit1="s"', 'n2=3', 'd2=1', 'o2=0',
                        'esize=4', 'data_format="native_float"',
                        'in="stdin"', ''], f'{said} | {lines}')

    ## the bytes below are the header the writer wrote before #441
    want = ('shot=7\nvertical="depth"\nd7=2.5\nlabel2="Trace"\nn1=4\n'
            'd1=0.004\no1=0.5\nlabel1="Time"\nunit1="s"\nn2=3\nd2=1\no2=0\n'
            'esize=4\ndata_format="native_float"\nin="stdin"\n')
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        try:
            with rsf.create(here / 'free.rsf', axes, pack=True,
                            keys={'shot': 7, 'vertical': 'depth', 'd7': 2.5,
                                  'label2': 'Trace'}) as w:
                w.array[...] = 0
            quiet = True
        except UserWarning as exc:
            quiet = str(exc)
    text = (here / 'free.rsf').read_bytes().split(b'\n' + rsf.SEPARATOR)[0]
    text = text.decode()
    check('[control] no axis key in keys= (a free key, a d7 of a file of '
          'two axes, a label2 its axis has none of): no warning with '
          'warnings as errors, and the header byte for byte as before',
          quiet is True and text == want, f'{quiet} | {text!r}')


## ---- a key carried from a header keeps the form it was read in ---------

CARRIED = ['z=42', 'w=abc', 'q="42"', 's="two words"',
           'big=123456789012345678901234567890', 'h=0.50', 'z7=007']


def _carried_lines(path, keys):
    '''the last line binding each of keys in the header at path, in
    the order of keys, None for one it does not bind.'''
    text = path.read_bytes().split(rsf.SEPARATOR)[0].decode(errors='replace')
    got  = {}
    for line in text.splitlines():
        k = line.split('=', 1)[0]
        if '=' in line and k in keys:
            got[k] = line
    return [got.get(k) for k in keys]


def keys_carried_as_read(build, work):
    '''a key RsfFile.header read and rsf.create or store.write carries
    is written as it was read (issue #708): bare bare, quoted quoted,
    every character the same, as a C tool copies it, and again after a
    second trip; header[key] is still a str of its text, which compares
    and parses as before. [control] a str the caller builds is quoted
    and a number is written as its shortest decimal, as before.'''
    here = work / 'carried'
    here.mkdir(exist_ok=True)
    src  = here / 'in.rsf'
    src.write_bytes(('\n'.join(CARRIED) + '\nn1=4\nesize=4\n'
                     'data_format="native_float"\nin="stdin"\n\n').encode()
                    + rsf.SEPARATOR + bytes(16))
    keys = [c.split('=', 1)[0] for c in CARRIED]
    f    = rsf.open(src)
    hdr  = [f.header[k] for k in keys]
    check('RsfFile.header gives each value as a str of its text',
          all(isinstance(v, str) for v in hdr)
          and hdr == [c.split('=', 1)[1].strip('"') for c in CARRIED]
          and int(f.header['z']) == 42 and float(f.header['h']) == 0.5
          and {'42': 'found'}.get(f.header['z']) == 'found', str(hdr))

    with rsf.create(here / 'py.rsf', f.axes, pack=True,
                    keys={k: f.header[k] for k in keys}) as w:
        w.array[:] = f.array
    got = _carried_lines(here / 'py.rsf', keys)
    check('rsf.create writes each key carried from RsfFile.header as it '
          'was read', got == CARRIED, str(got))
    g = rsf.open(here / 'py.rsf')
    with rsf.create(here / 'py2.rsf', g.axes, pack=True,
                    keys={k: g.header[k] for k in keys}) as w:
        w.array[:] = 0
    got = _carried_lines(here / 'py2.rsf', keys)
    check('and again from the file it wrote', got == CARRIED, str(got))
    store.write(here / 'st.rsf', f, pack=True)
    got = _carried_lines(here / 'st.rsf', keys)
    check('store.write of an open file writes each key as it was read',
          got == CARRIED, str(got))
    rc, _o, err = run(build, 'cp', str(src), str(here / 'c.rsf'))
    got = _carried_lines(here / 'c.rsf', keys) if rc == 0 else []
    check('a C tool copies the same lines as python carries',
          got == CARRIED, err.strip() or str(got))

    with rsf.create(here / 'built.rsf', [4], pack=True,
                    keys={'z': '42', 'w': 'abc', 'h': 0.5, 'n': 7,
                          'big': 10 ** 30}) as w:
        w.array[:] = 0
    got = _carried_lines(here / 'built.rsf', ['z', 'w', 'h', 'n', 'big'])
    check('[control] a str the caller builds is quoted, a number written '
          'as its shortest decimal',
          got == ['z="42"', 'w="abc"', 'h=0.5', 'n=7',
                  'big=1000000000000000000000000000000'], str(got))


def never_through_a_link(build, work):
    '''a binary is created by its own name and never through a
    symbolic link, by either writer (outside review 2026-12-01): the
    mirror's path can be told in advance, so a link planted at it
    under a root someone else can write to had its target
    overwritten. the link is refused by name, what it points at is
    untouched, no header is left, and the same holds for a link in
    place of one of the mirror's directories.'''
    from gabbro import datapath
    here = (work / 'guards').resolve()
    here.mkdir(exist_ok=True)
    dp   = here / 'dp'
    was  = os.environ.get('GB_DATAPATH')
    os.environ['GB_DATAPATH'] = str(dp)

    def write(who, hdr):
        '''(refused, message) of one split write by C or by python.'''
        if who == 'C':
            p = subprocess.run([str(Path(build) / 'gbspike'), 'n1=4',
                                f'out={hdr}'], capture_output=True,
                               env={'GB_DATAPATH': str(dp),
                                    'PATH': '/usr/bin:/bin'})
            return p.returncode != 0, p.stderr.decode(errors='replace')
        try:
            with rsf.create(hdr, axes=[4]) as w:
                w.array[:] = 1.0
            return False, ''
        except rsf.RsfError as exc:
            return True, str(exc)

    try:
        for who in ('C', 'python'):
            victim = here / f'victim_{who}.txt'
            victim.write_text('precious\n')
            hdr    = here / f'link_{who}.rsf'
            binary, _note = datapath.mirror(hdr, dp)
            binary.symlink_to(victim)
            refused, msg = write(who, hdr)
            check(f'{who}: a link planted at the binary is refused, by name',
                  refused and 'is a symbolic link' in msg
                  and str(binary) in msg, msg.strip())
            check(f'{who}: what the link points at is untouched, and no '
                  f'header is left',
                  victim.read_text() == 'precious\n' and not hdr.exists()
                  and binary.is_symlink())
            binary.unlink()

            sub  = here / f'sub_{who}'
            away = here / f'away_{who}'
            sub.mkdir()
            away.mkdir()
            mdir = datapath.mirror(sub / 'u.rsf', dp)[0].parent
            mdir.rmdir()
            mdir.symlink_to(away)
            refused, msg = write(who, sub / 'u.rsf')
            check(f'{who}: a link in place of a directory of the mirror is '
                  f'refused',
                  refused and 'under GB_DATAPATH is a symbolic link' in msg
                  and not any(away.iterdir())
                  and not (sub / 'u.rsf').exists(), msg.strip())
            mdir.unlink()

            ## and an ordinary split write is as it was, twice over:
            ## the second finds the first's binary and replaces it.
            hdr = here / f'plain_{who}.rsf'
            first  = write(who, hdr)
            second = write(who, hdr)
            check(f'{who}: an ordinary split write, and a second over it, '
                  f'are as before',
                  not first[0] and not second[0]
                  and float(np.asarray(rsf.open(hdr).array).sum()) == 4.0,
                  first[1] + second[1])
    finally:
        if was is None:
            os.environ.pop('GB_DATAPATH', None)
        else:
            os.environ['GB_DATAPATH'] = was


## ---- a terminal gets the header alone -----------------------------------

def terminal_gets_the_header_alone(build, work):
    '''an output that is a terminal keeps no binary, by either writer
    (issue #266): a terminal cannot hold it as data. each writes its
    header text alone, with no blank line, separator or binary after
    it, holds the binary back and hands its caller the count, which
    the C tool prints in one line and the python writer warns of and
    keeps in .held; the two texts end alike. the python writer makes
    no binary under GB_DATAPATH for it, and a block that fails leaves
    the device where it was. the terminal is a pseudo-terminal that
    passes bytes as they are; the C tool has it for its standard
    output, and python is given its name, as out=/dev/stdout gives it
    at a prompt.'''
    import select
    try:
        import termios
        m, sl = os.openpty()
    except (ImportError, AttributeError, OSError):
        print('  no pseudo-terminal here; the terminal checks are skipped')
        return
    attr = termios.tcgetattr(sl)
    attr[1] &= ~termios.OPOST
    termios.tcsetattr(sl, termios.TCSANOW, attr)
    name = os.ttyname(sl)

    def received():
        got = b''
        while select.select([m], [], [], 0.2)[0]:
            try:
                chunk = os.read(m, 65536)
            except OSError:
                break
            if not chunk:
                break
            got += chunk
        return got

    def under_datapath():
        return sorted(str(q) for q in Path(GB_DATAPATH_DIR).rglob('*'))

    try:
        p   = subprocess.run([str(Path(build) / 'gbspike'), 'n1=6'],
                             stdin=subprocess.DEVNULL, stdout=sl,
                             stderr=subprocess.PIPE,
                             env={'GB_DATAPATH': GB_DATAPATH_DIR,
                                  'PATH': '/usr/bin:/bin'})
        c   = received()
        err = p.stderr.decode(errors='replace')
        tail = b'esize=4\ndata_format="native_float"\nin="stdin"\n'
        check('C: a terminal gets the header text alone, exit 0',
              p.returncode == 0 and c.startswith(b'# spike ')
              and c.endswith(b'n1=6\nd1=0.004\no1=0\nlabel1="Time"\n'
                             b'unit1="s"\n' + tail), repr(c))
        check('C: the tool counts the 24 bytes held back in one line',
              err.count('\n') == 1 and err.startswith(
                  'spike: the output is a terminal, so the header alone is '
                  'written and 24 bytes of binary are held back'), err)

        before = under_datapath()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            with rsf.create(name, axes=[rsf.Axis(6, 0.004, 0.0, 'Time', 's')],
                            history='# spike') as w:
                w.array[:] = 1.0
                held = getattr(w, 'held', None)
        py  = received()
        msg = [str(x.message) for x in caught
               if issubclass(x.category, rsf.RsfLayoutWarning)]
        check('python: a terminal gets the header text alone',
              py == b'# spike\nn1=6\nd1=0.004\no1=0\nlabel1="Time"\n'
              b'unit1="s"\n' + tail, repr(py))
        check('python: the writer counts the 24 bytes held back, and '
              'warns once', held == 24 and len(msg) == 1
              and 'is a terminal' in msg[0] and '24 bytes of binary are '
              'held back' in msg[0], repr((held, msg)))
        check('python: no binary is made under GB_DATAPATH for a terminal',
              under_datapath() == before, repr(under_datapath()))
        check('the two writers end the text alike: no blank line, no '
              'separator, no binary',
              c.split(b'\n', 1)[1] == py.split(b'\n', 1)[1],
              repr((c, py)))

        left = ''
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                with rsf.create(name, axes=[6], pack=True) as w:
                    raise KeyError('a block that fails')
        except KeyError:
            pass
        except OSError as exc:
            left = f'the writer went on to: {exc}'
        received()
        check('python: a block that fails leaves the terminal in place, '
              'and asks nothing more of it',
              os.path.exists(name) and not left, left)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            with rsf.create(work / 'not_a_tty.rsf', axes=[6], pack=True) as w:
                w.array[:] = 1.0
                held = getattr(w, 'held', None)
        back = rsf.open(work / 'not_a_tty.rsf')
        check('[control] a file is written whole, with nothing held back '
              'and no warning',
              held == 0 and not caught
              and float(np.asarray(back.array).sum()) == 6.0,
              repr((held, caught)))
        back.close()
    finally:
        os.close(sl)
        os.close(m)


## ---- a device or a named pipe is packed, and left where it is -----------

def a_device_is_packed_and_kept(build, work):
    '''a device that is no terminal, or a named pipe, given as the
    output (out=/dev/null) has no place for a binary of its own and is
    not the writer's to remove (part of issue #266). both writers pack
    it, whatever the layout asked for, with the same bytes after the C
    tool's stamp line, and neither leaves a binary under GB_DATAPATH
    for a header that was never kept; a python block that fails leaves
    the node where it is, and a link that names it, as the C writer's
    discard does (test_file.c holds that one). the node tested is a
    named pipe this run makes; /dev/null is only ever written to.'''
    import select
    import stat
    here = (work / 'devices').resolve()
    here.mkdir(exist_ok=True)
    dp   = here / 'dp'
    fifo = here / 'pipe.rsf'
    try:
        os.mkfifo(fifo)
        rd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    except (AttributeError, OSError):
        print('  no named pipe here; the device checks are skipped')
        return
    was = os.environ.get('GB_DATAPATH')
    os.environ['GB_DATAPATH'] = str(dp)
    env = {'GB_DATAPATH': str(dp), 'PATH': '/usr/bin:/bin'}

    def received():
        got = b''
        while select.select([rd], [], [], 0.2)[0]:
            try:
                chunk = os.read(rd, 65536)
            except OSError:
                break
            if not chunk:
                break
            got += chunk
        return got

    def mirrored():
        return sorted(str(q) for q in dp.rglob('*') if not q.is_dir())

    def is_pipe():
        try:
            return stat.S_ISFIFO(os.lstat(fifo).st_mode)
        except OSError:
            return False

    text = (b'n1=6\nd1=0.004\no1=0\nlabel1="Time"\nunit1="s"\nesize=4\n'
            b'data_format="native_float"\nin="stdin"\n')
    body = b'\n\x0c\x0c\x04' + np.ones(6, dtype='=f4').tobytes()
    axis = rsf.Axis(6, 0.004, 0.0, 'Time', 's')
    try:
        p = subprocess.run([str(Path(build) / 'gbspike'), 'n1=6', 'pack=n',
                            f'out={fifo}'], capture_output=True, env=env)
        c = received()
        check('C: a named pipe given as the output is packed, whatever '
              'pack= says', p.returncode == 0 and c.startswith(b'# spike ')
              and c.endswith(text + body), repr((p.stderr, c)))

        p = subprocess.run([str(Path(build) / 'gbspike'), 'n1=4', 'pack=n',
                            'out=/dev/null'], capture_output=True, env=env)
        check('C: /dev/null takes a split write packed, with no binary of '
              'its own', p.returncode == 0 and not p.stderr
              and not mirrored(), repr((p.stderr, mirrored())))

        py = said = b''
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                with rsf.create(fifo, axes=[axis]) as w:
                    w.array[:] = 1.0
            said = repr([str(x.message) for x in caught]).encode()
        except (OSError, rsf.RsfError) as exc:
            said = repr(exc).encode()
        py = received()
        check('python: a named pipe given as the path is packed, with the '
              'bytes the C writer gives it after its stamp line',
              py == text + body and py == c.split(b'\n', 1)[-1]
              and said == b'[]', repr((said, py)))
        check('python: no binary is made under GB_DATAPATH for a named '
              'pipe', not mirrored(), repr(mirrored()))

        ## binary='beside' is asked of the pipe and never of /dev/null:
        ## a writer that took it at its word would make /dev/null@
        for how, kw, out, what in (
                ('split', {}, '/dev/null', '/dev/null'),
                ('packed', {'pack': True}, '/dev/null', '/dev/null'),
                ('beside', {'binary': 'beside'}, fifo, 'a named pipe')):
            got = ''
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always')
                    with rsf.create(out, axes=[4], **kw) as w:
                        w.array[:] = 1.0
                        got = repr((w.binary, w.in_val, w.held,
                                    [str(x.message) for x in caught]))
            except (OSError, rsf.RsfError) as exc:
                got = repr(exc)
            received()
            left = mirrored() + [str(q) for q in here.glob('*@')]
            check(f'python: {what} takes a {how} write packed, with no '
                  f'binary of its own',
                  got == "(None, 'stdin', 0, [])" and not left,
                  repr((got, left)))
        try:
            with rsf.create(fifo, axes=[6]) as w:
                raise KeyError('a block that fails')
        except KeyError:
            pass
        received()
        check('python: a block that fails leaves the named pipe where it '
              'is, and no binary under GB_DATAPATH',
              is_pipe() and not mirrored(), repr((is_pipe(), mirrored())))

        ## a link that names the pipe is the caller's as the pipe is:
        ## the C writer removes only a file it made
        link = here / 'to_pipe.rsf'
        link.symlink_to(fifo)
        try:
            with rsf.create(link, axes=[6]) as w:
                raise KeyError('a block that fails')
        except KeyError:
            pass
        received()
        check('python: a block that fails leaves a link that names the '
              'pipe where it is, and the pipe',
              link.is_symlink() and is_pipe() and not mirrored(),
              repr((link.is_symlink(), is_pipe(), mirrored())))

        with rsf.create(here / 'a_file.rsf', axes=[axis]) as w:
            w.array[:] = 1.0
            binary = w.binary
        back = rsf.open(here / 'a_file.rsf')
        check('[control] a file by the same call is split, its binary in '
              'the mirror',
              binary is not None and str(binary) in mirrored()
              and float(np.asarray(back.array).sum()) == 6.0,
              repr((binary, mirrored())))
        back.close()
    finally:
        os.close(rd)
        if was is None:
            os.environ.pop('GB_DATAPATH', None)
        else:
            os.environ['GB_DATAPATH'] = was


## ---- a write that fails keeps what was there before it -------------------

def a_failed_write_keeps_what_was_there(build, work):
    '''a write that fails removes what it made and nothing else (part
    of issue #266): a header or a binary that was there before the run
    is emptied and keeps its name and its inode, a link to a file
    stays a link and the file it names is emptied, and a name the run
    made is gone, by the C writer (remove_output) and by the python
    writer alike, in each layout. the python writer unlinked all of
    them, and under a removed link it left the file the link names
    holding a healthy header. a link to nothing is a name that was
    there as well: the link stays and the file the write made through
    it is emptied, where both writers removed the link and left the
    file. a caller that kept w.array past the failed block still
    reads it.'''
    here = (work / 'kept').resolve()
    here.mkdir(exist_ok=True)
    was  = os.environ.get('GB_DATAPATH')
    ## a packed stream that ends 400000 samples early: the C tool has
    ## written rows, and so opened its binary, when the read fails
    short = (b'n1=1000\nn2=1000\nesize=4\ndata_format="native_float"\n'
             b'in="stdin"\n\n' + SEP + bytes(4 * 600000))

    def write(who, out, lay, kw, fail):
        if who == 'C':
            args = (['gbscale', 'dscale=2'] if fail else ['gbspike', 'n1=8'])
            p = subprocess.run([str(Path(build) / args[0]), *args[1:], lay,
                                f'out={out}'], capture_output=True,
                               input=short if fail else None,
                               env={'GB_DATAPATH': os.environ['GB_DATAPATH'],
                                    'PATH': '/usr/bin:/bin'})
            return p.returncode != 0
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
                with rsf.create(out, axes=[8], **kw) as w:
                    w.array[:2] = 1.0
                    if fail:
                        raise KeyError('a block that fails')
        except KeyError:
            return True
        return False

    def seen(d):
        '''every file and link under d: its name (dp/ before it in
        the mirror) to ("link" or its size, its inode).'''
        out = {}
        for q in d.rglob('*'):
            st = os.lstat(q)
            if q.is_dir() and not q.is_symlink():
                continue
            name = ('dp/' if (d / 'dp') in q.parents else '') + q.name
            out[name] = ('link' if q.is_symlink() else st.st_size, st.st_ino)
        return out

    try:
        for how, lay, kw, side in (
                ('packed', 'pack=y', {'pack': True}, None),
                ('split', 'pack=n', {}, 'dp/'),
                ('beside', 'binary=beside', {'binary': 'beside'}, '')):
            for who in ('C', 'python'):
                d = here / f'{how}_{who}'
                d.mkdir()
                os.environ['GB_DATAPATH'] = str(d / 'dp')
                write(who, d / 'there.rsf', lay, kw, False)
                write(who, d / 'target.rsf', lay, kw, False)
                (d / 'link.rsf').symlink_to('target.rsf')
                before = seen(d)
                failed = [write(who, d / n, lay, kw, True)
                          for n in ('there.rsf', 'link.rsf', 'new.rsf')]
                after = seen(d)
                want  = {'there.rsf': 0, 'target.rsf': 0, 'link.rsf': 'link'}
                if side is not None:
                    want[f'{side}there.rsf@']  = 0
                    want[f'{side}target.rsf@'] = 32
                check(f'{who}: a failed {how} write empties a file that was '
                      f'there and keeps its name, keeps a link and empties '
                      f'the file it names, and removes what it made',
                      all(failed) and set(before) == set(want)
                      and {k: v[0] for k, v in after.items()} == want
                      and all(after[k][1] == before[k][1] for k in want),
                      repr((failed, {k: v[0] for k, v in after.items()})))

                ## a link to nothing is a name that was there too: the
                ## link stays, and the file the write made through it
                ## is emptied. both writers counted the name as made,
                ## removed the link and left that file, python with a
                ## healthy header over zeros
                e = here / f'{how}_{who}_nothing'
                e.mkdir()
                os.environ['GB_DATAPATH'] = str(e / 'dp')
                (e / 'link.rsf').symlink_to('made.rsf')
                ino    = os.lstat(e / 'link.rsf').st_ino
                failed = write(who, e / 'link.rsf', lay, kw, True)
                left   = seen(e)
                check(f'{who}: a failed {how} write to a link to nothing '
                      f'keeps the link and empties the file it made '
                      f'through it',
                      failed and {k: v[0] for k, v in left.items()}
                      == {'link.rsf': 'link', 'made.rsf': 0}
                      and left['link.rsf'][1] == ino,
                      repr((failed, {k: v[0] for k, v in left.items()})))

        ## a link planted at the binary of a header that was there: the
        ## write is refused, and the header keeps its name, emptied
        from gabbro import datapath
        for who in ('C', 'python'):
            d = here / f'planted_{who}'
            d.mkdir()
            os.environ['GB_DATAPATH'] = str(d / 'dp')
            hdr = d / 'kept.rsf'
            write(who, hdr, 'pack=n', {}, False)
            ino    = os.stat(hdr).st_ino
            binary = datapath.mirror(hdr, d / 'dp')[0]
            binary.unlink()
            (d / 'victim.txt').write_text('precious\n')
            binary.symlink_to(d / 'victim.txt')
            try:
                refused = write(who, hdr, 'pack=n', {}, False)
            except rsf.RsfError:
                refused = True
            check(f'{who}: a write refused for a link at its binary keeps '
                  f'the header that was there, emptied',
                  refused and hdr.is_file() and os.stat(hdr).st_size == 0
                  and os.stat(hdr).st_ino == ino
                  and (d / 'victim.txt').read_text() == 'precious\n',
                  repr((refused, hdr.exists())))

        ## the caller keeps the array past the block: the file is
        ## emptied under its name all the same, and the array reads
        for how, kw in (('packed', {'pack': True}), ('split', {})):
            d = here / f'held_{how}'
            d.mkdir()
            os.environ['GB_DATAPATH'] = str(d / 'dp')
            write('python', d / 'there.rsf', '', kw, False)
            arr = None
            try:
                with rsf.create(d / 'there.rsf', axes=[8], **kw) as w:
                    arr    = w.array
                    arr[:] = 3.0
                    raise KeyError('a block that fails')
            except KeyError:
                pass
            left = {k: v[0] for k, v in seen(d).items()}
            want = {'there.rsf': 0}
            if how == 'split':
                want['dp/there.rsf@'] = 0
            check(f'python: a failed {how} block whose array the caller '
                  f'kept empties the file that was there, and the array '
                  f'still reads',
                  left == want and float(np.asarray(arr).sum()) == 24.0,
                  repr(left))
            del arr

            ## the same under a link to nothing: the link stays
            e = here / f'held_{how}_nothing'
            e.mkdir()
            os.environ['GB_DATAPATH'] = str(e / 'dp')
            (e / 'link.rsf').symlink_to('made.rsf')
            arr = None
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
                    with rsf.create(e / 'link.rsf', axes=[8], **kw) as w:
                        arr    = w.array
                        arr[:] = 3.0
                        raise KeyError('a block that fails')
            except KeyError:
                pass
            left = {k: v[0] for k, v in seen(e).items()}
            check(f'python: a failed {how} block to a link to nothing '
                  f'whose array the caller kept keeps the link and empties '
                  f'the file it made through it, and the array still reads',
                  left == {'link.rsf': 'link', 'made.rsf': 0}
                  and float(np.asarray(arr).sum()) == 24.0,
                  repr(left))
            del arr
    finally:
        if was is None:
            os.environ.pop('GB_DATAPATH', None)
        else:
            os.environ['GB_DATAPATH'] = was


## ---- neither writes an exponent -----------------------------------------

TOKEN = re.compile(r'^([dno]\d)=(\S+)$', re.M)


def _numeric_tokens(path):
    text = Path(path).read_bytes().split(b'\x0c\x0c\x04', 1)[0]
    return [v for _k, v in TOKEN.findall(text.decode('latin-1'))]


def _axis_tokens(path):
    '''the axis tokens by key, as the header spells them.'''
    text = Path(path).read_bytes().split(b'\x0c\x0c\x04', 1)[0]
    return dict(TOKEN.findall(text.decode('latin-1')))


def no_exponent_written(build, work):
    '''ADR 0006 as amended 2026-09-03: a tiny or huge value is written
    positionally by both writers, and read back exactly by both
    readers. exponent form is read from anyone and written by no one,
    and what a user types as 1e-3 lands in the header as 0.001.'''
    path = work / 'py_tiny.rsf'
    with rsf.create(path, axes=[rsf.Axis(3, 1e-7, 2.5e-5, 't', 's'),
                                rsf.Axis(2, 1.5e20, 512345.67, 'x', 'm')],
                    pack=True) as w:
        w.array[:] = 0.0
    toks = _numeric_tokens(path)
    check('python writes no exponent',
          toks and not any('e' in t for t in toks), repr(toks))
    check('python writes the digits',
          'd1=0.0000001' in path.read_text(errors='replace') and
          'o2=512345.67' in path.read_text(errors='replace'), repr(toks))
    rc, out, err = run(build, 'in', '--json', str(path))
    check('C reads the positional tokens exactly', rc == 0 and
          same_num(float(json.loads(out)['axes'][0]['d']), 1e-7) and
          same_num(float(json.loads(out)['axes'][1]['d']), 1.5e20),
          err.strip() or out)

    out = work / 'c_tiny.rsf'
    rc, _o, err = run(build, 'put', 'd1=1e-7', 'o1=2.5e-05', 'd2=1.5e+20',
                      'pack=y', str(path), str(out))
    check('C accepts exponent form on the command line', rc == 0, err.strip())
    if rc == 0:
        toks = _numeric_tokens(out)
        check('C writes no exponent',
              toks and not any('e' in t for t in toks), repr(toks))
        check('C converts what was typed',
              'd1=0.0000001' in out.read_text(errors='replace') and
              'o1=0.000025' in out.read_text(errors='replace') and
              'd2=150000000000000000000' in out.read_text(errors='replace'),
              repr(toks))
        f = gabbro.open(out)
        check('python reads the C tokens exactly',
              same_num(f.axes[0].d, 1e-7) and same_num(f.axes[1].d, 1.5e20),
              f'{f.axes[0].d} {f.axes[1].d}')

    rc, _o, err = run(build, 'window', 'n1=1e2', str(path), str(work / 'no.rsf'))
    check('an int parameter refuses 1e2',
          rc != 0 and 'digits only' in err, err.strip())

    ## above 2^53 both writers lay out the shortest digits that round
    ## trip and pad with zeros, never the exact binary expansion, so a
    ## token like 1e23 is the same bytes from either side.
    big = {'d1': 1e23, 'o1': 9007199254740993.0, 'd2': 1.2345678901234568e29,
           'o2': 12345678901234567.0}
    path = work / 'py_big.rsf'
    with rsf.create(path, axes=[rsf.Axis(3, big['d1'], big['o1'], 't', 's'),
                                rsf.Axis(2, big['d2'], big['o2'], 'x', 'm')],
                    pack=True) as w:
        w.array[:] = 0.0
    py_toks = _axis_tokens(path)
    out = work / 'c_big.rsf'
    rc, _o, err = run(build, 'put', 'd1=1e23', 'o1=9007199254740993.0',
                      'd2=1.2345678901234568e29', 'o2=12345678901234567.0',
                      'pack=y', str(path), str(out))
    check('C accepts the large tokens', rc == 0, err.strip())
    if rc == 0:
        c_toks = _axis_tokens(out)
        for key in big:
            check(f'both write {key} above 2^53 alike',
                  c_toks.get(key) == py_toks.get(key) and 'e' not in c_toks.get(key, 'e'),
                  f'C {c_toks.get(key)} vs py {py_toks.get(key)}')
            check(f'{key} above 2^53 reads back exactly',
                  same_num(float(c_toks.get(key, 'nan')), big[key]),
                  c_toks.get(key))


def integers_digit_for_digit(work):
    '''an integer is written as its digits whatever its integral type
    (the outside review of 2026-12-01, issue #158): a numpy integer
    went through a double, so a nanosecond epoch or a byte offset past
    2^53 lost its last digits. a key and an axis value read back as
    written; a python int, a float and a bool are written as before.'''
    ints = {'k_i64': np.int64(12345678901234567),
            'k_u64': np.uint64(2 ** 64 - 1),
            'k_min': np.int64(-2 ** 63),
            'k_260': np.int64(2 ** 60),
            'k_i32': np.int32(-7)}
    path = work / 'py_ints.rsf'
    with rsf.create(path, axes=[rsf.Axis(3, 1.0, np.int64(2 ** 55 + 1))],
                    keys=ints, pack=True) as w:
        w.array[:] = 0.0
    hdr = rsf.open(path).header
    for k, v in ints.items():
        check(f'a {type(v).__name__} {int(v)} is written digit for digit',
              rsf._fmt(v) == str(int(v)) and hdr.get(k) == str(int(v)),
              f'{rsf._fmt(v)}, read back {hdr.get(k)}')
    check('an axis origin of a numpy integer past 2^53 is its digits',
          _axis_tokens(path).get('o1') == str(2 ** 55 + 1),
          str(_axis_tokens(path).get('o1')))
    for v, want in ((12345678901234567, '12345678901234567'), (2.5, '2.5'),
                    (1e23, '100000000000000000000000'), (-0.0, '-0'),
                    (True, '1'), (np.bool_(False), '0'),
                    (np.float64(0.1), '0.1')):
        check(f'[control] {v!r} is written {want} as before',
              rsf._fmt(v) == want, rsf._fmt(v))


## ---- direction 3: both read the same file -------------------------------

def both_read(build, files):
    '''the load-bearing one. the two implementations must not disagree
    about a file neither of them wrote.'''
    for path in files:
        try:
            f = gabbro.open(path)
        except rsf.RsfError as exc:
            ## the C side is allowed to reject it too; disagreement is
            ## what matters, not rejection.
            rc, _o, _e = run(build, 'in', str(path))
            check(f'both reject {Path(path).name}', rc != 0, f'python: {exc}')
            continue

        rc, out, err = run(build, 'in', '--json', str(path))
        if rc != 0:
            check(f'both read {Path(path).name}', not payload_ok(f),
                  f'python read it, C did not: {err.strip()}')
            continue
        meta = json.loads(out)

        name = Path(path).name
        check(f'{name}: data_format', meta['data_format'] == f.data_format,
              f"C {meta['data_format']} vs py {f.data_format}")
        check(f'{name}: ndim', meta['ndim'] == f.ndim,
              f"C {meta['ndim']} vs py {f.ndim}")
        check(f'{name}: shape', tuple(a['n'] for a in meta['axes']) == f.rsf_shape,
              f"C {[a['n'] for a in meta['axes']]} vs py {list(f.rsf_shape)}")
        check(f'{name}: elements', meta['elements'] == f.size,
              f"C {meta['elements']} vs py {f.size}")
        for i, ax in enumerate(meta['axes']):
            pax = f.axes[i]
            if 'd' in ax:
                check(f'{name}: axis {i+1} d',
                      same_num(float(ax['d']), pax.d),
                      f"C {ax['d']} vs py {pax.d}")
            check(f'{name}: axis {i+1} label',
                  ax.get('label') == pax.label,
                  f"C {ax.get('label')!r} vs py {pax.label!r}")

        ## and the values themselves, via a statistic computed by each
        if f.data_format not in ('native_complex', 'ascii_float'):
            rc, out, _e = run(build, 'attr', 'want=mean', str(path))
            if rc == 0:
                want = float(np.asarray(f.array, dtype='f8').mean())
                got  = float(out.strip())
                ## a corpus file whose mean is nan is two implementations
                ## agreeing, not two disagreeing; nan != nan would call it
                ## a failure forever.
                agree = ((math.isnan(got) and math.isnan(want)) or
                         abs(got - want) <= 1e-4 * max(1.0, abs(want)))
                check(f'{name}: mean agrees', agree, f'C {got} vs py {want}')


## ---- headers no reader should act on ------------------------------------

## raw bytes, since neither writer would emit them: a negative n, an n
## that is not a count, a NUL byte inside a value. the C library refuses
## each at open, by name; python refuses at open or at the first payload
## read. what matters is that neither side reads a shape from them.
HOSTILE = {
    'neg_n.rsf':  b'n1=-20\nn2=6\nesize=4\ndata_format="native_float"\n',
    'n_abc.rsf':  b'n1=5abc\nn2=6\nesize=4\ndata_format="native_float"\n',
    'nul.rsf':    b'n1=3\x009\nn2=2\nesize=4\ndata_format="native_float"\n',
}


def write_hostile(outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    for name, text in HOSTILE.items():
        (outdir / name).write_bytes(text + b'in="stdin"\n\n\x0c\x0c\x04'
                                    + np.zeros(120, '<f4').tobytes())
    return sorted(HOSTILE)


def neither_reads(build, files):
    for path in files:
        name = Path(path).name
        rc, _o, err = run(build, 'in', str(path))
        check(f'{name}: C refuses it', rc != 0, 'C read it')
        check(f'{name}: C names the cause',
              'axis 1 has n=' in err or 'NUL byte' in err, err.strip())
        try:
            f = gabbro.open(path)
            check(f'{name}: python refuses it', not payload_ok(f),
                  'python read it')
        except Exception:
            check(f'{name}: python refuses it', True)


## ---- hostile headers: the two readers held to each other ----------------

F32X6 = np.arange(1, 7, dtype='<f4').tobytes()
BASE  = b'esize=4\ndata_format="native_float"\n'
SEP   = rsf.SEPARATOR
CAP   = rsf.HEADER_MAX


def _prose(nbytes, ch=b'x'):
    '''one history line of exactly nbytes, newline included.'''
    return b'# ' + ch * (nbytes - 3) + b'\n'


def hostile_cases():
    '''(name, header bytes, binary bytes, split, note): the headers of
    the 2026-09-26 review's table plus the first review's 4.9 python
    items. a note names why the C reader is known to differ on this
    build; such a case is reported, never failed, and reports again
    when the two agree so the note can be lifted.'''
    lines = b'n1=3\nn2=2\n'
    keys  = lines + BASE
    ## what a number is for d<i> and o<i> beyond the forms the spec
    ## shows is not ruled (rsf-v1.md says "a number" and no more): the
    ## readers differ on these tokens today, and each is reported
    ## here, never failed, until a ruling says which reader moves.
    unruled = ('what a number is for d<i> and o<i> waits for a ruling: '
               '%s')
    return [
        ('spaces around =',        b'n1 = 3\nn2 = 2\n' + BASE,          F32X6, False, None),
        ('last binding wins',      b'n1=5\nn2=2\nn1=3\n' + BASE,        F32X6, False, None),
        ('N1 is not n1',           b'N1=3\nn2=2\n' + BASE,              F32X6, False, None),
        ('n1=3.0',                 b'n1=3.0\nn2=2\n' + BASE,            F32X6, False, None),
        ('n1=0x3',                 b'n1=0x3\nn2=2\n' + BASE,            F32X6, False, None),
        ('n1=3e0',                 b'n1=3e0\nn2=2\n' + BASE,            F32X6, False, None),
        ('n1=+3',                  b'n1=+3\nn2=2\n' + BASE,             F32X6, False, None),
        ('n1=-0',                  b'n1=-0\nn2=2\n' + BASE,             F32X6, False, None),
        ('n1=-3',                  b'n1=-3\nn2=2\n' + BASE,             F32X6, False, None),
        ('n1=5abc',                b'n1=5abc\nn2=2\n' + BASE,           F32X6, False, None),
        ('n1=3000000000',          b'n1=3000000000\nn2=2\n' + BASE,     F32X6, False, None),
        ('n1=0000000000003',       b'n1=0000000000003\nn2=2\n' + BASE,  F32X6, False, None),
        ('n1 of 5000 zeros and 3', b'n1=' + b'0' * 5000 + b'3\nn2=2\n' + BASE, F32X6, False, None),
        ('n1=-00000000001',        b'n1=-00000000001\nn2=2\n' + BASE,   F32X6, False, None),
        ('d and o absent',         keys,                                  F32X6, False, None),
        ('d1=0.004 o2=-12.5',      lines + b'd1=0.004\no2=-12.5\n' + BASE, F32X6, False, None),
        ('d1=1e-05 o2=1.23457e+06', lines + b'd1=1e-05\no2=1.23457e+06\n' + BASE, F32X6, False, None),
        ('d1=1.4013e-45 o1=-0',    lines + b'd1=1.4013e-45\no1=-0\n' + BASE, F32X6, False, None),
        ('d1=+1.5 o1=1. d2=.5',    lines + b'd1=+1.5\no1=1.\nd2=.5\n' + BASE, F32X6, False, None),
        ('d1=inf o1=-inf d2=nan',  lines + b'd1=inf\no1=-inf\nd2=nan\n' + BASE, F32X6, False, None),
        ('d1=abc o2=4e-3s',        lines + b'd1=abc\no2=4e-3s\n' + BASE, F32X6, False, None),
        ('d1=0,004 d1=0.004, last wins', lines + b'd1=0,004\nd1=0.004\n' + BASE, F32X6, False, None),
        ('d3=abc past the axes',   lines + b'd3=abc\n' + BASE,          F32X6, False, None),
        ('d1=0x10',                lines + b'd1=0x10\n' + BASE,         F32X6, False,
         unruled % 'C reads a hexadecimal token (16), python the default'),
        ('o2=nan(1)',              lines + b'o2=nan(1)\n' + BASE,       F32X6, False,
         unruled % 'C reads nan(1) as nan, python the default'),
        ('d1=1_0',                 lines + b'd1=1_0\n' + BASE,          F32X6, False,
         unruled % 'python reads an underscore between digits (10), C '
                   'the default'),
        ('d1 in Arabic-Indic digits', lines + 'd1=\u0663\n'.encode() + BASE, F32X6, False,
         unruled % 'python reads a digit that is not ASCII (3), C the '
                   'default'),
        ('o2 with a no-break space', lines + 'o2="4\u00a0"\n'.encode() + BASE, F32X6, False,
         unruled % 'python strips a no-break space (4), C reads the '
                   'default'),
        ('d1=1e400',               lines + b'd1=1e400\n' + BASE,        F32X6, False,
         unruled % 'C refuses a magnitude past a double, python reads '
                   'inf'),
        ('elements past int64',    b'n1=2147483647\nn2=2147483647\nn3=3\n' + BASE, F32X6, False, None),
        ('bytes past int64',       b'n1=2147418113\nn2=429509837\nn3=5\n' + BASE,  F32X6, False, None),
        ('tabs between tokens',    b'n1=3\t\tn2=2\n' + BASE,            F32X6, False, None),
        ('crlf',                   b'n1=3\r\nn2=2\r\n' + BASE,          F32X6, False, None),
        ('label1= then newline',   lines + b'label1=\n' + BASE,          F32X6, False, None),
        ('label1= n2=2 one line',  b'n1=3\nlabel1= n2=2\n' + BASE,      F32X6, False, None),
        ('literal backslash n',    lines + b'label1="a\\nb"\n' + BASE,   F32X6, False, None),
        ('NUL in a value',         b'n1=3\x009\nn2=2\n' + BASE,         F32X6, False, None),
        ('NUL in a label',         lines + b'label1="a\x00b"\n' + BASE,  F32X6, False, None),
        ('CR in a label',          lines + b'label1="a\rb"\n' + BASE,    F32X6, False, None),
        ('VT in a label',          lines + b'label1="a\x0bb"\n' + BASE,  F32X6, False, None),
        ('FF in a label',          lines + b'label1="a\x0cb"\n' + BASE,  F32X6, False, None),
        ('FS in a label',          lines + b'label1="a\x1cb"\n' + BASE,  F32X6, False, None),
        ('NEL in a label',         lines + b'label1="a\xc2\x85b"\n' + BASE, F32X6, False, None),
        ('separator in a label',   lines + b'label1="a' + SEP + b'b"\n' + BASE, F32X6, False, None),
        ('key of 300 chars',       lines + b'k' * 300 + b'=1\n' + BASE,  F32X6, False, None),
        ('9abc=5 binds abc',       b'n1=3\n9n2=2\n' + BASE,             F32X6, False, None),
        ('esize=4 native_double',  lines + b'esize=4\ndata_format="native_double"\n', F32X6, False, None),
        ('esize=8 native_float',   lines + b'esize=8\ndata_format="native_float"\n',  F32X6, False, None),
        ('esize=2 native_float',   lines + b'esize=2\ndata_format="native_float"\n',  F32X6, False, None),
        ('esize=1 xdr_float',      lines + b'esize=1\ndata_format="xdr_float"\n',     F32X6, False, None),
        ('esize=abc',              lines + b'esize=abc\ndata_format="native_float"\n', F32X6, False, None),
        ('esize=-4',               lines + b'esize=-4\ndata_format="native_float"\n', F32X6, False, None),
        ('esize=0',                lines + b'esize=0\ndata_format="native_float"\n',  F32X6, False, None),
        ('esize=99999999999',      lines + b'esize=99999999999\ndata_format="native_float"\n', F32X6, False, None),
        ('esize=2147483648',       lines + b'esize=2147483648\ndata_format="native_float"\n', F32X6, False, None),
        ('esize=-99999999999',     lines + b'esize=-99999999999\ndata_format="native_float"\n', F32X6, False, None),
        ('esize of 5000 nines',    lines + b'esize=' + b'9' * 5000 + b'\ndata_format="native_float"\n', F32X6, False, None),
        ('esize of 5000 zeros and 4', lines + b'esize=' + b'0' * 5000 + b'4\ndata_format="native_float"\n', F32X6, False, None),
        ('esize of 5000 zeros and 8', lines + b'esize=' + b'0' * 5000 + b'8\ndata_format="native_float"\n', F32X6, False, None),
        ('esize absent',           lines + b'data_format="native_float"\n', F32X6, False, None),
        ('data_format upper case', lines + b'esize=4\ndata_format="NATIVE_FLOAT"\n', F32X6, False, None),
        ('data_format unquoted',   lines + b'esize=4\ndata_format=native_float\n',   F32X6, False, None),
        ('data_format absent',     lines + b'esize=4\n',                  F32X6, False, None),
        ('ascii, six tokens',      lines + b'esize=4\ndata_format="ascii_float"\n', b'1 2 3 4 5 6\n', False, None),
        ('ascii, four of six',     lines + b'esize=4\ndata_format="ascii_float"\n', b'1 2 3 4\n', False, None),
        ('ascii, esize of 5000 nines', lines + b'esize=' + b'9' * 5000 + b'\ndata_format="ascii_float"\n', b'1 2 3 4 5 6\n', False, None),
        ('native_complex',         lines + b'esize=8\ndata_format="native_complex"\n', F32X6 * 2, False, None),
        ('comment-like line',      b'n1=3\n# n2=2\n' + BASE,             F32X6, False, None),
        ('utf-8 label',            lines + b'label1="\xc3\x85ngstr\xc3\xb6m"\n' + BASE, F32X6, False, None),
        ('latin-1 label',          lines + b'label1="\xc5"\n' + BASE,     F32X6, False, None),
        ('no final newline',       keys + b'in="nofinal.rsf@"',           F32X6, True,  None),
        ('in= twice, bad then good', keys + b'in="nowhere@"\nin="in2.rsf@"\n', F32X6, True, None),
        ('in= twice, good then bad', keys + b'in="in3.rsf@"\nin="nowhere@"\n', F32X6, True, None),
        ('split, 20 of 24 bytes',  keys,                                  F32X6[:20], True, None),
        ('split, 32 of 24 bytes',  keys,                                  F32X6 + F32X6[:8], True, None),
        ('packed at the cap',      keys + b'in="stdin"\n' + _prose(CAP - len(SEP) - len(keys) - 11), F32X6, False, None),
        ('packed over the cap',    keys + b'in="stdin"\n' + _prose(CAP - len(SEP) - len(keys) - 10), F32X6, False, None),
        ('split at the cap',       keys + b'in="cap0.rsf@"\n' + _prose(CAP - len(keys) - 15), F32X6, True, None),
        ('split over the cap, keys first', keys + b'in="cap1.rsf@"\n' + _prose(CAP - len(keys) - 15 + 64), F32X6, True, None),
        ('split over the cap, keys last',  _prose(CAP + 64) + keys + b'in="cap2.rsf@"\n', F32X6, True, None),
        ('20 kB prose line',       _prose(20000) + keys,                  F32X6, False, None),
        ('1 MiB of 1 kB lines',    _prose(1024, b'y') * 1000 + keys,      F32X6, False, None),
    ]


def _write_hostile(work, k, hdr, binary, split):
    '''the header and binary as files; a split header names its own
    binary when it does not already carry an in= key.'''
    path = work / f'h{k:02d}.rsf'
    if not split:
        path.write_bytes(hdr + b'\n' + SEP + binary)
        return path
    if b'in=' not in hdr:
        hdr = hdr + f'in="{path.name}@"\n'.encode()
    path.write_bytes(hdr)
    for name in re.findall(rb'in="([^"]+)@"', hdr):
        if name != b'nowhere':
            (work / (name.decode() + '@')).write_bytes(binary)
    return path


def _c_verdict(build, path):
    '''((shape, labels, esize, sampling, notes), '') when the C reader
    reads the file through its size guard, else (None, why). sampling
    is the (d, o) of every axis as the reader took them, each as the
    repr of its double, so a nan compares and a zero keeps its sign;
    notes is how many d or o it said are not numbers. gbin --json
    gives the stored tokens, not what the reader made of them, so
    where a header binds a d or an o the values are read from the
    header gbcp writes, every number through the formatter; where it
    binds none they are the defaults, and no copy is made (one more
    history line would not fit a header at the cap).'''
    rc, _o, err = run(build, 'attr', 'want=total', str(path))
    if rc != 0:
        return None, err.strip()
    said = sum('which is not a number' in ln for ln in err.splitlines())
    rc, out, err = run(build, 'in', '--json', str(path))
    try:
        meta = json.loads(out)
    except ValueError as exc:
        return 'unparseable', f'gbin --json is not JSON: {exc}'
    toks = {}
    if any('d' in a or 'o' in a for a in meta['axes']):
        copy = Path(f'{path}.copy')
        rc, _o, err = run(build, 'cp', str(path), str(copy), 'pack=y')
        if rc != 0:
            return 'no copy', f'gbcp: {err.strip()}'
        toks = _axis_tokens(copy)
    samp = tuple((repr(float(toks.get(f'd{i}', 1))),
                  repr(float(toks.get(f'o{i}', 0))))
                 for i in range(1, len(meta['axes']) + 1))
    return (tuple(a['n'] for a in meta['axes']),
            tuple(a.get('label') for a in meta['axes']),
            meta['esize'], samp, said), ''


def _py_verdict(path):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            f = gabbro.open(path)
            f.array
        except (rsf.RsfError, ValueError, OSError) as exc:
            return None, f'{type(exc).__name__}: {exc}'
    said = sum('is not a number' in str(w.message) for w in caught)
    samp = tuple((repr(float(a.d)), repr(float(a.o))) for a in f.axes)
    return (f.rsf_shape, tuple(a.label for a in f.axes), f.esize, samp,
            said), ''


def hostile_headers(build, work):
    '''the readers must agree on every hostile header: both refuse, or
    both read the same shape, labels and element size, the same d and
    o on every axis, to the bit, and say of as many of them that they
    are not numbers. an esize both refuse is refused in the same words,
    by python as an RsfError and never a bare ValueError, which an
    integer of 5000 digits gave. the two long headers are also timed,
    since the python tokenizer was quadratic once.'''
    work.mkdir(parents=True, exist_ok=True)
    for k, (name, hdr, binary, split, note) in enumerate(hostile_cases()):
        path = _write_hostile(work, k, hdr, binary, split)
        c, cwhy = _c_verdict(build, path)
        t0 = time.perf_counter()
        p, pwhy = _py_verdict(path)
        dt = time.perf_counter() - t0
        agree = c == p and c != 'unparseable'
        detail = f'C {c or cwhy} vs py {p or pwhy}'
        if note is None:
            check(f'hostile: {name}', agree, detail)
        elif agree:
            print(f'  note hostile: {name}: agrees now; lift the note ({note})')
        else:
            print(f'  note hostile: {name}: differs as expected: {note}')
        if name.startswith('esize') and c is None:
            check(f'hostile: {name}: each says that it disagrees with the '
                  f'format, python as an RsfError',
                  'disagrees with' in cwhy and 'disagrees with' in pwhy
                  and pwhy.startswith('RsfError: '), detail[:400])
        if 'prose' in name or 'lines' in name:
            check(f'hostile: {name} parses in well under a second',
                  dt < 0.5, f'{dt:.2f} s')


def a_coordinate_axis_of_any_length(work):
    '''coord_<name>_axis is read as an integer of any length (part of
    issue #373): one of 5000 digits names no axis, so the coordinate
    is ignored with a warning that shows its first twenty characters
    and its count of digits, as one of eleven digits is, where it
    ended extra_coords in a bare ValueError (python converts no
    string past 4300 digits). zeros before an axis number change
    nothing, whatever their count.'''
    work.mkdir(parents=True, exist_ok=True)
    lat = np.array([39.75, 39.76], dtype=np.float64)
    with rsf.create(work / 'lat.rsf', [rsf.Axis(2)], dtype='float64',
                    pack=True) as w:
        w.array[:] = lat
    keys  = b'n1=3\nn2=2\n' + BASE + b'coord_lat="lat.rsf"\n'
    cases = [
        ('2',                  b'2',               2),
        ('5000 zeros and 2',   b'0' * 5000 + b'2', 2),
        ('eleven nines',       b'9' * 11,          None),
        ('5000 nines',         b'9' * 5000,        None),
        ('minus, 5000 nines',  b'-' + b'9' * 5000, None),
    ]
    for k, (name, tok, want) in enumerate(cases):
        path = work / f'axis{k}.rsf'
        path.write_bytes(keys + b'coord_lat_axis=' + tok + b'\n\n' + SEP
                         + F32X6)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            try:
                got, why = gabbro.open(path).extra_coords, ''
            except (rsf.RsfError, ValueError, OSError) as exc:
                got, why = None, f'{type(exc).__name__}: {str(exc)[:200]}'
        said = [str(c.message) for c in caught]
        if want is None:
            check(f'coord_lat_axis of {name}: ignored, with one warning',
                  got == {} and len(said) == 1
                  and 'names no axis' in said[0], why or f'{got} {said}')
            check(f'coord_lat_axis of {name}: the warning is one short '
                  f'line', len(said) == 1 and len(said[0]) < 400
                  and (len(tok) < 100 or '(5000 digits)' in said[0]),
                  why or f'{[m[-90:] for m in said]}')
        else:
            check(f'coord_lat_axis of {name}: axis {want}, no warning',
                  got is not None and list(got) == ['lat']
                  and got['lat'][0] == want
                  and np.array_equal(got['lat'][1], lat) and not said,
                  why or f'{got} {said}')


## ---- an in= that names no file: each reader says what it names ----------

def a_binary_that_is_no_file(build, work):
    '''a header whose in= names a directory or a device (part of
    issue #373) ends every C tool, gbin and the python reader in one
    line that says what the name holds, in the same words: both ended
    in one line before, but it said the directory "holds 64 bytes,
    header declares 24" and /dev/zero "holds 0 bytes". a directory is
    never a binary, whatever its size and the format; a device was
    refused for its size, so it is refused where the header declares
    bytes and read as before where it declares none. the devices are
    /dev/null and /dev/zero, which no reader opens here: each is
    refused from its stat.'''
    here = (work / 'nofile').resolve()
    here.mkdir(parents=True, exist_ok=True)
    adir = here / 'adir'
    adir.mkdir()
    keys  = b'n1=3\nn2=2\n' + BASE
    fits  = (f'n1={os.stat(adir).st_size}\nesize=1\n'
             f'data_format="native_uchar"\n').encode()
    ascii_ = b'n1=3\nn2=2\nesize=4\ndata_format="ascii_float"\n'
    cases = [('a directory',                      'a directory', keys,   str(adir)),
             ('a directory named relatively',     'a directory', keys,   'adir'),
             ('a directory of the size declared', 'a directory', fits,   'adir'),
             ('a directory under ascii_float',    'a directory', ascii_, 'adir')]
    for dev in ('/dev/null', '/dev/zero'):
        if os.path.exists(dev):
            cases.append((dev, 'a device', keys, dev))
    for k, (name, kind, hdr, target) in enumerate(cases):
        path = here / f'n{k}.rsf'
        copy = here / f'n{k}_copy.rsf'
        path.write_bytes(hdr + f'in="{target}"\n'.encode())
        line = (f'{path}: in= names {kind}, not a file '
                f'({here / target})')
        said = {}
        for tool, args in (('attr', []), ('window', ['n1=1']),
                           ('cp', [str(copy), 'pack=y']), ('in', [])):
            rc, _o, err = run(build, tool, str(path), *args)
            said[tool] = (rc, err.strip())
        try:
            rsf.open(path).array
            py = 'read'
        except rsf.RsfError as exc:
            py = str(exc)
        except Exception as exc:
            py = repr(exc)
        check(f'in= names {name}: attr, window, cp and in each end in one '
              f'line that says what it names',
              all(v == (1, f'{tool}: {line}') for tool, v in said.items())
              and not copy.exists(), repr(said))
        check(f'in= names {name}: python refuses it in the same words',
              py == line, py)

    ## what read before reads as before: a header of no samples whose
    ## in= names /dev/null, and a file four bytes short is still said
    ## to hold the bytes it holds
    if os.path.exists('/dev/null'):
        path = here / 'none.rsf'
        path.write_bytes(b'n1=0\nn2=2\n' + BASE + b'in="/dev/null"\n')
        rc_in, _o, err_in = run(build, 'in', str(path))
        rc_cp, _o, err_cp = run(build, 'cp', str(path),
                                str(here / 'none_copy.rsf'), 'pack=y')
        try:
            py = rsf.open(path).array.shape
        except Exception as exc:
            py = repr(exc)
        check('[control] no samples and in=/dev/null read as before, in '
              'both readers',
              (rc_in, err_in, rc_cp, err_cp, py) == (0, '', 0, '', (2, 0)),
              repr((rc_in, err_in, rc_cp, err_cp, py)))
    path = here / 'short.rsf'
    path.write_bytes(keys + b'in="short.rsf@"\n')
    (here / 'short.rsf@').write_bytes(F32X6[:20])
    rc, _o, err = run(build, 'attr', str(path))
    try:
        rsf.open(path).array
        py = 'read'
    except rsf.RsfError as exc:
        py = str(exc)
    check('[control] a file four bytes short is still said to hold 20 '
          'bytes of 24',
          rc == 1 and 'binary holds 20 bytes, header declares 24' in err
          and 'holds 20 bytes, header declares 24' in py, repr((err, py)))


def a_binary_on_a_named_pipe(build, work):
    '''a header whose in= names a named pipe that nothing writes to
    (part of issue #373): attr, window and cp opened the pipe and
    waited for a writer without a word, and once one came refused the
    binary as holding 0 bytes, so no such header of a fixed width ever
    read. they now end at once in the line gbin and the python reader
    give, which says what the name holds. an ascii_float header there
    is held to no size, and the C tools read it from the pipe once
    something writes to it, and still do. every tool is run under a
    time limit, so a reader that waits fails the check and not the
    run.'''
    import select
    here = (work / 'nofile').resolve()
    here.mkdir(parents=True, exist_ok=True)
    fifo = here / 'pipe@'
    try:
        os.mkfifo(fifo)
    except (AttributeError, OSError):
        print('  no named pipe here; the pipe checks are skipped')
        return
    env = {'GB_DATAPATH': GB_DATAPATH_DIR, 'PATH': '/usr/bin:/bin'}

    def timed(tool, *args):
        '''(exit status, stderr) of a tool, ("waited", "") when it is
        still there after five seconds.'''
        try:
            q = subprocess.run([str(Path(build) / f'gb{tool}'), *args],
                               capture_output=True, env=env, timeout=5,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 'waited', ''
        return q.returncode, q.stderr.decode(errors='replace').strip()

    path = here / 'piped.rsf'
    copy = here / 'piped_copy.rsf'
    path.write_bytes(b'n1=3\nn2=2\n' + BASE + b'in="pipe@"\n')
    line = f'{path}: in= names a named pipe, not a file ({fifo})'
    said = {tool: timed(tool, str(path), *args)
            for tool, args in (('attr', []), ('window', ['n1=1']),
                               ('cp', [str(copy), 'pack=y']), ('in', []))}
    try:
        rsf.open(path).array
        py = 'read'
    except rsf.RsfError as exc:
        py = str(exc)
    check('in= names a named pipe nothing writes to: attr, window, cp and '
          'in each end at once, in one line that says what it names',
          all(v == (1, f'{tool}: {line}') for tool, v in said.items())
          and not copy.exists(), repr(said))
    check('in= names a named pipe nothing writes to: python refuses it in '
          'the same words', py == line, py)

    ## ascii_float is held to no size, and the C reader takes its
    ## tokens through the pipe, as before. this run holds the pipe
    ## itself, so the tool finds a writer at once, and closes it when
    ## the tool has taken the bytes, so the tool meets the end.
    path = here / 'piped_ascii.rsf'
    path.write_bytes(b'n1=3\nn2=2\nesize=4\ndata_format="ascii_float"\n'
                     b'in="pipe@"\n')
    fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    os.write(fd, b'1 2 3 4 5 6\n')
    q = subprocess.Popen([str(Path(build) / 'gbattr'), 'want=total',
                          str(path)], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         env=env)
    t0 = time.monotonic()
    while (time.monotonic() - t0 < 10 and q.poll() is None
           and select.select([fd], [], [], 0)[0]):
        time.sleep(0.02)
    os.close(fd)
    try:
        out, err = q.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        q.kill()
        out, err = q.communicate()
    check('[control] an ascii_float header whose in= names a named pipe '
          'is read by the C tools from what is written to it, as before',
          q.returncode == 0 and out.split() == [b'6'],
          repr((q.returncode, out, err)))
    fifo.unlink()


## ---- a d or o that is not a number: both read the default, and say so ---

def numbers_that_do_not_parse(build, work):
    '''a d<i> or o<i> whose token is not a number (issue #373: a
    decimal comma, a unit glued on) reads as its default in both
    readers, as before, and each now says so in one line that names
    the file, the key, the raw token and the default; a tool that
    rewrites the header writes the default, so the next reader says
    nothing, and gbin still shows the raw token. [control] the same
    header with a number: the value, and not a word from either.'''
    work.mkdir(parents=True, exist_ok=True)
    cases = [('d1', '0,004', 1.0, True),  ('d1', '4e-3s', 1.0, True),
             ('o2', '0,004', 0.0, True),  ('o2', '4e-3s', 0.0, True),
             ('d1', '0.004', 0.004, False), ('o2', '4e-3', 0.004, False)]
    for k, (key, tok, want, bad) in enumerate(cases):
        tag  = '' if bad else '[control] '
        path = work / f'num{k}.rsf'
        out  = work / f'num{k}_out.rsf'
        path.write_bytes(f'n1=3\nn2=2\n{key}={tok}\n'.encode() + BASE
                         + b'\n' + SEP + F32X6)
        rc, _o, err = run(build, 'cp', str(path), str(out))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            f    = gabbro.open(path)
            said = [str(w.message) for w in caught]
            back = gabbro.open(out) if out.exists() else None
            more = [str(w.message) for w in caught][len(said):]
        ax = f.axes[int(key[1]) - 1]
        py = ax.d if key[0] == 'd' else ax.o
        cv = None
        if back is not None:
            bx = back.axes[int(key[1]) - 1]
            cv = bx.d if key[0] == 'd' else bx.o
        check(f'{tag}{key}={tok}: both readers read {want:g}',
              rc == 0 and cv == want and py == want,
              f'C exit {rc}, {cv}; py {py}')
        names = [f"'{path}' has {key}={tok}, which is not a number",
                 f'default, {key}={want:g};']
        lines = err.splitlines()
        check(f'{tag}{key}={tok}: the C reader says so in one line: the '
              f'file, the key, the token, the default' if bad else
              f'{tag}{key}={tok}: the C reader says nothing',
              (len(lines) == 1 and lines[0].startswith('cp: note: ')
               and all(n in lines[0] for n in names)) if bad else err == '',
              err.strip())
        names = [f'{path}: {key}={tok} is not a number',
                 f'default, {key}={want:g};']
        check(f'{tag}{key}={tok}: the python reader says so in one warning: '
              f'the file, the key, the token, the default' if bad else
              f'{tag}{key}={tok}: the python reader says nothing',
              (len(said) == 1 and '\n' not in said[0]
               and all(n in said[0] for n in names)) if bad else said == [],
              str(said))
        if not bad:
            continue
        check(f'{key}={tok}: the two say it in the same words',
              len(lines) == 1 and len(said) == 1
              and lines[0].split('not a number', 1)[-1]
              == said[0].split('not a number', 1)[-1], f'{err.strip()} | {said}')
        rc, _o, err = run(build, 'attr', 'want=total', str(out))
        check(f'{key}={tok}: the header cp wrote holds the default, and '
              f'neither reader has a word about it',
              rc == 0 and err == '' and more == []
              and back is not None and back.header.get(key) == f'{want:g}',
              f'{err.strip()} | {more}')
        rc, o, _e = run(build, 'in', str(path))
        check(f'{key}={tok}: gbin shows the raw token',
              rc == 0 and f'{key}={tok}' in o, o)


def load_rsf_io(where):
    '''the third reader lives outside this tree, so it is loaded by
    path and the run goes on without it when it is not there.'''
    p = Path(where).expanduser()
    mod = p / 'rsf_io.py' if p.is_dir() else p
    if not mod.exists():
        print(f'no rsf_io.py at {mod}; skipping the third reader',
              file=sys.stderr)
        return None
    spec = importlib.util.spec_from_file_location('rsf_io_ref', mod)
    out  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(out)
    return out


def _native(a):
    '''a byte-order-normalised view, so that a payload comparison is
    about the values and not about which end the reader left them.'''
    return a.astype(a.dtype.newbyteorder('='), copy=False)


def third_reads(ref, files):
    '''an implementation neither of ours reads the same files. this is
    the only check here that can catch a misreading the two of ours
    share.'''
    for path in files:
        name = Path(path).name
        try:
            f = gabbro.open(path)
        except rsf.RsfError as exc:
            try:
                ref.read(path)
                check(f'{name}: third reader agrees to reject', False,
                      f'py rejected it ({exc}), rsf_io read it')
            except Exception:
                check(f'{name}: third reader agrees to reject', True)
            continue

        try:
            arr, hdr = ref.read(path)
        except Exception as exc:
            check(f'{name}: third reader reads it', not payload_ok(f),
                  f'py read it, rsf_io did not: {exc}')
            continue

        ax = ref.axes(hdr)
        check(f'{name}: third shape', tuple(n for n, *_ in ax) == f.rsf_shape,
              f'rsf_io {[n for n, *_ in ax]} vs py {list(f.rsf_shape)}')

        for i, (n, o, d, label, unit) in enumerate(ax):
            if i >= len(f.axes):
                break
            pax = f.axes[i]
            check(f'{name}: third axis {i+1} o', same_num(o, pax.o),
                  f'rsf_io {o} vs py {pax.o}')
            check(f'{name}: third axis {i+1} d', same_num(d, pax.d),
                  f'rsf_io {d} vs py {pax.d}')
            ## on content, not on representation. ours distinguishes an
            ## absent label2= from label2="" (None vs ''), which is the
            ## stricter and the right reading, and the third reader
            ## collapses both to ''. it cannot express the difference,
            ## so it is not asked to.
            check(f'{name}: third axis {i+1} label',
                  label == (pax.label or ''),
                  f'rsf_io {label!r} vs py {pax.label!r}')
            check(f'{name}: third axis {i+1} unit',
                  unit == (pax.unit or ''),
                  f'rsf_io {unit!r} vs py {pax.unit!r}')

        ## the payload, bitwise: the synth corpus carries a signed zero
        ## and non-finite tokens on purpose, and those are exactly the
        ## values an approximate comparison would wave through.
        mine = _native(np.asarray(f.array))
        got  = _native(np.asarray(arr))
        if mine.shape != got.shape:
            check(f'{name}: third payload', False,
                  f'shape rsf_io {got.shape} vs py {mine.shape}')
        else:
            check(f'{name}: third payload', mine.tobytes() == got.tobytes(),
                  f'{int((mine != got).sum())} of {mine.size} elements differ')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--corpus', default=None,
                    help='a directory of real .rsf files; local only')
    ap.add_argument('--rsf-io', default=os.environ.get('GB_RSF_IO'),
                    help='directory holding the third reader rsf_io.py; '
                         'local only, outside this tree')
    ap.add_argument('--workdir', default=None,
                    help='where the synthetic files go (default: a fresh '
                         'temporary directory, never a fixed /tmp path '
                         'two runs on one machine would share)')
    args = ap.parse_args()
    if args.workdir is None:
        args.workdir = tempfile.mkdtemp(prefix='rsf-crosscheck-')
        atexit.register(tidy, args.workdir)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'crosscheck: keeps the datapath {GB_DATAPATH_DIR}')

    if not (Path(args.build) / 'gbin').exists():
        print(f'no tools in {args.build}; run make first', file=sys.stderr)
        return 77

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    print('== C writes, python reads ==')
    c_writes_python_reads(args.build, work)
    zero_axis_written(args.build, work)
    failed_block_discarded(work)
    create_onto_its_reader(work)
    packed_open_reads_the_header(work)
    array_protocol(work)
    no_samples_read_empty(args.build, work)
    stdin_relative_in(work)
    print('== python writes, C reads ==')
    python_writes_c_reads(args.build, work)
    print('== quotes, backslashes and one line ==')
    quotes_and_one_line(args.build, work)
    print('== a key is a key, and no binary through a link ==')
    keys_are_keys(args.build, work)
    an_axis_key_in_keys(work)
    never_through_a_link(args.build, work)
    print('== a key carried from a header keeps the form it was read in ==')
    keys_carried_as_read(args.build, work)
    print('== a terminal gets the header alone ==')
    terminal_gets_the_header_alone(args.build, work)
    print('== a device or a named pipe is packed, and left where it is ==')
    a_device_is_packed_and_kept(args.build, work)
    print('== a write that fails keeps what was there before it ==')
    a_failed_write_keeps_what_was_there(args.build, work)
    print('== neither writes an exponent ==')
    no_exponent_written(args.build, work)
    integers_digit_for_digit(work)
    ## the synthetic corpus rides along so that the edge cases live in
    ## every ci run: the property suite found two drifts this file's
    ## own generated files could not show, and the corpus carries
    ## exactly those cases (the signed zero, the non-finite tokens).
    names = synth.write_corpus(work / 'synth')
    print('== both read the same generated files ==')
    both_read(args.build, sorted(str(p) for p in work.glob('*.rsf')) +
                          [str(work / 'synth' / n) for n in names])
    print('== hostile headers: both refuse, or both read the same ==')
    hostile_headers(args.build, work / 'hostile')
    a_coordinate_axis_of_any_length(work / 'coordaxis')

    generated = (sorted(str(p) for p in work.glob('*.rsf')) +
                 [str(work / 'synth' / n) for n in names])

    print('== neither reads a hostile header ==')
    neither_reads(args.build, [str(work / 'hostile' / n)
                               for n in write_hostile(work / 'hostile')])
    print('== an in= that names no file: each says what it names ==')
    a_binary_that_is_no_file(args.build, work)
    a_binary_on_a_named_pipe(args.build, work)
    print('== a d or o that is not a number: the default, and a word ==')
    numbers_that_do_not_parse(args.build, work / 'numbers')

    corpus = []
    if args.corpus:
        corpus = sorted(str(p) for p in Path(args.corpus).glob('*.rsf'))
        print(f'== both read the corpus ({len(corpus)} files) ==')
        both_read(args.build, corpus)

    if args.rsf_io:
        ref = load_rsf_io(args.rsf_io)
        if ref is not None:
            print(f'== a third reader reads them too '
                  f'({len(generated) + len(corpus)} files) ==')
            third_reads(ref, generated + corpus)
    else:
        print('third implementation: not loaded (--rsf-io not given)')

    print()
    print(f'crosscheck: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
