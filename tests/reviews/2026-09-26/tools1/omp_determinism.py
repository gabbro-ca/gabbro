# ADR 0018 check: every threaded tool in the registry (bandpass, detrend, fft1, psd, scale, winselect) must write the same bytes at any thread count.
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
'''
ADR 0018 check: every threaded tool in the registry (bandpass, detrend,
fft1, psd, scale, winselect) must write the same bytes at any thread
count. the input carries NaN, Inf, denormals and ordinary values on a
trace count that does not divide the thread count (n2=37, n3=5), and
the outputs at OMP_NUM_THREADS unset, 1, 3, 7 and 16, plus
OMP_SCHEDULE=dynamic and OMP_DYNAMIC=true, are compared byte for byte
in both pack layouts. the two reduction-bearing tools that are not
threaded (attr, histogram) are run the same way as a control.

    python3 omp_determinism.py --build <dir>

exits 0 when every tool is byte identical across the sweep, 1 when any
differs, and prints one line per tool either way.
'''
import argparse
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rsfw                                                   # noqa: E402

SHAPE = (64, 37, 5)

## (label, tool, args, input kind)
CASES = [
    ('bandpass fhi=60',            'bandpass',  ['fhi=60'],                          'float'),
    ('bandpass flo=5 fhi=40',      'bandpass',  ['flo=5', 'fhi=40'],                 'float'),
    ('detrend spline',             'detrend',   ['knot=0.05'],                       'float'),
    ('detrend gauss npass=2',      'detrend',   ['type=gauss', 'smooth=0.02', 'npass=2'], 'float'),
    ('detrend mem=0.0001',         'detrend',   ['knot=0.05', 'mem=0.0001'],         'float'),
    ('fft1',                       'fft1',      [],                                  'float'),
    ('fft1 n1=100 opt=y',          'fft1',      ['n1=100', 'opt=y'],                 'float'),
    ('fft1 inv=y',                 'fft1',      ['inv=y'],                           'spec'),
    ('psd',                        'psd',       [],                                  'float'),
    ('psd taper=none',             'psd',       ['taper=none'],                      'float'),
    ('scale axis=1',               'scale',     ['axis=1'],                          'float'),
    ('scale axis=2',               'scale',     ['axis=2'],                          'float'),
    ('scale dscale=2',             'scale',     ['dscale=2'],                        'float'),
    ('winselect keep=50',          'winselect', ['keep=50'],                         'clean'),
    ('winselect stat=stalta lta=3', 'winselect', ['keep=50', 'stat=stalta', 'lta=3'], 'clean'),
    ('winselect keep=50 nan',      'winselect', ['keep=50'],                         'float'),
    ('attr json=y (control)',      'attr',      ['json=y'],                          'float'),
    ('histogram n1=33 (control)',  'histogram', ['n1=33', 'min=-3', 'max=3'],        'clean'),
]

ENVS = [
    ('unset',      {}),
    ('1',          {'OMP_NUM_THREADS': '1'}),
    ('3',          {'OMP_NUM_THREADS': '3'}),
    ('7',          {'OMP_NUM_THREADS': '7'}),
    ('16',         {'OMP_NUM_THREADS': '16'}),
    ('7 dynamic',  {'OMP_NUM_THREADS': '7', 'OMP_SCHEDULE': 'dynamic,1'}),
    ('16 dyn',     {'OMP_NUM_THREADS': '16', 'OMP_DYNAMIC': 'true'}),
]


def hostile_values(shape, seed=20260926, nonfinite=True):
    '''ordinary gaussian values with denormals and huge values, and
    with NaN, Inf, -Inf unless nonfinite is off, on a fixed pattern.'''
    rng = np.random.default_rng(seed)
    n   = int(np.prod(shape))
    v   = rng.standard_normal(n).astype('<f4')
    if nonfinite:
        v[::97]   = np.float32('nan')
        v[5::131] = np.float32('inf')
        v[9::173] = np.float32('-inf')
    v[3::53]  = np.float32(1e-40)
    v[7::59]  = np.float32(-1e-41)
    v[11::61] = np.float32(1e38)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=str(Path(__file__).resolve().parents[4] / 'build-make'))
    ap.add_argument('--work',  default=str(HERE.parent / 'work' / 'omp'))
    a  = ap.parse_args()
    build = Path(a.build)
    work  = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    dp    = work / 'datapath'
    dp.mkdir(exist_ok=True)
    base_env = {k: v for k, v in os.environ.items()
                if not k.startswith('OMP_')}
    base_env['GB_DATAPATH'] = str(dp)

    src = str(work / 'in.rsf')
    rsfw.write_packed(src, rsfw.base_keys(SHAPE, d=[0.004, 1, 1]),
                      hostile_values(SHAPE).tobytes())
    clean = str(work / 'clean.rsf')
    rsfw.write_packed(clean, rsfw.base_keys(SHAPE, d=[0.004, 1, 1]),
                      hostile_values(SHAPE, nonfinite=False).tobytes())
    spec = str(work / 'spec.rsf')
    p = subprocess.run([str(build / 'gbfft1'), src, spec, 'pack=y'],
                       capture_output=True, env=base_env)
    if p.returncode != 0:
        print('cannot make the spectrum:', p.stderr.decode())
        return 1

    bad = 0
    for label, tool, args, kind in CASES:
        inp = {'spec': spec, 'clean': clean}.get(kind, src)
        for layout in ('pack=y', 'pack=n'):
            outs = {}
            fails = {}
            for ename, extra in ENVS:
                env = dict(base_env, **extra)
                tag = f'{tool}_{abs(hash(label)) % 10000}_{ename.replace(" ", "_")}_{layout[-1]}'
                out = work / f'{tag}.rsf'
                for f in (out, Path(str(out) + '@')):
                    if f.exists():
                        f.unlink()
                argv = [str(build / f'gb{tool}')] + args + [inp, layout, '-o', str(out)]
                p = subprocess.run(argv, capture_output=True, env=env, timeout=60)
                if p.returncode != 0:
                    fails[ename] = (p.stderr.decode('utf-8', 'replace').strip().splitlines()[:1]
                                    or [f'rc={p.returncode}'])
                    continue
                if tool in ('attr',):
                    outs[ename] = p.stdout
                    continue
                hdr = out.read_bytes()
                if layout == 'pack=n':
                    ## the header names the mirror path, which is the
                    ## same for every run; the binary is what moves
                    lines  = hdr.decode('utf-8', 'replace').splitlines()
                    inpath = [l for l in lines if l.startswith('in=')][0].split('"')[1]
                    kept   = '\n'.join(l for l in lines if not l.startswith('in='))
                    outs[ename] = kept.encode() + Path(inpath).read_bytes()
                else:
                    outs[ename] = hdr
            if fails and len(fails) == len(ENVS) and len({tuple(v) for v in fails.values()}) == 1:
                msg = next(iter(fails.values()))
                print(f'same  {label:<28} {layout}: refused identically everywhere: {msg}')
                continue
            if fails:
                print(f'FAIL  {label:<28} {layout}: refused at {fails}')
                bad += 1
                continue
            ref = outs['unset']
            diff = [e for e, b in outs.items() if b != ref]
            if diff:
                bad += 1
                sizes = {e: len(b) for e, b in outs.items()}
                print(f'DIFF  {label:<28} {layout}: differs at {diff}; sizes {sizes}')
            else:
                print(f'same  {label:<28} {layout}: {len(ref)} bytes identical at '
                      f'{", ".join(e for e, _ in ENVS)}')
    print('result:', 'byte identical everywhere' if bad == 0 else f'{bad} differences')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
