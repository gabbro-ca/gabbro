#!/usr/bin/env python3
# the slant-stack example's claim, checked on the flow's outputs.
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
'''
the slant-stack example's claim, checked on the flow's outputs.

Each linear event of the gather focuses to a point of the tau-p panel
at its own intercept and slope, within one sample and one slope step,
and the point holds at least PEAK_MIN of the event's amplitude times
the number of traces, since every trace adds in phase there; and
slant inv=y is the adjoint of slant: <L x, y> equals <x, L' y> to
DOT_TOL. Run after gb run, in the flow's directory; exits 1 when any
claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

PEAK_MIN = 0.9      # least focus, a fraction of nx times the event amplitude
SEARCH_T = 10       # [samples] search half-width in time around an event
SEARCH_P = 5        # [slope steps] search half-width in slope around an event
DOT_TOL  = 1e-5     # relative tolerance of the dot-product test


def report(name, ok, detail):
    '''print one claim's verdict.

    Args:
        name   : what is claimed
        ok     : whether it holds
        detail : the numbers behind the verdict

    Returns:
        ok
    '''
    print(f'{"ok  " if ok else "FAIL"} {name}: {detail}')
    return ok


def load(path):
    '''(array in numpy order, float64, axes in rsf order).'''
    f = gabbro.open(path)
    return np.asarray(f.array, dtype=np.float64), f.axes


def main():
    c           = CFG
    ok          = True
    panel, axes = load('taup.rsf')
    at, ap      = axes[0], axes[1]

    ## every event focuses at its own intercept and slope
    for tau, p, amp in zip(c['tau'], c['p'], c['amp']):
        it     = round((tau - at.o) / at.d)
        ip     = round((p - ap.o) / ap.d)
        lo_p   = max(ip - SEARCH_P, 0)
        lo_t   = max(it - SEARCH_T, 0)
        box    = np.sign(amp) * panel[lo_p:ip + SEARCH_P + 1,
                                      lo_t:it + SEARCH_T + 1]
        jp, jt = np.unravel_index(int(np.argmax(box)), box.shape)
        peak   = float(box[jp, jt])
        want   = PEAK_MIN * c['nx'] * abs(amp)
        near   = abs(lo_t + jt - it) <= 1 and abs(lo_p + jp - ip) <= 1
        ok    &= report(f'event tau={tau} s, p={p} s/km',
                        near and peak >= want,
                        f'focus at tau={at.o + (lo_t + jt) * at.d:.3f} s, '
                        f'p={ap.o + (lo_p + jp) * ap.d:.3f} s/km, '
                        f'{peak:.2f} high; want within one sample and one '
                        f'slope step, at least {want:.2f}')

    ## the adjoint: <L x, y> = <x, L' y>
    x, _   = load('x.rsf')
    y, _   = load('y.rsf')
    lx, _  = load('lx.rsf')
    lty, _ = load('lty.rsf')
    lhs    = float(np.sum(lx * y))
    rhs    = float(np.sum(x * lty))
    rel    = abs(lhs - rhs) / max(abs(lhs), abs(rhs))
    ok &= report('dot-product test', rel <= DOT_TOL,
                 f'<L x, y> = {lhs:.6f}, <x, L\' y> = {rhs:.6f}, relative '
                 f'difference {rel:.1e}, at most {DOT_TOL:.0e}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
