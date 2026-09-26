# !/usr/bin/env python3 fixture F03, detrend: a cubic polynomial under white noise.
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
## fixture F03, detrend: a cubic polynomial under white noise. the trend
## the tool writes is compared with the polynomial itself (the truth,
## not a numpy repeat of the spline): interior rms of the difference
## must sit well below the noise, and the ends are reported (finding
## 3.9 of the first review: the end ramp under smoothing). exits 0 when
## the interior rms is below 0.1 sigma for the three-pass spline and
## for the gaussian, 1 otherwise; the end values are printed either way.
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
    n, d = 2000, 0.5
    tt   = np.arange(n) * d
    rng  = np.random.default_rng(9)
    poly = 2.0 + 0.01 * tt - 2e-5 * tt ** 2 + 1e-8 * tt ** 3
    x    = poly + 0.3 * rng.standard_normal(n)
    gb.write('x.rsf', x[None, :], [gb.axis(n, d, 0.0, 'Time', 's'), gb.axis(1)])
    lines, ok = [], True
    for args in (['knot=100', 'smooth=50', 'npass=3', 'conv=1e-6'], ['type=gauss', 'smooth=50']):
        gb.run('detrend', *args, 'trendout=tr.rsf', 'x.rsf', 'y.rsf')
        e = gb.read('tr.rsf')[0][0] - poly
        rms = float(np.sqrt(np.mean(e[200:-200] ** 2)))
        ok = ok and rms < 0.03
        lines.append(f'{" ".join(args)}: interior rms {rms:.3f}, ends {e[0]:+.3f} {e[-1]:+.3f}')
    return verdict(ok, 'detrend trend minus the true cubic (noise sigma 0.3): ' + ' | '.join(lines))


if __name__ == '__main__':
    sys.exit(main())
