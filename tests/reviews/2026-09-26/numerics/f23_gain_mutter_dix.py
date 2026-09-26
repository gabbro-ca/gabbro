# !/usr/bin/env python3 fixture F23, small closed forms: gain tpow on an axis starting at zero (t = 0 goes to zero, never inf or nan, as the description says); mutter's linear taper edge (zero on the line, one at tlen past it, the sample on the line under tlen=0 kept); dix on a mildly non-monotone rms accepted where the squared interval velocity stays positive and refused where it does not, and the exact round trip.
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
## fixture F23, small closed forms: gain tpow on an axis starting at
## zero (t = 0 goes to zero, never inf or nan, as the description
## says); mutter's linear taper edge (zero on the line, one at tlen
## past it, the sample on the line under tlen=0 kept); dix on a mildly
## non-monotone rms accepted where the squared interval velocity stays
## positive and refused where it does not, and the exact round trip.
## exits 0 when all hold.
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
    bad = []
    gb.write('x.rsf', np.ones((1, 5)), [gb.axis(5, 0.5, 0.0, 'Time', 's'), gb.axis(1)])
    for tpow, want in ((2, [0, 0.25, 1, 2.25, 4]), (-1, [0, 2, 1, 2 / 3, 0.5])):
        gb.run('gain', f'tpow={tpow}', 'x.rsf', 'y.rsf')
        y = gb.read('y.rsf')[0][0]
        if not np.allclose(y, want, atol=1e-6) or not np.all(np.isfinite(y)):
            bad.append(f'gain tpow={tpow} {y}')
    gb.write('m.rsf', np.ones((2, 10)), [gb.axis(10, 0.1, 0.0, 'Time', 's'), gb.axis(2, 100.0, 0.0, 'Offset', 'm')])
    gb.run('mutter', 't0=0.2', 'slope=0.001', 'tlen=0.3', 'm.rsf', 'mm.rsf')
    mm = gb.read('mm.rsf')[0]
    want0 = np.clip((0.1 * np.arange(10) - 0.2) / 0.3, 0, 1)
    want1 = np.clip((0.1 * np.arange(10) - 0.3) / 0.3, 0, 1)
    if not (np.allclose(mm[0], want0, atol=1e-6) and np.allclose(mm[1], want1, atol=1e-6)):
        bad.append(f'mutter taper {mm}')
    gb.run('mutter', 't0=0.2', 'm.rsf', 'ms.rsf')
    if not np.array_equal(gb.read('ms.rsf')[0][0], [0, 0, 1, 1, 1, 1, 1, 1, 1, 1]):
        bad.append(f'mutter sharp {gb.read("ms.rsf")[0][0]}')
    t  = 0.1 + 0.1 * np.arange(10)
    vr = np.array([1500, 1600, 1700, 1690, 1700, 1750, 1800, 1850, 1900, 1950], dtype=float)
    gb.write('v.rsf', vr[None, :], [gb.axis(10, 0.1, 0.1, 'Time', 's'), gb.axis(1)])
    rc, err = gb.run('dix', 'v.rsf', 'vi.rsf')
    vi = gb.read('vi.rsf')[0][0]
    want = np.concatenate([[vr[0]], np.sqrt(np.diff(t * vr ** 2) / 0.1)])
    if rc != 0 or not np.allclose(vi, want, rtol=1e-5):
        bad.append(f'dix forward rc {rc} {vi}')
    gb.run('dix', 'inv=y', 'vi.rsf', 'vb.rsf')
    if not np.allclose(gb.read('vb.rsf')[0][0], vr, rtol=1e-5):
        bad.append('dix round trip')
    vr2 = vr.copy()
    vr2[3] = 1400.0
    gb.write('v2.rsf', vr2[None, :], [gb.axis(10, 0.1, 0.1, 'Time', 's'), gb.axis(1)])
    rc2, err2 = gb.run('dix', 'v2.rsf', 'vi2.rsf')
    if rc2 == 0:
        bad.append('dix accepted a negative squared interval velocity')
    ok = not bad
    return verdict(ok, f'gain tpow at t=0, mutter taper edge, dix on a dipping rms (Dix 1955) with the exact round trip and a refusal where the squared interval velocity goes negative: faults {bad or "none"}')


if __name__ == '__main__':
    sys.exit(main())
