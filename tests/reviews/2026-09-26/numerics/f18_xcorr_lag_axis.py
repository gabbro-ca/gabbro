# !/usr/bin/env python3 fixture F18, xcorr lag axis and window arithmetic at odd and even fft1_n, with maxlag odd, even, equal to and beyond the window: the reference is the circular correlation c(l) = sum_t x_m(t+l) x_r(t) computed directly in the time domain (the spec's lag sentence), the zero lag must sit at o1 = 0 exactly on a symmetric axis, and the time-domain output must equal the inverse transform of the frequency-domain output.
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
## fixture F18, xcorr lag axis and window arithmetic at odd and even
## fft1_n, with maxlag odd, even, equal to and beyond the window: the
## reference is the circular correlation c(l) = sum_t x_m(t+l) x_r(t)
## computed directly in the time domain (the spec's lag sentence), the
## zero lag must sit at o1 = 0 exactly on a symmetric axis, and the
## time-domain output must equal the inverse transform of the
## frequency-domain output. also a masters= list naming a receiver
## twice, out of range, and negative. exits 0 when every value matches
## to 1e-6 relative, the axes are symmetric with an exact zero, the two
## domains agree, and the bad lists are refused.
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
    for ntime in (7, 8, 9, 10):
        nfreq = ntime // 2 + 1
        rng = np.random.default_rng(ntime)
        x0  = rng.standard_normal(ntime)
        x1  = np.roll(x0, 2)
        X   = np.stack([np.fft.rfft(x0), np.fft.rfft(x1)])[None]
        gb.write('X.rsf', X, [gb.axis(nfreq, 1.0 / ntime, 0.0, 'Frequency', 'Hz'), gb.axis(2), gb.axis(1)], fmt='native_complex', keys={'fft1_n': ntime})
        lref = np.arange(-(ntime // 2), ntime // 2 + 1)
        full = np.array([np.dot(np.roll(x1, -l), x0) for l in lref])
        for ml in (None, 1, 2, 3, 4, 5, 20):
            args = ['X.rsf', 'out=c.rsf', 'domain=time', 'device=cpu'] + ([f'maxlag={ml}'] if ml is not None else [])
            gb.run('xcorr', *args, passive=True)
            c, f = gb.read('c.rsf')
            lags = f.axes[0].o + f.axes[0].d * np.arange(f.axes[0].n)
            want = np.array([full[list(lref).index(int(round(l)))] for l in lags])
            worst = max(worst, float(np.abs(c[0, 1, 0] - want).max() / np.abs(want).max()))
            if not (0.0 in lags and abs(lags[0] + lags[-1]) < 1e-12):
                bad.append(f'ntime={ntime} maxlag={ml} axis {lags}')
        gb.run('xcorr', 'X.rsf', 'out=cf.rsf', 'device=cpu', passive=True)
        gb.run('xcorr', 'X.rsf', 'out=ct.rsf', 'domain=time', 'device=cpu', passive=True)
        cf, _ = gb.read('cf.rsf')
        ct, _ = gb.read('ct.rsf')
        lmax  = (ntime - 1) // 2
        irf   = np.fft.irfft(cf.astype('=c16'), n=ntime, axis=-1)
        lag   = [(l + ntime) % ntime for l in range(-lmax, lmax + 1)]
        worst = max(worst, float(np.abs(ct - irf[..., lag]).max() / np.abs(ct).max()))
    gb.write('m2.rsf', np.array([1, 1]), [gb.axis(2)], fmt='native_int')
    rc2, _ = gb.run('xcorr', 'X.rsf', 'out=cm.rsf', 'masters=m2.rsf', 'device=cpu', passive=True)
    cm, fm = gb.read('cm.rsf')
    twice_ok = rc2 == 0 and np.array_equal(cm[0, 0], cm[0, 1]) and fm.header.get('xcorr_sym') == '0'
    gb.write('m3.rsf', np.array([0, 2]), [gb.axis(2)], fmt='native_int')
    rc3, _ = gb.run('xcorr', 'X.rsf', 'out=cm.rsf', 'masters=m3.rsf', 'device=cpu', passive=True)
    gb.write('m4.rsf', np.array([-1]), [gb.axis(1)], fmt='native_int')
    rc4, _ = gb.run('xcorr', 'X.rsf', 'out=cm.rsf', 'masters=m4.rsf', 'device=cpu', passive=True)
    ok = worst < 1e-6 and not bad and twice_ok and rc3 != 0 and rc4 != 0
    return verdict(ok, f'xcorr lag axis at fft1_n 7..10 and maxlag 1..20 against the direct circular correlation: worst rel err {worst:.1e}; axis faults {bad or "none"}; time equals irfft of freq; masters named twice gives two equal rows with the shortcut off {twice_ok}; out of range and negative refused {rc3 != 0 and rc4 != 0}')


if __name__ == '__main__':
    sys.exit(main())
