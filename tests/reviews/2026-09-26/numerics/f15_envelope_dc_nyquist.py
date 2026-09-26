# !/usr/bin/env python3 fixture F15, envelope at DC and at Nyquist: the analytic signal of a constant is the constant (envelope |c|, quadrature 0), and of the Nyquist alternation on an even length the bin is its own mirror, so the envelope is |A| and the quadrature 0 (Marple 1999, the discrete analytic signal).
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
## fixture F15, envelope at DC and at Nyquist: the analytic signal of a
## constant is the constant (envelope |c|, quadrature 0), and of the
## Nyquist alternation on an even length the bin is its own mirror, so
## the envelope is |A| and the quadrature 0 (Marple 1999, the discrete
## analytic signal). on an odd length the alternation is not periodic
## and no closed form is claimed. exits 0 when the even cases hold to
## 1e-6.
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
    worst = 0.0
    for n in (8, 64):
        for name, x in (('dc', np.full(n, 3.0)), ('nyq', 3.0 * (-1.0) ** np.arange(n))):
            gb.write('x.rsf', x[None, :], [gb.axis(n, 0.1, 0.0, 'Time', 's'), gb.axis(1)])
            gb.run('envelope', 'x.rsf', 'e.rsf')
            gb.run('envelope', 'hilbert=y', 'x.rsf', 'h.rsf')
            e = gb.read('e.rsf')[0][0]
            h = gb.read('h.rsf')[0][0]
            worst = max(worst, float(np.abs(e - 3.0).max()), float(np.abs(h).max()))
    ok = worst < 1e-6
    return verdict(ok, f'envelope of DC and of the Nyquist alternation at n=8 and 64: envelope 3 and quadrature 0 to {worst:.1e}')


if __name__ == '__main__':
    sys.exit(main())
