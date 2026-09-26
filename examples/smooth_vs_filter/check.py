#!/usr/bin/env python3
# the smoothing-and-filtering example's claim, checked on the flow's outputs.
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
the smoothing-and-filtering example's claim, checked on the flow's
outputs.

Each of the three filters is linear and zero phase, so a cosine comes
out as the same cosine scaled by the filter's response at its
frequency. The gain measured from every trace equals the response
from theory to GAIN_TOL: the squared Dirichlet kernel
(sin(pi f r dt) / (r sin(pi f dt)))^2 of triangle smoothing, the
Butterworth 1 / sqrt(1 + (f / fhi)^(2 n)), and the trapezoid's
straight lines. smooth is measured where its window is whole, since
its edges mirror; bandpass and filter act on the whole trace, and
every tone sits on the transform's grid, so all of it is used. Run
after gb run, in the flow's directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG, gains, responses                      # noqa: E402

GAIN_TOL = 1e-4     # largest difference between measured and theoretical gain
QUOTE    = 90.0     # [Hz] where gains are quoted: smooth's first side lobe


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


def main():
    c     = CFG
    ok    = True
    tones = gabbro.open('tones.rsf')
    ax2   = tones.axes[1]
    freq  = ax2.o + ax2.d * np.arange(ax2.n)
    theo  = responses(freq)
    a     = np.asarray(tones.array, dtype=np.float64)
    edge  = c['rect'] - 1
    iq    = int(np.argmin(np.abs(freq - QUOTE)))
    parts = {'smooth':   ('smooth.rsf',   edge, c['nt'] - edge),
             'bandpass': ('bandpass.rsf', 0,    c['nt']),
             'filter':   ('filter.rsf',   0,    c['nt'])}
    for name, (path, lo, hi) in parts.items():
        b   = np.asarray(gabbro.open(path).array, dtype=np.float64)
        g   = gains(a, b, lo, hi)
        err = float(np.max(np.abs(g - theo[name])))
        ok &= report(f'{name} response', err <= GAIN_TOL,
                     f'largest difference from theory {err:.1e} over '
                     f'{ax2.n} tones, at most {GAIN_TOL:.0e}; gain '
                     f'{round(g[iq], 4) + 0.0:.4f} at {freq[iq]:.1f} Hz')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
