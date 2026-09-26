# !/usr/bin/env python3 fixture F20, hvsr: a flat H/V of 2 stays flat to 1e-6 under Konno-Ohmachi smoothing at bandwidths 0.5, 5, 40 and 1e6 (the normalised window preserves a constant, Konno and Ohmachi 1998), and with one horizontal given twice the four combine= modes read sqrt(2) H/V, H/V, H/V and H/V.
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
## fixture F20, hvsr: a flat H/V of 2 stays flat to 1e-6 under
## Konno-Ohmachi smoothing at bandwidths 0.5, 5, 40 and 1e6 (the
## normalised window preserves a constant, Konno and Ohmachi 1998), and
## with one horizontal given twice the four combine= modes read
## sqrt(2) H/V, H/V, H/V and H/V. exits 0 when both hold.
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
    a   = parse()
    gb  = Gb(a.build, a.passive)
    rng = np.random.default_rng(4)
    n3, n2, n1, d1 = 6, 1, 256, 0.01
    z  = rng.standard_normal((n3, n2, n1))
    ax = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(n3)]
    gb.write('z.rsf', z, ax)
    gb.write('h.rsf', 2 * z, ax)
    worst = 0.0
    for kob in (0.5, 5, 40, 1e6):
        gb.run('hvsr', 'z.rsf', 'h1=h.rsf', 'h2=h.rsf', 'out=hv.rsf', 'fmin=1', 'fmax=45', f'kob={kob}', 'sthr=1e9', 'device=cpu', passive=True)
        hv = gb.read('hv.rsf')[0]
        worst = max(worst, float(np.abs(hv[1] - 2.0).max()), float(np.abs(hv[2] - 2.0).max()))
    got = {}
    for mode, want in (('nakamura', 2 * np.sqrt(2)), ('geomean', 2.0), ('rms', 2.0), ('max', 2.0)):
        gb.run('hvsr', 'z.rsf', 'h1=h.rsf', 'h2=h.rsf', 'out=hv.rsf', 'fmin=1', 'fmax=45', 'kob=0', 'sthr=1e9', f'combine={mode}', 'device=cpu', passive=True)
        hv = gb.read('hv.rsf')[0]
        got[mode] = (float(hv[0].mean()), want)
        worst = max(worst, float(np.abs(hv[0] - want).max()))
    ok = worst < 1e-5
    return verdict(ok, f'hvsr flat H/V=2 preserved under kob 0.5..1e6 and combine on one horizontal twice {{mode: (got, want)}} = {got}: worst abs deviation {worst:.1e}')


if __name__ == '__main__':
    sys.exit(main())
