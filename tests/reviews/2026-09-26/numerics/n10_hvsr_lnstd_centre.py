# !/usr/bin/env python3 finding N10: hvsr's lnstd output is the rms of log per-window combined ratios about the log of the receiver's smoothed, combined ratio, not about the mean of the same quantity, so it carries the smoothing residual and the combine's Jensen gap.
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
## finding N10: hvsr's lnstd output is the rms of log per-window
## combined ratios about the log of the receiver's smoothed, combined
## ratio, not about the mean of the same quantity, so it carries the
## smoothing residual and the combine's Jensen gap. convention: a
## standard deviation is taken about the mean of the quantity whose
## spread it reports (the spec's sect. 1 item 7 says so in words).
## fixture: independent noise on three components, the tool's own
## tapers, the per-window combined ratio rebuilt in numpy. exits 0 when
## the tool's lnstd matches the direct std to 2 percent at every bin
## under kob=40, 1 otherwise.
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
    rng = np.random.default_rng(21)
    n3, n2, n1, d1 = 12, 1, 256, 0.01
    comps = [rng.standard_normal((n3, n2, n1)) for _ in range(3)]
    ax = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(n3)]
    for nm, arr in zip(('z', 'h1', 'h2'), comps):
        gb.write(f'{nm}.rsf', arr, ax)
    out = {}
    for kob in (0, 40):
        gb.run('hvsr', 'z.rsf', 'h1=h1.rsf', 'h2=h2.rsf', f'out=hv{kob}.rsf', 'fmin=2', 'fmax=40', f'kob={kob}',
               'sthr=1e9', 'taperout=tap.rsf', 'device=cpu', passive=True)
        hv, f = gb.read(f'hv{kob}.rsf')
        T   = gb.read('tap.rsf')[0].astype(float)
        ilo = int(round(f.axes[0].o / f.axes[0].d))
        nf  = f.axes[0].n
        hov = np.zeros((n3, nf, 2))
        for iw in range(n3):
            sp = [np.abs(np.fft.rfft(c[iw, 0][None, :] * T, axis=-1))[:, ilo:ilo + nf] for c in comps]
            vz = np.maximum(sp[0], 1e-30)
            hov[iw, :, 0] = np.exp(np.mean(np.log(sp[1] / vz), 0))
            hov[iw, :, 1] = np.exp(np.mean(np.log(sp[2] / vz), 0))
        cw   = np.sqrt(hov[:, :, 0] ** 2 + hov[:, :, 1] ** 2)
        std  = np.std(np.log(cw), axis=0)
        out[kob] = (hv[3, 0], std)
    rel = {kob: np.abs(t - s) / s for kob, (t, s) in out.items()}
    ok  = bool(rel[40].max() < 0.02)
    return verdict(ok, f'hvsr lnstd against the std of log(per-window combined) about its own mean: kob=0 mean ratio {np.mean(out[0][0]/out[0][1]):.3f} max rel diff {rel[0].max():.3f}; kob=40 mean ratio {np.mean(out[40][0]/out[40][1]):.3f} max rel diff {rel[40].max():.3f}')


if __name__ == '__main__':
    sys.exit(main())
