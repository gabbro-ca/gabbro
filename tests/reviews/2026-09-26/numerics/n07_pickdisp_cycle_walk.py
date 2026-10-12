# finding N7: pickdisp tier 1 walks off by whole cycles on a long pair where the cycle jump falls below the proximity floor sigmin=50 m/s, and reports the walked curve with quality near one; tier 2 also mispicks the longest pair.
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
finding N7: pickdisp tier 1 walks off by whole cycles on a long pair
where the cycle jump falls below the proximity floor sigmin=50 m/s,
and reports the walked curve with quality near one; tier 2 also
mispicks the longest pair. fixture: a diffuse-field volume whose
symmetric spectrum is w(f) J0(2 pi f r / c(f)) (Aki 1957) for the
exact c(f) = 1800 - 60 f, four stations on a line at 0, 1.5, 4.5 and
10.5 km, the exact curve as ref=. the causal branch of that volume
carries the far-field phase -(k r - pi/4), so tier 1's expected bias
is +1/(8 r/lambda) (finding 3.1 of the first review, known); a miss
of several times that bias is a cycle walk. exits 0 when every pair's
picks sit within 3 times the pi/4 prediction plus one percent of
c(f) at every picked column, 1 otherwise.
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


from scipy.special import j0


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n1, dt = 4001, 0.004
    o1, i0 = -(n1 // 2) * dt, n1 // 2
    f    = np.fft.rfftfreq(n1, dt)
    c_of = lambda ff: 1800.0 - 60.0 * ff
    band = (f >= 1.0) & (f <= 8.0)
    w    = np.zeros_like(f)
    w[band] = np.sin(np.pi * (f[band] - 1) / 7) ** 2
    recs = np.array([[0.0, 0.0], [1500.0, 0.0], [4500.0, 0.0], [10500.0, 0.0]])
    nr   = len(recs)
    vol  = np.zeros((nr, nr, n1))
    for m in range(nr):
        for r in range(nr):
            if m == r:
                continue
            rr = np.hypot(*(recs[r] - recs[m]))
            S  = w * j0(2 * np.pi * f * rr / np.where(f > 0, c_of(f), 1.0))
            u  = np.fft.irfft(S, n1)
            tr = np.zeros(n1)
            tr[i0:] = u[:n1 - i0]
            tr[:i0] = u[n1 - i0:]
            vol[m, r] = tr if r > m else tr[::-1]
    gb.write('vol.rsf', vol, [gb.axis(n1, dt, o1, 'Lag', 's'), gb.axis(nr, 1.0, 0.0, 'Receiver', None), gb.axis(nr, 1.0, 0.0, 'Master', None)])
    gb.write('recs.rsf', recs, [gb.axis(2, 1.0, 0.0, None, 'm'), gb.axis(nr, 1.0, 0.0, 'Receiver', None)])
    gb.write('ref.rsf', np.array([[1.0, c_of(1.0)], [8.0, c_of(8.0)]]), [gb.axis(2), gb.axis(2, 1.0, 0.0, 'Point', None)])
    lines, ok = [], True
    ## rulings 33 and 34 of the triage, 2026-09-27: a walked pick is
    ## re-picked on the reference's branch under repick=y, which the
    ## maintainer set in the flows that trust their reference and not in
    ## the tool's default. this reference is the exact curve, the case it
    ## is for, so the fixture asks for it
    for tier in ('1', '2'):
        rc, err = gb.run('pickdisp', 'recs=recs.rsf', 'ref=ref.rsf', 'fmin=1.5', 'fmax=7', 'vmin=800', 'vmax=2500',
                         'nv=681', f'tier={tier}', 'repick=y', 'pairout=po.rsf', 'qout=q.rsf', 'vol.rsf', 'cv.rsf')
        if rc != 0:
            lines.append(f'tier {tier}: rc {rc} {err[-80:]}')
            ok = False
            continue
        cv, fc = gb.read('cv.rsf')
        q,  _  = gb.read('q.rsf')
        po, _  = gb.read('po.rsf')
        fk = fc.axes[0].o + fc.axes[0].d * np.arange(fc.axes[0].n)
        for k in range(cv.shape[0]):
            m, r = int(po[k, 0]), int(po[k, 1])
            rr   = np.hypot(*(recs[r] - recs[m]))
            sel  = cv[k] > 0
            if not sel.any():
                continue
            ct   = c_of(fk[sel])
            rel  = (cv[k][sel] - ct) / ct
            pred = ct / (8.0 * rr * fk[sel])
            worst = int(np.argmax(np.abs(rel) - 3 * pred))
            bad   = bool(np.abs(rel[worst]) > 3 * pred[worst] + 0.01)
            ok    = ok and not bad
            lines.append(f'tier {tier} pair ({m},{r}) r={rr:.0f} m: {int(sel.sum())} cols, worst miss {rel[worst]*100:+.1f} percent at {fk[sel][worst]:.2f} Hz where the pi/4 bias predicts {pred[worst]*100:+.2f} percent, mean quality {q[k][sel].mean():.2f}' + (' <- cycle walk' if bad else ''))
    return verdict(ok, 'pickdisp on the J0 synthetic with the exact reference: ' + ' | '.join(lines))


if __name__ == '__main__':
    sys.exit(main())
