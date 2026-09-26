#!/usr/bin/env python3
# the velocity-analysis example's claim, checked on the flow's outputs.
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
the velocity-analysis example's claim, checked on the flow's outputs.

In every gather the velocity picked from the semblance scan flattens
every reflection: moveout with the picked velocity and moveout with
the true one differ by at most RES_MAX samples at the farthest
offset. And moveout correction with the picked velocities lines the
reflections up, so the stack keeps at least STACK_MIN of each one's
amplitude at its own time. Run after gb run, in the flow's
directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG, vrms                                  # noqa: E402

RES_MAX   = 0.5     # [samples] most residual moveout at the farthest offset
STACK_MIN = 0.9     # least stacked amplitude, a fraction of the reflection's
PEAK_WIN  = 2       # [samples] search half-width around t0 in the stack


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


def trace(path):
    '''(time axis, values) of a one-trace rsf file.'''
    f   = gabbro.open(path)
    ax  = f.axes[0]
    val = np.asarray(f.array, dtype=np.float64).reshape(-1)
    return ax.o + ax.d * np.arange(ax.n), val


def moveout(t0, x, v):
    '''[s] the time of a reflection at offset x, rms velocity v.'''
    return np.sqrt(t0 ** 2 + (x / v) ** 2)


def main():
    c    = CFG
    xmax = c['ox'] + (c['nx'] - 1) * c['dx']
    ok   = True
    for name in sorted(c['v0']):
        t, vel = trace(f'{name}-vel.rsf')
        _, stk = trace(f'{name}-stack.rsf')
        for t0, amp in zip(c['t0'], c['amp']):
            want = vrms(name, t0)
            got  = float(np.interp(t0, t, vel))
            res  = abs(moveout(t0, xmax, got)
                       - moveout(t0, xmax, want)) / c['dt']
            ok  &= report(f'{name} vrms at {t0} s', res <= RES_MAX,
                          f'picked {got:.4f} km/s, true {want:.4f}: '
                          f'{res:.2f} samples of residual moveout at '
                          f'{xmax:.2f} km, at most {RES_MAX}')
            i0   = round(t0 / c['dt'])
            win  = np.sign(amp) * stk[i0 - PEAK_WIN:i0 + PEAK_WIN + 1]
            peak = float(win.max())
            ok  &= report(f'{name} stack at {t0} s',
                          peak >= STACK_MIN * abs(amp),
                          f'{peak:.3f}, at least {STACK_MIN} of {abs(amp)}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
