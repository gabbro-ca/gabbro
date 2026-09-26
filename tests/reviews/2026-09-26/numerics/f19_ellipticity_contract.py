# !/usr/bin/env python3 fixture F19, ellipticity's header contract: what it requires of an xcorr volume and what it does when a key is absent or wrong.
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
## fixture F19, ellipticity's header contract: what it requires of an
## xcorr volume and what it does when a key is absent or wrong. the
## checked contract: xcorr_blocks with ZR, RZ, ZZ; xcorr_rotate=1;
## xcorr_decon=0; fft1_n consistent with n1 under side=; refusals
## before any output. also recorded: a coherency volume passes (3.6 of
## the first review, known) and o1 is not read. exits 0 when the
## documented refusals fire and a good volume runs.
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
    rng = np.random.default_rng(11)
    NINE = ['RR', 'RT', 'RZ', 'TR', 'TT', 'TZ', 'ZR', 'ZT', 'ZZ']
    nm, nr, nf, ntime = 3, 3, 6, 10
    V = (rng.standard_normal((9, nm, nr, nf)) + 1j * rng.standard_normal((9, nm, nr, nf)))
    base = {'fft1_n': ntime, 'xcorr_blocks': ','.join(NINE), 'xcorr_rotate': 1, 'xcorr_decon': 0}

    def vol(keys, nblk=9, o1=0.0):
        return gb.write('v.rsf', V[:nblk], [gb.axis(nf, 0.1, o1, 'Frequency', 'Hz'), gb.axis(nr), gb.axis(nm), gb.axis(nblk)], fmt='native_complex', keys=keys)

    results = {}
    cases = [('good',                base, [], 0),
             ('rotate absent',       {k: v for k, v in base.items() if k != 'xcorr_rotate'}, [], 1),
             ('decon absent',        {k: v for k, v in base.items() if k != 'xcorr_decon'}, [], 1),
             ('decon=1',             dict(base, xcorr_decon=1), [], 1),
             ('blocks absent',       {k: v for k, v in base.items() if k != 'xcorr_blocks'}, [], 1),
             ('no ZZ',               dict(base, xcorr_blocks=','.join(NINE[:-1] + ['ZQ'])), [], 1),
             ('fft1_n absent, side=causal', {k: v for k, v in base.items() if k != 'fft1_n'}, ['side=causal'], 1),
             ('fft1_n mismatch, side=causal', dict(base, fft1_n=14), ['side=causal'], 1),
             ('fft1_n odd 11, side=acausal', dict(base, fft1_n=11), ['side=acausal'], 0),
             ('coherency volume (3.6 known)', dict(base, xcorr_norm='coherency'), [], None),
             ('o1 = 0.3', base, [], None)]
    ok = True
    for label, keys, extra, want in cases:
        vol(keys, o1=0.3 if label.startswith('o1') else 0.0)
        rc, err = gb.run('ellipticity', 'v.rsf', 'out=al.rsf', *extra, passive=True)
        results[label] = rc
        if want is not None and (rc != 0) != (want != 0):
            ok = False
    vol(dict(base, xcorr_blocks='RR,RT,TR,TT'), nblk=4)
    rc, err = gb.run('ellipticity', 'v.rsf', 'out=al.rsf', passive=True)
    results['four horizontal blocks'] = rc
    ok = ok and rc != 0
    return verdict(ok, f'ellipticity header contract, exit codes: {results} (a coherency volume and a nonzero o1 pass silently)')


if __name__ == '__main__':
    sys.exit(main())
