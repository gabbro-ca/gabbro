# fixture F11, dispersion: a Ricker plane wave built in the time domain with delay |x|/c0 (Park, Miller and Xia 1998 image a delay that grows with offset), so the fixture shares no spectral construction with the tool.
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
fixture F11, dispersion: a Ricker plane wave built in the time domain
with delay |x|/c0 (Park, Miller and Xia 1998 image a delay that
grows with offset), so the fixture shares no spectral construction
with the tool. the panel must peak at c0 with coherence one at every
band frequency; the time-reversed wave (arriving earlier at larger
offset) must not be imaged; negative offsets image as their
magnitudes; all-zero offsets are refused. exits 0 when all hold.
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


def ricker(tt, f0=15.0):
    q = (np.pi * f0 * tt) ** 2
    return (1 - 2 * q) * np.exp(-q)


def main():
    a  = parse()
    gb = Gb(a.build, a.passive)
    n1, dt, nx, dx, c0 = 1024, 0.004, 24, 10.0, 300.0
    t = np.arange(n1) * dt
    x = np.arange(nx) * dx + 20.0
    ax = [gb.axis(n1, dt, 0.0, 'Time', 's'), gb.axis(nx, dx, 20.0, 'Offset', 'm')]
    grid = ['vmin=100', 'vmax=600', 'nv=501', 'fmin=5', 'fmax=30']
    gb.write('g.rsf', np.stack([ricker(t - 0.5 - xx / c0) for xx in x]), ax)
    gb.run('dispersion', *grid, 'g.rsf', 'p.rsf')
    p, f = gb.read('p.rsf')
    v    = f.axes[1].o + f.axes[1].d * np.arange(f.axes[1].n)
    pick = v[p.argmax(0)]
    gb.write('gr.rsf', np.stack([ricker(t - 0.5 + xx / c0) for xx in x]), ax)
    gb.run('dispersion', *grid, 'gr.rsf', 'pr.rsf')
    pr, fr = gb.read('pr.rsf')
    ## the panel divides by the traces present (review 4.3), and the
    ## reversed gather's far traces are exact zeros, so its not-imaged
    ## bound 0.7 on the old n2 scale is 0.7 n2 / live on the new one
    live = int(float(fr.header.get('dispersion_live', nx)))
    gb.write('xn.rsf', -x, [gb.axis(nx, 1.0, 0.0, None, 'm')])
    gb.run('dispersion', *grid, 'x=xn.rsf', 'g.rsf', 'pn.rsf')
    pn, _ = gb.read('pn.rsf')
    gb.write('x0.rsf', np.zeros(nx), [gb.axis(nx, 1.0, 0.0, None, 'm')])
    rc, err = gb.run('dispersion', *grid, 'x=x0.rsf', 'g.rsf', 'p0.rsf')
    ok = (np.abs(pick - c0).max() < 1e-6 and p.max(0).min() > 1 - 1e-6 and pr.max(0).max() < 0.7 * nx / live
          and np.abs(pn - p).max() < 1e-6 and rc != 0)
    return verdict(ok, f'dispersion on a time-domain Ricker plane wave at {c0:.0f} m/s: picks {pick.min():.1f}..{pick.max():.1f}, coherence at the peak {p.max(0).min():.6f}; reversed wave peak coherence {pr.max(0).max():.3f} over {live} live traces (not imaged below {0.7 * nx / live:.3f}); negative offsets equal positive to {np.abs(pn-p).max():.1e}; all-zero offsets refused {rc != 0}')


if __name__ == '__main__':
    sys.exit(main())
