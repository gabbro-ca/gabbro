# !/usr/bin/env python3 fixture F17, pwd, dip, pwsmooth on a plane wave of known grid slope p = 0.6 samples per trace (the event arrives later on the higher trace, so a positive slope means positive dt/dx as in Fomel 2002): pwd at +p leaves a residual three orders below the data and at -p does not; dip reads back +0.6 in the interior; pwsmooth at +p leaves the plane unchanged.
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
## fixture F17, pwd, dip, pwsmooth on a plane wave of known grid slope
## p = 0.6 samples per trace (the event arrives later on the higher
## trace, so a positive slope means positive dt/dx as in Fomel 2002):
## pwd at +p leaves a residual three orders below the data and at -p
## does not; dip reads back +0.6 in the interior; pwsmooth at +p leaves
## the plane unchanged. exits 0 when all hold.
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
    n1, n2, p = 60, 12, 0.6
    i  = np.arange(n1)
    plane = np.stack([np.sin(0.15 * (i - p * j)) for j in range(n2)])
    ax = [gb.axis(n1, 0.004, 0.0, 'Time', 's'), gb.axis(n2, 10.0, 0.0, 'Distance', 'm')]
    gb.write('pl.rsf', plane, ax)
    gb.run('pwd', f'p={p}', 'pl.rsf', 'r.rsf')
    gb.run('pwd', f'p={-p}', 'pl.rsf', 'rn.rsf')
    rp = float(np.sqrt(np.mean(gb.read('r.rsf')[0][:-1, 3:-3] ** 2)))
    rn = float(np.sqrt(np.mean(gb.read('rn.rsf')[0][:-1, 3:-3] ** 2)))
    gb.run('dip', 'rect1=5', 'niter=8', 'pl.rsf', 'dp.rsf')
    dp = gb.read('dp.rsf')[0][1:-1, 4:-4]
    gb.run('pwsmooth', f'p={p}', 'rect=4', 'pl.rsf', 'ps.rsf')
    ch = float(np.abs(gb.read('ps.rsf')[0] - plane)[:, 4:-4].max())
    ok = rp < 1e-3 and rn > 0.05 and np.abs(dp - p).max() < 0.03 and ch < 1e-4
    return verdict(ok, f'plane at p={p}: pwd residual rms at +p {rp:.1e}, at -p {rn:.2f} (data rms {np.sqrt(np.mean(plane**2)):.2f}); dip interior {dp.min():.3f}..{dp.max():.3f}; pwsmooth at +p max change {ch:.1e}')


if __name__ == '__main__':
    sys.exit(main())
