# !/usr/bin/env python3 fixture F21, resamp and stretch: resamp upsampling against numpy.interp on the grid its header declares (o1, d1, n1 all read back), a grid outside the input refused; stretch forward carries data linear in t exactly (linear interpolation in t is exact on a line) and the inverse restores the recorded axis as typed with no stretch_ key left.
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
## fixture F21, resamp and stretch: resamp upsampling against
## numpy.interp on the grid its header declares (o1, d1, n1 all read
## back), a grid outside the input refused; stretch forward carries
## data linear in t exactly (linear interpolation in t is exact on a
## line) and the inverse restores the recorded axis as typed with no
## stretch_ key left. exits 0 when all hold.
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
    x  = np.arange(8, dtype=float)
    tin = 1.0 + 0.5 * np.arange(8)
    gb.write('r.rsf', x[None, :], [gb.axis(8, 0.5, 1.0, 'Time', 's'), gb.axis(1)])
    worst, bad = 0.0, []
    for args, o, d, n in ((['d1=0.25'], 1.0, 0.25, 15), (['d1=0.25', 'o1=1.1'], 1.1, 0.25, 14), (['d1=1.0', 'o1=1.0'], 1.0, 1.0, 4)):
        gb.run('resamp', *args, 'r.rsf', 'rs.rsf')
        y, f = gb.read('rs.rsf')
        ax = f.axes[0]
        if not (ax.n == n and abs(ax.o - o) < 1e-12 and abs(ax.d - d) < 1e-12):
            bad.append(f'resamp {args} axis {ax}')
        worst = max(worst, float(np.abs(y[0] - np.interp(ax.o + ax.d * np.arange(ax.n), tin, x)).max()))
    rc1, _ = gb.run('resamp', 'd1=0.3', 'n1=3', 'o1=4.4', 'r.rsf', 'rs.rsf')
    rc2, _ = gb.run('resamp', 'd1=0.25', 'o1=0.9', 'r.rsf', 'rs.rsf')
    n = 16
    t = 0.0 + 0.1 * np.arange(n)
    lin = (3.0 * t + 1.0)[None, :]
    gb.write('s.rsf', lin, [gb.axis(n, 0.1, 0.0, 'Time', 's'), gb.axis(1)])
    gb.run('stretch', 'power=2', 's.rsf', 'm.rsf')
    m, f = gb.read('m.rsf')
    sg   = f.axes[0].o + f.axes[0].d * np.arange(f.axes[0].n)
    worst = max(worst, float(np.abs(m[0] - (3.0 * np.sqrt(sg) + 1.0)).max()))
    gb.run('stretch', 'inv=y', 'm.rsf', 'b.rsf')
    b, g = gb.read('b.rsf')
    ax = g.axes[0]
    if not (ax.n == n and ax.d == 0.1 and ax.o == 0.0 and ax.label == 'Time' and ax.unit == 's') or any(k.startswith('stretch_') for k in g.header):
        bad.append(f'stretch inverse axis {ax} keys {[k for k in g.header if k.startswith("stretch_")]}')
    ok = worst < 1e-5 and not bad and rc1 != 0 and rc2 != 0
    return verdict(ok, f'resamp against numpy.interp on the declared grid and stretch power=2 on a line: max abs err {worst:.1e}; axis faults {bad or "none"}; resamp grids outside the input refused {rc1 != 0 and rc2 != 0}')


if __name__ == '__main__':
    sys.exit(main())
