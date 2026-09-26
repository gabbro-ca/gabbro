# !/usr/bin/env python3 finding N13: dispersion divides the whitened sum by the full trace count, dead (all-zero) traces included, so the panel of a gather with k empty traces tops out at (n2 - k) / n2 instead of one, and the documented noise floor 1/sqrt(n2) and pickpanel's qmin= fraction both read the wrong scale.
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
## finding N13: dispersion divides the whitened sum by the full trace
## count, dead (all-zero) traces included, so the panel of a gather
## with k empty traces tops out at (n2 - k) / n2 instead of one, and
## the documented noise floor 1/sqrt(n2) and pickpanel's qmin= fraction
## both read the wrong scale. an offset gather from offgather with
## unfilled bins is exactly such an input (the wa_dnr synthetic fills
## 15 of 131 bins). convention (Park, Miller and Xia 1998): the sum
## runs over the traces that carry data. exits 0 when the panel of a
## plane wave with half the traces dead still peaks at one, 1 otherwise.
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


def ricker(tt, f0=15.0):
    q = (np.pi * f0 * tt) ** 2
    return (1 - 2 * q) * np.exp(-q)


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n1, dt, nx, dx, c0 = 1024, 0.004, 24, 10.0, 300.0
    t = np.arange(n1) * dt
    x = np.arange(nx) * dx + 20.0
    g = np.stack([ricker(t - 0.5 - xx / c0) for xx in x])
    out = {}
    for k in (0, 12, 20):
        gg = g.copy()
        gg[nx - k:] = 0.0
        gb.write('g.rsf', gg, [gb.axis(n1, dt, 0.0, 'Time', 's'), gb.axis(nx, dx, 20.0, 'Offset', 'm')])
        gb.run('dispersion', 'vmin=100', 'vmax=600', 'nv=501', 'fmin=5', 'fmax=30', 'g.rsf', 'p.rsf')
        out[k] = float(gb.read('p.rsf')[0].max())
    ok = abs(out[12] - 1.0) < 1e-6
    return verdict(ok, f'dispersion panel maximum with 0, 12 and 20 of 24 traces dead: {out[0]:.4f}, {out[12]:.4f}, {out[20]:.4f} (a coherence of the live traces would read 1, 1, 1; the tool reads (n2-k)/n2)')


if __name__ == '__main__':
    sys.exit(main())
