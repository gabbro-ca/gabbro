# !/usr/bin/env python3 fixture F09, slant: a linear event t = tau0 + p0 x of Gaussian shape maps to a point at (tau0, p0) of amplitude n2 (the stack sums the traces with no dx weight, as the description says), and the adjoint passes the dot-product test at odd sizes (Claerbout 1992, the dot-product test).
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
## fixture F09, slant: a linear event t = tau0 + p0 x of Gaussian
## shape maps to a point at (tau0, p0) of amplitude n2 (the stack sums
## the traces with no dx weight, as the description says), and the
## adjoint passes the dot-product test at odd sizes (Claerbout 1992,
## the dot-product test). exits 0 when the peak lands on the grid point
## nearest (tau0, p0) with amplitude within 1 percent of n2 and the
## dot test holds to 1e-6 at three odd shapes.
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
    n1, n2, d1, d2 = 200, 21, 0.004, 10.0
    tau0, p0 = 0.3, 0.0008
    t = d1 * np.arange(n1)
    x = d2 * np.arange(n2)
    g = np.stack([np.exp(-0.5 * ((t - tau0 - p0 * xx) / 0.02) ** 2) for xx in x])
    gb.write('line.rsf', g, [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2, d2, 0.0, 'Offset', 'm')])
    gb.run('slant', 'p0=-0.002', 'dp=0.0001', 'np=41', 'line.rsf', 'tp.rsf')
    tp, f = gb.read('tp.rsf')
    k, i  = np.unravel_index(tp.argmax(), tp.shape)
    pk    = f.axes[1].o + k * f.axes[1].d
    line_ok = abs(pk - p0) < 1e-9 and abs(i * d1 - tau0) < 1e-9 and abs(tp.max() - n2) < 0.01 * n2
    worst = 0.0
    for n1o, n2o, npp in ((7, 5, 3), (9, 4, 5), (11, 7, 4)):
        rng = np.random.default_rng(n1o)
        d = rng.standard_normal((n2o, n1o)).astype('=f4')
        m = rng.standard_normal((npp, n1o)).astype('=f4')
        gb.write('d.rsf', d, [gb.axis(n1o, 0.1, 0.0, 'Time', 's'), gb.axis(n2o, 100.0, 0.0, 'Offset', 'm')])
        gb.write('m.rsf', m, [gb.axis(n1o, 0.1, 0.0, 'Time', 's'), gb.axis(npp, 0.0005, -0.001, 'Slope', 's/m')])
        gb.run('slant', 'p0=-0.001', 'dp=0.0005', f'np={npp}', 'd.rsf', 'Ld.rsf')
        gb.run('slant', 'inv=y', 'x0=0', 'dx=100', f'nx={n2o}', 'm.rsf', 'Ltm.rsf')
        lhs = float(np.sum(gb.read('Ld.rsf')[0].astype(float) * m))
        rhs = float(np.sum(d.astype(float) * gb.read('Ltm.rsf')[0]))
        worst = max(worst, abs(lhs - rhs) / abs(lhs))
    ok = line_ok and worst < 1e-6
    return verdict(ok, f'slant line-to-point: peak at p={pk:.5f} tau={i*d1:.3f} amplitude {tp.max():.2f} (want {p0}, {tau0}, {n2}); dot test at odd sizes worst rel {worst:.1e}')


if __name__ == '__main__':
    sys.exit(main())
