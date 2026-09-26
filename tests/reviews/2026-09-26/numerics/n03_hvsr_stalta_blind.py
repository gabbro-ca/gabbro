# !/usr/bin/env python3 finding N3: the hvsr STA/LTA gate never evaluates the STA over the first lta - sta seconds of a window, so a burst there is not rejected.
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
## finding N3: the hvsr STA/LTA gate never evaluates the STA over the
## first lta - sta seconds of a window, so a burst there is not
## rejected. convention (Allen 1978; Withers and others 1998): the
## trigger is evaluated wherever the STA can be formed; a spike of 60
## sigma anywhere in the window must reject it under sthr=3. exits 0
## when a spike at sample 5, 50 and 89 (sta 10, lta 100 samples) each
## reject the window, 1 otherwise.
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
    rng = np.random.default_rng(3)
    n3, n2, n1, d1 = 8, 1, 400, 0.01
    base = rng.standard_normal((n3, n2, n1))
    ax   = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(n3)]
    kept = {}
    for where in (5, 50, 89, 95, 200, 395):
        h1 = base.copy()
        h1[3, 0, where] += 60.0
        gb.write('z.rsf',  base, ax)
        gb.write('h1.rsf', h1,   ax)
        gb.write('h2.rsf', base, ax)
        rc, err = gb.run('hvsr', 'z.rsf', 'h1=h1.rsf', 'h2=h2.rsf', 'out=hv.rsf',
                         'fmin=1', 'fmax=40', 'sta=0.1', 'lta=1', 'sthr=3', 'kob=0',
                         'keptout=k.rsf', 'device=cpu', passive=True)
        kept[where] = int(gb.read('k.rsf')[0].ravel()[0])
    ok = all(kept[w] == n3 - 1 for w in kept)
    return verdict(ok, f'hvsr kept windows of {n3} with a 60-sigma spike at sample: {kept} (sta 10, lta 100 samples: samples 0..89 are never inside an STA window)')


if __name__ == '__main__':
    sys.exit(main())
