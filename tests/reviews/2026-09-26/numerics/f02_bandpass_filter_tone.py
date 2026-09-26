# !/usr/bin/env python3 fixture F02, bandpass and filter: a pure tone at an exact FFT bin is periodic in the window, so its circular and linear filtering agree and the output amplitude is the analytic response at that frequency: Butterworth |H| = 1/sqrt(1 + (f/fc)^(2n)) (Butterworth 1930) and the piecewise-linear trapezoid.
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
## fixture F02, bandpass and filter: a pure tone at an exact FFT bin is
## periodic in the window, so its circular and linear filtering agree
## and the output amplitude is the analytic response at that frequency:
## Butterworth |H| = 1/sqrt(1 + (f/fc)^(2n)) (Butterworth 1930) and the
## piecewise-linear trapezoid. the test suite's reference repeats the
## tool's rfft construction; this one reads the response from the
## output's own bin amplitude. exits 0 when every tone matches to 1e-6.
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


def amp_at(y, k):
    return 2 * np.abs(np.fft.rfft(y.astype(float))[k]) / len(y)


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n, d = 512, 0.004
    t  = np.arange(n) * d
    worst = 0.0
    for k in (10, 40, 100, 200):
        fk = k / (n * d)
        gb.write('x.rsf', np.cos(2 * np.pi * fk * t)[None, :], [gb.axis(n, d, 0.0, 'Time', 's'), gb.axis(1)])
        cases = [(['flo=10'],                                  1 / np.sqrt(1 + (10 / fk) ** 8)),
                 (['fhi=40'],                                  1 / np.sqrt(1 + (fk / 40) ** 8)),
                 (['flo=10', 'fhi=60', 'nlo=2', 'nhi=8'],      1 / np.sqrt(1 + (10 / fk) ** 4) / np.sqrt(1 + (fk / 60) ** 16))]
        for args, H in cases:
            gb.run('bandpass', *args, 'x.rsf', 'y.rsf')
            worst = max(worst, abs(amp_at(gb.read('y.rsf')[0][0], k) - H))
        gb.run('filter', 'f=5,10,40,50', 'a=0,1,1,0', 'x.rsf', 'y.rsf')
        worst = max(worst, abs(amp_at(gb.read('y.rsf')[0][0], k) - np.interp(fk, [5, 10, 40, 50], [0, 1, 1, 0])))
    ok = worst < 1e-6
    return verdict(ok, f'bandpass (three designs) and filter (trapezoid) on bin tones at 4.9, 19.5, 48.8 and 97.7 Hz: max abs deviation from the analytic response {worst:.1e}')


if __name__ == '__main__':
    sys.exit(main())
