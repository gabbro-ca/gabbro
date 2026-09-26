#!/usr/bin/env python3
# the 3-D f-k example's claim, checked on the flow's outputs.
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
the 3-D f-k example's claim, checked on the flow's outputs.

The transform's three axes are frequency from zero and the two
wavenumbers from minus Nyquist, as documented; at every frequency f
in the band the plane wave's energy peaks at the wavenumbers
(kx, ky) = (-px f, -py f), within one bin on each axis, the sign
being that of the negative exponent both tools use; and the inverse
transforms give the cube back to ROUND of its peak. Run after gb
run, in the flow's directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

ROUND = 1e-5        # round-trip error, a fraction of the peak amplitude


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


def wavenumber_axis(n, d):
    '''(n, d, o) of a shifted wavenumber axis over n samples d apart.'''
    return (n, 1 / (n * d), -(n // 2) / (n * d))


def main():
    c    = CFG
    ok   = True
    fk   = gabbro.open('fk.rsf')
    spec = np.abs(np.asarray(fk.array))
    af, ax, ay = fk.axes

    ## the axes, as the tools document them
    got  = [(a.n, a.d, a.o) for a in (af, ax, ay)]
    want = [(c['nt'] // 2 + 1, 1 / (c['nt'] * c['dt']), 0.0),
            wavenumber_axis(c['nx'], c['dx']),
            wavenumber_axis(c['ny'], c['dy'])]
    same = all(g[0] == w[0]
               and np.allclose(g[1:], w[1:], rtol=1e-9, atol=1e-12)
               for g, w in zip(got, want))
    ok  &= report('f-k axes', same, f'(n, d, o) = {got}, want {want}')

    ## the plane wave sits on the line k = -p f at every frequency
    lo, hi = c['fband']
    worst  = 0.0
    nbins  = 0
    for i in range(af.n):
        f = af.o + i * af.d
        if not lo <= f <= hi:
            continue
        jy, jx = np.unravel_index(int(np.argmax(spec[:, :, i])),
                                  spec.shape[:2])
        kx     = ax.o + jx * ax.d
        ky     = ay.o + jy * ay.d
        off    = max(abs(kx + c['px'] * f) / ax.d,
                     abs(ky + c['py'] * f) / ay.d)
        worst  = max(worst, off)
        nbins += 1
    ok &= report('peak on k = -p f', nbins > 0 and worst <= 1.0,
                 f'{nbins} frequencies from {lo} to {hi} Hz, the peak at '
                 f'most {worst:.2f} bins from (-px f, -py f), want at most 1')

    ## the way back
    cube = np.asarray(gabbro.open('cube.rsf').array, dtype=np.float64)
    back = np.asarray(gabbro.open('back.rsf').array, dtype=np.float64)
    err  = float(np.max(np.abs(back - cube)) / np.max(np.abs(cube)))
    ok  &= report('inverse transforms', err <= ROUND,
                  f'largest error {err:.2e} of the peak, at most {ROUND:.0e}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
