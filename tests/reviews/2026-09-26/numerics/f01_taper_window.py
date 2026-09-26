# !/usr/bin/env python3 fixture F01, taper: the documented window evaluated at every sample, endpoints included, and the overlap of the two ends when len exceeds half the axis.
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
## fixture F01, taper: the documented window evaluated at every sample,
## endpoints included, and the overlap of the two ends when len exceeds
## half the axis. convention (tools/taper/tool.toml): w(i) = sin^2(pi
## (i+1) / (2 (L+1))) for hann and (i+1)/(L+1) for linear, i counting
## in from each end, no sample multiplied by zero, the ends multiplying
## where they overlap. an independent reader agrees because the formula
## is the tool's stated contract, evaluated here from the sample index
## alone. exits 0 when every case matches to 1e-6.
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


def window(n, L, typ, beg, end):
    w = np.ones(n)
    u = np.arange(1, L + 1) / (L + 1)
    ramp = u if typ == 'linear' else np.sin(np.pi * u / 2) ** 2
    if beg:
        w[:L] *= ramp
    if end:
        w[n - L:] *= ramp[::-1]
    return w


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n  = 9
    gb.write('o.rsf', np.ones((1, n)), [gb.axis(n), gb.axis(1)])
    worst, cases = 0.0, 0
    for L in (1, 3, 5, 8, 9):
        for typ in ('hann', 'linear'):
            for beg, end in ((True, True), (True, False), (False, True)):
                rc, err = gb.run('taper', f'len1={L}', f'type={typ}', f'beg={"y" if beg else "n"}', f'end={"y" if end else "n"}', 'o.rsf', 't.rsf')
                t, _ = gb.read('t.rsf')
                worst = max(worst, float(np.abs(t[0] - window(n, L, typ, beg, end)).max()))
                cases += 1
    rc, err = gb.run('taper', 'len1=10', 'o.rsf', 't.rsf')
    ok = worst < 1e-6 and rc != 0
    return verdict(ok, f'taper against the analytic window on {cases} cases (n=9, L up to 9, both types, each end): max abs diff {worst:.1e}; len1=10 on 9 samples refused: {rc != 0}')


if __name__ == '__main__':
    sys.exit(main())
