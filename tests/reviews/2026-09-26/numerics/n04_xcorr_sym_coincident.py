# finding N4: xcorr rotate=y sym=y fills the swapped rows of the blocks with one horizontal component (RZ, TZ, ZR, ZT) with the wrong sign when two distinct stations share one coordinate, because atan2(0, 0) = 0 for both orders and the swap does not turn the azimuth by 180 degrees as the involution assumes (spec sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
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
'''
finding N4: xcorr rotate=y sym=y fills the swapped rows of the
blocks with one horizontal component (RZ, TZ, ZR, ZT) with the
wrong sign when two distinct stations share one coordinate, because
atan2(0, 0) = 0 for both orders and the swap does not turn the
azimuth by 180 degrees as the involution assumes (spec sect. 4).
also: the pair azimuth of a coincident pair defaults to east with
no message. exits 0 when sym=y equals sym=n on every block, or when
both runs refuse the coincident pair by name; 1 otherwise.
'''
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
        err = '\n'.join(l for l in p.stderr.splitlines() if 'is under GB_DATAPATH' not in l)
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
    rng = np.random.default_rng(7)
    ntime, nfreq, nr = 16, 9, 3
    ax  = [gb.axis(nfreq, 1.0 / ntime, 0.0, 'Frequency', 'Hz'), gb.axis(nr), gb.axis(nr)]
    for nm in 'NEZ':
        X = (rng.standard_normal((nr, nr, nfreq)) + 1j * rng.standard_normal((nr, nr, nfreq)))
        gb.write(f'{nm}.rsf', X, ax, fmt='native_complex', keys={'fft1_n': ntime})
    recs = np.array([[0.0, 0.0], [0.0, 0.0], [100.0, 50.0]], dtype='=f4')
    gb.write('recs.rsf', recs, [gb.axis(2, 1.0, 0.0, None, 'm'), gb.axis(nr)])
    rn, en = gb.run('xcorr', 'N.rsf', 'E.rsf', 'Z.rsf', 'rotate=y', 'recs=recs.rsf', 'out=cn.rsf', 'sym=n', 'device=cpu', passive=True)
    ry, ey = gb.run('xcorr', 'N.rsf', 'E.rsf', 'Z.rsf', 'rotate=y', 'recs=recs.rsf', 'out=cy.rsf', 'sym=y', 'device=cpu', passive=True)
    ## a refusal of the coincident pair under both sym= settings is the
    ## other correct outcome: no block can then carry the wrong sign.
    if rn != 0 or ry != 0:
        ok = rn != 0 and ry != 0 and 'one point' in en and 'one point' in ey
        return verdict(ok, f'xcorr rotate=y, stations 0 and 1 coincident: sym=n rc {rn}, sym=y rc {ry}, stderr {en!r}')
    cn, _ = gb.read('cn.rsf')
    cy, _ = gb.read('cy.rsf')
    names = [i + j for i in 'RTZ' for j in 'RTZ']
    diff  = {nm: float(np.abs(cy[b] - cn[b]).max() / np.abs(cn[b]).max()) for b, nm in enumerate(names)}
    bad   = [nm for nm in names if diff[nm] > 1e-5]
    ok    = not bad
    return verdict(ok, f'xcorr rotate=y, stations 0 and 1 coincident: blocks where sym=y differs from sym=n: {bad} with max relative difference {max(diff.values()):.2f} (distinct stations: every block agrees)')


if __name__ == '__main__':
    sys.exit(main())
