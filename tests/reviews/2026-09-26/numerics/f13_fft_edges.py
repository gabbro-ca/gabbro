# !/usr/bin/env python3 fixture F13, fft1 and fft3 at n = 1, 2 and odd lengths under every norm, against numpy.fft (an independent library), with the inverse and the axis bookkeeping: the round trip must return the typed o, d, label and unit and leave no fft1_ or fft3_ key.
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
## fixture F13, fft1 and fft3 at n = 1, 2 and odd lengths under every
## norm, against numpy.fft (an independent library), with the inverse
## and the axis bookkeeping: the round trip must return the typed o, d,
## label and unit and leave no fft1_ or fft3_ key. exits 0 when every
## case matches to 1e-6 and every axis returns as typed.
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
    for n in (1, 2, 3, 5):
        x = 0.5 * np.arange(1, n + 1)[None, :]
        gb.write('x.rsf', x, [gb.axis(n, 0.004, 0.7, 'Time', 's'), gb.axis(1)])
        for norm in ('backward', 'ortho', 'forward'):
            rc, err = gb.run('fft1', f'norm={norm}', 'x.rsf', 'X.rsf')
            if rc:
                bad.append(f'fft1 n={n} {norm}: {err[:40]}')
                continue
            X, f = gb.read('X.rsf')
            worst = max(worst, float(np.abs(X - np.fft.rfft(x, axis=-1, norm=norm)).max()))
            rc, err = gb.run('fft1', 'inv=y', f'norm={norm}', 'X.rsf', 'y.rsf')
            y, g = gb.read('y.rsf')
            worst = max(worst, float(np.abs(y - x).max()))
            ax = g.axes[0]
            if not (ax.n == n and ax.d == 0.004 and ax.o == 0.7 and ax.label == 'Time' and ax.unit == 's') or any(k.startswith('fft1_') for k in g.header):
                bad.append(f'fft1 n={n} {norm} axis back {ax}')
    for n in (1, 2, 3, 4, 5):
        z = (np.arange(1, n + 1) + 1j * np.arange(n))[None, :, None]
        gb.write('z.rsf', z, [gb.axis(1, 0.004, 0.0, 'Time', 's'), gb.axis(n, 12.5, 100.0, 'Offset', 'm'), gb.axis(1)], fmt='native_complex')
        for norm in ('backward', 'ortho', 'forward'):
            for shift in ('y', 'n'):
                rc, err = gb.run('fft3', f'norm={norm}', f'shift={shift}', 'z.rsf', 'Z.rsf')
                if rc:
                    bad.append(f'fft3 n={n} {norm} shift={shift}: {err[:40]}')
                    continue
                Z, f = gb.read('Z.rsf')
                ref = np.fft.fft(z, axis=1, norm=norm)
                if shift == 'y':
                    ref = np.fft.fftshift(ref, axes=1)
                worst = max(worst, float(np.abs(Z - ref).max()))
                want_o = -(n // 2) / (n * 12.5) if shift == 'y' else 0.0
                if abs(f.axes[1].o - want_o) > 1e-12 or abs(f.axes[1].d - 1 / (n * 12.5)) > 1e-12:
                    bad.append(f'fft3 n={n} shift={shift} axis {f.axes[1]}')
                gb.run('fft3', 'inv=y', f'norm={norm}', 'Z.rsf', 'w.rsf')
                w, g = gb.read('w.rsf')
                worst = max(worst, float(np.abs(w - z).max()))
                ax = g.axes[1]
                if not (ax.n == n and ax.d == 12.5 and ax.o == 100.0 and ax.label == 'Offset' and ax.unit == 'm') or any(k.startswith('fft3_') for k in g.header):
                    bad.append(f'fft3 n={n} {norm} axis back {ax}')
    ok = worst < 1e-6 and not bad
    return verdict(ok, f'fft1 (n=1,2,3,5) and fft3 (n=1..5, both shifts) under three norms against numpy.fft: max abs err {worst:.1e}; axis or key faults: {bad or "none"}')


if __name__ == '__main__':
    sys.exit(main())
