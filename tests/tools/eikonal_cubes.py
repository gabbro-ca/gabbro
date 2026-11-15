#!/usr/bin/env python3
# eikonal_cubes: the eikonal tool on METHODS.md's two synthetic cubes at full size, run by hand.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
eikonal_cubes: the eikonal tool on METHODS.md's two synthetic cubes at
full size, run by hand (docs/specs/ftan-eikonal-v1.md sect. 7.1, E6).

The cubes follow the text of the maintainer's Kilauea_ambient
NEW_CODES/METHODS.md sect. 11 item 7: 400 stations uniform in a 6 km
box, a 900 m/s disk of 1 km radius at its centre in a 1000 m/s medium,
a 2 Hz carrier under a gaussian envelope of 0.5 s standard deviation,
white noise of half its amplitude, five bands from 1.2 to 2.8 Hz,
radius= and stackr= 800 m. Cube A holds the Green's functions at the
straight-ray times; cube B one source 9 km north of the box's centre,
every pair's arrival at the difference of its travel times (xcorr's
sign). Each cube is mapped with a reference of 1000 and of 1100 m/s,
cube A in virtual mode and cube B in point and virtual mode, and the
medians inside and outside the disk are printed per band. Each volume
is about 360 MB and each run about two minutes on two cores, which is
why this is not in the suite.

    python3 -B tests/tools/eikonal_cubes.py --build build-make [--work DIR]
'''
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_reference as t                                    # noqa: E402

CX, CY, RAD, V0, V1 = 3000.0, 3000.0, 1000.0, 1000.0, 900.0   # [m], [m/s]
SRC = np.array([3000.0, 12000.0])                             # [m] cube B's source


def chord(p, q):
    '''the length of segment p-q inside the disk [m].'''
    d = q - p
    L = np.hypot(*d)
    if L == 0:
        return 0.0
    u = d / L
    w = p - np.array([CX, CY])
    b = w @ u
    disc = b * b - (w @ w - RAD * RAD)
    if disc <= 0:
        return 0.0
    lo = max(-b - np.sqrt(disc), 0.0)
    hi = min(-b + np.sqrt(disc), L)
    return max(hi - lo, 0.0)


def ttime(p, q):
    '''the straight-ray travel time from p to q [s].'''
    return np.hypot(*(q - p)) / V0 + chord(p, q) * (1.0 / V1 - 1.0 / V0)


def cube(which, xy, lag, rng):
    '''cube A or B as [master, receiver, lag], float32.'''
    n, n1 = len(xy), len(lag)
    vol = np.zeros((n, n, n1), dtype='=f4')
    if which == 'A':
        for m in range(n):
            for r in range(m + 1, n):
                tt = ttime(xy[m], xy[r])
                tr = t.ek_wavelet(lag, tt, 2.0, 0.5) + t.ek_wavelet(lag, -tt, 2.0, 0.5) + \
                    0.5 * rng.standard_normal(n1)
                vol[m, r], vol[r, m] = tr, tr[::-1]
    else:
        ts = np.array([ttime(SRC, p) for p in xy])
        for m in range(n):
            for r in range(n):
                if r != m:
                    vol[m, r] = t.ek_wavelet(lag, ts[m] - ts[r], 2.0, 0.5) + \
                        0.5 * rng.standard_normal(n1)
    return vol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--work', default=None, help='where the volumes go (default: a temporary directory)')
    args = ap.parse_args()
    build = Path(args.build).resolve()
    work  = Path(args.work or tempfile.mkdtemp(prefix='gb-eikonal-cubes-'))
    work.mkdir(parents=True, exist_ok=True)

    ## each cube from a fresh generator, the stations drawn first, so both
    ## cubes share the stations and the run of sect. 7.1 is repeated exactly
    xy  = np.random.default_rng(2026).uniform(0.0, 6000.0, (400, 2))
    o1, dt, n1 = -14.0, 0.05, 561
    lag = o1 + dt * np.arange(n1)
    rp  = t.sl_recs(work, 'cubes', xy)
    base = ['fmin=1.2', 'fmax=2.8', 'nf=5', 'vmin=700', 'vmax=2500', 'radius=800',
            'stackr=800', 'nx=12', 'ny=12', 'dx=500', 'dy=500', 'ox=0', 'oy=0']
    cc  = (np.arange(12) + 0.5) * 500.0
    X, Y = np.meshgrid(cc, cc)
    inside  = np.hypot(X - CX, Y - CY) < RAD
    outside = np.hypot(X - CX, Y - CY) > RAD + 500.0
    for which in ('A', 'B'):
        rng = np.random.default_rng(2026)
        rng.uniform(0.0, 6000.0, (400, 2))
        vp = t.sl_volume(work, which, cube(which, xy, lag, rng), o1, dt)
        models = [('virtual', [])] if which == 'A' else \
            [('point', ['srcmode=point', 'xsrc=3000', 'ysrc=12000']), ('virtual', [])]
        for name, extra in models:
            maps = {}
            for cref in (1000.0, 1100.0):
                cp  = t.ft_curve(work, f'cubes{int(cref)}', [0.5, 4.0], [cref, cref])
                out = work / f'{which}_{name}_{int(cref)}.rsf'
                t0  = time.time()
                p   = subprocess.run([str(build / 'gb'), 'eikonal', f'recs={rp}', f'ref={cp}',
                                      *base, *extra, str(vp), str(out)],
                                     capture_output=True, text=True,
                                     env=dict(os.environ, GB_DATAPATH=t.GB_DATAPATH_DIR))
                if p.returncode != 0:
                    print(p.stderr, file=sys.stderr)
                    return 1
                print(f'cube {which} {name}, reference {cref:g} m/s: {time.time() - t0:.0f} s',
                      flush=True)
                maps[cref] = t.read_output(out).reshape(5, 12, 12)
            for k in range(5):
                a, b = maps[1000.0][k], maps[1100.0][k]
                ok   = (a > 0) & (b > 0)
                din, dout = a[inside & (a > 0)], a[outside & (a > 0)]
                print(f'  {1.2 + 0.4 * k:.1f} Hz: disk {np.median(din):6.1f} m/s, outside '
                      f'{np.median(dout):6.1f} m/s, the 1100 m/s reference moves the map by '
                      f'{100 * np.median(b[ok] / a[ok] - 1):+.1f} percent', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
