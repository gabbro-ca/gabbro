#!/usr/bin/env python3
# the gain-and-agc example's claim, checked on the flow's outputs.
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
the gain-and-agc example's claim, checked on the flow's outputs.

gain with tpow=1 and epow=alpha gives back the undecayed sine to
EXACT; agc on that constant-amplitude sine gives sqrt(2) level times
the sine to EXACT wherever its window is whole, because the window
spans whole periods of sin^2; and agc on the decaying trace, told
nothing of the decay, brings its envelope to within FLAT of sqrt(2)
level wherever its window is whole, though the input's envelope
falls by more than two orders of magnitude there. Run after gb run,
in the flow's directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

EXACT = 1e-5        # largest error of an identity, float32 data
FLAT  = 0.05        # relative spread allowed in the agc envelope
SINE  = 0.5         # least |sin| at which an envelope sample is read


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
    '''the values of a one-trace rsf file, float64.'''
    return np.asarray(gabbro.open(path).array, dtype=np.float64).reshape(-1)


def main():
    c     = CFG
    ok    = True
    t     = c['ot'] + c['dt'] * np.arange(c['nt'])
    sine  = np.sin(2 * np.pi * c['freq'] * t)
    whole = slice(c['rect'] - 1, c['nt'] - (c['rect'] - 1))
    top   = np.sqrt(2) * c['level']

    ## gain undoes the decay it is told
    err = float(np.max(np.abs(load('gain.rsf') - sine)))
    ok &= report('gain tpow=1 epow=alpha', err <= EXACT,
                 f'largest difference from the sine {err:.1e}, at most '
                 f'{EXACT:.0e}')

    ## agc of a constant amplitude is sqrt(2) level, exactly
    agcg = load('gain-agc.rsf')
    err  = float(np.max(np.abs(agcg[whole] - top * sine[whole])))
    ok  &= report('agc of the gained sine', err <= EXACT,
                  f'largest difference from sqrt(2) level sin {err:.1e}, '
                  f'at most {EXACT:.0e}, where the window is whole')

    ## agc flattens a decay it is not told
    decay       = load('decay.rsf')
    agc         = load('agc.rsf')
    read        = np.zeros(c['nt'], dtype=bool)
    read[whole] = np.abs(sine[whole]) >= SINE
    env_in      = np.abs(decay[read] / sine[read])
    env_out     = np.abs(agc[read] / sine[read]) / top
    spread      = float(np.max(np.abs(env_out - 1)))
    ok         &= report('agc of the decaying trace', spread <= FLAT,
                         f'envelope from {env_out.min():.4f} to '
                         f'{env_out.max():.4f} of sqrt(2) level, within '
                         f'{FLAT:.0%}; the input envelope fell by a factor '
                         f'{env_in.max() / env_in.min():.0f}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
