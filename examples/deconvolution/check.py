#!/usr/bin/env python3
# the deconvolution example's claim, checked on the flow's outputs.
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
the deconvolution example's claim, checked on the flow's outputs.

The wavelet starts with 1 and is minimum phase, so the trace's
prediction error is exactly its reflectivity once the prediction
filter is right: spiking deconvolution gives back a trace whose
correlation with the reflectivity is at least CORR_MIN (the trace
itself scores h0 / |h|, far below) and whose rms is the
reflectivity's to within RMS_TOL. Run after gb run, in the flow's
directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

CORR_MIN = 0.99     # least correlation of the output with the reflectivity
RMS_TOL  = 0.02     # relative tolerance on the output's rms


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


def corr(a, b):
    '''the correlation coefficient of two traces, about zero.'''
    return float(np.dot(a, b) / np.sqrt(np.dot(a, a) * np.dot(b, b)))


def main():
    ok   = True
    refl = load('refl.rsf')
    wav  = load('wavelet.rsf')
    data = load('trace.rsf')
    deco = load('deco.rsf')

    c_in  = corr(data, refl)
    c_out = corr(deco, refl)
    print(f'     the trace correlates {c_in:.3f} with the reflectivity; '
          f'h0 / |h| = {wav[0] / np.linalg.norm(wav):.3f}')
    ok &= report('deconvolved against reflectivity', c_out >= CORR_MIN,
                 f'correlation {c_out:.4f}, at least {CORR_MIN}')
    rms = float(np.sqrt(np.mean(deco ** 2)) / np.sqrt(np.mean(refl ** 2)))
    ok &= report('deconvolved rms', abs(rms - 1) <= RMS_TOL,
                 f'{rms:.4f} of the reflectivity\'s, within {RMS_TOL:.0%}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
