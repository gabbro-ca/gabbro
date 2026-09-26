# !/usr/bin/env python3 fixture F14, convolve and correlate at lengths 1 and 2, and a lag axis that crosses zero: numpy.convolve and numpy.correlate 'full' (independent), the transient convention, and the lag axis origin o = oa - ob - maxlag d that carries the true time lag.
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
## fixture F14, convolve and correlate at lengths 1 and 2, and a lag
## axis that crosses zero: numpy.convolve and numpy.correlate 'full'
## (independent), the transient convention, and the lag axis origin
## o = oa - ob - maxlag d that carries the true time lag. exits 0 when
## every value and origin matches.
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
    worst, bad = 0.0, []
    for na, nb in ((1, 1), (2, 1), (1, 2), (2, 2), (3, 2), (2, 3)):
        av = np.arange(1, na + 1, dtype=float)
        bv = 10.0 * np.arange(1, nb + 1)
        gb.write('a.rsf', av[None, :], [gb.axis(na, 0.1, 0.2, 'Time', 's'), gb.axis(1)])
        gb.write('b.rsf', bv, [gb.axis(nb, 0.1, -0.1, 'Time', 's')])
        rc, err = gb.run('correlate', 'a.rsf', 'b.rsf', 'c.rsf')
        if rc:
            bad.append(f'correlate {na},{nb}: {err[:40]}')
        else:
            c, f = gb.read('c.rsf')
            full = np.correlate(av, bv, 'full')
            ml   = min(na, nb) - 1
            ref  = np.array([full[l + nb - 1] for l in range(-ml, ml + 1)])
            worst = max(worst, float(np.abs(c[0] - ref).max()))
            if abs(f.axes[0].o - (0.2 + 0.1 - ml * 0.1)) > 1e-9:
                bad.append(f'correlate {na},{nb} origin {f.axes[0].o}')
        for lag0 in (0, -1):
            gb.write('b.rsf', bv, [gb.axis(nb, 0.1, lag0 * 0.1, 'Time', 's')])
            rc, err = gb.run('convolve', 'a.rsf', 'b.rsf', 'v.rsf')
            if rc:
                bad.append(f'convolve {na},{nb},{lag0}: {err[:40]}')
                continue
            v, _  = gb.read('v.rsf')
            fullc = np.convolve(av, bv)
            ref   = np.array([fullc[i - lag0] if 0 <= i - lag0 < fullc.size else 0.0 for i in range(na)])
            worst = max(worst, float(np.abs(v[0] - ref).max()))
    av = np.arange(1, 6, dtype=float)
    bv = np.array([1.0, 2.0])
    gb.write('a.rsf', av[None, :], [gb.axis(5, 0.1, 0.0, 'Time', 's'), gb.axis(1)])
    gb.write('b.rsf', bv, [gb.axis(2, 0.1, 0.0, 'Time', 's')])
    gb.run('correlate', 'maxlag=4', 'a.rsf', 'b.rsf', 'c.rsf')
    c, f = gb.read('c.rsf')
    full = np.correlate(av, bv, 'full')
    ref  = np.array([full[l + 1] if 0 <= l + 1 < full.size else 0.0 for l in range(-4, 5)])
    worst = max(worst, float(np.abs(c[0] - ref).max()))
    ok = worst < 1e-6 and not bad
    return verdict(ok, f'convolve and correlate at lengths 1 and 2 and a 9-lag axis crossing zero against numpy: max abs err {worst:.1e}; faults {bad or "none"}')


if __name__ == '__main__':
    sys.exit(main())
