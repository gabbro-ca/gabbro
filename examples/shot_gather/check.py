#!/usr/bin/env python3
# the shot-gather example's claim, checked on the flow's outputs.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the shot-gather example's claim, checked on the flow's outputs.

The window keeps exactly the axes asked for; the bandpass passes the
white noise in the proportion its own Butterworth response predicts,
leaves every reflection at its own time and wraps nothing onto the
end of a trace; the figure is a png of the size asked for. Run after gb run, in the flow's directory; exits
1 when any claim fails.
'''
import struct
import sys
from pathlib import Path

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

NOISE_TOL = 0.03    # relative tolerance on the noise rms ratio
WRAP_TOL  = 1e-3    # the end of a trace against its largest sample
WRAP_WIN  = 0.05    # [s] the end of the trace that must stay empty
PEAK_WIN  = 0.02    # [s] half-width of the search around each reflection
PNG_SIG   = b'\x89PNG\r\n\x1a\n'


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


def rms(a):
    '''the root mean square of an array.'''
    return float(np.sqrt(np.mean(a ** 2)))


def load(path):
    '''(array in numpy order, axes in rsf order) of an rsf file.'''
    f = gabbro.open(path)
    return np.asarray(f.array, dtype=np.float64), f.axes


def butterworth_power(n1, d1, flo, fhi, order):
    '''the mean of |H|^2 over the n1 bins of a trace's discrete
    spectrum, H the product of the low-cut and high-cut responses:
    the fraction of white-noise power the filter passes.

    Args:
        n1    : samples per trace
        d1    : [s] sample interval
        flo   : [Hz] low corner
        fhi   : [Hz] high corner
        order : order of both cuts

    Returns:
        the passed fraction of the noise power
    '''
    freq = np.abs(np.fft.fftfreq(n1, d1))
    with np.errstate(divide='ignore'):
        low = np.where(freq > 0, 1 / (1 + (flo / freq) ** (2 * order)), 0.0)
    high = 1 / (1 + (freq / fhi) ** (2 * order))
    return float(np.mean(low * high))


def main():
    c  = CFG
    ok = True

    ## the window: exactly the axes asked for
    clean, axes = load('clean-wind.rsf')
    noisy, _    = load('noisy-wind.rsf')
    n1   = round(c['tmax'] / c['dt']) + 1
    got  = tuple(v for a in axes[:2] for v in (a.n, a.d, a.o))
    want = (n1, c['dt'], 0.0, c['ntr'], c['dx'], c['ox'])
    ok  &= report('window axes', got[::3] == want[::3]
                  and np.allclose(got, want, rtol=1e-9, atol=0),
                  f'(n1, d1, o1, n2, d2, o2) = {got}, want {want}')

    ## the filter: noise passes as the response predicts
    clean_f, _ = load('clean-wind-filt.rsf')
    noisy_f, _ = load('noisy-wind-filt.rsf')
    n_in  = rms(noisy - clean)
    n_out = rms(noisy_f - clean_f)
    pred  = np.sqrt(butterworth_power(n1, c['dt'], c['flo'], c['fhi'],
                                      c['order']))
    ratio = n_out / n_in
    ok   &= report('noise rms after / before',
                   abs(ratio / pred - 1) <= NOISE_TOL,
                   f'{ratio:.4f}, predicted {pred:.4f} from the response, '
                   f'tolerance {NOISE_TOL:.0%}')
    snr_in  = rms(clean) / n_in
    snr_out = rms(clean_f) / n_out
    print(f'     signal-to-noise ratio {snr_in:.2f} before, {snr_out:.2f} '
          f'after ({20 * np.log10(snr_out / snr_in):+.1f} dB)')

    ## the filter is zero phase: no reflection moves on the near trace
    near = clean_f[0]
    half = round(PEAK_WIN / c['dt'])
    for t0 in c['t0']:
        i0  = round(t0 / c['dt'])
        seg = np.abs(near[i0 - half:i0 + half + 1])
        ipk = i0 - half + int(np.argmax(seg))
        ok &= report(f'reflection at {t0} s', abs(ipk - i0) <= 1,
                     f'peak at {ipk * c["dt"]:.3f} s, want {t0} s within '
                     f'one sample')

    ## the filter wraps nothing: the direct arrival is at t = 0 on the
    ## near trace, and a filter applied to the trace's own spectrum
    ## without padding puts the half of its response that reaches
    ## before zero onto the end of the trace
    nend = round(WRAP_WIN / c['dt'])
    tail = float(np.max(np.abs(near[-nend:])))
    peak = float(np.max(np.abs(near)))
    ok  &= report('no wrap at the end of the near trace',
                  tail <= WRAP_TOL * peak,
                  f'largest of the last {WRAP_WIN} s is {tail / peak:.1e} of '
                  f'the trace\'s largest sample, at most {WRAP_TOL:.0e}')

    ## the figure: a png of the size asked for
    head = Path('shot.png').read_bytes()[:24]
    size = struct.unpack('>II', head[16:24]) if head[:8] == PNG_SIG else None
    want = tuple(round(s * c['dpi']) for s in c['size'])
    ok  &= report('figure', size == want, f'png of {size} pixels, want {want}')

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
