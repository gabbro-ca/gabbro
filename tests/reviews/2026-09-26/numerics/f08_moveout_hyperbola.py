# !/usr/bin/env python3 fixture F08, nmo, inmo, velan: a 20 Hz Ricker laid on the exact hyperbola t = sqrt(t0^2 + x^2/v^2) at 2 ms.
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
## fixture F08, nmo, inmo, velan: a 20 Hz Ricker laid on the exact
## hyperbola t = sqrt(t0^2 + x^2/v^2) at 2 ms. the reference is the
## analytic Ricker evaluated at the moved time (what sinc interpolation
## of the band-limited event returns), not a repeat of the tool's
## interpolant; the tolerance 0.02 is the linear-interpolation error of
## that wavelet at that sampling. velan's semblance at the true
## velocity is compared with the analytic semblance of the analytically
## moved gather (Neidell and Taner 1971). exits 0 when nmo flattens to
## t0 on every trace within 0.02, inmo restores the hyperbola within
## 0.02, and velan peaks at v0 with semblance within 0.002 of the
## analytic value.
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


def ricker(tt, f0=20.0):
    q = (np.pi * f0 * tt) ** 2
    return (1 - 2 * q) * np.exp(-q)


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n1, n2, d1, d2 = 400, 8, 0.002, 100.0
    v0, t0e = 2000.0, 0.3
    t  = d1 * np.arange(n1)
    x  = d2 * np.arange(n2)
    ax = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2, d2, 0.0, 'Offset', 'm')]
    th = np.sqrt(t0e ** 2 + (x / v0) ** 2)
    g  = np.stack([ricker(t - h) for h in th])
    gb.write('g.rsf', g, ax)
    gb.run('nmo', f'v={v0}', 'g.rsf', 'n.rsf')
    y   = gb.read('n.rsf')[0]
    tg  = np.sqrt(t[None, :] ** 2 + (x[:, None] / v0) ** 2)
    ref = ricker(tg - th[:, None])
    ref[tg > t[-1]] = 0.0
    e_nmo = float(np.abs(y - ref).max())
    flat  = np.stack([ricker(t - t0e) for _ in x])
    gb.write('fl.rsf', flat, ax)
    gb.run('inmo', f'v={v0}', 'fl.rsf', 'in.rsf')
    z   = gb.read('in.rsf')[0]
    t0m = np.sqrt(np.maximum(t[None, :] ** 2 - (x[:, None] / v0) ** 2, 0.0))
    refi = np.where(t[None, :] >= x[:, None] / v0, ricker(t0m - t0e), 0.0)
    m   = t[None, :] > x[:, None] / v0 + 0.01
    e_inmo = float(np.abs(z - refi)[m].max())
    gb.run('velan', 'v0=1500', 'dv=50', 'nv=21', 'rect=5', 'g.rsf', 'p.rsf')
    p  = gb.read('p.rsf')[0]
    i0 = int(round(t0e / d1))
    vg = 1500 + 50 * np.arange(21)
    vpk = vg[p[:, i0].argmax()]
    win = slice(i0 - 4, i0 + 5)
    semb = float(np.sum(ref[:, win].sum(0) ** 2) / (n2 * np.sum(ref[:, win] ** 2)))
    ok = e_nmo < 0.02 and e_inmo < 0.02 and vpk == v0 and abs(p[:, i0].max() - semb) < 0.002
    return verdict(ok, f'nmo vs analytic moved Ricker max err {e_nmo:.4f}; inmo vs analytic max err {e_inmo:.4f}; velan peak {vpk} m/s (v0 {v0:.0f}) with semblance {p[:, i0].max():.4f} vs analytic {semb:.4f}')


if __name__ == '__main__':
    sys.exit(main())
