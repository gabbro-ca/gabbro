# !/usr/bin/env python3 finding N6: hvsr's Konno-Ohmachi smoothing runs over the output band only, so the bins near fmin and fmax are smoothed with a one-sided, truncated kernel and are biased for any sloped ratio.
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
## finding N6: hvsr's Konno-Ohmachi smoothing runs over the output band
## only, so the bins near fmin and fmax are smoothed with a one-sided,
## truncated kernel and are biased for any sloped ratio. convention
## (Konno and Ohmachi 1998): the window is applied over the whole
## spectrum and the band is cut afterwards. fixture: H = G(f) V with
## G linear in f, so H/V is a known line; the tool's band-limited
## smoothing is compared with smoothing over a wide band then cutting.
## exits 0 when the two agree at the band edges to 1 percent, 1 when
## they do not.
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
    f  = np.fft.rfftfreq(n1, d1)
    G  = 1.0 + 3.0 * f / 50.0
    H  = np.fft.irfft(np.fft.rfft(z, axis=-1) * G, n=n1, axis=-1)
    ax = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(n3)]
    gb.write('z.rsf', z, ax)
    gb.write('h.rsf', H, ax)
    common = ['z.rsf', 'h1=h.rsf', 'h2=h.rsf', 'kob=40', 'sthr=1e9', 'device=cpu']
    gb.run('hvsr', *common, 'fmin=5', 'fmax=45', 'out=narrow.rsf', passive=True)
    gb.run('hvsr', *common, 'fmin=1', 'fmax=49', 'out=wide.rsf',   passive=True)
    nar, fn = gb.read('narrow.rsf')
    wid, fw = gb.read('wide.rsf')
    fb  = fn.axes[0].o + fn.axes[0].d * np.arange(fn.axes[0].n)
    fbw = fw.axes[0].o + fw.axes[0].d * np.arange(fw.axes[0].n)
    sel = np.isin(np.round(fbw, 6), np.round(fb, 6))
    rel = np.abs(nar[1, 0] - wid[1, 0][sel]) / wid[1, 0][sel]
    ok  = bool(rel[0] < 0.01 and rel[-1] < 0.01)
    return verdict(ok, f'hvsr kob=40 H/V at the band ends, smoothed inside 5..45 Hz against smoothed over 1..49 Hz then cut: relative difference {rel[0]*100:.2f} and {rel[-1]*100:.2f} percent at the ends, {rel[10:-10].max()*100:.2f} percent max in the interior (true G at the ends {G[np.argmin(np.abs(f-fb[0]))]:.3f}, {G[np.argmin(np.abs(f-fb[-1]))]:.3f})')


if __name__ == '__main__':
    sys.exit(main())
