#!/usr/bin/env python3
# the dip example's claim, checked on the flow's outputs.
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
the dip example's claim, checked on the flow's outputs.

dip, run on the noisy panel alone, finds the events' slope: the median
estimate where the events are is p dx / dt samples per trace within
DIP_TOL. Smoothing along that dip keeps at least KEEP_MIN of the
noise-free panel's rms and cuts the noisy panel's error to at most
ERR_MAX of what it was. Smoothing across traces is, for events on
parallel lines, exactly a time filter: the triangle's response
evaluated at f p dx, which check.py applies to the noise-free panel
and holds the tool's output to, within EXACT of the peak, on every
trace whose window is whole. Run after gb run, in the flow's
directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

DIP_TOL  = 0.05     # [samples/trace] tolerance on the median dip
SIGNAL   = 0.1      # least |clean|, a fraction of its peak, where dip is read
KEEP_MIN = 0.95     # least rms kept by smoothing along the dip
ERR_MAX  = 0.5      # most error left by smoothing along the dip, a fraction
EXACT    = 1e-5     # tolerance of the across-trace prediction, of the peak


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
    '''an rsf file as a float64 array, numpy order (trace, sample).'''
    return np.asarray(gabbro.open(path).array, dtype=np.float64)


def rms(a):
    '''the root mean square of an array.'''
    return float(np.sqrt(np.mean(a ** 2)))


def across_prediction(panel, rect, shift, dt):
    '''a panel of events on parallel lines, smoothed across traces by
    a triangle, as the time filter that smoothing is.

    Args:
        panel : the panel, numpy order (trace, sample)
        rect  : triangle half-width plus one, in traces
        shift : [s] time shift from one trace to the next, p dx
        dt    : [s] sample interval

    Returns:
        the panel filtered in time by the triangle's response at
        f shift
    '''
    nt   = panel.shape[1]
    freq = np.fft.rfftfreq(nt, dt)
    arg  = np.pi * freq * shift
    safe = np.where(arg == 0, 1.0, arg)
    resp = np.where(arg == 0, 1.0, (np.sin(rect * safe) /
                                    (rect * np.sin(safe))) ** 2)
    return np.fft.irfft(np.fft.rfft(panel, axis=1) * resp, n=nt, axis=1)


def main():
    c     = CFG
    ok    = True
    clean = load('clean.rsf')
    noisy = load('noisy.rsf')
    whole = slice(c['rect'] - 1, c['nx'] - (c['rect'] - 1))

    ## the dip, where there is signal to read it from
    dip   = load('dip.rsf')
    where = np.abs(clean) >= SIGNAL * np.abs(clean).max()
    got   = float(np.median(dip[where]))
    want  = c['p'] * c['dx'] / c['dt']
    ok   &= report('dip estimate', abs(got - want) <= DIP_TOL,
                   f'median {got:.4f} samples per trace over '
                   f'{int(where.sum())} samples, true {want:.4f}, '
                   f'tolerance {DIP_TOL}')

    ## along the dip: the signal stays and the noise goes
    c_al = load('clean-along.rsf')
    n_al = load('noisy-along.rsf')
    keep = rms(c_al[whole]) / rms(clean[whole])
    ok  &= report('along the dip, signal kept', keep >= KEEP_MIN,
                  f'{keep:.4f} of the rms, at least {KEEP_MIN}')
    e_in = rms(noisy - clean)
    e_al = rms(n_al - clean) / e_in
    e_ac = rms(load('noisy-across.rsf') - clean) / e_in
    ok  &= report('along the dip, error left', e_al <= ERR_MAX,
                  f'{e_al:.3f} of the input error, at most {ERR_MAX}; '
                  f'across traces leaves {e_ac:.3f}')

    ## across traces: a time filter with a known response
    c_ac = load('clean-across.rsf')
    pred = across_prediction(clean[whole], c['rect'], c['p'] * c['dx'],
                             c['dt'])
    err  = float(np.max(np.abs(c_ac[whole] - pred)) / np.abs(clean).max())
    ok  &= report('across traces, a time filter', err <= EXACT,
                  f'largest difference from the predicted filter {err:.1e} '
                  f'of the peak, at most {EXACT:.0e}; it keeps '
                  f'{rms(c_ac[whole]) / rms(clean[whole]):.4f} of the rms')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
