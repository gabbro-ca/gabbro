# !/usr/bin/env python3 fixture F22, raytomo's ray operator and hitsout contract: a station on a cell boundary, a ray along a grid line, the corner-to-corner diagonal (lengths from plane geometry), a zero-length ray, stations on the outer boundary, and hitsout counting only the pairs picked at that frequency.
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
# Provenance: original work.

#!/usr/bin/env python3
## fixture F22, raytomo's ray operator and hitsout contract: a station
## on a cell boundary, a ray along a grid line, the corner-to-corner
## diagonal (lengths from plane geometry), a zero-length ray, stations
## on the outer boundary, and hitsout counting only the pairs picked at
## that frequency. exits 0 when all hold.
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import warnings

import numpy as np

warnings.filterwarnings('ignore')
CORE_BUILD    = str(Path(__file__).resolve().parents[4] / 'build-make')
PASSIVE_BUILD = os.environ.get('GB_PASSIVE_BUILD', str(Path(__file__).resolve().parents[5] / 'gabbro-passive' / 'build'))


def parse():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build',   default=CORE_BUILD)
    ap.add_argument('--passive', default=PASSIVE_BUILD)
    return ap.parse_args()


class Gb:
    '''writes rsf inputs, runs a core or passive tool, reads outputs.'''

    def __init__(self, build, passive):
        self.build   = os.path.abspath(build)
        self.passive = os.path.abspath(passive)
        core = os.path.dirname(self.build)
        sys.path.insert(0, os.path.join(core, 'python'))
        from gabbro.io import rsf
        self.rsf = rsf
        self.work = tempfile.mkdtemp(prefix='gb-review-')
        os.chdir(self.work)

    def axis(self, n, d=1.0, o=0.0, label=None, unit=None):
        return self.rsf.Axis(n, d, o, label, unit)

    def write(self, path, arr, axes, fmt='native_float', keys=None):
        dt = {'native_float': '=f4', 'native_complex': '=c8', 'native_int': '=i4'}[fmt]
        with self.rsf.create(path, axes=axes, data_format=fmt, pack=True, keys=keys) as w:
            w.array[:] = np.asarray(arr).astype(dt)
        return path

    def run(self, tool, *args, passive=False):
        exe = [os.path.join(self.passive, 'gb' + tool)] if passive \
            else [os.path.join(self.build, 'gb'), tool]
        p = subprocess.run(exe + [str(a) for a in args] + ['pack=y'],
                           capture_output=True, text=True)
        err = '\n'.join(l for l in p.stderr.splitlines() if 'DONT WORK HERE' not in l)
        return p.returncode, err.strip()

    def read(self, path):
        f = self.rsf.RsfFile(path)
        return np.array(f.array), f


def verdict(ok, line):
    print(('PASS ' if ok else 'FAIL ') + line)
    return 0 if ok else 1


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    core = os.path.dirname(gb.build)
    sys.path.insert(0, os.path.join(core, 'python'))
    from gabbro.passive import raytomo as rt
    nx, ny, dx, dy, ox, oy = 4, 3, 100.0, 100.0, 0.0, 0.0
    bad = []
    G = rt.ray_operator(np.array([100.0]), np.array([50.0]), np.array([300.0]), np.array([50.0]), ox, oy, dx, dy, nx, ny)
    if not (list(G[1]) == [1, 2] and np.allclose(G[2], [100.0, 100.0])):
        bad.append(f'boundary start {G[1]} {G[2]}')
    G = rt.ray_operator(np.array([0.0]), np.array([0.0]), np.array([400.0]), np.array([300.0]), ox, oy, dx, dy, nx, ny)
    want = np.array([125.0, 500 / 12, 250 / 3, 250 / 3, 500 / 12, 125.0])
    if not (list(G[1]) == [0, 1, 5, 6, 10, 11] and np.allclose(G[2], want)):
        bad.append(f'diagonal {G[1]} {G[2]}')
    G = rt.ray_operator(np.array([50.0]), np.array([50.0]), np.array([50.0]), np.array([50.0]), ox, oy, dx, dy, nx, ny)
    if len(G[1]) != 0:
        bad.append(f'zero ray {G[1]} {G[2]}')
    curves = np.array([[1500.0], [1600.0], [0.0], [1550.0]])
    gb.write('cur.rsf', curves, [gb.axis(1, 1.0, 1.0, 'Frequency', 'Hz'), gb.axis(4, 1.0, 0.0, 'Pair', None)])
    geom = np.array([[0, 1, 0.0, 50, 400.0, 50], [0, 2, 50, 50, 350, 250], [1, 2, 350, 50, 350, 250], [2, 3, 50, 250, 350, 250]])
    gb.write('pairs.rsf', geom, [gb.axis(6), gb.axis(4, 1.0, 0.0, 'Pair', None)])
    rc, err = gb.run('raytomo', 'pairs=pairs.rsf', 'nx=4', 'ny=3', 'dx=100', 'dy=100', 'ox=0', 'oy=0', 'hitsout=hits.rsf', 'minrays=1', 'cur.rsf', 'map.rsf')
    hits = gb.read('hits.rsf')[0].reshape(3, 4).astype(int) if rc == 0 else None
    if rc != 0 or not np.array_equal(hits, np.array([[2, 2, 1, 1], [0, 1, 1, 0], [1, 1, 2, 2]])):
        bad.append(f'hits rc {rc} {err[:40]} {None if hits is None else hits.tolist()}')
    geom[3] = [2, 3, 50, 250, 50, 250]
    gb.write('pairs0.rsf', geom, [gb.axis(6), gb.axis(4, 1.0, 0.0, 'Pair', None)])
    rc0, err0 = gb.run('raytomo', 'pairs=pairs0.rsf', 'nx=4', 'ny=3', 'dx=100', 'dy=100', 'ox=0', 'oy=0', 'cur.rsf', 'map0.rsf')
    if rc0 == 0:
        bad.append('zero-distance pair accepted')
    ok = not bad
    return verdict(ok, f'raytomo geometry (boundary start, diagonal, zero ray, outer-boundary stations, hitsout over picked pairs only, zero-distance pair refused): faults {bad or "none"}')


if __name__ == '__main__':
    sys.exit(main())
