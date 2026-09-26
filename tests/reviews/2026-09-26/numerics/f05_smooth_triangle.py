# !/usr/bin/env python3 fixture F05, smooth: the impulse response in the interior is the analytic triangle (r - |l|)/r^2, the sum of the output equals the sum of the input for every rect (the mirrored edge folds the weight back in), a constant stays constant with rect wider than the axis, and repeat=0 is refused.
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
## fixture F05, smooth: the impulse response in the interior is the
## analytic triangle (r - |l|)/r^2, the sum of the output equals the
## sum of the input for every rect (the mirrored edge folds the weight
## back in), a constant stays constant with rect wider than the axis,
## and repeat=0 is refused. exits 0 when all hold to 1e-6.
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
    n  = 21
    x  = np.zeros(n)
    x[10] = 1.0
    gb.write('x.rsf', x[None, :], [gb.axis(n), gb.axis(1)])
    worst, mass = 0.0, 0.0
    for r in (2, 3, 5):
        gb.run('smooth', f'rect1={r}', 'x.rsf', 's.rsf')
        s = gb.read('s.rsf')[0][0]
        tri = np.array([(r - abs(i - 10)) / r ** 2 if abs(i - 10) < r else 0.0 for i in range(n)])
        worst = max(worst, float(np.abs(s - tri).max()))
        mass  = max(mass, abs(float(s.sum()) - 1.0))
    gb.run('smooth', 'rect1=40', 'x.rsf', 's.rsf')
    mass = max(mass, abs(float(gb.read('s.rsf')[0][0].sum()) - 1.0))
    gb.write('c.rsf', np.full((1, n), 2.0), [gb.axis(n), gb.axis(1)])
    gb.run('smooth', 'rect1=40', 'c.rsf', 'sc.rsf')
    const = float(np.abs(gb.read('sc.rsf')[0][0] - 2.0).max())
    rc, err = gb.run('smooth', 'rect1=3', 'repeat=0', 'x.rsf', 's.rsf')
    ok = worst < 1e-6 and mass < 1e-6 and const < 1e-6 and rc != 0
    return verdict(ok, f'smooth: interior impulse response vs analytic triangle max diff {worst:.1e}; mass conserved to {mass:.1e} (rect up to 40 on 21 samples); constant under rect1=40 kept to {const:.1e}; repeat=0 refused {rc != 0}')


if __name__ == '__main__':
    sys.exit(main())
