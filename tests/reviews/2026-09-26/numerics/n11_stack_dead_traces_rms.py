# finding N11 (extends 3.12 of the first review, which named op=mean): stack op=rms also divides by the full trace count, dead traces included, and there is no median or fold-aware mode.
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
finding N11 (extends 3.12 of the first review, which named op=mean):
stack op=rms also divides by the full trace count, dead traces
included, and there is no median or fold-aware mode. convention: a
stack's normalisation counts live traces (Yilmaz 2001, ch. 4, the
fold); a dead trace carries no information. exits 0 when rms over
[1 2 3], [0 0 0], [3 2 1] at sample 0 equals sqrt((1+9)/2) under the
tool's live-count mode (count=live, the ruling of 2026-09-26) and a
median op runs, 1 otherwise.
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
    a  = parse()
    gb = Gb(a.build, a.passive)
    g  = np.array([[1, 2, 3], [0, 0, 0], [3, 2, 1]], dtype='=f4')
    gb.write('s.rsf', g, [gb.axis(3), gb.axis(3)])
    got = {}
    for op in ('mean', 'rms', 'median'):
        rc, err = gb.run('stack', f'op={op}', 'count=live', 's.rsf', 'st.rsf')
        got[op] = gb.read('st.rsf')[0].ravel() if rc == 0 else f'refused ({err[:30]})'
    rms_live = float(np.sqrt((1 + 9) / 2))
    ok = (isinstance(got['rms'], np.ndarray) and np.isclose(got['rms'][0], rms_live)
          and isinstance(got['median'], np.ndarray))
    return verdict(ok, f'stack count=live of [1 2 3], [0 0 0], [3 2 1]: mean {got["mean"]} (live-trace mean 2 2 2), rms {got["rms"]} (live-trace rms {rms_live:.4f} 2 {rms_live:.4f}), median {got["median"]}')


if __name__ == '__main__':
    sys.exit(main())
