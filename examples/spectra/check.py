#!/usr/bin/env python3
# the spectra example's claim, checked on the flow's outputs.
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
the spectra example's claim, checked on the flow's outputs.

fft1 gives nt/2 + 1 bins at 1/(nt dt) apart and inv=y gives the trace
back; each tone stands at its own frequency with its own amplitude,
read either from |X| or from the psd; the noise floor of the psd is
the white-noise level 2 var dt; and the psd obeys Parseval, its sum
times the bin width being the trace's mean square. Run after gb run,
in the flow's directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

TONE_TOL  = 0.05    # relative tolerance on a tone's amplitude
FLOOR_TOL = 0.15    # relative tolerance on the mean noise floor
FLOOR_GAP = 5       # [bins] bins around a tone left out of the floor
PARSEVAL  = 1e-5    # relative tolerance on Parseval's identity
ROUND     = 1e-5    # round-trip error, a fraction of the peak amplitude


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
    '''(values, axis 1) of a one-trace rsf file.'''
    f = gabbro.open(path)
    return np.asarray(f.array).reshape(-1), f.axes[0]


def main():
    c        = CFG
    ok       = True
    sig, at  = load('signal.rsf')
    spec, af = load('spectrum.rsf')
    back, ab = load('back.rsf')
    psd, ap  = load('psd.rsf')
    sig      = sig.astype(np.float64)
    df       = 1 / (c['nt'] * c['dt'])

    ## the transform's axis, and the way back
    got  = (af.n, af.d, af.o)
    want = (c['nt'] // 2 + 1, df, 0.0)
    ok  &= report('spectrum axis', got[0] == want[0]
                  and np.allclose(got[1:], want[1:], rtol=1e-9, atol=0),
                  f'(n1, d1, o1) = {got}, want {want}')
    err  = float(np.max(np.abs(back - sig))) / float(np.max(np.abs(sig)))
    ok  &= report('fft1 then fft1 inv=y', err <= ROUND
                  and (ab.n, ab.d, ab.o) == (at.n, at.d, at.o),
                  f'largest error {err:.2e} of the peak, at most {ROUND:.0e}; '
                  f'axis {(ab.n, ab.d, ab.o)}, want {(at.n, at.d, at.o)}')

    ## each tone at its own bin, with its own amplitude
    tones = [round(fr / df) for fr in c['freq']]
    loud  = []
    for k in np.argsort(-psd):
        if all(abs(int(k) - j) > FLOOR_GAP for j in loud):
            loud.append(int(k))
        if len(loud) == len(tones):
            break
    ok &= report('the loudest bins', sorted(loud) == sorted(tones),
                 f'{[k * df for k in sorted(loud)]} Hz, want {c["freq"]}')
    for fr, a, k in zip(c['freq'], c['amp'], tones):
        a_fft = 2 * abs(spec[k]) / c['nt']
        a_psd = float(np.sqrt(2 * psd[k] * df))
        ok   &= report(f'tone at {fr} Hz', abs(a_fft / a - 1) <= TONE_TOL
                       and abs(a_psd / a - 1) <= TONE_TOL,
                       f'amplitude {a_fft:.4f} from |X|, {a_psd:.4f} from '
                       f'the psd, want {a} within {TONE_TOL:.0%}')

    ## the noise floor, away from the tones and the two end bins
    quiet = np.ones(ap.n, dtype=bool)
    quiet[[0, -1]] = False
    for k in tones:
        quiet[max(k - FLOOR_GAP, 0):k + FLOOR_GAP + 1] = False
    floor = float(np.mean(psd[quiet]))
    want  = 2 * c['var'] * c['dt']
    ok   &= report('noise floor', abs(floor / want - 1) <= FLOOR_TOL,
                   f'{floor:.3e} per Hz over {int(quiet.sum())} bins, want '
                   f'2 var dt = {want:.3e} within {FLOOR_TOL:.0%}')

    ## Parseval: power summed over frequency is the mean square
    total = float(np.sum(psd, dtype=np.float64)) * ap.d
    msq   = float(np.mean(sig ** 2))
    ok   &= report('Parseval', abs(total / msq - 1) <= PARSEVAL,
                   f'sum(psd) df = {total:.6f}, mean square {msq:.6f}, '
                   f'within {PARSEVAL:.0e}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
