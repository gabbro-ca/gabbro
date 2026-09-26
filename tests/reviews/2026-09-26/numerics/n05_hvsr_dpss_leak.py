# !/usr/bin/env python3 finding N5: hvsr accepts ntaper above 2 nw - 1 and nw at or above n1/2 without a word, and the extra tapers are leakage-dominated.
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
## finding N5: hvsr accepts ntaper above 2 nw - 1 and nw at or above
## n1/2 without a word, and the extra tapers are leakage-dominated.
## convention (Thomson 1982; Percival and Walden 1993 sect. 7.1): the
## number of usable Slepian tapers is at most 2 NW - 1; a taper whose
## band concentration is below about 0.9 estimates leakage. exits 0
## when the tool refuses or warns on ntaper=5 nw=1 and on nw=200 for
## n1=256, 1 when it runs silently.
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


def concentration(t, W):
    S = np.abs(np.fft.rfft(t, 8 * len(t))) ** 2
    f = np.fft.rfftfreq(8 * len(t))
    return float(S[f <= W].sum() / S.sum())


def main():
    a   = parse()
    gb  = Gb(a.build, a.passive)
    rng = np.random.default_rng(4)
    n3, n2, n1, d1 = 6, 1, 256, 0.01
    z  = rng.standard_normal((n3, n2, n1))
    ax = [gb.axis(n1, d1, 0.0, 'Time', 's'), gb.axis(n2), gb.axis(n3)]
    gb.write('z.rsf', z, ax)
    gb.write('h.rsf', 2 * z, ax)
    rc1, err1 = gb.run('hvsr', 'z.rsf', 'h1=h.rsf', 'h2=h.rsf', 'out=hv.rsf', 'nw=1', 'ntaper=5',
                       'fmin=1', 'fmax=45', 'sthr=1e9', 'taperout=tap.rsf', 'device=cpu', passive=True)
    conc = []
    if rc1 == 0:
        T = gb.read('tap.rsf')[0]
        conc = [round(concentration(t, 1.0 / n1), 4) for t in T]
    rc2, err2 = gb.run('hvsr', 'z.rsf', 'h1=h.rsf', 'h2=h.rsf', 'out=hv2.rsf', 'nw=200', 'ntaper=2',
                       'fmin=1', 'fmax=45', 'sthr=1e9', 'device=cpu', passive=True)
    said1 = rc1 != 0 or 'taper' in err1.lower()
    said2 = rc2 != 0 or 'nw' in err2.lower()
    ok = said1 and said2
    return verdict(ok, f'hvsr nw=1 ntaper=5: rc {rc1}, stderr {err1[:40]!r}, taper concentrations {conc} (2NW-1 = 1 usable); nw=200 on n1=256 (W > 1/2): rc {rc2}, stderr {err2[:40]!r}')


if __name__ == '__main__':
    sys.exit(main())
