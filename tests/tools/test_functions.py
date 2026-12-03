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


def rewritten(name, res, path, work, store):
    '''write() of the result under the file's own history line is the file.'''
    from gabbro.io import rsf
    line = rsf.open(path).history
    out  = Path(work) / f'{Path(path).stem}_again.rsf'
    store.write(out, res, history=line, pack=True)
    check(f'{name}: write() of what run() returned is the command line\'s file, byte for byte',
          out.read_bytes() == Path(path).read_bytes(),
          f'{out.read_bytes()[:200]!r} vs {Path(path).read_bytes()[:200]!r}')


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
              printed == '' and len(heard) == (2 if i == 3 else 1)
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
    volumes(build, work)

    print(f'test_functions: {checks} checks, {fails} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
