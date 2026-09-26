# !/usr/bin/env python3 fixture F12, beamsteer: a Ricker plane wave built in the time domain with arrival times t0 + p .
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
## fixture F12, beamsteer: a Ricker plane wave built in the time domain
## with arrival times t0 + p . (x_j - x_0), the physics of a wave whose
## slowness vector p points along propagation (Rost and Thomas 2002).
## the panel must peak at p with semblance one; the sign is the test.
## a dead window gives zeros. exits 0 when both hold.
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


def ricker(tt, f0=15.0):
    q = (np.pi * f0 * tt) ** 2
    return (1 - 2 * q) * np.exp(-q)


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n, d = 512, 0.004
    gx, gy = np.meshgrid(np.arange(4) * 50.0, np.arange(4) * 50.0)
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    nr = len(xy)
    pv = np.array([2.0e-3, -1.0e-3])
    tau = xy @ pv + 0.8
    tt  = np.arange(n) * d
    win = np.stack([ricker(tt - tj) for tj in tau])[None]
    ax  = [gb.axis(n, d, 0.0, 'Time', 's'), gb.axis(nr, 1.0, 0.0, 'Receiver', None), gb.axis(1)]
    gb.write('bs.rsf', win, ax)
    gb.write('recs.rsf', xy, [gb.axis(2, 1.0, 0.0, None, 'm'), gb.axis(nr, 1.0, 0.0, 'Receiver', None)])
    gb.run('beamsteer', 'recs=recs.rsf', 'pmax=4e-3', 'np=81', 'fmin=5', 'fmax=30', 'bs.rsf', 'S.rsf')
    S, f = gb.read('S.rsf')
    pg   = f.axes[0].o + f.axes[0].d * np.arange(f.axes[0].n)
    iy, ix = np.unravel_index(S[0].argmax(), S[0].shape)
    gb.write('dead.rsf', np.zeros_like(win), ax)
    gb.run('beamsteer', 'recs=recs.rsf', 'pmax=4e-3', 'np=21', 'dead.rsf', 'Sd.rsf')
    dead = float(np.abs(gb.read('Sd.rsf')[0]).max())
    ok = abs(pg[ix] - pv[0]) < 1e-9 and abs(pg[iy] - pv[1]) < 1e-9 and abs(S[0].max() - 1) < 1e-6 and dead == 0.0
    return verdict(ok, f'beamsteer on a time-domain plane wave with p=({pv[0]:.1e}, {pv[1]:.1e}) s/m: peak at ({pg[ix]:.2e}, {pg[iy]:.2e}) with semblance {S[0].max():.6f}; dead window max {dead}')


if __name__ == '__main__':
    sys.exit(main())
