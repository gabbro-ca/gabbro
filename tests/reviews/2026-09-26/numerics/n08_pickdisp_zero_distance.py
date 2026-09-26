# !/usr/bin/env python3 finding N8: pickdisp skips a pair of coincident stations (r = 0) without a message and without counting it as dropped, so the stderr tally does not add up to the pair count.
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
## finding N8: pickdisp skips a pair of coincident stations (r = 0)
## without a message and without counting it as dropped, so the
## stderr tally does not add up to the pair count. exits 0 when the
## tool either refuses the geometry or counts the pair as dropped,
## 1 when it is silently absent.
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
    n1, dt = 2001, 0.004
    o1, i0 = -(n1 // 2) * dt, n1 // 2
    rng = np.random.default_rng(1)
    vol = 0.01 * rng.standard_normal((3, 3, n1))
    f   = np.fft.rfftfreq(n1, dt)
    w   = np.zeros_like(f)
    m   = (f >= 1) & (f <= 8)
    w[m] = np.sin(np.pi * (f[m] - 1) / 7) ** 2
    r, c0 = 3000.0, 1500.0
    pulse = np.fft.irfft(w * np.exp(-2j * np.pi * f * r / c0), n1)
    tr  = np.zeros(n1)
    tr[i0:] = pulse[:n1 - i0]
    tr[:i0] = pulse[1:i0 + 1][::-1]
    for mm, rr in ((0, 2), (1, 2)):
        vol[mm, rr] += tr
        vol[rr, mm] += tr[::-1]
    gb.write('vol.rsf', vol, [gb.axis(n1, dt, o1, 'Lag', 's'), gb.axis(3, 1.0, 0.0, 'Receiver', None), gb.axis(3, 1.0, 0.0, 'Master', None)])
    gb.write('recs.rsf', np.array([[0, 0], [0, 0], [r, 0]]), [gb.axis(2, 1.0, 0.0, None, 'm'), gb.axis(3, 1.0, 0.0, 'Receiver', None)])
    gb.write('ref.rsf', np.array([[1.0, c0], [8.0, c0]]), [gb.axis(2), gb.axis(2, 1.0, 0.0, 'Point', None)])
    rc, err = gb.run('pickdisp', 'recs=recs.rsf', 'ref=ref.rsf', 'fmin=2', 'fmax=7', 'vmin=800', 'vmax=2500',
                     'nv=341', 'tier=1', 'pairout=po.rsf', 'vol.rsf', 'cv.rsf')
    last = err.splitlines()[-1] if err else ''
    if rc != 0:
        return verdict(True, f'pickdisp refused the coincident pair: {last[:80]}')
    po, _ = gb.read('po.rsf')
    kept  = po.shape[0]
    ok    = ('dropped' in last and '1 dropped' in last) or kept == 3
    return verdict(ok, f'pickdisp on 3 stations with stations 0 and 1 coincident: {kept} pairs kept of 3, stderr says {last!r}')


if __name__ == '__main__':
    sys.exit(main())
