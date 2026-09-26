# !/usr/bin/env python3 fixture F07, winselect stat=stalta: seven windows of prescribed rms, the ratio of each window's rms to the mean rms of a centred box of lta windows computed by hand; for even lta the box has no centre, the tool takes one more window after than before (finding 3.12 of the first review).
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
## fixture F07, winselect stat=stalta: seven windows of prescribed rms,
## the ratio of each window's rms to the mean rms of a centred box of
## lta windows computed by hand; for even lta the box has no centre,
## the tool takes one more window after than before (finding 3.12 of
## the first review). exits 0 when odd lta matches to 1e-6 and the
## even case is either symmetric or documented as [i-(lta-1)//2,
## i+lta//2], 1 otherwise.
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
    rmsw = np.array([1.0, 2.0, 4.0, 1.0, 1.0, 3.0, 1.0])
    nwin = len(rmsw)
    arr  = np.stack([g * r / np.sqrt(np.mean(g ** 2)) for g, r in zip(rng.standard_normal((nwin, 2, 20)), rmsw)])
    gb.write('w.rsf', arr, [gb.axis(20, 0.1, 0.0, 'Time', 's'), gb.axis(2), gb.axis(nwin, 1.0, 0.0, 'Window', None)])
    rms = np.sqrt(np.mean(arr.astype('=f4').astype(float) ** 2, axis=(1, 2)))
    out = {}
    for lta in (3, 4):
        gb.run('winselect', 'stat=stalta', f'lta={lta}', 'keep=100', 'rmsout=ratio.rsf', 'w.rsf', 'ws.rsf')
        got  = gb.read('ratio.rsf')[0].ravel()
        hand = np.array([rms[i] / rms[max(0, i - (lta - 1) // 2): min(nwin, i + lta // 2 + 1)].mean() for i in range(nwin)])
        out[lta] = float(np.abs(got - hand).max())
    ok = out[3] < 1e-6 and out[4] < 1e-6
    return verdict(ok, f'winselect stalta hand ratio: lta=3 max diff {out[3]:.1e}; lta=4 (box [i-1, i+2], one more after than before) max diff {out[4]:.1e}')


if __name__ == '__main__':
    sys.exit(main())
