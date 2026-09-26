# spiking deconvolution of a trace whose wavelet is known.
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
spiking deconvolution of a trace whose wavelet is known: the
reflectivity comes back.

The reflectivity is seeded white noise; the wavelet is the impulse
response of a damped resonance, h_k = rho^k sin(w (k+1)) / sin(w),
which is minimum phase and rings at w / (2 pi dt). Both are made
inside the flow, by noise and by math, and convolve makes the trace.
deco with gap=1 designs a prediction filter from the trace's own
autocorrelation, and its prediction error is the part of each sample
the past could not foresee, which here is the reflectivity.

    gb plan --tree
    gb run
    python3 check.py
'''
import math

from gabbro import tools as T

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 2000,               # samples in the trace
    'dt'    : 0.004,              # [s] sample interval
    'seed'  : 7,                  # reflectivity seed
    'var'   : 1.0,                # reflectivity variance
    'rho'   : 0.9,                # damping of the resonance, per sample
    'fres'  : 30.0,               # [Hz] resonance of the wavelet
    'nw'    : 120,                # samples kept of the wavelet
    'nf'    : 10,                 # prediction filter taps
    'gap'   : 1,                  # [samples] prediction distance: 1 is spiking
    'eps'   : 0.001,              # prewhitening
}


def build(f):
    '''declare the reflectivity, the wavelet, the trace, and its
    deconvolution.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    w    = 2 * math.pi * c['fres'] * c['dt']
    k    = f"(x1/{c['dt']})"
    refl = f.run('refl.rsf', pipeline=[
        T.spike(n1=c['nt'], d1=c['dt'], mag=0),
        T.noise(seed=c['seed'], var=c['var'])])
    wav  = f.run('wavelet.rsf', pipeline=[
        T.math(n1=c['nw'], d1=c['dt'],
               result=f"{c['rho']}^{k}*sin({w}*({k}+1))/sin({w})")])
    data = f.run('trace.rsf', inputs=[refl, wav], pipeline=[T.convolve()])
    deco = f.run('deco.rsf', inputs=[data], pipeline=[
        T.deco(nf=c['nf'], gap=c['gap'], eps=c['eps'])])
    f.result('deconvolution', [data, deco])
