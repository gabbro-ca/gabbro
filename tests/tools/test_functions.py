#!/usr/bin/env python3
# a python-backed tool as a function: run() against its own command line.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
a python-backed tool as a function: run() against its own command
line.

ADR 0046's amendment of 2026-12-01 makes each python-backed tool a
function first: run() takes typed arguments and returns its result as
a store held in memory, and main(argv) and the C shim are the shell's
way in. This holds each converted tool to that:

- run() gives the samples and the axes the command line writes, byte
  for byte, from a path and from a store held in memory;
- gabbro.io.store.write() of what run() returned, under the command
  line's own history line, is the file the command line wrote, byte
  for byte;
- a refusal is gabbro.ToolError carrying the sentence the command
  line prints after the tool's name, and nothing is printed;
- what the command line prints on stderr beside its result, run()
  reports on the logger gabbro.tool.<name> and nowhere else; the lines
  of a tool that times itself are compared with the seconds taken out.

needs numpy; skips out loud without, and skips membrane out loud
without scipy.

    python3 -B tests/tools/test_functions.py [--build build-make]
'''
import argparse
import atexit
import contextlib
import io
import logging
import mmap
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import rmtree


def tidy(path):
    '''at exit, remove the folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'test_functions: left in {path}')
    else:
        rmtree(path, ignore_errors=True)


## everything this run makes under the temp root, the datapath below
## and the folder main works in, goes in one folder of the run's own
tempfile.tempdir = tempfile.mkdtemp(prefix='gb-functions-run-')
atexit.register(tidy, tempfile.tempdir)

GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

checks = 0
fails  = 0

## a wall-clock time a tool reports, as "0 s" or "1.2 s"
SECS = re.compile(r'\b\d+(\.\d+)? s\b')


def check(name, ok, detail=''):
    global checks, fails
    checks += 1
    if not ok:
        fails += 1
        print(f'FAIL {name}\n  {detail}', file=sys.stderr)


def shell(build, tool, *args):
    '''the tool from the command line; pack=y so the output is one file.'''
    return subprocess.run([str(Path(build) / f'gb{tool}')] + [str(a) for a in args] + ['pack=y'],
                          capture_output=True, text=True,
                          env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})


def make(build, out, *args):
    '''an input made by a C tool, packed.'''
    with open(out, 'wb') as f:
        subprocess.run([str(Path(build) / f'gb{args[0]}')] + list(args[1:]) + ['pack=y'],
                       check=True, stdout=f, env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
    return out


class Heard(logging.Handler):
    '''what a tool's logger said.'''

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def quiet(fn, *args, **kw):
    '''a call with stdout and stderr caught: (result, what was printed).'''
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        res = fn(*args, **kw)
    return res, out.getvalue() + err.getvalue()


def hear(prog, fn, *args, level=logging.INFO, **kw):
    '''a call of a tool's function: (result, what was printed, the
    lines its logger said at level and above).'''
    log   = logging.getLogger(f'gabbro.tool.{prog}')
    heard = Heard()
    heard.setLevel(level)
    was   = log.level
    log.addHandler(heard)
    log.setLevel(level)
    try:
        res, printed = quiet(fn, *args, **kw)
    finally:
        log.removeHandler(heard)
        log.setLevel(was)
    return res, printed, heard.lines


def untimed(lines):
    '''lines with the seconds taken out: two runs of a tool that times
    itself differ only there.'''
    return [SECS.sub('<t> s', x) for x in lines]


def refused(fn, *args, **kw):
    '''(tool, sentence, what was printed) of a call that refuses with
    ToolError; None for a call that does not.'''
    from gabbro import ToolError
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            fn(*args, **kw)
    except ToolError as e:
        return e.tool, str(e), out.getvalue() + err.getvalue()
    return None


def file_backed(a):
    '''whether an array's memory is a mapped file.'''
    while a is not None:
        if isinstance(a, mmap.mmap):
            return True
        a = getattr(a, 'base', None)
    return False


@contextlib.contextmanager
def small_budget(store, nbytes=64):
    '''store.mem_budget forced to nbytes within the block, so any
    result but an empty one goes to a temporary file.'''
    real = store.mem_budget
    store.mem_budget = lambda: nbytes
    try:
        yield
    finally:
        store.mem_budget = real


def held_copy(path, rsf, store, np):
    '''a file's samples and axes as a store held in memory.'''
    f = rsf.open(path)
    return store.MemoryStore(np.asarray(f.array).copy(), f.axes)


def same_as_file(name, res, path, rsf, np):
    '''the store run() returned against the file the command line wrote.'''
    f = rsf.open(path)
    check(f'{name}: run() returns the samples the command line writes, byte for byte',
          np.asarray(res.array).tobytes() == np.asarray(f.array).tobytes()
          and np.asarray(res.array).dtype == np.asarray(f.array).dtype,
          f'{np.asarray(res.array).ravel()[:6]} vs {np.asarray(f.array).ravel()[:6]}')
    check(f'{name}: run() returns the axes the command line writes',
          tuple(res.axes) == tuple(f.axes), f'{res.axes} vs {f.axes}')


def pool_counts(name, mod):
    '''what a pool tool's task_cpus reads (issue #435): GB_CPUS, which
    gb run sets to the task's cpus while it holds OMP_NUM_THREADS to 1,
    over OMP_NUM_THREADS; OMP_NUM_THREADS without it or past a word.'''
    keep = {v: os.environ.get(v) for v in ('GB_CPUS', 'OMP_NUM_THREADS')}
    got  = []
    try:
        for pair in (('5', '1'), (None, '3'), ('x', '2')):
            for v, x in zip(keep, pair):
                if x is None:
                    os.environ.pop(v, None)
                else:
                    os.environ[v] = x
            got.append(mod.task_cpus())
    finally:
        for v, x in keep.items():
            if x is None:
                os.environ.pop(v, None)
            else:
                os.environ[v] = x
    check(f'{name}: the pool is GB_CPUS over OMP_NUM_THREADS, OMP_NUM_THREADS without it',
          got == [5, 3, 2], str(got))


def rewritten(name, res, path, work, store):
    '''write() of the result under the file's own history line is the file.'''
    from gabbro.io import rsf
    line = rsf.open(path).history
    out  = Path(work) / f'{Path(path).stem}_again.rsf'
    store.write(out, res, history=line, pack=True)
    check(f'{name}: write() of what run() returned is the command line\'s file, byte for byte',
          out.read_bytes() == Path(path).read_bytes(),
          f'{out.read_bytes()[:200]!r} vs {Path(path).read_bytes()[:200]!r}')


def geometry_tables(build, work):
    '''geometry, a function from its first commit: the stations' and
    sources' tables and a header table in, the four outputs by name,
    against its command line.'''
    import numpy as np
    from gabbro import geometry
    from gabbro.io import rsf, store

    rng = np.random.default_rng(20261218)
    st  = Path('gm_st.csv')
    sr  = Path('gm_sr.csv')
    xs  = 10.0 * np.arange(8)
    st.write_text('name,x,y,z\n' + ''.join(f'{101 + k},{500000 + 0.8 * x:.3f},{4400000 + 0.6 * x + rng.uniform(-1, 1):.3f},'
                                            f'{300 + 0.1 * x:.2f}\n' for k, x in enumerate(xs)))
    sr.write_text('name,x,y,z\n7,500004.0,4400003.0,300.5\n8,500044.0,4400033.0,304.5\n')
    keys = {f'key{k + 1}': f'"{v}"' for k, v in enumerate(['tracl', 'ep', 'tracf', 'offset', 'gelev', 'selev', 'scalel',
                                                            'scalco', 'sx', 'sy', 'gx', 'gy', 'counit'])}
    tab = np.zeros((16, 13), '=i4')
    tab[:, 0] = np.arange(16) + 1
    tab[:, 1] = np.repeat([7, 8], 8)
    tab[:, 2] = np.tile(101 + np.arange(8), 2)
    hdr = 'gm_hdr.rsf'
    with rsf.create(hdr, axes=[rsf.Axis(13, 1, 0, None, None), rsf.Axis(16, 1, 0, 'Trace', None)],
                    dtype='int32', data_format='native_int', pack=True, keys=keys) as w:
        w.array[:] = tab
    names = ['out', 'srcout', 'distout', 'hdrout']
    outs  = {n: f'gm_{n}.rsf' for n in names}
    p = shell(build, 'geometry', f'src={sr}', 'dist=3d', f'hdr={hdr}', 'skey=ep', 'rkey=tracf',
              *[f'{n}={outs[n]}' for n in names[1:]], st, outs['out'])
    check('geometry: the command line runs', p.returncode == 0, p.stderr)
    res, printed, heard = hear('geometry', geometry.run, str(st), src=str(sr), dist='3d', hdr=hdr, skey='ep',
                               rkey='tracf')
    check('geometry: run() returns every output by name, out first', list(res) == names, str(list(res)))
    for n in names:
        same_as_file(f'geometry, {n}', res[n], outs[n], rsf, np)
        rewritten(f'geometry, {n}', res[n], outs[n], work, store)
    check('geometry: run() prints nothing and reports the command line\'s stderr line',
          printed == '' and [f'geometry: {x}' for x in heard] == p.stderr.splitlines(), f'{printed!r} {heard} {p.stderr!r}')
    got = refused(geometry.run, str(st), hdr=hdr, skey='ep', rkey='tracf')
    p   = shell(build, 'geometry', f'hdr={hdr}', 'skey=ep', 'rkey=tracf', st, 'gm_bad.rsf')
    check('geometry refuses hdr= without src= as ToolError in the command line\'s words, printing nothing',
          got is not None and got[0] == 'geometry' and got[2] == '' and p.returncode == 1
          and p.stderr == f'geometry: {got[1]}\n' and not Path('gm_bad.rsf').exists(), f'{got} {p.returncode} {p.stderr!r}')


def delay_times(build, work):
    '''delaytime, a function from its first commit: the picks in, the model and two side outputs by name,
    against its command line.'''
    import numpy as np
    from gabbro.io import rsf, store
    from gabbro.passive import delaytime

    xs, xr = np.meshgrid(5.0 + 40.0 * np.arange(6), 10.0 * np.arange(25), indexing='ij')
    far    = np.abs(xr - xs) >= 40.0
    xs, xr = xs[far], xr[far]
    t      = 0.02 + 0.00001 * (xs + xr) + np.abs(xr - xs) / 2100.0
    src    = 'dtf_p.rsf'
    with rsf.create(src, [rsf.Axis(3, 1, 0, None, None), rsf.Axis(t.size, 1, 0, 'Pick', None)], dtype='float32',
                    pack=True) as w:
        w.array[:] = np.stack([xs, xr, t], axis=1).astype('=f4')
    names = ['out'] + list(delaytime.OUTPUTS)
    outs  = {n: f'dtf_{n}.rsf' for n in names}
    kw    = dict(v0=2000.0, v1=700.0, ddel=20.0, dslo=60.0, niter=3)
    p = shell(build, 'delaytime', 'v0=2000', 'v1=700', 'ddel=20', 'dslo=60', 'niter=3',
              *[f'{n}={f}' for n, f in outs.items() if n != 'out'], src, outs['out'])
    check('delaytime: the command line runs', p.returncode == 0, p.stderr)
    res, printed, heard = hear('delaytime', delaytime.run, src, **kw)
    check('delaytime: run() returns every output by name, out first', list(res) == names, str(list(res)))
    for n in names:
        same_as_file(f'delaytime, {n}', res[n], outs[n], rsf, np)
        rewritten(f'delaytime, {n}', res[n], outs[n], work, store)
    check('delaytime: run() prints nothing and reports the command line\'s stderr line',
          printed == '' and [f'delaytime: {x}' for x in heard] == p.stderr.splitlines(), f'{printed!r} {heard} {p.stderr!r}')
    got = refused(delaytime.run, src)
    p   = shell(build, 'delaytime', src, 'dtf_bad.rsf')
    check('delaytime refuses a call without v0= as ToolError in the command line\'s words, printing nothing',
          got is not None and got[0] == 'delaytime' and got[2] == '' and p.returncode == 1
          and p.stderr == f'delaytime: {got[1]}\n' and not Path('dtf_bad.rsf').exists(), f'{got} {p.returncode} {p.stderr!r}')


def volumes(build, work):
    '''volgrid, a function from its first commit: a field of a joint
    inversion's cells, its layer tops and a DEM in, the volume and two
    side outputs out by name, against its command line.'''
    import numpy as np
    from gabbro.io import rsf, store
    from gabbro.passive import volgrid

    rng = np.random.default_rng(20261203)
    nl, nx, ny = 4, 5, 4
    cx, cy = np.meshgrid(100.0 * np.arange(nx), 100.0 * np.arange(ny))
    zs  = 60.0 + 0.05 * cx - 0.03 * cy + rng.uniform(-5.0, 5.0, (ny, nx))
    top = np.stack([zs - 100.0 * k for k in range(nl)], axis=-1)
    twk = top.copy()
    twk[..., 1:] += rng.uniform(-3.0, 3.0, (ny, nx, 1))
    fv  = np.exp(np.stack([6.5 + 0.001 * cx + 0.0005 * cy + 0.3 * k for k in range(nl)], axis=-1)
                 + 0.05 * rng.standard_normal((ny, nx, nl)))
    fv[3, 4] = 0.0
    gax = [rsf.Axis(nl, 1, 0, 'layer', None), rsf.Axis(nx, 100, 0, 'x', 'm'),
           rsf.Axis(ny, 100, 0, 'y', 'm')]
    dax = [rsf.Axis(24, 25, -100, 'x', 'm'), rsf.Axis(20, 25, -100, 'y', 'm')]
    ex, ey = np.meshgrid(-100 + 25.0 * np.arange(24), -100 + 25.0 * np.arange(20))
    ground = 55.0 + 0.05 * ex - 0.03 * ey + 2.0 * np.sin(ex / 90.0)
    holes  = ground.copy()
    holes[3, 5]  = -9999.0
    holes[10, 7] = np.nan
    own    = ground.copy()
    own[2, 2]    = -500.0

    def put(name, arr, axes=gax, keys=None):
        with rsf.create(name, axes, dtype='float32', pack=True, keys=keys) as w:
            w.array[:] = arr.astype('=f4')
        return name

    fld   = put('vlf.rsf', fv)
    tp    = put('vltop.rsf', top)
    tw    = put('vltopw.rsf', twk)
    ts    = put('vltops.rsf', top[:3], axes=gax[:2] + [rsf.Axis(3, 100, 0, 'y', 'm')])
    dm    = put('vldem.rsf', ground, axes=dax)
    dh    = put('vldemh.rsf', holes, axes=dax)
    dk    = put('vldemk.rsf', own, axes=dax, keys={'nodata': '-500'})
    grid  = dict(x0=-50, y0=-50, dx=50, nx=11, ny=9)
    gargs = ['x0=-50', 'y0=-50', 'dx=50', 'nx=11', 'ny=9']
    names = ['out'] + list(volgrid.OUTPUTS)
    calls = [
        ('by the page\'s defaults', dict(top=tp, dem=dm, **grid), [f'top={tp}', f'dem={dm}'] + gargs),
        ('with every option', dict(top=tp, dem=dh, ztop=75, zbot=-300, dz=20, rbf=0.5, sig=60, maskr=180,
                                   demsig=40, rawrbf=0.1, hang='cells', log=True, **grid),
         [f'top={tp}', f'dem={dh}'] + gargs + ['ztop=75', 'zbot=-300', 'dz=20', 'rbf=0.5', 'sig=60',
                                               'maskr=180', 'demsig=40', 'rawrbf=0.1', 'hang=cells',
                                               'log=y']),
        ('hung from the DEM itself, the field not its log',
         dict(top=tp, dem=dm, ztop=80, zbot=-200, dz=10, sig=0, hang='dem', log=False, **grid),
         [f'top={tp}', f'dem={dm}'] + gargs + ['ztop=80', 'zbot=-200', 'dz=10', 'sig=0', 'hang=dem',
                                               'log=n']),
        ('layers that differ between cells, a DEM with a nodata of its own',
         dict(top=tw, dem=dk, ztop=70, zbot=-250, dz=15, **grid),
         [f'top={tw}', f'dem={dk}'] + gargs + ['ztop=70', 'zbot=-250', 'dz=15']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = {n: f'vl{i}_{n}.rsf' for n in names}
        p    = shell(build, 'volgrid', *argv, *[f'{n}={f}' for n, f in outs.items() if n != 'out'],
                     fld, outs['out'])
        check(f'volgrid {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('volgrid', volgrid.run, fld, **kw)
        check(f'volgrid {what}: run() returns every output by name, out first',
              isinstance(res, dict) and list(res) == names, str(list(res)))
        for n in names:
            same_as_file(f'volgrid {what}, {n}', res[n], outs[n], rsf, np)
            rewritten(f'volgrid {what}, {n}', res[n], outs[n], work, store)
        check(f'volgrid {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and len(heard) == (1, 2, 1, 3)[i]
              and [f'volgrid: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = hear('volgrid', volgrid.run, held_copy(fld, rsf, store, np),
                     top=held_copy(tp, rsf, store, np), dem=held_copy(dm, rsf, store, np), **grid)
    for n in names:
        same_as_file(f'volgrid from stores held in memory, {n}', res[n], f'vl0_{n}.rsf', rsf, np)
    check('volgrid: each result says where it came from',
          all(len(res[n].history) == 1 and res[n].history[0].startswith('# volgrid ')
              and 'top:(memory) dem:(memory)' in res[n].history[0]
              and res[n].history[0].endswith('< (memory)') for n in names),
          str([res[n].history for n in names]))
    held = store.MemoryStore(holes.astype('=f8'), dax)
    was  = np.array(held.array)
    hear('volgrid', volgrid.run, fld, top=tp, dem=held, **grid)
    check('volgrid: run() leaves a DEM held in memory as it was',
          np.array_equal(held.array, was, equal_nan=True))
    for what, kw, argv in [
            ('no layer tops', dict(dem=dm, **grid), [f'dem={dm}'] + gargs),
            ('a grid of one node in x', dict(top=tp, dem=dm, **dict(grid, nx=1)),
             [f'top={tp}', f'dem={dm}'] + gargs[:3] + ['nx=1', 'ny=9']),
            ('a ground it does not have', dict(top=tp, dem=dm, hang='sky', **grid),
             [f'top={tp}', f'dem={dm}'] + gargs + ['hang=sky']),
            ('layer tops of other axes', dict(top=ts, dem=dm, **grid), [f'top={ts}', f'dem={dm}'] + gargs)]:
        got = refused(volgrid.run, fld, **kw)
        p   = shell(build, 'volgrid', *argv, fld, 'vlbad.rsf')
        check(f'volgrid refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'volgrid' and got[2] == '' and p.returncode == 1
              and p.stderr == f'volgrid: {got[1]}\n' and not Path('vlbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')


def gates(build, work):
    '''vsgate, a function from its first commit: two volumes on
    (layer, x, y) in, the gates at elevations out as a table, against
    its command line.'''
    import numpy as np
    from gabbro.io import rsf, store
    from gabbro.passive import vsgate

    rng = np.random.default_rng(20261203)
    nl, nx, ny = 4, 6, 5
    zs  = rng.uniform(900.0, 1100.0, (ny, nx))
    top = np.stack([zs - 300.0 * k for k in range(nl)], axis=-1)
    va  = rng.uniform(800.0, 3000.0, (ny, nx, nl))
    vb  = va * np.exp(0.1 * rng.standard_normal((ny, nx, nl)))
    vb[1, 2] = 0.0
    gax = [rsf.Axis(nl, 1, 0, 'layer', None), rsf.Axis(nx, 100, 0, 'x', 'm'),
           rsf.Axis(ny, 100, 0, 'y', 'm')]

    def put(name, arr, axes=gax, keys=None):
        with rsf.create(name, axes, dtype='float32', pack=True, keys=keys) as w:
            w.array[:] = arr.astype('=f4')
        return name

    a     = put('vga.rsf', va, keys={'jointvs_sens_floor': '0.25'})
    b     = put('vgb.rsf', vb)
    tp    = put('vgtop.rsf', top)
    tb    = put('vgtopb.rsf', top + rng.uniform(-20.0, 20.0, (ny, nx, 1)))
    sn    = put('vgsens.rsf', rng.uniform(0.0, 1.0, (ny, nx, nl)))
    sm    = put('vgsmall.rsf', np.ones((2, 2, nl)),
                axes=[gax[0], rsf.Axis(2, 100, 0, 'x', 'm'), rsf.Axis(2, 100, 0, 'y', 'm')])
    base  = dict(ref=b, top=tp)
    bargs = [f'ref={b}', f'top={tp}']
    full  = dict(reftop=tb, sens=sn, floor=0.3, at=[1000, 500, 0, -2000], tol=0.1)
    calls = [
        ('by the page\'s defaults', base, bargs),
        ('with every option', dict(base, **full),
         bargs + [f'reftop={tb}', f'sens={sn}', 'floor=0.3', 'at=1000,500,0,-2000', 'tol=0.1']),
        ('the floor from the input\'s header', dict(base, sens=sn, at=[950, -100]),
         bargs + [f'sens={sn}', 'at=950,-100']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'vg{i}.rsf'
        p   = shell(build, 'vsgate', *argv, a, out)
        check(f'vsgate {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('vsgate', vsgate.run, a, **kw)
        same_as_file(f'vsgate {what}', res, out, rsf, np)
        rewritten(f'vsgate {what}', res, out, work, store)
        check(f'vsgate {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and len(heard) == len(kw.get('at', vsgate.AT))
              and [f'vsgate: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    held = {k: held_copy(f, rsf, store, np) for k, f in (('ref', b), ('top', tp), ('reftop', tb),
                                                        ('sens', sn))}
    res, _, _ = hear('vsgate', vsgate.run, held_copy(a, rsf, store, np), **dict(full, **held))
    same_as_file('vsgate from stores held in memory', res, 'vg1.rsf', rsf, np)
    check('vsgate: the result carries its band and floor and says where it came from',
          res.header == {'vsgate_tol': '0.1', 'vsgate_floor': '0.3'} and len(res.history) == 1
          and res.history[0].startswith('# vsgate ') and 'ref:(memory) top:(memory)' in res.history[0]
          and res.history[0].endswith('< (memory)'), f'{res.header} {res.history}')
    for what, inp, kw, argv in [
            ('no ref', a, dict(top=tp), [f'top={tp}']),
            ('a ref of other axes', a, dict(base, ref=sm), [f'ref={sm}', f'top={tp}']),
            ('sens without a floor or the input\'s key', b, dict(ref=a, top=tp, sens=sn),
             [f'ref={a}', f'top={tp}', f'sens={sn}']),
            ('a band of zero', a, dict(base, tol=0), bargs + ['tol=0'])]:
        got = refused(vsgate.run, inp, **kw)
        p   = shell(build, 'vsgate', *argv, inp, 'vgbad.rsf')
        check(f'vsgate refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'vsgate' and got[2] == '' and p.returncode == 1
              and p.stderr == f'vsgate: {got[1]}\n' and not Path('vgbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')


def section(text, head):
    '''the lines under the heading that starts with head, up to the next
    heading of its level or above; empty when there is no such heading.'''
    lines = text.splitlines()
    i     = next((k for k, row in enumerate(lines) if row.startswith(head)), None)
    if i is None:
        return ''
    level = len(head) - len(head.lstrip('#'))
    out   = []
    for row in lines[i + 1:]:
        m = re.match(r'(#+) ', row)
        if m and len(m.group(1)) <= level:
            break
        out.append(row)
    return '\n'.join(out)


def gabbro_names(text):
    '''the names the bullet of gabbro gives in parentheses, as a set.'''
    m = re.search(r'^- `gabbro`:(.*?)(?=^- |\Z)', text, re.M | re.S)
    p = re.search(r'\(([^)]*)\)', m.group(1)) if m else None
    return set(re.findall(r'`([^`]+)`', p.group(1))) if p else set()


def promise(gabbro):
    '''what a release keeps of these functions, said the same way by the
    versioning page and the python API page (issue #307).'''
    root = HERE.parent.parent
    ver  = (root / 'docs' / 'versioning.md').read_text()
    api  = (root / 'docs' / 'api' / 'python.md').read_text()
    s22  = section(ver, '### 2.2 ')
    s7   = section(ver, '## 7. ')
    fns  = section(api, '## Tools as functions')
    got  = gabbro_names(s22)
    check('versioning.md sect. 2.2 lists the names of gabbro.__all__, no more and no fewer',
          got == set(gabbro.__all__),
          f'sect. 2.2 {sorted(got)}, __all__ {sorted(gabbro.__all__)}')
    check('[control] the names are read from the bullet of gabbro alone',
          gabbro_names('- `gabbro`: its names (`a`, `b`).\n- `gabbro.io`: (`c`)') == {'a', 'b'})
    check('the python API page says where it documents run() that the functions are '
          'provisional, and links versioning.md',
          'provisional' in fns.lower() and '](../versioning.md' in fns, fns[:300])
    check('versioning.md sect. 7 names run() of gabbro.passive as provisional',
          '`gabbro.passive`' in s7 and '`run()`' in s7 and 'provisional' in s7, s7[:300])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    args  = ap.parse_args()
    build = str(Path(args.build).resolve())
    try:
        import numpy as np
    except ImportError:
        print('test_functions: skipped, numpy is not installed', file=sys.stderr)
        return 0
    import gabbro
    from gabbro import ToolError
    from gabbro.io import rsf, store
    from gabbro.passive import elevslice, membrane, noisecorr, noisesrc, recovery, velbody

    work = Path(tempfile.mkdtemp(prefix='gb-functions-'))
    os.chdir(work)
    v    = make(build, 'v.rsf', 'math', 'n1=5', 'n2=4', 'n3=3', 'd1=100', 'd2=100', 'd3=1',
                'o1=-200', 'o2=-150', 'o3=0', 'result=1000+x1+2*x2+100*x3')
    crd  = make(build, 'coord.rsf', 'math', 'n1=5', 'n2=4', 'n3=3', 'd1=100', 'd2=100', 'd3=1',
                'o1=-200', 'o2=-150', 'o3=0', 'result=-100*x3-x1')
    col  = make(build, 'col.rsf', 'spike', 'n1=3', 'nsp=3', 'k1=1,2,3', 'mag=1500,2500,3500')
    th   = make(build, 'th.rsf', 'math', 'n1=5', 'n2=4', 'n3=3', 'd1=100', 'd2=100', 'd3=1',
                'o1=-200', 'o2=-150', 'o3=0', 'result=100+50*x3')
    zs   = make(build, 'zs.rsf', 'math', 'n1=5', 'n2=4', 'd1=100', 'd2=100', 'o1=-200',
                'o2=-150', 'result=50+0.1*x1')

    ## ---- the store a function returns ---------------------------------
    m = store.MemoryStore(np.arange(6, dtype='f4').reshape(2, 3), [rsf.Axis(3, 0.5, -1.0, 'Time', 's'),
                                                                   rsf.Axis(2)],
                          header={'note': 'kept'}, history=['# made 0.1.0'])
    check('MemoryStore answers the Store interface',
          isinstance(m, store.Store) and m.shape == (2, 3) and m.rsf_shape == (3, 2)
          and m.header == {'note': 'kept'} and m.history == ['# made 0.1.0'])
    try:
        store.MemoryStore(np.zeros((3, 2)), [rsf.Axis(3), rsf.Axis(2)])
        ok = False
    except ValueError:
        ok = True
    check('MemoryStore refuses an array its axes do not describe', ok)
    store.write('m.rsf', m, pack=True)
    back = rsf.open('m.rsf')
    check('write() puts a store to an rsf file: samples, axes, free keys, history',
          np.array_equal(np.asarray(back.array), m.array) and tuple(back.axes) == m.axes
          and back.header.get('note') == 'kept' and back.history == ['# made 0.1.0'],
          f'{back.header} {back.history}')
    check('as_store takes a path and a store, and nothing else',
          isinstance(store.as_store('m.rsf'), rsf.RsfFile) and store.as_store(m) is m)
    try:
        store.as_store(np.zeros(3))
        ok = False
    except TypeError:
        ok = True
    check('as_store refuses a bare array: it has no axes', ok)
    check('ToolError is a ValueError and names its tool',
          issubclass(ToolError, ValueError) and gabbro.ToolError is ToolError
          and ToolError('velbody', 'need rad >= 0').tool == 'velbody'
          and str(ToolError('velbody', 'need rad >= 0')) == 'need rad >= 0')
    promise(gabbro)

    ## ---- the memory budget, and a result too large for memory ---------
    slurm = ('SLURM_MEM_PER_NODE', 'SLURM_MEM_PER_CPU', 'SLURM_CPUS_ON_NODE')
    saved = {k: os.environ.pop(k, None) for k in slurm}
    try:
        os.environ['SLURM_MEM_PER_NODE'] = '100'
        node = store.mem_budget()
        del os.environ['SLURM_MEM_PER_NODE']
        os.environ.update(SLURM_MEM_PER_CPU='10', SLURM_CPUS_ON_NODE='4')
        cpu = store.mem_budget()
    finally:
        for k, val in saved.items():
            os.environ.pop(k, None)
            if val is not None:
                os.environ[k] = val
    check('mem_budget takes the slurm job\'s memory as the C tools do: 0.7 of SLURM_MEM_PER_NODE, '
          'else of SLURM_MEM_PER_CPU times SLURM_CPUS_ON_NODE, at least 64 MB',
          node == int(100 * 1048576 * 0.7) and cpu == 64 << 20, f'{node} {cpu}')
    small = store.result_array((4, 5), '=c8')
    with small_budget(store):
        big = store.result_array((4, 5), '=c8')
    check('result_array: zeros in memory within half the budget, in a mapped temporary file beyond it',
          not file_backed(small) and file_backed(big) and big.shape == small.shape == (4, 5)
          and big.dtype == small.dtype == np.dtype('=c8') and not big.any() and not small.any(),
          f'{type(small)} {type(big)}')

    ## ---- velbody -------------------------------------------------------
    calls = [
        ('null',   dict(op='null', x0=20, y0=-30, rad=150, r1=200, r2=320),
         ['op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=200', 'r2=320']),
        ('null with r1 left to rad', dict(x0=20, y0=-30, rad=150, r2=320),
         ['x0=20', 'y0=-30', 'rad=150', 'r2=320']),
        ('scale',  dict(op='scale', x0=20, y0=-30, rad=250, fac=0.8, amin=1, amax=2),
         ['op=scale', 'x0=20', 'y0=-30', 'rad=250', 'fac=0.8', 'amin=1', 'amax=2']),
        ('scale by coord=', dict(op='scale', x0=20, y0=-30, rad=250, fac=1.2, amin=-500, amax=0,
                                 coord=crd),
         ['op=scale', 'x0=20', 'y0=-30', 'rad=250', 'fac=1.2', 'amin=-500', 'amax=0',
          f'coord={crd}']),
        ('column', dict(op='column', col=col), ['op=column', f'col={col}']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'vb{i}.rsf'
        p   = shell(build, 'velbody', *argv, v, out)
        check(f'velbody {what}: the command line runs', p.returncode == 0, p.stderr)
        heard = Heard()
        logging.getLogger('gabbro.tool.velbody').addHandler(heard)
        logging.getLogger('gabbro.tool.velbody').setLevel(logging.INFO)
        res, printed = quiet(velbody.run, v, **kw)
        logging.getLogger('gabbro.tool.velbody').removeHandler(heard)
        same_as_file(f'velbody {what}', res, out, rsf, np)
        rewritten(f'velbody {what}', res, out, work, store)
        check(f'velbody {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'velbody: {x}' for x in heard.lines] == p.stderr.splitlines(),
              f'{printed!r} {heard.lines} vs {p.stderr!r}')
    held = store.MemoryStore(np.asarray(rsf.open(v).array).copy(), rsf.open(v).axes)
    res, _ = quiet(velbody.run, held, op='scale', x0=20, y0=-30, rad=250, fac=0.8, amin=1, amax=2)
    same_as_file('velbody from a store held in memory', res, 'vb2.rsf', rsf, np)
    check('velbody: the result says where it came from',
          len(res.history) == 1 and res.history[0].startswith('# velbody ')
          and 'fac:0.8' in res.history[0] and res.history[0].endswith('< (memory)'),
          str(res.history))
    for what, kw, words in [
            ('a missing x0', dict(op='null', y0=-30, rad=150, r2=320), 'x0= must be given'),
            ('a negative rad', dict(op='null', x0=0, y0=0, rad=-1, r2=320), 'need rad >= 0'),
            ('an empty ring', dict(op='null', x0=20, y0=-30, rad=150, r1=5000, r2=6000),
             'no cell holds a value between 5000 and 6000 m of (20, -30)'),
            ('an op it does not have', dict(op='melt'), 'op=melt is not one of null, scale, column')]:
        try:
            _, printed = quiet(velbody.run, v, **kw)
            got = None
        except ToolError as e:
            got, printed = (e.tool, str(e)), ''
        check(f'velbody refuses {what} as ToolError, in the command line\'s words',
              got == ('velbody', words) and printed == '', f'{got} {printed!r}')
    p = shell(build, 'velbody', 'op=null', 'x0=0', 'y0=0', 'rad=-1', 'r2=320', v, 'vbbad.rsf')
    check('velbody: the command line prints that sentence after its name, exits 1, leaves nothing',
          p.returncode == 1 and p.stderr == 'velbody: need rad >= 0\n'
          and not Path('vbbad.rsf').exists(), f'{p.returncode} {p.stderr!r}')

    ## ---- elevslice -----------------------------------------------------
    for i, at in enumerate([[0, -100, -200], [40, 0, -75, -400], [-10]]):
        out = f'es{i}.rsf'
        p   = shell(build, 'elevslice', f'th={th}', f'zs={zs}', 'at=' + ','.join(str(z) for z in at),
                    v, out)
        check(f'elevslice at={at}: the command line runs', p.returncode == 0, p.stderr)
        heard = Heard()
        logging.getLogger('gabbro.tool.elevslice').addHandler(heard)
        logging.getLogger('gabbro.tool.elevslice').setLevel(logging.INFO)
        res, printed = quiet(elevslice.run, v, th=th, zs=zs, at=at)
        logging.getLogger('gabbro.tool.elevslice').removeHandler(heard)
        same_as_file(f'elevslice at={at}', res, out, rsf, np)
        rewritten(f'elevslice at={at}', res, out, work, store)
        check(f'elevslice at={at}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'elevslice: {x}' for x in heard.lines] == p.stderr.splitlines(),
              f'{printed!r} {heard.lines} vs {p.stderr!r}')
    res, _ = quiet(elevslice.run, rsf.open(v), th=rsf.open(th), zs=rsf.open(zs), at=(0, -100, -200))
    same_as_file('elevslice from opened files', res, 'es0.rsf', rsf, np)
    for what, kw, words in [
            ('a missing th', dict(zs=zs, at=[0]), 'th= must be given'),
            ('no elevation', dict(th=th, zs=zs, at=[]), 'at= lists no elevation'),
            ('a zs of several slices', dict(th=th, zs=th, at=[0]),
             'zs= must be one slice on the column model\'s x and y')]:
        try:
            quiet(elevslice.run, v, **kw)
            got = None
        except ToolError as e:
            got = (e.tool, str(e))
        check(f'elevslice refuses {what} as ToolError, in the command line\'s words',
              got == ('elevslice', words), str(got))

    ## ---- noisesrc: no input, a table out -----------------------------
    calls = [
        ('the page\'s call', dict(x0=-410, y0=1658, r1=8000, r2=15000, seeds=[1, 2, 3, 4, 5],
                                 xloc=-410, yloc=1658),
         ['x0=-410', 'y0=1658', 'r1=8000', 'r2=15000', 'seeds=1,2,3,4,5', 'xloc=-410', 'yloc=1658']),
        ('two seeds from another offset', dict(x0=1.5, y0=-2.5, r1=10, r2=20, nsrc=7, seeds=(3, 9),
                                               seedpos=17),
         ['x0=1.5', 'y0=-2.5', 'r1=10', 'r2=20', 'nsrc=7', 'seeds=3,9', 'seedpos=17']),
        ('one seed by default', dict(x0=0, y0=0, r1=0, r2=1000, nsrc=2),
         ['x0=0', 'y0=0', 'r1=0', 'r2=1000', 'nsrc=2']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'ns{i}.rsf'
        p   = shell(build, 'noisesrc', *argv, f'out={out}')
        check(f'noisesrc {what}: the command line runs', p.returncode == 0, p.stderr)
        heard = Heard()
        logging.getLogger('gabbro.tool.noisesrc').addHandler(heard)
        logging.getLogger('gabbro.tool.noisesrc').setLevel(logging.INFO)
        res, printed = quiet(noisesrc.run, **kw)
        logging.getLogger('gabbro.tool.noisesrc').removeHandler(heard)
        same_as_file(f'noisesrc {what}', res, out, rsf, np)
        rewritten(f'noisesrc {what}', res, out, work, store)
        check(f'noisesrc {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'noisesrc: {x}' for x in heard.lines] == p.stderr.splitlines(),
              f'{printed!r} {heard.lines} vs {p.stderr!r}')
    for what, kw, words in [
            ('r1 at r2', dict(x0=0, y0=0, r1=5, r2=5), 'need 0 <= r1 < r2'),
            ('seed 0, the local source\'s group', dict(x0=0, y0=0, r1=0, r2=5, seeds=[0]),
             'need nsrc >= 1 and distinct seeds of at least 1 (group 0 is the local source)'),
            ('a seed that is not whole', dict(x0=0, y0=0, r1=0, r2=5, seeds=[1.5]),
             'seeds= takes integers'),
            ('xloc without yloc', dict(x0=0, y0=0, r1=0, r2=5, xloc=1), 'xloc= and yloc= go together')]:
        try:
            quiet(noisesrc.run, **kw)
            got = None
        except ToolError as e:
            got = (e.tool, str(e))
        check(f'noisesrc refuses {what} as ToolError, in the command line\'s words',
              got == ('noisesrc', words), str(got))

    ## ---- membrane: a sparse solve per frequency, scipy needed ---------
    srcs = 'srcs.rsf'
    p    = shell(build, 'noisesrc', 'x0=0', 'y0=0', 'r1=1000', 'r2=2000', 'nsrc=6', 'seeds=1,2',
                 'xloc=100', 'yloc=-50', f'out={srcs}')
    check('noisesrc makes the targets of membrane and noisecorr', p.returncode == 0, p.stderr)
    recs = make(build, 'recs.rsf', 'math', 'n1=2', 'n2=2', 'result=-300+500*x1+700*x2-1000*x1*x2')
    try:
        import scipy                                           # noqa: F401
        have_scipy = True
    except ImportError:
        have_scipy = False
        print('test_functions: membrane skipped, scipy is not importable (the tool refuses '
              'without it)', file=sys.stderr)
    if have_scipy:
        c = make(build, 'c.rsf', 'math', 'n1=4', 'n2=3', 'n3=2', 'd1=1000', 'd2=1000', 'd3=0.25',
                 'o1=-1500', 'o2=-1000', 'o3=0.5', 'result=1000+100*x3+0.05*x1')
        tabs  = [f'recs={recs}', f'srcs={srcs}']
        calls = [
            ('by the page\'s defaults', dict(recs=recs, srcs=srcs), tabs),
            ('on a grid of its own', dict(recs=recs, srcs=srcs, ppw=6, hmax=150, xc=0, yc=0, half=2500,
                                          pmlwl=1.5, pmlmin=8, rpml=1e-4, leaf=16, chunk=1),
             tabs + ['ppw=6', 'hmax=150', 'xc=0', 'yc=0', 'half=2500', 'pmlwl=1.5', 'pmlmin=8',
                     'rpml=1e-4', 'leaf=16', 'chunk=1']),
            ('in two processes', dict(recs=recs, srcs=srcs, nproc=2), tabs + ['nproc=2']),
        ]
        for i, (what, kw, argv) in enumerate(calls):
            out = f'mb{i}.rsf'
            p   = shell(build, 'membrane', *argv, c, out)
            check(f'membrane {what}: the command line runs', p.returncode == 0, p.stderr)
            res, printed, heard = hear('membrane', membrane.run, c, **kw)
            same_as_file(f'membrane {what}', res, out, rsf, np)
            rewritten(f'membrane {what}', res, out, work, store)
            check(f'membrane {what}: run() prints nothing and reports the command line\'s stderr line',
                  printed == '' and len(heard) == 1
                  and untimed([f'membrane: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
                  f'{printed!r} {heard} vs {p.stderr!r}')
        p = shell(build, 'membrane', *tabs, 'verbose=y', c, 'mbv.rsf')
        _, _, heard = hear('membrane', membrane.run, c, recs=recs, srcs=srcs, level=logging.DEBUG)
        check('membrane: run() reports each frequency at DEBUG, the lines verbose=y prints',
              len(heard) == 3
              and untimed([f'membrane: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
              f'{heard} vs {p.stderr!r}')
        res, _, _ = hear('membrane', membrane.run, held_copy(c, rsf, store, np),
                         recs=held_copy(recs, rsf, store, np), srcs=held_copy(srcs, rsf, store, np))
        same_as_file('membrane from stores held in memory', res, 'mb0.rsf', rsf, np)
        check('membrane: the result says where it came from',
              len(res.history) == 1 and res.history[0].startswith('# membrane ')
              and 'recs:(memory)' in res.history[0] and res.history[0].endswith('< (memory)'),
              str(res.history))
        check('membrane: a small result is held in memory', not file_backed(res.array))
        with small_budget(store):
            res, _, _ = hear('membrane', membrane.run, c, recs=recs, srcs=srcs)
            rc, _ = quiet(membrane.main, tabs + [c, 'mbf.rsf', 'pack=y'])
        check('membrane: over the budget the result is held in a temporary file',
              file_backed(res.array), str(type(res.array)))
        same_as_file('membrane held in a temporary file', res, 'mb0.rsf', rsf, np)
        rewritten('membrane held in a temporary file', res, 'mb0.rsf', work, store)
        check('membrane: the command line over the budget writes the file it writes in memory',
              rc == 0 and Path('mbf.rsf').read_bytes() == Path('mb0.rsf').read_bytes(), str(rc))
        for what, kw, argv in [
                ('no stations', dict(srcs=srcs), [f'srcs={srcs}']),
                ('a grid that leaves a target out', dict(recs=recs, srcs=srcs, half=10),
                 tabs + ['half=10'])]:
            got = refused(membrane.run, c, **kw)
            p   = shell(build, 'membrane', *argv, c, 'mbbad.rsf')
            check(f'membrane refuses {what} as ToolError in the command line\'s words, printing nothing',
                  got is not None and got[0] == 'membrane' and got[2] == '' and p.returncode == 1
                  and p.stderr == f'membrane: {got[1]}\n' and not Path('mbbad.rsf').exists(),
                  f'{got} {p.returncode} {p.stderr!r}')

    ## ---- noisecorr: Green's functions in, correlations out -------------
    rng = np.random.default_rng(5)
    gv  = (rng.standard_normal((6, 13, 3)) + 1j * rng.standard_normal((6, 13, 3))).astype('=c8')
    gax = [rsf.Axis(3, 1.0, 0.0, 'Station', None), rsf.Axis(13, 1.0, 0.0, 'Target', None),
           rsf.Axis(6, 0.1, 0.5, 'Frequency', 'Hz')]
    with rsf.create('g.rsf', gax, dtype='complex64', pack=True) as w:
        w.array[:] = gv
    g     = 'g.rsf'
    calls = [
        ('by the page\'s defaults', dict(srcs=srcs), [f'srcs={srcs}']),
        ('with the local source and a stack', dict(srcs=srcs, seed=2, pow1=0.2, pow2=0.6, f1=0.55, f2=0.7,
                                                   nstack=50, seedph=7, ntaper=1, maxlag=4, dt=0.5,
                                                   chunk=1),
         [f'srcs={srcs}', 'seed=2', 'pow1=0.2', 'pow2=0.6', 'f1=0.55', 'f2=0.7', 'nstack=50', 'seedph=7',
          'ntaper=1', 'maxlag=4', 'dt=0.5', 'chunk=1']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'nc{i}.rsf'
        p   = shell(build, 'noisecorr', *argv, g, out)
        check(f'noisecorr {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('noisecorr', noisecorr.run, g, **kw)
        same_as_file(f'noisecorr {what}', res, out, rsf, np)
        rewritten(f'noisecorr {what}', res, out, work, store)
        check(f'noisecorr {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and len(heard) == 1
              and untimed([f'noisecorr: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
              f'{printed!r} {heard} vs {p.stderr!r}')
    p = shell(build, 'noisecorr', f'srcs={srcs}', 'verbose=y', g, 'ncv.rsf')
    _, _, heard = hear('noisecorr', noisecorr.run, g, srcs=srcs, level=logging.DEBUG)
    check('noisecorr: run() reports each frequency at DEBUG, the lines verbose=y prints',
          len(heard) == 7
          and untimed([f'noisecorr: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
          f'{heard} vs {p.stderr!r}')
    res, _, _ = hear('noisecorr', noisecorr.run, store.MemoryStore(gv, gax),
                     srcs=held_copy(srcs, rsf, store, np))
    same_as_file('noisecorr from stores held in memory', res, 'nc0.rsf', rsf, np)
    check('noisecorr: the result carries the block\'s name and says where it came from',
          res.header == {'xcorr_blocks': 'ZZ'} and len(res.history) == 1
          and res.history[0].startswith('# noisecorr ') and 'srcs:(memory)' in res.history[0]
          and res.history[0].endswith('< (memory)'), f'{res.header} {res.history}')
    check('noisecorr: a small result is held in memory', not file_backed(res.array))
    with small_budget(store):
        res, _, _ = hear('noisecorr', noisecorr.run, g, srcs=srcs)
        rc, _ = quiet(noisecorr.main, [f'srcs={srcs}', g, 'ncf.rsf', 'pack=y'])
    check('noisecorr: over the budget the result is held in a temporary file',
          file_backed(res.array), str(type(res.array)))
    same_as_file('noisecorr held in a temporary file', res, 'nc0.rsf', rsf, np)
    rewritten('noisecorr held in a temporary file', res, 'nc0.rsf', work, store)
    check('noisecorr: the command line over the budget writes the file it writes in memory',
          rc == 0 and Path('ncf.rsf').read_bytes() == Path('nc0.rsf').read_bytes(), str(rc))
    for what, args, kw, argv in [
            ('a real volume', [v], dict(srcs=srcs), [f'srcs={srcs}', v]),
            ('a seed the table does not hold', [g], dict(srcs=srcs, seed=4), [f'srcs={srcs}', 'seed=4', g])]:
        got = refused(noisecorr.run, *args, **kw)
        p   = shell(build, 'noisecorr', *argv, 'ncbad.rsf')
        check(f'noisecorr refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'noisecorr' and got[2] == '' and p.returncode == 1
              and p.stderr == f'noisecorr: {got[1]}\n' and not Path('ncbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- recovery: several fields in, a table out ----------------------
    grid = ['n1=5', 'n2=5', 'd1=100', 'd2=100', 'o1=-200', 'o2=-200', 'o3=0.4']
    rec  = make(build, 'rec.rsf', 'math', *grid, 'n3=3', 'd3=0.1', 'result=1000+x1+2*x2+100*x3')
    rec0 = make(build, 'rec0.rsf', 'math', *grid, 'n3=3', 'd3=0.1', 'result=1000+0.5*x1+300*x3')
    ref  = make(build, 'ref.rsf', 'math', *grid, 'n3=5', 'd3=0.05', 'result=1000-x2+50*x3+0.001*x1*x1')
    ref0 = make(build, 'ref0.rsf', 'math', *grid, 'n3=3', 'd3=0.1', 'result=1000+40*x3')
    zone = dict(xz=[0, 100], yz=[0, -100], rz=[150, 120], xr=0, yr=0, r1=200, r2=300)
    args = ['xz=0,100', 'yz=0,-100', 'rz=150,120', 'xr=0', 'yr=0', 'r1=200', 'r2=300']
    calls = [
        ('against a reference on a finer axis 3', dict(ref=ref, **zone), [f'ref={ref}'] + args),
        ('with both nulls and amin', dict(ref=ref, rec0=rec0, ref0=ref0, amin=0.01, **zone),
         [f'ref={ref}', f'rec0={rec0}', f'ref0={ref0}', 'amin=0.01'] + args),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'rc{i}.rsf'
        p   = shell(build, 'recovery', *argv, rec, out)
        check(f'recovery {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('recovery', recovery.run, rec, **kw)
        same_as_file(f'recovery {what}', res, out, rsf, np)
        rewritten(f'recovery {what}', res, out, work, store)
        check(f'recovery {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'recovery: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = hear('recovery', recovery.run, held_copy(rec, rsf, store, np),
                     ref=held_copy(ref, rsf, store, np), **zone)
    same_as_file('recovery from stores held in memory', res, 'rc0.rsf', rsf, np)
    check('recovery: the result says where it came from',
          len(res.history) == 1 and res.history[0].startswith('# recovery ')
          and 'ref:(memory) xz:0,100 yz:0,-100 rz:150,120' in res.history[0]
          and res.history[0].endswith('< (memory)'), str(res.history))
    for what, kw, argv in [
            ('no reference', zone, args),
            ('zone lists of unequal length', dict(zone, ref=ref, rz=[150]),
             [f'ref={ref}', 'rz=150'] + args[:2] + args[3:])]:
        got = refused(recovery.run, rec, **kw)
        p   = shell(build, 'recovery', *argv, rec, 'rcbad.rsf')
        check(f'recovery refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'recovery' and got[2] == '' and p.returncode == 1
              and p.stderr == f'recovery: {got[1]}\n' and not Path('rcbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    gates(build, work)
    volumes(build, work)
    geometry_tables(build, work)
    delay_times(build, work)

    location(build, work)
    source_location(build, work, rsf, store, np)
    refraction(build, work, rsf, store, np)
    surface_waves(build, work, rsf, store, np)
    missing_files(build)
    launcher(build, work)

    ## ---- pickdisp: a correlation volume in, curves and four side outputs out
    from gabbro.passive import pickdisp
    lag  = -4.0 + 0.01 * np.arange(801)
    sta  = np.array([[0.0, 0.0], [1000.0, 0.0], [1300.0, 1500.0]])
    vol  = np.zeros((3, 3, 801))
    for m in range(3):
        for k in range(3):
            tt = np.hypot(*(sta[k] - sta[m])) / 1000.0
            for t0 in ((tt, -tt) if tt > 0 else ()):
                vol[m, k] += np.exp(-((lag - t0) / 0.15) ** 2) * np.cos(8 * np.pi * (lag - t0))
    pax = [rsf.Axis(801, 0.01, -4.0, 'Lag', 's'), rsf.Axis(3), rsf.Axis(3)]
    with rsf.create('pdc.rsf', pax, dtype='float32', pack=True) as w:
        w.array[:] = vol
    pdc   = 'pdc.rsf'
    precs = make(build, 'pdrecs.rsf', 'spike', 'n1=2', 'n2=3', 'nsp=3', 'k1=1,1,2', 'k2=2,3,3',
                 'mag=1000,1300,1500')
    pref  = make(build, 'pdref.rsf', 'spike', 'n1=2', 'n2=2', 'nsp=4', 'k1=1,2,1,2', 'k2=1,1,2,2',
                 'mag=1,1000,8,1000')
    ## the same reference as the curve pickpanel writes: one axis in Hz,
    ## a velocity per bin, the bin at 0 Hz zero and left out (issue #358)
    pcur  = make(build, 'pdcur.rsf', 'math', 'n1=9', 'd1=1', 'o1=0', 'unit1=Hz',
                 'result=1000*x1/(x1+1e-30)')
    band  = dict(recs=precs, ref=pref, fmin=1, fmax=6, vmin=500, vmax=2000, df=0.5)
    bargs = [f'recs={precs}', f'ref={pref}', 'fmin=1', 'fmax=6', 'vmin=500', 'vmax=2000', 'df=0.5']
    names = ['out'] + list(pickdisp.OUTPUTS)
    calls = [
        ('by the page\'s defaults', band, bargs),
        ('the fallback forced, re-picked', dict(band, tier='2', repick=True, xstep=0.1, nstep=4,
                                                 maxiter=2),
         bargs + ['tier=2', 'repick=y', 'xstep=0.1', 'nstep=4', 'maxiter=2']),
        ('a horizontal kernel on a block by index', dict(band, kernel='dj1', block=0, nv=101,
                                                         vfmin=600, vfmax=1800, pad=1024),
         bargs + ['kernel=dj1', 'block=0', 'nv=101', 'vfmin=600', 'vfmax=1800', 'pad=1024']),
        ('a reference on one axis in Hz', dict(band, ref=pcur),
         bargs[:1] + [f'ref={pcur}'] + bargs[2:]),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = {n: f'pd{i}_{n}.rsf' for n in names}
        p    = shell(build, 'pickdisp', *argv, *[f'{n}={f}' for n, f in outs.items() if n != 'out'],
                     pdc, outs['out'])
        check(f'pickdisp {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('pickdisp', pickdisp.run, pdc, **kw)
        check(f'pickdisp {what}: run() returns every output by name, out first',
              isinstance(res, dict) and list(res) == names, str(list(res)))
        for n in names:
            same_as_file(f'pickdisp {what}, {n}', res[n], outs[n], rsf, np)
            rewritten(f'pickdisp {what}, {n}', res[n], outs[n], work, store)
        check(f'pickdisp {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'pickdisp: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    check('pickdisp a reference on one axis in Hz: the bin left out is said, and the curves '
          'are those of the pairs',
          heard == [f'ref={pcur}: 1 of its 9 frequency bins are zero, outside the curve, and '
                    'left out', '3 pairs picked (0 by the fallback), 0 dropped']
          and np.asarray(rsf.open('pd3_out.rsf').array).tobytes()
          == np.asarray(rsf.open('pd0_out.rsf').array).tobytes(), str(heard))
    res, _, _ = hear('pickdisp', pickdisp.run, pdc,
                     **dict(band, ref=held_copy(pcur, rsf, store, np)))
    same_as_file('pickdisp from a reference on one axis in Hz held in memory, out', res['out'],
                 'pd3_out.rsf', rsf, np)
    res, _, _ = hear('pickdisp', pickdisp.run, held_copy(pdc, rsf, store, np),
                     **dict(band, recs=held_copy(precs, rsf, store, np)))
    for n in names:
        same_as_file(f'pickdisp from stores held in memory, {n}', res[n], f'pd0_{n}.rsf', rsf, np)
    check('pickdisp: the curves carry the kernel, and every output says where it came from',
          res['out'].header == {'pickdisp_kernel': 'j0'}
          and all(len(res[n].history) == 1 and res[n].history[0].startswith('# pickdisp ')
                  and 'recs:(memory)' in res[n].history[0]
                  and res[n].history[0].endswith('< (memory)') for n in names),
          f'{res["out"].header} {res["out"].history}')
    for what, kw, argv in [
            ('no reference curve', dict(band, ref=None), bargs[:1] + bargs[2:]),
            ('a transform shorter than the lag axis', dict(band, pad=100), bargs + ['pad=100']),
            ('a quality floor outside [-1, 1]', dict(band, qfloor=2), bargs + ['qfloor=2'])]:
        got = refused(pickdisp.run, pdc, **kw)
        p   = shell(build, 'pickdisp', *argv, pdc, 'pdbad.rsf')
        check(f'pickdisp refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'pickdisp' and got[2] == '' and p.returncode == 1
              and p.stderr == f'pickdisp: {got[1]}\n' and not Path('pdbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    ## repick as a bool or as the command line spells it, on a reference
    ## 300 m/s off the data, so the re-pick moves the curves
    pref2 = make(build, 'pdref2.rsf', 'spike', 'n1=2', 'n2=2', 'nsp=4', 'k1=1,2,1,2', 'k2=1,1,2,2',
                 'mag=1,1300,8,1300')
    off   = dict(band, ref=pref2, tier='1')
    oargs = [bargs[0], f'ref={pref2}'] + bargs[2:] + ['tier=1']
    for flag in ('n', 'y'):
        p = shell(build, 'pickdisp', *oargs, f'repick={flag}', pdc, f'pdr{flag}.rsf')
        check(f'pickdisp repick={flag} off the data: the command line runs', p.returncode == 0,
              p.stderr)
    check('[control] pickdisp: the re-pick moves these curves',
          np.asarray(rsf.open('pdrn.rsf').array).tobytes()
          != np.asarray(rsf.open('pdry.rsf').array).tobytes())
    for val, flag in ((False, 'n'), ('n', 'n'), ('false', 'n'), ('0', 'n'),
                      (True, 'y'), ('y', 'y'), ('TRUE', 'y'), ('1', 'y')):
        res, _, _ = hear('pickdisp', pickdisp.run, pdc, **dict(off, repick=val))
        same_as_file(f'pickdisp repick={val!r}', res['out'], f'pdr{flag}.rsf', rsf, np)
        check(f'pickdisp repick={val!r}: the history line says repick:{flag}',
              f'repick:{flag}' in res['out'].history[0].split(), res['out'].history[0])
    got = refused(pickdisp.run, pdc, **dict(off, repick='yes'))
    check('pickdisp refuses a repick= it cannot read as ToolError, printing nothing',
          got == ('pickdisp', "repick= takes y or n, not 'yes'", ''), str(got))

    ## ---- raytomo: pickdisp's curves in, a map and five side outputs out
    from gabbro.passive import raytomo
    omp  = os.environ.get('OMP_NUM_THREADS')
    gbc  = os.environ.pop('GB_CPUS', None)                 # read ahead of it (issue #435)
    os.environ['OMP_NUM_THREADS'] = '1'                    # no pool of workers in this process
    pool_counts('raytomo', raytomo)
    cv, pp = 'pd0_out.rsf', 'pd0_pairout.rsf'
    grid   = dict(pairs=pp, nx=5, ny=4, minrays=2)
    gargs  = [f'pairs={pp}', 'nx=5', 'ny=4', 'minrays=2']
    names  = ['out'] + list(raytomo.OUTPUTS)
    calls  = [
        ('by the page\'s defaults', grid, gargs),
        ('a fixed weight, first differences and bounds',
         dict(grid, epsmode='fixed', rdamp=100, reg='diff', vref='median', vmin=900, vmax=1100, ndamp=1),
         gargs + ['epsmode=fixed', 'rdamp=100', 'reg=diff', 'vref=median', 'vmin=900', 'vmax=1100',
                  'ndamp=1']),
        ('a velocity for the reference and a cap on the iterations',
         dict(grid, epsmode='coverage', rdamp=50, vref=1000, niter=3, tol=0),
         gargs + ['epsmode=coverage', 'rdamp=50', 'vref=1000', 'niter=3', 'tol=0']),
        ('a grid given whole', dict(pairs=pp, nx=2, ny=1, dx=1000, dy=2500, ox=-500, oy=-500,
                                    epsmode='fixed', minrays=1),
         [f'pairs={pp}', 'nx=2', 'ny=1', 'dx=1000', 'dy=2500', 'ox=-500', 'oy=-500', 'epsmode=fixed',
          'minrays=1']),
        ('every frequency short of rays', dict(pairs=pp, nx=5, ny=4), [f'pairs={pp}', 'nx=5', 'ny=4']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = {n: f'rt{i}_{n}.rsf' for n in names}
        p    = shell(build, 'raytomo', *argv, *[f'{n}={f}' for n, f in outs.items() if n != 'out'],
                     cv, outs['out'])
        check(f'raytomo {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('raytomo', raytomo.run, cv, **kw)
        check(f'raytomo {what}: run() returns every output by name, out first',
              isinstance(res, dict) and list(res) == names, str(list(res)))
        for n in names:
            same_as_file(f'raytomo {what}, {n}', res[n], outs[n], rsf, np)
            rewritten(f'raytomo {what}, {n}', res[n], outs[n], work, store)
        check(f'raytomo {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'raytomo: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = hear('raytomo', raytomo.run, held_copy(cv, rsf, store, np),
                     **dict(grid, pairs=held_copy(pp, rsf, store, np)))
    for n in names:
        same_as_file(f'raytomo from stores held in memory, {n}', res[n], f'rt0_{n}.rsf', rsf, np)
    check('raytomo: the map carries the iterations, and every output says where it came from',
          list(res['out'].header) == ['raytomo_iters', 'raytomo_relres']
          and all(len(res[n].history) == 1 and res[n].history[0].startswith('# raytomo ')
                  and 'pairs:(memory)' in res[n].history[0]
                  and res[n].history[0].endswith('< (memory)') for n in names),
          f'{res["out"].header} {res["out"].history}')
    for what, kw, argv in [
            ('no grid', dict(pairs=pp), [f'pairs={pp}']),
            ('too few cells for the default grid', dict(grid, nx=2), [f'pairs={pp}', 'nx=2', 'ny=4']),
            ('a reference that is not a velocity', dict(grid, vref='fast'), gargs + ['vref=fast'])]:
        got = refused(raytomo.run, cv, **kw)
        p   = shell(build, 'raytomo', *argv, cv, 'rtbad.rsf')
        check(f'raytomo refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'raytomo' and got[2] == '' and p.returncode == 1
              and p.stderr == f'raytomo: {got[1]}\n' and not Path('rtbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    try:
        got = refused(raytomo.run, cv, **dict(grid, vref=None))
    except TypeError as e:
        got = ('TypeError', str(e), '')
    check('raytomo refuses vref=None as ToolError in the words of vref=fast, printing nothing',
          got == ('raytomo', 'vref=None is not mean, median, or a velocity', ''), str(got))
    ## double curves (issue #195): run() on a float64 store held in
    ## memory is the command line on the same curves as native_double
    c32 = rsf.open(cv)
    c64 = np.asarray(c32.array, dtype='f8') * (1.0 + 1e-9)
    with rsf.create('cv64.rsf', c32.axes, dtype='float64', pack=True) as w:
        w.array[:] = c64
    outs = {n: f'rt64_{n}.rsf' for n in names}
    p    = shell(build, 'raytomo', *gargs, *[f'{n}={f}' for n, f in outs.items() if n != 'out'],
                 'cv64.rsf', outs['out'])
    check('raytomo on double curves: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = hear('raytomo', raytomo.run, store.MemoryStore(c64.copy(), c32.axes), **grid)
    if p.returncode == 0:
        for n in names:
            same_as_file(f'raytomo on a float64 store held in memory, {n}', r64[n], outs[n], rsf, np)
        check('raytomo: float64 curves give float64 outputs but hitsout=, as the command line writes them',
              all(r64[n].dtype == (np.float32 if n == 'hitsout' else np.float64) for n in names)
              and all(rsf.open(outs[n]).data_format == ('native_float' if n == 'hitsout' else 'native_double')
                      for n in names), str([r64[n].dtype for n in names]))
    ## a store that answers only the Store interface, which has no dtype
    ## (issue #195): run() takes the type from its array, as it ran before

    class Plain(store.Store):
        def __init__(self, path):
            f = rsf.open(path)
            self._a, self._ax = np.asarray(f.array).copy(), tuple(f.axes)
        axes      = property(lambda self: self._ax)
        shape     = property(lambda self: self._a.shape)
        rsf_shape = property(lambda self: tuple(a.n for a in self._ax))
        header    = property(lambda self: {})
        history   = property(lambda self: [])
        array     = property(lambda self: self._a)
    try:
        res, _, _ = hear('raytomo', raytomo.run, Plain(cv), **dict(grid, pairs=Plain(pp)))
    except AttributeError as exc:
        res = None
        check('raytomo on stores of the bare Store interface: run() runs', False, repr(exc))
    if res is not None:
        for n in names:
            same_as_file(f'raytomo on stores of the bare Store interface, {n}', res[n], f'rt0_{n}.rsf', rsf, np)
    ## run() from a script that does not guard its top level, on two
    ## workers: the pool forks them, so the script is not imported again
    Path('rtpool.py').write_text(
        'import sys\n'
        f'sys.path.insert(0, {str(HERE.parent.parent / "python")!r})\n'
        'from gabbro.io import store\n'
        'from gabbro.passive import raytomo\n'
        f'res = raytomo.run({cv!r}, pairs={pp!r}, nx=5, ny=4, minrays=2)\n'
        'for n, s in res.items():\n'
        '    store.write(f"rtpool_{n}.rsf", s, pack=True)\n'
        'print(raytomo.task_cpus())\n')
    ## the two from GB_CPUS over OMP_NUM_THREADS=1, as gb run starts it
    p = subprocess.run([sys.executable, '-B', 'rtpool.py'], capture_output=True, text=True,
                       env={**os.environ, 'OMP_NUM_THREADS': '1', 'GB_CPUS': '2'})
    check('raytomo.run() on a pool of two from an unguarded script runs, printing nothing else',
          p.returncode == 0 and p.stdout == '2\n' and p.stderr == '',
          f'{p.returncode} {p.stdout!r} {p.stderr[-300:]!r}')
    for n in names:
        if Path(f'rtpool_{n}.rsf').exists():
            same_as_file(f'raytomo on a pool of two, {n}', rsf.open(f'rtpool_{n}.rsf'),
                         f'rt0_{n}.rsf', rsf, np)
        else:
            check(f'raytomo on a pool of two, {n}: written', False, p.stderr[-300:])
    if omp is None:
        del os.environ['OMP_NUM_THREADS']
    else:
        os.environ['OMP_NUM_THREADS'] = omp
    if gbc is not None:
        os.environ['GB_CPUS'] = gbc

    print(f'test_functions: {checks} checks, {fails} failed')
    return 1 if fails else 0


def location(build, work):
    '''the location stream of issue #197: hypoloc and ddreloc on the
    fields of their manuals' example, datavec on a planted grid of four
    cells, each against its command line.'''
    import numpy as np
    from gabbro.io import rsf, store
    from gabbro.passive import datavec, ddreloc, hypoloc

    vel   = make(build, 'eq_vel.rsf', 'math', 'n1=11', 'n2=11', 'n3=11', 'd1=100', 'd2=100', 'd3=100',
                 'result=1000')
    sta   = make(build, 'eq_sta.rsf', 'spike', 'n1=3', 'n2=5', 'nsp=7', 'k1=1,2,1,2,1,2,2', 'k2=2,3,4,4,5,5,1',
                 'mag=1000,1000,1000,1000,500,500,0')
    p     = shell(build, 'ttfield', f'stations={sta}', vel, 'eq_ttp.rsf')
    check('ttfield makes the fields of hypoloc and ddreloc', p.returncode == 0, p.stderr)
    ttp   = 'eq_ttp.rsf'
    picks = make(build, 'eq_picks.rsf', 'spike', 'n1=5', 'n2=10', 'nsp=33',
                 'k1=2,2,2,2,4,4,4,4,4,5,5,5,5,5,1,1,1,1,1,2,2,2,2,4,4,4,4,4,5,5,5,5,5',
                 'k2=2,3,4,5,1,2,3,4,5,1,2,3,4,5,6,7,8,9,10,7,8,9,10,6,7,8,9,10,6,7,8,9,10',
                 'mag=1,2,3,4,0.8660254,0.8660254,0.8660254,0.8660254,0.5,0.05,0.05,0.05,0.05,0.05,'
                 '1,1,1,1,1,1,2,3,4,0.8124038,0.8124038,0.8124038,0.8124038,0.4,0.05,0.05,0.05,0.05,0.05')
    start = make(build, 'eq_start.rsf', 'spike', 'n1=3', 'n2=2', 'nsp=6', 'k1=1,2,3,1,2,3',
                 'k2=1,1,1,2,2,2', 'mag=420,580,450,560,430,330')
    absl  = make(build, 'eq_abs.rsf', 'spike', 'n1=4', 'n2=2', 'nsp=6', 'k1=1,2,3,1,2,3', 'k2=1,1,1,2,2,2',
                 'mag=500,500,530,500,500,370')

    ## ---- hypoloc: a side output, so a mapping out --------------------
    base  = dict(ttp=ttp, ground=vel, hypo=start)
    bargv = [f'ttp={ttp}', f'ground={vel}', f'hypo={start}']
    calls = [
        ('from the catalogue\'s starts', base, bargv, False),
        ('from three starts, each pick\'s residual written', dict(base, zstarts=[200, 700]),
         bargv + ['zstarts=200,700', 'residout=hlr1.rsf'], True),
        ('with every constant given', dict(base, vpvs=1.75, maxiter=12, steptol=2, rwfrom=2, biweight=5,
                                           madfloor=0.05, below=30, maxstep=300, h=40, tol=0.01,
                                           zstarts=[300], catalog=False),
         bargv + ['vpvs=1.75', 'maxiter=12', 'steptol=2', 'rwfrom=2', 'biweight=5', 'madfloor=0.05',
                  'below=30', 'maxstep=300', 'h=40', 'tol=0.01', 'zstarts=300', 'catalog=n'], False),
        ('a bootstrap replicate', dict(base, zstarts=[200, 700], boot=7),
         bargv + ['zstarts=200,700', 'boot=7'], False),
    ]
    for i, (what, kw, argv, side) in enumerate(calls):
        out = f'hl{i}.rsf'
        p   = shell(build, 'hypoloc', *argv, picks, out)
        check(f'hypoloc {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('hypoloc', hypoloc.run, picks, **kw)
        check(f'hypoloc {what}: run() returns the locations, then each pick\'s residual, by name',
              list(res) == ['out', 'residout'] and hypoloc.OUTPUTS == ('residout',), str(list(res)))
        same_as_file(f'hypoloc {what}', res['out'], out, rsf, np)
        rewritten(f'hypoloc {what}', res['out'], out, work, store)
        if side:
            same_as_file(f'hypoloc {what}, residout', res['residout'], f'hlr{i}.rsf', rsf, np)
            rewritten(f'hypoloc {what}, residout', res['residout'], f'hlr{i}.rsf', work, store)
        check(f'hypoloc {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'hypoloc: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = hear('hypoloc', hypoloc.run, held_copy(picks, rsf, store, np),
                     ttp=held_copy(ttp, rsf, store, np), ground=held_copy(vel, rsf, store, np),
                     hypo=held_copy(start, rsf, store, np), zstarts=[200, 700])
    same_as_file('hypoloc from stores held in memory', res['out'], 'hl1.rsf', rsf, np)
    same_as_file('hypoloc from stores held in memory, residout', res['residout'], 'hlr1.rsf', rsf, np)
    check('hypoloc: the result says where it came from',
          len(res['out'].history) == 1 and res['out'].history[0].startswith('# hypoloc ')
          and 'ttp:(memory)' in res['out'].history[0] and 'zstarts:200,700' in res['out'].history[0]
          and res['out'].history[0].endswith('< (memory)')
          and res['residout'].history == res['out'].history, str(res['out'].history))
    res, _, _ = hear('hypoloc', hypoloc.run, rsf.open(picks), ttp=rsf.open(ttp), ground=rsf.open(vel),
                     hypo=rsf.open(start))
    same_as_file('hypoloc from opened files', res['out'], 'hl0.rsf', rsf, np)
    ## double picks (issue #195): run() on a float64 store held in memory
    ## is the command line on the same picks written as native_double
    pf  = rsf.open(picks)
    p64 = np.asarray(pf.array).astype('=f8')
    p64[:, 3] += 1e-9
    store.write('eq_picks64.rsf', store.MemoryStore(p64, pf.axes))
    p   = shell(build, 'hypoloc', *bargv, 'zstarts=200,700', 'residout=hlr64.rsf', 'eq_picks64.rsf', 'hl64.rsf')
    check('hypoloc on double picks: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = by_tool('hypoloc', hypoloc.run, store.MemoryStore(p64.copy(), pf.axes), **dict(base, zstarts=[200, 700]))
    if r64 is not None and p.returncode == 0:
        held_out('hypoloc on a float64 store held in memory', r64, ('out', 'residout'), ['hl64.rsf', 'hlr64.rsf'],
                 work, rsf, store, np)
        check('hypoloc: float64 picks give float64 outputs, which the command line writes as native_double',
              all(r.dtype == np.float64 for r in r64.values())
              and all(rsf.open(x).data_format == 'native_double' for x in ('hl64.rsf', 'hlr64.rsf')),
              str([r.dtype for r in r64.values()]))
    for what, kw, argv in [
            ('no start positions', dict(ttp=ttp, ground=vel), [f'ttp={ttp}', f'ground={vel}']),
            ('a gradient step wider than half the fields', dict(base, h=600), bargv + ['h=600']),
            ('a negative seed', dict(base, boot=-1), bargv + ['boot=-1'])]:
        got = refused(hypoloc.run, picks, **kw)
        p   = shell(build, 'hypoloc', *argv, picks, 'hlbad.rsf')
        check(f'hypoloc refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'hypoloc' and got[2] == '' and p.returncode == 1
              and p.stderr == f'hypoloc: {got[1]}\n' and not Path('hlbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- ddreloc: a side output, so a mapping out ----------------------
    base  = dict(ttp=ttp, ground=vel, hypo=absl, minlnk=5, mindt=1)
    bargv = [f'ttp={ttp}', f'ground={vel}', f'hypo={absl}', 'minlnk=5', 'mindt=1']
    calls = [
        ('the manual\'s pair', base, bargv, False),
        ('with every constant given', dict(base, maxsep=1500, maxngh=3, niter=6, cut=0.4, iterc6=2, iterc4=4,
                                           c6=5, c4=3, wcon=50, damp=0.02, densemax=4, madfloor=0.05,
                                           below=30, maxstep=300, h=40, vpvs=1.7),
         bargv + ['maxsep=1500', 'maxngh=3', 'niter=6', 'cut=0.4', 'iterc6=2', 'iterc4=4', 'c6=5', 'c4=3',
                  'wcon=50', 'damp=0.02', 'densemax=4', 'madfloor=0.05', 'below=30', 'maxstep=300', 'h=40',
                  'vpvs=1.7'], False),
        ('a bootstrap replicate on the pairs of the full data', dict(base, boot=7, pairhypo=absl),
         bargv + ['boot=7', f'pairhypo={absl}'], False),
        ('the rows used written', base, bargv + ['pairsout=ddr3.rsf'], True),
        ('the rows given, those of the manual\'s pair', dict(base, pairs='ddr3.rsf'),
         bargv + ['pairs=ddr3.rsf', 'pairsout=ddr4.rsf'], True),
    ]
    for i, (what, kw, argv, side) in enumerate(calls):
        out = f'dd{i}.rsf'
        p   = shell(build, 'ddreloc', *argv, picks, out)
        check(f'ddreloc {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('ddreloc', ddreloc.run, picks, **kw)
        check(f'ddreloc {what}: run() returns the relocations, then the rows used, by name',
              list(res) == ['out', 'pairsout'] and ddreloc.OUTPUTS == ('pairsout',), str(list(res)))
        same_as_file(f'ddreloc {what}', res['out'], out, rsf, np)
        rewritten(f'ddreloc {what}', res['out'], out, work, store)
        if side:
            same_as_file(f'ddreloc {what}, pairsout', res['pairsout'], f'ddr{i}.rsf', rsf, np)
            rewritten(f'ddreloc {what}, pairsout', res['pairsout'], f'ddr{i}.rsf', work, store)
        check(f'ddreloc {what}: the result carries the columns, the rms and the pairs',
              list(res['out'].header) == ['ddreloc_columns', 'ddreloc_rms', 'ddreloc_pairs']
              + (['ddreloc_boot'] if 'boot' in kw else [])
              and res['out'].header == {k: v for k, v in rsf.open(out).header.items() if k in res['out'].header},
              str(res['out'].header))
        check(f'ddreloc {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'ddreloc: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    p = shell(build, 'ddreloc', *bargv, 'verbose=y', picks, 'ddv.rsf')
    _, _, heard = hear('ddreloc', ddreloc.run, picks, **base, level=logging.DEBUG)
    check('ddreloc: run() reports each iteration at DEBUG, the lines verbose=y prints',
          len(heard) == 11 and [f'ddreloc: {x}' for x in heard] == p.stderr.splitlines(),
          f'{heard} vs {p.stderr!r}')
    res, _, _ = hear('ddreloc', ddreloc.run, held_copy(picks, rsf, store, np),
                     **dict(base, ttp=held_copy(ttp, rsf, store, np), ground=held_copy(vel, rsf, store, np),
                            hypo=held_copy(absl, rsf, store, np)))
    same_as_file('ddreloc from stores held in memory', res['out'], 'dd0.rsf', rsf, np)
    check('ddreloc: the result says where it came from',
          len(res['out'].history) == 1 and res['out'].history[0].startswith('# ddreloc ')
          and 'hypo:(memory)' in res['out'].history[0] and 'minlnk:5' in res['out'].history[0]
          and res['out'].history[0].endswith('< (memory)')
          and res['pairsout'].history == res['out'].history, str(res['out'].history))
    res, _, _ = hear('ddreloc', ddreloc.run, picks, **dict(base, boot=7, pairhypo=held_copy(absl, rsf, store, np)))
    same_as_file('ddreloc with pairhypo= held in memory', res['out'], 'dd2.rsf', rsf, np)
    check('ddreloc: the result names a pairhypo= held in memory and the seed',
          'pairhypo:(memory)' in res['out'].history[0] and 'boot:7' in res['out'].history[0],
          str(res['out'].history))
    res, _, _ = hear('ddreloc', ddreloc.run, picks, **dict(base, pairs=held_copy('ddr3.rsf', rsf, store, np)))
    same_as_file('ddreloc with pairs= held in memory', res['out'], 'dd4.rsf', rsf, np)
    same_as_file('ddreloc with pairs= held in memory, pairsout', res['pairsout'], 'ddr4.rsf', rsf, np)
    ## double picks (issue #195): run() on a float64 store held in memory
    ## is the command line on the same picks written as native_double
    p = shell(build, 'ddreloc', *bargv, 'pairsout=ddr64.rsf', 'eq_picks64.rsf', 'dd64.rsf')
    check('ddreloc on double picks: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = by_tool('ddreloc', ddreloc.run, store.MemoryStore(p64.copy(), pf.axes), **base)
    if r64 is not None and p.returncode == 0:
        held_out('ddreloc on a float64 store held in memory', r64, ('out', 'pairsout'), ['dd64.rsf', 'ddr64.rsf'],
                 work, rsf, store, np)
        check('ddreloc: float64 picks give float64 outputs, which the command line writes as native_double',
              all(r.dtype == np.float64 for r in r64.values())
              and all(rsf.open(x).data_format == 'native_double' for x in ('dd64.rsf', 'ddr64.rsf')),
              str([r.dtype for r in r64.values()]))
    for what, kw, argv in [
            ('no absolute locations', dict(base, hypo=None), bargv[:2] + bargv[3:]),
            ('picks no pair shares', dict(base, minlnk=50), bargv[:3] + ['minlnk=50', 'mindt=1']),
            ('a negative seed', dict(base, boot=-1), bargv + ['boot=-1']),
            ('pairs= with pairhypo=', dict(base, pairs='ddr3.rsf', pairhypo=absl),
             bargv + ['pairs=ddr3.rsf', f'pairhypo={absl}'])]:
        got = refused(ddreloc.run, picks, **kw)
        p   = shell(build, 'ddreloc', *argv, picks, 'ddbad.rsf')
        check(f'ddreloc refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'ddreloc' and got[2] == '' and p.returncode == 1
              and p.stderr == f'ddreloc: {got[1]}\n' and not Path('ddbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- datavec: no input, every map named; three side outputs -------
    def dv(name, arr, axes):
        with rsf.create(name, axes, data_format='native_double', pack=True) as w:
            w.array[:] = arr
        return name

    ax   = [rsf.Axis(4, 100.0, 50.0, 'x', 'm'), rsf.Axis(1, 100.0, 50.0, 'y', 'm'),
            rsf.Axis(2, 0.5, 0.5, 'f', 'Hz')]
    eik  = np.zeros((2, 1, 4))
    eik[0, 0, :3] = 1000.0
    eik[1, 0, :3] = 900.0
    scat = np.full((2, 1, 4), 0.2)
    scat[:, 0, 2] = 0.9
    hits = np.full((2, 1, 4), 100.0)
    hits[1, 0, 1] = 5.0
    hits[:, 0, 3] = 0.0
    tomo = np.zeros((2, 1, 4))
    tomo[0, 0, :] = (1080.0, 1200.0, 0.0, 1100.0)
    maps = dict(eik=dv('dv_eik.rsf', eik, ax), eikscat=dv('dv_scat.rsf', scat, ax),
                eikhits=dv('dv_hits.rsf', hits, ax),
                eikgroup=dv('dv_grp.rsf', np.where(eik > 0, 800.0, 0.0), ax), tomo=dv('dv_tomo.rsf', tomo, ax),
                recs=dv('dv_recs.rsf', [[10.0, 50.0, 1000.0], [30.0, 50.0, 1010.0], [150.0, 50.0, 1100.0],
                                        [250.0, 50.0, 1200.0]], [rsf.Axis(3), rsf.Axis(4)]),
                hv=dv('dv_hv.rsf', [[2.0, 1.0], [8.0, 0.0], [np.nan, 0.0], [3.0, 0.0]], [rsf.Axis(2), rsf.Axis(4)]))
    rows = dict(array=dv('dv_arr.rsf', [[0.3, 2500.0, 0.2, 0, 0, -1, 0.0], [1.5, 4400.0, 0.05, 4, 0, -1, 2000.0]],
                         [rsf.Axis(7), rsf.Axis(2)]),
                mode1=dv('dv_m1.rsf', [[1.2, 1500.0, 0.15, 0, 1, 0, 0, 0], [1.3, 1400.0, 0.15, 0, 1, 1, 0, 1]],
                         [rsf.Axis(8), rsf.Axis(2)]),
                lines=dv('dv_lines.rsf', [[0, 0, 0], [0, 2, 0], [1, 1, 0]], [rsf.Axis(3), rsf.Axis(3)]))
    margv = [f'{k}={v}' for k, v in maps.items()]
    calls = [
        ('the agreement, the group and the H/V', dict(maps, tomoerr={0.5: 0.08}, group=[1.0]),
         margv + ['tomoerr=0.5:0.08', 'group=1']),
        ('one phase row, a band withheld', dict(maps, tomoerr={0.5: 0.08}, group=[1.0], onephase=True,
                                                tomodrop=[0.5, 0.7]),
         margv + ['tomoerr=0.5:0.08', 'group=1', 'onephase=y', 'tomodrop=0.5,0.7']),
        ('the array and the grouped rows', dict(maps, **rows, tomoerr=[(0.5, 0.08)], psig=0.1, m1sig=0.15,
                                                phase=[0.5], floorc=0.06, nmin=20, bandtol=0.01),
         margv + [f'{k}={v}' for k, v in rows.items()]
         + ['tomoerr=0.5:0.08', 'psig=0.1', 'm1sig=0.15', 'phase=0.5', 'floorc=0.06', 'nmin=20', 'bandtol=0.01']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out, cel, agr, txt = f'dv{i}.rsf', f'dvc{i}.rsf', f'dva{i}.rsf', f'dvt{i}.txt'
        p   = shell(build, 'datavec', *argv, f'cellsout={cel}', f'agreeout={agr}', f'textout={txt}', out)
        check(f'datavec {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = hear('datavec', datavec.run, **kw)
        check(f'datavec {what}: run() returns the table, then the cells, the agreement and the text, by name',
              list(res) == ['out', 'cellsout', 'agreeout', 'textout']
              and datavec.OUTPUTS == ('cellsout', 'agreeout', 'textout'), str(list(res)))
        for name, path in (('out', out), ('cellsout', cel), ('agreeout', agr)):
            same_as_file(f'datavec {what}, {name}', res[name], path, rsf, np)
            rewritten(f'datavec {what}, {name}', res[name], path, work, store)
        line = rsf.open(out).history[0]
        text = datavec.text_from(res['textout'])
        check(f'datavec {what}: textout is a store of the text\'s bytes, stamped as the table is',
              isinstance(res['textout'], store.MemoryStore) and res['textout'].dtype == np.uint8
              and res['textout'].rsf_shape == (len(text.encode()),) and res['textout'].axes[0].label == 'text'
              and res['textout'].history == res['out'].history,
              f'{type(res["textout"])}')
        check(f'datavec {what}: the text form under the command line\'s history line is its textout=, '
              'byte for byte, and run()\'s own carries its own',
              datavec.restamp(text, line) == Path(txt).read_text()
              and text.splitlines()[1] == '## ' + res['out'].history[0].lstrip('# '),
              f'{text[:300]!r}')
        check(f'datavec {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'datavec: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = hear('datavec', datavec.run, **{k: held_copy(v, rsf, store, np) for k, v in maps.items()},
                     tomoerr={0.5: 0.08}, group=[1.0])
    for name, path in (('out', 'dv0.rsf'), ('cellsout', 'dvc0.rsf'), ('agreeout', 'dva0.rsf')):
        same_as_file(f'datavec from stores held in memory, {name}', res[name], path, rsf, np)
    check('datavec: the result says where it came from',
          len(res['out'].history) == 1 and res['out'].history[0].startswith('# datavec ')
          and 'eik:(memory)' in res['out'].history[0] and 'group:1 tomoerr:0.5:0.08 ' in res['out'].history[0]
          and res['agreeout'].history == res['cellsout'].history == res['out'].history, str(res['out'].history))
    for what, kw, argv in [
            ('no eikonal maps', dict(recs=maps['recs']), [f'recs={maps["recs"]}']),
            ('an error floor of zero', dict(maps, floorc=0), margv + ['floorc=0'])]:
        got = refused(datavec.run, **kw)
        p   = shell(build, 'datavec', *argv, 'dvbad.rsf')
        check(f'datavec refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'datavec' and got[2] == '' and p.returncode == 1
              and p.stderr == f'datavec: {got[1]}\n' and not Path('dvbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')


def by_tool(prog, fn, *args, **kw):
    '''a call that runs: (result, printed, logger lines at INFO); a
    refusal is reported as a failed check, not raised.'''
    from gabbro import ToolError
    try:
        return hear(prog, fn, *args, **kw)
    except ToolError as e:
        check(f'{prog}: run() runs', False, str(e))
        return None, '', []


def on_terminal(build, tool, *args):
    '''the tool from the command line with stdin a terminal; None where
    this machine has no pseudo-terminal.'''
    try:
        m, s = os.openpty()
    except (AttributeError, OSError):
        return None
    try:
        return subprocess.run([str(Path(build) / f'gb{tool}')] + [str(a) for a in args], stdin=s,
                              capture_output=True, text=True,
                              env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
    finally:
        os.close(m)
        os.close(s)


def parameters_first(build, prog, fn, src, kw, argv, good):
    '''stdin a terminal and no input named: a parameter run() refuses is
    refused before the missing input, the order of the command line
    before ADR 0046; good parameters are refused for the missing input
    [control].'''
    got = refused(fn, src, **kw)
    p   = on_terminal(build, prog, *argv, 'out=tty.rsf')
    q   = on_terminal(build, prog, *good, 'out=tty.rsf')
    if p is None or q is None:
        print(f'test_functions: {prog} with stdin a terminal skipped, no pseudo-terminal',
              file=sys.stderr)
        return
    check(f'{prog}, stdin a terminal: {argv} is refused for its parameter, not the missing input',
          got is not None and p.returncode == 1 and p.stderr == f'{prog}: {got[1]}\n'
          and not Path('tty.rsf').exists(), f'{got} {p.returncode} {p.stderr!r}')
    check(f'{prog}, stdin a terminal [control]: good parameters are refused for the missing input',
          q.returncode == 1 and q.stderr.startswith(f'{prog}: no input: ')
          and not Path('tty.rsf').exists(), q.stderr)


def held_out(name, res, outs, paths, work, rsf, store, np):
    '''each output of a mapping against the file the command line wrote.'''
    check(f'{name}: run() returns its outputs by name, out first',
          list(res) == list(outs), str(list(res)))
    for key, path in zip(outs, paths):
        if key in res:
            same_as_file(f'{name}, {key}', res[key], path, rsf, np)
            rewritten(f'{name}, {key}', res[key], path, work, store)


def source_location(build, work, rsf, store, np):
    '''pairasym, srclocate and backproject (docs/specs/source-location-v1.md):
    a correlation volume of wavelets at the lags of a point source.'''
    from gabbro.passive import backproject, pairasym, srclocate
    xy  = np.array([[0.0, 0.0], [4000.0, 500.0], [1000.0, 3500.0], [3500.0, 4000.0],
                    [2000.0, 1500.0]])
    n, n1, o1, dt = len(xy), 2001, -10.0, 0.01
    rng = np.random.default_rng(11)
    vol = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            tau = (np.hypot(*(xy[m] - (3000.0, 2500.0))) - np.hypot(*(xy[r] - (3000.0, 2500.0)))) / 1000.0
            t   = o1 + dt * np.arange(n1) - tau
            w   = np.exp(-0.5 * (t / 0.35) ** 2) * np.cos(4 * np.pi * t) + 1e-3 * rng.standard_normal(n1)
            vol[m, r] = w
            vol[r, m] = w[::-1]
    with rsf.create('cv.rsf', [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(n, 1.0, 0.0, 'Receiver', None),
                               rsf.Axis(n, 1.0, 0.0, 'Master', None)], dtype='float32', pack=True) as w:
        w.array[:] = vol.astype('=f4')
    with rsf.create('sl_recs.rsf', [rsf.Axis(2), rsf.Axis(n, 1.0, 0.0, 'Receiver', None)],
                    dtype='float32', pack=True) as w:
        w.array[:] = xy.astype('=f4')
    cv, recs = 'cv.rsf', 'sl_recs.rsf'

    ## ---- pairasym: a volume in, a table out ---------------------------
    band  = dict(recs=recs, flo=1, fhi=4, vlo=500, vhi=5000)
    bargs = [f'recs={recs}', 'flo=1', 'fhi=4', 'vlo=500', 'vhi=5000']
    calls = [
        ('by the page\'s defaults', band, bargs),
        ('on a distance range with its own taper, guard and noise', dict(band, block='0', taper=0.2,
                                                                       dmin=1000, dmax=4200, guard=1,
                                                                       nnoise=20),
         bargs + ['block=0', 'taper=0.2', 'dmin=1000', 'dmax=4200', 'guard=1', 'nnoise=20']),
        ('with a window that drops pairs', dict(band, vlo=300), bargs[:3] + ['vlo=300', 'vhi=5000']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        out = f'pa{i}.rsf'
        p   = shell(build, 'pairasym', *argv, cv, out)
        check(f'pairasym {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = by_tool('pairasym', pairasym.run, cv, **kw)
        if res is None:
            continue
        same_as_file(f'pairasym {what}', res, out, rsf, np)
        rewritten(f'pairasym {what}', res, out, work, store)
        check(f'pairasym {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'pairasym: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    p = shell(build, 'pairasym', *bargs, 'verbose=y', cv, 'pav.rsf')
    _, _, heard = hear('pairasym', pairasym.run, cv, **band, level=logging.DEBUG)
    check('pairasym: run() reports its progress at DEBUG, the lines verbose=y prints',
          len(heard) >= 3 and heard[0].startswith('0 of 4 masters')
          and untimed([f'pairasym: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
          f'{heard} vs {p.stderr!r}')
    res, _, _ = by_tool('pairasym', pairasym.run, held_copy(cv, rsf, store, np),
                        **dict(band, recs=held_copy(recs, rsf, store, np)))
    if res is not None:
        same_as_file('pairasym from stores held in memory', res, 'pa0.rsf', rsf, np)
        check('pairasym: the result says where it came from',
              len(res.history) == 1 and res.history[0].startswith('# pairasym ')
              and 'recs:(memory) flo:1 fhi:4 vlo:500 vhi:5000' in res.history[0]
              and res.history[0].endswith('< (memory)'), str(res.history))
    ## a double volume (issue #195): run() on a float64 store held in
    ## memory is the command line on the same samples as native_double
    vax = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(n, 1.0, 0.0, 'Receiver', None),
           rsf.Axis(n, 1.0, 0.0, 'Master', None)]
    with rsf.create('cv64.rsf', vax, dtype='float64', pack=True) as w:
        w.array[:] = vol
    p = shell(build, 'pairasym', *bargs, 'cv64.rsf', 'pa64.rsf')
    check('pairasym on a double volume: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = by_tool('pairasym', pairasym.run, store.MemoryStore(vol.copy(), vax), **band)
    if r64 is not None and p.returncode == 0:
        same_as_file('pairasym on a float64 store held in memory', r64, 'pa64.rsf', rsf, np)
        check('pairasym: a float64 store gives a float64 table, which the command line writes as '
              'native_double', r64.dtype == np.float64
              and rsf.open('pa64.rsf').data_format == 'native_double', str(r64.dtype))
    for what, kw, argv in [
            ('a band upside down', dict(band, flo=4, fhi=1), bargs[:1] + ['flo=4', 'fhi=1'] + bargs[3:]),
            ('a complex volume', dict(band), None)]:
        args = [cv] if argv else ['g.rsf']
        got  = refused(pairasym.run, *args, **kw)
        p    = shell(build, 'pairasym', *(argv or bargs), *args, 'pabad.rsf')
        check(f'pairasym refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'pairasym' and got[2] == '' and p.returncode == 1
              and p.stderr == f'pairasym: {got[1]}\n' and not Path('pabad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- srclocate: a table in, a cost map, a velocity map and a node out
    scan  = dict(recs=recs, dx=500, margin=1000, vmin=500, vmax=1500, nv=11)
    sargs = [f'recs={recs}', 'dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']
    calls = [
        ('by the page\'s defaults', scan, sargs),
        ('both signs, a reference and a draw of the pairs', dict(scan, dy=400, sign='both', refx=3000,
                                                                 refy=2500, amin=0.3, smin=2, nsub=6,
                                                                 seed=3),
         sargs + ['dy=400', 'sign=both', 'refx=3000', 'refy=2500', 'amin=0.3', 'smin=2', 'nsub=6',
                  'seed=3']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = [f'sl{i}.rsf', f'sl{i}_v.rsf', f'sl{i}_b.rsf']
        p    = shell(build, 'srclocate', *argv, f'vout={outs[1]}', f'bestout={outs[2]}', 'pa0.rsf', outs[0])
        check(f'srclocate {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = by_tool('srclocate', srclocate.run, 'pa0.rsf', **kw)
        if res is None:
            continue
        held_out(f'srclocate {what}', res, ('out', 'vout', 'bestout'), outs, work, rsf, store, np)
        check(f'srclocate {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'srclocate: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = by_tool('srclocate', srclocate.run, held_copy('pa0.rsf', rsf, store, np),
                        **dict(scan, recs=held_copy(recs, rsf, store, np)))
    if res is not None:
        same_as_file('srclocate from stores held in memory', res['out'], 'sl0.rsf', rsf, np)
        check('srclocate: each output says where it came from',
              all(len(r.history) == 1 and r.history[0].startswith('# srclocate ')
                  and 'recs:(memory) dx:500' in r.history[0] and r.history[0].endswith('< (memory)')
                  for r in res.values()), str(res['out'].history))
    ## a double table (issue #195): run() on a float64 store held in
    ## memory is the command line on the same table as native_double
    t64 = np.asarray(rsf.open('pa64.rsf').array)
    tax = rsf.open('pa64.rsf').axes
    p   = shell(build, 'srclocate', *sargs, 'vout=sl64_v.rsf', 'bestout=sl64_b.rsf', 'pa64.rsf', 'sl64.rsf')
    check('srclocate on a double table: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = by_tool('srclocate', srclocate.run, store.MemoryStore(t64.copy(), tax), **scan)
    if r64 is not None and p.returncode == 0:
        held_out('srclocate on a float64 store held in memory', r64, ('out', 'vout', 'bestout'),
                 ['sl64.rsf', 'sl64_v.rsf', 'sl64_b.rsf'], work, rsf, store, np)
        check('srclocate: a float64 table gives float64 outputs, which the command line writes as '
              'native_double', all(r.dtype == np.float64 for r in r64.values())
              and all(rsf.open(f).data_format == 'native_double'
                      for f in ('sl64.rsf', 'sl64_v.rsf', 'sl64_b.rsf')), str([r.dtype for r in r64.values()]))
    for what, kw, argv in [
            ('a grid step of zero', dict(scan, dx=0), sargs[:1] + ['dx=0'] + sargs[2:]),
            ('a margin that is not a number', dict(scan, margin=float('nan')),
             sargs[:2] + ['margin=nan'] + sargs[3:])]:
        got = refused(srclocate.run, 'pa0.rsf', **kw)
        p   = shell(build, 'srclocate', *argv, 'pa0.rsf', 'slbad.rsf')
        check(f'srclocate refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'srclocate' and got[2] == '' and p.returncode == 1
              and p.stderr == f'srclocate: {got[1]}\n' and not Path('slbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- backproject: a volume in, maps and their peaks out ------------
    stack = dict(recs=recs, flo=1, fhi=4, vlo=300, vels=[800, 1000, 1200], dx=500, margin=500)
    bpar  = [f'recs={recs}', 'flo=1', 'fhi=4', 'vlo=300', 'vels=800,1000,1200', 'dx=500', 'margin=500']
    calls = [
        ('by the page\'s defaults', stack, bpar),
        ('both signs and a draw of the pairs', dict(stack, dy=400, sign='both', smin=2, nsub=6, seed=4,
                                                    taper=0.2, dmax=4500, guard=1, nnoise=5, block=0),
         bpar + ['dy=400', 'sign=both', 'smin=2', 'nsub=6', 'seed=4', 'taper=0.2', 'dmax=4500', 'guard=1',
                 'nnoise=5', 'block=0']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = [f'bp{i}.rsf', f'bp{i}_p.rsf']
        p    = shell(build, 'backproject', *argv, f'peakout={outs[1]}', cv, outs[0])
        check(f'backproject {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = by_tool('backproject', backproject.run, cv, **kw)
        if res is None:
            continue
        held_out(f'backproject {what}', res, ('out', 'peakout'), outs, work, rsf, store, np)
        check(f'backproject {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'backproject: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    res, _, _ = by_tool('backproject', backproject.run, held_copy(cv, rsf, store, np),
                        **dict(stack, recs=held_copy(recs, rsf, store, np)))
    if res is not None:
        same_as_file('backproject from stores held in memory', res['out'], 'bp0.rsf', rsf, np)
        check('backproject: the maps carry their velocities and say where they came from',
              res['out'].header == {'backproject_vels': '800,1000,1200'}
              and res['out'].history[0].startswith('# backproject ')
              and 'vels:800,1000,1200' in res['out'].history[0]
              and res['out'].history[0].endswith('< (memory)'), f'{res["out"].header} {res["out"].history}')
    ## a double volume (issue #195): run() on a float64 store held in
    ## memory is the command line on the same samples as native_double
    p = shell(build, 'backproject', *bpar, 'peakout=bp64_p.rsf', 'cv64.rsf', 'bp64.rsf')
    check('backproject on a double volume: the command line runs', p.returncode == 0, p.stderr)
    r64, _, _ = by_tool('backproject', backproject.run, store.MemoryStore(vol.copy(), vax), **stack)
    if r64 is not None and p.returncode == 0:
        held_out('backproject on a float64 store held in memory', r64, ('out', 'peakout'),
                 ['bp64.rsf', 'bp64_p.rsf'], work, rsf, store, np)
        check('backproject: a float64 volume gives float64 maps and peaks, which the command line writes '
              'as native_double', all(r.dtype == np.float64 for r in r64.values())
              and all(rsf.open(f).data_format == 'native_double' for f in ('bp64.rsf', 'bp64_p.rsf')),
              str([r.dtype for r in r64.values()]))
    for what, kw, argv in [
            ('a velocity below zero', dict(stack, vels=[1000, -5]), bpar[:4] + ['vels=1000,-5'] + bpar[5:]),
            ('a velocity that is not finite', dict(stack, vels=[1000, float('inf')]),
             bpar[:4] + ['vels=1000,inf'] + bpar[5:]),
            ('a list of no velocities', dict(stack, vels=[]), bpar[:4] + ['vels='] + bpar[5:])]:
        got = refused(backproject.run, cv, **kw)
        p   = shell(build, 'backproject', *argv, cv, 'bpbad.rsf')
        check(f'backproject refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'backproject' and got[2] == '' and p.returncode == 1
              and p.stderr == f'backproject: {got[1]}\n' and not Path('bpbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')

    ## ---- stdin a terminal: the parameters are checked before the input -
    nolo = {k: v for k, v in band.items() if k != 'flo'}
    parameters_first(build, 'pairasym', pairasym.run, cv, nolo, [a for a in bargs if a != 'flo=1'], bargs)
    parameters_first(build, 'pairasym', pairasym.run, cv, dict(band, flo=4, fhi=1),
                     bargs[:1] + ['flo=4', 'fhi=1'] + bargs[3:], bargs)
    nolo = {k: v for k, v in stack.items() if k != 'flo'}
    parameters_first(build, 'backproject', backproject.run, cv, nolo, [a for a in bpar if a != 'flo=1'], bpar)
    parameters_first(build, 'backproject', backproject.run, cv, dict(stack, margin=-1),
                     bpar[:-1] + ['margin=-1'], bpar)


def refraction(build, work, rsf, store, np):
    '''refrhead (docs/specs/joint-vs-v1.md sect. 5): a head wave at 4430 m/s
    on an in-line gather.'''
    from gabbro.passive import refrhead
    off = 50.0 * np.arange(121)
    lag = -5.0 + 0.02 * np.arange(501)
    t   = lag[None, :] - off[:, None] / 4430.0 - 1.0
    gth = np.exp(-(t * 1.86) ** 2) * np.cos(2 * np.pi * 1.55 * t)
    with rsf.create('rh.rsf', [rsf.Axis(501, 0.02, -5.0, 'lag', 's'), rsf.Axis(121, 50.0, 0.0, 'offset', 'm')],
                    dtype='float32', pack=True) as w:
        w.array[:] = gth.astype('=f4')
    with rsf.create('rh_col.rsf', [rsf.Axis(2), rsf.Axis(2)], dtype='float32', pack=True) as w:
        w.array[:] = np.array([[300.0, 2000.0], [9000.0, 3000.0]], dtype='=f4')
    fit   = dict(vwin=(3000, 8000), band=(1.2, 1.9), roff=(3000, 6000), tmin=1, nboot=20, nbootc=5, nc=301)
    fargs = ['vwin=3000,8000', 'band=1.2,1.9', 'roff=3000,6000', 'tmin=1', 'nboot=20', 'nbootc=5', 'nc=301']
    calls = [
        ('a head wave', fit, fargs),
        ('under a column, its own window edges and seed', dict(fit, column='rh_col.rsf', vfac=1.1, seed=4,
                                                               fktaper=0.2, shift=0.15, tallow=1.2),
         fargs + ['column=rh_col.rsf', 'vfac=1.1', 'seed=4', 'fktaper=0.2', 'shift=0.15', 'tallow=1.2']),
    ]
    for i, (what, kw, argv) in enumerate(calls):
        outs = [f'rh{i}.rsf', f'rh{i}_s.rsf', f'rh{i}_b.rsf']
        p    = shell(build, 'refrhead', *argv, f'stackout={outs[1]}', f'beamout={outs[2]}', 'rh.rsf', outs[0])
        check(f'refrhead {what}: the command line runs, beamout= included', p.returncode == 0, p.stderr[-400:])
        res, printed, heard = by_tool('refrhead', refrhead.run, 'rh.rsf', **kw)
        if res is None:
            continue
        held_out(f'refrhead {what}', res, ('out', 'stackout', 'beamout'), outs, work, rsf, store, np)
        check(f'refrhead {what}: run() prints nothing and reports the command line\'s stderr line',
              printed == '' and [f'refrhead: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    b = rsf.open('rh0_b.rsf') if Path('rh0_b.rsf').exists() else None
    check('refrhead: beamout= is the slant stack with phase velocity on axis 1 and frequency on axis 2, '
          'as the page says',
          b is not None and b.axes[0].n == 301 and b.axes[0].label == 'phase velocity'
          and b.axes[1].label == 'Frequency', str(b and b.axes))
    res, _, _ = by_tool('refrhead', refrhead.run, held_copy('rh.rsf', rsf, store, np), **fit)
    if res is not None:
        same_as_file('refrhead from a store held in memory', res['out'], 'rh0.rsf', rsf, np)
        check('refrhead: the result carries its field names and says where it came from',
              res['out'].header == {'refrhead_fields': ','.join(refrhead.FIELDS)}
              and res['out'].history[0].startswith('# refrhead ')
              and 'vwin:3000,8000 band:1.2,1.9' in res['out'].history[0]
              and res['out'].history[0].endswith('< (memory)'), str(res['out'].history))
    ## a double gather (issue #195): run() on a float64 store held in
    ## memory is the command line on the same samples as native_double
    g64 = gth * (1.0 + 1e-9)
    gax = rsf.open('rh.rsf').axes
    with rsf.create('rh64_g.rsf', gax, dtype='float64', pack=True) as w:
        w.array[:] = g64
    outs = ['rh64.rsf', 'rh64_s.rsf', 'rh64_b.rsf']
    p    = shell(build, 'refrhead', *fargs, f'stackout={outs[1]}', f'beamout={outs[2]}', 'rh64_g.rsf', outs[0])
    check('refrhead on a double gather: the command line runs', p.returncode == 0, p.stderr[-400:])
    r64, _, _ = by_tool('refrhead', refrhead.run, store.MemoryStore(g64.copy(), gax), **fit)
    if r64 is not None and p.returncode == 0:
        held_out('refrhead on a float64 store held in memory', r64, ('out', 'stackout', 'beamout'), outs,
                 work, rsf, store, np)
        check('refrhead: a float64 gather gives float64 outputs, which the command line writes as '
              'native_double', all(r.dtype == np.float64 for r in r64.values())
              and all(rsf.open(f).data_format == 'native_double' for f in outs),
              str([r.dtype for r in r64.values()]))
    ## a store that answers only the Store interface, which has no dtype
    ## (issue #195): run() takes the type from its array, as it ran before

    class Plain(store.Store):
        def __init__(self, path):
            f = rsf.open(path)
            self._a, self._ax = np.asarray(f.array).copy(), tuple(f.axes)
        axes      = property(lambda self: self._ax)
        shape     = property(lambda self: self._a.shape)
        rsf_shape = property(lambda self: tuple(a.n for a in self._ax))
        header    = property(lambda self: {})
        history   = property(lambda self: [])
        array     = property(lambda self: self._a)
    try:
        res, _, _ = by_tool('refrhead', refrhead.run, Plain('rh.rsf'), **fit)
    except AttributeError as exc:
        res = None
        check('refrhead on a store of the bare Store interface: run() runs', False, repr(exc))
    if res is not None:
        same_as_file('refrhead on a store of the bare Store interface', res['out'], 'rh0.rsf', rsf, np)
    for what, kw, argv in [
            ('a band upside down', dict(fit, band=(1.9, 1.2)), fargs[:1] + ['band=1.9,1.2'] + fargs[2:]),
            ('a single bootstrap draw', dict(fit, nboot=1), fargs[:4] + ['nboot=1'] + fargs[5:])]:
        got = refused(refrhead.run, 'rh.rsf', **kw)
        p   = shell(build, 'refrhead', *argv, 'rh.rsf', 'rhbad.rsf')
        check(f'refrhead refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'refrhead' and got[2] == '' and p.returncode == 1
              and p.stderr == f'refrhead: {got[1]}\n' and not Path('rhbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    parameters_first(build, 'refrhead', refrhead.run, 'rh.rsf', dict(fit, nboot=1),
                     fargs[:4] + ['nboot=1'] + fargs[5:], fargs)


def surface_waves(build, work, rsf, store, np):
    '''rayleigh and jointvs (docs/specs/joint-vs-v1.md): layered columns
    over a half space, and the inversion of their phase velocities.'''
    from gabbro.passive import rayleigh

    ## ---- rayleigh: columns in, curves out ------------------------------
    def put(name, a, axes):
        with rsf.create(name, axes, dtype='float32', pack=True) as w:
            w.array[:] = np.asarray(a, '=f4')
        return name
    m3 = put('ry_m3.rsf', [[[300, 1500, 600], [500, 3000, 1500], [1, 5000, 2500]],
                           [[400, 1800, 700], [700, 3200, 1600], [1, 5200, 2700]]],
             [rsf.Axis(3), rsf.Axis(3, 1.0, 0.0, 'layer', None), rsf.Axis(2, 50.0, 100.0, 'x', 'm')])
    m4 = put('ry_m4.rsf', [[400, 1800, 700, 1900], [1, 4000, 2000, 2400]],
             [rsf.Axis(4), rsf.Axis(2, 1.0, 0.0, 'layer', None)])
    calls = [
        ('the phase velocity by the page\'s defaults', m3, dict(fmin=0.5, fmax=3, nf=6),
         ['fmin=0.5', 'fmax=3', 'nf=6']),
        ('the group velocity of mode 1, some values without the mode', m3,
         dict(kind='group', mode=1, fmin=0.2, fmax=5, nf=9, dc=0.004, clo=0.8),
         ['kind=group', 'mode=1', 'fmin=0.2', 'fmax=5', 'nf=9', 'dc=0.004', 'clo=0.8']),
        ('the ellipticity of a column with its density', m4, dict(kind='ellipticity', fmin=0.5, fmax=3, nf=5),
         ['kind=ellipticity', 'fmin=0.5', 'fmax=3', 'nf=5']),
        ('the H/V peak under Gardner\'s own factor', m3,
         dict(kind='hvpeak', fmin=0.3, fmax=3, ne=12, garda=0.3, gardb=0.26),
         ['kind=hvpeak', 'fmin=0.3', 'fmax=3', 'ne=12', 'garda=0.3', 'gardb=0.26']),
        ('the group velocity\'s forward-difference kernels', m3, dict(kind='group', fmin=0.5, fmax=3, nf=6, fdstep=0.05),
         ['kind=group', 'fmin=0.5', 'fmax=3', 'nf=6', 'fdstep=0.05', 'kernelout=ryk4.rsf']),
        ('the group velocity by finite elements and its variational kernels', m4,
         dict(kind='group', fmin=0.5, fmax=1, nf=2, solver='fe'),
         ['kind=group', 'fmin=0.5', 'fmax=1', 'nf=2', 'solver=fe', 'kernelout=ryk5.rsf']),
    ]
    for i, (what, src, kw, argv) in enumerate(calls):
        out = f'ry{i}.rsf'
        ker = f'ryk{i}.rsf' if f'kernelout=ryk{i}.rsf' in argv else None
        p   = shell(build, 'rayleigh', *argv, src, out)
        check(f'rayleigh {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = by_tool('rayleigh', rayleigh.run, src, **kw)
        if res is None:
            continue
        names = ['out', 'kernelout'] if kw.get('kind', 'phase') in ('phase', 'group') and kw.get('mode', 0) == 0 else ['out']
        check(f'rayleigh {what}: run() returns the curves, then the kernels of the fundamental\'s phase or group '
              f'velocity, by name', list(res) == names and rayleigh.OUTPUTS == ('kernelout',), str(list(res)))
        same_as_file(f'rayleigh {what}', res['out'], out, rsf, np)
        rewritten(f'rayleigh {what}', res['out'], out, work, store)
        if ker is not None:
            same_as_file(f'rayleigh {what}, kernelout', res['kernelout'], ker, rsf, np)
            rewritten(f'rayleigh {what}, kernelout', res['kernelout'], ker, work, store)
        check(f'rayleigh {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and [f'rayleigh: {x}' for x in heard] == p.stderr.splitlines(),
              f'{printed!r} {heard} vs {p.stderr!r}')
    check('rayleigh [control]: the call of mode 1 reports values without the mode',
          'without the mode' in shell(build, 'rayleigh', *calls[1][3], m3, 'ryc.rsf').stderr)
    res, _, _ = by_tool('rayleigh', rayleigh.run, held_copy(m3, rsf, store, np), **calls[0][2])
    if res is not None:
        same_as_file('rayleigh from a store held in memory', res['out'], 'ry0.rsf', rsf, np)
        check('rayleigh: the result carries its kind and unit and says where it came from',
              res['out'].header == {'rayleigh_kind': 'phase', 'rayleigh_unit': 'm/s'}
              and len(res['out'].history) == 1 and res['out'].history[0].startswith('# rayleigh ')
              and 'kind:phase fmin:0.5 fmax:3 nf:6' in res['out'].history[0]
              and res['out'].history[0].endswith('< (memory)'), f'{res["out"].header} {res["out"].history}')
    ## float64 (issue #195): a double model gives double curves, from
    ## run() on the file and on a float64 store held in memory as from
    ## the command line
    m8 = 'ry_m8.rsf'
    with rsf.create(m8, rsf.open(m3).axes, data_format='native_double', pack=True) as w:
        w.array[:] = np.asarray(rsf.open(m3).array, '=f8') + 1e-9
    p = shell(build, 'rayleigh', *calls[0][3], m8, 'ry8.rsf')
    check('rayleigh a double model: the command line runs and writes native_double',
          p.returncode == 0 and rsf.open('ry8.rsf').data_format == 'native_double', p.stderr)
    for what, src8 in (('a double model', m8), ('a double model held in memory', held_copy(m8, rsf, store, np))):
        res, _, _ = by_tool('rayleigh', rayleigh.run, src8, **calls[0][2])
        if res is not None:
            same_as_file(f'rayleigh {what}', res['out'], 'ry8.rsf', rsf, np)
    bad = put('ry_bad.rsf', [[1000, 2000, 2000]], [rsf.Axis(3), rsf.Axis(1, 1.0, 0.0, 'layer', None)])
    for what, src, kw, argv in [
            ('an ellipticity of mode 1', m3, dict(kind='ellipticity', mode=1, fmin=1, fmax=2, nf=3),
             ['kind=ellipticity', 'mode=1', 'fmin=1', 'fmax=2', 'nf=3']),
            ('a call without fmin=', m3, dict(fmax=2, nf=3), ['fmax=2', 'nf=3']),
            ('Vp at 2/sqrt(3) Vs or below, naming the column', bad, dict(fmin=1, fmax=1, nf=1),
             ['fmin=1', 'fmax=1', 'nf=1']),
            ('finite elements off the fundamental', m3, dict(kind='ellipticity', solver='fe', fmin=1, fmax=2, nf=3),
             ['kind=ellipticity', 'solver=fe', 'fmin=1', 'fmax=2', 'nf=3']),
            ('a step of the kernels of 0.6', m3, dict(fdstep=0.6, fmin=1, fmax=2, nf=3),
             ['fdstep=0.6', 'fmin=1', 'fmax=2', 'nf=3'])]:
        got = refused(rayleigh.run, src, **kw)
        p   = shell(build, 'rayleigh', *argv, src, 'rybad.rsf')
        check(f'rayleigh refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'rayleigh' and got[2] == '' and p.returncode == 1
              and p.stderr == f'rayleigh: {got[1]}\n' and not Path('rybad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    parameters_first(build, 'rayleigh', rayleigh.run, m3, dict(mode=-1, fmin=1, fmax=2, nf=3),
                     ['mode=-1', 'fmin=1', 'fmax=2', 'nf=3'], ['fmin=1', 'fmax=2', 'nf=3'])

    ## ---- jointvs: a table in, a volume and its side outputs out --------
    from gabbro.passive import jointvs
    omp = os.environ.get('OMP_NUM_THREADS')
    gbc = os.environ.pop('GB_CPUS', None)
    os.environ['OMP_NUM_THREADS'] = '1'
    pool_counts('jointvs', jointvs)
    tab   = put('jv_t.rsf', [[0.5, 2600, 0.05, 0, 0, -1, 0], [1, 2100, 0.05, 0, 0, -1, 0]],
                [rsf.Axis(7), rsf.Axis(2)])
    st    = put('jv_s.rsf', [1500, 2200, 2800], [rsf.Axis(3)])
    rows  = [[f, v, 0.05, 0, 0, c, 0] for c in range(4) for f, v in ((0.5, 2600 + 50 * c), (1, 2100 + 30 * c))]
    tab4  = put('jv_t4.rsf', rows, [rsf.Axis(7), rsf.Axis(8)])
    cl4   = put('jv_c4.rsf', [[c % 2, c // 2, 1000.0 * (c % 2), 1000.0 * (c // 2), 100.0 + 20 * c] for c in range(4)],
                [rsf.Axis(5), rsf.Axis(4)])
    cl2   = put('jv_c2.rsf', [[c, 0, 1000.0 * c, 0.0, 100.0] for c in range(2)], [rsf.Axis(5), rsf.Axis(2)])
    fn4   = put('jv_f4.rsf', [[0, 0, 0, 1], [0, 1, 0, -1], [1, 2, -200, 1], [1, 3, -200, -1]],
                [rsf.Axis(4), rsf.Axis(4)])
    col   = dict(start=st, hang='fixed', th=(600, 600), ndeep=0)
    cargs = [f'start={st}', 'hang=fixed', 'th=600,600', 'ndeep=0']
    side  = ('kappaout', 'sdout', 'sdkout', 'sdbjout', 'sensout', 'senskout', 'topout', 'predout')
    calls = [
        ('a ladder of two rungs, the companion and the Hutchinson posterior', tab,
         dict(col, betas=(1, 10), niter=2, nprobe=8, hutmaxit=50, companion=True),
         cargs + ['betas=1,10', 'niter=2', 'nprobe=8', 'hutmaxit=50', 'companion=y'],
         ('out',) + side + ('compout', 'ladderout')),
        ('four cells at fixed weights with two functionals', tab4,
         dict(col, cells=cl4, betalat=1, betaver=3, niter=2, nprobe=0, funcs=fn4, quiet=True),
         cargs + [f'cells={cl4}', 'betalat=1', 'betaver=3', 'niter=2', 'nprobe=0', f'funcs={fn4}', 'quiet=y'],
         ('out',) + side + ('funcout',)),
    ]

    def every(src, **kw):
        res = jointvs.run(src, **kw)
        for v in res.values():
            v.array
        return res
    for i, (what, src, kw, argv, outs) in enumerate(calls):
        paths = [f'jv{i}.rsf'] + [f'jv{i}_{n}.rsf' for n in outs[1:]]
        p     = shell(build, 'jointvs', *argv, *[f'{n}={f}' for n, f in zip(outs[1:], paths[1:])], src, paths[0])
        check(f'jointvs {what}: the command line runs', p.returncode == 0, p.stderr)
        res, printed, heard = by_tool('jointvs', every, src, **kw)
        if res is None:
            continue
        held_out(f'jointvs {what}', res, outs, paths, work, rsf, store, np)
        check(f'jointvs {what}: run() prints nothing and reports the command line\'s stderr lines',
              printed == '' and untimed([f'jointvs: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
              f'{printed!r} {heard} vs {p.stderr!r}')
    check('jointvs [control]: the Hutchinson posterior moves sdout off the block-Jacobi estimate',
          Path('jv0_sdout.rsf').read_bytes() != Path('jv0_sdbjout.rsf').read_bytes())
    ## a side output is made only when it is asked for: a default call
    ## (nprobe=256) prints no posterior line and writes the volume a call
    ## with sdout= writes; run() makes no posterior and no sensitivity
    ## until one of their outputs is read
    dargs = cargs + ['betas=1,10', 'niter=2']
    p     = shell(build, 'jointvs', *dargs, tab, 'jvd0.rsf')
    q     = shell(build, 'jointvs', *dargs, 'sdout=jvd1_sd.rsf', tab, 'jvd1.rsf')
    if p.returncode == 0 and q.returncode == 0:
        a, b = rsf.open('jvd0.rsf'), rsf.open('jvd1.rsf')
        check('jointvs: a default call prints no posterior line and writes the volume of a call with sdout=',
              'posterior' not in p.stderr and np.asarray(a.array).tobytes() == np.asarray(b.array).tobytes()
              and dict(a.header) == dict(b.header), p.stderr)
        check('jointvs [control]: the call with sdout= prints the Hutchinson posterior\'s line, 256 probes',
              'posterior: Hutchinson, 256 probes' in q.stderr, q.stderr)
    else:
        check('jointvs: the default call and the call with sdout= run', False, p.stderr + q.stderr)
    made = {'posterior': [], 'sensitivity': []}
    real = {n: getattr(jointvs, n) for n in made}
    for n in made:
        setattr(jointvs, n, lambda *a, n=n: made[n].append(a[-1] if n == 'posterior' else 1) or real[n](*a))
    try:
        res, _, heard = by_tool('jointvs', jointvs.run, tab, **dict(col, betas=(1, 10), niter=2))
        if res is not None:
            res['out'].array
            first = {n: list(v) for n, v in made.items()}
            res['sdbjout'].array
            res['sensout'].array
            res['senskout'].array
            check('jointvs: run() makes no posterior and no sensitivity for out, then each once when its outputs '
                  'are read, the block-Jacobi one alone',
                  first == {'posterior': [], 'sensitivity': []} and made == {'posterior': [0], 'sensitivity': [1]}
                  and not any('posterior' in x for x in heard), f'{first} {made} {heard}')
    finally:
        for n in made:
            setattr(jointvs, n, real[n])
    res, _, _ = by_tool('jointvs', jointvs.run, held_copy(tab, rsf, store, np),
                        **dict(calls[0][2], start=held_copy(st, rsf, store, np)))
    if res is not None:
        for n in ('out', 'sdout', 'ladderout'):
            same_as_file(f'jointvs from stores held in memory, {n}', res[n], f'jv0{"" if n == "out" else "_" + n}.rsf',
                         rsf, np)
        check('jointvs: the volume carries the run\'s keys and says where it came from',
              set(res['out'].header) == {k for k in rsf.open('jv0.rsf').header if k.startswith('jointvs_')}
              and res['out'].header['jointvs_beta_ver'] == '1'
              and len(res['out'].history) == 1 and res['out'].history[0].startswith('# jointvs ')
              and 'start:(memory) th:600,600' in res['out'].history[0]
              and res['out'].history[0].endswith('< (memory)'), f'{res["out"].header} {res["out"].history}')
        kap = res['kappaout']
        arr = np.asarray(kap)
        check('jointvs: a side output not yet read answers numpy, indexing, ndim and size as out does',
              arr.dtype == np.float32 and arr.tobytes() == np.asarray(rsf.open('jv0_kappaout.rsf').array).tobytes()
              and kap.ndim == res['out'].ndim == 3 and kap.size == arr.size and np.array_equal(kap[0], arr[0])
              and repr(kap) == repr(store.MemoryStore(arr, kap.axes)), f'{arr.dtype} {arr.shape} {kap!r}')
    ## a negative zero reaches the numerics as the command line reads it:
    ## zsurf=-0 tops the column at -0 m, and betas=-0,10 names a rung -0
    def top_signed(path):
        return bool(np.signbit(np.asarray(rsf.open(path).array).ravel()[0]))
    once = cargs + ['betas=1', 'niter=2', 'nprobe=0']
    p    = shell(build, 'jointvs', *once, 'zsurf=-0', 'topout=jvz_top.rsf', tab, 'jvz.rsf')
    q    = shell(build, 'jointvs', *once, 'zsurf=0', 'topout=jvp_top.rsf', tab, 'jvp.rsf')
    check('jointvs zsurf=-0: the command line tops the column at -0 m [control: zsurf=0 at +0 m]',
          p.returncode == 0 and q.returncode == 0 and top_signed('jvz_top.rsf') and not top_signed('jvp_top.rsf'),
          p.stderr + q.stderr)
    res, _, _ = by_tool('jointvs', jointvs.run, tab, **dict(col, zsurf=-0.0, betas=(1,), niter=2, nprobe=0))
    if res is not None:
        same_as_file('jointvs zsurf=-0.0, topout', res['topout'], 'jvz_top.rsf', rsf, np)
    p = shell(build, 'jointvs', *cargs, 'betas=-0,10', 'niter=2', 'nprobe=0', 'ckpt=jvz_ck',
              'ladderout=jvz_lad.rsf', tab, 'jvz2.rsf')
    check('jointvs betas=-0,10: the command line names the rung -0 in its checkpoint, its ladder and its lines',
          p.returncode == 0 and Path('jvz_ck/rung_0_-0.rsf').exists() and 'beta_ver -0 ' in p.stderr
          and bool(np.signbit(np.asarray(rsf.open('jvz_lad.rsf').array)[0, 1])), p.stderr)
    res, printed, heard = by_tool('jointvs', jointvs.run, tab,
                                  **dict(col, betas=(-0.0, 10.0), niter=2, nprobe=0, ckpt='jvz_ck_py'))
    if res is not None:
        for n, path in (('out', 'jvz2.rsf'), ('ladderout', 'jvz_lad.rsf')):
            same_as_file(f'jointvs betas=(-0.0, 10.0), {n}', res[n], path, rsf, np)
        check('jointvs betas=(-0.0, 10.0): run() names the rung -0 and reports the command line\'s lines',
              Path('jvz_ck_py/rung_0_-0.rsf').exists() and printed == ''
              and untimed([f'jointvs: {x}' for x in heard]) == untimed(p.stderr.splitlines()),
              f'{sorted(os.listdir("jvz_ck_py"))} {heard} vs {p.stderr!r}')
    for what, kw, argv in [
            ('a call without start=', dict(hang='fixed'), ['hang=fixed']),
            ('a single column under hang=abs without zsurf=', dict(col, hang='abs'), cargs[:1] + cargs[2:]),
            ('a negative rung of the ladder', dict(col, betas=(1, -1)), cargs + ['betas=1,-1']),
            ('a row of a cell cells= does not hold', dict(col, cells=cl2), None)]:
        src = tab4 if argv is None else tab
        got = refused(jointvs.run, src, **kw)
        p   = shell(build, 'jointvs', *(argv or cargs + [f'cells={cl2}']), src, 'jvbad.rsf')
        check(f'jointvs refuses {what} as ToolError in the command line\'s words, printing nothing',
              got is not None and got[0] == 'jointvs' and got[2] == '' and p.returncode == 1
              and p.stderr == f'jointvs: {got[1]}\n' and not Path('jvbad.rsf').exists(),
              f'{got} {p.returncode} {p.stderr!r}')
    parameters_first(build, 'jointvs', jointvs.run, tab, dict(col, polish=-1), cargs + ['polish=-1'], cargs)
    ## run() from a script that does not guard its top level, on two
    ## workers: the pool forks them, so the script is not imported again
    Path('jvpool.py').write_text(
        'import sys\n'
        f'sys.path.insert(0, {str(HERE.parent.parent / "python")!r})\n'
        'from gabbro.io import store\n'
        'from gabbro.passive import jointvs\n'
        f'res = jointvs.run({tab4!r}, start={st!r}, cells={cl4!r}, hang="fixed", th=(600, 600), ndeep=0,\n'
        '                  betalat=1, betaver=3, niter=2, nprobe=0, quiet=True)\n'
        'store.write("jvpool.rsf", res["out"], pack=True)\n'
        'print(jointvs.task_cpus())\n')
    p = subprocess.run([sys.executable, '-B', 'jvpool.py'], capture_output=True, text=True,
                       env={**os.environ, 'OMP_NUM_THREADS': '1', 'GB_CPUS': '2'})
    check('jointvs.run() on a pool of two from an unguarded script runs, printing nothing else',
          p.returncode == 0 and p.stdout == '2\n' and p.stderr == '',
          f'{p.returncode} {p.stdout!r} {p.stderr[-300:]!r}')
    if Path('jvpool.rsf').exists():
        same_as_file('jointvs on a pool of two', rsf.open('jvpool.rsf'), 'jv1.rsf', rsf, np)
    if omp is None:
        del os.environ['OMP_NUM_THREADS']
    else:
        os.environ['OMP_NUM_THREADS'] = omp
    if gbc is not None:
        os.environ['GB_CPUS'] = gbc


def missing_files(build):
    '''a missing input file, from the command line, is one line on
    stderr naming it, exit 1, nothing written: every python-backed tool
    that reads a file, each call naming only files that do not exist
    (noisesrc reads none; convert and the plot tools, exempt from
    run(), say it in words of their own).'''
    calls = [
        ('backproject', ['gone.rsf', 'recs=gone_recs.rsf', 'flo=0.5', 'fhi=4', 'vlo=500', 'vels=1000', 'dx=500']),
        ('datavec',     [f'{k}=gone_{k}.rsf' for k in ('eik', 'eikscat', 'eikhits', 'eikgroup', 'tomo', 'checker',
                                                       'holes', 'recs', 'hv', 'dem', 'array', 'mode1', 'lines')]),
        ('ddreloc',     ['gone.rsf', 'ttp=gone_ttp.rsf', 'tts=gone_tts.rsf', 'ground=gone_ground.rsf',
                         'hypo=gone_hypo.rsf']),
        ('elevslice',   ['gone.rsf', 'th=gone_th.rsf', 'zs=gone_zs.rsf', 'at=0']),
        ('hypoloc',     ['gone.rsf', 'ttp=gone_ttp.rsf', 'tts=gone_tts.rsf', 'ground=gone_ground.rsf',
                         'hypo=gone_hypo.rsf']),
        ('jointvs',     ['gone.rsf', 'start=gone_start.rsf', 'cells=gone_cells.rsf']),
        ('membrane',    ['gone.rsf', 'recs=gone_recs.rsf', 'srcs=gone_srcs.rsf']),
        ('noisecorr',   ['gone.rsf', 'srcs=gone_srcs.rsf']),
        ('pairasym',    ['gone.rsf', 'recs=gone_recs.rsf', 'flo=0.5', 'fhi=4', 'vlo=500', 'vhi=2000']),
        ('pickdisp',    ['gone.rsf', 'recs=gone_recs.rsf', 'ref=gone_ref.rsf', 'fmin=1', 'fmax=6', 'vmin=500',
                         'vmax=2000']),
        ('rayleigh',    ['gone.rsf']),
        ('raytomo',     ['gone.rsf', 'pairs=gone_pairs.rsf', 'nx=2', 'ny=2', 'dx=1', 'dy=1', 'ox=0', 'oy=0']),
        ('recovery',    ['gone.rsf', 'ref=gone_ref.rsf', 'rz=50', 'xz=0', 'yz=0', 'xr=0', 'yr=0', 'r1=150',
                         'r2=300']),
        ('refrhead',    ['gone.rsf', 'vwin=3000,8000', 'band=1.2,1.9', 'roff=3000,8000']),
        ('srclocate',   ['gone.rsf', 'recs=gone_recs.rsf', 'dx=500', 'vmin=500', 'vmax=1500']),
        ('velbody',     ['gone.rsf']),
        ('vsgate',      ['gone.rsf', 'ref=gone_ref.rsf', 'top=gone_top.rsf']),
        ('volgrid',     ['gone.rsf', 'top=gone_top.rsf', 'dem=gone_dem.rsf', 'x0=0', 'y0=0', 'dx=1', 'nx=2',
                         'ny=2']),
    ]
    ## membrane refuses without scipy before it reads its input, as its own block says
    try:
        import scipy                                           # noqa: F401
    except ImportError:
        calls = [c for c in calls if c[0] != 'membrane']
        print('test_functions: membrane skipped in missing_files, scipy is not importable (the tool refuses '
              'that first)', file=sys.stderr)
    for tool, args in calls:
        gone = [a.split('=', 1)[-1] for a in args if a.endswith('.rsf')]
        p    = subprocess.run([str(Path(build) / f'gb{tool}')] + args + ['out=gone_out.rsf'],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
        line = p.stderr.splitlines()
        check(f'{tool}: a missing input file is one line naming it, exit 1, nothing written',
              p.returncode == 1 and len(line) == 1 and line[0].startswith(f'{tool}: ')
              and 'No such file or directory' in line[0] and any(f"'{g}'" in line[0] for g in gone)
              and 'Traceback' not in p.stderr and not Path('gone_out.rsf').exists()
              and not any(Path(g).exists() for g in gone),
              f'{p.returncode} {p.stderr[-400:]!r}')
## ---- the launcher: one line, never a traceback ---------------------
## a python-backed tool given its required parameters and a file that
## does not exist names the tool and the file in one line (issue #262);
## run by a python3 that lacks numpy it names the package and how to
## get it (issue #255). the list of tools is read from tools/*/main.c,
## so a new python-backed tool without a case here fails.
NOSUCH = 'nosuch.rsf'
MISSING = {
    'backproject': ['recs=nosuch.rsf', 'vels=1', 'flo=1', 'fhi=2', 'vlo=1', 'dx=1', NOSUCH, 'out.rsf'],
    'convert'    : ['from=rsf', 'to=segy', NOSUCH, 'out.sgy'],
    'delaytime'  : ['v0=2000', NOSUCH, 'out.rsf'],
    'datavec'    : ['eik=nosuch.rsf', 'eikscat=nosuch.rsf', 'eikhits=nosuch.rsf',
                    'recs=nosuch.rsf', 'out.rsf'],
    'ddreloc'    : ['hypo=nosuch.rsf', 'ttp=nosuch.rsf', 'ground=nosuch.rsf', NOSUCH, 'out.rsf'],
    'elevslice'  : ['th=nosuch.rsf', 'zs=nosuch.rsf', 'at=1', NOSUCH, 'out.rsf'],
    'geometry'   : [NOSUCH, 'out.rsf'],
    'graph'      : [NOSUCH, 'out.png'],
    'grey'       : [NOSUCH, 'out.png'],
    'hypoloc'    : ['hypo=nosuch.rsf', 'ttp=nosuch.rsf', 'ground=nosuch.rsf', NOSUCH, 'out.rsf'],
    'jointvs'    : ['start=nosuch.rsf', NOSUCH, 'out.rsf'],
    'membrane'   : ['recs=nosuch.rsf', 'srcs=nosuch.rsf', NOSUCH, 'out.rsf'],
    'noisecorr'  : ['srcs=nosuch.rsf', NOSUCH, 'out.rsf'],
    'noisesrc'   : None,
    'pairasym'   : ['recs=nosuch.rsf', 'flo=1', 'fhi=2', 'vlo=1', 'vhi=2', NOSUCH, 'out.rsf'],
    'pickdisp'   : ['recs=nosuch.rsf', 'ref=nosuch.rsf', 'fmin=1', 'fmax=2', 'vmin=1',
                    'vmax=2', NOSUCH, 'out.rsf'],
    'rayleigh'   : ['fmin=1', 'fmax=1', 'nf=1', NOSUCH, 'out.rsf'],
    'raytomo'    : ['pairs=nosuch.rsf', 'nx=2', 'ny=2', NOSUCH, 'out.rsf'],
    'recovery'   : ['ref=nosuch.rsf', 'xz=1', 'yz=1', 'rz=1', 'xr=1', 'yr=1', 'r1=0',
                    'r2=1', NOSUCH, 'out.rsf'],
    'refrhead'   : ['vwin=1,2', 'band=1,2', 'roff=1,2', NOSUCH, 'out.rsf'],
    'srclocate'  : ['recs=nosuch.rsf', 'dx=1', 'vmin=1', 'vmax=2', NOSUCH, 'out.rsf'],
    'velbody'    : ['op=null', 'x0=0', 'y0=0', 'rad=50', 'r2=100', NOSUCH, 'out.rsf'],
    'volgrid'    : ['top=nosuch.rsf', 'dem=nosuch.rsf', 'x0=1', 'y0=1', 'dx=1', 'nx=2',
                    'ny=2', NOSUCH, 'out.rsf'],
    'vsgate'     : ['ref=nosuch.rsf', 'top=nosuch.rsf', NOSUCH, 'out.rsf'],
    'wiggle'     : [NOSUCH, 'out.png'],
}


def python_tools():
    '''
    The python-backed tools: those whose main.c hands the call to
    gbcli_python_tool.

    Returns:
        (list): the tool names, sorted
    '''
    root = HERE.parent.parent / 'tools'
    return sorted(d.name for d in root.iterdir()
                  if (d / 'main.c').exists()
                  and 'gbcli_python_tool(' in (d / 'main.c').read_text())


def launcher(build, work):
    os.chdir(work)
    tools = python_tools()
    check('the python-backed tools are found', len(tools) > 20, str(tools))
    for tool in tools:
        if tool not in MISSING:
            check(f'{tool}: a case for a file that does not exist', False,
                  f'add {tool} to MISSING in {Path(__file__).name}')
            continue
        if MISSING[tool] is None:
            continue
        p   = subprocess.run([str(Path(build) / f'gb{tool}')] + MISSING[tool],
                             capture_output=True, text=True)
        err = p.stderr.splitlines()
        if tool == 'membrane' and 'needs scipy' in p.stderr:
            print('SKIP membrane on a file that does not exist: scipy not importable',
                  file=sys.stderr)
            continue
        check(f'{tool} on a file that does not exist prints one line naming it',
              p.returncode != 0 and len(err) == 1 and err[0].startswith(f'{tool}: ')
              and NOSUCH in err[0] and 'Traceback' not in p.stderr,
              f'exit {p.returncode}: {p.stderr}')

    ## a python3 with nothing installed: a venv without pip
    bare = work / 'bare'
    v    = subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(bare)],
                          capture_output=True, text=True)
    py   = bare / 'bin' / 'python3'
    if v.returncode != 0 or not py.exists():
        check('a venv with no packages can be made', False, v.stderr)
        return
    make(build, 'cube.rsf', 'spike', 'n1=20', 'n2=8')
    for tool in ['grey', 'wiggle', 'graph', 'rayleigh']:
        args = ['out=fig.png'] if tool != 'rayleigh' else ['fmin=1', 'fmax=1', 'nf=1',
                                                          'out=c.rsf']
        with open('cube.rsf', 'rb') as f:
            p = subprocess.run([str(Path(build) / f'gb{tool}')] + args, stdin=f,
                               capture_output=True, text=True,
                               env={**os.environ, 'GB_PYTHON': str(py)})
        err = p.stderr.splitlines()
        check(f'{tool} under a python3 without numpy says so in one line',
              p.returncode == 1 and len(err) == 1
              and err[0].startswith(f'{tool}: needs the python package numpy')
              and 'GB_PYTHON' in err[0] and 'docs/install.md' in err[0],
              f'exit {p.returncode}: {p.stderr}')


if __name__ == '__main__':
    sys.exit(main())
