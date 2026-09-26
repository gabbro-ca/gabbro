# !/usr/bin/env python3 fixture F10, psd: under both tapers a bin-centred tone of amplitude A integrates to A^2/2 over its bins (Parseval with Welch's normalisation, Welch 1967; Heinzel and others 2002) and white noise of variance sigma^2 integrates to sigma^2 with a flat level of 2 sigma^2 d.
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
## fixture F10, psd: under both tapers a bin-centred tone of amplitude
## A integrates to A^2/2 over its bins (Parseval with Welch's
## normalisation, Welch 1967; Heinzel and others 2002) and white noise
## of variance sigma^2 integrates to sigma^2 with a flat level of
## 2 sigma^2 d. exits 0 when the tone's power is within 1e-6 and the
## noise within 3 percent (20 traces of 4096) under each taper.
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
    n, d = 256, 0.01
    t  = np.arange(n) * d
    k0, A = 20, 3.0
    gb.write('tone.rsf', (A * np.cos(2 * np.pi * k0 / (n * d) * t))[None, :], [gb.axis(n, d, 0.0, 'Time', 's'), gb.axis(1)])
    rng = np.random.default_rng(5)
    sig = 2.0
    gb.write('wn.rsf', sig * rng.standard_normal((20, 4096)), [gb.axis(4096, d, 0.0, 'Time', 's'), gb.axis(20)])
    lines, ok = [], True
    for tap in ('none', 'hann'):
        gb.run('psd', f'taper={tap}', 'tone.rsf', 'P.rsf')
        P, f = gb.read('P.rsf')
        df   = f.axes[0].d
        tone = float(P[0, k0 - 3:k0 + 4].sum() * df)
        gb.run('psd', f'taper={tap}', 'wn.rsf', 'Pw.rsf')
        Pw, fw = gb.read('Pw.rsf')
        total = float(np.mean(Pw.sum(1) * fw.axes[0].d))
        level = float(np.mean(Pw[:, 5:-5]))
        ok = ok and abs(tone - A ** 2 / 2) < 1e-6 * A ** 2 and abs(total - sig ** 2) < 0.03 * sig ** 2 and abs(level - 2 * sig ** 2 * d) < 0.03 * 2 * sig ** 2 * d
        lines.append(f'taper={tap}: tone power {tone:.6f} (A^2/2 = {A**2/2}), white noise integrates to {total:.3f} (sigma^2 = {sig**2}) at level {level:.4f} (2 sigma^2 d = {2*sig**2*d})')
    return verdict(ok, 'psd: ' + ' | '.join(lines))


if __name__ == '__main__':
    sys.exit(main())
