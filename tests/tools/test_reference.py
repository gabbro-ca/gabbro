#!/usr/bin/env python3
# the tool exit criterion, PLAN sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the tool exit criterion, PLAN sect. 5.5: every Tier 1 tool is held
against an independent reference, an analytic solution or numpy,
never another implementation's committed output. This file is that
reference for the compute tools; the smoke suite covers the same
tools with in-test arithmetic, but only at sizes a reader can redo
by hand, and this one covers them at sizes only a second
implementation can check.

    python3 -B tests/tools/test_reference.py --build build-make [--only NAME ...]
    python3 -B tests/tools/test_reference.py --build build-make --self-test

--only runs the test functions of the tools named and no others, while
a tool's test is being written: a name picks test_<name> and every
test_<name>_<more>, and a name that picks none is refused.

Comparisons follow PLAN sect. 5.5: exact where the tool moves values
without arithmetic (spike, window), rtol 1e-6 where float32
arithmetic is involved (smooth, attr).
'''
import argparse
import atexit
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'test_reference: left in {path}', file=sys.stderr)
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402

checks = 0
fails  = 0
skips  = 0


def check(name, ok, detail=''):
    global checks, fails
    checks += 1
    if not ok:
        fails += 1
        print(f'FAIL {name}\n  {detail}', file=sys.stderr)


def skip(name, why):
    '''a check that could not run here, said out loud and counted,
    never a silent pass (review 2026-09-25, 1.4).'''
    global skips
    skips += 1
    print(f'SKIP {name}: {why}', file=sys.stderr)


def run(build, tool, *args, out=None):
    '''run one tool; returns the completed process. the tool starts on
    /dev/null, as a flow starts it, and not on the standard input of
    this suite (a pipe under ci), which cat, add and interleave would
    say they do not read (issue #248).'''
    cmd = [str(Path(build) / 'gb'), tool] + [str(a) for a in args]
    if out is not None:
        cmd.append(str(out))
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env)


def write_input(path, arr, axes):
    with rsf.create(path, axes=axes, data_format='native_float') as w:
        w.array[:] = arr


def read_output(path):
    return np.array(rsf.RsfFile(path).array)


## float64 through the tools (issue #195): a converted tool reads
## native_double and writes it, so its double case is held to a double
## tolerance against numpy in float64, never float32's 1e-6.
DTOL = 1e-13


def write_double(path, arr, axes):
    with rsf.create(path, axes=axes, data_format='native_double') as w:
        w.array[:] = arr


def out_format(path):
    return rsf.RsfFile(path).data_format


def fine64(rng, shape):
    '''float64 values float32 cannot hold: each one moves when
    narrowed, so a tool that narrows anywhere fails the double check.'''
    return rng.standard_normal(shape) * 0.5 + 1e-9


## ---- spike ---------------------------------------------------------
## a generator against a generator: numpy builds the same cube from
## the same parameter meaning, independently of the C code.

def test_spike(build, work):
    out = work / 'spike.rsf'
    p = run(build, 'spike', 'n1=7', 'n2=5', 'nsp=3',
            'k1=2,5,5', 'k2=0,3,3', 'mag=1.5,-2,0.25', out=out)
    check('spike runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return

    ref = np.zeros((5, 7), dtype='=f8')
    ref[:, 1]  += 1.5           # k1=2 k2=0: the whole of axis 2
    ref[2, 4]  += -2.0          # coincident spikes add
    ref[2, 4]  += 0.25
    got = read_output(out)
    check('spike equals its numpy construction',
          got.shape == ref.shape and
          np.array_equal(got, ref.astype('=f4')),
          f'shape {got.shape} vs {ref.shape}')


## ---- window --------------------------------------------------------
## selection moves values without arithmetic, so the comparison is
## exact: the output must be a numpy slice of the input, bit for bit.

def test_window(build, work):
    rng = np.random.default_rng(20260826)
    arr = rng.standard_normal((5, 4, 6)).astype('=f4')
    src = work / 'win_in.rsf'
    write_input(src, arr, [
        rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(5, 1.0, 0.0, None, None)])

    out = work / 'win_out.rsf'
    p = run(build, 'window', 'f1=1', 'j1=2', 'n1=2', 'f2=1',
            'f3=-3', 'squeeze=n', src, out=out)
    check('window runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = arr[2:, 1:, 1:1 + 2 * 2:2]
        got = read_output(out)
        check('window equals its numpy slice',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    out2 = work / 'win_out2.rsf'
    p = run(build, 'window', 'min1=-0.5', 'max1=0.5', src, out=out2)
    check('window by coordinate runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ## axis 1 coordinates are -1 + 0.5*i: [-0.5, 0.5] keeps 1..3.
        ref = arr[:, :, 1:4]
        got = read_output(out2)
        check('window by coordinate equals its numpy slice',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    ## an empty axis stays empty for every j (issue #153): the count
    ## of the samples that remain once kept one sample of none.
    (work / 'win_empty.bin').write_bytes(b'')
    for shape, arg in [((0, 3), 'j1=2'), ((0, 3), 'j1=5'),
                       ((3, 0), 'j2=2'), ((0, 3), 'j1=1')]:
        src0 = work / 'win_empty.rsf'
        src0.write_text(f'n1={shape[0]} n2={shape[1]} esize=4 '
                        'data_format="native_float" '
                        f'in="{work / "win_empty.bin"}"\n')
        out0 = work / 'win_empty_out.rsf'
        p = run(build, 'window', arg, 'squeeze=n', src0, out=out0)
        try:
            got = tuple(a.n for a in rsf.RsfFile(out0).axes)
        except Exception as err:
            got = repr(err)
        tag = '[control] ' if arg == 'j1=1' else ''
        check(f'{tag}window {arg} keeps the empty axis of {shape} empty',
              p.returncode == 0 and got == shape,
              f'exit {p.returncode}, shape {got}, {p.stderr}')

    ## the row names key1..keyM of a header table name the rows kept,
    ## in order, after a window of axis 1 by f1, j1, n1 or by rows=,
    ## and are dropped where squeeze moves a single kept row behind
    ## the other axes (issue #155). a free key that only starts with
    ## "key" is not a row name and rides along.
    names = ['year', 'day', 'hour', 'minute']
    tab = np.tile(np.arange(4, dtype='=f4'), (2, 1))
    tsrc = work / 'win_tab.rsf'
    with rsf.create(tsrc, axes=[rsf.Axis(4, 1.0, 0.0, None, None),
                                rsf.Axis(2, 1.0, 0.0, None, None)],
                    data_format='native_float',
                    keys={'keyword': 'kept', 'key1': 'year', 'key2': 'day',
                          'key3': 'hour', 'key4': 'minute'}) as w:
        w.array[:] = tab

    def rownames(hdr):
        return [hdr[f'key{k}'].strip('"') for k in range(1, 10)
                if f'key{k}' in hdr]

    for args, rows, ref in [
        (['f1=2'],                   [2, 3],       tab[:, [2, 3]]),
        (['f1=1', 'j1=2'],           [1, 3],       tab[:, [1, 3]]),
        (['n1=3'],                   [0, 1, 2],    tab[:, :3]),
        (['rows=minute,year'],       [3, 0],       tab[:, [3, 0]]),
        (['rows=hour', 'squeeze=n'], [2],          tab[:, [2]]),
        (['f1=2', 'n1=1'],           [],           tab[None, :, 2]),
        (['rows=hour'],              [],           tab[None, :, 2]),
        (['f2=1', 'squeeze=n'],      [0, 1, 2, 3], tab[1:]),
    ]:
        out = work / 'win_tab_out.rsf'
        p = run(build, 'window', *args, tsrc, out=out)
        if p.returncode != 0:
            check(f'window {" ".join(args)} on a header table runs', False,
                  p.stderr)
            continue
        f = rsf.RsfFile(out)
        got = np.array(f.array)
        want = [names[r] for r in rows]
        ok = rownames(f.header) == want and \
            f.header.get('keyword', '').strip('"') == 'kept' and \
            got.shape == ref.shape and np.array_equal(got, ref)
        tag = '[control] ' if args[0] == 'f2=1' else ''
        check(f'{tag}window {" ".join(args)} names the rows kept '
              f'{want or "nowhere"}', ok,
              f'names {rownames(f.header)}, keyword '
              f'{f.header.get("keyword")}, shape {got.shape}')
    run(build, 'window', 'f1=2', tsrc, out=work / 'win_tab2.rsf')
    p = run(build, 'window', 'rows=year', work / 'win_tab2.rsf',
            out=work / 'win_tab_out.rsf')
    check('window rows=year after a window f1=2 is refused: year is '
          'no longer a row', p.returncode != 0 and
          len(p.stderr.splitlines()) == 1, f'exit {p.returncode}: {p.stderr}')

    ## squeeze moves the length-1 axes behind the others, and epoch<i>,
    ## coord<i> and coord_<name>_axis move with their axes (issue
    ## #367); squeeze=n moves nothing. a coordinate on an axis the
    ## window shortens is left for the reader's length check.
    e1, e3 = '2017-09-18T00:00:00Z', '2017-09-01T00:00:00Z'
    keys = {'epoch1': e1, 'epoch3': e3,
            'coord2': coord_file(work / 'win_c2.rsf', [0.0, 1.0, 3.0, 7.0]),
            'coord_day': coord_file(work / 'win_cd.rsf', [0.0, 1.0, 2.0, 4.0,
                                                          5.0]),
            'coord_day_axis': '3'}
    ksrc = work / 'win_keys.rsf'
    with rsf.create(ksrc, axes=[rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
                                rsf.Axis(4, 2.0, 10.0, 'Station', None),
                                rsf.Axis(5, 86400.0, 0.0, 'Day', 's')],
                    data_format='native_float', keys=keys) as w:
        w.array[:] = arr
    want_in = bound_keys(rsf.RsfFile(ksrc).header)
    for args, to, ref in [
        (['f2=1', 'n2=1'], {2: 3, 3: 2},       arr[:, 1, :]),
        (['f1=2', 'n1=1'], {1: 3, 2: 1, 3: 2}, arr[:, :, 2]),
        (['f2=1', 'n2=1', 'squeeze=n'], {},    arr[:, 1:2, :]),
        (['f3=1', 'n3=1'], {},                 arr[1, :, :]),
    ]:
        out = work / 'win_keys_out.rsf'
        p = run(build, 'window', *args, ksrc, out=out)
        if p.returncode != 0:
            check(f'window {" ".join(args)} with epochs runs', False,
                  p.stderr)
            continue
        got = bound_keys(rsf.RsfFile(out).header)
        want = moved_keys(want_in, to)
        tag = '[control] ' if not to else ''
        check(f'{tag}window {" ".join(args)} moves epoch<i>, coord<i> and '
              f'coord_<name>_axis with their axes',
              got == want and np.array_equal(
                  read_output(out).reshape(ref.shape), ref),
              f'{got} vs {want}')
    p = run(build, 'window', 'f1=2', 'n1=1', ksrc, out=out)
    if p.returncode == 0:
        seen, warned = read_quiet(out)
        check('window f1=2 n1=1: the reader finds the epochs and the '
              'coordinates on their new axes, without a warning',
              not warned and seen[0] == (
                  None, np.datetime64(e3.rstrip('Z'), 'ns'),
                  np.datetime64(e1.rstrip('Z'), 'ns')) and
              seen[1][0] == [0.0, 1.0, 3.0, 7.0] and
              seen[2] == {'day': (2, [0.0, 1.0, 2.0, 4.0, 5.0])},
              f'{seen}, {warned}')


## ---- a d or o that is not a number ---------------------------------
## a hand-made header with a decimal comma or a unit glued to the
## sampling (issue #373): the reader takes the default, as it did, and
## the tool that read it says so once; the numbers moved are numpy's.

def test_window_numbers(build, work):
    arr = np.arange(8, dtype='=f4')
    arr.tofile(work / 'num.bin')
    said = "has {key}={tok}, which is not a number, so it reads as the default, {key}={dflt};"
    for key, tok, dflt in [('d1', '0,004', '1'), ('d1', '4e-3s', '1'),
                           ('o1', '0,004', '0'), ('o1', '4e-3s', '0')]:
        tag = f'{key}={tok}'
        src = work / f'num_{key}_{tok.replace(",", "c")}.rsf'
        keys = {'d1': '0.5', 'o1': '2', key: tok}
        src.write_text(f'n1=8 d1={keys["d1"]} o1={keys["o1"]} esize=4 '
                       f'data_format="native_float" in="{work / "num.bin"}"\n')
        out = work / 'num_out.rsf'
        p = run(build, 'window', 'f1=0', 'n1=4', src, out=out)
        line = p.stderr.splitlines()
        check(f'window on {tag} runs, and says in one line that it reads '
              f'{key}={dflt}: the file, the key, the token, the default',
              p.returncode == 0 and len(line) == 1
              and line[0].startswith(f"window: note: '{src}' ")
              and said.format(key=key, tok=tok, dflt=dflt) in line[0],
              f'exit {p.returncode}: {p.stderr}')
        if p.returncode != 0:
            continue
        hdr = rsf.RsfFile(out).header
        check(f'window on {tag} moves the samples as before and writes '
              f'{key}={dflt}, the other key as given',
              np.array_equal(read_output(out), arr[:4])
              and hdr.get(key) == dflt
              and all(hdr.get(k) == v for k, v in keys.items() if k != key),
              str(hdr))

        ## the header written holds the default, so the next stage has
        ## nothing to say: one line for a pipeline, from the stage that
        ## read the bad key.
        p = run(build, 'window', 'n1=2', out, out=work / 'num_out2.rsf')
        check(f'the next tool after {tag} says nothing',
              p.returncode == 0 and p.stderr == '', p.stderr)
        p = subprocess.run(f'{build}/gbwindow n1=4 < {src} | {build}/gbscale dscale=2 '
                           f'| {build}/gbattr want=max', shell=True,
                           capture_output=True, text=True,
                           env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
        line = p.stderr.splitlines()
        check(f'a pipeline on {tag} says it once, at the stage that read it',
              p.returncode == 0 and p.stdout.split() == ['6']
              and len(line) == 1 and line[0].startswith('window: note: ')
              and said.format(key=key, tok=tok, dflt=dflt) in line[0],
              f'exit {p.returncode}: {p.stdout} {p.stderr}')

        ## gbin describes the file as it is: the raw token.
        p = run(build, 'in', src)
        check(f'gbin still shows the raw token of {tag}',
              p.returncode == 0 and f' {tag} ' in p.stdout,
              f'exit {p.returncode}: {p.stdout} {p.stderr}')

        ## the python reader: the same value, and the same four names.
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            ax = rsf.RsfFile(src).axes[0]
        told = [str(w.message) for w in caught]
        check(f'the python reader reads {key}={dflt} from {tag} and warns '
              f'once: the file, the key, the token, the default',
              (ax.d, ax.o) == tuple(float({**keys, key: dflt}[k]) for k in ('d1', 'o1'))
              and len(told) == 1
              and told[0].startswith(f'{src}: {tag} is not a number, so it '
                                     f'reads as the default, {key}={dflt};'),
              f'{ax}, {told}')

    ## [control] numbers in both keys: the values, and not a word.
    src = work / 'num_good.rsf'
    src.write_text('n1=8 d1=4e-3 o1=0.004 esize=4 data_format="native_float" '
                   f'in="{work / "num.bin"}"\n')
    out = work / 'num_good_out.rsf'
    p = run(build, 'window', 'n1=4', src, out=out)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        ax = rsf.RsfFile(out).axes[0] if p.returncode == 0 else None
    check('[control] window on d1=4e-3 o1=0.004 says nothing, nor does the '
          'python reader, and both keys are kept',
          p.returncode == 0 and p.stderr == '' and not caught
          and ax is not None and (ax.d, ax.o) == (0.004, 0.004),
          f'exit {p.returncode}: {p.stderr} {ax} {[str(w.message) for w in caught]}')


## ---- segment -------------------------------------------------------
## overlapping segments against a numpy stack of strided slices; the
## segment axis carries the starts, the segment's own time starts at 0.

def test_segment(build, work):
    rng = np.random.default_rng(20261016)
    arr = rng.standard_normal((3, 4, 20)).astype('=f4')
    src = work / 'seg_in.rsf'
    write_input(src, arr, [
        rsf.Axis(20, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])

    out = work / 'seg_out.rsf'
    p = run(build, 'segment', 'len=8', 'hop=4', src, out=out)
    check('segment runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        nseg = (20 - 8) // 4 + 1
        ref  = np.stack([arr[..., 4 * s:4 * s + 8] for s in range(nseg)], axis=-2)
        got  = read_output(out)
        check('segment equals numpy strided slices',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')
        ax = rsf.RsfFile(out).axes
        check('segment axes: time from 0, starts every hop d1, the rest shifted up',
              (ax[0].n, ax[0].d, ax[0].o) == (8, 0.5, 0.0)
              and (ax[1].n, ax[1].d, ax[1].o, ax[1].label, ax[1].unit) == (nseg, 2.0, -1.0, 'Window', 's')
              and (ax[2].n, ax[2].d, ax[2].o) == (4, 2.0, 10.0)
              and (ax[3].n, ax[3].d, ax[3].o) == (3, 1.0, 0.0),
              str([(a.n, a.d, a.o, a.label, a.unit) for a in ax]))

    ## hop equal to len is the disjoint cut put would relabel
    out2 = work / 'seg_out2.rsf'
    p = run(build, 'segment', 'len=5', 'hop=5', src, out=out2)
    check('segment with hop = len runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = arr.reshape(3, 4, 4, 5)
        got = read_output(out2)
        check('segment with hop = len is the reshape',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    ## the record's epoch moves with its time to axis 2, the window
    ## starts, and an epoch above moves up by one; axis 1, the time
    ## within a window, carries none (issue #337).
    esrc = work / 'seg_epoch.rsf'
    t0   = '2025-09-22T22:31:04.770Z'
    with rsf.create(esrc, axes=[rsf.Axis(20, 0.5, -1.0, 'Time', 's'),
                                rsf.Axis(4, 2.0, 10.0, None, None)],
                    data_format='native_float',
                    keys={'epoch1': t0, 'epoch2': '2020-01-01T00:00:00Z',
                          'epochal': 'kept'}) as w:
        w.array[:] = arr[0]
    out3 = work / 'seg_epoch_out.rsf'
    p = run(build, 'segment', 'len=8', 'hop=4', esrc, out=out3)
    check('segment of a file with epochs runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        f    = rsf.RsfFile(out3)
        hdr  = {k: v.strip('"') for k, v in f.header.items()}
        ax   = f.axes[1]
        ref  = np.datetime64(t0[:-1]) + np.array(
            [int(round((-1.0 + 4 * 0.5 * s) * 1e9)) for s in range(4)],
            dtype='timedelta64[ns]')
        got  = f.epochs[1] + np.array(
            [int(round((ax.o + s * ax.d) * 1e9)) for s in range(ax.n)],
            dtype='timedelta64[ns]')
        check('segment moves epoch1 to epoch2, none on axis 1, epoch2 to '
              'epoch3, and keeps a key that only starts with epoch',
              'epoch1' not in hdr and hdr.get('epoch2') == t0
              and hdr.get('epoch3') == '2020-01-01T00:00:00Z'
              and hdr.get('epochal') == 'kept' and f.epochs[0] is None,
              f'{hdr}, epochs {f.epochs}')
        check('segment: the windows\' absolute starts read back through '
              'RsfFile.epochs', f.epochs[1] is not None
              and np.array_equal(got, ref), f'{got} vs {ref}')

    p = run(build, 'segment', 'len=25', 'hop=4', src, out=work / 'seg_bad.rsf')
    check('segment refuses a segment longer than the axis',
          p.returncode != 0 and 'more than' in p.stderr, p.stderr)
    check('the refusal left nothing behind', not (work / 'seg_bad.rsf').exists())


## ---- smooth --------------------------------------------------------
## an independent triangle: numpy mirrors the edges and correlates
## with the weights (r-|lag|)/r^2, in float64, axis by axis.

def triangle_1d(arr, r, axis):
    if r == 1:
        return arr
    lags = np.arange(-(r - 1), r)
    wts  = (r - np.abs(lags)) / float(r * r)
    x    = np.moveaxis(arr, axis, -1)
    n    = x.shape[-1]
    ## numpy's pad(mode='reflect') mirrors about the edge sample
    ## itself; the tool mirrors about the half-sample outside it, so
    ## build the index map by hand: index -1 is sample 0, index n is
    ## sample n-1, folding as often as a wide rect needs.
    idx  = np.arange(-(r - 1), n + r - 1)
    while (idx < 0).any() or (idx >= n).any():
        idx = np.where(idx < 0, -1 - idx, idx)
        idx = np.where(idx >= n, 2 * n - 1 - idx, idx)
    pad  = x[..., idx]
    out  = np.zeros_like(x, dtype='=f8')
    for k, wt in zip(range(2 * r - 1), wts):
        out += wt * pad[..., k:k + n]
    return np.moveaxis(out, -1, axis)


def test_smooth(build, work):
    rng = np.random.default_rng(20260827)
    arr = rng.standard_normal((4, 9)).astype('=f4')
    src = work / 'smo_in.rsf'
    write_input(src, arr, [
        rsf.Axis(9, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for args, rects, repeat in [
        (['rect1=3'],            (3, 1), 1),
        (['rect1=4', 'rect2=2'], (4, 2), 1),
        (['rect1=2', 'repeat=3'], (2, 1), 3),
        (['rect1=12'],           (12, 1), 1),   # wider than the axis
    ]:
        out = work / 'smo_out.rsf'
        p = run(build, 'smooth', *args, src, out=out)
        check(f'smooth {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = arr.astype('=f8')
        for _ in range(repeat):
            ref = triangle_1d(ref, rects[0], axis=-1)
            ref = triangle_1d(ref, rects[1], axis=0)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'smooth {" ".join(args)} matches numpy', ok, detail)

    ## independent of the reflection map above (the 2026-09-26 review's
    ## F05): an interior impulse comes out as the analytic triangle
    ## (r - |i - 10|)/r^2, the sum is conserved whatever the box's reach,
    ## and a constant stays itself
    imp = np.zeros((1, 21), dtype='=f4')
    imp[0, 10] = 1.0
    srci = work / 'sm_imp.rsf'
    write_input(srci, imp, [rsf.Axis(21, 1.0, 0.0, None, None),
                            rsf.Axis(1, 1.0, 0.0, None, None)])
    out = work / 'sm_imp_out.rsf'
    for rr in (2, 3, 5):
        p = run(build, 'smooth', f'rect1={rr}', srci, out=out)
        tri = np.array([(rr - abs(i - 10)) / rr ** 2 if abs(i - 10) < rr else 0.0
                        for i in range(21)])
        got = read_output(out).reshape(-1) if p.returncode == 0 else None
        check(f'smooth rect1={rr} F05 an impulse is the analytic triangle',
              got is not None and np.abs(got - tri).max() < 1e-6,
              p.stderr if got is None else f'{np.abs(got - tri).max():.2e}')
    p = run(build, 'smooth', 'rect1=40', srci, out=out)
    check('smooth rect1=40 F05 conserves the sum past the trace\'s length',
          p.returncode == 0 and abs(float(read_output(out).sum()) - 1.0) < 1e-6,
          p.stderr)
    write_input(srci, np.full((1, 21), 2.0, dtype='=f4'),
                [rsf.Axis(21, 1.0, 0.0, None, None), rsf.Axis(1, 1.0, 0.0, None, None)])
    p = run(build, 'smooth', 'rect1=40', srci, out=out)
    check('smooth rect1=40 F05 keeps a constant',
          p.returncode == 0 and np.abs(read_output(out) - 2.0).max() < 1e-6, p.stderr)
    p = run(build, 'smooth', 'rect1=3', 'repeat=0', srci, out=out)
    check('smooth F05 refuses repeat=0', p.returncode != 0)

    ## the two running boxes of issue #172 against the same numpy
    ## triangle: a rect of every kind (even, odd, longer than the axis,
    ## its period 2n, and a period and one), on an axis longer than the
    ## 4096 samples the tool takes a line in, and on one of 3
    rng  = np.random.default_rng(20261203)
    wide = rng.standard_normal((3, 9000)).astype('=f4')
    srcw = work / 'smo_wide.rsf'
    write_input(srcw, wide, [
        rsf.Axis(9000, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(3, 0.1, 0.0, None, None)])
    for args, rects in [
        (['rect1=50'],            (50, 1)),
        (['rect1=51'],            (51, 1)),
        (['rect1=4097'],          (4097, 1)),   # longer than a piece of the line
        (['rect1=5000', 'rect2=2'], (5000, 2)),
        (['rect2=5'],             (1, 5)),      # one short of the period
        (['rect2=6'],             (1, 6)),      # the period: the mean of the axis
        (['rect2=7'],             (1, 7)),      # the period and one
        (['rect1=3', 'rect2=20'], (3, 20)),     # three periods and two
    ]:
        p = run(build, 'smooth', *args, srcw, out=out)
        ref = triangle_1d(wide.astype('=f8'), rects[0], axis=-1)
        ref = triangle_1d(ref, rects[1], axis=0)
        got = read_output(out) if p.returncode == 0 else None
        check(f'smooth {" ".join(args)} on 9000 by 3 matches numpy',
              got is not None and got.shape == ref.shape and
              np.allclose(got, ref, rtol=1e-6, atol=1e-7),
              p.stderr if got is None else f'max diff {np.max(np.abs(got - ref))}')

    ## one sample of 1e30 among samples of 1e-5: an output is the sum of
    ## its own window and nothing else, so beyond the reach of the large
    ## sample the small ones come out to 1e-6 of themselves. a sum that
    ## adds the entering sample and takes off the leaving one would keep
    ## the rounding of the large one, 1e14 here, for the rest of the line
    tall = (rng.standard_normal((1, 6000)) * 1e-5).astype('=f4')
    tall[0, 2000] = 1e30
    srct = work / 'smo_tall.rsf'
    write_input(srct, tall, [rsf.Axis(6000, 1.0, 0.0, None, None),
                             rsf.Axis(1, 1.0, 0.0, None, None)])
    for rr in (10, 300):
        p = run(build, 'smooth', f'rect1={rr}', srct, out=out)
        ref = triangle_1d(tall.astype('=f8'), rr, axis=-1)
        far = np.abs(np.arange(6000) - 2000) >= rr
        got = read_output(out) if p.returncode == 0 else None
        check(f'smooth rect1={rr} keeps samples of 1e-5 whole beside one of 1e30',
              got is not None and np.allclose(got[0, far], ref[0, far],
                                              rtol=1e-6, atol=1e-12),
              p.stderr if got is None else
              f'max diff {np.max(np.abs(got[0, far] - ref[0, far]))}')

    ## the time does not grow with rect (issue #172): rect1=1000 takes
    ## what rect1=10 takes, where each output once summed 2 * rect taps
    ## and took 100 times as long. the best of three runs each, and a
    ## second of slack, so a busy machine does not fail it
    import time
    flat = work / 'smo_flat.rsf'
    write_input(flat, np.ones((1500, 2000), dtype='=f4'),
                [rsf.Axis(2000, 1.0, 0.0, None, None),
                 rsf.Axis(1500, 1.0, 0.0, None, None)])
    took = {}
    for rr in (10, 1000):
        took[rr] = []
        for _ in range(3):
            t0 = time.perf_counter()
            p  = run(build, 'smooth', f'rect1={rr}', flat, out=out)
            took[rr].append(time.perf_counter() - t0)
        took[rr] = min(took[rr]) if p.returncode == 0 else float('inf')
    check('smooth rect1=1000 takes the time of rect1=10, not 100 times it',
          took[1000] < 5.0 * took[10] + 1.0,
          f'{took[10]:.2f} s and {took[1000]:.2f} s')

    ## mem= (ADR 0045, issue #172): the input is held once, 4 bytes a
    ## sample, with a scratch of at most 40 bytes for each sample of the
    ## widest rect and 33 kB; an input past the budget is refused in one
    ## line, before it is read, and nothing is written
    outm = work / 'smo_mem.rsf'
    p = run(build, 'smooth', 'rect1=3', 'mem=9.4e-5', srcw, out=outm)
    check('smooth mem=9.4e-5 refuses the 108 kB input in one line that says '
          'to raise mem=',
          p.returncode != 0 and len(p.stderr.splitlines()) == 1 and
          'raise mem=' in p.stderr and 'GB' in p.stderr, p.stderr)
    check('the refusal gives the two sizes with no exponent (review U14), '
          'the need rounded up: mem=1.32e-4 below is what it names',
          '0.000132 GB' in p.stderr and '0.0000939 GB' in p.stderr and
          'e-' not in p.stderr, p.stderr)
    check('the refusal left nothing behind', not outm.exists())
    p0 = run(build, 'smooth', 'rect1=3', srcw, out=out)
    p  = run(build, 'smooth', 'rect1=3', 'mem=1.32e-4', srcw, out=outm)
    check('[control] smooth mem=1.32e-4 holds the same input and writes what '
          'no mem= writes',
          p0.returncode == 0 and p.returncode == 0 and
          np.array_equal(read_output(outm), read_output(out)),
          p0.stderr + p.stderr)
    p = run(build, 'smooth', 'rect1=3', 'mem=0', srcw, out=outm)
    check('smooth mem=0 is refused in one line',
          p.returncode != 0 and len(p.stderr.splitlines()) == 1 and
          'mem=0 must be positive' in p.stderr, p.stderr)

    ## float64 in, float64 out (issue #195): a double input is held and
    ## smoothed in double, where a float one is narrowed after each axis
    ## and each repeat, so several passes over values float32 cannot
    ## hold fail the check if any pass narrows. a line longer than the
    ## 4096 samples of a piece carries its halo in double too
    a64   = fine64(rng, (3, 5, 9))
    src8  = work / 'smo_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(9, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    w64   = fine64(rng, (2, 9000))
    srcw8 = work / 'smo_wide64.rsf'
    write_double(srcw8, w64, [
        rsf.Axis(9000, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(2, 0.1, 0.0, None, None)])
    out8 = work / 'smo_out64.rsf'
    for args, rects, repeat, s8, x8 in [
        (['rect1=3'],                        (3, 1, 1),  1, src8,  a64),
        (['rect1=4', 'rect2=2', 'rect3=2'],  (4, 2, 2),  1, src8,  a64),
        (['rect1=2', 'rect2=3', 'repeat=3'], (2, 3, 1),  3, src8,  a64),
        (['rect1=12'],                       (12, 1, 1), 1, src8,  a64),   # past the axis
        (['rect2=11'],                       (1, 11, 1), 1, src8,  a64),   # a period and one
        (['rect1=4097'],                     (4097, 1),  1, srcw8, w64),   # longer than a piece
    ]:
        p = run(build, 'smooth', *args, s8, out=out8)
        check(f'smooth {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = x8
        for _ in range(repeat):
            for k, r in enumerate(rects):
                ref = triangle_1d(ref, r, axis=x8.ndim - 1 - k)
        got = read_output(out8)
        check(f'smooth {" ".join(args)} on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'smooth {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref)) if got.shape == ref.shape else got.shape}')
    p = run(build, 'smooth', 'rect1=3', srcw, out=out8)
    check('smooth [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)

    ## mem= counts 8 bytes a sample of a double input: the budget that
    ## held the float input above refuses its samples as double, and
    ## names the need, the double input and the same scratch
    srcd = work / 'smo_wide_d.rsf'
    write_double(srcd, wide.astype('=f8'), [
        rsf.Axis(9000, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(3, 0.1, 0.0, None, None)])
    outm.unlink(missing_ok=True)
    p = run(build, 'smooth', 'rect1=3', 'mem=1.32e-4', srcd, out=outm)
    check('smooth mem=1.32e-4 refuses the same input as double, 216 kB, in '
          'one line that names 0.000232 GB',
          p.returncode != 0 and len(p.stderr.splitlines()) == 1 and
          '0.000232 GB' in p.stderr and 'raise mem=' in p.stderr and
          not outm.exists(), p.stderr)
    p = run(build, 'smooth', 'rect1=3', 'mem=2.32e-4', srcd, out=outm)
    check('smooth mem=2.32e-4 holds it, and its float32 values smooth in '
          'double to what the float run writes, narrowed once',
          p.returncode == 0 and
          np.array_equal(read_output(outm).astype('=f4'), read_output(out)),
          p.stderr)

    ## a float input is held as float: the double run's peak exceeds the
    ## float run's by at least half of the 4 bytes a sample it gains
    peaks = []
    big   = np.random.default_rng(20261213).standard_normal((8, 200_000))
    for name, fmt in (('smo_mem32', 'native_float'),
                      ('smo_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 1.0, 0.0, None, None)],
                        data_format=fmt) as wr:
            wr.array[:] = big
        rc, rss = peak_rss(build, 'smooth', ['rect1=5'], msrc,
                           work / f'{name}_out.rsf')
        check(f'smooth {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('smooth holds a float input as float: its peak memory is below '
          'the double run\'s by the input',
          peaks[1] - peaks[0] >= 0.5 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


## ---- in ------------------------------------------------------------
## gbin --json carries the free keys, each as its last binding, and the
## history, under the names the store's report uses (issue #283).

def test_in_keys(build, work):
    a = work / 'in_keys.rsf'
    b = work / 'in_keys2.rsf'
    for cmd, dst in [(f'{build}/gbspike n1=10 n2=3 | {build}/gbput shot=7 note=field', a),
                     (f'{build}/gbput shot=8 < {a}', b)]:
        with open(dst, 'wb') as f:
            subprocess.run(cmd + ' pack=y', shell=True, stdout=f, check=True,
                           env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    for src, shot, nhist in [(a, '7', 2), (b, '8', 3)]:
        p = run(build, 'in', '--json', src)
        try:
            d = json.loads(p.stdout)
        except ValueError:
            d = {}
        check(f'gbin --json of {src.name} carries shot={shot}, note and '
              f'{nhist} history lines',
              p.returncode == 0 and d.get('keys') == {'shot': shot, 'note': 'field'}
              and len(d.get('history', [])) == nhist
              and d['history'][-1].startswith('# put ')
              and not set(d.get('keys', {})) & {'n1', 'd1', 'o1', 'in', 'esize',
                                               'data_format'},
              f'exit {p.returncode}: {p.stdout} {p.stderr}')

    ## the text report lists the same keys after the axes, one per
    ## line, a number bare and a string quoted (ruling of 2026-12-04).
    p     = run(build, 'in', a)
    lines = p.stdout.splitlines()
    last  = max((i for i, l in enumerate(lines) if l.startswith('    n2=')),
                default=-1)
    check('gbin of in_keys.rsf lists shot=7 and note="field" after the axes',
          p.returncode == 0 and last > 0
          and lines[last + 1:last + 3] == ['    shot=7', '    note="field"']
          and lines[last + 3].lstrip('\t').endswith('bytes'),
          f'exit {p.returncode}: {p.stdout} {p.stderr}')

    ## a key bound twice is reported once, at its last binding, the one
    ## a reader takes.
    c = work / 'in_keys3.rsf'
    c.write_bytes(b'n1=4\nesize=4\ndata_format="native_float"\nshot=7\n'
                  b'note="a"\nshot=8\nin="stdin"\n\x0c\x0c\x04' + bytes(16))
    p    = run(build, 'in', c)
    keys = [l for l in p.stdout.splitlines()
            if l.startswith(('    shot=', '    note='))]
    check('gbin reports a key bound twice once, at its last binding',
          p.returncode == 0 and keys == ['    shot=8', '    note="a"'],
          f'exit {p.returncode}: {p.stdout} {p.stderr}')
    p = run(build, 'in', '--json', c)
    check('gbin --json reports a key bound twice at its last binding',
          p.returncode == 0
          and json.loads(p.stdout).get('keys') == {'shot': '8', 'note': 'a'},
          f'exit {p.returncode}: {p.stdout} {p.stderr}')


## ---- the report tools: attr, disfil, in ----------------------------
## a report is text, of one file for attr and disfil: a second file is
## refused in one line, where it was ignored without a word, and
## output=, out= and -o write the report to the file named, where the
## option was listed and not read (issue #282).

ONE_INPUT = ('expected one input, got 2: a report is of one file, and '
             'output= names where it is written')


def test_report_output(build, work):
    a, b, gone = (work / f'rep_{n}.rsf' for n in ('a', 'b', 'nosuch'))
    for f, mag in [(a, 2), (b, 5)]:
        run(build, 'spike', 'n1=10', 'n2=3', f'mag={mag}', 'pack=y', out=f)
    calls = {'attr': ['want=max'], 'disfil': ['count=3'], 'in': []}
    txt   = work / 'rep_out.txt'

    ## a second file can get no answer from attr or disfil, there or
    ## not, named after the first or beside -i: one line, before
    ## anything opens. in reads every file it is given [control].
    for tool in ('attr', 'disfil'):
        for what, argv in [('a second file', [a, b]),
                           ('a second file that is not there', [a, gone]),
                           ('a file beside -i', ['-i', a, b])]:
            p = run(build, tool, *calls[tool], *argv, f'output={txt}')
            check(f'{tool} refuses {what} in one line, printing and '
                  f'writing nothing',
                  p.returncode == 1 and p.stdout == ''
                  and p.stderr == f'{tool}: {ONE_INPUT}\n' and not txt.exists(),
                  f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
    p = run(build, 'in', a, b)
    check('[control] in reports on every file it is given',
          p.returncode == 0 and f'{a}:\n' in p.stdout and f'{b}:\n' in p.stdout,
          f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
    ## and so with -i or input= beside positionals: the file it names
    ## first, then the others, none dropped without a word (found with
    ## issue #282).
    both = p.stdout
    for what, argv in [('-i a b', ['-i', a, b]),
                       ('input=a b', [f'input={a}', b]),
                       ('b -i a', [b, '-i', a])]:
        p = run(build, 'in', *argv)
        check(f'in {what} reports on a and then on b, as in a b does',
              p.returncode == 0 and p.stderr == '' and p.stdout == both,
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
    p = run(build, 'in', '-i', a, gone, b)
    check('in -i a nosuch b reports on a and b, names the one not there '
          'and exits 1',
          p.returncode == 1 and p.stdout == both
          and p.stderr.startswith('in: cannot open '),
          f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
    p = run(build, 'in', '-i', a, b, f'output={b}')
    check('in -i a b refuses a report written over b, an input',
          p.returncode == 1 and p.stdout == '' and 'is also an input' in p.stderr,
          f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')

    for tool, args in calls.items():
        ref = run(build, tool, *args, a)
        ## the file holds the bytes the standard output would have had
        for how in (['output={f}'], ['out={f}'], ['-o', '{f}'],
                    ['--output', '{f}']):
            txt.unlink(missing_ok=True)
            p = run(build, tool, *args, a, *[h.format(f=txt) for h in how])
            check(f'{tool} {" ".join(how).format(f="f")} writes the report '
                  f'to f and nothing to stdout',
                  ref.returncode == 0 and ref.stdout != '' and p.returncode == 0
                  and p.stdout == '' and p.stderr == '' and txt.exists()
                  and txt.read_text() == ref.stdout,
                  f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
        ## the same with the input on stdin, replacing the file
        gb  = [str(Path(build) / 'gb'), tool, *args]
        env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
        with open(a, 'rb') as fh:
            p = subprocess.run(gb + [f'output={txt}'], stdin=fh,
                               capture_output=True, text=True, env=env)
        with open(a, 'rb') as fh:
            pipe = subprocess.run(gb, stdin=fh, capture_output=True,
                                  text=True, env=env)
        check(f'{tool} output=f with its input on stdin writes that report',
              p.returncode == 0 and p.stdout == '' and pipe.stdout != ''
              and txt.read_text() == pipe.stdout,
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
        ## a dash is the standard output, as for every other tool
        p = run(build, tool, *args, a, 'output=-')
        check(f'{tool} output=- prints on stdout',
              p.returncode == 0 and p.stdout == ref.stdout,
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
        ## a refusal leaves no file behind
        txt.unlink(missing_ok=True)
        p = run(build, tool, *args, gone, f'output={txt}')
        check(f'{tool} refused for an input that is not there leaves no '
              f'report file',
              p.returncode == 1 and p.stderr.startswith(f'{tool}: cannot open ')
              and not txt.exists(),
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')
        ## the report is never written over the input
        keep = a.read_bytes()
        p    = run(build, tool, *args, a, f'output={a}')
        check(f'{tool} refuses a report written over its input',
              p.returncode == 1 and 'is also an input' in p.stderr
              and a.read_bytes() == keep,
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')

    ## the other forms of each report go the same way
    for tool, args, files in [('attr', [], [a]), ('attr', ['--json'], [a]),
                              ('disfil', [], [a]), ('in', ['--json'], [a]),
                              ('in', [], [a, b])]:
        ref = run(build, tool, *args, *files)
        txt.unlink(missing_ok=True)
        p   = run(build, tool, *args, *files, '-o', txt)
        check(f'{tool} {" ".join(args)} of {len(files)} file(s) with -o '
              f'writes the same report',
              ref.returncode == 0 and p.returncode == 0 and p.stdout == ''
              and txt.exists() and txt.read_text() == ref.stdout,
              f'exit {p.returncode}: {p.stdout!r} {p.stderr!r}')


## ---- attr ----------------------------------------------------------
## the statistics against numpy's, on data numpy generated.

def test_attr(build, work):
    rng = np.random.default_rng(20260828)
    arr = rng.standard_normal((3, 50)).astype('=f4')
    src = work / 'att_in.rsf'
    write_input(src, arr, [
        rsf.Axis(50, 1.0, 0.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])

    p = run(build, 'attr', '--json', src)
    check('attr runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = json.loads(p.stdout)
    v   = arr.astype('=f8').ravel()
    ref = {
        'rms':      float(np.sqrt(np.mean(v * v))),
        'mean':     float(np.mean(v)),
        'norm':     float(np.sqrt(np.sum(v * v))),
        'variance': float(np.var(v, ddof=1)),
        'stddev':   float(np.std(v, ddof=1)),
        'max':      float(np.max(v)),
        'min':      float(np.min(v)),
        'nonzero':  int(np.count_nonzero(v)),
        'total':    v.size,
    }
    for key, want in ref.items():
        check(f'attr {key} matches numpy',
              np.isclose(got[key], want, rtol=1e-6, atol=0),
              f'{got[key]} vs {want}')

    ## a mean large against the spread: a sum of squares less n times
    ## the squared mean cancels to zero on 1e7 + (0, 1, 2, 3) repeated,
    ## and the running form keeps the variance numpy reports.
    big  = (1.0e7 + np.arange(4000) % 4).astype('=f4').reshape(1, 4000)
    srcb = work / 'att_big.rsf'
    write_input(srcb, big, [
        rsf.Axis(4000, 1.0, 0.0, None, None),
        rsf.Axis(1, 1.0, 0.0, None, None)])
    p    = run(build, 'attr', '--json', srcb)
    want = float(np.var(big.astype('=f8'), ddof=1))
    got  = json.loads(p.stdout)['variance'] if p.returncode == 0 else None
    check('attr variance holds when the mean is large against the spread',
          got is not None and np.isclose(got, want, rtol=1e-6, atol=0),
          f'{got} vs {want}')


## ---- cat -----------------------------------------------------------
## structure moves values without arithmetic, so every comparison in
## the structural tools is exact.

def test_cat(build, work):
    rng = np.random.default_rng(20260829)
    x = rng.standard_normal((3, 4, 5)).astype('=f4')
    y = rng.standard_normal((3, 4, 5)).astype('=f4')
    axes = [rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
            rsf.Axis(4, 2.0, 10.0, None, None),
            rsf.Axis(3, 1.0, 0.0, None, None)]
    write_input(work / 'cat_x.rsf', x, axes)
    write_input(work / 'cat_y.rsf', y, axes)

    for args, ref in [
        (['axis=1'], np.concatenate([x, y], axis=2)),
        (['axis=2'], np.concatenate([x, y], axis=1)),
        (['axis=3'], np.concatenate([x, y], axis=0)),
        ([],         np.stack([x, y], axis=0)),
    ]:
        out = work / 'cat_out.rsf'
        p = run(build, 'cat', *args, work / 'cat_x.rsf',
                work / 'cat_y.rsf', '-o', out)
        check(f'cat {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'cat {" ".join(args) or "new axis"} equals numpy '
              'concatenate',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    ## the axes not joined (issue #152): a d that differs is refused in
    ## one line naming the axis and both values; an o that differs is
    ## joined and said in one line, which keeps windows cut from one
    ## trace at different start times joinable onto a new axis.
    tr = rng.standard_normal(40).astype('=f4')
    write_input(work / 'cat_tr.rsf', tr, [rsf.Axis(40, 0.004, 0.0, 'Time', 's')])
    for name, d1, o1, refuse in [
        ('a d1 that differs', 0.25, -1.0, True),
        ('a d1 and an o1 that differ', 0.25, 7.0, True),
        ('an o1 that differs, and a d1 off by rounding', 0.5 * (1 + 2e-16),
         7.0, False),
    ]:
        write_input(work / 'cat_z.rsf', y, [rsf.Axis(5, d1, o1, 'Time', 's')]
                    + axes[1:])
        out = work / 'cat_out.rsf'
        p = run(build, 'cat', 'axis=3', work / 'cat_x.rsf',
                work / 'cat_z.rsf', '-o', out)
        lines = p.stderr.splitlines()
        if refuse:
            ok = p.returncode != 0 and len(lines) == 1 and \
                 'input 2 has d1=0.25' in lines[0] and 'd1=0.5' in lines[0]
        else:
            got = read_output(out) if p.returncode == 0 else None
            ok = got is not None and np.array_equal(
                got, np.concatenate([x, y], axis=0)) and \
                rsf.RsfFile(out).axes[0].o == -1.0 and \
                len(lines) == 1 and 'o1=7' in lines[0]
        check(f'cat axis=3 with {name} on axis 1 is '
              f'{"refused" if refuse else "joined with a note"}', ok,
              f'exit {p.returncode}: {p.stderr}')
    for f, o in [('a', 0), ('b', 12)]:
        run(build, 'window', f'f1={o}', 'n1=10', work / 'cat_tr.rsf',
            out=work / f'cat_w{f}.rsf')
    out = work / 'cat_out.rsf'
    p = run(build, 'cat', work / 'cat_wa.rsf', work / 'cat_wb.rsf', '-o', out)
    got = read_output(out) if p.returncode == 0 else None
    check('cat joins windows cut from one trace at different start '
          'times onto a new axis, with one line on stderr',
          got is not None and np.array_equal(
              got, np.stack([tr[:10], tr[12:22]])) and
          len(p.stderr.splitlines()) == 1 and 'o1=0.048' in p.stderr,
          f'exit {p.returncode}: {p.stderr}')
    ## the joined axis takes the first input's d and o; a d that
    ## differs there is said in one line, an o is not.
    for name, d1, o1, nline in [('a d1', 0.25, -1.0, 1),
                                ('[control] an o1 only', 0.5, 1.5, 0)]:
        write_input(work / 'cat_z.rsf', y, [rsf.Axis(5, d1, o1, 'Time', 's')]
                    + axes[1:])
        p = run(build, 'cat', 'axis=1', work / 'cat_x.rsf',
                work / 'cat_z.rsf', '-o', work / 'cat_out.rsf')
        ax0 = rsf.RsfFile(work / 'cat_out.rsf').axes[0] \
            if p.returncode == 0 else None
        check(f'cat axis=1 with {name} that differs on the joined axis: '
              f'exit 0, the first input\'s d1 and o1, {nline} line(s)',
              ax0 is not None and (ax0.n, ax0.d, ax0.o) == (10, 0.5, -1.0)
              and len(p.stderr.splitlines()) == nline,
              f'exit {p.returncode}: {p.stderr}')
    ## an axis one input lacks is not compared.
    write_input(work / 'cat_t1.rsf', tr[:5], [rsf.Axis(5, 0.5, -1.0, 'Time', 's')])
    write_input(work / 'cat_t2.rsf', tr[5:10][None, :],
                [rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
                 rsf.Axis(1, 3.0, 9.0, None, None)])
    p = run(build, 'cat', 'axis=3', work / 'cat_t1.rsf',
            work / 'cat_t2.rsf', '-o', work / 'cat_out.rsf')
    check('[control] cat does not compare an axis one input lacks',
          p.returncode == 0 and p.stderr == '', f'exit {p.returncode}: {p.stderr}')


## ---- transp --------------------------------------------------------

KEY_ROWS = ['year', 'day', 'hour', 'minute']


def key_table(path):
    '''a header table of four named rows and two traces, row k holding
    k - 1, with a free key that only starts with "key".'''
    tab = np.tile(np.arange(4, dtype='=f4'), (2, 1))
    keys = {'keyword': 'kept'}
    keys.update({f'key{k}': v for k, v in enumerate(KEY_ROWS, start=1)})
    with rsf.create(path, axes=[rsf.Axis(4, 1.0, 0.0, None, None),
                                rsf.Axis(2, 1.0, 0.0, None, None)],
                    data_format='native_float', keys=keys) as w:
        w.array[:] = tab
    return tab


def row_names(hdr):
    '''the values of key1, key2, ... in order, while they run.'''
    names = []
    while f'key{len(names) + 1}' in hdr:
        names.append(hdr[f'key{len(names) + 1}'].strip('"'))
    return names


## the free keys rsf-v1.md binds to an axis by number (issue #367).
BOUND_RE = re.compile(r'(epoch|coord)[1-9]|coord_[A-Za-z0-9_]+_axis')


def bound_keys(hdr):
    '''the axis keys epoch<i>, coord<i> and coord_<name>_axis of a
    header, name to unquoted value.'''
    return {k: v.strip('"') for k, v in hdr.items() if BOUND_RE.fullmatch(k)}


def moved_keys(keys, to):
    '''keys as a tool that sends axis i to to[i] should write them.'''
    out = {}
    for k, v in keys.items():
        if k.endswith('_axis'):
            out[k] = str(to.get(int(v), int(v)))
        else:
            out[f'{k[:5]}{to.get(int(k[5:]), int(k[5:]))}'] = v
    return out


def coord_file(path, vals):
    '''a native_double coordinate file of one axis.'''
    with rsf.create(path, axes=[rsf.Axis(len(vals), 1.0, 0.0, None, None)],
                    data_format='native_double') as w:
        w.array[:] = vals
    return str(path)


def read_quiet(path):
    '''epochs, coords and extra_coords of a file, and the warnings the
    reader gave on the way.'''
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        f = rsf.RsfFile(path)
        got = (f.epochs, [None if c is None else c.tolist() for c in f.coords],
               {k: (a, v.tolist()) for k, (a, v) in f.extra_coords.items()})
    return got, [str(w.message) for w in caught]


def test_transp(build, work):
    rng = np.random.default_rng(20260830)
    arr = rng.standard_normal((3, 4, 5)).astype('=f4')
    src = work / 'tr_in.rsf'
    write_input(src, arr, [
        rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])

    ## rsf axis 1 is the last numpy axis, so plane=ab swaps numpy
    ## axes -a and -b.
    for plane, ref in [(12, np.swapaxes(arr, -1, -2)),
                       (13, np.swapaxes(arr, -1, -3)),
                       (23, np.swapaxes(arr, -2, -3))]:
        out = work / 'tr_out.rsf'
        p = run(build, 'transp', f'plane={plane}', src, out=out)
        check(f'transp {plane} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'transp {plane} equals numpy swapaxes',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    ## the out-of-core path: a budget too small for the input reads
    ## it out of order in groups, and the answer is the same; a 4-d
    ## cube puts axes below, between, and above the pair.
    arr4 = rng.standard_normal((2, 3, 4, 5)).astype('=f4')
    src4 = work / 'tr_in4.rsf'
    write_input(src4, arr4, [
        rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None),
        rsf.Axis(2, 1.0, 0.0, None, None)])
    for path, data, plane in [(src, arr, 12), (src, arr, 13),
                              (src, arr, 23), (src4, arr4, 24),
                              (src4, arr4, 34), (src4, arr4, 14),
                              (src4, arr4, 23), (src4, arr4, 32)]:
        a, b = plane // 10, plane % 10
        ref  = np.swapaxes(data, -a, -b)
        out  = work / 'tr_out_ooc.rsf'
        p = run(build, 'transp', f'plane={plane}', 'mem=1e-7', path, out=out)
        check(f'transp {plane} out of core runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'transp {plane} out of core equals numpy swapaxes',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')
    ## the tiles over both axes: a budget that leaves the reads short
    ## with out= a file writes the output in place; through a pipe on
    ## the output the reads stay short and the output stays in order.
    for mem in ('1e-7', '1.6e-7', '3e-7'):
        for path, data, plane in [(src, arr, 12), (src, arr, 23),
                                  (src4, arr4, 24), (src4, arr4, 13)]:
            a, b = plane // 10, plane % 10
            ref  = np.swapaxes(data, -a, -b)
            out  = work / 'tr_out_tile.rsf'
            p = run(build, 'transp', f'plane={plane}', f'mem={mem}', path,
                    out=out)
            check(f'transp {plane} tiled mem={mem} runs', p.returncode == 0,
                  p.stderr)
            if p.returncode == 0:
                check(f'transp {plane} tiled mem={mem} equals numpy',
                      np.array_equal(read_output(out), ref))
    out = work / 'tr_out_pipeout.rsf'
    p = subprocess.run(f'{build / "gb"} transp plane=23 mem=1e-7 {src} | '
                       f'{build / "gb"} window > {out}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('transp tiled into a pipe runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('transp tiled into a pipe equals numpy swapaxes',
              np.array_equal(read_output(out), np.swapaxes(arr, -2, -3)))
    ## a pipe cannot be read out of order: refused, not garbled.
    out = work / 'tr_out_pipe.rsf'
    p = subprocess.run(f'{build / "gb"} window < {src} | '
                       f'{build / "gb"} transp plane=23 mem=1e-7 > {out}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('transp refuses a pipe it cannot hold', p.returncode != 0
          and 'name a file' in p.stderr, p.stderr)
    p = subprocess.run(f'{build / "gb"} window < {src} | '
                       f'{build / "gb"} transp plane=23 > {out}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('transp from a pipe within the budget runs', p.returncode == 0,
          p.stderr)
    if p.returncode == 0:
        check('transp from a pipe equals numpy swapaxes',
              np.array_equal(read_output(out), np.swapaxes(arr, -2, -3)))

    ## the row names key1..keyN name the rows of axis 1 (issue #155):
    ## a transp that moves axis 1 drops them, one that leaves it keeps
    ## them, and a free key that only starts with "key" rides along.
    tab = key_table(work / 'tr_tab.rsf')
    for plane, names, ref in [('12', [], tab.T),
                              ('13', [], tab.T[:, :, None]),
                              ('23', KEY_ROWS, tab[:, None, :])]:
        out = work / 'tr_tab_out.rsf'
        p = run(build, 'transp', f'plane={plane}', work / 'tr_tab.rsf', out=out)
        f = rsf.RsfFile(out) if p.returncode == 0 else None
        got = np.array(f.array) if f else None
        tag = '[control] ' if names else ''
        check(f'{tag}transp plane={plane} on a header table '
              f'{"keeps" if names else "drops"} the row names',
              f is not None and row_names(f.header) == names and
              f.header.get('keyword', '').strip('"') == 'kept' and
              np.array_equal(got.reshape(ref.shape), ref),
              f'exit {p.returncode}, {p.stderr}, '
              f'{row_names(f.header) if f else None}')

    ## the pieces a swap moves and the writes it gathers (issue #173).
    ## a piece is the run of elements below the lower axis; where it is
    ## 1, 2, 4, 8 or 16 bytes and mem= has room past the input, the
    ## writes of four slices of the lower axis (never more than a
    ## quarter of them) are gathered in one pass, with room for fewer,
    ## fewer, and with none, or a piece of another width, one write at
    ## a time. every element size in each of those cases equals numpy
    ## to the byte, on samples of every bit pattern.
    def bits(shape, fmt):
        dt = rsf.DTYPES[fmt]
        n  = int(np.prod(shape)) * dt.itemsize
        return np.frombuffer(rng.integers(0, 256, n, dtype=np.uint8).tobytes(),
                             dtype=dt).reshape(shape)

    swaps = [(bits((3, 7, 18), fmt), fmt, plane)
             for fmt in ('native_uchar', 'native_short', 'native_int',
                         'native_complex', 'native_double')
             for plane in (12, 13, 23)]
    swaps.append((bits((4, 17, 2), 'native_double'), 'native_double', 23))
    swaps.append((bits((4, 17, 3), 'native_float'),  'native_float',  23))
    for cube, fmt, plane in swaps:
        src = work / 'tr_bits.rsf'
        with rsf.create(src, data_format=fmt,
                        axes=[rsf.Axis(n, 1.0, 0.0, None, None)
                              for n in cube.shape[::-1]]) as w:
            w.array[:] = cube
        a, b  = plane // 10, plane % 10
        dims  = cube.shape[::-1]
        piece = int(np.prod(dims[:a - 1])) * cube.dtype.itemsize
        row   = piece * int(np.prod(dims[a:b - 1])) * dims[b - 1]
        whole = row * dims[a - 1]
        ref   = np.ascontiguousarray(np.swapaxes(cube, -a, -b))
        for room, mem in [('for a group',    []),
                          ('for two slices', [f'mem={(whole + 2 * row + 1) / 2 ** 30!r}']),
                          ('for none',       [f'mem={(whole + 1) / 2 ** 30!r}'])]:
            out = work / 'tr_bits_out.rsf'
            p = run(build, 'transp', f'plane={plane}', *mem, src, out=out)
            got = read_output(out) if p.returncode == 0 else None
            check(f'transp plane={plane} of {fmt}, pieces of {piece} bytes, '
                  f'room {room}, equals numpy swapaxes to the byte',
                  got is not None and got.shape == ref.shape and
                  got.tobytes() == ref.tobytes(),
                  f'exit {p.returncode}: {p.stderr}')

    ## epoch<i>, coord<i> and the axis coord_<name>_axis names follow
    ## their axis (issue #367), in every format transp moves; a key on
    ## an axis the plane leaves stays. both epochs are on axes in
    ## seconds, where a key left behind reads without a warning.
    e1, e2 = '2017-09-18T00:00:00Z', '2017-09-18T06:00:00.5Z'
    keys = {'epoch1': e1, 'epoch2': e2,
            'coord3': coord_file(work / 'tr_c3.rsf', [0.0, 1.5, 4.0]),
            'coord_t': coord_file(work / 'tr_ct.rsf', [0.0, 60.0, 125.0, 180.0]),
            'coord_t_axis': '2'}
    eaxes = [rsf.Axis(5, 0.1, -0.2, 'Lag', 's'),
             rsf.Axis(4, 60.0, 0.0, 'Time', 's'),
             rsf.Axis(3, 1.0, 0.0, 'Station', None),
             rsf.Axis(2, 1.0, 0.0, None, None)]
    earr = rng.standard_normal((2, 3, 4, 5)).astype('=f4')
    esrc = work / 'tr_ep_float.rsf'
    with rsf.create(esrc, axes=eaxes, data_format='native_float',
                    keys=keys) as w:
        w.array[:] = earr
    srcs = {'native_float': esrc}
    for fmt in ('native_int', 'native_complex', 'native_uchar',
                'native_double', 'native_short'):
        srcs[fmt] = work / f'tr_ep_{fmt}.rsf'
        with rsf.create(srcs[fmt], axes=eaxes, data_format=fmt,
                        keys=keys) as w:
            w.array[:] = (np.abs(earr) * 10).astype(w.array.dtype)
    for form in ('xdr', 'ascii'):
        srcs[f'{form}_float'] = work / f'tr_ep_{form}.rsf'
        run(build, 'dd', f'form={form}', esrc, out=srcs[f'{form}_float'])
    want_in = bound_keys(rsf.RsfFile(esrc).header)
    for fmt, path in srcs.items():
        check(f'[control] the {fmt} file for transp carries the axis keys',
              bound_keys(rsf.RsfFile(path).header) == want_in,
              f'{bound_keys(rsf.RsfFile(path).header)}')
        for plane in (12, 23, 13, 34, 24, 15):
            a, b = plane // 10, plane % 10
            out = work / 'tr_ep_out.rsf'
            p = run(build, 'transp', f'plane={plane}', path, out=out)
            if p.returncode != 0:
                check(f'transp plane={plane} {fmt} with epochs runs', False,
                      p.stderr)
                continue
            want = moved_keys(want_in, {a: b, b: a})
            got  = bound_keys(rsf.RsfFile(out).header)
            ref  = np.array(rsf.RsfFile(path).array)
            if b > ref.ndim:
                ref = ref[(None,) * (b - ref.ndim)]
            data = np.array(rsf.RsfFile(out).array)
            check(f'transp plane={plane} {fmt} moves epoch<i>, coord<i> '
                  f'and coord_<name>_axis with their axes',
                  got == want and
                  np.array_equal(data, np.swapaxes(ref, -a, -b)),
                  f'{got} vs {want}')
            seen, warned = read_quiet(out)
            ep = [None] * max(4, b)
            for i, t in ((1, e1), (2, e2)):
                j = {a: b, b: a}.get(i, i)
                ep[j - 1] = np.datetime64(t.rstrip('Z'), 'ns')
            check(f'transp plane={plane} {fmt}: the reader finds every '
                  f'epoch and coordinate on its axis, without a warning',
                  not warned and list(seen[0]) == ep and
                  seen[1][{a: b, b: a}.get(3, 3) - 1] == [0.0, 1.5, 4.0] and
                  seen[2] == {'t': ({a: b, b: a}.get(2, 2),
                                    [0.0, 60.0, 125.0, 180.0])},
                  f'{seen}, {warned}')

    ## a file without such keys: every free key comes out as it went
    ## in, look-alikes of the axis keys included, names, values and
    ## order, so the header is the one transp wrote before.
    plain = {'epoch': 'x', 'epoch0': 'x', 'epoch10': 'x', 'coordx1': 'x',
             'coord_': 'x', 'coord_y_axis': 'abc', 'coord_z_axis': '7',
             'epochs1': 'x', 'starttime': '1505692800.5'}
    psrc = work / 'tr_plain.rsf'
    with rsf.create(psrc, axes=eaxes, data_format='native_float',
                    keys=plain) as w:
        w.array[:] = earr
    out = work / 'tr_plain_out.rsf'
    p = run(build, 'transp', 'plane=13', psrc, out=out)
    free = [k for k in rsf.RsfFile(out).header if k in plain] \
        if p.returncode == 0 else None
    check('transp leaves every other free key as it was',
          p.returncode == 0 and free == list(plain) and
          all(rsf.RsfFile(out).header[k].strip('"') == v
              for k, v in plain.items()),
          f'exit {p.returncode}, {free}, {p.stderr}')


## ---- pad -----------------------------------------------------------

def test_pad(build, work):
    rng = np.random.default_rng(20260831)
    arr = rng.standard_normal((4, 6)).astype('=f4')
    src = work / 'pad_in.rsf'
    write_input(src, arr, [
        rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None)])

    out = work / 'pad_out.rsf'
    p = run(build, 'pad', 'beg1=2', 'end1=1', 'beg2=1', 'n2out=7',
            src, out=out)
    check('pad runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.pad(arr, [(1, 2), (2, 1)])
        got = read_output(out)
        check('pad equals numpy pad',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')


## ---- reverse -------------------------------------------------------

def test_reverse(build, work):
    rng = np.random.default_rng(20260901)
    arr = rng.standard_normal((3, 4, 5)).astype('=f4')
    src = work / 'rev_in.rsf'
    write_input(src, arr, [
        rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])

    for which, flips in [(1, [2]), (2, [1]), (5, [0, 2]), (7, [0, 1, 2])]:
        out = work / 'rev_out.rsf'
        p = run(build, 'reverse', f'which={which}', src, out=out)
        check(f'reverse {which} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        ref = np.flip(arr, axis=flips)
        check(f'reverse {which} equals numpy flip',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')


## ---- derived origins -----------------------------------------------
## window, pad and reverse derive an origin as o + k d. what a tool
## does not change is written as it was read, to the last digit (issue
## #294), and an origin that cancels is the decimal it names, not the
## residue of the operands' rounding: exactly zero where the samples
## cross zero (issue #268), on a build that fuses k d into the sum as
## on one that does not.

def test_derived_origins(build, work):
    def axes(path):
        return rsf.RsfFile(path).axes

    ## a d1 of seventeen digits, as a float widened to a double is, and
    ## an o1 of seventeen digits as typed
    d17, o17 = 0.009999999776482582, 0.30000000000000004
    src = work / 'org_in.rsf'
    write_input(src, np.zeros((3, 50), dtype='=f4'), [
        rsf.Axis(50, d17, o17, 'Time', 's'),
        rsf.Axis(3, 0.1, o17, None, None)])
    for tool, args, kept in [('window', ['n2=2'], 'axis 1'),
                             ('window', ['f2=0', 'j1=1'], 'axes 1 and 2'),
                             ('pad', ['end2=2'], 'axes 1 and 2'),
                             ('reverse', ['which=2'], 'axis 1')]:
        out = work / 'org_out.rsf'
        p   = run(build, tool, *args, src, out=out)
        got = axes(out) if p.returncode == 0 else None
        ok  = got is not None and got[0].d == d17 and got[0].o == o17
        if kept == 'axes 1 and 2':
            ok = ok and got[1].d == 0.1 and got[1].o == o17
        check(f'{tool} {" ".join(args)} writes the d and the o of {kept}, '
              'which it does not change, as it read them (issue #294)', ok,
              f'exit {p.returncode}: {p.stderr}' if got is None else
              f'{[(a.d, a.o) for a in got]}')

    ## an axis from a negative origin through zero, cut at zero: o1 is 0
    for o1, d1 in [(-2.0, 0.01), (-0.8, 0.004), (-0.4, 0.002), (-0.2, 0.001)]:
        spk = work / 'org_spk.rsf'
        out = work / 'org_out.rsf'
        run(build, 'spike', 'n1=401', f'd1={d1!r}', f'o1={o1!r}', out=spk)
        p   = run(build, 'window', 'min1=0', spk, out=out)
        got = axes(out)[0].o if p.returncode == 0 else None
        check(f'window min1=0 on o1={o1!r} d1={d1!r} writes o1 as exactly 0 '
              '(issue #268)',
              got == 0.0 and not np.signbit(got), f'o1={got!r} {p.stderr}')

    spk = work / 'org_spk.rsf'
    out = work / 'org_out.rsf'
    for tool, made, args, want in [
            ('pad', ['n1=201', 'd1=0.01', 'o1=2'], ['beg1=200'], 0.0),
            ('reverse', ['n1=201', 'd1=0.01', 'o1=-2'], ['which=1'], 0.0),
            ('window', ['n1=401', 'd1=0.01', 'o1=-2'], ['f1=201'], 0.01),
            ('window', ['n1=401', 'd1=0.004', 'o1=-0.8'], ['f1=205'], 0.02),
            ('window', ['n1=401', 'd1=0.01', 'o1=-2'], ['f1=1'], -1.99)]:
        run(build, 'spike', *made, out=spk)
        p   = run(build, tool, *args, spk, out=out)
        got = axes(out)[0].o if p.returncode == 0 else None
        tag = '[control] ' if args == ['f1=1'] else ''
        check(f'{tag}{tool} {" ".join(args)} on {" ".join(made[1:])} writes '
              f'o1={want!r} exactly (issue #268)',
              got == want and not np.signbit(got) if want == 0.0 else got == want,
              f'o1={got!r} {p.stderr}')

    ## the two-sided lag gather cut at zero, as gb doc dispersion says
    ## to, is taken by dispersion
    lag = work / 'org_lag.rsf'
    cut = work / 'org_cut.rsf'
    out = work / 'org_disp.rsf'
    run(build, 'spike', 'n1=401', 'n2=4', 'd1=0.004', 'o1=-0.8', 'd2=0.1',
        'o2=0.1', 'k1=230', out=lag)
    run(build, 'window', 'min1=0', lag, out=cut)
    p = run(build, 'dispersion', 'vmin=0.2', 'vmax=2', 'nv=4', cut, out=out)
    check('a lag gather cut by window min1=0 is taken by dispersion '
          '(issue #268)', p.returncode == 0, p.stderr)


## ---- put -----------------------------------------------------------

def test_put(build, work):
    rng = np.random.default_rng(20260902)
    arr = rng.standard_normal((4, 6)).astype('=f4')
    src = work / 'put_in.rsf'
    write_input(src, arr, [
        rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None)])

    out = work / 'put_out.rsf'
    p = run(build, 'put', 'n1=8', 'n2=3', src, out=out)
    check('put runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        ref = arr.reshape(3, 8)
        check('put equals numpy reshape',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')


## ---- scale ---------------------------------------------------------

def test_scale(build, work):
    rng = np.random.default_rng(20260903)
    arr = rng.standard_normal((4, 6)).astype('=f4')
    src = work / 'sc_in.rsf'
    write_input(src, arr, [
        rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None)])

    out = work / 'sc_out.rsf'
    p = run(build, 'scale', 'dscale=-2.5', src, out=out)
    check('scale dscale runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        ref = (arr.astype('=f8') * -2.5)
        check('scale dscale matches numpy',
              np.allclose(got, ref, rtol=1e-6, atol=0),
              f'max diff {np.max(np.abs(got - ref))}')

    for axis, ref in [
        (1, arr.astype('=f8') /
            np.max(np.abs(arr.astype('=f8')), axis=1, keepdims=True)),
        (2, arr.astype('=f8') / np.max(np.abs(arr.astype('=f8')))),
    ]:
        p = run(build, 'scale', f'axis={axis}', src, out=out)
        check(f'scale axis={axis} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'scale axis={axis} matches numpy',
              np.allclose(got, ref, rtol=1e-6, atol=1e-9),
              f'max diff {np.max(np.abs(got - ref))}')

    ## float64 in, float64 out (issue #195): one multiply or one divide
    ## a sample, in double, so numpy's float64 gives the same bits. an
    ## all-zero block stays zero, and a block of a double input is
    ## normalized by its own largest magnitude, not a narrowed one
    a64 = fine64(rng, (3, 4, 6))
    a64[1] = 0.0
    src8 = work / 'sc_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    out8 = work / 'sc_out64.rsf'
    top1 = np.max(np.abs(a64), axis=2, keepdims=True)
    top2 = np.max(np.abs(a64), axis=(1, 2), keepdims=True)
    for args, ref in [
        (['dscale=-2.5'], a64 * -2.5),
        (['rscale=0.1'],  a64 * 0.1),
        (['axis=1'],      np.where(top1 > 0, a64 / np.where(top1 > 0, top1, 1.0), 0.0)),
        (['axis=2'],      np.where(top2 > 0, a64 / np.where(top2 > 0, top2, 1.0), 0.0)),
        (['axis=3'],      a64 / np.max(np.abs(a64))),
    ]:
        p = run(build, 'scale', *args, src8, out=out8)
        check(f'scale {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out8)
        check(f'scale {" ".join(args)} on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'scale {" ".join(args)} on double equals numpy float64, '
              'exactly',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.array_equal(got, ref),
              f'max diff {np.max(np.abs(got - ref)) if got.shape == ref.shape else got.shape}')
    p = run(build, 'scale', 'axis=1', src, out=out8)
    check('scale [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)


## ---- add -----------------------------------------------------------

def test_add(build, work):
    rng = np.random.default_rng(20260904)
    x = rng.standard_normal((4, 6)).astype('=f4')
    y = rng.standard_normal((4, 6)).astype('=f4')
    axes = [rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
            rsf.Axis(4, 2.0, 10.0, None, None)]
    write_input(work / 'ad_x.rsf', x, axes)
    write_input(work / 'ad_y.rsf', y, axes)

    xd = x.astype('=f8')
    yd = y.astype('=f8')
    for args, ref in [
        ([],                          xd + yd),
        (['scale=2,-1'],              2 * xd - yd),
        (['scale=2,3', 'add=1,-1'],   2 * (xd + 1) + 3 * (yd - 1)),
        (['mode=mul'],                xd * yd),
        (['mode=div'],                xd / yd),
    ]:
        out = work / 'ad_out.rsf'
        p = run(build, 'add', *args, work / 'ad_x.rsf',
                work / 'ad_y.rsf', '-o', out)
        check(f'add {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'add {" ".join(args) or "plain"} matches numpy',
              np.allclose(got, ref, rtol=1e-6, atol=1e-9),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- the file -i names, beside positionals -------------------------
## cat, add and interleave read every positional as an input, and the
## file -i or input= names is the first of them: a positional beside
## it used to go unread without a word, at exit 0 for cat and add
## (found with issue #282). each call is held to numpy on (x, y) in
## that order, and to the bytes the call with two positionals writes.

def named_input_checks(build, work, tool, args, ref):
    rng  = np.random.default_rng(20261206)
    x, y = (rng.standard_normal((4, 6)).astype('=f4') for _ in 'xy')
    axes = [rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
            rsf.Axis(4, 2.0, 10.0, None, None)]
    fx, fy = work / f'ni_{tool}_x.rsf', work / f'ni_{tool}_y.rsf'
    write_input(fx, x, axes)
    write_input(fy, y, axes)
    want = ref(x.astype('=f8'), y.astype('=f8'))
    out  = work / f'ni_{tool}_out.rsf'
    p    = run(build, tool, *args, 'pack=y', fx, fy, '-o', out)
    same = out.read_bytes() if p.returncode == 0 else None
    for what, argv in [('-i x y', ['-i', fx, fy]),
                       ('input=x y', [f'input={fx}', fy]),
                       ('y -i x', [fy, '-i', fx])]:
        out.unlink(missing_ok=True)
        p   = run(build, tool, *args, 'pack=y', *argv, '-o', out)
        got = read_output(out) if p.returncode == 0 else None
        check(f'{tool} {what} reads x and then y, as {tool} x y does',
              got is not None and p.stderr == '' and got.shape == want.shape
              and np.allclose(got, want, rtol=1e-6, atol=1e-9)
              and out.read_bytes() == same,
              f'exit {p.returncode}, shape {None if got is None else got.shape} '
              f'vs {want.shape}: {p.stderr!r}')
    ## the output may not be one of them, the positional included
    keep = fy.read_bytes()
    p    = run(build, tool, *args, '-i', fx, fy, '-o', fy)
    check(f'{tool} -i x y refuses an output written over y',
          p.returncode == 1 and 'is also an input' in p.stderr
          and fy.read_bytes() == keep,
          f'exit {p.returncode}: {p.stderr!r}')


def test_cat_named_input(build, work):
    named_input_checks(build, work, 'cat', ['axis=3'],
                       lambda x, y: np.stack([x, y], axis=0))


def test_add_named_input(build, work):
    named_input_checks(build, work, 'add', [], lambda x, y: x + y)
    named_input_checks(build, work, 'add', ['scale=2,-1'],
                       lambda x, y: 2 * x - y)


def test_interleave_named_input(build, work):
    named_input_checks(build, work, 'interleave', ['axis=2'],
                       lambda x, y: np.stack([x, y], axis=1).reshape(8, 6))


## ---- the output beside an input -i names ---------------------------
## with the input named by -i or input=, the first positional of a tool
## of one input and an output is the output, as out= would name it. it
## used to go unread: the result went to the standard output and the
## file was never made, without a word (found with issue #282). tools of
## different families, and velbody for the python-backed ones, which
## always read it so [control]; velbody says what it did on stderr.

def test_named_input_output(build, work):
    v = ns_field(11)
    ns_write(work / 'no_v.rsf', v, ns_axes(v.shape))
    x = work / 'no_x.rsf'
    run(build, 'spike', 'n1=40', 'n2=6', 'k1=7', 'mag=3', 'pack=y', out=x)
    flt = work / 'no_f.rsf'
    run(build, 'spike', 'n1=3', 'pack=y', out=flt)
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)

    def raw(tool, *args):
        """run() with the standard output as bytes: before the fix it
        held the result, which is no text."""
        return subprocess.run([str(Path(build) / 'gb'), tool] + [str(a) for a in args],
                              stdin=subprocess.DEVNULL, capture_output=True, env=env)

    velb = ['op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=200', 'r2=320']
    for tool, args, src, control in [('scale', ['dscale=2'], x, ''),
                                     ('window', ['n1=5', 'f1=4'], x, ''),
                                     ('smooth', ['rect1=3'], x, ''),
                                     ('math', ['result=2*input'], x, ''),
                                     ('velbody', velb, work / 'no_v.rsf', '[control] ')]:
        ref, out = work / f'no_{tool}_ref.rsf', work / f'no_{tool}_out.rsf'
        p    = raw(tool, *args, 'pack=y', src, ref)
        want = ref.read_bytes() if p.returncode == 0 and ref.exists() else None
        for what, argv in [('-i x out', ['-i', src, out]),
                           ('input=x out', [f'input={src}', out]),
                           ('out -i x', [out, '-i', src])]:
            out.unlink(missing_ok=True)
            p = raw(tool, *args, 'pack=y', *argv)
            check(f'{control}{tool} {what} writes out, the bytes {tool} x out writes, and '
                  f'nothing on stdout',
                  want is not None and p.returncode == 0 and p.stdout == b''
                  and (p.stderr == b'' or control) and out.exists()
                  and out.read_bytes() == want,
                  f'exit {p.returncode}, {len(p.stdout)} bytes on stdout, '
                  f'out {"there" if out.exists() else "not there"}: {p.stderr[:200]!r}')
        ## the same-file rule holds for that positional, and a second is one too many
        keep = Path(src).read_bytes()
        if not control:
            p = raw(tool, *args, '-i', src, src)
            check(f'{tool} -i x x refuses an output that is its input',
                  p.returncode == 1 and p.stdout == b'' and b'is also an input' in p.stderr
                  and Path(src).read_bytes() == keep,
                  f'exit {p.returncode}: {p.stderr[:200]!r}')
        ## with two positionals beside -i the call is read as it always
        ## was, the last the output and the first not made: the flow
        ## engine writes a plain task so when a parameter names its
        ## input (docs/guide/formats.md). the python-backed tools take
        ## every file before the last for an input, and refuse.
        other, last = work / 'no_other.rsf', work / 'no_last.rsf'
        for f in (other, last):
            f.unlink(missing_ok=True)
        p = raw(tool, *args, 'pack=y', '-i', src, other, last)
        if control:
            check(f'{control}{tool} -i x other last is refused, and writes nothing',
                  p.returncode == 1 and p.stdout == b'' and not other.exists()
                  and not last.exists(), f'exit {p.returncode}: {p.stderr[:200]!r}')
        else:
            check(f'{tool} -i x other last writes last as before, and other is not made',
                  want is not None and p.returncode == 0 and p.stdout == b''
                  and not other.exists() and last.exists()
                  and last.read_bytes() == want,
                  f'exit {p.returncode}, {len(p.stdout)} bytes on stdout, last '
                  f'{"there" if last.exists() else "not there"}: {p.stderr[:200]!r}')
            extra = work / 'no_extra.rsf'
            for f in (other, last, extra):
                f.unlink(missing_ok=True)
            p = raw(tool, *args, '-i', src, other, last, extra)
            check(f'{tool} -i x other last extra is refused, and writes nothing',
                  p.returncode == 1 and p.stdout == b''
                  and not any(f.exists() for f in (other, last, extra)),
                  f'exit {p.returncode}: {p.stderr[:200]!r}')
        ## with no positional the output is still the standard output
        p = raw(tool, *args, 'pack=y', '-i', src)
        if tool != 'velbody':
            check(f'[control] {tool} -i x alone writes to the standard output',
                  p.returncode == 0 and len(p.stdout) > 0, p.stderr[:200])

    ## [control] tools of two inputs keep their refusal with -i
    for tool, msg in [('convolve', 'two inputs: the data and the filter'),
                      ('correlate', 'two inputs to correlate')]:
        out = work / f'no_{tool}_out.rsf'
        p   = raw(tool, '-i', x, flt, out)
        check(f'[control] {tool} -i x f out is refused as before',
              p.returncode == 1 and p.stdout == b'' and not out.exists()
              and p.stderr.decode() == f'{tool}: {msg}\n',
              f'exit {p.returncode}: {p.stderr[:200]!r}')


## ---- the same-file rule in the python-backed tools -----------------
## a tool cannot read and overwrite one file. every C tool refuses the
## call in one sentence (gbcli_output); a python-backed tool read its
## input whole and wrote over it at exit 0: `velbody ... v.rsf v.rsf`
## left the edited field where the base model had been. the rule is
## bound once, where every python tool parses its command line
## (gabbro.cliargs), so the test is over every tool the launcher
## starts: the C tools' own sentence, exit 1, the file's bytes kept and
## nothing made. the refusal comes before a tool imports anything it
## may lack (scipy, matplotlib), so no call here needs them.

def python_backed():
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


def test_same_file_python(build, work):
    build = Path(build).resolve()        # the calls run in work
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    tools = python_backed()
    check('the python-backed tools are found', len(tools) > 20, str(tools))

    def call(argv, stdin=None):
        fh = open(stdin, 'rb') if stdin is not None else subprocess.DEVNULL
        try:
            return subprocess.run([str(a) for a in argv], stdin=fh, capture_output=True,
                                  text=True, env=env, cwd=work)
        finally:
            if stdin is not None:
                fh.close()

    ## the sentence is the C tools': scale says it, and each python tool
    ## must say the same words after its own name
    v = ns_field(11)
    c = work / 'same_c.rsf'
    ns_write(c, v, ns_axes(v.shape))
    p    = call([build / 'gbscale', 'dscale=2', 'same_c.rsf', 'same_c.rsf'])
    said = p.stderr.partition(': ')[2]
    check('[control] scale refuses an output that is its input, in one sentence',
          p.returncode == 1 and said.startswith("output 'same_c.rsf' is also an input; ")
          and said.endswith('\n') and said.count('\n') == 1, f'exit {p.returncode}: {p.stderr!r}')

    ## velbody's call and the picture tools' are complete: before the
    ## rule they ran and wrote over the file at exit 0. a picture tool
    ## draws two axes, and takes its input by any name.
    full  = {'velbody': ['op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=200', 'r2=320']}
    draws = ('grey', 'wiggle', 'graph')
    for tool in tools:
        d     = json.loads(call([build / f'gb{tool}', '--describe']).stdout)
        reads = any('=' not in i['name'] and i['count'] != 'none' for i in d['inputs'])
        ext   = '.png' if tool in draws else '.rsf'
        name  = f'same_{tool}{ext}'
        link  = f'same_{tool}_link{ext}'
        x     = work / name
        if tool in draws:
            ns_write(x, v[0], ns_axes(v.shape)[:2])
        else:
            ns_write(x, v, ns_axes(v.shape))
        (work / link).symlink_to(name)
        keep  = x.read_bytes()
        args  = full.get(tool, [])
        before = sorted(f.name for f in work.iterdir())
        forms = [('x x',      [build / f'gb{tool}', *args, name, name],          None, name),
                 ('x ./x',    [build / 'gb', tool, *args, name, f'./{name}'],    None, f'./{name}'),
                 ('x link',   [build / 'gb', tool, *args, name, link],           None, link),
                 ('x out=x',  [build / 'gb', tool, *args, name, f'out={name}'],  None, name),
                 ('-i x x',   [build / 'gb', tool, *args, '-i', name, name],     None, name),
                 ('out=x < x', [build / 'gb', tool, *args, f'out={name}'],       x,    name)]
        if not reads:
            ## a generator has no input to name; the file on its standard
            ## input is still not written over, as spike has it
            forms = forms[-1:]
        for what, argv, stdin, dst in forms:
            p    = call(argv, stdin=stdin)
            want = f'{tool}: ' + said.replace('same_c.rsf', dst)
            check(f'{tool} {what} is refused in the sentence of the C tools, and x keeps its bytes',
                  p.returncode == 1 and p.stdout == '' and p.stderr == want
                  and x.read_bytes() == keep and (work / link).is_symlink()
                  and sorted(f.name for f in work.iterdir()) == before,
                  f'exit {p.returncode}, x {"kept" if x.read_bytes() == keep else "WRITTEN OVER"}: '
                  f'{p.stderr[-300:]!r}')

    ## a tool run as a module binds the same rule: the launcher is not what refuses
    x    = work / 'same_velbody.rsf'
    keep = x.read_bytes()
    env  = dict(env, PYTHONPATH=str(HERE.parent.parent / 'python'))
    p    = call([sys.executable, '-B', '-m', 'gabbro.passive.velbody', *full['velbody'],
                 'same_velbody.rsf', 'same_velbody.rsf'])
    check('python -m gabbro.passive.velbody x x is refused in the same sentence',
          p.returncode == 1 and p.stderr == 'velbody: ' + said.replace('same_c.rsf', 'same_velbody.rsf')
          and x.read_bytes() == keep, f'exit {p.returncode}: {p.stderr[-300:]!r}')

    ## [control] another name is written, and the input is read as before
    out = work / 'same_velbody_out.rsf'
    p   = call([build / 'gb', 'velbody', *full['velbody'], 'same_velbody.rsf', out])
    check('[control] velbody x out still writes out and leaves x',
          p.returncode == 0 and out.exists() and x.read_bytes() == keep, p.stderr[-300:])
    ## a file a parameter of a python tool names as an input is an
    ## input: coord= says file = "in" in velbody's tool.toml (issue
    ## #306). the call ran at exit 0 and left the scaled field where
    ## the coordinates had been (test_file_key_tools holds every such
    ## parameter of every tool).
    keep = c.read_bytes()
    q = call([build / 'gb', 'velbody', 'op=scale', 'x0=20', 'y0=-30', 'rad=150', 'fac=2',
              'coord=same_c.rsf', 'same_velbody.rsf', 'same_c.rsf'])
    check('an output that coord= also names is refused by velbody, and coord= keeps its bytes',
          q.returncode == 1 and q.stderr == 'velbody: ' + said and c.read_bytes() == keep,
          f'exit {q.returncode}, coord {"kept" if c.read_bytes() == keep else "WRITTEN OVER"}: '
          f'{q.stderr[-200:]!r}')


def test_same_file_param(build, work):
    '''
    A file a parameter names as an input is no destination (found
    with issue #282): the registry lists it in an input row named
    key=file (nmo and inmo vel=, pwd and pwsmooth dip=), and math
    knows the files it binds. Each call ran at exit 0 and wrote over
    the parameter's file while it was read.
    '''
    build = Path(build).resolve()        # the calls run in work
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)

    def call(argv):
        return subprocess.run([str(a) for a in argv], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, env=env, cwd=work)

    rng    = np.random.default_rng(20261206)
    n1, n2 = 60, 6
    axes   = [(n1, 0.004, 0.0, 'Time', 's'), (n2, 50.0, 0.0, 'Offset', 'm')]
    ns_write(work / 'pf_in.rsf', rng.standard_normal((n2, n1)), axes)
    made   = {'pf_y.rsf':   lambda f: ns_write(f, rng.standard_normal((n2, n1)), axes),
              'pf_dip.rsf': lambda f: ns_write(f, 0.2 * rng.standard_normal((n2, n1)), axes),
              'pf_vel.rsf': lambda f: ns_write(f, 1500.0 + 100.0 * 0.004 * np.arange(n1), axes[:1])}
    for name, make in made.items():
        make(work / name)
        (work / name.replace('.rsf', '_link.rsf')).symlink_to(name)

    ## the sentence is the one a positional input gets
    p    = call([build / 'gbscale', 'dscale=2', 'pf_in.rsf', 'pf_in.rsf'])
    said = p.stderr.partition(': ')[2]
    check('[control] scale refuses an output that is its input, in one sentence',
          p.returncode == 1 and said.startswith("output 'pf_in.rsf' is also an input; ")
          and said.endswith('\n') and said.count('\n') == 1, f'exit {p.returncode}: {p.stderr!r}')

    ## the tool, what it is given, the parameter's file, whether it
    ## reads pf_in.rsf. math under a name of its own choosing, under the
    ## name of a parameter it declares (label1), and with no input.
    cases = [('math',     ['y=pf_y.rsf', 'result=input-y'],                        'pf_y.rsf',   True),
             ('math',     ['label1=pf_y.rsf', 'result=input+label1'],              'pf_y.rsf',   True),
             ('math',     ['y=pf_y.rsf', 'result=y+x1', f'n1={n1}', f'n2={n2}'],   'pf_y.rsf',   False),
             ('pwd',      ['dip=pf_dip.rsf'],                                      'pf_dip.rsf', True),
             ('pwsmooth', ['dip=pf_dip.rsf', 'rect=4'],                            'pf_dip.rsf', True),
             ('nmo',      ['vel=pf_vel.rsf'],                                      'pf_vel.rsf', True),
             ('inmo',     ['vel=pf_vel.rsf'],                                      'pf_vel.rsf', True)]
    for tool, args, name, reads in cases:
        x      = work / name
        link   = name.replace('.rsf', '_link.rsf')
        keep   = x.read_bytes()
        src    = ['pf_in.rsf'] if reads else []
        tag    = f'{tool} {args[0]}{" in" if reads else ""}'
        before = sorted(f.name for f in work.iterdir())
        forms  = [('x',      [build / f'gb{tool}', *args, *src, name],           name),
                  ('out=x',  [build / 'gb', tool, *args, *src, f'out={name}'],   name),
                  ('-o ./x', [build / 'gb', tool, *args, *src, '-o', f'./{name}'], f'./{name}'),
                  ('link',   [build / 'gb', tool, *args, *src, link],            link)]
        if reads:
            forms.append(('x, the input by -i', [build / 'gb', tool, *args, '-i', 'pf_in.rsf', name], name))
        for what, argv, dst in forms:
            p    = call(argv)
            want = f'{tool}: ' + said.replace('pf_in.rsf', dst)
            check(f'{tool}: {tag} {what} is refused in the sentence of a positional input, and x keeps its bytes',
                  p.returncode == 1 and p.stdout == '' and p.stderr == want
                  and x.read_bytes() == keep and (work / link).is_symlink()
                  and sorted(f.name for f in work.iterdir()) == before,
                  f'exit {p.returncode}, x {"kept" if x.read_bytes() == keep else "WRITTEN OVER"}: '
                  f'{p.stderr[-300:]!r}')
            if x.read_bytes() != keep:
                made[name](x)
                keep = x.read_bytes()
        ## [control] the same call with another name runs as before
        out = work / f'pf_{tool}_out.rsf'
        p   = call([build / 'gb', tool, *args, *src, out])
        check(f'[control] {tool}: {tag} out still writes out and leaves x',
              p.returncode == 0 and p.stderr == '' and out.exists() and x.read_bytes() == keep,
              f'exit {p.returncode}: {p.stderr[-300:]!r}')
        out.unlink(missing_ok=True)


def side_outputs():
    '''
    The python-backed tools with side outputs, by the OUTPUTS of each
    one's module (ADR 0046), read from the source so that no module
    is imported.

    Returns:
        (dict): tool name to the tuple of its OUTPUTS
    '''
    root = HERE.parent.parent
    seam = re.compile(r'gbcli_python_tool\(\s*"[^"]+"\s*,\s*"([^"]+)"')
    outs = {}
    for tool in python_backed():
        mod  = seam.search((root / 'tools' / tool / 'main.c').read_text()).group(1)
        text = (root / 'python' / 'gabbro' / Path(*mod.split('.'))).with_suffix('.py').read_text()
        m    = re.search(r'^OUTPUTS\s*=\s*(\([^)]*\))', text, re.M)
        if m:
            outs[tool] = tuple(re.findall(r"'(\w+)'", m.group(1)))
    return outs


def test_same_file_side(build, work):
    '''
    A side output of a python-backed tool is held to the rule the C
    tools have for theirs (found with issue #282): the file one of a
    module's OUTPUTS names may be no input and not the output.
    hypoloc picks.rsf hypo.rsf residout=picks.rsf ran at exit 0 and
    left the residuals where the picks were.
    '''
    build = Path(build).resolve()        # the calls run in work
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    outs  = side_outputs()
    check('the python-backed tools with side outputs are found',
          len(outs) > 10 and outs.get('hypoloc') == ('residout',), str(outs))

    def call(argv, stdin=None):
        fh = open(stdin, 'rb') if stdin is not None else subprocess.DEVNULL
        try:
            return subprocess.run([str(a) for a in argv], stdin=fh, capture_output=True,
                                  text=True, env=env, cwd=work)
        finally:
            if stdin is not None:
                fh.close()

    ## the sentence is the C tools': detrend says it of trendout=
    v = ns_field(12)
    ns_write(work / 'so_c.rsf', v, ns_axes(v.shape))
    p    = call([build / 'gbdetrend', 'so_c.rsf', 'so_c_out.rsf', 'trendout=so_c.rsf'])
    said = p.stderr.partition(': ')[2]
    check('[control] detrend refuses a trendout= that is its input, in one sentence',
          p.returncode == 1 and said.startswith("trendout='so_c.rsf' is also an input or the output; ")
          and said.endswith('\n') and said.count('\n') == 1 and not (work / 'so_c_out.rsf').exists(),
          f'exit {p.returncode}: {p.stderr!r}')

    ## every side output of every tool, named as the input, as the
    ## output and as the file on standard input: the refusal comes
    ## before anything is opened, so the file need not be one the tool
    ## could read. a tool with no input by position (datavec) has the
    ## output and the standard input to clash with.
    for tool, keys in sorted(outs.items()):
        d     = json.loads(call([build / f'gb{tool}', '--describe']).stdout)
        reads = any('=' not in i['name'] and i['count'] != 'none' for i in d['inputs'])
        name = f'so_{tool}.rsf'
        link = f'so_{tool}_link.rsf'
        dst  = f'so_{tool}_out.rsf'
        x    = work / name
        ns_write(x, v, ns_axes(v.shape))
        (work / link).symlink_to(name)
        keep   = x.read_bytes()
        before = sorted(f.name for f in work.iterdir())
        for key in keys:
            forms = [('the input',          [build / f'gb{tool}', name, dst, f'{key}={name}'],          None, name),
                     ('a link to the input', [build / 'gb', tool, name, dst, f'{key}={link}'],           None, link),
                     ('the input of -i',    [build / 'gb', tool, '-i', name, dst, f'{key}=./{name}'],   None, f'./{name}'),
                     ('the output',         [build / 'gb', tool, name, dst, f'{key}={dst}'],            None, dst),
                     ('the output of out=', [build / 'gb', tool, name, f'out={dst}', f'{key}={dst}'],   None, dst),
                     ('the standard input', [build / 'gb', tool, f'out={dst}', f'{key}={name}'],        x,    name)]
            for what, argv, stdin, val in forms if reads else forms[-2:]:
                p    = call(argv, stdin=stdin)
                want = f'{tool}: ' + said.replace("trendout='so_c.rsf'", f"{key}='{val}'")
                check(f'{tool} {key}= {what} is refused in the sentence of the C tools, and x keeps its bytes',
                      p.returncode == 1 and p.stdout == '' and p.stderr == want
                      and x.read_bytes() == keep and (work / link).is_symlink()
                      and sorted(f.name for f in work.iterdir()) == before,
                      f'exit {p.returncode}, x {"kept" if x.read_bytes() == keep else "WRITTEN OVER"}: '
                      f'{p.stderr[-300:]!r}')
                if x.read_bytes() != keep:
                    ns_write(x, v, ns_axes(v.shape))
                    keep = x.read_bytes()
                for f in work.iterdir():
                    if f.name not in before:
                        f.unlink()

    ## hypoloc's call is complete: before the rule it ran at exit 0 and
    ## the picks were gone
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('hypoloc residout= the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f      = read_output(ttp).astype('=f8')
    events = [(1000.0, 1000.0, 600.0), (800.0, 1150.0, 450.0)]
    picks  = eq_table(work, 'so_picks', eq_picks(f, zax, events, [0.05, -0.02]))
    hypo   = eq_table(work, 'so_start', np.array(events) + 60.0)
    args   = [f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}']
    keep   = picks.read_bytes()
    rows   = read_output(picks).copy()
    out    = work / 'eq_so_abs.rsf'
    p      = call([build / 'gb', 'hypoloc', *args, picks, out, f'residout={picks}'])
    want   = 'hypoloc: ' + said.replace("trendout='so_c.rsf'", f"residout='{picks}'")
    check('hypoloc picks out residout=picks is refused, the picks keep their bytes and no output is made',
          p.returncode == 1 and p.stderr == want and picks.read_bytes() == keep
          and np.array_equal(read_output(picks), rows) and not out.exists(),
          f'exit {p.returncode}, picks {"kept" if picks.read_bytes() == keep else "WRITTEN OVER"}: '
          f'{p.stderr[-300:]!r}')
    if picks.read_bytes() != keep:
        picks = eq_table(work, 'so_picks', rows)
        out.unlink(missing_ok=True)
    ## the output named a second time by residout= was written twice,
    ## the residuals last, at exit 0
    p    = call([build / 'gb', 'hypoloc', *args, picks, out, f'residout={out}'])
    twice = 'hypoloc: ' + said.replace("trendout='so_c.rsf'", f"residout='{out}'")
    check('hypoloc picks out residout=out is refused and no output is made',
          p.returncode == 1 and p.stderr == twice and not out.exists(),
          f'exit {p.returncode}: {p.stderr[-300:]!r}')
    out.unlink(missing_ok=True)
    ## a tool run as a module binds the same rule: the launcher is not what refuses
    penv = dict(env, PYTHONPATH=str(HERE.parent.parent / 'python'))
    p    = subprocess.run([sys.executable, '-B', '-m', 'gabbro.passive.hypoloc', *args, str(picks), str(out),
                           f'residout={picks}'], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          env=penv, cwd=work)
    check('python -m gabbro.passive.hypoloc picks out residout=picks is refused in the same sentence',
          p.returncode == 1 and p.stderr == want and picks.read_bytes() == keep and not out.exists(),
          f'exit {p.returncode}: {p.stderr[-300:]!r}')
    if picks.read_bytes() != keep:
        picks = eq_table(work, 'so_picks', rows)
        out.unlink(missing_ok=True)
    ## [control] another name is written beside the output, as before
    res = work / 'eq_so_resid.rsf'
    p   = call([build / 'gb', 'hypoloc', *args, picks, out, f'residout={res}'])
    check('[control] hypoloc picks out residout=resid writes both and leaves the picks',
          p.returncode == 0 and out.exists() and res.exists() and picks.read_bytes() == keep
          and np.array_equal(read_output(picks), rows) and read_output(res).size == rows.shape[0],
          f'exit {p.returncode}: {p.stderr[-300:]!r}')


## ---- the file key of a parameter ----------------------------------
## a parameter that names a file says so in its tool.toml, file = "in"
## for one the tool reads and file = "out" for one it writes (issue
## #306), and the same-file rule reads that key where it read the name
## of an input row in C and a list kept by hand in python. the key is
## in the registry (--describe, gb doc), in the python table generated
## beside it and in the site's index, and the three agree.

def file_keys(build):
    '''
    The parameters that name a file, by each tool's --describe.

    Args:
        build (Path): the build directory

    Returns:
        (dict): tool name to {parameter: 'in' or 'out'}, and the
                tools that read no file by position
    '''
    root  = HERE.parent.parent
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    keys  = {}
    lone  = []
    for d in sorted(q.parent.name for q in (root / 'tools').glob('*/tool.toml')):
        p = subprocess.run([str(Path(build) / f'gb{d}'), '--describe'], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, env=env)
        desc = json.loads(p.stdout)
        mine = {q['name']: q['file'] for q in desc['params'] if 'file' in q}
        if mine:
            keys[d] = mine
        if all(i['count'] == 'none' for i in desc['inputs'] if '=' not in i['name']):
            lone.append(d)
    return keys, lone


def test_file_key(build, work):
    build = Path(build).resolve()        # the calls run in work
    root  = HERE.parent.parent
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    penv  = dict(env, PYTHONPATH=str(root / 'python'))

    def call(argv):
        return subprocess.run([str(a) for a in argv], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, env=env, cwd=work)

    def py(code):
        return subprocess.run([sys.executable, '-B', '-c', code], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, env=penv, cwd=work)

    keys, lone = file_keys(build)
    check("nmo's vel= and pwd's dip= are files the tools read, by --describe",
          keys.get('nmo') == {'vel': 'in'} and keys.get('pwd', {}).get('dip') == 'in', str(keys)[:300])

    ## the universal options that name a file carry the key too
    d   = json.loads(call([build / 'gbnmo', '--describe']).stdout)
    uni = {q['name']: q.get('file') for q in d['universal']}
    check('--describe marks input as a file read and output and out as files written, among the universal options',
          (uni.get('input'), uni.get('output'), uni.get('out'), uni.get('pack', 0)) == ('in', 'out', 'out', None),
          str(uni))

    ## gb doc and --help show it beside the type
    doc = call([build / 'gb', 'doc', 'nmo']).stdout
    row = [ln for ln in doc.splitlines() if ln.startswith('  vel=none')]
    check('gb doc nmo shows vel= as [string, file in]',
          len(row) == 1 and row[0].split('  ')[2].startswith('[string, file in] a velocity file'), str(row))
    check('gb doc nmo shows a parameter that names no file as before',
          any(ln.startswith('  str=0') and '[float] stretch mute' in ln for ln in doc.splitlines()), doc[-600:])

    ## the manual page and the site's index, as committed
    page = (root / 'docs/tools/nmo.md').read_text()
    check('the manual page of nmo shows vel= as a string, file in',
          '| `vel=` | string, file in | none |' in page, page[-900:])
    idx  = {t['name']: {q['name']: q['file'] for q in t['params'] if 'file' in q}
            for t in json.loads((root / 'docs/tools/tools.json').read_text())['tools']}
    check('docs/tools/tools.json carries the key of every parameter --describe gives one',
          {k: v for k, v in idx.items() if v} == keys,
          str(sorted(set(idx) ^ set(keys)))[:300])

    ## the python table is the registry's, parameter for parameter
    p   = py('import json\nfrom gabbro import fileparams as f\n'
             'print(json.dumps([f.FILE_PARAMS, list(f.NO_INPUT)]))')
    tab = json.loads(p.stdout) if p.returncode == 0 else [None, None]
    check('the generated python table holds the parameters --describe marks, each with its direction',
          tab[0] == keys, f'{p.stderr[-300:]} {str(tab[0])[:300]}')
    check('and names the tools that read no file by position',
          tab[1] == lone and 'spike' in lone and 'datavec' in lone and 'nmo' not in lone, f'{tab[1]} {lone}')

    ## cliargs reads the table by the tool's name: the file a parameter
    ## reads is an input of the call, and the sentence is the C tools'
    ns_write(work / 'fk_v.rsf', 1500.0 + np.arange(60.0), [(60, 0.004, 0.0, 'Time', 's')])
    keep = (work / 'fk_v.rsf').read_bytes()
    p    = call([build / 'gbscale', 'dscale=2', 'fk_v.rsf', 'fk_v.rsf'])
    said = p.stderr.partition(': ')[2].rstrip('\n')
    code = ('import sys\nfrom gabbro import cliargs\n'
            'def fail(msg):\n    print(msg)\n    raise SystemExit(1)\n'
            'opt, pos = cliargs.parse_args(sys.argv[2:], fail=fail, tool=sys.argv[1] or None)\n'
            'print("parsed", sorted(opt), pos)\n')

    def parse(tool, *argv):
        return subprocess.run([sys.executable, '-B', '-c', code, tool, *argv], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, env=penv, cwd=work)

    check('[control] scale says the sentence of an output that is an input',
          said.startswith("output 'fk_v.rsf' is also an input; "), p.stderr)
    for what, argv in [('in v',        ['vel=fk_v.rsf', 'in.rsf', 'fk_v.rsf']),
                       ('in out=v',    ['vel=fk_v.rsf', 'in.rsf', 'out=fk_v.rsf']),
                       ('-i in -o ./v', ['vel=fk_v.rsf', '-i', 'in.rsf', '-o', './fk_v.rsf'])]:
        p   = parse('nmo', *argv)
        dst = argv[-1].split('=')[-1]
        check(f'cliargs.parse_args with tool=nmo refuses vel=v {what} in the sentence of the C tools',
              p.returncode == 1 and p.stdout == said.replace('fk_v.rsf', dst) + '\n', p.stdout + p.stderr[-300:])
        p   = parse('', *argv)
        check(f'[control] with no tool named, vel=v {what} is parsed: the key is what says vel= is a file',
              p.returncode == 0 and p.stdout.startswith('parsed '), p.stdout + p.stderr[-300:])
    p = parse('nmo', 'vel=fk_v.rsf', 'in.rsf', 'fk_o.rsf')
    check('[control] cliargs.parse_args with tool=nmo parses a call whose output is another file',
          p.returncode == 0 and p.stdout.startswith('parsed '), p.stdout + p.stderr[-300:])
    p = parse('nosuchtool', 'vel=fk_v.rsf', 'in.rsf', 'fk_v.rsf')
    check('[control] a tool the table does not hold has no file parameters',
          p.returncode == 0 and p.stdout.startswith('parsed '), p.stdout + p.stderr[-300:])

    ## a file a parameter writes: by the table, and by outputs= for a
    ## tool the table does not hold; neither may be a file a parameter
    ## reads. one positional alone is the output of a tool that reads
    ## no file by position, and no parameter's file may be it.
    p = py('from gabbro import cliargs as c\n'
           'o = {"tab": "t.rsf", "side": "t.rsf"}\n'
           'print(c.side_clash(o, ["in.rsf", "o.rsf"], ("side",), ("tab",)),'
           ' c.side_clash(o, ["in.rsf", "o.rsf"], ("side",)),'
           ' c.output_clash({"tab": "t.rsf"}, ["t.rsf"], ("tab",), True),'
           ' c.output_clash({"tab": "t.rsf"}, ["t.rsf"], ("tab",), False),'
           ' c.output_clash({"tab": "t.rsf"}, ["t.rsf"], (), True),'
           ' c.output_clash({"tab": "-"}, ["-"], ("tab",), True))')
    check('a side output is no file a parameter reads, and the lone positional of a tool with no input by '
          'position is no file a parameter reads',
          p.stdout == "('side', 't.rsf') None t.rsf None None None\n", p.stdout + p.stderr[-300:])

    ## the C front end holds the rule as it parses, so a call for the
    ## help is answered and not refused
    p = call([build / 'gbnmo', 'vel=fk_v.rsf', 'in.rsf', 'out=fk_v.rsf', '--help'])
    check('nmo vel=v in out=v --help prints the help',
          p.returncode == 0 and p.stdout.startswith('gbnmo: ') and p.stderr == ''
          and (work / 'fk_v.rsf').read_bytes() == keep, f'exit {p.returncode}: {p.stderr[-300:]!r}')
    p = call([build / 'gbnmo', 'vel=fk_v.rsf', 'no_such_input.rsf', 'out=fk_v.rsf'])
    check('nmo vel=v in out=v is refused before the input is looked for',
          p.returncode == 1 and p.stderr == 'nmo: ' + said + '\n' and (work / 'fk_v.rsf').read_bytes() == keep,
          f'exit {p.returncode}: {p.stderr[-300:]!r}')


def test_file_key_tools(build, work):
    '''
    Every parameter that names a file, of every tool, is held to the
    same-file rule by its file key (issue #306). 14 such parameters
    of 9 C tools and 55 of 17 python-backed tools had no input row
    and were in no list, and a call that named one of them as its
    output ran at exit 0 and wrote over the file: winselect drop=d
    in d, velbody coord=c v c, datavec eik=e ... e. the refusal for
    out=, -o and output= comes as the call is parsed, so the files
    here need not be ones the tool could read; the destination a
    positional names is refused by a python-backed tool as it parses
    and by a C tool where it resolves its output, which five C tools
    are driven to with calls that are complete.
    '''
    build = Path(build).resolve()        # the calls run in work
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    backed = set(python_backed())
    keys, lone = file_keys(build)
    routes = ('input', 'output', 'out')
    n_in  = sum(v == 'in'  for t in keys.values() for k, v in t.items() if k not in routes)
    n_out = sum(v == 'out' for t in keys.values() for k, v in t.items() if k not in routes)
    check('the parameters that name a file are found: over 70 read and over 60 written, in over 30 tools',
          n_in > 70 and n_out > 60 and len(keys) > 30, f'{n_in} in, {n_out} out, {len(keys)} tools')
    for tool, key, kind in [('winselect', 'drop', 'in'), ('eikonal', 'recs', 'in'), ('eikonal', 'ref', 'in'),
                            ('datavec', 'eik', 'in'), ('velbody', 'coord', 'in'), ('hypoloc', 'ttp', 'in'),
                            ('jointvs', 'start', 'in'), ('ttfield', 'stations', 'in'),
                            ('eventmask', 'maskout', 'out'), ('pickdisp', 'qout', 'out'),
                            ('jointvs', 'ckpt', 'out'), ('convert', 'bin', 'out'), ('grey', 'out', 'out')]:
        check(f'{tool} {key}= is a file the tool {"reads" if kind == "in" else "writes"}, by --describe',
              keys.get(tool, {}).get(key) == kind, str(keys.get(tool)))
    ## a parameter read by one direction of a conversion and written by
    ## the other has neither value, and convert holds hdr= itself
    check("[control] convert's hdr=, text= and xtext= carry no key",
          not {'hdr', 'text', 'xtext'} & set(keys.get('convert', {})), str(keys.get('convert')))

    ## a python-backed tool's side outputs are its module's OUTPUTS
    for tool, outs in sorted(side_outputs().items()):
        mine = {k for k, v in keys.get(tool, {}).items() if v == 'out'}
        check(f"{tool}'s OUTPUTS are parameters that name a file it writes",
              set(outs) <= mine, f'{sorted(outs)} {sorted(mine)}')

    def call(argv, stdin=None):
        fh = open(stdin, 'rb') if stdin is not None else subprocess.DEVNULL
        try:
            return subprocess.run([str(a) for a in argv], stdin=fh, capture_output=True,
                                  text=True, env=env, cwd=work)
        finally:
            if stdin is not None:
                fh.close()

    ## the two sentences, as scale and detrend say them
    v = ns_field(13)
    for name in ('ft_in.rsf', 'ft_x.rsf'):
        ns_write(work / name, v, ns_axes(v.shape))
    (work / 'ft_x_link.rsf').symlink_to('ft_x.rsf')
    x, src = work / 'ft_x.rsf', work / 'ft_in.rsf'
    keep   = {f: f.read_bytes() for f in (x, src)}
    p      = call([build / 'gbscale', 'dscale=2', 'ft_x.rsf', 'ft_x.rsf'])
    s_out  = p.stderr.partition(': ')[2]
    p      = call([build / 'gbdetrend', 'ft_in.rsf', 'ft_o.rsf', 'trendout=ft_x.rsf', 'out=ft_x.rsf'])
    s_side = p.stderr.partition(': ')[2]
    check('[control] scale and detrend say the two sentences of the same-file rule',
          s_out.startswith("output 'ft_x.rsf' is also an input; ") and s_out.count('\n') == 1
          and s_side.startswith("trendout='ft_x.rsf' is also an input or the output; ")
          and s_side.count('\n') == 1, f'{s_out!r} {s_side!r}')
    before = sorted(f.name for f in work.iterdir())

    def refused(what, argv, want, stdin=None):
        p = call(argv, stdin=stdin)
        check(what, p.returncode == 1 and p.stdout == '' and p.stderr == want
              and all(f.read_bytes() == b for f, b in keep.items())
              and sorted(f.name for f in work.iterdir()) == before,
              f'exit {p.returncode}, the files {"kept" if all(f.read_bytes() == b for f, b in keep.items()) else "WRITTEN OVER"}: '
              f'{p.stderr[-300:]!r}')
        for f, b in keep.items():
            if f.read_bytes() != b:
                f.write_bytes(b)
        for f in work.iterdir():
            if f.name not in before:
                f.unlink()

    for tool, params in sorted(keys.items()):
        d     = json.loads(call([build / f'gb{tool}', '--describe']).stdout)
        reads = any('=' not in i['name'] and i['count'] != 'none' for i in d['inputs'])
        pos   = ['ft_in.rsf'] if reads else []
        ins   = [k for k, kind in params.items() if kind == 'in' and k not in routes]
        outs  = [k for k, kind in params.items() if kind == 'out' and k not in routes]
        for key in ins:
            ## the output an option names is a file the parameter reads
            forms = [('out=x',         [build / f'gb{tool}', f'{key}=ft_x.rsf', *pos, 'out=ft_x.rsf'],          'ft_x.rsf'),
                     ('-o ./x',        [build / 'gb', tool, f'{key}=ft_x.rsf', *pos, '-o', './ft_x.rsf'],       './ft_x.rsf'),
                     ('--output x, the parameter a link to it',
                      [build / 'gb', tool, f'--{key}', 'ft_x_link.rsf', *pos, '--output', 'ft_x.rsf'],          'ft_x.rsf')]
            ## and the output a positional names, which a python-backed
            ## tool finds as it parses: the last of two files, or the
            ## one positional of a tool that reads none by position
            if tool in backed and (reads or tool in lone):
                forms.append(('x in the place of the output',
                              [build / 'gb', tool, f'{key}=ft_x.rsf', *pos, 'ft_x.rsf'], 'ft_x.rsf'))
            for what, argv, dst in forms:
                refused(f'{tool} {key}=x {what} is refused in the sentence of a positional input, and x keeps its bytes',
                        argv, f'{tool}: ' + s_out.replace('ft_x.rsf', dst))
        for key in outs:
            said  = f'{tool}: ' + s_side.replace("trendout='ft_x.rsf'", f"{key}='%s'")
            forms = [('the output of out=', [build / f'gb{tool}', *pos, 'out=ft_o.rsf', f'{key}=ft_o.rsf'], 'ft_o.rsf')]
            if reads:
                forms += [('the input',          [build / 'gb', tool, 'ft_in.rsf', 'ft_o.rsf', f'{key}=ft_in.rsf'],     'ft_in.rsf'),
                          ('the input of -i',    [build / 'gb', tool, '-i', 'ft_in.rsf', 'ft_o.rsf', f'{key}=./ft_in.rsf'], './ft_in.rsf'),
                          ('the output',         [build / 'gb', tool, 'ft_in.rsf', 'ft_o.rsf', f'{key}=ft_o.rsf'],      'ft_o.rsf')]
            ## a file a parameter of the same tool reads
            forms += [(f'the file of {k}=', [build / 'gb', tool, *pos, 'out=ft_o.rsf', f'{k}=ft_x_link.rsf', f'{key}=ft_x.rsf'], 'ft_x.rsf')
                      for k in ins[:2]]
            for what, argv, val in forms:
                refused(f'{tool} {key}= {what} is refused in the sentence of a side output, and nothing is written',
                        argv, said % val)
        ## two side outputs of one call that name one file: the second
        ## written won at exit 0, and the call could never give both.
        ## the later of the two in the tool's table is the one named.
        ## the file need not be there: two names spelled alike are one
        ## file, and so are a file that is there and a link to it
        for k1, k2 in zip(outs, outs[1:]):
            said  = f'{tool}: ' + s_side.replace("trendout='ft_x.rsf'", f"{k2}='%s'")
            forms = [('a file not yet there', [f'{k1}=ft_s.rsf', f'{k2}=ft_s.rsf'],      'ft_s.rsf'),
                     ('the other given first', [f'{k2}=ft_s.rsf', f'{k1}=ft_s.rsf'],     'ft_s.rsf'),
                     ('a link to it',          [f'{k1}=ft_x.rsf', f'{k2}=ft_x_link.rsf'], 'ft_x_link.rsf')]
            for what, two, val in forms:
                refused(f'{tool} {k1}= and {k2}= naming one file ({what}) is refused in the sentence of a side '
                        f'output, and nothing is written',
                        [build / 'gb', tool, *pos, 'out=ft_o.rsf', *two], said % val)
        ## [control] a call for the help is answered, whatever it names
        if ins:
            p = call([build / f'gb{tool}', f'{ins[0]}=ft_x.rsf', *pos, 'out=ft_x.rsf', '--help'])
            check(f'[control] {tool} {ins[0]}=x out=x --help prints the help',
                  p.returncode == 0 and p.stdout.startswith(f'gb{tool}: ') and p.stderr == '', p.stderr[-200:])

    ## a python-backed tool run as a module binds the same rule, and a
    ## call that is complete: offgather wrote the fold and then the
    ## stack to the one file, at exit 0
    penv = dict(env, PYTHONPATH=str(HERE.parent.parent / 'python'))
    p    = subprocess.run([sys.executable, '-B', '-m', 'gabbro.passive.pickdisp', 'ft_in.rsf', 'ft_o.rsf',
                           'qout=ft_s.rsf', 'tierout=ft_s.rsf'], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env=penv, cwd=work)
    check('python -m gabbro.passive.pickdisp qout=s tierout=s is refused in the same sentence',
          p.returncode == 1 and p.stderr == 'pickdisp: ' + s_side.replace("trendout='ft_x.rsf'", "tierout='ft_s.rsf'")
          and not (work / 'ft_s.rsf').exists() and not (work / 'ft_o.rsf').exists(),
          f'exit {p.returncode}: {p.stderr[-300:]!r}')
    run(build, 'spike', 'n1=2', 'n2=2', 'nsp=1', 'k1=1', 'k2=2', 'mag=100', 'pack=y', out=work / 'ft_two_recs.rsf')
    run(build, 'spike', 'n1=3', 'n2=2', 'n3=2', 'nsp=4', 'k1=2,2,2,2', 'k2=1,2,1,2', 'k3=1,1,2,2', 'mag=1,3,5,7',
        'pack=y', out=work / 'ft_two_c.rsf')
    two  = [build / 'gb', 'offgather', 'recs=ft_two_recs.rsf', 'doff=100', 'ft_two_c.rsf', 'ft_two_g.rsf']
    p    = call([*two, 'foldout=ft_two_fold.rsf', 'stackout=ft_two_stack.rsf'])
    check('[control] offgather foldout= and stackout= of two names writes the three files',
          p.returncode == 0 and all((work / f'ft_two_{k}.rsf').exists() for k in ('g', 'fold', 'stack')),
          f'exit {p.returncode}: {p.stderr[-300:]!r}')
    for k in ('g', 'fold', 'stack'):
        (work / f'ft_two_{k}.rsf').unlink(missing_ok=True)
    p    = call([*two, 'foldout=ft_two_side.rsf', 'stackout=ft_two_side.rsf'])
    check('offgather foldout= and stackout= of one name is refused, and neither the output nor the file is made',
          p.returncode == 1 and p.stdout == ''
          and p.stderr == 'offgather: ' + s_side.replace("trendout='ft_x.rsf'", "stackout='ft_two_side.rsf'")
          and not (work / 'ft_two_side.rsf').exists() and not (work / 'ft_two_g.rsf').exists(),
          f'exit {p.returncode}, the one file {"made" if (work / "ft_two_side.rsf").exists() else "not made"}: '
          f'{p.stderr[-300:]!r}')
    for k in ('g', 'side'):
        (work / f'ft_two_{k}.rsf').unlink(missing_ok=True)

    ## pickheatmap opens its output before it reads curves= and ref=,
    ## so a call that names one of them as its output emptied the file
    ## it was about to read: with curves= in one packed file the call
    ## stopped on a short read and the curves were gone. the call here
    ## is complete.
    paths, _, _, _, _ = hm_synth(work, 'fk')
    cur  = work / 'ft_curves.rsf'
    run(build, 'dd', 'pack=y', paths['curves'], out=cur)
    held = cur.read_bytes()
    args = [f'pairs={paths["p6"]}', f'curves={cur}', *hm_args(dict(HM_A))]
    out  = work / 'ft_hm_out.rsf'
    p    = call([build / 'gb', 'pickheatmap', *args, paths['dots'], out])
    check('[control] pickheatmap curves= with another output runs and leaves the curves',
          p.returncode == 0 and out.exists() and cur.read_bytes() == held, f'exit {p.returncode}: {p.stderr[-300:]!r}')
    out.unlink(missing_ok=True)
    p    = call([build / 'gb', 'pickheatmap', *args, paths['dots'], cur])
    check('pickheatmap with its output the packed file of curves= is refused in the sentence of a positional '
          'input, and the curves keep their bytes',
          p.returncode == 1 and p.stdout == '' and p.stderr == 'pickheatmap: ' + s_out.replace('ft_x.rsf', str(cur))
          and cur.read_bytes() == held,
          f'exit {p.returncode}, the curves {"kept" if cur.read_bytes() == held else "WRITTEN OVER"}: '
          f'{p.stderr[-300:]!r}')
    if cur.read_bytes() != held:
        cur.write_bytes(held)

    ## five C tools in calls that are complete: before the key each ran
    ## at exit 0 and left its output where the parameter's file had been
    recs = work / 'ft_recs.rsf'
    run(build, 'spike', 'n1=2', 'n2=2', 'nsp=1', 'k1=1', 'k2=2', 'mag=100', 'pack=y', out=recs)
    made = {'winselect': (['keep=50', 'drop=ft_drop.rsf'], 'ft_win.rsf', 'ft_drop.rsf'),
            'offgather': (['recs=ft_recs.rsf', 'doff=100'], 'ft_off.rsf', 'ft_recs.rsf'),
            'beamsteer': (['recs=ft_recs.rsf', 'pmax=0.01', 'np=3'], 'ft_beam.rsf', 'ft_recs.rsf'),
            'ttfield':   (['stations=ft_sta.rsf'], 'ft_vel.rsf', 'ft_sta.rsf'),
            'dispersion': (['vmin=1', 'vmax=2', 'nv=2', 'fmin=0.125', 'fmax=0.125', 'x=ft_offs.rsf'], 'ft_disp.rsf', 'ft_offs.rsf')}
    run(build, 'spike', 'n1=2', 'n2=1', 'n3=3', 'nsp=3', 'k3=1,2,3', 'mag=1,2,3', 'pack=y', out=work / 'ft_win.rsf')
    ns_write(work / 'ft_drop.rsf', [0], [(1, 1.0, 0.0)], dtype='int32')
    run(build, 'spike', 'n1=3', 'n2=2', 'n3=2', 'nsp=4', 'k1=2,2,2,2', 'k2=1,2,1,2', 'k3=1,1,2,2', 'mag=1,3,5,7',
        'pack=y', out=work / 'ft_off.rsf')
    run(build, 'spike', 'n1=2', 'n2=2', 'k1=1', 'd1=1', 'pack=y', out=work / 'ft_beam.rsf')
    run(build, 'math', 'n1=11', 'n2=11', 'n3=11', 'd1=100', 'd2=100', 'd3=100', 'result=1000', 'pack=y',
        out=work / 'ft_vel.rsf')
    call(['sh', '-c', f'{build}/gbspike n1=3 n2=1 nsp=2 k1=1,2 mag=500,500 | {build}/gbput vertical=depth pack=y > ft_sta.rsf'])
    run(build, 'spike', 'n1=8', 'n2=2', 'nsp=2', 'k1=1,2', 'k2=1,2', 'd1=1', 'd2=1', 'pack=y', out=work / 'ft_disp.rsf')
    run(build, 'spike', 'n1=2', 'nsp=2', 'k1=1,2', 'mag=1,2', 'pack=y', out=work / 'ft_offs.rsf')
    for tool, (args, data, named) in sorted(made.items()):
        f    = work / named
        held = f.read_bytes()
        out  = work / f'ft_{tool}_out.rsf'
        p    = call([build / 'gb', tool, *args, data, out])
        check(f'[control] {tool} {args[-1].split("=")[0]}= with another output runs and leaves the file',
              p.returncode == 0 and out.exists() and f.read_bytes() == held, f'exit {p.returncode}: {p.stderr[-300:]!r}')
        out.unlink(missing_ok=True)
        for what, dst in [('the file', named), ('a link to the file', f'ft_{tool}_link.rsf')]:
            (work / f'ft_{tool}_link.rsf').unlink(missing_ok=True)
            (work / f'ft_{tool}_link.rsf').symlink_to(named)
            p = call([build / 'gb', tool, *args, data, dst])
            check(f'{tool} with its output {what} of {args[-1].split("=")[0]}= is refused in the sentence of a '
                  f'positional input, and the file keeps its bytes',
                  p.returncode == 1 and p.stdout == '' and p.stderr == f'{tool}: ' + s_out.replace('ft_x.rsf', dst)
                  and f.read_bytes() == held,
                  f'exit {p.returncode}, the file {"kept" if f.read_bytes() == held else "WRITTEN OVER"}: '
                  f'{p.stderr[-300:]!r}')
            if f.read_bytes() != held:
                f.write_bytes(held)


## ---- a positional beside an output an option names -----------------
## with the output named by -o, output= or out=, every positional is an
## input. a tool of one input given two reads the first and leaves the
## second out: `scale a.rsf out=o.rsf b.rsf` (found with issue #282).
## the option's output wins, as it always has (test_cli.c holds that),
## so the call runs and writes what the plain call writes; what it
## lacked was a word, and one line on stderr now names the file that is
## not read. a tool of two inputs keeps both beside out=, cat reads
## every one, the output named a second time in its own place is no
## other file, and the python-backed tools, which always refused the
## call, still do.

def test_named_output_extra(build, work):
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    a, b, flt = work / 'ne_a.rsf', work / 'ne_b.rsf', work / 'ne_f.rsf'
    run(build, 'spike', 'n1=40', 'n2=6', 'k1=7', 'mag=3', 'pack=y', out=a)
    run(build, 'spike', 'n1=40', 'n2=6', 'k1=9', 'mag=5', 'pack=y', out=b)
    run(build, 'spike', 'n1=3', 'pack=y', out=flt)
    keep = b.read_bytes()

    def raw(tool, *args):
        return subprocess.run([str(Path(build) / 'gb'), tool] + [str(x) for x in args],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env)

    def said(what, p, o, want, line):
        check(f'{what} runs, writes the bytes of the plain call, and says in one line that b '
              f'is not read',
              want is not None and p.returncode == 0 and p.stdout == '' and p.stderr == line + '\n'
              and o.exists() and o.read_bytes() == want and b.read_bytes() == keep,
              f'exit {p.returncode}, o {"there" if o.exists() else "not there"}: {p.stderr[:300]!r}')

    for tool, args in [('scale', ['dscale=2']), ('window', ['n1=5', 'f1=4']),
                       ('smooth', ['rect1=3'])]:
        ref, o = work / f'ne_{tool}_ref.rsf', work / f'ne_{tool}_o.rsf'
        p    = raw(tool, *args, 'pack=y', a, ref)
        want = ref.read_bytes() if p.returncode == 0 and ref.exists() else None
        head = f"{tool}: '{b}' is not read: the output is named by "
        one  = f', and {tool} reads one input'
        for what, argv, line in [
                ('a out=o b',     [a, f'out={o}', b],        head + 'out=' + one),
                ('a b -o o',      [a, b, '-o', o],           head + '-o or output=' + one),
                ('a b output=o',  [a, b, f'output={o}'],     head + '-o or output=' + one),
                ('-i a out=o b',  ['-i', a, f'out={o}', b],  head + 'out=' + one
                                                             + ', named by -i or input=')]:
            o.unlink(missing_ok=True)
            said(f'{tool} {what}', raw(tool, *args, 'pack=y', *argv), o, want, line)
        ## [control] one input beside the output, and the output named twice: not a word
        for what, argv in [('a out=o', [a, f'out={o}']), ('a out=o o', [a, f'out={o}', o]),
                           ('-i a -o o', ['-i', a, '-o', o])]:
            o.unlink(missing_ok=True)
            p = raw(tool, *args, 'pack=y', *argv)
            check(f'[control] {tool} {what} writes o, the bytes {tool} a o writes',
                  want is not None and p.returncode == 0 and p.stdout == '' and p.stderr == ''
                  and o.exists() and o.read_bytes() == want,
                  f'exit {p.returncode}: {p.stderr[:300]!r}')

    ## a generator reads no positional beside a named output
    ref, o = work / 'ne_spike_ref.rsf', work / 'ne_spike_o.rsf'
    p    = raw('spike', 'n1=4', 'pack=y', ref)
    want = ref.read_bytes() if p.returncode == 0 and ref.exists() else None
    said('spike out=o b', raw('spike', 'n1=4', 'pack=y', f'out={o}', b), o, want,
         f"spike: '{b}' is not read: the output is named by out=, and spike reads no input")

    ## [control] a tool of two inputs reads both beside out=, without a
    ## word; a third is one more than it reads, and is said
    ref, o = work / 'ne_corr_ref.rsf', work / 'ne_corr_o.rsf'
    p    = raw('correlate', 'pack=y', a, flt, ref)
    want = ref.read_bytes() if p.returncode == 0 and ref.exists() else None
    for what, argv in [('a f out=o', [a, flt, f'out={o}']), ('a f -o o', [a, flt, '-o', o])]:
        o.unlink(missing_ok=True)
        p = raw('correlate', 'pack=y', *argv)
        check(f'[control] correlate {what} reads a and f and writes o, the bytes of correlate a f o',
              want is not None and p.returncode == 0 and p.stderr == '' and o.exists()
              and o.read_bytes() == want, f'exit {p.returncode}: {p.stderr[:300]!r}')
    o.unlink(missing_ok=True)
    said('correlate a f b out=o', raw('correlate', 'pack=y', a, flt, b, f'out={o}'), o, want,
         f"correlate: '{b}' is not read: the output is named by out=, and correlate reads two inputs")

    ## [control] every positional of cat is an input, beside out= as anywhere
    ref, o = work / 'ne_cat_ref.rsf', work / 'ne_cat_o.rsf'
    p    = raw('cat', 'axis=3', 'pack=y', a, b, '-o', ref)
    want = ref.read_bytes() if p.returncode == 0 and ref.exists() else None
    p    = raw('cat', 'axis=3', 'pack=y', a, f'out={o}', b)
    check('[control] cat a out=o b reads a and b, as cat a b -o o does',
          want is not None and p.returncode == 0 and p.stderr == '' and o.exists()
          and o.read_bytes() == want and read_output(o).shape == (2, 6, 40),
          f'exit {p.returncode}: {p.stderr[:300]!r}')

    ## [control] a python-backed tool refused the call already, in its own words
    v = ns_field(11)
    ns_write(work / 'ne_v.rsf', v, ns_axes(v.shape))
    o = work / 'ne_velbody_o.rsf'
    p = raw('velbody', 'op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=200', 'r2=320',
            work / 'ne_v.rsf', f'out={o}', b)
    check('[control] velbody v out=o b is refused, as it was, and writes nothing',
          p.returncode == 1 and p.stdout == '' and p.stderr.startswith('velbody: ')
          and p.stderr.count('\n') == 1 and not o.exists() and b.read_bytes() == keep,
          f'exit {p.returncode}: {p.stderr[:300]!r}')

    ## the command line in full (docs/guide/setup-details.md) gives the
    ## call and the line: the call is run here as the page writes it, and the
    ## page holds the line scale prints for it
    said_dir = work / 'ne_page'
    said_dir.mkdir()
    shutil.copy(a, said_dir / 'a.rsf')
    shutil.copy(b, said_dir / 'b.rsf')
    call = 'gbscale a.rsf out=o.rsf b.rsf'
    argv = call.split()
    p    = subprocess.run([os.path.abspath(Path(build) / argv[0])] + argv[1:], cwd=said_dir, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)
    said = HERE.parent.parent / 'docs' / 'guide' / 'setup-details.md'
    page = ' '.join(said.read_text().split())
    line = p.stderr.strip()
    check('docs/guide/setup-details.md gives the call of a positional no input reads and the line '
          'scale prints for it',
          p.returncode == 0 and line.startswith("scale: 'b.rsf' is not read") and '\n' not in line
          and (said_dir / 'o.rsf').exists() and f'`{call}`' in page and f'`{line}`' in page,
          f'exit {p.returncode}, the tool says {line!r}; the page has the call: '
          f'{f"`{call}`" in page}, the line: {f"`{line}`" in page}')


## ---- math ----------------------------------------------------------

def test_math(build, work):
    rng = np.random.default_rng(20260905)
    arr = (rng.standard_normal((3, 8)) * 0.5).astype('=f4')
    var = (rng.standard_normal((3, 8)) * 0.5).astype('=f4')
    axes = [rsf.Axis(8, 0.25, -1.0, 'Time', 's'),
            rsf.Axis(3, 2.0, 10.0, None, None)]
    write_input(work / 'ma_in.rsf', arr, axes)
    write_input(work / 'ma_y.rsf', var, axes)

    x1 = -1.0 + 0.25 * np.arange(8)
    x2 = (10.0 + 2.0 * np.arange(3))[:, None]
    a  = arr.astype('=f8')
    y  = var.astype('=f8')
    cases = [
        ('input*2+1',              2 * a + 1,                       []),
        ('sin(2*pi*x1)+input^2',   np.sin(2 * np.pi * x1) + a ** 2, []),
        ('x2*exp(-abs(input))',    x2 * np.exp(-np.abs(a)),         []),
        ('input-2*y',              a - 2 * y,                       ['y=' + str(work / 'ma_y.rsf')]),
        ('-input^2',               -(a ** 2),                       []),
    ]
    for expr, ref, extra in cases:
        out = work / 'ma_out.rsf'
        p = run(build, 'math', f'result={expr}', *extra,
                work / 'ma_in.rsf', out=out)
        check(f'math {expr} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'math {expr} matches numpy',
              np.allclose(got, ref, rtol=1e-6, atol=1e-7),
              f'max diff {np.max(np.abs(got - ref))}')

    out = work / 'ma_gen.rsf'
    p = run(build, 'math', 'n1=64', 'd1=0.125', 'o1=-4', 'n2=3',
            'd2=1', 'o2=5', 'result=cos(x1)*x2^2', out=out)
    check('math generator runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        g1  = -4.0 + 0.125 * np.arange(64)
        g2  = (5.0 + 1.0 * np.arange(3))[:, None]
        ref = np.cos(g1) * g2 ** 2
        got = read_output(out)
        check('math generator matches numpy',
              got.shape == ref.shape and
              np.allclose(got, ref, rtol=1e-6, atol=1e-7),
              f'shape {got.shape} vs {ref.shape}')

    ## float64 in, float64 out, evaluated in double throughout; a
    ## float input with a double file bound is promoted to double
    a64 = fine64(rng, (3, 8))
    y64 = fine64(rng, (3, 8))
    write_double(work / 'ma_in64.rsf', a64, axes)
    write_double(work / 'ma_y64.rsf', y64, axes)
    for name, src, extra, ref in [
        ('double input',  'ma_in64.rsf', [],
         np.sin(2 * np.pi * x1) + a64 ** 2),
        ('double input and file', 'ma_in64.rsf',
         ['y=' + str(work / 'ma_y64.rsf')], a64 - 2 * y64),
        ('float input, double file', 'ma_in.rsf',
         ['y=' + str(work / 'ma_y64.rsf')], a - 2 * y64),
    ]:
        expr = 'input-2*y' if extra else 'sin(2*pi*x1)+input^2'
        out  = work / 'ma_out64.rsf'
        p = run(build, 'math', f'result={expr}', *extra, work / src,
                out=out)
        check(f'math {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'math {name} writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'math {name} matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    out = work / 'ma_out32.rsf'
    p = run(build, 'math', 'result=input*2+1', work / 'ma_in.rsf', out=out)
    check('math [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)

    ## past three samples the expression runs over a block of axis 1 at
    ## a time, each step of the program a loop over the block, and a
    ## shorter trace runs a sample at a time as it always did (issue
    ## #173). a trace of two blocks and part of a third, and a trace of
    ## three samples, with every kind of step (a number, the input, a
    ## coordinate and a bound file on either side of an operator, a
    ## function, a power, the unary minus), against numpy in float64,
    ## for float files and for double ones.
    steps = [
        ('x1',                       lambda a, y, x1, x2: x1 + 0 * a),
        ('2*input+1',                lambda a, y, x1, x2: 2 * a + 1),
        ('input*y+sin(input)-x1/3',  lambda a, y, x1, x2: a * y + np.sin(a) - x1 / 3),
        ('(input-y)/(abs(y)+1)^2',   lambda a, y, x1, x2: (a - y) / (np.abs(y) + 1) ** 2),
        ('-x2*exp(-input^2)+y*x1',   lambda a, y, x1, x2: -x2 * np.exp(-a ** 2) + y * x1),
        ('y-(input-(x1-(y*input)))', lambda a, y, x1, x2: y - (a - (x1 - (y * a)))),
    ]
    long = {}
    for n1, what in [(2500, 'several blocks'), (3, 'the three samples')]:
        lax = [rsf.Axis(n1, 0.004, 0.1, 'Time', 's'),
               rsf.Axis(3, 2.0, 10.0, None, None)]
        lx1 = 0.1 + 0.004 * np.arange(n1)
        lx2 = (10.0 + 2.0 * np.arange(3))[:, None]
        sam = {'double': (fine64(rng, (3, n1)), fine64(rng, (3, n1)))}
        sam['float'] = tuple(v.astype('=f4') for v in sam['double'])
        long[n1] = sam
        for kind, (a, y) in sam.items():
            put = write_double if kind == 'double' else write_input
            put(work / f'ma_long_{kind}.rsf', a, lax)
            put(work / f'ma_longy_{kind}.rsf', y, lax)
        for expr, fn in steps:
            for kind, (a, y) in sam.items():
                tol = DTOL if kind == 'double' else 1e-6
                ref = fn(a.astype('=f8'), y.astype('=f8'), lx1, lx2)
                out = work / 'ma_long_out.rsf'
                p = run(build, 'math', f'result={expr}',
                        *([f'y={work / f"ma_longy_{kind}.rsf"}'] if 'y' in expr else []),
                        work / f'ma_long_{kind}.rsf', out=out)
                got = read_output(out) if p.returncode == 0 else None
                check(f'math {expr} over {what} of a {kind} trace '
                      f'matches numpy float64 to {tol:g}',
                      got is not None and got.shape == ref.shape and
                      got.dtype == a.dtype and
                      np.allclose(got, ref, rtol=tol, atol=tol),
                      f'exit {p.returncode}: {p.stderr}' if got is None else
                      f'max diff {np.max(np.abs(got - ref))}')

    ## a sample's value does not depend on its place in a block, nor on
    ## which of the two loops ran it: the same samples as traces of
    ## 2500, of 5 and of one sample give the same bytes. zeros in y
    ## make infinities on the way.
    n1   = 2500
    expr = 'input*y+sin(input)/y-2^input'
    for kind, (a, y) in long[n1].items():
        put = write_double if kind == 'double' else write_input
        y   = y.copy()
        y[:, ::97] = 0.0
        got = {}
        for lay, shape in [('long', (3, n1)), ('five', (3 * n1 // 5, 5)),
                           ('single', (3 * n1, 1))]:
            axes = [rsf.Axis(n, 1.0, 0.0, None, None) for n in shape[::-1]]
            put(work / 'ma_lay.rsf', a.reshape(shape), axes)
            put(work / 'ma_layy.rsf', y.reshape(shape), axes)
            out = work / 'ma_lay_out.rsf'
            p = run(build, 'math', f'result={expr}',
                    f'y={work / "ma_layy.rsf"}', work / 'ma_lay.rsf', out=out)
            got[lay] = read_output(out).tobytes() if p.returncode == 0 else None
        check(f'math gives a {kind} sample the same bytes in traces of '
              f'{n1}, of 5 and of one',
              got['long'] is not None and got['long'] == got['five'] and
              got['long'] == got['single'] and
              not np.all(np.isfinite(np.frombuffer(got['long'],
                                                   dtype=a.dtype))))


## ---- complex data and "run dd first" ------------------------------
## a tool that takes real data only says so to a complex file, and
## that dd type=float would keep only the real part, where it used to
## say "run dd first" (issue #260); the advice stays for a type dd
## converts whole. one tool or more of each shape the refusal has in
## the sources, each line held to the letter. dd itself says when it
## drops an imaginary part, and nothing otherwise.

CPLX_NOT = ('complex data is not taken, and gbdd type=float would keep '
            'only the real part')
CPLX_USE = (' (for a power spectrum use gbpsd, for a conjugate product '
            'gbcorrelate, each on the real traces)')


def test_dd_complex(build, work):
    rng  = np.random.default_rng(20261205)
    re   = (rng.standard_normal((3, 8)) * 4).astype('=f4')
    im   = (rng.standard_normal((3, 8)) * 4).astype('=f4')
    axes = [rsf.Axis(8, 0.25, 0.0, 'Time', 's'),
            rsf.Axis(3, 1.0, 0.0, None, None)]
    cx   = sl_write_as(work / 'dc_cplx.rsf', re + 1j * im, axes, 'native_complex')
    iv   = sl_write_as(work / 'dc_int.rsf', re, axes, 'native_int')
    dv   = sl_write_as(work / 'dc_double.rsf', re, axes, 'native_double')
    fl   = sl_write_as(work / 'dc_float.rsf', re, axes, 'native_float')
    out  = work / 'dc_out.rsf'

    both = 'float or double data only'
    flt  = 'float data only'
    fft  = ' (inv=y takes a complex spectrum back)'
    band = " (a complex spectrum already has fft1's axis to window)"
    ## the tool, its arguments around the file x, the types it says it
    ## takes, what follows the advice for a complex file and for
    ## another, and the other file (int, or double where int is taken)
    cases = [
        ('math',       lambda x: ['result=abs(input)', x],          both, CPLX_USE, '', iv),
        ('math',       lambda x: ['result=input*y', f'y={x}', fl],
         'y is not float or double data',                                 CPLX_USE, '', iv),
        ('add',        lambda x: [fl, x], 'input 2 is not float data',    CPLX_USE, '', iv),
        ('stack',      lambda x: [x],                               both, '',       '', iv),
        ('clip',       lambda x: ['clip=1', x],                     both, '',       '', iv),
        ('agc',        lambda x: [x],                               both, '',       '', iv),
        ('gain',       lambda x: ['tpow=2', x],                     both, '',       '', iv),
        ('psd',        lambda x: [x],                               both, '',       '', iv),
        ('envelope',   lambda x: [x],                               both, '',       '', iv),
        ('correlate',  lambda x: [fl, x],                           both, '',       '', iv),
        ('scale',      lambda x: ['dscale=2', x],                   both, '',       '', iv),
        ('smooth',     lambda x: ['rect1=3', x],                    both, '',       '', iv),
        ('taper',      lambda x: [x],                               both, '',       '', iv),
        ('eventmask',  lambda x: [x],                               flt,  '',       '', iv),
        ('convolve',   lambda x: [x, fl],                           both, '',       '', iv),
        ('fft1',       lambda x: [x],                               flt,  fft,      fft, iv),
        ('bandpass',   lambda x: ['flo=0.2', x],                    both, band,     band, iv),
        ('headermath', lambda x: ['expr=N+1', x],
         'int or float tables only',                                      '',       '', dv),
        ('pwd',        lambda x: [f'dip={x}', fl],
         'the dip file must be float or double',                          '',       '', iv),
    ]
    for tool, args, takes, more_c, more_o, other in cases:
        tag = f'{tool} ({takes})'
        out.unlink(missing_ok=True)
        p = run(build, tool, *args(cx), '-o', out)
        check(f'{tag}: a complex file is refused with the truth, never "run dd first"',
              p.returncode == 1 and p.stderr == f'{tool}: {takes}; {CPLX_NOT}{more_c}\n'
              and not out.exists(), p.stderr[-400:])
        p = run(build, tool, *args(other), '-o', out)
        check(f'{tag}: a {rsf.RsfFile(other).data_format} file still gets "run dd first"',
              p.returncode == 1 and p.stderr == f'{tool}: {takes}; run dd first{more_o}\n'
              and not out.exists(), p.stderr[-400:])

    ## dd: complex to a real type keeps the real part, as before, and
    ## now says so in one line; no other conversion prints anything
    for fmt in ('native_float', 'native_double', 'native_int', 'native_short',
                'native_uchar', 'xdr_float'):
        how = 'data_format=xdr_float' if fmt == 'xdr_float' else f'type={fmt[7:]}'
        p   = run(build, 'dd', how, cx, out=out)
        check(f'dd {how} on complex data says the imaginary part is dropped, at exit 0',
              p.returncode == 0 and p.stderr == f'dd: complex data written as {fmt} keeps '
              'the real part only; the imaginary part is dropped\n', p.stderr[-400:])
        if fmt in ('native_float', 'native_double', 'xdr_float'):
            check(f'dd {how} on complex data writes the real part, to the bit',
                  p.returncode == 0 and out_format(out) == fmt
                  and np.array_equal(read_output(out), re.astype(rsf.DTYPES[fmt])))
    for src, hows in ((cx, ['type=complex', 'form=native']),
                      (fl, ['type=float', 'type=int', 'type=double', 'type=complex']),
                      (iv, ['type=float', 'type=complex']),
                      (dv, ['type=float', 'type=int'])):
        for how in hows:
            p = run(build, 'dd', how, src, out=out)
            check(f'dd {how} on {rsf.RsfFile(src).data_format} data prints nothing',
                  p.returncode == 0 and p.stderr == '', p.stderr[-400:])
    p = run(build, 'dd', 'type=complex', cx, out=out)
    check('dd type=complex on complex data keeps both parts',
          p.returncode == 0 and np.array_equal(read_output(out), (re + 1j * im).astype('=c8')))


## ---- stack ---------------------------------------------------------

def test_stack(build, work):
    rng = np.random.default_rng(20260906)
    arr = rng.standard_normal((3, 4, 5)).astype('=f4')
    src = work / 'stk_in.rsf'
    write_input(src, arr, [
        rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])

    a = arr.astype('=f8')
    ## rsf axis 2 is numpy axis 1 here; keepdims mirrors the header
    ## keeping the axis at one sample.
    for args, ref in [
        ([],                np.mean(a, axis=1, keepdims=True)),
        (['op=sum'],        np.sum(a, axis=1, keepdims=True)),
        (['op=rms'],        np.sqrt(np.mean(a * a, axis=1, keepdims=True))),
        (['op=min'],        np.min(a, axis=1, keepdims=True)),
        (['op=max'],        np.max(a, axis=1, keepdims=True)),
        (['op=prod'],       np.prod(a, axis=1, keepdims=True)),
        (['axis=1'],        np.mean(a, axis=2, keepdims=True)),
        (['axis=3'],        np.mean(a, axis=0, keepdims=True)),
    ]:
        out = work / 'stk_out.rsf'
        p = run(build, 'stack', *args, src, out=out)
        check(f'stack {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'stack {" ".join(args) or "mean"} matches numpy',
              got.shape == ref.shape and
              np.allclose(got, ref, rtol=1e-6, atol=1e-9),
              f'shape {got.shape} vs {ref.shape}')

    ## the fold-aware stack (the 2026-09-26 review's N11): a dead trace,
    ## a muted stretch, and a sample dead on every trace, against numpy's
    ## masked arrays, where a masked sample is absent by construction
    ## rather than by a count kept in a loop.
    dead = rng.standard_normal((2, 7, 9)).astype('=f4')
    dead[:, 2, :]  = 0.0                    # a dead trace
    dead[:, 4, :3] = 0.0                    # a mute at the top of trace 4
    dead[:, :, 6]  = 0.0                    # a sample no trace carries
    src = work / 'stk_dead.rsf'
    write_input(src, dead, [rsf.Axis(9, 0.004, 0.0, 'Time', 's'),
                            rsf.Axis(7, 1.0, 0.0, None, None),
                            rsf.Axis(2, 1.0, 0.0, None, None)])
    d = dead.astype('=f8')
    m = np.ma.masked_equal(d, 0.0)
    for args, ref in [
        (['count=live'],             m.mean(axis=1, keepdims=True).filled(0.0)),
        (['op=rms', 'count=live'],   np.ma.sqrt((m * m).mean(axis=1, keepdims=True)).filled(0.0)),
        (['op=median'],              np.median(d, axis=1, keepdims=True)),
        (['op=median', 'count=live'], np.ma.median(m, axis=1, keepdims=True).filled(0.0)),
        (['op=median', 'axis=3'],    np.median(d, axis=0, keepdims=True)),
        (['count=all'],              np.mean(d, axis=1, keepdims=True)),
    ]:
        out = work / 'stk_live.rsf'
        p = run(build, 'stack', *args, src, out=out)
        check(f'stack {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'stack {" ".join(args)} matches numpy on dead traces',
              got.shape == ref.shape and
              np.allclose(got, ref, rtol=1e-6, atol=1e-9),
              f'shape {got.shape} vs {ref.shape}; max diff '
              f'{np.max(np.abs(got - ref)) if got.shape == ref.shape else "-"}')
    for args, want in [(['op=sum', 'count=live'], 'count=live changes mean, rms, and median only'),
                       (['count=most'],           'count=most is not one of all or live')]:
        p = run(build, 'stack', *args, src, out=work / 'stk_no.rsf')
        check(f'stack {" ".join(args)} is refused by name',
              p.returncode != 0 and want in p.stderr, p.stderr)

    ## min and max give nan when any sample of the stack is nan,
    ## wherever it falls (issue #154), as numpy's min and max do: a
    ## nan first, last, and in the middle, and a column without one.
    nan = np.array([[np.nan, 1.0, 1.0,  5.0],
                    [0.0,    0.0, np.nan, -2.0],
                    [1.0, np.nan, 3.0,  4.0]], dtype='=f4')
    src = work / 'stk_nan.rsf'
    write_input(src, nan, [rsf.Axis(4, 0.004, 0.0, 'Time', 's'),
                           rsf.Axis(3, 1.0, 0.0, None, None)])
    for op, fn in [('min', np.min), ('max', np.max)]:
        out = work / 'stk_nan_out.rsf'
        p = run(build, 'stack', f'op={op}', src, out=out)
        check(f'stack op={op} on nan runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = fn(nan, axis=0, keepdims=True)
        got = read_output(out)
        check(f'stack op={op} is nan wherever the nan falls, as numpy',
              got.shape == ref.shape and
              np.array_equal(got, ref, equal_nan=True),
              f'{got} vs {ref}')
        check(f'[control] stack op={op} of a column without nan',
              got.shape == ref.shape and got[0, 3] == ref[0, 3],
              f'{got} vs {ref}')

    ## the row names key1..keyN name the rows of axis 1 (issue #155):
    ## a stack along axis 1 leaves no rows and drops them, a stack
    ## along another axis keeps them, and a free key that only starts
    ## with "key" rides along.
    tab = key_table(work / 'stk_tab.rsf')
    for axis, names, ref in [(1, [], tab.mean(axis=1, keepdims=True)),
                             (2, KEY_ROWS, tab.mean(axis=0, keepdims=True))]:
        out = work / 'stk_tab_out.rsf'
        p = run(build, 'stack', f'axis={axis}', work / 'stk_tab.rsf', out=out)
        f = rsf.RsfFile(out) if p.returncode == 0 else None
        got = np.array(f.array) if f else None
        tag = '[control] ' if names else ''
        check(f'{tag}stack axis={axis} on a header table '
              f'{"keeps" if names else "drops"} the row names',
              f is not None and row_names(f.header) == names and
              f.header.get('keyword', '').strip('"') == 'kept' and
              np.allclose(got.reshape(ref.shape), ref),
              f'exit {p.returncode}, {p.stderr}, '
              f'{row_names(f.header) if f else None}')

    ## float64 in, float64 out (issue #195): the accumulators were
    ## double already, and now so are the samples read and written.
    ## min, max and median only move values, so they are held exact;
    ## a dead trace and a muted stretch exercise count=live
    a64 = fine64(rng, (3, 4, 5))
    a64[1, 2, :]  = 0.0
    a64[0, 1, :2] = 0.0
    src8 = work / 'stk_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(5, 0.5, -1.0, 'Time', 's'),
        rsf.Axis(4, 2.0, 10.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    m64 = np.ma.masked_equal(a64, 0.0)
    for args, ref, exact in [
        ([],                       np.mean(a64, axis=1, keepdims=True), False),
        (['op=sum'],               np.sum(a64, axis=1, keepdims=True), False),
        (['op=rms'],               np.sqrt(np.mean(a64 * a64, axis=1, keepdims=True)), False),
        (['op=prod'],              np.prod(a64, axis=1, keepdims=True), False),
        (['op=min'],               np.min(a64, axis=1, keepdims=True), True),
        (['op=max', 'axis=3'],     np.max(a64, axis=0, keepdims=True), True),
        (['op=median'],            np.median(a64, axis=1, keepdims=True), True),
        (['op=median', 'axis=1'],  np.median(a64, axis=2, keepdims=True), True),
        (['count=live'],           m64.mean(axis=1, keepdims=True).filled(0.0), False),
        (['op=median', 'count=live'],
         np.ma.median(m64, axis=1, keepdims=True).filled(0.0), True),
    ]:
        out = work / 'stk_out64.rsf'
        p = run(build, 'stack', *args, src8, out=out)
        label = ' '.join(args) or 'mean'
        check(f'stack {label} on double runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'stack {label} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        ok = got.dtype == np.float64 and got.shape == ref.shape and (
            np.array_equal(got, ref) if exact else
            np.allclose(got, ref, rtol=DTOL, atol=DTOL))
        check(f'stack {label} on double matches numpy float64 '
              f'{"exactly" if exact else f"to {DTOL:g}"}', ok,
              f'max diff {np.max(np.abs(got - ref)) if got.shape == ref.shape else got.shape}')
    out = work / 'stk_out32.rsf'
    p = run(build, 'stack', 'op=median', work / 'stk_in.rsf', out=out)
    check('stack [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)


## ---- spray, rotate, cut, mask, interleave, sort --------------------

def test_structure2(build, work):
    rng = np.random.default_rng(20260907)
    arr = rng.standard_normal((4, 6)).astype('=f4')
    two = rng.standard_normal((4, 6)).astype('=f4')
    axes = [rsf.Axis(6, 0.5, -1.0, 'Time', 's'),
            rsf.Axis(4, 2.0, 10.0, None, None)]
    src = work / 's2_in.rsf'
    write_input(src, arr, axes)
    write_input(work / 's2_two.rsf', two, axes)

    out = work / 's2_out.rsf'

    p = run(build, 'spray', 'axis=2', 'n=3', src, out=out)
    check('spray runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.repeat(arr[:, None, :], 3, axis=1)
        got = read_output(out)
        check('spray equals numpy repeat',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    ## the axes from axis= up move up by one, and epoch<i>, coord<i>
    ## and coord_<name>_axis with them (issue #367).
    e1 = '2017-09-18T00:00:00Z'
    keys = {'epoch1': e1,
            'coord2': coord_file(work / 's2_c2.rsf', [0.0, 1.0, 3.0, 7.0]),
            'coord_lat': coord_file(work / 's2_cl.rsf', [4.0, 5.0, 6.0, 7.0]),
            'coord_lat_axis': '2'}
    ksrc = work / 's2_keys.rsf'
    with rsf.create(ksrc, axes=axes, data_format='native_float',
                    keys=keys) as w:
        w.array[:] = arr
    want_in = bound_keys(rsf.RsfFile(ksrc).header)
    for axis, to in [(1, {1: 2, 2: 3}), (2, {2: 3}), (3, {})]:
        p = run(build, 'spray', f'axis={axis}', 'n=3', ksrc, out=out)
        if p.returncode != 0:
            check(f'spray axis={axis} with epochs runs', False, p.stderr)
            continue
        seen, warned = read_quiet(out)
        t1, c2 = to.get(1, 1), to.get(2, 2)
        check(f'spray axis={axis} moves epoch<i>, coord<i> and '
              f'coord_<name>_axis with their axes',
              bound_keys(rsf.RsfFile(out).header) == moved_keys(want_in, to)
              and not warned and
              seen[0][t1 - 1] == np.datetime64(e1.rstrip('Z'), 'ns') and
              seen[1][c2 - 1] == [0.0, 1.0, 3.0, 7.0] and
              seen[2] == {'lat': (c2, [4.0, 5.0, 6.0, 7.0])},
              f'{bound_keys(rsf.RsfFile(out).header)}, {seen}, {warned}')

    p = run(build, 'rotate', 'rot1=2', 'rot2=-1', src, out=out)
    check('rotate runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.roll(np.roll(arr, 2, axis=1), -1, axis=0)
        got = read_output(out)
        check('rotate equals numpy roll',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    p = run(build, 'cut', 'f1=1', 'n1=2', 'j1=2', 'f2=1', 'n2=2',
            src, out=out)
    check('cut runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = arr.copy()
        ref[1:3, 1:4:2] = 0
        got = read_output(out)
        check('cut equals its numpy erasure',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    p = run(build, 'mask', 'min=-0.5', 'max=0.75', src, out=out)
    check('mask runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = ((arr >= np.float32(-0.5)) &
               (arr <= np.float32(0.75))).astype('=i4')
        got = read_output(out)
        check('mask equals its numpy comparison',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    p = run(build, 'interleave', 'axis=2', src, work / 's2_two.rsf',
            '-o', out)
    check('interleave runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.stack([arr, two], axis=1).reshape(8, 6)
        got = read_output(out)
        check('interleave equals numpy stack',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'shape {got.shape} vs {ref.shape}')

    for args, ref in [
        ([],                np.sort(np.abs(arr.ravel()))[::-1]),
        (['order=asc'],     np.sort(np.abs(arr.ravel()))),
        (['order=asc', 'absolute=n'], np.sort(arr.ravel())),
    ]:
        p = run(build, 'sort', *args, src, out=out)
        check(f'sort {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out).ravel()
        check(f'sort {" ".join(args) or "desc"} equals numpy sort',
              np.array_equal(got, ref), 'order differs')

    ## float64 in, float64 out, sorted at its own precision: values
    ## 1e-12 apart, which float32 would make ties, keep their order
    a64 = fine64(np.random.default_rng(20261205), (4, 6))
    a64[0, :3] = [0.3 + 1e-12, -0.3, 0.3 - 1e-12]
    src8 = work / 's2_in64.rsf'
    write_double(src8, a64, [rsf.Axis(6, 1.0, 0.0, None, None),
                             rsf.Axis(4, 1.0, 0.0, None, None)])
    for args, ref in [
        ([],                np.sort(np.abs(a64.ravel()))[::-1]),
        (['order=asc', 'absolute=n'], np.sort(a64.ravel())),
    ]:
        o8 = work / 's2_out64.rsf'
        p = run(build, 'sort', *args, src8, out=o8)
        check(f'sort {" ".join(args) or "desc"} on double runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(o8).ravel()
        check(f'sort {" ".join(args) or "desc"} on double writes '
              'native_double', out_format(o8) == 'native_double',
              out_format(o8))
        check(f'sort {" ".join(args) or "desc"} on double equals numpy '
              'sort in float64, exactly',
              got.dtype == np.float64 and np.array_equal(got, ref),
              'order differs')


## ---- noise ---------------------------------------------------------
## an rng cannot match a second implementation value for value, so
## the reference is statistical: with 100k draws the sample mean and
## variance sit within five standard errors of the request, bounds
## that are mathematics, not another generator's output. structure
## is exact: same seed same bytes, and adding then subtracting the
## input equals replacing.

def test_noise(build, work):
    zeros = np.zeros((1, 100000), dtype='=f4')
    src   = work / 'nz_in.rsf'
    write_input(src, zeros, [
        rsf.Axis(100000, 1.0, 0.0, None, None),
        rsf.Axis(1, 1.0, 0.0, None, None)])

    out = work / 'nz_out.rsf'
    p = run(build, 'noise', 'seed=11', 'rep=y', 'var=4', 'mean=10',
            src, out=out)
    check('noise normal runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        v = read_output(out).astype('=f8').ravel()
        n = v.size
        se_mean = 2.0 / np.sqrt(n)
        se_var  = 4.0 * np.sqrt(2.0 / n)
        check('noise normal mean within five standard errors',
              abs(np.mean(v) - 10.0) < 5 * se_mean,
              f'mean {np.mean(v)}')
        check('noise normal variance within five standard errors',
              abs(np.var(v) - 4.0) < 5 * se_var,
              f'var {np.var(v)}')

    p = run(build, 'noise', 'seed=11', 'rep=y', 'type=uniform',
            'range=0.5', src, out=out)
    check('noise uniform runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        v = read_output(out).astype('=f8').ravel()
        check('noise uniform stays inside its range',
              np.max(np.abs(v)) <= 0.5, f'max {np.max(np.abs(v))}')
        check('noise uniform variance within five standard errors',
              abs(np.var(v) - 1.0 / 12.0) < 5 * (1.0 / 12.0) *
              np.sqrt(2.0 / v.size),
              f'var {np.var(v)}')

    ## determinism and the add-vs-replace identity.
    rng = np.random.default_rng(20260908)
    arr = rng.standard_normal((1, 5000)).astype('=f4')
    src2 = work / 'nz_in2.rsf'
    write_input(src2, arr, [
        rsf.Axis(5000, 1.0, 0.0, None, None),
        rsf.Axis(1, 1.0, 0.0, None, None)])
    o1 = work / 'nz_o1.rsf'
    o2 = work / 'nz_o2.rsf'
    o3 = work / 'nz_o3.rsf'
    run(build, 'noise', 'seed=5', src2, out=o1)
    run(build, 'noise', 'seed=5', src2, out=o2)
    run(build, 'noise', 'seed=5', 'rep=y', src2, out=o3)
    added    = read_output(o1)
    again    = read_output(o2)
    replaced = read_output(o3)
    check('noise repeats under one seed', np.array_equal(added, again))
    check('noise added is input plus replaced',
          np.allclose(added, arr.astype('=f8') + replaced,
                      rtol=1e-5, atol=1e-6),
          'identity broken')

    ## float64 in, float64 out: the draws are double already. one seed
    ## gives one sequence, so the double run's noise narrowed to float
    ## is the float run's to the bit, and the add-vs-replace identity
    ## holds to double tolerance
    a64  = fine64(rng, (1, 5000))
    src8 = work / 'nz_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(5000, 1.0, 0.0, None, None),
        rsf.Axis(1, 1.0, 0.0, None, None)])
    o4 = work / 'nz_o4.rsf'
    o5 = work / 'nz_o5.rsf'
    p4 = run(build, 'noise', 'seed=5', src8, out=o4)
    p5 = run(build, 'noise', 'seed=5', 'rep=y', src8, out=o5)
    check('noise on double runs', p4.returncode == 0 and p5.returncode == 0,
          p4.stderr + p5.stderr)
    if p4.returncode == 0 and p5.returncode == 0:
        add64 = read_output(o4)
        rep64 = read_output(o5)
        check('noise on double writes native_double',
              out_format(o4) == 'native_double' and
              out_format(o5) == 'native_double',
              f'{out_format(o4)} {out_format(o5)}')
        check('noise on double draws the float run\'s noise, unnarrowed',
              rep64.dtype == np.float64 and
              np.array_equal(rep64.astype('=f4'), replaced) and
              np.mean(rep64 != rep64.astype('=f4').astype('=f8')) > 0.99)
        check(f'noise on double added is input plus replaced to {DTOL:g}',
              np.allclose(add64, a64 + rep64, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(add64 - (a64 + rep64)))}')


## ---- headermath ----------------------------------------------------

def test_headermath(build, work):
    rng  = np.random.default_rng(20260909)
    tbl  = rng.integers(-500, 500, size=(40, 3)).astype('=i4')
    src  = work / 'hm_in.rsf'
    with rsf.create(src, axes=[
            rsf.Axis(3, 1.0, 0.0, None, None),
            rsf.Axis(40, 1.0, 0.0, None, None)],
            data_format='native_int',
            keys={'key1': 'tracl', 'key2': 'offset',
                  'key3': 'depth'}) as w:
        w.array[:] = tbl

    t = tbl.astype('=f8')
    for expr, ref in [
        ('offset/2 - depth', t[:, 1] / 2 - t[:, 2]),
        ('N*10 + tracl',     10.0 * np.arange(40) + t[:, 0]),
        ('abs(offset)^0.5',  np.abs(t[:, 1]) ** 0.5),
    ]:
        out = work / 'hm_out.rsf'
        p = run(build, 'headermath', f'expr={expr}', src, out=out)
        check(f'headermath {expr} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out).ravel()
        check(f'headermath {expr} matches numpy',
              got.shape == ref.shape and
              np.allclose(got, ref, rtol=1e-6, atol=1e-7),
              f'shape {got.shape} vs {ref.shape}')



## ---- fft1 ----------------------------------------------------------
## the first complex producer, against numpy.fft: the same sign
## convention and the same three normalisations, on random traces at
## a length only a second implementation can check. the tool works in
## double and stores float32, so rtol 1e-6 of the largest bin.

def close(got, ref, tol=1e-6):
    scale = float(np.max(np.abs(ref))) or 1.0
    return float(np.max(np.abs(got - ref))) <= tol * scale


def test_fft1(build, work):
    rng = np.random.default_rng(20260904)
    n1, n2, n3 = 64, 4, 3
    arr = rng.standard_normal((n3, n2, n1)).astype('=f4')
    src = work / 'fft_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n1, 0.004, 0.5, 'Time', 's'),
        rsf.Axis(n2, 10.0, 100.0, 'Offset', 'm'),
        rsf.Axis(n3, 1.0, 0.0, None, None)])

    ## forward, unscaled: numpy's rfft of the float64 promotion.
    out = work / 'fft_out.rsf'
    p = run(build, 'fft1', src, out=out)
    check('fft1 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f   = rsf.RsfFile(out)
    got = np.array(f.array)
    ref = np.fft.rfft(arr.astype('=f8'), axis=-1)
    check('fft1 output is complex64 of shape n1/2+1',
          got.dtype == np.dtype('=c8') and got.shape == (n3, n2, n1 // 2 + 1),
          f'{got.dtype} {got.shape}')
    check('fft1 equals numpy rfft', close(got, ref),
          f'max err {np.max(np.abs(got - ref))}')
    ax = f.axes[0]
    check('fft1 frequency axis is 0, 1/(n d), Frequency, Hz',
          ax.n == n1 // 2 + 1 and ax.o == 0.0 and ax.d == 1.0 / (n1 * 0.004)
          and ax.label == 'Frequency' and ax.unit == 'Hz', repr(ax))
    check('fft1 leaves axis 2 alone',
          f.axes[1].n == n2 and f.axes[1].d == 10.0 and f.axes[1].o == 100.0
          and f.axes[1].unit == 'm', repr(f.axes[1]))

    ## the inverse gives back the traces and the axis, bit for bit on
    ## the axis and to float32 rounding on the samples.
    back = work / 'fft_back.rsf'
    p = run(build, 'fft1', 'inv=y', out, out=back)
    check('fft1 inverse runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        g = rsf.RsfFile(back)
        check('fft1 round trip returns the traces',
              close(np.array(g.array), arr.astype('=f8')))
        ax = g.axes[0]
        check('fft1 round trip returns the time axis as typed',
              ax.n == n1 and ax.d == 0.004 and ax.o == 0.5
              and ax.label == 'Time' and ax.unit == 's', repr(ax))
        check('fft1 inverse leaves no fft1_ keys',
              not any(k.startswith('fft1_') for k in g.header),
              str([k for k in g.header if k.startswith('fft1_')]))

    ## the two other normalisations, and padding, each a numpy call.
    for norm in ('ortho', 'forward'):
        o = work / f'fft_{norm}.rsf'
        p = run(build, 'fft1', f'norm={norm}', src, out=o)
        check(f'fft1 norm={norm} runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            ref = np.fft.rfft(arr.astype('=f8'), axis=-1, norm=norm)
            check(f'fft1 norm={norm} equals numpy',
                  close(read_output(o), ref))
        b = work / f'fft_{norm}_back.rsf'
        p = run(build, 'fft1', 'inv=y', f'norm={norm}', o, out=b)
        if p.returncode == 0:
            check(f'fft1 norm={norm} round trip is the identity',
                  close(read_output(b), arr.astype('=f8')))

    o = work / 'fft_pad.rsf'
    p = run(build, 'fft1', 'n1=100', src, out=o)
    check('fft1 n1=100 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        f = rsf.RsfFile(o)
        ref = np.fft.rfft(arr.astype('=f8'), n=100, axis=-1)
        check('fft1 n1=100 equals numpy rfft with n=100',
              close(np.array(f.array), ref))
        check('fft1 n1=100 derives its axis from the padded length',
              f.axes[0].n == 51 and f.axes[0].d == 1.0 / (100 * 0.004),
              repr(f.axes[0]))
        b = work / 'fft_pad_back.rsf'
        p = run(build, 'fft1', 'inv=y', o, out=b)
        if p.returncode == 0:
            g = np.array(rsf.RsfFile(b).array)
            check('fft1 padded round trip returns the padded traces',
                  g.shape[-1] == 100 and close(g[..., :n1], arr.astype('=f8'))
                  and np.max(np.abs(g[..., n1:])) <= 1e-6 * np.max(np.abs(arr)))

    ## an odd length: the parity rides in the header.
    odd = work / 'fft_odd.rsf'
    write_input(odd, arr[..., :63], [
        rsf.Axis(63, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(n2, 10.0, 100.0, 'Offset', 'm'),
        rsf.Axis(n3, 1.0, 0.0, None, None)])
    o = work / 'fft_odd_out.rsf'
    b = work / 'fft_odd_back.rsf'
    p = run(build, 'fft1', odd, out=o)
    q = run(build, 'fft1', 'inv=y', o, out=b)
    check('fft1 odd length round trips through the recorded length',
          p.returncode == 0 and q.returncode == 0
          and close(read_output(b), arr[..., :63].astype('=f8')),
          p.stderr + q.stderr)
    if p.returncode == 0:
        ref = np.fft.rfft(arr[..., :63].astype('=f8'), axis=-1)
        check('fft1 odd length equals numpy', close(read_output(o), ref))



## ---- fft3 ----------------------------------------------------------
## the complex transform along a chosen axis against numpy.fft.fft
## with fftshift, on random complex data: the sign, the centring,
## the three norms, padding, and an axis other than the second.

def test_fft3(build, work):
    rng = np.random.default_rng(20260905)
    n1, n2, n3 = 5, 32, 3
    arr = (rng.standard_normal((n3, n2, n1)) +
           1j * rng.standard_normal((n3, n2, n1))).astype('=c8')
    src = work / 'fft3_in.rsf'
    with rsf.create(src, axes=[
            rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(n2, 12.5, 100.0, 'Offset', 'm'),
            rsf.Axis(n3, 1.0, 0.0, None, None)],
            data_format='native_complex') as w:
        w.array[:] = arr
    x = arr.astype('=c16')

    out = work / 'fft3_out.rsf'
    p = run(build, 'fft3', src, out=out)
    check('fft3 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f   = rsf.RsfFile(out)
    got = np.array(f.array)
    ref = np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)
    check('fft3 equals numpy fft with fftshift along axis 2',
          got.dtype == np.dtype('=c8') and got.shape == x.shape and close(got, ref),
          f'{got.shape} max err {np.max(np.abs(got - ref))}')
    ax = f.axes[1]
    check('fft3 wavenumber axis is -n/2 df, 1/(n d), Wavenumber, 1/m',
          ax.n == n2 and ax.d == 1.0 / (n2 * 12.5) and ax.o == -(n2 // 2) / (n2 * 12.5)
          and ax.label == 'Wavenumber' and ax.unit == '1/m', repr(ax))
    check('fft3 leaves axis 1 alone',
          f.axes[0].n == n1 and f.axes[0].d == 0.004 and f.axes[0].unit == 's',
          repr(f.axes[0]))

    back = work / 'fft3_back.rsf'
    p = run(build, 'fft3', 'inv=y', out, out=back)
    check('fft3 inverse runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        g = rsf.RsfFile(back)
        check('fft3 round trip returns the data', close(np.array(g.array), x))
        ax = g.axes[1]
        check('fft3 round trip returns the axis as typed',
              ax.n == n2 and ax.d == 12.5 and ax.o == 100.0
              and ax.label == 'Offset' and ax.unit == 'm', repr(ax))
        check('fft3 inverse leaves no fft3_ keys',
              not any(k.startswith('fft3_') for k in g.header))

    o = work / 'fft3_noshift.rsf'
    p = run(build, 'fft3', 'shift=n', src, out=o)
    if p.returncode == 0:
        check('fft3 shift=n is numpy fft unshifted, o=0',
              close(read_output(o), np.fft.fft(x, axis=1))
              and rsf.RsfFile(o).axes[1].o == 0.0)
        b = work / 'fft3_noshift_back.rsf'
        q = run(build, 'fft3', 'inv=y', o, out=b)
        check('fft3 shift=n round trips through the recorded choice',
              q.returncode == 0 and close(read_output(b), x), q.stderr)

    for norm in ('ortho', 'forward'):
        o = work / f'fft3_{norm}.rsf'
        p = run(build, 'fft3', f'norm={norm}', src, out=o)
        if p.returncode == 0:
            ref = np.fft.fftshift(np.fft.fft(x, axis=1, norm=norm), axes=1)
            check(f'fft3 norm={norm} equals numpy', close(read_output(o), ref))
            b = work / f'fft3_{norm}_back.rsf'
            q = run(build, 'fft3', 'inv=y', f'norm={norm}', o, out=b)
            check(f'fft3 norm={norm} round trip is the identity',
                  q.returncode == 0 and close(read_output(b), x), q.stderr)

    o = work / 'fft3_pad.rsf'
    p = run(build, 'fft3', 'n=45', src, out=o)
    check('fft3 n=45 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.fft.fftshift(np.fft.fft(x, n=45, axis=1), axes=1)
        f = rsf.RsfFile(o)
        check('fft3 n=45 equals numpy fft with n=45, an odd centring',
              close(np.array(f.array), ref))
        ## the origin is snapped to 15 digits, so the comparison is too
        check('fft3 n=45 axis follows the padded length',
              f.axes[1].n == 45 and abs(f.axes[1].o + 22 / (45 * 12.5)) < 1e-12,
              repr(f.axes[1]))

    for axis, npax in ((1, 0), (3, 2)):
        o = work / f'fft3_axis{axis}.rsf'
        p = run(build, 'fft3', f'axis={axis}', src, out=o)
        check(f'fft3 axis={axis} runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            ## numpy's axis 0 is our axis 3 and its axis 2 our axis 1
            npaxis = {1: 2, 3: 0}[axis]
            ref = np.fft.fftshift(np.fft.fft(x, axis=npaxis), axes=npaxis)
            check(f'fft3 axis={axis} equals numpy along that axis',
                  close(read_output(o), ref))
            b = work / f'fft3_axis{axis}_back.rsf'
            q = run(build, 'fft3', 'inv=y', f'axis={axis}', o, out=b)
            check(f'fft3 axis={axis} round trips',
                  q.returncode == 0 and close(read_output(b), x), q.stderr)
    f = rsf.RsfFile(work / 'fft3_axis1.rsf')
    check('fft3 on the time axis is Frequency in Hz',
          f.axes[0].label == 'Frequency' and f.axes[0].unit == 'Hz', repr(f.axes[0]))


## ---- taper ---------------------------------------------------------
## the multiplicative window against its numpy construction, on every
## type and end combination, including a full-length overlap.

def taper_window(n, L, typ, beg, end):
    w = np.ones(n, dtype='=f8')
    if L:
        u    = np.arange(1, L + 1) / (L + 1)
        ramp = u if typ == 'linear' else np.sin(np.pi * u / 2.0) ** 2
        if beg:
            w[:L] *= ramp
        if end:
            w[n - L:] *= ramp[::-1]
    return w


def test_taper(build, work):
    rng = np.random.default_rng(20260905)
    arr = rng.standard_normal((4, 9)).astype('=f4')
    src = work / 'tap_in.rsf'
    write_input(src, arr, [
        rsf.Axis(9, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for args, l1, l2, typ, beg, end in [
        (['len1=3'],                3, 0, 'hann',   True,  True),
        (['len1=4', 'type=linear'], 4, 0, 'linear', True,  True),
        (['len1=2', 'len2=2'],      2, 2, 'hann',   True,  True),
        (['len1=9'],                9, 0, 'hann',   True,  True),
        (['len1=3', 'beg=n'],       3, 0, 'hann',   False, True),
        (['len1=3', 'end=n'],       3, 0, 'hann',   True,  False),
    ]:
        out = work / 'tap_out.rsf'
        p = run(build, 'taper', *args, src, out=out)
        check(f'taper {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = arr.astype('=f8') \
            * taper_window(9, l1, typ, beg, end)[None, :] \
            * taper_window(4, l2, typ, beg, end)[:, None]
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'taper {" ".join(args)} matches numpy', ok, detail)

    ## independent of the loop above (the 2026-09-26 review's F01): the
    ## stated window evaluated from the index alone at every sample of a
    ## trace of ones, u = (i + 1)/(L + 1) and sin^2(pi u/2) or u, each end
    ## on its own, L up to the trace's length
    ones = np.ones((1, 9), dtype='=f4')
    srco = work / 'tp_ones.rsf'
    write_input(srco, ones, [rsf.Axis(9, 1.0, 0.0, None, None),
                             rsf.Axis(1, 1.0, 0.0, None, None)])
    out = work / 'tp_ones_out.rsf'
    worst, bad = 0.0, []
    for L in (1, 3, 5, 8, 9):
        u = np.arange(1, L + 1) / (L + 1)
        for typ in ('hann', 'linear'):
            ramp = u if typ == 'linear' else np.sin(np.pi * u / 2) ** 2
            for beg, end in ((True, True), (True, False), (False, True)):
                w = np.ones(9)
                if beg:
                    w[:L] *= ramp
                if end:
                    w[9 - L:] *= ramp[::-1]
                p = run(build, 'taper', f'len1={L}', f'type={typ}',
                        f'beg={"y" if beg else "n"}', f'end={"y" if end else "n"}',
                        srco, out=out)
                if p.returncode != 0:
                    bad.append(f'L={L} {typ} {beg} {end}: {p.stderr.strip()}')
                    continue
                worst = max(worst, float(np.abs(read_output(out).reshape(-1) - w).max()))
    check('taper F01 matches the analytic window at every sample, 30 cases',
          not bad and worst < 1e-6, f'{bad[:2]} max diff {worst:.2e}')
    p = run(build, 'taper', 'len1=10', srco, out=out)
    check('taper F01 refuses len1= past the trace', p.returncode != 0)

    ## float64 in, float64 out (issue #195): a double input is held and
    ## tapered in double, where a float one is narrowed after each axis;
    ## a corner of two tapered axes and the overlap of a full-length
    ## taper are multiplied twice, so they fail the check if a product
    ## is narrowed between
    a64  = fine64(rng, (3, 4, 9))
    src8 = work / 'tap_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(9, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    out8 = work / 'tap_out64.rsf'
    for args, l1, l2, l3, typ, beg, end in [
        (['len1=3'],                      3, 0, 0, 'hann',   True,  True),
        (['len1=4', 'type=linear'],       4, 0, 0, 'linear', True,  True),
        (['len1=2', 'len2=2', 'len3=1'],  2, 2, 1, 'hann',   True,  True),
        (['len1=9', 'len2=4'],            9, 4, 0, 'hann',   True,  True),
        (['len1=3', 'len3=3', 'beg=n'],   3, 0, 3, 'hann',   False, True),
    ]:
        p = run(build, 'taper', *args, src8, out=out8)
        check(f'taper {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = a64 \
            * taper_window(9, l1, typ, beg, end)[None, None, :] \
            * taper_window(4, l2, typ, beg, end)[None, :, None] \
            * taper_window(3, l3, typ, beg, end)[:, None, None]
        got = read_output(out8)
        check(f'taper {" ".join(args)} on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'taper {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref)) if got.shape == ref.shape else got.shape}')
    p = run(build, 'taper', 'len1=3', 'len2=2', src, out=out8)
    check('taper [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)


## ---- agc -----------------------------------------------------------
## the sliding rms against a numpy construction from prefix sums,
## with the same clipped window at the edges.

def box_sums(v, r, axis):
    n   = v.shape[axis]
    v   = np.moveaxis(v, axis, -1)
    pfx = np.concatenate(
        [np.zeros(v.shape[:-1] + (1,)), np.cumsum(v, axis=-1)], axis=-1)
    i   = np.arange(n)
    lo  = np.maximum(i - r + 1, 0)
    hi  = np.minimum(i + r - 1, n - 1)
    out = pfx[..., hi + 1] - pfx[..., lo]
    return np.moveaxis(out, -1, axis)


def agc_ref(arr, rects, level=1.0):
    ss  = arr.astype('=f8') ** 2
    cnt = np.ones_like(ss)
    for axis, r in rects:
        if r > 1:
            ss  = box_sums(ss, r, axis)
            cnt = box_sums(cnt, r, axis)
    rms = np.sqrt(np.divide(ss, cnt, out=np.ones_like(ss), where=ss > 0))
    return np.where(ss > 0, arr * level / rms, 0.0)


def test_agc(build, work):
    rng = np.random.default_rng(20260906)
    arr = rng.standard_normal((5, 40)).astype('=f4')
    arr[2, 10:20] = 0.0                       # a silent stretch
    src = work / 'agc_in.rsf'
    write_input(src, arr, [
        rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])

    for args, rects, level in [
        (['rect1=5'],                    [(-1, 5)],          1.0),
        (['rect1=20'],                   [(-1, 20)],         1.0),
        (['rect1=4', 'rect2=2'],         [(-1, 4), (0, 2)],  1.0),
        (['rect1=5', 'level=2.5'],       [(-1, 5)],          2.5),
    ]:
        out = work / 'agc_out.rsf'
        p = run(build, 'agc', *args, src, out=out)
        check(f'agc {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = agc_ref(arr, rects, level)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'agc {" ".join(args)} matches numpy', ok, detail)

    ## float64 in, float64 out: the box sums were double already, and
    ## now so are the samples, both on axis 1 alone and with a window
    ## on axis 2 (the sliding path)
    a64 = fine64(rng, (5, 40))
    a64[2, 10:20] = 0.0
    src8 = work / 'agc_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    for args, rects, level in [
        (['rect1=5', 'level=2.5'],       [(-1, 5)],          2.5),
        (['rect1=4', 'rect2=2'],         [(-1, 4), (0, 2)],  1.0),
    ]:
        out = work / 'agc_out64.rsf'
        p = run(build, 'agc', *args, src8, out=out)
        check(f'agc {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = agc_ref(a64, rects, level)
        got = read_output(out)
        check(f'agc {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'agc {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')

    ## independent of the prefix sums above (the 2026-09-26 review's F04):
    ## a step of 2 after five zeros under rect1=3, by hand as the
    ## description reads, each sample over the rms of the samples present
    ## within two of it; all zeros stay zero; a window past the trace refuses
    step = np.zeros((1, 10), dtype='=f4')
    step[0, 5:] = 2.0
    srcs = work / 'agc_step.rsf'
    write_input(srcs, step, [rsf.Axis(10, 1.0, 0.0, None, None),
                             rsf.Axis(1, 1.0, 0.0, None, None)])
    hand = []
    for i in range(10):
        lo, hi = max(0, i - 2), min(9, i + 2)
        ss = float((step[0, lo:hi + 1].astype('=f8') ** 2).sum())
        hand.append(0.0 if ss == 0 else step[0, i] / np.sqrt(ss / (hi - lo + 1)))
    out = work / 'agc_step_out.rsf'
    p = run(build, 'agc', 'rect1=3', srcs, out=out)
    check('agc rect1=3 F04 on a step is the hand rms',
          p.returncode == 0 and np.abs(read_output(out).reshape(-1) - hand).max() < 1e-6,
          p.stderr if p.returncode else f'{read_output(out).reshape(-1)} vs {np.round(hand, 4)}')
    write_input(srcs, np.zeros((1, 10), dtype='=f4'),
                [rsf.Axis(10, 1.0, 0.0, None, None), rsf.Axis(1, 1.0, 0.0, None, None)])
    p = run(build, 'agc', 'rect1=3', srcs, out=out)
    check('agc F04 leaves an all-zero trace zero',
          p.returncode == 0 and np.all(read_output(out) == 0.0), p.stderr)
    p = run(build, 'agc', 'rect1=6', srcs, out=out)
    check('agc F04 refuses a window of 11 on 10 samples', p.returncode != 0)


## ---- gain ----------------------------------------------------------
## the programmed gain against its numpy one-liner, including the
## zeroing of nonpositive t and the sign-kept amplitude power.

def gain_ref(arr, t, tpow=0.0, epow=0.0, gpow=1.0):
    fac = np.exp(epow * t)
    if tpow != 0.0:
        fac = fac * np.where(t > 0, np.power(t, tpow, out=np.zeros_like(t),
                                              where=t > 0), 0.0)
    v = arr.astype('=f8') * fac
    if gpow != 1.0:
        v = np.sign(v) * np.abs(v) ** gpow
    return v


def test_gain(build, work):
    rng = np.random.default_rng(20260907)
    arr = rng.standard_normal((4, 30)).astype('=f4')
    src = work / 'gain_in.rsf'
    write_input(src, arr, [
        rsf.Axis(30, 0.004, -0.02, 'Time', 's'),   # t crosses zero
        rsf.Axis(4, 0.1, 0.0, None, None)])
    t = -0.02 + 0.004 * np.arange(30)

    for args, kw in [
        (['tpow=2'],              dict(tpow=2.0)),
        (['tpow=1.5', 'epow=3'],  dict(tpow=1.5, epow=3.0)),
        (['gpow=0.5'],            dict(gpow=0.5)),
        (['tpow=2', 'gpow=2'],    dict(tpow=2.0, gpow=2.0)),
        (['epow=-4'],             dict(epow=-4.0)),
    ]:
        out = work / 'gain_out.rsf'
        p = run(build, 'gain', *args, src, out=out)
        check(f'gain {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = gain_ref(arr, t, **kw)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'gain {" ".join(args)} matches numpy', ok, detail)

    ## float64 in, float64 out: the gain is double already, and now so
    ## are the samples it reads and writes
    a64  = fine64(rng, (4, 30))
    src8 = work / 'gain_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(30, 0.004, -0.02, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    for args, kw in [
        (['tpow=1.5', 'epow=3'],  dict(tpow=1.5, epow=3.0)),
        (['tpow=2', 'gpow=0.5'],  dict(tpow=2.0, gpow=0.5)),
    ]:
        out = work / 'gain_out64.rsf'
        p = run(build, 'gain', *args, src8, out=out)
        check(f'gain {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = gain_ref(a64, t, **kw)
        got = read_output(out)
        check(f'gain {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'gain {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- clip ----------------------------------------------------------
## both grammars against numpy.clip, exact: clipping moves values
## without arithmetic.

def test_clip(build, work):
    rng = np.random.default_rng(20260908)
    arr = (3.0 * rng.standard_normal((4, 50))).astype('=f4')
    src = work / 'clip_in.rsf'
    write_input(src, arr, [
        rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for args, lo, hi in [
        (['clip=1.5'],                -1.5,    1.5),
        (['lower=-0.5', 'upper=2'],   -0.5,    2.0),
        (['upper=0'],                 None,    0.0),
        (['lower=1'],                 1.0,     None),
    ]:
        out = work / 'clip_out.rsf'
        p = run(build, 'clip', *args, src, out=out)
        check(f'clip {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = np.clip(arr, np.float32(lo) if lo is not None else None,
                      np.float32(hi) if hi is not None else None)
        got = read_output(out)
        check(f'clip {" ".join(args)} equals numpy.clip',
              got.shape == ref.shape and np.array_equal(got, ref))

    ## float64 in, float64 out, clipped at the bounds as given: a
    ## bound float32 cannot hold (0.1) is met exactly
    a64  = 3.0 * fine64(rng, (4, 50))
    src8 = work / 'clip_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    for args, lo, hi in [
        (['clip=0.1'],                 -0.1,    0.1),
        (['lower=-0.3', 'upper=1.7'],  -0.3,    1.7),
        (['upper=0.1'],                None,    0.1),
    ]:
        out = work / 'clip_out64.rsf'
        p = run(build, 'clip', *args, src8, out=out)
        check(f'clip {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = np.clip(a64, lo, hi)
        got = read_output(out)
        check(f'clip {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'clip {" ".join(args)} on double equals numpy.clip in '
              'float64, exactly',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.array_equal(got, ref))


## ---- threshold -----------------------------------------------------
## both modes against their numpy one-liners; hard moves no value,
## so its comparison is exact.

def test_threshold(build, work):
    rng = np.random.default_rng(20260909)
    arr = rng.standard_normal((4, 50)).astype('=f4')
    arr[0, 0] = 0.75                          # exactly at the threshold
    src = work / 'thr_in.rsf'
    write_input(src, arr, [
        rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    thr = np.float32(0.75)

    out = work / 'thr_out.rsf'
    p = run(build, 'threshold', 'value=0.75', src, out=out)
    check('threshold mode=hard runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.where(np.abs(arr) < thr, np.float32(0), arr)
        got = read_output(out)
        check('threshold mode=hard equals numpy',
              got.shape == ref.shape and np.array_equal(got, ref))

    p = run(build, 'threshold', 'value=0.75', 'mode=soft', src, out=out)
    check('threshold mode=soft runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.sign(arr) * np.maximum(np.abs(arr) - thr, np.float32(0))
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        check('threshold mode=soft matches numpy', ok)

    ## float64 in, float64 out, held to the threshold as given: 0.1
    ## is not a float32, and values 1e-12 either side of it fall on
    ## their own side
    a64 = fine64(rng, (4, 50))
    a64[0, :4] = [0.1, 0.1 - 1e-12, -0.1 - 1e-12, 0.1 + 1e-12]
    src8 = work / 'thr_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    for mode, ref in [
        ('hard', np.where(np.abs(a64) < 0.1, 0.0, a64)),
        ('soft', np.sign(a64) * np.maximum(np.abs(a64) - 0.1, 0.0)),
    ]:
        p = run(build, 'threshold', 'value=0.1', f'mode={mode}', src8,
                out=out)
        check(f'threshold mode={mode} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'threshold mode={mode} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'threshold mode={mode} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL) and
              (got[0, 1] == 0.0) and (got[0, 2] != 0.0),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- cut -----------------------------------------------------------
## the complement of window against numpy's slice assignment, exact:
## cut moves no value, it zeroes some, on float and on double.

def test_cut(build, work):
    rng  = np.random.default_rng(20261204)
    axes = [rsf.Axis(12, 0.5, -1.0, 'Time', 's'),
            rsf.Axis(5, 2.0, 10.0, None, None),
            rsf.Axis(3, 1.0, 0.0, None, None)]
    args = ['f1=2', 'j1=3', 'n1=3', 'f2=1', 'n2=3', 'f3=1']
    arr  = rng.standard_normal((3, 5, 12)).astype('=f4')
    a64  = fine64(rng, (3, 5, 12))
    out  = work / 'cut_out.rsf'
    for name, data, fmt in [('float', arr, 'native_float'),
                            ('double', a64, 'native_double')]:
        src = work / f'cut_in_{name}.rsf'
        if fmt == 'native_float':
            write_input(src, data, axes)
        else:
            write_double(src, data, axes)
        p = run(build, 'cut', *args, src, out=out)
        tag = '[control] ' if name == 'float' else ''
        check(f'cut {tag}on {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = data.copy()
        ref[1:, 1:4, 2:2 + 3 * 3:3] = 0
        got = read_output(out)
        check(f'cut {tag}on {name} writes {fmt}', out_format(out) == fmt,
              out_format(out))
        check(f'cut {tag}on {name} equals numpy slice assignment, exactly',
              got.dtype == data.dtype and got.shape == ref.shape and
              np.array_equal(got, ref))


## ---- mask ----------------------------------------------------------
## the int mask against numpy's comparison, exact. a double input is
## compared at its own precision: values a float32 could not tell
## apart from a bound fall on the side they are on.

def test_mask(build, work):
    rng  = np.random.default_rng(20261203)
    axes = [rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(3, 0.1, 0.0, None, None)]
    arr  = rng.standard_normal((3, 40)).astype('=f4')
    src  = work / 'mask_in.rsf'
    write_input(src, arr, axes)
    out  = work / 'mask_out.rsf'
    p = run(build, 'mask', 'min=-0.5', 'max=0.25', src, out=out)
    check('mask [control] float runs and writes native_int',
          p.returncode == 0 and out_format(out) == 'native_int', p.stderr)
    if p.returncode == 0:
        a   = arr.astype('=f8')
        ref = ((a >= -0.5) & (a <= 0.25)).astype('=i4')
        check('mask [control] float equals numpy',
              np.array_equal(read_output(out), ref))

    a64 = fine64(rng, (3, 40))
    a64[0, :6] = [0.25 - 1e-12, 0.25, 0.25 + 1e-12,
                  -0.5 - 1e-12, -0.5, -0.5 + 1e-12]
    src8 = work / 'mask_in64.rsf'
    write_double(src8, a64, axes)
    p = run(build, 'mask', 'min=-0.5', 'max=0.25', src8, out=out)
    check('mask on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = ((a64 >= -0.5) & (a64 <= 0.25)).astype('=i4')
        got = read_output(out)
        check('mask on double writes native_int, its own output type',
              out_format(out) == 'native_int', out_format(out))
        check('mask on double equals numpy float64, the bounds to 1e-12',
              np.array_equal(got, ref) and
              list(got[0, :6]) == [1, 1, 0, 0, 1, 1], f'{got[0, :6]}')


## ---- mutter --------------------------------------------------------
## the mute weights against their numpy construction on a random
## 3-D gather, both sides, sharp and tapered, slope and velocity.

def mutter_ref(arr, t, x, t0=0.0, slope=0.0, x0=0.0, tlen=0.0,
               inner=False):
    tmute = t0 + slope * np.abs(x - x0)
    s = (tmute[:, None] - t[None, :]) if inner \
        else (t[None, :] - tmute[:, None])
    w = np.clip(s / tlen, 0.0, 1.0) if tlen > 0 \
        else (s >= 0).astype('=f8')
    return arr.astype('=f8') * w


def test_mutter(build, work):
    rng = np.random.default_rng(20260910)
    arr = rng.standard_normal((3, 8, 40)).astype('=f4')
    src = work / 'mut_in.rsf'
    write_input(src, arr, [
        rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(8, 25.0, -100.0, 'Offset', 'm'),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    t = 0.004 * np.arange(40)
    x = -100.0 + 25.0 * np.arange(8)

    for args, kw in [
        (['t0=0.02', 'slope=0.0005'],
         dict(t0=0.02, slope=0.0005)),
        (['t0=0.02', 'v0=2000', 'tlen=0.03'],
         dict(t0=0.02, slope=1 / 2000, tlen=0.03)),
        (['t0=0.1', 'inner=y'],
         dict(t0=0.1, inner=True)),
        (['t0=0.02', 'slope=0.0005', 'x0=-50'],
         dict(t0=0.02, slope=0.0005, x0=-50.0)),
    ]:
        out = work / 'mut_out.rsf'
        p = run(build, 'mutter', *args, src, out=out)
        check(f'mutter {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = np.stack([mutter_ref(g, t, x, **kw) for g in arr])
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'mutter {" ".join(args)} matches numpy', ok, detail)

    ## independent of the construction above (the 2026-09-26 review's F23):
    ## ones at 0.1 s on offsets 0 and 100 m, t0=0.2 slope=0.001 tlen=0.3,
    ## the ramp (t - t0 - slope x)/tlen clipped to [0, 1] written out, and
    ## the sharp mute's step at t0
    ones = np.ones((2, 10), dtype='=f4')
    srcm = work / 'mt_ones.rsf'
    write_input(srcm, ones, [rsf.Axis(10, 0.1, 0.0, 'Time', 's'),
                             rsf.Axis(2, 100.0, 0.0, 'Offset', 'm')])
    out = work / 'mt_ones_out.rsf'
    tt = 0.1 * np.arange(10)
    want = np.stack([np.clip((tt - 0.2 - 0.001 * xo) / 0.3, 0.0, 1.0) for xo in (0.0, 100.0)])
    p = run(build, 'mutter', 't0=0.2', 'slope=0.001', 'tlen=0.3', srcm, out=out)
    check('mutter F23 the taper is the clipped ramp from t0 + slope x',
          p.returncode == 0 and np.allclose(read_output(out), want, atol=1e-6),
          p.stderr if p.returncode else repr(read_output(out)))
    p = run(build, 'mutter', 't0=0.2', srcm, out=out)
    check('mutter F23 with no tlen= steps from zero to one at t0',
          p.returncode == 0 and np.array_equal(read_output(out)[0],
                                               [0, 0, 1, 1, 1, 1, 1, 1, 1, 1]),
          p.stderr if p.returncode else repr(read_output(out)[0]))

    ## float64 in, float64 out: the weights were double already, and
    ## now so are the samples they scale
    a64  = fine64(rng, (3, 8, 40))
    src8 = work / 'mut_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(8, 25.0, -100.0, 'Offset', 'm'),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    for args, kw in [
        (['t0=0.02', 'v0=2000', 'tlen=0.03'],
         dict(t0=0.02, slope=1 / 2000, tlen=0.03)),
        (['t0=0.1', 'inner=y'],
         dict(t0=0.1, inner=True)),
    ]:
        out = work / 'mut_out64.rsf'
        p = run(build, 'mutter', *args, src8, out=out)
        check(f'mutter {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = np.stack([mutter_ref(g, t, x, **kw) for g in a64])
        got = read_output(out)
        check(f'mutter {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'mutter {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- resamp --------------------------------------------------------
## linear interpolation against numpy.interp, up and down, shifted
## and counted, on the same derived grid.

def test_resamp(build, work):
    rng = np.random.default_rng(20260911)
    arr = rng.standard_normal((5, 32)).astype('=f4')
    src = work / 'rsp_in.rsf'
    write_input(src, arr, [
        rsf.Axis(32, 0.004, 0.1, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    t_in = 0.1 + 0.004 * np.arange(32)
    tend = t_in[-1]

    for args, dnew, onew, nnew in [
        (['d1=0.002'],                    0.002, 0.1,   None),
        (['d1=0.01'],                     0.01,  0.1,   None),
        (['d1=0.004', 'o1=0.103'],        0.004, 0.103, None),
        (['d1=0.005', 'n1=20'],           0.005, 0.1,   20),
    ]:
        if nnew is None:
            nnew = int(np.floor((tend - onew) / dnew + 1e-9)) + 1
        out = work / 'rsp_out.rsf'
        p = run(build, 'resamp', *args, src, out=out)
        check(f'resamp {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        t_out = onew + dnew * np.arange(nnew)
        ref = np.stack([np.interp(t_out, t_in, tr.astype('=f8'))
                        for tr in arr])
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'resamp {" ".join(args)} matches numpy.interp', ok, detail)
        f = rsf.RsfFile(out)
        check(f'resamp {" ".join(args)} writes the grid',
              f.axes[0].n == nnew and
              np.isclose(f.axes[0].d, dnew) and
              np.isclose(f.axes[0].o, onew), repr(f.axes[0]))

    ## float64 in, float64 out: the interpolation was double already,
    ## and now so are the samples it reads and writes
    a64  = fine64(rng, (5, 32))
    src8 = work / 'rsp_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(32, 0.004, 0.1, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    for args, dnew, onew in [
        (['d1=0.002'],                    0.002, 0.1),
        (['d1=0.004', 'o1=0.103'],        0.004, 0.103),
    ]:
        nnew = int(np.floor((tend - onew) / dnew + 1e-9)) + 1
        out  = work / 'rsp_out64.rsf'
        p = run(build, 'resamp', *args, src8, out=out)
        check(f'resamp {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        t_out = onew + dnew * np.arange(nnew)
        ref = np.stack([np.interp(t_out, t_in, tr) for tr in a64])
        got = read_output(out)
        check(f'resamp {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'resamp {" ".join(args)} on double matches numpy.interp '
              f'in float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- stretch -------------------------------------------------------
## the stretched sampling against numpy.interp on the same derived
## grid, both rules, and a round trip on linear data, which linear
## interpolation carries exactly.

def test_stretch(build, work):
    rng = np.random.default_rng(20260912)
    arr = rng.standard_normal((3, 48)).astype('=f4')
    src = work / 'str_in.rsf'
    write_input(src, arr, [
        rsf.Axis(48, 0.004, 0.1, 'Time', 's'),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    t_in = 0.1 + 0.004 * np.arange(48)

    for args, fwd, inv_f in [
        (['power=2'],    lambda t: t ** 2,      lambda s: np.sqrt(s)),
        (['power=0.5'],  lambda t: t ** 0.5,    lambda s: s ** 2),
        (['rule=log'],   np.log,                np.exp),
    ]:
        out = work / 'str_out.rsf'
        p = run(build, 'stretch', *args, src, out=out)
        check(f'stretch {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        f = rsf.RsfFile(out)
        s_grid = f.axes[0].o + f.axes[0].d * np.arange(f.axes[0].n)
        t_of_s = np.clip(inv_f(s_grid), t_in[0], t_in[-1])
        ref = np.stack([np.interp(t_of_s, t_in, tr.astype('=f8'))
                        for tr in arr])
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'stretch {" ".join(args)} matches numpy.interp', ok, detail)

    ## the forward carries linear-in-t data exactly, but the inverse
    ## interpolates on the s grid, where the same data curves like
    ## sqrt(s); the round trip is close (the manual says so), the
    ## axis exact.
    lin = np.outer(np.array([1.0, -2.0, 0.5], dtype='=f4'),
                   (3.0 * t_in + 1.0)).astype('=f4')
    lsrc = work / 'str_lin.rsf'
    write_input(lsrc, lin, [
        rsf.Axis(48, 0.004, 0.1, 'Time', 's'),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    mid = work / 'str_mid.rsf'
    back = work / 'str_back.rsf'
    p = run(build, 'stretch', lsrc, out=mid)
    q = run(build, 'stretch', 'inv=y', mid, out=back)
    check('stretch round trip runs', p.returncode == 0 and
          q.returncode == 0, p.stderr + q.stderr)
    if q.returncode == 0:
        got = read_output(back)
        f = rsf.RsfFile(back)
        check('stretch round trip returns linear data closely',
              np.allclose(got, lin, rtol=1e-3, atol=1e-3),
              f'max diff {np.max(np.abs(got - lin))}')
        check('stretch round trip returns the axis as typed',
              f.axes[0].n == 48 and f.axes[0].d == 0.004 and
              f.axes[0].o == 0.1 and f.axes[0].label == 'Time',
              repr(f.axes[0]))

    ## float64 in, float64 out, both ways: the interpolation was double
    ## already, and now so are the samples it reads and writes
    a64  = fine64(rng, (3, 48))
    src8 = work / 'str_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(48, 0.004, 0.1, 'Time', 's'),
        rsf.Axis(3, 1.0, 0.0, None, None)])
    for args, inv_f in [
        (['power=2'],    lambda s: np.sqrt(s)),
        (['rule=log'],   np.exp),
    ]:
        out = work / 'str_out64.rsf'
        p = run(build, 'stretch', *args, src8, out=out)
        check(f'stretch {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        f = rsf.RsfFile(out)
        s_grid = f.axes[0].o + f.axes[0].d * np.arange(f.axes[0].n)
        t_of_s = np.clip(inv_f(s_grid), t_in[0], t_in[-1])
        ref = np.stack([np.interp(t_of_s, t_in, tr) for tr in a64])
        got = read_output(out)
        check(f'stretch {" ".join(args)} on double writes native_double',
              f.data_format == 'native_double', f.data_format)
        check(f'stretch {" ".join(args)} on double matches numpy.interp '
              f'in float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    mid8  = work / 'str_mid64.rsf'
    back8 = work / 'str_back64.rsf'
    p = run(build, 'stretch', src8, out=mid8)
    q = run(build, 'stretch', 'inv=y', mid8, out=back8)
    check('stretch inv=y on double runs', p.returncode == 0 and
          q.returncode == 0, p.stderr + q.stderr)
    if q.returncode == 0:
        fm, fb = rsf.RsfFile(mid8), rsf.RsfFile(back8)
        s_mid  = fm.axes[0].o + fm.axes[0].d * np.arange(fm.axes[0].n)
        t_back = fb.axes[0].o + fb.axes[0].d * np.arange(fb.axes[0].n)
        ref = np.stack([np.interp(t_back ** 2, s_mid, tr)
                        for tr in read_output(mid8)])
        got = read_output(back8)
        check('stretch inv=y on double writes native_double',
              fb.data_format == 'native_double', fb.data_format)
        check(f'stretch inv=y on double matches numpy.interp in float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- wavelet -------------------------------------------------------
## a generator against a generator: numpy builds the ricker and the
## ormsby from the published formulas, independently of the C code.

def test_wavelet(build, work):
    n1, d1, o1, t0, freq = 101, 0.004, 0.0, 0.2, 30.0
    t = o1 + d1 * np.arange(n1) - t0

    out = work / 'wav_out.rsf'
    p = run(build, 'wavelet', f'n1={n1}', f'd1={d1}', f't0={t0}',
            f'freq={freq}', 'mag=2.5', out=out)
    check('wavelet ricker runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        q = (np.pi * freq * t) ** 2
        ref = 2.5 * (1.0 - 2.0 * q) * np.exp(-q)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        check('wavelet ricker matches its formula', ok)

    f1, f2, f3, f4 = 5.0, 10.0, 40.0, 50.0
    p = run(build, 'wavelet', f'n1={n1}', f'd1={d1}', f't0={t0}',
            'type=ormsby', f'f={f1},{f2},{f3},{f4}', out=out)
    check('wavelet ormsby runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        def sinc2(x):
            return np.sinc(x / np.pi) ** 2
        def trap(tt):
            return (np.pi * f4 ** 2 / (f4 - f3)) * sinc2(np.pi * f4 * tt) \
                 - (np.pi * f3 ** 2 / (f4 - f3)) * sinc2(np.pi * f3 * tt) \
                 - (np.pi * f2 ** 2 / (f2 - f1)) * sinc2(np.pi * f2 * tt) \
                 + (np.pi * f1 ** 2 / (f2 - f1)) * sinc2(np.pi * f1 * tt)
        ref = trap(t) / trap(np.array(0.0))
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-6)
        check('wavelet ormsby matches its formula', ok)


## ---- convolve ------------------------------------------------------
## the transient convolution against numpy.convolve 'full', sliced
## by the filter's lag, causal and zero-phase.

def test_convolve(build, work):
    rng = np.random.default_rng(20260913)
    arr = rng.standard_normal((4, 40)).astype('=f4')
    flt = rng.standard_normal(7).astype('=f4')
    src = work / 'cnv_in.rsf'
    write_input(src, arr, [
        rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for name, lag0 in [('causal', 0), ('zerophase', -3)]:
        fsrc = work / f'cnv_flt_{name}.rsf'
        write_input(fsrc, flt, [
            rsf.Axis(7, 0.004, lag0 * 0.004, 'Time', 's')])
        out = work / 'cnv_out.rsf'
        p = run(build, 'convolve', src, fsrc, out=out)
        check(f'convolve {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        n = arr.shape[1]
        ref = np.zeros_like(arr, dtype='=f8')
        for r, tr in enumerate(arr):
            full = np.convolve(tr.astype('=f8'), flt.astype('=f8'))
            for i in range(n):
                j = i - lag0
                if 0 <= j < full.size:
                    ref[r, i] = full[j]
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'convolve {name} matches numpy.convolve', ok, detail)

    ## float64 (issue #195): a double data or a double filter makes the
    ## run double, the float one widened exactly, and the output double;
    ## float and float stay float. the sums were double already
    a64, f64 = fine64(rng, (4, 40)), fine64(rng, 7)
    src8, fsrc8 = work / 'cnv_in64.rsf', work / 'cnv_flt64.rsf'
    write_double(src8, a64, [rsf.Axis(40, 0.004, 0.0, 'Time', 's'),
                             rsf.Axis(4, 0.1, 0.0, None, None)])
    write_double(fsrc8, f64, [rsf.Axis(7, 0.004, -3 * 0.004, 'Time', 's')])
    fsrc4 = work / 'cnv_flt_zerophase.rsf'
    out8  = work / 'cnv_out64.rsf'
    for name, d, fl, dv, fv in [
        ('double data and filter', src8, fsrc8, a64, f64),
        ('double data, float filter', src8, fsrc4, a64, flt.astype('=f8')),
        ('float data, double filter', src, fsrc8, arr.astype('=f8'), f64),
    ]:
        p = run(build, 'convolve', d, fl, out=out8)
        check(f'convolve {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = np.zeros_like(dv)
        for r, tr in enumerate(dv):
            ref[r] = np.convolve(tr, fv)[3:3 + dv.shape[1]]
        got = read_output(out8)
        check(f'convolve {name} writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'convolve {name} matches numpy.convolve in float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref)) if got.shape == ref.shape else got.shape}')
    p = run(build, 'convolve', src, fsrc4, out=out8)
    check('convolve [control] float data and filter still write native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)


## ---- correlate -----------------------------------------------------
## the lag-windowed correlation against numpy.correlate 'full',
## pairwise and one-against-many, with the origin-aware lag axis.

def test_correlate(build, work):
    rng = np.random.default_rng(20260914)
    arr = rng.standard_normal((4, 30)).astype('=f4')
    brr = rng.standard_normal((4, 30)).astype('=f4')
    wav = rng.standard_normal(9).astype('=f4')
    asrc = work / 'cor_a.rsf'
    bsrc = work / 'cor_b.rsf'
    wsrc = work / 'cor_w.rsf'
    axes = [rsf.Axis(30, 0.004, 0.2, 'Time', 's'),
            rsf.Axis(4, 0.1, 0.0, None, None)]
    write_input(asrc, arr, axes)
    write_input(bsrc, brr, axes)
    write_input(wsrc, wav, [rsf.Axis(9, 0.004, -0.016, 'Time', 's')])

    ## c(l) = sum_i a[i+l] b[i] is numpy.correlate(a, b, 'full')
    ## indexed at l + nb - 1, and zero at a lag past its range.
    def corr(a, b, maxlag):
        full = np.correlate(a.astype('=f8'), b.astype('=f8'), 'full')
        nb = b.size
        return np.array([full[l + nb - 1] if 0 <= l + nb - 1 < full.size
                         else 0.0 for l in range(-maxlag, maxlag + 1)])

    for name, second, other, maxlag in [
        ('pairwise', bsrc, brr,               10),
        ('wavelet',  wsrc, [wav] * arr.shape[0], 8),
    ]:
        out = work / 'cor_out.rsf'
        p = run(build, 'correlate', asrc, second, f'maxlag={maxlag}',
                out=out)
        check(f'correlate {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = np.stack([corr(a, b, maxlag) for a, b in zip(arr, other)])
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'correlate {name} matches numpy.correlate', ok, detail)

    f = rsf.RsfFile(work / 'cor_out.rsf')
    check('correlate lag axis carries the origins',
          f.axes[0].label == 'Lag' and
          np.isclose(f.axes[0].o, 0.2 - (-0.016) - 8 * 0.004),
          repr(f.axes[0]))

    ## the default maxlag is max(na, nb) - 1, every lag at which the
    ## two lengths overlap (issue #151): it stopped at the shorter
    ## length, and a peak past it was written as zeros at exit 0.
    ssrc = work / 'cor_s.rsf'
    write_input(ssrc, arr[:, :9], [rsf.Axis(9, 0.004, 0.2, 'Time', 's'),
                                   rsf.Axis(4, 0.1, 0.0, None, None)])
    write_input(work / 'cor_l.rsf', brr[0],
                [rsf.Axis(30, 0.004, 0.0, 'Time', 's')])
    for name, first, second, aa, other, ob in [
        ('[control] equal lengths', asrc, bsrc, arr, brr, 0.2),
        ('a longer first', asrc, wsrc, arr, [wav] * 4, -0.016),
        ('a longer second', ssrc, work / 'cor_l.rsf', arr[:, :9],
         [brr[0]] * 4, 0.0),
    ]:
        out = work / 'cor_def.rsf'
        p = run(build, 'correlate', first, second, out=out)
        if p.returncode != 0:
            check(f'correlate at the default maxlag, {name}', False,
                  p.stderr)
            continue
        maxlag = max(aa.shape[1], other[0].size) - 1
        ref = np.stack([corr(a, b, maxlag) for a, b in zip(aa, other)])
        got = read_output(out)
        f = rsf.RsfFile(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6) and np.isclose(
            f.axes[0].o, 0.2 - ob - maxlag * 0.004)
        check(f'correlate at the default maxlag, {name}, covers lags '
              f'-{maxlag}..{maxlag}', ok,
              f'shape {got.shape} vs {ref.shape}, o1 {f.axes[0].o}')
    run(build, 'spike', 'n1=6', 'k1=5', out=work / 'cor_p.rsf')
    run(build, 'spike', 'n1=2', 'k1=1', out=work / 'cor_q.rsf')
    p = run(build, 'correlate', work / 'cor_p.rsf', work / 'cor_q.rsf',
            out=work / 'cor_pq.rsf')
    got = read_output(work / 'cor_pq.rsf') if p.returncode == 0 else None
    check('correlate at the default maxlag holds the peak of 6 and 2 '
          'samples at lag +4',
          got is not None and got.size == 11 and got.ravel()[9] == 1.0
          and np.count_nonzero(got) == 1,
          f'exit {p.returncode}, {got}, {p.stderr}')

    ## float64 (issue #195): the four pairings of float and double,
    ## pairwise and one-against-many. two floats give float; a double
    ## on either side gives native_double, the float one widened
    ## exactly, held to numpy in float64 at the double tolerance
    a64 = fine64(rng, (4, 30))
    b64 = fine64(rng, (4, 30))
    w64 = fine64(rng, 9)
    write_double(work / 'cor_a64.rsf', a64, axes)
    write_double(work / 'cor_b64.rsf', b64, axes)
    write_double(work / 'cor_w64.rsf', w64,
                 [rsf.Axis(9, 0.004, -0.016, 'Time', 's')])
    for name, first, second, aa, other, maxlag, fmt in [
        ('float and float', asrc, bsrc, arr, brr, 10, 'native_float'),
        ('double and float', work / 'cor_a64.rsf', bsrc, a64, brr, 10,
         'native_double'),
        ('float and double', asrc, work / 'cor_b64.rsf', arr, b64, 10,
         'native_double'),
        ('double and double', work / 'cor_a64.rsf', work / 'cor_b64.rsf',
         a64, b64, 10, 'native_double'),
        ('double against a double trace', work / 'cor_a64.rsf',
         work / 'cor_w64.rsf', a64, [w64] * 4, 8, 'native_double'),
        ('float against a double trace', asrc, work / 'cor_w64.rsf', arr,
         [w64] * 4, 8, 'native_double'),
    ]:
        out = work / 'cor_out64.rsf'
        p = run(build, 'correlate', first, second, f'maxlag={maxlag}',
                out=out)
        check(f'correlate {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        check(f'correlate {name} writes {fmt}', out_format(out) == fmt,
              out_format(out))
        ref = np.stack([corr(a, b, maxlag) for a, b in zip(aa, other)])
        got = read_output(out)
        tol = DTOL if fmt == 'native_double' else 1e-6
        check(f'correlate {name} matches numpy float64 to {tol:g}',
              got.shape == ref.shape and
              np.allclose(got, ref, rtol=tol, atol=tol),
              f'max diff {np.max(np.abs(got - ref))}'
              if got.shape == ref.shape else f'shape {got.shape}')


## ---- histogram -----------------------------------------------------
## integer counts against numpy.histogram, exact: same edges, same
## closed top bin, same dropping of out-of-range values.

def test_histogram(build, work):
    rng = np.random.default_rng(20260915)
    arr = rng.standard_normal((6, 200)).astype('=f4')
    src = work / 'hst_in.rsf'
    write_input(src, arr, [
        rsf.Axis(200, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(6, 0.1, 0.0, None, None)])

    for args, nbin, rng_ in [
        (['n1=25'],                       25, None),
        (['n1=50', 'min=-1', 'max=1'],    50, (-1.0, 1.0)),
        (['n1=7', 'min=0'],               7,  (0.0, None)),
    ]:
        out = work / 'hst_out.rsf'
        p = run(build, 'histogram', *args, src, out=out)
        check(f'histogram {" ".join(args)} runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        lo = rng_[0] if rng_ and rng_[0] is not None else float(arr.min())
        hi = rng_[1] if rng_ and rng_[1] is not None else float(arr.max())
        ref, _ = np.histogram(arr.astype('=f8'), bins=nbin, range=(lo, hi))
        got = read_output(out)
        check(f'histogram {" ".join(args)} equals numpy.histogram',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'{got[:5]} vs {ref[:5]}')
        f = rsf.RsfFile(out)
        w = (hi - lo) / nbin
        check(f'histogram {" ".join(args)} axis marks bin centres',
              np.isclose(f.axes[0].d, w) and
              np.isclose(f.axes[0].o, lo + w / 2), repr(f.axes[0]))

    ## a nan is dropped from the count and said on stderr: the counts
    ## are numpy's over the finite values alone.
    arrn = arr.copy()
    arrn[0, 5] = np.nan
    arrn[3, 7] = np.nan
    srcn = work / 'hst_nan.rsf'
    write_input(srcn, arrn, [
        rsf.Axis(200, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(6, 0.1, 0.0, None, None)])
    out = work / 'hst_nan_out.rsf'
    p = run(build, 'histogram', 'n1=20', 'min=-2', 'max=2', srcn, out=out)
    check('histogram runs on a nan input', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        fin = arrn[np.isfinite(arrn)].astype('=f8')
        ref, _ = np.histogram(fin, bins=20, range=(-2.0, 2.0))
        got = read_output(out)
        check('histogram on a nan input counts the finite values',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'{got[:5]} vs {ref[:5]}')
        check('histogram says how many nan it dropped',
              '2 nan values dropped' in p.stderr, p.stderr)

    ## float64 in (issue #195): values a billionth apart about 1, which
    ## float32 rounds to one constant, binned at their own precision.
    ## the counts stay int, and the axis carries the double edges
    a64 = 1.0 + rng.uniform(0.0, 1e-9, (6, 200))
    a64[2, 9] = np.nan
    src8 = work / 'hst_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(200, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(6, 0.1, 0.0, None, None)])
    fin = a64[np.isfinite(a64)]
    for args, nbin, lo, hi in [
        (['n1=25'], 25, float(fin.min()), float(fin.max())),
        (['n1=10', 'min=1.0000000002', 'max=1.0000000008'], 10,
         1.0000000002, 1.0000000008),
    ]:
        out = work / 'hst_out64.rsf'
        p = run(build, 'histogram', *args, src8, out=out)
        check(f'histogram {" ".join(args)} on double runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref, _ = np.histogram(fin, bins=nbin, range=(lo, hi))
        got = read_output(out)
        check(f'histogram {" ".join(args)} on double equals '
              f'numpy.histogram in float64',
              got.shape == ref.shape and np.array_equal(got, ref),
              f'{got} vs {ref}')
        check(f'histogram {" ".join(args)} on double still writes int '
              f'counts', out_format(out) == 'native_int', out_format(out))
        f = rsf.RsfFile(out)
        w = (hi - lo) / nbin
        check(f'histogram {" ".join(args)} on double marks the bin '
              f'centres to {DTOL:g}',
              np.isclose(f.axes[0].d, w, rtol=1e-12, atol=0) and
              np.isclose(f.axes[0].o, lo + w / 2, rtol=DTOL, atol=0),
              repr(f.axes[0]))

    ## a narrow double range far from zero (review of #195): values
    ## within 1e-8 of a million, where fifteen significant figures of
    ## the first centre would move it by whole bins. the axis is held
    ## to a millionth of a bin, and every value in range is counted
    a6 = 1e6 + rng.uniform(0.0, 1e-8, (5, 1000))
    src6 = work / 'hst_in6.rsf'
    write_double(src6, a6, [
        rsf.Axis(1000, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    for args, nbin, lo, hi in [
        (['n1=25'], 25, float(a6.min()), float(a6.max())),
        (['n1=7', 'min=1000000.000000002', 'max=1000000.000000009'], 7,
         1000000.000000002, 1000000.000000009),
    ]:
        out = work / 'hst_out6.rsf'
        p = run(build, 'histogram', *args, src6, out=out)
        check(f'histogram {" ".join(args)} on a narrow double range runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        nin = int(np.sum((a6 >= lo) & (a6 <= hi)))
        check(f'histogram {" ".join(args)} on a narrow double range '
              f'counts every value in range',
              got.shape == (nbin,) and int(got.sum()) == nin,
              f'{got.sum()} vs {nin}')
        f = rsf.RsfFile(out)
        w = (hi - lo) / nbin
        check(f'histogram {" ".join(args)} on a narrow double range '
              f'keeps its centres on the bins',
              abs(f.axes[0].o - (lo + w / 2)) <= 1e-6 * w and
              abs(f.axes[0].d - w) <= 1e-12 * w,
              f'{f.axes[0]!r}; centre {lo + w / 2!r}, width {w!r}')


## ---- quantile ------------------------------------------------------
## the sorted reads against numpy.percentile's default linear
## interpolation, signed and absolute.

def test_quantile(build, work):
    rng = np.random.default_rng(20260916)
    arr = rng.standard_normal((5, 300)).astype('=f4')
    src = work / 'qnt_in.rsf'
    write_input(src, arr, [
        rsf.Axis(300, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])

    for args, pcts, use_abs in [
        (['pct=50'],                       [50.0],              False),
        (['pct=5,50,95,99.5'],             [5, 50, 95, 99.5],   False),
        (['pct=99', 'abs=y'],              [99.0],              True),
        (['pct=0,100'],                    [0.0, 100.0],        False),
    ]:
        out = work / 'qnt_out.rsf'
        p = run(build, 'quantile', *args, src, out=out)
        check(f'quantile {" ".join(args)} runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        base = np.abs(arr) if use_abs else arr
        ref = np.percentile(base.astype('=f8'), pcts)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        check(f'quantile {" ".join(args)} matches numpy.percentile', ok,
              f'{got} vs {ref}')

    ## a nan or inf is left out and said (the tool's rule, against
    ## numpy's propagation: a QC flow wants the finite statistics and
    ## the count), so the reference is numpy over the finite values.
    arrn = arr.copy()
    arrn[0, 3]  = np.nan
    arrn[2, 40] = np.nan
    arrn[4, 7]  = np.inf
    srcn = work / 'qnt_nan.rsf'
    write_input(srcn, arrn, [
        rsf.Axis(300, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    for args, pcts, use_abs in [
        (['pct=0,50,100'],        [0.0, 50.0, 100.0],  False),
        (['pct=5,95', 'abs=y'],   [5.0, 95.0],         True),
    ]:
        out = work / 'qnt_nan_out.rsf'
        p = run(build, 'quantile', *args, srcn, out=out)
        check(f'quantile {" ".join(args)} runs on a nan input',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        fin = arrn[np.isfinite(arrn)].astype('=f8')
        base = np.abs(fin) if use_abs else fin
        ref = np.percentile(base, pcts)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-6, atol=1e-7)
        check(f'quantile {" ".join(args)} on a nan input ranks the '
              f'finite values', ok, f'{got} vs {ref}')
        check(f'quantile {" ".join(args)} says how many it left out',
              '3 nan or inf values left out' in p.stderr, p.stderr)

    ## float64 in, float64 out (issue #195): held, sorted and
    ## interpolated in double. pct=0 and pct=100 only pick a value and
    ## are held exact; a nan and an inf are left out as for float
    a64 = fine64(rng, (5, 300))
    a64[1, 4] = np.nan
    a64[3, 8] = -np.inf
    src8 = work / 'qnt_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(300, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    fin = a64[np.isfinite(a64)]
    for args, pcts, use_abs, exact in [
        (['pct=0,100'],               [0.0, 100.0],         False, True),
        (['pct=5,50,95,99.5'],        [5, 50, 95, 99.5],    False, False),
        (['pct=1,99', 'abs=y'],       [1.0, 99.0],          True,  False),
    ]:
        out = work / 'qnt_out64.rsf'
        p = run(build, 'quantile', *args, src8, out=out)
        check(f'quantile {" ".join(args)} on double runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = np.percentile(np.abs(fin) if use_abs else fin, pcts)
        got = read_output(out)
        check(f'quantile {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        ok = got.dtype == np.float64 and got.shape == ref.shape and (
            np.array_equal(got, ref) if exact else
            np.allclose(got, ref, rtol=DTOL, atol=DTOL))
        check(f'quantile {" ".join(args)} on double matches '
              f'numpy.percentile in float64 '
              f'{"exactly" if exact else f"to {DTOL:g}"}', ok,
              f'{got} vs {ref}')
        check(f'quantile {" ".join(args)} on double says how many it '
              f'left out', '2 nan or inf values left out' in p.stderr,
              p.stderr)

    ## ties in double (review of #195): between two equal order
    ## statistics the percentile is the tied value itself, never an
    ## ulp past it, and it does not go down as pct goes up; numpy's
    ## form of the interpolation gives numpy.percentile to the bit
    pq = np.linspace(0.0, 100.0, 125)
    for name, vals, pcts in [
        ('a run of ties', np.array([0.1, 0.1, 0.1, 0.2, 0.3]), pq),
        ('a constant', np.full(7, 0.1), np.array([7.347, 33.3, 61.9])),
        ('ties among fine values',
         np.repeat(fine64(rng, 6), [3, 1, 4, 2, 5, 1]), pq),
    ]:
        src9 = work / 'qnt_tie64.rsf'
        write_double(src9, vals, [rsf.Axis(vals.size, 1.0, 0.0, None, None)])
        out = work / 'qnt_tie_out64.rsf'
        p = run(build, 'quantile',
                'pct=' + ','.join(repr(float(x)) for x in pcts), src9,
                out=out)
        check(f'quantile on {name} in double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        ref = np.percentile(vals, pcts)
        check(f'quantile on {name} in double equals numpy.percentile '
              f'exactly', got.shape == ref.shape and np.array_equal(got, ref),
              f'{[float(x) for x in got[got != ref][:3]]} vs '
              f'{[float(x) for x in ref[got != ref][:3]]}')
        check(f'quantile on {name} in double stays within the data and '
              f'never goes down',
              bool(np.all((got >= vals.min()) & (got <= vals.max()))) and
              bool(np.all(np.diff(got) >= 0)), f'{got.tolist()}')

    ## two order statistics further apart than the largest double:
    ## numpy's b - a overflows (numpy.percentile gives nan and inf
    ## here), so the tool weighs the two ends, (1 - f) a + f b, and
    ## every percentile is finite
    vals = np.array([-1e308, 1e308])
    pcts = np.array([0.0, 10.0, 50.0, 90.0, 100.0])
    srcv = work / 'qnt_span64.rsf'
    write_double(srcv, vals, [rsf.Axis(2, 1.0, 0.0, None, None)])
    out = work / 'qnt_span_out64.rsf'
    p = run(build, 'quantile', 'pct=0,10,50,90,100', srcv, out=out)
    check('quantile on a span past the largest double runs',
          p.returncode == 0, p.stderr)
    if p.returncode == 0:
        f   = pcts / 100.0
        ref = (1.0 - f) * vals[0] + f * vals[1]
        got = read_output(out)
        check('quantile on a span past the largest double weighs the two '
              'ends, every value finite',
              bool(np.all(np.isfinite(got))) and
              np.allclose(got, ref, rtol=DTOL, atol=0), f'{got.tolist()}')
    out = work / 'qnt_out32.rsf'
    p = run(build, 'quantile', 'pct=50', src, out=out)
    check('quantile [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)


## ---- bandpass ------------------------------------------------------
## the butterworth response against numpy's rfft/irfft with the same
## formula: low, high, both, and steeper orders.

def bandpass_ref(arr, d, flo=None, fhi=None, nlo=4, nhi=4):
    n = arr.shape[-1]
    f = np.fft.rfftfreq(n, d)
    h = np.ones_like(f)
    if flo is not None:
        with np.errstate(divide='ignore'):
            h = h * np.where(f > 0,
                             1.0 / np.sqrt(1.0 + (flo / np.where(
                                 f > 0, f, 1.0)) ** (2 * nlo)), 0.0)
    if fhi is not None:
        h = h * (1.0 / np.sqrt(1.0 + (f / fhi) ** (2 * nhi)))
    return np.fft.irfft(np.fft.rfft(arr.astype('=f8')) * h, n)


def bandpass_ref_h(f, flo=None, fhi=None, nlo=4, nhi=4):
    '''the Butterworth amplitude response of the description.'''
    h = np.ones_like(f)
    if flo is not None:
        with np.errstate(divide='ignore'):
            h = h * np.where(f > 0, 1.0 / np.sqrt(1.0 + (flo / np.where(
                f > 0, f, 1.0)) ** (2 * nlo)), 0.0)
    if fhi is not None:
        h = h * (1.0 / np.sqrt(1.0 + (f / fhi) ** (2 * nhi)))
    return h


def bin_tone_case(build, work, tool, cases):
    '''the 2026-09-26 review's F02: a cosine on bin k of a 512-sample
    trace at 4 ms is periodic in the window, so circular and linear
    filtering agree and the output bin's amplitude is the response at
    that frequency; cases is [(args, response)]. returns the worst
    deviation over the tones at bins 10, 40, 100 and 200.'''
    n, d = 512, 0.004
    t = np.arange(n) * d
    src = work / f'{tool}_tone.rsf'
    out = work / f'{tool}_tone_out.rsf'
    worst = 0.0
    for k in (10, 40, 100, 200):
        fk = k / (n * d)
        write_input(src, np.cos(2 * np.pi * fk * t)[None, :].astype('=f4'),
                    [rsf.Axis(n, d, 0.0, 'Time', 's'), rsf.Axis(1, 1.0, 0.0, None, None)])
        for args, resp in cases:
            p = run(build, tool, *args, src, out=out)
            if p.returncode != 0:
                return float('inf')
            y = read_output(out).reshape(-1).astype('=f8')
            worst = max(worst, abs(2 * np.abs(np.fft.rfft(y)[k]) / n - resp(fk)))
    return worst


def drift_case(build, work, tool, args, resp):
    '''noise on a drift from 0 to 5 counts, 4096 samples at 4 ms: the
    linear convolution with resp (a transform 256 traces long) and the
    tool's output with pad=y and without.'''
    n, d = 4096, 0.004
    rng = np.random.default_rng(20260926)
    x = (rng.standard_normal(n) + 5.0 * np.arange(n) / (n - 1)).astype('=f4')
    src = work / f'{tool}_drift.rsf'
    write_input(src, x[None, :], [rsf.Axis(n, d, 0.0, 'Time', 's'),
                                  rsf.Axis(1, 1.0, 0.0, None, None)])
    m = 256 * n
    lin = np.fft.irfft(np.fft.rfft(x.astype('=f8'), m) * resp(np.fft.rfftfreq(m, d)), m)[:n]
    rms = float(np.sqrt(np.mean(lin[n // 4:-n // 4] ** 2)))
    outs = []
    for extra in (['pad=y'], []):
        out = work / f'{tool}_drift_out.rsf'
        p = run(build, tool, *args, *extra, src, out=out)
        check(f'{tool} {" ".join(args + extra)} runs on the drifting trace',
              p.returncode == 0, p.stderr)
        outs.append(read_output(out).reshape(-1).astype('=f8') if p.returncode == 0 else None)
    return x, rms, lin, outs[0], outs[1]


## a small interpreter that forks the tool, waits for it and prints its
## peak resident memory and exit status. on linux a child's ru_maxrss
## counts the pages it had at the exec, a copy of its parent's: a tool
## started from this suite (some 150 MB by the slope groups) would read
## as at least that, whatever it holds. started from this helper (some
## 7 MB) it reads as its own.
_PEAK = ('import os, sys\n'
         'pid = os.fork()\n'
         'if pid == 0:\n'
         '    fd = os.open(os.devnull, os.O_WRONLY)\n'
         '    os.dup2(fd, 1)\n'
         '    os.dup2(fd, 2)\n'
         '    os.execv(sys.argv[1], sys.argv[1:])\n'
         '_, status, ru = os.wait4(pid, 0)\n'
         'print(ru.ru_maxrss, os.waitstatus_to_exitcode(status))\n')


def peak_rss(build, tool, args, src, out):
    '''run one tool and return its exit status and its peak resident
    memory in bytes (ru_maxrss counts bytes on macOS, KiB on linux),
    measured from a small helper process (_PEAK) so that the suite's
    own memory is not counted.'''
    cmd = [str(Path(build) / 'gb'), tool] + list(args) + [str(src), str(out)]
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    p   = subprocess.run([sys.executable, '-c', _PEAK] + cmd, env=env, capture_output=True, text=True)
    rss, status = (int(v) for v in p.stdout.split())
    rss = rss if sys.platform == 'darwin' else rss * 1024
    return status, rss


def test_bandpass(build, work):
    rng = np.random.default_rng(20260917)
    arr = rng.standard_normal((4, 64)).astype('=f4')
    src = work / 'bp_in.rsf'
    write_input(src, arr, [
        rsf.Axis(64, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for args, kw in [
        (['fhi=40'],                       dict(fhi=40.0)),
        (['flo=10'],                       dict(flo=10.0)),
        (['flo=10', 'fhi=60'],             dict(flo=10.0, fhi=60.0)),
        (['flo=5', 'fhi=50', 'nlo=2', 'nhi=8'],
         dict(flo=5.0, fhi=50.0, nlo=2, nhi=8)),
    ]:
        out = work / 'bp_out.rsf'
        p = run(build, 'bandpass', *args, src, out=out)
        check(f'bandpass {" ".join(args)} runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = bandpass_ref(arr, 0.004, **kw)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'bandpass {" ".join(args)} matches numpy', ok, detail)

    ## float64 in, float64 out: the transform was double already, and
    ## now so are the samples it reads and writes
    a64  = fine64(rng, (4, 64))
    src8 = work / 'bp_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(64, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    for args, kw in [
        (['flo=10', 'fhi=60'],             dict(flo=10.0, fhi=60.0)),
        (['flo=5', 'fhi=50', 'nlo=2', 'nhi=8'],
         dict(flo=5.0, fhi=50.0, nlo=2, nhi=8)),
    ]:
        out = work / 'bp_out64.rsf'
        p = run(build, 'bandpass', *args, src8, out=out)
        check(f'bandpass {" ".join(args)} on double runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = bandpass_ref(a64, 0.004, **kw)
        got = read_output(out)
        check(f'bandpass {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'bandpass {" ".join(args)} on double matches numpy '
              f'float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')

    ## a float input's block of traces stays float, four bytes a
    ## sample (float64-1 review A): the block is four traces a thread,
    ## at least four, so the double run's peak memory exceeds the float
    ## run's by at least 4 x 4 x n1 bytes, here held to half of it. a
    ## float block held as double makes the two peaks equal. both runs
    ## on one thread: each thread's transform takes 8 x n1 bytes of its
    ## own while it runs, and on a busy machine how many hold theirs at
    ## once differs from run to run (on 14 threads the difference ran
    ## from 8 to 28 MB where 16 are expected, and a build that held
    ## the float block as double passed once in ten)
    n1, n2 = 500_000, 8
    big    = rng.standard_normal((n2, n1))
    peaks  = []
    keep   = os.environ.get('OMP_NUM_THREADS')
    try:
        os.environ['OMP_NUM_THREADS'] = '1'
        for name, fmt in (('bp_mem32', 'native_float'),
                          ('bp_mem64', 'native_double')):
            src = work / f'{name}.rsf'
            with rsf.create(src, axes=[rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
                                       rsf.Axis(n2, 1.0, 0.0, None, None)],
                            data_format=fmt) as w:
                w.array[:] = big
            rc, rss = peak_rss(build, 'bandpass', ['flo=1', 'fhi=40'], src,
                               work / f'{name}_out.rsf')
            check(f'bandpass {fmt} of {n2} x {n1} runs', rc == 0, f'exit {rc}')
            peaks.append(rss)
    finally:
        if keep is None:
            os.environ.pop('OMP_NUM_THREADS', None)
        else:
            os.environ['OMP_NUM_THREADS'] = keep
    check('bandpass holds a float input as float: on one thread its peak '
          'memory is below the double run\'s by a float block',
          peaks[1] - peaks[0] >= 0.5 * 4 * 4 * n1,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')

    ## the first review's 3.4: the product is circular. a trace that
    ## drifts from 0 to 5 counts under the chain's flo=0.5, against the
    ## linear convolution (the same response on a transform 256 traces
    ## long, where nothing wraps): pad=y equals it to 1e-5 of its peak
    ## (the pole's decay to a millionth is 2873 samples here), and the
    ## default circular product misses it at the start by more than the
    ## filtered rms, the end wrapped onto the start
    dr, rms, lin, got_pad, got_circ = drift_case(build, work, 'bandpass',
                                                 ['flo=0.5'],
                                                 lambda f: bandpass_ref_h(f, flo=0.5))
    if got_pad is not None:
        check('bandpass 3.4 pad=y is the linear convolution on a drifting trace',
              np.abs(got_pad - lin).max() <= 1e-5 * np.abs(lin).max(),
              f'max diff {np.abs(got_pad - lin).max() / rms:.2e} rms')
    if got_circ is not None:
        check('bandpass 3.4 the default is circular: the start bursts past the filtered rms',
              np.abs(got_circ - lin)[:425].max() > rms,
              f'{np.abs(got_circ - lin)[:425].max() / rms:.2f} rms')
    ## independent of bandpass_ref's transcription (F02): bin tones against
    ## the Butterworth magnitude at their frequency, three designs
    worst = bin_tone_case(build, work, 'bandpass', [
        (['flo=10'], lambda f: 1 / np.sqrt(1 + (10 / f) ** 8)),
        (['fhi=40'], lambda f: 1 / np.sqrt(1 + (f / 40) ** 8)),
        (['flo=10', 'fhi=60', 'nlo=2', 'nhi=8'],
         lambda f: 1 / np.sqrt(1 + (10 / f) ** 4) / np.sqrt(1 + (f / 60) ** 16))])
    check('bandpass F02 bin tones come out at the analytic response',
          worst < 1e-6, f'max deviation {worst:.2e}')


## ---- filter --------------------------------------------------------
## the piecewise-linear response against numpy.interp over rfftfreq,
## trapezoid and notch, flat beyond the ends.

def test_filter(build, work):
    rng = np.random.default_rng(20260918)
    arr = rng.standard_normal((4, 64)).astype('=f4')
    src = work / 'flt_in.rsf'
    write_input(src, arr, [
        rsf.Axis(64, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])

    for args, fpts, apts in [
        (['f=5,10,40,50', 'a=0,1,1,0'],
         [5, 10, 40, 50],  [0, 1, 1, 0]),
        (['f=20,30,40', 'a=1,0,1'],
         [20, 30, 40],     [1, 0, 1]),
        (['f=0,100', 'a=1,0'],
         [0, 100],         [1, 0]),
    ]:
        out = work / 'flt_out.rsf'
        p = run(build, 'filter', *args, src, out=out)
        check(f'filter {" ".join(args)} runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        f = np.fft.rfftfreq(64, 0.004)
        h = np.interp(f, fpts, apts)
        ref = np.fft.irfft(np.fft.rfft(arr.astype('=f8')) * h, 64)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'filter {" ".join(args)} matches numpy', ok, detail)

    ## float64 in, float64 out: the transform was double already, and
    ## now so are the samples it reads and writes
    a64  = fine64(rng, (4, 64))
    src8 = work / 'flt_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(64, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 0.1, 0.0, None, None)])
    for args, fpts, apts in [
        (['f=5,10,40,50', 'a=0,1,1,0'],
         [5, 10, 40, 50],  [0, 1, 1, 0]),
        (['f=20,30,40', 'a=1,0,1'],
         [20, 30, 40],     [1, 0, 1]),
    ]:
        out = work / 'flt_out64.rsf'
        p = run(build, 'filter', *args, src8, out=out)
        check(f'filter {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        h   = np.interp(np.fft.rfftfreq(64, 0.004), fpts, apts)
        ref = np.fft.irfft(np.fft.rfft(a64) * h, 64)
        got = read_output(out)
        check(f'filter {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'filter {" ".join(args)} on double matches numpy float64 '
              f'to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')

    ## the first review's 3.4 for filter: a trapezoid on the drifting
    ## trace. its response has breaks, so its impulse response falls
    ## only as 1/t^2 and no pad is exact; n + max(n, 16/df) leaves 4.7e-4
    ## of the output rms (measured), held here to 2e-3, while the
    ## default circular product misses the start by more than the rms
    dr, rms, lin, got_pad, got_circ = drift_case(
        build, work, 'filter', ['f=0.5,1,15,20', 'a=0,1,1,0'],
        lambda f: np.interp(f, [0.5, 1, 15, 20], [0, 1, 1, 0]))
    if got_pad is not None:
        check('filter 3.4 pad=y is the linear convolution on a drifting trace',
              np.abs(got_pad - lin).max() <= 2e-3 * rms,
              f'max diff {np.abs(got_pad - lin).max() / rms:.2e} rms')
    if got_circ is not None:
        check('filter 3.4 the default is circular: the start bursts past the filtered rms',
              np.abs(got_circ - lin)[:425].max() > rms,
              f'{np.abs(got_circ - lin)[:425].max() / rms:.2f} rms')
    ## independent of the interp transcription above (F02): bin tones
    ## against the trapezoid at their frequency
    worst = bin_tone_case(build, work, 'filter', [
        (['f=5,10,40,50', 'a=0,1,1,0'],
         lambda f: np.interp(f, [5, 10, 40, 50], [0, 1, 1, 0]))])
    check('filter F02 bin tones come out at the analytic response',
          worst < 1e-6, f'max deviation {worst:.2e}')


## ---- envelope ------------------------------------------------------
## the analytic signal against its numpy construction (the standard
## fft weights), both outputs, even and odd lengths.

def analytic(x):
    n = x.shape[-1]
    X = np.fft.fft(x.astype('=f8'))
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[1:(n + 1) // 2] = 2.0
    return np.fft.ifft(X * h)


def test_envelope(build, work):
    rng = np.random.default_rng(20260919)
    for n in (64, 63):
        arr = rng.standard_normal((4, n)).astype('=f4')
        src = work / 'env_in.rsf'
        write_input(src, arr, [
            rsf.Axis(n, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(4, 0.1, 0.0, None, None)])
        z = analytic(arr)

        out = work / 'env_out.rsf'
        p = run(build, 'envelope', src, out=out)
        check(f'envelope n={n} runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            got = read_output(out)
            check(f'envelope n={n} matches |analytic|',
                  np.allclose(got, np.abs(z), rtol=1e-5, atol=1e-6))

        p = run(build, 'envelope', 'hilbert=y', src, out=out)
        check(f'envelope hilbert n={n} runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            got = read_output(out)
            check(f'envelope hilbert n={n} matches imag(analytic)',
                  np.allclose(got, z.imag, rtol=1e-5, atol=1e-6))

    ## float64 in, float64 out: the transform was double already, and
    ## now so are the samples it reads and writes
    for n in (64, 63):
        a64  = fine64(rng, (4, n))
        src8 = work / 'env_in64.rsf'
        write_double(src8, a64, [
            rsf.Axis(n, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(4, 0.1, 0.0, None, None)])
        z = analytic(a64)
        for args, ref in [([], np.abs(z)), (['hilbert=y'], z.imag)]:
            out  = work / 'env_out64.rsf'
            name = f'envelope {" ".join(args)} n={n} on double'
            p = run(build, 'envelope', *args, src8, out=out)
            check(f'{name} runs', p.returncode == 0, p.stderr)
            if p.returncode != 0:
                continue
            got = read_output(out)
            check(f'{name} writes native_double',
                  out_format(out) == 'native_double', out_format(out))
            check(f'{name} matches numpy float64 to {DTOL:g}',
                  got.dtype == np.float64 and got.shape == ref.shape and
                  np.allclose(got, ref, rtol=DTOL, atol=DTOL),
                  f'max diff {np.max(np.abs(got - ref))}')


## ---- deco ----------------------------------------------------------
## the levinson recursion against a direct toeplitz solve with
## numpy.linalg, per trace and ensemble, spiking and gapped.

def deco_ref(arr, nf, gap, eps, ensemble):
    def acorr(x, nlag):
        return np.array([np.dot(x[:len(x) - j], x[j:])
                         for j in range(nlag)])

    def pef(r):
        r = r.copy()
        if r[0] <= 0:
            return np.zeros(nf)
        r[0] *= 1.0 + eps
        T = np.array([[r[abs(i - j)] for j in range(nf)]
                      for i in range(nf)])
        return np.linalg.solve(T, r[gap:gap + nf])

    def apply(x, p):
        y = x.copy()
        for k in range(nf):
            y[gap + k:] -= p[k] * x[:len(x) - gap - k]
        return y

    nlag = nf + gap
    xs = [tr.astype('=f8') for tr in arr]
    if ensemble:
        p = pef(sum(acorr(x, nlag) for x in xs))
        return np.stack([apply(x, p) for x in xs])
    return np.stack([apply(x, pef(acorr(x, nlag))) for x in xs])


def test_deco(build, work):
    rng = np.random.default_rng(20260920)
    ## reflectivity through a decaying wavelet, so the filter has
    ## something real to whiten.
    refl = rng.standard_normal((5, 80))
    wav = np.array([1.0, -0.7, 0.35, -0.1])
    arr = np.stack([np.convolve(r, wav)[:80] for r in refl]) \
        .astype('=f4')
    src = work / 'dec_in.rsf'
    write_input(src, arr, [
        rsf.Axis(80, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])

    for args, nf, gap, eps, ens in [
        (['nf=6'],                          6,  1, 0.001, False),
        (['nf=10', 'gap=3'],                10, 3, 0.001, False),
        (['nf=6', 'eps=0.05'],              6,  1, 0.05,  False),
        (['nf=8', 'ensemble=y'],            8,  1, 0.001, True),
    ]:
        out = work / 'dec_out.rsf'
        p = run(build, 'deco', *args, src, out=out)
        check(f'deco {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = deco_ref(arr, nf, gap, eps, ens)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-4, atol=1e-5)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'deco {" ".join(args)} matches the direct solve', ok,
              detail)

    ## float64 (issue #195): the same cases on a double input of
    ## values float32 cannot hold, written as native_double and held
    ## to the direct solve in float64 at the double tolerance
    a64  = np.stack([np.convolve(r, wav)[:80] for r in refl]) + 1e-9
    src8 = work / 'dec_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(80, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(5, 0.1, 0.0, None, None)])
    for args, nf, gap, eps, ens in [
        (['nf=6'],                          6,  1, 0.001, False),
        (['nf=10', 'gap=3'],                10, 3, 0.001, False),
        (['nf=8', 'ensemble=y'],            8,  1, 0.001, True),
    ]:
        out = work / 'dec_out64.rsf'
        name = f'deco {" ".join(args)} on double'
        p = run(build, 'deco', *args, src8, out=out)
        check(f'{name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        check(f'{name} writes native_double',
              out_format(out) == 'native_double', out_format(out))
        ref = deco_ref(a64, nf, gap, eps, ens)
        got = read_output(out)
        check(f'{name} matches the direct solve in float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}'
              if got.shape == ref.shape else f'shape {got.shape}')


## ---- nmo -----------------------------------------------------------
## the moveout against a numpy rendition of the same hyperbola, and
## the closed form: an event built on sqrt(t0^2 + (x/v)^2) flattens.

def nmo_ref(arr, t, x, vel, str_=0.0):
    out = np.zeros_like(arr, dtype='=f8')
    for j, xj in enumerate(x):
        th = np.sqrt(t ** 2 + (xj / vel) ** 2)
        v = np.interp(th, t, arr[j].astype('=f8'))
        v = np.where(th > t[-1], 0.0, v)
        if str_:
            v = np.where(th > str_ * t, 0.0, v)
        out[j] = v
    return out


def test_nmo(build, work):
    rng = np.random.default_rng(20260921)
    n1, n2, d1, d2 = 60, 8, 0.004, 50.0
    arr = rng.standard_normal((n2, n1)).astype('=f4')
    t = d1 * np.arange(n1)
    x = d2 * np.arange(n2)
    src = work / 'nmo_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])

    ## a t-dependent rms velocity on the same axis, for vel=
    vprof = (1500.0 + 4000.0 * t).astype('=f4')
    vsrc = work / 'nmo_vel.rsf'
    write_input(vsrc, vprof, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])

    for args, vel, str_ in [
        (['v=2000'],                np.full(n1, 2000.0),   0.0),
        (['v=2000', 'str=1.5'],     np.full(n1, 2000.0),   1.5),
        ([f'vel={vsrc}'],           vprof.astype('=f8'),   0.0),
    ]:
        out = work / 'nmo_out.rsf'
        p = run(build, 'nmo', *args, src, out=out)
        check(f'nmo {" ".join(args[:1])} runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = nmo_ref(arr, t, x, vel, str_)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'nmo {" ".join(args[:1])} matches numpy', ok, detail)

    ## the closed form: a ramp event starting on each trace's own
    ## hyperbolic time. nmo flattens the event's time, not its shape
    ## (the far wavelet is stretched, which is what str= exists to
    ## mute), so the check reads each corrected trace against the
    ## analytic value of its moved ramp, clear of the onset kink.
    v0, t0e = 2000.0, 0.12
    ramp = np.zeros((n2, n1), dtype='=f4')
    for j, xj in enumerate(x):
        th = np.sqrt(t0e ** 2 + (xj / v0) ** 2)
        ramp[j] = np.clip((t - th) / d1, 0.0, None)   # 0 before th, then linear
    hsrc = work / 'nmo_hyp.rsf'
    write_input(hsrc, ramp, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    out = work / 'nmo_hyp_out.rsf'
    p = run(build, 'nmo', f'v={v0}', hsrc, out=out)
    check('nmo runs on the hyperbolic event', p.returncode == 0,
          p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        ## one sample past the kink the discrete ramp is exactly
        ## linear, so the corrected value has a closed form: the
        ## distance from the event's own hyperbola, in samples.
        ok = True
        worst = 0.0
        for j, xj in enumerate(x):
            c = xj / v0
            th = np.sqrt(t0e ** 2 + c ** 2)
            tg = np.sqrt(t ** 2 + c ** 2)
            m = (tg >= th + d1) & (tg <= t[-1])
            want = (tg[m] - th) / d1
            worst = max(worst, float(np.max(np.abs(got[j][m] - want))))
            ok = ok and np.allclose(got[j][m], want, rtol=1e-5, atol=1e-5)
        check('nmo reads the hyperbolic event at its closed form', ok,
              f'max diff {worst}')

    ## float64 (issue #195): the gather and vel= are two data inputs,
    ## so all four pairings of their types; either one double makes
    ## the output double, held to numpy in float64 at a double
    ## tolerance, and float with float stays native_float
    a64   = fine64(rng, (n2, n1))
    src8  = work / 'nmo_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    vp64  = vprof.astype('=f8') + 1e-5 * np.pi
    vsrc8 = work / 'nmo_vel64.rsf'
    write_double(vsrc8, vp64, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])
    for name, dsrc, dat, vfile, vel, fmt in [
        ('float gather, float vel=',   src,  arr, vsrc,  vprof, 'native_float'),
        ('double gather, v=',          src8, a64, None,  np.full(n1, 2000.0),
         'native_double'),
        ('double gather, double vel=', src8, a64, vsrc8, vp64,  'native_double'),
        ('double gather, float vel=',  src8, a64, vsrc,  vprof, 'native_double'),
        ('float gather, double vel=',  src,  arr, vsrc8, vp64,  'native_double'),
    ]:
        out  = work / 'nmo_out64.rsf'
        args = [f'vel={vfile}'] if vfile is not None else ['v=2000']
        p = run(build, 'nmo', *args, 'str=1.5', dsrc, out=out)
        check(f'nmo {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        check(f'nmo {name} writes {fmt}', out_format(out) == fmt,
              out_format(out))
        if fmt == 'native_float':
            continue
        ref = nmo_ref(dat, t, x, vel.astype('=f8'), 1.5)
        got = read_output(out)
        check(f'nmo {name} matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')


## ---- inmo ----------------------------------------------------------
## the inverse moveout against a numpy rendition of the same grid
## inversion, and the physical sanity: nmo then inmo on a smooth
## gather returns it closely where both maps stay inside the data.

def inmo_turn(tmap):
    '''the turn of a moveout map: the last sample of its minimum, 0
    for a map that rises from its first sample (issue #259).'''
    return len(tmap) - 1 - int(np.argmin(tmap[::-1]))


def inmo_ref(arr, t, x, vel):
    out = np.zeros_like(arr, dtype='=f8')
    for j, xj in enumerate(x):
        tmap = np.sqrt(t ** 2 + (xj / vel) ** 2)
        k = inmo_turn(tmap)
        if k == len(t) - 1:
            continue                           # the map never rises: zero
        t0 = np.interp(t, tmap[k:], t[k:])     # invert t(t0) past the turn
        v = np.interp(t0, t, arr[j].astype('=f8'))
        v = np.where((t < tmap[k]) | (t > tmap[-1]), 0.0, v)
        out[j] = v
    return out


def test_inmo(build, work):
    rng = np.random.default_rng(20260922)
    n1, n2, d1, d2 = 60, 6, 0.004, 50.0
    arr = rng.standard_normal((n2, n1)).astype('=f4')
    t = d1 * np.arange(n1)
    x = d2 * np.arange(n2)
    axes = [rsf.Axis(n1, d1, 0.0, 'Time', 's'),
            rsf.Axis(n2, d2, 0.0, 'Offset', 'm')]
    src = work / 'inm_in.rsf'
    write_input(src, arr, axes)

    ## gentle gradient: the map rises at every offset of this grid; a
    ## steep one makes it turn, which is the case of issue #259 below
    vprof = (1500.0 + 100.0 * t).astype('=f4')
    vsrc = work / 'inm_vel.rsf'
    write_input(vsrc, vprof, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])

    for args, vel in [
        (['v=2000'],      np.full(n1, 2000.0)),
        ([f'vel={vsrc}'], vprof.astype('=f8')),
    ]:
        out = work / 'inm_out.rsf'
        p = run(build, 'inmo', *args, src, out=out)
        check(f'inmo {args[0].split("=")[0]}= runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ## a map that rises everywhere has no folded corner to count
        check(f'inmo {args[0].split("=")[0]}= prints nothing on stderr',
              p.stderr == '', p.stderr)
        ref = inmo_ref(arr, t, x, vel)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-5, atol=1e-6)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check(f'inmo {args[0].split("=")[0]}= matches numpy', ok, detail)

    ## a wide gaussian bump survives the round trip: smooth data,
    ## so two linear interpolations cost little, and the window
    ## stays clear of both maps' out-of-range zeros.
    bump = np.exp(-((t - 0.12) / 0.03) ** 2).astype('=f4')
    smooth = np.tile(bump, (n2, 1))
    ssrc = work / 'inm_smooth.rsf'
    write_input(ssrc, smooth, axes)
    mid = work / 'inm_mid.rsf'
    back = work / 'inm_back.rsf'
    p = run(build, 'nmo', 'v=2000', ssrc, out=mid)
    q = run(build, 'inmo', 'v=2000', mid, out=back)
    check('nmo then inmo runs', p.returncode == 0 and q.returncode == 0,
          p.stderr + q.stderr)
    if q.returncode == 0:
        got = read_output(back)
        ## compare where the composition is the identity: after the
        ## far trace's shadow t < x/v (inmo has nothing there) and
        ## before its moveout runs past the end of the data.
        tmax_loss = np.sqrt(t[-1] ** 2 + (x[-1] / 2000.0) ** 2) - t[-1]
        keep = (t > x[-1] / 2000.0 + 0.01) & (t < t[-1] - tmax_loss)
        check('nmo then inmo returns the smooth gather closely',
              np.allclose(got[:, keep], smooth[:, keep],
                          rtol=0.02, atol=0.02),
              f'max diff {np.max(np.abs(got[:, keep] - smooth[:, keep]))}')

    ## float64 (issue #195): the gather and vel= are two data inputs,
    ## so all four pairings of their types; either one double makes
    ## the output double, held to numpy in float64 at a double
    ## tolerance, and float with float stays native_float
    a64   = fine64(rng, (n2, n1))
    src8  = work / 'inm_in64.rsf'
    write_double(src8, a64, axes)
    vp64  = vprof.astype('=f8') + 1e-5 * np.pi
    vsrc8 = work / 'inm_vel64.rsf'
    write_double(vsrc8, vp64, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])
    for name, dsrc, dat, vfile, vel, fmt in [
        ('float gather, float vel=',   src,  arr, vsrc,  vprof, 'native_float'),
        ('double gather, v=',          src8, a64, None,  np.full(n1, 2000.0),
         'native_double'),
        ('double gather, double vel=', src8, a64, vsrc8, vp64,  'native_double'),
        ('double gather, float vel=',  src8, a64, vsrc,  vprof, 'native_double'),
        ('float gather, double vel=',  src,  arr, vsrc8, vp64,  'native_double'),
    ]:
        out  = work / 'inm_out64.rsf'
        args = [f'vel={vfile}'] if vfile is not None else ['v=2000']
        p = run(build, 'inmo', *args, dsrc, out=out)
        check(f'inmo {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        check(f'inmo {name} writes {fmt}', out_format(out) == fmt,
              out_format(out))
        if fmt == 'native_float':
            continue
        ref = inmo_ref(dat, t, x, vel.astype('=f8'))
        got = read_output(out)
        check(f'inmo {name} matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')

    ## nmo then inmo on a double gather: the page says the round trip
    ## is close, not exact (both directions interpolate), so the
    ## double check is the composition of the two numpy renditions in
    ## float64, to a double tolerance, and the float one's closeness
    s64  = np.tile(np.exp(-((t - 0.12) / 0.03) ** 2), (n2, 1))
    s64 += fine64(rng, (n2, n1)) * 1e-6
    ssrc = work / 'inm_smooth64.rsf'
    write_double(ssrc, s64, axes)
    mid  = work / 'inm_mid64.rsf'
    back = work / 'inm_back64.rsf'
    p = run(build, 'nmo', 'v=2000', ssrc, out=mid)
    q = run(build, 'inmo', 'v=2000', mid, out=back)
    check('nmo then inmo on double runs',
          p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        got = read_output(back)
        vc  = np.full(n1, 2000.0)
        ref = inmo_ref(nmo_ref(s64, t, x, vc), t, x, vc)
        lost = np.sqrt(t[-1] ** 2 + (x[-1] / 2000.0) ** 2) - t[-1]
        keep = (t > x[-1] / 2000.0 + 0.01) & (t < t[-1] - lost)
        check('nmo then inmo on double writes native_double',
              out_format(back) == 'native_double', out_format(back))
        check(f'nmo then inmo on double matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
        check('nmo then inmo returns the double gather closely',
              np.allclose(got[:, keep], s64[:, keep],
                          rtol=0.02, atol=0.02),
              f'max diff {np.max(np.abs(got[:, keep] - s64[:, keep]))}')

    ## issue #259: a velocity that rises from zero time makes the map
    ## fall before it rises, past a small offset. inmo inverts it from
    ## its turn on, and the input samples before the turn (the folded
    ## corner) are zeroed and counted in one line on stderr. the turn
    ## of each offset is found here in numpy, from the same map.
    vrise  = (1500.0 + 4000.0 * t).astype('=f4')
    vr64   = vrise.astype('=f8') + 1e-5 * np.pi
    rsrc   = work / 'inm_vrise.rsf'
    rsrc8  = work / 'inm_vrise64.rsf'
    write_input(rsrc, vrise, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])
    write_double(rsrc8, vr64, [rsf.Axis(n1, d1, 0.0, 'Time', 's')])
    count  = re.compile(r'^inmo: zeroed (\d+) samples? before the turn ')
    bump   = np.exp(-((t - 0.15) / 0.03) ** 2)
    cases  = [('float',  src,  arr, rsrc,  vrise.astype('=f8'),
               np.tile(bump, (n2, 1)).astype('=f4')),
              ('double', src8, a64, rsrc8, vr64,
               np.tile(bump, (n2, 1)) + fine64(rng, (n2, n1)) * 1e-6)]
    for name, dsrc, dat, vfile, vel, smooth in cases:
        dbl    = name == 'double'
        put_in = write_double if dbl else write_input
        tol    = dict(rtol=DTOL, atol=DTOL) if dbl else dict(rtol=1e-5,
                                                             atol=1e-6)
        tmaps  = [np.sqrt(t ** 2 + (xj / vel) ** 2) for xj in x]
        turns  = [inmo_turn(tm) for tm in tmaps]
        corner = np.zeros((n2, n1), dtype=bool)
        for j, k in enumerate(turns):
            corner[j, :k] = True
        jdeep  = int(np.argmax(turns))
        nfold  = sum(k > 0 for k in turns)
        where  = (f'at {nfold} of {n2} offsets, up to zero-offset time '
                  f'{round(turns[jdeep] * d1, 9):g} at offset {x[jdeep]:g}')

        ## the gather of random samples: the tool against numpy, the
        ## count against the corner, and the corner zeroed in fact
        ## (the same gather with its corner set to zero gives the
        ## same output, sample for sample)
        out = work / f'inm_turn_{name}.rsf'
        p = run(build, 'inmo', f'vel={vfile}', dsrc, out=out)
        check(f'inmo takes a velocity that rises from zero time ({name})',
              p.returncode == 0 and 0 < nfold < n2 and turns[jdeep] > 4,
              f'exit {p.returncode}, turns {turns}: {p.stderr}')
        if p.returncode != 0:
            continue
        m = count.match(p.stderr)
        check(f'inmo counts the samples of the folded corner ({name})',
              m is not None and int(m.group(1)) == int(corner.sum()),
              f'wanted {int(corner.sum())}: {p.stderr}')
        check(f'inmo says where the map folds, in one line ({name})',
              where in p.stderr and p.stderr.count('\n') == 1,
              f'wanted "{where}" in: {p.stderr}')
        got = read_output(out)
        ref = inmo_ref(dat, t, x, vel)
        check(f'inmo past the turn matches numpy ({name})',
              got.shape == ref.shape and np.allclose(got, ref, **tol),
              f'max diff {np.max(np.abs(got - ref))}')
        zsrc = work / f'inm_corner_{name}.rsf'
        zout = work / f'inm_corner_out_{name}.rsf'
        put_in(zsrc, np.where(corner, 0.0, dat), axes)
        q = run(build, 'inmo', f'vel={vfile}', zsrc, out=zout)
        check(f'inmo reads no sample of the folded corner ({name})',
              q.returncode == 0 and np.array_equal(read_output(zout), got),
              q.stderr)

        ## nmo then inmo with the rising velocity returns the gather
        ## outside the zeroed corner, to the tolerance the round trip
        ## of a constant velocity holds: from each offset's earliest
        ## moveout time, which lies before x / v(0) where the map
        ## turns, to the last time nmo read inside the data
        ssrc = work / f'inm_rise_smooth_{name}.rsf'
        mid  = work / f'inm_rise_mid_{name}.rsf'
        back = work / f'inm_rise_back_{name}.rsf'
        put_in(ssrc, smooth, axes)
        p = run(build, 'nmo', f'vel={vfile}', ssrc, out=mid)
        q = run(build, 'inmo', f'vel={vfile}', mid, out=back)
        check(f'nmo then inmo runs with the rising velocity ({name})',
              p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
        if p.returncode != 0 or q.returncode != 0:
            continue
        got  = read_output(back)
        keep = np.zeros((n2, n1), dtype=bool)
        dark = np.zeros((n2, n1), dtype=bool)
        for j, (tm, k) in enumerate(zip(tmaps, turns)):
            keep[j] = (t >= tm[k]) & (t <= tm[tm <= t[-1]].max())
            dark[j] = t < tm[k]
        early = sum(int((keep[j] & (t < tm[0])).sum())
                    for j, tm in enumerate(tmaps))
        m = count.match(q.stderr)
        check(f'nmo then inmo returns the gather outside the zeroed '
              f'corner ({name})',
              early > 0 and np.allclose(got[keep], smooth[keep],
                                        rtol=0.02, atol=0.02),
              f'max diff {np.max(np.abs(got[keep] - smooth[keep]))}, '
              f'{early} samples before x / v(0)')
        check(f'nmo then inmo is zero before the turn\'s moveout time '
              f'({name})', not np.any(got[dark]),
              f'{int(np.count_nonzero(got[dark]))} samples not zero')
        check(f'nmo then inmo counts the same corner ({name})',
              m is not None and int(m.group(1)) == int(corner.sum()),
              f'wanted {int(corner.sum())}: {q.stderr}')
        if dbl:
            ref = inmo_ref(nmo_ref(smooth, t, x, vel), t, x, vel)
            check(f'nmo then inmo with the rising velocity matches numpy '
                  f'float64 to {DTOL:g}',
                  got.dtype == np.float64 and np.allclose(got, ref, **tol),
                  f'max diff {np.max(np.abs(got - ref))}')

        ## and the reverse, inmo then nmo with a stretch mute: the flat
        ## gather comes back wherever the mute keeps data, and the
        ## mute takes the whole folded corner on this grid
        p = run(build, 'inmo', f'vel={vfile}', ssrc, out=mid)
        q = run(build, 'nmo', f'vel={vfile}', 'str=2', mid, out=back)
        check(f'inmo then nmo runs with the rising velocity ({name})',
              p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
        if p.returncode == 0 and q.returncode == 0:
            got  = read_output(back)
            keep = np.array([(tm <= 2.0 * t) & (tm <= t[-1] - d1)
                             for tm in tmaps])
            check(f'inmo then nmo returns the flat gather where the '
                  f'stretch mute keeps it ({name})',
                  not np.any(keep & corner)
                  and np.allclose(got[keep], smooth[keep],
                                  rtol=0.02, atol=0.02),
                  f'max diff {np.max(np.abs(got[keep] - smooth[keep]))}, '
                  f'{int((keep & corner).sum())} kept in the corner')

    ## an offset whose map never rises again has no branch to invert:
    ## its trace is zero and counted whole
    far  = work / 'inm_far.rsf'
    fout = work / 'inm_far_out.rsf'
    write_input(far, arr[:2], [rsf.Axis(n1, d1, 0.0, 'Time', 's'),
                               rsf.Axis(2, 1e6, 0.0, 'Offset', 'm')])
    p = run(build, 'inmo', f'vel={rsrc}', far, out=fout)
    m = count.match(p.stderr)
    check('inmo zeroes an offset whose map never rises, and counts it whole',
          p.returncode == 0 and m is not None and int(m.group(1)) == n1
          and not np.any(read_output(fout)[1])
          and np.allclose(read_output(fout)[0], arr[0], rtol=1e-5, atol=1e-6),
          p.stderr)


## issue #440: a velocity in blocks makes the map turn back past its
## minimum at each upward jump, at the far offsets. a sample whose
## moveout time a deeper sample reaches again is zeroed (the corner of
## issue #259, and past the turn a band before each jump), the rest is
## inverted between kept neighbours, interpolated in moveout time, and
## the bands are counted on a line of their own. on the issue's grid:
## its step of 0.1 km/s, a step of 0.5 km/s, and a staircase.

def inmo_kept(tmap):
    '''the samples whose moveout time lies below that of every deeper
    sample; the last is always kept (issue #440).'''
    low  = np.minimum.accumulate(tmap[::-1])[::-1]
    kept = np.ones(len(tmap), dtype=bool)
    kept[:-1] = tmap[:-1] < low[1:]
    return kept


def inmo_blocks_ref(arr, t, x, vel):
    '''the inversion read from the kept samples alone.'''
    out = np.zeros_like(arr, dtype='=f8')
    for j, xj in enumerate(x):
        tmap = np.sqrt(t ** 2 + (xj / vel) ** 2)
        k = inmo_turn(tmap)
        if k == len(t) - 1:
            continue
        kept = inmo_kept(tmap)
        v = np.interp(t, tmap[kept], arr[j][kept].astype('=f8'))
        out[j] = np.where((t < tmap[k]) | (t > tmap[-1]), 0.0, v)
    return out


def inmo_bands(t, x, vel):
    '''the corner and the bands of each offset, and the line that
    counts the bands, as the tool should print it.'''
    n1, d1 = len(t), t[1] - t[0]
    tmaps  = [np.sqrt(t ** 2 + (xj / vel) ** 2) for xj in x]
    corner = np.zeros((len(x), n1), dtype=bool)
    band   = np.zeros((len(x), n1), dtype=bool)
    wide, iwide, jwide = 0, 0, 0
    for j, tm in enumerate(tmaps):
        k = inmo_turn(tm)
        corner[j, :k] = True
        if k == n1 - 1:
            corner[j, :] = True
            continue
        band[j, k + 1:] = ~inmo_kept(tm)[k + 1:]
        run_ = 0
        for i in range(k + 1, n1):
            run_ = run_ + 1 if band[j, i] else 0
            if run_ > wide:
                wide, iwide, jwide = run_, i - run_ + 1, j
    nb, nback = int(band.sum()), int(band.any(axis=1).sum())
    line = None
    if nback:
        a = round(t[0] + iwide * d1, 9)
        b = round(t[0] + (iwide + wide - 1) * d1, 9)
        line = (f'inmo: zeroed {nb} sample{"s" if nb != 1 else ""} before '
                f'the moveout map turns back past its minimum, which it '
                f'does at {nback} of {len(x)} offsets, at most {wide} in '
                f'a row, ' + (f'at zero-offset time {a:g}' if wide == 1 else
                              f'from zero-offset time {a:g} to {b:g}')
                + f' at offset {round(x[jwide], 9):g}')
    return tmaps, corner, band, line


def nmo_twice_line(t, x, vel, mute=0.0):
    '''the line nmo prints for the input times it writes twice: inmo's
    bands, less the samples the stretch mute or the end of the trace
    zeroes, in inmo's wording (issue #440); None when there are none.'''
    n1, d1 = len(t), t[1] - t[0]
    nb, nback, wide, iwide, jwide = 0, 0, 0, 0, 0
    for j, xj in enumerate(x):
        tm   = np.sqrt(t ** 2 + (xj / vel) ** 2)
        k    = inmo_turn(tm)
        band = np.zeros(n1, dtype=bool)
        band[k + 1:] = ~inmo_kept(tm)[k + 1:]
        band &= (tm - t[0]) / d1 <= n1 - 1
        if mute:
            band &= ~(tm > mute * t)
        run_ = 0
        for i in range(k + 1, n1):
            run_ = run_ + 1 if band[i] else 0
            if run_ > wide:
                wide, iwide, jwide = run_, i - run_ + 1, j
        nb    += int(band.sum())
        nback += bool(band.any())
    if not nback:
        return None
    a = round(t[0] + iwide * d1, 9)
    b = round(t[0] + (iwide + wide - 1) * d1, 9)
    return (f'nmo: wrote twice the input times of {nb} '
            f'sample{"s" if nb != 1 else ""} before the moveout map turns '
            f'back past its minimum, which it does at {nback} of {len(x)} '
            f'offsets, at most {wide} in a row, '
            + (f'at zero-offset time {a:g}' if wide == 1 else
               f'from zero-offset time {a:g} to {b:g}')
            + f' at offset {round(x[jwide], 9):g}')


def test_inmo_blocks(build, work):
    rng = np.random.default_rng(20261213)
    ## the issue's grid with o2=0, one trace more: an offset o2 + j d2
    ## is contracted into one rounding by the compiler and not by
    ## numpy, and the two differ in the last bit
    n1, d1, n2, d2, o2 = 500, 0.004, 49, 0.025, 0.0
    t    = d1 * np.arange(n1)
    x    = o2 + d2 * np.arange(n2)
    axes = [rsf.Axis(n1, d1, 0.0, 'Time', 's'),
            rsf.Axis(n2, d2, o2, 'Offset', 'km')]
    vt   = [rsf.Axis(n1, d1, 0.0, 'Time', 's')]
    idx  = np.arange(n1)
    arr  = rng.standard_normal((n2, n1)).astype('=f4')
    a64  = fine64(rng, (n2, n1))
    src, src8 = work / 'inb_in.rsf', work / 'inb_in64.rsf'
    write_input(src, arr, axes)
    write_double(src8, a64, axes)
    count = re.compile(r'^inmo: zeroed (\d+) samples? before the turn ')
    bump  = sum(np.exp(-((t - c) / 0.03) ** 2)
                for c in (0.3, 0.6, 0.95, 1.05, 1.4, 1.8))
    smooth = np.tile(bump, (n2, 1)).astype('=f4')
    ssrc   = work / 'inb_smooth.rsf'
    write_input(ssrc, smooth, axes)

    for name, vel, want_corner in [
            ('the step of 0.1 km/s at 1 s',
             np.where(idx < 250, 2.0, 2.1), False),
            ('a step of 0.5 km/s at 1 s',
             np.where(idx < 250, 2.0, 2.5), False),
            ('a staircase of 0.3 km/s every 0.4 s',
             1.5 + 0.3 * np.minimum(idx // 100, 4), True)]:
        vel   = vel.astype('=f4')
        vfile = work / 'inb_vel.rsf'
        write_input(vfile, vel, vt)
        vel   = vel.astype('=f8')
        tmaps, corner, band, line = inmo_bands(t, x, vel)
        zeroed = corner | band
        ## the tool goes from moveout time to t0 and back to a sample
        ## position, numpy straight across in moveout time: on a 2 s
        ## trace of random samples that costs up to some 3e-13, so the
        ## double check is held to 1e-12, not DTOL
        for kind, dsrc, dat, put_in in [('float',  src,  arr, write_input),
                                        ('double', src8, a64, write_double)]:
            tol = dict(rtol=1e-12, atol=1e-12) if kind == 'double' else \
                dict(rtol=1e-5, atol=1e-6)
            out = work / f'inb_out_{kind}.rsf'
            p = run(build, 'inmo', f'vel={vfile}', dsrc, out=out)
            check(f'inmo takes {name} ({kind})',
                  p.returncode == 0 and line is not None,
                  f'exit {p.returncode}: {p.stderr}')
            if p.returncode != 0:
                continue
            lines = p.stderr.splitlines()
            m = count.match(lines[0]) if want_corner else None
            check(f'inmo counts the bands of {name} on a line of their own '
                  f'({kind})',
                  lines[-1] == line and len(lines) == 1 + want_corner
                  and (not want_corner or (
                      m is not None and int(m.group(1)) == int(corner.sum()))),
                  f'wanted "{line}" (corner {int(corner.sum())}): {p.stderr}')
            got = read_output(out)
            ref = inmo_blocks_ref(dat, t, x, vel)
            check(f'inmo with {name} matches numpy ({kind})',
                  got.shape == ref.shape and np.allclose(got, ref, **tol),
                  f'max diff {np.max(np.abs(got - ref))}')
            zsrc = work / f'inb_zero_{kind}.rsf'
            zout = work / f'inb_zero_out_{kind}.rsf'
            put_in(zsrc, np.where(zeroed, 0.0, dat), axes)
            q = run(build, 'inmo', f'vel={vfile}', zsrc, out=zout)
            check(f'inmo with {name} reads no sample it zeroes ({kind})',
                  q.returncode == 0 and np.array_equal(read_output(zout), got),
                  q.stderr)

        ## nmo then inmo returns the smooth gather from each offset's
        ## earliest moveout time to the last time nmo read inside the
        ## data, the times reached twice included, to the tolerance of
        ## the round trip of a constant velocity
        mid, back = work / 'inb_mid.rsf', work / 'inb_back.rsf'
        p = run(build, 'nmo', f'vel={vfile}', ssrc, out=mid)
        q = run(build, 'inmo', f'vel={vfile}', mid, out=back)
        check(f'nmo then inmo runs with {name}',
              p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
        ## nmo wrote the input times of inmo's bands twice, and says so
        ## on one line in inmo's wording, the same count and places
        ## (issue #440); the corner of issue #259 is not counted
        want = nmo_twice_line(t, x, vel)
        check(f'nmo counts the input times it writes twice with {name}',
              want is not None and p.stderr == want + '\n' and
              want.split(' of ', 1)[1] == line.split('zeroed ', 1)[1],
              f'wanted "{want}" beside "{line}": {p.stderr}')
        if p.returncode == 0 and q.returncode == 0:
            got  = read_output(back)
            keep = np.array([(t >= tm[inmo_turn(tm)]) &
                             (t <= tm[tm <= t[-1]].max()) for tm in tmaps])
            ## the output samples nearest the moveout times of the band
            ## samples: reached again deeper, and read from there
            twice = np.zeros((n2, n1), dtype=bool)
            for j, (tm, b) in enumerate(zip(tmaps, band)):
                oi = np.rint(tm[b] / d1).astype(int)
                twice[j, oi[oi < n1]] = True
            err = np.abs(got - smooth)
            check(f'nmo then inmo returns the gather with {name}',
                  np.any(twice & keep) and
                  np.allclose(got[keep], smooth[keep], rtol=0.02, atol=0.02),
                  f'max error {err[keep].max()}, '
                  f'{int((twice & keep).sum())} samples reached twice')

        ## and inmo then nmo returns the flat gather at each kept sample
        ## where the stretch mute keeps it and whose moveout time is a
        ## sample clear of the zeroed region and of every band
        p = run(build, 'inmo', f'vel={vfile}', ssrc, out=mid)
        q = run(build, 'nmo', f'vel={vfile}', 'str=2', mid, out=back)
        check(f'inmo then nmo runs with {name}',
              p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
        want = nmo_twice_line(t, x, vel, mute=2.0)
        check(f'nmo under str=2 leaves the muted samples out of its count '
              f'with {name}',
              q.stderr == ('' if want is None else want + '\n'),
              f'wanted "{want}": {q.stderr}')
        if p.returncode == 0 and q.returncode == 0:
            got  = read_output(back)
            keep = np.zeros((n2, n1), dtype=bool)
            for j, tm in enumerate(tmaps):
                k  = inmo_turn(tm)
                kk = np.where(inmo_kept(tm))[0]
                kk = kk[kk >= k]
                ok = (tm <= 2.0 * t) & (tm <= t[-1] - d1) & (tm >= tm[k] + d1)
                for c, b in zip(kk[:-1], kk[1:]):
                    if b > c + 1:
                        ok &= (tm + d1 < tm[c]) | (tm - d1 > tm[b])
                keep[j, kk] = ok[kk]
            check(f'inmo then nmo returns the flat gather with {name}',
                  not np.any(keep & zeroed) and np.any(keep) and
                  np.allclose(got[keep], smooth[keep], rtol=0.02, atol=0.02),
                  f'max error {np.max(np.abs(got[keep] - smooth[keep]))}, '
                  f'{int((keep & zeroed).sum())} kept among the zeroed')


## ---- velan ---------------------------------------------------------
## the semblance panel against a numpy rendition of the same scan,
## and the closed form: a gather built at one velocity peaks at it.

def velan_ref(arr, t, x, vgrid, rect, direct=False):
    '''the panel with its window sums as differences of prefix sums,
    or, with direct=True, summed over each window's own terms.'''
    n1 = t.size
    out = np.zeros((vgrid.size, n1))
    for k, v in enumerate(vgrid):
        stk = np.zeros(n1)
        nrg = np.zeros(n1)
        for j, xj in enumerate(x):
            th = np.sqrt(t ** 2 + (xj / v) ** 2)
            s = np.interp(th, t, arr[j].astype('=f8'))
            s = np.where(th > t[-1], 0.0, s)
            stk += s
            nrg += s * s
        i = np.arange(n1)
        lo = np.maximum(i - rect + 1, 0)
        hi = np.minimum(i + rect - 1, n1 - 1)
        if direct:
            num = np.array([np.sum(stk[a:b + 1] ** 2)
                            for a, b in zip(lo, hi)])
            den = arr.shape[0] * np.array([np.sum(nrg[a:b + 1])
                                           for a, b in zip(lo, hi)])
        else:
            pn  = np.concatenate([[0.0], np.cumsum(stk ** 2)])
            pd  = np.concatenate([[0.0], np.cumsum(nrg)])
            num = pn[hi + 1] - pn[lo]
            den = arr.shape[0] * (pd[hi + 1] - pd[lo])
        out[k] = np.where(den > 0, num / np.where(den > 0, den, 1.0), 0.0)
    return out


def test_velan(build, work):
    rng = np.random.default_rng(20260923)
    n1, n2, d1, d2 = 50, 6, 0.004, 50.0
    t = d1 * np.arange(n1)
    x = d2 * np.arange(n2)

    arr = rng.standard_normal((n2, n1)).astype('=f4')
    src = work / 'vel_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])

    v0, dv, nv, rect = 1400.0, 200.0, 5, 3
    out = work / 'vel_out.rsf'
    p = run(build, 'velan', f'v0={v0}', f'dv={dv}', f'nv={nv}',
            f'rect={rect}', src, out=out)
    check('velan runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = velan_ref(arr, t, x, v0 + dv * np.arange(nv), rect)
        got = read_output(out)
        ok = got.shape == ref.shape and np.allclose(
            got, ref, rtol=1e-4, atol=1e-5)
        detail = ''
        if not ok and got.shape == ref.shape:
            detail = f'max diff {np.max(np.abs(got - ref))}'
        check('velan matches numpy', ok, detail)

    ## the closed form: a smooth event laid on its own hyperbolas at
    ## v_true scans to its highest semblance at v_true.
    v_true, t0e = 1800.0, 0.1
    ev = np.zeros((n2, n1), dtype='=f4')
    for j, xj in enumerate(x):
        th = np.sqrt(t0e ** 2 + (xj / v_true) ** 2)
        ev[j] = np.exp(-((t - th) / 0.012) ** 2)
    esrc = work / 'vel_ev.rsf'
    write_input(esrc, ev, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    p = run(build, 'velan', 'v0=1400', 'dv=100', 'nv=9', 'rect=4',
            esrc, out=out)
    check('velan scans the built event', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        i0 = int(round(t0e / d1))
        row = got[:, i0]
        check('velan peaks at the velocity the event was built with',
              int(np.argmax(row)) == 4, f'panel row {row}')

    ## float64 in, float64 out (issue #195): the stack, the energy and
    ## their prefix sums were double already; now so are the samples
    ## they read and the panel they fill
    a64  = fine64(rng, (n2, n1))
    src8 = work / 'vel_in64.rsf'
    write_double(src8, a64, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    out = work / 'vel_out64.rsf'
    p = run(build, 'velan', f'v0={v0}', f'dv={dv}', f'nv={nv}',
            f'rect={rect}', src8, out=out)
    check('velan on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = velan_ref(a64, t, x, v0 + dv * np.arange(nv), rect)
        got = read_output(out)
        check('velan on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'velan on double matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')

    ## a double gather decaying as 1/t^2 (review of issue #195): each
    ## window is summed from its own terms, so a quiet window late in
    ## the trace keeps double accuracy that a difference of prefix
    ## sums over the whole trace loses. rect=1 is a window of one
    ## sample, rect=4 blocks of 7 that do not divide 400, rect=300 a
    ## window longer than the axis. held to 1e-12: at rect=1 nothing
    ## averages the rounding of the moveout time, which leaves the
    ## panel up to 1.3e-13 from numpy before any window sum.
    tol  = 1e-12
    nd   = 400
    td   = d1 * np.arange(nd)
    vg   = v0 + dv * np.arange(nv)
    dec  = fine64(rng, (n2, nd)) / (td + 0.004) ** 2
    src8 = work / 'vel_dec64.rsf'
    write_double(src8, dec, [
        rsf.Axis(nd, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    out = work / 'vel_dec64_out.rsf'
    for r in (1, 4, 300):
        p = run(build, 'velan', f'v0={v0}', f'dv={dv}', f'nv={nv}',
                f'rect={r}', src8, out=out)
        check(f'velan rect={r} on a decaying double gather runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = velan_ref(dec, td, x, vg, r, direct=True)
        got = read_output(out)
        check(f'velan rect={r} on a decaying double gather matches '
              f'direct window sums to {tol:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=tol, atol=tol),
              f'max diff {np.max(np.abs(got - ref))}')
    pre = velan_ref(dec, td, x, vg, 4)
    ref = velan_ref(dec, td, x, vg, 4, direct=True)
    check('velan [control] prefix sums miss the decaying gather by more '
          f'than {tol:g}', np.max(np.abs(pre - ref)) > 1e3 * tol,
          f'max diff {np.max(np.abs(pre - ref))}')


## ---- dix -----------------------------------------------------------
## both directions against their numpy one-liners on a smooth
## profile, and the exact round trip.

def test_dix(build, work):
    n1, d1, o1 = 40, 0.05, 0.05
    t = o1 + d1 * np.arange(n1)
    vint = (1500.0 + 900.0 * t + 200.0 * np.sin(3 * t)).astype('=f4')
    vrms_w = np.concatenate([[o1 * float(vint[0]) ** 2],
                             np.zeros(n1 - 1)])
    for i in range(1, n1):
        vrms_w[i] = vrms_w[i - 1] + float(vint[i]) ** 2 * d1
    vrms = np.sqrt(vrms_w / t)
    vrms[0] = vint[0]

    vsrc = work / 'dix_vint.rsf'
    write_input(vsrc, vint, [rsf.Axis(n1, d1, o1, 'Time', 's')])
    mid = work / 'dix_vrms.rsf'
    back = work / 'dix_back.rsf'

    p = run(build, 'dix', 'inv=y', vsrc, out=mid)
    check('dix inv=y runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(mid)
        check('dix inv=y matches the cumulative rms',
              np.allclose(got, vrms, rtol=1e-6, atol=1e-3),
              f'max diff {np.max(np.abs(got - vrms))}')

    q = run(build, 'dix', mid, out=back)
    check('dix runs on the rms it made', q.returncode == 0, q.stderr)
    if q.returncode == 0:
        got = read_output(back)
        check('dix round-trips the interval profile',
              np.allclose(got, vint, rtol=1e-4, atol=1e-2),
              f'max diff {np.max(np.abs(got - vint))}')

    ## float64 in, float64 out (issue #195): both directions against
    ## numpy in float64 on values float32 cannot hold, and the exact
    ## round trip held to a double tolerance, not float's 1e-4
    rng  = np.random.default_rng(20261203)
    v64  = 1500.0 + 900.0 * t + 200.0 * np.sin(3 * t) + fine64(rng, n1)
    w64  = np.cumsum(np.concatenate([[o1 * v64[0] ** 2],
                                     v64[1:] ** 2 * d1]))
    r64  = np.sqrt(w64 / t)
    r64[0] = v64[0]
    i64  = np.concatenate([[r64[0]], np.sqrt(
        (t[1:] * r64[1:] ** 2 - t[:-1] * r64[:-1] ** 2) / d1)])
    vsrc = work / 'dix_vint64.rsf'
    write_double(vsrc, v64, [rsf.Axis(n1, d1, o1, 'Time', 's')])
    mid  = work / 'dix_vrms64.rsf'
    back = work / 'dix_back64.rsf'
    p = run(build, 'dix', 'inv=y', vsrc, out=mid)
    check('dix inv=y on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(mid)
        check('dix inv=y on double writes native_double',
              out_format(mid) == 'native_double', out_format(mid))
        check(f'dix inv=y on double matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and
              np.allclose(got, r64, rtol=DTOL, atol=0.0),
              f'max diff {np.max(np.abs(got - r64))}')
    q = run(build, 'dix', mid, out=back)
    check('dix on double runs', q.returncode == 0, q.stderr)
    if q.returncode == 0:
        got = read_output(back)
        r_in = read_output(mid)
        ref  = np.concatenate([[r_in[0]], np.sqrt(
            (t[1:] * r_in[1:] ** 2 - t[:-1] * r_in[:-1] ** 2) / d1)])
        check('dix on double writes native_double',
              out_format(back) == 'native_double', out_format(back))
        check(f'dix on double matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and
              np.allclose(got, ref, rtol=DTOL, atol=0.0),
              f'max diff {np.max(np.abs(got - ref))}')
        check('dix round-trips the double profile to 1e-12',
              np.allclose(got, v64, rtol=1e-12, atol=0.0) and
              np.allclose(i64, v64, rtol=1e-12, atol=0.0),
              f'max diff {np.max(np.abs(got - v64))}')


## ---- slant ---------------------------------------------------------
## the stack against a numpy rendition, the closed form of a linear
## event, and the operator test: <L d, m> = <d, L' m> to near float
## precision, which no plausible-but-transposed implementation
## survives.

## the trace is zero past either end (issue #265): each trace is read
## with one zero sample padded at each end, so a line less than one
## sample outside shares with the end sample, and the adjoint spreads
## into the padded trace and drops the pads.

def slant_fwd(d, t, x, p):
    n1 = t.size
    dt = t[1] - t[0]
    out = np.zeros((p.size, n1))
    for k, pk in enumerate(p):
        for j, xj in enumerate(x):
            q = np.arange(n1) + pk * xj / dt
            fl = np.floor(q)
            m = np.clip(fl.astype(int), -1, n1 - 1) + 1
            f = q - fl
            valid = (q > -1) & (q < n1)
            tr = np.concatenate(([0.0], d[j].astype('=f8'), [0.0]))
            out[k] += np.where(valid, (1 - f) * tr[m] + f * tr[m + 1], 0.0)
    return out


def slant_adj(mm, t, x, p):
    n1 = t.size
    dt = t[1] - t[0]
    out = np.zeros((x.size, n1 + 2))
    for k, pk in enumerate(p):
        for j, xj in enumerate(x):
            q = np.arange(n1) + pk * xj / dt
            fl = np.floor(q)
            m = np.clip(fl.astype(int), -1, n1 - 1) + 1
            f = q - fl
            valid = (q > -1) & (q < n1)
            src = np.where(valid, mm[k].astype('=f8'), 0.0)
            np.add.at(out[j], m, (1 - f) * src)
            np.add.at(out[j], m + 1, f * src)
    return out[:, 1:-1]


def test_slant(build, work):
    rng = np.random.default_rng(20260924)
    n1, n2, d1, d2 = 40, 6, 0.004, 100.0
    t = d1 * np.arange(n1)
    x = d2 * np.arange(n2)
    p0, dp, npp = -0.0004, 0.0002, 5
    pgrid = p0 + dp * np.arange(npp)

    d = rng.standard_normal((n2, n1)).astype('=f4')
    dsrc = work / 'sl_d.rsf'
    write_input(dsrc, d, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])

    out = work / 'sl_m.rsf'
    p = run(build, 'slant', f'p0={p0}', f'dp={dp}', f'np={npp}',
            dsrc, out=out)
    check('slant forward runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got_m = read_output(out)
    ref_m = slant_fwd(d, t, x, pgrid)
    check('slant forward matches numpy',
          np.allclose(got_m, ref_m, rtol=1e-5, atol=1e-5),
          f'max diff {np.max(np.abs(got_m - ref_m))}')

    ## the adjoint through the tool, on an independent random panel
    ## written with the keys the forward records.
    mm = rng.standard_normal((npp, n1)).astype('=f4')
    msrc = work / 'sl_mm.rsf'
    write_input(msrc, mm, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(npp, dp, p0, 'Slope', 's/m')])
    back = work / 'sl_back.rsf'
    q = run(build, 'slant', 'inv=y', 'x0=0', f'dx={d2}', f'nx={n2}',
            msrc, out=back)
    check('slant adjoint runs', q.returncode == 0, q.stderr)
    if q.returncode != 0:
        return
    got_d = read_output(back)
    ref_d = slant_adj(mm, t, x, pgrid)
    check('slant adjoint matches numpy',
          np.allclose(got_d, ref_d, rtol=1e-5, atol=1e-5),
          f'max diff {np.max(np.abs(got_d - ref_d))}')

    lhs = float(np.sum(got_m.astype('=f8') * mm.astype('=f8')))
    rhs = float(np.sum(d.astype('=f8') * got_d.astype('=f8')))
    check('slant passes the dot-product test',
          np.isclose(lhs, rhs, rtol=1e-4), f'{lhs} vs {rhs}')

    ## float64 in, float64 out (issue #195): a double gather is held and
    ## its lines summed in double, the forward and the adjoint alike,
    ## where a float one sums each line into a float trace; the pair
    ## then passes the dot-product test to double precision
    d64  = fine64(rng, (n2, n1))
    m64  = fine64(rng, (npp, n1))
    dsrc8, msrc8 = work / 'sl_d64.rsf', work / 'sl_mm64.rsf'
    write_double(dsrc8, d64, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'm')])
    write_double(msrc8, m64, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(npp, dp, p0, 'Slope', 's/m')])
    out8, back8 = work / 'sl_m64.rsf', work / 'sl_back64.rsf'
    p = run(build, 'slant', f'p0={p0}', f'dp={dp}', f'np={npp}', dsrc8,
            out=out8)
    q = run(build, 'slant', 'inv=y', 'x0=0', f'dx={d2}', f'nx={n2}', msrc8,
            out=back8)
    check('slant forward and adjoint on double run',
          p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        g8, b8 = read_output(out8), read_output(back8)
        r8, a8 = slant_fwd(d64, t, x, pgrid), slant_adj(m64, t, x, pgrid)
        check('slant forward and adjoint on double write native_double',
              out_format(out8) == 'native_double' and
              out_format(back8) == 'native_double',
              f'{out_format(out8)} {out_format(back8)}')
        check(f'slant forward on double matches numpy float64 to {DTOL:g}',
              g8.dtype == np.float64 and g8.shape == r8.shape and
              np.allclose(g8, r8, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(g8 - r8)) if g8.shape == r8.shape else g8.shape}')
        check(f'slant adjoint on double matches numpy float64 to {DTOL:g}',
              b8.dtype == np.float64 and b8.shape == a8.shape and
              np.allclose(b8, a8, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(b8 - a8)) if b8.shape == a8.shape else b8.shape}')
        lhs = float(np.sum(g8 * m64))
        rhs = float(np.sum(d64 * b8))
        check('slant on double passes the dot-product test to 1e-12',
              np.isclose(lhs, rhs, rtol=1e-12), f'{lhs} vs {rhs}')
    p = run(build, 'slant', 'inv=y', out8, out=back8)
    check('slant inv=y takes the double panel back to a double gather on '
          'the offsets the forward recorded',
          p.returncode == 0 and out_format(back8) == 'native_double' and
          read_output(back8).shape == d64.shape, p.stderr)
    p = run(build, 'slant', f'p0={p0}', f'dp={dp}', f'np={npp}', dsrc,
            out=out8)
    check('slant [control] a float gather still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)

    slant_ends(build, work)


## issue #265, on the grid of examples/slant_stack: p x / d1 is a
## whole number for many lines, so they end exactly on the last sample
## of a trace or start on the first, where the range test kept or
## dropped that sample whole on the last bit of the slope. One unit
## in the last place of dp= or p0= moves the panel by rounding only,
## dp= up by 1e-9 moves it no more than its lines move, and the pair
## passes the dot-product test there.

def slant_ends(build, work):
    rng = np.random.default_rng(265)
    n1, n2, d1, d2 = 300, 48, 0.004, 0.025
    p0, dp, npp    = -0.6, 0.02, 61
    t     = d1 * np.arange(n1)
    x     = d2 * np.arange(n2)
    pgrid = p0 + dp * np.arange(npp)

    ## p x / d1 = (k - 30) j / 8 here: the lines that meet a trace end
    ## exactly, counted in whole numbers
    exact = sum(1 for k in range(npp) for j in range(1, n2)
                if (k - 30) * j % 8 == 0 and abs((k - 30) * j) // 8 < n1)
    check('slant [control] lines of the example grid meet a trace end '
          'exactly', exact > 0, f'{exact} lines')

    d = rng.standard_normal((n2, n1)).astype('=f4')
    dsrc = work / 'sl_e_d.rsf'
    write_input(dsrc, d, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(n2, d2, 0.0, 'Offset', 'km')])

    def panel(name, *scan):
        out = work / f'sl_e_{name}.rsf'
        p = run(build, 'slant', *scan, dsrc, out=out)
        check(f'slant {" ".join(scan)} runs', p.returncode == 0, p.stderr)
        return read_output(out).astype('=f8') if p.returncode == 0 else None

    base = panel('base', f'p0={p0}', f'dp={dp}', f'np={npp}')
    if base is None:
        return
    ref_m = slant_fwd(d, t, x, pgrid)
    check('slant forward matches numpy where lines meet the trace ends',
          np.allclose(base, ref_m, rtol=1e-5, atol=1e-5),
          f'max diff {np.max(np.abs(base - ref_m))}')

    rounding = 1e-5 * np.abs(base).max()
    up_dp    = float(np.nextafter(dp, 1.0))
    down_p0  = float(np.nextafter(p0, -1.0))
    for key, scan in (('dp', (f'p0={p0}', f'dp={up_dp}', f'np={npp}')),
                      ('p0', (f'p0={down_p0}', f'dp={dp}', f'np={npp}'))):
        ulp = panel(f'ulp_{key}', *scan)
        if ulp is not None:
            moved = np.abs(ulp - base)
            check(f'slant: one unit in the last place of {key}= moves no '
                  f'sample by more than rounding',
                  moved.max() <= rounding,
                  f'{int(np.sum(moved > rounding))} samples moved, the '
                  f'largest by {moved.max():.4f}; rounding {rounding:.1e}')

    ## a change that is not rounding: slope k moves by k ddp and its
    ## line on trace j by k ddp x_j / d1 samples, so no sample of
    ## column k may move by more than that times the steepest step of
    ## trace j between its zero pads.
    near  = 0.020000001
    ddp   = near - dp
    steep = np.abs(np.diff(np.pad(d.astype('=f8'), ((0, 0), (1, 1))),
                           axis=1)).max(axis=1)
    bound = np.array([np.sum(k * ddp * x / d1 * steep) for k in range(npp)])
    moved_p = panel('near', f'p0={p0}', f'dp={near}', f'np={npp}')
    if moved_p is not None:
        moved = np.abs(moved_p - base).max(axis=1)
        check('slant: dp= up by 1e-9 moves each slope no more than its '
              'lines move', np.all(moved <= 1.01 * bound + rounding),
              f'worst move over its bound {np.max(moved / (bound + rounding)):.2f}')

    yy = rng.standard_normal((npp, n1)).astype('=f4')
    ysrc = work / 'sl_e_y.rsf'
    write_input(ysrc, yy, [
        rsf.Axis(n1, d1, 0.0, 'Time', 's'),
        rsf.Axis(npp, dp, p0, 'Slope', 's/km')])
    back = work / 'sl_e_back.rsf'
    q = run(build, 'slant', 'inv=y', 'x0=0', f'dx={d2}', f'nx={n2}',
            ysrc, out=back)
    check('slant adjoint runs on the example grid', q.returncode == 0,
          q.stderr)
    if q.returncode != 0:
        return
    lty   = read_output(back).astype('=f8')
    ref_d = slant_adj(yy, t, x, pgrid)
    check('slant adjoint matches numpy where lines meet the trace ends',
          np.allclose(lty, ref_d, rtol=1e-5, atol=1e-5),
          f'max diff {np.max(np.abs(lty - ref_d))}')
    lhs = float(np.sum(base * yy.astype('=f8')))
    rhs = float(np.sum(d.astype('=f8') * lty))
    check('slant passes the dot-product test where lines meet the trace '
          'ends', np.isclose(lhs, rhs, rtol=1e-5), f'{lhs} vs {rhs}')


## ---- the trace axis of a SEG-Y read --------------------------------
## nmo, inmo, mutter, velan and slant take the offset of a trace from
## o2 and d2. after convert from=segy to=rsf axis 2 is the trace number
## (label2="Trace", no unit): each of the five says so in one line on
## stderr, naming the put that sets offsets, and runs as it did, the
## same samples at exit 0. a gather with offsets on axis 2, or any
## axis 2 that is not labeled Trace without a unit, gets no line
## (issue #284).

def test_trace_axis(build, work):
    import io

    from gabbro.io import convert

    n1, n2, d1 = 100, 6, 0.004
    t   = d1 * np.arange(n1)                        # [s]
    x   = 0.1 + 0.1 * np.arange(n2)                 # [km]
    arg = (np.pi * 25.0 * (t[None, :]
                           - np.sqrt(0.04 + (x[:, None] / 2.0) ** 2))) ** 2
    arr = ((1.0 - 2.0 * arg) * np.exp(-arg)).astype('=f4')
    tax = rsf.Axis(n1, d1, 0.0, 'Time', 's')

    ## the gather goes to SEG-Y and is read back, as a field file is
    gather, sgy, read = (work / f'ta_{n}' for n in
                         ('gather.rsf', 'line.sgy', 'read.rsf'))
    write_input(gather, arr, [tax, rsf.Axis(n2, 0.1, 0.1, 'Offset', 'km')])
    with contextlib.redirect_stderr(io.StringIO()) as said:
        rc = (convert.main(['from=rsf', 'to=segy', str(gather), str(sgy)])
              or convert.main(['from=segy', 'to=rsf', str(sgy), str(read),
                               'hdr=none', 'pack=y']))
    check('trace axis: the gather goes to SEG-Y and is read back', rc == 0,
          said.getvalue())
    if rc != 0:
        return
    ax2 = rsf.open(read).axes[1]
    check('trace axis: the read leaves label2="Trace", no unit, o2=0, d2=1',
          ax2.label == 'Trace' and not ax2.unit and ax2.o == 0.0
          and ax2.d == 1.0, f'{ax2}')

    ## the samples of the read on axes that carry no trace label: the
    ## same o2 and d2 under an offset's name, and the other ways an
    ## axis 2 falls short of the reader's (a unit, no label at all)
    quiet = {}
    for name, label, unit in (('offset', 'Offset', 'km'),
                              ('unit',   'Trace',  'km'),
                              ('bare',   None,     None),
                              ('nounit', 'Offset', None)):
        quiet[name] = work / f'ta_{name}.rsf'
        write_input(quiet[name], arr, [tax, rsf.Axis(n2, 1.0, 0.0, label,
                                                     unit)])

    for tool, args in (('nmo',    ['v=2']),
                       ('inmo',   ['v=2']),
                       ('mutter', ['t0=0.1', 'v0=2']),
                       ('velan',  ['v0=1.5', 'dv=0.1', 'nv=11']),
                       ('slant',  ['p0=0', 'dp=0.1', 'np=11'])):
        out = work / f'ta_{tool}.rsf'
        p   = run(build, tool, *args, read, out=out)
        line = p.stderr.splitlines()
        check(f'{tool} on a SEG-Y read says in one line that axis 2 is a '
              f'trace number, and how to put offsets on it',
              len(line) == 1 and line[0].startswith(f'{tool}: axis 2 ')
              and 'trace number' in line[0] and 'label2="Trace"' in line[0]
              and 'put o2= d2=' in line[0], repr(p.stderr))
        check(f'{tool} on a SEG-Y read still exits 0', p.returncode == 0,
              p.stderr)
        got = read_output(out) if p.returncode == 0 else None
        for name, src in quiet.items():
            ref = work / f'ta_{tool}_{name}.rsf'
            q   = run(build, tool, *args, src, out=ref)
            check(f'{tool} is silent on an axis 2 that is not the '
                  f"reader's ({name})",
                  q.returncode == 0 and q.stderr == '', repr(q.stderr))
            if name == 'offset' and got is not None and q.returncode == 0:
                check(f'{tool} on a SEG-Y read writes the samples it wrote '
                      f'before', np.array_equal(got, read_output(ref)),
                      'the samples differ from the same o2 and d2 under '
                      'label2="Offset"')
        q = run(build, tool, *args, gather, out=work / f'ta_{tool}_g.rsf')
        check(f'{tool} is silent on a gather with offsets on axis 2',
              q.returncode == 0 and q.stderr == '', repr(q.stderr))

    ## what the line asks for ends it
    fixed = work / 'ta_fixed.rsf'
    p = run(build, 'put', 'o2=0.1', 'd2=0.1', 'label2=Offset', 'unit2=km',
            read, out=fixed)
    q = run(build, 'nmo', 'v=2', fixed, out=work / 'ta_nmo_fixed.rsf')
    check('nmo is silent once put has set the offsets and the label',
          p.returncode == 0 and q.returncode == 0 and q.stderr == '',
          p.stderr + q.stderr)


## ---- pwd -----------------------------------------------------------
## the destructor against a numpy rendition of the same clamped
## three-point stencil, constant and fielded, and the closed form:
## a linear ramp leaves exactly s minus its own slope.

def pwd_ref(d, slope):
    n2, n1 = d.shape
    out = np.zeros_like(d, dtype='=f8')
    i = np.arange(n1)
    c = np.clip(i, 1, n1 - 2)
    for j in range(n2 - 1):
        s = slope[j] if slope.ndim == 2 else slope
        u = i - s - c
        w0 = 0.5 * u * (u - 1.0)
        w1 = (1.0 - u) * (1.0 + u)
        w2 = 0.5 * u * (u + 1.0)
        left = d[j].astype('=f8')
        out[j] = d[j + 1] - (w0 * left[c - 1] + w1 * left[c]
                             + w2 * left[c + 1])
    return out


def test_pwd(build, work):
    rng = np.random.default_rng(20260925)
    n1, n2 = 30, 8
    d = rng.standard_normal((n2, n1)).astype('=f4')
    axes = [rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(n2, 25.0, 0.0, 'Distance', 'm')]
    src = work / 'pwd_in.rsf'
    write_input(src, d, axes)

    out = work / 'pwd_out.rsf'
    p = run(build, 'pwd', 'p=0.35', src, out=out)
    check('pwd constant slope runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = pwd_ref(d, np.float64(0.35))
        got = read_output(out)
        check('pwd constant slope matches numpy',
              np.allclose(got, ref, rtol=1e-5, atol=1e-6),
              f'max diff {np.max(np.abs(got - ref))}')

    dip = (0.8 * np.sin(np.linspace(0, 2, n2 * n1))
           .reshape(n2, n1)).astype('=f4')
    dsrc = work / 'pwd_dip.rsf'
    write_input(dsrc, dip, axes)
    p = run(build, 'pwd', f'dip={dsrc}', src, out=out)
    check('pwd dip field runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = pwd_ref(d, dip.astype('=f8'))
        got = read_output(out)
        check('pwd dip field matches numpy',
              np.allclose(got, ref, rtol=1e-5, atol=1e-6),
              f'max diff {np.max(np.abs(got - ref))}')

    ## the closed form: on the ramp t/d1 - p_true x (grid units), the
    ## residual at estimate s is (s - p_true) everywhere, edges too.
    p_true = 0.6
    i = np.arange(n1)
    ramp = np.stack([(i - p_true * j) for j in range(n2)])         .astype('=f4')
    rsrc = work / 'pwd_ramp.rsf'
    write_input(rsrc, ramp, axes)
    p = run(build, 'pwd', 'p=0.25', rsrc, out=out)
    check('pwd ramp runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        want = np.full((n2, n1), 0.25 - p_true)
        want[-1] = 0.0
        check('pwd ramp residual is s minus the true dip exactly',
              np.allclose(got, want, rtol=1e-5, atol=1e-5),
              f'max diff {np.max(np.abs(got - want))}')

    ## float64 in, float64 out (issue #195): a double input, a double
    ## dip= field, or both, and the two mixed cases, which promote to
    ## double, against the same stencil in numpy float64
    d64   = fine64(rng, (n2, n1))
    dip64 = (0.8 * np.sin(np.linspace(0, 2, n2 * n1)).reshape(n2, n1)
             + 1e-9)
    src8  = work / 'pwd_in64.rsf'
    dsrc8 = work / 'pwd_dip64.rsf'
    write_double(src8, d64, axes)
    write_double(dsrc8, dip64, axes)
    out = work / 'pwd_out64.rsf'
    for name, args, ref in [
        ('double input, p=',          ['p=0.35', src8],
         pwd_ref(d64, np.float64(0.35))),
        ('double input, double dip=', [f'dip={dsrc8}', src8],
         pwd_ref(d64, dip64)),
        ('float input, double dip=',  [f'dip={dsrc8}', src],
         pwd_ref(d.astype('=f8'), dip64)),
        ('double input, float dip=',  [f'dip={dsrc}', src8],
         pwd_ref(d64, dip.astype('=f8'))),
    ]:
        p = run(build, 'pwd', *args, out=out)
        check(f'pwd {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'pwd {name} writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'pwd {name} matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    p = run(build, 'pwd', f'dip={dsrc}', src, out=out)
    check('pwd [control] a float input and float dip= still write '
          'native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)

    ## a float input is held as float, four bytes a sample (#195): the
    ## input and the residual are whole in memory, so the double run's
    ## peak exceeds the float run's by at least half of 2 x 4 bytes a
    ## sample; float buffers held as double make the two peaks equal
    peaks = []
    big   = rng.standard_normal((8, 200_000))
    for name, fmt in (('pwd_mem32', 'native_float'),
                      ('pwd_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 1.0, 0.0, None, None)],
                        data_format=fmt) as w:
            w.array[:] = big
        rc, rss = peak_rss(build, 'pwd', ['p=0.3'], msrc,
                           work / f'{name}_out.rsf')
        check(f'pwd {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('pwd holds a float input as float: its peak memory is below '
          'the double run\'s by the float buffers',
          peaks[1] - peaks[0] >= 0.5 * 2 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


## ---- dip -----------------------------------------------------------
## the estimator against a numpy rendition of the same smoothed
## gauss-newton iteration, and the closed form: a sheared smooth
## field reads back its own constant slope. issue #250: on a plane
## wave the passes converge and stay converged, clean or noisy.

def dip_ref(d, rect1, rect2, niter, p0, pmax):
    n2, n1 = d.shape
    w = n2 - 1
    s = np.full((n2, n1), p0)
    i = np.arange(n1)
    c = np.clip(i, 1, n1 - 2)

    def box(v, r, axis):
        return box_sums(v, r, axis) if r > 1 else v

    ## the triangle, lag by lag: weights r-|k|, the lags off the panel
    ## dropped
    def tri(v, r, axis):
        if r == 1:
            return v
        v   = np.moveaxis(v, axis, -1)
        n   = v.shape[-1]
        out = np.zeros_like(v)
        for k in range(-(r - 1), r):
            if k >= 0:
                out[..., :n - k] += (r - k) * v[..., k:]
            else:
                out[..., -k:] += (r + k) * v[..., :n + k]
        return np.moveaxis(out, -1, axis)

    def tri2(v):
        return tri(tri(v, rect1, 1), rect2, 0)

    for _ in range(niter):
        num = np.zeros((w, n1))
        den = np.zeros((w, n1))
        for j in range(w):
            u = i - s[j] - c
            w0 = 0.5 * u * (u - 1.0)
            w1 = (1.0 - u) * (1.0 + u)
            w2 = 0.5 * u * (u + 1.0)
            g0, g1, g2 = -(u - 0.5), 2.0 * u, -(u + 0.5)
            left = d[j].astype('=f8')
            r = d[j + 1] - (w0 * left[c - 1] + w1 * left[c]
                            + w2 * left[c + 1])
            g = -(g0 * left[c - 1] + g1 * left[c] + g2 * left[c + 1])
            num[j] = -r * g
            den[j] = g * g
        num = box(box(num, rect1, 1), rect2, 0)
        den = box(box(den, rect1, 1), rect2, 0)
        ds = np.clip(np.where(den > 0, num / np.where(den > 0, den, 1),
                              0.0), -1.0, 1.0)
        s[:w] = np.clip(s[:w] + ds, -pmax, pmax)
        s[:w] = tri2(s[:w]) / tri2(np.ones((w, n1)))
    s[-1] = s[-2]
    return s


def test_dip(build, work):
    rng = np.random.default_rng(20260926)
    n1, n2 = 40, 10
    d = rng.standard_normal((n2, n1)).astype('=f4')
    axes = [rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(n2, 25.0, 0.0, 'Distance', 'm')]
    src = work / 'dip_in2.rsf'
    write_input(src, d, axes)

    for args, kw in [
        (['rect1=4'],
         dict(rect1=4, rect2=1, niter=5, p0=0.0, pmax=2.0)),
        (['rect1=6', 'rect2=3', 'niter=3', 'p0=0.2', 'pmax=1.5'],
         dict(rect1=6, rect2=3, niter=3, p0=0.2, pmax=1.5)),
    ]:
        out = work / 'dip_out2.rsf'
        p = run(build, 'dip', *args, src, out=out)
        check(f'dip {" ".join(args)} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = dip_ref(d, **kw)
        got = read_output(out)
        ok = np.allclose(got, ref, rtol=1e-4, atol=1e-4)
        detail = '' if ok else f'max diff {np.max(np.abs(got - ref))}'
        check(f'dip {" ".join(args)} matches numpy', ok, detail)

    ## the closed form: a smooth field sheared to a constant slope of
    ## 0.7 samples per trace reads back 0.7 in the interior. the
    ## wavenumber is gentle (0.1 rad per sample) because the
    ## three-point stencil's phase error grows as k^3; at 0.35 the
    ## bias is already several hundredths, honestly.
    p_true = 0.7
    t = np.arange(n1)
    sheared = np.stack([np.sin(0.1 * (t - p_true * j))
                        for j in range(n2)]).astype('=f4')
    ssrc = work / 'dip_sheared.rsf'
    write_input(ssrc, sheared, axes)
    out = work / 'dip_sh_out.rsf'
    p = run(build, 'dip', 'rect1=6', 'niter=8', ssrc, out=out)
    check('dip runs on the sheared field', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        core = got[1:-1, 4:-4]
        check('dip reads the shear slope in the interior',
              np.allclose(core, p_true, atol=0.02),
              f'range {core.min()} to {core.max()}')

    ## float64 in, float64 out (issue #195): a double input carries its
    ## slope field in double between passes, where a float input's is
    ## stored as float, so the numpy float64 iteration is matched to a
    ## double tolerance, not the 1e-4 above
    d64  = fine64(rng, (n2, n1))
    src8 = work / 'dip_in64.rsf'
    write_double(src8, d64, axes)
    out  = work / 'dip_out64.rsf'
    for args, kw in [
        (['rect1=4'],
         dict(rect1=4, rect2=1, niter=5, p0=0.0, pmax=2.0)),
        (['rect1=6', 'rect2=3', 'niter=3', 'p0=0.2', 'pmax=1.5'],
         dict(rect1=6, rect2=3, niter=3, p0=0.2, pmax=1.5)),
    ]:
        p = run(build, 'dip', *args, src8, out=out)
        check(f'dip {" ".join(args)} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = dip_ref(d64, **kw)
        got = read_output(out)
        check(f'dip {" ".join(args)} on double writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'dip {" ".join(args)} on double matches numpy float64 to '
              f'{DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    ## a double volume of three panels: axis 3 indexes panels, and
    ## each panel's slopes come from its own samples, so a double
    ## branch that read another panel's data fails here, where the
    ## 2-D cases above cannot see it
    rng3 = np.random.default_rng(20261205)
    d3   = fine64(rng3, (3, n2, n1))
    src3 = work / 'dip_in64_3d.rsf'
    out3 = work / 'dip_out64_3d.rsf'
    write_double(src3, d3, axes + [rsf.Axis(3, 1.0, 0.0, None, None)])
    p    = run(build, 'dip', 'rect1=4', 'rect2=2', src3, out=out3)
    check('dip rect1=4 rect2=2 on a double volume of three panels runs',
          p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = np.stack([dip_ref(d3[k], rect1=4, rect2=2, niter=5, p0=0.0,
                                pmax=2.0) for k in range(3)])
        got = read_output(out3)
        check('dip on a double volume writes native_double',
              out_format(out3) == 'native_double', out_format(out3))
        check(f'dip on a double volume matches numpy float64 panel by '
              f'panel to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    p = run(build, 'dip', 'rect1=4', src, out=out)
    check('dip [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)

    ## a float input and its slope field stay float (#195): the double
    ## run's peak exceeds the float run's by at least half of 2 x 4
    ## bytes a sample
    peaks = []
    big   = rng.standard_normal((8, 200_000))
    for name, fmt in (('dip_mem32', 'native_float'),
                      ('dip_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 1.0, 0.0, None, None)],
                        data_format=fmt) as w:
            w.array[:] = big
        rc, rss = peak_rss(build, 'dip', ['rect1=3', 'niter=1'], msrc,
                           work / f'{name}_out.rsf')
        check(f'dip {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('dip holds a float input as float: its peak memory is below '
          'the double run\'s by the float buffers',
          peaks[1] - peaks[0] >= 0.5 * 2 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')

    ## issue #250: a plane wave of slope 0.5, 25 samples a cycle. the
    ## 10th and 90th percentiles stay within 0.02 of the truth however
    ## many passes; a box over the update alone answered some
    ## wavelengths of the error with the opposite sign, and the
    ## estimate was at the cap by 50 passes.
    n1, n2 = 200, 40
    t      = np.arange(n1)
    plane  = np.stack([np.sin(2 * np.pi * (t - 0.5 * j) / 25)
                       for j in range(n2)]).astype('=f4')
    psrc   = work / 'dip_plane.rsf'
    write_input(psrc, plane, [rsf.Axis(n1, 1.0, 0.0, 'Time', 's'),
                              rsf.Axis(n2, 1.0, 0.0, 'Distance', 'm')])

    def est(src, *args):
        out = work / 'dip_plane_out.rsf'
        p   = run(build, 'dip', *args, src, out=out)
        check(f'dip {" ".join(args)} runs on {src.name}', p.returncode == 0,
              p.stderr)
        return read_output(out) if p.returncode == 0 else None

    got = {n: est(psrc, 'rect1=10', 'rect2=5', f'niter={n}')
           for n in (5, 20, 50, 51, 100)}
    got['small'] = est(psrc, 'rect1=2', 'niter=50')
    for key, args in [(5, 'rect1=10 rect2=5 niter=5'),
                      (20, 'rect1=10 rect2=5 niter=20'),
                      (50, 'rect1=10 rect2=5 niter=50'),
                      (100, 'rect1=10 rect2=5 niter=100'),
                      ('small', 'rect1=2 niter=50')]:
        if got[key] is None:
            continue
        lo, hi = np.percentile(got[key], [10, 90])
        check(f'dip {args} holds the plane wave within 0.02 of 0.5',
              abs(lo - 0.5) <= 0.02 and abs(hi - 0.5) <= 0.02,
              f'10th and 90th percentiles {lo} {hi}')

    ## a fixed point stays one: past 50 passes nothing moves
    if all(got[n] is not None for n in (50, 51, 100)):
        moved = max(np.max(np.abs(got[51] - got[50])),
                    np.max(np.abs(got[100] - got[50])))
        check('dip on the plane wave: passes 51 and 100 move nothing',
              moved <= 1e-6, f'largest move {moved}')

    ## the issue's seeded noise: the spread does not grow from 5 to 50
    ## passes; the control shows the passes do move the estimate
    nsrc = work / 'dip_plane_noisy.rsf'
    p    = run(build, 'noise', 'seed=3', 'var=0.04', psrc, out=nsrc)
    check('noise makes the noisy plane wave', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        noisy = {n: est(nsrc, 'rect1=10', 'rect2=5', f'niter={n}')
                 for n in (1, 5, 50)}
        if all(v is not None for v in noisy.values()):
            sp = {n: float(np.subtract(*np.percentile(v, [90, 10])))
                  for n, v in noisy.items()}
            check('dip on the noisy plane wave: the spread does not grow '
                  'from 5 to 50 passes', sp[50] <= sp[5],
                  f'90th less 10th percentile {sp[5]} at 5, {sp[50]} at 50')
            mv = abs(float(np.median(noisy[5]) - np.median(noisy[1])))
            check('[control] dip on the noisy plane wave: passes 2 to 5 '
                  'move the median', mv > 0.1, f'moved {mv}')

    ## the manual's ramp: one pass gives the exact answer, and more
    ## passes keep it
    ramp = np.array([[i - 0.5 * j for i in range(4)] for j in range(3)],
                    dtype='=f4')
    rsrc = work / 'dip_ramp.rsf'
    write_input(rsrc, ramp, [rsf.Axis(4, 1.0, 0.0, 'Time', 's'),
                             rsf.Axis(3, 1.0, 0.0, 'Distance', 'm')])
    for n in (1, 100):
        g = est(rsrc, 'rect1=2', f'niter={n}')
        if g is not None:
            check(f'dip rect1=2 niter={n} reads the ramp as 0.5 exactly',
                  np.all(g == 0.5), f'range {g.min()} to {g.max()}')


## ---- pwsmooth ------------------------------------------------------
## the dip-following triangle against a numpy rendition of the same
## walk, the ramp identity, and the p=0 reduction to a plain
## cross-trace triangle.

def pwsmooth_ref(d, slope, rect):
    n2, n1 = d.shape
    i = np.arange(n1)

    def read3(tr, qq):
        c = np.clip(np.floor(qq + 0.5).astype(int), 1, n1 - 2)
        u = qq - c
        return (0.5 * u * (u - 1) * tr[c - 1]
                + (1 - u) * (1 + u) * tr[c]
                + 0.5 * u * (u + 1) * tr[c + 1])

    def slope_at(j, qq):
        if slope.ndim == 0:
            return np.full(n1, float(slope))
        qc = np.clip(qq, 0, n1 - 1)
        k = np.clip(qc.astype(int), 0, n1 - 2)
        f = qc - k
        return (1 - f) * slope[j, k] + f * slope[j, k + 1]

    out = np.zeros_like(d, dtype='=f8')
    for j in range(n2):
        w0 = rect / (rect * rect)
        acc = w0 * d[j].astype('=f8')
        ws = np.full(n1, w0)
        q = i.astype('=f8')
        for m in range(1, rect):
            if j + m >= n2:
                break
            wm = (rect - m) / (rect * rect)
            q = q + slope_at(j + m - 1, q)
            acc += wm * read3(d[j + m].astype('=f8'), q)
            ws += wm
        q = i.astype('=f8')
        for m in range(1, rect):
            if j - m < 0:
                break
            wm = (rect - m) / (rect * rect)
            q = q - slope_at(j - m, q)
            acc += wm * read3(d[j - m].astype('=f8'), q)
            ws += wm
        out[j] = acc / ws
    return out


def test_pwsmooth(build, work):
    rng = np.random.default_rng(20260927)
    n1, n2 = 30, 8
    d = rng.standard_normal((n2, n1)).astype('=f4')
    axes = [rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(n2, 25.0, 0.0, 'Distance', 'm')]
    src = work / 'pws_in.rsf'
    write_input(src, d, axes)

    dipf = (0.6 * np.cos(np.linspace(0, 3, n2 * n1))
            .reshape(n2, n1)).astype('=f4')
    dsrc = work / 'pws_dip.rsf'
    write_input(dsrc, dipf, axes)

    out = work / 'pws_out.rsf'
    for args, slope in [
        (['p=0.4', 'rect=3'],        np.float64(0.4)),
        ([f'dip={dsrc}', 'rect=4'],  dipf.astype('=f8')),
    ]:
        p = run(build, 'pwsmooth', *args, src, out=out)
        check(f'pwsmooth {args[0].split("=")[0]}= runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        rect = int(args[1].split('=')[1])
        ref = pwsmooth_ref(d, slope, rect)
        got = read_output(out)
        ok = np.allclose(got, ref, rtol=1e-5, atol=1e-6)
        detail = '' if ok else f'max diff {np.max(np.abs(got - ref))}'
        check(f'pwsmooth {args[0].split("=")[0]}= matches numpy', ok,
              detail)

    ## p=0 reduces to a plain triangle across traces.
    p = run(build, 'pwsmooth', 'p=0', 'rect=3', src, out=out)
    check('pwsmooth p=0 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        ref = np.zeros_like(d, dtype='=f8')
        for j in range(n2):
            acc = (3 / 9) * d[j].astype('=f8')
            ws = 3 / 9
            for m in (1, 2):
                wm = (3 - m) / 9
                for jj in (j - m, j + m):
                    if 0 <= jj < n2:
                        acc = acc + wm * d[jj].astype('=f8')
                        ws += wm
            ref[j] = acc / ws
        check('pwsmooth p=0 is the cross-trace triangle',
              np.allclose(got, ref, rtol=1e-5, atol=1e-6))

    ## the ramp at its own dip is invariant, edges included.
    ramp = np.stack([np.arange(n1) - 0.5 * j for j in range(n2)])         .astype('=f4')
    rsrc = work / 'pws_ramp.rsf'
    write_input(rsrc, ramp, axes)
    p = run(build, 'pwsmooth', 'p=0.5', 'rect=4', rsrc, out=out)
    check('pwsmooth ramp runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        check('pwsmooth leaves the ramp at its own dip unchanged',
              np.allclose(got, ramp, rtol=1e-5, atol=1e-5),
              f'max diff {np.max(np.abs(got - ramp))}')

    ## float64 in, float64 out (issue #195): a double input, a double
    ## dip= field, or both, and the two mixed cases, which promote to
    ## double, against the same walk in numpy float64
    d64   = fine64(rng, (n2, n1))
    dip64 = (0.6 * np.cos(np.linspace(0, 3, n2 * n1)).reshape(n2, n1)
             + 1e-9)
    src8  = work / 'pws_in64.rsf'
    dsrc8 = work / 'pws_dip64.rsf'
    write_double(src8, d64, axes)
    write_double(dsrc8, dip64, axes)
    out = work / 'pws_out64.rsf'
    for name, args, ref in [
        ('double input, p=',          ['p=0.4', 'rect=3', src8],
         pwsmooth_ref(d64, np.float64(0.4), 3)),
        ('double input, double dip=', [f'dip={dsrc8}', 'rect=4', src8],
         pwsmooth_ref(d64, dip64, 4)),
        ('float input, double dip=',  [f'dip={dsrc8}', 'rect=4', src],
         pwsmooth_ref(d.astype('=f8'), dip64, 4)),
        ('double input, float dip=',  [f'dip={dsrc}', 'rect=4', src8],
         pwsmooth_ref(d64, dipf.astype('=f8'), 4)),
    ]:
        p = run(build, 'pwsmooth', *args, out=out)
        check(f'pwsmooth {name} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        check(f'pwsmooth {name} writes native_double',
              out_format(out) == 'native_double', out_format(out))
        check(f'pwsmooth {name} matches numpy float64 to {DTOL:g}',
              got.dtype == np.float64 and got.shape == ref.shape and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(got - ref))}')
    p = run(build, 'pwsmooth', f'dip={dsrc}', 'rect=4', src, out=out)
    check('pwsmooth [control] a float input and float dip= still write '
          'native_float',
          p.returncode == 0 and out_format(out) == 'native_float', p.stderr)

    ## a float input is held as float (#195): the input and the output
    ## are whole in memory, so the double run's peak exceeds the float
    ## run's by at least half of 2 x 4 bytes a sample
    peaks = []
    big   = rng.standard_normal((8, 200_000))
    for name, fmt in (('pws_mem32', 'native_float'),
                      ('pws_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 1.0, 0.0, None, None)],
                        data_format=fmt) as w:
            w.array[:] = big
        rc, rss = peak_rss(build, 'pwsmooth', ['p=0.3', 'rect=2'], msrc,
                           work / f'{name}_out.rsf')
        check(f'pwsmooth {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('pwsmooth holds a float input as float: its peak memory is '
          'below the double run\'s by the float buffers',
          peaks[1] - peaks[0] >= 0.5 * 2 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


## ---- the phase 2 exit pipeline -------------------------------------
## PLAN sect. 8: spike | window | smooth | attr at real sizes, held
## to closed forms. one spike of 2 per trace survives the window at
## local index 199, well inside 0..399, so the smoothed trace is the
## full triangle and every statistic has an analytic value.

def test_pipeline(build, work):
    gb = str(Path(build) / 'gb')
    p = subprocess.run(
        f'"{gb}" spike n1=1000 n2=100 k1=500 mag=2 | '
        f'"{gb}" window f1=300 n1=400 j2=2 | '
        f'"{gb}" smooth rect1=3 | '
        f'"{gb}" attr --json',
        shell=True, capture_output=True, text=True,
        env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('pipeline runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = json.loads(p.stdout)

    total = 400 * 50
    taps  = 2.0 * np.array([1, 2, 3, 2, 1]) / 9.0
    sumsq = 50 * float(np.sum(taps * taps))
    mean  = 50 * 2.0 / total
    ref = {
        'total':    total,
        'nonzero':  5 * 50,
        'max':      float(taps[2]),
        'min':      0.0,
        'mean':     mean,
        'rms':      float(np.sqrt(sumsq / total)),
        'norm':     float(np.sqrt(sumsq)),
        'variance': (sumsq - total * mean * mean) / (total - 1),
    }
    for key, want in ref.items():
        check(f'pipeline {key} matches its closed form',
              np.isclose(got[key], want, rtol=1e-6, atol=1e-12),
              f'{got[key]} vs {want}')


## ---- the ambient qc chain ------------------------------------------
## docs/specs/qc-chain-v1.md sect. 7, anchors Q1 to Q5: each tool
## against a numpy construction written from its section of the spec,
## never from the C. the envelope is the analytic signal through the
## trace's own circular transform, as the envelope tool defines it.

def analytic_env(x):
    n = x.shape[-1]
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[1:n // 2] = 2.0
        h[n // 2]   = 1.0
    else:
        h[1:(n + 1) // 2] = 2.0
    return np.abs(np.fft.ifft(np.fft.fft(x.astype('=f8')) * h))


def hann_ends(n, L):
    w = np.ones(n)
    i = np.arange(L)
    t = np.sin(np.pi * (i + 1) / (2.0 * (L + 1))) ** 2
    w[:L]     *= t
    w[n - L:] *= t[::-1]
    return w


def qc_window_axis(build, work, tool, args, outs):
    '''issue #366: segment writes its windows on axis 2, labelled
    Window, and the qc chain reads receivers there and windows last.
    tool refuses segment's 2-d and 3-d output, from a file and from a
    pipe, and after transp plane=23 it gives the same bytes as the same
    windows cut by numpy into (time, receivers, windows). outs names
    the extra outputs the tool writes, as key=file pairs compared too.'''
    rng  = np.random.default_rng(20261204)
    nt, nrec, ln, hop = 120, 4, 24, 12
    nwin = (nt - ln) // hop + 1
    cont = rng.standard_normal((nrec, nt))
    cont[:, 50:58] *= 8.0                       # a burst over windows 3 and 4
    cont = cont.astype('=f4')
    env  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    gb   = build / 'gb'
    for nd, arr, axes in (
            (3, cont, [rsf.Axis(nt, 0.01, 0.0, 'Time', 's'),
                       rsf.Axis(nrec, 1.0, 0.0, 'Receiver', None)]),
            (2, cont[0], [rsf.Axis(nt, 0.01, 0.0, 'Time', 's')])):
        src = work / f'{tool}_wa{nd}_cont.rsf'
        seg = work / f'{tool}_wa{nd}_seg.rsf'
        write_input(src, arr, axes)
        p = run(build, 'segment', f'len={ln}', f'hop={hop}', src, out=seg)
        if p.returncode != 0:
            check(f'{tool} #366 segment {nd}-d runs', False, p.stderr)
            continue

        ## the refusal, from a file and from a pipe
        bad = work / f'{tool}_wa{nd}_bad.rsf'
        p = run(build, tool, *args, seg, out=bad)
        line = p.stderr.strip()
        check(f'{tool} refuses segment\'s {nd}-d output, windows on axis 2 (#366)',
              p.returncode == 1 and '\n' not in line
              and line.startswith(f'{tool}: {seg} has axis 2 labelled Window')
              and line.endswith('run transp plane=23 first')
              and not bad.exists(),
              f'exit {p.returncode}: {p.stderr}')
        p = subprocess.run(f'{gb} segment len={ln} hop={hop} < {src} | '
                           f'{gb} {tool} {" ".join(args)} > {bad}',
                           shell=True, capture_output=True, text=True, env=env)
        check(f'{tool} refuses segment\'s {nd}-d output from a pipe (#366)',
              p.returncode == 1
              and p.stderr.strip().startswith(f'{tool}: stdin has axis 2 labelled Window'),
              f'exit {p.returncode}: {p.stderr}')

        ## the control: transp plane=23 puts the windows last, and the
        ## tool reads them as numpy's windows cut from the same record
        trn = work / f'{tool}_wa{nd}_trn.rsf'
        p = run(build, 'transp', 'plane=23', seg, out=trn)
        check(f'{tool} #366 transp plane=23 of the {nd}-d segments runs',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        rec  = cont if nd == 3 else cont[:1]
        hand = np.stack([rec[:, hop * w:hop * w + ln] for w in range(nwin)])
        hsrc = work / f'{tool}_wa{nd}_hand.rsf'
        write_input(hsrc, hand, [rsf.Axis(ln, 0.01, 0.0, None, None),
                                 rsf.Axis(len(rec), 1.0, 0.0, None, None),
                                 rsf.Axis(nwin, 1.0, 0.0, None, None)])
        check(f'{tool} #366 the transposed {nd}-d segments are numpy\'s windows',
              read_output(trn).reshape(hand.shape).tobytes() == hand.tobytes())
        got = {}
        for tag, inp in (('trn', trn), ('hand', hsrc)):
            out  = work / f'{tool}_wa{nd}_{tag}_out.rsf'
            more = {k: work / f'{tool}_wa{nd}_{tag}_{k}.rsf' for k in outs}
            p = run(build, tool, *args, *[f'{k}={v}' for k, v in more.items()],
                    inp, out=out)
            check(f'{tool} #366 runs on the {tag} {nd}-d windows',
                  p.returncode == 0, p.stderr)
            if p.returncode != 0:
                break
            got[tag] = [read_output(f).tobytes()
                        for f in [out] + list(more.values())]
        if len(got) == 2:
            check(f'{tool} on the transposed {nd}-d segments gives the bytes '
                  f'of the hand-cut windows (#366)', got['trn'] == got['hand'])


def eventmask_ref(win, pct, ramp, L):
    '''win is (n2, n1); returns (masked, mask, plo), spec sect. 3.'''
    n1  = win.shape[-1]
    stk = analytic_env(win).mean(axis=0)
    s   = np.sqrt(np.mean(stk ** 2))
    ## the positive part first, qc-chain-v1.md D8 (ruled 2026-09-24)
    ex  = np.maximum(stk - s, 0.0) * hann_ends(n1, L)
    plo, phi = np.percentile(ex, [100 - pct - ramp, 100 - pct])
    ## spec sect. 3 step 7: where phi equals plo the ramp collapses to a
    ## step, which the D8 clip makes the ordinary case for an
    ## event-dominated window (most of its excess clips to zero)
    if phi <= plo:
        ## the C tests ex <= plo first, so the boundary sample keeps one
        mask = np.where(ex <= plo, 1.0, 0.0)
    else:
        mask = np.where(ex <= plo, 1.0,
               np.where(ex >= phi, 0.0,
                        0.5 * (1.0 + np.cos(np.pi * (ex - plo) / (phi - plo)))))
    return win.astype('=f8') * mask, mask, plo


def test_eventmask(build, work):
    rng = np.random.default_rng(20260916)
    n1, n2, L = 400, 16, 20
    arr = rng.standard_normal((2, n2, n1))
    t   = np.arange(n1)
    ## window 0 carries a coherent event across every receiver
    arr[0] += 20.0 * np.exp(-0.5 * ((t - 200) / 4.0) ** 2)
    arr = arr.astype('=f4')
    src = work / 'em_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(n2, 0.01, 0.0, 'Distance', 'km'),
        rsf.Axis(2, 1.6, 0.0, 'Window', 's')])
    out  = work / 'em_out.rsf'
    mout = work / 'em_mask.rsf'
    p = run(build, 'eventmask', 'pct=20', 'ramp=10', f'len={L}',
            f'maskout={mout}', src, out=out)
    check('eventmask runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got  = read_output(out)
    gotm = read_output(mout)
    check('eventmask mask output is one trace per window',
          gotm.shape == (2, n1), repr(gotm.shape))
    for w in range(2):
        ref, mask, plo = eventmask_ref(arr[w], 20.0, 10.0, L)
        ok = np.allclose(got[w], ref, rtol=1e-6,
                         atol=1e-6 * np.abs(ref).max())
        check(f'eventmask window {w} matches its numpy construction', ok,
              f'max diff {np.abs(got[w] - ref).max()}')
        check(f'eventmask window {w} mask matches',
              np.allclose(gotm[w], mask, rtol=1e-6, atol=1e-6),
              f'max diff {np.abs(gotm[w] - mask).max()}')
        nzero = int(np.sum(gotm[w] == 0.0))
        if w == 1:
            ## a quiet window's percentiles are unmoved by the D8 clip,
            ## since clipping below cannot move an upper percentile
            check(f'eventmask window {w} zeroes pct percent of its samples',
                  abs(nzero - 0.2 * n1) <= 1, f'{nzero} zeroed of {n1}')
        else:
            ## an event-dominated window clips most of its excess to zero,
            ## so phi lands at zero and the mask zeroes everything above
            ## the rms rather than a fixed fraction (D8)
            check(f'eventmask window {w} zeroes everything above the rms',
                  0 < nzero < 0.2 * n1, f'{nzero} zeroed of {n1}')
            ## ruling 12 of the 2026-09-26 triage names this the anchor: a
            ## hard step at the rms crossing, no sample ramped, a sample
            ## zeroed exactly where the tapered positive excess is above zero
            stk = analytic_env(arr[w]).mean(axis=0)
            ex  = np.maximum(stk - np.sqrt(np.mean(stk ** 2)), 0.0) * hann_ends(n1, L)
            check(f'eventmask window {w} is a hard step at the rms crossing (D8)',
                  plo == 0.0 and np.all((gotm[w] == 0.0) | (gotm[w] == 1.0))
                  and np.array_equal(gotm[w] == 0.0, ex > 0.0),
                  f'plo {plo}, {int(np.sum((gotm[w] > 0) & (gotm[w] < 1)))} ramped, '
                  f'{int(np.sum((gotm[w] == 0.0) != (ex > 0.0)))} off the crossing')
        if w == 1:
            check('eventmask taper leaves a quiet window\'s ends at one',
                  plo > 0.0 and gotm[w][0] == 1.0 and gotm[w][-1] == 1.0,
                  f'plo {plo} ends {gotm[w][0]} {gotm[w][-1]}')
        else:
            ## D8 ruled 2026-09-24: the clip makes the taper protect the
            ## ends in an event-dominated window too, where the raw
            ## excess used to put them above phi and mask them
            check('eventmask leaves an event-dominated window\'s ends '
                  'at one (D8)',
                  gotm[w][0] == 1.0 and gotm[w][-1] == 1.0,
                  f'plo {plo} ends {gotm[w][0]} {gotm[w][-1]}')
    check('eventmask zeroes the event',
          np.all(got[0][:, 196:205] == 0.0)
          and np.all(gotm[0][196:205] == 0.0), repr(gotm[0][196:205]))
    p = run(build, 'eventmask', 'pct=0', f'len={L}', src, out=out)
    check('eventmask refuses pct=0', p.returncode != 0, p.stderr)
    p = run(build, 'eventmask', 'pct=60', 'ramp=40', f'len={L}', src,
            out=out)
    check('eventmask refuses pct+ramp of 100', p.returncode != 0, p.stderr)

    ## independent of eventmask_ref's chain (the 2026-09-26 review's F06):
    ## four bin tones whose amplitude steps to 4 over samples 400 to 500
    ## and to 2.5 over 650 to 800. the envelope is the amplitude away from
    ## the steps, so with pct=10 ramp=10 the top block is zeroed, the
    ## middle one kept (the percentiles counted by hand put it under the
    ## ramp), and the quiet stretches left at one
    n1e, de = 1000, 0.01
    tte = np.arange(n1e) * de
    wv = 2 * np.pi * 50 / (n1e * de)
    ampe = np.ones(n1e)
    ampe[400:500] = 4.0
    ampe[650:800] = 2.5
    wine = np.stack([ampe * np.cos(wv * tte + 0.3 * j) for j in range(4)])[None].astype('=f4')
    srce = work / 'em_levels.rsf'
    write_input(srce, wine, [rsf.Axis(n1e, de, 0.0, 'Time', 's'),
                             rsf.Axis(4, 1.0, 0.0, None, None),
                             rsf.Axis(1, 1.0, 0.0, None, None)])
    mo = work / 'em_levels_mask.rsf'
    p = run(build, 'eventmask', 'pct=10', 'ramp=10', 'len=0', f'maskout={mo}', srce,
            out=out)
    if p.returncode == 0:
        m = read_output(mo).reshape(-1)
        check('eventmask F06 zeroes the top block and keeps the middle one and the quiet',
              np.all(m[420:480] == 0) and m[670:780].min() > 0.95
              and np.all(m[:380] == 1) and np.all(m[820:] == 1),
              f'top max {m[420:480].max()}, middle min {m[670:780].min():.4f}')
    else:
        check('eventmask F06 runs on a two-level event', False, p.stderr)

    ## issue #366: segment's window axis is refused, transp plane=23 runs
    qc_window_axis(build, work, 'eventmask', ['len=4'], ['maskout'])


def test_winselect(build, work):
    rng = np.random.default_rng(20260916)
    n1, n2 = 50, 4
    want = [4.0, 1.0, 3.0, 6.0, 3.0, 2.0, 5.0]          # window rms
    arr = np.empty((len(want), n2, n1), dtype='=f4')
    for k, r in enumerate(want):
        g = rng.standard_normal((n2, n1))
        arr[k] = (g * r / np.sqrt(np.mean(g ** 2))).astype('=f4')
    arr[4] = arr[2]                                       # an exact tie
    src = work / 'ws_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(n2, 0.01, 0.0, 'Distance', 'km'),
        rsf.Axis(len(want), 0.2, 10.0, 'Window', 's')])
    rms = np.sqrt(np.mean(arr.astype('=f8') ** 2, axis=(1, 2)))
    ## keep=50 over seven values lands on the fourth: the tied pair
    level = np.percentile(rms, 50.0)
    idx   = np.nonzero(rms <= level)[0]
    check('winselect fixture has a tie at the level',
          len(idx) == 4 and rms[2] == rms[4] and rms[2] == level,
          f'{rms} level {level}')

    out  = work / 'ws_out.rsf'
    kout = work / 'ws_idx.rsf'
    rout = work / 'ws_rms.rsf'
    p = run(build, 'winselect', 'keep=50', f'keepout={kout}',
            f'rmsout={rout}', src, out=out)
    check('winselect runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(out)
    check('winselect survivors are the input windows, bit for bit',
          got.shape == arr[idx].shape and np.array_equal(got, arr[idx]),
          f'{got.shape} vs {arr[idx].shape}')
    f = rsf.RsfFile(out)
    check('winselect keeps the window axis origin and spacing',
          f.axes[2].n == len(idx) and f.axes[2].o == 10.0
          and f.axes[2].d == 0.2, repr(f.axes[2]))
    goti = read_output(kout)
    check('winselect keepout= names the survivors',
          np.array_equal(goti, idx), f'{goti} vs {idx}')
    gotr = read_output(rout)
    check('winselect rmsout= matches numpy',
          np.allclose(gotr, rms, rtol=1e-6), f'{gotr} vs {rms}')

    ## a pipe is read whole, a file twice: the same survivors either way.
    pout = work / 'ws_pipe.rsf'
    p = subprocess.run(f'{build / "gb"} window < {src} | '
                       f'{build / "gb"} winselect keep=50 > {pout}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('winselect from a pipe runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('winselect from a pipe keeps the same windows, bit for bit',
              np.array_equal(read_output(pout), arr[idx]))
    ## past mem= the pipe spills to a scratch file: same survivors.
    p = subprocess.run(f'{build / "gb"} window < {src} | '
                       f'{build / "gb"} winselect keep=50 mem=1e-7 > {pout}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('winselect from a pipe past mem= runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('winselect spilled pipe keeps the same windows, bit for bit',
              np.array_equal(read_output(pout), arr[idx]))
        check('winselect leaves no spill file behind',
              not list(Path(GB_DATAPATH_DIR).glob('winselect-spill-*')))

    p = run(build, 'winselect', f'thresh={float(level)!r}', src, out=out)
    check('winselect thresh= at the level runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('winselect thresh= at the level keeps the same survivors',
              np.array_equal(read_output(out), arr[idx]))

    ## stat=stalta: each rms over the mean rms of the lta windows around
    ## it, clipped at the ends, and the level applied to that ratio
    lta = 3
    ratio = np.empty_like(rms)
    for w in range(len(rms)):
        lo = max(0, w - (lta - 1) // 2)
        hi = min(len(rms) - 1, w + lta // 2)
        ratio[w] = rms[w] / rms[lo:hi + 1].mean()
    lvl2 = float(np.percentile(ratio, 60.0))
    idx2 = np.nonzero(ratio <= lvl2)[0]
    rout3 = work / 'ws_ratio.rsf'
    p = run(build, 'winselect', 'stat=stalta', f'lta={lta}', 'keep=60',
            f'rmsout={rout3}', src, out=out)
    check('winselect stat=stalta runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('winselect stat=stalta keeps the windows numpy names',
              np.array_equal(read_output(out), arr[idx2]),
              f'{idx2}')
        check('winselect stat=stalta rmsout= is the ratio',
              np.allclose(read_output(rout3), ratio, rtol=1e-6),
              f'{read_output(rout3)} vs {ratio}')
    p = run(build, 'winselect', 'stat=stalta', 'lta=0', src, out=out)
    check('winselect refuses lta=0 with stat=stalta', p.returncode != 0)

    ## independent of the box's loop (the 2026-09-26 review's F07): seven
    ## windows of set rms, the ratio by hand from each window's own rms
    ## over the box the description states, [w - (lta-1)//2, w + lta//2]
    ## clipped: centred for lta=3, one more after than before for lta=4
    rng7 = np.random.default_rng(4)
    rmsw = np.array([1.0, 2.0, 4.0, 1.0, 1.0, 3.0, 1.0])
    arr7 = np.stack([g * v / np.sqrt(np.mean(g ** 2))
                     for g, v in zip(rng7.standard_normal((7, 2, 20)), rmsw)]).astype('=f4')
    src7 = work / 'ws_f07.rsf'
    write_input(src7, arr7, [rsf.Axis(20, 0.1, 0.0, 'Time', 's'),
                             rsf.Axis(2, 1.0, 0.0, None, None),
                             rsf.Axis(7, 1.0, 0.0, 'Window', None)])
    rms7 = np.sqrt(np.mean(arr7.astype('=f8') ** 2, axis=(1, 2)))
    for lta7 in (3, 4):
        hand = np.array([rms7[i] / rms7[max(0, i - (lta7 - 1) // 2):
                                        min(7, i + lta7 // 2 + 1)].mean()
                         for i in range(7)])
        ro7 = work / 'ws_f07_ratio.rsf'
        p = run(build, 'winselect', 'stat=stalta', f'lta={lta7}', 'keep=100',
                f'rmsout={ro7}', src7, out=out)
        check(f'winselect stat=stalta lta={lta7} is the hand ratio over the stated box',
              p.returncode == 0 and np.allclose(read_output(ro7).reshape(-1), hand,
                                                rtol=1e-6, atol=0),
              p.stderr if p.returncode else
              f'{np.abs(read_output(ro7).reshape(-1) - hand).max():.2e}')

    rout2 = work / 'ws_rms2.rsf'
    p = run(build, 'winselect', 'thresh=0.5', f'rmsout={rout2}', src,
            out=out)
    check('winselect refuses keeping nothing', p.returncode != 0, p.stderr)
    check('winselect wrote rmsout= before refusing',
          rout2.exists() and np.allclose(read_output(rout2), rms, rtol=1e-6))

    ## C2: drop= takes windows out before the level is set, so the
    ## percentile is over what is left and a dropped window never survives
    dropf = work / 'ws_drop.rsf'
    with rsf.create(dropf, axes=[rsf.Axis(2, 1.0, 0.0, None, None)],
                    dtype='int32', data_format='native_int') as wr:
        wr.array[:] = np.array([3, 1], dtype='=i4')
    left  = np.array([w for w in range(len(rms)) if w not in (1, 3)])
    lvl3  = np.percentile(rms[left], 50.0)
    idx3  = np.array([w for w in left if rms[w] <= lvl3])
    p = run(build, 'winselect', 'keep=50', f'drop={dropf}', src, out=out)
    check('winselect drop= runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('winselect drop= ranks only the windows left',
              np.array_equal(read_output(out), arr[idx3]), f'{idx3}')
    with rsf.create(dropf, axes=[rsf.Axis(1, 1.0, 0.0, None, None)],
                    dtype='int32', data_format='native_int') as wr:
        wr.array[:] = np.array([len(rms)], dtype='=i4')
    p = run(build, 'winselect', f'drop={dropf}', src, out=out)
    check('winselect refuses a drop= index outside the axis',
          p.returncode != 0)

    ## float64 in, float64 out (issue #195): seven windows whose rms
    ## differ by parts in 1e10, which float32 cannot tell apart, ranked
    ## at their own precision. the kept windows only move, so they are
    ## held bit for bit; rmsout= is a statistic of the samples and is
    ## double too; keepout= holds indices and stays int. a file is read
    ## twice, a pipe held whole, and a pipe past mem= spilled: the same
    ## windows from each
    want64 = 1.0 + 1e-10 * np.array([4.0, 1.0, 3.0, 6.0, 3.5, 2.0, 5.0])
    a64 = np.empty((len(want64), n2, n1))
    for k, r in enumerate(want64):
        g = rng.standard_normal((n2, n1))
        a64[k] = g * r / np.sqrt(np.mean(g ** 2))
    ax64 = [rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(n2, 0.01, 0.0, 'Distance', 'km'),
            rsf.Axis(len(want64), 0.2, 10.0, 'Window', 's')]
    src8 = work / 'ws_in64.rsf'
    write_double(src8, a64, ax64)
    pk8 = work / 'ws_in64_packed.rsf'
    with rsf.create(pk8, axes=ax64, data_format='native_double',
                    pack=True) as w:
        w.array[:] = a64
    rms8  = np.sqrt(np.mean(a64 ** 2, axis=(1, 2)))
    lvl8  = np.percentile(rms8, 50.0)
    idx8  = np.nonzero(rms8 <= lvl8)[0]
    check('winselect double fixture: the rms order is not float32\'s',
          len(idx8) == 4 and
          len(np.unique(rms8.astype('=f4'))) < len(rms8),
          f'{rms8} level {lvl8}')
    out8, kout8, rout8 = (work / 'ws_out64.rsf', work / 'ws_idx64.rsf',
                          work / 'ws_rms64.rsf')
    p = run(build, 'winselect', 'keep=50', f'keepout={kout8}',
            f'rmsout={rout8}', src8, out=out8)
    check('winselect on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out8)
        check('winselect on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check('winselect on double keeps the windows numpy names, '
              'bit for bit', got.dtype == np.float64 and
              np.array_equal(got, a64[idx8]), f'{idx8}')
        check('winselect on double: keepout= is int and names them',
              out_format(kout8) == 'native_int' and
              np.array_equal(read_output(kout8), idx8),
              f'{out_format(kout8)} {read_output(kout8)} vs {idx8}')
        check(f'winselect on double: rmsout= is native_double and '
              f'matches numpy float64 to {DTOL:g}',
              out_format(rout8) == 'native_double' and
              np.allclose(read_output(rout8), rms8, rtol=DTOL, atol=0),
              f'{out_format(rout8)} {read_output(rout8) - rms8}')
    for name, extra in (('a pipe', []), ('a pipe past mem=', ['mem=1e-7'])):
        pout = work / 'ws_pipe64.rsf'
        cmd  = (f'cat {pk8} | {build / "gb"} winselect keep=50 '
                f'{" ".join(extra)} > {pout}')
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
        check(f'winselect on double from {name} keeps the same windows, '
              f'bit for bit', p.returncode == 0 and
              out_format(pout) == 'native_double' and
              np.array_equal(read_output(pout), a64[idx8]), p.stderr)
    ratio8 = np.array([rms8[w] / rms8[max(0, w - 1):w + 2].mean()
                       for w in range(len(rms8))])
    p = run(build, 'winselect', 'stat=stalta', 'lta=3', 'keep=100',
            f'rmsout={rout8}', src8, out=out8)
    check(f'winselect stat=stalta on double: rmsout= is the ratio in '
          f'float64 to {DTOL:g}',
          p.returncode == 0 and out_format(rout8) == 'native_double' and
          np.allclose(read_output(rout8), ratio8, rtol=DTOL, atol=0),
          p.stderr)
    out = work / 'ws_out32.rsf'
    p = run(build, 'winselect', 'keep=50', f'rmsout={rout}', src, out=out)
    check('winselect [control] a float input still writes native_float, '
          'and so does rmsout=',
          p.returncode == 0 and out_format(out) == 'native_float' and
          out_format(rout) == 'native_float', p.stderr)

    ## issue #366: segment's window axis is refused, transp plane=23 runs
    qc_window_axis(build, work, 'winselect', ['keep=60'], ['keepout', 'rmsout'])


def detrend_extend(v, h):
    '''v with h samples added at each end along the least-squares line
    (numpy.polyfit) through the h + 1 samples nearest that end.'''
    n = len(v)
    m = min(h + 1, n)
    out = np.empty(n + 2 * h)
    out[h:h + n] = v
    for i0, idx in ((0, np.arange(-h, 0)), (n - m, np.arange(n, n + h))):
        if h == 0:
            break
        xs = np.arange(i0, i0 + m, dtype=float)
        b, a = np.polyfit(xs, v[i0:i0 + m], 1) if m > 1 else (0.0, v[i0])
        out[idx + h] = a + b * idx
    return out


def spline_trend_ref(y, knot_samples, smooth_samples, npass, conv):
    '''natural cubic spline through knot means, the way detrend does it,
    each end extended along its least-squares line first (3.9).'''
    n  = len(y)
    kx = np.arange(0, n, knot_samples, dtype=float)
    if kx[-1] != n - 1:
        kx = np.append(kx, n - 1)
    x = np.arange(n, dtype=float)
    r = y.astype('=f8').copy()
    trend = np.zeros(n)
    for _ in range(npass):
        if smooth_samples > 0:
            sig = float(smooth_samples)
            h   = int(np.ceil(3.0 * sig))
            xe  = np.arange(n + 2 * h, dtype=float)
            w   = np.exp(-0.5 * ((xe[:, None] - (kx[None, :] + h)) / sig) ** 2)
            w[np.abs(xe[:, None] - (kx[None, :] + h)) > 3.0 * sig] = 0.0
            ky  = (w * detrend_extend(r, h)[:, None]).sum(0) / w.sum(0)
        else:
            ky = r[kx.astype(int)]
        m  = len(kx)
        h  = np.diff(kx)
        A  = np.zeros((m, m)); rhs = np.zeros(m)
        A[0, 0] = A[-1, -1] = 1.0
        for i in range(1, m - 1):
            A[i, i - 1] = h[i - 1]; A[i, i] = 2 * (h[i - 1] + h[i]); A[i, i + 1] = h[i]
            rhs[i] = 6 * ((ky[i + 1] - ky[i]) / h[i] - (ky[i] - ky[i - 1]) / h[i - 1])
        M = np.linalg.solve(A, rhs)
        seg = np.clip(np.searchsorted(kx, x, side='right') - 1, 0, m - 2)
        t0, t1 = kx[seg], kx[seg + 1]
        hh = t1 - t0
        a, b = (t1 - x) / hh, (x - t0) / hh
        s = (a * ky[seg] + b * ky[seg + 1]
             + ((a ** 3 - a) * M[seg] + (b ** 3 - b) * M[seg + 1]) * hh ** 2 / 6)
        trend += s
        r -= s
        if np.sqrt(np.mean(s ** 2)) <= conv * max(np.sqrt(np.mean(y ** 2)), 1e-30):
            break
    return trend


def test_detrend(build, work):
    ## C1: a slow trend under noise comes off to the spline reference,
    ## and a line comes off exactly
    rng = np.random.default_rng(20260917)
    n1, n2 = 600, 3
    x = np.arange(n1) * 0.5
    arr = np.empty((n2, n1), dtype='=f4')
    for k in range(n2):
        arr[k] = (5 * np.sin(2 * np.pi * x / 900.0 + k) + 0.02 * x
                  + 0.3 * rng.standard_normal(n1)).astype('=f4')
    src = work / 'dt_in.rsf'
    write_input(src, arr, [rsf.Axis(n1, 0.5, 0.0, 'Time', 's'),
                           rsf.Axis(n2, 1.0, 0.0, 'Station', None)])
    out = work / 'dt_out.rsf'
    tout = work / 'dt_trend.rsf'
    p = run(build, 'detrend', 'knot=30', 'smooth=15', 'npass=3',
            'conv=1e-6', f'trendout={tout}', src, out=out)
    check('detrend runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got, gtr = read_output(out), read_output(tout)
        ref = np.stack([spline_trend_ref(arr[k], 60, 30, 3, 1e-6)      # samples
                        for k in range(n2)])
        check('detrend trendout= matches the numpy spline',
              np.allclose(gtr, ref, atol=1e-3 * np.abs(ref).max()),
              f'{np.abs(gtr - ref).max()}')
        check('detrend output is input minus trend',
              np.allclose(got, arr - gtr, atol=1e-5),
              f'{np.abs(got - (arr - gtr)).max()}')
        check('detrend leaves the residual with no slow part',
              np.abs(got).mean() < 0.35 * np.abs(arr).mean(),
              f'{np.abs(got).mean()} vs {np.abs(arr).mean()}')
    p = run(build, 'detrend', 'type=gauss', 'smooth=25', src, out=out)
    check('detrend type=gauss runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        sig  = 25 / 0.5                                   # samples
        h    = int(np.ceil(3.0 * sig))
        ii   = np.arange(n1)
        ie   = np.arange(n1 + 2 * h)
        W    = np.exp(-0.5 * ((ii[:, None] + h - ie[None, :]) / sig) ** 2)
        W[np.abs(ii[:, None] + h - ie[None, :]) > np.ceil(3.0 * sig)] = 0.0
        ext  = np.stack([detrend_extend(a.astype('=f8'), h) for a in arr])
        ref  = arr - (ext @ W.T) / W.sum(1)[None, :]
        check('detrend type=gauss matches the numpy convolution of the extended trace',
              np.allclose(read_output(out), ref, atol=1e-4),
              f'{np.abs(read_output(out) - ref).max()}')
    p = run(build, 'detrend', 'knot=2000', 'smooth=0', src, out=out)
    check('detrend refuses a trace shorter than two knots',
          p.returncode != 0)

    ## float64 in, float64 out: the trend was double already, and now
    ## so are the samples, the residual and trendout=; the spline and
    ## the gauss trend each against its numpy reference to 1e-13
    a64 = np.empty((n2, n1))
    for k in range(n2):
        a64[k] = (5 * np.sin(2 * np.pi * x / 900.0 + k) + 0.02 * x
                  + 0.3 * rng.standard_normal(n1))
    src8  = work / 'dt_in64.rsf'
    out8  = work / 'dt_out64.rsf'
    tout8 = work / 'dt_trend64.rsf'
    write_double(src8, a64, [rsf.Axis(n1, 0.5, 0.0, 'Time', 's'),
                             rsf.Axis(n2, 1.0, 0.0, 'Station', None)])
    p = run(build, 'detrend', 'knot=30', 'smooth=15', 'npass=3',
            'conv=1e-6', f'trendout={tout8}', src8, out=out8)
    check('detrend on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got, gtr = read_output(out8), read_output(tout8)
        ref = np.stack([spline_trend_ref(a64[k], 60, 30, 3, 1e-6)
                        for k in range(n2)])
        check('detrend on double writes native_double, and so does '
              'trendout=', out_format(out8) == 'native_double' and
              out_format(tout8) == 'native_double',
              f'{out_format(out8)} {out_format(tout8)}')
        check(f'detrend on double: trendout= matches the numpy spline '
              f'in float64 to {DTOL:g}',
              gtr.dtype == np.float64 and
              np.allclose(gtr, ref, rtol=DTOL, atol=DTOL),
              f'{np.abs(gtr - ref).max()}')
        check(f'detrend on double: the output is input minus trend to '
              f'{DTOL:g}',
              np.allclose(got, a64 - gtr, rtol=DTOL, atol=DTOL),
              f'{np.abs(got - (a64 - gtr)).max()}')
    p = run(build, 'detrend', 'type=gauss', 'smooth=25', src8, out=out8)
    check('detrend type=gauss on double runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        sig = 25 / 0.5                                    # samples
        h   = int(np.ceil(3.0 * sig))
        ii  = np.arange(n1)
        ie  = np.arange(n1 + 2 * h)
        W   = np.exp(-0.5 * ((ii[:, None] + h - ie[None, :]) / sig) ** 2)
        W[np.abs(ii[:, None] + h - ie[None, :]) > np.ceil(3.0 * sig)] = 0.0
        ext = np.stack([detrend_extend(a, h) for a in a64])
        ref = a64 - (ext @ W.T) / W.sum(1)[None, :]
        got = read_output(out8)
        check(f'detrend type=gauss on double matches the numpy convolution '
              f'in float64 to {DTOL:g}',
              out_format(out8) == 'native_double' and
              np.allclose(got, ref, rtol=DTOL, atol=DTOL),
              f'{np.abs(got - ref).max()}')

    ## the line C1's comment promises, which the first review's 3.9
    ## found missing: a line of slope 0.01 comes off exactly under the
    ## default smoothing and under type=gauss, where a one-sided window
    ## at each end left slope x sigma x sqrt(2/pi), 0.12 here
    line = (0.01 * x + 3.0)[None, :].astype('=f4')
    srcl = work / 'dt_line.rsf'
    write_input(srcl, line, [rsf.Axis(n1, 0.5, 0.0, 'Time', 's'),
                             rsf.Axis(1, 1.0, 0.0, 'Station', None)])
    for args in (['knot=30', 'smooth=15'], ['type=gauss', 'smooth=15']):
        p = run(build, 'detrend', *args, srcl, out=out)
        got = read_output(out).reshape(-1) if p.returncode == 0 else None
        check(f'detrend {" ".join(args)} takes a line off exactly, ends included',
              got is not None and np.abs(got).max() <= 1e-4,
              p.stderr if got is None else f'max residual {np.abs(got).max():.4f} '
              f'(ends {got[0]:+.4f} {got[-1]:+.4f})')

    ## independent of the spline's loop (the 2026-09-26 review's F03): a
    ## known cubic under noise 0.3, the trend against the cubic itself.
    ## the interior holds to 0.03 rms; the ends to 0.1, where the one-sided
    ## window left 0.11 and 0.35, a drift of 0.01 per second times the
    ## width's mean reach
    nc_, dc_ = 2000, 0.5
    tc = np.arange(nc_) * dc_
    poly = 2.0 + 0.01 * tc - 2e-5 * tc ** 2 + 1e-8 * tc ** 3
    xc = (poly + 0.3 * np.random.default_rng(9).standard_normal(nc_))[None, :].astype('=f4')
    srcc = work / 'dt_cubic.rsf'
    write_input(srcc, xc, [rsf.Axis(nc_, dc_, 0.0, 'Time', 's'),
                           rsf.Axis(1, 1.0, 0.0, 'Station', None)])
    for args in (['knot=100', 'smooth=50', 'npass=3', 'conv=1e-6'],
                 ['type=gauss', 'smooth=50']):
        p = run(build, 'detrend', *args, f'trendout={tout}', srcc, out=out)
        if p.returncode != 0:
            check(f'detrend {" ".join(args)} runs on the cubic', False, p.stderr)
            continue
        e = read_output(tout).reshape(-1) - poly
        rms = float(np.sqrt(np.mean(e[200:-200] ** 2)))
        check(f'detrend {" ".join(args)} finds the cubic: interior and ends',
              rms < 0.03 and abs(e[0]) < 0.1 and abs(e[-1]) < 0.1,
              f'interior rms {rms:.3f}, ends {e[0]:+.3f} {e[-1]:+.3f}')


def test_offgather(build, work):
    ## C3, C4: the gather, fold, gap fill, and stack against numpy
    rng = np.random.default_rng(20260917)
    nlag, nr, nblk = 21, 5, 2
    xy = np.array([[0, 0], [100, 0], [300, 0], [400, 0], [0, 250]],
                  dtype='=f4')
    recs = work / 'og_recs.rsf'
    write_input(recs, xy, [rsf.Axis(2, 1.0, 0.0, None, 'm'),
                           rsf.Axis(nr, 1.0, 0.0, 'Station', None)])
    c = rng.standard_normal((nblk, nr, nr, nlag)).astype('=f4')
    src = work / 'og_in.rsf'
    write_input(src, c, [rsf.Axis(nlag, 0.1, -1.0, 'Lag', 's'),
                         rsf.Axis(nr, 1.0, 0.0, 'Receiver', None),
                         rsf.Axis(nr, 1.0, 0.0, 'Master', None),
                         rsf.Axis(nblk, 1.0, 0.0, 'Block', None)])
    doff, maxoff, maxgap = 100.0, 500.0, 1
    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    nbin = int(np.floor(maxoff / doff + 0.5)) + 1
    acc  = np.zeros((nblk, nbin, nr, nlag))
    fold = np.zeros((nr, nbin))
    for m in range(nr):
        for r in range(nr):
            if d[m, r] > maxoff:
                continue
            ib = int(np.floor(d[m, r] / doff + 0.5))
            acc[:, ib, r] += c[:, m, r]
            fold[r, ib]   += 1
    for r in range(nr):
        for ib in range(nbin):
            if fold[r, ib] > 0:
                acc[:, ib, r] /= fold[r, ib]
    for r in range(nr):
        filled = np.nonzero(fold[r] > 0)[0]
        for lo, hi in zip(filled[:-1], filled[1:]):
            if 1 <= hi - lo - 1 <= maxgap:
                for g in range(lo + 1, hi):
                    w = (g - lo) / (hi - lo)
                    acc[:, g, r] = (1 - w) * acc[:, lo, r] + w * acc[:, hi, r]
    stk = np.zeros((nblk, nbin, nlag))
    for ib in range(nbin):
        live = fold[:, ib] > 0
        if live.any():
            stk[:, ib] = acc[:, ib, live].sum(1) / live.sum()
    check('offgather fixture has a gap of one bin to fill',
          any((fold[r, 2] == 0 and fold[r, 1] > 0 and fold[r, 3] > 0)
              for r in range(nr)), f'{fold}')

    out, fout, sout = (work / 'og_out.rsf', work / 'og_fold.rsf',
                       work / 'og_stack.rsf')
    p = run(build, 'offgather', f'recs={recs}', f'doff={doff}',
            f'maxoff={maxoff}', f'maxgap={maxgap}', f'foldout={fout}',
            f'stackout={sout}', src, out=out)
    check('offgather runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(out)
    check('offgather gather matches numpy',
          got.shape == acc.shape and np.allclose(got, acc, atol=1e-5),
          f'{got.shape} vs {acc.shape}')
    f = rsf.RsfFile(out)
    check('offgather offset axis is from 0 by doff in metres',
          f.axes[2].n == nbin and f.axes[2].o == 0.0
          and f.axes[2].d == doff and f.axes[2].unit == 'm', repr(f.axes[2]))
    check('offgather foldout= is the pair count, gaps left at zero',
          np.array_equal(read_output(fout), fold.T), f'{read_output(fout)}')
    check('offgather stackout= is the fold-aware mean over receivers',
          np.allclose(read_output(sout), stk, atol=1e-5))
    p = run(build, 'offgather', f'recs={recs}', f'doff={doff}',
            'minfold=2', 'norm=y', src, out=out)
    check('offgather minfold= and norm= run', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        nbin2 = int(np.floor(d.max() / doff + 0.5)) + 1
        acc2  = np.zeros((nblk, nbin2, nr, nlag)); fold2 = np.zeros((nr, nbin2))
        for m in range(nr):
            for r in range(nr):
                ib = int(np.floor(d[m, r] / doff + 0.5))
                acc2[:, ib, r] += c[:, m, r]; fold2[r, ib] += 1
        for r in range(nr):
            for ib in range(nbin2):
                if fold2[r, ib] >= 2:
                    acc2[:, ib, r] /= fold2[r, ib]
                else:
                    acc2[:, ib, r] = 0.0
        rms2 = np.sqrt(np.mean(acc2 ** 2, axis=-1, keepdims=True))
        acc2 = np.where(rms2 > 0, acc2 / np.where(rms2 > 0, rms2, 1), 0.0)
        check('offgather minfold= zeroes thin bins and norm= scales to unit rms',
              got.shape == acc2.shape and np.allclose(got, acc2, atol=1e-5),
              f'{got.shape} vs {acc2.shape}')

    ## float64 in, float64 out (issue #195): a double volume is gathered,
    ## filled, normalized and stacked in double, where a float one sums
    ## and divides float traces. the samples and the receivers, at UTM
    ## size, are values float32 cannot hold, and doff= keeps every pair
    ## clear of a bin's edge. the fold is a count and stays float
    def gather64(c8, xy8, doff, maxoff, maxgap, minfold, norm):
        d8   = np.hypot(xy8[:, None, 0] - xy8[None, :, 0], xy8[:, None, 1] - xy8[None, :, 1])
        nb   = int(np.floor(maxoff / doff + 0.5)) + 1
        acc8 = np.zeros((nblk, nb, nr, nlag))
        fld  = np.zeros((nr, nb))
        for m in range(nr):
            for r in range(nr):
                ib = int(np.floor(d8[m, r] / doff + 0.5))
                if d8[m, r] <= maxoff and ib < nb:
                    acc8[:, ib, r] += c8[:, m, r]
                    fld[r, ib]     += 1
        for r in range(nr):
            for ib in range(nb):
                if fld[r, ib] >= minfold:
                    acc8[:, ib, r] /= fld[r, ib]
                else:
                    acc8[:, ib, r], fld[r, ib] = 0.0, 0.0
        for r in range(nr):
            filled = np.nonzero(fld[r] > 0)[0]
            for lo, hi in zip(filled[:-1], filled[1:]):
                if 1 <= hi - lo - 1 <= maxgap:
                    for g in range(lo + 1, hi):
                        w = (g - lo) / (hi - lo)
                        acc8[:, g, r] = (1 - w) * acc8[:, lo, r] + w * acc8[:, hi, r]
        if norm:
            rms8 = np.sqrt(np.mean(acc8 ** 2, axis=-1, keepdims=True))
            acc8 = np.where(rms8 > 0, acc8 / np.where(rms8 > 0, rms8, 1), 0.0)
        stk8 = np.zeros((nblk, nb, nlag))
        for ib in range(nb):
            live = fld[:, ib] > 0
            if live.any():
                stk8[:, ib] = acc8[:, ib, live].sum(1) / live.sum()
        return acc8, fld, stk8

    xy8   = xy.astype('=f8') + [500000.123456789, 4100000.987654321]     # [m]
    c64   = fine64(rng, (nblk, nr, nr, nlag))
    src8  = work / 'og_in64.rsf'
    recs8 = work / 'og_recs64.rsf'
    write_double(src8, c64, [rsf.Axis(nlag, 0.1, -1.0, 'Lag', 's'),
                             rsf.Axis(nr, 1.0, 0.0, 'Receiver', None),
                             rsf.Axis(nr, 1.0, 0.0, 'Master', None),
                             rsf.Axis(nblk, 1.0, 0.0, 'Block', None)])
    write_double(recs8, xy8, [rsf.Axis(2, 1.0, 0.0, None, 'm'),
                              rsf.Axis(nr, 1.0, 0.0, 'Station', None)])
    out8, fout8, sout8 = (work / 'og_out64.rsf', work / 'og_fold64.rsf',
                          work / 'og_stack64.rsf')
    for args, maxgap8, minfold8, norm8 in [
        (['maxgap=1'],                          1, 1, False),
        (['maxgap=2', 'minfold=2', 'norm=y'],   2, 2, True),
    ]:
        name = ' '.join(['doff=97', 'maxoff=500'] + args)
        p = run(build, 'offgather', f'recs={recs8}', 'doff=97', 'maxoff=500', *args,
                f'foldout={fout8}', f'stackout={sout8}', src8, out=out8)
        check(f'offgather {name} on double runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        acc8, fld8, stk8 = gather64(c64, xy8, 97.0, 500.0, maxgap8, minfold8, norm8)
        g8, s8 = read_output(out8), read_output(sout8)
        check(f'offgather {name} on double writes native_double, the fold float',
              out_format(out8) == 'native_double' and out_format(sout8) == 'native_double'
              and out_format(fout8) == 'native_float',
              f'{out_format(out8)} {out_format(sout8)} {out_format(fout8)}')
        check(f'offgather {name} on double matches numpy float64 to {DTOL:g}, the gather, '
              'the fold and the stack',
              g8.dtype == np.float64 and g8.shape == acc8.shape and
              np.allclose(g8, acc8, rtol=DTOL, atol=DTOL) and
              np.array_equal(read_output(fout8), fld8.T) and
              s8.size == stk8.size and
              np.allclose(s8.reshape(stk8.shape), stk8, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(g8 - acc8)) if g8.shape == acc8.shape else g8.shape}')

    ## recs= is a table of coordinates, not samples: the output's type
    ## follows the volume. a double volume with a float recs= is double,
    ## a float volume with a double recs= float, and a double recs= of
    ## float32 values gives a float volume its float bytes
    p = run(build, 'offgather', f'recs={recs}', 'doff=100', src8, out=out8)
    check('offgather double volume, float recs= is double',
          p.returncode == 0 and out_format(out8) == 'native_double', p.stderr)
    p = run(build, 'offgather', f'recs={recs8}', 'doff=97', src, out=out8)
    check('offgather float volume, double recs= runs and is float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)
    write_double(recs8, xy.astype('=f8'), [rsf.Axis(2, 1.0, 0.0, None, 'm'),
                                           rsf.Axis(nr, 1.0, 0.0, 'Station', None)])
    ref8 = work / 'og_ref32.rsf'
    p0 = run(build, 'offgather', f'recs={recs}', 'doff=100', 'maxgap=1', 'norm=y', src, out=ref8)
    p  = run(build, 'offgather', f'recs={recs8}', 'doff=100', 'maxgap=1', 'norm=y', src, out=out8)
    check('offgather [control] a double recs= of float32 values gives a float volume its '
          'float bytes',
          p0.returncode == 0 and p.returncode == 0 and
          read_output(out8).tobytes() == read_output(ref8).tobytes(), p0.stderr + p.stderr)



def test_offgather_hand(build, work):
    ## the independent line: three stations at x = 0, 100 and 300 m, so
    ## the pair distances are 100, 200 and 300 m and doff = 100 puts
    ## them in bins 1, 2 and 3; master m's trace at receiver r is the
    ## constant 10 m + r + 1 (block 2 is -2 times block 1), and every
    ## value below is worked by hand from the spec (chain-tools-v1
    ## sect. 4), not from a loop.
    xy = np.array([[0, 0], [100, 0], [300, 0]], dtype='=f4')
    recs = work / 'ogh_recs.rsf'
    write_input(recs, xy, [rsf.Axis(2, 1.0, 0.0, None, 'm'),
                           rsf.Axis(3, 1.0, 0.0, 'Station', None)])
    val = np.array([[1, 2, 3], [11, 12, 13], [21, 22, 23]], dtype='=f4')
    c   = np.empty((2, 3, 3, 4), dtype='=f4')
    c[0] = val[:, :, None]
    c[1] = -2 * val[:, :, None]
    src = work / 'ogh_in.rsf'
    write_input(src, c, [rsf.Axis(4, 0.1, -0.2, 'Lag', 's'),
                         rsf.Axis(3, 1.0, 0.0, 'Receiver', None),
                         rsf.Axis(3, 1.0, 0.0, 'Master', None),
                         rsf.Axis(2, 1.0, 0.0, 'Block', None)])
    ## gather[bin][receiver], block 1, without gap filling
    gather = np.array([[ 1, 12, 23],
                       [11,  2,  0],
                       [ 0, 22, 13],
                       [21,  0,  3]], dtype='=f4')
    ## fold[bin][receiver], as foldout= reads back
    fold   = np.array([[1, 1, 1],
                       [1, 1, 0],
                       [0, 1, 1],
                       [1, 0, 1]], dtype='=f4')
    ## receiver 0's empty bin 2 lies between bins 1 and 3: (11 + 21)/2;
    ## receiver 2's empty bin 1 between bins 0 and 2: (23 + 13)/2;
    ## receiver 1's empty bin 3 is at the end and stays empty
    filled       = gather.copy()
    filled[2, 0] = 16
    filled[1, 2] = 18
    ## the stack: each bin's live traces summed, over their count; a
    ## filled trace has fold zero and is not in it (ruling 38), so the
    ## stack is the same at maxgap=1, where bin 1 would otherwise read
    ## (11 + 2 + 18) / 2
    stack = np.array([(1 + 12 + 23) / 3, (11 + 2) / 2, (22 + 13) / 2,
                      (21 + 3) / 2], dtype='=f4')

    for gap, want in ((0, gather), (1, filled)):
        out, fout, sout = (work / f'ogh_out{gap}.rsf',
                           work / f'ogh_fold{gap}.rsf',
                           work / f'ogh_stack{gap}.rsf')
        p = run(build, 'offgather', f'recs={recs}', 'doff=100',
                'maxoff=300', f'maxgap={gap}', f'foldout={fout}',
                f'stackout={sout}', src, out=out)
        check(f'offgather by hand, maxgap={gap}: runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        exp = np.stack([np.repeat(want[:, :, None], 4, axis=2),
                        np.repeat(-2 * want[:, :, None], 4, axis=2)])
        check(f'offgather by hand, maxgap={gap}: the gather',
              got.shape == exp.shape and np.allclose(got, exp, atol=1e-6),
              f'{got[0, :, :, 0] if got.ndim == 4 else got.shape}')
        check(f'offgather by hand, maxgap={gap}: the fold, fill left at zero',
              np.array_equal(read_output(fout), fold),
              f'{read_output(fout)}')
        sg  = read_output(sout)
        exs = np.stack([np.repeat(stack[:, None], 4, axis=1),
                        np.repeat(-2 * stack[:, None], 4, axis=1)])
        ok  = sg.size == exs.size and \
            np.allclose(sg.reshape(exs.shape), exs, atol=1e-6)
        check(f'offgather by hand, maxgap={gap}: the stack is each bin\'s live mean',
              ok, f'{sg.reshape(-1)[:16]}')


def deburst_time_ref(x, pct, niter, tol, thresh=None):
    x = x.astype('=f8').copy()
    R = None
    below = np.ones(x.shape[-1], dtype=bool)
    for _ in range(niter):
        env = analytic_env(x)
        if R is None:
            R = thresh if thresh is not None else np.percentile(env, pct)
        if env.max() <= R * (1.0 + tol):
            break
        below &= env <= R
        x = np.where(env > R, x * (R / env), x)
    return x, R, below


def test_deburst(build, work):
    rng = np.random.default_rng(20260916)
    n1  = 600
    ## band-limited noise: white noise smoothed by a short box
    x = np.convolve(rng.standard_normal(n1 + 8), np.ones(9) / 9.0, 'valid')
    x = x / np.sqrt(np.mean(x ** 2))
    x[300:304] += 10.0
    x = x.astype('=f4')
    src = work / 'db_in.rsf'
    write_input(src, x[None, :], [
        rsf.Axis(n1, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(1, 1.0, 0.0, None, None)])
    out = work / 'db_out.rsf'

    e0 = analytic_env(x)
    R  = float(np.percentile(e0, 70.0))
    for niter in (1, 5):
        p = run(build, 'deburst', 'domain=time', 'pct=70', f'niter={niter}',
                src, out=out)
        check(f'deburst time niter={niter} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref, R2, below = deburst_time_ref(x, 70.0, niter, 1e-3)
        got = read_output(out)[0]
        check(f'deburst time niter={niter} matches its numpy iteration',
              np.allclose(got, ref, rtol=1e-6,
                          atol=1e-6 * np.abs(ref).max()),
              f'max diff {np.abs(got - ref).max()}')
        check(f'deburst time niter={niter} leaves samples below the '
              'threshold exact',
              below.any() and np.array_equal(got[below], x[below]),
              f'{below.sum()} samples below')
        if niter == 1:
            hi = e0 > R
            check('deburst time gains each loud sample by R over its envelope',
                  hi.any() and np.allclose(got[hi], x[hi] * (R / e0[hi]),
                                           rtol=1e-6),
                  f'{hi.sum()} samples above')
            check('deburst time lowers the burst to the threshold',
                  abs(analytic_env(got)[301] - R) <= 1e-2 * R,
                  f'{analytic_env(got)[301]} vs {R}')
            p = run(build, 'deburst', 'domain=time', f'thresh={R!r}', src,
                    out=out)
            check('deburst thresh= at the percentile matches pct=',
                  p.returncode == 0
                  and np.array_equal(read_output(out)[0], got))
    p = run(build, 'deburst', 'domain=time', 'thresh=100', src, out=out)
    check('deburst passes a trace below the threshold through unchanged',
          p.returncode == 0 and np.array_equal(read_output(out)[0], x),
          p.stderr)

    for n in (512, 511):
        k  = 40
        t  = np.arange(n) * 0.004
        y  = rng.standard_normal(n) \
           + 8.0 * np.cos(2 * np.pi * k / (n * 0.004) * t)
        y  = y.astype('=f4')
        src = work / f'db_freq_{n}.rsf'
        write_input(src, y[None, :], [
            rsf.Axis(n, 0.004, 0.0, 'Time', 's'),
            rsf.Axis(1, 1.0, 0.0, None, None)])
        X  = np.fft.rfft(y.astype('=f8'))
        M  = np.abs(X)
        R  = float(np.percentile(M, 90.0))
        g  = np.minimum(1.0, R / np.where(M > 0, M, 1.0))
        ref = np.fft.irfft(X * g, n)
        p = run(build, 'deburst', 'domain=freq', 'pct=90', src, out=out)
        check(f'deburst freq n={n} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)[0]
        check(f'deburst freq n={n} matches its numpy construction',
              np.allclose(got, ref, rtol=1e-6,
                          atol=1e-6 * np.abs(ref).max()),
              f'max diff {np.abs(got - ref).max()}')
        Y = np.fft.rfft(got.astype('=f8'))
        check(f'deburst freq n={n} brings the tone to the threshold',
              abs(np.abs(Y[k]) - R) <= 1e-5 * R, f'{np.abs(Y[k])} vs {R}')
        big = M > 1e-2 * M.max()
        dph = np.angle(Y[big] * np.conj(X[big]))
        check(f'deburst freq n={n} keeps the phase',
              np.abs(dph).max() < 1e-4,
              f'max phase change {np.abs(dph).max()}')
        keep = M <= R
        check(f'deburst freq n={n} leaves bins below the threshold',
              np.allclose(np.abs(Y[keep]), M[keep], rtol=1e-4,
                          atol=1e-5 * M.max()))
    ## clip=soft: claerbout's 1/sqrt(1 + (a/R)^2) on the envelope, one pass
    src = work / 'db_in.rsf'
    R   = float(np.percentile(e0, 70.0))
    p = run(build, 'deburst', 'domain=time', 'pct=70', 'clip=soft', src,
            out=out)
    check('deburst clip=soft runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref = x.astype('=f8') / np.sqrt(1.0 + (e0 / R) ** 2)
        got = read_output(out)[0]
        check('deburst clip=soft matches its numpy construction',
              np.allclose(got, ref, rtol=1e-6,
                          atol=1e-6 * np.abs(ref).max()),
              f'max diff {np.abs(got - ref).max()}')
        check('deburst clip=soft touches every sample',
              np.all(np.abs(got) <= np.abs(x)) and np.any(got != x))

    ## back=local: a threshold per bin, ratio times the running median
    n = 512
    src = work / 'db_freq_512.rsf'
    y = read_output(src)[0]
    X = np.fft.rfft(y.astype('=f8'))
    M = np.abs(X)
    r, ratio = 5, 3.0
    med = np.array([np.median(M[max(0, k - r + 1):min(len(M) - 1, k + r - 1) + 1])
                    for k in range(len(M))])
    thr = ratio * med
    g   = np.minimum(1.0, thr / np.where(M > 0, M, 1.0))
    ref = np.fft.irfft(X * g, n)
    p = run(build, 'deburst', 'domain=freq', 'back=local', f'rect={r}',
            f'ratio={ratio}', src, out=out)
    check('deburst back=local runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)[0]
        check('deburst back=local matches its numpy construction',
              np.allclose(got, ref, rtol=1e-6,
                          atol=1e-6 * np.abs(ref).max()),
              f'max diff {np.abs(got - ref).max()}')
        Y = np.fft.rfft(got.astype('=f8'))
        check('deburst back=local brings the tone to its neighbourhood',
              abs(np.abs(Y[40]) - thr[40]) <= 1e-5 * thr[40],
              f'{np.abs(Y[40])} vs {thr[40]}')
        check('deburst back=local leaves the noise bins',
              np.mean(M <= thr) > 0.9)
    p = run(build, 'deburst', 'domain=freq', 'back=local', src, out=out)
    check('deburst back=local refuses a missing rect=', p.returncode != 0)
    p = run(build, 'deburst', 'domain=time', 'back=local', 'rect=3', src,
            out=out)
    check('deburst refuses back=local in the time domain', p.returncode != 0)

    p = run(build, 'deburst', 'pct=70', src, out=out)
    check('deburst refuses a missing domain', p.returncode != 0)

    ## independent of the transcribed iteration (the 2026-09-26 review's
    ## F06): in frequency, 3 cos(w t) + 0.5 cos(2 w t) on bin 64 of 1024
    ## under thresh=300 clips |X| at bin 64 from 1536 to 300 with its
    ## phase kept and leaves bin 128 (256) alone; in time, a bin tone of
    ## amplitude 1 stepped to 5 over samples 300 to 400 under thresh=1
    ## leaves the quiet stretch and brings the loud block to amplitude 1
    n1d, dd_ = 1024, 0.01
    ttd = np.arange(n1d) * dd_
    wd = 2 * np.pi * 64 / (n1d * dd_)
    axd = [rsf.Axis(n1d, dd_, 0.0, 'Time', 's'), rsf.Axis(1, 1.0, 0.0, None, None)]
    x2 = (3.0 * np.cos(wd * ttd) + 0.5 * np.cos(2 * wd * ttd)).astype('=f4')
    srcd = work / 'db_tones.rsf'
    write_input(srcd, x2[None, :], axd)
    p = run(build, 'deburst', 'domain=freq', 'thresh=300', srcd, out=out)
    if p.returncode == 0:
        X2 = np.fft.rfft(x2.astype('=f8'))
        Y2 = np.fft.rfft(read_output(out).reshape(-1).astype('=f8'))
        check('deburst F06 domain=freq clips the loud bin to thresh= and keeps its phase',
              abs(abs(Y2[64]) - 300.0) < 1e-3 and abs(abs(Y2[128]) - abs(X2[128])) < 1e-3
              and abs(np.angle(Y2[64] * np.conj(X2[64]))) < 1e-6,
              f'|Y| {abs(Y2[64]):.4f} at 64, {abs(Y2[128]):.4f} at 128')
    else:
        check('deburst F06 domain=freq runs', False, p.stderr)
    ampd = np.ones(n1d)
    ampd[300:400] = 5.0
    xt = (ampd * np.cos(wd * ttd)).astype('=f4')
    write_input(srcd, xt[None, :], axd)
    p = run(build, 'deburst', 'domain=time', 'thresh=1', srcd, out=out)
    if p.returncode == 0:
        yt = read_output(out).reshape(-1).astype('=f8')
        hw = np.hanning(80)
        loud = np.abs(np.fft.rfft(yt[310:390] * hw)).max() / \
            np.abs(np.fft.rfft(np.cos(wd * ttd)[310:390] * hw)).max()
        check('deburst F06 domain=time leaves the quiet stretch and levels the loud block',
              np.abs(yt[100:250] - xt[100:250]).max() < 0.05 and abs(loud - 1.0) < 0.03,
              f'quiet change {np.abs(yt[100:250] - xt[100:250]).max():.4f}, loud {loud:.4f}')
    else:
        check('deburst F06 domain=time runs', False, p.stderr)


def psd_ref(x, d, hann):
    n = x.shape[-1]
    w = np.sin(np.pi * (np.arange(n) + 1) / (n + 1)) ** 2 if hann \
        else np.ones(n)
    u = np.mean(w ** 2)
    P = 2.0 * d / (n * u) * np.abs(np.fft.rfft(w * x.astype('=f8'))) ** 2
    P[..., 0] *= 0.5
    if n % 2 == 0:
        P[..., -1] *= 0.5
    return P, w, u


def test_psd(build, work):
    rng = np.random.default_rng(20260916)
    d = 0.01
    ## a tone of amplitude 3 at bin 5 of 64: A^2/2 at that bin, nothing else
    n = 64
    t = np.arange(n) * d
    x = (3.0 * np.cos(2 * np.pi * 5 / (n * d) * t)).astype('=f4')
    src = work / 'psd_tone.rsf'
    write_input(src, x[None, :], [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(1, 1.0, 0.0, None, None)])
    out = work / 'psd_out.rsf'
    ## many traces, in blocks and in parallel: each against numpy.
    m = rng.standard_normal((37, n)).astype('=f4')
    msrc = work / 'psd_many.rsf'
    write_input(msrc, m, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(37, 1.0, 0.0, None, None)])
    mout = work / 'psd_many_out.rsf'
    p = run(build, 'psd', 'taper=none', msrc, out=mout)
    check('psd many traces runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        F    = np.fft.rfft(m.astype('=f8'), axis=-1)
        want = 2.0 * d / n * np.abs(F) ** 2
        want[:, 0]  *= 0.5
        want[:, -1] *= 0.5
        check('psd many traces equal numpy in order',
              np.allclose(read_output(mout), want, rtol=1e-5,
                          atol=1e-6 * want.max()))

    p = run(build, 'psd', 'taper=none', src, out=out)
    check('psd taper=none runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)[0]
        df  = 1.0 / (n * d)
        check('psd puts A^2/2 over d1 at the tone',
              abs(got[5] * df - 4.5) <= 1e-6 * 4.5, f'{got[5] * df}')
        rest = np.delete(got, 5)
        check('psd puts nothing elsewhere',
              np.abs(rest).max() <= 1e-6 * got[5])
        f = rsf.RsfFile(out)
        ax = f.axes[0]
        check('psd frequency axis',
              ax.n == n // 2 + 1 and ax.o == 0.0 and ax.d == 1.0 / (n * d)
              and ax.label == 'Frequency' and ax.unit == 'Hz', repr(ax))

    for n in (4096, 4095):
        sigma = 2.0
        x = (sigma * rng.standard_normal((3, n))).astype('=f4')
        src = work / f'psd_noise_{n}.rsf'
        write_input(src, x, [
            rsf.Axis(n, d, 0.0, 'Time', 's'),
            rsf.Axis(3, 1.0, 0.0, None, None)])
        p = run(build, 'psd', src, out=out)
        check(f'psd hann n={n} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out)
        ref, w, u = psd_ref(x, d, True)
        check(f'psd hann n={n} matches its numpy construction',
              np.allclose(got, ref, rtol=1e-6, atol=1e-6 * ref.max()),
              f'max diff {np.abs(got - ref).max()}')
        df    = 1.0 / (n * d)
        total = got.sum(axis=1) * df
        msq   = np.mean((w * x.astype('=f8')) ** 2, axis=1) / u
        check(f'psd hann n={n} obeys parseval',
              np.allclose(total, msq, rtol=1e-5), f'{total} vs {msq}')
        check(f'psd hann n={n} integrates white noise to its variance',
              np.all(np.abs(total - sigma ** 2) < 0.1 * sigma ** 2),
              f'{total}')
        check(f'psd n={n} bin count',
              got.shape[1] == n // 2 + 1, repr(got.shape))
    p = run(build, 'psd', 'taper=tukey', src, out=out)
    check('psd refuses an unknown taper', p.returncode != 0)

    ## float64 (issue #195): a double input's densities are written as
    ## native_double, held to numpy's float64 construction at the
    ## double tolerance, relative to each spectrum's peak, both tapers
    for n in (4096, 4095):
        x64  = fine64(rng, (3, n)) * 2.0
        src8 = work / f'psd_noise64_{n}.rsf'
        out8 = work / 'psd_out64.rsf'
        write_double(src8, x64, [
            rsf.Axis(n, d, 0.0, 'Time', 's'),
            rsf.Axis(3, 1.0, 0.0, None, None)])
        for hann in (True, False):
            args = [] if hann else ['taper=none']
            name = f'psd {"hann" if hann else "taper=none"} n={n} on double'
            p = run(build, 'psd', *args, src8, out=out8)
            check(f'{name} runs', p.returncode == 0, p.stderr)
            if p.returncode != 0:
                continue
            check(f'{name} writes native_double',
                  out_format(out8) == 'native_double', out_format(out8))
            got = read_output(out8)
            ref, _w, _u = psd_ref(x64, d, hann)
            check(f'{name} matches numpy float64 to {DTOL:g} of the peak',
                  got.dtype == np.float64 and got.shape == ref.shape and
                  np.allclose(got, ref, rtol=DTOL,
                              atol=DTOL * ref.max(axis=1, keepdims=True)),
                  f'max diff {np.abs(got - ref).max() / ref.max():.2e} '
                  f'of the peak' if got.shape == ref.shape else
                  f'shape {got.shape}')


## ---- the thread count ---------------------------------------------------
## the streaming tools (bandpass, detrend, scale, fft1, winselect, psd)
## transform a block of traces in parallel and must write the same
## bytes at any thread count. a build without openmp runs one thread
## at any count and cannot fail this, so it is skipped out loud and
## counted rather than passed (review 2026-09-25, 1.4); the contract is
## tested where the build has openmp (the gcc ci leg).

def _has_openmp(build):
    '''whether the gb binary links an openmp runtime: gcc's libgomp
    imports GOMP_ symbols, llvm's libomp __kmpc_ ones, and the
    library's own name appears in the dynamic section either way.'''
    try:
        data = (Path(build) / 'gb').read_bytes()
    except OSError:
        return False
    return any(tag in data for tag in (b'GOMP_', b'__kmpc_', b'libgomp',
                                       b'libomp'))


def test_threads(build, work):
    if not _has_openmp(build):
        skip('threads: the same bytes at 1 and 3 threads',
             'the build has no openmp, so every count is one thread; '
             'tested on the gcc ci leg')
        return
    rng = np.random.default_rng(20260918)
    n, m = 300, 41
    x = rng.standard_normal((m, n)).astype('=f4')
    src = work / 'thr_in.rsf'
    write_input(src, x, [
        rsf.Axis(n, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(m, 1.0, 0.0, None, None)])
    cube = rng.standard_normal((9, 4, 50)).astype('=f4')
    csrc = work / 'thr_cube.rsf'
    write_input(csrc, cube, [
        rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(4, 1.0, 0.0, None, None),
        rsf.Axis(9, 1.0, 0.0, None, None)])
    spec = work / 'thr_spec.rsf'
    p = run(build, 'fft1', src, out=spec)
    check('threads: the spectrum for the inverse', p.returncode == 0, p.stderr)
    vel, _ = eq_cube(work, 'thr', lambda h: 2000.0 + 0.5 * h, n1=21, n2=21, n3=21)
    sta = eq_table(work, 'thr_sta', [(200.0, 300.0, 0.0), (700.0, 500.0, 0.0), (500.0, 800.0, 0.0)])
    cases = [
        ('ttfield',   [f'stations={sta}', 'fine=10', 'boxh=8', 'boxup=3', 'boxdown=8'], vel),
        ('bandpass',  ['flo=5', 'fhi=40'], src),
        ('detrend',   ['knot=0.3'], src),
        ('detrend',   ['type=gauss', 'smooth=0.1', 'npass=2'], src),
        ('scale',     ['axis=1'], src),
        ('fft1',      [], src),
        ('fft1',      ['inv=y'], spec),
        ('winselect', ['keep=50'], csrc),
        ('psd',       [], src),
    ]
    for tool, args, inp in cases:
        label = ' '.join([tool] + args)
        outs  = []
        for nthr in (1, 3):
            out = work / f'thr_{tool}_{nthr}.rsf'
            env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR,
                       OMP_NUM_THREADS=str(nthr))
            cmd = ([str(build / 'gb'), tool] + args +
                   [str(inp), str(out), 'pack=y'])
            p = subprocess.run(cmd, capture_output=True, text=True, env=env)
            check(f'{label} runs at {nthr} threads', p.returncode == 0,
                  p.stderr)
            outs.append(out.read_bytes() if p.returncode == 0 else None)
        check(f'{label} is the same bytes at 1 and 3 threads',
              outs[0] is not None and outs[0] == outs[1])


## ---- dispersion, pickpanel, beamsteer ---------------------------------
## docs/specs/surface-wave-v1.md sect. 5, anchors S1 to S3: the
## phase-shift transform, the guided maximum, and the plane-wave dip
## spectrum, each against a numpy construction written from the spec.

def sw_band_spectrum(n, d, flo, fhi):
    '''a smooth band-limited real spectrum on rfft bins.'''
    f = np.fft.rfftfreq(n, d)
    w = np.zeros_like(f)
    m = (f >= flo) & (f <= fhi)
    w[m] = np.sin(np.pi * (f[m] - flo) / (fhi - flo)) ** 2
    return f, w


def dispersion_ref(u, d, x, vmin, vmax, nv, fmin, fmax, norm=True):
    n = u.shape[-1]
    U = np.fft.rfft(u.astype('=f8'), axis=-1) * d
    f = np.fft.rfftfreq(n, d)
    k = np.nonzero((f >= fmin - 1e-12) & (f <= fmax + 1e-12))[0]
    v = np.linspace(vmin, vmax, nv)
    if norm:
        mag = np.abs(U)
        U = np.where(mag > 0, U / np.where(mag > 0, mag, 1.0), 0.0)
    A = np.empty((nv, len(k)))
    for i, c in enumerate(v):
        ph = np.exp(1j * 2 * np.pi * f[k][None, :] * np.abs(x)[:, None] / c)
        A[i] = np.abs((U[:, k] * ph).sum(axis=0)) / u.shape[0]
    return A, f[k], v


def test_dispersion_side(build, work):
    '''surface-wave-v1.md D1, ruled 2026-09-24: a two-sided gather must
    say what to do with its branches. Two branches at different
    velocities is a directional noise field, the case the ruling is
    about: each side recovers its own velocity, and folding reports one
    that is neither.'''
    n1, dt, f0 = 512, 0.004, 25.0
    t = np.arange(n1) * dt
    ## 50 and 47 are coprime, so no |x| collides when the fold happens
    xs = np.concatenate([np.arange(-10, 0) * 50.0, np.arange(1, 12) * 47.0])
    arr = np.zeros((len(xs), n1))
    for j, xx in enumerate(xs):
        c = 400.0 if xx > 0 else 600.0
        a = (np.pi * f0 * (t - abs(xx) / c)) ** 2
        arr[j] = (1.0 - 2.0 * a) * np.exp(-a)
    arr = arr.astype('=f4')
    two = work / 'side_two.rsf'
    write_input(two, arr, [rsf.Axis(n1, dt, 0.0, 'Time', 's'),
                           rsf.Axis(len(xs), 1.0, 0.0, 'Trace', None)])
    xf = work / 'side_x.rsf'
    write_input(xf, xs.astype('=f4'),
                [rsf.Axis(len(xs), 1.0, 0.0, 'Offset', 'm')])
    one = work / 'side_one.rsf'
    write_input(one, arr[10:], [rsf.Axis(n1, dt, 0.0, 'Time', 's'),
                                rsf.Axis(len(xs) - 10, 47.0, 47.0, 'Offset', 'm')])
    grid = ['vmin=200', 'vmax=900', 'nv=141']
    out  = work / 'side_out.rsf'

    p = run(build, 'dispersion', *grid, f'x={xf}', two, out=out)
    check('dispersion refuses a two-sided gather without offsets= (D1)',
          p.returncode != 0 and 'offsets=' in p.stderr, p.stderr)

    p = run(build, 'dispersion', *grid, one, out=out)
    check('dispersion still takes a one-sided gather unasked (D1)',
          p.returncode == 0, p.stderr)

    p = run(build, 'dispersion', *grid, f'x={xf}', 'side=bogus', two, out=out)
    check('dispersion refuses an unknown side=',
          p.returncode != 0, p.stderr)

    ## offsets= is the name; side=, its name before 2026-09-26, is an
    ## alias, so the two give the same panel bit for bit
    peak = {}
    for side in ('fold', 'causal', 'acausal'):
        p = run(build, 'dispersion', *grid, f'x={xf}', f'offsets={side}',
                two, out=out)
        check(f'dispersion offsets={side} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            return
        got = read_output(out)
        p = run(build, 'dispersion', *grid, f'x={xf}', f'side={side}',
                two, out=out)
        check(f'dispersion side={side} is offsets={side}',
              p.returncode == 0 and np.array_equal(read_output(out), got),
              p.stderr)
        g   = rsf.RsfFile(out)
        fk  = g.axes[0].o + g.axes[0].d * np.arange(g.axes[0].n)
        v   = g.axes[1].o + g.axes[1].d * np.arange(g.axes[1].n)
        col = got[:, np.argmin(np.abs(fk - f0))]
        peak[side] = (v[col.argmax()], col.max())

    dv = 900.0 / 140.0
    check('dispersion side=causal recovers the causal branch alone',
          abs(peak['causal'][0] - 400.0) <= dv and peak['causal'][1] > 0.95,
          repr(peak['causal']))
    check('dispersion side=acausal recovers the acausal branch alone',
          abs(peak['acausal'][0] - 600.0) <= dv and peak['acausal'][1] > 0.95,
          repr(peak['acausal']))
    ## the point of the ruling: folding two branches that disagree gives a
    ## velocity neither of them has, and a worse panel than either side
    check('dispersion side=fold averages branches that disagree',
          peak['fold'][1] < min(peak['causal'][1], peak['acausal'][1]),
          repr(peak))


def test_dispersion_axis2(build, work):
    '''surface-wave-v1.md sect. 2, issue #372, ruled 2026-12-05: without
    x=, an axis 2 that carries no unit is read as the offsets as
    before, and one line on stderr says so and names x=. One master of
    a noisecorr volume is the case: its Receiver axis counts traces.'''
    mst = work / 'dax_master.rsf'
    sta = np.array([[0.0, 0.0], [300.0, 0.0], [600.0, 0.0]])  # [m]
    try:
        import scipy  # noqa: F401
        chain = True
    except ImportError:
        chain = False
    if chain:
        write_input(work / 'dax_recs.rsf', sta, [rsf.Axis(2), rsf.Axis(3)])
        cc   = work / 'dax_cc.rsf'
        made = [run(build, 'noisesrc', 'x0=300', 'y0=0', 'r1=3000', 'r2=5000',
                    'nsrc=40', f'out={work / "dax_srcs.rsf"}'),
                run(build, 'math', 'n1=3', 'n2=3', 'n3=8', 'd1=4000', 'd2=4000',
                    'o1=-4000', 'o2=-4000', 'd3=0.5', 'o3=0.5', 'result=1000',
                    f'out={work / "dax_c.rsf"}'),
                run(build, 'membrane', f'recs={work / "dax_recs.rsf"}',
                    f'srcs={work / "dax_srcs.rsf"}', work / 'dax_c.rsf',
                    work / 'dax_g.rsf'),
                run(build, 'noisecorr', f'srcs={work / "dax_srcs.rsf"}',
                    'maxlag=4', 'dt=0.02', work / 'dax_g.rsf', cc)]
        made.append(run(build, 'window', 'n3=1', 'f3=0', 'min1=0', cc, out=mst))
        ok = all(m.returncode == 0 for m in made)
        check('dispersion #372 a master of a noisecorr volume is made', ok,
              ' | '.join(m.stderr.strip() for m in made if m.returncode != 0))
        if not ok:
            return
    else:
        ## membrane needs scipy, which a runner may lack: a master with
        ## the header noisecorr and window leave (lag in s on axis 1,
        ## Receiver on axis 2 with d2 = 1 and no unit) is written by
        ## hand, so the line and the panel are held there too
        rng = np.random.default_rng(372)
        write_input(mst, rng.standard_normal((3, 201)),
                    [rsf.Axis(201, 0.02, 0.0, 'Lag', 's'),
                     rsf.Axis(3, 1.0, 0.0, 'Receiver', None)])
    ax2 = rsf.RsfFile(mst).axes[1]
    check('dispersion #372 the master\'s axis 2 counts receivers: '
          'Receiver, d2 = 1, no unit [control]',
          ax2.label == 'Receiver' and ax2.d == 1.0 and not ax2.unit,
          f'{ax2}')
    grid = ['vmin=100', 'vmax=3000', 'nv=30']
    out  = work / 'dax_panel.rsf'
    p    = run(build, 'dispersion', *grid, mst, out=out)
    line = p.stderr.strip().splitlines()
    check('dispersion #372 a Receiver axis read as offsets is said in one '
          'line that names the axis and x=, and the run goes on',
          p.returncode == 0 and len(line) == 1
          and line[0].startswith(f'dispersion: axis 2 of {mst} ')
          and 'label2="Receiver", o2=0, d2=1, no unit2' in line[0]
          and 'is read as the offsets' in line[0]
          and line[0].endswith('with x='),
          f'exit {p.returncode}: {p.stderr!r}')
    if p.returncode != 0:
        return
    ## the run goes on as before: the panel of offsets 0, 1 and 2, and a
    ## velocity axis with no unit
    u   = read_output(mst).reshape(3, -1)
    d1  = rsf.RsfFile(mst).axes[0].d
    ref, _, _ = dispersion_ref(u, d1, np.arange(3.0), 100.0, 3000.0, 30,
                               0.0, 0.5 / d1)
    got = read_output(out).reshape(30, -1)
    check('dispersion #372 the panel is the one of offsets 0, 1 and 2, '
          'as before',
          got.shape == ref.shape
          and np.allclose(got, ref, rtol=1e-5, atol=1e-5)
          and not rsf.RsfFile(out).axes[1].unit,
          f'{got.shape} vs {ref.shape}')
    ## the same master read from stdin is named as the input
    with open(mst, 'rb') as fh:
        q = subprocess.run([str(Path(build) / 'gb'), 'dispersion', *grid,
                            f'out={work / "dax_stdin.rsf"}'], stdin=fh,
                           capture_output=True, text=True,
                           env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('dispersion #372 a master on stdin is named as the input',
          q.returncode == 0
          and q.stderr.startswith('dispersion: axis 2 of the input (label2='),
          f'exit {q.returncode}: {q.stderr!r}')
    ## the offsets given by x=: nothing to say, and the panel is in m/s
    xf = work / 'dax_x.rsf'
    write_input(xf, sta[:, 0], [rsf.Axis(3, 1.0, 0.0, 'Offset', 'm')])
    p = run(build, 'dispersion', *grid, f'x={xf}', mst, out=out)
    check('dispersion #372 with x= the same master says nothing',
          p.returncode == 0 and p.stderr == ''
          and rsf.RsfFile(out).axes[1].unit == 'm/s',
          f'exit {p.returncode}: {p.stderr!r}')
    ## an axis 2 with a unit holds offsets, whatever its label, and one
    ## with neither a label nor a unit is named as it is
    for name, lab, unit, says in [('offsets in m', 'Offset', 'm', None),
                                  ('a labeled axis with a unit', 'Receiver',
                                   'm', None),
                                  ('no label and no unit', None, None,
                                   '(no label2, o2=0, d2=300, no unit2)')]:
        src = work / 'dax_in.rsf'
        write_input(src, u, [rsf.Axis(u.shape[1], d1, 0.0, 'Lag', 's'),
                             rsf.Axis(3, 300.0, 0.0, lab, unit)])
        p = run(build, 'dispersion', *grid, src, out=out)
        check(f'dispersion #372 axis 2 with {name}: '
              f'{"one line" if says else "nothing said"}',
              p.returncode == 0
              and (p.stderr == '' if says is None
                   else p.stderr.count('\n') == 1 and says in p.stderr),
              f'exit {p.returncode}: {p.stderr!r}')


def test_dispersion(build, work):
    n, d = 1024, 0.004
    nx, dx = 24, 10.0
    x  = np.arange(nx) * dx                                # [m]
    f, w = sw_band_spectrum(n, d, 4.0, 40.0)
    c  = 400.0 - 4.0 * f                                   # [m/s] c(f)
    with np.errstate(divide='ignore', invalid='ignore'):
        ph = np.exp(-1j * 2 * np.pi * f[None, :] * x[:, None]
                    / np.where(c > 0, c, 1.0)[None, :])
    U = w[None, :] * ph
    u = np.fft.irfft(U, n, axis=-1).astype('=f4')
    src = work / 'disp_in.rsf'
    write_input(src, u, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(nx, dx, 0.0, 'Offset', 'm')])
    out = work / 'disp_out.rsf'
    vmin, vmax, nv = 200.0, 420.0, 111
    args = [f'vmin={vmin}', f'vmax={vmax}', f'nv={nv}', 'fmin=5',
            'fmax=38']
    p = run(build, 'dispersion', *args, src, out=out)
    check('dispersion runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(out)
    ref, fk, v = dispersion_ref(u, d, x, vmin, vmax, nv, 5.0, 38.0)
    check('dispersion matches its numpy construction',
          got.shape == ref.shape and np.allclose(got, ref, rtol=1e-6,
                                                 atol=1e-6),
          f'{got.shape} vs {ref.shape}')
    g = rsf.RsfFile(out)
    check('dispersion axes',
          g.axes[0].label == 'Frequency' and g.axes[0].unit == 'Hz'
          and abs(g.axes[0].o - fk[0]) < 1e-9
          and g.axes[1].n == nv and g.axes[1].o == vmin
          and g.axes[1].unit == 'm/s', f'{g.axes[0]!r} {g.axes[1]!r}')
    pick = v[got.argmax(axis=0)]
    want = 400.0 - 4.0 * fk
    dv   = v[1] - v[0]
    check('dispersion argmax recovers c(f) within one bin',
          np.all(np.abs(pick - want) <= dv + 1e-9),
          f'max miss {np.abs(pick - want).max()} vs bin {dv}')
    ## a non-dispersive mode at a grid velocity: the peak is exactly one
    c0  = 300.0
    u0  = np.fft.irfft(w[None, :] * np.exp(-1j * 2 * np.pi * f[None, :]
                                           * x[:, None] / c0),
                       n, axis=-1).astype('=f4')
    src0 = work / 'disp_in0.rsf'
    write_input(src0, u0, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(nx, dx, 0.0, 'Offset', 'm')])
    p = run(build, 'dispersion', *args, src0, out=out)
    if p.returncode == 0:
        g0 = read_output(out)
        check('dispersion peak is one at a grid velocity under norm=y',
              np.allclose(g0.max(axis=0), 1.0, rtol=1e-6)
              and np.all(v[g0.argmax(axis=0)] == c0),
              f'{g0.max(axis=0).min()} at {v[g0.argmax(axis=0)][:3]}')
    p = run(build, 'dispersion', *args, src, out=out)

    xf = work / 'disp_x.rsf'
    write_input(xf, x.astype('=f4'), [rsf.Axis(nx, 1.0, 0.0, None, 'm')])
    p = run(build, 'dispersion', *args, f'x={xf}', src, out=out)
    check('dispersion x= equals the axis-2 route',
          p.returncode == 0 and np.array_equal(read_output(out), got),
          p.stderr)
    write_input(xf, (-x).astype('=f4'), [rsf.Axis(nx, 1.0, 0.0, None, 'm')])
    p = run(build, 'dispersion', *args, f'x={xf}', src, out=out)
    check('dispersion negative offsets image the same moveout',
          p.returncode == 0 and np.allclose(read_output(out), got,
                                            rtol=1e-6, atol=1e-6))
    p = run(build, 'dispersion', *args, 'norm=n', src, out=out)
    check('dispersion norm=n runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        ref2, _, _ = dispersion_ref(u, d, x, vmin, vmax, nv, 5.0, 38.0,
                                    norm=False)
        check('dispersion norm=n matches numpy',
              np.allclose(read_output(out), ref2, rtol=1e-6,
                          atol=1e-6 * ref2.max()))
    p = run(build, 'dispersion', 'vmin=200', 'vmax=400', src, out=out)
    check('dispersion refuses a missing nv=', p.returncode != 0)

    ## the 2026-09-26 review's 4.3 (N13), independent of the transform's
    ## loop: a time-domain Ricker plane wave at 300 m/s on 24 traces with
    ## the last 12 or 20 dead. the coherence of the traces present is one
    ## at c0 whatever the dead count (Park, Miller and Xia 1998, the sum
    ## over the traces present), and the header says how many were live
    tt = np.arange(1024) * 0.004
    xr = np.arange(24) * 10.0 + 20.0
    q = (np.pi * 15.0 * (tt[None, :] - 0.5 - xr[:, None] / 300.0)) ** 2
    rk = ((1.0 - 2.0 * q) * np.exp(-q)).astype('=f4')
    for dead in (12, 20):
        gd = rk.copy()
        gd[24 - dead:] = 0.0
        srcd = work / 'disp_dead.rsf'
        write_input(srcd, gd, [rsf.Axis(1024, 0.004, 0.0, 'Time', 's'),
                               rsf.Axis(24, 10.0, 20.0, 'Offset', 'm')])
        p = run(build, 'dispersion', 'vmin=100', 'vmax=600', 'nv=501', 'fmin=5',
                'fmax=30', srcd, out=out)
        if p.returncode == 0:
            pd_ = read_output(out)
            live = rsf.RsfFile(out).header.get('dispersion_live')
            check(f'dispersion 4.3 with {dead} of 24 traces dead the panel is one at c0',
                  abs(float(pd_.max()) - 1.0) < 1e-5
                  and np.all(np.abs(pd_.argmax(axis=0) * 1.0 + 100.0 - 300.0) <= 1.0),
                  f'max {pd_.max():.6f}')
            check(f'dispersion 4.3 the header counts the {24 - dead} live traces',
                  live is not None and int(float(live)) == 24 - dead, repr(live))
        else:
            check(f'dispersion 4.3 runs with {dead} dead traces', False, p.stderr)
        ## norm=n divides by the live count too (ruled 2026-09-26): the
        ## live traces are one trace shifted, so at c0 their sum is the
        ## live count times one trace's amplitude spectrum, and the panel
        ## there is that spectrum whatever the dead count
        p = run(build, 'dispersion', 'vmin=100', 'vmax=600', 'nv=501', 'fmin=5',
                'fmax=30', 'norm=n', srcd, out=out)
        check(f'dispersion norm=n runs with {dead} dead traces',
              p.returncode == 0, p.stderr)
        if p.returncode == 0:
            pn   = read_output(out)
            fr   = np.fft.rfftfreq(1024, 0.004)
            band = (fr >= 5.0 - 1e-9) & (fr <= 30.0 + 1e-9)
            amp  = np.abs(np.fft.rfft(rk[0].astype('=f8')))[band] * 0.004
            check(f'dispersion norm=n with {dead} of 24 traces dead is one '
                  f'trace\'s spectrum at c0',
                  pn.shape[1] == amp.size
                  and np.allclose(pn[200], amp, rtol=1e-5, atol=1e-6 * amp.max()),
                  f'max ratio {np.max(pn[200] / amp) if pn.shape[1] == amp.size else "-"}')

    ## S2: the picker on this panel, then with a weaker second mode
    pk  = work / 'disp_pick.rsf'
    qo  = work / 'disp_q.rsf'
    p = run(build, 'dispersion', *args, src, out=out)
    p = run(build, 'pickpanel', 'corr=0.1', f'qout={qo}', out, out=pk)
    check('pickpanel runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        picks = read_output(pk).reshape(-1)
        check('pickpanel recovers c(f) within one bin',
              picks.shape == (len(fk),)
              and np.all(np.abs(picks - want) <= dv + 1e-9),
              f'{picks[:5]} vs {want[:5]}')
        q = read_output(qo).reshape(-1)
        check('pickpanel qout= is the panel at the pick',
              np.allclose(q, got.max(axis=0), rtol=1e-6))
    c2 = 250.0 + 2.0 * f
    with np.errstate(divide='ignore', invalid='ignore'):
        ph2 = np.exp(-1j * 2 * np.pi * f[None, :] * x[:, None]
                     / np.where(c2 > 0, c2, 1.0)[None, :])
    u2 = np.fft.irfft(U + 0.3 * w[None, :] * ph2, n, axis=-1).astype('=f4')
    src2 = work / 'disp_in2.rsf'
    write_input(src2, u2, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(nx, dx, 0.0, 'Offset', 'm')])
    p = run(build, 'dispersion', *args, src2, out=out)
    p = run(build, 'pickpanel', 'corr=0.1', out, out=pk)
    check('pickpanel with a weaker second mode runs', p.returncode == 0,
          p.stderr)
    if p.returncode == 0:
        picks = read_output(pk).reshape(-1)
        check('pickpanel corridor follows the stronger mode',
              np.all(np.abs(picks - want) <= 2 * dv + 1e-9),
              f'max miss {np.abs(picks - want).max()}')
    p = run(build, 'pickpanel', 'corr=0.1', 'qmin=2', out, out=pk)
    check('pickpanel qmin= above the panel ends the curve at once',
          p.returncode == 0 and np.count_nonzero(read_output(pk)) <= 1)

    ## float64 in, float64 out (issue #195): a double gather is held,
    ## transformed and its panel kept in double, fnorm= dividing in
    ## double, where a float gather's panel is float. the gather and the
    ## offsets hold values float32 cannot, so a narrowing anywhere fails
    ## the double tolerance
    x64 = x + 1e-7 * np.arange(nx) ** 2                    # [m]
    with np.errstate(divide='ignore', invalid='ignore'):
        ph64 = np.exp(-1j * 2 * np.pi * f[None, :] * x64[:, None]
                      / np.where(c > 0, c, 1.0)[None, :])
    u64  = np.fft.irfft(w[None, :] * ph64, n, axis=-1)
    ax64 = [rsf.Axis(n, d, 0.0, 'Time', 's'),
            rsf.Axis(nx, dx, 0.0, 'Offset', 'm')]
    src8 = work / 'disp_in64.rsf'
    write_double(src8, u64, ax64)
    xf8  = work / 'disp_x64.rsf'
    write_double(xf8, x64, [rsf.Axis(nx, 1.0, 0.0, None, 'm')])
    out8 = work / 'disp_out64.rsf'
    for extra, norm, fn in [([], True, False), (['fnorm=y'], True, True),
                            (['norm=n'], False, False),
                            (['norm=n', 'fnorm=y'], False, True)]:
        name = ' '.join(['x= double'] + extra)
        p = run(build, 'dispersion', *args, f'x={xf8}', *extra, src8,
                out=out8)
        check(f'dispersion {name} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref, _, _ = dispersion_ref(u64, d, x64, vmin, vmax, nv, 5.0, 38.0,
                                   norm=norm)
        if fn:
            ref = ref / ref.max(axis=0)
        g8 = read_output(out8)
        check(f'dispersion {name} on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'dispersion {name} on double matches numpy float64 to '
              f'{DTOL:g}',
              g8.dtype == np.float64 and g8.shape == ref.shape and
              np.allclose(g8, ref, rtol=DTOL, atol=DTOL * ref.max()),
              f'max diff {np.max(np.abs(g8 - ref)) if g8.shape == ref.shape else g8.shape}')

    ## offsets from axis 2 are computed in double for a double gather.
    ## o2 and d2 hold values float32 cannot, so narrowing the offsets
    ## fails the double tolerance
    o2a, d2a = 3.000000001, 12.345678912                   # [m]
    xa  = o2a + np.arange(nx) * d2a                        # [m]
    with np.errstate(divide='ignore', invalid='ignore'):
        pha = np.exp(-1j * 2 * np.pi * f[None, :] * xa[:, None]
                     / np.where(c > 0, c, 1.0)[None, :])
    ua  = np.fft.irfft(w[None, :] * pha, n, axis=-1)
    srca = work / 'disp_in64a.rsf'
    write_double(srca, ua, [rsf.Axis(n, d, 0.0, 'Time', 's'),
                            rsf.Axis(nx, d2a, o2a, 'Offset', 'm')])
    p = run(build, 'dispersion', *args, srca, out=out8)
    if p.returncode == 0:
        ref, _, _ = dispersion_ref(ua, d, xa, vmin, vmax, nv, 5.0, 38.0)
        check('dispersion axis-2 offsets on double match numpy float64',
              out_format(out8) == 'native_double' and
              np.allclose(read_output(out8), ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(read_output(out8) - ref))}')
    else:
        check('dispersion axis-2 offsets on double runs', False, p.stderr)

    ## a two-sided double x= and offsets=causal keep the positive
    ## branch, its traces moved in double
    xs8  = np.concatenate([-x64[1:6][::-1], x64])
    us8  = np.concatenate([u64[1:6][::-1] * 0.5, u64])
    srcs = work / 'disp_in64s.rsf'
    write_double(srcs, us8, [rsf.Axis(n, d, 0.0, 'Time', 's'),
                             rsf.Axis(len(xs8), 1.0, 0.0, 'Trace', None)])
    xfs  = work / 'disp_x64s.rsf'
    write_double(xfs, xs8, [rsf.Axis(len(xs8), 1.0, 0.0, None, 'm')])
    p = run(build, 'dispersion', *args, f'x={xfs}', 'offsets=causal', srcs,
            out=out8)
    if p.returncode == 0:
        keep = xs8 > 0
        ref, _, _ = dispersion_ref(us8[keep], d, xs8[keep], vmin, vmax, nv,
                                   5.0, 38.0)
        check('dispersion offsets=causal on double matches numpy float64',
              out_format(out8) == 'native_double' and
              np.allclose(read_output(out8), ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(read_output(out8) - ref))}')
    else:
        check('dispersion offsets=causal on double runs', False, p.stderr)

    ## x= is a table of offsets, not samples: the output's type follows
    ## the gather. a double gather with a float x= is double, the
    ## offsets widened exactly; a float gather with a double x= is float
    xf4 = work / 'disp_x32.rsf'
    write_input(xf4, x64.astype('=f4'), [rsf.Axis(nx, 1.0, 0.0, None, 'm')])
    p = run(build, 'dispersion', *args, f'x={xf4}', src8, out=out8)
    if p.returncode == 0:
        ref, _, _ = dispersion_ref(u64, d, x64.astype('=f4').astype('=f8'),
                                   vmin, vmax, nv, 5.0, 38.0)
        check('dispersion double gather, float x= is double and matches '
              'numpy float64',
              out_format(out8) == 'native_double' and
              np.allclose(read_output(out8), ref, rtol=DTOL, atol=DTOL),
              f'{out_format(out8)} max diff '
              f'{np.max(np.abs(read_output(out8) - ref))}')
    else:
        check('dispersion double gather, float x= runs', False, p.stderr)
    p = run(build, 'dispersion', *args, f'x={xf8}', src, out=out8)
    check('dispersion float gather, double x= runs and is float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)
    write_double(xf8, x, [rsf.Axis(nx, 1.0, 0.0, None, 'm')])
    p = run(build, 'dispersion', *args, f'x={xf8}', src, out=out8)
    check('dispersion [control] a double x= of float32 values gives a '
          'float gather its float bytes',
          p.returncode == 0 and
          read_output(out8).tobytes() == got.tobytes(), p.stderr)
    p = run(build, 'dispersion', *args, src, out=out8)
    check('dispersion [control] a float gather still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)

    ## a float gather and its panel stay float (#195): the double run's
    ## peak exceeds the float run's by at least half of the 4 bytes a
    ## sample the gather gains
    peaks = []
    rngm  = np.random.default_rng(20261204)
    big   = rngm.standard_normal((8, 200_000))
    for name, fmt in (('disp_mem32', 'native_float'),
                      ('disp_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 10.0, 10.0, 'Offset', 'm')],
                        data_format=fmt) as wr:
            wr.array[:] = big
        rc, rss = peak_rss(build, 'dispersion',
                           ['vmin=100', 'vmax=500', 'nv=5', 'fmin=10',
                            'fmax=10.01'], msrc, work / f'{name}_out.rsf')
        check(f'dispersion {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('dispersion holds a float gather as float: its peak memory is '
          'below the double run\'s by the gather',
          peaks[1] - peaks[0] >= 0.5 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


def beamsteer_ref(win, d, xy, x0, pmax, npnt, flo=None, fhi=None):
    n  = win.shape[-1]
    U  = np.fft.rfft(win.astype('=f8'), axis=-1)
    f  = np.fft.rfftfreq(n, d)
    m  = np.ones(len(f), dtype=bool)
    if flo is not None:
        m &= f >= flo
    if fhi is not None:
        m &= f <= fhi
    U  = U[:, m]
    f  = f[m]
    dxy = xy - x0
    E  = np.sum(np.abs(U) ** 2) / win.shape[0]
    p  = np.linspace(-pmax, pmax, npnt)
    S  = np.empty((npnt, npnt))                    # [py, px]
    for iy, py in enumerate(p):
        for ix, px in enumerate(p):
            tau = dxy[:, 0] * px + dxy[:, 1] * py
            B = (U * np.exp(1j * 2 * np.pi * f[None, :] * tau[:, None])
                 ).sum(axis=0) / win.shape[0]
            S[iy, ix] = np.sum(np.abs(B) ** 2) / E
    return S, p


def test_beamsteer(build, work):
    n, d = 512, 0.004
    gx, gy = np.meshgrid(np.arange(4) * 50.0, np.arange(4) * 50.0)
    xy = np.column_stack([gx.ravel(), gy.ravel()])          # [m]
    nr = len(xy)
    x0 = xy.mean(axis=0)
    f, w = sw_band_spectrum(n, d, 5.0, 30.0)
    pv = np.array([3.0e-4, -2.0e-4])                       # [s/m]
    wins = []
    for sgn in (1.0, -1.0):
        tau = (xy - x0) @ (sgn * pv) + 0.6                 # [s] delays
        U = w[None, :] * np.exp(-1j * 2 * np.pi * f[None, :] * tau[:, None])
        wins.append(np.fft.irfft(U, n, axis=-1))
    arr = np.stack(wins).astype('=f4')
    src = work / 'bs_in.rsf'
    write_input(src, arr, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(nr, 1.0, 0.0, 'Receiver', None),
        rsf.Axis(2, 1.0, 0.0, 'Window', None)])
    rf = work / 'bs_recs.rsf'
    write_input(rf, xy.astype('=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(nr, 1.0, 0.0, 'Receiver', None)])
    out = work / 'bs_out.rsf'
    pmax, npnt = 5.0e-4, 21
    p = run(build, 'beamsteer', f'recs={rf}', f'pmax={pmax}',
            f'np={npnt}', src, out=out)
    check('beamsteer runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(out)
    ref0, pg = beamsteer_ref(arr[0], d, xy, x0, pmax, npnt)
    ref1, _  = beamsteer_ref(arr[1], d, xy, x0, pmax, npnt)
    check('beamsteer matches its numpy construction',
          got.shape == (2, npnt, npnt)
          and np.allclose(got[0], ref0, rtol=1e-6, atol=1e-6)
          and np.allclose(got[1], ref1, rtol=1e-6, atol=1e-6),
          f'{got.shape} max diff {np.abs(got[0] - ref0).max()}')
    iy, ix = np.unravel_index(got[0].argmax(), got[0].shape)
    jx = int(round((pv[0] + pmax) / (pg[1] - pg[0])))
    jy = int(round((pv[1] + pmax) / (pg[1] - pg[0])))
    check('beamsteer peaks at the plane wave slowness',
          (ix, iy) == (jx, jy), f'({ix}, {iy}) vs ({jx}, {jy})')
    check('beamsteer semblance is one at the peak',
          abs(got[0][iy, ix] - 1.0) <= 1e-6, f'{got[0][iy, ix]}')
    iy1, ix1 = np.unravel_index(got[1].argmax(), got[1].shape)
    check('beamsteer reversed wave peaks at minus p',
          (ix1, iy1) == (npnt - 1 - jx, npnt - 1 - jy),
          f'({ix1}, {iy1})')
    g = rsf.RsfFile(out)
    check('beamsteer axes',
          g.axes[0].n == npnt and g.axes[0].o == -pmax
          and g.axes[0].unit == 's/m' and g.axes[2].n == 2, repr(g.axes))
    check('beamsteer writes beamsteer_slowness=propagation, the way p points (issue #69)',
          g.header.get('beamsteer_slowness', '').strip('"') == 'propagation', str(g.header))
    p = run(build, 'beamsteer', f'recs={rf}', f'pmax={pmax}',
            f'np={npnt}', 'stack=y', src, out=out)
    check('beamsteer stack=y sums the windows',
          p.returncode == 0 and np.allclose(read_output(out), got.sum(axis=0),
                                            rtol=1e-6, atol=1e-6))
    p = run(build, 'beamsteer', f'recs={rf}', f'pmax={pmax}',
            f'np={npnt}', 'ref=0', src, out=out)
    check('beamsteer ref= drops out of the semblance',
          p.returncode == 0 and np.allclose(read_output(out), got,
                                            rtol=1e-5, atol=1e-6))
    p = run(build, 'beamsteer', f'recs={rf}', f'pmax={pmax}', 'np=20',
            src, out=out)
    check('beamsteer refuses an even np=', p.returncode != 0)
    p = run(build, 'beamsteer', f'pmax={pmax}', src, out=out)
    check('beamsteer refuses a missing recs=', p.returncode != 0)

    ## float64 in, float64 out (issue #195): a double input is held and
    ## its panels summed in double, where a float input's stack=y sums
    ## float panels. the windows are numpy's float64 irfft and the
    ## receivers lie at UTM size, values float32 cannot hold
    xy8  = xy + [500000.123456789, 4100000.987654321]       # [m]
    x08  = xy8.mean(axis=0)
    arr8 = np.stack(wins)
    src8 = work / 'bs_in64.rsf'
    write_double(src8, arr8, [
        rsf.Axis(n, d, 0.0, 'Time', 's'),
        rsf.Axis(nr, 1.0, 0.0, 'Receiver', None),
        rsf.Axis(2, 1.0, 0.0, 'Window', None)])
    rf8  = work / 'bs_recs64.rsf'
    write_double(rf8, xy8, [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(nr, 1.0, 0.0, 'Receiver', None)])
    out8 = work / 'bs_out64.rsf'
    grid = [f'pmax={pmax}', f'np={npnt}']
    for extra, xr, kw in [([], x08, {}), (['ref=0'], xy8[0], {}),
                          (['fmin=8', 'fmax=20'], x08,
                           dict(flo=8.0, fhi=20.0))]:
        name = ' '.join(['recs= double'] + extra)
        p = run(build, 'beamsteer', f'recs={rf8}', *grid, *extra, src8,
                out=out8)
        check(f'beamsteer {name} on double runs', p.returncode == 0,
              p.stderr)
        if p.returncode != 0:
            continue
        ref = np.stack([beamsteer_ref(a8, d, xy8, xr, pmax, npnt, **kw)[0]
                        for a8 in arr8])
        g8  = read_output(out8)
        check(f'beamsteer {name} on double writes native_double',
              out_format(out8) == 'native_double', out_format(out8))
        check(f'beamsteer {name} on double matches numpy float64 to '
              f'{DTOL:g}',
              g8.dtype == np.float64 and g8.shape == ref.shape and
              np.allclose(g8, ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(g8 - ref)) if g8.shape == ref.shape else g8.shape}')
    p = run(build, 'beamsteer', f'recs={rf8}', *grid, 'stack=y', src8,
            out=out8)
    if p.returncode == 0:
        ref = sum(beamsteer_ref(a8, d, xy8, x08, pmax, npnt)[0]
                  for a8 in arr8)
        check('beamsteer stack=y on double sums the panels in double',
              out_format(out8) == 'native_double' and
              np.allclose(read_output(out8), ref, rtol=DTOL, atol=DTOL),
              f'max diff {np.max(np.abs(read_output(out8) - ref))}')
    else:
        check('beamsteer stack=y on double runs', False, p.stderr)

    ## recs= is a table of coordinates, not samples: the output's type
    ## follows the input. a double input with a float recs= is double,
    ## the coordinates widened exactly; a float input with a double
    ## recs= is float
    p = run(build, 'beamsteer', f'recs={rf}', *grid, src8, out=out8)
    if p.returncode == 0:
        ref = np.stack([beamsteer_ref(a8, d, xy, x0, pmax, npnt)[0]
                        for a8 in arr8])
        check('beamsteer double input, float recs= is double and matches '
              'numpy float64',
              out_format(out8) == 'native_double' and
              np.allclose(read_output(out8), ref, rtol=DTOL, atol=DTOL),
              f'{out_format(out8)} max diff '
              f'{np.max(np.abs(read_output(out8) - ref))}')
    else:
        check('beamsteer double input, float recs= runs', False, p.stderr)
    p = run(build, 'beamsteer', f'recs={rf8}', *grid, src, out=out8)
    check('beamsteer float input, double recs= runs and is float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)
    write_double(rf8, xy, [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(nr, 1.0, 0.0, 'Receiver', None)])
    p = run(build, 'beamsteer', f'recs={rf8}', *grid, src, out=out8)
    check('beamsteer [control] a double recs= of float32 values gives a '
          'float input its float bytes',
          p.returncode == 0 and
          read_output(out8).tobytes() == got.tobytes(), p.stderr)
    p = run(build, 'beamsteer', f'recs={rf}', *grid, 'stack=y', src,
            out=out8)
    check('beamsteer [control] a float input still writes native_float',
          p.returncode == 0 and out_format(out8) == 'native_float', p.stderr)

    ## a float input and its panels stay float (#195): the double run's
    ## peak exceeds the float run's by at least half of the 4 bytes a
    ## sample the input gains
    peaks = []
    rngm  = np.random.default_rng(20261204)
    big   = rngm.standard_normal((8, 200_000))
    rfm   = work / 'bs_mem_recs.rsf'
    write_input(rfm, (np.arange(16).reshape(8, 2) * 10.0).astype('=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(8, 1.0, 0.0, 'Receiver', None)])
    for name, fmt in (('bs_mem32', 'native_float'),
                      ('bs_mem64', 'native_double')):
        msrc = work / f'{name}.rsf'
        with rsf.create(msrc, axes=[rsf.Axis(200_000, 0.004, 0.0, 'Time', 's'),
                                    rsf.Axis(8, 1.0, 0.0, 'Receiver', None)],
                        data_format=fmt) as wr:
            wr.array[:] = big
        rc, rss = peak_rss(build, 'beamsteer',
                           [f'recs={rfm}', 'pmax=1e-3', 'np=3', 'fmin=10',
                            'fmax=10.01'], msrc, work / f'{name}_out.rsf')
        check(f'beamsteer {fmt} of 8 x 200000 runs', rc == 0, f'exit {rc}')
        peaks.append(rss)
    check('beamsteer holds a float input as float: its peak memory is '
          'below the double run\'s by the input',
          peaks[1] - peaks[0] >= 0.5 * 4 * big.size,
          f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


## ---- pickdisp --------------------------------------------------------
## docs/specs/two-station-v1.md sect. 4, T1 to T4: the per-pair image
## and its ridge against the module's own pure functions, the zero
## crossings against Bessel zeros, and the gates.

def pickdisp_module():
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import pickdisp as pd                 # noqa: E402
    return pd


def pd_volume(work, n1, dt, r, cfun, band=(1.0, 8.0), noise=0.0, seed=1):
    '''two stations r apart; the pair's causal correlation is a
    band-limited pulse delayed by r/c(f), mirrored on the acausal side.'''
    rng = np.random.default_rng(seed)
    o1 = -(n1 // 2) * dt
    f = np.fft.rfftfreq(n1, dt)
    w = np.zeros_like(f)
    m = (f >= band[0]) & (f <= band[1])
    w[m] = np.sin(np.pi * (f[m] - band[0]) / (band[1] - band[0])) ** 2
    c = cfun(f)
    with np.errstate(divide='ignore', invalid='ignore'):
        U = w * np.exp(-1j * 2 * np.pi * f * r / np.where(c > 0, c, 1.0))
    pulse = np.fft.irfft(U, n1)                     # causal, starts at index 0
    tr = np.zeros(n1)
    i0 = n1 // 2
    tr[i0:] = pulse[:n1 - i0]
    tr[:i0] = pulse[1:i0 + 1][::-1]
    tr += noise * rng.standard_normal(n1)
    vol = np.zeros((2, 2, n1), dtype='=f4')          # master, receiver, lag
    vol[0, 1] = tr
    vol[1, 0] = tr[::-1]
    src = work / 'pd_vol.rsf'
    write_input(src, vol, [
        rsf.Axis(n1, dt, o1, 'Lag', 's'),
        rsf.Axis(2, 1.0, 0.0, 'Receiver', None),
        rsf.Axis(2, 1.0, 0.0, 'Master', None)])
    recs = work / 'pd_recs.rsf'
    write_input(recs, np.array([[0.0, 0.0], [r, 0.0]], dtype='=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(2, 1.0, 0.0, 'Receiver', None)])
    return src, recs, f, w


def j0_ref(x):
    '''J0 from scipy when it imports, else pickdisp's own series, whose
    zeros T3 holds to scipy's; tier 1 evaluates no Bessel function, so
    either way the fixture shares nothing with the image.'''
    try:
        from scipy.special import j0
        return j0(x)
    except ImportError:
        return pickdisp_module().bessel_j0(x)


def pd_volume_j0(work, n1, dt, r, cfun, band=(1.0, 8.0), noise=0.02, seed=2,
                 name='pd_vol_j0.rsf'):
    '''a diffuse-field pair: the symmetric correlation whose spectrum is
    w(f) J0(2 pi f r / c(f)) (Aki 1957), the physics both tiers read. its
    causal branch carries the far-field phase -(k r - pi/4) (Lin,
    Moschetti and Ritzwoller 2008), which a delayed pulse does not.'''
    rng = np.random.default_rng(seed)
    o1 = -(n1 // 2) * dt
    f = np.fft.rfftfreq(n1, dt)
    w = np.zeros_like(f)
    m = (f >= band[0]) & (f <= band[1])
    w[m] = np.sin(np.pi * (f[m] - band[0]) / (band[1] - band[0])) ** 2
    c = cfun(f)
    S = w * j0_ref(2 * np.pi * f * r / np.where(c > 0, c, 1.0))
    S = S + noise * rng.standard_normal(len(f))
    u = np.fft.irfft(S, n1)                          # symmetric about index 0
    i0 = n1 // 2
    tr = np.zeros(n1)
    tr[i0:] = u[:n1 - i0]
    tr[:i0] = u[n1 - i0:]
    vol = np.zeros((2, 2, n1), dtype='=f4')
    vol[0, 1] = tr
    vol[1, 0] = tr[::-1]
    src = work / name
    write_input(src, vol, [
        rsf.Axis(n1, dt, o1, 'Lag', 's'),
        rsf.Axis(2, 1.0, 0.0, 'Receiver', None),
        rsf.Axis(2, 1.0, 0.0, 'Master', None)])
    recs = work / 'pd_recs.rsf'
    write_input(recs, np.array([[0.0, 0.0], [r, 0.0]], dtype='=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(2, 1.0, 0.0, 'Receiver', None)])
    return src, recs, f, w


def pd_ref(work, fr, vr, name='pd_ref.rsf'):
    p = work / name
    write_input(p, np.column_stack([fr, vr]).astype('=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, None),
        rsf.Axis(len(fr), 1.0, 0.0, 'Point', None)])
    return p


## ---- ref= as a curve on its frequency axis (issue #358) --------------
## pickdisp, ftan and eikonal read a ref= of one axis whose unit is Hz
## as the curve pickpanel writes: bin k at o1 + k d1 in the file's
## type, its sample the velocity, a bin of zero left out. each tool's
## group holds it to the same curve written as pairs by numpy.

RC_LAYOUT = ('ref= is a curve: n1 = 2 (frequency in Hz, phase velocity in m/s), n2 >= 2 '
             'points, or one axis of a velocity per frequency bin, unit1=Hz')


def rc_files(work, tag, o1, d1, vals, unit='Hz', dbl=False, unit2=None):
    '''a curve of one velocity per bin of a frequency axis, and the same
    curve as (frequency, velocity) pairs by numpy, float or double:
    (curve path, pairs path, the count of pairs)'''
    v   = np.asarray(vals, dtype='=f8' if dbl else '=f4')
    fq  = (o1 + d1 * np.arange(len(v))).astype(v.dtype)     # [Hz]
    on  = v != 0
    prs = np.column_stack([fq[on], v[on]])
    put = write_double if dbl else write_input
    cur, par = work / f'rc_{tag}_curve.rsf', work / f'rc_{tag}_pairs.rsf'
    put(cur, v, [rsf.Axis(len(v), d1, o1, 'Frequency', unit)])
    put(par, prs, [rsf.Axis(2, 1.0, 0.0, None, unit2), rsf.Axis(len(prs), 1.0, 0.0, None, None)])
    return cur, par, len(prs)


def rc_same(a, b):
    '''two runs' outputs, name to array, hold the same types and bytes,
    and not zeros alone'''
    return (a is not None and b is not None and a.keys() == b.keys()
            and all(a[k].dtype == b[k].dtype and a[k].tobytes() == b[k].tobytes() for k in a)
            and any(bool(np.any(x != 0)) for x in a.values()))


def ref_curve_checks(work, tool, go, o1, d1, vals):
    '''issue #358 for one tool. go(ref) runs it on a case whose outputs
    move with the reference and returns (process, name to array, or
    None); vals is a curve with bins of zero in it.'''
    v     = np.asarray(vals, float)
    n, nz = len(v), int(np.sum(v == 0))
    g0    = None
    for kind, dbl in (('float', False), ('double', True)):
        cur, par, _ = rc_files(work, f'{tool}_{kind}', o1, d1, v, dbl=dbl)
        pc, gc = go(cur)
        pp, gp = go(par)
        check(f'{tool} a {kind} ref= of one axis in Hz is read as the curve on its frequency '
              'axis: every output holds the bytes of the same curve given as pairs (issue #358)',
              pc.returncode == 0 and pp.returncode == 0 and rc_same(gc, gp),
              pc.stderr[-300:] + pp.stderr[-300:])
        check(f'{tool} counts on stderr the bins of zero a {kind} curve leaves out',
              f'{tool}: ref={cur}: {nz} of its {n} frequency bins are zero, outside the curve, '
              'and left out' in pc.stderr.splitlines() and nz > 0, pc.stderr[-300:])
        g0 = gp if g0 is None else g0
    ## the same velocities one bin up the axis are another reference:
    ## the outputs move, so the equalities above are held by the axis
    cur, _, _ = rc_files(work, f'{tool}_up', o1 + d1, d1, v)
    pu, gu = go(cur)
    check(f'[control] {tool} the same velocities one bin up the frequency axis give other bytes',
          pu.returncode == 0 and g0 is not None and gu is not None and not rc_same(gu, g0),
          pu.stderr[-300:])
    ## pairs keep their reading whatever unit1 says
    _, par, _ = rc_files(work, f'{tool}_hz', o1, d1, v, unit2='Hz')
    ph, gh = go(par)
    check(f'[control] {tool} n1 = 2 on two axes is read as pairs as before, unit1=Hz or not',
          ph.returncode == 0 and rc_same(gh, g0), ph.stderr[-300:])
    ## one axis with another unit or none cannot be told from pairs
    ## written in a row (issue #271): refused in one line, with what to add
    for unit, has in ((None, 'no unit1'), ('s', 'unit1=s')):
        cur, _, _ = rc_files(work, f'{tool}_u{unit}', o1, d1, v, unit=unit)
        pr, _ = go(cur)
        check(f'{tool} refuses a ref= of one axis with {has} in one line that says what to add',
              pr.returncode != 0 and pr.stderr.strip() == f'{tool}: {RC_LAYOUT}; ref={cur} has '
              f'one axis of {n} values and {has}, so give it unit1=Hz with put if o1 and d1 '
              'place its bins in Hz', pr.stderr[-400:])
    lone = np.zeros(n)
    k    = int(np.flatnonzero(v)[0])
    lone[k] = v[k]
    cur, _, _ = rc_files(work, f'{tool}_lone', o1, d1, lone)
    pr, _ = go(cur)
    check(f'{tool} refuses a curve with one bin on it in one line',
          pr.returncode != 0 and pr.stderr.strip() == f'{tool}: ref={cur} '
          f'holds 1 of its {n} frequency bins on the curve, the rest zero, where a reference '
          'needs two', pr.stderr[-400:])


def ref_finite_checks(work, tool, go, rfq, rvl, o1, d1, vals, kbad):
    '''a point of ref= that is not finite, in ftan and eikonal as in
    pickdisp (part of issue #358): left out and counted on stderr, the
    run that of the same reference written without the point by numpy.
    go(ref) as in ref_curve_checks, on bands that lie between the three
    points (rfq, rvl), so that each point left out moves the outputs;
    vals is a curve with bins of zero in it, whose bin kbad is made a
    nan. what is left is held as before, in the sentence the three
    tools say.'''
    nref  = f'{tool}: ref= needs increasing frequencies and positive velocities'
    fnan  = float('nan')
    finf  = float('inf')
    refn  = work / f'rc_{tool}_notfinite.rsf'
    refk  = work / f'rc_{tool}_kept.rsf'
    where = ('at the first point', 'inside', 'at the last point')
    drops = [(f'{bad} {where[k]}', k, col, val)
             for bad, col, val in (('a nan velocity', 1, fnan), ('an infinite velocity', 1, finf),
                                   ('a nan frequency', 0, fnan))
             for k in range(3)]
    drops += [('an infinite frequency at the last point', 2, 0, finf),
              ('a frequency of minus infinity at the first point', 0, 0, -finf)]
    stops = [('a velocity of zero', rfq, [rvl[0], 0.0, rvl[2]], 0),
             ('a negative velocity', rfq, [rvl[0], rvl[1], -rvl[2]], 0),
             ('a frequency that falls', [rfq[0], rfq[2], rfq[1]], rvl, 0),
             ('one point left once two that are not finite are out', rfq, [rvl[0], fnan, finf], 2)]
    base  = np.column_stack([rfq, rvl]).astype(float)
    v     = np.asarray(vals, float).copy()
    n, nz = len(v), int(np.sum(v == 0))
    v[kbad] = fnan

    def pairs(path, pts, dbl):
        put = write_double if dbl else write_input
        put(path, np.asarray(pts, dtype='=f8' if dbl else '=f4'),
            [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(len(pts), 1.0, 0.0, 'Point', None)])

    for kind, dbl in (('float', False), ('double', True)):
        pairs(refk, base, dbl)
        pf, gf = go(refk)
        kept   = []
        for k in range(3):
            pairs(refk, np.delete(base, k, axis=0), dbl)
            pk, gk = go(refk)
            kept.append(gk)
            check(f'[control] {tool} a {kind} ref= written without its point {where[k]} gives '
                  'other bytes than the three points',
                  pf.returncode == 0 and pk.returncode == 0 and gf is not None and gk is not None
                  and not rc_same(gk, gf), pf.stderr[-300:] + pk.stderr[-300:])
        for what, k, col, val in drops:
            pts = base.copy()
            pts[k, col] = val
            pairs(refn, pts, dbl)
            pn, gn = go(refn)
            check(f'{tool} leaves {what} of a {kind} ref= out and counts it on stderr: every '
                  'output holds the bytes of the same reference without the point',
                  pn.returncode == 0 and rc_same(gn, kept[k])
                  and f'{tool}: ref={refn}: 1 of its 3 points are not finite and left out'
                  in pn.stderr.splitlines(), pn.stderr[-300:])
        cur = rc_files(work, f'{tool}_notfinite_{kind}', o1, d1, v, dbl=dbl)[0]
        fq  = (o1 + d1 * np.arange(n)).astype('=f8' if dbl else '=f4')     # [Hz]
        on  = np.isfinite(v) & (v != 0)
        pairs(refk, np.column_stack([fq[on], v[on]]), dbl)
        pn, gn = go(cur)
        pk, gk = go(refk)
        said   = pn.stderr.splitlines()
        zline  = f'{tool}: ref={cur}: {nz} of its {n} frequency bins are zero, outside the ' \
                 'curve, and left out'
        nline  = f'{tool}: ref={cur}: 1 of its {n} frequency bins are not finite and left out'
        check(f'{tool} leaves a nan in a bin of a {kind} curve out and counts it on a line of '
              'its own, after the bins of zero: every output holds the bytes of the pairs of '
              'the bins left',
              pn.returncode == 0 and pk.returncode == 0 and rc_same(gn, gk) and nz > 0
              and zline in said and nline in said and said.index(zline) < said.index(nline),
              pn.stderr[-400:] + pk.stderr[-300:])
        for what, rfs, rvs, nout in stops:
            pairs(refn, np.column_stack([rfs, rvs]), dbl)
            p, _ = go(refn)
            said = p.stderr.strip().splitlines()
            line = f'{tool}: ref={refn}: {nout} of its 3 points are not finite and left out'
            check(f'{tool} refuses a {kind} ref= with {what} in the sentence it said before',
                  p.returncode != 0 and said[-1:] == [nref] and (line in said) == (nout > 0),
                  p.stderr[-300:])


def test_pickdisp(build, work):
    pd = pickdisp_module()
    n1, dt, r = 2001, 0.004, 3000.0
    c0 = 1500.0
    ## T1 and T2 read the diffuse-field volume, whose causal branch has
    ## the far-field phase -(k r - pi/4); the delayed pulse they read
    ## before has none, so it agreed with an image that left the pi/4
    ## out (first review 3.1). the tolerance stays one image sample: the
    ## far-field form's next term (the Hankel expansion, Abramowitz and
    ## Stegun 1964 sect. 9.2) leaves a phase of 1/(8x), x = 2 pi f r/c,
    ## so a miss of c/(8x^2), under 0.1 m/s at 2 Hz and r = 3 km; the
    ## band edge adds 0.3 m/s (measured); the pi/4 left out is c/(8 r f/c),
    ## 45 m/s at 2 Hz, nine samples.
    src, recs, f, w = pd_volume_j0(work, n1, dt, r, lambda f: np.full_like(f, c0),
                                   noise=0.0, name='pd_vol_t1.rsf')
    ref = pd_ref(work, [1.0, 8.0], [c0, c0])
    out, po, zo = work / 'pd_out.rsf', work / 'pd_pairs.rsf', work / 'pd_zc.rsf'
    qo, to = work / 'pd_q.rsf', work / 'pd_tier.rsf'
    args = [f'recs={recs}', f'ref={ref}', 'fmin=2', 'fmax=7', 'vmin=800',
            'vmax=2500', 'nv=341', f'pairout={po}', f'zcout={zo}',
            f'qout={qo}', f'tierout={to}']
    p = run(build, 'pickdisp', *args, src, out=out)
    check('pickdisp T1 runs', p.returncode == 0, p.stderr)
    cur1 = q1 = None
    if p.returncode == 0:
        ## two-station D6: the quality of every pick, and which tier made it
        cur1 = read_output(out)
        q1   = read_output(qo)
        t1   = np.atleast_1d(read_output(to)).ravel()
        check('pickdisp D6 qout= has the curves\' shape',
              q1.shape == cur1.shape, f'{q1.shape} vs {cur1.shape}')
        picked = cur1 > 0
        check('pickdisp D6 qout= is zero exactly where there is no pick',
              np.all(q1[~picked] == 0.0), f'{int((q1[~picked] != 0).sum())} stray')
        ## tier 1's quality lies in [-1, 1] and is near one on a clean
        ## synthetic ridge
        check('pickdisp D6 tier 1 quality is near one on a clean ridge',
              picked.any() and q1[picked].min() > 0.5
              and q1[picked].max() <= 1.0 + 1e-6,
              f'{q1[picked].min() if picked.any() else 0} to '
              f'{q1[picked].max() if picked.any() else 0}')
        check('pickdisp D6 tierout= says tier 1',
              t1.size == cur1.shape[0] and np.all(t1 == 1.0), repr(t1[:4]))
    if p.returncode != 0:
        return
    got = read_output(out)
    dv = (2500.0 - 800.0) / 340
    check('pickdisp T1 picks c0 on every column within one image sample',
          got.shape[0] == 1 and np.all(np.abs(got[0] - c0) <= dv + 1e-6),
          f'{got.shape} max miss {np.abs(got - c0).max() if got.size else None}')
    gm = read_output(po)
    check('pickdisp T1 pairout= holds the pair',
          gm.shape == (1, 6) and np.array_equal(gm[0], [0, 1, 0, 0, r, 0]),
          repr(gm))
    ## the image the tool built, recomputed from the module's own pieces
    vol = read_output(src)
    i0 = n1 // 2
    u = pd.zero_lag_mute(vol[0, 1].astype('=f8'), i0, dt, r, 2500.0, 0.2)
    uc = np.zeros(n1)
    uc[:n1 - i0] = u[i0:]
    spec = np.fft.rfft(uc)
    fr = np.fft.rfftfreq(n1, dt)
    kcols = np.nonzero((fr >= 2.0) & (fr <= 7.0))[0]
    vgrid = np.linspace(800.0, 2500.0, 341)
    img = pd.pair_image(spec, fr, r, kcols, vgrid)
    ic0 = int(np.argmin(np.abs(vgrid - c0)))
    check('pickdisp T1 image has a ridge of one at c0',
          np.all(img[ic0] > 0.99), f'{img[ic0].min()}')

    ## T2: dispersive, reference off by ten percent; then a full cycle off
    cf = lambda f: 1800.0 - 60.0 * f
    src2, recs2, _, _ = pd_volume_j0(work, n1, dt, r, cf, noise=0.0,
                                     name='pd_vol_t2.rsf')
    ref2 = pd_ref(work, [1.0, 8.0], [1.1 * cf(1.0), 1.1 * cf(8.0)], 'pd_ref2.rsf')
    p = run(build, 'pickdisp', f'recs={recs2}', f'ref={ref2}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', src2, out=out)
    check('pickdisp T2 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)[0]
        fq = rsf.RsfFile(out).axes[0]
        fk = fq.o + fq.d * np.arange(fq.n)
        want = cf(fk)
        check('pickdisp T2 tracks c(f) within two image samples',
              np.all(np.abs(got - want) <= 2 * dv + 1e-6),
              f'max miss {np.abs(got - want).max()}')
    ftop = 7.0
    ctop = cf(ftop)
    calias = 1.0 / (1.0 / ctop - 1.0 / (r * ftop))      # one cycle faster
    ref3 = pd_ref(work, [1.0, 8.0], [calias, calias], 'pd_ref3.rsf')
    p = run(build, 'pickdisp', f'recs={recs2}', f'ref={ref3}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', src2, out=out)
    aliased = p.returncode != 0 or not np.all(
        np.abs(read_output(out)[0] - cf(fk)) <= 2 * dv + 1e-6)
    check('pickdisp T2 a reference a cycle off is a documented tier-1 miss',
          aliased)

    ## T3: zero crossings of a J0 cross-spectrum against Bessel zeros
    fr = np.fft.rfftfreq(8192, dt)
    re_spec = pd.bessel_j0(2 * np.pi * fr * r / c0) * w[0] if False else \
        pd.bessel_j0(2 * np.pi * fr * r / c0)
    zc = pd.zero_crossings(fr, re_spec, r, 0.5, 7.0, 800.0, 2500.0)
    jz = pd.j0_zeros(40)
    fz = jz * c0 / (2 * np.pi * r)
    fz = fz[(fz >= 0.5) & (fz <= 7.0)]
    fcross = np.unique(np.round(zc[:, 0], 6))
    check('pickdisp T3 crossings sit at the Bessel zeros within a bin',
          len(fcross) == len(fz) and np.all(np.abs(np.sort(fcross) - fz) <= fr[1]),
          f'{len(fcross)} vs {len(fz)}')
    ## the true branch: the one whose velocities sit at c0; it is one
    ## branch index for every crossing, and the index is relative
    br = np.unique(zc[:, 2])
    err = [np.abs(zc[zc[:, 2] == b, 1] - c0).max() for b in br]
    best = br[int(np.argmin(err))]
    onb = zc[zc[:, 2] == best]
    check('pickdisp T3 one branch carries c0 within one percent at every crossing',
          len(onb) == len(fcross) and np.all(np.abs(onb[:, 1] - c0) <= 0.01 * c0),
          f'branch {best}: {len(onb)} of {len(fcross)} crossings, max {min(err)}')
    try:
        from scipy.special import jn_zeros
        check('pickdisp T3 J0 zeros agree with scipy',
              np.allclose(jz, jn_zeros(0, 40), rtol=0, atol=1e-7),
              f'max {np.abs(jz - jn_zeros(0, 40)).max()}')
    except ImportError:
        print('pickdisp T3: scipy not importable, J0 zeros unchecked',
              file=sys.stderr)

    ## T4: the gates
    p = run(build, 'pickdisp', *args, 'dmin=5000', src, out=out)
    check('pickdisp T4 dmin= drops the pair and refuses an empty result',
          p.returncode != 0)
    srcn, recsn, _, _ = pd_volume(work, n1, dt, r, lambda f: np.full_like(f, c0),
                                  noise=1.0, seed=3)
    voln = read_output(srcn)
    voln[0, 1] = np.random.default_rng(5).standard_normal(n1)
    voln[1, 0] = voln[0, 1][::-1]
    write_input(srcn, voln, [rsf.Axis(n1, dt, -(n1 // 2) * dt, 'Lag', 's'),
                             rsf.Axis(2, 1.0, 0.0, 'Receiver', None),
                             rsf.Axis(2, 1.0, 0.0, 'Master', None)])
    p = run(build, 'pickdisp', f'recs={recsn}', f'ref={ref}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'jump=0.05', 'tier=1', srcn,
            out=out)
    check('pickdisp T4 a noise-only pair is dropped and said under tier=1',
          p.returncode != 0 and 'dropped' in p.stderr, p.stderr[-200:])
    ## the first review's 3.2: the quality is not one for noise. at the
    ## default jump= the noise pair against T1's clean one; the quality
    ## averages the image over the frequencies around each pick (sect. 3
    ## item 8), which noise leaves near 1/9 and a ridge near one
    qn = work / 'pd_qn.rsf'
    p = run(build, 'pickdisp', f'recs={recsn}', f'ref={ref}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'tier=1', f'qout={qn}', srcn,
            out=out)
    if p.returncode == 0 and cur1 is not None:
        cn, qnv = read_output(out)[0], read_output(qn)[0]
        mn, ms = float(qnv[cn > 0].mean()), float(q1[cur1 > 0].mean())
        check('pickdisp 3.2 a noise-only pair\'s quality is well below a signal pair\'s',
              mn < 0.5 and ms > 0.9, f'noise mean {mn:.3f}, signal mean {ms:.3f}')
    else:
        check('pickdisp 3.2 a noise-only pair is dropped or picked with a quality',
              p.returncode != 0 and 'dropped' in p.stderr, p.stderr[-200:])
    ## two-station D6's floor, ruled 2026-09-26 (ruling 14): qfloor= is the
    ## user's, off unless given. the noise pair above is picked without
    ## it and dropped and named under it; T1's clean pair is kept
    check('pickdisp D6 without qfloor= the noise-only pair is picked',
          p.returncode == 0 and 'qfloor' not in p.stderr, p.stderr[-200:])
    p = run(build, 'pickdisp', f'recs={recsn}', f'ref={ref}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'tier=1', 'qfloor=0.5', srcn,
            out=out)
    check('pickdisp D6 qfloor= drops a noise-only pair and names it',
          p.returncode != 0 and 'pair 0 1 at 3000 m dropped, its mean tier 1 '
          'quality' in p.stderr and 'under qfloor=0.5' in p.stderr,
          p.stderr[-300:])
    p = run(build, 'pickdisp', *args, 'qfloor=0.5', src, out=out)
    check('pickdisp D6 qfloor= keeps a clean pair',
          p.returncode == 0 and cur1 is not None
          and np.array_equal(read_output(out), cur1)
          and 'qfloor' not in p.stderr, p.stderr[-300:])
    p = run(build, 'pickdisp', *args, 'qfloor=1.5', src, out=out)
    check('pickdisp D6 refuses a qfloor= outside [-1, 1]',
          p.returncode != 0 and '-1 <= qfloor <= 1' in p.stderr, p.stderr[-200:])
    ## an acausal-only field, energy on the negative lags alone (a one-way
    ## source distribution): after the fold it picks T1's curve
    vola = read_output(src)
    vola[0, 1, n1 // 2 + 1:] = 0.0
    vola[1, 0] = vola[0, 1][::-1]
    srca = work / 'pd_vol_acausal.rsf'
    write_input(srca, vola, [rsf.Axis(n1, dt, -(n1 // 2) * dt, 'Lag', 's'),
                             rsf.Axis(2, 1.0, 0.0, 'Receiver', None),
                             rsf.Axis(2, 1.0, 0.0, 'Master', None)])
    p = run(build, 'pickdisp', f'recs={recs}', f'ref={ref}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', 'tier=1', srca,
            out=out)
    got = read_output(out)[0] if p.returncode == 0 else None
    check('pickdisp 3.2 an acausal-only field picks c0 within one image sample after the fold',
          got is not None and np.count_nonzero(got) == got.size
          and np.all(np.abs(got - c0) <= dv + 1e-6),
          p.stderr[-200:] if got is None else f'max miss {np.abs(got - c0).max()}')
    p = run(build, 'pickdisp', f'recs={recs}', 'fmin=2', 'fmax=7',
            'vmin=800', 'vmax=2500', src, out=out)
    check('pickdisp T4 refuses a missing ref=', p.returncode != 0)
    ## a ref= of one axis with no unit is refused in ftan's words,
    ## whatever its count: twenty velocities rising were read two by
    ## two as (velocity, velocity) points (issue #271), and nothing in
    ## the file tells them from pairs written in a row. n1 = 2 with a
    ## trailing axis of one is still a curve.
    for vals, what in [(np.linspace(920.0, 1010.0, 20), 'twenty rising'),
                       (np.linspace(1010.0, 920.0, 20), 'twenty falling'),
                       (np.linspace(920.0, 1010.0, 19), 'nineteen')]:
        ref1 = work / 'pd_ref_one.rsf'
        write_input(ref1, vals.astype('=f4'),
                    [rsf.Axis(len(vals), 0.25, 1.0, None, None)])
        p = run(build, 'pickdisp', f'recs={recs}', f'ref={ref1}', 'fmin=2',
                'fmax=7', 'vmin=800', 'vmax=2500', src, out=out)
        check(f'pickdisp T4 refuses a ref= of one axis and no unit ({what} values) in '
              'one line, as ftan does (issue #271)',
              p.returncode != 0 and len(p.stderr.strip().splitlines()) == 1 and
              f'{RC_LAYOUT}; ref={ref1} has one axis of {len(vals)} values and no unit1'
              in p.stderr, p.stderr[-300:])
    ## with unit1=Hz the axis says where each velocity is, and the file
    ## is read as the curve pickpanel writes (issue #358): a reference
    ## bowed about c0, so the quality of T1's picks moves with it
    def pd_go(rf):
        outs = {k: work / f'pd_rc_{k}.rsf' for k in ('out', 'q', 'tier', 'pairs', 'zc')}
        p    = run(build, 'pickdisp', f'recs={recs}', f'ref={rf}', 'fmin=2', 'fmax=7',
                   'vmin=800', 'vmax=2500', 'nv=341', f'qout={outs["q"]}',
                   f'tierout={outs["tier"]}', f'pairout={outs["pairs"]}',
                   f'zcout={outs["zc"]}', src, out=outs['out'])
        return p, ({k: read_output(v) for k, v in outs.items()} if p.returncode == 0 else None)

    fb  = 0.7 + 0.3 * np.arange(26)                         # [Hz]
    vb  = c0 - 20.0 + 5.0 * (fb - 4.5) ** 2                 # [m/s]
    vb[[0, 1, 10, 25]] = 0.0
    ref_curve_checks(work, 'pickdisp', pd_go, 0.7, 0.3, vb)
    ref3d = work / 'pd_ref_3d.rsf'
    write_input(ref3d, np.column_stack([[1.0, 8.0], [c0, c0]]).astype('=f4')[None],
                [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(2, 1.0, 0.0, 'Point', None),
                 rsf.Axis(1, 1.0, 0.0, None, None)])
    p = run(build, 'pickdisp', f'recs={recs}', f'ref={ref3d}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'tier=1', src, out=out)
    check('[control] pickdisp T4 takes n1 = 2 with a trailing axis of one as ref=',
          p.returncode == 0, p.stderr[-300:])
    ## a point of ref= whose frequency or velocity is not finite is left
    ## out and counted on stderr, as a bin of zero of a curve is, and the
    ## run is that of the same reference written without the point (part
    ## of issue #358). the check was ref_v <= 0, which a nan passes: one
    ## inside the band ended the run "no pair yielded a curve", and one
    ## at the first point or in a bin of a curve ended it at exit 0 with
    ## picks near 840 m/s on this 1500 m/s field. what is left is held
    ## as before, in the sentence ftan and eikonal say.
    nref  = 'pickdisp: ref= needs increasing frequencies and positive velocities'
    fnan  = float('nan')
    finf  = float('inf')
    refn  = work / 'pd_ref_nan.rsf'
    refk  = work / 'pd_ref_kept.rsf'
    drops = [('a nan velocity inside the band', [1.0, 4.0, 8.0], [c0, fnan, c0]),
             ('a nan velocity at the first point', [1.0, 4.0, 8.0], [fnan, c0, c0]),
             ('a nan frequency', [1.0, fnan, 8.0], [c0 - 50.0, c0, c0 + 50.0]),
             ('an infinite velocity', [1.0, 4.0, 8.0], [c0, finf, c0]),
             ('an infinite last frequency', [1.0, 4.0, finf], [c0, c0, c0 + 50.0])]
    stops = [('a velocity of zero', [1.0, 4.0, 8.0], [c0, 0.0, c0]),
             ('a frequency that falls', [1.0, 4.0, 3.0], [c0, c0, c0]),
             ('one point left once a nan is out', [1.0, 4.0, 8.0], [c0, fnan, fnan])]
    vbn   = np.full(26, c0)
    vbn[[0, 1, 25]] = 0.0
    vbn[12] = fnan

    def pd_pairs(path, pts, dbl):
        put = write_double if dbl else write_input
        put(path, np.asarray(pts, dtype='=f8' if dbl else '=f4'),
            [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(len(pts), 1.0, 0.0, 'Point', None)])

    for kind, dbl in (('float', False), ('double', True)):
        for what, rfq, rvl in drops:
            pts  = np.column_stack([rfq, rvl])
            keep = np.isfinite(pts).all(axis=1)
            pd_pairs(refn, pts, dbl)
            pd_pairs(refk, pts[keep], dbl)
            pn, gn = pd_go(refn)
            pk, gk = pd_go(refk)
            check(f'pickdisp leaves {what} of a {kind} ref= out and counts it on stderr: every '
                  'output holds the bytes of the same reference without the point',
                  pn.returncode == 0 and pk.returncode == 0 and rc_same(gn, gk)
                  and f'pickdisp: ref={refn}: 1 of its 3 points are not finite and left out'
                  in pn.stderr.splitlines() and 'Warning' not in pn.stderr,
                  pn.stderr[-300:] + pk.stderr[-300:])
            if 'first point' in what:
                got = None if gn is None else gn['out']
                check(f'pickdisp picks c0 within one image sample on every column with {what} '
                      f'of a {kind} ref= left out',
                      got is not None and np.count_nonzero(got) == got.size
                      and np.all(np.abs(got - c0) <= dv + 1e-6),
                      pn.stderr[-200:] if got is None else f'max miss {np.abs(got - c0).max()}')
        cur = rc_files(work, f'pickdisp_nan_{kind}', 0.7, 0.3, vbn, dbl=dbl)[0]
        fqn = 0.7 + 0.3 * np.arange(len(vbn))                   # [Hz]
        on  = np.isfinite(vbn) & (vbn != 0)
        pd_pairs(refk, np.column_stack([fqn[on], vbn[on]]), dbl)
        pn, gn = pd_go(cur)
        pk, gk = pd_go(refk)
        said = pn.stderr.splitlines()
        check(f'pickdisp leaves a nan in a bin of a {kind} curve out and counts it on a line '
              'of its own, after the bins of zero: every output holds the bytes of the pairs '
              'of the bins left',
              pn.returncode == 0 and pk.returncode == 0 and rc_same(gn, gk)
              and f'pickdisp: ref={cur}: 3 of its 26 frequency bins are zero, outside the '
              'curve, and left out' in said
              and f'pickdisp: ref={cur}: 1 of its 26 frequency bins are not finite and left '
              'out' in said, pn.stderr[-400:] + pk.stderr[-300:])
        for what, rfq, rvl in stops:
            pd_pairs(refn, np.column_stack([rfq, rvl]), dbl)
            p = run(build, 'pickdisp', f'recs={recs}', f'ref={refn}', 'fmin=2', 'fmax=7',
                    'vmin=800', 'vmax=2500', 'tier=1', src, out=out)
            check(f'pickdisp refuses a {kind} ref= with {what} in the sentence ftan and '
                  'eikonal say', p.returncode != 0
                  and p.stderr.strip().splitlines()[-1:] == [nref], p.stderr[-300:])
    ## D7: the distance in wavelengths, per frequency. r = 3000 m and
    ## c0 = 1500 m/s, so minlam=6 keeps f >= 3 Hz and minlam=20 keeps
    ## nothing for tier 1, while minlam2=1 lets the fallback in, on
    ## T1's diffuse-field volume.
    p = run(build, 'pickdisp', *args, 'minlam=6', src, out=out)
    if p.returncode == 0:
        got = read_output(out)[0]
        fq = rsf.RsfFile(out).axes[0]
        fk = fq.o + fq.d * np.arange(fq.n)
        check('pickdisp D7 minlam= unpicks the near columns only',
              np.all(got[fk < 3.0 - 1e-6] == 0) and
              np.all(np.abs(got[fk >= 3.0 + 1e-6] - c0) <= dv + 1e-6),
              f'{p.stderr[-200:]} {got!r}')
    else:
        check('pickdisp D7 minlam= runs', False, p.stderr)
    p = run(build, 'pickdisp', *args, 'minlam=20', src, out=out)
    check('pickdisp D7 a pair nearer than minlam= everywhere is skipped',
          p.returncode != 0, p.stderr[-200:])
    p = run(build, 'pickdisp', *args, 'minlam=20', 'minlam2=1', src, out=out)
    check('pickdisp D7 minlam2= lets the fallback pick a near pair',
          p.returncode == 0 and '(1 by the fallback)' in p.stderr,
          p.stderr[-200:])
    p = run(build, 'pickdisp', *args, 'minlam=-1', src, out=out)
    check('pickdisp D7 refuses a negative minlam=', p.returncode != 0)

    ## T6: the fallback forced on a diffuse-field (J0) pair, the picture
    ## the Bessel picker assumes; the one-sided T1 fixture is not one
    srcj, _, _, _ = pd_volume_j0(work, 8192, dt, r, cf)
    refj = pd_ref(work, [1.0, 8.0], [1.05 * cf(1.0), 1.05 * cf(8.0)], 'pd_refj.rsf')
    p = run(build, 'pickdisp', f'recs={recs}', f'ref={refj}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', 'tier=2', srcj,
            out=out)
    check('pickdisp T6 tier=2 runs on the J0 pair', p.returncode == 0,
          p.stderr[-300:])
    if p.returncode == 0:
        got6 = read_output(out)[0]
        fq = rsf.RsfFile(out).axes[0]
        fk6 = fq.o + fq.d * np.arange(fq.n)
        inside = got6 > 0
        close = np.abs(got6[inside] - cf(fk6[inside])) <= 0.02 * cf(fk6[inside])
        check('pickdisp T6 tier=2 tracks c(f) within two percent over a third of the band',
              inside.mean() >= 0.3 and close.mean() >= 0.9,
              f'{inside.mean():.2f} of columns picked, {close.mean() if inside.any() else 0:.2f} close')
        check('pickdisp T6 tier=2 says it used the fallback',
              '(1 by the fallback)' in p.stderr, p.stderr[-120:])
        ## two-station D6: the fallback's kernel-density amplitude has to
        ## survive the translation's smoothing, which used to drop it
        q6o, t6o = work / 'pd_q6.rsf', work / 'pd_t6.rsf'
        p6 = run(build, 'pickdisp', f'recs={recs}', f'ref={refj}', 'fmin=2',
                 'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', 'tier=2',
                 f'qout={q6o}', f'tierout={t6o}', srcj, out=out)
        if p6.returncode == 0:
            c6 = read_output(out)
            q6 = read_output(q6o)
            t6 = np.atleast_1d(read_output(t6o)).ravel()
            pick6 = c6 > 0
            check('pickdisp D6 tier 2 emits a quality where it picked',
                  pick6.any() and np.all(q6[pick6] > 0.0),
                  f'{int((q6[pick6] <= 0).sum())} of {int(pick6.sum())} zero')
            check('pickdisp D6 tier 2 quality is zero where there is no pick',
                  np.all(q6[~pick6] == 0.0), f'{int((q6[~pick6] != 0).sum())} stray')
            check('pickdisp D6 tierout= says tier 2', np.all(t6 == 2.0), repr(t6[:4]))
    ctop = cf(7.0)
    calias = 1.0 / (1.0 / ctop - 1.0 / (r * 7.0))
    refja = pd_ref(work, [1.0, 8.0], [calias, calias], 'pd_refja.rsf')
    p = run(build, 'pickdisp', f'recs={recs}', f'ref={refja}', 'fmin=2',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341', 'tier=auto', srcj,
            out=out)
    check('pickdisp T6 tier=auto on a cycle-off reference yields a curve or says why',
          (p.returncode == 0 and np.count_nonzero(read_output(out)[0]) > 0)
          or 'dropped' in p.stderr, p.stderr[-200:])

    ## ruling 17 of the 2026-09-26 triage: tier 2's early exit takes a
    ## reference-seeded curve only within half the local cycle jump of
    ## ref=, rms over its picks, where it took 0.4 km/s on every pair. on
    ## a 10.5 km pair a curve one cycle off everywhere sits 0.11 km/s rms
    ## from ref=: the picker is scripted to return it first and the exact
    ## curve second, and the bootstrap must not stop at the first
    fb   = np.linspace(1.5, 4.0, 20)
    rfb  = np.array([1.0, 8.0])
    rvb  = (1800.0 - 60.0 * rfb) * 1e-3              # [km/s]
    cvb  = np.interp(fb, rfb, rvb)
    cyc  = pd.cycle_jump(fb, cvb, 10.5)
    one  = np.ones_like(fb)
    walk = np.column_stack([fb, cvb + cyc, one])
    near = np.column_stack([fb, cvb + 0.3 * cyc, one])
    true = np.column_stack([fb, cvb, one])
    extract = pd._extract
    try:
        for first, want, what in ((walk, true, 'passes a curve a cycle off'),
                                  (near, near, 'stops at a curve within half a cycle')):
            script = [first, true]
            pd._extract = lambda *a, **k: script.pop(0) if script else true
            got, _ = pd.bootstrap(None, None, 10.5, rfb, rvb, 1.5, 7.0, 0.8, 2.5,
                                  0.05, 6)
            check(f'pickdisp 17 the early exit {what}',
                  got is not None and np.array_equal(got, want),
                  f'rms {np.sqrt(np.mean((walk[:, 1] - cvb) ** 2)):.3f} km/s; got '
                  f'{"none" if got is None else got[:3, 1]}')
    finally:
        pd._extract = extract

    ## T7: the translation against seislib itself, when importable
    try:
        import warnings
        warnings.filterwarnings('ignore')
        if not hasattr(np, 'in1d'):
            np.in1d = lambda a, b, **k: np.isin(a, b, **k)      # numpy 2 shim
        import seislib.an._an_processing as an
        sp = pickdisp_module().sp
        n7, dt7, r7 = 8192, 0.004, 3.0
        f7 = np.fft.rfftfreq(n7, dt7)
        c7 = 1.5 - 0.06 * f7
        w7 = np.zeros_like(f7)
        m7 = (f7 >= 0.5) & (f7 <= 8.0)
        w7[m7] = np.sin(np.pi * (f7[m7] - 0.5) / 7.5) ** 2
        spec7 = (w7 * sp.bessel_j0(2 * np.pi * f7 * r7 / np.where(c7 > 0, c7, 1.0))).astype(complex)
        spec7 += 0.02 * np.random.default_rng(1).standard_normal(len(f7))
        ref7 = np.column_stack([[1.0, 8.0], [1.05 * (1.5 - 0.06), 1.05 * (1.5 - 0.48)]])
        kw7 = dict(freqmin=1, freqmax=7, cmin=0.8, cmax=2.5, filt_width=3.4,
                   filt_height=0.9, x_step=0.3, pick_threshold=2)
        zm = sp.get_zero_crossings(f7, spec7, r7, freqmin=1, freqmax=7, cmin=0.8,
                                   cmax=2.5, return_indexes=True)
        zs = an.get_zero_crossings(f7, spec7, r7, freqmin=1, freqmax=7, cmin=0.8,
                                   cmax=2.5, return_indexes=True)
        zm = zm[np.lexsort(zm.T[::-1])]
        zs = zs[np.lexsort(zs.T[::-1])]
        check('pickdisp T7 zero crossings equal seislib as a set',
              zm.shape == zs.shape and np.allclose(zm, zs, atol=1e-9), f'{zm.shape} {zs.shape}')
        _, cm7 = sp.extract_dispcurve(f7, spec7, r7, ref7, **kw7)
        _, cs7 = an.extract_dispcurve(f7, spec7, r7, ref7, **kw7)
        ## columns 0 and 1 are upstream's, and must match to 1e-9. column
        ## 2 is the kernel-density amplitude our translation carries out
        ## for two-station D6; upstream drops it in the smoothing, so it
        ## has no counterpart to compare against.
        check('pickdisp T7 the translated picker equals seislib to 1e-9',
              cm7[:, :2].shape == cs7.shape and len(cm7) > 10
              and np.allclose(cm7[:, :2], cs7, atol=1e-9),
              f'{cm7.shape} vs {cs7.shape}')
        check('pickdisp T7 the translation adds the amplitude column (D6)',
              cm7.shape[1] == 3 and np.all(np.isfinite(cm7[:, 2]))
              and np.all(cm7[:, 2] > 0.0),
              f'{cm7.shape}')
    except ImportError:
        skip('pickdisp T7 the translation against seislib',
             'seislib not importable here; the translation is unchecked '
             'against it')
    p = run(build, 'pickdisp', *args, 'block=ZR', src, out=out)
    check('pickdisp T4 refuses a block name the header lacks',
          p.returncode != 0)

    ## the 2026-09-26 review's 4.2 (N7): a pair 10.5 km long on the
    ## diffuse-field volume with the exact curve as ref=. above about
    ## 4.4 Hz the cycle jump falls under sigmin=50 m/s, so the reference
    ## cannot choose the cycle there; those columns are refused and said,
    ## and every column kept sits within one percent of c(f), where a walk
    ## went 11 percent high at 7 Hz
    rl = 10500.0
    srcl, recsl, _, _ = pd_volume_j0(work, 4001, dt, rl, cf, noise=0.0,
                                     name='pd_vol_long.rsf')
    refl = pd_ref(work, [1.0, 8.0], [cf(1.0), cf(8.0)], 'pd_refl.rsf')
    p = run(build, 'pickdisp', f'recs={recsl}', f'ref={refl}', 'fmin=1.5',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=681', 'tier=1', srcl,
            out=out)
    if p.returncode == 0:
        gl = read_output(out)[0]
        fq = rsf.RsfFile(out).axes[0]
        fl = fq.o + fq.d * np.arange(fq.n)
        kept = gl > 0
        miss = np.abs(gl[kept] - cf(fl[kept])) / cf(fl[kept])
        check('pickdisp 4.2 a long pair never walks: every kept column within one percent',
              kept.any() and miss.max() <= 0.01,
              f'{int(kept.sum())} kept, worst {miss.max() if kept.any() else 0:.4f}')
        check('pickdisp 4.2 the columns sigmin= leaves ambiguous are refused and said',
              'refused' in p.stderr and not kept[fl > 5.0].any(), p.stderr[-300:])
    else:
        check('pickdisp 4.2 a long pair is picked or dropped and said',
              'dropped' in p.stderr, p.stderr[-300:])
    ## ruling 18 of the 2026-09-26 triage: on the same pair the group
    ## arrival r d(f/c)/df = r 1800/c^2 passes the 8 s lag axis above fg.
    ## with sigmin=10 the width refuses nothing there and the image past
    ## the axis walked 11 percent high; each such column is now unpicked
    ## by either tier, counted and said
    fg = (1800.0 - np.sqrt(rl * 1800.0 / (2000 * dt))) / 60.0      # [Hz] 4.38
    for tag, extra in (('tier 1', ['tier=1', 'sigmin=10']), ('tier 2', ['tier=2'])):
        p = run(build, 'pickdisp', f'recs={recsl}', f'ref={refl}', 'fmin=1.5',
                'fmax=7', 'vmin=800', 'vmax=2500', 'nv=681', *extra, srcl,
                out=out)
        gl = read_output(out)[0] if p.returncode == 0 else None
        fq = rsf.RsfFile(out).axes[0] if gl is not None else None
        fl = fq.o + fq.d * np.arange(fq.n) if gl is not None else None
        nl = int(np.sum(fl > fg)) if gl is not None else 0
        check(f'pickdisp 18 {tag} unpicks every column whose arrival passes the last lag',
              gl is not None and not np.any(gl[fl > fg] > 0)
              and f'pair 0 1 at 10500 m: {nl} columns unpicked, the reference\'s '
                  'group arrival r d(f/c_ref)/df past the last lag, 8 s' in p.stderr,
              p.stderr[-300:] if gl is None else
              f'{int(np.sum(gl[fl > fg] > 0))} kept past {fg:.2f} Hz; {p.stderr[-200:]}')
        if tag == 'tier 1' and gl is not None:
            kept = gl > 0
            miss = np.abs(gl[kept] - cf(fl[kept])) / cf(fl[kept])
            check('pickdisp 18 tier 1 keeps the columns before it within one percent',
                  kept.any() and miss.max() <= 0.01,
                  f'{int(kept.sum())} kept, worst {miss.max() if kept.any() else 0:.4f}')
    ## rulings 33 and 34 of the 2026-09-26 triage: under repick=y a walked
    ## pick is re-picked on the reference's branch, not dropped. tier 2 on
    ## the same pair sits four zero-crossing branches fast, 18 percent at
    ## worst; repick=y moves it whole to the branch nearest ref= and says so
    p = run(build, 'pickdisp', f'recs={recsl}', f'ref={refl}', 'fmin=1.5',
            'fmax=7', 'vmin=800', 'vmax=2500', 'nv=681', 'tier=2', 'repick=y',
            srcl, out=out)
    if p.returncode == 0:
        gl = read_output(out)[0]
        fq = rsf.RsfFile(out).axes[0]
        fl = fq.o + fq.d * np.arange(fq.n)
        kept = gl > 0
        miss = np.abs(gl[kept] - cf(fl[kept])) / cf(fl[kept])
        check('pickdisp 33 repick=y moves a walked tier 2 curve to the branch nearest ref=',
              kept.sum() >= 30 and miss.max() <= 0.01,
              f'{int(kept.sum())} kept, worst {miss.max() if kept.any() else 0:.4f}')
        check('pickdisp 33 repick=y says it moved the curve',
              'moved 4 zero-crossing branches slower' in p.stderr, p.stderr[-300:])
    else:
        check('pickdisp 33 repick=y runs on the long pair', False, p.stderr[-300:])
    ## tier 1 on the pure function: a ridge that drifts 0.3 of a cycle a
    ## column for four columns and then returns to c0, with jump=1 so the
    ## chain follows the drift. without repick the chain ends on the alias
    ## a cycle slow for the rest of the band; with it, a candidate more
    ## than half a cycle from ref= is picked afresh on ref='s branch
    fd = np.arange(2.0, 7.0 + 1e-9, 0.1)
    vd = np.linspace(800.0, 2500.0, 3401)
    dl = np.zeros(len(fd))
    dl[10:14] = [0.3, 0.6, 0.9, 1.2]                  # [cycles] the drift, slower
    vr = 1.0 / (1.0 / c0 + dl / (r * fd))
    img = np.cos(2 * np.pi * fd[None, :] * r * (1.0 / vd[:, None] - 1.0 / vr[None, :]))
    tail = np.arange(len(fd)) >= 17
    for rp in (False, True):
        pkd, veld, _, okd, _, nset = pd.ridge_follow(img, vd, fd, np.array([1.0, 8.0]),
                                                     np.array([c0, c0]), r, 500.0, 50.0,
                                                     1.0, 0.25, 4, rp)
        miss = np.abs(veld[tail] - c0) / c0
        if rp:
            check('pickdisp 34 repick=y re-picks a walked chain on ref=\'s branch, every column kept',
                  okd and pkd.all() and nset >= 1 and miss.max() <= 0.01,
                  f'{int(pkd.sum())} picked, {nset} re-picked, worst after the drift {miss.max():.4f}')
        else:
            cyc = r * fd[tail] * (1.0 / veld[tail] - 1.0 / c0)
            check('pickdisp 34 without repick= the walked chain stays a cycle off, as before',
                  okd and nset == 0 and np.all(np.abs(cyc - 1.0) <= 0.1),
                  f'{nset} re-picked, {cyc.min():.2f} to {cyc.max():.2f} cycles off after the drift')
    ## tier 2's move on the pure function: a curve five branches (two and
    ## a half cycles) fast moves back onto ref= exactly; one within a
    ## cycle is left as picked
    rk = 10.5                                         # [km]
    fc = np.linspace(1.5, 4.0, 30)
    cc = (1800.0 - 60.0 * fc) * 1e-3                  # [km/s]
    xc = 2 * np.pi * fc * rk / cc
    walked = np.column_stack([fc, 2 * np.pi * fc * rk / (xc - 5 * np.pi), np.ones(len(fc))])
    mv, k = pd.nearest_branch(walked, fc, cc, rk)
    check('pickdisp 33 nearest_branch moves a curve five branches fast back onto ref=',
          k == 5 and np.allclose(mv[:, 1], cc, rtol=1e-9, atol=0.0), f'moved {k}')
    near = walked.copy()
    near[:, 1] = 1.004 * cc
    mv, k = pd.nearest_branch(near, fc, cc, rk)
    check('pickdisp 33 nearest_branch leaves a curve within a cycle of ref= as picked',
          k == 0 and np.array_equal(mv, near), f'moved {k}')
    ## N8: two stations at one coordinate are a pair of zero distance,
    ## dropped, counted, and named
    vol3 = np.zeros((3, 3, n1), dtype='=f4')
    tr = read_output(src)[0, 1]
    for mm in (0, 1):
        vol3[mm, 2] = tr
        vol3[2, mm] = tr[::-1]
    src3 = work / 'pd_vol_three.rsf'
    write_input(src3, vol3, [rsf.Axis(n1, dt, -(n1 // 2) * dt, 'Lag', 's'),
                             rsf.Axis(3, 1.0, 0.0, 'Receiver', None),
                             rsf.Axis(3, 1.0, 0.0, 'Master', None)])
    recs3 = work / 'pd_recs_three.rsf'
    write_input(recs3, np.array([[0.0, 0.0], [0.0, 0.0], [r, 0.0]], dtype='=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(3, 1.0, 0.0, 'Receiver', None)])
    p = run(build, 'pickdisp', f'recs={recs3}', f'ref={ref}', 'fmin=2', 'fmax=7',
            'vmin=800', 'vmax=2500', 'nv=341', 'tier=1', src3, out=out)
    check('pickdisp N8 a coincident pair is counted as dropped and named',
          p.returncode == 0 and 'pair 0 1' in p.stderr
          and '2 pairs picked (0 by the fallback), 1 dropped' in p.stderr,
          p.stderr[-300:])


## ---- pickdisp's horizontal kernel ---------------------------------------
## ADR 0072: RR and TT read with J0 - J2. K1 derives the kernels from
## plane waves averaged over azimuth, by quadrature, so no Bessel form is
## taken on recollection; K2 to K5 hold the zeros, the crossings, both
## tiers and the gates to it.

def j02_ref(x):
    '''J0 - J2 from scipy when it imports, else the translation's own,
    whose zeros K2 holds to a quadrature and to scipy.'''
    try:
        from scipy.special import j0, jv
        return j0(x) - jv(2, x)
    except ImportError:
        from gabbro.passive import seislib_pick as sp
        return sp.bessel_j02(x)


def pd_volume_kernel(work, n1, dt, r, cfun, kern, names=None, band=(1.0, 8.0),
                     noise=0.02, seed=3, name='pd_vol_k.rsf'):
    '''a diffuse-field pair whose symmetric spectrum is w(f) K(2 pi f r / c(f)),
    K = J0 or J0 - J2, as one block or as the last of the blocks names lists,
    the others zero.'''
    rng = np.random.default_rng(seed)
    o1 = -(n1 // 2) * dt
    f = np.fft.rfftfreq(n1, dt)
    w = np.zeros_like(f)
    m = (f >= band[0]) & (f <= band[1])
    w[m] = np.sin(np.pi * (f[m] - band[0]) / (band[1] - band[0])) ** 2
    x = 2 * np.pi * f * r / np.where(cfun(f) > 0, cfun(f), 1.0)
    S = w * (j0_ref(x) if kern == 'j0' else j02_ref(x)) + noise * rng.standard_normal(len(f))
    u = np.fft.irfft(S, n1)
    i0 = n1 // 2
    tr = np.zeros(n1)
    tr[i0:] = u[:n1 - i0]
    tr[:i0] = u[n1 - i0:]
    nb = len(names.split(',')) if names else 1
    vol = np.zeros((nb, 2, 2, n1), dtype='=f4')
    vol[-1, 0, 1] = tr
    vol[-1, 1, 0] = tr[::-1]
    src = work / name
    axes = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(2, 1.0, 0.0, 'Receiver', None),
            rsf.Axis(2, 1.0, 0.0, 'Master', None)]
    if nb > 1:
        axes.append(rsf.Axis(nb, 1.0, 0.0, 'Block', None))
    with rsf.create(src, axes=axes, data_format='native_float',
                    keys={'xcorr_blocks': names} if names else None) as wr:
        wr.array[:] = vol.reshape(wr.array.shape)
    recs = work / 'pd_recs_k.rsf'
    write_input(recs, np.array([[0.0, 0.0], [r, 0.0]], dtype='=f4'), [
        rsf.Axis(2, 1.0, 0.0, None, 'm'),
        rsf.Axis(2, 1.0, 0.0, 'Receiver', None)])
    return src, recs


def test_pickdisp_kernel(build, work):
    from gabbro.passive import seislib_pick as sp
    pd = pickdisp_module()

    ## K1, the kernels from plane waves: a wave from azimuth theta to the
    ## pair's line has the phase difference x cos(theta), x = k r. Averaged
    ## over theta, ZZ gives J0; a component along the line sees in-line
    ## motion (radial Rayleigh) as cos(theta) at each station, so RR's
    ## Rayleigh part is cos^2 times it, (J0 - J2)/2, and motion across the
    ## propagation (Love) as sin(theta), (J0 + J2)/2; TT is the other way
    ## about. Trapezoids on a periodic integrand are exact to rounding here
    th = np.linspace(0.0, 2 * np.pi, 4096, endpoint=False)
    x  = np.linspace(0.05, 60.0, 400)
    ph = np.cos(x[:, None] * np.cos(th)[None, :])
    zz = ph.mean(1)
    inl = (ph * np.cos(th) ** 2).mean(1)
    crs = (ph * np.sin(th) ** 2).mean(1)
    check('pickdisp K1 the azimuthal average of plane waves is J0 for ZZ',
          np.allclose(zz, sp.bessel_j0(x), atol=1e-7), f'{np.abs(zz - sp.bessel_j0(x)).max()}')
    check('pickdisp K1 in-line motion averages to (J0 - J2)/2, the dj1 kernel',
          np.allclose(inl, 0.5 * sp.bessel_j02(x), atol=1e-7),
          f'{np.abs(inl - 0.5 * sp.bessel_j02(x)).max()}')
    check('pickdisp K1 motion across the line averages to (J0 + J2)/2 = J1(x)/x',
          np.allclose(crs, sp.bessel_j1(x) / x, atol=1e-7),
          f'{np.abs(crs - sp.bessel_j1(x) / x).max()}')

    ## K2, the zeros of J0 - J2 against a bisection on the quadrature
    ## itself, and against scipy's zeros of J1' when it imports
    z = sp.j02_zeros(60)
    a, b = z - 0.05, z + 0.05

    def q(v):
        '''(J0 - J2)/2 as K1's quadrature, the average of cos^2 times the phase'''
        return (np.cos(np.asarray(v)[:, None] * np.cos(th)[None, :])
                * (np.cos(th) ** 2)[None, :]).mean(1)

    fa = q(a)
    for _ in range(50):
        c = 0.5 * (a + b)
        fc = q(c)
        left = fa * fc <= 0
        b = np.where(left, c, b)
        a = np.where(left, a, c)
        fa = np.where(left, fa, fc)
    check('pickdisp K2 the zeros of J0 - J2 agree with the quadrature\'s within 1e-7',
          np.allclose(z, 0.5 * (a + b), atol=1e-7), f'{np.abs(z - 0.5 * (a + b)).max()}')
    try:
        from scipy.special import jnp_zeros
        check('pickdisp K2 the zeros of J0 - J2 agree with scipy\'s zeros of J1\'',
              np.allclose(z, jnp_zeros(1, 60), atol=5e-8), f'{np.abs(z - jnp_zeros(1, 60)).max()}')
    except ImportError:
        skip('pickdisp K2 the zeros against scipy', 'scipy not importable')

    ## K3, the crossings of a J0 - J2 cross-spectrum sit at its zeros and
    ## one branch carries c0; matched to J0's zeros instead, none does
    dt, r, c0 = 0.004, 3000.0, 1500.0
    fr = np.fft.rfftfreq(8192, dt)
    re = j02_ref(2 * np.pi * fr * r / c0)
    for horiz, ok_want, what in ((True, True, 'the zeros of J0 - J2'),
                                 (False, False, 'the zeros of J0')):
        zc = pd.zero_crossings(fr, re, r, 0.5, 7.0, 800.0, 2500.0, horiz)
        br = np.unique(zc[:, 2])
        nx = len(np.unique(np.round(zc[:, 0], 6)))
        good = [b_ for b_ in br if np.sum(zc[:, 2] == b_) == nx
                and np.all(np.abs(zc[zc[:, 2] == b_, 1] - c0) <= 0.01 * c0)]
        check(f'pickdisp K3 a J0 - J2 spectrum matched to {what}: '
              f'{"one branch carries" if ok_want else "no branch carries"} c0 within one percent',
              (len(good) == 1) == ok_want, f'{len(good)} branches, {nx} crossings')

    ## K4, the tool on a diffuse-field RR pair: kernel=dj1 through both
    ## tiers; the header says the kernel
    cf = lambda f: 1800.0 - 60.0 * f
    srck, recsk = pd_volume_kernel(work, 8192, dt, r, cf, 'dj1', names='ZZ,RR')
    refk = pd_ref(work, [1.0, 8.0], [1.05 * cf(1.0), 1.05 * cf(8.0)], 'pd_refk.rsf')
    outk = work / 'pd_k.rsf'
    base = [f'recs={recsk}', f'ref={refk}', 'fmin=2', 'fmax=7', 'vmin=800', 'vmax=2500',
            'nv=341', 'block=RR', 'kernel=dj1']
    for tier, tol, frac in (('1', 6.0, 0.9), ('2', 0.02, 0.3)):
        p = run(build, 'pickdisp', *base, f'tier={tier}', srck, out=outk)
        check(f'pickdisp K4 kernel=dj1 tier={tier} runs on the RR pair', p.returncode == 0,
              p.stderr[-300:])
        if p.returncode != 0:
            continue
        got = read_output(outk)[0]
        fq = rsf.RsfFile(outk).axes[0]
        fk = fq.o + fq.d * np.arange(fq.n)
        inside = got > 0
        err = np.abs(got[inside] - cf(fk[inside]))
        lim = tol if tier == '1' else tol * cf(fk[inside])
        check(f'pickdisp K4 kernel=dj1 tier={tier} tracks c(f) on the RR pair',
              inside.mean() >= frac and np.mean(err <= lim) >= 0.9,
              f'{inside.mean():.2f} picked, {np.mean(err <= lim) if inside.any() else 0:.2f} '
              f'close, max {err.max() if inside.any() else 0:.1f} m/s')
    h = rsf.RsfFile(outk).header if outk.exists() else {}
    check('pickdisp K4 the curves\' header records the kernel',
          h.get('pickdisp_kernel') == 'dj1', repr(h.get('pickdisp_kernel')))
    check('pickdisp K4 kernel=dj1 below minlam=1.5 says why',
          'minlam=1.5 keeps the pairs nearer' in p.stderr, p.stderr[-300:])

    ## K5, the gates: a named block must match its kernel
    for args, msg in ((['kernel=j1'], 'kernel=j1 is not one of j0 or dj1'),
                      (['kernel=dj1', 'block=ZZ'], 'block ZZ reads with kernel=j0'),
                      (['block=RR'], 'block RR reads with kernel=dj1'),
                      (['kernel=dj1'], 'kernel=dj1 reads RR or TT: name the block')):
        p = run(build, 'pickdisp', f'recs={recsk}', f'ref={refk}', 'fmin=2', 'fmax=7',
                'vmin=800', 'vmax=2500', *args, srck, out=outk)
        check(f'pickdisp K5 refuses: {msg}', p.returncode != 0 and msg in p.stderr,
              p.stderr[-300:])
    for blk, msg in (('ZR', 'reads with J1'), ('RT', 'vanishes')):
        srcb, _ = pd_volume_kernel(work, 2048, dt, r, cf, 'j0', names=f'ZZ,{blk}',
                                   name='pd_vol_kb.rsf')
        for sel, lbl in ((blk, blk), ('1', f'1 ({blk})')):
            p = run(build, 'pickdisp', f'recs={recsk}', f'ref={refk}', 'fmin=2', 'fmax=7',
                    'vmin=800', 'vmax=2500', f'block={sel}', srcb, out=outk)
            check(f'pickdisp K5 refuses {blk} given as block={sel}',
                  p.returncode != 0 and f'block {lbl} {msg}' in p.stderr, p.stderr[-300:])

    ## K6, issue #368: a block by index is held to the kernel of its name
    ## in xcorr_blocks=, and a list a window of axis 4 left with more
    ## names than blocks is refused; by name and by index with the right
    ## kernel, and by index on a volume with no list, the same bytes
    base6 = [f'recs={recsk}', f'ref={refk}', 'fmin=2', 'fmax=7', 'vmin=800', 'vmax=2500',
             'nv=341', 'tier=1']
    p = run(build, 'pickdisp', *base6, 'block=1', srck, out=outk)
    check('pickdisp K6 refuses block=1, RR in the list, under kernel=j0',
          p.returncode == 1 and 'block 1 (RR) reads with kernel=dj1, not kernel=j0' in p.stderr,
          p.stderr[-300:])
    src1, _ = pd_volume_kernel(work, 8192, dt, r, cf, 'dj1', name='pd_vol_k1.rsf')
    outs = {}
    for tag, sel, src in (('name', 'block=RR', srck), ('index', 'block=1', srck),
                          ('nolist', 'block=0', src1)):
        outs[tag] = work / f'pd_k6_{tag}.rsf'
        p = run(build, 'pickdisp', *base6, sel, 'kernel=dj1', src, out=outs[tag])
        check(f'pickdisp K6 kernel=dj1 {sel} runs ({tag})', p.returncode == 0, p.stderr[-300:])
    same = all(o.exists() for o in outs.values()) and \
        len({read_output(o).tobytes() for o in outs.values()}) == 1
    check('pickdisp K6 RR by name, by index, and by index with no list: the same bytes', same)
    stale_blocks(build, work, 'pd_k6', src1, 'pickdisp', *base6, out=outk)
    ## issue #270: the only block is read with no block=, and meets its
    ## kernel by its name: a lone RR is refused under kernel=j0 and read
    ## under kernel=dj1, in the bytes block=RR gives above
    lone_block(build, work, 'pd_k6', src1, 'pickdisp', *base6, 'kernel=dj1')
    ## issue #69: TP turns sign with T, and is read under xcorr_transverse=
    ## (RT, TR, ZT and TZ are refused)
    src0, _ = pd_volume_kernel(work, 8192, dt, r, cf, 'j0', name='pd_vol_k0.rsf')
    transverse_block(build, work, 'pd_k6', src0, 'pickdisp', *base6, tname='TP')
    ## and ZZ, TT and RR, which do not turn with T, each with its kernel
    transverse_even(build, work, 'pd_k6', 'pickdisp', *base6,
                    blocks={'ZZ': (src0, []), 'TT': (src1, ['kernel=dj1']),
                            'RR': (src1, ['kernel=dj1'])})
    srcr, _ = pd_volume_kernel(work, 8192, dt, r, cf, 'dj1', names='RR', name='pd_vol_kr.rsf')
    p = run(build, 'pickdisp', *base6, srcr, out=outk)
    check('pickdisp K6 refuses a lone RR block, read with no block=, under kernel=j0',
          p.returncode == 1 and 'block RR reads with kernel=dj1, not kernel=j0' in p.stderr,
          p.stderr[-300:])
    outr = work / 'pd_k6_lone.rsf'
    p = run(build, 'pickdisp', *base6, 'kernel=dj1', srcr, out=outr)
    check('pickdisp K6 reads a lone RR block with no block= under kernel=dj1: the same bytes',
          p.returncode == 0 and same and
          read_output(outr).tobytes() == read_output(outs['name']).tobytes(), p.stderr[-300:])


## ---- raytomo ---------------------------------------------------------
## docs/specs/tomography-v1.md sect. 4, R1 to R5: the ray operator by
## the crossing method, exact recovery of a consistent model, the
## checkerboard, two layers, and the gates.

def raytomo_module():
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import raytomo as rt                    # noqa: E402
    return rt


def rt_dense(G, nrays, ncell):
    indptr, indices, data = G
    M = np.zeros((nrays, ncell))
    for k in range(nrays):
        M[k, indices[indptr[k]:indptr[k + 1]]] = data[indptr[k]:indptr[k + 1]]
    return M


def rt_write(work, tag, xa, ya, xb, yb, curves, fo=1.0, fd=1.0):
    '''curves is (pairs, nfreq); returns (curves path, pairs path).'''
    npair, nfreq = curves.shape
    cp = work / f'rt_{tag}_curves.rsf'
    write_input(cp, curves.astype('=f4'), [
        rsf.Axis(nfreq, fd, fo, 'Frequency', 'Hz'),
        rsf.Axis(npair, 1.0, 0.0, 'Pair', None)])
    geom = np.column_stack([np.zeros(npair), np.arange(npair) + 1, xa, ya, xb, yb])
    pp = work / f'rt_{tag}_pairs.rsf'
    write_input(pp, geom.astype('=f4'), [
        rsf.Axis(6, 1.0, 0.0, None, None),
        rsf.Axis(npair, 1.0, 0.0, 'Pair', None)])
    return cp, pp


def rt_perimeter(nx, ny, dx, dy, ox, oy, per_side):
    '''stations along the four edges of the grid, just inside.'''
    xs = np.linspace(ox + 0.5 * dx, ox + nx * dx - 0.5 * dx, per_side)
    ys = np.linspace(oy + 0.5 * dy, oy + ny * dy - 0.5 * dy, per_side)
    pts = [(x, oy + 0.5 * dy) for x in xs] + [(x, oy + ny * dy - 0.5 * dy) for x in xs] \
        + [(ox + 0.5 * dx, y) for y in ys[1:-1]] + [(ox + nx * dx - 0.5 * dx, y) for y in ys[1:-1]]
    pts = np.array(pts)
    ia, ib = np.triu_indices(len(pts), 1)
    return pts[ia, 0], pts[ia, 1], pts[ib, 0], pts[ib, 1]


def test_raytomo_pool(build, work):
    ## rulings 35 and 36: the frequencies are inverted by a pool of worker
    ## processes, with the same bytes at any count, and the map's header
    ## records each final solve's iterations and relative residual
    nx, ny, dx, dy, ox, oy = 6, 5, 100.0, 100.0, 0.0, 0.0
    xa, ya, xb, yb = rt_perimeter(nx, ny, dx, dy, ox, oy, 6)
    nf   = 5
    rng  = np.random.default_rng(20260927)
    c    = 1500.0 + 40.0 * rng.standard_normal((len(xa), nf))
    cp, pp = rt_write(work, 'pool', xa, ya, xb, yb, c, fo=0.5, fd=0.5)
    outs = {}
    keep = os.environ.get('OMP_NUM_THREADS')
    try:
        for n in ('1', '3'):
            os.environ['OMP_NUM_THREADS'] = n
            o = {k: work / f'rt_pool{n}_{k}.rsf' for k in ('map', 'hits', 'eps', 'res')}
            p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}',
                    f'dy={dy}', f'ox={ox}', f'oy={oy}', 'neps=5', f'hitsout={o["hits"]}',
                    f'epsout={o["eps"]}', f'resout={o["res"]}', cp, out=o['map'])
            check(f'raytomo pool runs on {n} cpus', p.returncode == 0, p.stderr)
            outs[n] = o
        os.environ['OMP_NUM_THREADS'] = '1'
        cap = work / 'rt_pool_cap.rsf'
        pc  = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}',
                  f'dy={dy}', f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'rdamp=1e3',
                  'niter=1', cp, out=cap)
    finally:
        if keep is None:
            os.environ.pop('OMP_NUM_THREADS', None)
        else:
            os.environ['OMP_NUM_THREADS'] = keep
    if all(outs[n]['map'].exists() for n in outs):
        same = all(np.array_equal(read_output(outs['1'][k]), read_output(outs['3'][k]))
                   for k in ('map', 'hits', 'eps', 'res'))
        check('raytomo pool: the map, hits, weights and residuals are the same '
              'bytes on 1 and 3 cpus', same)
        h   = rsf.RsfFile(outs['3']['map']).header
        its = h.get('raytomo_iters', '').split(',')
        rel = h.get('raytomo_relres', '').split(',')
        check('raytomo records each frequency\'s iterations and relative residual',
              len(its) == nf and len(rel) == nf
              and all(0 < int(i) <= 200 for i in its if i)
              and all(float(r) >= 0 for r in rel if r), repr(h.get('raytomo_iters')))
    check('raytomo says when every solve stopped at niter= first',
          pc.returncode == 0 and f'{nf} of {nf} frequencies stopped at niter=1' in pc.stderr
          and rsf.RsfFile(cap).header.get('raytomo_iters') == ','.join(['1'] * nf),
          pc.stderr)

def test_raytomo(build, work):
    rt = raytomo_module()
    rng = np.random.default_rng(20260916)
    ## R1: the ray operator
    nx, ny, dx, dy, ox, oy = 7, 5, 100.0, 80.0, -50.0, 20.0
    n = 40
    xa = ox + dx * nx * rng.random(n)
    ya = oy + dy * ny * rng.random(n)
    xb = ox + dx * nx * rng.random(n)
    yb = oy + dy * ny * rng.random(n)
    G = rt.ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)
    M = rt_dense(G, n, nx * ny)
    dist = np.hypot(xb - xa, yb - ya)
    check('raytomo R1 rows sum to the pair distance',
          np.allclose(M.sum(axis=1), dist, rtol=1e-9), f'{np.abs(M.sum(axis=1) - dist).max()}')
    ## dense sampling of each ray
    ok = True
    for k in range(n):
        t = (np.arange(200000) + 0.5) / 200000
        x = xa[k] + t * (xb[k] - xa[k])
        y = ya[k] + t * (yb[k] - ya[k])
        ix, iy = rt.cell_of(x, y, ox, oy, dx, dy, nx, ny)
        est = np.bincount(iy * nx + ix, minlength=nx * ny) * dist[k] / len(t)
        ok &= np.abs(est - M[k]).max() <= 1e-4 * dist[k] + 1e-9
    check('raytomo R1 agrees with dense sampling', ok)
    Ga = rt.ray_operator(np.array([ox + 0.5 * dx]), np.array([oy + 1.5 * dy]),
                         np.array([ox + 4.5 * dx]), np.array([oy + 1.5 * dy]),
                         ox, oy, dx, dy, nx, ny)
    Ma = rt_dense(Ga, 1, nx * ny)[0]
    check('raytomo R1 an axis-aligned ray gives exactly dx per whole cell',
          np.allclose(Ma[nx + 1:nx + 4], dx) and np.isclose(Ma[nx], 0.5 * dx)
          and np.isclose(Ma[nx + 4], 0.5 * dx), repr(Ma[nx:nx + 5]))
    Gd = rt.ray_operator(np.array([ox]), np.array([oy]), np.array([ox + dx]),
                         np.array([oy + dx]), ox, oy, dx, dx, nx, ny)
    Md = rt_dense(Gd, 1, nx * ny)[0]
    check('raytomo R1 a diagonal through a square cell is sqrt(2) dx',
          np.isclose(Md[0], np.sqrt(2) * dx) and np.count_nonzero(Md) == 1, repr(Md[:3]))

    ## R2: exact recovery of a consistent model, no damping
    nx, ny, dx, dy, ox, oy = 6, 5, 100.0, 100.0, 0.0, 0.0
    xa, ya, xb, yb = rt_perimeter(nx, ny, dx, dy, ox, oy, 6)
    G = rt.ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)
    M = rt_dense(G, len(xa), nx * ny)
    check('raytomo R2 fixture has full column rank',
          np.linalg.matrix_rank(M) == nx * ny, f'rank {np.linalg.matrix_rank(M)}')
    cx = ox + dx * (np.arange(nx) + 0.5)
    cy = oy + dy * (np.arange(ny) + 0.5)
    X, Y = np.meshgrid(cx, cy)
    vtrue = 1500.0 + 200.0 * np.sin(2 * np.pi * X / (nx * dx)) * np.cos(np.pi * Y / (ny * dy))
    strue = (1.0 / vtrue).ravel()
    tt = M @ strue
    dist = np.hypot(xb - xa, yb - ya)
    c = dist / tt
    cp, pp = rt_write(work, 'r2', xa, ya, xb, yb, c[:, None])
    out = work / 'rt_r2_map.rsf'
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'niter=2000', 'tol=1e-13',
            f'resout={work / "rt_r2_res.rsf"}', f'hitsout={work / "rt_r2_hits.rsf"}',
            cp, out=out)
    check('raytomo R2 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out).reshape(-1)
        check('raytomo R2 recovers the model to rtol 1e-6 in every cell',
              np.allclose(got, vtrue.ravel(), rtol=1e-6),
              f'max rel {np.abs(got / vtrue.ravel() - 1).max()}')
        hits = read_output(work / 'rt_r2_hits.rsf').reshape(-1)
        check('raytomo R2 hitsout= counts the rays per cell',
              np.array_equal(hits, np.count_nonzero(M, axis=0)))
        g = rsf.RsfFile(out)
        check('raytomo R2 axes are the cell centres and the frequency axis',
              g.axes[0].n == nx and np.isclose(g.axes[0].o, ox + 0.5 * dx)
              and g.axes[1].n == ny and np.isclose(g.axes[1].d, dy)
              and g.axes[2].n == 1 and g.axes[2].label == 'Frequency', repr(g.axes))
        res = read_output(work / 'rt_r2_res.rsf')
        check('raytomo R2 residuals fall to nothing',
              res.shape == (2, 1) and res[1, 0] < 1e-6 * res[0, 0], repr(res))

    ## R8, double through (issue #195): the curves of R2 as native_double,
    ## values float32 cannot hold, give a double map equal to the model in
    ## float64; every output but hitsout=, which counts, is double, and
    ## pairs= is a table of the geometry that does not decide the type
    grid = [f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}', f'ox={ox}', f'oy={oy}', 'epsmode=fixed',
            'niter=2000']
    cpd  = work / 'rt_r8_curves.rsf'
    write_double(cpd, c[:, None], [rsf.Axis(1, 1.0, 1.0, 'Frequency', 'Hz'),
                                   rsf.Axis(len(c), 1.0, 0.0, 'Pair', None)])
    o8   = work / 'rt_r8_map.rsf'
    side = {n: work / f'rt_r8_{n}.rsf' for n in ('slowout', 'hitsout', 'resout', 'epsout')}
    p    = run(build, 'raytomo', f'pairs={pp}', *grid, 'tol=1e-15', *[f'{n}={f}' for n, f in side.items()],
               cpd, out=o8)
    check('raytomo R8 nine in ten of the curves or more hold values float32 cannot',
          np.count_nonzero(c != c.astype('=f4')) >= 0.9 * len(c), f'{np.count_nonzero(c != c.astype("=f4"))} of {len(c)}')
    fmts = {n: out_format(f) for n, f in [('out', o8)] + list(side.items()) if f.exists()}
    check('raytomo R8 double curves write every output native_double but hitsout=, which stays native_float',
          p.returncode == 0 and fmts == {'out': 'native_double', 'slowout': 'native_double',
                                         'hitsout': 'native_float', 'resout': 'native_double',
                                         'epsout': 'native_double'}, p.stderr + str(fmts))
    if p.returncode == 0:
        got = read_output(o8).reshape(-1)
        check('raytomo R8 the double map recovers the model in float64 to 1e-12 in every cell',
              np.allclose(got, vtrue.ravel(), rtol=1e-12, atol=0),
              f'max rel {np.abs(got / vtrue.ravel() - 1).max()}')
        check('raytomo R8 slowout= is the reciprocal of the double map, exactly',
              np.array_equal(read_output(side['slowout']).reshape(-1), 1.0 / got))
    ppd  = work / 'rt_r8_pairs.rsf'
    write_double(ppd, np.column_stack([np.zeros(len(xa)), np.arange(len(xa)) + 1, xa, ya, xb, yb]),
                 [rsf.Axis(6, 1.0, 0.0, None, None), rsf.Axis(len(xa), 1.0, 0.0, 'Pair', None)])
    o8c  = work / 'rt_r8_ctl.rsf'
    p    = run(build, 'raytomo', f'pairs={ppd}', *grid, 'tol=1e-13', cp, out=o8c)
    check('raytomo R8 [control] float curves with a double pairs= write native_float, the R2 map to the bit',
          p.returncode == 0 and out_format(o8c) == 'native_float'
          and np.array_equal(read_output(o8c), read_output(out)), p.stderr)

    ## R3: the checkerboard
    nx, ny, dx, dy, ox, oy = 20, 16, 100.0, 100.0, 0.0, 0.0
    xa, ya, xb, yb = rt_perimeter(nx, ny, dx, dy, ox, oy, 14)
    G = rt.ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)
    M = rt_dense(G, len(xa), nx * ny)
    cx = ox + dx * (np.arange(nx) + 0.5)
    cy = oy + dy * (np.arange(ny) + 0.5)
    X, Y = np.meshgrid(cx, cy)
    pattern = np.sign(np.sin(2 * np.pi * 4 * X / (nx * dx)) * np.sin(2 * np.pi * 4 * Y / (ny * dy)))
    vtrue = 1500.0 * (1.0 + 0.1 * pattern)
    tt = M @ (1.0 / vtrue).ravel()
    dist = np.hypot(xb - xa, yb - ya)
    c = dist / tt
    cp, pp = rt_write(work, 'r3', xa, ya, xb, yb, c[:, None])
    out = work / 'rt_r3_map.rsf'
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'rdamp=20', 'niter=1000',
            'vref=1500', cp, out=out)
    check('raytomo R3 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out).reshape(-1)
        hit = np.count_nonzero(M, axis=0) >= 3
        pt = (vtrue.ravel() / 1500.0 - 1.0)[hit]
        pg = (got / 1500.0 - 1.0)[hit]
        corr = np.corrcoef(pt, pg)[0, 1]
        amp = np.abs(pg).mean() / np.abs(pt).mean()
        check('raytomo R3 the checkerboard correlates above 0.9 where hit',
              corr > 0.9, f'corr {corr:.3f}')
        check('raytomo R3 the amplitude is within a factor of two',
              0.5 <= amp <= 2.0, f'amp ratio {amp:.3f}')

    ## R4: two layers
    vtrue = np.where(X < ox + 0.5 * nx * dx, 1200.0, 1800.0)
    tt = M @ (1.0 / vtrue).ravel()
    c = dist / tt
    cp, pp = rt_write(work, 'r4', xa, ya, xb, yb, c[:, None])
    out = work / 'rt_r4_map.rsf'
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'rdamp=20', 'niter=1000', cp,
            out=out)
    check('raytomo R4 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out).reshape(-1)
        far = (np.abs(X - (ox + 0.5 * nx * dx)) > 2.5 * dx).ravel() & hit
        err = np.abs(got[far] / vtrue.ravel()[far] - 1.0)
        check('raytomo R4 two layers within 2 percent away from the split',
              err.max() <= 0.02, f'max rel {err.max():.4f}')

    ## R5: the gates
    two = np.column_stack([c, np.where(np.arange(len(c)) < 3, c, 0.0)])
    cp, pp = rt_write(work, 'r5', xa, ya, xb, yb, two)
    out = work / 'rt_r5_map.rsf'
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'vmin=1300', 'vmax=1700', cp,
            out=out)
    check('raytomo R5 runs with a sparse frequency', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(out)
        check('raytomo R5 a frequency below minrays= is zeros and said',
              np.all(got[1] == 0.0) and 'fewer than minrays' in p.stderr, p.stderr[-160:])
        check('raytomo R5 vmin= and vmax= clip',
              got[0].min() >= 1300.0 - 1e-3 and got[0].max() <= 1700.0 + 1e-3)
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox + 5 * dx}', f'oy={oy}', cp, out=out)
    check('raytomo R5 refuses a station outside the grid',
          p.returncode != 0 and 'outside the grid' in p.stderr)
    p = run(build, 'raytomo', f'pairs={pp}', f'ny={ny}', cp, out=out)
    check('raytomo R5 refuses a missing nx=', p.returncode != 0)
    ## the default grid (issue #156): an nx or ny of 1 or 2 with neither
    ## its d nor its o given is refused in one line asking for them; the
    ## stations' box with a one-cell margin takes three cells
    sxy = np.array([[0.0, 0.0], [1000.0, 0.0], [0.0, 1000.0]])
    ia, ib = np.triu_indices(3, 1)
    cpg, ppg = rt_write(work, 'grid', sxy[ia, 0], sxy[ia, 1], sxy[ib, 0], sxy[ib, 1],
                        np.full((3, 1), 1500.0))
    for grid, refuse, ask in ((['nx=1', 'ny=1'], True, 'nx=1'),
                              (['nx=2', 'ny=2'], True, 'nx=2'),
                              (['nx=3', 'ny=2'], True, 'ny=2'),
                              (['nx=3', 'ny=3'], False, ''),
                              (['nx=2', 'dx=1500', 'ox=-250', 'ny=3'], False, '')):
        p = run(build, 'raytomo', f'pairs={ppg}', *grid, 'epsmode=fixed', 'minrays=1', cpg,
                out=out)
        lines = [ln for ln in p.stderr.splitlines() if 'GB_DATAPATH' not in ln]
        if refuse:
            ok = p.returncode != 0 and len(lines) == 1 and ask in lines[0] and \
                f'give d{ask[1]}= and o{ask[1]}=' in lines[0]
        else:
            ok = p.returncode == 0
        check(f'{"" if refuse else "[control] "}raytomo R5 {" ".join(grid)} with the '
              f'grid\'s other edges left to it {"is refused" if refuse else "runs"}',
              ok, f'exit {p.returncode}: {p.stderr}')

    ## R6: the report's additions
    v = rng.standard_normal(nx * ny)
    w = rng.standard_normal(nx * ny)
    Lv = rt.laplacian(v, nx, ny)
    Lw = rt.laplacian(w, nx, ny)
    check('raytomo R6 the Laplacian is self-adjoint and annihilates a constant',
          abs(np.dot(w, Lv) - np.dot(v, Lw)) <= 1e-12 * abs(np.dot(w, Lv))
          and np.all(rt.laplacian(np.ones(nx * ny), nx, ny) == 0.0))
    ## the checkerboard and the two layers again under reg=diff
    for tag, vt in (('r3', 1500.0 * (1.0 + 0.1 * pattern)),
                    ('r4', np.where(X < ox + 0.5 * nx * dx, 1200.0, 1800.0))):
        tt = M @ (1.0 / vt).ravel()
        cpd, ppd = rt_write(work, tag + 'd', xa, ya, xb, yb, (dist / tt)[:, None])
        p = run(build, 'raytomo', f'pairs={ppd}', f'nx={nx}', f'ny={ny}', f'dx={dx}',
                f'dy={dy}', f'ox={ox}', f'oy={oy}', 'epsmode=fixed', 'reg=diff',
                'rdamp=20', 'niter=1000',
                'vref=1500', cpd, out=out)
        check(f'raytomo R6 reg=diff runs on {tag}', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        got = read_output(out).reshape(-1)
        if tag == 'r3':
            pt = (vt.ravel() / 1500.0 - 1.0)[hit]
            pg = (got / 1500.0 - 1.0)[hit]
            check('raytomo R6 reg=diff checkerboard correlates above 0.9',
                  np.corrcoef(pt, pg)[0, 1] > 0.9, f'{np.corrcoef(pt, pg)[0, 1]:.3f}')
        else:
            err = np.abs(got[far] / vt.ravel()[far] - 1.0)
            check('raytomo R6 reg=diff two layers within 2 percent', err.max() <= 0.02,
                  f'{err.max():.4f}')
    ## the L-curve on the noisy checkerboard
    vt = 1500.0 * (1.0 + 0.1 * pattern)
    tt = M @ (1.0 / vt).ravel()
    tt = tt * (1.0 + 0.02 * rng.standard_normal(len(tt)))
    cpn, ppn = rt_write(work, 'r6', xa, ya, xb, yb, (dist / tt)[:, None])
    eo, lo = work / 'rt_r6_eps.rsf', work / 'rt_r6_lc.rsf'
    p = run(build, 'raytomo', f'pairs={ppn}', f'nx={nx}', f'ny={ny}', f'dx={dx}',
            f'dy={dy}', f'ox={ox}', f'oy={oy}', 'epsmode=lcurve', 'epsmin=1', 'epsmax=1000',
            'neps=13', 'niter=300', 'vref=1500', f'epsout={eo}', f'lcurveout={lo}',
            cpn, out=out)
    check('raytomo R6 epsmode=lcurve runs', p.returncode == 0, p.stderr[-300:])
    if p.returncode == 0:
        eps = float(read_output(eo).reshape(-1)[0])
        lc = read_output(lo).reshape(13, 2)                   # (sweep, [misfit, rough])
        check('raytomo R6 the corner weight lies strictly inside the sweep',
              1.0 < eps < 1000.0, f'eps {eps}')
        check('raytomo R6 the L-curve has misfit rising and roughness falling',
              np.all(np.diff(lc[:, 0]) >= -1e-6) and np.all(np.diff(lc[:, 1]) <= 1e-6),
              repr(lc))
        got = read_output(out).reshape(-1)
        pt = (vt.ravel() / 1500.0 - 1.0)[hit]
        pg = (got / 1500.0 - 1.0)[hit]
        check('raytomo R6 the corner map correlates above 0.8',
              np.corrcoef(pt, pg)[0, 1] > 0.8, f'{np.corrcoef(pt, pg)[0, 1]:.3f}')
    ## coverage mode and the median reference
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'dx={dx}', f'dy={dy}',
            f'ox={ox}', f'oy={oy}', 'epsmode=coverage', 'rdamp=20', 'vref=median',
            f'epsout={eo}', cp, out=out)
    check('raytomo R6 epsmode=coverage runs', p.returncode == 0, p.stderr[-200:])
    if p.returncode == 0:
        eps = read_output(eo).reshape(-1)
        want0 = 20.0 / np.sqrt(len(c) / len(c))
        want1 = 20.0 / np.sqrt(3.0 / len(c))
        check('raytomo R6 coverage scales the weight by the picked fraction',
              np.isclose(eps[0], want0) and (eps[1] == 0.0 or np.isclose(eps[1], want1)),
              repr(eps))

    ## the first review's 3.3: a slowness at or below zero is set to the
    ## reference, said on stderr and marked in hitsout= as -(1 + rays).
    ## two cells: ray b, 400 m inside cell 0 alone at 1000 m/s, fixes
    ## s0 = 1/1000; ray a, 500 m in each at 3000 m/s, then needs
    ## s1 = (1000/3000 - 0.5)/500 < 0 under the default rdamp=0
    xa, ya = np.array([0.0, 50.0]), np.array([50.0, 50.0])
    xb, yb = np.array([1000.0, 450.0]), np.array([50.0, 50.0])
    cp, pp = rt_write(work, 'clamp', xa, ya, xb, yb, np.array([[3000.0], [1000.0]]),
                      fo=2.5)
    ho = work / 'rt_clamp_hits.rsf'
    p = run(build, 'raytomo', f'pairs={pp}', 'nx=2', 'ny=1', 'dx=500', 'dy=100',
            'ox=0', 'oy=0', 'epsmode=fixed', 'minrays=1', f'hitsout={ho}', cp,
            out=out)
    check('raytomo 3.3 runs on a model that goes negative', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        check('raytomo 3.3 a clamped cell is said on stderr, with its count and frequency',
              '1 cell at 2.5 Hz' in p.stderr, p.stderr[-300:])
        hits = read_output(ho).reshape(-1)
        check('raytomo 3.3 hitsout= marks the clamped cell as -(1 + rays)',
              np.array_equal(hits, [2.0, -2.0]), repr(hits))
        check('raytomo 3.3 the clamped cell holds the reference velocity',
              np.isclose(read_output(out).reshape(-1)[1], 2000.0), repr(read_output(out)))
    ## the default L-curve sweep brackets the flagship's 1e2 to 1e7 (tomography
    ## D7): six stations over 2 km, 15 rays, 24 by 24 cells, a 10 percent bump
    ## and 1 percent traveltime noise, whose corner lies above 1e3, past the
    ## old default sweep's end
    rng = np.random.default_rng(7)
    xy = rng.random((6, 2)) * 2000.0
    ia, ib = np.triu_indices(6, 1)
    xa, ya, xb, yb = xy[ia, 0], xy[ia, 1], xy[ib, 0], xy[ib, 1]
    nx = ny = 24
    dx = (xy[:, 0].max() - xy[:, 0].min()) / (nx - 2)
    dy = (xy[:, 1].max() - xy[:, 1].min()) / (ny - 2)
    ox, oy = xy[:, 0].min() - dx, xy[:, 1].min() - dy
    X, Y = np.meshgrid(ox + dx * (np.arange(nx) + 0.5), oy + dy * (np.arange(ny) + 0.5))
    vt = 1500.0 * (1.0 + 0.1 * np.exp(-((X - 1000.0) ** 2 + (Y - 1000.0) ** 2) / (2 * 500.0 ** 2)))
    G = rt.ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)
    tt = rt_dense(G, len(xa), nx * ny) @ (1.0 / vt).ravel()
    tt = tt * (1.0 + 0.01 * rng.standard_normal(len(tt)))
    cp, pp = rt_write(work, 'lcdef', xa, ya, xb, yb, (np.hypot(xb - xa, yb - ya) / tt)[:, None])
    p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', 'epsmode=lcurve',
            f'epsout={eo}', cp, out=out)
    check('raytomo 3.3 epsmode=lcurve runs on its default sweep', p.returncode == 0,
          p.stderr[-300:])
    if p.returncode == 0:
        eps = float(read_output(eo).reshape(-1)[0])
        check('raytomo 3.3 the default sweep reaches a corner above 1e3, inside 1e2 to 1e7',
              1e3 < eps < 1e7, f'eps {eps}')
        ## tomography D6, ruled 2026-09-26 (ruling 20): with no epsmode= the
        ## weight is the same corner, not rdamp=0
        p = run(build, 'raytomo', f'pairs={pp}', f'nx={nx}', f'ny={ny}', f'epsout={eo}',
                cp, out=out)
        got = float(read_output(eo).reshape(-1)[0]) if p.returncode == 0 else None
        check('raytomo 20 the default epsmode is lcurve', got == eps,
              f'{p.stderr[-200:]} eps {got} against {eps}')


## ---- pairasym, srclocate, backproject -------------------------------
## docs/specs/source-location-v1.md sect. 4, S1 to S6: the asymmetry of
## one-sided and symmetric arrivals against a numpy evaluation of sect.
## 3 written from the spec, the gates, exact recovery of a point source,
## the cost map against a brute force, and the back-projection's peak
## and maps.

def sl_window(nfft, dt, flo, fhi, eps):
    '''sect. 3 item 1: one on the band, raised-cosine flanks eps of each corner wide.'''
    f = np.fft.rfftfreq(nfft, dt)
    w = np.zeros_like(f)
    a, b = flo * (1 - eps), fhi * (1 + eps)
    w[(f >= flo) & (f <= fhi)] = 1.0
    m = (f >= a) & (f < flo)
    w[m] = 0.5 * (1 - np.cos(np.pi * (f[m] - a) / (flo - a)))
    m = (f > fhi) & (f <= b)
    w[m] = 0.5 * (1 + np.cos(np.pi * (f[m] - fhi) / (b - fhi)))
    return w


def sl_band_env(c, dt, flo, fhi, eps):
    '''sect. 3 items 1 and 2 for one trace: the band-passed trace and its envelope.'''
    n1 = len(c)
    nf = 1 << int(np.ceil(np.log2(2 * n1)))
    u  = np.fft.irfft(np.fft.rfft(c, nf) * sl_window(nf, dt, flo, fhi, eps), nf)[:n1]
    U  = np.fft.fft(u, nf)
    U[1:nf // 2] *= 2.0
    U[nf // 2 + 1:] = 0.0
    return u, np.abs(np.fft.ifft(U))[:n1]


def sl_windows(d, o1, dt, n1, vlo, vhi, edge=1e-9):
    '''sect. 3 item 3: the samples of the causal and of the acausal window,
    mirrors about c = m/2, in whole numbers: twice a sample's distance from
    the centre is 2 l - m.'''
    m      = int(np.rint(-2.0 * o1 / dt))
    lo, hi = 2.0 * (d / (vhi * dt) - edge), 2.0 * (d / (vlo * dt) + edge)
    wp     = [l for l in range(n1) if lo <= 2 * l - m <= hi]
    wn     = [l for l in range(n1) if lo <= m - 2 * l <= hi]
    return np.array(wp, dtype=int), np.array(wn, dtype=int)


def sl_asym_ref(vol, xy, o1, dt, flo, fhi, vlo, vhi, eps=0.1, guard=2.0, nnoise=10,
                dmin=0.0, dmax=np.inf):
    '''sect. 3 items 1 to 4, one pair at a time, straight from the spec.'''
    n1  = vol.shape[2]
    lag = o1 + dt * np.arange(n1)
    rows = []
    for m in range(len(xy)):
        for r in range(m + 1, len(xy)):
            d = float(np.hypot(xy[r, 0] - xy[m, 0], xy[r, 1] - xy[m, 1]))
            if d <= 0 or d < dmin or d > dmax:
                continue
            u, e = sl_band_env(vol[m, r].astype('=f8'), dt, flo, fhi, eps)
            wp, wn = sl_windows(d, o1, dt, n1, vlo, vhi)
            idx = np.union1d(wp, wn)
            if idx.size == 0 or len(wp) != len(wn):
                continue
            ep, en = float((e[wp] ** 2).sum()), float((e[wn] ** 2).sum())
            a   = (ep - en) / (ep + en) if ep + en > 0 else 0.0
            pk  = idx[int(np.argmax(e[idx]))]
            far = np.abs(lag) > d / vlo + guard
            snr = e[pk] / np.sqrt(np.mean(u[far] ** 2)) if far.sum() >= nnoise else 0.0
            rows.append([m, r, d, a, lag[pk], d / max(abs(lag[pk]), dt), snr, ep, en])
    return np.array(rows)


def sl_wavelet(n1, o1, dt, tau, f0=2.0, width=0.35):
    '''a Gaussian-windowed cosine at lag tau, centred on f0, inside a 1 to 4 Hz band.'''
    t = o1 + dt * np.arange(n1) - tau
    return np.exp(-0.5 * (t / width) ** 2) * np.cos(2 * np.pi * f0 * t)


def sl_volume(work, tag, vol, o1, dt, names=None):
    '''vol is [master, receiver, lag] or [block, master, receiver, lag].'''
    v  = vol if vol.ndim == 4 else vol[None]
    nb, n3, n2, n1 = v.shape
    p  = work / f'sl_{tag}.rsf'
    axes = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(n2, 1.0, 0.0, 'Receiver', None),
            rsf.Axis(n3, 1.0, 0.0, 'Master', None)]
    if nb > 1:
        axes.append(rsf.Axis(nb, 1.0, 0.0, 'Block', None))
    keys = {'xcorr_blocks': names} if names else None
    with rsf.create(p, axes=axes, data_format='native_float', keys=keys) as w:
        w.array[:] = v.reshape(w.array.shape).astype('=f4')
    return p


def sl_recs(work, tag, xy):
    p = work / f'sl_{tag}_recs.rsf'
    write_input(p, xy.astype('=f4'), [rsf.Axis(2, 1.0, 0.0, None, None),
                                     rsf.Axis(len(xy), 1.0, 0.0, 'Receiver', None)])
    return p


def stale_blocks(build, work, tag, vol, tool, *args, out=None):
    '''
    Issue #368: vol, a volume of one block, put as the blocks ZZ and RR
    of a named volume and windowed on axis 4 to RR, as gbwindow leaves
    it: two names over one block. The tool must refuse it in one line
    naming the file and both counts, for the default block and for
    block=RR.
    '''
    f   = rsf.RsfFile(vol)
    v   = np.array(f.array)
    two = work / f'{tag}_stale2.rsf'
    with rsf.create(two, axes=list(f.axes[:3]) + [rsf.Axis(2, 1.0, 0.0, 'Block', None)],
                    data_format='native_float', keys={'xcorr_blocks': 'ZZ,RR'}) as w:
        w.array[:] = np.stack([v, v]).reshape(w.array.shape)
    one = work / f'{tag}_stale1.rsf'
    pw  = run(build, 'window', 'n4=1', 'f4=1', two, out=one)
    msg = f'{one} names 2 blocks in xcorr_blocks= but holds 1 (n4=1)'
    for blk in ([], ['block=RR']):
        p     = run(build, tool, *args, *blk, one, out=out)
        lines = p.stderr.strip().splitlines()
        which = blk[0] if blk else 'the default block'
        check(f'{tool} refuses a window of axis 4 that kept every name ({which}, issue #368)',
              pw.returncode == 0 and p.returncode == 1 and len(lines) == 1 and
              lines[0].startswith(f'{tool}: {msg}') and 'window of axis 4' in lines[0],
              pw.stderr + p.stderr)


def lone_block(build, work, tag, vol, tool, *args):
    '''
    Issue #270: vol, a volume of one block with no list, put as the one
    block self, as gbxcorr names the block of one component. The tool
    must read it with no block=, in the bytes block=self and block=0
    give, and still refuse block=ZZ when it is given. The same block
    twice under the names NN and EE, several blocks and no ZZ, must be
    refused with no block= in one line that ends with the values to
    give.
    '''
    f   = rsf.RsfFile(vol)
    v   = np.array(f.array)
    one = work / f'{tag}_self.rsf'
    with rsf.create(one, axes=list(f.axes[:3]), data_format='native_float',
                    keys={'xcorr_blocks': 'self'}) as w:
        w.array[:] = v.reshape(w.array.shape)
    outs = {}
    for blk in ('', 'block=self', 'block=0'):
        outs[blk] = work / f'{tag}_self_{len(outs)}.rsf'
        p = run(build, tool, *args, *blk.split(), one, out=outs[blk])
        check(f'{tool} reads a volume whose only block is self with {blk or "no block="} '
              '(issue #270)', p.returncode == 0, p.stderr[-300:])
    check(f'{tool} the only block with no block=, by name and by index: the same bytes',
          all(o.exists() for o in outs.values()) and
          len({read_output(o).tobytes() for o in outs.values()}) == 1)
    zz = work / f'{tag}_self_refused.rsf'
    p  = run(build, tool, *args, 'block=ZZ', one, out=zz)
    check(f'{tool} refuses block=ZZ, given, where the only block is self, as before',
          p.returncode == 1 and 'block=ZZ is not among' in p.stderr, p.stderr[-300:])
    two = work / f'{tag}_nn_ee.rsf'
    with rsf.create(two, axes=list(f.axes[:3]) + [rsf.Axis(2, 1.0, 0.0, 'Block', None)],
                    data_format='native_float', keys={'xcorr_blocks': 'NN,EE'}) as w:
        w.array[:] = np.stack([v, v]).reshape(w.array.shape)
    p     = run(build, tool, *args, two, out=zz)
    lines = p.stderr.strip().splitlines()
    check(f'{tool} refuses several blocks and no ZZ with no block=, and ends with the values '
          'to give (issue #270)',
          p.returncode == 1 and len(lines) == 1 and lines[0].startswith(f'{tool}: ') and
          lines[0].endswith('the default ZZ is not among NN,EE: give block= one of those '
                            'names, or an index from 0 to 1'), p.stderr[-300:])


def transverse_block(build, work, tag, vol, tool, *args, side=None, tname='TZ'):
    '''
    Issue #69 (surface-wave D6): vol, a volume of one block, put as the
    blocks ZZ and tname (TZ) of a rotated volume. A block of one T
    index turns sign with the transverse, so the tool reads
    xcorr_transverse= for it: clockwise, as xcorr
    writes it, reads the block as it is; a volume without the key reads
    the same bytes, with one line on stderr, and so does one whose key
    names neither handedness; counterclockwise reads the block negated,
    the bytes the negated block gives under clockwise, and says so in
    one line. ZZ reads as before, with nothing said. side names a second
    output, written and compared with the first (ftan's phaseout=, where
    the sign shows).
    '''
    f  = rsf.RsfFile(vol)
    v  = np.array(f.array)
    ax = list(f.axes[:3]) + [rsf.Axis(2, 1.0, 0.0, 'Block', None)]
    vols = {}
    for key, data, val in (('none', v, None), ('cw', v, 'clockwise'),
                           ('ccw', v, 'counterclockwise'), ('neg', -v, 'clockwise'),
                           ('odd', v, 'sideways')):
        keys = {'xcorr_blocks': f'ZZ,{tname}', 'xcorr_rotate': 1}
        if val is not None:
            keys['xcorr_transverse'] = val
        vols[key] = work / f'{tag}_tz_{key}.rsf'
        with rsf.create(vols[key], axes=ax, data_format='native_float', keys=keys) as w:
            w.array[:] = np.stack([v, data]).reshape(w.array.shape)

    def go(key, blk):
        out  = work / f'{tag}_tz_{key}_{blk}.rsf'
        aux  = work / f'{tag}_tz_{key}_{blk}_side.rsf'
        more = [f'{side}={aux}'] if side else []
        out.unlink(missing_ok=True)
        p    = run(build, tool, *args, f'block={blk}', *more, vols[key], out=out)
        got  = None
        if p.returncode == 0:
            got = read_output(out).tobytes() + (read_output(aux).tobytes() if side else b'')
        return p, got

    def lines(p, head):
        return [ln for ln in p.stderr.splitlines() if ln.startswith(head)]

    absent = f'{tool}: {vols["none"]} has no xcorr_transverse=, so block {tname}, whose sign turns with T,'
    odd    = (f'{tool}: {vols["odd"]} says xcorr_transverse=sideways, neither clockwise nor '
              f'counterclockwise, so block {tname}, whose sign turns with T, is read with T clockwise from R, '
              'as xcorr writes it')
    ccw    = (f'{tool}: {vols["ccw"]} takes T counterclockwise from R '
              f'(xcorr_transverse=counterclockwise), so block {tname}, whose sign turns with T, is read '
              'negated, as T clockwise from R gives it')
    pz, zz = go('none', 'ZZ')
    pn, tn = go('none', tname)
    pc, tc = go('cw', tname)
    pa, ta = go('ccw', tname)
    pg, tg = go('neg', tname)
    po, to = go('odd', tname)
    check(f'{tool} reads block ZZ of a volume without xcorr_transverse= and says nothing of T '
          '(issue #69)', pz.returncode == 0 and 'xcorr_transverse' not in pz.stderr,
          pz.stderr[-300:])
    got = lines(pn, f'{tool}: ')
    got = [ln for ln in got if 'xcorr_transverse' in ln]
    check(f'{tool} reads block {tname} of a volume without xcorr_transverse= as clockwise, in the '
          'bytes of the same samples as ZZ, with one line on stderr (issue #69)',
          pn.returncode == 0 and tn == zz and len(got) == 1 and got[0].startswith(absent) and
          got[0].endswith('a volume xcorr rotated before 2026-11-17 has T counterclockwise, which '
                          'xcorr_transverse=counterclockwise in its header says'), pn.stderr[-400:])
    check(f'{tool} reads block {tname} under xcorr_transverse=clockwise as it is, with nothing said '
          '(issue #69)', pc.returncode == 0 and tc == zz and 'xcorr_transverse' not in pc.stderr,
          pc.stderr[-300:])
    check(f'{tool} reads block {tname} under xcorr_transverse=counterclockwise negated, in one line: '
          'the bytes of the negated block under clockwise, not those of the block as it is '
          '(issue #69)',
          pa.returncode == 0 and pg.returncode == 0 and ta == tg and ta != tc and
          lines(pa, f'{tool}: {vols["ccw"]}') == [ccw] and 'xcorr_transverse' not in pg.stderr,
          pa.stderr[-300:] + pg.stderr[-300:])
    check(f'{tool} reads block {tname} under an xcorr_transverse= that names neither handedness as '
          'clockwise, in the bytes it gave, with one line naming the value (issue #69)',
          po.returncode == 0 and to == zz and lines(po, f'{tool}: {vols["odd"]}') == [odd],
          po.stderr[-300:])


def transverse_even(build, work, tag, tool, *args, blocks, side=None):
    '''
    Issue #69, the blocks that do not turn with T: ZZ and RR hold no T
    index and TT two, so under xcorr_transverse=counterclockwise, as
    with the key clockwise or absent, each is read as it is, in the same
    bytes and with nothing said of T. Those are not the bytes the
    negated block gives, so a tool that turned the sign of one of them
    fails here (the review of 2026-12-13 found that transverse_block
    alone would not see it). blocks maps each name to the volume of one
    block it holds and the arguments it reads with (pickdisp's kernel=);
    the rotated volume holds them all, in that order. side names a
    second output, compared as well.
    '''
    names = list(blocks)
    datas = [np.array(rsf.RsfFile(vol).array) for vol, _ in blocks.values()]
    first = rsf.RsfFile(blocks[names[0]][0])
    ax    = list(first.axes[:3]) + [rsf.Axis(len(names), 1.0, 0.0, 'Block', None)]
    vols  = {}
    for key, sgn, val in (('none', 1, None), ('cw', 1, 'clockwise'),
                          ('ccw', 1, 'counterclockwise'), ('neg', -1, 'clockwise')):
        keys = {'xcorr_blocks': ','.join(names), 'xcorr_rotate': 1}
        if val is not None:
            keys['xcorr_transverse'] = val
        vols[key] = work / f'{tag}_even_{key}.rsf'
        with rsf.create(vols[key], axes=ax, data_format='native_float', keys=keys) as w:
            w.array[:] = (sgn * np.stack(datas)).reshape(w.array.shape)
    for blk, (_, more) in blocks.items():
        got = {}
        for key, vol in vols.items():
            out = work / f'{tag}_even_{key}_{blk}.rsf'
            aux = work / f'{tag}_even_{key}_{blk}_side.rsf'
            out.unlink(missing_ok=True)
            p   = run(build, tool, *args, *more, f'block={blk}',
                      *([f'{side}={aux}'] if side else []), vol, out=out)
            got[key] = (p, None if p.returncode != 0 else
                        read_output(out).tobytes() + (read_output(aux).tobytes() if side else b''))
        ran  = all(p.returncode == 0 for p, _ in got.values())
        said = ''.join(p.stderr for p, _ in got.values())
        check(f'{tool} reads block {blk} under xcorr_transverse=counterclockwise, and with no key, '
              'as under clockwise: the same bytes, with nothing said of T (issue #69)',
              ran and got['ccw'][1] == got['cw'][1] == got['none'][1]
              and 'xcorr_transverse' not in said, said[-400:])
        check(f'{tool} reads block {blk} negated in other bytes, so a sign turned on it would show '
              '(issue #69)', ran and got['neg'][1] != got['cw'][1], said[-400:])


def sl_line_volume(o1, dt, n1, xy, v0, sides, noise=0.0, seed=7):
    '''every pair's wavelet at +d/v0 (sides='+'), or at both +-d/v0 (sides='+-'),
    the station swap filled as the time reverse.'''
    n   = len(xy)
    vol = np.zeros((n, n, n1))
    rng = np.random.default_rng(seed)
    for m in range(n):
        for r in range(m + 1, n):
            d = float(np.hypot(*(xy[r] - xy[m])))
            w = sl_wavelet(n1, o1, dt, d / v0)
            if sides == '+-':
                w = w + sl_wavelet(n1, o1, dt, -d / v0)
            w = w + noise * rng.standard_normal(n1)
            vol[m, r] = w
            vol[r, m] = w[::-1]
    return vol


def test_pairasym(build, work):
    o1, dt, n1 = -20.0, 0.01, 4001
    xy   = np.array([[0.0, 0.0], [1000.0, 0.0], [2500.0, 0.0]])
    rp   = sl_recs(work, 'line', xy)
    band = ['flo=1', 'fhi=4', 'vlo=500', 'vhi=2000']

    ## S1, one-sided arrivals at +d/800: the table against the spec, and
    ## the peak where the wavelet is
    vol = sl_line_volume(o1, dt, n1, xy, 800.0, '+', noise=1e-3)
    vp  = sl_volume(work, 's1', vol, o1, dt)
    out = work / 'sl_s1_tab.rsf'
    p   = run(build, 'pairasym', f'recs={rp}', *band, vp, out=out)
    check('pairasym S1 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(out).reshape(-1, 9)
    ref = sl_asym_ref(vol.astype('=f4'), xy, o1, dt, 1.0, 4.0, 500.0, 2000.0)
    check('pairasym S1 keeps the three pairs in (master, receiver) order',
          got.shape == (3, 9) and np.array_equal(got[:, :2], [[0, 1], [0, 2], [1, 2]]),
          f'{got[:, :2]}')
    check('pairasym S1 the table equals the numpy evaluation of sect. 3',
          got.shape == ref.shape and np.allclose(got, ref, rtol=1e-5, atol=1e-6),
          f'{np.abs(got - ref).max(axis=0) if got.shape == ref.shape else got.shape}')
    d = got[:, 2]
    check('pairasym S1 one-sided pairs have an asymmetry above 0.99',
          bool(np.all(got[:, 3] > 0.99)), f'{got[:, 3]}')
    check('pairasym S1 the peak lag is within one sample of d/800',
          bool(np.all(np.abs(got[:, 4] - d / 800.0) <= dt + 1e-6)), f'{got[:, 4]} against {d / 800}')
    check('pairasym S1 the apparent velocity is 800 within a sample',
          bool(np.all(np.abs(got[:, 5] - 800.0) <= 800.0 * dt / (d / 800.0 - dt) + 1e-3)),
          f'{got[:, 5]}')

    ## S2, symmetric arrivals: no asymmetry
    vol2 = sl_line_volume(o1, dt, n1, xy, 800.0, '+-')
    vp2  = sl_volume(work, 's2', vol2, o1, dt)
    out2 = work / 'sl_s2_tab.rsf'
    p    = run(build, 'pairasym', f'recs={rp}', *band, vp2, out=out2)
    a2   = read_output(out2).reshape(-1, 9)[:, 3] if p.returncode == 0 else None
    check('pairasym S2 symmetric arrivals give an asymmetry within 1e-3 of zero',
          a2 is not None and bool(np.all(np.abs(a2) < 1e-3)), f'{p.stderr} {a2}')

    ## S3, the gates: dmax= keeps the shortest pair only
    p = run(build, 'pairasym', f'recs={rp}', *band, 'dmax=1200', vp, out=out2)
    g = read_output(out2).reshape(-1, 9) if p.returncode == 0 else None
    check('pairasym S3 dmax= keeps the pair at 1000 m only',
          g is not None and g.shape == (1, 9) and g[0, 2] == 1000.0, f'{p.stderr} {g}')
    ## a window wholly beyond a short volume drops its pair and says so;
    ## no noise samples left give a ratio of zero
    o1s, n1s = -1.0, 201
    vols = sl_line_volume(o1s, dt, n1s, xy, 2000.0, '+')
    vps  = sl_volume(work, 's3', vols, o1s, dt)
    p = run(build, 'pairasym', f'recs={rp}', 'flo=1', 'fhi=4', 'vlo=500', 'vhi=1200', vps,
            out=out2)
    g = read_output(out2).reshape(-1, 9) if p.returncode == 0 else None
    ## at vhi=1200 the windows of the pairs at 1500 and 2500 m open after
    ## the volume's last lag of 1 s; the pair at 1000 m opens at 0.83 s
    check('pairasym S3 a window beyond the volume drops its pair and stderr counts it',
          g is not None and g.shape[0] == 1 and g[0, 2] == 1000.0
          and '2 pair(s) whose window holds no lag' in p.stderr,
          f'{p.stderr} {g}')
    check('pairasym S3 fewer than nnoise= noise samples give a ratio of zero',
          g is not None and bool(np.all(g[:, 6] == 0.0)), f'{g}')
    ## block= by name and by index read the same block
    vb  = np.stack([np.zeros_like(vol), vol])
    vpb = sl_volume(work, 's3b', vb, o1, dt, names='ZZ,RR')
    o_a, o_b = work / 'sl_s3_a.rsf', work / 'sl_s3_b.rsf'
    pa = run(build, 'pairasym', f'recs={rp}', *band, 'block=RR', vpb, out=o_a)
    pb = run(build, 'pairasym', f'recs={rp}', *band, 'block=1', vpb, out=o_b)
    check('pairasym S3 block= by name and by index read the same block',
          pa.returncode == 0 and pb.returncode == 0
          and np.array_equal(read_output(o_a), read_output(o_b))
          and np.allclose(read_output(o_a).reshape(-1, 9), got, rtol=1e-6),
          pa.stderr + pb.stderr)
    stale_blocks(build, work, 'sl_s3', vp, 'pairasym', f'recs={rp}', *band, out=out2)
    lone_block(build, work, 'sl_s3', vp, 'pairasym', f'recs={rp}', *band)
    ## a volume whose masters are not every station refuses
    vpm = sl_volume(work, 's3m', vol[:2], o1, dt)
    p = run(build, 'pairasym', f'recs={rp}', *band, vpm, out=out2)
    check('pairasym S3 refuses a volume whose masters are not every station',
          p.returncode != 0 and 'every station must be a master' in p.stderr, p.stderr)

    ## S9, the two windows are mirrors: stations 400 m apart, a lag step
    ## of 0.05 s, so every edge d/vlo and d/vhi is on a sample, and traces
    ## that are exactly even about zero lag, on a sample and half-way
    ## between two
    xy9 = np.array([[0.0, 0.0], [400.0, 0.0], [800.0, 0.0], [1200.0, 0.0]])
    rp9 = sl_recs(work, 's9', xy9)
    rng = np.random.default_rng(9)
    for tag, o9, n9 in (('on a sample', -10.0, 401), ('half-way between two samples', -10.025, 402)):
        vol9 = np.zeros((4, 4, n9))
        for m in range(4):
            for r in range(m + 1, 4):
                w = rng.standard_normal(n9)
                vol9[m, r] = (w + w[::-1]).astype('=f4')
                vol9[r, m] = vol9[m, r][::-1]
        vp9 = sl_volume(work, f's9_{n9}', vol9, o9, 0.05)
        p   = run(build, 'pairasym', f'recs={rp9}', *band, vp9, out=out2)
        g   = read_output(out2).reshape(-1, 9) if p.returncode == 0 else None
        check(f'pairasym S9 an even trace has E+ equal to E- and no asymmetry, zero lag {tag}',
              g is not None and g.shape[0] == 6 and np.array_equal(g[:, 7], g[:, 8])
              and bool(np.all(np.abs(g[:, 3]) < 1e-12)), f'{p.stderr} {g}')
        ref9 = sl_asym_ref(vol9, xy9, o9, 0.05, 1.0, 4.0, 500.0, 2000.0)
        check(f'pairasym S9 the table equals the numpy evaluation with both edge samples, zero lag {tag}',
              g is not None and g.shape == ref9.shape and np.allclose(g, ref9, rtol=1e-5, atol=1e-6),
              f'{np.abs(g - ref9).max(axis=0) if g is not None and g.shape == ref9.shape else g}')
    ## the windows hold the edge samples on both sides: 0.2 to 0.8 s at
    ## 400 m is the 13 samples 4 to 16 from zero lag
    wp, wn = sl_windows(400.0, -10.0, 0.05, 401, 500.0, 2000.0)
    check('pairasym S9 the reference windows at 400 m are samples 4 to 16 from zero lag on both sides',
          np.array_equal(wp, 200 + np.arange(4, 17)) and np.array_equal(wn, 200 - np.arange(16, 3, -1)),
          f'{wp} {wn}')

    ## S10, a lag axis cut shorter on one side: symmetric arrivals at
    ## +-d/800 on pairs of 600, 1900 and 2500 m. with the lags below
    ## -1.5 s or above 1.5 s cut away, the windows of the two long pairs
    ## no longer hold the same lags and the pairs are dropped and
    ## counted; cut alike on both sides, every pair is measured
    xy10 = np.array([[0.0, 0.0], [600.0, 0.0], [2500.0, 0.0]])
    rp10 = sl_recs(work, 's10', xy10)
    v10  = sl_line_volume(o1, dt, n1, xy10, 800.0, '+-', noise=1e-3)
    said = '2 pair(s) whose two windows do not hold the same lags of the volume dropped'
    for tag, a, b in (('below -1.5 s', 1850, n1), ('above 1.5 s', 0, 2151)):
        vpc = sl_volume(work, f's10_{a}', v10[:, :, a:b], o1 + a * dt, dt)
        p   = run(build, 'pairasym', f'recs={rp10}', *band, vpc, out=out2)
        g   = read_output(out2).reshape(-1, 9) if p.returncode == 0 else None
        check(f'pairasym S10 lags {tag} cut away: the pair at 600 m alone is measured, with no asymmetry',
              g is not None and g.shape[0] == 1 and g[0, 2] == 600.0 and abs(g[0, 3]) < 1e-3,
              f'{p.stderr} {g}')
        check(f'pairasym S10 lags {tag} cut away: stderr counts the two pairs dropped',
              said in p.stderr, p.stderr)
        ref = sl_asym_ref(v10[:, :, a:b].astype('=f4'), xy10, o1 + a * dt, dt, 1.0, 4.0, 500.0, 2000.0)
        check(f'pairasym S10 lags {tag} cut away: the table equals the numpy evaluation of sect. 3',
              g is not None and g.shape == ref.shape and np.allclose(g, ref, rtol=1e-5, atol=1e-6),
              f'{g} against {ref}')
    vpc = sl_volume(work, 's10_alike', v10[:, :, 1850:2151], -1.5, dt)
    p   = run(build, 'pairasym', f'recs={rp10}', *band, vpc, out=out2)
    g   = read_output(out2).reshape(-1, 9) if p.returncode == 0 else None
    ref = sl_asym_ref(v10[:, :, 1850:2151].astype('=f4'), xy10, -1.5, dt, 1.0, 4.0, 500.0, 2000.0)
    check('pairasym S10 cut alike on both sides, every pair is measured and none is counted as dropped',
          g is not None and g.shape == (3, 9) and ref.shape == (3, 9) and 'dropped' not in p.stderr
          and np.allclose(g, ref, rtol=1e-5, atol=1e-6), f'{p.stderr} {g}')

    ## S22, double through (issue #195): the volume of S1, whose values
    ## float32 cannot hold, written as native_double, gives a double
    ## table equal to the numpy evaluation in float64; recs= is a table
    ## of the stations and does not decide the type
    vax = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(3, 1.0, 0.0, 'Receiver', None),
           rsf.Axis(3, 1.0, 0.0, 'Master', None)]
    vpd = work / 'sl_s22_vol.rsf'
    write_double(vpd, vol, vax)
    o22 = work / 'sl_s22_tab.rsf'
    p   = run(build, 'pairasym', f'recs={rp}', *band, vpd, out=o22)
    g   = read_output(o22).reshape(-1, 9) if p.returncode == 0 else None
    ref = sl_asym_ref(vol, xy, o1, dt, 1.0, 4.0, 500.0, 2000.0)
    check('pairasym S22 the volume holds values float32 cannot', bool(np.all(vol[0, 1] != vol[0, 1].astype('=f4'))))
    check('pairasym S22 a double volume writes native_double',
          p.returncode == 0 and out_format(o22) == 'native_double', p.stderr + (out_format(o22) if o22.exists() else ''))
    check('pairasym S22 the double table equals the numpy evaluation of sect. 3 in float64 to 1e-12',
          g is not None and g.shape == ref.shape and np.allclose(g, ref, rtol=1e-12, atol=0),
          f'{np.abs(g - ref).max(axis=0) if g is not None and g.shape == ref.shape else g}')
    rpd = work / 'sl_s22_recs.rsf'
    write_double(rpd, xy, [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(3, 1.0, 0.0, 'Receiver', None)])
    p   = run(build, 'pairasym', f'recs={rpd}', *band, vp, out=o22)
    check('pairasym S22 [control] a float volume with a double recs= writes native_float, the S1 table to the bit',
          p.returncode == 0 and out_format(o22) == 'native_float'
          and np.array_equal(read_output(o22).reshape(-1, 9), got), p.stderr)


def sl_stations(seed, n, span):
    rng = np.random.default_rng(seed)
    return np.round(rng.uniform(0.0, span, size=(n, 2)), 1)


def sl_grid(xy, dx, margin):
    gx = np.arange(xy[:, 0].min() - margin, xy[:, 0].max() + margin, dx)
    gy = np.arange(xy[:, 1].min() - margin, xy[:, 1].max() + margin, dx)
    return gx, gy


def sl_table(work, tag, xy, tpk, asym, snr=10.0):
    im, ir = np.triu_indices(len(xy), 1)
    d   = np.hypot(xy[ir, 0] - xy[im, 0], xy[ir, 1] - xy[im, 1])
    tab = np.column_stack([im, ir, d, asym, tpk, d / np.maximum(np.abs(tpk), 0.01),
                           np.full(len(im), snr), np.ones(len(im)), np.ones(len(im))])
    p = work / f'sl_{tag}_tab.rsf'
    write_input(p, tab.astype('=f4'), [rsf.Axis(9, 1.0, 0.0, None, None),
                                      rsf.Axis(len(im), 1.0, 0.0, 'Pair', None)])
    return p, im, ir


def test_srclocate(build, work):
    xy   = sl_stations(11, 12, 10000.0)
    rp   = sl_recs(work, 'box', xy)
    gx, gy = sl_grid(xy, 500.0, 1000.0)
    sx, sy = gx[7], gy[12]
    v0   = 1200.0
    im, ir = np.triu_indices(len(xy), 1)
    tau  = (np.hypot(sx - xy[im, 0], sy - xy[im, 1]) - np.hypot(sx - xy[ir, 0], sy - xy[ir, 1])) / v0
    tau  = tau.astype('=f4').astype('=f8')
    scan = ['dx=500', 'margin=1000', 'vmin=400', 'vmax=2000']

    ## S4, exact recovery: the source's node, its velocity, residual zero
    tp, _, _ = sl_table(work, 's4', xy, tau, 0.9 * np.where(tau >= 0, 1.0, -1.0))
    best, cost = work / 'sl_s4_best.rsf', work / 'sl_s4_cost.rsf'
    p = run(build, 'srclocate', f'recs={rp}', *scan, f'bestout={best}', tp, cost)
    check('srclocate S4 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    b = read_output(best).reshape(-1)
    check('srclocate S4 the best node is the source and the velocity its own',
          abs(b[0] - sx) < 1e-3 and abs(b[1] - sy) < 1e-3 and b[2] == v0 and b[3] == 1.0,
          f'{b} against ({sx}, {sy}) {v0}')
    check('srclocate S4 the residual is zero to float32 rounding, the diffuse one is not',
          b[4] < 1e-5 and b[5] > 1e-2, f'{b}')
    c = read_output(cost).reshape(len(gy), len(gx))
    check('srclocate S4 the cost map has its minimum at the source',
          np.unravel_index(int(np.argmin(c)), c.shape) == (12, 7), f'{np.argmin(c)}')
    ## the opposite convention: negated lags under sign=-1 and sign=both
    tn, _, _ = sl_table(work, 's4n', xy, -tau, -0.9 * np.where(tau >= 0, 1.0, -1.0))
    for s in ('-1', 'both'):
        p = run(build, 'srclocate', f'recs={rp}', *scan, f'sign={s}', f'bestout={best}', tn, cost)
        b = read_output(best).reshape(-1) if p.returncode == 0 else None
        check(f'srclocate S4 sign={s} finds the source with sign -1',
              b is not None and abs(b[0] - sx) < 1e-3 and abs(b[1] - sy) < 1e-3
              and b[2] == v0 and b[3] == -1.0, f'{p.stderr} {b}')

    ## S5, the cost map against a brute force on noisy lags, and the
    ## subset nsub= draws with seed=
    rng = np.random.default_rng(5)
    tnz = (tau + 0.05 * rng.standard_normal(len(tau))).astype('=f4').astype('=f8')
    asy = np.where(rng.uniform(size=len(tau)) < 0.8, 0.9, 0.2) * np.where(tnz >= 0, 1.0, -1.0)
    tq, _, _ = sl_table(work, 's5', xy, tnz, asy.astype('=f4'))
    vels  = np.linspace(400.0, 2000.0, 17)
    one   = np.nonzero(np.abs(asy.astype('=f4')) >= 0.5)[0]
    nsub  = len(one) - 9
    sel   = np.random.default_rng(3).choice(one, nsub, replace=False)
    p = run(build, 'srclocate', f'recs={rp}', *scan, f'nsub={nsub}', 'seed=3', tq, cost)
    check('srclocate S5 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(cost).reshape(len(gy), len(gx))
    got5 = got
    xm, ym, xr, yr = xy[im[sel], 0], xy[im[sel], 1], xy[ir[sel], 0], xy[ir[sel], 1]
    ref = np.empty_like(got, dtype='=f8')
    for iy, y0 in enumerate(gy):
        for ix, x0 in enumerate(gx):
            dd = np.hypot(x0 - xm, y0 - ym) - np.hypot(x0 - xr, y0 - yr)
            ref[iy, ix] = min(np.median(np.abs(tnz[sel] - dd / v)) for v in vels)
    check('srclocate S5 the cost map equals the brute force of sect. 3 item 6',
          np.allclose(got, ref, rtol=1e-5, atol=1e-6), f'{np.abs(got - ref).max()}')
    ## gates
    p = run(build, 'srclocate', f'recs={rp}', 'vmin=400', 'vmax=2000', tq, cost)
    check('srclocate refuses a missing dx=', p.returncode != 0 and 'dx= must be given' in p.stderr,
          p.stderr)
    p = run(build, 'srclocate', f'recs={rp}', *scan, 'amin=0.95', tq, cost)
    check('srclocate refuses when no pair is one-sided',
          p.returncode != 0 and 'no one-sided pair' in p.stderr, p.stderr)

    ## S23, double through (issue #195): a double table whose lags
    ## float32 cannot hold, with the stations as a double recs=, gives
    ## double maps and a double best node, the cost map equal to the
    ## brute force in float64; recs= is a table of the stations and does
    ## not decide the type
    rpd = work / 'sl_s23_recs.rsf'
    rax = [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(len(xy), 1.0, 0.0, 'Receiver', None)]
    write_double(rpd, xy, rax)
    t64 = (np.hypot(sx - xy[im, 0], sy - xy[im, 1]) - np.hypot(sx - xy[ir, 0], sy - xy[ir, 1])) / v0
    t64 = t64 + 0.05 * np.random.default_rng(23).standard_normal(len(t64))
    d64 = np.hypot(xy[ir, 0] - xy[im, 0], xy[ir, 1] - xy[im, 1])
    tab = np.column_stack([im, ir, d64, 0.9 * np.where(t64 >= 0, 1.0, -1.0), t64,
                           d64 / np.maximum(np.abs(t64), 0.01), np.full(len(im), 10.0),
                           np.ones(len(im)), np.ones(len(im))])
    td  = work / 'sl_s23_tab.rsf'
    write_double(td, tab, [rsf.Axis(9, 1.0, 0.0, None, None), rsf.Axis(len(im), 1.0, 0.0, 'Pair', None)])
    c23, v23, b23 = work / 'sl_s23_cost.rsf', work / 'sl_s23_v.rsf', work / 'sl_s23_best.rsf'
    p = run(build, 'srclocate', f'recs={rpd}', *scan, f'vout={v23}', f'bestout={b23}', td, c23)
    check('srclocate S23 the table holds lags float32 cannot', bool(np.all(t64 != t64.astype('=f4'))))
    check('srclocate S23 a double table writes the cost map, vout= and bestout= as native_double',
          p.returncode == 0 and all(out_format(f) == 'native_double' for f in (c23, v23, b23)),
          p.stderr + ' '.join(out_format(f) for f in (c23, v23, b23) if f.exists()))
    if p.returncode == 0:
        got = read_output(c23).reshape(len(gy), len(gx))
        ref = np.empty((len(gy), len(gx)))
        xm, ym, xr, yr = xy[im, 0], xy[im, 1], xy[ir, 0], xy[ir, 1]
        for iy, y0 in enumerate(gy):
            for ix, x0 in enumerate(gx):
                dd = np.hypot(x0 - xm, y0 - ym) - np.hypot(x0 - xr, y0 - yr)
                ref[iy, ix] = min(np.median(np.abs(t64 - dd / v)) for v in vels)
        check('srclocate S23 the double cost map equals the brute force of sect. 3 item 6 in float64 to 1e-12',
              np.allclose(got, ref, rtol=1e-12, atol=0), f'{np.abs(got / ref - 1).max()}')
        b = read_output(b23).reshape(-1)
        check('srclocate S23 the best residual is the least of the brute force to 1e-12',
              abs(b[4] / ref.min() - 1) < 1e-12, f'{b[4]} against {ref.min()}')
    ## the float stations of S5 in a double recs=: the S5 map, float
    write_double(rpd, xy.astype('=f4'), rax)
    p = run(build, 'srclocate', f'recs={rpd}', *scan, f'nsub={nsub}', 'seed=3', tq, c23)
    check('srclocate S23 [control] a float table with a double recs= writes native_float, the S5 map to the bit',
          p.returncode == 0 and out_format(c23) == 'native_float'
          and np.array_equal(read_output(c23).reshape(len(gy), len(gx)), got5), p.stderr)


def test_backproject(build, work):
    o1, dt, n1 = -10.0, 0.01, 2001
    xy   = sl_stations(21, 8, 4000.0)
    rp   = sl_recs(work, 'bp', xy)
    gx, gy = sl_grid(xy, 250.0, 500.0)
    sx, sy = gx[9], gy[6]
    v0   = 1000.0
    n    = len(xy)
    rng  = np.random.default_rng(9)
    vol  = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            tau = (np.hypot(sx - xy[m, 0], sy - xy[m, 1]) - np.hypot(sx - xy[r, 0], sy - xy[r, 1])) / v0
            w   = sl_wavelet(n1, o1, dt, tau) + 1e-3 * rng.standard_normal(n1)
            vol[m, r] = w
            vol[r, m] = w[::-1]
    vp   = sl_volume(work, 's6', vol, o1, dt)
    out, pk = work / 'sl_s6_maps.rsf', work / 'sl_s6_peaks.rsf'
    vels = [800.0, 1000.0, 1200.0]
    p = run(build, 'backproject', f'recs={rp}', 'flo=1', 'fhi=4', 'vlo=300',
            'vels=800,1000,1200', 'dx=250', 'margin=500', f'peakout={pk}', vp, out=out)
    check('backproject S6 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    stale_blocks(build, work, 'sl_s6', vp, 'backproject', f'recs={rp}', 'flo=1', 'fhi=4',
                 'vlo=300', 'vels=800,1000,1200', 'dx=250', 'margin=500',
                 out=work / 'sl_s6_refused.rsf')
    lone_block(build, work, 'sl_s6', vp, 'backproject', f'recs={rp}', 'flo=1', 'fhi=4',
               'vlo=300', 'vels=800,1000,1200', 'dx=250', 'margin=500')
    peaks = read_output(pk).reshape(-1, 6)
    row   = peaks[1]
    check('backproject S6 the map at the source velocity peaks at the source node',
          row[0] == v0 and row[1] == 1.0 and abs(row[2] - sx) < 1e-3 and abs(row[3] - sy) < 1e-3,
          f'{row} against ({sx}, {sy})')
    ## the maps against the numpy evaluation of sect. 3 items 4 and 7
    lag  = o1 + dt * np.arange(n1)
    envs, pm, pr = [], [], []
    v32  = vol.astype('=f4')
    for m in range(n):
        for r in range(m + 1, n):
            d = float(np.hypot(*(xy[r] - xy[m])))
            u, e = sl_band_env(v32[m, r].astype('=f8'), dt, 1.0, 4.0, 0.1)
            inw = np.abs(lag) <= d / 300.0
            far = np.abs(lag) > d / 300.0 + 2.0
            snr = e[inw].max() / np.sqrt(np.mean(u[far] ** 2)) if far.sum() >= 10 else 0.0
            if snr >= 3.0:
                envs.append(e / np.sqrt(np.mean(e[inw] ** 2)))
                pm.append(m)
                pr.append(r)
    envs, pm, pr = np.array(envs), np.array(pm), np.array(pr)
    ref = np.zeros((len(vels), len(gy), len(gx)))
    for iy, y0 in enumerate(gy):
        for ix, x0 in enumerate(gx):
            dd = np.hypot(x0 - xy[pm, 0], y0 - xy[pm, 1]) - np.hypot(x0 - xy[pr, 0], y0 - xy[pr, 1])
            for j, v in enumerate(vels):
                k  = np.rint((dd / v - o1) / dt).astype(int)
                ok = (k >= 0) & (k < n1)
                ref[j, iy, ix] = envs[np.nonzero(ok)[0], k[ok]].sum() / len(pm)
    got = read_output(out).reshape(len(vels), len(gy), len(gx))
    check('backproject S6 the maps equal the numpy evaluation of sect. 3 item 7',
          np.allclose(got, ref, rtol=1e-4, atol=1e-5), f'{np.abs(got - ref).max()}')
    hdr = (work / 'sl_s6_maps.rsf').read_text(errors='ignore')
    check('backproject S6 the header carries the velocities',
          'backproject_vels="800,1000,1200"' in hdr or 'backproject_vels=800,1000,1200' in hdr,
          hdr[-300:])
    p = run(build, 'backproject', f'recs={rp}', 'flo=1', 'fhi=4', 'vlo=300', 'dx=250', vp, out=out)
    check('backproject refuses a missing vels=', p.returncode != 0 and 'vels= must be given'
          in p.stderr, p.stderr)

    ## S11, two stations at one point: their lag is zero at every node,
    ## the pair is dropped and counted, and the maps are those of the
    ## other pairs; with every station at one point there is no pair
    xyd  = np.vstack([xy, xy[:1]])
    rpd  = sl_recs(work, 'bpd', xyd)
    vold = np.zeros((n + 1, n + 1, n1))
    vold[:n, :n] = vol
    for m in range(n):
        tau = (np.hypot(sx - xy[m, 0], sy - xy[m, 1]) - np.hypot(sx - xy[0, 0], sy - xy[0, 1])) / v0
        w   = sl_wavelet(n1, o1, dt, tau) + 1e-3 * rng.standard_normal(n1)
        vold[m, n] = w
        vold[n, m] = w[::-1]
    vpd  = sl_volume(work, 's11', vold, o1, dt)
    oa, ob = work / 'sl_s11_a.rsf', work / 'sl_s11_b.rsf'
    args = [f'recs={rpd}', 'flo=1', 'fhi=4', 'vlo=300', 'vels=800,1000,1200', 'dx=250', 'margin=500']
    pa = run(build, 'backproject', *args, vpd, out=oa)
    pb = run(build, 'backproject', *args, 'dmin=1', vpd, out=ob)
    check('backproject S11 a pair of stations at one point is dropped and counted on stderr',
          pa.returncode == 0 and '1 pair(s) of stations at one point dropped' in pa.stderr, pa.stderr)
    check('backproject S11 the maps are those without the pair, dmin=1, to the bit',
          pa.returncode == 0 and pb.returncode == 0
          and np.array_equal(read_output(oa), read_output(ob)), pa.stderr + pb.stderr)
    rp1 = sl_recs(work, 'bp1', np.tile(xy[:1], (n, 1)))
    p = run(build, 'backproject', f'recs={rp1}', 'flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=250',
            'margin=500', vp, out=oa)
    check('backproject S11 with every station at one point there is no pair, said in a line',
          p.returncode != 0 and '28 pair(s) of stations at one point dropped' in p.stderr
          and 'backproject: no pair to stack' in p.stderr and 'Traceback' not in p.stderr, p.stderr)

    ## S24, double through (issue #195): the volume of S6, whose values
    ## float32 cannot hold, as native_double and its stations as a double
    ## recs=, gives double maps and peaks, the maps equal to the numpy
    ## evaluation of sect. 3 item 7 in float64; the envelopes are held in
    ## double for a double volume and in float32 for a float one, as
    ## before. recs= is a table and vels= a parameter: neither decides
    vax = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(n, 1.0, 0.0, 'Receiver', None),
           rsf.Axis(n, 1.0, 0.0, 'Master', None)]
    rax = [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(n, 1.0, 0.0, 'Receiver', None)]
    vpd, rpd = work / 'sl_s24_vol.rsf', work / 'sl_s24_recs.rsf'
    write_double(vpd, vol, vax)
    write_double(rpd, xy, rax)
    o24, k24 = work / 'sl_s24_maps.rsf', work / 'sl_s24_peaks.rsf'
    bpa = ['flo=1', 'fhi=4', 'vlo=300', 'vels=800,1000,1200', 'dx=250', 'margin=500']
    p = run(build, 'backproject', f'recs={rpd}', *bpa, f'peakout={k24}', vpd, out=o24)
    check('backproject S24 the volume holds values float32 cannot', bool(np.all(vol[0, 1] != vol[0, 1].astype('=f4'))))
    check('backproject S24 a double volume writes the maps and peakout= as native_double',
          p.returncode == 0 and out_format(o24) == 'native_double' and out_format(k24) == 'native_double',
          p.stderr + ' '.join(out_format(f) for f in (o24, k24) if f.exists()))
    envs, pm, pr = [], [], []
    for m in range(n):
        for r in range(m + 1, n):
            d = float(np.hypot(*(xy[r] - xy[m])))
            u, e = sl_band_env(vol[m, r], dt, 1.0, 4.0, 0.1)
            inw = np.abs(lag) <= d / 300.0
            far = np.abs(lag) > d / 300.0 + 2.0
            snr = e[inw].max() / np.sqrt(np.mean(u[far] ** 2)) if far.sum() >= 10 else 0.0
            if snr >= 3.0:
                envs.append(e / np.sqrt(np.mean(e[inw] ** 2)))
                pm.append(m)
                pr.append(r)
    envs, pm, pr = np.array(envs), np.array(pm), np.array(pr)
    ref = np.zeros((len(vels), len(gy), len(gx)))
    for iy, y0 in enumerate(gy):
        for ix, x0 in enumerate(gx):
            dd = np.hypot(x0 - xy[pm, 0], y0 - xy[pm, 1]) - np.hypot(x0 - xy[pr, 0], y0 - xy[pr, 1])
            for j, v in enumerate(vels):
                k  = np.rint((dd / v - o1) / dt).astype(int)
                ok = (k >= 0) & (k < n1)
                ref[j, iy, ix] = envs[np.nonzero(ok)[0], k[ok]].sum() / len(pm)
    if p.returncode == 0:
        g24 = read_output(o24).reshape(len(vels), len(gy), len(gx))
        check('backproject S24 the double maps equal the numpy evaluation of sect. 3 item 7 in float64 to 1e-12',
              np.allclose(g24, ref, rtol=1e-12, atol=1e-300), f'{np.abs(g24 - ref).max()}')
    ## the float stations of S6 in a double recs=: the S6 maps, float
    write_double(rpd, xy.astype('=f4'), rax)
    p = run(build, 'backproject', f'recs={rpd}', *bpa, vp, out=o24)
    check('backproject S24 [control] a float volume with a double recs= writes native_float, the S6 maps to the bit',
          p.returncode == 0 and out_format(o24) == 'native_float'
          and np.array_equal(read_output(o24).reshape(got.shape), got), p.stderr)


def test_srcloc_scale(build, work):
    ## S8, no result carries the unit of the volume. every sample is a
    ## multiple of 2^-20 and none is zero, so a power of two scales the
    ## float32 volume exactly, and every quotient the three tools take
    ## must come out the same to the bit
    o1, dt, n1 = -20.0, 0.01, 4001
    xy   = sl_stations(31, 6, 4000.0)
    rp   = sl_recs(work, 's8', xy)
    gx, gy = sl_grid(xy, 250.0, 500.0)
    sx, sy = gx[6], gy[9]
    n    = len(xy)
    rng  = np.random.default_rng(8)
    vol  = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            tau = (np.hypot(sx - xy[m, 0], sy - xy[m, 1]) - np.hypot(sx - xy[r, 0], sy - xy[r, 1])) / 1000.0
            q   = np.rint((sl_wavelet(n1, o1, dt, tau) + 1e-2 * rng.standard_normal(n1)) * 2.0 ** 20)
            q[q == 0] = 1.0
            vol[m, r] = q / 2.0 ** 20
            vol[r, m] = vol[m, r][::-1]
    tab, cost, maps = {}, {}, {}
    for k in (0, -100, 100, -30, 30):
        vp = sl_volume(work, f's8_{k}', vol * 2.0 ** k, o1, dt)
        tp = work / f'sl_s8_{k}_tab.rsf'
        p  = run(build, 'pairasym', f'recs={rp}', 'flo=1', 'fhi=4', 'vlo=300', 'vhi=5000', vp, out=tp)
        check(f'pairasym S8 runs on the volume times 2^{k}', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            return
        tab[k] = read_output(tp).reshape(-1, 9)
        if abs(k) == 30:
            continue
        cp, mp = work / f'sl_s8_{k}_cost.rsf', work / f'sl_s8_{k}_maps.rsf'
        p = run(build, 'srclocate', f'recs={rp}', 'dx=250', 'margin=500', 'vmin=600', 'vmax=1400',
                'nv=9', tp, cp)
        check(f'srclocate S8 runs on the table of the volume times 2^{k}', p.returncode == 0, p.stderr)
        cost[k] = read_output(cp) if p.returncode == 0 else None
        p = run(build, 'backproject', f'recs={rp}', 'flo=1', 'fhi=4', 'vlo=300', 'vels=1000',
                'dx=250', 'margin=500', vp, out=mp)
        check(f'backproject S8 runs on the volume times 2^{k}', p.returncode == 0, p.stderr)
        maps[k] = read_output(mp) if p.returncode == 0 else None
    for k in (-100, 100):
        check(f'pairasym S8 the asymmetry, peak lag, apparent velocity and ratio at 2^{k} are the unit volume\'s to the bit',
              np.array_equal(tab[k][:, :7], tab[0][:, :7]),
              f'{np.abs(tab[k][:, :7] - tab[0][:, :7]).max(axis=0)}')
        check(f'srclocate S8 the cost map at 2^{k} is the unit volume\'s to the bit',
              cost[k] is not None and cost[0] is not None and np.array_equal(cost[k], cost[0]), '')
        check(f'backproject S8 the maps at 2^{k} are the unit volume\'s to the bit',
              maps[k] is not None and maps[0] is not None and np.array_equal(maps[k], maps[0]), '')
    for k in (-30, 30):
        ref = (tab[0][:, 7:].astype('=f8') * 4.0 ** k).astype('=f4')
        check(f'pairasym S8 the energies at 2^{k} are the unit volume\'s times 4^{k} to the bit, the rest unchanged',
              np.array_equal(tab[k][:, 7:], ref) and np.array_equal(tab[k][:, :7], tab[0][:, :7]),
              f'{tab[k][:, 7:]} against {ref}')
    one = np.abs(tab[0][:, 3]) >= 0.5
    check('pairasym S8 the planted source leaves one-sided pairs to scale',
          int(one.sum()) >= 8 and bool(np.all(tab[-100][one, 3] == tab[0][one, 3])), f'{tab[0][:, 3]}')


def test_srcloc_unreadable(build, work):
    ## S12, a file that cannot be read or written: one line in the tool's
    ## name that names the file, a status that is not zero, and no python
    ## traceback; the same calls with the files in place run
    o1, dt, n1 = -20.0, 0.01, 4001
    xy   = np.array([[0.0, 0.0], [4000.0, 500.0], [1000.0, 3500.0], [3500.0, 4000.0]])
    rp   = sl_recs(work, 's12', xy)
    sx, sy = 3000.0, 2500.0
    n    = len(xy)
    rng  = np.random.default_rng(12)
    vol  = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            tau = (np.hypot(sx - xy[m, 0], sy - xy[m, 1]) - np.hypot(sx - xy[r, 0], sy - xy[r, 1])) / 1000.0
            w   = sl_wavelet(n1, o1, dt, tau) + 1e-3 * rng.standard_normal(n1)
            vol[m, r] = w
            vol[r, m] = w[::-1]
    vp   = sl_volume(work, 's12', vol, o1, dt)
    im, ir = np.triu_indices(n, 1)
    tau  = (np.hypot(sx - xy[im, 0], sy - xy[im, 1]) - np.hypot(sx - xy[ir, 0], sy - xy[ir, 1])) / 1000.0
    tp, _, _ = sl_table(work, 's12', xy, tau, 0.9 * np.where(tau >= 0, 1.0, -1.0))
    gone  = work / 'sl_s12_absent.rsf'
    adir  = work / 'sl_s12_dir'
    adir.mkdir()
    plain = work / 'sl_s12_plain'
    plain.write_text('not a folder\n')
    out   = work / 'sl_s12_out.rsf'
    pa    = ['flo=1', 'fhi=4', 'vlo=300', 'vhi=5000']
    bp    = ['flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=500', 'margin=500']
    sl    = ['dx=500', 'margin=500', 'vmin=500', 'vmax=1500']
    for tag, tool, args, name in (
            ('the volume does not exist', 'pairasym',    [f'recs={rp}', *pa, gone, out],           gone.name),
            ('recs= does not exist',      'pairasym',    [f'recs={gone}', *pa, vp, out],           gone.name),
            ('the volume does not exist', 'backproject', [f'recs={rp}', *bp, gone, out],           gone.name),
            ('recs= does not exist',      'backproject', [f'recs={gone}', *bp, vp, out],           gone.name),
            ('the table does not exist',  'srclocate',   [f'recs={rp}', *sl, gone, out],           gone.name),
            ('recs= does not exist',      'srclocate',   [f'recs={gone}', *sl, tp, out],           gone.name),
            ('recs= is a folder',         'srclocate',   [f'recs={adir}', *sl, tp, out],           adir.name),
            ('the table is given as -',   'srclocate',   [f'recs={rp}', *sl, '-', out],            'named'),
            ('out= is under a plain file', 'pairasym',   [f'recs={rp}', *pa, vp, plain / 't.rsf'], plain.name)):
        p    = run(build, tool, *args)
        said = p.stderr.strip().splitlines()
        check(f'{tool} S12 {tag}: one line in the tool\'s name that names it, and no traceback',
              p.returncode != 0 and len(said) == 1 and said[0].startswith(f'{tool}: ')
              and name in said[0] and 'Traceback' not in p.stderr, p.stderr[-400:])
    for tool, args in (('pairasym', [f'recs={rp}', *pa, vp, out]),
                       ('backproject', [f'recs={rp}', *bp, vp, out]),
                       ('srclocate', [f'recs={rp}', *sl, tp, out])):
        p = run(build, tool, *args)
        check(f'{tool} S12 [control] the same call with its files in place runs',
              p.returncode == 0, p.stderr[-400:])


def test_srcloc_band(build, work):
    ## S13, a band that holds no frequency of the transform: W of sect. 3
    ## item 1 is zero at every frequency, there is nothing to measure, and
    ## the tool says so in one line; a band that holds one frequency runs
    o1, dt, n1 = -20.0, 0.01, 4001
    xy   = np.array([[0.0, 0.0], [1000.0, 0.0], [2500.0, 0.0], [600.0, 800.0]])
    rp   = sl_recs(work, 's13', xy)
    vp   = sl_volume(work, 's13', sl_line_volume(o1, dt, n1, xy, 800.0, '+', noise=1e-3), o1, dt)
    nfft = 8192
    tab, maps = work / 'sl_s13_tab.rsf', work / 'sl_s13_maps.rsf'
    grid = ['vels=1000', 'dx=500', 'margin=500']
    said = 'holds no frequency of the transform'
    for tag, band, par in (('below the first frequency', ['flo=0.001', 'fhi=0.002'], (0.001, 0.002, 0.1)),
                           ('between two frequencies', ['flo=1', 'fhi=1.0001', 'taper=0.00001'],
                            (1.0, 1.0001, 0.00001))):
        check(f'S13 the reference window of the band {tag} is zero at every frequency',
              not sl_window(nfft, dt, *par).any(), f'{par}')
        for tool, args, out in (('pairasym',    [*band, 'vlo=500', 'vhi=2000'], tab),
                                ('backproject', [*band, 'vlo=500', *grid], maps),
                                ('backproject', [*band, 'vlo=500', 'smin=0', *grid], maps)):
            p    = run(build, tool, f'recs={rp}', *args, vp, out=out)
            line = p.stderr.strip().splitlines()
            check(f'{tool} S13 a band {tag} is refused in one line that names it'
                  f'{", smin=0" if "smin=0" in args else ""}',
                  p.returncode != 0 and len(line) == 1 and line[0].startswith(f'{tool}: ')
                  and said in line[0] and band[0] in line[0] and band[1] in line[0]
                  and not out.exists(), p.stderr[-400:])
    ## one frequency of the transform, 82 / (8192 * 0.01) Hz, is in the band
    one = ['flo=1.0005', 'fhi=1.0015', 'taper=0.00001']
    check('S13 [control] the reference window of a band about one frequency holds that one',
          np.count_nonzero(sl_window(nfft, dt, 1.0005, 1.0015, 0.00001)) == 1, '')
    p = run(build, 'pairasym', f'recs={rp}', *one, 'vlo=500', 'vhi=2000', vp, out=tab)
    g = read_output(tab).reshape(-1, 9) if p.returncode == 0 else None
    check('pairasym S13 [control] a band that holds one frequency is measured',
          g is not None and g.shape[0] == 6 and bool(np.all(g[:, 7] + g[:, 8] > 0)), f'{p.stderr} {g}')
    p = run(build, 'backproject', f'recs={rp}', *one, 'vlo=500', 'smin=0', *grid, vp, out=maps)
    m = read_output(maps) if p.returncode == 0 else None
    check('backproject S13 [control] a band that holds one frequency is stacked',
          m is not None and float(m.max()) > 0, f'{p.stderr}')


def test_srcloc_summary(build, work):
    ## S14, the counts of srclocate's summary: 15 pairs, every one of
    ## them one-sided; with nsub=4 the summary says that 4 are fitted of
    ## 15 one-sided, and with no subset drawn it reads as it always did
    xy   = np.array([[0.0, 0.0], [4000.0, 500.0], [1000.0, 3500.0], [3500.0, 4000.0],
                     [2000.0, 1500.0], [500.0, 2000.0]])
    rp   = sl_recs(work, 's14', xy)
    sx, sy = 3000.0, 2500.0
    im, ir = np.triu_indices(len(xy), 1)
    tau  = (np.hypot(sx - xy[im, 0], sy - xy[im, 1]) - np.hypot(sx - xy[ir, 0], sy - xy[ir, 1])) / 1000.0
    tp, _, _ = sl_table(work, 's14', xy, tau, 0.9 * np.where(tau >= 0, 1.0, -1.0))
    best, cost = work / 'sl_s14_best.rsf', work / 'sl_s14_cost.rsf'
    scan = ['dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']
    p    = run(build, 'srclocate', f'recs={rp}', *scan, 'nsub=4', f'bestout={best}', tp, cost)
    last = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else ''
    b    = read_output(best).reshape(-1) if p.returncode == 0 else None
    check('srclocate S14 with nsub=4 the summary says 4 pairs are fitted of 15 one-sided, of 15',
          b is not None and last.startswith('srclocate: 4 pairs fitted of 15 one-sided, of 15; best source at ')
          and b[7] == 4.0, f'{p.stderr} {b}')
    p    = run(build, 'srclocate', f'recs={rp}', *scan, f'bestout={best}', tp, cost)
    last = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else ''
    b    = read_output(best).reshape(-1) if p.returncode == 0 else None
    check('srclocate S14 [control] with no subset drawn the summary reads as before, 15 one-sided pairs of 15',
          b is not None and last.startswith('srclocate: 15 one-sided pairs of 15; best source at (3000, 2500) m')
          and b[7] == 15.0, f'{p.stderr} {b}')


def sl_point_case(work, tag, seed, n1=2001, o1=-10.0, dt=0.01, src=(3000.0, 2500.0), v0=1000.0):
    '''six stations, a volume of wavelets at the lags of a point source and
    the table of those lags exactly: the inputs of S15 on.'''
    xy  = np.array([[0.0, 0.0], [4000.0, 500.0], [1000.0, 3500.0], [3500.0, 4000.0],
                    [2000.0, 1500.0], [500.0, 2000.0]])
    n   = len(xy)
    rng = np.random.default_rng(seed)
    vol = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            tau = (np.hypot(src[0] - xy[m, 0], src[1] - xy[m, 1])
                   - np.hypot(src[0] - xy[r, 0], src[1] - xy[r, 1])) / v0
            w   = sl_wavelet(n1, o1, dt, tau) + 1e-3 * rng.standard_normal(n1)
            vol[m, r] = w
            vol[r, m] = w[::-1]
    im, ir = np.triu_indices(n, 1)
    tau = (np.hypot(src[0] - xy[im, 0], src[1] - xy[im, 1])
           - np.hypot(src[0] - xy[ir, 0], src[1] - xy[ir, 1])) / v0
    tp, _, _ = sl_table(work, tag, xy, tau, 0.9 * np.where(tau >= 0, 1.0, -1.0))
    return xy, sl_recs(work, tag, xy), sl_volume(work, tag, vol, o1, dt), tp


def sl_refused(p, tool, *said):
    '''one line on stderr in the tool's name holding every piece of said,
    a status that is not zero, and no traceback.'''
    line = p.stderr.strip().splitlines()
    return (p.returncode != 0 and len(line) == 1 and line[0].startswith(f'{tool}: ')
            and all(s in line[0] for s in said) and 'Traceback' not in p.stderr)


def test_srcloc_recs_shape(build, work):
    ## S15, the shape of recs= (#124): a table of two axes or more must
    ## have n1 = 2 and is refused in one line that names the file and its
    ## n1; one axis of an even count is read as x, y pairs in order, as
    ## before, and so is one with a trailing axis of one sample.
    ## pickdisp's recs= and ref= take the same rule
    xy, rp, vp, tp = sl_point_case(work, 's15', 15)
    n    = len(xy)
    pa   = ['flo=1', 'fhi=4', 'vlo=300', 'vhi=5000']
    bp   = ['flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=500', 'margin=1000']
    sl   = ['dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']

    def ax2(n1, n2):
        return [rsf.Axis(n1, 1.0, 0.0, None, None), rsf.Axis(n2, 1.0, 0.0, 'Station', None)]

    r3   = work / 'sl_s15_recs_n1_3.rsf'
    write_input(r3, np.column_stack([xy, np.zeros(n)]).astype('=f4'), ax2(3, n))
    r34  = work / 'sl_s15_recs_n1_3_n2_4.rsf'
    write_input(r34, np.column_stack([xy, np.zeros(n)])[:4].astype('=f4'), ax2(3, 4))
    r1   = work / 'sl_s15_recs_one_axis.rsf'
    write_input(r1, xy.ravel().astype('=f4'), [rsf.Axis(2 * n, 1.0, 0.0, None, None)])
    r1t  = work / 'sl_s15_recs_one_axis_n2_1.rsf'
    write_input(r1t, xy.ravel().astype('=f4'), ax2(2 * n, 1))
    r1o  = work / 'sl_s15_recs_odd.rsf'
    write_input(r1o, xy.ravel()[:-1].astype('=f4'), [rsf.Axis(2 * n - 1, 1.0, 0.0, None, None)])
    out  = {k: work / f'sl_s15_out_{k}.rsf' for k in ('tab', 'maps', 'cost', 'ref')}
    runs = {'pairasym':    lambda r, o: run(build, 'pairasym', f'recs={r}', *pa, vp, out=o),
            'backproject': lambda r, o: run(build, 'backproject', f'recs={r}', *bp, vp, out=o),
            'srclocate':   lambda r, o: run(build, 'srclocate', f'recs={r}', *sl, tp, o)}
    outs = {'pairasym': out['tab'], 'backproject': out['maps'], 'srclocate': out['cost']}
    for tool, go in runs.items():
        p = go(r3, outs[tool])
        check(f'{tool} S15 recs= of n1 = 3 (x, y, depth) is refused in one line naming the file and n1',
              sl_refused(p, tool, f'recs={r3}', 'n1=3'), p.stderr[-400:])
        p = go(r1o, outs[tool])
        check(f'{tool} S15 recs= of one axis of an odd count is refused in one line naming the file',
              sl_refused(p, tool, f'recs={r1o}', f'{2 * n - 1} values'), p.stderr[-400:])
        p = go(rp, out['ref'])
        check(f'{tool} S15 [control] recs= of n1 = 2 runs', p.returncode == 0, p.stderr[-400:])
        for tag, r in (('one axis', r1), ('one axis and n2 = 1', r1t)):
            p = go(r, outs[tool])
            check(f'{tool} S15 [control] recs= of {tag} is read as x, y pairs in order, to the bit',
                  p.returncode == 0 and np.array_equal(read_output(outs[tool]), read_output(out['ref'])),
                  p.stderr[-400:])
    ## n1 = 3, n2 = 4 holds the twelve values of six stations
    p = runs['pairasym'](r34, out['tab'])
    check('pairasym S15 recs= of n1 = 3, n2 = 4 for six stations is refused, not read as six pairs',
          sl_refused(p, 'pairasym', f'recs={r34}', 'n1=3'), p.stderr[-400:])

    ## pickdisp: two stations 3 km apart, a reference curve of two points
    src, prec, _, _ = pd_volume_j0(work, 2001, 0.004, 3000.0, lambda f: np.full_like(f, 1500.0),
                                   noise=0.0, name='sl_s15_pd.rsf')
    pref = pd_ref(work, [1.0, 8.0], [1500.0, 1500.0], name='sl_s15_pd_ref.rsf')
    pxy  = read_output(prec).reshape(-1, 2)
    pfv  = read_output(pref).reshape(-1, 2)
    pd3  = work / 'sl_s15_pd_recs_n1_3.rsf'
    write_input(pd3, np.column_stack([pxy, np.zeros(2)]).astype('=f4'), ax2(3, 2))
    pf3  = work / 'sl_s15_pd_ref_n1_3.rsf'
    write_input(pf3, np.column_stack([pfv, np.zeros(2)]).astype('=f4'), ax2(3, 2))
    pd1  = work / 'sl_s15_pd_recs_one_axis.rsf'
    write_input(pd1, pxy.ravel().astype('=f4'), [rsf.Axis(4, 1.0, 0.0, None, None)])
    pf1  = work / 'sl_s15_pd_ref_one_axis.rsf'
    write_input(pf1, pfv.ravel().astype('=f4'), [rsf.Axis(4, 1.0, 0.0, None, None)])
    pd   = ['fmin=2', 'fmax=7', 'vmin=800', 'vmax=2500', 'nv=341']
    cv, cv0 = work / 'sl_s15_pd_cv.rsf', work / 'sl_s15_pd_cv0.rsf'
    for key, rec, ref in (('recs', pd3, pref), ('ref', prec, pf3)):
        p    = run(build, 'pickdisp', f'recs={rec}', f'ref={ref}', *pd, src, out=cv)
        name = rec if key == 'recs' else ref
        last = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else ''
        check(f'pickdisp S15 {key}= of n1 = 3 is refused in a line naming the file and n1',
              p.returncode != 0 and last.startswith('pickdisp: ') and f'{key}={name}' in last
              and 'n1=3' in last and 'Traceback' not in p.stderr, p.stderr[-400:])
    p0 = run(build, 'pickdisp', f'recs={prec}', f'ref={pref}', *pd, src, out=cv0)
    p1 = run(build, 'pickdisp', f'recs={pd1}', f'ref={pref}', *pd, src, out=cv)
    check('pickdisp S15 [control] recs= of one axis is read as pairs in order, to the bit',
          p0.returncode == 0 and p1.returncode == 0
          and np.array_equal(read_output(cv), read_output(cv0)), p0.stderr[-300:] + p1.stderr[-300:])
    ## D14 amended 2026-12-03 (#271): ref= of one axis is a curve on its
    ## frequency axis as pickpanel writes it, not pairs, and is refused
    p2   = run(build, 'pickdisp', f'recs={prec}', f'ref={pf1}', *pd, src, out=cv)
    last = p2.stderr.strip().splitlines()[-1] if p2.stderr.strip() else ''
    check('pickdisp S15 ref= of one axis of an even count is refused in a line naming the file',
          p2.returncode != 0 and last.startswith('pickdisp: ') and f'ref={pf1}' in last
          and 'one axis of 4 values' in last and 'Traceback' not in p2.stderr, p2.stderr[-400:])


def test_srcloc_nonfinite_recs(build, work):
    ## S16, a station that is not at a finite place (#127): srclocate and
    ## backproject refuse it in one line naming the station; pairasym
    ## drops that station's pairs, counts them on their own line, and
    ## writes the other pairs as it writes them with the sound table
    xy, rp, vp, tp = sl_point_case(work, 's16', 16)
    pa   = ['flo=1', 'fhi=4', 'vlo=300', 'vhi=5000']
    t0, t1 = work / 'sl_s16_tab0.rsf', work / 'sl_s16_tab1.rsf'
    p    = run(build, 'pairasym', f'recs={rp}', *pa, vp, out=t0)
    check('pairasym S16 [control] the sound table gives 15 pairs and drops none',
          p.returncode == 0 and read_output(t0).reshape(-1, 9).shape[0] == 15
          and 'dropped' not in p.stderr, p.stderr[-400:])
    if p.returncode != 0:
        return
    ref  = read_output(t0).reshape(-1, 9)
    rest = ref[(ref[:, 0] != 2) & (ref[:, 1] != 2)]
    out  = work / 'sl_s16_out.rsf'
    for tag, col, val in (('x is nan', 0, np.nan), ('x is inf', 0, np.inf), ('y is -inf', 1, -np.inf)):
        bad = xy.copy()
        bad[2, col] = val
        rb  = sl_recs(work, f's16_{col}_{val}', bad)
        p   = run(build, 'pairasym', f'recs={rb}', *pa, vp, out=t1)
        got = read_output(t1).reshape(-1, 9) if p.returncode == 0 else None
        check(f'pairasym S16 {tag} of station 2: its five pairs are dropped and counted on their own line',
              got is not None and 'pairasym: 5 pair(s) of station 2, whose coordinates are not finite, '
              'dropped' in p.stderr.splitlines() and 'Traceback' not in p.stderr, p.stderr[-400:])
        check(f'pairasym S16 {tag} of station 2: the other ten pairs are those of the sound table, to the bit',
              got is not None and np.array_equal(got, rest), f'{got}')
        for tool, args in (('srclocate', [f'recs={rb}', 'dx=500', 'margin=1000', 'vmin=500',
                                          'vmax=1500', tp, out]),
                           ('backproject', [f'recs={rb}', 'flo=1', 'fhi=4', 'vlo=300', 'vels=1000',
                                            'dx=500', 'margin=1000', vp, out])):
            p = run(build, tool, *args)
            check(f'{tool} S16 {tag} of station 2 is refused in one line naming the station',
                  sl_refused(p, tool, f'station 2 of recs={rb}', 'not a finite place'), p.stderr[-400:])


def sl_write_as(path, arr, axes, fmt):
    '''arr written in data_format fmt.'''
    with rsf.create(path, axes=axes, data_format=fmt) as w:
        w.array[:] = np.asarray(arr).astype(rsf.DTYPES[fmt]).reshape(w.array.shape)
    return path


def test_srcloc_real_data(build, work):
    ## S17, real data only (#130): a complex volume, recs= or table is
    ## refused in one line that names the file, from a file or from
    ## stdin; an int file holding the values of the float one gives the
    ## float one's output, to the bit, as before. a double one gives it
    ## in double (issue #195): to the bit once narrowed, and for
    ## backproject, which stacks a double volume's envelopes in double,
    ## to float32's rounding
    xy, rp, vp, tp = sl_point_case(work, 's17', 17)
    pa   = ['flo=1', 'fhi=4', 'vlo=300', 'vhi=5000']
    bp   = ['flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=500', 'margin=1000']
    sl   = ['dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']
    vf   = rsf.RsfFile(vp)
    vol  = np.array(vf.array)
    vax  = list(vf.axes)
    rax  = list(rsf.RsfFile(rp).axes)
    tab  = read_output(tp)
    tax  = list(rsf.RsfFile(tp).axes)
    vc   = sl_write_as(work / 'sl_s17_vol_c.rsf', vol + 1j * vol[:, :, ::-1], vax, 'native_complex')
    rc   = sl_write_as(work / 'sl_s17_recs_c.rsf', xy + 0j, rax, 'native_complex')
    tc   = sl_write_as(work / 'sl_s17_tab_c.rsf', tab + 0j, tax, 'native_complex')
    out  = {k: work / f'sl_s17_out_{k}.rsf' for k in ('tab', 'maps', 'cost', 'ref')}
    runs = {'pairasym':    lambda r, v, t, o: run(build, 'pairasym', f'recs={r}', *pa, v, out=o),
            'backproject': lambda r, v, t, o: run(build, 'backproject', f'recs={r}', *bp, v, out=o),
            'srclocate':   lambda r, v, t, o: run(build, 'srclocate', f'recs={r}', *sl, t, o)}
    outs = {'pairasym': out['tab'], 'backproject': out['maps'], 'srclocate': out['cost']}
    for tool, go in runs.items():
        outs[tool].unlink(missing_ok=True)
        if tool != 'srclocate':
            p = go(rp, vc, tp, outs[tool])
            check(f'{tool} S17 a complex volume is refused in one line naming the file',
                  sl_refused(p, tool, f'{vc} holds complex data') and not outs[tool].exists(),
                  p.stderr[-400:])
            with open(vc, 'rb') as fh:
                p = subprocess.run([str(Path(build) / 'gb'), tool, f'recs={rp}',
                                    *(pa if tool == 'pairasym' else bp), f'out={outs[tool]}'],
                                   stdin=fh, capture_output=True, text=True,
                                   env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
            check(f'{tool} S17 a complex volume on stdin is refused in one line naming stdin',
                  sl_refused(p, tool, 'stdin holds complex data'), p.stderr[-400:])
        else:
            p = go(rp, vp, tc, outs[tool])
            check('srclocate S17 a complex table is refused in one line naming the file',
                  sl_refused(p, tool, f'{tc} holds complex data') and not outs[tool].exists(),
                  p.stderr[-400:])
        p = go(rc, vp, tp, outs[tool])
        check(f'{tool} S17 a complex recs= is refused in one line naming the file',
              sl_refused(p, tool, f'recs={rc} holds complex data'), p.stderr[-400:])
        p = go(rp, vp, tp, out['ref'])
        check(f'{tool} S17 [control] the float files run', p.returncode == 0, p.stderr[-400:])
        for fmt in ('native_double', 'native_int'):
            tag  = fmt.split('_')[1]
            rr   = sl_write_as(work / f'sl_s17_recs_{tag}.rsf', xy, rax, fmt)
            what = 'volume and recs=' if tool != 'srclocate' else 'recs=' + (
                ' and table' if fmt == 'native_double' else '')
            if tool == 'srclocate':
                ## the table's lags are fractions: a double table only
                tt    = tp if fmt == 'native_int' else sl_write_as(
                    work / f'sl_s17_tab_{tag}.rsf', tab, tax, fmt)
                files = (rr, vp, tt)
            else:
                ## whole numbers, so that int holds the values exactly
                vr  = np.rint(vol * 2.0 ** 20)
                vp2 = sl_write_as(work / 'sl_s17_vol_f.rsf', vr, vax, 'native_float')
                p   = go(rp, vp2, tp, out['ref'])
                files = (rr, sl_write_as(work / f'sl_s17_vol_{tag}.rsf', vr, vax, fmt), tp)
            p = go(*files, outs[tool])
            ## a tool that writes double for double input (issue #195)
            ## gives the float output's values in double: narrowed, they
            ## are the float output to the bit
            if fmt == 'native_double' and tool != 'backproject':
                check(f'{tool} S17 [control] a {tag} {what} give native_double whose narrowing is the '
                      'float output, to the bit',
                      p.returncode == 0 and out_format(outs[tool]) == 'native_double'
                      and np.array_equal(read_output(outs[tool]).astype('=f4'), read_output(out['ref'])),
                      p.stderr[-400:])
                continue
            ## backproject holds a float volume's envelopes in float32
            ## and a double one's in double, so its double maps are the
            ## float ones to float32's rounding, not to the bit
            if fmt == 'native_double':
                got, ref = read_output(outs[tool]), read_output(out['ref'])
                check(f'{tool} S17 [control] a {tag} {what} give native_double, the float output to '
                      'float32 rounding', p.returncode == 0 and out_format(outs[tool]) == 'native_double'
                      and np.allclose(got, ref, rtol=1e-6, atol=1e-6 * np.abs(ref).max()),
                      p.stderr[-400:])
                continue
            check(f'{tool} S17 [control] a {tag} {what} give the float output, to the bit',
                  p.returncode == 0 and np.array_equal(read_output(outs[tool]), read_output(out['ref'])),
                  p.stderr[-400:])


def test_srcloc_finite_params(build, work):
    ## S18, a velocity, grid step or margin that is not finite (#131): each
    ## is refused in one line that names the parameter and its value; an
    ## infinite dmax= and pairasym's vhi=inf keep working
    xy, rp, vp, tp = sl_point_case(work, 's18', 18)
    out  = work / 'sl_s18_out.rsf'
    sl   = {'dx': '500', 'margin': '1000', 'vmin': '500', 'vmax': '1500', 'nv': '11'}
    bp   = {'flo': '1', 'fhi': '4', 'vlo': '300', 'vels': '1000', 'dx': '500', 'margin': '1000'}
    for tool, base, cases, inp in (
            ('srclocate', sl, [('dx', 'nan'), ('dy', 'nan'), ('dx', 'inf'), ('margin', 'nan'),
                               ('margin', 'inf'), ('vmin', 'nan'), ('vmax', 'inf'), ('vmax', 'nan')], tp),
            ('backproject', bp, [('dx', 'nan'), ('dy', 'inf'), ('margin', 'nan'), ('margin', 'inf'),
                                 ('vels', 'nan'), ('vels', 'inf'), ('vels', '1000,nan'),
                                 ('vels', '-inf,1000')], vp)):
        for key, val in cases:
            par = dict(base, **{key: val})
            p   = run(build, tool, f'recs={rp}', *[f'{k}={v}' for k, v in par.items()], inp, out)
            tok = next(s for s in val.split(',') if not np.isfinite(float(s)))
            said = (f'vels={val} holds {tok}, which is not a finite velocity' if key == 'vels'
                    else f'{key}={val} is not a finite number')
            check(f'{tool} S18 {key}={val} is refused in one line naming it',
                  sl_refused(p, tool, said), p.stderr[-400:])
    ## infinite where infinity is a right answer
    o1, o2 = work / 'sl_s18_a.rsf', work / 'sl_s18_b.rsf'
    pa = ['flo=1', 'fhi=4', 'vlo=300']
    p1 = run(build, 'pairasym', f'recs={rp}', *pa, 'vhi=inf', vp, out=o1)
    p2 = run(build, 'pairasym', f'recs={rp}', *pa, 'vhi=1e300', vp, out=o2)
    check('pairasym S18 [control] vhi=inf gives the windows of vhi=1e300, to the bit',
          p1.returncode == 0 and p2.returncode == 0
          and np.array_equal(read_output(o1), read_output(o2)), p1.stderr[-300:] + p2.stderr[-300:])
    p1 = run(build, 'pairasym', f'recs={rp}', *pa, 'vhi=5000', 'dmax=inf', vp, out=o1)
    p2 = run(build, 'pairasym', f'recs={rp}', *pa, 'vhi=5000', vp, out=o2)
    check('pairasym S18 [control] dmax=inf is the default, to the bit',
          p1.returncode == 0 and p2.returncode == 0
          and np.array_equal(read_output(o1), read_output(o2)), p1.stderr[-300:] + p2.stderr[-300:])
    args = [f'{k}={v}' for k, v in bp.items()]
    p1 = run(build, 'backproject', f'recs={rp}', *args, 'dmax=inf', vp, out=o1)
    p2 = run(build, 'backproject', f'recs={rp}', *args, vp, out=o2)
    check('backproject S18 [control] dmax=inf is the default, to the bit',
          p1.returncode == 0 and p2.returncode == 0
          and np.array_equal(read_output(o1), read_output(o2)), p1.stderr[-300:] + p2.stderr[-300:])


def test_srcloc_seed(build, work):
    ## S19, a negative seed= (#132): refused in one line where the tool
    ## draws a subset with it, and not used, nor refused, where no draw
    ## is made; seed=0 draws
    xy, rp, vp, tp = sl_point_case(work, 's19', 19)
    o1, o2 = work / 'sl_s19_a.rsf', work / 'sl_s19_b.rsf'
    sl = ['dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']
    bp = ['flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=500', 'margin=1000']
    for tool, args, inp in (('srclocate', sl, tp), ('backproject', bp, vp)):
        p = run(build, tool, f'recs={rp}', *args, 'nsub=3', 'seed=-1', inp, o1)
        check(f'{tool} S19 seed=-1 with a draw of three pairs is refused in one line naming it',
              sl_refused(p, tool, 'seed=-1 is negative', 'draw of 3 pairs'), p.stderr[-400:])
        p1 = run(build, tool, f'recs={rp}', *args, 'seed=-1', inp, o1)
        p2 = run(build, tool, f'recs={rp}', *args, inp, o2)
        check(f'{tool} S19 [control] seed=-1 with no draw is not used: the default\'s output, to the bit',
              p1.returncode == 0 and p2.returncode == 0 and p1.stderr == p2.stderr
              and np.array_equal(read_output(o1), read_output(o2)), p1.stderr[-300:] + p2.stderr[-300:])
        p = run(build, tool, f'recs={rp}', *args, 'nsub=3', 'seed=0', inp, o1)
        check(f'{tool} S19 [control] seed=0 draws three pairs', p.returncode == 0, p.stderr[-400:])


def test_srcloc_table_checks(build, work):
    ## S20, srclocate's table checked on both sides (#133): a receiver out
    ## of range is refused as a master is, an index that is not finite is
    ## refused before it is cast, a NaN peak lag of a pair fitted is
    ## refused, and a table of no rows is refused in one line
    xy, rp, vp, tp = sl_point_case(work, 's20', 20)
    tab  = read_output(tp).reshape(-1, 9).astype('=f8')
    tax  = list(rsf.RsfFile(tp).axes)
    sl   = ['dx=500', 'margin=1000', 'vmin=500', 'vmax=1500', 'nv=11']
    out  = work / 'sl_s20_cost.rsf'
    ref  = work / 'sl_s20_ref.rsf'

    def table(tag, row, col, val):
        t = tab.copy()
        t[row, col] = val
        return sl_write_as(work / f'sl_s20_{tag}.rsf', t, tax, 'native_float')

    for tag, row, col, val, said in (
            ('receiver -1', 0, 1, -1.0, 'beyond the 6 of recs=: row 0 has master 0 and receiver -1'),
            ('master -1',   0, 0, -1.0, 'beyond the 6 of recs=: row 0 has master -1 and receiver 1'),
            ('receiver 6',  2, 1, 6.0,  'beyond the 6 of recs=: row 2 has master 0 and receiver 6'),
            ('master nan',  4, 0, np.nan, 'row 4 of '),
            ('receiver inf', 4, 1, np.inf, 'row 4 of '),
            ('peak lag nan', 3, 4, np.nan, 'the peak lag of row 3 of ')):
        out.unlink(missing_ok=True)
        tb = table(tag.replace(' ', '_'), row, col, val)
        p  = run(build, 'srclocate', f'recs={rp}', *sl, tb, out)
        check(f'srclocate S20 a {tag} in row {row} is refused in one line that says where',
              sl_refused(p, 'srclocate', said) and not out.exists(), p.stderr[-400:])
    ## a NaN lag in a pair that is not fitted is not read: the table with
    ## that pair below amin= gives the same map whatever its lag
    low       = tab.copy()
    low[3, 3] = 0.1
    p0 = run(build, 'srclocate', f'recs={rp}', *sl,
             sl_write_as(work / 'sl_s20_low.rsf', low, tax, 'native_float'), ref)
    low[3, 4] = np.nan
    p1 = run(build, 'srclocate', f'recs={rp}', *sl,
             sl_write_as(work / 'sl_s20_low_nan.rsf', low, tax, 'native_float'), out)
    check('srclocate S20 [control] a NaN lag in a pair that is not one-sided is not read: the same map, to the bit',
          p0.returncode == 0 and p1.returncode == 0 and np.array_equal(read_output(out), read_output(ref)),
          p0.stderr[-300:] + p1.stderr[-300:])
    ## a table of no rows
    empty = work / 'sl_s20_empty.rsf'
    with open(empty, 'wb') as fh:
        fh.write(b'n1=9\nn2=0\nesize=4\ndata_format="native_float"\nin="stdin"\n\x0c\x0c\x04')
    p = run(build, 'srclocate', f'recs={rp}', *sl, empty, out)
    check('srclocate S20 a table of no rows is refused in one line naming it',
          sl_refused(p, 'srclocate', f'{empty} holds no pair'), p.stderr[-400:])
    p = run(build, 'srclocate', f'recs={rp}', *sl, tp, out)
    check('srclocate S20 [control] the sound table runs', p.returncode == 0, p.stderr[-400:])


def test_srcloc_vels_key(build, work):
    ## S21, backproject_vels= (#135): each velocity of vels= is in the key
    ## as it was given, to the last digit; one that six significant
    ## digits hold is written in them, as before
    xy, rp, vp, tp = sl_point_case(work, 's21', 21)
    out  = work / 'sl_s21_maps.rsf'
    args = ['flo=1', 'fhi=4', 'vlo=300', 'dx=500', 'margin=1000']
    third = repr(1e4 / 3)
    for given, want in (('1234.5678,666.66667,1000', '1234.5678,666.66667,1000'),
                        (f'1000,2000.0000000001,{third}', f'1000,2000.0000000001,{third}'),
                        ('750,1e3,1250.5,0.5e4', '750,1000,1250.5,5000')):
        p   = run(build, 'backproject', f'recs={rp}', *args, f'vels={given}', vp, out=out)
        key = rsf.RsfFile(out).header.get('backproject_vels') if p.returncode == 0 else None
        back = [float(s) for s in key.split(',')] if key else []
        check(f'backproject S21 vels={given}: the key is {want} and reads back as given',
              key == want and back == [float(s) for s in given.split(',')], f'{key} {p.stderr[-300:]}')


def test_srcloc_stdin_relative(build, work):
    ## a volume redirected on stdin whose header names its binary by a
    ## relative in= (issue #129): the tools spooled stdin to a temporary
    ## folder and looked for the binary there. redirected from another
    ## folder, it gives what the named file gives, to the bit; a packed
    ## volume redirected reads as before, and the same header on a pipe,
    ## which has no folder, is refused in one line
    xy, rp, vp, tp = sl_point_case(work, 'stdin', 29)
    sub, away = work / 'sl_stdin_sub', work / 'sl_stdin_away'
    sub.mkdir()
    away.mkdir()
    bes, pkd = sub / 'c.rsf', sub / 'cp.rsf'
    for dst, how in ((bes, 'binary=beside'), (pkd, 'pack=y')):
        p = run(build, 'cp', how, vp, dst)
        check(f'cp {how} writes the volume read from stdin below', p.returncode == 0, p.stderr[-300:])
    env  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    pa   = ['flo=1', 'fhi=4', 'vlo=300', 'vhi=5000']
    bp   = ['flo=1', 'fhi=4', 'vlo=300', 'vels=1000', 'dx=500', 'margin=1000']

    def fed(tool, args, src, out, pipe=False):
        '''the tool run from another folder with src redirected in, or piped.'''
        cmd = [str((Path(build) / 'gb').resolve()), tool, f'recs={rp}', *args, f'out={out}']
        if pipe:
            return subprocess.run(cmd, input=src.read_text(), capture_output=True, text=True,
                                  cwd=away, env=env)
        with open(src, 'rb') as fh:
            return subprocess.run(cmd, stdin=fh, capture_output=True, text=True, cwd=away, env=env)

    def same(a, b):
        fa, fb = rsf.RsfFile(a), rsf.RsfFile(b)
        return fa.axes == fb.axes and np.array_equal(np.array(fa.array), np.array(fb.array), equal_nan=True)

    for tool, args in (('pairasym', pa), ('backproject', bp)):
        ref = work / f'sl_stdin_{tool}_named.rsf'
        red = work / f'sl_stdin_{tool}_redirected.rsf'
        pkt = work / f'sl_stdin_{tool}_packed.rsf'
        pip = work / f'sl_stdin_{tool}_piped.rsf'
        p   = run(build, tool, f'recs={rp}', *args, bes, out=ref)
        check(f'{tool} a volume whose in= is relative runs when named', p.returncode == 0, p.stderr[-300:])
        p   = fed(tool, args, bes, red)
        check(f'{tool} the same volume redirected in from another folder gives the named output, '
              f'to the bit', p.returncode == 0 and same(ref, red), p.stderr[-400:])
        p   = fed(tool, args, pkd, pkt)
        check(f'{tool} [control] a packed volume redirected in gives the named output, as before',
              p.returncode == 0 and same(ref, pkt), p.stderr[-400:])
        p   = fed(tool, args, bes, pip, pipe=True)
        check(f'{tool} the header whose in= is relative, on a pipe, is refused in one line naming '
              f'in= (a pipe only)', sl_refused(p, tool, 'stdin: in="c.rsf@" is relative')
              and not pip.exists(), p.stderr[-400:])


## ---- ttfield, hypoloc, ddreloc -------------------------------------
## docs/specs/earthquake-location-v1.md sect. 6, L1 to L6: travel times
## against the exact times of a constant and a linear-gradient medium
## under masked air, step= against window, exact recovery of planted
## hypocentres from start offsets, the several starts, the double
## difference's separations, and the refusals; L10, ground above the
## near-field box, and L11, cells that are not cubic.

def eq_cube(work, tag, vfun, n1=41, n2=41, n3=41, d=50.0, nair=2):
    """a cube of nair air nodes over a flat ground at depth 0, the
    velocity vfun(depth) below; depth on axis 1 from -nair d."""
    z = -nair * d + d * np.arange(n1)
    v = np.where(z >= 0, vfun(np.clip(z, 0, None)), 0.0)
    cube = np.broadcast_to(v, (n3, n2, n1)).astype('=f4')
    p = work / f'eq_{tag}.rsf'
    write_input(p, cube, [rsf.Axis(n1, d, float(z[0]), 'Depth', 'm'),
                          rsf.Axis(n2, d, 0.0, 'x', 'm'),
                          rsf.Axis(n3, d, 0.0, 'y', 'm')])
    return p, z


def eq_relief(work, tag, n=41, d=50.0, nair=2, lo=12, hi=29, drop=500.0):
    """the cube of eq_located_setup with relief: 3000 m/s under a ground
    at depth 0, but at depth drop in the columns lo to hi - 1 of x and
    of y, air above it. the fields reach less far under the ground
    there than elsewhere."""
    z = -nair * d + d * np.arange(n)
    v = np.broadcast_to(np.where(z >= 0, 3000.0, 0.0), (n, n, n)).astype('=f4').copy()
    v[lo:hi, lo:hi, z < drop] = 0.0
    p = work / f'eq_{tag}.rsf'
    write_input(p, v, [rsf.Axis(n, d, float(z[0]), 'Depth', 'm'),
                       rsf.Axis(n, d, 0.0, 'x', 'm'),
                       rsf.Axis(n, d, 0.0, 'y', 'm')])
    return p


def eq_table(work, tag, rows):
    p = work / f'eq_{tag}.rsf'
    rows = np.asarray(rows, dtype='=f8')
    write_input(p, rows.astype('=f4'), [rsf.Axis(rows.shape[1], 1.0, 0.0, None, None),
                                        rsf.Axis(rows.shape[0], 1.0, 0.0, None, None)])
    return p


def eq_gradient_time(zs, zr, rh, v0, g):
    """the exact first-arrival time in v = v0 + g h between depths zs and
    zr at horizontal offset rh: arccosh(1 + g^2 R^2 / (2 vs vr)) / g."""
    vs, vr = v0 + g * zs, v0 + g * zr
    return np.arccosh(1.0 + g * g * (rh ** 2 + (zr - zs) ** 2) / (2.0 * vs * vr)) / g


def eq_start_ref(v, z0, d, src, r0n=10.0):
    """the times ttfield keeps inside its start level (sect. 3 item 2),
    in numpy float64: each ground node within r0 + 2 d of the station
    gets its length times the mean slowness of 24 midpoints, read
    trilinearly from the slowness, the air above a column's ground
    given that ground's slowness; the level is the earliest such time
    on the shell r0 to r0 + d, and the nodes earlier than it keep
    theirs. v is (y, x, depth), every spacing d, depth from z0, x and
    y from 0, ground under air in every column. returns the times
    and the mask of the nodes inside the level."""
    n3, n2, n1 = v.shape
    gnd = np.isfinite(v) & (v > 0)
    top = np.argmax(gnd, axis=2)
    slo = np.where(gnd, 1.0 / np.where(gnd, v, 1.0), 0.0)
    slo = np.where(np.arange(n1) < top[..., None], np.take_along_axis(slo, top[..., None], axis=2), slo)

    def interp(x, y, z):
        fx = np.clip(x / d, 0.0, n2 - 1.000001)
        fy = np.clip(y / d, 0.0, n3 - 1.000001)
        fz = np.clip((z - z0) / d, 0.0, n1 - 1.000001)
        ix, iy, iz = np.floor(fx).astype(int), np.floor(fy).astype(int), np.floor(fz).astype(int)
        ax, ay, az = fx - ix, fy - iy, fz - iz
        out = 0.0
        for a in (0, 1):
            for b in (0, 1):
                for c in (0, 1):
                    out = out + ((az if a else 1 - az) * (ay if b else 1 - ay) * (ax if c else 1 - ax)
                                 * slo[iy + b, ix + c, iz + a])
        return out

    sx, sy, sz = src
    yg, xg, zg = np.meshgrid(d * np.arange(n3), d * np.arange(n2), z0 + d * np.arange(n1), indexing='ij')
    r    = np.sqrt((xg - sx) ** 2 + (yg - sy) ** 2 + (zg - sz) ** 2)
    col  = gnd[int(np.clip(np.rint(sy / d), 0, n3 - 1)), int(np.clip(np.rint(sx / d), 0, n2 - 1))]
    r0   = max(r0n * d, (z0 + d * np.argmax(col) - sz) + d)
    u    = (np.arange(24) + 0.5) / 24
    t    = np.full(v.shape, np.inf)
    near = gnd & (r < r0 + 2 * d)
    t[near] = r[near] * np.mean([interp(sx + q * (xg[near] - sx), sy + q * (yg[near] - sy),
                                        sz + q * (zg[near] - sz)) for q in u], axis=0)
    tc = t[gnd & (r >= r0) & (r < r0 + d)].min()
    return t, near & (t < tc)


def test_ttfield(build, work):
    d   = 50.0
    src = (1000.0, 1000.0, 0.0)
    sta = eq_table(work, 'sta1', [src])
    pts = []
    rng = np.random.default_rng(20261116)
    while len(pts) < 200:
        x, y, z = rng.uniform(0, 2000), rng.uniform(0, 2000), rng.uniform(400, 1500)
        if 800 <= np.sqrt((x - src[0]) ** 2 + (y - src[1]) ** 2 + z ** 2) <= 1600:
            pts.append((x, y, z))
    pts = np.array(pts)
    v0, g = 2000.0, 0.6
    cases = [('constant', lambda h: 3000.0 + 0.0 * h,
              lambda x, y, z: np.sqrt((x - src[0]) ** 2 + (y - src[1]) ** 2 + z ** 2) / 3000.0),
             ('gradient', lambda h: v0 + g * h,
              lambda x, y, z: eq_gradient_time(0.0, z, np.hypot(x - src[0], y - src[1]), v0, g))]

    ## L1: the field against the exact times, at nodes and between them,
    ## on one level and on two
    for name, vf, tex in cases:
        cube, zax = eq_cube(work, name, vf)
        for lab, extra in (('one level', []), ('two levels', ['fine=10', 'boxh=15', 'boxup=4', 'boxdown=20'])):
            out = work / f'eq_tt_{name}.rsf'
            p = run(build, 'ttfield', f'stations={sta}', *extra, cube, out=out)
            check(f'ttfield L1 {name} {lab} runs', p.returncode == 0, p.stderr)
            if p.returncode != 0:
                continue
            f   = read_output(out)[0]                       # (y, x, depth)
            fz  = (pts[:, 2] - zax[0]) / d
            fx, fy = pts[:, 0] / d, pts[:, 1] / d
            ix, iy, iz = np.floor(fx).astype(int), np.floor(fy).astype(int), np.floor(fz).astype(int)
            ax_, ay_, az_ = fx - ix, fy - iy, fz - iz
            t = 0.0
            for a in (0, 1):
                for b in (0, 1):
                    for c in (0, 1):
                        t = t + ((az_ if a else 1 - az_) * (ay_ if b else 1 - ay_) * (ax_ if c else 1 - ax_)
                                 * f[iy + b, ix + c, iz + a])
            te  = tex(pts[:, 0], pts[:, 1], pts[:, 2])
            err = np.abs(t - te)
            check(f'ttfield L1 {name} {lab}: every time within 5 ms and 2 per cent of the exact',
                  bool(err.max() <= 5e-3 and (err / te).max() <= 2e-2),
                  f'max {err.max() * 1e3:.2f} ms, {100 * (err / te).max():.3f} per cent')
            ## the air above the ground carries the ground's time plus the height at its slowness
            col = f[20, 20]
            check(f'ttfield L1 {name} {lab}: the air node above the source holds a time at the ground slowness',
                  abs(col[0] - (col[2] + 2 * d / vf(0.0))) < 1e-5, f'{col[:3]}')

    ## L2: step= is window j1= j2= j3=
    cube, _ = eq_cube(work, 'constant', cases[0][1])
    full, part = work / 'eq_full.rsf', work / 'eq_part.rsf'
    p1 = run(build, 'ttfield', f'stations={sta}', cube, out=full)
    p2 = run(build, 'ttfield', f'stations={sta}', 'step=4', cube, out=part)
    check('ttfield L2 runs', p1.returncode == 0 and p2.returncode == 0, p1.stderr + p2.stderr)
    if p1.returncode == 0 and p2.returncode == 0:
        a, b = read_output(full), read_output(part)
        check('ttfield L2 step=4 keeps every fourth node of the full field',
              b.shape == a[:, ::4, ::4, ::4].shape and np.array_equal(b, a[:, ::4, ::4, ::4]),
              f'{a.shape} {b.shape}')
        h = rsf.open(part).axes
        check('ttfield L2 the kept axes are 200 m apart and the station is axis 4',
              h[0].d == 200 and h[1].d == 200 and h[3].n == 1, f'{h}')

    ## L6: refusals
    bad = eq_table(work, 'stabad', [(1000.0, 1000.0, 0.0), (5000.0, 5000.0, 0.0)])
    p = run(build, 'ttfield', f'stations={bad}', cube, out=work / 'eq_bad.rsf')
    check('ttfield L6 a station whose start reaches no ground is refused and named',
          p.returncode != 0 and 'station 1 refused: no ground node lies within the start radius' in p.stderr,
          p.stderr)
    air = work / 'eq_air.rsf'
    v = np.zeros((41, 41, 41), '=f4')
    v[:, :20, 2:] = 3000.0
    write_input(air, v, [rsf.Axis(41, 50.0, -100.0, 'Depth', 'm'), rsf.Axis(41, 50.0, 0.0, 'x', 'm'),
                         rsf.Axis(41, 50.0, 0.0, 'y', 'm')])
    p = run(build, 'ttfield', f'stations={sta}', air, out=work / 'eq_bad.rsf')
    check('ttfield L6 a station over a column of air is refused and named',
          p.returncode != 0 and 'station 0 refused: its column has no ground' in p.stderr, p.stderr)
    p = run(build, 'ttfield', cube, out=work / 'eq_bad.rsf')
    check('ttfield L6 refuses a missing stations=',
          p.returncode != 0 and 'stations= must be given' in p.stderr, p.stderr)
    ints = work / 'eq_staint.rsf'
    with rsf.create(ints, axes=[rsf.Axis(3, 1.0, 0.0, None, None), rsf.Axis(1, 1.0, 0.0, None, None)],
                    dtype='int32', data_format='native_int') as wr:
        wr.array[:] = np.array([[1000, 1000, 0]], dtype='=i4')
    p = run(build, 'ttfield', f'stations={ints}', cube, out=work / 'eq_bad.rsf')
    check('ttfield L6 a stations= that is not float or double is refused as that, not as ended early',
          p.returncode != 0 and 'stations= is not float or double data' in p.stderr and 'ended early' not in p.stderr,
          p.stderr)

    ## sect. 2, the key vertical= (issue #371, ruled 2026-12-05): a station
    ## table says whether its third column is depth, which ttfield reads,
    ## or elevation, which datavec recs= reads. the table of the other
    ## tool is refused, and one that says nothing is read as before and said
    def keyed(tag, vert, rows=((1000.0, 1000.0, 0.0),)):
        path = work / f'eq_sta_{tag}.rsf'
        with rsf.create(path, axes=[rsf.Axis(3, 1.0, 0.0, None, None), rsf.Axis(len(rows), 1.0, 0.0, None, None)],
                        data_format='native_float', keys={'vertical': vert}) as wr:
            wr.array[:] = np.array(rows, dtype='=f4')
        return path

    said = 'ttfield: stations= does not say whether its third column is elevation or depth'
    kout = work / 'eq_keyed.rsf'
    check('ttfield #371 a table that says nothing is read as depth, and one line says so',
          p1.returncode == 0 and [x for x in p1.stderr.splitlines() if 'vertical' in x]
          == [said + ' (no vertical= in its header) and is taken for depth, positive down'], p1.stderr)
    p = run(build, 'ttfield', f'stations={keyed("depth", "depth")}', cube, out=kout)
    check('ttfield #371 a table that says depth is read without a word, to the same field',
          p.returncode == 0 and 'vertical' not in p.stderr and p1.returncode == 0
          and np.array_equal(read_output(kout), read_output(full)), p.stderr)
    kout.unlink(missing_ok=True)
    p = run(build, 'ttfield', f'stations={keyed("elev", "elevation")}', cube, out=kout)
    check('ttfield #371 a table of elevations, as datavec recs= reads one, is refused in one sentence',
          p.returncode == 1 and not kout.exists()
          and p.stderr == 'ttfield: stations= holds elevation, positive up (vertical="elevation" in its header), and '
                          'ttfield reads depth, positive down; give the stations\' depths under vertical="depth"\n',
          f'exit {p.returncode}: {p.stderr!r}')
    p = run(build, 'ttfield', f'stations={keyed("up", "up")}', cube, out=kout)
    check('ttfield #371 a value of vertical= that is neither is refused and named',
          p.returncode == 1 and not kout.exists()
          and p.stderr == 'ttfield: stations= says vertical="up", which is neither "elevation" nor "depth"\n',
          f'exit {p.returncode}: {p.stderr!r}')

    ## sect. 3 item 6: stderr counts the nodes given the largest time, those
    ## of a column with no ground included
    side = eq_table(work, 'staside', [(500.0, 1000.0, 0.0)])
    p = run(build, 'ttfield', f'stations={side}', air, out=work / 'eq_side.rsf')
    check('ttfield stderr counts the nodes of the columns with no ground',
          p.returncode == 0 and f'; {21 * 41 * 41} nodes off the reach of the march given the largest time' in p.stderr,
          p.stderr)

    ## L10: ground above the near-field box (issue 80): a station 150 m
    ## deep in a cube that is all ground, so the default box's top lies
    ## 50 m under the cube's; every node against R / v
    vb   = 3000.0
    bur  = (1000.0, 1000.0, 150.0)
    bcub, bz = eq_cube(work, 'buried', lambda h: vb + 0.0 * h, nair=0)
    bsta = eq_table(work, 'stabur', [bur])
    bout = work / 'eq_tt_buried.rsf'
    p = run(build, 'ttfield', f'stations={bsta}', 'fine=10', bcub, out=bout)
    check('ttfield L10 a buried station on two levels runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        f  = read_output(bout)[0]                           # (y, x, depth)
        gx = 50.0 * np.arange(41)
        yg, xg, zg = np.meshgrid(gx, gx, bz, indexing='ij')
        te = np.sqrt((xg - bur[0]) ** 2 + (yg - bur[1]) ** 2 + (zg - bur[2]) ** 2) / vb
        err = np.abs(f - te)
        check('ttfield L10 ground above the box of a buried station: every node within 5 ms of the exact',
              bool(err.max() <= 5e-3),
              f'max {err.max() * 1e3:.2f} ms; {f[20, 20, 0]:.4f} s at the node 150 m above the station, exact {te[20, 20, 0]:.4f}')

    ## L11: cells that are not cubic (issue 83): the constant cube of L1
    ## with its depth axis, then its x axis, at 10 m, and the times at
    ## L1's points against R / v, on one level and on two
    csta = eq_table(work, 'stanc', [src])
    for lab, dd in (('depth', (10.0, 50.0, 50.0)), ('x', (50.0, 10.0, 50.0))):
        nn   = [int(round(2000.0 / h)) + 1 for h in dd]
        zn   = -2 * dd[0] + dd[0] * np.arange(nn[0])
        ccub = work / f'eq_nc_{lab}.rsf'
        write_input(ccub, np.broadcast_to(np.where(zn >= 0, 3000.0, 0.0), (nn[2], nn[1], nn[0])).astype('=f4'),
                    [rsf.Axis(nn[0], dd[0], float(zn[0]), 'Depth', 'm'), rsf.Axis(nn[1], dd[1], 0.0, 'x', 'm'),
                     rsf.Axis(nn[2], dd[2], 0.0, 'y', 'm')])
        for lev, extra in (('one level', []), ('two levels', ['fine=10'])):
            cout = work / f'eq_tt_nc_{lab}.rsf'
            p = run(build, 'ttfield', f'stations={csta}', *extra, ccub, out=cout)
            check(f'ttfield L11 cells finer in {lab}, {lev}, runs', p.returncode == 0, p.stderr)
            if p.returncode != 0:
                continue
            f  = read_output(cout)[0]                       # (y, x, depth)
            fz, fx, fy = (pts[:, 2] - zn[0]) / dd[0], pts[:, 0] / dd[1], pts[:, 1] / dd[2]
            iz, ix, iy = np.floor(fz).astype(int), np.floor(fx).astype(int), np.floor(fy).astype(int)
            az_, ax_, ay_ = fz - iz, fx - ix, fy - iy
            t = 0.0
            for a in (0, 1):
                for b in (0, 1):
                    for c in (0, 1):
                        t = t + ((az_ if a else 1 - az_) * (ay_ if b else 1 - ay_) * (ax_ if c else 1 - ax_)
                                 * f[iy + b, ix + c, iz + a])
            te  = np.sqrt((pts[:, 0] - src[0]) ** 2 + (pts[:, 1] - src[1]) ** 2 + pts[:, 2] ** 2) / 3000.0
            err = np.abs(t - te)
            check(f'ttfield L11 cells finer in {lab}, {lev}: every time within 5 ms and 2 per cent of the exact',
                  bool(err.max() <= 5e-3 and (err / te).max() <= 2e-2),
                  f'max {err.max() * 1e3:.2f} ms, {100 * (err / te).max():.3f} per cent')

    ## float64 in, float64 out (issue #195): a gradient cube and a buried
    ## station of values float32 cannot hold; the times inside the start
    ## level against eq_start_ref to DTOL, the cube and stations= double,
    ## each double with the other float, and both float as the control
    zd  = -2 * d + d * np.arange(41)
    v64 = np.broadcast_to(np.where(zd >= 0, 3000.123456789 + 0.4321234567 * np.clip(zd, 0, None), 0.0),
                          (41, 41, 41)).copy()
    s64 = np.array([[1000.0000001234, 999.9999996543, 100.0000000123]])
    eax = [rsf.Axis(41, d, float(zd[0]), 'Depth', 'm'), rsf.Axis(41, d, 0.0, 'x', 'm'), rsf.Axis(41, d, 0.0, 'y', 'm')]
    sax = [rsf.Axis(3, 1.0, 0.0, None, None), rsf.Axis(1, 1.0, 0.0, None, None)]
    write_double(work / 'eq_v64.rsf', v64, eax)
    write_input(work / 'eq_v32.rsf', v64.astype('=f4'), eax)
    write_double(work / 'eq_s64.rsf', s64, sax)
    write_input(work / 'eq_s32.rsf', s64.astype('=f4'), sax)
    v32w, s32w = v64.astype('=f4').astype('=f8'), s64.astype('=f4').astype('=f8')
    for lab, vin, sin, vref, sref, fmt, tol in (
            ('a double cube and stations=', 'v64', 's64', v64, s64, 'native_double', DTOL),
            ('a float cube and a double stations=', 'v32', 's64', v32w, s64, 'native_double', DTOL),
            ('a double cube and a float stations=', 'v64', 's32', v64, s32w, 'native_double', DTOL),
            ('[control] a float cube and stations=', 'v32', 's32', v64, s64, 'native_float', None)):
        out = work / 'eq_tt64.rsf'
        p   = run(build, 'ttfield', f'stations={work / f"eq_{sin}.rsf"}', work / f'eq_{vin}.rsf', out=out)
        check(f'ttfield on {lab} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        check(f'ttfield on {lab} writes {fmt}', out_format(out) == fmt, out_format(out))
        ref, inner = eq_start_ref(vref, zd[0], d, tuple(sref[0]))
        got = read_output(out)[0].astype('=f8')
        err = np.abs(got[inner] - ref[inner])
        far = ref[inner] > 1e-3
        rel = (err[far] / ref[inner][far]).max()
        if tol is None:
            check(f'ttfield {lab}: narrowed, so its start misses the float64 times by more than 1e-9',
                  bool(inner.sum() > 100 and rel > 1e-9), f'{inner.sum()} nodes, max relative {rel:.3g}')
        else:
            check(f'ttfield on {lab}: the {inner.sum()} times inside the start level match numpy float64 to {tol:g}',
                  bool(inner.sum() > 100 and np.all(err <= tol * ref[inner])), f'max relative {rel:.3g}')

    ## the whole field in double: L1's gradient cube widened to double
    ## gives, narrowed, the float run's bytes on one level and on two,
    ## and holds times float32 cannot
    gcube, _ = eq_cube(work, 'gradient', cases[1][1])
    with rsf.create(work / 'eq_gradient64.rsf', axes=rsf.open(gcube).axes, data_format='native_double') as wr:
        wr.array[:] = read_output(gcube)
    for lab, extra in (('one level', []), ('two levels', ['fine=10', 'boxh=15', 'boxup=4', 'boxdown=20'])):
        o32, o64 = work / 'eq_ttg32.rsf', work / 'eq_ttg64.rsf'
        p1 = run(build, 'ttfield', f'stations={sta}', *extra, gcube, out=o32)
        p2 = run(build, 'ttfield', f'stations={sta}', *extra, work / 'eq_gradient64.rsf', out=o64)
        check(f'ttfield {lab} on the gradient cube, float and double, runs',
              p1.returncode == 0 and p2.returncode == 0, p1.stderr + p2.stderr)
        if p1.returncode != 0 or p2.returncode != 0:
            continue
        a, b = read_output(o32), read_output(o64)
        check(f'ttfield {lab}: the double field narrowed is the float field to the byte, and holds times float32 cannot',
              b.dtype == np.float64 and np.array_equal(b.astype('=f4'), a) and bool(np.any(b != b.astype('=f4'))),
              f'{b.dtype}, {int(np.sum(b.astype("=f4") != a))} nodes differ')
        check(f'ttfield {lab}: the double run counts on stderr what the float run counts',
              p1.stderr.split(' s on ')[-1] == p2.stderr.split(' s on ')[-1], p1.stderr + p2.stderr)

    ## a float run holds its fields as float (#195): forty stations of
    ## 41 x 41 x 41 nodes, and the double run's peak above the float
    ## run's by at least half the four bytes a node more it holds. both
    ## runs on one thread: every thread that takes a station adds its
    ## own marcher arrays to the peak, some 1.5 MB here, and with a
    ## thread a station how many take one differs from run to run, by
    ## more than the 11 MB between the two (on forty threads the
    ## difference ran from -0.9 to 27 MB, and a build that held the
    ## float run's fields as double passed twice in ten)
    many = eq_table(work, 'sta40', [(200.0 + 40.0 * k, 300.0 + 30.0 * k, 0.0) for k in range(40)])
    peaks = []
    keep  = os.environ.get('OMP_NUM_THREADS')
    try:
        os.environ['OMP_NUM_THREADS'] = '1'
        for c in (cube, work / 'eq_gradient64.rsf'):
            rc, rss = peak_rss(build, 'ttfield', [f'stations={many}', 'r0=2'], c, work / 'eq_ttmem.rsf')
            check(f'ttfield forty stations on {Path(c).name} runs', rc == 0, f'exit {rc}')
            peaks.append(rss)
    finally:
        if keep is None:
            os.environ.pop('OMP_NUM_THREADS', None)
        else:
            os.environ['OMP_NUM_THREADS'] = keep
    check('ttfield holds a float run\'s fields as float: on one thread its peak memory is below the double run\'s',
          peaks[1] - peaks[0] >= 0.5 * 4 * 40 * 41 ** 3, f'float peak {peaks[0]}, double peak {peaks[1]} bytes')


def eq_located_setup(build, work):
    """eight stations round a 1 km cube of 3000 m/s, the P fields and
    the S as vpvs; picks read from the fields at nodes, so that a node
    is an exact solution."""
    cube, zax = eq_cube(work, 'loc', lambda h: 3000.0 + 0.0 * h)
    stations = [(150, 150, 0), (1850, 150, 0), (150, 1850, 0), (1850, 1850, 0),
                (1000, 100, 0), (100, 1000, 0), (1900, 1000, 0), (1000, 1900, 0)]
    sta = eq_table(work, 'sta8', stations)
    ttp = work / 'eq_ttp.rsf'
    p = run(build, 'ttfield', f'stations={sta}', cube, out=ttp)
    return cube, zax, ttp, p


def eq_picks(f, zax, events, tau, ratio=1.75, d=50.0):
    """P and S picks of events at nodes from the field array (sta, y, x, depth)"""
    rows = []
    for e, (x, y, z) in enumerate(events):
        k, i, j = int(round((z - zax[0]) / d)), int(round(x / d)), int(round(y / d))
        for s in range(f.shape[0]):
            tp = float(f[s, j, i, k])
            rows.append((e, s, 0, tp + tau[e], 0.02))
            rows.append((e, s, 1, ratio * tp + tau[e], 0.04))
    return rows


def eq_tts(work, ttp, tag, o2=0.0):
    """the S fields as 1.75 times the P fields, the axes labelled another
    way and x starting at o2."""
    a = rsf.open(ttp).axes
    p = work / f'eq_tts_{tag}.rsf'
    write_input(p, 1.75 * read_output(ttp), [rsf.Axis(a[0].n, a[0].d, a[0].o, 'depth', 'm'),
                                            rsf.Axis(a[1].n, a[1].d, o2, 'X', 'm'),
                                            rsf.Axis(a[2].n, a[2].d, a[2].o, 'Y', 'm'),
                                            rsf.Axis(a[3].n, 1.0, 0.0, 'Station', None)])
    return p


def eq_missing(build, work, tool, ttp, cube, hypo, picks):
    """the tool run with each of its four input files missing in turn:
    whether every run ends in one line in the tool's name that names the
    file, and what the runs said."""
    gone = work / 'eq_gone.rsf'
    ok, said = True, ''
    for args in ([f'ttp={gone}', f'ground={cube}', f'hypo={hypo}', picks],
                 [f'ttp={ttp}', f'ground={gone}', f'hypo={hypo}', picks],
                 [f'ttp={ttp}', f'ground={cube}', f'hypo={gone}', picks],
                 [f'ttp={ttp}', f'ground={cube}', f'hypo={hypo}', gone]):
        p = run(build, tool, 'vpvs=1.75', *args, out=work / 'eq_x.rsf')
        ok = ok and (p.returncode != 0 and p.stderr.count('\n') == 1
                     and p.stderr.startswith(f'{tool}: ') and gone.name in p.stderr)
        said += p.stderr
    return ok, said


def test_hypoloc(build, work):
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('hypoloc L3 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f      = read_output(ttp).astype('=f8')
    events = [(1000.0, 1000.0, 600.0), (800.0, 1150.0, 450.0), (1200.0, 900.0, 900.0)]
    tau    = [0.05, -0.02, 0.0]
    picks  = eq_table(work, 'picks', eq_picks(f, zax, events, tau))
    rng    = np.random.default_rng(3)
    start  = np.array(events) + rng.uniform(-150, 150, (3, 3))
    hypo   = eq_table(work, 'start', start)

    ## L3: exact recovery from starts up to 150 m off on each axis
    out = work / 'eq_abs.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', picks, out=out)
    check('hypoloc L3 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(3, 13).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        check('hypoloc L3 every planted hypocentre within 0.5 m', bool(err.max() < 0.5), f'{err}')
        check('hypoloc L3 the origin shifts within 0.1 ms', bool(np.abs(h[:, 3] - tau).max() < 1e-4), f'{h[:, 3]}')
        check('hypoloc L3 every event converged with every pick weighed',
              bool((h[:, 8] == 1).all() and (h[:, 6] == 16).all()), f'{h[:, 6:9]}')

    ## L4: several starts: the same solutions, a narrow depth range, and the
    ## start kept in the table's order
    out = work / 'eq_multi.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}',
            'zstarts=200,1400', picks, out=out)
    check('hypoloc L4 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(3, 13).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        check('hypoloc L4 every planted hypocentre within 0.5 m from three starts', bool(err.max() < 0.5), f'{err}')
        check('hypoloc L4 the depth range of the near-best starts holds the depth within 1 m',
              bool(((h[:, 11] <= h[:, 2] + 1e-3) & (h[:, 12] >= h[:, 2] - 1e-3) & (h[:, 12] - h[:, 11] < 1.0)).all()),
              f'{h[:, [2, 11, 12]]}')
        check('hypoloc L4 the kept start is an index of the three', bool(np.isin(h[:, 10], (0, 1, 2)).all()), f'{h[:, 10]}')

    ## L6: refusals
    p = run(build, 'hypoloc', f'ttp={ttp}', f'ground={cube}', f'hypo={hypo}', picks, out=work / 'eq_x.rsf')
    check('hypoloc L6 refuses S picks without tts= or vpvs=',
          p.returncode != 0 and 'the picks hold S: give tts= or vpvs=' in p.stderr, p.stderr)
    far = eq_table(work, 'farpick', [(0, 9, 0, 0.5, 0.02)])
    p = run(build, 'hypoloc', f'ttp={ttp}', f'ground={cube}', f'hypo={hypo}', far, out=work / 'eq_x.rsf')
    check('hypoloc L6 refuses a station beyond the fields',
          p.returncode != 0 and 'beyond the 8 of ttp=' in p.stderr, p.stderr)
    ok, said = eq_missing(build, work, 'hypoloc', ttp, cube, hypo, picks)
    check('hypoloc L6 refuses a missing ttp=, ground=, hypo= or picks file in one line that names it', ok, said)
    p = run(build, 'hypoloc', f'ttp={ttp}', f'tts={eq_tts(work, ttp, "same")}', f'ground={cube}', f'hypo={hypo}',
            picks, out=work / 'eq_x.rsf')
    q = run(build, 'hypoloc', f'ttp={ttp}', f'tts={eq_tts(work, ttp, "off", o2=50.0)}', f'ground={cube}',
            f'hypo={hypo}', picks, out=work / 'eq_x.rsf')
    check('hypoloc L6 takes a tts= on the grid of ttp= under other labels and refuses one on another grid',
          p.returncode == 0 and q.returncode != 0 and 'tts= must have the stations and the grid of ttp=' in q.stderr,
          p.stderr + q.stderr)

    ## L9: the ground limit (#81). the events of L3 from the x and y of
    ## its starts, at the ground surface and on the limit below= under
    ## it, where the central vertical difference would reach into the air
    for name, z0 in (('at the ground surface', 0.0), ('on the ground limit', 25.0)):
        top = eq_table(work, 'topstart', np.c_[start[:, :2], np.full(3, z0)])
        out = work / 'eq_top.rsf'
        p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={top}', picks, out=out)
        check(f'hypoloc L9 runs from starts {name}', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(out).reshape(3, 13).astype('=f8')
            err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
            check(f'hypoloc L9 every planted hypocentre within 0.5 m and 0.1 ms from starts {name}, converged',
                  bool(err.max() < 0.5 and np.abs(h[:, 3] - tau).max() < 1e-4 and (h[:, 8] == 1).all()),
                  f'{err} {h[:, 3]} {h[:, 8]}')

    def refused(args, want):
        """whether hypoloc on L3's fields, given args, ends in one line that
        holds want, and what it said."""
        p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', *args, out=work / 'eq_x.rsf')
        return p.returncode != 0 and p.stderr.count('\n') == 1 and want in p.stderr, p.stderr

    ## L12: the faces of the grid (#84). x and y end at 2000 m and the
    ## depth at 1900 m: a start past them is refused and named
    for name, row, axis in (('past the last x node',      (2090.0, 1000.0,  600.0), 'x'),
                            ('before the first y node',   (1000.0,  -60.0,  600.0), 'y'),
                            ('below the last depth node', (1000.0, 1000.0, 1990.0), 'depth')):
        off = eq_table(work, 'offstart', np.r_[start[:1], [row], start[2:]])
        ok, said = refused([f'hypo={off}', picks], f'event 1 of hypo= starts off the grid of ttp= in {axis}')
        check(f'hypoloc L12 a start {name} is refused in one line that names the event and the axis', ok, said)
    ok, said = refused([f'hypo={hypo}', 'zstarts=200,2500', picks],
                       'zstarts= holds a start off the grid of ttp= in depth: 2500 m')
    check('hypoloc L12 a depth of zstarts= below the last depth node is refused in one line', ok, said)
    ## events on a face, on the bottom, on a corner, and one node from
    ## each face: the differences reach past the grid, the picks are exact
    edge   = [(2000.0, 1000.0, 600.0), (1000.0, 1000.0, 1900.0), (0.0, 0.0, 1900.0),
              (1950.0, 1000.0, 600.0), (1000.0, 1000.0, 1850.0)]
    inside = [(1850.0, 1100.0, 700.0), (1100.0, 1100.0, 1750.0), (150.0, 150.0, 1750.0),
              (1800.0, 1100.0, 700.0), (1100.0, 1100.0, 1700.0)]
    epicks = eq_table(work, 'edgepicks', eq_picks(f, zax, edge, [0.0] * len(edge)))
    out = work / 'eq_edge.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "edgestart", inside)}',
            epicks, out=out)
    check('hypoloc L12 runs for events on the faces of the grid', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(len(edge), 13).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(edge), axis=1)
        check('hypoloc L12 an event on a face, the bottom or a corner of the grid is found within 0.5 m, converged',
              bool(err.max() < 0.5 and (h[:, 8] == 1).all()), f'{err} {h[:, 8]}')
        check('hypoloc L12 no event ends off the grid',
              bool((h[:, :2] >= 0).all() and (h[:, :2] <= 2000).all() and (h[:, 2] <= 1900).all()), f'{h[:, :3]}')
    ## an event 100 m past the x face, its picks read from the fields of
    ## a cube four nodes wider: it is held on the face and has not converged
    wide, _ = eq_cube(work, 'wide', lambda h: 3000.0 + 0.0 * h, n2=45)
    ttw = work / 'eq_ttw.rsf'
    p = run(build, 'ttfield', f'stations={work / "eq_sta8.rsf"}', wide, out=ttw)
    check('hypoloc L12 the fields of the wider cube run', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        past   = [(2100.0, 1000.0, 600.0), (1000.0, 1000.0, 600.0)]
        ppicks = eq_table(work, 'pastpicks', eq_picks(read_output(ttw).astype('=f8'), zax, past, [0.0, 0.0]))
        pstart = eq_table(work, 'paststart', [(1900.0, 1100.0, 700.0), (1100.0, 900.0, 700.0)])
        out = work / 'eq_past.rsf'
        p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={pstart}', ppicks, out=out)
        check('hypoloc L12 runs for an event past the face', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(out).reshape(2, 13).astype('=f8')
            check('hypoloc L12 an event whose picks put it past a face stays on the face and is not marked converged',
                  bool(h[0, 0] == 2000.0 and h[0, 8] == 0 and h[1, 8] == 1 and '; converged 1,' in p.stderr),
                  f'{h[:, [0, 1, 2, 8]]} {p.stderr}')

    ## L13: no ground (#85). a band of columns without a velocity across
    ## the cube, as outside a model's coverage; no inf and no nan is written
    d13  = 100.0
    z13  = -d13 + d13 * np.arange(31)
    v    = np.broadcast_to(np.where(z13 >= 0, 3000.0, 0.0), (31, 31, 31)).astype('=f4').copy()
    v[:, 14:17, :] = np.nan
    band = work / 'eq_band.rsf'
    write_input(band, v, [rsf.Axis(31, d13, float(z13[0]), 'Depth', 'm'), rsf.Axis(31, d13, 0.0, 'x', 'm'),
                          rsf.Axis(31, d13, 0.0, 'y', 'm')])
    bsta = eq_table(work, 'sta13', [(300, 400, 0), (900, 2600, 0), (1100, 1300, 0), (700, 1900, 0), (1200, 700, 0),
                                    (200, 1500, 0), (1900, 500, 0), (2500, 2500, 0), (2100, 1400, 0), (2700, 900, 0),
                                    (1900, 2300, 0), (2800, 1700, 0)])
    ttb  = work / 'eq_ttb.rsf'
    p = run(build, 'ttfield', f'stations={bsta}', band, out=ttb)
    check('hypoloc L13 the fields of a cube with a band of columns without ground run', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        bev    = [(2000.0, 1500.0, 800.0), (2000.0, 1500.0, 800.0)]
        bpicks = eq_table(work, 'bandpicks', eq_picks(read_output(ttb).astype('=f8'), z13, bev, [0.0, 0.0], d=d13))
        over   = eq_table(work, 'bandover', [(2100.0, 1560.0, 700.0), (1500.0, 1560.0, 700.0)])
        p = run(build, 'hypoloc', f'ttp={ttb}', 'vpvs=1.75', f'ground={band}', f'hypo={over}', bpicks, out=work / 'eq_x.rsf')
        check('hypoloc L13 a start over a column with no ground is refused in one line that names the event',
              p.returncode != 0 and p.stderr.count('\n') == 1
              and 'event 1 of hypo= starts over a column of ground= with no ground' in p.stderr, p.stderr)
        ## from across the band the steps of event 1 head over it
        across = eq_table(work, 'bandacross', [(2100.0, 1560.0, 700.0), (1100.0, 1560.0, 700.0)])
        out = work / 'eq_band_abs.rsf'
        p = run(build, 'hypoloc', f'ttp={ttb}', 'vpvs=1.75', f'ground={band}', f'hypo={across}', bpicks, out=out)
        check('hypoloc L13 runs from a start across the band', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(out).reshape(2, 13).astype('=f8')
            check('hypoloc L13 every value written is finite, and numpy warned of nothing',
                  bool(np.isfinite(h).all()) and 'RuntimeWarning' not in p.stderr, f'{h} {p.stderr}')
            check('hypoloc L13 the event that cannot cross stays over ground and is not marked converged; the other is found',
                  bool(h[1, 0] < 1350.0 and h[1, 8] == 0 and h[0, 8] == 1
                       and np.linalg.norm(h[0, :3] - np.array(bev[0])) < 0.5),
                  f'{h[:, [0, 1, 2, 8]]}')
        for name, val, want in (('that is not a number', 'nan', 'air= must be finite'),
                                ('above every velocity', '1e9', 'every node of ground= is air: no velocity above air=')):
            p = run(build, 'hypoloc', f'ttp={ttb}', 'vpvs=1.75', f'ground={band}', f'hypo={across}', f'air={val}', bpicks,
                    out=work / 'eq_x.rsf')
            check(f'hypoloc L13 an air= {name} is refused in one line',
                  p.returncode != 0 and p.stderr.count('\n') == 1 and want in p.stderr, p.stderr)

    ## L14: fewer picks than unknowns (#87). the picks of event 0 of L3,
    ## all sixteen, then two of them, then three P picks
    rows  = eq_picks(f, zax, events[:1], [0.0])
    two   = [(1, *r[1:]) for r in rows if r[1] == 0]
    three = [(2, *r[1:]) for r in rows if r[1] in (0, 1, 2) and r[2] == 0]
    for name, tab, want in (('two picks',   rows + two + three,                             'event 1 has 2 picks'),
                            ('three picks', rows + [(1, *r[1:]) for r in rows] + three, 'event 2 has 3 picks'),
                            ('no pick',     rows + [(2, *r[1:]) for r in rows],         'event 1 has 0 picks')):
        ok, said = refused([f'hypo={hypo}', eq_table(work, 'fewpicks', tab)],
                           f'{want}: every event of hypo= needs four, one for each unknown')
        check(f'hypoloc L14 an event with {name} is refused in one line that names it and its count', ok, said)
    four = [r for r in rows if r[1] < 4 and r[2] == 0]
    out  = work / 'eq_four.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "fourstart", start[:1])}',
            eq_table(work, 'fourpicks', four), out=out)
    check('hypoloc L14 an event with four picks is located',
          p.returncode == 0 and bool(read_output(out).reshape(1, 13)[0, 6] == 4), p.stderr)

    ## L15: column 10, held at the ground (#91). with below=200, an event
    ## 600 m deep from a start at the surface, which the limit holds
    ## first and lets go, and an event 100 m deep, above the limit
    held   = [(1000.0, 1000.0, 600.0), (1000.0, 1000.0, 100.0)]
    hpicks = eq_table(work, 'heldpicks', eq_picks(f, zax, held, [0.0, 0.0]))
    hstart = eq_table(work, 'heldstart', [(1100.0, 900.0, 0.0), (1100.0, 900.0, 300.0)])
    out = work / 'eq_held.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hstart}', 'below=200', hpicks, out=out)
    check('hypoloc L15 runs with below=200', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(2, 13).astype('=f8')
        check('hypoloc L15 an event that left the ground limit and converged below it carries 0 in column 10',
              bool(abs(h[0, 2] - 600.0) < 0.5 and h[0, 8] == 1 and h[0, 9] == 0), f'{h[0]}')
        check('hypoloc L15 an event that ends on the ground limit carries 1 in column 10',
              bool(h[1, 2] == 200.0 and h[1, 9] == 1), f'{h[1]}')

    ## L17: fields that hold a nan or an inf (#118). ttfield writes none;
    ## a block of them about event 0 and its start, x and y 850 to 1150 m
    ## and 450 to 750 m deep, ended the run in a python traceback
    def damaged(tag, val, scale=1.0):
        """L3's fields times scale, val in the block, written beside them."""
        g = scale * read_output(ttp)
        g[:, 17:24, 17:24, 11:18] = val
        path = work / f'eq_tt_{tag}.rsf'
        write_input(path, g, list(rsf.open(ttp).axes))
        return path

    for name, args, want in (('a nan in ttp=', [f'ttp={damaged("nan", np.nan)}', 'vpvs=1.75'], 'ttp='),
                             ('an inf in ttp=', [f'ttp={damaged("inf", np.inf)}', 'vpvs=1.75'], 'ttp='),
                             ('a nan in tts=', [f'ttp={ttp}', f'tts={damaged("snan", np.nan, 1.75)}'], 'tts=')):
        out = work / 'eq_notfinite.rsf'
        p = run(build, 'hypoloc', *args, f'ground={cube}', f'hypo={hypo}', picks, out=out)
        check(f'hypoloc L17 {name} about an event is refused in one line that names the file and the event, and nothing is written',
              p.returncode != 0 and p.stderr.count('\n') == 1 and not out.exists()
              and p.stderr.startswith(f'hypoloc: {want} holds a value that is nan or inf where event 0 reads it'), p.stderr)
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=inf', f'ground={cube}', f'hypo={hypo}', picks, out=work / 'eq_x.rsf')
    check('hypoloc L17 a vpvs= that is not finite is refused in one line',
          p.returncode != 0 and p.stderr.count('\n') == 1 and 'vpvs= must be finite' in p.stderr, p.stderr)

    ## L18: h= and below= that are not a length (#119). h=inf and h=1e30
    ## left every event at its start, marked converged. the cube is 2000 m
    ## along each axis, so an h= past 1000 m has no point on the grid at
    ## its middle
    for arg, want in (('h=inf',     'h= must be finite'),
                      ('h=nan',     'h= must be finite'),
                      ('h=1e30',    'h= is 1e+30 m, more than half the 2000 m of ttp= along x'),
                      ('h=1001',    'h= is 1001 m, more than half the 2000 m of ttp= along x'),
                      ('below=inf', 'below= must be finite'),
                      ('below=nan', 'below= must be finite')):
        ok, said = refused([f'hypo={hypo}', arg, picks], want)
        check(f'hypoloc L18 {arg} is refused in one line', ok, said)
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'h=1000', picks,
            out=work / 'eq_x.rsf')
    check('hypoloc L18 an h= of half the extent of the fields is taken', p.returncode == 0, p.stderr)

    ## L23: a below= deeper than the fields (#122). the ground is at depth
    ## 0 and the last node 1900 m deep: the ground limit of below=5000 was
    ## 3100 m under that node, and every event was written there. under
    ## every column such a below= is refused; one on the grid is the limit
    ## as before; and under some columns only, a ground 500 m deeper over
    ## the events than elsewhere, it is taken and the limit there is the
    ## last node
    for arg in ('below=5000', 'below=1901'):
        ok, said = refused([f'hypo={hypo}', arg, picks], f'below= is {arg[6:]} m, deeper than the fields under every '
                           'column: their last node is 1900 m under the ground at most')
        check(f'hypoloc L23 {arg}, deeper than the fields under every column, is refused in one line', ok, said)
    for tag, gnd, arg, deep in (('[control] ', cube, 'below=1500', 1500.0),
                                ('under a ground 500 m deeper over the events ', eq_relief(work, 'relief'), 'below=1700', 1900.0)):
        out = work / 'eq_deep.rsf'
        p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={gnd}', f'hypo={hypo}', arg, picks, out=out)
        check(f'hypoloc L23 {tag}runs with {arg}', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(out).reshape(3, 13).astype('=f8')
            check(f'hypoloc L23 {tag}with {arg} every event is written {deep:g} m deep, on the grid of the fields',
                  bool((h[:, 2] == deep).all()), f'{h[:, 2]}')
            check(f'hypoloc L23 {tag}with {arg} every event is held at the ground, none is marked converged, and numpy '
                  f'warned of nothing',
                  bool((h[:, 9] == 1).all() and (h[:, 8] == 0).all()) and '; converged 0,' in p.stderr
                  and 'RuntimeWarning' not in p.stderr, f'{h[:, 8:10]} {p.stderr}')

    ## L19: picks at fewer than three stations (#117). P and S at two
    ## stations are four picks and leave a circle; the picks of event 0 of
    ## L3 again, then those of two of its stations, then of one, twice
    for name, tab, want in (('two stations', rows + [(1, *r[1:]) for r in rows if r[1] in (0, 1)] + [(2, *r[1:]) for r in rows],
                             'event 1 has picks at 2 stations'),
                            ('one station',  rows + [(1, *r[1:]) for r in rows] + 2 * [(2, *r[1:]) for r in rows if r[1] == 0],
                             'event 2 has picks at 1 station')):
        ok, said = refused([f'hypo={hypo}', eq_table(work, 'fewsta', tab)], f'{want}: every event of hypo= needs three')
        check(f'hypoloc L19 an event with four picks at {name} is refused in one line that names it and its stations', ok, said)
    out = work / 'eq_three.rsf'
    p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "threestart", start[:1])}',
            eq_table(work, 'threepicks', [r for r in rows if r[1] in (0, 1, 2)]), out=out)
    check('hypoloc L19 an event with P and S at three stations is found within 0.5 m, converged',
          p.returncode == 0 and bool(np.linalg.norm(read_output(out).reshape(1, 13)[0, :3] - np.array(events[0])) < 0.5
                                     and read_output(out).reshape(1, 13)[0, 8] == 1), p.stderr)

    ## L20: beside a column with no ground (#116, #470). L13's cube, east of
    ## its band, whose last column is x = 1600 m: its nodes are read from the
    ## cell next to it and, by a difference, from h= = 50 m further, up to
    ## x = 1750 m. an event that starts there, one that ends on the face of
    ## the band at x = 1700 m, and one clear of it. since #470 the column is
    ## a face: the differences there are one-sided and the steps cut at it,
    ## so all three are found and marked converged, and none is counted
    if ttb.exists():
        void   = [(2000.0, 1500.0, 800.0), (1700.0, 1500.0, 800.0), (2000.0, 1500.0, 800.0)]
        vpicks = eq_table(work, 'voidpicks', eq_picks(read_output(ttb).astype('=f8'), z13, void, [0.0] * 3, d=d13))
        vstart = eq_table(work, 'voidstart', [(1740.0, 1560.0, 700.0), (1900.0, 1560.0, 700.0), (2100.0, 1560.0, 700.0)])
        out = work / 'eq_void.rsf'
        p = run(build, 'hypoloc', f'ttp={ttb}', 'vpvs=1.75', f'ground={band}', f'hypo={vstart}', vpicks, out=out)
        check('hypoloc L20 runs beside the band', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(out).reshape(3, 13).astype('=f8')
            err = np.linalg.norm(h[:, :3] - np.array(void), axis=1)
            check('hypoloc L20 an event that starts or ends beside a column with no ground, on its face included, is found '
                  'within 0.5 m and marked converged, as one clear of it is',
                  bool((h[:, 8] == 1).all() and err.max() < 0.5), f'{h[:, [0, 1, 2, 8]]} {err}')
            check('hypoloc L20 the summary line counts no event beside a column with no ground',
                  '; converged 3,' in p.stderr and 'beside' not in p.stderr, p.stderr)

    ## L25: double through (issue #195). the picks, ttp= and tts= are the
    ## data: one of them double gives the locations and residout= as
    ## double, computed in double; ground= and hypo= are tables and do not
    ## decide. the events of L3 with 10 ms of noise on their picks, and
    ## fields moved by a nanosecond or two, values float32 cannot hold;
    ## each pick's residual is held to a trilinear reading of the fields
    ## in float64 at the location written, and column 6 to their median
    a25  = list(rsf.open(ttp).axes)
    r25  = np.array(eq_picks(f, zax, events, tau))
    r25[:, 3] += np.random.default_rng(25).normal(0, 0.01, len(r25))
    pk64 = work / 'eq_pk64.rsf'
    write_double(pk64, r25, [rsf.Axis(5, 1.0, 0.0, None, None), rsf.Axis(len(r25), 1.0, 0.0, None, None)])
    pk32 = eq_table(work, 'pk32', r25)
    g64  = f + 1e-9 * np.random.default_rng(26).uniform(1.0, 2.0, f.shape)
    tp64 = work / 'eq_ttp64.rsf'
    ts64 = work / 'eq_tts64.rsf'
    write_double(tp64, g64, a25)
    write_double(ts64, 1.75 * g64, a25)
    check('hypoloc L25 the double picks and fields hold values float32 cannot',
          bool(np.isfinite(g64).all() and (r25[:, 3] != r25[:, 3].astype('=f4')).all()
               and (g64 != g64.astype('=f4')).all()))
    t32 = r25[:, 3].astype('=f4').astype('=f8')
    for name, pk, tt, args, gp, gs in (
            ('double picks',              pk64, r25[:, 3], [f'ttp={ttp}', 'vpvs=1.75'],        f,   None),
            ('a double ttp=',             pk32, t32,       [f'ttp={tp64}', 'vpvs=1.75'],       g64, None),
            ('a double tts=',             pk32, t32,       [f'ttp={ttp}', f'tts={ts64}'],      f,   1.75 * g64),
            ('double picks and fields',   pk64, r25[:, 3], [f'ttp={tp64}', f'tts={ts64}'],     g64, 1.75 * g64)):
        out, rso = work / 'eq_abs64.rsf', work / 'eq_res64.rsf'
        p = run(build, 'hypoloc', *args, f'ground={cube}', f'hypo={hypo}', f'residout={rso}', pk, out=out)
        check(f'hypoloc L25 {name} writes the locations and residout= as native_double',
              p.returncode == 0 and out_format(out) == 'native_double' and out_format(rso) == 'native_double',
              p.stderr + ' '.join(out_format(x) for x in (out, rso) if x.exists()))
        if p.returncode != 0:
            continue
        h   = read_output(out).reshape(3, 13).astype('=f8')
        got = read_output(rso).astype('=f8')
        ref = np.empty(len(r25))
        for k, (e, s, ph) in enumerate(r25[:, :3].astype(int)):
            x, y, z = h[e, :3]
            tq      = eq_trilinear(gp, a25, x, y, z)[s] if ph == 0 or gs is None else eq_trilinear(gs, a25, x, y, z)[s]
            ref[k]  = tt[k] - h[e, 3] - (1.75 * tq if ph == 1 and gs is None else tq)
        check(f'hypoloc L25 {name}: each residual equals the fields read in float64 at the location written, '
              'to 1e-12 of the times', bool(np.abs(got - ref).max() <= 1e-12 * np.abs(tt).max()),
              f'{np.abs(got - ref).max()}')
        mis = np.array([np.median(np.abs(ref[r25[:, 0] == e])) for e in range(3)])
        check(f'hypoloc L25 {name}: the median absolute residual of each event equals theirs to 1e-12',
              bool(np.abs(h[:, 5] / mis - 1).max() < 1e-12), f'{h[:, 5]} against {mis}')
    ## [control] a double ground= and a double hypo= of the same values,
    ## with float picks and fields: native_float, the float run to the byte
    gd = work / 'eq_cube64.rsf'
    hd = work / 'eq_start64.rsf'
    write_double(gd, read_output(cube), list(rsf.open(cube).axes))
    write_double(hd, read_output(hypo), list(rsf.open(hypo).axes))
    outs = []
    for gnd, hyp, tag in ((cube, hypo, '32'), (gd, hd, '64')):
        out, rso = work / f'eq_ctl{tag}.rsf', work / f'eq_ctlr{tag}.rsf'
        p = run(build, 'hypoloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={gnd}', f'hypo={hyp}', f'residout={rso}', pk32, out=out)
        outs.append((p.returncode, p.stderr, out_format(out) if out.exists() else '', read_output(out).tobytes()
                     if out.exists() else b'', read_output(rso).tobytes() if rso.exists() else b''))
    check('hypoloc L25 [control] a double ground= and hypo= with float picks and fields write native_float, '
          'the float run to the byte', outs[0][0] == 0 and outs[1] == outs[0] and outs[1][2] == 'native_float',
          f'{outs[1][:3]} against {outs[0][:3]}')
    ## a known answer: fields linear in x, y and depth, which the
    ## trilinear reading holds exactly, and noise-free double picks of
    ## places and origin shifts float32 cannot hold. the search must
    ## end on them: the location to 1e-12 relative, the shift to 1e-12 s
    rl   = np.random.default_rng(28)
    ns   = f.shape[0]
    cl   = rl.uniform(0.2, 0.4, ns)
    sl   = rl.uniform(-4e-4, 4e-4, (ns, 3))
    zn   = a25[0].o + a25[0].d * np.arange(a25[0].n)
    xn   = a25[1].o + a25[1].d * np.arange(a25[1].n)
    yn   = a25[2].o + a25[2].d * np.arange(a25[2].n)
    lin  = (cl[:, None, None, None] + sl[:, 0, None, None, None] * xn[None, None, :, None]
            + sl[:, 1, None, None, None] * yn[None, :, None, None] + sl[:, 2, None, None, None] * zn[None, None, None, :])
    evl  = np.array(events) + [[0.123456789012, -0.987654321098, 0.314159265359],
                               [-0.271828182846, 0.577215664902, -0.141421356237],
                               [0.618033988750, -0.173205080757, 0.223606797750]]
    taul = np.array([0.0123456789012, -0.0098765432109, 0.0031415926535])
    rows = []
    for e in range(3):
        tq = cl + sl @ evl[e]
        for s in range(ns):
            rows += [(e, s, 0, tq[s] + taul[e], 0.02), (e, s, 1, 1.75 * tq[s] + taul[e], 0.04)]
    rows = np.array(rows)
    pkl, tpl, tsl = work / 'eq_pklin.rsf', work / 'eq_ttplin.rsf', work / 'eq_ttslin.rsf'
    write_double(pkl, rows, [rsf.Axis(5, 1.0, 0.0, None, None), rsf.Axis(len(rows), 1.0, 0.0, None, None)])
    write_double(tpl, lin, a25)
    write_double(tsl, 1.75 * lin, a25)
    check('hypoloc L25 the known places, shifts and picks hold values float32 cannot',
          bool((evl != evl.astype('=f4')).all() and (taul != taul.astype('=f4')).all()
               and (rows[:, 3] != rows[:, 3].astype('=f4')).all()))
    out = work / 'eq_lin64.rsf'
    p   = run(build, 'hypoloc', f'ttp={tpl}', f'tts={tsl}', f'ground={cube}', f'hypo={hypo}', pkl, out=out)
    check('hypoloc L25 on fields linear in x, y and depth writes native_double',
          p.returncode == 0 and out_format(out) == 'native_double', p.stderr)
    if p.returncode == 0:
        h   = read_output(out).reshape(3, 13).astype('=f8')
        err = np.linalg.norm(h[:, :3] - evl, axis=1) / np.linalg.norm(evl, axis=1)
        check('hypoloc L25 on fields linear in x, y and depth each event is found where it is to 1e-12 relative, '
              'its origin shift to 1e-12 s', bool(err.max() <= 1e-12 and np.abs(h[:, 3] - taul).max() <= 1e-12),
              f'{err} {h[:, 3] - taul}')


def test_ddreloc(build, work):
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('ddreloc L5 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f      = read_output(ttp).astype('=f8')
    events = [(1000.0, 1000.0, 600.0), (1050.0, 1000.0, 650.0), (950.0, 1050.0, 550.0),
              (1000.0, 950.0, 700.0), (1100.0, 1100.0, 600.0)]
    tau    = [0.0] * len(events)
    picks  = eq_table(work, 'ddpicks', eq_picks(f, zax, events, tau))
    rng    = np.random.default_rng(5)
    off    = rng.uniform(-40, 40, (len(events), 3))
    off   -= off.mean(0)
    start  = np.c_[np.array(events) + off, np.zeros(len(events))]
    hypo   = eq_table(work, 'ddstart', start)

    ## L5: zero-mean start errors come back out; the mean does not move
    out = work / 'eq_dd.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}',
            'mindt=4', 'niter=12', picks, out=out)
    check('ddreloc L5 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(len(events), 6).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        check('ddreloc L5 every event relocated', bool((h[:, 4] == 1).all()), f'{h[:, 4]}')
        check('ddreloc L5 every planted hypocentre within 1 m from starts 40 m off', bool(err.max() < 1.0), f'{err}')
        check('ddreloc L5 the mean position is held within 0.5 m',
              bool(np.abs(h[:, :3].mean(0) - start[:, :3].mean(0)).max() < 0.5),
              f'{h[:, :3].mean(0)} against {start[:, :3].mean(0)}')
        check('ddreloc L5 the header carries the rms and the pairs',
              'ddreloc_rms' in rsf.open(out).header and str(rsf.open(out).header.get('ddreloc_pairs')).strip('"') == '10',
              f'{rsf.open(out).header}')

    ## L6: refusals
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}',
            'minlnk=99', picks, out=work / 'eq_x.rsf')
    check('ddreloc L6 refuses when no pair shares minlnk= picks',
          p.returncode != 0 and 'no event pair shares minlnk= picks' in p.stderr, p.stderr)
    ok, said = eq_missing(build, work, 'ddreloc', ttp, cube, hypo, picks)
    check('ddreloc L6 refuses a missing ttp=, ground=, hypo= or picks file in one line that names it', ok, said)
    p = run(build, 'ddreloc', f'ttp={ttp}', f'tts={eq_tts(work, ttp, "same")}', f'ground={cube}', f'hypo={hypo}',
            picks, out=work / 'eq_x.rsf')
    q = run(build, 'ddreloc', f'ttp={ttp}', f'tts={eq_tts(work, ttp, "off", o2=50.0)}', f'ground={cube}',
            f'hypo={hypo}', picks, out=work / 'eq_x.rsf')
    check('ddreloc L6 takes a tts= on the grid of ttp= under other labels and refuses one on another grid',
          p.returncode == 0 and q.returncode != 0 and 'tts= must have the stations and the grid of ttp=' in q.stderr,
          p.stderr + q.stderr)

    ## L16: air= and the last guard (#113). an air= that is not a number,
    ## or that leaves no ground, was taken and every depth written as inf
    for name, val, want in (('that is not a number', 'nan', 'air= must be finite'),
                            ('above every velocity', '1e9', 'every node of ground= is air: no velocity above air=')):
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', f'air={val}',
                picks, out=work / 'eq_x.rsf')
        check(f'ddreloc L16 an air= {name} is refused in one line, in the words of hypoloc',
              p.returncode != 0 and p.stderr.count('\n') == 1 and want in p.stderr, p.stderr)
    ## no ground in the one column of event 0's node, which a step took it to from a start 30 m east, over the next
    ## column: its depth was written as inf. until #229 the column was the one under its hypo=, which is now left out.
    ## since #469 and #470 the column is a face: the start, whose time read the column's nodes, is put on it, and no
    ## step carries the event over the column
    col = lambda q: (int(round(q[1] / 50.0)), int(round(q[0] / 50.0)))
    v = read_output(cube).copy()
    v[col(events[0])] = np.nan
    hole = work / 'eq_hole.rsf'
    write_input(hole, v, list(rsf.open(cube).axes))
    s = start.copy()
    s[0, :2] = (events[0][0] + 30.0, events[0][1])
    out = work / 'eq_dd_hole.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={hole}', f'hypo={eq_table(work, "ddstep", s)}', 'mindt=4',
            picks, out=out)
    check('ddreloc L16 runs with event 0 drawn by its picks over a column with no ground, and says one line',
          p.returncode == 0 and p.stderr.count('\n') == 1 and 'RuntimeWarning' not in p.stderr, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(len(events), 6).astype('=f8')
        check('ddreloc L16 an event drawn over a column with no ground is kept off it, on its face, relocated, every value '
              'finite (#469)',
              bool(np.isfinite(h).all() and (h[:, 4] == 1).all()
                   and np.abs(h[0, :2] - np.array(events[0][:2])).max() >= 50.0 - 1e-3), f'{h}')
        ## the events written on the face of that column, x or y 50 m from its node and the other within 50 m of it, are
        ## held there and counted, as at a face of the grid (#470): event 0 and the two its rows draw there
        on = ((np.abs(np.abs(h[:, :2] - np.array(events[0][:2])) - 50.0) <= 1e-3)
              & (np.abs(h[:, 1::-1] - np.array(events[0][1::-1])) <= 50.0 + 1e-3)).any(axis=1)
        check('ddreloc L16 the summary line counts the events held on the face of a column with no ground, event 0 among '
              'them',
              bool(on[0]) and int(on.sum()) == 3
              and p.stderr.rstrip().endswith(f'; {int(on.sum())} held on the face of a column with no ground'),
              f'{h[:, :2]} {p.stderr}')
    ## an event of hypo= over a column with no ground (#229) met that guard too, after a line of numpy's warning, and
    ## stopped the run. it is left out as an event off the grid is (L24): written as given, and counted. the start
    ## errors of the other four have zero mean, so they come back as the five of L5 do
    resth  = [1, 2, 3, 4]
    offh   = off.copy()
    offh[resth] -= offh[resth].mean(0)
    s = np.c_[np.array(events) + offh, np.zeros(len(events))]
    v = read_output(cube).copy()
    v[col(s[0])] = np.nan
    write_input(hole, v, list(rsf.open(cube).axes))
    out = work / 'eq_dd_void.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={hole}', f'hypo={eq_table(work, "ddvoid", s)}', 'mindt=4',
            'niter=12', picks, out=out)
    check('ddreloc L16 runs with event 0 of hypo= over a column with no ground, and says one line',
          p.returncode == 0 and p.stderr.count('\n') == 1, p.stderr)
    if p.returncode == 0:
        h   = read_output(out).reshape(len(events), 6).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        ## events 1 to 3, 50 m from that column, are on its face: since #470 their differences there are one-sided and
        ## they are not counted as beside it, which #229 did
        check('ddreloc L16 an event of hypo= over a column with no ground is not relocated: written as given, with no row '
              'of weight, and counted',
              bool((h[:, 4] == (0, 1, 1, 1, 1)).all() and h[0, 5] == 0 and np.array_equal(h[0, :4], s[0].astype('=f4')))
              and '4 of 5 events relocated' in p.stderr
              and re.search(r'; 1 of hypo= over a column with no ground, written as given'
                            r'(; \d held on the face of a column with no ground)?$', p.stderr.rstrip()) is not None,
              f'{h} {p.stderr}')
        check('ddreloc L16 with an event of hypo= over a column with no ground the other four are within 1 m of their '
              'planted hypocentres', bool(err[resth].max() < 1.0), f'{err}')
        check('ddreloc L16 an event of hypo= over a column with no ground is in no pair: the summary line counts the 6 '
              'pairs and the 96 differential times of the other four',
              'from 6 pairs and 96 differential times' in p.stderr, p.stderr)
    ## every event of hypo= over such a column, and three of them with two off the grid: refused, and counted by kind
    for name, deep, want in (('over a column with no ground', (), 'over a column of ground= with no ground'),
                             ('over a column with no ground or off the grid', (1, 4),
                              'off the grid of ttp= or over a column of ground= with no ground')):
        v = read_output(cube).copy()
        for q in s:
            v[col(q)] = np.nan
        write_input(hole, v, list(rsf.open(cube).axes))
        t = s.copy()
        t[list(deep), 2] = 1990.0
        out = work / 'eq_dd_allvoid.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={hole}', f'hypo={eq_table(work, "ddallvoid", t)}',
                'mindt=4', picks, out=out)
        check(f'ddreloc L16 with every event of hypo= {name} the run is refused in one line that counts them, and nothing '
              'is written',
              p.returncode != 0 and p.stderr.count('\n') == 1 and not out.exists()
              and f'5 of the 5 events of hypo= are {want}, and no pair is left without one' in p.stderr, p.stderr)
    ## beside a column with no ground (#229, #470): times were interpolated across such columns, whose nodes hold no
    ## travel time (D12), and an event within a node spacing plus h= of one was written 9 to 15 m off by ddreloc and
    ## 15 to 18 m off by hypoloc. since #470 the column is a face in both tools. no ground at x of 400 m or less, so
    ## x = 450 m is the face; two events on it and three at 600 and 650 m, their picks read from the fields at the
    ## nodes, from the starts of L5, the start of event 2 inside the cell next to the column. both tools find all five
    ## as on the same cube all ground, and count none as beside
    stav = eq_table(work, 'ddstav', [(700, 150, 0), (1850, 150, 0), (700, 1850, 0), (1850, 1850, 0),
                                      (1000, 100, 0), (650, 1000, 0), (1900, 1000, 0), (1000, 1900, 0)])
    v = read_output(cube).copy()
    v[:, :9, :] = np.nan
    voidx = work / 'eq_voidx.rsf'
    write_input(voidx, v, list(rsf.open(cube).axes))
    evb = [(450.0, 1000.0, 600.0), (600.0, 1000.0, 650.0), (450.0, 1050.0, 550.0), (600.0, 950.0, 700.0),
           (650.0, 1100.0, 600.0)]
    sb  = np.c_[np.array(evb) + off, np.zeros(len(evb))]
    for tag, gnd in (('', voidx), ('[control] ', cube)):
        ttv = work / 'eq_ddttv.rsf'
        q = run(build, 'ttfield', f'stations={stav}', gnd, out=ttv)
        out = work / 'eq_dd_beside.rsf'
        p = run(build, 'ddreloc', f'ttp={ttv}', 'vpvs=1.75', f'ground={gnd}', f'hypo={eq_table(work, "ddbeside", sb)}',
                'mindt=4', 'niter=12', eq_table(work, 'ddbesidepicks', eq_picks(read_output(ttv).astype('=f8'), zax, evb, tau)),
                out=out)
        check(f'ddreloc L16 {tag}runs with events beside columns with no ground', q.returncode == 0 and p.returncode == 0,
              q.stderr + p.stderr)
        if p.returncode != 0:
            continue
        h = read_output(out).reshape(len(evb), 6).astype('=f8')
        check(f'ddreloc L16 {tag}events on and near the face of columns with no ground are relocated within 0.01 m of '
              'where they are, and none is counted as beside one',
              bool((h[:, 4] == 1).all() and np.linalg.norm(h[:, :3] - np.array(evb), axis=1).max() < 0.01)
              and p.stderr.count('\n') == 1 and 'beside' not in p.stderr, f'{h[:, :5]} {p.stderr}')
        out = work / 'eq_abs_beside.rsf'
        p = run(build, 'hypoloc', f'ttp={ttv}', 'vpvs=1.75', f'ground={gnd}', f'hypo={eq_table(work, "absbeside", sb[:, :3])}',
                eq_table(work, 'ddbesidepicks', eq_picks(read_output(ttv).astype('=f8'), zax, evb, tau)), out=out)
        check(f'hypoloc L20 {tag}events on and near the face of columns with no ground are found within 0.01 m of where '
              'they are, converged, and none is counted as beside one',
              p.returncode == 0 and bool((read_output(out).reshape(len(evb), 13)[:, 8] == 1).all()
                                         and np.linalg.norm(read_output(out).reshape(len(evb), 13)[:, :3].astype('=f8')
                                                            - np.array(evb), axis=1).max() < 0.01)
              and 'beside' not in p.stderr, p.stderr)

    ## L24: the faces of the grid (#112, #122). x and y end at 2000 m and
    ## the depth at 1900 m. an event of hypo= off the grid took part with
    ## times read at the face and drew every event of L5 some 500 m off:
    ## it is left out, written as given, and the other four, whose start
    ## errors have zero mean, come back as the five of L5 do
    rest   = [0, 1, 2, 4]
    off4   = off.copy()
    off4[rest] -= off4[rest].mean(0)
    for tag, name, col, val in (('', 'below the last depth node', 2, 1990.0), ('', 'past the last x node', 0, 2090.0),
                                ('', 'before the first y node', 1, -60.0), ('[control] ', 'on the grid', 2, 700.0 + off4[3, 2])):
        s = np.c_[np.array(events) + off4, np.zeros(len(events))]
        s[3, col] = val
        out = work / 'eq_dd_off.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "ddoff", s)}',
                'mindt=4', 'niter=12', picks, out=out)
        check(f'ddreloc L24 {tag}runs with event 3 of hypo= {name}', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        h   = read_output(out).reshape(len(events), 6).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        npair = str(rsf.open(out).header.get('ddreloc_pairs')).strip('"')
        if tag:
            check('ddreloc L24 [control] with every event of hypo= on the grid, every event is relocated',
                  bool((h[:, 4] == 1).all()) and '5 of 5 events relocated' in p.stderr, f'{h[:, 4]} {p.stderr}')
            check('ddreloc L24 [control] with every event of hypo= on the grid, the ten pairs and their 160 differential '
                  'times are counted', npair == '10' and 'from 10 pairs and 160 differential times' in p.stderr,
                  f'{npair} {p.stderr}')
            continue
        ## the event left out was paired all the same (#229), and its 4 pairs and 64 rows counted
        check(f'ddreloc L24 an event of hypo= {name} is in no pair: the header and the summary line count the 6 pairs and '
              'the 96 differential times of the other four',
              npair == '6' and 'from 6 pairs and 96 differential times' in p.stderr, f'{npair} {p.stderr}')
        check(f'ddreloc L24 an event of hypo= {name} is not relocated: written as given, with no row of weight, and counted',
              bool((h[:, 4] == (1, 1, 1, 0, 1)).all() and h[3, 5] == 0 and np.array_equal(h[3, :4], s[3].astype('=f4')))
              and '4 of 5 events relocated' in p.stderr, f'{h} {p.stderr}')
        check(f'ddreloc L24 with an event of hypo= {name} the other four are within 1 m of their planted hypocentres',
              bool(err[rest].max() < 1.0), f'{err}')
    ## an event left out took a neighbour's place (#229). with maxngh=1 every event takes its nearest neighbour, found
    ## from pairhypo=, the planted positions, where event 0 is the nearest of events 1 and 2. given below the last
    ## node by hypo=, it left event 2 in no other pair, with no row of weight: not relocated
    pk = read_output(picks).reshape(-1, 5)
    ph = eq_table(work, 'ddnear', np.array(events))
    for tag, depth, want, nrow in (('', 1990.0, '4 of 5 events relocated from 3 pairs and 48 differential times', 48),
                                   ('[control] ', start[0, 2], '5 of 5 events relocated from 4 pairs and 64 differential times',
                                    64)):
        s = start.copy()
        s[0, 2] = depth
        out, rows = work / 'eq_dd_place.rsf', work / 'eq_dd_place_rows.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "ddplace", s)}',
                f'pairhypo={ph}', 'maxngh=1', 'mindt=4', 'niter=12', f'pairsout={rows}', picks, out=out)
        check(f'ddreloc L24 {tag}runs with maxngh=1, the pairs found from pairhypo=', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        h  = read_output(out).reshape(len(events), 6).astype('=f8')
        r  = read_output(rows).reshape(-1, 2).astype(int)
        ev = pk[r, 0].astype(int)
        if tag:
            check('ddreloc L24 [control] with event 0 of hypo= on the grid and maxngh=1, the four pairs of the nearest '
                  'neighbours are found, two of them with event 0, and every event is relocated',
                  bool((h[:, 4] == 1).all() and len(r) == nrow and int((ev == 0).any(axis=1).sum()) == 32) and want in p.stderr,
                  f'{h[:, 4]} {len(r)} {p.stderr}')
            continue
        check('ddreloc L24 an event of hypo= off the grid takes no neighbour\'s place: with maxngh=1 the event nearest it '
              'pairs with the next one and is relocated',
              bool((h[:, 4] == (0, 1, 1, 1, 1)).all() and (h[1:, 5] >= 16).all()) and want in p.stderr, f'{h[:, 4:]} {p.stderr}')
        check('ddreloc L24 pairsout= holds no row of an event of hypo= off the grid',
              bool(len(r) == nrow and not (ev == 0).any()), f'{len(r)} rows, {int((ev == 0).any(axis=1).sum())} of event 0')
    s = np.c_[np.array(events) + off, np.zeros(len(events))]
    s[:, 2] = 1990.0
    out = work / 'eq_dd_alloff.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={eq_table(work, "ddalloff", s)}',
            'mindt=4', picks, out=out)
    check('ddreloc L24 with every event of hypo= off the grid the run is refused in one line, and nothing is written',
          p.returncode != 0 and p.stderr.count('\n') == 1 and not out.exists()
          and '5 of the 5 events of hypo= are off the grid of ttp=, and no pair is left without one' in p.stderr, p.stderr)
    ## an event whose picks put it 100 m past a face, read from the fields
    ## of a cube four nodes larger on that axis, from a start on the grid:
    ## it was written off the grid as relocated, 378 m past the x face and
    ## 369 m below the bottom. what the face cuts from its step is given
    ## back to the other four (#229), which were written 88 to 94 m and 100
    ## to 102 m from where they are. by the bottom the four then leave the
    ## fifth too few rows of weight, and it is written as given, on the face
    for name, kw, col, face, far, held in (('past the x face',  dict(n2=45), 0, 2000.0, (2100.0, 1100.0,  600.0), True),
                                           ('below the bottom', dict(n1=45), 2, 1900.0, (1100.0, 1100.0, 2000.0), False)):
        big, _ = eq_cube(work, 'ddbig', lambda h: 3000.0 + 0.0 * h, **kw)
        ttb    = work / 'eq_ddttb.rsf'
        p = run(build, 'ttfield', f'stations={work / "eq_sta8.rsf"}', big, out=ttb)
        check(f'ddreloc L24 the fields of the larger cube run, for an event {name}', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        near = [list(e) for e in events[:4]] + [list(far)]
        for e in near[:4]:
            e[col] = face - 100.0 + (e[col] - events[0][col])
        s    = np.clip(np.array(near) + off, [0.0, 0.0, 25.0], [2000.0, 2000.0, 1900.0])
        pp   = eq_table(work, 'ddpastpicks', eq_picks(read_output(ttb).astype('=f8'), zax, near, tau))
        out  = work / 'eq_dd_past.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}',
                f'hypo={eq_table(work, "ddpast", np.c_[s, np.zeros(len(near))])}', 'mindt=4', 'niter=12', pp, out=out)
        check(f'ddreloc L24 runs for an event whose picks put it {name}', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h   = read_output(out).reshape(len(near), 6).astype('=f8')
            err = np.linalg.norm(h[:4, :3] - np.array(near[:4]), axis=1)
            check(f'ddreloc L24 an event whose picks put it {name} is written on the face, and no event is off the grid',
                  bool(h[4, col] == face and (h[:, :2] >= 0).all() and (h[:, :2] <= 2000).all()
                       and (h[:, 2] <= 1900).all()), f'{h[:, :5]}')
            if held:
                ## the output said nothing of it (#229): the summary line counts the events held
                check(f'ddreloc L24 an event whose picks put it {name} is relocated and counted as held on a face of the '
                      'grid',
                      bool((h[:, 4] == 1).all()) and p.stderr.count('\n') == 1
                      and p.stderr.rstrip().endswith('; 1 held on a face of the grid of the fields'), f'{h[:, 4]} {p.stderr}')
            else:
                check(f'ddreloc L24 an event whose picks put it {name} leaves the system, and is written as hypo= gives it',
                      bool((h[:, 4] == (1, 1, 1, 1, 0)).all() and np.array_equal(h[4, :3], s[4].astype('=f4')))
                      and '4 of 5 events relocated' in p.stderr and 'held' not in p.stderr, f'{h[:, 4]} {p.stderr}')
            check(f'ddreloc L24 with an event whose picks put it {name} the other four are within 15 m of where they are, '
                  'what the face cut being given back to them', bool(err.max() < 15.0), f'{err}')
    ## a share was given past maxstep= (#229): four events whose picks put them 100 m past the x face, held on it, and a
    ## fifth inside, maxstep=20 and one iteration. the fifth took what the face cut from the four and moved 30.0 m,
    ## against its own step; with twelve iterations it was driven onto the face, 134 m off
    big, _ = eq_cube(work, 'ddbig', lambda h: 3000.0 + 0.0 * h, n2=45)
    ttb    = work / 'eq_ddttb.rsf'
    run(build, 'ttfield', f'stations={work / "eq_sta8.rsf"}', big, out=ttb)
    four = [(2100.0, 1000.0, 600.0), (2100.0, 1050.0, 650.0), (2100.0, 950.0, 550.0), (2100.0, 1100.0, 700.0),
            (1900.0, 1000.0, 600.0)]
    s    = np.clip(np.array(four) + off, [0.0, 0.0, 25.0], [2000.0, 2000.0, 1900.0])
    pp   = eq_table(work, 'ddfourpicks', eq_picks(read_output(ttb).astype('=f8'), zax, four, tau))
    for n, what in ((1, 'no event moves further than maxstep=20 in one iteration'),
                    (12, 'the event inside is not driven onto the face, and is within 25 m of where it is')):
        out = work / 'eq_dd_four.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}',
                f'hypo={eq_table(work, "ddfour", np.c_[s, np.zeros(len(four))])}', 'mindt=4', f'niter={n}', 'maxstep=20', pp,
                out=out)
        check(f'ddreloc L24 runs with four events held on the x face and maxstep=20, niter={n}', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        h  = read_output(out).reshape(len(four), 6).astype('=f8')
        mv = np.linalg.norm(h[:, :3] - s, axis=1)
        ok = mv.max() <= 20.0 + 1e-3 if n == 1 else (h[4, 0] < 2000.0 and np.linalg.norm(h[4, :3] - four[4]) < 25.0)
        check(f'ddreloc L24 with four events held on the x face and maxstep=20, {what}', bool(ok and (h[:, 4] == 1).all()),
              f'{mv} {h[:, :5]}')
    ## a cut step moved the centroid (#229): one of five events on the x
    ## face itself, its start inside, exact picks. the face cut its step
    ## and the five were written 3.2 to 3.7 m off, there still with niter=60
    xin  = [(1900.0, 1000.0, 600.0), (1950.0, 1000.0, 650.0), (1850.0, 1050.0, 550.0), (1900.0, 950.0, 700.0),
            (2000.0, 1100.0, 600.0)]
    s    = np.array(xin) + off
    s[4, 0] = 2000.0 - abs(off[4, 0])
    out  = work / 'eq_dd_onface.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}',
            f'hypo={eq_table(work, "ddonface", np.c_[s, np.zeros(len(xin))])}', 'mindt=4', 'niter=12',
            eq_table(work, 'ddonfacepicks', eq_picks(f, zax, xin, tau)), out=out)
    check('ddreloc L24 runs with an event on the x face itself', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h   = read_output(out).reshape(len(xin), 6).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(xin), axis=1)
        check('ddreloc L24 with an event on the x face itself and exact picks every event is within 0.1 m of where it is, '
              'and the centroid of the starts is held within 0.1 m',
              bool(err.max() < 0.1 and np.abs(h[:, :3].mean(0) - s.mean(0)).max() < 0.1 and (h[:, 4] == 1).all()),
              f'{err} {h[:, :3].mean(0)} {s.mean(0)}')
    ## a below= deeper than the fields (#122): refused under every column,
    ## and under some columns only the limit is their last node
    for arg in ('below=5000', 'below=1901'):
        out = work / 'eq_dd_deep.rsf'
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', arg, picks, out=out)
        check(f'ddreloc L24 {arg}, deeper than the fields under every column, is refused in one line, and nothing is written',
              p.returncode != 0 and p.stderr.count('\n') == 1 and not out.exists()
              and f'below= is {arg[6:]} m, deeper than the fields under every column: their last node is 1900 m under the '
              'ground at most' in p.stderr, p.stderr)
    out = work / 'eq_dd_relief.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={eq_relief(work, "ddrelief")}', f'hypo={hypo}', 'mindt=4',
            'below=1700', picks, out=out)
    check('ddreloc L24 runs with below=1700 under a ground 500 m deeper over the cluster', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(len(events), 6).astype('=f8')
        check('ddreloc L24 with below=1700, too deep under the cluster only, every event is written 1900 m deep, on the last '
              'node of the fields', bool((h[:, 2] == 1900.0).all()), f'{h[:, 2]}')
        check('ddreloc L24 with below=1700, too deep under the cluster only, the five events are counted as held on a face',
              p.stderr.rstrip().endswith('; 5 held on a face of the grid of the fields'), p.stderr)
    ## held on the ground limit (#229): with below=650 over the cluster of L5, 550 to 700 m deep, no event is written
    ## above the limit, and those written on it, relocated, are counted; no event of L5 itself is held [control]
    out = work / 'eq_dd_limit.rsf'
    p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', 'niter=12', 'below=650',
            picks, out=out)
    q = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', 'niter=12', picks,
            out=work / 'eq_dd_free.rsf')
    check('ddreloc L24 runs with below=650, a ground limit inside the cluster', p.returncode == 0 and q.returncode == 0,
          p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        h   = read_output(out).reshape(len(events), 6).astype('=f8')
        n   = int(((h[:, 2] == 650.0) & (h[:, 4] == 1)).sum())
        check('ddreloc L24 with below=650 the events written on the ground limit, relocated, are counted as held on it, and '
              'none as held on a face',
              bool(n >= 1 and (h[:, 2] >= 650.0).all()) and p.stderr.rstrip().endswith(f'; {n} held on the ground limit')
              and 'on a face' not in p.stderr, f'{h[:, 2]} {h[:, 4]} {p.stderr}')
        ## what the limit cuts is given back to the others (#229): the events 650 and 700 m deep were written 81 to
        ## 93 m deeper than they are
        err = np.linalg.norm(h[:, :3] - np.array(events), axis=1)
        check('ddreloc L24 with below=650 the events 650 and 700 m deep are within 5 m of where they are, what the limit '
              'cut from the others being given back', bool(err[[1, 3]].max() < 5.0), f'{err}')
        check('ddreloc L24 [control] with no event on a face or on the ground limit the summary line counts none as held',
              'held' not in q.stderr and '5 of 5 events relocated' in q.stderr, q.stderr)

    ## L17: fields that hold a nan or an inf (#118). a block of them about
    ## the cluster, in every field and in one of the eight: the rows that
    ## read it lost their weight and the run went on without a word
    for name, sta in (('every field', slice(None)), ('one field of eight', 0)):
        g = read_output(ttp).copy()
        g[sta, 17:24, 17:24, 11:18] = np.nan
        bad = work / 'eq_tt_ddnan.rsf'
        write_input(bad, g, list(rsf.open(ttp).axes))
        out = work / 'eq_dd_notfinite.rsf'
        p = run(build, 'ddreloc', f'ttp={bad}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', picks, out=out)
        check(f'ddreloc L17 a nan in {name} of ttp= about the events is refused in one line that names the file and the event',
              p.returncode != 0 and p.stderr.count('\n') == 1 and not out.exists()
              and p.stderr.startswith('ddreloc: ttp= holds a value that is nan or inf where event 0 reads it'), p.stderr)

    ## L18: h= and below= that are not a length (#119): the refusals of
    ## hypoloc, the model being opened and below= read by the same routines
    for arg, want in (('h=inf',     'h= must be finite'),
                      ('h=1e30',    'h= is 1e+30 m, more than half the 2000 m of ttp= along x'),
                      ('h=1001',    'h= is 1001 m, more than half the 2000 m of ttp= along x'),
                      ('below=inf', 'below= must be finite')):
        p = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'mindt=4', arg, picks,
                out=work / 'eq_x.rsf')
        check(f'ddreloc L18 {arg} is refused in one line',
              p.returncode != 0 and p.stderr.count('\n') == 1 and want in p.stderr, p.stderr)

    ## L25: double through (issue #195). the picks, ttp=, tts= and hypo=
    ## are the data: one of them double gives the relocations and
    ## pairsout= as double; ground=, pairhypo= and pairs= are tables and do
    ## not decide. the five events of L5 moved off the nodes by amounts
    ## float32 cannot hold, their picks read from fields moved by a
    ## nanosecond or two at those places in float64, and hypo= the places
    ## and shifts themselves: at that exact solution each event is written
    ## where it is to 1e-12, and event 3, given 90 m below the last node,
    ## exactly as given
    a25  = list(rsf.open(ttp).axes)
    g64  = f + 1e-9 * np.random.default_rng(27).uniform(1.0, 2.0, f.shape)
    tp64 = work / 'eq_ddttp64.rsf'
    write_double(tp64, g64, a25)
    ev64 = np.array(events) + np.random.default_rng(28).uniform(-20, 20, (len(events), 3)) + 1e-7 * np.pi
    tu64 = np.random.default_rng(29).uniform(-0.05, 0.05, len(events))
    r25  = []
    for e, (x, y, z) in enumerate(ev64):
        tp = eq_trilinear(g64, a25, x, y, z)
        for s in range(len(tp)):
            r25 += [(e, s, 0, tp[s] + tu64[e], 0.02), (e, s, 1, 1.75 * tp[s] + tu64[e], 0.04)]
    r25  = np.array(r25)
    pax  = [rsf.Axis(5, 1.0, 0.0, None, None), rsf.Axis(len(r25), 1.0, 0.0, None, None)]
    hy64 = np.c_[ev64, tu64]
    hy64[3, 2] = 1990.0 + 1e-7 * np.pi
    hax  = [rsf.Axis(4, 1.0, 0.0, None, None), rsf.Axis(len(events), 1.0, 0.0, None, None)]
    pk64, hd64 = work / 'eq_ddpk64.rsf', work / 'eq_ddhypo64.rsf'
    write_double(pk64, r25, pax)
    write_double(hd64, hy64, hax)
    pk32, hd32 = eq_table(work, 'ddpk32', r25), eq_table(work, 'ddhypo32', hy64)
    check('ddreloc L25 the double picks, fields and hypo= hold values float32 cannot',
          bool((r25[:, 3] != r25[:, 3].astype('=f4')).all() and (g64 != g64.astype('=f4')).all()
               and (hy64 != hy64.astype('=f4')).all()))
    rest = [0, 1, 2, 4]
    dd   = [f'ground={cube}', 'vpvs=1.75', 'mindt=4']
    out, ps64 = work / 'eq_dd64.rsf', work / 'eq_ddrows64.rsf'
    p = run(build, 'ddreloc', f'ttp={tp64}', f'hypo={hd64}', *dd, f'pairsout={ps64}', pk64, out=out)
    check('ddreloc L25 double picks, ttp= and hypo= write the relocations and pairsout= as native_double',
          p.returncode == 0 and out_format(out) == 'native_double' and out_format(ps64) == 'native_double',
          p.stderr + ' '.join(out_format(x) for x in (out, ps64) if x.exists()))
    if p.returncode == 0:
        h = read_output(out).reshape(len(events), 6).astype('=f8')
        check('ddreloc L25 at the exact solution each event on the grid is relocated and written where it is, '
              'to 1e-12, its origin shift to 1e-12 s',
              bool((h[rest, 4] == 1).all() and np.allclose(h[rest, :3], hy64[rest, :3], rtol=1e-12, atol=0)
                   and np.abs(h[rest, 3] - hy64[rest, 3]).max() < 1e-12),
              f'{np.abs(h[rest, :3] / hy64[rest, :3] - 1).max()} {np.abs(h[rest, 3] - hy64[rest, 3]).max()} {h[:, 4]}')
        check('ddreloc L25 the event below the last node is written exactly as hypo= gives it, not relocated',
              bool(np.array_equal(h[3, :4], hy64[3]) and h[3, 4] == 0 and h[3, 5] == 0), f'{h[3]} against {hy64[3]}')
        ## the rows found, given back as pairs=: the same run to the byte
        q = run(build, 'ddreloc', f'ttp={tp64}', f'hypo={hd64}', *dd, f'pairs={ps64}', pk64, out=work / 'eq_dd64b.rsf')
        check('ddreloc L25 the double rows of pairsout=, given back as pairs=, give the same relocation to the byte',
              q.returncode == 0 and read_output(work / 'eq_dd64b.rsf').tobytes() == read_output(out).tobytes(), q.stderr)
    ## one data input double among float ones: double out
    for name, args, pk in (('double picks',   [f'ttp={ttp}', 'vpvs=1.75', f'hypo={hd32}'],                  pk64),
                           ('a double ttp=',  [f'ttp={tp64}', 'vpvs=1.75', f'hypo={hd32}'],                 pk32),
                           ('a double hypo=', [f'ttp={ttp}', 'vpvs=1.75', f'hypo={hd64}'],                  pk32),
                           ('a double tts=',  [f'ttp={ttp}', f'tts={eq_tts64(work, ttp)}', f'hypo={hd32}'], pk32)):
        out = work / 'eq_ddmix.rsf'
        p = run(build, 'ddreloc', *args, f'ground={cube}', 'mindt=4', pk, out=out)
        check(f'ddreloc L25 {name} among float inputs writes native_double',
              p.returncode == 0 and out_format(out) == 'native_double', p.stderr + (out_format(out) if out.exists() else ''))
    ## [control] the float run, then a double ground=, pairhypo= and pairs=
    ## of the same values: native_float, the float run to the byte
    gd   = work / 'eq_ddcube64.rsf'
    ph64 = work / 'eq_ddph64.rsf'
    write_double(gd, read_output(cube), list(rsf.open(cube).axes))
    write_double(ph64, read_output(hd32), list(rsf.open(hd32).axes))
    f32  = [f'ttp={ttp}', f'hypo={hd32}', 'vpvs=1.75', 'mindt=4']
    out, ps32 = work / 'eq_dd32.rsf', work / 'eq_ddrows32.rsf'
    p = run(build, 'ddreloc', *f32, f'ground={cube}', f'pairsout={ps32}', pk32, out=out)
    check('ddreloc L25 [control] the float run writes native_float relocations and pairsout=',
          p.returncode == 0 and out_format(out) == 'native_float' and out_format(ps32) == 'native_float', p.stderr)
    if p.returncode == 0:
        pd = work / 'eq_ddrows32d.rsf'
        write_double(pd, read_output(ps32), list(rsf.open(ps32).axes))
        for name, args, ref in (('ground= and pairhypo=', [f'ground={gd}', f'pairhypo={ph64}'],
                                 [f'ground={cube}', f'pairhypo={hd32}']),
                                ('pairs=', [f'ground={cube}', f'pairs={pd}'], [f'ground={cube}', f'pairs={ps32}'])):
            a, b = work / 'eq_ddctl64.rsf', work / 'eq_ddctl32.rsf'
            p = run(build, 'ddreloc', *f32, *args, pk32, out=a)
            q = run(build, 'ddreloc', *f32, *ref, pk32, out=b)
            check(f'ddreloc L25 [control] a double {name} with float picks, fields and hypo= writes native_float, '
                  'the float run to the byte',
                  p.returncode == 0 and q.returncode == 0 and out_format(a) == 'native_float' and p.stderr == q.stderr
                  and read_output(a).tobytes() == read_output(b).tobytes(), p.stderr + q.stderr)


def eq_trilinear(g, axes, x, y, depth):
    """the times of every station at one place, read from the fields g
    (station, y, x, depth) by trilinear interpolation in float64, from
    the text of sect. 3 item 2"""
    fx, fy, fz = (x - axes[1].o) / axes[1].d, (y - axes[2].o) / axes[2].d, (depth - axes[0].o) / axes[0].d
    i, j, k    = int(np.floor(fx)), int(np.floor(fy)), int(np.floor(fz))
    u, v, w    = fx - i, fy - j, fz - k
    return np.einsum('sabc,a,b,c->s', g[:, j:j + 2, i:i + 2, k:k + 2], [1 - v, v], [1 - u, u], [1 - w, w])


def eq_tts64(work, ttp):
    """the S fields as 1.75 times the P fields, written as native_double"""
    p = work / 'eq_tts64dd.rsf'
    write_double(p, 1.75 * read_output(ttp).astype('=f8'), list(rsf.open(ttp).axes))
    return p


def eq_boot_mult(iev, n_ev, seed):
    """sect. 4 item 9 from the text: each event's picks drawn with
    replacement, as many as it has, numpy's default generator under the
    seed, the events in order and the picks of an event in table order."""
    rng  = np.random.default_rng(seed)
    mult = np.zeros(len(iev), int)
    for e in range(n_ev):
        k = np.flatnonzero(iev == e)
        if len(k):
            np.add.at(mult, k[rng.integers(0, len(k), len(k))], 1)
    return mult


def eq_clusters(build, work):
    """the catalogue of issue #429: a cube of 31 nodes of 100 m, 3000 m/s
    under one layer of air nodes, sixteen stations on the ground, and
    three clusters of twenty events 1100 m or more apart and 700 m or
    more from every face, their starts about 40 m off on each axis. the
    P times of every event at every station are read from the fields
    between the nodes, and the noise is drawn once, to be scaled.
    returns the cube, the fields, the completed ttfield, the events
    (60, 3), the starts (60, 4), the times (60, 16) and the draws
    (60, 16, 2)."""
    cube, _ = eq_cube(work, 'clu', lambda h: 3000.0 + 0.0 * h, n1=31, n2=31, n3=31, d=100.0, nair=1)
    g   = (350.0, 1150.0, 1950.0, 2750.0)
    sta = eq_table(work, 'clusta', [(x, y, 0.0) for x in g for y in g])
    ttp = work / 'eq_cluttp.rsf'
    p   = run(build, 'ttfield', f'stations={sta}', cube, out=ttp)
    if p.returncode != 0:
        return cube, ttp, p, None, None, None, None
    f     = read_output(ttp).astype('=f8')
    axes  = list(rsf.open(ttp).axes)
    cen   = np.array([(900.0, 900.0, 1000.0), (2100.0, 1100.0, 1900.0), (1300.0, 2100.0, 1500.0)])
    rng   = np.random.default_rng(1)
    true  = np.concatenate([c + rng.normal(0, 60, (20, 3)) for c in cen])
    start = np.c_[true + rng.normal(0, 40, true.shape), np.zeros(len(true))]
    tt    = np.array([eq_trilinear(f, axes, *e) for e in true])
    draw  = np.random.default_rng(2).normal(0, 1, (len(true), tt.shape[1], 2))
    return cube, ttp, p, true, start, tt, draw


def eq_cluster_picks(tt, draw, scale, sel):
    """the P and S picks of the events sel, numbered from 0 in that
    order: the times (event, station), and scale times a noise of 5 ms
    on P and 10 ms on S from the draws."""
    rows = []
    for k, e in enumerate(sel):
        for s in range(tt.shape[1]):
            rows.append((k, s, 0, tt[e, s] + scale * 0.005 * draw[e, s, 0], 0.02))
            rows.append((k, s, 1, 1.75 * tt[e, s] + scale * 0.010 * draw[e, s, 1], 0.04))
    return rows


def test_ddreloc_clusters(build, work):
    """L26: a catalogue whose pairs make several clusters (#429, sect. 5
    item 3)"""
    cube, ttp, p, true, start, tt, draw = eq_clusters(build, work)
    check('ddreloc L26 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    n_ev  = len(true)
    each  = [np.arange(20 * k, 20 * (k + 1)) for k in range(3)]
    count = lambda n: f'; {n} clusters that no pair joins'

    def reloc(tag, hypo, picks, *args):
        """one run: the completed process, and the table or None when it failed"""
        out = work / f'eq_clu_{tag}.rsf'
        p   = run(build, 'ddreloc', f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}',
                  f'hypo={eq_table(work, f"clu_{tag}_hypo", hypo)}', *args,
                  eq_table(work, f'clu_{tag}_picks', picks), out=out)
        return p, (read_output(out).reshape(-1, 6).astype('=f8') if p.returncode == 0 else None)

    ## the catalogue, noise of 5 ms on P and 10 ms on S: no pair joins two of the three clusters, with maxsep=600 and
    ## with maxsep= at its default, the ten nearest of each event being of its own cluster. nothing said so (#429)
    cat  = eq_cluster_picks(tt, draw, 1, np.arange(n_ev))
    rows = work / 'eq_clu_rows.rsf'
    hcat = None
    for name, args in (('maxsep=600', ['maxsep=600', f'pairsout={rows}']), ('maxsep= at its default', [])):
        p, h = reloc('cat', start, cat, *args)
        hcat = h if hcat is None else hcat
        check(f'ddreloc L26 the catalogue of three clusters runs with {name}, every event relocated',
              h is not None and bool((h[:, 4] == 1).all()), p.stderr)
        check(f'ddreloc L26 with {name} the summary line counts the three clusters that no pair joins',
              p.returncode == 0 and p.stderr.count('\n') == 1 and '60 of 60 events relocated from 383 pairs' in p.stderr
              and p.stderr.rstrip().endswith(count(3)), p.stderr)
    ## [control] one cluster: pairs 1100 m long join the three with maxngh=25, and each cluster run alone is one
    p, h = reloc('cat', start, cat, 'maxngh=25')
    check('ddreloc L26 [control] with maxngh=25 pairs join the three clusters, and the summary line counts no cluster',
          p.returncode == 0 and p.stderr.count('\n') == 1 and '60 of 60 events relocated' in p.stderr
          and 'clusters' not in p.stderr, p.stderr)
    for k, sel in enumerate(each):
        p, h = reloc(f'one{k}', start[sel], eq_cluster_picks(tt, draw, 1, sel), 'maxsep=600')
        check(f'ddreloc L26 [control] cluster {k} run alone is one cluster: the summary line counts none',
              p.returncode == 0 and p.stderr.count('\n') == 1 and '20 of 20 events relocated' in p.stderr
              and 'clusters' not in p.stderr, p.stderr)
    ## each cluster has its own tie (#429): in one catalogue each keeps the centroid of its starts, with exact picks and
    ## at both noises, as it does run alone, and every event is written within 2 m of where the run of its cluster
    ## alone writes it (the median weight and the scale of the reweighting are the catalogue's). under one tie for the
    ## catalogue the three centroids were written 9 to 22 m off with exact picks, 63 to 191 m with the noise and 192
    ## to 620 m with twice the noise. by conjugate gradients (densemax=4) the same
    moved = lambda h, sel, s0: float(np.linalg.norm(h[:, :3][sel].mean(0) - s0[:, :3].mean(0)))
    for scale, what in ((0, 'exact picks'), (1, 'noise of 5 ms on P and 10 ms on S'),
                        (2, 'noise of 10 ms on P and 20 ms on S')):
        pk   = eq_cluster_picks(tt, draw, scale, np.arange(n_ev))
        p, h = reloc('tie', start, pk, 'maxsep=600')
        q, g = reloc('tiecg', start, pk, 'maxsep=600', 'densemax=4')
        one  = [reloc(f'alone{k}', start[sel], eq_cluster_picks(tt, draw, scale, sel), 'maxsep=600')[1]
                for k, sel in enumerate(each)]
        ok   = h is not None and g is not None and all(o is not None for o in one)
        check(f'ddreloc L26 {what}: the catalogue, dense and by conjugate gradients, and each cluster alone run', ok,
              p.stderr + q.stderr)
        if not ok:
            continue
        mv = [moved(h, sel, start[sel]) for sel in each]
        check(f'ddreloc L26 {what}: each cluster of the catalogue is written with its centroid within 5 m of that of its '
              'starts', max(mv) < 5.0 and p.stderr.rstrip().endswith(count(3)), f'{mv} {p.stderr}')
        mv = [moved(o, slice(None), start[sel]) for o, sel in zip(one, each)]
        check(f'ddreloc L26 {what} [control]: each cluster run alone keeps its centroid within 5 m of that of its starts',
              max(mv) < 5.0, f'{mv}')
        far = [float(np.linalg.norm(h[sel, :3] - o[:, :3], axis=1).max()) for o, sel in zip(one, each)]
        check(f'ddreloc L26 {what}: every event of the catalogue is written within 2 m of where the run of its cluster '
              'alone writes it', max(far) < 2.0, f'{far}')
        mv = [moved(g, sel, start[sel]) for sel in each]
        dg = float(np.linalg.norm(g[:, :3] - h[:, :3], axis=1).max())
        check(f'ddreloc L26 {what}: by conjugate gradients (densemax=4) each centroid is within 5 m of that of its starts, '
              'and every event within 1 cm of the dense solution', max(mv) < 5.0 and dg < 0.01, f'{mv} {dg}')
    ## the clusters are those of the rows in use, not of the pairs as given: a sixty-first event between the first two
    ## clusters, with rows to event 0 of the one and to event 20 of the other. with three rows to each it has fewer
    ## than mindt=8, leaves the system, and its rows join nothing; with eight to each it is in the system and joins
    ## the two
    if not rows.exists():
        return
    mid   = np.array([1500.0, 1000.0, 1450.0])
    tmid  = eq_trilinear(read_output(ttp).astype('=f8'), list(rsf.open(ttp).axes), *mid)
    pk    = cat + [(n_ev, s, 0, tmid[s], 0.02) for s in range(len(tmid))]
    hy    = np.r_[start, [np.r_[mid, 0.0]]]
    found = read_output(rows).reshape(-1, 2)
    for n, want, said in ((3, 60, count(3)), (8, 61, count(2))):
        more  = [(32 * n_ev + s, 32 * e + 2 * s) for e in (0, 20) for s in range(n)]
        given = eq_table(work, 'clu_given', np.r_[found, more])
        p, h  = reloc('mid', hy, pk, f'pairs={given}')
        check(f'ddreloc L26 an event with {n} rows to an event of each of two clusters: {want} of 61 relocated, and the '
              f'summary line ends "{said[2:]}", the clusters of the rows in use',
              h is not None and int(h[:, 4].sum()) == want and h[n_ev, 5] == 2 * n
              and f'{want} of 61 events relocated from 385 pairs' in p.stderr and p.stderr.rstrip().endswith(said),
              p.stderr + (f' {h[n_ev]}' if h is not None else ''))
    ## an event in the system with no row in use is a cluster of one, and its own tie holds it: three more events, the
    ## first with five rows to each of the other two, which have fewer than mindt=8 and leave the system. the first
    ## has ten rows of weight, none of them in use. it is written where hypo= gives it, relocated, and the sixty are
    ## as they are without the three. under one tie its change cost the rows nothing and it took what made the sum of
    ## the catalogue zero: the sixty were written up to 290 m from where they are without the three, and the event was
    ## driven out of the system, 60 of 63 relocated
    lone = np.array([(1500.0, 1600.0, 800.0), (1550.0, 1600.0, 800.0), (1500.0, 1650.0, 830.0)])
    pk   = list(cat)
    for k, e in enumerate(lone):
        tl  = eq_trilinear(read_output(ttp).astype('=f8'), list(rsf.open(ttp).axes), *e)
        pk += [(n_ev + k, s, 0, tl[s], 0.02) for s in range(len(tl))]
    hy   = np.r_[start, np.c_[lone, np.zeros(len(lone))]]
    more = [(32 * n_ev + s, 32 * n_ev + 16 * k + s) for k in (1, 2) for s in range(5)]
    for name, args in (('', []), (' by conjugate gradients (densemax=4)', ['densemax=4'])):
        p, h = reloc('lone', hy, pk, f'pairs={eq_table(work, "clu_lonerows", np.r_[found, more])}', *args)
        check(f'ddreloc L26 an event in the system with no row in use{name}: the run counts it relocated and a cluster of '
              'one, 61 of 63 and four clusters',
              h is not None and '61 of 63 events relocated from 385 pairs' in p.stderr
              and p.stderr.rstrip().endswith(count(4)), p.stderr)
        if h is None or hcat is None:
            continue
        check(f'ddreloc L26 an event in the system with no row in use{name} is written where hypo= gives it, relocated, '
              'with its ten rows of weight, and the two that left the system as given, not relocated',
              bool(np.array_equal(h[n_ev:, :4], hy[n_ev:].astype('=f4')) and (h[n_ev:, 4] == (1, 0, 0)).all()
                   and (h[n_ev:, 5] == (10, 5, 5)).all()), f'{h[n_ev:]}')
        dc = float(np.linalg.norm(h[:n_ev, :3] - hcat[:, :3], axis=1).max())
        mv = [moved(h, sel, start[sel]) for sel in each]
        check(f'ddreloc L26 with an event in the system with no row in use{name} the sixty are written within 1 m of '
              'where they are without it, each centroid within 5 m of that of its starts',
              dc < 1.0 and max(mv) < 5.0, f'{dc} {mv}')


def test_locboot(build, work):
    """L21: the bootstrap of the arrivals (sect. 4 item 9, sect. 5 item 5)"""
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('locboot L21 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f      = read_output(ttp).astype('=f8')
    events = [(1000.0, 1000.0, 600.0), (800.0, 1150.0, 450.0), (1200.0, 900.0, 900.0)]
    tau    = [0.05, -0.02, 0.0]
    rows   = np.array(eq_picks(f, zax, events, tau))
    rng    = np.random.default_rng(11)
    rows[:, 3] += rng.normal(0, 0.01, len(rows))
    rows[::7, 3] += 0.15
    picks  = eq_table(work, 'bpicks', rows)
    start  = np.array(events) + rng.uniform(-150, 150, (3, 3))
    hypo   = eq_table(work, 'bstart', start)
    seed   = 7
    mult   = eq_boot_mult(rows[:, 0].astype(int), 3, seed)
    check('locboot L21 the replicate of the test draws as many picks per event and leaves some out',
          bool(all(mult[rows[:, 0] == e].sum() == (rows[:, 0] == e).sum() for e in range(3)) and (mult == 0).any()),
          f'{np.bincount(mult)}')

    ## hypoloc boot= against the same picks written out as often as drawn:
    ## every weight, median and deviation is the same, so is the solution
    args = [f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hypo}', 'zstarts=200,1400']
    out  = work / 'eq_boot.rsf'
    p = run(build, 'hypoloc', *args, f'boot={seed}', picks, out=out)
    rep  = eq_table(work, 'brep', np.repeat(rows, mult, axis=0))
    ref  = work / 'eq_bootref.rsf'
    q = run(build, 'hypoloc', *args, rep, out=ref)
    check('locboot L21 hypoloc boot= runs', p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        h = read_output(out).reshape(3, 13).astype('=f8')
        g = read_output(ref).reshape(3, 13).astype('=f8')
        check('locboot L21 hypoloc boot= equals the drawn picks written out: positions within 1 mm, shifts within 1 us, the same start',
              bool(np.abs(h[:, :3] - g[:, :3]).max() < 1e-3 and np.abs(h[:, 3] - g[:, 3]).max() < 1e-6
                   and (h[:, 10] == g[:, 10]).all()), f'{h[:, [0, 1, 2, 3, 10]]} against {g[:, [0, 1, 2, 3, 10]]}')
        check('locboot L21 hypoloc boot= says its seed in the header',
              str(rsf.open(out).header.get('hypoloc_boot')).strip('"') == str(seed), f'{rsf.open(out).header}')
        full = work / 'eq_bootfull.rsf'
        r = run(build, 'hypoloc', *args, picks, out=full)
        if r.returncode == 0:
            k = read_output(full).reshape(3, 13).astype('=f8')
            check('locboot L21 hypoloc boot= moves the solution from the full data',
                  bool(np.abs(h[:, :3] - k[:, :3]).max() > 0.01), f'{h[:, :3]} against {k[:, :3]}')

    ## ddreloc: on exact picks any weights give the planted events; pairs
    ## found from pairhypo= in place of hypo=
    ev5   = [(1000.0, 1000.0, 600.0), (1050.0, 1000.0, 650.0), (950.0, 1050.0, 550.0),
             (1000.0, 950.0, 700.0), (1100.0, 1100.0, 600.0)]
    dpk   = eq_table(work, 'bddpicks', eq_picks(f, zax, ev5, [0.0] * 5))
    off   = np.random.default_rng(5).uniform(-40, 40, (5, 3))
    off  -= off.mean(0)
    dst   = np.c_[np.array(ev5) + off, np.zeros(5)]
    dhyp  = eq_table(work, 'bddstart', dst)
    dargs = [f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={dhyp}', 'mindt=4', 'niter=12']
    out   = work / 'eq_bdd.rsf'
    p = run(build, 'ddreloc', *dargs, f'boot={seed}', dpk, out=out)
    check('locboot L21 ddreloc boot= runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(5, 6).astype('=f8')
        err = np.linalg.norm(h[:, :3] - np.array(ev5), axis=1)
        check('locboot L21 ddreloc boot= on exact picks gives every planted hypocentre within 1 m',
              bool((h[:, 4] == 1).all() and err.max() < 1.0), f'{err} {h[:, 4]}')
        check('locboot L21 ddreloc boot= says its seed in the header',
              str(rsf.open(out).header.get('ddreloc_boot')).strip('"') == str(seed), f'{rsf.open(out).header}')
    far = dst.copy()
    far[4, :2] += 5000.0
    pfar = eq_table(work, 'bddfar', far)
    out  = work / 'eq_bddpair.rsf'
    p = run(build, 'ddreloc', *dargs, f'pairhypo={pfar}', dpk, out=out)
    check('locboot L21 ddreloc pairhypo= runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        h = read_output(out).reshape(5, 6).astype('=f8')
        check('locboot L21 ddreloc finds the pairs from pairhypo=: the event moved 5 km there has no pair and keeps its start',
              str(rsf.open(out).header.get('ddreloc_pairs')).strip('"') == '6' and h[4, 4] == 0
              and bool(np.abs(h[4, :3] - dst[4, :3]).max() < 1e-3), f'{rsf.open(out).header} {h[4]}')
    short = eq_table(work, 'bddshort', dst[:4])
    p = run(build, 'ddreloc', *dargs, f'pairhypo={short}', dpk, out=work / 'eq_x.rsf')
    check('locboot L21 ddreloc refuses a pairhypo= of another length',
          p.returncode != 0 and 'pairhypo= holds 4 events, hypo= 5' in p.stderr, p.stderr)
    p = run(build, 'hypoloc', *args, 'boot=-1', picks, out=work / 'eq_x.rsf')
    check('locboot L21 hypoloc refuses a negative seed', p.returncode != 0 and 'boot= takes a seed' in p.stderr, p.stderr)



def test_locpairs(build, work):
    """L22: the rows of the double difference given (sect. 5 item 6)"""
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('locpairs L22 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    f     = read_output(ttp).astype('=f8')
    ev5   = [(1000.0, 1000.0, 600.0), (1050.0, 1000.0, 650.0), (950.0, 1050.0, 550.0),
             (1000.0, 950.0, 700.0), (1100.0, 1100.0, 600.0)]
    rows  = np.array(eq_picks(f, zax, ev5, [0.0] * 5))
    rows[:, 3] += np.random.default_rng(13).normal(0, 0.005, len(rows))
    pk    = eq_table(work, 'ppicks', rows)
    off   = np.random.default_rng(5).uniform(-40, 40, (5, 3))
    off  -= off.mean(0)
    dst   = np.c_[np.array(ev5) + off, np.zeros(5)]
    hyp   = eq_table(work, 'pstart', dst)
    args  = [f'ttp={ttp}', 'vpvs=1.75', f'ground={cube}', f'hypo={hyp}', 'mindt=4', 'niter=12']

    ## the rows a run found, given back, give the same run
    a, ra = work / 'eq_pa.rsf', work / 'eq_prows.rsf'
    p = run(build, 'ddreloc', *args, f'pairsout={ra}', pk, out=a)
    b = work / 'eq_pb.rsf'
    q = run(build, 'ddreloc', *args, f'pairs={ra}', pk, out=b)
    check('locpairs L22 pairsout= then pairs= run', p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        r = read_output(ra).reshape(-1, 2)
        ok = bool((r[:, 0] != r[:, 1]).all() and (rows[r[:, 0].astype(int), 0] != rows[r[:, 1].astype(int), 0]).all())
        check('locpairs L22 pairsout= writes a row per differential time, each of two events',
              ok and len(r) == 10 * 16, f'{len(r)} rows')
        check('locpairs L22 the found rows given back give the same relocation to the bit',
              bool((read_output(a) == read_output(b)).all())
              and str(rsf.open(b).header.get('ddreloc_pairs')).strip('"') == '10', f'{rsf.open(b).header}')

        ## rows that leave the fifth event out: it is not relocated
        r5 = r[(rows[r[:, 0].astype(int), 0] != 4) & (rows[r[:, 1].astype(int), 0] != 4)]
        sub = eq_table(work, 'prsub', r5)
        c = work / 'eq_pc.rsf'
        p = run(build, 'ddreloc', *args, f'pairs={sub}', pk, out=c)
        check('locpairs L22 pairs= without the fifth event runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            h = read_output(c).reshape(5, 6).astype('=f8')
            check('locpairs L22 an event in no given row keeps its start; the six pairs of the others',
                  h[4, 4] == 0 and bool(np.abs(h[4, :3] - dst[4, :3]).max() < 1e-3)
                  and str(rsf.open(c).header.get('ddreloc_pairs')).strip('"') == '6', f'{h[4]} {rsf.open(c).header}')

    ## refusals
    for name, bad, said in (('two picks of one event', [(0, 1)], 'two picks of one event'),
                            ('two stations', [(0, 18)], 'different stations or phases'),
                            ('a pick beyond the table', [(0, len(rows))], 'outside the'),
                            ('n1 = 3', [(0, 16, 0)], 'n1 = 2')):
        t = eq_table(work, 'prbad', bad)
        p = run(build, 'ddreloc', *args, f'pairs={t}', pk, out=work / 'eq_x.rsf')
        check(f'locpairs L22 pairs= refuses {name}', p.returncode != 0 and said in p.stderr, p.stderr)
    p = run(build, 'ddreloc', *args, f'pairs={ra}', f'pairhypo={hyp}', pk, out=work / 'eq_x.rsf')
    check('locpairs L22 refuses pairs= with pairhypo=', p.returncode != 0 and 'not both' in p.stderr, p.stderr)


## ---- ftan ----------------------------------------------------------
## docs/specs/ftan-eikonal-v1.md sect. 3 and 4 in numpy, from the text:
## the sides muted at zero lag, the gaussian band made analytic, the
## side rule, the receiver-side stack and the pick, in both of a pair's
## gathers, and the two picks combined; then the maintainer's tests of
## the method (METHODS.md sect. 11, items 1, 2 and 6) on synthetics
## whose velocities are known.

FT_KEYS = ('group', 'phase', 'snr', 'asym', 'energy', 'marg', 'nstk')


def ft_mute(npos, t0mute):
    '''the fixed zero-lag mute of sect. 3 item 1 on npos lags from zero.'''
    d = np.arange(npos, dtype=float)
    w = np.ones(npos)
    if t0mute > 0:
        w[d < t0mute] = 0.0
        ramp = (d >= t0mute) & (d < 2 * t0mute)
        w[ramp] = 0.5 * (1.0 - np.cos(np.pi * (d[ramp] - t0mute + 0.5) / t0mute))
    return w


def ft_band(x, nfft, dt, fk, bw):
    '''the analytic signal of the gaussian band about fk, sect. 3 item 2.'''
    f = np.arange(nfft) / (nfft * dt)
    g = np.exp(-0.5 * ((f - fk) / (bw * fk)) ** 2)
    g[1:nfft // 2] *= 2.0
    g[nfft // 2 + 1:] = 0.0
    return np.fft.ifft(np.fft.fft(x, nfft) * g)


def ft_pick(a, dt, r, fk, vmin, vmax, smin, phi0, tref, noise='both'):
    '''the pick of sect. 3 item 5 on one band signal: (tg, tp, snr, marg) or None.'''
    n   = len(a)
    tlo = max(int(r / vmax / dt), 1)
    thi = min(int(r / vmin / dt), n - 2)
    if thi <= tlo:
        return None
    env = np.abs(a)
    tb  = tlo + int(np.argmax(env[tlo:thi + 1]))
    gap = int(2.0 / dt)
    far = np.concatenate([a.real[:max(tlo - gap, 0)] if noise == 'both' else a.real[:0],
                          a.real[thi + gap:]])
    snr = env[tb] / np.sqrt(np.mean(far ** 2) + 1e-300) if len(far) >= 10 else 0.0
    if snr < smin:
        return None
    em, ea = env[tb - 1], env[tb + 1]
    den    = em - 2.0 * env[tb] + ea
    frac   = float(np.clip(0.5 * (em - ea) / den, -0.5, 0.5)) if den < 0 else 0.0
    tg     = (tb + frac) * dt
    tn     = tb + (1 if frac >= 0 else -1)
    dph    = np.angle(a[tn]) - np.angle(a[tb])
    dph    = (dph + np.pi) % (2.0 * np.pi) - np.pi
    phi    = np.angle(a[tb]) + abs(frac) * dph
    tp0    = tg - (phi - 2.0 * np.pi * phi0) / (2.0 * np.pi * fk)
    tp     = tp0 + np.floor((tref - tp0) * fk + 0.5) / fk
    if tp <= 0:
        return None
    return tg, tp, snr, abs((tp - tref) * fk)


def ft_reference(vol, xy, o1, dt, fks, vmin, vmax, ref, bw=0.2, side='auto', amin=0.3,
                 smin=3.0, nwl=1.0, phi0=0.125, t0mute=2, stackr=800.0, stackwl=1.0,
                 noise='both', f32=True):
    '''every output of sect. 4 for vol [master, receiver, lag]: the pairs, a dict of
    [pair, band], and the cells measured in both gathers. f32 reads the volume as
    float32 and holds the first gather's ratio as one, as a float input does; a
    double input (issue #195) keeps both whole.'''
    n, n1 = len(xy), vol.shape[-1]
    it0   = int(round(-o1 / dt))
    npos  = n1 - it0
    nfft  = 1
    while nfft < 4 * n1:
        nfft *= 2
    pairs = [(m, r) for m in range(n) for r in range(m + 1, n)
             if np.hypot(*(xy[r] - xy[m])) > 0]
    qof   = {pr: q for q, pr in enumerate(pairs)}
    res   = {k: np.zeros((len(pairs), len(fks))) for k in FT_KEYS}
    picks = {}
    w     = ft_mute(npos, t0mute)
    dist  = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    crs   = [float(np.interp(fk, ref[:, 0], ref[:, 1])) for fk in fks]
    for m in range(n):
        rr  = dist[m]
        x   = vol[m].astype('=f4').astype('=f8') if f32 else vol[m].astype('=f8')
        live = np.array([j != m and np.any(x[j] != 0) for j in range(n)])
        xp  = x[:, it0:] * w
        xn  = np.zeros_like(xp)
        xn[:, :it0 + 1] = x[:, it0::-1][:, :npos] * w[:it0 + 1]
        for k, fk in enumerate(fks):
            cr   = crs[k]
            lam  = cr / fk
            rad  = min(stackr, stackwl * lam) if stackr > 0 else 0.0
            rnb  = 0.5 * nwl * lam
            tm   = rr / cr
            bp   = np.array([ft_band(xp[j], nfft, dt, fk, bw)[:npos] for j in range(n)])
            bn   = np.array([ft_band(xn[j], nfft, dt, fk, bw)[:npos] for j in range(n)])
            tlo  = (rr / vmax / dt).astype(int)
            thi  = np.minimum((rr / vmin / dt).astype(int), npos - 1)
            ep   = np.array([np.sum(np.abs(bp[j, tlo[j]:thi[j] + 1]) ** 2) if thi[j] > tlo[j]
                             else 0.0 for j in range(n)])
            en   = np.array([np.sum(np.abs(bn[j, tlo[j]:thi[j] + 1]) ** 2) if thi[j] > tlo[j]
                             else 0.0 for j in range(n)])
            ep[~live] = 0.0
            en[~live] = 0.0
            wgt  = {1: 1.0 / np.sqrt(np.sum(np.abs(bp) ** 2, 1) + 1e-300),
                    2: 1.0 / np.sqrt(np.sum(np.abs(bn) ** 2, 1) + 1e-300),
                    0: 1.0 / np.sqrt(np.sum(np.abs(0.5 * (bp + bn)) ** 2, 1) + 1e-300)}
            sig  = {1: bp, 2: bn, 0: 0.5 * (bp + bn)}
            asym = (ep - en) / (ep + en + 1e-300)
            for j in range(n):
                q = qof.get((m, j) if j > m else (j, m))
                if j == m or q is None:
                    continue
                g = 0 if j > m else 1       # the pair's first gather, or its second
                if g == 0:
                    res['asym'][q, k]   = asym[j]
                    res['energy'][q, k] = ep[j] + en[j]
                if not live[j] or rr[j] * fk / cr < nwl:
                    continue
                u = {'pos': 1, 'neg': 2, 'sym': 0}.get(side)
                if u is None:
                    u = (1 if asym[j] > 0 else 2) if abs(asym[j]) >= amin else 0
                elif g == 1 and u > 0:
                    u = 3 - u               # the reversed lags hold the same arrival
                stk, cnt = np.zeros(npos, dtype=complex), 0
                nbrs = [j] + [i for i in range(n) if i != j and rad > 0 and dist[j, i] <= rad]
                for i in nbrs:
                    if not live[i] or rr[i] < (rnb if rad > 0 else 0.0):
                        continue
                    dl = tm[i] - tm[j]
                    ns = int(np.floor(dl / dt + 0.5))
                    t  = np.arange(npos)
                    ok = (t + ns >= 0) & (t + ns < npos)
                    stk[ok] += wgt[u][i] * sig[u][i, t[ok] + ns] * \
                        np.exp(1j * 2.0 * np.pi * fk * (dl - ns * dt))
                    cnt += 1
                if cnt < 1:
                    continue
                got = ft_pick(stk, dt, rr[j], fk, vmin, vmax, smin, phi0, rr[j] / cr, noise)
                if got is not None:
                    picks[q, k, g] = (got[0], got[1], got[2], cnt)
    nboth = 0
    for q, (m, r) in enumerate(pairs):
        d = dist[m, r]
        for k, fk in enumerate(fks):
            tref = d / crs[k]
            a, b = picks.get((q, k, 0)), picks.get((q, k, 1))
            if a is not None and b is not None:
                ## the group times averaged; the phase times as phases, the
                ## second within half a cycle of the first, then on the cycle
                ## nearest the reference; the first ratio held as a float
                dd  = b[1] - a[1]
                dd -= np.floor(dd * fk + 0.5) / fk
                tg  = 0.5 * (a[0] + b[0])
                tp  = a[1] + 0.5 * dd
                tp += np.floor((tref - tp) * fk + 0.5) / fk
                if tp <= 0:
                    continue
                snr = 0.5 * ((float(np.float32(a[2])) if f32 else a[2]) + b[2])
                cnt = a[3] + b[3]
                nboth += 1
            elif a is not None or b is not None:
                tg, tp, snr, cnt = a if a is not None else b
            else:
                continue
            res['group'][q, k] = d / tg
            res['phase'][q, k] = d / tp
            res['snr'][q, k]   = snr
            res['marg'][q, k]  = abs((tp - tref) * fk)
            res['nstk'][q, k]  = cnt
    return pairs, res, nboth


def ft_packet(n1, o1, dt, r, c, u, f0=1.0, width=0.5):
    '''a carrier of phase velocity c under a gaussian envelope at group velocity u,
    at distance r, on the positive lags only.'''
    t = o1 + dt * np.arange(n1)
    w = np.cos(2.0 * np.pi * f0 * (t - r / c)) * np.exp(-0.5 * ((t - r / u) / width) ** 2)
    return np.where(t > 0, w, 0.0)


def ft_curve(work, tag, f, v):
    p = work / f'ft_{tag}_ref.rsf'
    write_input(p, np.column_stack([f, v]).astype('=f4'),
                [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(len(f), 1.0, 0.0, None, None)])
    return p


def ft_run(build, work, tag, vp, rp, *args, threads=None):
    '''one run with every output named; (process, dict of arrays [pair, band]).'''
    outs = {k: work / f'ft_{tag}_{k}.rsf' for k in FT_KEYS + ('pairs',)}
    side = [f'{k.rstrip("s")}out={outs[k]}' if k == 'pairs' else f'{k}out={outs[k]}'
            for k in FT_KEYS[1:] + ('pairs',)]
    env  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    if threads is not None:
        env['OMP_NUM_THREADS'] = str(threads)
    cmd  = [str(build / 'gb'), 'ftan', f'recs={rp}', *[str(a) for a in args], *side,
            str(vp), str(outs['group'])]
    p    = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return p, None
    got  = {k: read_output(outs[k]) for k in FT_KEYS}
    nf   = got['group'].shape[-1] if got['group'].ndim > 1 else got['group'].size
    got  = {k: v.reshape(-1, nf) for k, v in got.items()}
    got['pairs'] = read_output(outs['pairs']).reshape(-1, 6)
    got['bytes'] = b''.join(got[k].astype('=f4').tobytes() for k in FT_KEYS)
    return p, got


def test_ftan(build, work):
    o1, dt, n1 = -16.0, 0.01, 3201
    win = ['vmin=300', 'vmax=3000']

    ## F1, METHODS item 1: a carrier of phase velocity 1000 m/s under an
    ## envelope at U/c = 0.5, 0.7 and 1, three receivers 2 km from the
    ## source, phi0=0 and a reference 10 percent fast (0.18 cycle at
    ## 1 Hz): U and c within 0.5 percent
    xy  = np.array([[0.0, 0.0], [2000.0, 0.0], [0.0, 2000.0], [-2000.0, 0.0]])
    us  = [500.0, 700.0, 1000.0]
    vol = np.zeros((4, 4, n1))
    for r, u in zip((1, 2, 3), us):
        vol[0, r] = ft_packet(n1, o1, dt, 2000.0, 1000.0, u)
        vol[r, 0] = vol[0, r][::-1]
    rp  = sl_recs(work, 'ft1', xy)
    cp  = ft_curve(work, 'f1', [0.5, 2.0], [1100.0, 1100.0])
    vp  = sl_volume(work, 'ft1', vol, o1, dt)
    p, got = ft_run(build, work, 'f1', vp, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1', 'phi0=0',
                    *win)
    check('ftan F1 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    stale_blocks(build, work, 'ft_f1', vp, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1',
                 'fmax=1', 'nf=1', *win, out=work / 'ft_f1_refused.rsf')
    lone_block(build, work, 'ft_f1', vp, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1',
               'fmax=1', 'nf=1', *win)
    transverse_block(build, work, 'ft_f1', vp, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1',
                     'fmax=1', 'nf=1', 'phi0=0', *win, side='phaseout')
    transverse_even(build, work, 'ft_f1', 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1',
                    'fmax=1', 'nf=1', 'phi0=0', *win, side='phaseout',
                    blocks={b: (vp, []) for b in ('ZZ', 'TT', 'RR')})
    check('ftan F1 the pairs are (master, receiver above it), with their geometry',
          got['pairs'].shape == (6, 6) and np.array_equal(got['pairs'][:3, :2],
                                                          [[0, 1], [0, 2], [0, 3]])
          and np.array_equal(got['pairs'][0, 2:], [0, 0, 2000, 0]), f'{got["pairs"]}')
    g, c = got['group'][:3, 0], got['phase'][:3, 0]
    check('ftan F1 recovers U within 0.5 percent at U/c 0.5, 0.7 and 1',
          bool(np.all(np.abs(g / us - 1) < 5e-3)), f'{g} against {us}')
    check('ftan F1 recovers c within 0.5 percent at U/c 0.5, 0.7 and 1',
          bool(np.all(np.abs(c / 1000.0 - 1) < 5e-3)), f'{c}')
    check('ftan F1 the receiver pairs, zero traces, are not measured',
          bool(np.all(got['group'][3:] == 0) and np.all(got['nstk'][3:] == 0)),
          f'{got["group"][3:]}')
    check('ftan F1 one-sided arrivals give an asymmetry of 1',
          bool(np.all(got['asym'][:3] == 1.0)), f'{got["asym"][:3]}')
    ## each pair's trace is in both gathers, the second its reverse, and no
    ## neighbour lies within the stack's radius: one trace from each
    check('ftan F1 every pair is measured in both gathers, one trace in each',
          bool(np.all(got['nstk'][:3] == 2)), f'{got["nstk"][:3]}')

    ## F2, METHODS item 2: the same traces on the negative lags give an
    ## asymmetry of -1 and the same velocities under side=auto, to the bit;
    ## a symmetric trace gives zero and the fold, again the same
    vol2 = np.zeros_like(vol)
    vol3 = np.zeros_like(vol)
    for r in (1, 2, 3):
        vol2[0, r], vol2[r, 0] = vol[0, r][::-1], vol[0, r]
        vol3[0, r] = vol3[r, 0] = vol[0, r] + vol[0, r][::-1]
    for tag, v, a0 in (('f2', vol2, -1.0), ('f3', vol3, 0.0)):
        vp2 = sl_volume(work, tag, v, o1, dt)
        p2, got2 = ft_run(build, work, tag, vp2, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                          'phi0=0', *win)
        what = 'negative-lag' if a0 < 0 else 'symmetric'
        check(f'ftan F2 {what} arrivals run', p2.returncode == 0, p2.stderr)
        if p2.returncode != 0:
            continue
        check(f'ftan F2 {what} arrivals give an asymmetry of {a0:g}',
              bool(np.all(got2['asym'][:3] == a0)), f'{got2["asym"][:3]}')
        check(f'ftan F2 {what} arrivals give the same group and phase velocity to the bit',
              np.array_equal(got2['group'], got['group'])
              and np.array_equal(got2['phase'], got['phase']),
              f'{got2["group"][:3, 0]} {got2["phase"][:3, 0]}')

    ## pos and neg name the lags of the pair's trace in its master's gather,
    ## and the receiver's gather reads the same arrival on its reversed lags
    ## (sect. 9 D3): pos measures the positive-lag packets in both gathers as
    ## auto does, to the bit, and neg finds nothing in either
    for sd, want in (('pos', True), ('neg', False)):
        p2, got2 = ft_run(build, work, f'f2{sd}', vp, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                          'phi0=0', f'side={sd}', *win)
        if want:
            check('ftan F2 side=pos reads the packets in both gathers as auto does, to the bit',
                  got2 is not None and np.array_equal(got2['group'], got['group'])
                  and np.array_equal(got2['phase'], got['phase'])
                  and bool(np.all(got2['nstk'][:3] == 2)), p2.stderr)
        else:
            check('ftan F2 side=neg finds nothing in either gather',
                  got2 is not None and bool(np.all(got2['group'] == 0)), p2.stderr)

    ## F3, the tool against the numpy evaluation of sect. 4, every output,
    ## on six stations with noise: with the stack, whose two gathers differ,
    ## and without it, whose two gathers read one trace
    rng = np.random.default_rng(31)
    xy6 = rng.uniform(-1500.0, 1500.0, (6, 2))
    vol6 = np.zeros((6, 6, n1))
    for m in range(6):
        for r in range(m + 1, 6):
            d = float(np.hypot(*(xy6[r] - xy6[m])))
            tr = ft_packet(n1, o1, dt, d, 1000.0, 750.0) + \
                0.4 * ft_packet(n1, o1, dt, d, 1000.0, 750.0)[::-1] + \
                0.02 * rng.standard_normal(n1)
            vol6[m, r], vol6[r, m] = tr, tr[::-1]
    rp6 = sl_recs(work, 'ft6', xy6)
    cp6 = ft_curve(work, 'f6', [0.5, 1.0, 2.0], [1150.0, 1050.0, 980.0])
    vp6 = sl_volume(work, 'ft6', vol6, o1, dt)
    fks = [0.8, 1.0, 1.2]
    band = ['fmin=0.8', 'fmax=1.2', 'nf=3', 'vmin=300', 'vmax=3000']
    curve = np.array([[0.5, 1150.0], [1.0, 1050.0], [2.0, 980.0]], dtype='=f4')
    for tag, args, kw in (
            ('the stack', ['stackr=1500', 'nwl=0.5'], dict(stackr=1500.0, nwl=0.5)),
            ('no stack', ['stackr=0', 'nwl=0.5'], dict(stackr=0.0, nwl=0.5))):
        p6, g6 = ft_run(build, work, 'f6', vp6, rp6, *band, f'ref={cp6}', *args)
        check(f'ftan F3 {tag} runs', p6.returncode == 0, p6.stderr)
        if p6.returncode != 0:
            continue
        _, ref, nboth = ft_reference(vol6, xy6, o1, dt, fks, 300.0, 3000.0, curve, **kw)
        meas = ref['nstk'] > 0
        check(f'ftan F3 {tag}: the pairs and bands measured are numpy\'s',
              np.array_equal(g6['nstk'] > 0, meas) and meas.sum() >= 30,
              f'{(g6["nstk"] > 0).sum()} against {meas.sum()}')
        check(f'ftan F3 {tag}: stderr counts numpy\'s {nboth} measured in both gathers',
              nboth >= 20 and f' {nboth} in both gathers' in p6.stderr, p6.stderr)
        for k in FT_KEYS:
            check(f'ftan F3 {tag}: {k} equals the numpy evaluation of sect. 4',
                  g6[k].shape == ref[k].shape and np.allclose(g6[k], ref[k], rtol=2e-5,
                                                              atol=1e-6),
                  f'{np.abs(g6[k] - ref[k]).max() if g6[k].shape == ref[k].shape else g6[k].shape}')

    ## the same bytes at one and three threads
    outs = []
    for nthr in (1, 3):
        p6, g6 = ft_run(build, work, f'thr{nthr}', vp6, rp6, *band, f'ref={cp6}', 'stackr=1500',
                        threads=nthr)
        outs.append(g6['bytes'] if g6 is not None else None)
    check('ftan F3 is the same bytes at one and three threads',
          outs[0] is not None and outs[0] == outs[1])

    ## float64 (issue #195): F3's volume as native_double, with recs= and
    ## ref= double and with them float. the group velocity and the grids of
    ## measurements are written as native_double and equal numpy's float64
    ## evaluation of sect. 4, the first gather's ratio held whole, at the
    ## double tolerance; nstkout=, a count, stays float, and pairout= is
    ## native_double, the indices and recs='s coordinates exact
    vp64 = work / 'ft_f6_64.rsf'
    write_double(vp64, vol6, [rsf.Axis(n1, dt, o1, 'Lag', 's'),
                              rsf.Axis(6, 1.0, 0.0, 'Receiver', None),
                              rsf.Axis(6, 1.0, 0.0, 'Master', None)])
    rp64 = work / 'ft_f6_recs64.rsf'
    write_double(rp64, xy6, [rsf.Axis(2, 1.0, 0.0, None, None),
                             rsf.Axis(6, 1.0, 0.0, 'Receiver', None)])
    cv64 = curve.astype('=f8') + np.array([0.0, 1e-9])
    cp64 = work / 'ft_f6_ref64.rsf'
    write_double(cp64, cv64, [rsf.Axis(2, 1.0, 0.0, None, None),
                              rsf.Axis(3, 1.0, 0.0, None, None)])
    kinds = {k: 'native_double' for k in FT_KEYS}
    kinds['nstk'] = 'native_float'
    ij6   = np.array([(m, r) for m in range(6) for r in range(m + 1, 6)])

    def ft_pairs(xyx):
        '''pairout='s table: master, receiver, their x and y from recs=.'''
        return np.column_stack([ij6, xyx[ij6[:, 0]], xyx[ij6[:, 1]]])

    for tag, rpx, cpx, xyx, cvx, args, kw in (
            ('double recs= and ref=, the stack', rp64, cp64, xy6, cv64,
             ['stackr=1500', 'nwl=0.5'], dict(stackr=1500.0, nwl=0.5)),
            ('double recs= and ref=, no stack', rp64, cp64, xy6, cv64,
             ['stackr=0', 'nwl=0.5'], dict(stackr=0.0, nwl=0.5)),
            ('float recs= and ref=, the stack', rp6, cp6,
             xy6.astype('=f4').astype('=f8'), curve, ['stackr=1500', 'nwl=0.5'],
             dict(stackr=1500.0, nwl=0.5))):
        p6, g6 = ft_run(build, work, 'f6d', vp64, rpx, *band, f'ref={cpx}', *args)
        check(f'ftan F3 on double, {tag}, runs', p6.returncode == 0, p6.stderr)
        if p6.returncode != 0:
            continue
        fmts = {k: out_format(work / f'ft_f6d_{k}.rsf') for k in FT_KEYS + ('pairs',)}
        check(f'ftan F3 on double, {tag}: the velocities, measurements and pairout= are '
              'native_double, nstkout= native_float',
              all(fmts[k] == kinds[k] for k in FT_KEYS) and fmts['pairs'] == 'native_double',
              f'{fmts}')
        check(f'ftan F3 on double, {tag}: pairout= holds the indices and recs=\'s '
              'coordinates exactly',
              g6['pairs'].dtype == np.float64 and np.array_equal(g6['pairs'], ft_pairs(xyx)),
              f'{np.abs(g6["pairs"] - ft_pairs(xyx)).max()}')
        _, ref, nboth = ft_reference(vol6, xyx, o1, dt, fks, 300.0, 3000.0, cvx, f32=False,
                                     **kw)
        meas = ref['nstk'] > 0
        check(f'ftan F3 on double, {tag}: the pairs and bands measured are numpy\'s',
              np.array_equal(g6['nstk'] > 0, meas) and meas.sum() >= 30
              and f' {nboth} in both gathers' in p6.stderr,
              f'{(g6["nstk"] > 0).sum()} against {meas.sum()}')
        ## the ratio divides by an rms of some hundred samples, summed in
        ## numpy's pairwise order and the tool's running one: 1e-12
        for k in FT_KEYS:
            tol = 1e-12 if k == 'snr' else DTOL
            check(f'ftan F3 on double, {tag}: {k} equals numpy\'s float64 evaluation to '
                  f'{tol:g}',
                  g6[k].shape == ref[k].shape and np.allclose(g6[k], ref[k], rtol=tol,
                                                              atol=DTOL),
                  f'{np.abs(g6[k] - ref[k]).max() if g6[k].shape == ref[k].shape else g6[k].shape}')
    ## recs= and ref= read either type: double, holding float32's values,
    ## they give a float volume the bytes they give it as float
    rq = work / 'ft_f6_recs64q.rsf'
    cq = work / 'ft_f6_ref64q.rsf'
    write_double(rq, xy6.astype('=f4'), [rsf.Axis(2, 1.0, 0.0, None, None),
                                         rsf.Axis(6, 1.0, 0.0, 'Receiver', None)])
    write_double(cq, curve, [rsf.Axis(2, 1.0, 0.0, None, None),
                             rsf.Axis(3, 1.0, 0.0, None, None)])
    pq, gq = ft_run(build, work, 'f6q', vp6, rq, *band, f'ref={cq}', 'stackr=1500')
    pr, gr = ft_run(build, work, 'f6r', vp6, rp6, *band, f'ref={cp6}', 'stackr=1500')
    check('ftan recs= and ref= as double give a float volume the float bytes they give as '
          'float', gq is not None and gr is not None and gq['bytes'] == gr['bytes']
          and np.array_equal(gq['pairs'], gr['pairs'])
          and out_format(work / 'ft_f6q_group.rsf') == 'native_float',
          f'{pq.stderr} {pr.stderr}')
    ## pairout= copies recs='s coordinates: a double recs= at UTM size,
    ## which float32 would move by about 0.1 m, makes it native_double and
    ## held whole beside a float volume's float velocities; float recs=
    ## with a float volume keeps it float (the control)
    xyu = xy6 + np.array([513555.1943337446, 4122159.823799085])
    ru  = work / 'ft_f6_recsutm.rsf'
    write_double(ru, xyu, [rsf.Axis(2, 1.0, 0.0, None, None),
                           rsf.Axis(6, 1.0, 0.0, 'Receiver', None)])
    pu, gu = ft_run(build, work, 'f6u', vp6, ru, *band, f'ref={cp6}', 'stackr=1500')
    check('ftan pairout= of a float volume and a double recs= is native_double and holds the '
          'coordinates whole, the group velocity native_float',
          gu is not None and out_format(work / 'ft_f6u_pairs.rsf') == 'native_double'
          and np.array_equal(gu['pairs'], ft_pairs(xyu))
          and out_format(work / 'ft_f6u_group.rsf') == 'native_float',
          pu.stderr if gu is None else f'{np.abs(gu["pairs"] - ft_pairs(xyu)).max()}')
    check('ftan pairout= of a float volume and float recs= is native_float [control]',
          gr is not None and out_format(work / 'ft_f6r_pairs.rsf') == 'native_float'
          and np.array_equal(gr['pairs'], ft_pairs(xy6.astype('=f4').astype('=f8'))))

    ## F4, METHODS item 6: c = 1000 m/s, U = 700 m/s, 273 receivers on a
    ## 100 m grid 1 to 3 km from the source (21 by 13 here; the methods do
    ## not give the layout), a 1 Hz band, a reference of 1100 m/s, nwl=0.9
    ## so that the receivers at 1000 m count. Noise free, single traces
    ## are exact and the stack within 400 m reproduces c within 0.1 percent
    ## and U within 0.4 percent, every receiver whose neighbourhood the
    ## grid does not cut within those bounds (an edge biases the stack's
    ## phase by its mean range offset times the reference's slowness
    ## error, methods sect. 5.1). With white noise three times the
    ## signal's peak, single traces lose picks and lean to the reference
    ## and the stack keeps more and does not. The methods give no
    ## sampling interval for that noise, so its numbers here are this
    ## synthetic's and the checks are the methods' claims, not its counts.
    gx, gy = np.meshgrid(np.arange(1000.0, 3001.0, 100.0), np.arange(-600.0, 601.0, 100.0))
    xya  = np.vstack([[0.0, 0.0], np.column_stack([gx.ravel(), gy.ravel()])])
    na   = len(xya)
    inner = (xya[1:, 0] >= 1400) & (xya[1:, 0] <= 2600) & (np.abs(xya[1:, 1]) <= 200)
    ## the source's gather only; the other masters' traces are zeros, no
    ## trace to the tool, so the volume is mostly empty and the run short
    o1a, dta, n1a = -8.0, 0.05, 321
    rpa  = sl_recs(work, 'fta', xya)
    cpa  = ft_curve(work, 'fa', [0.5, 2.0], [1100.0, 1100.0])
    run4 = ['fmin=1', 'fmax=1', 'nf=1', 'vmin=600', 'vmax=2500', f'ref={cpa}', 'phi0=0',
            'nwl=0.9']
    for noise in (0.0, 3.0):
        rng  = np.random.default_rng(6)
        vola = np.zeros((na, na, n1a), dtype='=f4')
        for r in range(1, na):
            d = float(np.hypot(*xya[r]))
            vola[0, r] = ft_packet(n1a, o1a, dta, d, 1000.0, 700.0) + \
                noise * rng.standard_normal(n1a)
        vpa = sl_volume(work, 'fta', vola, o1a, dta)
        del vola
        res = {}
        for rad in (0, 400):
            pa, ga = ft_run(build, work, f'fa{rad}', vpa, rpa, *run4, f'stackr={rad}')
            check(f'ftan F4 noise {noise:g} stackr={rad} runs', pa.returncode == 0, pa.stderr)
            if pa.returncode == 0:
                res[rad] = (ga['nstk'][:na - 1, 0] > 0, ga['phase'][:na - 1, 0],
                            ga['group'][:na - 1, 0])
        if len(res) < 2:
            continue
        (k0, c0, u0), (k4, c4, u4) = res[0], res[400]
        if noise == 0.0:
            check('ftan F4 noise free: every receiver is measured, alone and stacked',
                  bool(k0.all() and k4.all()), f'{k0.sum()} {k4.sum()}')
            ## the group time's parabola through envelope samples 0.05 s apart
            ## is good to a few milliseconds, 0.2 percent at the nearest receivers
            check('ftan F4 noise free: single traces give c within 0.01 and U within 0.25 '
                  'percent', bool(np.all(np.abs(c0 / 1000 - 1) < 1e-4)
                                  and np.all(np.abs(u0 / 700 - 1) < 2.5e-3)),
                  f'{np.abs(c0 / 1000 - 1).max()} {np.abs(u0 / 700 - 1).max()}')
            check('ftan F4 noise free: the stack within 400 m gives c within 0.1 and U within '
                  '0.4 percent on average', abs(c4.mean() / 1000 - 1) < 1e-3
                  and abs(u4.mean() / 700 - 1) < 4e-3, f'{c4.mean()} {u4.mean()}')
            check('ftan F4 noise free: so does every receiver the grid\'s edge does not cut',
                  bool(np.all(np.abs(c4[inner] / 1000 - 1) < 1e-3)
                       and np.all(np.abs(u4[inner] / 700 - 1) < 4e-3)),
                  f'{np.abs(c4[inner] / 1000 - 1).max()} {np.abs(u4[inner] / 700 - 1).max()}')
        else:
            check('ftan F4 noisy: the stack measures half again as many receivers as single '
                  'traces', k4.sum() >= 1.5 * k0.sum(), f'{k0.sum()} {k4.sum()}')
            check('ftan F4 noisy: single traces lean to the reference, the stack does not',
                  c0[k0].mean() > 1050 and abs(np.median(c4[k4]) / 1000 - 1) < 0.01,
                  f'{c0[k0].mean()} {np.median(c4[k4])}')
            check('ftan F4 noisy: the stack\'s group velocity is nearer 700 m/s than single '
                  'traces\'', abs(np.median(u4[k4]) - 700) < 0.5 * abs(np.median(u0[k0]) - 700),
                  f'{np.median(u4[k4])} {np.median(u0[k0])}')

    ## F5, the gates and the refusals
    p, g = ft_run(build, work, 'f5a', vp, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                  'nwl=2', *win)
    check('ftan F5 a pair shorter than nwl= wavelengths is not measured, its asymmetry is',
          g is not None and bool(np.all(g['group'][:3] == 0)) and bool(np.all(g['asym'][:3] == 1)),
          p.stderr)
    vb  = np.stack([np.zeros_like(vol), vol])
    vpb = sl_volume(work, 'ftb', vb, o1, dt, names='ZZ,RR')
    ref1 = got['group']
    for tag, blk in (('name', 'block=RR'), ('index', 'block=1')):
        p, g = ft_run(build, work, f'f5{tag}', vpb, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                      'phi0=0', blk, *win)
        check(f'ftan F5 block= by {tag} reads the second block',
              g is not None and np.array_equal(g['group'], ref1), p.stderr)
    out = work / 'ft_pipe.rsf'
    p = subprocess.run(f'{build / "gb"} window < {vpb} | {build / "gb"} ftan recs={rp} ref={cp} '
                       f'fmin=1 fmax=1 nf=1 phi0=0 block=RR vmin=300 vmax=3000 > {out}',
                       shell=True, capture_output=True, text=True,
                       env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
    check('ftan F5 a pipe, past a block it cannot seek, gives the same velocities',
          p.returncode == 0 and np.array_equal(read_output(out).reshape(-1, 1), ref1), p.stderr)
    volx = vol.copy()
    volx[0, 2, 100] = np.nan
    vpx = sl_volume(work, 'ftx', volx, o1, dt)
    p, g = ft_run(build, work, 'f5x', vpx, rp, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                  'phi0=0', *win)
    ## the pair's trace in its other gather is whole, so the pair is
    ## measured there alone, its reverse giving the same pick
    check('ftan F5 a trace with a sample that is not finite is left out and counted, its '
          'pair measured in the other gather alone',
          g is not None and g['nstk'][1, 0] == 1 and g['group'][1, 0] == ref1[1, 0]
          and g['nstk'][0, 0] == 2 and g['group'][0, 0] == ref1[0, 0]
          and '1 trace(s) held a sample that is not finite' in p.stderr, p.stderr)
    ## sect. 9 D6: a burst 0.25 s from zero lag, before the window of a pair
    ## 3 km apart, enters the ratio's noise under noise=both and rejects the
    ## pick; noise=after takes the noise from 2 s after the window alone
    xyn  = np.array([[0.0, 0.0], [3000.0, 0.0]])
    tt   = o1 + dt * np.arange(n1)
    brst = 5.0 * np.exp(-0.5 * ((tt - 0.25) / 0.1) ** 2) * np.cos(2.0 * np.pi * (tt - 0.25))
    trn  = ft_packet(n1, o1, dt, 3000.0, 1000.0, 750.0) + np.where(tt > 0, brst, 0.0)
    voln = np.zeros((2, 2, n1))
    voln[0, 1], voln[1, 0] = trn, trn[::-1]
    rpn  = sl_recs(work, 'ftn', xyn)
    vpn  = sl_volume(work, 'ftn', voln, o1, dt)
    flat = np.array([[0.5, 1100.0], [2.0, 1100.0]], dtype='=f4')
    for nz, kept in (('both', False), ('after', True)):
        p, g = ft_run(build, work, f'fn{nz}', vpn, rpn, f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1',
                      'vmin=300', 'vmax=1200', f'noise={nz}')
        _, rn, _ = ft_reference(voln, xyn, o1, dt, [1.0], 300.0, 1200.0, flat, noise=nz)
        same = g is not None and all(np.allclose(g[k], rn[k], rtol=2e-5, atol=1e-6)
                                     for k in FT_KEYS)
        check(f'ftan F5 noise={nz}: a burst before the window '
              f'{"is not in the ratio, the pick kept" if kept else "rejects the pick"}, '
              'as numpy has it',
              same and bool(g['group'][0, 0] > 0) == kept, p.stderr if g is None else
              f'{g["group"][0, 0]} {g["snr"][0, 0]} numpy {rn["group"][0, 0]} {rn["snr"][0, 0]}')
    ## ref= as the curve pickpanel writes (issue #358), on F1's packets:
    ## a reference falling through 1090 m/s at 1 Hz, whose bin there is
    ## zero, so the band reads between its neighbours as the pairs do
    fb  = 0.3 + 0.1 * np.arange(14)                         # [Hz]
    vb  = 1160.0 - 100.0 * (fb - 0.3)                       # [m/s]
    vb[[0, 1, 7, 13]] = 0.0
    def ft_go(rf):
        p, g = ft_run(build, work, 'rc', vp, rp, f'ref={rf}', 'fmin=1', 'fmax=1', 'nf=1',
                      'phi0=0', *win)
        return p, (None if g is None else {k: g[k] for k in FT_KEYS + ('pairs',)})

    ref_curve_checks(work, 'ftan', ft_go, 0.3, 0.1, vb)
    ## a point of ref= that is not finite is left out and counted, as
    ## pickdisp leaves it (part of issue #358), where ftan refused the
    ## reference: two bands about 1 Hz, between the three points, and
    ## the curve above with a nan in its bin at 0.9 Hz
    def ft_go2(rf):
        p, g = ft_run(build, work, 'rn', vp, rp, f'ref={rf}', 'fmin=0.9', 'fmax=1.1', 'nf=2',
                      'phi0=0', *win)
        return p, (None if g is None else {k: g[k] for k in FT_KEYS + ('pairs',)})

    ref_finite_checks(work, 'ftan', ft_go2, [0.8, 1.0, 1.2], [1150.0, 1080.0, 1070.0],
                      0.3, 0.1, vb, 6)
    p = run(build, 'ftan', f'recs={rp}', 'fmin=1', 'fmax=1', 'nf=1', *win, vp,
            out=work / 'ft_m.rsf')
    check('ftan F5 refuses a missing ref=',
          p.returncode != 0 and 'ref= must be given' in p.stderr, p.stderr)
    vpm = sl_volume(work, 'ftm', vol[:3], o1, dt)
    p = run(build, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1', 'fmax=1', 'nf=1', *win, vpm,
            out=work / 'ft_m.rsf')
    check('ftan F5 refuses a volume whose masters are not every station',
          p.returncode != 0 and 'every station must be a master' in p.stderr, p.stderr)
    p = run(build, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1', 'fmax=60', *win, vp,
            out=work / 'ft_m.rsf')
    check('ftan F5 refuses fmax= at the Nyquist frequency or above',
          p.returncode != 0 and 'Nyquist' in p.stderr, p.stderr)
    p = run(build, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1', 'fmax=2', 'side=left', *win, vp,
            out=work / 'ft_m.rsf')
    check('ftan F5 refuses an unknown side=', p.returncode != 0 and 'side=left' in p.stderr,
          p.stderr)
    p = run(build, 'ftan', f'recs={rp}', f'ref={cp}', 'fmin=1', 'fmax=2', 'noise=before', *win,
            vp, out=work / 'ft_m.rsf')
    check('ftan F5 refuses an unknown noise=', p.returncode != 0 and 'noise' in p.stderr,
          p.stderr)


## ---- eikonal -------------------------------------------------------
## docs/specs/ftan-eikonal-v1.md sect. 5 in numpy, from the text, on top
## of the ftan helpers above: every station a virtual source, the picks
## on the receiver-side stack, the continuity on the reduced time, the
## plane fits and the sums per cell; then synthetics with known
## velocities after METHODS.md sect. 11 items 3, 4 and 7.

EK_KEYS = ('phase', 'group', 'scatter', 'groupscatter', 'hits', 'anis', 'fast', 'groupanis',
           'groupfast')


def ek_reference(vol, xy, o1, dt, fks, vmin, vmax, grid, ref, stackr=800.0, stackwl=1.0,
                 radius=800.0, nfit=6, tres=0.25, nmin=10, cov=0.5, nwl=1.0, bw=0.2,
                 amin=0.3, smin=3.0, phi0=0.125, t0mute=2, noise='both', f32=True):
    '''every map of sect. 5, virtual mode, for vol [master, receiver, lag]:
    a dict of [band, y, x]; the volume narrowed to float32 first unless
    f32 is False (a double volume, issue #195).'''
    nx, ny, dx, dy, ox, oy = grid
    n, n1 = len(xy), vol.shape[-1]
    it0   = int(round(-o1 / dt))
    npos  = n1 - it0
    nfft  = 1
    while nfft < 4 * n1:
        nfft *= 2
    w     = ft_mute(npos, t0mute)
    dist  = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    acc   = np.zeros((2, len(fks), ny, nx, 10))
    sec   = np.zeros((len(fks), ny, nx), dtype=int)
    for m in range(n):
        rr   = dist[m]
        x    = (vol[m].astype('=f4') if f32 else vol[m]).astype('=f8')
        live = np.array([j != m and np.any(x[j] != 0) for j in range(n)])
        xp   = x[:, it0:] * w
        xn   = np.zeros_like(xp)
        xn[:, :it0 + 1] = x[:, it0::-1][:, :npos] * w[:it0 + 1]
        tg   = np.full((len(fks), n), np.nan)
        tp   = np.full((len(fks), n), np.nan)
        for k, fk in enumerate(fks):
            cr   = float(np.interp(fk, ref[:, 0], ref[:, 1]))
            lam  = cr / fk
            rad  = min(stackr, stackwl * lam) if stackr > 0 else 0.0
            rnb  = 0.5 * nwl * lam
            tm   = rr / cr
            bp   = np.array([ft_band(xp[j], nfft, dt, fk, bw)[:npos] for j in range(n)])
            bn   = np.array([ft_band(xn[j], nfft, dt, fk, bw)[:npos] for j in range(n)])
            tlo  = (rr / vmax / dt).astype(int)
            thi  = np.minimum((rr / vmin / dt).astype(int), npos - 1)
            ep   = np.array([np.sum(np.abs(bp[j, tlo[j]:thi[j] + 1]) ** 2) if thi[j] > tlo[j]
                             else 0.0 for j in range(n)])
            en   = np.array([np.sum(np.abs(bn[j, tlo[j]:thi[j] + 1]) ** 2) if thi[j] > tlo[j]
                             else 0.0 for j in range(n)])
            asym = (ep - en) / (ep + en + 1e-300)
            wgt  = {1: 1.0 / np.sqrt(np.sum(np.abs(bp) ** 2, 1) + 1e-300),
                    2: 1.0 / np.sqrt(np.sum(np.abs(bn) ** 2, 1) + 1e-300),
                    0: 1.0 / np.sqrt(np.sum(np.abs(0.5 * (bp + bn)) ** 2, 1) + 1e-300)}
            sig  = {1: bp, 2: bn, 0: 0.5 * (bp + bn)}
            for r in range(n):
                if not live[r] or rr[r] < 1.0 or rr[r] * fk / cr < nwl:
                    continue
                u = (1 if asym[r] > 0 else 2) if abs(asym[r]) >= amin else 0
                stk, cnt = np.zeros(npos, dtype=complex), 0
                nbrs = [r] + [j for j in range(n) if j != r and rad > 0 and dist[r, j] <= rad]
                for j in nbrs:
                    if not live[j] or rr[j] < (rnb if rad > 0 else 0.0):
                        continue
                    dl = tm[j] - tm[r]
                    ns = int(np.floor(dl / dt + 0.5))
                    t  = np.arange(npos)
                    ok = (t + ns >= 0) & (t + ns < npos)
                    stk[ok] += wgt[u][j] * sig[u][j, t[ok] + ns] * \
                        np.exp(1j * 2.0 * np.pi * fk * (dl - ns * dt))
                    cnt += 1
                if cnt < 1:
                    continue
                got = ft_pick(stk, dt, rr[r], fk, vmin, vmax, smin, phi0, rr[r] / cr, noise)
                if got is not None:
                    tg[k, r], tp[k, r] = got[0], got[1]
        order = np.argsort(rr, kind='stable')
        for k, fk in enumerate(fks):
            sref = 1.0 / float(np.interp(fk, ref[:, 0], ref[:, 1]))
            tmc = rr * sref
            for i in order:
                if not np.isfinite(tp[k, i]):
                    continue
                nb = [b for b in range(n) if b != i and dist[i, b] <= radius
                      and np.isfinite(tp[k, b]) and rr[b] < rr[i]]
                if len(nb) >= 2:
                    target = np.mean(tp[k, nb] - tmc[nb]) + tmc[i]
                    tp[k, i] += np.floor((target - tp[k, i]) * fk + 0.5) / fk
            for which, tt in enumerate((tp[k], tg[k])):
                for a in range(n):
                    if a == m or not np.isfinite(tt[a]):
                        continue
                    pts = [a] + [b for b in range(n) if b != a and b != m
                                 and dist[a, b] <= radius and np.isfinite(tt[b])]
                    if len(pts) < nfit:
                        continue
                    A = np.column_stack([np.ones(len(pts)), xy[pts, 0], xy[pts, 1]])
                    sol = np.linalg.lstsq(A, tt[pts], rcond=None)[0]
                    res = np.sqrt(np.mean((tt[pts] - A @ sol) ** 2))
                    if res > (2.0 * tres if which else tres):
                        continue
                    s = np.hypot(sol[1], sol[2])
                    if s < 1.0 / vmax or s > 1.0 / vmin:
                        continue
                    ix = int(np.floor((xy[a, 0] - ox) / dx))
                    iy = int(np.floor((xy[a, 1] - oy) / dy))
                    if not (0 <= ix < nx and 0 <= iy < ny):
                        continue
                    psi = np.arctan2(sol[2], sol[1])
                    c2, s2 = np.cos(2 * psi), np.sin(2 * psi)
                    acc[which, k, iy, ix] += [1, c2, s2, s, s * c2, s * s2, c2 * c2, s2 * s2,
                                              c2 * s2, s * s]
                    if which == 0:
                        sec[k, iy, ix] |= 1 << min(max(int(np.floor((psi + np.pi) /
                                                                    (2 * np.pi) * 8)), 0), 7)
    out = {key: np.zeros((len(fks), ny, nx)) for key in EK_KEYS}
    out['hits'] = acc[0, ..., 0].copy()
    need = int(cov * 8.0 + 0.999)
    for which, (vk, sk, ak, fk_) in enumerate((('phase', 'scatter', 'anis', 'fast'),
                                              ('group', 'groupscatter', 'groupanis',
                                               'groupfast'))):
        for idx in np.ndindex(len(fks), ny, nx):
            A = acc[(which,) + idx]
            if A[0] < nmin:
                continue
            s0  = A[3] / A[0]
            var = A[9] / A[0] - s0 * s0
            coef, fit = np.array([s0, 0.0, 0.0]), False
            if bin(int(sec[idx])).count('1') >= need:
                M = np.array([[A[0], A[1], A[2]], [A[1], A[6], A[8]], [A[2], A[8], A[7]]])
                if abs(np.linalg.det(M)) > 1e-12 * A[0] ** 3:
                    coef, fit = np.linalg.solve(M, A[3:6]), True
            if coef[0] <= 0:
                continue
            out[vk][idx] = 1.0 / coef[0]
            out[sk][idx] = np.sqrt(max(var, 0.0)) / s0
            if fit:
                out[ak][idx] = np.hypot(coef[1], coef[2]) / coef[0]
                out[fk_][idx] = np.degrees(0.5 * np.arctan2(coef[2], coef[1]) + 0.5 * np.pi)
    return out


def ek_array(n, sp, seed):
    '''an n by n grid of stations sp metres apart, each moved at random by up to 15 percent of sp.'''
    gx, gy = np.meshgrid(np.arange(n) * sp, np.arange(n) * sp)
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    return xy + np.random.default_rng(seed).uniform(-0.15 * sp, 0.15 * sp, xy.shape)


def ek_wavelet(lag, tau, f0, width):
    t = lag - tau
    return np.exp(-0.5 * (t / width) ** 2) * np.cos(2.0 * np.pi * f0 * t)


def ek_run(build, work, tag, vp, rp, *args, threads=None, side=True):
    '''one run with every map named; (process, dict of arrays [band, y, x]).'''
    outs = {k: work / f'ek_{tag}_{k}.rsf' for k in EK_KEYS}
    env  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    if threads is not None:
        env['OMP_NUM_THREADS'] = str(threads)
    named = [f'{k}out={outs[k]}' for k in EK_KEYS[1:]] if side else []
    cmd  = [str(build / 'gb'), 'eikonal', f'recs={rp}', *[str(a) for a in args], *named,
            str(vp), str(outs['phase'])]
    p    = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return p, None
    keys = EK_KEYS if side else ('phase',)
    return p, {k: read_output(outs[k]) for k in keys}


def test_eikonal(build, work):
    ## E1, the numpy evaluation: 49 stations, a noisy symmetric arrival at
    ## r/1000, two bands; with the stack and without it: every map equals
    ## numpy's
    xy  = ek_array(7, 200.0, 5)
    n   = len(xy)
    o1, dt, n1 = -5.0, 0.02, 501
    lag = o1 + dt * np.arange(n1)
    rng = np.random.default_rng(12)
    vol = np.zeros((n, n, n1))
    for m in range(n):
        for r in range(m + 1, n):
            d  = float(np.hypot(*(xy[r] - xy[m])))
            tr = ek_wavelet(lag, d / 1000.0, 4.0, 0.25) + ek_wavelet(lag, -d / 1000.0, 4.0, 0.25) + \
                0.05 * rng.standard_normal(n1)
            vol[m, r], vol[r, m] = tr, tr[::-1]
    rp   = sl_recs(work, 'ek1', xy)
    vp   = sl_volume(work, 'ek1', vol, o1, dt)
    cp   = ft_curve(work, 'ek1', [1.0, 8.0], [1080.0, 1040.0])
    curve = np.array([[1.0, 1080.0], [8.0, 1040.0]], dtype='=f4')
    grid = (3, 3, 450.0, 450.0, -100.0, -100.0)
    gargs = ['nx=3', 'ny=3', 'dx=450', 'dy=450', 'ox=-100', 'oy=-100']
    base = ['fmin=3.5', 'fmax=4.5', 'nf=2', 'vmin=700', 'vmax=2500', 'radius=300', 'nfit=5',
            'nmin=3', 'nwl=1.5', *gargs]
    for tag, args, kw in (('the stack', ['stackr=300'], dict(stackr=300.0)),
                          ('no stack', ['stackr=0'], dict(stackr=0.0))):
        p, got = ek_run(build, work, 'e1', vp, rp, *base, f'ref={cp}', *args)
        check(f'eikonal E1 {tag} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        ref = ek_reference(vol, xy, o1, dt, [3.5, 4.5], 700.0, 2500.0, grid, curve,
                           radius=300.0, nfit=5, nmin=3, nwl=1.5, **kw)
        check(f'eikonal E1 {tag}: the cells mapped are numpy\'s, most of them',
              np.array_equal(got['phase'].reshape(ref['phase'].shape) > 0, ref['phase'] > 0)
              and (ref['phase'] > 0).sum() >= 12, f'{(ref["phase"] > 0).sum()}')
        for k in EK_KEYS:
            g = got[k].reshape(ref[k].shape)
            check(f'eikonal E1 {tag}: {k} equals the numpy evaluation of sect. 5',
                  np.allclose(g, ref[k], rtol=1e-4, atol=1e-4 if 'fast' in k else 1e-6),
                  f'{np.abs(g - ref[k]).max()}')
    stale_blocks(build, work, 'ek_e1', vp, 'eikonal', f'recs={rp}', *base, f'ref={cp}',
                 out=work / 'ek_e1_refused.rsf')
    lone_block(build, work, 'ek_e1', vp, 'eikonal', f'recs={rp}', *base, f'ref={cp}')
    ## one source's times, where the sign shows: the maps, gradients of
    ## the times, need not move with half a cycle at every station
    transverse_block(build, work, 'ek_e1', vp, 'eikonal', f'recs={rp}', *base, f'ref={cp}',
                     'master=0', side='timesout')
    transverse_even(build, work, 'ek_e1', 'eikonal', f'recs={rp}', *base, f'ref={cp}',
                    'master=0', side='timesout',
                    blocks={b: (vp, []) for b in ('ZZ', 'TT', 'RR')})
    outs = []
    for nthr in (1, 3):
        p, got = ek_run(build, work, f'e1t{nthr}', vp, rp, *base, f'ref={cp}', 'stackr=300',
                        threads=nthr)
        outs.append(b''.join(got[k].astype('=f4').tobytes() for k in EK_KEYS)
                    if got is not None else None)
    check('eikonal E1 is the same bytes at one and three threads',
          outs[0] is not None and outs[0] == outs[1])

    ## E1, ref= as the curve pickpanel writes (issue #358), on E1's
    ## volume: E1's reference on a frequency axis float32 cannot hold,
    ## the bin beside the first band zero. a double curve makes the
    ## maps double, as double pairs do
    fb  = 1.3 + 0.4 * np.arange(12)                         # [Hz]
    vb  = 1080.0 - 40.0 * (fb - 1.0) / 7.0                  # [m/s]
    vb[[0, 5, 11]] = 0.0
    ref_curve_checks(work, 'eikonal',
                     lambda rf: ek_run(build, work, 'rc', vp, rp, *base, f'ref={rf}',
                                       'stackr=300'), 1.3, 0.4, vb)
    ## a point of ref= that is not finite is left out and counted, as
    ## pickdisp leaves it (part of issue #358), where eikonal refused
    ## the reference: E1's bands, 3.5 and 4.5 Hz, lie between the three
    ## points, and the curve above takes a nan in its bin at 3.7 Hz
    ref_finite_checks(work, 'eikonal',
                      lambda rf: ek_run(build, work, 'rn', vp, rp, *base, f'ref={rf}',
                                        'stackr=300'),
                      [3.0, 4.0, 5.0], [1075.0, 1060.0, 1052.0], 1.3, 0.4, vb, 6)

    ## E6, float64 (issue #195): E1's volume, its jittered coordinates and a
    ## reference 1e-9 m/s off float32's, each as native_double, alone and
    ## beside the float others. a double input of the three makes every map
    ## native_double, hitsout=, a count, native_float, and the maps equal
    ## numpy's float64 evaluation of sect. 5: the velocities to DTOL; the
    ## scatter and anisotropy, differences of sums near the slowness, to
    ## 1e-12 of it; the fast azimuth, an angle of those differences, to
    ## 1e-12 of the slowness over the anisotropy, in degrees
    ax3  = [rsf.Axis(n1, dt, o1, 'Lag', 's'), rsf.Axis(n, 1.0, 0.0, 'Receiver', None),
            rsf.Axis(n, 1.0, 0.0, 'Master', None)]
    axr  = [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(n, 1.0, 0.0, 'Receiver', None)]
    axc  = [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(2, 1.0, 0.0, None, None)]
    cv64 = curve.astype('=f8') + np.array([0.0, 1e-9])
    vp64, rp64, cp64 = work / 'ek6_vol64.rsf', work / 'ek6_recs64.rsf', work / 'ek6_ref64.rsf'
    write_double(vp64, vol, ax3)
    write_double(rp64, xy, axr)
    write_double(cp64, cv64, axc)
    xy32 = xy.astype('=f4').astype('=f8')
    kinds = {k: 'native_float' if k == 'hits' else 'native_double' for k in EK_KEYS}
    for tag, vx, rx, cx, f32, xyx, cvx in (
            ('a double volume, recs= and ref=', vp64, rp64, cp64, False, xy, cv64),
            ('a double volume, float recs= and ref=', vp64, rp, cp, False, xy32, curve),
            ('double recs= beside a float volume and ref=', vp, rp64, cp, True, xy, curve),
            ('a double ref= beside a float volume and recs=', vp, rp, cp64, True, xy32, cv64)):
        p, got = ek_run(build, work, 'e6', vx, rx, *base, f'ref={cx}', 'stackr=300')
        check(f'eikonal E6 {tag} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        fmts = {k: out_format(work / f'ek_e6_{k}.rsf') for k in EK_KEYS}
        check(f'eikonal E6 {tag}: every map is native_double, hitsout= native_float',
              fmts == kinds, f'{fmts}')
        ref = ek_reference(vol, xyx, o1, dt, [3.5, 4.5], 700.0, 2500.0, grid, cvx,
                           radius=300.0, nfit=5, nmin=3, nwl=1.5, stackr=300.0, f32=f32)
        check(f'eikonal E6 {tag}: the cells mapped are numpy\'s, every one',
              np.array_equal(got['phase'].reshape(ref['phase'].shape) > 0, ref['phase'] > 0)
              and (ref['phase'] > 0).sum() == 18, f'{(ref["phase"] > 0).sum()}')
        for k in EK_KEYS:
            g = got[k].reshape(ref[k].shape)
            if k in ('phase', 'group', 'hits'):
                tol, ok = 'DTOL', np.allclose(g, ref[k], rtol=DTOL, atol=0.0)
            elif 'fast' in k:
                an  = ref['groupanis' if 'group' in k else 'anis']
                tol = '1e-12 of the slowness over the anisotropy'
                ok  = bool(np.all(np.abs(g - ref[k]) <=
                                  np.degrees(1e-12) / np.maximum(an, 1e-3)))
            else:
                tol, ok = '1e-12', np.allclose(g, ref[k], rtol=1e-12, atol=1e-12)
            check(f'eikonal E6 {tag}: {k} equals numpy\'s float64 evaluation to {tol}', ok,
                  f'{np.abs(g - ref[k]).max()}')

    ## E6, the values only move: recs= and ref= as double holding float32's
    ## values give a float volume the maps and times (master=, timesout=) of
    ## the float run, now as native_double, which narrow to its bytes; the
    ## double run is the same bytes at one and three threads
    rq, cq = work / 'ek6_recsq.rsf', work / 'ek6_refq.rsf'
    write_double(rq, xy32, axr)
    write_double(cq, curve, axc)
    tms = {}
    for tag, rx, cx in (('f', rp, cp), ('q', rq, cq)):
        tf6 = work / f'ek6_{tag}_times.rsf'
        p, got = ek_run(build, work, f'e6{tag}', vp, rx, *base, f'ref={cx}', 'stackr=300',
                        'master=24', f'timesout={tf6}')
        if got is not None:
            tms[tag] = (got, read_output(tf6), out_format(tf6))
    check('eikonal E6 float recs= and ref= held as double give the float run\'s maps and '
          'times, as native_double',
          len(tms) == 2 and tms['q'][2] == 'native_double' and tms['f'][2] == 'native_float'
          and all(np.array_equal(tms['q'][0][k].astype('=f4'), tms['f'][0][k]) for k in EK_KEYS)
          and np.array_equal(tms['q'][1].astype('=f4'), tms['f'][1])
          and np.any(tms['f'][1] != 0) and np.any(tms['f'][0]['phase'] > 0), f'{len(tms)}')
    outs = []
    for nthr in (1, 3):
        p, got = ek_run(build, work, f'e6t{nthr}', vp64, rp64, *base, f'ref={cp64}',
                        'stackr=300', threads=nthr)
        outs.append(b''.join(got[k].tobytes() for k in EK_KEYS) if got is not None else None)
    check('eikonal E6 a double run is the same bytes at one and three threads',
          outs[0] is not None and outs[0] == outs[1])

    ## E6, the refusals: an int volume in the one line of the converted
    ## tools; an int recs= as before
    vpi = work / 'ek6_int.rsf'
    with rsf.create(vpi, axes=ax3, data_format='native_int') as w:
        w.array[:] = np.round(vol * 100).astype('=i4')
    p = run(build, 'eikonal', f'recs={rp}', f'ref={cp}', *base, vpi, out=work / 'ek6_r.rsf')
    check('eikonal E6 refuses an int volume: float or double data only',
          p.returncode != 0 and p.stderr.strip() == 'eikonal: float or double data only; '
          'run dd first', p.stderr)
    rpi = work / 'ek6_recsint.rsf'
    with rsf.create(rpi, axes=axr, data_format='native_int') as w:
        w.array[:] = np.round(xy).astype('=i4')
    p = run(build, 'eikonal', f'recs={rpi}', f'ref={cp}', *base, vp, out=work / 'ek6_r.rsf')
    check('eikonal E6 refuses an int recs=', p.returncode != 0 and len(p.stderr.splitlines()) == 1,
          p.stderr)

    ## E2, METHODS item 3 in virtual mode: a homogeneous 1000 m/s medium,
    ## 100 stations 200 m apart, symmetric arrivals at r/c, 4 Hz. The
    ## plane fit averages a curved front, so the map reads fast by about
    ## R^2/8r^2 near each source: every cell within 3 percent of c and
    ## above it, as the methods' cube A read 1017 to 1027 outside its disk
    xy  = ek_array(10, 200.0, 3)
    n   = len(xy)
    o1, dt, n1 = -6.0, 0.02, 601
    lag = o1 + dt * np.arange(n1)
    vol = np.zeros((n, n, n1), dtype='=f4')
    for m in range(n):
        for r in range(m + 1, n):
            d = float(np.hypot(*(xy[r] - xy[m])))
            vol[m, r] = ek_wavelet(lag, d / 1000.0, 4.0, 0.25) + \
                ek_wavelet(lag, -d / 1000.0, 4.0, 0.25)
            vol[r, m] = vol[m, r][::-1]
    rp  = sl_recs(work, 'ek2', xy)
    vp  = sl_volume(work, 'ek2', vol, o1, dt)
    cp  = ft_curve(work, 'ek2', [1.0, 8.0], [1050.0, 1050.0])
    run2 = ['fmin=4', 'fmax=4', 'nf=1', 'vmin=700', 'vmax=2500', 'radius=300', 'nwl=2',
            'nx=4', 'ny=4', 'dx=450', 'dy=450', 'ox=-100', 'oy=-100', 'nmin=5', 'phi0=0']
    p, got = ek_run(build, work, 'e2', vp, rp, *run2, f'ref={cp}')
    check('eikonal E2 runs', p.returncode == 0, p.stderr)
    if got is not None:
        ph, gr, an = got['phase'], got['group'], got['anis']
        check('eikonal E2 every cell is mapped, within 3 percent of c and above it',
              bool(np.all(ph > 1000.0) and np.all(ph < 1030.0)), f'{ph.ravel()}')
        check('eikonal E2 the group map too', bool(np.all(gr > 1000.0) and np.all(gr < 1030.0)),
              f'{gr.ravel()}')
        check('eikonal E2 the anisotropy of a homogeneous medium stays small: median under '
              '1 percent, none above 2.5', np.median(an) < 0.01 and an.max() < 0.025,
              f'{an.ravel()}')

    ## E3, METHODS item 4: a reference 20 percent fast (1200 m/s) puts the
    ## phase times of the stations beyond 750 m a cycle off at 4 Hz; from a
    ## source inside the array, with at least two nearer stations within
    ## radius= of each, the continuity on the reduced time brings every one
    ## back to r/c. A station with fewer keeps its cycle, so from a corner
    ## of this jittered grid some along the edges stay off
    cpw = ft_curve(work, 'ek3', [1.0, 8.0], [1200.0, 1200.0])
    tf  = work / 'ek_e3_times.rsf'
    run3 = [a for a in run2 if not a.startswith('radius=')] + ['radius=400']
    p   = run(build, 'eikonal', f'recs={rp}', *run3, f'ref={cpw}', 'stackr=0', 'master=55',
              f'timesout={tf}', vp, out=work / 'ek_e3.rsf')
    check('eikonal E3 runs with master= and timesout=', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        T  = read_output(tf).reshape(4, n)
        d  = np.hypot(*(xy - xy[55]).T)
        ok = T[1] != 0
        e0 = (T[1][ok] - d[ok] / 1000.0) * 4.0
        e1 = (T[2][ok] - d[ok] / 1000.0) * 4.0
        check('eikonal E3 before the continuity most stations sit a whole cycle off',
              int(np.sum(np.abs(np.abs(e0) - 1.0) < 0.05)) >= 40, f'{np.round(e0, 2)}')
        check('eikonal E3 after it every station is within 0.05 cycle of r/c',
              ok.sum() >= 60 and bool(np.all(np.abs(e1) < 0.05)), f'{np.round(e1, 2)}')

    ## E4, METHODS item 7 cube B in small: one real source 5 km north, every
    ## pair's arrival at (d_m - d_r)/c (xcorr's sign), noise half its
    ## amplitude. srcmode=point maps c; the opposite sign= keeps fewer picks
    ## and scatters; the virtual model, the wrong one here, scatters too
    src = np.array([900.0, 6000.0])
    ds  = np.hypot(*(xy - src).T)
    rng = np.random.default_rng(4)
    vol = np.zeros((n, n, n1), dtype='=f4')
    for m in range(n):
        for r in range(n):
            if r != m:
                vol[m, r] = ek_wavelet(lag, (ds[m] - ds[r]) / 1000.0, 4.0, 0.25) + \
                    0.5 * rng.standard_normal(n1)
    vp4 = sl_volume(work, 'ek4', vol, o1, dt)
    pt  = ['srcmode=point', 'xsrc=900', 'ysrc=6000']
    p, got = ek_run(build, work, 'e4', vp4, rp, *run2, f'ref={cp}', *pt, side=False)
    check('eikonal E4 srcmode=point runs', p.returncode == 0, p.stderr)
    if got is not None:
        ph = got['phase']
        check('eikonal E4 srcmode=point maps c within 2 percent in every cell',
              bool(np.all(np.abs(ph / 1000.0 - 1.0) < 0.02)), f'{ph.ravel()}')
    p2, got2 = ek_run(build, work, 'e4n', vp4, rp, *run2, f'ref={cp}', *pt, 'sign=-1',
                      side=False)
    picks = [int(e.split(' station picks')[0].split()[-1]) if ' station picks' in e else -1
             for e in (p.stderr, p2.stderr)]
    check('eikonal E4 the opposite sign= keeps under three quarters of the picks and '
          'scatters', picks[0] > 0 and 0 <= picks[1] < 0.75 * picks[0] and got2 is not None
          and np.abs(got2['phase'] / 1000.0 - 1.0).max() > 0.05, f'{picks}')
    p3, got3 = ek_run(build, work, 'e4v', vp4, rp, *run2, f'ref={cp}', side=False)
    check('eikonal E4 the virtual model does not recover c from one source\'s field',
          got3 is not None and np.abs(got3['phase'] / 1000.0 - 1.0).max() > 0.03,
          f'{got3["phase"].ravel() if got3 is not None else p3.stderr}')

    ## sect. 9 D6 in a source-aware mode, where the two-sided trace leaves
    ## room before the window: the same source without noise, and a burst
    ## 5.6 s before zero lag on the trace of station 75, 400 m nearer the
    ## source than station 55, in 55's gather, more than 2 s before the
    ## window. noise=both takes it into the ratio and rejects that pick;
    ## noise=after does not see it
    vol5 = np.zeros((n, n, n1), dtype='=f4')
    for r in range(n):
        if r != 55:
            vol5[55, r] = ek_wavelet(lag, (ds[55] - ds[r]) / 1000.0, 4.0, 0.25)
    vol5[55, 75] += 20.0 * ek_wavelet(lag, -5.6, 4.0, 0.1)
    vp5 = sl_volume(work, 'ek5', vol5, o1, dt)
    tms = {}
    for nz in ('both', 'after'):
        tf5 = work / f'ek_n{nz}_times.rsf'
        p = run(build, 'eikonal', f'recs={rp}', *run2, f'ref={cp}', *pt, 'stackr=0',
                'master=55', f'timesout={tf5}', f'noise={nz}', vp5, out=work / 'ek_n.rsf')
        if p.returncode == 0:
            tms[nz] = read_output(tf5).reshape(4, n)
    check('eikonal E4 a burst before the window rejects that station\'s pick under '
          'noise=both and not under noise=after, the other picks the same',
          len(tms) == 2 and tms['both'][1, 75] == 0 and tms['after'][1, 75] != 0
          and int(np.sum(tms['after'][1] != 0)) >= 40
          and np.array_equal(np.delete(tms['both'][:2], 75, 1), np.delete(tms['after'][:2], 75, 1)),
          f'{[(k, v[1, 75], int(np.sum(v[1] != 0))) for k, v in tms.items()]}')

    ## E5, the refusals
    rc2 = run2 + [f'ref={cp}']
    for args, msg in ((['fmin=4', 'fmax=4', 'nf=1', 'vmin=700', 'vmax=2500', 'ny=4'],
                       'nx= must be given'),
                      (run2, 'ref= must be given'),
                      (rc2 + pt + ['vwin=0.2'], 'vwin= needs srcmode=virtual'),
                      (rc2 + ['srcmode=plane', 'az=90', 'cone=10'], 'cone= has no axis'),
                      (rc2 + ['srcmode=point'], 'srcmode=point needs xsrc='),
                      (rc2 + [f'timesout={tf}'], 'timesout= needs master='),
                      (rc2 + ['noise=before'], 'noise=')):
        p = run(build, 'eikonal', f'recs={rp}', *args, vp, out=work / 'ek_r.rsf')
        check(f'eikonal E5 refuses: {msg}', p.returncode != 0 and msg in p.stderr, p.stderr)

    ## E5, the default grid (issue #156): an nx or ny of 1 or 2 with
    ## neither its d nor its o given is refused in one line asking for
    ## them, since the stations' box with a one-cell margin takes three
    ## cells; with either given the run goes as before.
    rpg = sl_recs(work, 'ekg', np.array([[0.0, 0.0], [1000.0, 0.0], [0.0, 1000.0]]))
    vpg = sl_volume(work, 'ekg', np.zeros((3, 3, 401)), -2.0, 0.01)
    cpg = ft_curve(work, 'ekg', [1.0, 8.0], [1000.0, 1000.0])
    rg  = [f'ref={cpg}', 'fmin=2', 'fmax=2', 'nf=1', 'vmin=500', 'vmax=2000']
    for grid, refuse, ask in ((['nx=1', 'ny=1'], True, 'nx=1'),
                              (['nx=2', 'ny=2'], True, 'nx=2'),
                              (['nx=3', 'ny=2'], True, 'ny=2'),
                              (['nx=3', 'ny=3'], False, ''),
                              (['nx=1', 'dx=3000', 'ny=3'], False, ''),
                              (['nx=2', 'ox=-500', 'ny=3'], False, '')):
        p = run(build, 'eikonal', f'recs={rpg}', *rg, *grid, vpg, out=work / 'ek_g.rsf')
        lines = p.stderr.splitlines()
        if refuse:
            ok = p.returncode != 0 and len(lines) == 1 and ask in lines[0] and \
                f'give d{ask[1]}= and o{ask[1]}=' in lines[0]
        else:
            ok = p.returncode == 0
        check(f'{"" if refuse else "[control] "}eikonal E5 {" ".join(grid)} with the '
              f'grid\'s other edges left to it {"is refused" if refuse else "runs"}',
              ok, f'exit {p.returncode}: {p.stderr}')


## ---- pickheatmap ----------------------------------------------------
## the heatmap picker of the 2023 Kilauea chain (docs/specs/
## crossing-heatmap-v1.md). The reference is a binary32 evaluation of
## spec sect. 3 in numpy, written from the spec, so the tool is held to
## the program's arithmetic; the dots are a noise-free comb: per pair,
## every zero crossing of J0(2 pi f r / c(f)) matched to every zero.

HM_F32 = np.float32


def hm_mix32(x):
    m = 0xFFFFFFFF
    x = (x + 0x9e3779b9) & m
    x ^= x >> 16
    x = (x * 0x21f0aaad) & m
    x ^= x >> 15
    x = (x * 0x735a2d97) & m
    x ^= x >> 15
    return x


class HmStream:
    '''the program's xorshift32 stream of one pair, pass, realization and seed'''
    def __init__(self, ip, it, ireal, seed):
        s = hm_mix32(ip ^ hm_mix32(it ^ hm_mix32(ireal ^ hm_mix32(seed))))
        self.s = s if s else 0x9e3779b9

    def urand(self):
        x = self.s
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.s = x if x else 0x9e3779b9
        return HM_F32(HM_F32(self.s >> 8) / HM_F32(16777216.0))


def hm_lerp(x, y, xi):
    '''the program's lerp1d, in binary32'''
    n = len(x)
    if xi <= x[0]:
        return y[0]
    if xi >= x[n - 1]:
        return y[n - 1]
    lo, hi = 0, n - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if x[mid] <= xi:
            lo = mid
        else:
            hi = mid
    t = HM_F32((xi - x[lo]) / (x[hi] - x[lo] + HM_F32(1e-30)))
    return HM_F32(y[lo] + t * (y[hi] - y[lo]))


def hm_smooth(v):
    '''three passes of the five-point mean, shortened at the ends'''
    v = v.astype(HM_F32).copy()
    n = len(v)
    for _ in range(3):
        t = np.empty(n, HM_F32)
        for i in range(n):
            lo, hi = max(i - 2, 0), min(i + 2, n - 1)
            acc = HM_F32(0.0)
            for k in range(lo, hi + 1):
                acc = HM_F32(acc + v[k])
            t[i] = HM_F32(acc / HM_F32(hi - lo + 1))
        v = t
    return v


def hm_fill(v, fallback):
    '''gaps filled linearly inside, the end values held outside'''
    v = v.copy()
    ok = np.flatnonzero(v > 0)
    if len(ok) == 0:
        return np.full_like(v, fallback)
    a, b = ok[0], ok[-1]
    v[:a] = v[a]
    v[b + 1:] = v[b]
    for i in range(a + 1, b):
        if v[i] <= 0:
            j = i + 1
            while j < b and v[j] <= 0:
                j += 1
            t = HM_F32(HM_F32(1.0) / HM_F32(j - (i - 1)))
            v[i] = HM_F32(v[i - 1] + t * (v[j] - v[i - 1]))
    return v


def hm_seed(cp, fmin, fmax, tfrq):
    '''the Q-score seed of one pair: cp (noff, nbrn) complex'''
    best, bf, bc = HM_F32(-1.0), None, None
    nbrn = cp.shape[1]
    for row in cp:
        ok = (row.real > 0) & (row.imag > 0)
        tf, tc = row.real[ok].astype(HM_F32), row.imag[ok].astype(HM_F32)
        n = len(tf)
        if n < 2:
            continue
        L = HM_F32(HM_F32(n) / HM_F32(nbrn))
        B = min(max(HM_F32((tf[-1] - tf[0]) / HM_F32(HM_F32(fmax) - HM_F32(fmin))), HM_F32(0.0)),
                HM_F32(1.0))
        ss = HM_F32(0.0)
        for i in range(n - 1):
            d = HM_F32(tf[i + 1] - tf[i])
            if d > HM_F32(1e-12):
                ss = HM_F32(ss + HM_F32(abs(tc[i + 1] - tc[i]) / d))
        S = HM_F32(HM_F32(1.0) / HM_F32(HM_F32(1.0) + HM_F32(ss / HM_F32(n - 1))))
        Q = HM_F32(HM_F32(HM_F32(0.4) * L + HM_F32(0.3) * B) + HM_F32(0.3) * S)
        if Q > best:
            best, bf, bc = Q, tf, tc
    out = np.zeros(len(tfrq), HM_F32)
    if bf is None:
        return out
    for i, fj in enumerate(tfrq):
        if fj < bf[0] or fj > bf[-1]:
            continue
        lo = 0
        while lo < len(bf) - 1 and bf[lo + 1] < fj:
            lo += 1
        t = HM_F32((fj - bf[lo]) / (bf[lo + 1] - bf[lo] + HM_F32(1e-30)))
        out[i] = HM_F32(bc[lo] + t * (bc[lo + 1] - bc[lo]))
    return out


def hm_pick(dp, dist, ref_v, P, tfrq, stream, kz=None):
    '''spec sect. 3 for one pair: dp (nbrn, nz) complex; (picks, quality)'''
    nf, nc, cmin, dc, tdf = P['nf'], P['nc'], P['cmin'], P['dc'], P['tdf']
    nbrn = dp.shape[0]
    tobs, qual = np.zeros(nf, HM_F32), np.zeros(nf, HM_F32)
    fi, ci = dp.real.astype(HM_F32), dp.imag.astype(HM_F32)
    ok = (fi > 0) & (ci >= P['vmin']) & (ci <= P['vmax'])
    brn = np.broadcast_to(np.arange(nbrn)[:, None], fi.shape)[ok]
    f, c = fi[ok], ci[ok]
    nd = len(f)
    if nd < 4:
        return tobs, qual
    cnt = np.bincount(brn, minlength=nbrn)
    w = (HM_F32(1.0) / cnt[brn].astype(HM_F32)).astype(HM_F32)
    sf = np.empty(nd, HM_F32)
    for b in np.unique(brn):
        idx = np.flatnonzero(brn == b)
        d = np.abs(f[idx][:, None] - f[idx][None, :]).astype(HM_F32)
        d[d <= HM_F32(1e-6)] = HM_F32(1e30)
        near = d.min(1)
        near[near > HM_F32(1e20)] = HM_F32(0.05)
        sf[idx] = P['fwidth'] * near
    sc = np.empty(nd, HM_F32)
    tp = HM_F32(2.0 * np.pi)
    for k in range(nd):
        b = brn[k]
        if kz is None:
            ca = HM_F32(f[k] * dist / HM_F32(b)) if b > 0 else HM_F32(-1.0)
            cb = HM_F32(f[k] * dist / HM_F32(b + 2)) if b < nbrn - 1 else HM_F32(-1.0)
        else:
            ca = HM_F32(tp * f[k] * dist / kz[b - 1]) if b > 0 else HM_F32(-1.0)
            cb = HM_F32(tp * f[k] * dist / kz[b + 1]) if b < nbrn - 1 else HM_F32(-1.0)
        if ca > P['vmax']:
            ca = HM_F32(-1.0)
        if cb < P['vmin']:
            cb = HM_F32(-1.0)
        if ca >= 0 and cb >= 0:
            dlc = HM_F32(HM_F32(0.5) * HM_F32(abs(ca - c[k]) + abs(c[k] - cb)))
        elif ca >= 0:
            dlc = HM_F32(abs(ca - c[k]))
        elif cb >= 0:
            dlc = HM_F32(abs(c[k] - cb))
        else:
            dlc = HM_F32(dc * HM_F32(5.0))
        sc[k] = HM_F32(P['cheight'] * dlc)
    hmap = np.zeros((nc, nf), HM_F32)
    hraw = np.zeros((nc, nf), HM_F32)
    half = HM_F32(HM_F32(np.pi) * HM_F32(0.5))
    for k in range(nd):
        xf, xc, s_f, s_c, wk = f[k], c[k], sf[k], sc[k], w[k]
        w0 = wk
        if s_f < HM_F32(1e-10) or s_c < HM_F32(1e-10):
            continue
        if P['priorup'] > 0 and P['priordn'] > 0:
            ra = hm_lerp(tfrq, ref_v, xf)
            sp = HM_F32(P['priorup'] * ra) if xc >= ra else HM_F32(P['priordn'] * ra)
            dv = HM_F32((xc - ra) / HM_F32(sp + HM_F32(1.0)))
            wk = HM_F32(wk * np.exp(HM_F32(HM_F32(-0.5) * dv) * dv, dtype=HM_F32))
        i_lo = max(int(np.floor((xf - s_f - tfrq[0]) / tdf)), 0)
        i_hi = min(int(np.ceil((xf + s_f - tfrq[0]) / tdf)), nf - 1)
        j_lo = max(int(np.floor((xc - s_c - cmin) / dc)), 0)
        j_hi = min(int(np.ceil((xc + s_c - cmin) / dc)), nc - 1)
        for j in range(j_lo, j_hi + 1):
            v = HM_F32((HM_F32(cmin + HM_F32(j) * dc) - xc) / s_c)
            if abs(v) >= 1:
                continue
            kv = np.cos(half * v, dtype=HM_F32)
            for i in range(i_lo, i_hi + 1):
                u = HM_F32((tfrq[i] - xf) / s_f)
                if HM_F32(u * u + v * v) < 1:
                    kk = HM_F32(np.cos(half * u, dtype=HM_F32) * kv)
                    hmap[j, i] = HM_F32(hmap[j, i] + HM_F32(wk * kk))
                    hraw[j, i] = HM_F32(hraw[j, i] + HM_F32(w0 * kk))
    gmax = hmap.max()
    if gmax < HM_F32(1e-10):
        return tobs, qual
    flr = HM_F32(HM_F32(0.1) * gmax)
    c_last, npick = ref_v[0], 0
    jflr = int(np.floor((P['reflo'] - cmin) / dc))
    for i in range(nf):
        cp = ref_v[i] if npick == 0 else HM_F32(P['refwt'] * ref_v[i] +
                                                 HM_F32(HM_F32(1.0) - P['refwt']) * c_last)
        jlo = max(int(np.floor((cp - P['hwdn'] - cmin) / dc)), jflr, 0)
        jhi = min(int(np.ceil((cp + P['hwup'] - cmin) / dc)), nc - 1)
        if jlo > jhi:
            continue
        col = hmap[jlo:jhi + 1, i]
        if not P['draw']:
            jb = int(np.argmax(col))
            if col[jb] <= flr:
                continue
            jbst = jlo + jb
            vel = HM_F32(cmin + HM_F32(jbst) * dc)
            if 0 < jbst < nc - 1:
                ym, y0, yp = hmap[jbst - 1, i], hmap[jbst, i], hmap[jbst + 1, i]
                dn = HM_F32(HM_F32(ym - HM_F32(2.0) * y0) + yp)
                if dn < HM_F32(-1e-10):
                    vel = HM_F32(vel + HM_F32(HM_F32(HM_F32(0.5) * HM_F32(ym - yp)) / dn) * dc)
        else:
            above = np.where(col > flr, col, HM_F32(0.0))
            wsum = HM_F32(0.0)
            for h in above:
                wsum = HM_F32(wsum + h)
            if wsum < HM_F32(1e-10):
                continue
            r = HM_F32(stream.urand() * wsum)
            acc, jbst = HM_F32(0.0), -1
            for jj, h in enumerate(above):
                acc = HM_F32(acc + h)
                if acc >= r:
                    jbst = jlo + jj
                    break
            if jbst < 0:
                continue
            vel = HM_F32(cmin + HM_F32(HM_F32(HM_F32(jbst) + stream.urand()) - HM_F32(0.5)) * dc)
        if npick > 0 and vel > c_last + P['slopetol']:
            continue
        if P['vmin'] <= vel <= P['vmax']:
            tobs[i], c_last, npick = vel, vel, npick + 1
    jj = np.arange(nc)
    for i in range(nf):
        cc = tobs[i]
        if cc <= 0:
            continue
        dcb = HM_F32(cc * cc / HM_F32(HM_F32(HM_F32(2.0) * tfrq[i]) * dist + HM_F32(1e-30)))
        jp = int(np.floor((cc - cmin) / dc + HM_F32(0.5)))
        nl = max(int(np.ceil(HM_F32(0.4) * dcb / dc)), 1)
        inl = np.abs(jj - jp) <= nl
        h1 = max(HM_F32(0.0), hraw[inl, i].max()) if inl.any() else HM_F32(0.0)
        h2 = max(HM_F32(0.0), hraw[~inl, i].max()) if (~inl).any() else HM_F32(0.0)
        q = HM_F32(HM_F32(1.0) - h2 / h1) if h1 > HM_F32(1e-10) else HM_F32(0.0)
        qual[i] = min(max(q, HM_F32(0.0)), HM_F32(1.0))
    return tobs, qual


def hm_cfun(f):
    '''the comb's true phase velocity, m/s'''
    return 700.0 + 600.0 * np.exp(-1.5 * f)


def hm_synth(work, tag, npar=12, nz=40, nbrn=30, kmin=-6, kmax=6, fmin=0.3, fmax=2.5, seed=1,
             truth_only=False):
    '''the noise-free comb: dots, curves, the six- and three-row pair
    tables and the stations; returns the paths and the separations'''
    from gabbro.passive.seislib_pick import j0_zeros
    rng = np.random.default_rng(seed)
    z = j0_zeros(nbrn + 60)
    th = rng.uniform(0, 2 * np.pi, npar)
    rr = rng.uniform(1800.0, 4400.0, npar)
    xs = rng.uniform(0.0, 6000.0, (npar, 2)).astype(HM_F32)
    xr = (xs + np.column_stack([rr * np.cos(th), rr * np.sin(th)])).astype(HM_F32)
    dist = np.array([HM_F32(np.hypot(float(b[0]) - float(a[0]), float(b[1]) - float(a[1])))
                     for a, b in zip(xs, xr)], HM_F32)
    noff = kmax - kmin + 1
    dots = np.zeros((npar, nbrn, nz), np.complex64)
    curves = np.zeros((npar, noff, nbrn), np.complex64)
    for p in range(npar):
        r = float(dist[p])
        tab = np.zeros((nbrn, nz, 2), HM_F32)
        cnt = np.zeros(nbrn, int)
        for n, zn in enumerate(z):
            def g(f):
                return 2 * np.pi * f * r / hm_cfun(f) - zn
            if g(fmin) > 0:
                continue
            if g(fmax) < 0:
                break
            a, b = fmin, fmax
            for _ in range(60):
                m = 0.5 * (a + b)
                if g(m) > 0:
                    b = m
                else:
                    a = m
            fc = HM_F32(0.5 * (a + b))
            for gb in range(nbrn):
                if (truth_only and gb != n) or cnt[gb] >= nz:
                    continue
                tab[gb, cnt[gb]] = (fc, HM_F32(HM_F32(2 * np.pi) * fc * dist[p] / HM_F32(z[gb])))
                cnt[gb] += 1
        dots[p] = tab[:, :, 0] + 1j * tab[:, :, 1]
        for ko, k in enumerate(range(kmin, kmax + 1)):
            pts, prev = [], None
            for b in range(nbrn):
                iz = b + k
                if iz < 0 or iz >= nz or tab[b, iz, 0] <= 0:
                    continue
                f, c = tab[b, iz]
                if prev is not None and (f <= prev[0] or (c - prev[1]) / (f - prev[0]) > 0):
                    continue
                pts.append(f + 1j * c)
                prev = (f, c)
            curves[p, ko, :len(pts)] = pts
    paths = {k: work / f'hm_{tag}_{k}.rsf' for k in ('dots', 'curves', 'p6', 'p3', 'recs')}
    ax = rsf.Axis
    with rsf.create(paths['dots'], axes=[ax(nz, 1.0, 0.0, None, None), ax(nbrn, 1.0, 0.0, None, None),
                                         ax(npar, 1.0, 0.0, None, None)],
                    data_format='native_complex', keys={'kernel': 'j0'}) as wr:
        wr.array[:] = dots
    with rsf.create(paths['curves'], axes=[ax(nbrn, 1.0, 0.0, None, None),
                                           ax(noff, 1.0, float(kmin), None, None),
                                           ax(npar, 1.0, 0.0, None, None)],
                    data_format='native_complex') as wr:
        wr.array[:] = curves
    p6 = np.zeros((npar, 6), HM_F32)
    p6[:, 0], p6[:, 1] = 2 * np.arange(npar) + 1, 2 * np.arange(npar)
    p6[:, 2:4], p6[:, 4:6] = xr, xs
    write_input(paths['p6'], p6, [ax(6, 1.0, 0.0, None, None), ax(npar, 1.0, 0.0, None, None)])
    p3 = np.zeros((npar, 3), HM_F32)
    p3[:, 0], p3[:, 1], p3[:, 2] = 2 * np.arange(npar), 2 * np.arange(npar) + 1, dist / HM_F32(1000)
    write_input(paths['p3'], p3, [ax(3, 1.0, 0.0, None, None), ax(npar, 1.0, 0.0, None, None)])
    rec = np.zeros((2 * npar, 2), HM_F32)
    rec[0::2], rec[1::2] = xs, xr
    write_input(paths['recs'], rec, [ax(2, 1.0, 0.0, None, None), ax(2 * npar, 1.0, 0.0, None, None)])
    return paths, dist, dots, curves, p6


## the delivered method A (DELIVERABLES/par.txt), reflo= lowered to 600 m/s
## under the comb's slowest, 716 m/s
HM_A = dict(nf=21, fmin=0.4, fmax=2.4, nc=2000, cmin=200.0, cmax=5000.0, fwidth=0.6, cheight=0.3,
            vmin=100.0, vmax=3600.0, priorup=1.0, priordn=0.8, hwup=1000.0, hwdn=2000.0,
            slopetol=25.0, refwt=0.0, reflo=600.0, refhi=3600.0, draw=0)


def hm_args(P, extra=()):
    keys = ('nf', 'fmin', 'fmax', 'nc', 'cmin', 'cmax', 'fwidth', 'cheight', 'vmin', 'vmax',
            'priorup', 'priordn', 'hwup', 'hwdn', 'slopetol', 'refwt', 'reflo', 'refhi')
    return [f'{k}={P[k]:g}' for k in keys] + ['pick=draw' if P['draw'] else 'pick=max'] + list(extra)


def hm_run(build, work, tag, dots, *args, threads=None):
    '''one run; (process, picks [pair, freq], quality, reference)'''
    out, q, r = (work / f'hm_{tag}_{k}.rsf' for k in ('picks', 'q', 'ref'))
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    if threads is not None:
        env['OMP_NUM_THREADS'] = str(threads)
    cmd = [str(build / 'gb'), 'pickheatmap', *[str(a) for a in args], f'qout={q}', f'refout={r}',
           str(dots), str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return p, None, None, None
    return p, read_output(out), read_output(q), read_output(r).ravel()


def hm_ref_from_curves(curves, P, tfrq):
    '''the seed reference: the median Q-score curve, filled, smoothed, clamped'''
    seeds = np.array([hm_seed(cp, P['fmin'], P['fmax'], tfrq) for cp in curves])
    ref = np.zeros(P['nf'], HM_F32)
    for i in range(P['nf']):
        col = np.sort(seeds[:, i][seeds[:, i] > 0])
        ref[i] = col[len(col) // 2] if len(col) >= 3 else 0
    ref = hm_smooth(hm_fill(ref, HM_F32(1500.0)))
    return np.clip(ref, HM_F32(P['reflo']), HM_F32(P['refhi'])).astype(HM_F32)


def hm_grid(P):
    '''the parameters in binary32, and the pick frequencies'''
    Q = dict(P)
    Q['tdf'] = HM_F32((HM_F32(P['fmax']) - HM_F32(P['fmin'])) / HM_F32(P['nf'] - 1))
    Q['dc'] = HM_F32((HM_F32(P['cmax']) - HM_F32(P['cmin'])) / HM_F32(P['nc'] - 1))
    for k in ('cmin', 'vmin', 'vmax', 'priorup', 'priordn', 'hwup', 'hwdn', 'slopetol', 'refwt',
              'reflo', 'fwidth', 'cheight'):
        Q[k] = HM_F32(P[k])
    tfrq = (HM_F32(P['fmin']) + np.arange(P['nf'], dtype=HM_F32) * Q['tdf']).astype(HM_F32)
    return Q, tfrq


def hm_within(a, tru):
    '''the fraction of the picks within 5 per cent of the truth'''
    t = np.broadcast_to(tru[None, :], a.shape)
    m = a > 0
    return float(np.mean(np.abs(a[m] - t[m]) / t[m] < 0.05)) if m.any() else 0.0


def test_pickheatmap(build, work):
    paths, dist, dots, curves, p6 = hm_synth(work, 's')
    P = dict(HM_A)
    Q, tfrq = hm_grid(P)
    base = [f'pairs={paths["p6"]}', f'curves={paths["curves"]}']
    ax = rsf.Axis

    ## H1 to H3: pick=max and pick=draw against the binary32 reference,
    ## and the Q-score seed reference
    want_ref = hm_ref_from_curves(curves, P, tfrq)
    p, got, gq, gref = hm_run(build, work, 'h1', paths['dots'], *base, *hm_args(P))
    check('pickheatmap H1 runs', p.returncode == 0, p.stderr)
    if got is None:
        return
    check('pickheatmap H3 the seed reference is the median of the Q-score curves',
          np.allclose(gref, want_ref, rtol=1e-6, atol=1e-3), f'{gref} vs {want_ref}')
    want = np.zeros_like(got)
    wq = np.zeros_like(got)
    for ip in range(len(dist)):
        want[ip], wq[ip] = hm_pick(dots[ip], dist[ip], gref.astype(HM_F32), Q, tfrq,
                                   HmStream(ip, 0, 0, 42))
    check('pickheatmap H1 pick=max is the reference to 0.01 m/s',
          np.allclose(got, want, rtol=0, atol=1e-2) and np.array_equal(got > 0, want > 0),
          f'max diff {np.abs(got - want).max()}')
    check('pickheatmap H1 the quality is the reference to 1e-4',
          np.allclose(gq, wq, rtol=0, atol=1e-4), f'max diff {np.abs(gq - wq).max()}')
    Pd = dict(P, draw=1)
    Qd, _ = hm_grid(Pd)
    p, gotd, _, _ = hm_run(build, work, 'h2', paths['dots'], *base, *hm_args(Pd))
    wantd = np.zeros_like(got)
    for ip in range(len(dist)):
        wantd[ip], _ = hm_pick(dots[ip], dist[ip], gref.astype(HM_F32), Qd, tfrq,
                               HmStream(ip, 0, 0, 42))
    same = float(np.mean(gotd == wantd)) if gotd is not None else 0.0
    check('pickheatmap H2 pick=draw draws the cells of the reference stream',
          gotd is not None and same >= 0.95 and np.all(np.abs(gotd - wantd) <= 1.5 * Q['dc']),
          f'identical {same:.3f}')

    ## H4, H5: the bytes at one and three threads; the realizations
    runs = [hm_run(build, work, f'h4t{n}', paths['dots'], *base, *hm_args(Pd), threads=n)
            for n in (1, 3)]
    check('pickheatmap H4 the same bytes at one and three threads',
          runs[0][1] is not None and runs[1][1] is not None and
          runs[0][1].tobytes() == runs[1][1].tobytes() and
          runs[0][2].tobytes() == runs[1][2].tobytes())
    p, g1, _, _ = hm_run(build, work, 'h5', paths['dots'], *base, *hm_args(Pd, ['ireal=1']))
    check('pickheatmap H5 another realization draws other picks',
          g1 is not None and not np.array_equal(g1, gotd))
    p, g2, _, _ = hm_run(build, work, 'h5b', paths['dots'], *base, *hm_args(Pd, ['seed=42']))
    check('pickheatmap H5 the same seed repeats', g2 is not None and np.array_equal(g2, gotd))

    ## H6, H7: ref= of the seed reference picks as curves= does; in km/s too
    rp = work / 'hm_refv.rsf'
    write_input(rp, gref.astype('=f4'), [ax(P['nf'], float(Q['tdf']), P['fmin'], None, None)])
    p, gr, _, _ = hm_run(build, work, 'h6', paths['dots'], f'pairs={paths["p6"]}', f'ref={rp}',
                         *hm_args(P))
    check('pickheatmap H6 ref= of the seed reference picks as curves= does',
          gr is not None and np.array_equal(gr, got), p.stderr)
    rk = work / 'hm_refk.rsf'
    write_input(rk, (gref / 1000).astype('=f4'), [ax(P['nf'], float(Q['tdf']), P['fmin'], None, None)])
    p, gk, _, _ = hm_run(build, work, 'h7', paths['dots'], f'pairs={paths["p6"]}', f'ref={rk}',
                         *hm_args(P))
    check('pickheatmap H7 a reference in km/s is read as km/s, and said',
          gk is not None and np.allclose(gk, got, atol=0.5) and 'km/s' in p.stderr, p.stderr)

    ## H8: the program's three-row pair table, and pairout= from it
    po = work / 'hm_po.rsf'
    p, g3, _, _ = hm_run(build, work, 'h8', paths['dots'], f'pairs={paths["p3"]}',
                         f'curves={paths["curves"]}', f'recs={paths["recs"]}', f'pairout={po}',
                         *hm_args(P))
    check('pickheatmap H8 a three-row pairs= picks as the six-row one, to 0.05 m/s',
          g3 is not None and np.allclose(g3, got, atol=0.05) and np.array_equal(g3 > 0, got > 0),
          p.stderr)
    if g3 is not None:
        tab = read_output(po).reshape(-1, 6)
        check('pickheatmap H8 pairout= names i3 the master, with the stations of recs=',
              np.array_equal(tab, p6), f'{tab[:2]} vs {p6[:2]}')

    ## H9, H10: spacing=zeros against the reference; and spec D6 on the
    ## comb: under the program's spacing the data pick as the null with
    ## the separations scrambled, under the kernel's zeros they do not
    from gabbro.passive.seislib_pick import j0_zeros
    kz = j0_zeros(dots.shape[1]).astype(HM_F32)
    p, gz, _, _ = hm_run(build, work, 'h9', paths['dots'], *base, *hm_args(P, ['spacing=zeros']))
    wz = np.zeros_like(got)
    for ip in range(len(dist)):
        wz[ip], _ = hm_pick(dots[ip], dist[ip], gref.astype(HM_F32), Q, tfrq,
                            HmStream(ip, 0, 0, 42), kz=kz)
    check('pickheatmap H9 spacing=zeros is the reference to 0.01 m/s',
          gz is not None and np.allclose(gz, wz, rtol=0, atol=1e-2), p.stderr)
    tru = hm_cfun(tfrq.astype(float))
    pn = work / 'hm_null.rsf'
    write_input(pn, p6[np.roll(np.arange(len(dist)), 5)],
                [ax(6, 1.0, 0.0, None, None), ax(len(dist), 1.0, 0.0, None, None)])
    res = {}
    for sp in ('program', 'zeros'):
        for nm, pp in (('data', paths['p6']), ('null', pn)):
            p, g, _, _ = hm_run(build, work, f'h10{sp}{nm}', paths['dots'], f'pairs={pp}',
                                f'curves={paths["curves"]}', *hm_args(P, [f'spacing={sp}']))
            res[f'{sp} {nm}'] = hm_within(g, tru) if g is not None else -1.0
    check('pickheatmap H10 spacing=program: the data come no nearer the truth than the null',
          0.0 <= res['program data'] < 0.15 and abs(res['program data'] - res['program null']) < 0.15,
          str(res))
    check('pickheatmap H10 spacing=zeros: the data come nearer the truth than the null',
          res['zeros data'] > res['zeros null'] + 0.1, str(res))

    ## H11: the quality is near zero on the comb and not on a single
    ## branch (the program's own test on the Kilauea b4 dots gave 0 and
    ## 0.275; a lone ridge does not reach 1, its neighbouring crossings
    ## putting a second maximum in the same column)
    pt = hm_synth(work, 't', truth_only=True)[0]
    p, gt, gtq, _ = hm_run(build, work, 'h11', pt['dots'], f'pairs={pt["p6"]}', f'ref={rp}',
                           *hm_args(P))
    check('pickheatmap H11 the comb\'s picks have no dominance, a single branch\'s do',
          gt is not None and gq[got > 0].mean() < 0.05 and gtq[gt > 0].mean() > 0.15,
          f'{gq[got > 0].mean()} {gtq[gt > 0].mean() if gt is not None else None}')

    ## H12: niter=2 moves the reference to the 75th percentile of the first picks
    p, _, _, r12 = hm_run(build, work, 'h12', paths['dots'], *base, *hm_args(P, ['niter=2']))
    upd = gref.astype(HM_F32).copy()
    for i in range(P['nf']):
        col = np.sort(got[:, i][got[:, i] > 0])
        if len(col) >= 3:
            upd[i] = col[int(HM_F32(0.75) * HM_F32(len(col) - 1))]
    upd = np.clip(hm_smooth(upd), HM_F32(P['reflo']), HM_F32(P['refhi']))
    check('pickheatmap H12 niter=2 picks again about the 75th percentile of the first picks',
          r12 is not None and np.allclose(r12, upd, rtol=1e-6, atol=1e-3), f'{r12} vs {upd}')

    ## H13: a dot that is not finite is dropped and counted; a pair at
    ## no separation is left unpicked
    bad = dots.copy()
    bad[0, 3, 2] = np.nan
    bp = work / 'hm_bad_dots.rsf'
    with rsf.create(bp, axes=[ax(n, 1.0, 0.0, None, None) for n in bad.shape[::-1]],
                    data_format='native_complex') as wr:
        wr.array[:] = bad
    z6 = p6.copy()
    z6[1, 4:6] = z6[1, 2:4]
    zp = work / 'hm_zero_pairs.rsf'
    write_input(zp, z6, [ax(6, 1.0, 0.0, None, None), ax(len(dist), 1.0, 0.0, None, None)])
    p, gbad, _, _ = hm_run(build, work, 'h13', bp, f'pairs={zp}', f'curves={paths["curves"]}',
                           *hm_args(P))
    check('pickheatmap H13 a dot that is not finite is dropped and said; a zero separation unpicked',
          gbad is not None and 'not finite' in p.stderr and 'zero separation' in p.stderr and
          np.all(gbad[1] == 0) and np.array_equal(gbad[2:], got[2:]), p.stderr)

    ## H14: refusals
    fl = work / 'hm_float.rsf'
    write_input(fl, np.zeros((2, 4), '=f4'), [ax(4, 1.0, 0.0, None, None), ax(2, 1.0, 0.0, None, None)])
    d = paths['dots']
    for args, msg in (
            ([f'curves={paths["curves"]}', 'fmin=1', 'fmax=2', d], 'pairs= must be given'),
            ([f'pairs={paths["p6"]}', f'curves={paths["curves"]}', f'ref={rp}', 'fmin=1', 'fmax=2', d],
             'not both'),
            ([f'pairs={paths["p6"]}', 'fmin=1', 'fmax=2', d], 'give curves='),
            ([f'pairs={paths["p6"]}', f'ref={rp}', 'fmin=1', 'fmax=2', fl], 'complex'),
            ([f'pairs={fl}', f'ref={rp}', 'fmin=1', 'fmax=2', d], 'n1 = 6 or 3'),
            ([f'pairs={paths["p6"]}', f'curves={d}', 'fmin=1', 'fmax=2', d], 'branches as the dots'),
            ([f'pairs={paths["p6"]}', f'ref={rp}', 'fmin=1', 'fmax=2', 'nf=1', d], 'nf >= 2'),
            ([f'pairs={paths["p6"]}', f'ref={rp}', 'fmin=1', 'fmax=2', 'vmin=0', d], '0 < vmin'),
            ([f'pairs={paths["p3"]}', f'ref={rp}', 'fmin=1', 'fmax=2', f'pairout={work / "hm_x.rsf"}', d],
             'needs recs='),
            ([f'pairs={paths["p6"]}', f'ref={rp}', 'fmin=1', 'fmax=2', 'pick=mode', d], 'pick')):
        p = run(build, 'pickheatmap', *args, out=work / 'hm_refused.rsf')
        check(f'pickheatmap H14 refuses: {msg}', p.returncode != 0 and msg in p.stderr, p.stderr)
    check('pickheatmap H14 a refusal leaves nothing behind', not (work / 'hm_refused.rsf').exists())

    ## H14, D18 (issue #369): ref= layouts other tools write are refused;
    ## the picks and qout= of the H1 run are pairs on axis 2, labelled Pair
    fax = ax(P['nf'], float(Q['tdf']), P['fmin'], 'Frequency', 'Hz')
    pd = pd_ref(work, [0.5, 1.0, 1.5, 2.0, 2.5, 3.0], [900.0, 850.0, 800.0, 760.0, 740.0, 730.0],
                name='hm_pdref.rsf')
    two = work / 'hm_two.rsf'
    write_input(two, np.vstack([gref, gref]).astype('=f4'), [fax, ax(2, 1.0, 0.0, None, None)])
    for rf, msg in ((work / 'hm_h1_picks.rsf', '12 curves on a Pair axis'),
                    (work / 'hm_h1_q.rsf', '12 curves on a Pair axis'),
                    (pd, 'n1 = 2 and axis 1 not in Hz'), (two, 'has two rows')):
        p = run(build, 'pickheatmap', f'pairs={paths["p6"]}', f'ref={rf}', *hm_args(P),
                paths['dots'], out=work / 'hm_refused_ref.rsf')
        last = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else ''
        check(f'pickheatmap H14 D18 refuses ref={rf.name}: {msg}',
              p.returncode == 1 and last.startswith(f'pickheatmap: ref={rf}') and msg in last,
              p.stderr)
    check('pickheatmap H14 D18 a refused ref= leaves nothing behind',
          not (work / 'hm_refused_ref.rsf').exists())

    ## the layouts still read: one pair's curve on a Pair axis, three rows
    ## (the third), four with p95wt=0 (the third), as H1's reference does
    rows = np.vstack([gref * 3, gref * 2, gref, gref * 1.5]).astype('=f4')
    lays = (('pair1', gref[None, :], 'Pair', []), ('row3', rows[:3], None, []),
            ('row4', rows, 'Percentile', ['p95wt=0']))
    for nm, arr, lab, extra in lays:
        rf = work / f'hm_ref_{nm}.rsf'
        write_input(rf, arr.astype('=f4'), [fax, ax(len(arr), 1.0, 0.0, lab, None)])
        p, gl, _, _ = hm_run(build, work, f'd18{nm}', paths['dots'], f'pairs={paths["p6"]}',
                             f'ref={rf}', *hm_args(P, extra))
        check(f'pickheatmap H14 D18 ref= of layout {nm} picks as H1 does, to the byte',
              gl is not None and gl.tobytes() == got.tobytes(), p.stderr)
    p, _, _, r4 = hm_run(build, work, 'd18blend', paths['dots'], f'pairs={paths["p6"]}',
                         f'ref={work / "hm_ref_row4.rsf"}', *hm_args(P))
    wt = np.clip(1 - (tfrq - HM_F32(P['fmin'])) / HM_F32(P['fmax'] - P['fmin']), 0, 1) * 0.92
    check('pickheatmap H14 D18 four rows still blend the third and fourth by p95wt=',
          r4 is not None and np.allclose(r4, (1 - wt) * rows[2] + wt * rows[3], rtol=1e-5),
          p.stderr)
    hz = work / 'hm_ref_hz2.rsf'
    write_input(hz, np.array([900.0, 700.0], '=f4'), [ax(2, 2.0, 0.4, 'Frequency', 'Hz')])
    p, _, _, rh = hm_run(build, work, 'd18hz', paths['dots'], f'pairs={paths["p6"]}', f'ref={hz}',
                         *hm_args(P))
    check('pickheatmap H14 D18 a curve on two frequencies in Hz is read',
          rh is not None and np.allclose(rh, 900.0 - 100.0 * (tfrq - 0.4), atol=1e-2), p.stderr)


## ---- pickpanel method=ridge ------------------------------------------
## the continuity-tracked ridge of the Kilauea review (docs/specs/
## panel-ridge-v1.md). The reference is sect. 3 of the spec in numpy:
## the states, the Viterbi each way from the seed, the ends, and the
## bridged bins in ln c.

RG_DEF = dict(lam=6.0, dlmax=0.2, bfac=3.0, bmin=0.02, ngap=2, gpen=0.3, bias=0.5, cfac=3.0,
              prom=0.05, edge=3, hwmax=0.9)


def rg_half_width(row, i, cax):
    half = row >= 0.5 * row[i]
    lo = hi = i
    while lo > 0 and half[lo - 1]:
        lo -= 1
    while hi < len(row) - 1 and half[hi + 1]:
        hi += 1
    return 0.5 * abs(cax[lo] - cax[hi])


def rg_states(row, cax, P, lo, hi):
    '''the states of one bin, ascending (spec sect. 3 item 1)'''
    bg = np.median(row)
    out = []
    for i in range(1, len(row) - 1):
        if not (row[i] >= row[i - 1] and row[i] >= row[i + 1] and row[i] > 0):
            continue
        if i < P['edge'] or i > len(row) - 1 - P['edge'] or i < lo or i > hi:
            continue
        if row[i] < P['cfac'] * bg:
            continue
        a = b = i
        while a > 0 and row[a - 1] <= row[a]:
            a -= 1
        while b < len(row) - 1 and row[b + 1] <= row[b]:
            b += 1
        if row[i] - max(row[a], row[b]) < P['prom'] * row[i]:
            continue
        if rg_half_width(row, i, cax) > P['hwmax'] * cax[i]:
            continue
        out.append(i)
    return out


def rg_grow(Bn, lc, st, k0, i0, ks, P):
    '''the Viterbi from (k0, i0) through the bins ks; the best end walked back'''
    rows = [k0] + list(ks)
    S, back = {k0: {i0: 0.0}}, {k0: {i0: None}}
    kend, jend, sbest = k0, i0, 0.0
    for n, k in enumerate(rows[1:], start=1):
        S[k], back[k] = {}, {}
        for j in st[k]:
            best, bp = -np.inf, None
            for g in range(1, P['ngap'] + 2):
                if n - g < 0:
                    break
                kp = rows[n - g]
                for p_, sp in S[kp].items():
                    dl = abs(lc[j] - lc[p_])
                    if dl > P['dlmax'] * g:
                        continue
                    v = sp - P['lam'] * dl * dl / g - P['gpen'] * (g - 1)
                    if v > best:
                        best, bp = v, (kp, p_)
            if bp is not None:
                S[k][j] = best + Bn[k, j] - P['bias']
                back[k][j] = bp
                if S[k][j] > sbest:
                    kend, jend, sbest = k, j, S[k][j]
    path, k, j = {}, kend, jend
    while True:
        path[k] = j
        if back[k][j] is None:
            return path
        k, j = back[k][j]


def rg_reference(B, cax, P, lo=0, hi=None, excl=None, kseed=None):
    '''one ridge of a panel B (bins by velocities); None when there is none'''
    nk, nv = B.shape
    hi = nv - 1 if hi is None else hi
    lc = np.log(np.where(cax > 0, cax, 1.0))
    Bn = B / np.maximum(B.max(axis=1, keepdims=True), 1e-30)
    st = [[] if (excl is not None and excl[k]) else rg_states(B[k], cax, P, lo, hi)
          for k in range(nk)]
    best = (-1.0, -1, -1)
    for k in range(nk):
        if kseed is not None and k != kseed:
            continue
        for i in st[k]:
            if B[k, i] > best[0]:
                best = (B[k, i], k, i)
    if best[1] < 0:
        return None
    k0, i0 = best[1], best[2]
    thr = np.maximum(P['bfac'] * np.median(B, axis=1), P['bmin'])
    path = rg_grow(Bn, lc, st, k0, i0, range(k0 + 1, nk), P)
    path.update(rg_grow(Bn, lc, st, k0, i0, range(k0 - 1, -1, -1), P))
    ok = np.zeros(nk, bool)
    ok[k0] = True
    for ks in (range(k0 + 1, nk), range(k0 - 1, -1, -1)):
        run, last = 0, k0
        for k in ks:
            if k in path and B[k, path[k]] >= thr[k]:
                run, last = 0, k
            else:
                run += 1
                if run > P['ngap']:
                    break
        ok[min(last, k0):max(last, k0) + 1] = True
    kp = np.array(sorted(k for k in path if ok[k]))
    cp = np.array([cax[path[k]] for k in kp])
    out = {x: np.zeros(nk) for x in ('c', 'b', 'hw', 'gap')}
    for k in range(nk):
        if not ok[k]:
            continue
        if k in path:
            i = path[k]
            out['c'][k] = cax[i]
            out['gap'][k] = 0.0 if B[k, i] >= thr[k] else 1.0
        else:
            out['c'][k] = np.exp(np.interp(k, kp, np.log(cp)))
            i = int(np.argmin(np.abs(cax - out['c'][k])))
            out['gap'][k] = 1.0
        out['b'][k] = B[k, i]
        out['hw'][k] = rg_half_width(B[k], i, cax)
    out['ok'] = ok
    return out


def rg_panel(seed, noise, nk=45, f0=0.3, df=0.05, c0=200.0, dc=10.0, nv=281, two=False):
    '''a fundamental 700 + 600 exp(-1.5 f) m/s of width 8 per cent, with
    a mode 1.6 times faster above 1 Hz, weaker at the band's ends; or
    (two=True) the fundamental below 1.2 Hz and a mode 2.2 times faster
    above 1.4 Hz, which no step under dlmax= joins to it'''
    rng = np.random.default_rng(seed)
    f = f0 + df * np.arange(nk)
    c = c0 + dc * np.arange(nv)
    cf = 700 + 600 * np.exp(-1.5 * f)
    if two:
        B = np.exp(-((c[None, :] - cf[:, None]) / (0.08 * cf[:, None])) ** 2) * (f[:, None] < 1.2)
        c2 = 2.2 * cf
        B = B + 0.8 * np.exp(-((c[None, :] - c2[:, None]) / (0.06 * c2[:, None])) ** 2) * \
            (f[:, None] > 1.4)
    else:
        B = np.exp(-((c[None, :] - cf[:, None]) / (0.08 * cf[:, None])) ** 2)
        c2 = 1.6 * cf
        B = B + 0.6 * np.exp(-((c[None, :] - c2[:, None]) / (0.06 * c2[:, None])) ** 2) * \
            (f[:, None] > 1.0)
        B = B * (0.3 + 0.7 * np.exp(-((f - 1.2) / 0.8) ** 2))[:, None]
    B = B + noise * rng.random(B.shape)
    return f, c, B.astype('=f4')


def rg_run(build, work, tag, f, c, B, *args):
    '''one run on a panel; (process, dict of curve, q, hw, gap)'''
    pin = work / f'rg_{tag}_panel.rsf'
    write_input(pin, B.T, [rsf.Axis(len(f), float(f[1] - f[0]), float(f[0]), None, None),
                           rsf.Axis(len(c), float(c[1] - c[0]), float(c[0]), None, None)])
    outs = {k: work / f'rg_{tag}_{k}.rsf' for k in ('c', 'q', 'hw', 'gap')}
    p = run(build, 'pickpanel', *args, f'qout={outs["q"]}', f'hwout={outs["hw"]}',
            f'gapout={outs["gap"]}', pin, out=outs['c'])
    if p.returncode != 0:
        return p, None
    return p, {k: read_output(v).ravel() for k, v in outs.items()}


def test_pickpanel_ridge(build, work):
    P = dict(RG_DEF)

    ## R1: the ridge against the reference on six panels of rising noise
    worst = {'c': 0.0, 'q': 0.0, 'hw': 0.0, 'gap': 0.0}
    rows = []
    for seed in range(6):
        f, c, B = rg_panel(seed, 0.02 + 0.03 * seed)
        want = rg_reference(B.astype('=f8'), c, P)
        p, got = rg_run(build, work, f'r1_{seed}', f, c, B, 'method=ridge')
        if got is None or want is None:
            check(f'pickpanel R1 panel {seed} runs and has a ridge', False, p.stderr)
            continue
        for k, w in (('c', want['c']), ('q', want['b']), ('hw', want['hw']), ('gap', want['gap'])):
            worst[k] = max(worst[k], float(np.max(np.abs(got[k] - w))))
        rows.append(int(want['ok'].sum()))
    check('pickpanel R1 method=ridge is the reference on six panels',
          worst['c'] < 1e-3 and worst['q'] < 1e-6 and worst['hw'] < 1e-3 and worst['gap'] == 0,
          f'{worst}, rows {rows}')

    ## R2, R3: the second ridge outside the bins of the first, and f0=
    ## seeding the first in the second's band
    f, c, B = rg_panel(1, 0.03, two=True)
    r1 = rg_reference(B.astype('=f8'), c, P)
    r2 = rg_reference(B.astype('=f8'), c, P, excl=r1['ok'])
    p, g2 = rg_run(build, work, 'r2', f, c, B, 'method=ridge', 'ridge=2')
    check('pickpanel R2 ridge=2 is the reference\'s second ridge, above 1.4 Hz',
          g2 is not None and r2 is not None and np.allclose(g2['c'], r2['c'], atol=1e-3) and
          np.all(f[g2['c'] > 0] > 1.35) and np.sum(g2['c'] > 0) >= 15, p.stderr)
    p, g1 = rg_run(build, work, 'r3', f, c, B, 'method=ridge')
    p, gf = rg_run(build, work, 'r3f', f, c, B, 'method=ridge', 'f0=2.0')
    check('pickpanel R3 the first ridge is the stronger mode, and f0= seeds it in the other',
          g1 is not None and gf is not None and np.allclose(g1['c'], r1['c'], atol=1e-3) and
          np.all(f[g1['c'] > 0] < 1.25) and np.allclose(gf['c'], g2['c'], atol=1e-3), p.stderr)

    ## R4: a ridge at 1000 m/s of half-width w sqrt(ln 2): every bin within
    ## a sample, hwout= within a sample, and the bytes repeat
    nk, nv = 30, 201
    f = 0.5 + 0.05 * np.arange(nk)
    c = 200.0 + 10.0 * np.arange(nv)
    w = 120.0
    B = (np.exp(-((c[None, :] - 1000.0) / w) ** 2) +
         0.02 * np.random.default_rng(7).random((nk, nv))).astype('=f4')
    p, g = rg_run(build, work, 'r4', f, c, B, 'method=ridge')
    p2, gg = rg_run(build, work, 'r4b', f, c, B, 'method=ridge')
    check('pickpanel R4 a ridge at 1000 m/s is picked at every bin within a sample',
          g is not None and np.all(np.abs(g['c'] - 1000.0) <= 10.0), p.stderr)
    check('pickpanel R4 hwout= is the half-width at half height within a sample',
          g is not None and np.all(np.abs(g['hw'] - w * np.sqrt(np.log(2.0))) <= 10.0),
          str(g['hw'][:4] if g is not None else None))
    check('pickpanel R4 the bytes repeat', g is not None and gg is not None and
          all(np.array_equal(g[k], gg[k]) for k in g))

    ## R5: a panel of noise alone has no ridge, said on stderr
    B = (0.02 * np.random.default_rng(3).random((nk, nv))).astype('=f4')
    p, g = rg_run(build, work, 'r5', f, c, B, 'method=ridge')
    check('pickpanel R5 noise alone holds no ridge, and stderr says so',
          g is not None and np.all(g['c'] == 0) and 'no ridge' in p.stderr, p.stderr)

    ## R6: the refusals
    pin = work / 'rg_r4_panel.rsf'
    for args, msg in ((['method=ridge', 'corr=0.1'], 'belong to method=guided'),
                      (['lam=3'], 'belongs to method=ridge'),
                      (['method=ridge', 'ridge=3'], 'ridge= is 1'),
                      (['method=ridge', 'dlmax=0'], 'must be positive'),
                      (['method=path'], 'method')):
        p = run(build, 'pickpanel', *args, pin, out=work / 'rg_refused.rsf')
        check(f'pickpanel R6 refuses: {msg}', p.returncode != 0 and msg in p.stderr, p.stderr)
    check('pickpanel R6 a refusal leaves nothing behind', not (work / 'rg_refused.rsf').exists())


## ---- pickpanel nfac= -----------------------------------------------
## the second floor of the guided maximum, in units of the panel's own
## noise floor, 1/sqrt(m) for m live traces (issue #70; D7 and sect. 3
## of docs/specs/surface-wave-v1.md). the panel is the spec's example:
## 131 traces, a global maximum of 0.25, so qmin=0.3 cuts at 0.075,
## below the noise floor of 0.0874, and keeps the two bins at 0.08.

NF_RIDGE = [0.05, 0.08, 0.12, 0.2, 0.25, 0.2, 0.12, 0.08, 0.05]


def nf_panel(work, tag, keys):
    """a ridge of the values NF_RIDGE at 350 over a background of 0.01,
    with the header keys given."""
    nk, nv = len(NF_RIDGE), 11
    arr = np.full((nv, nk), 0.01, dtype='=f4')
    arr[5, :] = NF_RIDGE
    pin = work / f'nf_{tag}.rsf'
    with rsf.create(pin, axes=[rsf.Axis(nk, 0.5, 1.0, 'Frequency', 'Hz'),
                               rsf.Axis(nv, 50.0, 100.0, 'Velocity', 'm/s')],
                    data_format='native_float', keys=keys) as w:
        w.array[:] = arr
    return pin


def test_pickpanel_nfac(build, work):
    coh  = {'dispersion_live': '131', 'dispersion_norm': 'y',
            'dispersion_fnorm': 'n'}
    pin  = nf_panel(work, 'coh', coh)
    cur  = work / 'nf_curve.rsf'
    on   = lambda lo, hi: [350.0 if lo <= k <= hi else 0.0
                           for k in range(len(NF_RIDGE))]
    for args, want, why in [
        (['qmin=0.3'],             on(1, 7), 'qmin=0.3 alone cuts at 0.075 and '
                                             'keeps the bins at 0.08, under the noise floor'),
        (['qmin=0.3', 'nfac=1'],   on(2, 6), 'nfac=1 beside it cuts at 1/sqrt(131)'),
        (['nfac=1'],               on(2, 6), 'nfac=1 alone cuts there too'),
        (['nfac=0.9'],             on(1, 7), 'nfac=0.9 cuts at 0.0786, under 0.08'),
        (['qmin=0.6', 'nfac=1'],   on(3, 5), 'the larger floor decides, here qmin=0.6'),
        (['qmin=0.3', 'nfac=1.5'], on(3, 5), 'the larger floor decides, here nfac=1.5'),
        (['nfac=3'],               on(1, 0), 'a seed under the floor gives no curve'),
    ]:
        p   = run(build, 'pickpanel', *args, pin, out=cur)
        got = read_output(cur).ravel().tolist() if p.returncode == 0 else None
        check(f'pickpanel nfac: {why}', got == want and p.stderr == '',
              f'exit {p.returncode}: {got} {p.stderr!r}')

    ## the default sets no floor and reads no key: a panel with none of
    ## them gives the picks it gave, with nfac=0 written out or not
    bare = nf_panel(work, 'bare', {})
    outs = []
    for args in ([], ['nfac=0']):
        p = run(build, 'pickpanel', 'qmin=0.3', *args, bare, out=cur)
        outs.append(read_output(cur).ravel().tolist() if p.returncode == 0 else None)
        check(f'pickpanel nfac: a panel with no keys is picked as before'
              f'{", nfac=0 written out" if args else ""}',
              outs[-1] == on(1, 7) and p.stderr == '',
              f'exit {p.returncode}: {outs[-1]} {p.stderr!r}')

    ## a panel made before dispersion wrote how it was normalized has
    ## the count alone: it is read as a coherence, and one line says so
    p   = run(build, 'pickpanel', 'nfac=1', nf_panel(work, 'old', {'dispersion_live': '131'}),
              out=cur)
    got = read_output(cur).ravel().tolist() if p.returncode == 0 else None
    check('pickpanel nfac: a panel with the count and no dispersion_norm= is read as '
          'norm=y, in one line',
          got == on(2, 6) and p.stderr.count('\n') == 1
          and 'no dispersion_norm=' in p.stderr and 'norm=y' in p.stderr,
          f'exit {p.returncode}: {got} {p.stderr!r}')

    ## where the floor has no meaning, or cannot be computed, the
    ## parameter is refused in one line and nothing is written
    for tag, keys, args, msg in [
        ('nolive', {'dispersion_norm': 'y'}, ['nfac=1'], 'the header has no dispersion_live='),
        ('normn', dict(coh, dispersion_norm='n'), ['nfac=1'],
         'nfac= has no meaning on a panel made with norm=n'),
        ('fnormy', dict(coh, dispersion_fnorm='y'), ['nfac=1'],
         'nfac= has no meaning on a panel made with fnorm=y'),
        ('coh', coh, ['nfac=-1'], 'nfac=-1 must not be negative'),
        ('coh', coh, ['method=ridge', 'nfac=1'], 'nfac= belongs to method=guided'),
    ]:
        cur.unlink(missing_ok=True)
        p = run(build, 'pickpanel', *args, nf_panel(work, tag, keys), out=cur)
        check(f'pickpanel nfac refuses: {msg}',
              p.returncode == 1 and p.stderr.startswith('pickpanel: ')
              and msg in p.stderr and p.stderr.count('\n') == 1 and not cur.exists(),
              f'exit {p.returncode}: {p.stderr!r}')
    ## [control] the refused panels are picked when nfac= is not given
    for tag in ('nolive', 'normn', 'fnormy'):
        p = run(build, 'pickpanel', 'qmin=0.3', work / f'nf_{tag}.rsf', out=cur)
        check(f'pickpanel nfac: [control] the {tag} panel is picked without nfac=',
              p.returncode == 0 and read_output(cur).ravel().tolist() == on(1, 7), p.stderr)

    ## the keys as dispersion writes them: a plane wave at 300 m/s on 24
    ## traces, imaged under each normalization and handed to nfac=
    tt = np.arange(512) * 0.004
    xr = np.arange(24) * 10.0 + 20.0
    q  = (np.pi * 15.0 * (tt[None, :] - 0.5 - xr[:, None] / 300.0)) ** 2
    gat, pan = work / 'nf_gather.rsf', work / 'nf_disp.rsf'
    write_input(gat, ((1.0 - 2.0 * q) * np.exp(-q)).astype('=f4'),
                [rsf.Axis(512, 0.004, 0.0, 'Time', 's'),
                 rsf.Axis(24, 10.0, 20.0, 'Offset', 'm')])
    for args, norm, fnorm, refused in [([], 'y', 'n', None),
                                       (['norm=n'], 'n', 'n', 'made with norm=n'),
                                       (['fnorm=y'], 'y', 'y', 'made with fnorm=y')]:
        p = run(build, 'dispersion', 'vmin=100', 'vmax=600', 'nv=101', 'fmin=5',
                'fmax=30', *args, gat, out=pan)
        hdr = rsf.RsfFile(pan).header if p.returncode == 0 else {}
        check(f'dispersion {" ".join(args) or "by default"} writes dispersion_norm={norm} '
              f'and dispersion_fnorm={fnorm} beside dispersion_live=',
              hdr.get('dispersion_norm') == norm and hdr.get('dispersion_fnorm') == fnorm
              and hdr.get('dispersion_live') == '24',
              f'{hdr.get("dispersion_norm")!r} {hdr.get("dispersion_fnorm")!r} {p.stderr!r}')
        cur.unlink(missing_ok=True)
        p = run(build, 'pickpanel', 'nfac=2', pan, out=cur)
        if refused is None:
            pk = read_output(cur).ravel() if p.returncode == 0 else np.zeros(1)
            check('pickpanel nfac=2 picks the coherence panel of dispersion at 300 m/s, '
                  'with nothing on stderr',
                  p.returncode == 0 and p.stderr == '' and np.any(pk > 0)
                  and np.all(np.abs(pk[pk > 0] - 300.0) <= 5.0), p.stderr)
        else:
            check(f'pickpanel nfac=2 refuses the panel of dispersion {args[0]}',
                  p.returncode == 1 and refused in p.stderr and not cur.exists(),
                  f'exit {p.returncode}: {p.stderr!r}')


## ---- pickpanel refout= ---------------------------------------------
## the curve as (frequency, velocity) pairs, the ref= of pickdisp, ftan
## and eikonal (issue #269; docs/specs/surface-wave-v1.md sect. 3):
## numpy reads the main output, drops its zeros and takes each bin's
## frequency o1 + k d1 from its axis 1, and the pairs are that to the
## bit; the main output is the same with refout= and without.

def pr_panel(work, tag, nk, o1, d1, cf, amp, nv=76, o2=500.0, d2=20.0, n3=1):
    '''a panel of a gaussian ridge at cf(f) [m/s] of height amp(f), as
    dispersion writes one; n3 panels of it. (path, f, c)'''
    f = o1 + d1 * np.arange(nk)                          # [Hz]
    c = o2 + d2 * np.arange(nv)                          # [m/s]
    B = amp(f)[:, None] * np.exp(-((c[None, :] - cf(f)[:, None]) / 60.0) ** 2)
    pin = work / f'pr_{tag}_panel.rsf'
    axes = [rsf.Axis(nk, d1, o1, 'Frequency', 'Hz'), rsf.Axis(nv, d2, o2, 'Velocity', 'm/s')]
    if n3 > 1:
        axes.append(rsf.Axis(n3, 1.0, 0.0, None, None))
    write_input(pin, np.broadcast_to(B.T, (n3, nv, nk)).astype('=f4').squeeze(), axes)
    return pin, f, c


def pr_pairs(curve):
    '''the main output read by numpy: its nonzero bins as (frequency,
    velocity) pairs, float32, and the count of its zeros'''
    v  = read_output(curve).reshape(-1)
    a1 = rsf.RsfFile(curve).axes[0]
    fq = a1.o + a1.d * np.arange(a1.n)                   # [Hz]
    on = v != 0
    return np.column_stack([fq[on], v[on].astype('=f8')]).astype('=f4'), int(np.sum(~on))


def test_pickpanel_refout(build, work):
    ## the guided maximum ending at qmin= on both sides, and the ridge
    ## ending where the panel fades: bins outside the curve, zero in it
    pin, f, c = pr_panel(work, 'a', 40, 0.3, 0.1, lambda f: 1503.0 - 150.0 * f,
                         lambda f: np.exp(-((f - 2.2) / 0.8) ** 2))
    for tag, args in (('guided', ['qmin=0.3']), ('ridge', ['method=ridge'])):
        cur, ref = work / f'pr_{tag}_curve.rsf', work / f'pr_{tag}_ref.rsf'
        p = run(build, 'pickpanel', *args, f'refout={ref}', pin, out=cur)
        if p.returncode != 0:
            check(f'pickpanel refout= runs, method={tag}', False, p.stderr)
            continue
        want, nz = pr_pairs(cur)
        got = rsf.RsfFile(ref)
        check(f'pickpanel refout= method={tag}: [control] the curve has bins outside it',
              0 < nz < len(f), f'{nz} zeros of {len(f)}')
        check(f'pickpanel refout= method={tag} is the main output\'s nonzero bins as '
              '(o1 + k d1, velocity) pairs, to the bit',
              [a.n for a in got.axes][:2] == [2, len(want)] and got.data_format == 'native_float'
              and np.array_equal(read_output(ref).reshape(-1, 2), want),
              f'{[a.n for a in got.axes]} vs {want.shape}')
    ## the main output with refout= and without: its binary the same to
    ## the byte, its header too but for the history line, which names
    ## refout= as it names every parameter
    cur, ref = work / 'pr_same_curve.rsf', work / 'pr_same_ref.rsf'
    p0 = run(build, 'pickpanel', 'qmin=0.3', 'qout=' + str(work / 'pr_same_q.rsf'), pin, out=cur)
    h0 = cur.read_text(errors='replace') if p0.returncode == 0 else None
    b0 = Path(rsf.RsfFile(cur).binary_path).read_bytes() if p0.returncode == 0 else None
    q0 = read_output(work / 'pr_same_q.rsf') if p0.returncode == 0 else None
    p1 = run(build, 'pickpanel', 'qmin=0.3', 'qout=' + str(work / 'pr_same_q.rsf'),
             f'refout={ref}', pin, out=cur)
    h1 = cur.read_text(errors='replace') if p1.returncode == 0 else None
    b1 = Path(rsf.RsfFile(cur).binary_path).read_bytes() if p1.returncode == 0 else None
    check('pickpanel refout= leaves the main output and qout= as they are without it',
          h0 is not None and h1 is not None and b0 == b1 and h0 != h1
          and h1.replace(f' refout:{ref}', '') == h0
          and np.array_equal(read_output(work / 'pr_same_q.rsf'), q0),
          (p0.stderr + p1.stderr)[-400:])
    ## a curve with no bin on it writes no pair: n2 = 0
    ref = work / 'pr_empty_ref.rsf'
    p = run(build, 'pickpanel', 'qmin=2', f'refout={ref}', pin, out=work / 'pr_empty.rsf')
    check('pickpanel refout= of a curve with no bin on it holds no pair',
          p.returncode == 0 and [a.n for a in rsf.RsfFile(ref).axes][:2] == [2, 0]
          and read_output(ref).size == 0, p.stderr)
    ## pairs carry one curve: more panels than one are refused with
    ## refout=, in one line, nothing written; without it they are picked
    pin2, _, _ = pr_panel(work, 'two', 40, 0.3, 0.1, lambda f: 1503.0 - 150.0 * f,
                          lambda f: np.exp(-((f - 2.2) / 0.8) ** 2), n3=2)
    cur, ref = work / 'pr_two_curve.rsf', work / 'pr_two_ref.rsf'
    p = run(build, 'pickpanel', f'refout={ref}', pin2, out=cur)
    check('pickpanel refout= with two panels is refused in one line, nothing written',
          p.returncode != 0 and p.stderr.strip() == 'pickpanel: refout= writes the curve of '
          'one panel, and the input holds 2 panels; window one out first'
          and not cur.exists() and not ref.exists(), p.stderr)
    p = run(build, 'pickpanel', pin2, out=cur)
    check('pickpanel [control] two panels without refout= are picked, one curve each',
          p.returncode == 0 and read_output(cur).size == 80, p.stderr)

    ## end to end, as the issue has it: pickpanel refout= on a panel at
    ## 1000 m/s whose ends fall below qmin=, then ref= of pickdisp and
    ## ftan, each held to the run with the same pairs written by numpy
    pin, f, c = pr_panel(work, 'e2e', 28, 0.5, 0.25, lambda f: np.full_like(f, 1000.0),
                         lambda f: np.exp(-((f - 3.0) / 1.5) ** 2))
    cur, ref, rnp = work / 'pr_e2e_curve.rsf', work / 'pr_e2e_ref.rsf', work / 'pr_e2e_np.rsf'
    p = run(build, 'pickpanel', 'qmin=0.2', f'refout={ref}', pin, out=cur)
    check('pickpanel refout= on the panel the readers take runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    want, nz = pr_pairs(cur)
    write_input(rnp, want, [rsf.Axis(2, 1.0, 0.0, None, None),
                            rsf.Axis(len(want), 1.0, 0.0, None, None)])
    recs = work / 'pr_recs.rsf'
    write_input(recs, np.array([[0.0, 0.0], [1000.0, 0.0]], dtype='=f4'),
                [rsf.Axis(2, 1.0, 0.0, None, None), rsf.Axis(2, 1.0, 0.0, None, None)])
    vols = {}
    for name, n1, o1, k1 in (('pd', 401, -2.0, 301), ('ft', 2001, -10.0, 1101)):
        raw = work / f'pr_{name}_spike.rsf'
        vols[name] = work / f'pr_{name}_vol.rsf'
        run(build, 'spike', f'n1={n1}', 'n2=2', 'n3=2', 'nsp=1', f'k1={k1}', 'k2=2', 'k3=1',
            'd1=0.01', f'o1={o1}', out=raw)
        run(build, 'bandpass', 'fhi=8', raw, out=vols[name])
    pdargs = [f'recs={recs}', 'fmin=1', 'fmax=6', 'vmin=500', 'vmax=2000', 'df=1']
    ftargs = [f'recs={recs}', 'fmin=1', 'fmax=4', 'nf=4', 'vmin=500', 'vmax=2000', 'phi0=0']
    got = {}
    for r in (ref, rnp, cur):
        pp = work / 'pr_e2e_pairs.rsf'
        a  = run(build, 'pickdisp', *pdargs, f'ref={r}', f'pairout={pp}', vols['pd'],
                 out=work / 'pr_e2e_pd.rsf')
        b  = run(build, 'ftan', *ftargs, f'ref={r}', 'phaseout=' + str(work / 'pr_e2e_ph.rsf'),
                 vols['ft'], out=work / 'pr_e2e_gr.rsf')
        got[r] = (a.returncode, b.returncode, a.stderr + b.stderr,
                  read_output(work / 'pr_e2e_pd.rsf') if a.returncode == 0 else None,
                  read_output(pp).reshape(-1) if a.returncode == 0 else None,
                  read_output(work / 'pr_e2e_ph.rsf') if b.returncode == 0 else None)
    g, h = got[ref], got[rnp]
    check('pickpanel refout= [control] its ends are outside the curve, so pairs are left out',
          nz > 0 and len(want) == 28 - nz, f'{nz} zeros')
    check('pickpanel refout= is taken as ref= by pickdisp and ftan (issue #269)',
          g[0] == 0 and g[1] == 0, g[2][-400:])
    check('pickpanel refout= pickdisp picks the pair from it as from the same pairs written by numpy',
          g[3] is not None and h[3] is not None and np.count_nonzero(g[3]) > 0
          and np.array_equal(g[3], h[3]) and np.array_equal(g[4], [0, 1, 0, 0, 1000, 0]),
          f'{g[3]} vs {h[3]}')
    check('pickpanel refout= ftan measures 1000 m/s in every band from it, as from numpy\'s pairs',
          g[5] is not None and h[5] is not None and np.array_equal(g[5], h[5])
          and np.allclose(g[5], 1000.0, atol=0.5), f'{g[5]} vs {h[5]}')
    ## the main output itself, one axis in Hz with zeros outside the
    ## curve, is read as ref= too, to the bytes of refout='s pairs (issue #358)
    c = got[cur]
    check('pickpanel the curve of its main output is taken as ref= by pickdisp and ftan, '
          'which give what they give from refout= (issue #358)',
          c[0] == 0 and c[1] == 0 and all(c[k] is not None and g[k] is not None
                                          and c[k].tobytes() == g[k].tobytes() for k in (3, 4, 5)),
          c[2][-400:])


## ---- zerocross ------------------------------------------------------
## the zero-crossing candidates of the Kilauea chain (docs/specs/
## crossing-heatmap-v1.md sect. 9). A correlation volume built in numpy
## from the spectrum A(f) J(2 pi f r / c(f)) of every pair, even in lag
## (odd for J1), so the crossings are the kernel's zeros mapped through
## a known curve; the dots, the curves and the pairs are held to that.

def zc_volume(work, tag, kernel='j0', noise=0.0, seed=0, nh=400, dt=0.05, nfft=8192):
    '''four stations on a 3 by 4 km rectangle; returns paths, the station
    coordinates and the pair separations in the tool's order'''
    from gabbro.passive.seislib_pick import bessel_j0, bessel_j1, bessel_j02
    xy = 1000.0 * np.array([[0, 0], [3, 0], [0, 4], [3, 4]], float)
    nrec, nt = len(xy), 2 * nh + 1
    f = np.fft.rfftfreq(nfft, dt)
    amp = np.exp(-((f - 1.0) / 0.7) ** 2)
    rng = np.random.default_rng(seed)
    vol = np.zeros((nrec, nrec, nt), '=f4')
    for m in range(nrec):
        for r in range(m + 1, nrec):
            d = np.hypot(*(xy[m] - xy[r]))
            x = 2 * np.pi * f * d / hm_cfun(f)
            if kernel == 'j1':
                tr = np.fft.irfft(-1j * amp * bessel_j1(x), nfft)
            else:
                tr = np.fft.irfft(amp * (bessel_j0(x) if kernel == 'j0' else bessel_j02(x)), nfft)
            tr = np.concatenate([tr[nfft - nh:], tr[:nh + 1]])
            tr = tr + noise * np.abs(tr).max() * rng.standard_normal(nt)
            vol[m, r] = tr
            vol[r, m] = tr[::-1]
    paths = {k: work / f'zc_{tag}_{k}.rsf' for k in ('vol', 'recs')}
    ax = rsf.Axis
    write_input(paths['vol'], vol, [ax(nt, dt, -nh * dt, None, None), ax(nrec, 1.0, 0.0, None, None),
                                    ax(nrec, 1.0, 0.0, None, None)])
    write_input(paths['recs'], xy.astype('=f4'), [ax(2, 1.0, 0.0, None, None), ax(nrec, 1.0, 0.0, None, None)])
    pairs = [(i3, i2) for i3 in range(nrec) for i2 in range(i3)]
    dist = np.array([np.hypot(*(xy[i3] - xy[i2])) for i3, i2 in pairs])
    return paths, xy, pairs, dist


def zc_run(build, work, tag, paths, *args, threads=None):
    '''one run with every output; (process, dict of arrays)'''
    outs = {k: work / f'zc_{tag}_{k}.rsf' for k in ('dots', 'curves', 'mask', 'pairs', 'gvel')}
    env = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    if threads is not None:
        env['OMP_NUM_THREADS'] = str(threads)
    cmd = [str(build / 'gb'), 'zerocross', f'recs={paths["recs"]}', *[str(a) for a in args],
           f'curvesout={outs["curves"]}', f'maskout={outs["mask"]}', f'pairout={outs["pairs"]}',
           f'gvelout={outs["gvel"]}', str(paths['vol']), str(outs['dots'])]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return p, None
    return p, {k: read_output(v) for k, v in outs.items()}


def zc_true_crossings(d, zeros, fmin, fmax):
    '''the frequencies where 2 pi f d / c(f) meets each zero, by bisection'''
    out = []
    for z in zeros:
        def g(f):
            return 2 * np.pi * f * d / hm_cfun(f) - z
        if g(fmin) > 0:
            continue
        if g(fmax) < 0:
            break
        a, b = fmin, fmax
        for _ in range(60):
            m = 0.5 * (a + b)
            a, b = (a, m) if g(m) > 0 else (m, b)
        out.append(0.5 * (a + b))
    return np.array(out)


def test_zerocross(build, work):
    from gabbro.passive.seislib_pick import j0_zeros, j02_zeros
    fmin, fmax = 0.1, 2.0
    base = [f'fmin={fmin}', f'fmax={fmax}', 'ncross=40', 'nbranch=40', 'pad=8192', 't0half=y']

    ## Z1, Z2: the crossings are J0's zeros through the curve, and every
    ## crossing is a dot on every branch at 2 pi f r / z
    paths, xy, pairs, dist = zc_volume(work, 'z1')
    p, got = zc_run(build, work, 'z1', paths, *base, 'smin=0')
    check('zerocross Z1 runs', got is not None, p.stderr)
    if got is None:
        return
    z = j0_zeros(40)
    dots = got['dots'].reshape(len(pairs), 40, 40)
    ferr, cerr, nmiss = 0.0, 0.0, 0
    for ip, d in enumerate(dist):
        want = zc_true_crossings(d, j0_zeros(200), fmin, fmax)
        fx = dots[ip, 0].real[dots[ip, 0].real > 0]
        if len(fx) != len(want):
            nmiss += 1
            continue
        ferr = max(ferr, float(np.max(np.abs(fx - want))))
        for g in range(40):
            row = dots[ip, g][dots[ip, g].real > 0]
            if len(row):
                cerr = max(cerr, float(np.max(np.abs(row.imag - 2 * np.pi * row.real * d / z[g]) /
                                              row.imag)))
    check('zerocross Z1 the crossings are the zeros of J0(2 pi f r / c(f)) to 2 mHz',
          nmiss == 0 and ferr < 2e-3, f'pairs with another count {nmiss}, max |df| {ferr}')
    check('zerocross Z2 every dot is 2 pi f r / z on its branch, to 1e-5', cerr < 1e-5, str(cerr))

    ## Z3: one diagonal offset of each pair is the curve itself
    best = [1.0]
    p, got3 = zc_run(build, work, 'z3', paths, *base, 'smin=0', 'kmin=-6', 'kmax=6')
    if got3 is not None:
        curves = got3['curves'].reshape(len(pairs), 13, 40)
        best = []
        for ip in range(len(pairs)):
            errs = []
            for ko in range(13):
                pt = curves[ip, ko][curves[ip, ko].real > 0]
                errs.append(np.max(np.abs(pt.imag / hm_cfun(pt.real) - 1)) if len(pt) > 3 else 1.0)
            best.append(min(errs))
    check('zerocross Z3 for every pair one offset from -6 to 6 is the curve within 0.5 per cent',
          got3 is not None and max(best) < 5e-3, str(best))

    ## Z4: the pair table, the program's order: master i3, receivers below it
    tab = got['pairs'].reshape(-1, 6)
    want = np.array([[i3, i2, *xy[i3], *xy[i2]] for i3, i2 in pairs], '=f4')
    check('zerocross Z4 pairout= is the program\'s order, master i3', np.array_equal(tab, want),
          f'{tab[:3]}')

    ## Z5: the J0 - J2 kernel: its zeros, on the dj1 synthetic
    paths2, _, _, _ = zc_volume(work, 'z5', kernel='dj1')
    p, g5 = zc_run(build, work, 'z5', paths2, *base, 'smin=0', 'kernel=dj1')
    ok5 = g5 is not None
    if ok5:
        d5 = g5['dots'].reshape(len(pairs), 40, 40)
        z2 = j02_zeros(200)
        for ip, d in enumerate(dist):
            want = zc_true_crossings(d, z2, fmin, fmax)
            fx = d5[ip, 0].real[d5[ip, 0].real > 0]
            ok5 = ok5 and len(fx) == len(want) and np.max(np.abs(fx - want)) < 2e-3
    check('zerocross Z5 kernel=dj1 crossings are the zeros of J0 - J2 through the curve', ok5,
          p.stderr)

    ## Z6: J1 on the imaginary part of the odd fold
    paths3, _, _, _ = zc_volume(work, 'z6', kernel='j1')
    p, g6 = zc_run(build, work, 'z6', paths3, *base, 'smin=0', 'kernel=j1')
    ok6 = g6 is not None
    if ok6:
        from gabbro.passive.seislib_pick import bessel_j1
        x = np.arange(0.5, 700.0, 0.01)
        s = bessel_j1(x)
        zj1 = x[:-1][s[:-1] * s[1:] < 0]
        d6 = g6['dots'].reshape(len(pairs), 40, 40)
        for ip, d in enumerate(dist):
            want = zc_true_crossings(d, zj1, fmin, fmax)
            fx = d6[ip, 0].real[d6[ip, 0].real > 0]
            ok6 = ok6 and len(fx) == len(want) and np.max(np.abs(fx - want)) < 3e-3
    check('zerocross Z6 kernel=j1 reads the odd fold\'s imaginary part at the zeros of J1', ok6,
          p.stderr)

    ## Z7: the ratio gate drops crossings of a noisy volume, and says so;
    ## the same bytes at one and three threads
    paths4, _, _, _ = zc_volume(work, 'z7', noise=0.3, seed=5)
    p, g7 = zc_run(build, work, 'z7', paths4, *base, 'smin=2', threads=1)
    p3, g73 = zc_run(build, work, 'z7t', paths4, *base, 'smin=2', threads=3)
    import re
    mm = re.search(r'(\d+) crossings, (\d+) kept', p.stderr)
    check('zerocross Z7 smin= drops crossings of a noisy volume, and stderr says so',
          g7 is not None and mm is not None and 0 < int(mm.group(2)) < int(mm.group(1)) and
          'below smin=' in p.stderr, p.stderr)
    check('zerocross Z7 the same bytes at one and three threads',
          g7 is not None and g73 is not None and
          all(g7[k].tobytes() == g73[k].tobytes() for k in g7))
    if g7 is not None:
        gv = g7['gvel'].reshape(len(pairs), 40)
        u = gv.imag[gv.real > 0]
        check('zerocross Z7 the group velocities lie in the window, 200 to 5000 m/s',
              len(u) > 0 and np.all((u >= 200 * 0.99) & (u <= 5000 * 1.01)), str(u[:5]))

    ## Z8: the chain: the dots of the comb picked by pickheatmap under
    ## spacing=zeros about the true curve come back near it
    rp = work / 'zc_ref.rsf'
    fr = np.arange(0.2, 2.01, 0.1)
    write_input(rp, hm_cfun(fr).astype('=f4'), [rsf.Axis(len(fr), 0.1, 0.2, None, None)])
    pk = work / 'zc_picks.rsf'
    p = run(build, 'pickheatmap', f'pairs={work / "zc_z1_pairs.rsf"}', f'ref={rp}', 'fmin=0.3',
            'fmax=1.8', 'nf=16', 'nc=1000', 'cmin=200', 'cmax=3000', 'fwidth=0.6', 'cheight=0.3',
            'priorup=0.15', 'priordn=0.15', 'spacing=zeros', work / 'zc_z1_dots.rsf', out=pk)
    ok8 = p.returncode == 0
    if ok8:
        pick = read_output(pk).reshape(len(pairs), 16)
        tru = hm_cfun(0.3 + 0.1 * np.arange(16))
        m = pick > 0
        frac = float(np.mean(np.abs(pick[m] - np.broadcast_to(tru, pick.shape)[m]) /
                             np.broadcast_to(tru, pick.shape)[m] < 0.05)) if m.any() else 0.0
        ok8 = m.mean() > 0.5 and frac > 0.8
    check('zerocross Z8 pickheatmap picks the curve back from the dots', ok8,
          p.stderr if not ok8 else '')

    ## Z9: refusals, and the fold warning
    p = run(build, 'zerocross', f'recs={paths["recs"]}', 'kernel=j1', 'fold=even', 'smin=0',
            paths['vol'], out=work / 'zc_warn.rsf')
    check('zerocross Z9 stderr says when the fold cancels the kernel',
          p.returncode == 0 and 'cancels the signal' in p.stderr, p.stderr)
    blk = work / 'zc_blocks.rsf'
    v = read_output(paths['vol'])
    write_input(blk, np.stack([v, v]), [rsf.Axis(801, 0.05, -20.0, None, None),
                                        rsf.Axis(4, 1.0, 0.0, None, None), rsf.Axis(4, 1.0, 0.0, None, None),
                                        rsf.Axis(2, 1.0, 0.0, None, None)])
    pb = run(build, 'put', 'xcorr_blocks=ZZ,RT', blk, out=work / 'zc_named.rsf')
    named = work / 'zc_named.rsf'
    for args, msg in (([paths['vol']], 'recs= must be given'),
                      ([f'recs={paths["recs"]}', 'block=RT', named], 'no diffuse-field kernel'),
                      ([f'recs={paths["recs"]}', 'kernel=dj1', named], 'reads with kernel=j0'),
                      ([f'recs={paths["recs"]}', 'fmax=12', paths['vol']], 'Nyquist'),
                      ([f'recs={paths["recs"]}', 'ncross=300', paths['vol']], 'ncross= and nbranch='),
                      ([f'recs={paths["recs"]}', 'fmin=2', 'fmax=1', paths['vol']], '0 < fmin < fmax')):
        p = run(build, 'zerocross', *args, out=work / 'zc_refused.rsf')
        check(f'zerocross Z9 refuses: {msg}', pb.returncode == 0 and p.returncode != 0 and
              msg in p.stderr, p.stderr)
    check('zerocross Z9 a refusal leaves nothing behind', not (work / 'zc_refused.rsf').exists())

    ## Z10, issue #368: a block by index takes the kernel of its name in
    ## xcorr_blocks=, as the name does, and a list a window of axis 4 left
    ## with more names than blocks is refused; RR by name, by index, and
    ## by index with kernel=dj1 on a volume with no list, the same bytes
    p = run(build, 'zerocross', f'recs={paths["recs"]}', 'block=1', named,
            out=work / 'zc_refused.rsf')
    check('zerocross Z10 refuses block=1, RT in the list',
          p.returncode == 1 and 'block 1 (RT) has no diffuse-field kernel' in p.stderr, p.stderr)
    v2  = read_output(paths2['vol'])
    rr  = {'vol': work / 'zc_rr.rsf', 'recs': paths2['recs']}
    write_input(rr['vol'], np.stack([v, v2]), [rsf.Axis(801, 0.05, -20.0, None, None),
                                               rsf.Axis(4, 1.0, 0.0, None, None),
                                               rsf.Axis(4, 1.0, 0.0, None, None),
                                               rsf.Axis(2, 1.0, 0.0, None, None)])
    pn = run(build, 'put', 'xcorr_blocks=ZZ,RR', rr['vol'], out=work / 'zc_rr_named.rsf')
    rr['vol'] = work / 'zc_rr_named.rsf'
    p = run(build, 'zerocross', f'recs={paths["recs"]}', 'block=1', 'kernel=j0', rr['vol'],
            out=work / 'zc_refused.rsf')
    check('zerocross Z10 refuses block=1, RR in the list, under kernel=j0',
          pn.returncode == 0 and p.returncode == 1 and
          'block 1 (RR) reads with kernel=dj1, not kernel=j0' in p.stderr, p.stderr)
    got10 = {}
    for tag, src, args in (('name', rr, ['block=RR']), ('index', rr, ['block=1']),
                           ('nolist', paths2, ['block=0', 'kernel=dj1'])):
        p, got10[tag] = zc_run(build, work, f'z10{tag}', src, *base, 'smin=0', *args)
        check(f'zerocross Z10 {" ".join(args)} runs ({tag})', got10[tag] is not None, p.stderr)
    check('zerocross Z10 RR by name, by index, and by index with no list: the same bytes, '
          'Z5\'s', all(g is not None for g in got10.values()) and g5 is not None and
          all(got10[t][k].tobytes() == g5[k].tobytes() for t in got10 for k in g5))
    stale_blocks(build, work, 'zc_z10', paths2['vol'], 'zerocross', f'recs={paths["recs"]}',
                 out=work / 'zc_refused.rsf')
    ## issue #270: the only block is read with no block=, and takes the
    ## kernel of its name: a lone RR reads with dj1, Z5's bytes, and
    ## kernel=j0 is refused for it
    lone_block(build, work, 'zc_z10', paths2['vol'], 'zerocross', f'recs={paths["recs"]}')
    lone = {'vol': work / 'zc_rr_lone.rsf', 'recs': paths2['recs']}
    pl = run(build, 'put', 'xcorr_blocks=RR', paths2['vol'], out=lone['vol'])
    p, gl = zc_run(build, work, 'z10lone', lone, *base, 'smin=0')
    check('zerocross Z10 a lone RR block with no block= reads with dj1: Z5\'s bytes',
          pl.returncode == 0 and gl is not None and g5 is not None and
          all(gl[k].tobytes() == g5[k].tobytes() for k in g5), pl.stderr + p.stderr)
    p = run(build, 'zerocross', f'recs={paths["recs"]}', 'kernel=j0', lone['vol'],
            out=work / 'zc_refused.rsf')
    check('zerocross Z10 refuses kernel=j0 for a lone RR block read with no block=',
          p.returncode == 1 and 'block RR reads with kernel=dj1, not kernel=j0' in p.stderr,
          p.stderr)


## ---- noisesrc, membrane, noisecorr, velbody, elevslice, recovery ---
## docs/specs/noise-synthetics-v1.md sect. 8: known answers (the free
## field, a diffuse field's J0, a planted source located) and numpy
## evaluations of sect. 3 to 7.

def ns_write(path, arr, axes, dtype='float32'):
    '''an rsf file from a numpy array, axes as rsf.Axis arguments.'''
    with rsf.create(path, [rsf.Axis(*a) for a in axes], dtype=dtype, pack=True) as w:
        w.array[:] = np.asarray(arr).astype(dtype).reshape(w.array.shape)


def ns_table(path, xy, group=None):
    '''a station or source table, n1 = 2 or 3.'''
    xy = np.asarray(xy, float)
    if group is not None:
        xy = np.column_stack([xy, group])
    ns_write(path, xy, [(xy.shape[1], 1.0, 0.0), (xy.shape[0], 1.0, 0.0)])


def ns_uniform(path, c, freqs, n=3, d=1000.0, o=-1000.0):
    '''a uniform phase-velocity volume [x, y, f].'''
    f = np.asarray(freqs, float)
    ns_write(path, np.full((len(f), n, n), c),
             [(n, d, o, 'x', 'm'), (n, d, o, 'y', 'm'),
              (len(f), f[1] - f[0] if len(f) > 1 else 1.0, f[0], 'Frequency', 'Hz')])


def ns_hankel_far(k, r):
    '''(i/4) H0(1)(k r) in the far field, numpy only.'''
    return 0.25j * np.sqrt(2.0 / (np.pi * k * r)) * np.exp(1j * (k * r - np.pi / 4.0))


def ns_coherency_ref(G, pw, E=None):
    '''sect. 5 by einsum: S_mr = sum_ss' sqrt(p_s p_s') conj(G_ms) M_ss' G_rs'.'''
    sq = np.sqrt(pw)
    M  = np.eye(len(pw)) if E is None else np.eye(len(pw)) + E
    S  = np.einsum('ms,s,st,t,rt->mr', np.conj(G), sq, M, sq, G)
    d  = np.real(np.diag(S))
    return S / np.sqrt(np.outer(d, d) + 1e-12)


def test_noisesrc(build, work):
    out = work / 'ns_src.rsf'
    p = run(build, 'noisesrc', 'x0=-410', 'y0=1658', 'r1=8000', 'r2=15000', 'nsrc=300',
            'seeds=2,5', 'xloc=10', 'yloc=20', out=out)
    check('noisesrc runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    tab = read_output(out).reshape(-1, 3)
    ref = []
    for s in (2, 5):
        g = np.random.default_rng(1000 + s)
        r = np.sqrt(g.uniform(8000.0 ** 2, 15000.0 ** 2, 300))
        a = g.uniform(0.0, 2.0 * np.pi, 300)
        ref.append(np.column_stack([-410 + r * np.cos(a), 1658 + r * np.sin(a), np.full(300, s)]))
    ref = np.vstack(ref + [[[10.0, 20.0, 0.0]]])
    check('noisesrc equals numpy\'s draw, radius then azimuth per seed, the local source last',
          np.allclose(tab, ref.astype('=f4'), rtol=1e-6, atol=1e-3), f'{np.abs(tab - ref).max()}')
    rr = np.hypot(tab[:-1, 0] + 410, tab[:-1, 1] - 1658)
    check('noisesrc keeps every source on the annulus', rr.min() >= 8000 - 0.01 and rr.max() <= 15000 + 0.01,
          f'{rr.min()} {rr.max()}')
    p = run(build, 'noisesrc', 'x0=-410', 'y0=1658', 'r1=8000', 'r2=15000', 'nsrc=300', 'seeds=5',
            out=work / 'ns_src5.rsf')
    t5 = read_output(work / 'ns_src5.rsf').reshape(-1, 3) if p.returncode == 0 else None
    check('noisesrc draws a seed\'s sources alike whatever other seeds are asked',
          t5 is not None and np.array_equal(t5, tab[300:600]), p.stderr)
    p = run(build, 'noisesrc', 'x0=0', 'y0=0', 'r1=5', 'r2=5', out=work / 'ns_bad.rsf')
    check('noisesrc refuses r1 >= r2', p.returncode != 0 and 'r1 < r2' in p.stderr, p.stderr)
    p = run(build, 'noisesrc', 'x0=0', 'y0=0', 'r1=0', 'r2=5', 'seeds=0', out=work / 'ns_bad.rsf')
    check('noisesrc refuses seed 0, the local source\'s group', p.returncode != 0, p.stderr)


def test_membrane(build, work):
    try:
        from scipy.special import hankel1
    except ImportError:
        skip('membrane', 'scipy not importable; the tool needs it and refuses without it')
        return
    ## M1, the free field: a uniform map, (i/4) H0(1)(k r) along four
    ## azimuths of two stations, 2 to 7 km, at 0.4 and 0.5 Hz
    c, fr = 1000.0, [0.4, 0.5]
    sta   = np.array([[0.0, 0.0], [3000.0, 1000.0]])
    rr    = np.arange(2000.0, 7000.1, 250.0)
    tg, lab = [], []
    for i, (x, y) in enumerate(sta):
        for a in np.arange(4) * np.pi / 2.0 + 0.3:
            for r in rr:
                tg.append([x + r * np.cos(a), y + r * np.sin(a)])
                lab.append((i, a, r))
    ns_uniform(work / 'mb_c.rsf', c, fr)
    ns_table(work / 'mb_recs.rsf', sta)
    ns_table(work / 'mb_tg.rsf', tg, np.zeros(len(tg)))
    out = work / 'mb_g.rsf'
    p = run(build, 'membrane', f'recs={work / "mb_recs.rsf"}', f'srcs={work / "mb_tg.rsf"}',
            work / 'mb_c.rsf', out)
    check('membrane M1 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    G   = read_output(out).reshape(len(fr), len(tg), len(sta))
    lab = np.array(lab)
    dv_worst, amp = 0.0, []
    for k, f in enumerate(fr):
        kk = 2.0 * np.pi * f / c
        for i in range(len(sta)):
            for a in np.unique(lab[:, 1]):
                sel = (lab[:, 0] == i) & (lab[:, 1] == a)
                gs  = G[k, sel, i]
                gt  = 0.25j * hankel1(0, kk * lab[sel, 2])
                ph  = np.unwrap(np.angle(gs / gt))
                dv_worst = max(dv_worst, abs(np.polyfit(lab[sel, 2], ph, 1)[0] / kk))
                amp.extend(np.abs(gs / gt))
    check('membrane M1 the apparent phase velocity is within 0.5 per cent of c over 2 to 7 km',
          dv_worst <= 0.005, f'{dv_worst}')
    check('membrane M1 the amplitude is within 5 per cent of (i/4) H0(1)(kr)',
          0.95 <= min(amp) and max(amp) <= 1.05, f'{min(amp)} {max(amp)}')
    ## M2, reciprocity: stations as targets, G is symmetric
    pts = np.array([[0.0, 0.0], [2500.0, 400.0], [-1200.0, 3100.0], [4000.0, -2600.0]])
    ns_table(work / 'mb_pts.rsf', pts)
    ns_table(work / 'mb_ptg.rsf', pts, np.zeros(len(pts)))
    vol = np.full((1, 4, 4), 1000.0)
    vol[0, 1:3, 1:3] = 700.0
    ns_write(work / 'mb_c2.rsf', vol, [(4, 2000.0, -3000.0), (4, 2000.0, -3000.0), (1, 1.0, 0.5)])
    p = run(build, 'membrane', f'recs={work / "mb_pts.rsf"}', f'srcs={work / "mb_ptg.rsf"}',
            work / 'mb_c2.rsf', work / 'mb_g2.rsf')
    G2 = read_output(work / 'mb_g2.rsf').reshape(len(pts), len(pts)) if p.returncode == 0 else None
    check('membrane M2 G(a, b) = G(b, a) in a medium with a slow block',
          G2 is not None and np.abs(G2 - G2.T).max() <= 1e-4 * np.abs(G2).max(), p.stderr)
    ## gates
    p = run(build, 'membrane', f'recs={work / "mb_recs.rsf"}', f'srcs={work / "mb_tg.rsf"}', 'half=10',
            work / 'mb_c.rsf', work / 'mb_bad.rsf')
    check('membrane refuses a grid that leaves a target out',
          p.returncode != 0 and 'outside the grid' in p.stderr, p.stderr)
    ns_write(work / 'mb_zero.rsf', np.zeros((1, 3, 3)), [(3, 1000.0, -1000.0), (3, 1000.0, -1000.0), (1, 1.0, 0.5)])
    p = run(build, 'membrane', f'recs={work / "mb_recs.rsf"}', f'srcs={work / "mb_tg.rsf"}',
            work / 'mb_zero.rsf', work / 'mb_bad.rsf')
    check('membrane refuses a map of zeros', p.returncode != 0 and 'no modelled cell' in p.stderr, p.stderr)


def test_noisecorr(build, work):
    c, df = 1000.0, 0.025
    f     = 0.2 + df * np.arange(33)
    k     = 2.0 * np.pi * f / c
    sta   = np.array([[0.0, 0.0], [2000.0, 0.0], [0.0, 5000.0], [7000.0, 7000.0]])
    ns    = 720
    th    = 2.0 * np.pi * np.arange(ns) / ns
    src   = np.column_stack([3500 + 60000 * np.cos(th), 3500 + 60000 * np.sin(th)])
    dist  = np.hypot(src[:, None, 0] - sta[None, :, 0], src[:, None, 1] - sta[None, :, 1])
    G     = np.stack([ns_hankel_far(kk, dist) for kk in k])           # [f, src, sta]
    ns_write(work / 'nc_g.rsf', G, [(len(sta), 1.0, 0.0), (ns, 1.0, 0.0), (len(f), df, f[0])],
             dtype='complex64')
    ns_table(work / 'nc_src.rsf', src, np.ones(ns))
    out = work / 'nc_c.rsf'
    p = run(build, 'noisecorr', f'srcs={work / "nc_src.rsf"}', 'ntaper=2', 'maxlag=20', 'dt=0.1',
            work / 'nc_g.rsf', out)
    check('noisecorr N1 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    vol = read_output(out).reshape(len(sta), len(sta), -1)
    lag = -20.0 + 0.1 * np.arange(vol.shape[-1])
    w   = np.ones(len(f))
    w[:2] = 0.5 * (1.0 - np.cos(np.pi * (np.arange(2) + 0.5) / 2))
    w[-2:] = w[:2][::-1]
    ## N1, a diffuse field: the coherency of a ring of sources about the
    ## array is J0(k d), so the lags are those of J0 summed the same way
    worst = 1.0
    for m in range(len(sta)):
        for r in range(len(sta)):
            d   = np.hypot(*(sta[m] - sta[r]))
            ref = (2.0 * df * w[:, None] * j0_ref(k * d)[:, None]
                   * np.cos(2.0 * np.pi * f[:, None] * lag[None, :])).sum(0)
            cc  = np.dot(vol[m, r], ref) / np.sqrt(np.dot(ref, ref) * np.dot(vol[m, r], vol[m, r]))
            worst = min(worst, cc)
    check('noisecorr N1 a ring of sources gives the J0 correlation of a diffuse field, '
          'every pair correlating above 0.99', worst > 0.99, f'{worst}')
    ## N2, the formula: an independent einsum of sect. 5 with the stack's
    ## cross terms and a local source, summed to lags
    rng  = np.random.default_rng(3)
    Gr   = (rng.standard_normal((6, 9, 4)) + 1j * rng.standard_normal((6, 9, 4))).astype(np.complex64)
    fr   = 0.4 + 0.1 * np.arange(6)
    grp  = np.array([1, 1, 2, 1, 2, 1, 1, 2, 0])
    ns_write(work / 'nc_gr.rsf', Gr, [(4, 1.0, 0.0), (9, 1.0, 0.0), (6, 0.1, 0.4)], dtype='complex64')
    ns_table(work / 'nc_srcr.rsf', np.zeros((9, 2)), grp)
    p = run(build, 'noisecorr', f'srcs={work / "nc_srcr.rsf"}', 'seed=1', 'pow1=0.2', 'pow2=0.6', 'f1=0.5',
            'f2=0.8', 'nstack=50', 'ntaper=1', 'maxlag=4', 'dt=0.5', work / 'nc_gr.rsf', work / 'nc_cr.rsf')
    check('noisecorr N2 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got  = read_output(work / 'nc_cr.rsf').reshape(4, 4, -1)
    lag  = -4.0 + 0.5 * np.arange(got.shape[-1])
    use  = np.array([0, 1, 3, 5, 6, 8])
    wt   = np.ones(6)
    wt[0] = wt[-1] = 0.5
    ref  = np.zeros_like(got, dtype=float)
    for kf in range(6):
        ploc = np.interp(fr[kf], [0.5, 0.8], [0.2, 0.6])
        pw   = np.array([0.2] * 5 + [ploc])
        g    = np.random.default_rng((2001, kf))
        E    = (g.standard_normal((6, 6)) + 1j * g.standard_normal((6, 6))) / np.sqrt(100.0)
        E    = np.triu(E, 1)
        E    = E + E.conj().T
        coh  = ns_coherency_ref(Gr[kf][use].astype(complex).T, pw, E)
        ref += 2.0 * 0.1 * wt[kf] * np.real(coh[:, :, None] * np.exp(2j * np.pi * fr[kf] * lag))
    check('noisecorr N2 equals an einsum of sect. 5 summed to lags', np.allclose(got, ref, rtol=1e-5, atol=1e-6),
          f'{np.abs(got - ref).max()}')
    ## N3, a planted source: the annulus silenced, every pair's peak at
    ## (|s - m| - |s - r|) / c, and a grid search on the peaks finds it
    st  = np.array([[x, y] for x in (-3000.0, 0.0, 3000.0) for y in (-3000.0, 0.0, 3000.0)])
    s0  = np.array([1200.0, -700.0])
    ds  = np.hypot(*(st - s0).T)
    da  = np.hypot(*(st - [0.0, 40000.0]).T)
    G3  = np.stack([np.column_stack([ns_hankel_far(kk, da), ns_hankel_far(kk, ds)]).T for kk in k])
    ns_write(work / 'nc_g3.rsf', G3, [(len(st), 1.0, 0.0), (2, 1.0, 0.0), (len(f), df, f[0])], dtype='complex64')
    ns_table(work / 'nc_src3.rsf', [[0.0, 40000.0], s0], [1, 0])
    p = run(build, 'noisecorr', f'srcs={work / "nc_src3.rsf"}', 'pow1=1e6', 'maxlag=20', 'dt=0.05',
            work / 'nc_g3.rsf', work / 'nc_c3.rsf')
    check('noisecorr N3 runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    v3  = read_output(work / 'nc_c3.rsf').reshape(len(st), len(st), -1)
    lag = -20.0 + 0.05 * np.arange(v3.shape[-1])
    im, ir = np.triu_indices(len(st), 1)
    tpk = lag[np.argmax(v3[im, ir], axis=1)]
    tru = (ds[im] - ds[ir]) / c
    check('noisecorr N3 every pair peaks at (|s - m| - |s - r|) / c within a lag step',
          np.abs(tpk - tru).max() <= 0.05 + 1e-9, f'{np.abs(tpk - tru).max()}')
    gx = np.arange(-4000.0, 4001.0, 100.0)
    best, bxy = np.inf, None
    for x0 in gx:
        for y0 in gx:
            dd = np.hypot(x0 - st[:, 0], y0 - st[:, 1])
            cost = np.median(np.abs(tpk - (dd[im] - dd[ir]) / c))
            if cost < best:
                best, bxy = cost, (x0, y0)
    check('noisecorr N3 the planted source is located from the peaks within 100 m',
          np.hypot(bxy[0] - s0[0], bxy[1] - s0[1]) <= 100.0, f'{bxy}')
    ## gates
    p = run(build, 'noisecorr', f'srcs={work / "nc_src3.rsf"}', 'seed=4', work / 'nc_g3.rsf', work / 'nc_bad.rsf')
    check('noisecorr refuses a seed srcs= does not hold', p.returncode != 0 and 'no source of seed 4' in p.stderr,
          p.stderr)
    p = run(build, 'noisecorr', f'srcs={work / "nc_src.rsf"}', 'pow1=0.1', work / 'nc_g.rsf', work / 'nc_bad.rsf')
    check('noisecorr refuses a local power without the local source',
          p.returncode != 0 and 'needs the local source' in p.stderr, p.stderr)


def ns_field(seed, shape=(4, 6, 7), holes=True):
    '''a positive random field with unmodelled cells.'''
    g = np.random.default_rng(seed)
    v = 1000.0 + 500.0 * g.uniform(size=shape)
    if holes:
        v[:, 0, 0] = 0.0
        v[1, 2, 3] = 0.0
    return v


def ns_axes(shape, d3=1.0, o3=0.0):
    return [(shape[2], 100.0, -300.0, 'x', 'm'), (shape[1], 100.0, -250.0, 'y', 'm'), (shape[0], d3, o3)]


def test_velbody(build, work):
    v  = ns_field(11)
    ax = ns_axes(v.shape)
    ns_write(work / 'vb_v.rsf', v, ax)
    x  = -300.0 + 100.0 * np.arange(v.shape[2])
    y  = -250.0 + 100.0 * np.arange(v.shape[1])
    r  = np.hypot(x[None, :] - 20.0, y[:, None] + 30.0)
    ## null
    p = run(build, 'velbody', 'op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=200', 'r2=320', work / 'vb_v.rsf',
            work / 'vb_n.rsf')
    check('velbody null runs', p.returncode == 0, p.stderr)
    ref = v.copy()
    for k in range(v.shape[0]):
        ok   = v[k] > 0
        ring = ok & (r > 200) & (r <= 320)
        disk = ok & (r <= 150)
        ref[k][disk] = np.exp(np.log(v[k][ring]).mean())
    got = read_output(work / 'vb_n.rsf').reshape(v.shape) if p.returncode == 0 else None
    check('velbody null sets the disk to the ring\'s geometric mean, slice by slice, holes kept',
          got is not None and np.allclose(got, ref.astype('=f4'), rtol=1e-6), p.stderr)
    ## scale on axis 3, then on a coordinate volume
    p = run(build, 'velbody', 'op=scale', 'x0=20', 'y0=-30', 'rad=250', 'fac=0.8', 'amin=1', 'amax=2',
            work / 'vb_v.rsf', work / 'vb_s.rsf')
    ref = v.copy()
    ref[1:3][:, r <= 250] *= 0.8
    ref[v <= 0] = v[v <= 0]
    got = read_output(work / 'vb_s.rsf').reshape(v.shape) if p.returncode == 0 else None
    check('velbody scale multiplies the disk over slices 1 to 2', got is not None
          and np.allclose(got, ref.astype('=f4'), rtol=1e-6), p.stderr)
    cz = np.random.default_rng(4).uniform(-1000, 1000, v.shape)
    ns_write(work / 'vb_cz.rsf', cz, ax)
    p = run(build, 'velbody', 'op=scale', 'x0=20', 'y0=-30', 'rad=250', 'fac=1.2', 'amin=-500', 'amax=0',
            f'coord={work / "vb_cz.rsf"}', work / 'vb_v.rsf', work / 'vb_c.rsf')
    sel = (v > 0) & (r <= 250)[None] & (cz.astype('=f4') >= -500) & (cz.astype('=f4') <= 0)
    ref = np.where(sel, v * 1.2, v)
    got = read_output(work / 'vb_c.rsf').reshape(v.shape) if p.returncode == 0 else None
    check('velbody scale tests the coordinate of coord= when given', got is not None
          and np.allclose(got, ref.astype('=f4'), rtol=1e-6), p.stderr)
    ## column
    ns_write(work / 'vb_col.rsf', [1.0, 2.0, 3.0, 4.0], [(4, 1.0, 0.0)])
    p = run(build, 'velbody', 'op=column', f'col={work / "vb_col.rsf"}', work / 'vb_v.rsf', work / 'vb_k.rsf')
    ref = np.where(v > 0, np.arange(1.0, 5.0)[:, None, None], v)
    got = read_output(work / 'vb_k.rsf').reshape(v.shape) if p.returncode == 0 else None
    check('velbody column sets every held cell of slice k to col[k]', got is not None
          and np.array_equal(got, ref.astype('=f4')), p.stderr)
    p = run(build, 'velbody', 'op=null', 'x0=20', 'y0=-30', 'rad=150', 'r1=5000', 'r2=6000', work / 'vb_v.rsf',
            work / 'vb_bad.rsf')
    check('velbody refuses an empty ring', p.returncode != 0 and 'no cell holds a value' in p.stderr, p.stderr)


def test_elevslice(build, work):
    g  = np.random.default_rng(21)
    sh = (5, 4, 3)
    v  = ns_field(22, sh, holes=False)
    th = g.uniform(50.0, 300.0, sh)
    zs = g.uniform(-100.0, 400.0, sh[1:])
    ax = ns_axes(sh)
    ns_write(work / 'es_v.rsf', v, ax)
    ns_write(work / 'es_th.rsf', th, ax)
    ns_write(work / 'es_zs.rsf', zs[None], ns_axes((1,) + sh[1:]))
    at = [300.0, 0.0, -300.0, -800.0, -2000.0]
    p = run(build, 'elevslice', f'th={work / "es_th.rsf"}', f'zs={work / "es_zs.rsf"}',
            'at=' + ','.join(f'{z:g}' for z in at), work / 'es_v.rsf', work / 'es_s.rsf')
    check('elevslice runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(work / 'es_s.rsf').reshape(len(at), sh[1], sh[2])
    th32, zs32 = th.astype('=f4').astype(float), zs.astype('=f4').astype(float)
    ref = np.zeros_like(got)
    for j, z in enumerate(at):
        for iy in range(sh[1]):
            for ix in range(sh[2]):
                d = zs32[iy, ix] - z
                if d < 0:
                    continue
                top = 0.0
                for kk in range(sh[0]):
                    if kk == sh[0] - 1 or d < top + th32[kk, iy, ix]:
                        ref[j, iy, ix] = v[kk, iy, ix]
                        break
                    top += th32[kk, iy, ix]
    check('elevslice reads each column\'s layer at zs - z, zero above the surface',
          np.allclose(got, ref.astype('=f4'), rtol=1e-6), f'{np.abs(got - ref).max()}')


def test_recovery(build, work):
    sh  = (6, 9, 10)
    rec = ns_field(31, sh)
    r0  = ns_field(33, sh)
    ax  = ns_axes(sh, 0.1, 0.4)
    ns_write(work / 'rc_rec.rsf', rec, ax)
    ns_write(work / 'rc_r0.rsf', r0, ax)
    ## the reference on a finer axis 3, read at the input's by linear ln v
    f3  = 0.35 + 0.05 * np.arange(13)
    reff = ns_field(34, (13,) + sh[1:])
    ns_write(work / 'rc_ref.rsf', reff, ns_axes(reff.shape, 0.05, 0.35))
    zones = dict(xz=[0.0, 250.0], yz=[0.0, 100.0], rz=[160.0, 120.0])
    args = [f'{k}=' + ','.join(f'{v:g}' for v in vals) for k, vals in zones.items()]
    args += ['xr=0', 'yr=0', 'r1=200', 'r2=400', 'amin=0.01']
    p = run(build, 'recovery', f'ref={work / "rc_ref.rsf"}', f'rec0={work / "rc_r0.rsf"}', *args,
            work / 'rc_rec.rsf', work / 'rc_t.rsf')
    check('recovery runs', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    got = read_output(work / 'rc_t.rsf').reshape(sh[0], 2, 5)
    x   = -300.0 + 100.0 * np.arange(sh[2])
    y   = -250.0 + 100.0 * np.arange(sh[1])
    f   = 0.4 + 0.1 * np.arange(sh[0])
    lr  = np.log(np.where(reff > 0, reff.astype('=f4').astype(float), np.nan))
    lri = np.empty((sh[0],) + sh[1:])
    for iy in range(sh[1]):
        for ix in range(sh[2]):
            lri[:, iy, ix] = np.interp(f, f3, lr[:, iy, ix])

    def anom(l, k, xz, yz, rz):
        rr  = np.hypot(x[None, :] - xz, y[:, None] - yz)
        rg  = np.hypot(x[None, :], y[:, None])
        ok  = np.isfinite(l[k])
        return np.mean(l[k][ok & (rr <= rz)]) - np.mean(l[k][ok & (rg >= 200) & (rg <= 400)])
    lrec = np.log(np.where(rec > 0, rec.astype('=f4').astype(float), np.nan))
    lr0  = np.log(np.where(r0 > 0, r0.astype('=f4').astype(float), np.nan))
    worst = 0.0
    for k in range(sh[0]):
        for i in range(2):
            z   = (zones['xz'][i], zones['yz'][i], zones['rz'][i])
            num = anom(lrec, k, *z) - anom(lr0, k, *z)
            den = anom(lri, k, *z)
            use = abs(den) >= 0.01
            want = [num, den, num / den if use else 0.0, 1.0 if use else 0.0]
            worst = max(worst, np.abs(got[k, i, :4] - want).max() / max(1.0, abs(want[2])))
    check('recovery equals a numpy evaluation of sect. 7, the reference read along axis 3',
          worst < 1e-5, f'{worst}')
    p = run(build, 'recovery', f'ref={work / "rc_ref.rsf"}', 'xz=0', 'yz=0', 'rz=100,200', 'xr=0', 'yr=0',
            'r1=200', 'r2=400', work / 'rc_rec.rsf', work / 'rc_bad.rsf')
    check('recovery refuses zone lists of unequal length', p.returncode != 0 and 'same number of zones' in p.stderr,
          p.stderr)
    ns_write(work / 'rc_short.rsf', reff[:3], ns_axes((3,) + sh[1:], 0.05, 0.35))
    p = run(build, 'recovery', f'ref={work / "rc_short.rsf"}', *args, work / 'rc_rec.rsf', work / 'rc_bad.rsf')
    check('recovery refuses a reference that does not cover the input\'s axis 3',
          p.returncode != 0 and 'covers axis 3' in p.stderr, p.stderr)


## ---- rayleigh: the Rayleigh kernel (docs/specs/joint-vs-v1.md sect. 6) ---
## analytic cases first, then disba as a black box when it is importable.

def surfwave_module():
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import surfwave as sw                    # noqa: E402
    return sw


def rayleigh_halfspace(kap):
    '''the Rayleigh velocity over Vs of a half space of Vp/Vs kap, and its
    ellipticity |U/W|, from the Rayleigh function (no propagator)'''
    def g(x):
        return (2.0 - x) ** 2 - 4.0 * np.sqrt(1.0 - x / kap ** 2) * np.sqrt(1.0 - x)
    lo, hi = 0.5, 0.99999
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if np.sign(g(mid)) == np.sign(g(lo)) else (lo, mid)
    x  = 0.5 * (lo + hi)
    na = np.sqrt(1.0 - x / kap ** 2)
    nb = np.sqrt(1.0 - x)
    ## the free-surface combination of the decaying P and S solutions
    return np.sqrt(x), abs((1.0 + nb * nb - 2.0 * na * nb) / (na * (nb * nb - 1.0)))


def test_rayleigh(build, work):
    sw = surfwave_module()
    ## K1: a uniform half space, Vp/Vs sqrt(3): c = 0.919402 Vs at every
    ## frequency, the group velocity equal to it, H/V 0.6812
    xi, hv = rayleigh_halfspace(np.sqrt(3.0))
    f  = np.array([0.1, 0.5, 2.0, 8.0])
    th, vp, vs, rho = [1.0], [2.0 * np.sqrt(3.0)], [2.0], [2.5]
    c  = sw.phase_velocity(f, th, vp, vs, rho)
    check('rayleigh K1 the Rayleigh velocity of a Poisson half space, 0.919402 Vs',
          np.allclose(c, 2.0 * xi, rtol=1e-10) and abs(xi - np.sqrt(2.0 - 2.0 / np.sqrt(3.0))) < 1e-12,
          f'{c} against {2.0 * xi}')
    u  = sw.group_velocity(f, th, vp, vs, rho)
    check('rayleigh K1 no dispersion: group equals phase', np.allclose(u, c, rtol=1e-7), f'{u - c}')
    e  = sw.ellipticity(f, th, vp, vs, rho)
    check('rayleigh K1 the ellipticity of a Poisson half space, 0.6812',
          np.allclose(np.abs(e), hv, rtol=1e-8) and abs(hv - 0.6812) < 1e-4, f'{e} against {hv}')
    ## K2: a layer over a half space tends to the layer's Rayleigh velocity
    ## at high frequency and to the half space's at low frequency
    th, vs = [0.2, 1.0], [0.5, 2.0]
    vp = [1.8 * v for v in vs]
    rho = list(sw.gardner(vp))
    xr, _ = rayleigh_halfspace(1.8)
    clo = sw.phase_velocity([0.005], th, vp, vs, rho)[0]
    chi = sw.phase_velocity([60.0], th, vp, vs, rho)[0]
    check('rayleigh K2 the low-frequency limit is the half space\'s Rayleigh velocity',
          abs(clo / (xr * 2.0) - 1) < 2e-3, f'{clo} against {xr * 2.0}')
    check('rayleigh K2 the high-frequency limit is the layer\'s Rayleigh velocity',
          abs(chi / (xr * 0.5) - 1) < 1e-6, f'{chi} against {xr * 0.5}')
    ## K3: the higher mode lies above the fundamental and starts at a cutoff
    c0 = sw.phase_velocity(np.linspace(0.5, 4, 8), th, vp, vs, rho, mode=0)
    c1 = sw.phase_velocity(np.linspace(0.5, 4, 8), th, vp, vs, rho, mode=1)
    ok = np.isfinite(c1)
    check('rayleigh K3 mode 1 above mode 0, absent below its cutoff and present above it',
          ok.any() and (~ok).any() and np.all(c1[ok] > c0[ok]) and np.all(np.diff(ok.astype(int)) >= 0), f'{c0} {c1}')
    ## K4: the H/V peak of a soft layer on a stiff half space sits near the
    ## quarter-wavelength frequency Vs / 4h (Nakamura's rule of thumb)
    th, vs = [0.05, 1.0], [0.2, 1.5]
    vp = [2.0 * v for v in vs]
    pk = sw.hv_peak(th, vp, vs, sw.gardner(vp), 0.3, 3.0, 48)
    check('rayleigh K4 the H/V peak within 15 per cent of Vs / 4h for a contrast of 7.5',
          abs(pk / 1.0 - 1) < 0.15, f'{pk} Hz against 1.0')
    ## K4b: a guess with no root near it falls back to the scan
    cs4 = sw.columns(np.array([th]), np.array([vp]), np.array([vs]), sw.gardner(np.array([vp])))
    f4  = np.array([0.8, 1.0, 1.2])
    c4  = sw.roots(f4, cs4, np.zeros(3, int), 0)
    g4  = sw.roots(f4, cs4, np.zeros(3, int), 0, guess=0.5 * c4)
    check('rayleigh K4b a guess with no root near it falls back to the scan', np.allclose(g4, c4, rtol=1e-9),
          f'{g4} against {c4}')
    ## K5: the tool: units, axes, every column alone, the hvpeak trace
    model = np.zeros((2, 2, 4))
    model[0] = [[200, 900, 500, 1900], [0, 3600, 2000, 2400]]
    model[1] = [[400, 1100, 600, 2000], [0, 4000, 2200, 2500]]
    mp = work / 'ray_model.rsf'
    write_input(mp, model.astype('=f4'), [rsf.Axis(4, 1, 0, 'field', None), rsf.Axis(2, 1, 0, 'layer', None),
                                          rsf.Axis(2, 1, 0, 'column', None)])
    op = work / 'ray_c.rsf'
    p  = run(build, 'rayleigh', 'fmin=0.5', 'fmax=3', 'nf=6', mp, out=op)
    check('rayleigh K5 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(op).reshape(2, 6)
        f   = np.linspace(0.5, 3, 6)
        ref = np.array([1e3 * sw.phase_velocity(f, m[:, 0] * 1e-3, m[:, 1] * 1e-3, m[:, 2] * 1e-3, m[:, 3] * 1e-3)
                        for m in model])
        h   = rsf.RsfFile(op)
        check('rayleigh K5 each column as the kernel computes it alone, in m/s, frequency on axis 1',
              np.allclose(got, ref, rtol=1e-6) and h.axes[0].unit == 'Hz' and h.axes[1].n == 2, f'{got} {ref}')
    pp = work / 'ray_pk.rsf'
    p  = run(build, 'rayleigh', 'kind=hvpeak', 'fmin=0.3', 'fmax=3', 'ne=24', mp, out=pp)
    if p.returncode == 0:
        got = read_output(pp).ravel()
        ref = [sw.hv_peak(m[:, 0] * 1e-3, m[:, 1] * 1e-3, m[:, 2] * 1e-3, m[:, 3] * 1e-3, 0.3, 3.0, 24) for m in model]
        check('rayleigh K5 kind=hvpeak one peak per column, Hz', np.allclose(got, ref, rtol=1e-6), f'{got} {ref}')
    else:
        check('rayleigh K5 kind=hvpeak runs', False, p.stderr)
    bad = model.copy()
    bad[0, 0, 1] = 500.0
    bp  = work / 'ray_bad.rsf'
    write_input(bp, bad.astype('=f4'), [rsf.Axis(4, 1, 0, None, None), rsf.Axis(2, 1, 0, None, None),
                                        rsf.Axis(2, 1, 0, None, None)])
    p = run(build, 'rayleigh', 'fmin=1', 'fmax=1', 'nf=1', bp, out=work / 'ray_bad_out.rsf')
    check('rayleigh K5 refuses Vp at or below 2/sqrt(3) Vs, naming the column',
          p.returncode != 0 and 'column 0' in p.stderr, p.stderr)
    ## K7: the fundamental by finite elements (solver=fe, ferayleigh.py):
    ## the Poisson half space, the kernel's phase and group velocity of a
    ## layered column, and the variational kernels against the kernel's
    ## central differences and the scaling identity sum(K_vp + K_vs) = 1 -
    ## d ln c / d ln w at fixed density
    import importlib
    fe = importlib.import_module('gabbro.passive.ferayleigh')
    o  = fe.solve([1.0], [2.0 * np.sqrt(3.0)], [2.0], [2.5], 1.0)
    check('rayleigh K7 finite elements give the Poisson half space\'s Rayleigh velocity within 1e-5',
          abs(o['c'] / (2.0 * xi) - 1) < 1e-5 and abs(o['U'] / o['c'] - 1) < 1e-5, f'{o["c"]} {o["U"]} against {2.0 * xi}')
    th7 = np.array([0.15, 0.3, 0.5, 1.0])
    vs7 = np.array([0.6, 0.9, 1.3, 1.8])
    vp7 = 1.8 * vs7
    rh7 = sw.gardner(vp7)
    f7  = np.array([0.3, 0.75, 1.2])
    c7  = sw.phase_velocity(f7, th7, vp7, vs7, rh7)
    u7  = sw.group_velocity(f7, th7, vp7, vs7, rh7)
    fo  = [fe.solve(th7, vp7, vs7, rh7, f, group=True) for f in f7]
    check('rayleigh K7 finite elements and the kernel agree on a layered column: phase within 1e-5, group within 1e-4',
          np.allclose([q['c'] for q in fo], c7, rtol=1e-5) and np.allclose([q['U'] for q in fo], u7, rtol=1e-4),
          f'{[q["c"] for q in fo]} {c7}; {[q["U"] for q in fo]} {u7}')
    h7 = 1e-3
    Kc = np.zeros((3, 4, 2))
    for l in range(4):
        for j, arr in enumerate((vp7, vs7)):
            up, dn = arr.copy(), arr.copy()
            up[l] *= np.exp(h7)
            dn[l] *= np.exp(-h7)
            a = (up, vs7) if j == 0 else (vp7, up)
            b = (dn, vs7) if j == 0 else (vp7, dn)
            Kc[:, l, j] = (np.log(sw.phase_velocity(f7, th7, a[0], a[1], rh7)) - np.log(sw.phase_velocity(f7, th7, b[0], b[1], rh7))) / (2 * h7)
    Kf = np.array([np.stack([q['K_vp'], q['K_vs']], -1) for q in fo])
    ek = np.abs(Kf - Kc).sum((1, 2)) / np.abs(Kc).sum((1, 2))
    check('rayleigh K7 the variational phase kernels within 1e-3 (relative L1) of the kernel\'s central differences',
          bool(ek.max() < 1e-3), f'{ek}')
    dw = (np.log(sw.phase_velocity(f7 * np.exp(h7), th7, vp7, vs7, rh7)) - np.log(sw.phase_velocity(f7 * np.exp(-h7), th7, vp7, vs7, rh7))) / (2 * h7)
    check('rayleigh K7 the scaling identity: sum of the Vp and Vs kernels is 1 - d ln c / d ln w within 1e-4',
          np.allclose(Kf.sum((1, 2)), 1.0 - dw, atol=1e-4), f'{Kf.sum((1, 2))} against {1.0 - dw}')
    ## K8: kernelout= through the tool: the axes, the variational kernels
    ## under solver=fe, forward differences of fdstep= otherwise
    m8 = np.zeros((1, 4, 4))
    m8[0] = np.c_[1e3 * th7, 1e3 * vp7, 1e3 * vs7, 1e3 * rh7]
    mp8 = work / 'ray_k8.rsf'
    write_input(mp8, m8.astype('=f4'), [rsf.Axis(4, 1, 0, 'field', None), rsf.Axis(4, 1, 0, 'layer', None), rsf.Axis(1, 1, 0, 'column', None)])
    for solver, tag in (('fe', 'fe'), ('kernel', 'fd')):
        ko, vo = work / f'ray_k8_{tag}_k.rsf', work / f'ray_k8_{tag}.rsf'
        p = run(build, 'rayleigh', 'fmin=0.3', 'fmax=1.2', 'nf=3', f'solver={solver}', f'kernelout={ko}', 'fdstep=0.02', mp8, out=vo)
        check(f'rayleigh K8 solver={solver} kernelout= runs', p.returncode == 0, p.stderr)
        if p.returncode == 0:
            K = np.asarray(rsf.open(ko).array, '=f8').reshape(1, 3, 4, 3)
            h = rsf.RsfFile(ko)
            ax_ok = [a.n for a in h.axes][:4] == [3, 4, 3, 1]
            if solver == 'fe':
                check('rayleigh K8 solver=fe writes the variational kernels, vp vs rho on axis 1, layers on 2, frequency on 3',
                      ax_ok and np.allclose(K[0, :, :, :2], Kf, rtol=1e-6) and np.allclose(read_output(vo).ravel(), 1e3 * np.array([q['c'] for q in fo]), rtol=1e-6),
                      f'{np.abs(K[0, :, :, :2] - Kf).max()}')
            else:
                Kd = np.zeros((3, 4))
                for l in range(4):
                    a = vs7.copy()
                    a[l] *= np.exp(0.02)
                    Kd[:, l] = (np.log(sw.phase_velocity(f7, th7, vp7, a, rh7)) - np.log(c7)) / 0.02
                check('rayleigh K8 the default solver writes forward differences of fdstep= in the log',
                      ax_ok and np.allclose(K[0, :, :, 1], Kd, rtol=1e-5, atol=1e-7), f'{np.abs(K[0, :, :, 1] - Kd).max()}')
    for args, word, what in ((['kind=ellipticity', 'solver=fe'], 'fundamental', 'solver=fe with kind=ellipticity'),
                             (['mode=1', f'kernelout={work / "ray_x_k.rsf"}'], 'fundamental', 'kernelout= with mode=1'),
                             (['solver=sw'], 'solver=', 'an unknown solver'),
                             (['fdstep=0.6', f'kernelout={work / "ray_x_k.rsf"}'], 'fdstep', 'fdstep= of 0.6')):
        p = run(build, 'rayleigh', 'fmin=0.3', 'fmax=1.2', 'nf=3', *args, mp8, out=work / 'ray_x.rsf')
        check(f'rayleigh K8 refuses {what}', p.returncode != 0 and word in p.stderr, p.stderr)
    ## K9: numpy alone (the ruling of 2026-12-03 on #120): solver=fe and
    ## both kinds of kernelout= in a python where scipy cannot be
    ## imported (None in sys.modules), writing what K8 wrote; the
    ## subprocess fails too if any scipy module was loaded
    env9  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR, PYTHONPATH=str(HERE.parent.parent / 'python'))
    no_sp = 'import sys\nsys.modules["scipy"] = None\n'
    code9 = (no_sp + 'from gabbro.passive import rayleigh\nrc = rayleigh.main(sys.argv[1:])\n'
             'sys.exit(rc or 3 * any(k.split(".")[0] == "scipy" and m is not None for k, m in sys.modules.items()))\n')
    p = subprocess.run([sys.executable, '-B', '-c', no_sp + 'import scipy.sparse\n'], capture_output=True, text=True, env=env9)
    check('rayleigh K9 [control]: with None for scipy in sys.modules an import of scipy.sparse fails',
          p.returncode != 0 and 'scipy' in p.stderr, p.stderr)
    for solver, tag in (('fe', 'fe'), ('kernel', 'fd')):
        ko, vo = work / f'ray_k9_{tag}_k.rsf', work / f'ray_k9_{tag}.rsf'
        p = subprocess.run([sys.executable, '-B', '-c', code9, 'fmin=0.3', 'fmax=1.2', 'nf=3', f'solver={solver}',
                            f'kernelout={ko}', 'fdstep=0.02', str(mp8), f'out={vo}'], capture_output=True, text=True, env=env9)
        ok = p.returncode == 0 and (work / f'ray_k8_{tag}_k.rsf').exists()
        check(f'rayleigh K9 solver={solver} kernelout= runs where scipy cannot be imported and writes what K8 wrote',
              ok and np.allclose(read_output(vo), read_output(work / f'ray_k8_{tag}.rsf'), rtol=1e-12, atol=0)
              and np.allclose(read_output(ko), read_output(work / f'ray_k8_{tag}_k.rsf'), rtol=1e-9, atol=1e-12),
              f'{p.returncode} {p.stderr[-600:]}')
    ## K10, float64 in, float64 out (issue #195): the model is read in
    ## double either way, and a double one gives double curves. a half
    ## space of a Vs float32 cannot hold, Vp sqrt(3) Vs, gives xi Vs at
    ## every frequency to 1e-10, which neither a narrowed model nor
    ## float32 curves can hold
    vs8 = 2000.000123456789                                      # [m/s]
    mpd = work / 'ray_m64.rsf'
    write_double(mpd, np.array([[1000.0, np.sqrt(3.0) * vs8, vs8, 2500.0]]),
                 [rsf.Axis(4, 1, 0, 'field', None), rsf.Axis(1, 1, 0, 'layer', None)])
    od  = work / 'ray_c64.rsf'
    p   = run(build, 'rayleigh', 'fmin=0.5', 'fmax=2', 'nf=4', mpd, out=od)
    ok  = p.returncode == 0
    check('rayleigh K10 a double model writes native_double',
          ok and out_format(od) == 'native_double', p.stderr[-400:] if not ok else out_format(od))
    if ok:
        got = read_output(od)
        check('rayleigh K10 a double model gives xi Vs to 1e-10, in float64',
              got.dtype == np.float64 and np.allclose(got, xi * vs8, rtol=1e-10, atol=0),
              f'{got.ravel()} against {xi * vs8}')
    p = run(build, 'rayleigh', 'fmin=0.5', 'fmax=2', 'nf=4', mp, out=od)
    check('rayleigh K10 [control] a float model still writes native_float',
          p.returncode == 0 and out_format(od) == 'native_float', p.stderr[-400:])
    ## K6: disba (BSD-3-Clause) as a black box, never imported by the tool:
    ## velocity increasing with depth, the cases the kernels agree on
    try:
        from disba import PhaseDispersion, Ellipticity                  # noqa: E402
    except ImportError:
        skip('rayleigh K6 against disba', 'disba is not importable')
        return
    rng = np.random.default_rng(20261116)
    fq  = np.exp(np.linspace(np.log(0.2), np.log(3.0), 16))
    worst = dict(c0=0.0, c1=0.0, e=0.0)
    for _ in range(12):
        nl  = int(rng.integers(3, 7))
        vs  = np.sort(rng.uniform(0.3, 3.5, nl))
        th  = np.r_[rng.uniform(0.05, 1.2, nl - 1), 1.0]
        vp  = vs * rng.uniform(1.6, 2.1, nl)
        rho = sw.gardner(vp)
        for mode in (0, 1):
            c   = sw.phase_velocity(fq, th, vp, vs, rho, mode=mode)
            r   = PhaseDispersion(th, vp, vs, rho)(np.sort(1 / fq), mode=mode, wave='rayleigh')
            ref = dict(zip(np.round(1 / r.period, 9), r.velocity))
            cd  = np.array([ref.get(np.round(q, 9), np.nan) for q in fq])
            both = np.isfinite(c) & np.isfinite(cd)
            if both.any():
                worst['c%d' % mode] = max(worst['c%d' % mode], np.abs(c[both] / cd[both] - 1).max())
        e   = np.abs(sw.ellipticity(fq, th, vp, vs, rho))
        r   = Ellipticity(th, vp, vs, rho)(np.sort(1 / fq))
        ref = dict(zip(np.round(1 / r.period, 9), np.abs(r.ellipticity)))
        ed  = np.array([ref.get(np.round(q, 9), np.nan) for q in fq])
        both = np.isfinite(e) & np.isfinite(ed)
        worst['e'] = max(worst['e'], np.abs(e[both] / ed[both] - 1).max())
    check('rayleigh K6 phase velocity of modes 0 and 1 within 1e-5 of disba',
          worst['c0'] < 1e-5 and worst['c1'] < 1e-5, f'{worst}')
    check('rayleigh K6 ellipticity within 1e-4 of disba', worst['e'] < 1e-4, f'{worst}')


## ---- jointvs: the joint inversion (docs/specs/joint-vs-v1.md sect. 6) ----

def jointvs_module():
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import jointvs as jv                     # noqa: E402
    return jv


def jv_planted(jv, vs, kap, th, freqs, hv=True, prefr=True):
    '''the noise-free data of a planted column: phase velocity of the
    fundamental at freqs, its H/V peak and a P refraction at 0.5 km'''
    rows = [(f, 0.0, 0.02, 0, 0, 0, 0.0) for f in freqs]
    if hv:
        rows.append((np.nan, 1.0, 0.05, 2, 0, 0, 0.0))
    if prefr:
        rows.append((np.nan, 1.0, 0.03, 4, 0, 0, 500.0))
    a = np.array(rows, float)
    d = jv.make_data(a[:, 0], a[:, 1], a[:, 2], a[:, 3].astype(int), None, None,
                     np.where(a[:, 3] == 4, a[:, 6] * 1e-3, np.nan))
    par = dict(jv.PAR, fe_win=0.0, fe_lo=0.2, fe_hi=6.0, ne=48)
    d['val'] = jv.forward_batch(np.asarray(th), np.asarray(vs)[None], np.asarray(kap)[None], d, par)[0]
    if hv:
        ## the measured H/V peak sets its own window: search within 2x of it
        a[a[:, 3] == 2, 1] = d['val'][d['typ'] == 2]
    a[:, 1] = d['val']
    return a


def test_jointvs(build, work):
    jv = jointvs_module()
    ## J1: the normal operator, never formed, against the dense matrix
    rng = np.random.default_rng(20261116)
    cells = [dict(id=i, ix=i % 3, iy=i // 3, th=np.ones(5), has_p=bool(i % 2)) for i in range(6)]
    par = dict(jv.PAR, th_top=[1.0] * 4, n_deep=0, r_nb=1.5)
    ops = jv.operators(cells, par)
    nc, nu = 6, 10
    Jb  = [rng.standard_normal((4, nu)) for _ in range(nc)]
    U   = rng.standard_normal((2, nc * nu))
    B   = np.array([J.T @ J for J in Jb])
    A   = jv.Normal(B, ops, 3.0, 2.0, U)
    lap = np.zeros((nc, nc))
    np.add.at(lap, (ops['lap'][0], ops['lap'][1]), ops['lap'][2])
    Llat = np.kron(lap, np.eye(nu)) @ np.diag(np.tile(ops['s'], nc))
    Lver = np.kron(np.eye(nc), ops['Kv'])
    D = np.zeros((nc * nu, nc * nu))
    for c in range(nc):
        D[c * nu:(c + 1) * nu, c * nu:(c + 1) * nu] = B[c]
    D += 3.0 * Llat.T @ Llat + 2.0 * Lver.T @ Lver + np.diag(ops['alpha'].ravel()) + U.T @ U
    x = rng.standard_normal(nc * nu)
    check('jointvs J1 the normal operator equals the dense J^T J + smoothing + pull + U^T U',
          np.allclose(A.mv(x), D @ x, rtol=1e-12, atol=1e-12), f'{np.abs(A.mv(x) - D @ x).max()}')
    check('jointvs J1 its diagonal and its cell blocks',
          np.allclose(A.diag() + (U * U).sum(0).reshape(nc, nu), np.diag(D).reshape(nc, nu))
          and all(np.allclose(A.blocks()[c], D[c * nu:(c + 1) * nu, c * nu:(c + 1) * nu]) for c in range(nc)))
    check('jointvs J1 the lateral term is each cell less its neighbours\' mean',
          np.allclose(lap.sum(1), 0.0) and np.allclose(np.diag(lap), -1.0))
    b = D @ x
    y, it, info = jv.pcg(A, b, dict(par, cg_tol=1e-12))
    check('jointvs J1 the preconditioned conjugate gradients solve it', info == 0 and np.allclose(y, x, rtol=1e-8),
          f'{it} iterations, {np.abs(y - x).max()}')
    rn = dict(Jb=Jb, U=U, beta_lat=3.0, beta_ver=2.0)
    post = jv.posterior(rn, ops, par, 0)
    Bi = np.array([np.diag(np.linalg.inv(D[c * nu:(c + 1) * nu, c * nu:(c + 1) * nu])) for c in range(nc)])
    check('jointvs J1 the block-Jacobi posterior is the diagonal of each block\'s inverse',
          np.allclose(post['sd_bj'] ** 2, Bi, rtol=1e-10))
    post = jv.posterior(rn, ops, dict(par, cg_tol=1e-12), 4000)
    ex = np.diag(np.linalg.inv(D))
    check('jointvs J1 Hutchinson with 4000 probes within 10 per cent of the exact diagonal',
          np.median(np.abs(post['sd_hut'].ravel() ** 2 / ex - 1)) < 0.1, f'{np.median(np.abs(post["sd_hut"].ravel() ** 2 / ex - 1))}')
    ## J2: the pick on a ladder: the smoothest rung within the bar; an end
    ## pick keeps the incoming weight or takes the corner
    p = dict(jv.PAR, disc_tol=1.1, flat_fallback='keep')
    i, note, sel, sat = jv.pick_rung([1, 10, 100, 1000], [1.0, 1.05, 1.3, 2.0], [4, 2, 1, 0.5], p)
    check('jointvs J2 the discrepancy pick', i == 1 and sel and not sat, note)
    i, note, sel, sat = jv.pick_rung([1, 10, 100], [1.0, 1.0, 1.0], [3, 2, 1], p, keep=1)
    check('jointvs J2 a flat scan keeps the incoming weight', i == 1 and sat and 'kept' in note, note)
    ## J3: a planted column recovered: noise-free phase velocities, an H/V
    ## peak and a P refraction, three layers over a half space, by the tool
    th  = np.array([0.15, 0.3, 0.5, 1.0])
    vs  = np.array([0.6, 1.1, 1.8, 2.6])
    kap = np.full(4, 1.8)
    tab = jv_planted(jv, vs, kap, th, np.exp(np.linspace(np.log(0.4), np.log(4.0), 12)))
    tab[:, 5] = -1
    tp, sp, op, pp = (work / f'jv_{q}.rsf' for q in ('table', 'start', 'vs', 'pred'))
    write_input(tp, tab.astype('=f8'), [rsf.Axis(7, 1, 0, 'field', None), rsf.Axis(len(tab), 1, 0, 'row', None)])
    write_input(sp, np.full(4, 1300.0).astype('=f4'), [rsf.Axis(4, 1, 0, 'layer', None)])
    pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'betalat=0',
             'betaver=0.001', 'alphak=100', 'niter=20', 'fewin=2', 'ne=48', 'nprobe=0', 'quiet=y', 'tolcost=0',
             f'predout={pp}', tp, out=op)
    check('jointvs J3 runs', pr.returncode == 0, pr.stderr)
    if pr.returncode == 0:
        got = read_output(op).ravel()
        h   = rsf.RsfFile(op).header
        res = read_output(pp).reshape(-1, 2)
        check('jointvs J3 the planted Vs recovered within 2 per cent in the upper three layers',
              np.allclose(got[:3], 1e3 * vs[:3], rtol=0.02), f'{got} against {1e3 * vs}')
        check('jointvs J3 the noise-free data fitted below 0.1 sigma', float(h['jointvs_rms']) < 0.1
              and np.abs(res[:, 1]).max() < 0.3, f'{h["jointvs_rms"]} {res[:, 1]}')
    ## J4: the cells: every cell the same planted column, a lateral term at
    ## zero on the truth; the same result on 1 and 2 worker processes
    ntab = []
    for c in range(4):
        t = tab.copy()
        t[:, 5] = c
        ntab.append(t)
    ntab = np.vstack(ntab)
    cp  = work / 'jv_cells.rsf'
    write_input(cp, np.array([[c % 2, c // 2, 100.0 * (c % 2), 100.0 * (c // 2), 0.0] for c in range(4)]).astype('=f4'),
                [rsf.Axis(5, 1, 0, 'field', None), rsf.Axis(4, 1, 0, 'cell', None)])
    tp4 = work / 'jv_table4.rsf'
    write_input(tp4, ntab.astype('=f8'), [rsf.Axis(7, 1, 0, 'field', None), rsf.Axis(len(ntab), 1, 0, 'row', None)])
    outs = {}
    keep = os.environ.get('OMP_NUM_THREADS')
    try:
        for n in ('1', '2'):
            os.environ['OMP_NUM_THREADS'] = n
            o = work / f'jv_vol{n}.rsf'
            pr = run(build, 'jointvs', f'start={sp}', f'cells={cp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0',
                     'betalat=1', 'betaver=0.001', 'alphak=100', 'niter=20', 'fewin=2', 'ne=48', 'nprobe=0',
                     'quiet=y', 'tolcost=0', 'mindisp=2', tp4, out=o)
            check(f'jointvs J4 runs on {n} cpus', pr.returncode == 0, pr.stderr)
            outs[n] = o
    finally:
        if keep is None:
            os.environ.pop('OMP_NUM_THREADS', None)
        else:
            os.environ['OMP_NUM_THREADS'] = keep
    if all(o.exists() for o in outs.values()):
        a1, a2 = read_output(outs['1']), read_output(outs['2'])
        h = rsf.RsfFile(outs['1'])
        check('jointvs J4 the same bytes on 1 and 2 worker processes', np.array_equal(a1, a2))
        check('jointvs J4 four cells on the (layer, x, y) grid, each the planted column',
              [ax.n for ax in h.axes] == [4, 2, 2] and np.isclose(h.axes[1].d, 100.0)
              and np.allclose(a1.reshape(4, 4)[:, :3], 1e3 * vs[:3], rtol=0.02), f'{a1}')
    ## J5: refusals with the reason
    bad = tab.copy()
    bad[2, 2] = 0.0
    bp = work / 'jv_bad.rsf'
    write_input(bp, bad.astype('=f8'), [rsf.Axis(7, 1, 0, None, None), rsf.Axis(len(bad), 1, 0, None, None)])
    pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', bp, out=work / 'jv_b.rsf')
    check('jointvs J5 refuses a non-positive sigma, naming the row', pr.returncode != 0 and 'row 2' in pr.stderr, pr.stderr)
    pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300', 'ndeep=0', tp, out=work / 'jv_b.rsf')
    check('jointvs J5 refuses a start column of another layer count', pr.returncode != 0 and 'start column' in pr.stderr,
          pr.stderr)
    pr = run(build, 'jointvs', f'start={sp}', 'th=150,300,500', 'ndeep=0', tp, out=work / 'jv_b.rsf')
    check('jointvs J5 a single column under hang=abs needs zsurf=', pr.returncode != 0 and 'zsurf=' in pr.stderr,
          pr.stderr)
    pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'halffloor=top', tp,
             out=work / 'jv_b.rsf')
    check('jointvs J5 refuses a half-space floor other than none, above or max',
          pr.returncode != 0 and 'halffloor=' in pr.stderr, pr.stderr)
    ## J6: the half-space floor (D3). A half space slower than the phase
    ## velocity has no guided mode: the fast layer just above it, either
    ## floor restores every prediction; higher up, only max does
    f12 = np.exp(np.linspace(np.log(0.4), np.log(4.0), 12))
    d12 = jv.make_data(f12, np.ones(12), np.full(12, 0.02), np.zeros(12, int), None, None, np.full(12, np.nan))
    kp4 = np.full((1, 4), 1.8)
    for col, want in (([0.6, 1.1, 2.6, 1.2], dict(none=False, above=True, max=True)),
                      ([0.6, 2.6, 1.1, 1.0], dict(none=False, above=False, max=True))):
        got = {h: bool(np.isfinite(jv.forward_batch(th, jv.floor_half(np.array([col]), h), kp4, d12, jv.PAR)).all())
               for h in ('none', 'above', 'max')}
        check(f'jointvs J6 a column {col} predicts every phase velocity under the floors {[h for h in want if want[h]]}',
              got == want, f'{got}')
    check('jointvs J6 the floors in ln Vs as in Vs', np.allclose(
        np.exp(jv.floor_half(np.log([[0.6, 2.6, 1.1, 1.0]]), 'max')), jv.floor_half(np.array([[0.6, 2.6, 1.1, 1.0]]), 'max')))
    ## by the tool: a start column with a slow half space, every rung's model floored
    sp6 = work / 'jv_start6.rsf'
    write_input(sp6, np.array([1300.0, 1300.0, 1300.0, 800.0]).astype('=f4'), [rsf.Axis(4, 1, 0, 'layer', None)])
    pr = run(build, 'jointvs', f'start={sp6}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'betalat=0',
             'betaver=0.001', 'alphak=100', 'niter=20', 'fewin=2', 'ne=48', 'nprobe=0', 'quiet=y', 'tolcost=0',
             'halffloor=max', tp, out=work / 'jv_floor.rsf')
    check('jointvs J6 runs with halffloor=max', pr.returncode == 0, pr.stderr)
    if pr.returncode == 0:
        got = read_output(work / 'jv_floor.rsf').ravel()
        check('jointvs J6 the half space no slower than the column\'s fastest layer',
              got[3] >= got[:3].max() * (1 - 1e-6), f'{got}')
    ## J7: the grown H/V search (fegrow=). A soft layer peaks near 1 Hz; a
    ## measured peak an octave and more away puts the largest ellipticity
    ## at an end of the window, which fegrow=0 takes as the peak and a
    ## grown window finds; a window grown too little gives no prediction
    sw  = surfwave_module()
    th7, vs7, kp7 = np.array([0.05, 1.0]), np.array([[0.2, 1.5], [0.2, 1.53]]), np.full((2, 2), 2.0)
    f0  = sw.hv_peak(th7, 2.0 * vs7[0], vs7[0], sw.gardner(2.0 * vs7[0]), 0.05, 20.0, 400)

    def hv7(fobs, grow, cols=vs7[:1]):
        d7 = jv.make_data([np.nan], [fobs], [0.1], [2], None, None, [np.nan])
        return jv.forward_batch(th7, cols, kp7[:len(cols)], d7, dict(jv.PAR, fe_grow=grow))[:, 0]
    check('jointvs J7 fegrow=0 takes the end of the window below the true peak', np.isclose(hv7(3 * f0, 0)[0], 1.5 * f0,
          rtol=1e-9), f'{hv7(3 * f0, 0)} against {1.5 * f0}')
    for fobs, tag in ((3 * f0, 'down'), (f0 / 3, 'up')):
        got = hv7(fobs, 2)[0]
        check(f'jointvs J7 fegrow=2 grows the window {tag} to the true peak', abs(got / f0 - 1) < 0.02, f'{got} against {f0}')
    check('jointvs J7 a peak still at an end after the growth is no prediction', np.isnan(hv7(f0 / 30, 1)[0]),
          f'{hv7(f0 / 30, 1)}')
    ## every column on the grid column 0 grew: one octave down from 3 f0
    g7  = np.exp(np.linspace(np.log(1.5 * f0), np.log(6.0 * f0), jv.PAR['ne']))
    g7  = np.r_[jv.grow_grid(g7, -1, 2.0), g7]
    ref = [sw.peak_of(g7, sw.ellipticity(g7, th7, 2.0 * v, v, sw.gardner(2.0 * v))) for v in vs7]
    got = hv7(3 * f0, 2, vs7)
    check('jointvs J7 a second column (the half space 2 per cent faster) takes the grid column 0 grew', np.allclose(got, ref, rtol=1e-6),
          f'{got} against {ref}')
    ## a column 2 per cent faster in the soft layer, whose guided roots fail
    ## beside the sharp peak, falls back to the scan
    vs7b = np.array([[0.2, 1.5], [0.204, 1.5]])
    refb = [sw.peak_of(g7, sw.ellipticity(g7, th7, 2.0 * v, v, sw.gardner(2.0 * v))) for v in vs7b]
    got  = hv7(3 * f0, 2, vs7b)
    check('jointvs J7 a column whose guided roots fail beside the peak takes the scan', np.allclose(got, refb, rtol=1e-6),
          f'{got} against {refb}')
    fe7 = np.exp(np.linspace(np.log(0.5), np.log(2.0), 24))
    grl = np.r_[jv.grow_grid(fe7, -1, 2.0), fe7, jv.grow_grid(fe7, 1, 2.0)]
    check('jointvs J7 the grown grid keeps the log step and spans another fewin each side',
          np.allclose(np.diff(np.log(grl)), np.log(fe7[1] / fe7[0])) and grl[0] <= 0.25 + 1e-9 and grl[-1] >= 4.0 - 1e-9,
          f'{grl[[0, -1]]}')
    check('jointvs J7 the end of a monotone curve is its side', jv.edge_side(fe7) == 1 and jv.edge_side(fe7[::-1]) == -1
          and jv.edge_side(np.r_[fe7, fe7[::-1]]) == 0)
    check('jointvs J7 fegrow= reaches the constants', jv.par_from({'fegrow': '2'})['fe_grow'] == 2)
    pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'fegrow=2', 'fewin=0', tp,
             out=work / 'jv_b.rsf')
    check('jointvs J7 refuses fegrow= without a window to grow', pr.returncode != 0 and 'fegrow=' in pr.stderr, pr.stderr)
    ## J8: the start of a single column (D4). Phase velocities on an exact
    ## power law Vs = A z^b at z = c/(3f), Vs = c/0.92 give that law back
    ## at the layers' mid-depths; alphav= pulls ln Vs toward the start
    a8, b8 = 1.6, 0.35                                                # [km/s at 1 km], exponent
    f8  = np.array([0.3, 0.5, 0.8, 1.3, 2.0])
    c8  = (0.92 * a8 * (3.0 * f8) ** -b8) ** (1.0 / (1.0 - b8))       # [km/s]
    d8  = jv.make_data(f8, 1e3 * c8, np.full(5, 0.05), np.zeros(5, int), None, None, np.full(5, np.nan))
    th8 = np.array([0.15, 0.3, 0.5, 10.0])
    zm8 = np.array([0.075, 0.3, 0.7, 0.95 + jv.PAR['start_zhalf']])
    check('jointvs J8 the power-law start is the law at the mid-depths and below the half space\'s top',
          np.allclose(jv.powerlaw_start(d8, th8, jv.PAR), a8 * zm8 ** b8, rtol=1e-9),
          f'{jv.powerlaw_start(d8, th8, jv.PAR)} against {a8 * zm8 ** b8}')
    check('jointvs J8 the power-law start within vmin and vmax',
          np.isclose(jv.powerlaw_start(d8, th8, dict(jv.PAR, vmax=1.2)).max(), 1.2))
    cl8  = [dict(id=0, ix=0, iy=0, th=th8, has_p=False)]
    ops8 = jv.operators(cl8, dict(jv.PAR, th_top=[0.15, 0.3, 0.5], n_deep=0, alpha_v=0.3), np.array([0.5, 1.0, 1.5, 2.0]))
    check('jointvs J8 alphav= pulls each ln Vs toward the start, the Vp/Vs pull unchanged',
          np.allclose(ops8['alpha'][0], np.r_[np.full(4, 0.3), np.full(4, jv.PAR['alpha_k_nop'])])
          and np.allclose(ops8['m_k0'][0], np.r_[np.log([0.5, 1.0, 1.5, 2.0]), np.full(4, np.log(jv.PAR['kappa0']))]))
    check('jointvs J8 alphav= reaches the constants', jv.par_from({'alphav': '0.3'})['alpha_v'] == 0.3)
    tp8 = work / 'jv_table8.rsf'
    t8  = np.c_[f8, 1e3 * c8, np.full(5, 0.05), np.zeros(5), np.zeros(5), np.full(5, -1.0), np.zeros(5)]
    write_input(tp8, t8.astype('=f8'), [rsf.Axis(7, 1, 0, 'field', None), rsf.Axis(5, 1, 0, 'row', None)])
    pr = run(build, 'jointvs', 'startrule=powerlaw', 'alphav=1e6', 'hang=fixed', 'th=150,300,500', 'ndeep=0',
             'betalat=0', 'betaver=1', 'niter=4', 'nprobe=0', 'quiet=y', tp8, out=work / 'jv_col8.rsf')
    check('jointvs J8 runs with startrule=powerlaw', pr.returncode == 0 and 'power law' in pr.stderr, pr.stderr)
    if pr.returncode == 0:
        got = read_output(work / 'jv_col8.rsf').ravel()
        check('jointvs J8 a column held by alphav=1e6 is its power-law start', np.allclose(got, 1e3 * a8 * zm8 ** b8,
              rtol=1e-3), f'{got} against {1e3 * a8 * zm8 ** b8}')
    pr = run(build, 'jointvs', 'startrule=powerlaw', f'cells={cp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', tp8,
             out=work / 'jv_b.rsf')
    check('jointvs J8 refuses startrule=powerlaw with cells=', pr.returncode != 0 and 'single column' in pr.stderr,
          pr.stderr)
    pr = run(build, 'jointvs', 'startrule=dix', 'hang=fixed', 'th=150,300,500', 'ndeep=0', tp8, out=work / 'jv_b.rsf')
    check('jointvs J8 refuses a start rule other than file or powerlaw', pr.returncode != 0 and 'startrule=' in pr.stderr,
          pr.stderr)
    pr = run(build, 'jointvs', 'startrule=powerlaw', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', tp8,
             out=work / 'jv_b.rsf')
    check('jointvs J8 refuses startrule=powerlaw with start=', pr.returncode != 0 and 'single column' in pr.stderr,
          pr.stderr)
    if (work / 'jv_col8.rsf').exists():
        res8 = jv.run(str(tp8), startrule='powerlaw', alphav=1e6, hang='fixed', th=(150, 300, 500), ndeep=0,
                      betalat=0, betaver=1, niter=4, nprobe=0, quiet=True)
        check('jointvs J8 run() makes the column the command line makes',
              np.asarray(res8['out']).tobytes() == read_output(work / 'jv_col8.rsf').tobytes())
    ## without alphav= the operators are those before it, with or without a
    ## start column, and constants that predate alpha_v build them; under
    ## vpfix= (ln Vs the only unknown) the pull toward the start is kept
    p8  = dict(jv.PAR, th_top=[0.15, 0.3, 0.5], n_deep=0)
    o80 = jv.operators(cl8, p8)
    o81 = jv.operators(cl8, p8, np.array([0.5, 1.0, 1.5, 2.0]))
    check('jointvs J8 without alphav= a start column leaves the Vs half of the pull zero',
          np.array_equal(o80['alpha'], o81['alpha']) and np.array_equal(o80['m_k0'], o81['m_k0'])
          and not o81['alpha'][0, :4].any() and not o81['m_k0'][0, :4].any(), f'{o81["alpha"]} {o81["m_k0"]}')
    try:
        o82 = jv.operators(cl8, {k: v for k, v in p8.items() if k != 'alpha_v'})
        ok  = np.array_equal(o82['alpha'], o80['alpha']) and np.array_equal(o82['m_k0'], o80['m_k0'])
    except KeyError as e:
        ok, o82 = False, e
    check('jointvs J8 constants without alpha_v (a caller from before it) build the operators of no Vs pull', ok, f'{o82}')
    t8  = jv.tied_operators(ops8, 4)
    check('jointvs J8 under vpfix= alphav= still pulls ln Vs toward the start',
          np.allclose(t8['alpha'][0], 0.3) and np.allclose(t8['m_k0'][0], np.log([0.5, 1.0, 1.5, 2.0])),
          f'{t8["alpha"]} {t8["m_k0"]}')
    t80 = jv.tied_operators(o81, 4)
    check('jointvs J8 [control] under vpfix= without alphav= there is no pull',
          not t80['alpha'].any() and not t80['m_k0'].any(), f'{t80["alpha"]} {t80["m_k0"]}')
    ## J9: the pick continued (polish=, D6) and a model continued (init=).
    ## A ladder of one iteration a rung leaves its pick short of its
    ## minimum; polish= carries it on at the pick's weights, init= from the
    ## pick's checkpoint does the same, and a converged model given back by
    ## its cubes stays where it is
    ck9  = work / 'jv9_ckpt'
    lad9 = ['jointvs', f'start={sp}', f'cells={cp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'betas=1,10',
            'alphak=100', 'fewin=2', 'ne=48', 'nprobe=0', 'quiet=y', 'mindisp=2']
    o9   = {k: work / f'jv9_{k}.rsf' for k in ('pick', 'pol', 'init', 'again')}
    k9   = {k: work / f'jv9_{k}_k.rsf' for k in ('init', 'again')}

    def hdr9(o):
        return rsf.RsfFile(o).header
    pr = run(build, *lad9, 'niter=1', f'ckpt={ck9}', tp4, out=o9['pick'])
    check('jointvs J9 the short ladder runs', pr.returncode == 0, pr.stderr)
    pr = run(build, *lad9, 'niter=1', 'polish=30', tp4, out=o9['pol'])
    check('jointvs J9 runs with polish=', pr.returncode == 0, pr.stderr)
    if o9['pick'].exists() and o9['pol'].exists():
        hp, hq = hdr9(o9['pick']), hdr9(o9['pol'])
        bl, bv = hp['jointvs_beta_lat'], hp['jointvs_beta_ver']
        check('jointvs J9 the polish keeps the pick\'s weights and names its iterations',
              (hq['jointvs_beta_lat'], hq['jointvs_beta_ver']) == (bl, bv) and int(hq['jointvs_polish_iter']) >= 1
              and hq['jointvs_pick_rms'] == hp['jointvs_rms'], f'{dict(hq)}')
        check('jointvs J9 the polish lowers the objective and the rms of the pick',
              float(hq['jointvs_cost']) < float(hp['jointvs_cost']) and float(hq['jointvs_rms']) <= float(hp['jointvs_rms']),
              f'{hq["jointvs_cost"]} against {hp["jointvs_cost"]}')
        check('jointvs J9 the rms of each data type in the header',
              all('jointvs_rms_' + k in hq for k in ('rayleigh_phase', 'hvsr_peak', 'p_refraction')), f'{sorted(hq)}')
        rung = ck9 / f'rung_{bl}_{bv}.rsf'
        pr = run(build, *lad9, 'niter=30', 'tolcost=0', f'betalat={bl}', f'betaver={bv}', f'init={rung}',
                 f'kappaout={k9["init"]}', tp4, out=o9['init'])
        check('jointvs J9 runs with init= a rung of ckpt=', pr.returncode == 0, pr.stderr)
        if pr.returncode == 0:
            a_pol, a_ini = read_output(o9['pol']), read_output(o9['init'])
            check('jointvs J9 init= from the pick\'s rung reaches the polished pick within 0.1 per cent',
                  np.allclose(a_ini, a_pol, rtol=1e-3), f'{np.abs(a_ini / a_pol - 1).max()}')
            check('jointvs J9 init= is named in the header', hdr9(o9['init'])['jointvs_init'] == str(rung))
            pr = run(build, *lad9, 'niter=5', 'tolcost=0', f'betalat={bl}', f'betaver={bv}', f'init={o9["init"]}',
                     f'initk={k9["init"]}', f'kappaout={k9["again"]}', tp4, out=o9['again'])
            check('jointvs J9 runs with init= and initk= the cubes of a run', pr.returncode == 0, pr.stderr)
            if pr.returncode == 0:
                a_ag = read_output(o9['again'])
                ## the cubes are float32: the start is the model rounded, whose objective may lie above by that rounding
                check('jointvs J9 a converged model given back stays within 0.01 per cent, its objective within the float32 rounding',
                      np.allclose(a_ag, a_ini, rtol=1e-4) and np.allclose(read_output(k9['again']), read_output(k9['init']), rtol=1e-4)
                      and float(hdr9(o9['again'])['jointvs_cost']) <= float(hdr9(o9['init'])['jointvs_cost']) * (1 + 1e-6),
                      f'{np.abs(a_ag / a_ini - 1).max()}')
        ## refusals
        for args, word, what in (([f'init={rung}'], 'betalat=', 'init= without fixed weights'),
                                 (['betalat=1', 'betaver=10', f'init={o9["pick"]}'], 'initk=', 'a Vs cube without initk='),
                                 (['betalat=1', 'betaver=10', 'polish=5'], 'polish=', 'polish= with fixed weights'),
                                 (['polish=-1'], 'polish=', 'a negative polish=')):
            pr = run(build, *lad9, *args, tp4, out=work / 'jv9_b.rsf')
            check(f'jointvs J9 refuses {what}', pr.returncode != 0 and word in pr.stderr, pr.stderr)
        pr = run(build, 'jointvs', f'start={sp}', 'hang=fixed', 'th=150,300,500', 'ndeep=0', 'betalat=0', 'betaver=0.001',
                 f'init={rung}', 'quiet=y', tp, out=work / 'jv9_b.rsf')
        check('jointvs J9 refuses a rung of another cell count', pr.returncode != 0 and 'cells' in pr.stderr, pr.stderr)
    ## J10: linear functionals of ln Vs and their exact posterior (funcs=).
    ## sqrt(w^T A^-1 w) by the conjugate gradients against the dense inverse;
    ## through the tool, niter=0 evaluates a model without moving it, and a
    ## functional's value is the contrast read off the cubes
    rng = np.random.default_rng(20261129)
    c10 = [dict(id=i, ix=i % 3, iy=i // 3, th=np.ones(5), has_p=bool(i % 2)) for i in range(6)]
    p10 = dict(jv.PAR, th_top=[1.0] * 4, n_deep=0, r_nb=1.5, cg_tol=1e-12)
    o10 = jv.operators(c10, p10)
    J10 = [rng.standard_normal((4, 10)) for _ in range(6)]
    U10 = rng.standard_normal((2, 60))
    A10 = jv.Normal(np.array([J.T @ J for J in J10]), o10, 3.0, 2.0, U10)
    D10 = np.array([A10.mv(e) for e in np.eye(60)]).T
    W10 = [rng.standard_normal(60) for _ in range(3)] + [None]
    st  = jv.func_stats(A10, W10, p10, nproc=2)
    ex  = [np.sqrt(w @ np.linalg.solve(D10, w)) for w in W10[:3]]
    check('jointvs J10 the functional sigma equals sqrt(w^T A^-1 w) of the dense operator, a void one stays void',
          np.allclose([s[0] for s in st[:3]], ex, rtol=1e-8) and st[3] is None, f'{[s[0] for s in st[:3]]} against {ex}')
    if o9['init'].exists():
        fp = work / 'jv10_funcs.rsf'
        ## 0: cell 0 against cell 1 at -50 m (layer 0); 1: cells 0, 2 against 1, 3 averaged over -50 and -300 m
        ## (layers 0 and 1); 2: above every surface, void
        rows = [[0, 0, -50, 1], [0, 1, -50, -1],
                [1, 0, -50, 1], [1, 2, -50, 1], [1, 1, -50, -1], [1, 3, -50, -1],
                [1, 0, -300, 1], [1, 2, -300, 1], [1, 1, -300, -1], [1, 3, -300, -1],
                [2, 0, 100, 1], [2, 1, 100, -1]]
        write_input(fp, np.array(rows, '=f8'), [rsf.Axis(4, 1, 0, 'field', None), rsf.Axis(len(rows), 1, 0, 'row', None)])
        ## a model whose cells differ: the converged one, each cell and layer scaled by up to 10 per cent
        fo, ev, vi = work / 'jv10_fout.rsf', work / 'jv10_eval.rsf', work / 'jv10_init.rsf'
        h0  = rsf.RsfFile(o9['init'])
        v10 = read_output(o9['init'])
        v10 = (v10 * (1 + 0.1 * rng.uniform(-1, 1, v10.shape))).astype('=f4')
        write_input(vi, v10, h0.axes)
        pr = run(build, *lad9, 'niter=0', f'betalat={bl}', f'betaver={bv}', f'init={vi}', f'initk={k9["init"]}',
                 f'funcs={fp}', f'funcout={fo}', tp4, out=ev)
        check('jointvs J10 runs with niter=0, init= and funcs=', pr.returncode == 0, pr.stderr)
        if pr.returncode == 0:
            v0 = v10.astype('f8').reshape(4, 4)
            ft = read_output(fo).reshape(-1, 6)
            check('jointvs J10 niter=0 leaves the model as given', np.array_equal(read_output(ev), v10)
                  and hdr9(ev)['jointvs_n_iter'] == '0')
            lv = np.log(v0)
            want0 = lv[0, 0] - lv[1, 0]
            want1 = np.mean([(lv[0, l] + lv[2, l]) / 2 - (lv[1, l] + lv[3, l]) / 2 for l in (0, 1)])
            check('jointvs J10 the values are the contrasts of the cubes',
                  np.allclose(ft[:2, 0], [want0, want1], atol=1e-6), f'{ft[:2, 0]} against {[want0, want1]}')
            check('jointvs J10 positive sigmas, value over sigma, the elevations counted, the void one nan',
                  np.all(ft[:2, 1] > 0) and np.allclose(ft[:2, 2], ft[:2, 0] / ft[:2, 1]) and list(ft[:, 5]) == [1, 2, 1]
                  and np.all(np.isnan(ft[2, :5])), f'{ft}')
        for args, word, what in ((['niter=0', f'betalat={bl}', f'betaver={bv}'], 'niter=0', 'niter=0 without init='),
                                 (['niter=1', f'betalat={bl}', f'betaver={bv}', f'funcs={work / "jv10_bad.rsf"}'], 'funcs= row', 'a side other than +1 or -1')):
            write_input(work / 'jv10_bad.rsf', np.array([[0, 0, -50, 2]], '=f8'), [rsf.Axis(4, 1, 0, None, None), rsf.Axis(1, 1, 0, None, None)])
            pr = run(build, *lad9, *args, tp4, out=work / 'jv10_b.rsf')
            check(f'jointvs J10 refuses {what}', pr.returncode != 0 and word in pr.stderr, pr.stderr)
    ## J11: Vp held fixed (vpfix=). The derivative along the fixed-Vp
    ## direction is the Vs column less the Vp/Vs column; through the tool,
    ## Vs times Vp/Vs is the given Vp in every cell and layer, the floor
    ## kfloor= bounds Vp/Vs from below, and the fit reaches that of the
    ## free model whose Vp is given
    th11 = np.array([0.15, 0.3, 0.5, 1.0])
    v11, k11 = np.array([0.6, 0.9, 1.3, 1.8]), np.array([1.9, 1.8, 1.75, 1.7])
    d11 = jv.make_data(np.array([0.4, 0.8, 1.6, 3.2]), np.zeros(4), np.full(4, 0.02), np.zeros(4, int), None, None, np.full(4, np.nan))
    p11 = dict(jv.PAR, ne=48)
    fwd = lambda lv, lk: jv.forward_batch(th11, np.exp(lv)[None], np.exp(lk)[None], d11, p11)[0]
    h, lv0, lk0 = 1e-5, np.log(v11), np.log(k11)
    f0 = fwd(lv0, lk0)
    e  = np.eye(4)
    Jv = np.array([(fwd(lv0 + h * e[j], lk0) - f0) / h for j in range(4)]).T
    Jk = np.array([(fwd(lv0, lk0 + h * e[j]) - f0) / h for j in range(4)]).T
    Jd = np.array([(fwd(lv0 + h * e[j], lk0 - h * e[j]) - f0) / h for j in range(4)]).T
    tied = jv.tie_rows(np.c_[Jv, Jk], 4)
    check('jointvs J11 the tied column equals the derivative along the fixed-Vp direction within 1e-3 of its scale',
          np.abs(tied - Jd).max() < 1e-3 * np.abs(Jd).max(), f'{np.abs(tied - Jd).max()} of {np.abs(Jd).max()}')
    if o9['init'].exists() and k9['init'].exists():
        h0  = rsf.RsfFile(o9['init'])
        vp  = (read_output(o9['init']).astype('f8') * read_output(k9['init']).astype('f8')).astype('=f4')
        vpf = work / 'jv11_vp.rsf'
        write_input(vpf, vp, h0.axes)
        o11, ko = work / 'jv11.rsf', work / 'jv11_k.rsf'
        pr = run(build, *lad9, 'niter=30', 'tolcost=0', f'betalat={bl}', f'betaver={bv}', f'vpfix={vpf}',
                 f'kappaout={ko}', tp4, out=o11)
        check('jointvs J11 runs with vpfix=', pr.returncode == 0, pr.stderr)
        if pr.returncode == 0:
            a, k = read_output(o11).astype('f8'), read_output(ko).astype('f8')
            check('jointvs J11 Vs times Vp/Vs is the given Vp in every cell and layer, to the float32 rounding',
                  np.allclose(a * k, vp, rtol=1e-6), f'{np.abs(a * k / vp - 1).max()}')
            h11 = hdr9(o11)
            check('jointvs J11 the fit with the converged model\'s Vp held is within 5 per cent of that model\'s',
                  float(h11['jointvs_rms']) <= 1.05 * float(hdr9(o9['init'])['jointvs_rms']),
                  f'{h11["jointvs_rms"]} against {hdr9(o9["init"])["jointvs_rms"]}')
            check('jointvs J11 vpfix= and kfloor= are named in the header',
                  h11['jointvs_vpfix'] == str(vpf) and 'jointvs_kfloor' in h11, f'{dict(h11)}')
            kf = float(np.round(1.05 * k.max(), 3))
            o11b, kob = work / 'jv11b.rsf', work / 'jv11b_k.rsf'
            pr = run(build, *lad9, 'niter=30', 'tolcost=0', f'betalat={bl}', f'betaver={bv}', f'vpfix={vpf}',
                     f'kfloor={kf}', f'kappaout={kob}', tp4, out=o11b)
            check('jointvs J11 runs with a floor above every Vp/Vs of the free fit', pr.returncode == 0, pr.stderr)
            if pr.returncode == 0:
                kb = read_output(kob).astype('f8')
                check('jointvs J11 every Vp/Vs at or above kfloor=, the tie kept',
                      kb.min() >= kf * (1 - 1e-6) and np.allclose(read_output(o11b).astype('f8') * kb, vp, rtol=1e-6),
                      f'{kb.min()} against {kf}')
        ## under vpfix= Vp/Vs has no unknown of its own: senskout= is zero,
        ## as sdkout= is, and the volume is the one written without them
        o11s, so, sko, sdko = (work / f'jv11_{x}.rsf' for x in ('s', 'sens', 'sensk', 'sdk'))
        pr = run(build, *lad9, 'niter=30', 'tolcost=0', f'betalat={bl}', f'betaver={bv}', f'vpfix={vpf}',
                 f'sensout={so}', f'senskout={sko}', f'sdkout={sdko}', tp4, out=o11s)
        check('jointvs J11 runs with vpfix= and senskout=', pr.returncode == 0, pr.stderr[-300:])
        if pr.returncode == 0 and o11.exists():
            s, sk, sdk = read_output(so), read_output(sko), read_output(sdko)
            check('jointvs J11 under vpfix= senskout= is zero in every cell and layer, as sdkout= is',
                  sk.shape == s.shape == sdk.shape and not sk.any() and not sdk.any(), f'{sk.ravel()[:6]}')
            check('jointvs J11 under vpfix= sensout= is positive [control] and the volume the same bytes as without it',
                  (s > 0).any() and read_output(o11s).tobytes() == read_output(o11).tobytes(), f'{s.ravel()[:6]}')
        for args, word, what in (([f'vpfix={vpf}'], 'betalat=', 'vpfix= without fixed weights'),
                                 ([f'betalat={bl}', f'betaver={bv}', f'vpfix={vpf}', 'nprobe=4'], 'nprobe=0', 'vpfix= with probes'),
                                 ([f'betalat={bl}', f'betaver={bv}', f'vpfix={o9["init"]}', 'kfloor=9'], 'kfloor', 'kfloor= at or above kmax=')):
            pr = run(build, *[x for x in lad9 if x != 'nprobe=0'], *args, *(['nprobe=0'] if 'nprobe=4' not in args else []),
                     tp4, out=work / 'jv11_b.rsf')
            check(f'jointvs J11 refuses {what}', pr.returncode != 0 and word in pr.stderr, pr.stderr)
        bad = work / 'jv11_bad.rsf'
        write_input(bad, vp.reshape(-1)[:3].reshape(1, 1, 3), [rsf.Axis(3, 1, 0, 'layer', None), rsf.Axis(1, 1, 0, None, None), rsf.Axis(1, 1, 0, None, None)])
        pr = run(build, *lad9, 'niter=1', f'betalat={bl}', f'betaver={bv}', f'vpfix={bad}', tp4, out=work / 'jv11_b.rsf')
        check('jointvs J11 refuses a Vp cube of another layer count', pr.returncode != 0 and 'layers' in pr.stderr, pr.stderr)


## ---- vsgate: two volumes compared at elevations (docs/specs/joint-vs-v1.md sect. 4)

def test_vsgate(build, work):
    ## G1: the statistics against an explicit loop over the cells: 12 cells of
    ## 4 layers of 300 m under surfaces from 900 to 1100 m, a second volume
    ## the first with 10 per cent noise, one cell empty in it; at 1000 m some
    ## surfaces lie below the elevation and their top layer is read
    rng = np.random.default_rng(20261129)
    nl, nx, ny = 4, 4, 3
    zs  = rng.uniform(900.0, 1100.0, (ny, nx))
    top = np.stack([zs - 300.0 * k for k in range(nl)], axis=-1)            # (y, x, layer)
    va  = rng.uniform(800.0, 3000.0, (ny, nx, nl))
    vb  = va * np.exp(0.1 * rng.standard_normal((ny, nx, nl)))
    vb[1, 2] = 0.0
    sn  = rng.uniform(0.0, 1.0, (ny, nx, nl))
    ax  = [rsf.Axis(nl, 1, 0, 'layer', None), rsf.Axis(nx, 100, 0, 'x', 'm'), rsf.Axis(ny, 100, 0, 'y', 'm')]
    for name, arr in (('a', va), ('b', vb), ('top', top), ('sens', sn)):
        write_input(work / f'vg_{name}.rsf', arr.astype('=f4'), ax)
    at  = [1000.0, 500.0, 0.0, -2000.0]
    out = work / 'vg_t.rsf'
    pr  = run(build, 'vsgate', f'ref={work / "vg_b.rsf"}', f'top={work / "vg_top.rsf"}', f'sens={work / "vg_sens.rsf"}',
              'floor=0.3', 'at=' + ','.join('%g' % z for z in at), 'tol=0.1', work / 'vg_a.rsf', out=out)
    check('vsgate G1 runs', pr.returncode == 0, pr.stderr)
    if pr.returncode == 0:
        got = read_output(out).reshape(-1, 7)
        a32, b32, t32, s32 = (x.astype('=f4').astype('f8') for x in (va, vb, top, sn))
        ref = []
        for z in at:
            ra, rb, rs = [], [], []
            for iy in range(ny):
                for ix in range(nx):
                    if not (np.all(a32[iy, ix] > 0) and np.all(b32[iy, ix] > 0)):
                        continue
                    j = 0
                    for k in range(nl):
                        if t32[iy, ix, k] >= z:
                            j = k
                    ra.append(a32[iy, ix, j])
                    rb.append(b32[iy, ix, j])
                    rs.append(s32[iy, ix, j])
            ra, rb, rs = np.array(ra), np.array(rb), np.array(rs)
            la, lb = np.log(ra / np.median(ra)), np.log(rb / np.median(rb))
            hi = rs >= 0.3
            ref.append([z, len(ra), np.corrcoef(la, lb)[0, 1], np.median(ra / rb), np.mean(np.abs(ra / rb - 1) <= 0.1),
                        hi.sum(), np.corrcoef(la[hi], lb[hi])[0, 1] if hi.sum() > 10 else np.nan])
        ref = np.array(ref)
        check('vsgate G1 every statistic as the explicit loop computes it',
              np.allclose(got, ref, rtol=1e-12, atol=1e-12, equal_nan=True), f'{got} against {ref}')
        check('vsgate G1 the empty cell left out', np.all(got[:, 1] == 11), f'{got[:, 1]}')
    ## G2: a volume against itself: correlation 1, ratio 1, every cell within the band
    pr = run(build, 'vsgate', f'ref={work / "vg_a.rsf"}', f'top={work / "vg_top.rsf"}', 'at=0', work / 'vg_a.rsf',
             out=work / 'vg_s.rsf')
    if pr.returncode == 0:
        s = read_output(work / 'vg_s.rsf').ravel()
        check('vsgate G2 a volume against itself', np.isclose(s[2], 1.0) and s[3] == 1.0 and s[4] == 1.0 and np.isnan(s[5]),
              f'{s}')
    else:
        check('vsgate G2 runs', False, pr.stderr)
    ## G3: refusals
    write_input(work / 'vg_small.rsf', np.ones((2, 2, nl), '=f4'), [ax[0], rsf.Axis(2, 100, 0, None, None), rsf.Axis(2, 100, 0, None, None)])
    for args, word, what in (([f'top={work / "vg_top.rsf"}'], 'ref=', 'no ref='),
                             ([f'ref={work / "vg_small.rsf"}', f'top={work / "vg_top.rsf"}'], "input's axes", 'a ref= of other axes'),
                             ([f'ref={work / "vg_b.rsf"}', f'top={work / "vg_top.rsf"}', f'sens={work / "vg_sens.rsf"}'], 'floor=',
                              'sens= without floor= or the header key')):
        pr = run(build, 'vsgate', *args, work / 'vg_a.rsf', out=work / 'vg_x.rsf')
        check(f'vsgate G3 refuses {what}', pr.returncode != 0 and word in pr.stderr, pr.stderr)


## ---- volgrid: a field of the cells gridded and hung from the ground (docs/specs/joint-vs-v1.md sect. 4)

def test_volgrid(build, work):
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import volgrid as vg                     # noqa: E402
    rng = np.random.default_rng(20261129)
    ## V1: the thin-plate spline: without smoothing it passes through the data, and it holds a plane exactly
    px, py = rng.uniform(0, 1000, 40), rng.uniform(0, 1000, 40)
    qx, qy = rng.uniform(0, 1000, 25), rng.uniform(0, 1000, 25)
    v = rng.standard_normal(40)
    check('volgrid V1 the spline without smoothing passes through the data', np.allclose(vg.tps(px, py, v, px, py, 0.0), v, atol=1e-8))
    pl = 3.0 + 0.002 * px - 0.001 * py
    check('volgrid V1 a plane is held exactly, with or without smoothing',
          all(np.allclose(vg.tps(px, py, pl, qx, qy, s), 3.0 + 0.002 * qx - 0.001 * qy, atol=1e-9) for s in (0.0, 1.0)))
    ## V2: the gaussian: a constant kept, an impulse the normalised kernel, the edges held or reflected
    a = np.zeros((31, 31))
    a[15, 15] = 1.0
    g = vg.gauss2(a, 3.0, 'nearest')
    x = np.arange(-12, 13)
    k = np.exp(-0.5 * (x / 3.0) ** 2)
    k /= k.sum()
    check('volgrid V2 the gaussian of an impulse is the normalised kernel, truncated at 4 sigma',
          np.allclose(g[3:28, 3:28], np.outer(k, k), atol=1e-15) and np.isclose(g.sum(), 1.0))
    check('volgrid V2 a constant kept under either edge rule',
          np.allclose(vg.gauss2(np.full((9, 7), 2.5), 2.0, 'nearest'), 2.5) and np.allclose(vg.gauss2(np.full((9, 7), 2.5), 2.0, 'reflect'), 2.5))
    ## V3: SciPy as a black box, where it imports (never imported by the tool)
    try:
        from scipy.interpolate import RBFInterpolator
        from scipy.ndimage import gaussian_filter, map_coordinates
    except ImportError:
        skip('volgrid V3 against SciPy', 'scipy not importable')
    else:
        ref = RBFInterpolator(np.c_[px, py], v, kernel='thin_plate_spline', smoothing=1.0)(np.c_[qx, qy])
        check('volgrid V3 the spline equals RBFInterpolator(thin_plate_spline, smoothing 1)', np.allclose(vg.tps(px, py, v, qx, qy, 1.0), ref, rtol=1e-9, atol=1e-9))
        b = rng.standard_normal((40, 33))
        check('volgrid V3 the gaussians equal gaussian_filter, modes nearest and reflect',
              np.allclose(vg.gauss2(b, 2.7, 'nearest'), gaussian_filter(b, 2.7, mode='nearest'), atol=1e-13)
              and np.allclose(vg.gauss2(b, 2.7, 'reflect'), gaussian_filter(b, 2.7), atol=1e-13))
        fy, fx = rng.uniform(-3, 43, 50), rng.uniform(-3, 36, 50)
        check('volgrid V3 the bilinear read equals map_coordinates(order 1, nearest)',
              np.allclose(vg.bilinear(b, fy, fx), map_coordinates(b, [fy, fx], order=1, mode='nearest'), atol=1e-13))
    ## V4: through the tool: nine cells of a plane in ln Vs, two layers of 100 m over a half space, a flat
    ## ground at 50 m; with no smoothing the grid holds the plane, a node beyond maskr= is empty, and each
    ## sample of elevation takes the layer that holds it
    nl, nx, ny = 3, 3, 3
    cx, cy = np.meshgrid(100.0 * np.arange(nx), 100.0 * np.arange(ny))
    lv  = np.stack([6.5 + 0.001 * cx + 0.0005 * cy + 0.3 * l for l in range(nl)], axis=-1)
    top = np.stack([np.full((ny, nx), 50.0 - 100.0 * l) for l in range(nl)], axis=-1)
    ax  = [rsf.Axis(nl, 1, 0, 'layer', None), rsf.Axis(nx, 100, 0, 'x', 'm'), rsf.Axis(ny, 100, 0, 'y', 'm')]
    write_input(work / 'vgr_v.rsf', np.exp(lv).astype('=f4'), ax)
    write_input(work / 'vgr_top.rsf', top.astype('=f4'), ax)
    write_input(work / 'vgr_dem.rsf', np.full((20, 20), 50.0, '=f4'), [rsf.Axis(20, 25, -100, 'x', 'm'), rsf.Axis(20, 25, -100, 'y', 'm')])
    out = work / 'vgr_out.rsf'
    pr  = run(build, 'volgrid', f'top={work / "vgr_top.rsf"}', f'dem={work / "vgr_dem.rsf"}', 'x0=0', 'y0=0', 'dx=50', 'nx=6', 'ny=5',
              'ztop=75', 'zbot=-150', 'dz=25', 'rbf=0', 'sig=0', 'maskr=150', 'demsig=0', f'fillout={work / "vgr_fill.rsf"}', work / 'vgr_v.rsf', out=out)
    check('volgrid V4 runs', pr.returncode == 0, pr.stderr)
    if pr.returncode == 0:
        got = read_output(out).reshape(10, 5, 6)                          # (z, y, x)
        gx, gy = np.meshgrid(50.0 * np.arange(6), 50.0 * np.arange(5))
        z   = 75.0 - 25.0 * np.arange(10)
        ok  = True
        for k, zz in enumerate(z):
            lay = None if zz > 50 else min(int((50.0 - zz) // 100.0), 1)  # the two finite layers; the second reaches the bottom
            for iy in range(5):
                for ix in range(6):
                    inside = np.hypot(gx[iy, ix] - np.clip(gx[iy, ix], 0, 200), gy[iy, ix] - np.clip(gy[iy, ix], 0, 200)) <= 150
                    want = 0.0 if (lay is None or not inside) else np.exp(6.5 + 0.001 * gx[iy, ix] + 0.0005 * gy[iy, ix] + 0.3 * lay)
                    ok &= bool(np.isclose(got[k, iy, ix], want, rtol=1e-6))
        check('volgrid V4 the plane on the grid, empty above the ground, the layer holding each elevation', ok, f'{got[:, 2, :]}')
        fill = read_output(work / 'vgr_fill.rsf').reshape(5, 6)
        check('volgrid V4 the fill: 1 on a cell, 2 between', fill[0, 0] == 1 and fill[0, 1] == 2 and fill[2, 4] == 1)
    pr = run(build, 'volgrid', f'dem={work / "vgr_dem.rsf"}', 'x0=0', 'y0=0', 'dx=50', 'nx=6', 'ny=5', work / 'vgr_v.rsf', out=work / 'vgr_x.rsf')
    check('volgrid V5 refuses without top=', pr.returncode != 0 and 'top=' in pr.stderr, pr.stderr)
    ## V6 and V7 (issue #374, ruled 2026-12-05): 16 cells of three layers under surfaces at 100 m, a grid of
    ## 7 by 7 nodes at 50 m from the origin, and a DEM that is a ramp in x, 0 to 300 m over x = 0 to 300 m
    cax  = [rsf.Axis(3, 1, 0, 'layer', None), rsf.Axis(4, 100, 0, 'x', 'm'), rsf.Axis(4, 100, 0, 'y', 'm')]
    write_input(work / 'vgd_v.rsf', np.tile([500.0, 1000.0, 2000.0], (4, 4, 1)).astype('=f4'), cax)
    write_input(work / 'vgd_top.rsf', np.tile([100.0, 50.0, 0.0], (4, 4, 1)).astype('=f4'), cax)
    ramp = np.tile(50.0 * np.arange(7), (7, 1))
    surf = work / 'vgd_surf.rsf'
    said = 'volgrid: 16 cells, 2 finite layers onto 7 by 7 by 17; '

    def dem_run(tag, arr, ox=0.0, oy=0.0, d=50.0, hang='dem'):
        '''volgrid on the DEM arr at (ox, oy): the process, its stderr lines, and the ground it wrote or None'''
        ny_, nx_ = arr.shape
        dem = work / f'vgd_dem_{tag}.rsf'
        write_input(dem, arr.astype('=f4'), [rsf.Axis(nx_, d, ox, 'x', 'm'), rsf.Axis(ny_, d, oy, 'y', 'm')])
        for f in (surf, work / 'vgd_out.rsf'):
            f.unlink(missing_ok=True)
        pr = run(build, 'volgrid', f'top={work / "vgd_top.rsf"}', f'dem={dem}', 'x0=0', 'y0=0', 'dx=50', 'nx=7', 'ny=7',
                 'ztop=300', 'zbot=-100', 'dz=25', f'hang={hang}', 'demsig=0', 'sig=0', 'maskr=1000',
                 f'surfout={surf}', work / 'vgd_v.rsf', out=work / 'vgd_out.rsf')
        return pr, pr.stderr.splitlines(), read_output(surf).reshape(7, 7) if surf.exists() else None

    pr, err, g = dem_run('in', ramp)
    check('volgrid V6 a DEM that covers the grid and holds no nodata says the summary alone [control]',
          pr.returncode == 0 and len(err) == 1 and err[0].startswith(said) and np.array_equal(g, ramp),
          f'exit {pr.returncode}: {pr.stderr!r}')
    ## V6: a DEM that does not cover the grid keeps its clamp, and the nodes that took its edge are counted
    pr, err, g = dem_run('utm', ramp, ox=500000.0, oy=4400000.0)
    check('volgrid V6 a DEM in another frame runs, every node at its corner, and one line counts the 49 nodes',
          pr.returncode == 0 and len(err) == 2 and err[1].startswith(said) and np.all(g == 0.0)
          and err[0] == 'volgrid: dem= (x 500000 to 500300 m, y 4400000 to 4400300 m) does not cover 49 of 49 grid '
                        'nodes, which took the elevation of its nearest edge',
          f'exit {pr.returncode}: {pr.stderr!r}')
    pr, err, g = dem_run('half', ramp[:, :4])
    check('volgrid V6 a DEM over x = 0 to 150 m: the 21 nodes beyond it are counted and hold its edge, 150 m',
          pr.returncode == 0 and len(err) == 2 and '(x 0 to 150 m, y 0 to 300 m) does not cover 21 of 49 grid nodes,' in err[0]
          and np.array_equal(g, np.minimum(ramp, 150.0)), f'exit {pr.returncode}: {pr.stderr!r}')
    pr, err, g = dem_run('halfc', ramp[:, :4], hang='cells')
    check('volgrid V6 hang=cells: the cells beyond the DEM are counted with the nodes',
          pr.returncode == 0 and len(err) == 2 and 'does not cover 21 of 49 grid nodes and 8 of 16 cells,' in err[0],
          f'exit {pr.returncode}: {pr.stderr!r}')
    ## V7: nodata is filled with the median of the other samples, and the samples filled are counted
    hole = ramp.copy()
    hole[:, 2:] = -9999.0
    hole[3, 2]  = np.nan
    pr, err, g = dem_run('hole', hole)
    want = np.where(ramp <= 50.0, ramp, 25.0)
    check('volgrid V7 a DEM with nodata under the grid runs on the median, and one line counts the 35 samples',
          pr.returncode == 0 and len(err) == 2 and err[1].startswith(said) and np.array_equal(g, want)
          and err[0] == 'volgrid: 35 of 49 samples of dem= are nodata (-9999) or not finite and took the median of the '
                        'others, 25 m', f'exit {pr.returncode}: {pr.stderr!r}')
    ## V7: only a DEM with no finite sample among those the nodes read is refused, in one line and with no output
    wide = np.full((15, 15), -9999.0)                                    # x and y from -200 to 500 m
    wide[:, 0] = 80.0
    edge = np.full((7, 7), -9999.0)
    edge[6, 6] = 80.0                                                    # the grid's nodes read the corner at [0, 0]
    for name, arr, o in (('finite beside the grid alone', wide, -200.0), ('no finite sample at all', np.full((7, 7), np.nan), 0.0),
                         ('a nodata corner toward the grid, in another frame', edge, 500000.0)):
        pr, err, g = dem_run('bad', arr, ox=o, oy=o)
        check(f'volgrid V7 refuses a DEM with no finite sample under the grid: {name}',
              pr.returncode == 1 and len(err) == 1 and g is None and not (work / 'vgd_out.rsf').exists()
              and err[0].startswith('volgrid: dem= holds no finite sample under the grid: it spans x ')
              and err[0].endswith('; give a DEM that holds elevations there'), f'exit {pr.returncode}: {pr.stderr!r}')
    wide[7, 7] = 120.0                                                   # one sample under the grid, at (150, 150)
    pr, err, g = dem_run('one', wide, ox=-200.0, oy=-200.0)
    check('volgrid V7 one finite sample under the grid is enough: the run goes on and counts the 209 filled [control]',
          pr.returncode == 0 and len(err) == 2 and err[0].startswith('volgrid: 209 of 225 samples of dem= are nodata (-9999)')
          and g is not None and g[3, 3] == 120.0 and g[0, 0] == 80.0, f'exit {pr.returncode}: {pr.stderr!r}')


## ---- datavec: the data vector of the joint inversion (docs/specs/data-vector-v1.md sect. 6)

def dv_write(path, arr, axes, keys=None):
    with rsf.create(path, axes=axes, data_format='native_double', keys=keys, pack=True) as w:
        w.array[:] = arr
    return path


def dv_text(path):
    '''the rows of a textout= table: (f, value, sigma, type, mode, cell, depth) as floats, cell -1 for array'''
    out = []
    for line in open(path):
        if line.startswith('#') or not line.strip():
            continue
        s = line.partition('#')[0].split()
        cell = -1 if s[5] == 'array' else int(s[5][1:4]) * 1000 + int(s[5][5:8])
        out.append([float(s[0]), float(s[1]), float(s[2]), DV_TYPES.index(s[3]), int(s[4]), cell,
                    float(s[6]) if len(s) > 6 else 0.0])
    return np.array(out)


DV_TYPES = ('rayleigh_phase', 'rayleigh_group', 'hvsr_peak', 's_refraction', 'p_refraction')


def dv_setup(work):
    '''
    the planted grid: four cells of 100 m in x from 0, one in y, bands
    0.5 and 1.0 Hz; four stations in cells 0, 0, 1 and 2, cell 3 empty.
    At 0.5 Hz the tomography agrees in cell 0 (1080 against 1000),
    disagrees in cell 1 (1200) and is absent in cell 2; 1.0 Hz has no
    tomography; cell 1 has 5 sources at 1.0 Hz, under nmin
    '''
    ax  = [rsf.Axis(4, 100.0, 50.0, 'x', 'm'), rsf.Axis(1, 100.0, 50.0, 'y', 'm'), rsf.Axis(2, 0.5, 0.5, 'f', 'Hz')]
    eik = np.zeros((2, 1, 4))
    eik[0, 0, :3] = 1000.0
    eik[1, 0, :3] = 900.0
    scat = np.full((2, 1, 4), 0.2)
    scat[:, 0, 2] = 0.9
    hits = np.full((2, 1, 4), 100.0)
    hits[1, 0, 1] = 5.0
    hits[:, 0, 3] = 0.0
    grp  = np.where(eik > 0, 800.0, 0.0)
    tomo = np.zeros((2, 1, 4))
    tomo[0, 0, :] = (1080.0, 1200.0, 0.0, 1100.0)
    chk  = np.full((2, 1, 4), 0.6)
    p = dict(eik=dv_write(work / 'dv_eik.rsf', eik, ax), eikscat=dv_write(work / 'dv_scat.rsf', scat, ax),
             eikhits=dv_write(work / 'dv_hits.rsf', hits, ax), eikgroup=dv_write(work / 'dv_grp.rsf', grp, ax),
             tomo=dv_write(work / 'dv_tomo.rsf', tomo, ax), checker=dv_write(work / 'dv_chk.rsf', chk, ax))
    recs = np.array([[10.0, 50.0, 1000.0], [30.0, 50.0, 1010.0], [150.0, 50.0, 1100.0], [250.0, 50.0, 1200.0]])
    hv   = np.array([[2.0, 1.0], [8.0, 0.0], [np.nan, 0.0], [3.0, 0.0]])
    p['recs'] = dv_write(work / 'dv_recs.rsf', recs, [rsf.Axis(3), rsf.Axis(4)])
    p['hv']   = dv_write(work / 'dv_hv.rsf', hv, [rsf.Axis(2), rsf.Axis(4)])
    return p, ax


def dv_run(build, work, p, *args, tag='t'):
    out = work / f'dv_{tag}.rsf'
    txt = work / f'dv_{tag}.txt'
    pr  = run(build, 'datavec', *[f'{k}={v}' for k, v in p.items()], *args, f'textout={txt}',
              f'cellsout={work / f"dv_{tag}_cells.rsf"}', out=out)
    tab = read_output(out).reshape(-1, 7) if pr.returncode == 0 else None
    return pr, tab, txt


def test_datavec(build, work):
    p, ax = dv_setup(work)
    base  = dict(p)
    base.pop('checker')
    s0 = 80.0 / 1040.0
    ## V1: the rule on the planted grid, every row, error and order
    pr, tab, txt = dv_run(build, work, base, 'tomoerr=0.5:0.08', 'group=1', tag='v1')
    check('datavec V1 runs', pr.returncode == 0, pr.stderr)
    want = np.array([[0.5, 1080.0, s0,   0, 0, 0, 0.0],    # cell 0: agreement, the tomography row
                     [0.5, 1000.0, s0,   0, 0, 0, 0.0],    # and the eikonal row at the same error
                     [1.0,  900.0, 0.05, 0, 0, 0, 0.0],    # no tomography at 1.0 Hz: the eikonal row at its error
                     [1.0,  800.0, 0.08, 1, 0, 0, 0.0],    # the group row
                     [4.0,    4.0, 0.10, 2, 0, 0, 0.0],    # the H/V log-mean of 2 and 8, one in the set
                     [0.5, 1000.0, 0.09, 0, 0, 2, 0.0],    # cell 2: no tomography, scatter 0.9 over sqrt(100)
                     [1.0,  900.0, 0.09, 0, 0, 2, 0.0],
                     [1.0,  800.0, 0.08, 1, 0, 2, 0.0],
                     [3.0,    3.0, 0.20, 2, 0, 2, 0.0]])   # one station outside the set
    if tab is not None:
        check('datavec V1 every row, error and order as sect. 3 states (cell 1 disagrees at 0.5 Hz and has 5 sources '
              'at 1.0 Hz: no row)', tab.shape == want.shape and np.allclose(tab, want, rtol=1e-12, atol=1e-12),
              f'{tab}')
        c = read_output(work / 'dv_v1_cells.rsf').reshape(-1, 5)
        check('datavec V1 three cells at their centres, the surface the mean of their stations',
              np.allclose(c, [[0, 0, 50, 50, 1005], [1, 0, 150, 50, 1100], [2, 0, 250, 50, 1200]]), f'{c}')
    ## V2: onephase= leaves out the eikonal row beside the tomography; tomodrop= withholds the
    ## tomography row and keeps the eikonal row at the carried error
    pr, tab, _ = dv_run(build, work, base, 'tomoerr=0.5:0.08', 'group=1', 'onephase=y', tag='v2a')
    check('datavec V2 onephase=y removes the eikonal row beside the tomography row and nothing else',
          tab is not None and np.allclose(tab, np.delete(want, 1, axis=0)), f'{pr.stderr} {tab}')
    pr, tab, _ = dv_run(build, work, base, 'tomoerr=0.5:0.08', 'group=1', 'onephase=y', 'tomodrop=0.5', tag='v2b')
    check('datavec V2 tomodrop= withholds the tomography row; the eikonal row enters at the carried error',
          tab is not None and np.allclose(tab, np.delete(want, 0, axis=0)) and 'withheld 1 tomography' in pr.stderr,
          f'{pr.stderr} {tab}')
    ## V3: the hole cells: the checker threshold, the DEM mean over the cell, the nearest stations
    hol = np.zeros((1, 4))
    hol[0, [0, 3]] = 1.0
    xd  = 12.5 + 25.0 * np.arange(16)
    dem = np.tile(1000.0 + xd, (2, 1))
    dem[:, 12] = np.nan
    hp  = dict(p, holes=dv_write(work / 'dv_holes.rsf', hol, ax[:2]),
               dem=dv_write(work / 'dv_dem.rsf', dem, [rsf.Axis(16, 25.0, 12.5), rsf.Axis(2, 50.0, 25.0)]))
    pr, tab, _ = dv_run(build, work, hp, 'tomoerr=0.5:0.08', 'nnz=2', tag='v3a')
    check('datavec V3 runs', pr.returncode == 0, pr.stderr)
    if tab is not None:
        c = read_output(work / 'dv_v3a_cells.rsf').reshape(-1, 5)
        check('datavec V3 a hole cell with a recovered checker enters with its tomography row at the band error',
              len(c) == 4 and np.allclose(tab[-1], [0.5, 1100.0, 0.08, 0, 0, 3, 0.0]), f'{tab[-1]} {c}')
        check('datavec V3 its surface the mean of the DEM over the cell, the nan sample left out',
              np.isclose(c[3, 4], 1000.0 + np.mean([337.5, 362.5, 387.5])), f'{c[3]}')
    pr, tab, _ = dv_run(build, work, hp, 'tomoerr=0.5:0.08', 'chkmin=0.7', tag='v3b')
    c = read_output(work / 'dv_v3b_cells.rsf').reshape(-1, 5) if tab is not None else None
    check('datavec V3 a checker under chkmin= leaves the hole cell out', c is not None and len(c) == 3, f'{pr.stderr}')
    hp['dem'] = dv_write(work / 'dv_dem2.rsf', np.where(xd >= 300.0, np.nan, 1000.0)[None].repeat(2, 0),
                         [rsf.Axis(16, 25.0, 12.5), rsf.Axis(2, 50.0, 25.0)])
    pr, tab, _ = dv_run(build, work, hp, 'tomoerr=0.5:0.08', 'nnz=2', tag='v3c')
    c = read_output(work / 'dv_v3c_cells.rsf').reshape(-1, 5) if tab is not None else None
    check('datavec V3 where the DEM is nan over the cell, the mean of the nnz= nearest stations',
          c is not None and np.isclose(c[3, 4], 1150.0), f'{pr.stderr} {c}')
    ## V4: the H/V row alone: the log-mean and the error inside and outside the set
    pr, tab, _ = dv_run(build, work, base, 'tomoerr=0.5:0.08', 'phase=0.5', 'floorh=0.12', 'floorh2=0.3', tag='v4')
    hvr = tab[tab[:, 3] == 2] if tab is not None else np.zeros((0, 7))
    check('datavec V4 the H/V rows: the log-mean of the cell\'s peaks, floorh= with one in the set, floorh2= without',
          np.allclose(hvr, [[4.0, 4.0, 0.12, 2, 0, 0, 0], [3.0, 3.0, 0.3, 2, 0, 2, 0]]), f'{pr.stderr} {hvr}')
    ## V5: the array rows, psig=, and the grouped rows at m1sig= sqrt(N)
    arr = np.array([[0.3, 2500.0, 0.2, 0, 0, -1, 0.0], [1.5, 4400.0, 0.05, 4, 0, -1, 2000.0]])
    m1  = np.array([[1.2, 1500.0, 0.15, 0, 1, 0, 0, 0], [1.3, 1400.0, 0.15, 0, 1, 1, 0, 1]])
    lin = np.array([[0, 0, 0], [0, 2, 0], [1, 1, 0]], float)
    ap  = dict(base, array=dv_write(work / 'dv_arr.rsf', arr, [rsf.Axis(7), rsf.Axis(2)]),
               mode1=dv_write(work / 'dv_m1.rsf', m1, [rsf.Axis(8), rsf.Axis(2)]),
               lines=dv_write(work / 'dv_lines.rsf', lin, [rsf.Axis(3), rsf.Axis(3)]))
    pr, tab, txt = dv_run(build, work, ap, 'tomoerr=0.5:0.08', 'psig=0.1', 'm1sig=0.15', tag='v5')
    check('datavec V5 runs', pr.returncode == 0, pr.stderr)
    if tab is not None:
        check('datavec V5 the array rows after the cells, the P refraction at psig=, then the grouped rows at '
              'm1sig= times the square root of their group\'s cells',
              np.allclose(tab[-4:], [[0.3, 2500.0, 0.2, 0, 0, -1, 0.0], [1.5, 4400.0, 0.1, 4, 0, -1, 2000.0],
                                     [1.2, 1500.0, 0.15 * np.sqrt(2.0), 0, 1, 0, 0.0],
                                     [1.3, 1400.0, 0.15, 0, 1, 1, 0.0]]), f'{tab[-4:]}')
    pr, tab, _ = dv_run(build, work, dict(ap, mode1=dv_write(work / 'dv_m1b.rsf', m1 * [1, 1, 1, 1, 1, 1, 1, 0],
                                                             [rsf.Axis(8), rsf.Axis(2)])), 'tomoerr=0.5:0.08', tag='v5b')
    check('datavec V5 a grouped row of a cell not on its group is refused',
          pr.returncode != 0 and 'not on group 0' in pr.stderr, pr.stderr)
    ## V6: the round trip: jointvs reads the table and the cells; textout= reads back as the table
    pr, tab, txt = dv_run(build, work, ap, 'tomoerr=0.5:0.08', 'group=1', 'psig=0.1', 'm1sig=0.15', tag='v6')
    if tab is not None:
        jv = jointvs_module()
        d  = jv.read_table(work / 'dv_v6.rsf')
        cl = jv.read_cells(work / 'dv_v6_cells.rsf')
        cells, dropped = jv.build_cells(d, cl, dict(jv.PAR, depth_mode='hang_fixed', th_top=[0.2, 0.3], n_deep=0))
        check('datavec V6 jointvs reads the table and the cells without a refusal (cell 1, one grouped row, under '
              'mindisp)', len(cells) == 2 and len(dropped) == 1 and d['f'].size == len(tab), f'{len(cells)} {dropped}')
        sp = work / 'dv_start.rsf'
        write_input(sp, np.array([800.0, 1500.0, 2500.0]).astype('=f4'), [rsf.Axis(3, 1, 0, 'layer', None)])
        pj = run(build, 'jointvs', f'start={sp}', f'cells={work / "dv_v6_cells.rsf"}', 'hang=fixed', 'th=200,300',
                 'ndeep=0', 'betalat=1', 'betaver=1', 'niter=1', 'nprobe=0', 'quiet=y', work / 'dv_v6.rsf',
                 out=work / 'dv_v6_vs.rsf')
        check('datavec V6 the jointvs tool runs on them', pj.returncode == 0, pj.stderr)
        t  = dv_text(txt)
        ci = {i: int(c[0]) * 1000 + int(c[1]) for i, c in enumerate(read_output(work / 'dv_v6_cells.rsf').reshape(-1, 5))}
        rt = tab.copy()
        rt[:, 5] = [ci.get(int(c), -1) for c in tab[:, 5]]
        rnd = np.column_stack([np.round(rt[:, 0], 3), np.where(rt[:, 1] >= 10, np.round(rt[:, 1], 1), np.round(rt[:, 1], 3)),
                               np.where(rt[:, 4] == 1, np.round(rt[:, 2], 4), np.round(rt[:, 2], 3)), rt[:, 3:]])
        check('datavec V6 textout= read back equal to the table at its precision', t.shape == rnd.shape
              and np.allclose(t, rnd, rtol=0, atol=1e-9), f'{t} {rnd}')
    ## V7: the refusals
    for args, extra, what in (
            (dict(base, tomo=dv_write(work / 'dv_bad.rsf', np.zeros((2, 1, 3)), [rsf.Axis(3, 100.0, 50.0)] + ax[1:])),
             ['tomoerr=0.5:0.08'], 'eik= holds'),
            (dict(base, recs=dv_write(work / 'dv_off.rsf', np.array([[-10.0, 50.0, 0.0]]), [rsf.Axis(3), rsf.Axis(1)]),
                  hv=None), ['tomoerr=0.5:0.08'], 'off the grid'),
            (base, ['tomoerr=0.5:0.08', 'phase=0.7'], 'not on eik='),
            (base, ['tomoerr=0.5:0.08', 'floorc=0'], 'must be positive'),
            (base, ['tomoerr=0.5:0'], 'must be positive'),
            (dict(base, array=dv_write(work / 'dv_arr0.rsf', arr * [1, 1, 0, 1, 1, 1, 1], [rsf.Axis(7), rsf.Axis(2)])),
             ['tomoerr=0.5:0.08'], 'must be positive')):
        pv = {k: v for k, v in args.items() if v is not None}
        pr, _, _ = dv_run(build, work, pv, *extra, tag='v7')
        check(f'datavec V7 refuses ({what})', pr.returncode != 0 and what in pr.stderr, pr.stderr)
    pr, _, _ = dv_run(build, work, dict(base, mode1=ap['mode1'], lines=ap['lines']), 'tomoerr=0.5:0.08', 'm1sig=0.2',
                      tag='v7')
    check('datavec V7 refuses a grouped row at another error than m1sig=, as the program did',
          pr.returncode != 0 and 'is not m1sig=' in pr.stderr, pr.stderr)
    ## V8, the key vertical= (sect. 2, issue #371, ruled 2026-12-05): a station table says whether its third
    ## column is elevation, which recs= reads, or depth, which ttfield stations= reads. the table of the other
    ## tool is refused, and one that says nothing is read as before and said
    xyz = read_output(base['recs']).reshape(-1, 3)

    def keyed(tag, vert, sign=1.0):
        return dict(base, recs=dv_write(work / f'dv_recs_{tag}.rsf', xyz * [1.0, 1.0, sign], [rsf.Axis(3), rsf.Axis(4)],
                                        keys={'vertical': vert}))

    said = 'datavec: recs= does not say whether its third column is elevation or depth'
    pr, tab, _ = dv_run(build, work, base, 'tomoerr=0.5:0.08', 'group=1', tag='v8')
    check('datavec V8 a table that says nothing is read as elevation, and one line says so',
          pr.returncode == 0 and [x for x in pr.stderr.splitlines() if 'vertical' in x]
          == [said + ' (no vertical= in its header) and is taken for elevation, positive up'], pr.stderr)
    pe, tabe, _ = dv_run(build, work, keyed('elev', 'elevation'), 'tomoerr=0.5:0.08', 'group=1', tag='v8e')
    check('datavec V8 a table that says elevation is read without a word, to the same table and cells',
          pe.returncode == 0 and 'vertical' not in pe.stderr and tab is not None and np.array_equal(tabe, tab)
          and np.array_equal(read_output(work / 'dv_v8e_cells.rsf'), read_output(work / 'dv_v8_cells.rsf')), pe.stderr)
    pd, _, _ = dv_run(build, work, keyed('depth', 'depth', -1.0), 'tomoerr=0.5:0.08', 'group=1', tag='v8d')
    check('datavec V8 a table of depths, as ttfield stations= reads one, is refused in one sentence',
          pd.returncode == 1 and not (work / 'dv_v8d.rsf').exists() and not (work / 'dv_v8d_cells.rsf').exists()
          and pd.stderr == 'datavec: recs= holds depth, positive down (vertical="depth" in its header), and datavec '
                           'reads elevation, positive up; give the stations\' elevations under '
                           'vertical="elevation"\n', f'exit {pd.returncode}: {pd.stderr!r}')
    pu, _, _ = dv_run(build, work, keyed('down', 'down'), 'tomoerr=0.5:0.08', 'group=1', tag='v8u')
    check('datavec V8 a value of vertical= that is neither is refused and named',
          pu.returncode == 1 and not (work / 'dv_v8u.rsf').exists()
          and pu.stderr == 'datavec: recs= says vertical="down", which is neither "elevation" nor "depth"\n',
          f'exit {pu.returncode}: {pu.stderr!r}')


## ---- refrhead: the refraction measurement (docs/specs/joint-vs-v1.md sect. 6)

def refrhead_module():
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    from gabbro.passive import refrhead as rh                    # noqa: E402
    return rh


def rh_gather(c, t0, dt=0.02, nlag=501, dx=50.0, nx=161, f0=1.55, slow=0.0, noise=0.0, seed=1):
    '''a head wave at c with intercept t0 on the causal side, optionally
    a slow surface wave and noise; lag on axis 1'''
    lag = (np.arange(nlag) - nlag // 2) * dt
    off = np.arange(nx) * dx
    rng = np.random.default_rng(seed)
    g   = np.zeros((nx, nlag))
    for i, r in enumerate(off):
        ta = r / c + t0
        g[i] += np.exp(-((lag - ta) * f0 * 1.2) ** 2) * np.cos(2 * np.pi * f0 * (lag - ta))
        if slow:
            g[i] += slow * np.exp(-(lag - r / 900.0) ** 2) * np.cos(2 * np.pi * 1.4 * (lag - r / 900.0))
        g[i] += noise * rng.standard_normal(nlag)
    return g, lag, off


def test_refrhead(build, work):
    rh = refrhead_module()
    ## H1: the band: unit gain at the centre, half power at each edge
    dt = 0.01
    t  = np.arange(4096) * dt
    for fq, want in ((np.sqrt(1.2 * 1.9), 1.0), (1.2, 0.5), (1.9, 0.5), (0.3, 0.0)):
        x = np.cos(2 * np.pi * fq * t)[None]
        y = rh.bandpass(x, dt, (1.2, 1.9), 4)[0, 1000:3000]
        g = np.sqrt(2.0) * y.std()
        check(f'refrhead H1 the band passes {fq:.3f} Hz with gain {want}', abs(g - want) < 0.02, f'{g}')
    ## H2: the envelope of a steady cosine is one
    e = rh.envelope(np.cos(2 * np.pi * (60.0 / (len(t) * dt)) * t)[None])[0]
    check('refrhead H2 the envelope of a cosine of whole cycles is one', np.allclose(e, 1.0, atol=1e-9),
          f'{e.min()} {e.max()}')
    ## H3: the f-k window keeps a wave inside its velocities and removes one outside
    g1, lag, off = rh_gather(4430.0, 1.0)
    g2, _, _     = rh_gather(900.0, 0.0)
    k1 = rh.fk_window(g1, 0.02, 50.0, 3000.0, 8000.0, 0.15)
    k2 = rh.fk_window(g2, 0.02, 50.0, 3000.0, 8000.0, 0.15)
    mid = slice(20, 140)
    check('refrhead H3 the f-k window keeps 4430 m/s and removes 900 m/s',
          (k1[mid] ** 2).sum() / (g1[mid] ** 2).sum() > 0.8 and (k2[mid] ** 2).sum() / (g2[mid] ** 2).sum() < 0.01,
          f'{(k1[mid] ** 2).sum() / (g1[mid] ** 2).sum()} {(k2[mid] ** 2).sum() / (g2[mid] ** 2).sum()}')
    ## H4: the depth: a uniform overburden gives the intercept-time formula
    ## at once; a two-layer column its time average
    par = dict(rh.PAR)
    h, v1, why = rh.refractor_depth(1.0, 4400.0, np.array([10000.0]), np.array([3000.0]), par)
    ana = 1.0 * 3000.0 * 4400.0 / (2.0 * np.sqrt(4400.0 ** 2 - 3000.0 ** 2))
    check('refrhead H4 the depth under a uniform overburden', abs(h - ana) < 1.0 and why == '', f'{h} against {ana}')
    va = rh.v_avg(1500.0, np.array([500.0, 2000.0]), np.array([1000.0, 2000.0]))
    check('refrhead H4 the time-average velocity of two layers', np.isclose(va, 1500.0 / (0.5 + 0.5)), f'{va}')
    h, v1, why = rh.refractor_depth(1.0, 2000.0, np.array([10000.0]), np.array([3000.0]), par)
    check('refrhead H4 no depth when the overburden is as fast as the refractor', np.isnan(h) and 'at or above' in why, why)
    ## H5: the tool on a head wave under a slow surface wave and noise:
    ## c within the grid step and the slant stack's reach, t0_c on its grid
    for c0, t00 in ((4430.0, 1.0), (3600.0, 0.6)):
        g, lag, off = rh_gather(c0, t00, slow=1.5, noise=0.2, seed=int(c0))
        gp = work / 'rh_g.rsf'
        write_input(gp, g.astype('=f4'), [rsf.Axis(len(lag), 0.02, lag[0], 'lag', 's'),
                                          rsf.Axis(len(off), 50.0, 0.0, 'offset', 'm')])
        op = work / 'rh_out.rsf'
        sp = work / 'rh_stack.rsf'
        cp = work / 'rh_col.rsf'
        write_input(cp, np.array([[300.0, 2000.0], [9000.0, 3000.0]]).astype('=f4'),
                    [rsf.Axis(2, 1, 0, 'field', None), rsf.Axis(2, 1, 0, 'layer', None)])
        p = run(build, 'refrhead', 'vwin=3000,8000', 'band=1.2,1.9', 'roff=3000,8000', 'tmin=0.3', 'nboot=40',
                'nbootc=10', f'column={cp}', f'stackout={sp}', gp, out=op)
        check(f'refrhead H5 runs ({c0:.0f} m/s)', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        v = dict(zip(rh.FIELDS, read_output(op).ravel()))
        hd = rsf.RsfFile(op).header
        tm = 5500.0 / c0 + t00
        check(f'refrhead H5 c within a tenth of the slant stack\'s half width of {c0:.0f} m/s, and the line '
              'r/c + t0_c within 0.03 s of the arrival at 5.5 km',
              abs(v['c'] - c0) <= max(20.0, 0.1 * v['hw_c']) and abs(5500.0 / v['c'] + v['t0_c'] - tm) <= 0.03, f'{v}')
        check(f'refrhead H5 a positive intercept passes its gate, the shift gate holds, no split given ({c0:.0f})',
              v['gate_t0'] == 1 and v['gate_shift'] == 1 and v['gate_split'] == -1 and v['refraction'] == -1, f'{v}')
        h, _, _ = rh.refractor_depth(v['t0_c'], v['c'], np.array([300.0, 9000.0]), np.array([2000.0, 3000.0]), par)
        check(f'refrhead H5 the depth is the column\'s formula at the measured pair ({c0:.0f})',
              abs(v['depth'] - h) < 1.0 and v['depth'] > 0, f'{v["depth"]} {h}')
        check('refrhead H5 the fields named in the header, the stack on (t0, U)',
              hd.get('refrhead_fields', '').split(',') == list(rh.FIELDS)
              and [a.n for a in rsf.RsfFile(sp).axes] == [181, 181], f'{hd.get("refrhead_fields")}')
    ## H6: the split gate on two halves of the same wave holds
    g, lag, off = rh_gather(4430.0, 1.0, noise=0.1, seed=3)
    ga, _, _ = rh_gather(4430.0, 1.0, noise=0.1, seed=4)
    gb, _, _ = rh_gather(4430.0, 1.0, noise=0.1, seed=5)
    vals, _, _ = rh.measure(g, lag, off, np.full(len(off), 5.0), 'pos', par, (1.2, 1.9), (3000.0, 8000.0),
                            (3000.0, 8000.0), 0.3, None,
                            [(ga, np.full(len(off), 5.0)), (gb, np.full(len(off), 5.0))])
    check('refrhead H6 two halves of one head wave pass the split gate, and the whole is a refraction',
          vals['gate_split'] == 1 and vals['refraction'] == 1, f'{vals}')

    ## H7, double through (issue #195): a gather whose values float32
    ## cannot hold, written as native_double, gives the measurement,
    ## stackout= and beamout= as double, each the module's evaluation of
    ## sect. 5 in float64 on the same samples, to the bit. split= is a
    ## second gather, a data input: a float gather with a double split=
    ## is promoted to double, and so is the reverse; fold=, splitfold=
    ## and column= are tables
    g7, l7, o7 = rh_gather(4430.0, 1.0, noise=0.1, seed=7)
    ax7  = [rsf.Axis(len(l7), 0.02, l7[0], 'lag', 's'), rsf.Axis(len(o7), 50.0, 0.0, 'offset', 'm')]
    lag7 = l7[0] + 0.02 * np.arange(len(l7))
    gd7  = work / 'rh_h7.rsf'
    write_double(gd7, g7, ax7)
    a7   = ['vwin=3000,8000', 'band=1.2,1.9', 'roff=3000,7000', 'tmin=0.3', 'nboot=20', 'nbootc=5', 'nc=301']
    out7 = {n: work / f'rh_h7_{n}.rsf' for n in ('out', 'stackout', 'beamout')}
    p    = run(build, 'refrhead', *a7, f'stackout={out7["stackout"]}', f'beamout={out7["beamout"]}', gd7,
               out=out7['out'])
    check('refrhead H7 the gather holds values float32 cannot', bool(np.all(g7 != g7.astype('=f4'))))
    check('refrhead H7 a double gather writes the measurement, stackout= and beamout= as native_double',
          p.returncode == 0 and all(out_format(f) == 'native_double' for f in out7.values()),
          p.stderr[-300:] + str([out_format(f) for f in out7.values() if f.exists()]))
    par7 = dict(rh.PAR, nboot=20, nboot_c=5, nc=301, min_fold=3.0)
    fd7  = np.full(len(o7), 3.0)
    v7, m7, _ = rh.measure(g7, lag7, o7, fd7, 'pos', par7, (1.2, 1.9), (3000.0, 8000.0),
                           (3000.0, 7000.0), 0.3, None)
    row7 = np.array([v7[k] for k in rh.FIELDS], float)
    if p.returncode == 0:
        check('refrhead H7 the double measurement, moveout stack and slant stack are sect. 5 in float64, to the bit',
              np.array_equal(read_output(out7['out']), np.where(np.isfinite(row7), row7, 0.0))
              and np.array_equal(read_output(out7['stackout']), m7['S'])
              and np.array_equal(read_output(out7['beamout']), m7['B']),
              f'{read_output(out7["out"])} against {row7}')
    ## a check apart from the module's numerics: the stack's traces have
    ## unit peaks, the slant stack is phase only and the fields are
    ## times, velocities and stack values, so the gather times 1e100,
    ## which float32 holds as inf, gives the gather's own outputs
    ge7  = work / 'rh_h7_e100.rsf'
    write_double(ge7, g7 * 1e100, ax7)
    oe7  = {n: work / f'rh_h7_e100_{n}.rsf' for n in ('out', 'stackout', 'beamout')}
    q    = run(build, 'refrhead', *a7, f'stackout={oe7["stackout"]}', f'beamout={oe7["beamout"]}', ge7,
               out=oe7['out'])
    if p.returncode == 0 and q.returncode == 0:
        rel = [float(np.abs(read_output(oe7[n]) - read_output(out7[n])).max() / np.abs(read_output(out7[n])).max())
               for n in out7]
        check('refrhead H7 the double gather times 1e100 gives its measurement, moveout stack and slant stack, '
              'finite, to 1e-12 of their largest values',
              all(np.isfinite(read_output(oe7[n])).all() for n in oe7) and max(rel) < 1e-12, f'{rel}')
    else:
        check('refrhead H7 the double gather times 1e100 runs', False, q.stderr[-300:])
    ga7, _, _ = rh_gather(4430.0, 1.0, noise=0.1, seed=8)
    gb7, _, _ = rh_gather(4430.0, 1.0, noise=0.1, seed=9)
    sp7  = np.stack([ga7, gb7])
    for tag, gtype, stype in (('a float gather with a double split=', 'f4', 'f8'),
                              ('a double gather with a float split=', 'f8', 'f4')):
        gp7, ss7 = work / f'rh_h7_g{gtype}.rsf', work / f'rh_h7_s{stype}.rsf'
        (write_double if gtype == 'f8' else write_input)(gp7, g7 if gtype == 'f8' else g7.astype('=f4'), ax7)
        (write_double if stype == 'f8' else write_input)(ss7, sp7 if stype == 'f8' else sp7.astype('=f4'),
                                                         ax7 + [rsf.Axis(2, 1.0, 0.0, 'half', None)])
        om7 = work / f'rh_h7_m{gtype}.rsf'
        p   = run(build, 'refrhead', *a7, f'split={ss7}', gp7, out=om7)
        gm  = g7 if gtype == 'f8' else g7.astype('=f4').astype('=f8')
        sm  = sp7 if stype == 'f8' else sp7.astype('=f4').astype('=f8')
        vm, _, _ = rh.measure(gm, lag7, o7, fd7, 'pos', par7, (1.2, 1.9), (3000.0, 8000.0),
                              (3000.0, 7000.0), 0.3, None, [(sm[0], fd7), (sm[1], fd7)])
        rm  = np.array([vm[k] for k in rh.FIELDS], float)
        check(f'refrhead H7 {tag} is promoted: native_double, sect. 5 in float64 on those samples, to the bit',
              p.returncode == 0 and out_format(om7) == 'native_double'
              and np.array_equal(read_output(om7), np.where(np.isfinite(rm), rm, 0.0)), p.stderr[-300:])


## ---- stalta and pickphase: the classic picker (docs/specs/phase-picking-v1.md sect. 6)

def pk_record(rng, onsets, amp, n1, d1, o1=0.0, freq=8.0, tdec=0.6):
    '''unit gaussian noise on every trace and, from each onset, a decaying
    sine of peak amp: zero before the onset, so the onset is a sample'''
    t   = o1 + d1 * np.arange(n1)
    rec = rng.standard_normal((len(onsets), n1))
    for s, ons in enumerate(onsets):
        for t0 in np.atleast_1d(ons):
            u = np.clip(t - t0, 0.0, None)
            rec[s] += amp * np.sin(2 * np.pi * freq * u) * np.exp(-u / tdec) * (t >= t0)
    return rec


def pk_axes(n1, d1, n2, o1=0.0):
    return [rsf.Axis(n1, d1, o1, 'Time', 's'), rsf.Axis(n2, 1.0, 0.0, 'Station', None)]


def pk_ratio_ref(x, ns, nl):
    '''the recursive averages of sect. 3 items 1 and 2, a plain loop in
    float64: both start from the mean square of the first nl samples,
    and again at the first sample after a run of ns exact zeros or more'''
    x   = np.asarray(x, '=f8')
    x2  = x ** 2
    s = l = x2[:min(nl, len(x2))].mean()
    out, zeros = np.empty(len(x2)), 0
    for i, e in enumerate(x2):
        if x[i] != 0 and zeros >= ns:
            s = l = x2[i:i + nl].mean()
        zeros = zeros + 1 if x[i] == 0 else 0
        s += (e - s) / ns
        l += (e - l) / nl
        out[i] = s / l if l > 0 else 0.0
    return out


def pk_aic_ref(w):
    '''the AIC of every split of w, each variance taken directly: k ln
    var(w[:k]) + (n - k - 1) ln var(w[k:]), k from 2 to n - 2'''
    n = len(w)
    return {k: k * np.log(np.var(w[:k])) + (n - k - 1) * np.log(np.var(w[k:])) for k in range(2, n - 1)}


def test_stalta(build, work):
    rng = np.random.default_rng(20261213)
    d1, n1 = 0.01, 3000

    ## T1: the ratio of the recursive averages against a plain loop
    rec = pk_record(rng, [8.0, 12.0, 20.0], 10.0, n1, d1)
    src = work / 'pk_t1.rsf'
    write_input(src, rec.astype('=f4'), pk_axes(n1, d1, 3))
    ratio = work / 'pk_t1_ratio.rsf'
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=1', f'ratioout={ratio}', src, out=work / 'pk_t1_ev.rsf')
    check('stalta T1 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        got = read_output(ratio).astype('=f8')
        ref = np.stack([pk_ratio_ref(rec[s].astype('=f4'), 20, 400) for s in range(3)])
        check('stalta T1 the ratio is the recursive averages\' of sect. 3 item 1, to float32',
              got.shape == ref.shape and np.allclose(got, ref, rtol=1e-6, atol=1e-6),
              f'max diff {np.abs(got - ref).max()}')
        check('stalta T1 the ratio follows the input\'s type', out_format(ratio) == 'native_float', out_format(ratio))

    ## T2: onsets in noise at three signal to noise ratios, the peak over
    ## the noise's deviation: one event of the six stations each, every
    ## trigger begun at or after its onset and within lag[snr] of it
    ons = 30.0 + np.array([0.0, 0.13, 0.27, 0.41, 0.52, 0.66])
    lag_tol = {20.0: 0.05, 8.0: 0.1, 5.0: 0.4}
    for snr in (20.0, 8.0, 5.0):
        rec = pk_record(rng, ons, snr, 6000, d1, o1=0.0)
        src = work / f'pk_t2_{int(snr)}.rsf'
        write_input(src, rec.astype('=f4'), pk_axes(6000, d1, 6))
        ev, trig = work / f'pk_t2_{int(snr)}_ev.rsf', work / f'pk_t2_{int(snr)}_trig.rsf'
        p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'on=4', 'off=1.5', 'coin=4', 'win=1',
                f'trigout={trig}', src, out=ev)
        check(f'stalta T2 snr {snr:g} runs', p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        e = read_output(ev).reshape(-1, 3)
        t = read_output(trig).reshape(-1, 4)
        lag = t[:, 2] - ons[t[:, 1].astype(int)]
        check(f'stalta T2 snr {snr:g} one event of six stations, the tables double',
              e.shape == (1, 3) and e[0, 2] == 6 and t.shape == (6, 4)
              and sorted(t[:, 1].astype(int)) == list(range(6))
              and out_format(ev) == 'native_double' and out_format(trig) == 'native_double', f'{e} {t}')
        check(f'stalta T2 snr {snr:g} every trigger begins 0 to {lag_tol[snr]:g} s after its onset',
              bool(((lag >= -1e-9) & (lag <= lag_tol[snr] + 1e-9)).all()), f'lags {lag}')
        check(f'stalta T2 snr {snr:g} the window starts at the first trigger and ends at the last end',
              e[0, 0] == t[:, 2].min() and e[0, 1] == t[:, 3].max(), f'{e} {t}')

    ## T3: two events, each with a later arrival on every station 1.5 s
    ## after the first (an S stand-in), on an axis from o1=90: with win=2
    ## the later arrivals begin within the win= of their event and declare
    ## none; with win=1 they begin after every trigger of it has ended and
    ## declare an event each (sect. 3 item 3)
    ons2 = [(o, o + 1.5, o + 40.0, o + 41.5) for o in 100.0 + 0.1 * np.arange(5)]
    rec  = pk_record(rng, ons2, 15.0, 8000, d1, o1=90.0, tdec=0.3)
    src  = work / 'pk_t3.rsf'
    write_input(src, rec.astype('=f4'), pk_axes(8000, d1, 5, o1=90.0))
    ev, trig = work / 'pk_t3_ev.rsf', work / 'pk_t3_trig.rsf'
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=2', f'trigout={trig}', src, out=ev)
    check('stalta T3 runs', p.returncode == 0, p.stderr)
    if p.returncode == 0:
        e = read_output(ev).reshape(-1, 3)
        t = read_output(trig).reshape(-1, 4)
        check('stalta T3 win=2: two events, the later arrivals declare none, the starts on axis 1 from o1=90',
              e.shape == (2, 3) and abs(e[0, 0] - 100.0) < 0.1 and abs(e[1, 0] - 140.0) < 0.1
              and (e[:, 2] == 5).all(), f'{e}')
        check('stalta T3 win=2: the triggers by event, five each, each at its first arrival',
              t.shape == (10, 4) and list(t[:, 0].astype(int)) == [0] * 5 + [1] * 5
              and bool((np.abs(t[:, 2] - np.r_[100.0 + 0.1 * np.arange(5), 140.0 + 0.1 * np.arange(5)])
                        < 0.1).all()), f'{t}')
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', src, out=ev)
    if p.returncode == 0:
        e = read_output(ev).reshape(-1, 3)
    check('stalta T3 win=1: a later arrival after every trigger of its event has ended declares an event',
          p.returncode == 0 and e.shape == (4, 3), p.stderr + f'{e}')

    ## T4: too few stations, then the refusals, each in one line
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=6', 'win=1', src, out=work / 'pk_t4.rsf')
    check('stalta T4 coin= over the traces is refused in one line',
          p.returncode == 1 and p.stderr == 'stalta: coin=6 is more than the 5 traces of the record\n', p.stderr)
    rec3 = rec.copy()
    rec3[3:] = rng.standard_normal((2, 8000))
    src3 = work / 'pk_t4_three.rsf'
    write_input(src3, rec3.astype('=f4'), pk_axes(8000, d1, 5, o1=90.0))
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', src3, out=work / 'pk_t4.rsf')
    check('stalta T4 three stations of coin=4 are no event, and the line says at most three',
          p.returncode == 1 and 'no event: at most 3 stations began a trigger within win=1, fewer than coin=4'
          in p.stderr and not (work / 'pk_t4.rsf').exists(), p.stderr)
    bad = rec.copy()
    bad[2, 500] = np.nan
    srcn = work / 'pk_t4_nan.rsf'
    write_input(srcn, bad.astype('=f4'), pk_axes(8000, d1, 5, o1=90.0))
    p = run(build, 'stalta', srcn, out=work / 'pk_t4.rsf')
    check('stalta T4 a nan is refused with its trace and time',
          p.returncode == 1 and p.stderr == 'stalta: trace 2 holds a sample that is nan or inf, at time 95\n',
          p.stderr)
    p = run(build, 'stalta', 'on=2', 'off=3', src, out=work / 'pk_t4.rsf')
    check('stalta T4 off= above on= is refused',
          p.returncode == 1 and p.stderr == 'stalta: off=3 must be positive and at most on=2\n', p.stderr)

    ## T5: a gap, a run of sta= or more of exact zeros, then noise alone:
    ## the averages start again after it and no trigger begins within
    ## lta= of it, so noise declares no event; an onset later than lta=
    ## after the gap is found; a run of zeros shorter than sta= is no gap
    rng5 = np.random.default_rng(55)
    for tag, lo, hi in (('at the start', 0, 3000), ('inside the record', 2000, 3000)):
        rec5 = rng5.standard_normal((6, 8000))
        rec5[:, lo:hi] = 0.0
        src5 = work / 'pk_t5.rsf'
        write_input(src5, rec5.astype('=f4'), pk_axes(8000, d1, 6))
        ratio = work / 'pk_t5_ratio.rsf'
        p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', f'ratioout={ratio}', src5,
                out=work / 'pk_t5_ev.rsf')
        check(f'stalta T5 noise after a gap {tag} declares no event',
              p.returncode == 1 and 'stalta: no event' in p.stderr, p.stderr)
        got = read_output(ratio).astype('=f8')
        ref = np.stack([pk_ratio_ref(rec5[s].astype('=f4'), 20, 400) for s in range(6)])
        check(f'stalta T5 the ratio over a gap {tag} starts again after it, as the plain loop',
              np.allclose(got, ref, rtol=1e-6, atol=1e-6), f'max diff {np.abs(got - ref).max()}')
    ons5 = 40.0 + 0.1 * np.arange(6)
    rec5 = pk_record(rng5, ons5, 20.0, 8000, d1)
    rec5[:, :3000] = 0.0
    rec5[2, 5000:5010] = 0.0
    write_input(src5, rec5.astype('=f4'), pk_axes(8000, d1, 6))
    trig5 = work / 'pk_t5_trig.rsf'
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', f'trigout={trig5}', f'ratioout={ratio}',
            src5, out=work / 'pk_t5_ev.rsf')
    if p.returncode == 0:
        e5, t5 = read_output(work / 'pk_t5_ev.rsf').reshape(-1, 3), read_output(trig5).reshape(-1, 4)
    check('stalta T5 onsets 10 s after a gap are one event of six, each trigger within 0.05 s after its onset',
          p.returncode == 0 and e5.shape == (1, 3) and e5[0, 2] == 6
          and bool((np.abs(t5[:, 2] - ons5[t5[:, 1].astype(int)] - 0.025) <= 0.025).all()), p.stderr)
    got = read_output(ratio).astype('=f8')
    ref = pk_ratio_ref(rec5[2].astype('=f4'), 20, 400)
    check('stalta T5 ten exact zeros, shorter than sta=, are no gap: the ratio runs through them',
          np.allclose(got[2], ref, rtol=1e-6, atol=1e-6), f'max diff {np.abs(got[2] - ref).max()}')

    ## T6: a trigger exactly win= after the first is within it, counted in
    ## whole samples, whatever the rounding of their times; one sample
    ## more is outside
    base = np.tile([1.0, -1.0], 50)
    miss = []
    for a6 in range(20, 30):
        for k6 in (1, 2, 3):
            for extra, want in ((0, 0), (1, 1)):
                x6 = np.stack([base, base])
                x6[0, a6], x6[1, a6 + k6 + extra] = 10.0, 10.0
                src6 = work / 'pk_t6.rsf'
                write_input(src6, x6.astype('=f4'), pk_axes(100, 0.1, 2))
                p = run(build, 'stalta', 'sta=0.1', 'lta=2', 'coin=2', f'win={0.1 * k6:.1f}', src6,
                        out=work / 'pk_t6_ev.rsf')
                if p.returncode != want:
                    miss.append((a6, k6, extra, p.returncode))
    check('stalta T6 two triggers k samples apart are one event for win=k d1 and none one sample further, '
          'k = 1, 2, 3, from ten first samples', not miss, f'{miss}')

    ## T7 (the review of 2026-12-13): stations 1 to 4 record events at 20
    ## and 23 s; station 0 has no earthquake, only a noise burst from
    ## 20.3 s that grows until 60 s, within win= of the first. the window
    ## ends where fewer than coin= of its stations remain triggered, the
    ## coin-th latest end of their triggers, and the burst's trigger is
    ## cut there, so the later event is declared; each trace alone with
    ## coin=1 gives the triggers uncut
    rng7 = np.random.default_rng(5)
    t7   = d1 * np.arange(8000)
    arr7 = lambda t0: 15.0 * np.sin(2 * np.pi * 8 * np.clip(t7 - t0, 0, None)) \
        * np.exp(-np.clip(t7 - t0, 0, None) / 0.6) * (t7 >= t0)
    rng7.standard_normal((5, 8000))
    rec7 = rng7.standard_normal((5, 8000))
    for s in range(1, 5):
        rec7[s] += arr7(20.0 + 0.1 * s) + arr7(23.0 + 0.1 * s)
    g7 = (t7 >= 20.3) & (t7 < 60.0)
    rec7[0, g7] += 10.0 * rng7.standard_normal(g7.sum()) * np.exp((t7[g7] - 20.3) / 4.0)
    rec7 = rec7.astype('=f4')
    src7, ev7, trig7 = work / 'pk_t7.rsf', work / 'pk_t7_ev.rsf', work / 'pk_t7_trig.rsf'
    write_input(src7, rec7, pk_axes(8000, d1, 5))
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', f'trigout={trig7}', src7, out=ev7)
    uncut = {}
    for s in range(5):
        one = work / 'pk_t7_one.rsf'
        write_input(one, rec7[s:s + 1], pk_axes(8000, d1, 1))
        q = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=1', 'win=0', f'trigout={work / "pk_t7_onet.rsf"}', one,
                out=work / 'pk_t7_onee.rsf')
        if q.returncode == 0:
            for row in read_output(work / 'pk_t7_onet.rsf').reshape(-1, 4):
                uncut[(s, row[2])] = row[3]
    e7 = read_output(ev7).reshape(-1, 3) if p.returncode == 0 else np.zeros((0, 3))
    tt = read_output(trig7).reshape(-1, 4) if p.returncode == 0 else np.zeros((0, 4))
    check('stalta T7 a long trigger at one station hides no later event: two events, of five and four stations',
          p.returncode == 0 and e7.shape == (2, 3) and list(e7[:, 2]) == [5.0, 4.0]
          and abs(e7[0, 0] - 20.1) < 0.1 and abs(e7[1, 0] - 23.1) < 0.1
          and sorted(tt[tt[:, 0] == 1, 1].astype(int)) == [1, 2, 3, 4], p.stderr + f'{e7}')
    if e7.shape == (2, 3):
        mine = tt[tt[:, 0] == 0]
        offs = [uncut.get((int(r[1]), r[2]), np.nan) for r in mine]
        want = max(mine[:, 2].max(), sorted(offs)[-4])
        check('stalta T7 the window ends at the fourth latest end of its triggers, and each trigger that outlasts '
              'it, the burst\'s among them, is cut there',
              e7[0, 1] == want and list(mine[:, 3]) == [min(o, want) for o in offs]
              and uncut.get((0, mine[mine[:, 1] == 0][0, 2]), 0.0) > want + 4.0, f'{mine} {offs} {want}')

    ## T8: a record that binds epoch1 gives tables that carry it as
    ## record_epoch1, a key bound to no axis; one without gives none
    epoch = '2026-12-13T06:00:00.123456789Z'
    src8  = work / 'pk_t8.rsf'
    with rsf.create(src8, axes=pk_axes(8000, d1, 5), data_format='native_float', keys={'epoch1': epoch}) as w:
        w.array[:] = rec7
    ev8, trig8 = work / 'pk_t8_ev.rsf', work / 'pk_t8_trig.rsf'
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1', f'trigout={trig8}', src8, out=ev8)
    keys = [rsf.RsfFile(f).header.get('record_epoch1') for f in (ev8, trig8)] if p.returncode == 0 else []
    same = p.returncode == 0 and np.array_equal(read_output(ev8), read_output(ev7)) \
        and np.array_equal(read_output(trig8), read_output(trig7))
    check('stalta T8 the events and trigout= carry the record\'s epoch1 as record_epoch1, the same rows',
          keys == [epoch, epoch] and same, p.stderr + f'{keys}')
    check('stalta T8 a record without epoch1 gives tables without the key',
          all('record_epoch1' not in rsf.RsfFile(f).header for f in (ev7, trig7)), '')

    ## T9 (the review of 2026-12-13): an lta= shorter than the record that
    ## rounds to its length is refused with a sentence about lta=, not as
    ## a ratio that reached on= nowhere; one station is "1 station"
    x9 = np.stack([base, base])
    x9[0, 50] = 10.0
    src9 = work / 'pk_t9.rsf'
    write_input(src9, x9.astype('=f4'), pk_axes(100, 0.1, 2))
    p = run(build, 'stalta', 'sta=0.1', 'lta=9.97', 'coin=1', src9, out=work / 'pk_t9_ev.rsf')
    check('stalta T9 an lta= that rounds to the record length is refused, the sentence about lta=',
          p.returncode == 1 and p.stderr == 'stalta: lta=9.97 rounds to 100 samples of 0.1, the whole record, '
          'and no trigger begins within lta= of the start of a trace\n', p.stderr)
    p = run(build, 'stalta', 'sta=0.1', 'lta=2', 'coin=2', 'win=0.3', src9, out=work / 'pk_t9_ev.rsf')
    check('stalta T9 one station that began a trigger reads "1 station"',
          p.returncode == 1 and 'no event: at most 1 station began a trigger within win=0.3, fewer than coin=2\n'
          in p.stderr, p.stderr)
    p = run(build, 'stalta', 'sta=0.1', 'lta=2', 'coin=1', 'win=0.3', src9, out=work / 'pk_t9_ev.rsf')
    check('stalta T9 coin=1 reads "1 station or more"',
          p.returncode == 0 and '1 event of 1 station or more within win=0.3' in p.stderr, p.stderr)


def test_pickphase(build, work):
    rng = np.random.default_rng(20261214)
    d1, n1 = 0.01, 6000
    ons = 30.0 + np.array([0.0, 0.13, 0.27, 0.41, 0.52, 0.66, 0.74, 0.9])

    ## A1: each pick is the least of the AIC of its window, each variance
    ## taken directly; A2: the picks against the onsets by snr, within
    ## tol[snr] samples, every station picked at 8 and 20, six of eight
    ## at least at 5 (sect. 6)
    tol  = {20.0: 2, 8.0: 4, 5.0: 10}
    need = {20.0: 8, 8.0: 8, 5.0: 6}
    for snr in (20.0, 8.0, 5.0):
        rec = pk_record(rng, ons, snr, n1, d1)
        src = work / f'pk_a_{int(snr)}.rsf'
        write_input(src, rec.astype('=f4'), pk_axes(n1, d1, len(ons)))
        trig, picks, evo = (work / f'pk_a_{int(snr)}_{n}.rsf' for n in ('trig', 'picks', 'ev'))
        p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1.2', f'trigout={trig}', src,
                out=work / 'pk_a_events.rsf')
        q = run(build, 'pickphase', f'trig={trig}', 'before=0.5', 'after=0.3', f'eventsout={evo}', src, out=picks)
        check(f'pickphase A1 snr {snr:g} runs', p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
        if p.returncode or q.returncode:
            continue
        t  = read_output(trig).reshape(-1, 4)
        pk = read_output(picks).reshape(-1, 5).astype('=f8')
        eo = read_output(evo).reshape(-1, 3)
        x  = rec.astype('=f4').astype('=f8')
        ok, worst = True, 0.0
        for row in pk:
            s   = int(row[1])
            on  = t[t[:, 1] == s][0, 2]
            ion = int(round(on / d1))
            i0, i1 = max(0, ion - 50), min(n1 - 1, ion + 30)
            aic = pk_aic_ref(x[s, i0:i1 + 1])
            k   = int(round((row[3] + eo[0, 1]) / d1)) - i0
            low = min(aic.values())
            ok  = ok and k in aic and aic[k] - low <= 1e-9 * abs(low)
            worst = max(worst, abs(row[3] + eo[0, 1] - ons[s]) / d1)
        check(f'pickphase A1 snr {snr:g} each pick is the least AIC of its window, taken directly', ok,
              f'{pk}')
        check(f'pickphase A2 snr {snr:g} {need[snr]} stations picked or more, within {tol[snr]} samples of '
              f'their onsets', len(pk) >= need[snr] and worst <= tol[snr] + 1e-6,
              f'worst {worst} samples, {len(pk)} picks')
        check(f'pickphase A2 snr {snr:g} the picks table: P, unc= 0.05, the time after the start',
              (pk[:, 0] == 0).all() and (pk[:, 2] == 0).all() and np.allclose(pk[:, 4], 0.05)
              and out_format(picks) == 'native_float' and eo[0, 1] == t[:, 2].min(), f'{pk} {eo}')

    ## A3: an event with three triggers is left out, the rest numbered again
    ## from 0, and eventsout= names each by stalta's index
    rec = pk_record(rng, [(10.0, 30.0, 50.0)] * 4, 20.0, n1, d1)
    src = work / 'pk_a3.rsf'
    write_input(src, rec.astype('=f4'), pk_axes(n1, d1, 4))
    rows = [(e, s, 10.0 + 20.0 * e + 0.05, 10.0 + 20.0 * e + 1.0) for e in range(3) for s in range(4)
            if not (e == 1 and s == 3)]
    trig = work / 'pk_a3_trig.rsf'
    write_double(trig, np.array(rows, '=f8'), [rsf.Axis(4, 1.0, 0.0, None, None),
                                               rsf.Axis(len(rows), 1.0, 0.0, None, None)])
    picks, evo = work / 'pk_a3_picks.rsf', work / 'pk_a3_ev.rsf'
    p = run(build, 'pickphase', f'trig={trig}', 'before=0.5', 'after=0.3', f'eventsout={evo}', src, out=picks)
    check('pickphase A3 runs, and says one event is left out',
          p.returncode == 0 and '1 event with fewer than four picks at three stations left out' in p.stderr, p.stderr)
    if p.returncode == 0:
        pk = read_output(picks).reshape(-1, 5)
        eo = read_output(evo).reshape(-1, 3)
        check('pickphase A3 the events 0 and 2 written as 0 and 1, eight picks',
              pk.shape == (8, 5) and list(pk[:, 0].astype(int)) == [0] * 4 + [1] * 4
              and eo.shape == (2, 3) and list(eo[:, 0]) == [0.0, 2.0] and list(eo[:, 2]) == [4.0, 4.0]
              and np.allclose(eo[:, 1], [10.05, 50.05]), f'{pk} {eo}')
        check('pickphase A3 each time after its event\'s start, within a sample of the onset',
              bool(np.abs(pk[:, 3] + 0.05).max() <= 0.0101), f'{pk[:, 3]}')

    ## A4: a double record gives double picks, the same samples
    srcd = work / 'pk_a4.rsf'
    write_double(srcd, rec.astype('=f4').astype('=f8'), pk_axes(n1, d1, 4))
    pd = work / 'pk_a4_picks.rsf'
    p = run(build, 'pickphase', f'trig={trig}', 'before=0.5', 'after=0.3', srcd, out=pd)
    check('pickphase A4 a double record gives double picks equal to the float run\'s',
          p.returncode == 0 and out_format(pd) == 'native_double'
          and np.allclose(read_output(pd).reshape(-1, 5), read_output(picks).reshape(-1, 5), atol=1e-6),
          p.stderr)

    ## A5: the refusals, each in one line
    bad = work / 'pk_a5_bad.rsf'
    write_double(bad, np.array([[0, 7, 10.0, 11.0]] * 4, '=f8'),
                 [rsf.Axis(4, 1.0, 0.0, None, None), rsf.Axis(4, 1.0, 0.0, None, None)])
    p = run(build, 'pickphase', f'trig={bad}', src, out=work / 'pk_a5.rsf')
    check('pickphase A5 a station beyond the traces is refused, named',
          p.returncode == 1 and p.stderr == 'pickphase: trig= row 0 names station 7, not a trace of the 4 '
          'of the record\n', p.stderr)
    p = run(build, 'pickphase', f'trig={src}', src, out=work / 'pk_a5.rsf')
    check('pickphase A5 a table that is not n1 = 4 is refused',
          p.returncode == 1 and p.stderr.startswith('pickphase: trig= must be n1 = 4'), p.stderr)
    p = run(build, 'pickphase', f'trig={trig}', 'before=0.02', src, out=work / 'pk_a5.rsf')
    check('pickphase A5 a before= under three samples is refused',
          p.returncode == 1 and 'must each span three samples' in p.stderr, p.stderr)

    ## A6: a record that binds epoch1 gives picks and eventsout= that
    ## carry it as record_epoch1, the picks' times relative as before:
    ## the absolute time of a pick is it plus its event's start plus its
    ## time, within a sample of its onset's
    epoch = '2026-12-13T06:00:00.123456789Z'
    rec   = pk_record(rng, ons[:4], 20.0, n1, d1)
    src6  = work / 'pk_a6.rsf'
    with rsf.create(src6, axes=pk_axes(n1, d1, 4), data_format='native_float', keys={'epoch1': epoch}) as w:
        w.array[:] = rec.astype('=f4')
    trig6, picks6, evo6 = (work / f'pk_a6_{n}.rsf' for n in ('trig', 'picks', 'ev'))
    p = run(build, 'stalta', 'sta=0.2', 'lta=4', 'coin=4', 'win=1.2', f'trigout={trig6}', src6,
            out=work / 'pk_a6_events.rsf')
    q = run(build, 'pickphase', f'trig={trig6}', 'before=0.5', 'after=0.3', f'eventsout={evo6}', src6, out=picks6)
    ok = p.returncode == 0 and q.returncode == 0
    if ok:
        pf, ef = rsf.RsfFile(picks6), rsf.RsfFile(evo6)
        pk, eo = read_output(picks6).reshape(-1, 5).astype('=f8'), read_output(evo6).reshape(-1, 3)
        e0  = np.datetime64(epoch[:-1], 'ns')
        got = e0 + ((eo[pk[:, 0].astype(int), 1] + pk[:, 3]) * 1e9).round().astype('timedelta64[ns]')
        off = (got - (e0 + (ons[pk[:, 1].astype(int)] * 1e9).round().astype('timedelta64[ns]'))) \
            / np.timedelta64(1, 's')
    check('pickphase A6 the picks and eventsout= carry the record\'s epoch1 as record_epoch1, and the '
          'absolute times they give are within two samples of the onsets\'',
          ok and pf.header.get('record_epoch1') == epoch and ef.header.get('record_epoch1') == epoch
          and len(pk) == 4 and bool(np.abs(off).max() <= 2 * d1 + 1e-9), p.stderr + q.stderr)
    check('pickphase A6 a record without epoch1 gives picks without the key',
          'record_epoch1' not in rsf.RsfFile(picks).header, '')


def test_pickphase_hypoloc(build, work):
    '''E1: the chain end to end. Three events at known places and origin
    times under the eight stations of eq_located_setup (3000 m/s), each
    station's record the noise and the onsets the straight rays give,
    at 250 samples a second; stalta, pickphase, a start at the first
    station picked, and hypoloc in the fields of ttfield.'''
    cube, zax, ttp, p = eq_located_setup(build, work)
    check('pickphase E1 the fields run', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    stations = np.array([(150, 150, 0), (1850, 150, 0), (150, 1850, 0), (1850, 1850, 0),
                         (1000, 100, 0), (100, 1000, 0), (1900, 1000, 0), (1000, 1900, 0)], float)
    events   = np.array([(1000.0, 1000.0, 600.0), (700.0, 1300.0, 900.0), (1300.0, 800.0, 400.0)])
    origin   = np.array([10.0, 25.0, 40.0])
    d1, n1   = 0.004, 13750
    rng      = np.random.default_rng(20261215)
    arr      = origin[None, :] + np.linalg.norm(stations[:, None, :] - events[None, :, :], axis=2) / 3000.0
    rec      = pk_record(rng, list(arr), 20.0, n1, d1, freq=15.0, tdec=0.1)
    src      = work / 'pk_e1.rsf'
    write_input(src, rec.astype('=f4'), pk_axes(n1, d1, 8))
    trig, picks, evo, hypo, out = (work / f'pk_e1_{n}.rsf' for n in ('trig', 'picks', 'ev', 'start', 'loc'))
    p = run(build, 'stalta', 'sta=0.05', 'lta=2', 'coin=4', 'win=1', f'trigout={trig}', src,
            out=work / 'pk_e1_events.rsf')
    q = run(build, 'pickphase', f'trig={trig}', 'before=0.3', 'after=0.15', f'eventsout={evo}', src, out=picks)
    check('pickphase E1 stalta and pickphase run', p.returncode == 0 and q.returncode == 0, p.stderr + q.stderr)
    if p.returncode or q.returncode:
        return
    pk = read_output(picks).reshape(-1, 5).astype('=f8')
    eo = read_output(evo).reshape(-1, 3)
    check('pickphase E1 three events, every station picked', eo.shape == (3, 3) and len(pk) == 24, f'{eo}')
    if eo.shape != (3, 3):
        return
    absd = pk[:, 3] + eo[pk[:, 0].astype(int), 1]
    perr = absd - arr[pk[:, 1].astype(int), pk[:, 0].astype(int)]
    check('pickphase E1 every pick within two samples (8 ms) of its arrival', bool(np.abs(perr).max() <= 0.0081),
          f'{perr}')
    ## the start: the first station picked, at 500 m; the exact arrivals
    ## from the same starts are the reference run, the error of the fields
    start = []
    for e in range(3):
        rows = pk[pk[:, 0] == e]
        s    = int(rows[np.argmin(rows[:, 3]), 1])
        start.append((stations[s, 0], stations[s, 1], 500.0))
    hyp   = eq_table(work, 'pk_start', start)
    exact = eq_table(work, 'pk_exact', [(e, s, 0, arr[s, e] - eo[e, 1], 0.05) for e in range(3) for s in range(8)])
    p = run(build, 'hypoloc', f'ttp={ttp}', f'ground={cube}', f'hypo={hyp}', picks, out=out)
    q = run(build, 'hypoloc', f'ttp={ttp}', f'ground={cube}', f'hypo={hyp}', exact, out=work / 'pk_e1_exact.rsf')
    check('pickphase E1 hypoloc locates the picks and the exact arrivals', p.returncode == 0 and q.returncode == 0,
          p.stderr + q.stderr)
    if p.returncode == 0 and q.returncode == 0:
        h    = read_output(out).reshape(3, 13).astype('=f8')
        h0   = read_output(work / 'pk_e1_exact.rsf').reshape(3, 13).astype('=f8')
        lerr = np.linalg.norm(h[:, :3] - events, axis=1)
        l0   = np.linalg.norm(h0[:, :3] - events, axis=1)
        oerr = eo[:, 1] + h[:, 3] - origin
        o0   = eo[:, 1] + h0[:, 3] - origin
        print(f'pickphase E1: location errors {np.round(lerr, 1)} m from the picks, {np.round(l0, 1)} m from '
              f'the exact arrivals; origin errors {np.round(1e3 * oerr, 1)} ms and {np.round(1e3 * o0, 1)} ms; '
              f'picks within {1e3 * np.abs(perr).max():.1f} ms', file=sys.stderr)
        check('pickphase E1 the exact arrivals locate every event within 10 m and 3 ms, the fields\' error',
              bool(l0.max() < 10.0 and np.abs(o0).max() < 0.003), f'{l0} {o0}')
        check('pickphase E1 the picks locate every event within 60 m, converged, the origin within 15 ms',
              bool(lerr.max() < 60.0 and (h[:, 8] == 1).all() and np.abs(oerr).max() < 0.015),
              f'{lerr} {h[:, 8]} {oerr}')

def select(only):
    '''
    Keep the test functions --only names and make the rest do nothing,
    so the calls of main() stay one line each. A name picks test_<name>
    and every test_<name>_<more>: `srclocate` picks its test, `srcloc`
    the source locator's other twelve.

    Args:
        only (list): the names given

    Returns:
        (list): the names that pick no function, refused by the caller
    '''
    known = [n[5:] for n, f in globals().items()
             if n.startswith('test_') and callable(f)]
    hit   = lambda o, n: n == o or n.startswith(o + '_')
    bad   = [o for o in only if not any(hit(o, n) for n in known)]
    for n in known:
        f = globals()['test_' + n]
        if any(hit(o, n) for o in only):
            def run(build, work, f=f):
                ran.append(f.__name__)
                return f(build, work)
            globals()['test_' + n] = run
        else:
            globals()['test_' + n] = lambda build, work: None
    return bad


ran = []


def self_test(build):
    '''--only on a name that has functions runs them alone and says how
    many; on a name that has none it is refused (issue 309).'''
    me   = [sys.executable, '-B', __file__, '--build', str(build), '--only']
    good = subprocess.run(me + ['spike'], capture_output=True, text=True)
    bad  = subprocess.run(me + ['nosuchtool'], capture_output=True, text=True)
    cases = [
        ('--only spike runs test_spike alone',
         good.returncode == 0
         and 'ran 1 test function for --only spike: test_spike\n' in good.stderr),
        ('--only nosuchtool is refused, naming it',
         bad.returncode == 2 and "no test function for 'nosuchtool'" in bad.stderr),
    ]
    for name, ok in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}', file=sys.stderr)
    return 0 if all(ok for _, ok in cases) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--only', nargs='+', metavar='NAME',
                    help='run only test_NAME and test_NAME_* (a tool\'s name, '
                         'or a test function\'s without test_)')
    ap.add_argument('--self-test', action='store_true',
                    help='check --only itself, with one name that has a '
                         'function and one that has none')
    args = ap.parse_args()

    build = Path(args.build)
    if not (build / 'gb').exists():
        print(f'test_reference: no gb under {build}; build first',
              file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(build)
    if args.only:
        bad = select(args.only)
        if bad:
            for o in bad:
                print(f"test_reference: no test function for '{o}' "
                      f'(test_{o} or test_{o}_*)', file=sys.stderr)
            return 2

    ## the headers the datapath's binaries belong to: removed at exit,
    ## or kept and named with it when a check failed (#207)
    with contextlib.nullcontext(tempfile.mkdtemp(prefix='gb-reference-')) as tmp:
        atexit.register(tidy, tmp)
        work = Path(tmp)
        test_spike(build, work)
        test_window(build, work)
        test_window_numbers(build, work)
        test_segment(build, work)
        test_smooth(build, work)
        test_in_keys(build, work)
        test_attr(build, work)
        test_report_output(build, work)
        test_cat(build, work)
        test_transp(build, work)
        test_pad(build, work)
        test_reverse(build, work)
        test_derived_origins(build, work)
        test_put(build, work)
        test_scale(build, work)
        test_add(build, work)
        test_cat_named_input(build, work)
        test_add_named_input(build, work)
        test_interleave_named_input(build, work)
        test_named_input_output(build, work)
        test_same_file_python(build, work)
        test_same_file_param(build, work)
        test_same_file_side(build, work)
        test_file_key(build, work)
        test_file_key_tools(build, work)
        test_named_output_extra(build, work)
        test_math(build, work)
        test_dd_complex(build, work)
        test_stack(build, work)
        test_structure2(build, work)
        test_noise(build, work)
        test_headermath(build, work)
        test_fft1(build, work)
        test_fft3(build, work)
        test_taper(build, work)
        test_agc(build, work)
        test_gain(build, work)
        test_clip(build, work)
        test_threshold(build, work)
        test_cut(build, work)
        test_mask(build, work)
        test_mutter(build, work)
        test_resamp(build, work)
        test_stretch(build, work)
        test_wavelet(build, work)
        test_convolve(build, work)
        test_correlate(build, work)
        test_histogram(build, work)
        test_quantile(build, work)
        test_bandpass(build, work)
        test_filter(build, work)
        test_envelope(build, work)
        test_deco(build, work)
        test_nmo(build, work)
        test_inmo(build, work)
        test_inmo_blocks(build, work)
        test_velan(build, work)
        test_dix(build, work)
        test_slant(build, work)
        test_trace_axis(build, work)
        test_pwd(build, work)
        test_dip(build, work)
        test_pwsmooth(build, work)
        test_eventmask(build, work)
        test_winselect(build, work)
        test_deburst(build, work)
        test_psd(build, work)
        test_dispersion(build, work)
        test_dispersion_side(build, work)
        test_dispersion_axis2(build, work)
        test_beamsteer(build, work)
        test_pickdisp(build, work)
        test_pickdisp_kernel(build, work)
        test_raytomo(build, work)
        test_raytomo_pool(build, work)
        test_pairasym(build, work)
        test_srclocate(build, work)
        test_backproject(build, work)
        test_srcloc_scale(build, work)
        test_srcloc_unreadable(build, work)
        test_srcloc_band(build, work)
        test_srcloc_summary(build, work)
        test_srcloc_recs_shape(build, work)
        test_srcloc_nonfinite_recs(build, work)
        test_srcloc_real_data(build, work)
        test_srcloc_finite_params(build, work)
        test_srcloc_seed(build, work)
        test_srcloc_table_checks(build, work)
        test_srcloc_vels_key(build, work)
        test_srcloc_stdin_relative(build, work)
        test_ftan(build, work)
        test_eikonal(build, work)
        test_pickheatmap(build, work)
        test_pickpanel_ridge(build, work)
        test_pickpanel_refout(build, work)
        test_pickpanel_nfac(build, work)
        test_zerocross(build, work)
        test_noisesrc(build, work)
        test_membrane(build, work)
        test_noisecorr(build, work)
        test_velbody(build, work)
        test_elevslice(build, work)
        test_recovery(build, work)
        test_rayleigh(build, work)
        test_jointvs(build, work)
        test_vsgate(build, work)
        test_volgrid(build, work)
        test_datavec(build, work)
        test_refrhead(build, work)
        test_detrend(build, work)
        test_threads(build, work)
        test_offgather(build, work)
        test_offgather_hand(build, work)
        test_ttfield(build, work)
        test_hypoloc(build, work)
        test_ddreloc(build, work)
        test_ddreloc_clusters(build, work)
        test_locboot(build, work)
        test_locpairs(build, work)
        test_stalta(build, work)
        test_pickphase(build, work)
        test_pickphase_hypoloc(build, work)
        test_pipeline(build, work)

    if args.only:
        print(f'test_reference: ran {len(ran)} test function{"s" * (len(ran) != 1)} '
              f'for --only {" ".join(args.only)}: {", ".join(ran)}', file=sys.stderr)
    print(f'test_reference: {checks} checks, {fails} failed, '
          f'{skips} skipped', file=sys.stderr)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
