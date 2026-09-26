# !/usr/bin/env python3 fixture F06, deburst and eventmask on hand-built events.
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
## fixture F06, deburst and eventmask on hand-built events. deburst
## domain=freq: two bin tones of amplitude 3 and 0.5 with thresh=300
## (in |X| units, the quiet bin holds 256): the loud bin becomes exactly 300, the
## quiet one is untouched, the phase is kept. deburst domain=time:
## a bin tone with a stepped amplitude under thresh=1: the quiet
## stretch far from the steps is unchanged and the loud stretch comes
## down to within 3 percent of 1 (the envelope of the gained trace is
## not the gained envelope, spec correction 1). eventmask: receivers
## carrying one bin tone with a three-level amplitude (4 on 10 percent,
## 2.5 on 15 percent, 1 elsewhere), so the stacked envelope is the
## amplitude away from the steps: with pct=10 ramp=10 the 80th
## percentile of the excess falls inside the middle level and the 90th
## between it and the top, so the top block is zeroed, the middle block
## is kept (mask above 0.95 despite the envelope ripple of the steps),
## and the quiet stretches stay at one.
## exits 0 when every statement holds.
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
    n, d = 1024, 0.01
    t  = np.arange(n) * d
    k  = 64
    w  = 2 * np.pi * k / (n * d)
    ax = [gb.axis(n, d, 0.0, 'Time', 's'), gb.axis(1)]
    x2 = 3.0 * np.cos(w * t) + 0.5 * np.cos(2 * w * t)
    gb.write('x2.rsf', x2[None, :], ax)
    gb.run('deburst', 'domain=freq', 'thresh=300', 'x2.rsf', 'y2.rsf')
    X2 = np.fft.rfft(x2)
    Y2 = np.fft.rfft(gb.read('y2.rsf')[0][0].astype(float))
    freq_ok = abs(abs(Y2[k]) - 300) < 1e-3 and abs(abs(Y2[2 * k]) - abs(X2[2 * k])) < 1e-3 and abs(np.angle(Y2[k] * np.conj(X2[k]))) < 1e-6
    amp = np.ones(n)
    amp[300:400] = 5.0
    x  = amp * np.cos(w * t)
    gb.write('x.rsf', x[None, :], ax)
    gb.run('deburst', 'domain=time', 'thresh=1', 'x.rsf', 'y.rsf')
    y  = gb.read('y.rsf')[0][0]
    quiet_ok = bool(np.abs(y[100:250] - x[100:250]).max() < 0.05)
    loud = np.abs(np.fft.rfft(y[310:390] * np.hanning(80))).max() / np.abs(np.fft.rfft(np.cos(w * t)[310:390] * np.hanning(80))).max()
    time_ok = quiet_ok and abs(loud - 1.0) < 0.03
    n1, n2 = 1000, 4
    tt = np.arange(n1) * d
    wv = 2 * np.pi * 50 / (n1 * d)
    amp = np.ones(n1)
    amp[400:500] = 4.0
    amp[650:800] = 2.5
    win = np.stack([amp * np.cos(wv * tt + 0.3 * j) for j in range(n2)])[None]
    gb.write('w.rsf', win, [gb.axis(n1, d, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(1)])
    gb.run('eventmask', 'pct=10', 'ramp=10', 'len=0', 'maskout=m.rsf', 'w.rsf', 'wm.rsf')
    m = gb.read('m.rsf')[0].ravel()
    em_ok = (np.all(m[420:480] == 0) and m[670:780].min() > 0.95 and np.all(m[:380] == 1) and np.all(m[820:] == 1))
    ok = freq_ok and time_ok and em_ok
    return verdict(ok, f'deburst freq: |X| at k {abs(X2[k]):.0f} -> {abs(Y2[k]):.3f} (want 300), 2k {abs(X2[2*k]):.0f} -> {abs(Y2[2*k]):.3f}, phase change {abs(np.angle(Y2[k]*np.conj(X2[k]))):.1e}; deburst time: quiet stretch max change {np.abs(y[100:250]-x[100:250]).max():.4f}, loud block amplitude {loud:.4f} (want 1); eventmask two-level event: top block zeroed {bool(np.all(m[420:480]==0))}, middle block kept: min {m[670:780].min():.4f} mean {m[670:780].mean():.4f}, quiet ones {bool(np.all(m[:380]==1))}')


if __name__ == '__main__':
    sys.exit(main())
