#!/usr/bin/env python3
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

    python3 -B tests/tools/test_reference.py --build build-make

Comparisons follow PLAN sect. 5.5: exact where the tool moves values
without arithmetic (spike, window), rtol 1e-6 where float32
arithmetic is involved (smooth, attr).
'''
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402

checks = 0
fails  = 0


def check(name, ok, detail=''):
    global checks, fails
    checks += 1
    if not ok:
        fails += 1
        print(f'FAIL {name}\n  {detail}', file=sys.stderr)


def run(build, tool, *args, out=None):
    '''run one tool; returns the completed process.'''
    cmd = [str(Path(build) / 'gb'), tool] + [str(a) for a in args]
    if out is not None:
        cmd.append(str(out))
    env = dict(os.environ, DATAPATH='')
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def write_input(path, arr, axes):
    with rsf.create(path, axes=axes, data_format='native_float') as w:
        w.array[:] = arr


def read_output(path):
    return np.array(rsf.RsfFile(path).array)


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


## ---- transp --------------------------------------------------------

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
        env=dict(os.environ, DATAPATH=''))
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    args = ap.parse_args()

    build = Path(args.build)
    if not (build / 'gb').exists():
        print(f'test_reference: no gb under {build}; build first',
              file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        test_spike(build, work)
        test_window(build, work)
        test_smooth(build, work)
        test_attr(build, work)
        test_cat(build, work)
        test_transp(build, work)
        test_pad(build, work)
        test_reverse(build, work)
        test_put(build, work)
        test_pipeline(build, work)

    print(f'test_reference: {checks} checks, {fails} failed',
          file=sys.stderr)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
