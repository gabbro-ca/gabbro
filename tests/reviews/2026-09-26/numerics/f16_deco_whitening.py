# !/usr/bin/env python3 fixture F16, deco: spiking deconvolution of a minimum-phase wavelet convolved with white reflectivity whitens the output (Robinson and Treitel 1980): the output autocorrelation at lags 1..3 falls below 2 percent of lag 0 and the output correlates with the reflectivity above 0.99.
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
## fixture F16, deco: spiking deconvolution of a minimum-phase wavelet
## convolved with white reflectivity whitens the output (Robinson and
## Treitel 1980): the output autocorrelation at lags 1..3 falls below
## 2 percent of lag 0 and the output correlates with the reflectivity
## above 0.99. the edge cases: a zero trace stays zero, a constant
## trace and eps=0 run without a singular refusal. exits 0 when all hold.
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
    a   = parse()
    gb  = Gb(a.build, a.passive)
    rng = np.random.default_rng(3)
    refl = rng.standard_normal(400)
    wav  = np.array([1.0, -0.8, 0.3])
    x    = np.convolve(refl, wav)[:400]
    gb.write('x.rsf', x[None, :], [gb.axis(400, 0.004, 0.0, 'Time', 's'), gb.axis(1)])
    gb.run('deco', 'nf=3', 'eps=0', 'x.rsf', 'd.rsf')
    d  = gb.read('d.rsf')[0][0].astype(float)
    ac = np.correlate(d, d, 'full')[399:403] / np.dot(d, d)
    cc = float(np.corrcoef(d[5:], refl[5:])[0, 1])
    gb.write('z.rsf', np.zeros((1, 20)), [gb.axis(20, 0.004, 0.0, 'Time', 's'), gb.axis(1)])
    rc0, _ = gb.run('deco', 'nf=4', 'eps=0', 'z.rsf', 'dz.rsf')
    dz = gb.read('dz.rsf')[0][0]
    gb.write('c.rsf', np.full((1, 20), 2.0), [gb.axis(20, 0.004, 0.0, 'Time', 's'), gb.axis(1)])
    rc1, err1 = gb.run('deco', 'nf=4', 'eps=0', 'c.rsf', 'dc.rsf')
    ok = np.abs(ac[1:]).max() < 0.02 and cc > 0.99 and rc0 == 0 and np.all(dz == 0) and rc1 == 0
    return verdict(ok, f'deco spiking nf=3 eps=0 on a minimum-phase wavelet: output autocorrelation lags 1..3 {np.round(ac[1:], 4)}, reflectivity correlation {cc:.4f}; zero trace stays zero {bool(np.all(dz == 0))}; constant trace with eps=0 rc {rc1} {err1[:40]!r}')


if __name__ == '__main__':
    sys.exit(main())
