#!/usr/bin/env python3
# the quarry-blast example's claims, checked on the record and the flow's outputs.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the quarry-blast example's claims, checked on the record and the
flow's outputs.

The record is the excerpt the README describes: its digest, its axes,
its absolute time, its live traces. winselect drops the window in
which the catalogue puts the blast and keeps the quiet windows the
spectra use; the loudest window is one station's burst, not the
array's. The first arrival comes when a P wave from the catalogued
origin and location reaches the array. The blast stands above the
noise in the passband and not above it. The figures are pngs of the
size asked for. Run after gb run, in the flow's directory, with
GB_EXAMPLE_DATA set as for the run; exits 1 when any claim fails.
'''
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG, p_time, record_path                    # noqa: E402

PICK_K    = 4.0     # an onset is the envelope at this many times its quiet rms
SPEED_TOL = 0.10    # the P speed may be off by this fraction either way
BURST_MIN = 0.5     # a window's energy share that makes it one station's
GAIN_IN   = 2.0     # [dB] the least the blast stands above the noise, passband
GAIN_OUT  = 1.5     # [dB] the most it differs from the noise, 13 to 20 Hz
BAND_OUT  = (13.0, 20.0)    # [Hz] a band above the passband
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


def load(path):
    '''(array in numpy order, axes in rsf order) of an rsf file.'''
    f = gabbro.open(path)
    return np.asarray(f.array, dtype=np.float64), f.axes


def times(a):
    '''the sample coordinates of one axis.'''
    return a.o + a.d * np.arange(a.n)


def onsets(env, t, c):
    '''the first time in the close-up's span at which each live
    trace's envelope reaches PICK_K times its rms over the quiet span.

    Args:
        env : [traces, samples] envelope
        t   : [s] sample times
        c   : the flow's CFG

    Returns:
        [s] array of onsets, nan where a trace never reaches it
    '''
    quiet = (t >= c['o1'] + c['taper'] * c['dt']) & (t <= c['tquiet'])
    span  = (t >= c['tmin']) & (t <= c['tmax'])
    level = np.sqrt(np.mean(env[:, quiet] ** 2, axis=1))
    out   = np.full(env.shape[0], np.nan)
    for i, row in enumerate(env[:, span]):
        hit = np.flatnonzero(row >= PICK_K * level[i])
        if hit.size:
            out[i] = t[span][hit[0]]
    return out


def band_gain(freq, num, den, lo, hi):
    '''[dB] the power of num over den in each 1 Hz band from lo to hi.'''
    edges = np.arange(lo, hi, 1.0)
    return [10 * np.log10(num[(freq >= e) & (freq < e + 1)].mean()
                          / den[(freq >= e) & (freq < e + 1)].mean())
            for e in edges]


def main():
    c  = CFG
    ok = True

    ## the record: the excerpt the README describes
    path   = record_path(c)
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    rec    = gabbro.open(path)
    arr    = np.asarray(rec.array)
    a1, a2 = rec.axes
    live   = np.abs(arr).max(axis=1) > 0
    got    = (a1.n, a1.d, a1.o, a2.n, int(live.sum()), str(rec.epochs[0]))
    want   = (c['nt'], c['dt'], c['o1'], c['ntr'], c['nlive'],
              str(np.datetime64(c['origin'].rstrip('Z'), 'ns')))
    same   = digest == c['sha256']
    ok    &= report('the record', same and got == want,
                    f'sha256 {digest[:12]}... {"as" if same else "not as"} '
                    f'in CFG; (n1, d1, o1, n2, live, epoch1) = {got}, '
                    f'want {want}')

    ## winselect: the blast's window dropped, the quiet ones kept, and
    ## the level the one record.png draws
    rms, wax = load('winrms.rsf')
    kept, _  = load('kept.rsf')
    kept     = set(int(k) for k in kept)
    start    = times(wax[0])
    ends     = start + c['win'] * c['dt']
    tp       = p_time(c)
    blast    = int(np.flatnonzero((start <= tp) & (tp < ends))[0])
    quiet    = set(np.flatnonzero(ends <= c['tquiet']).tolist())
    level    = np.quantile(rms, c['keep'] / 100)
    below    = set(np.flatnonzero(rms <= level).tolist())
    ok      &= report('winselect', blast not in kept and quiet <= kept
                      and kept == below,
                      f'dropped {sorted(set(range(rms.size)) - kept)} of '
                      f'{rms.size}; the blast\'s window is {blast}, the '
                      f'quiet ones {sorted(quiet)}; kept are those at or '
                      f'below {level:.3g}, the {c["keep"]}th percentile: '
                      f'{kept == below}')

    ## the loudest window: one station's burst, not the array's
    win, _  = load('windows.rsf')                 # window, trace, sample
    energy  = np.sum(win ** 2, axis=2)
    loud    = int(np.argmax(rms))
    trace   = int(np.argmax(energy[loud]))
    share   = energy[loud, trace] / energy[loud].sum()
    ok     &= report('the loudest window', loud != blast
                     and share > BURST_MIN,
                     f'window {loud} ({start[loud]:.2f} to '
                     f'{ends[loud]:.2f} s), {share:.1%} of its energy on '
                     f'trace {trace}, more than {BURST_MIN:.0%}')

    ## the first arrival against the catalogue
    env, eax = load('envelope.rsf')
    t        = times(eax[0])
    picks    = onsets(env[live], t, c)
    picked   = picks[~np.isnan(picks)]
    med      = float(np.median(picked))
    early    = c['dist'] / (c['vp'] * (1 + SPEED_TOL))
    late     = c['dist'] / (c['vp'] * (1 - SPEED_TOL))
    ok      &= report('first arrival', early <= med <= late,
                      f'median onset {med:.2f} s after the catalogued '
                      f'origin on {picked.size} of {int(live.sum())} live '
                      f'traces, want {early:.2f} to {late:.2f} s '
                      f'({c["dist"]} km at {c["vp"]} km/s, '
                      f'{SPEED_TOL:.0%} either way)')
    print(f'     apparent speed {c["dist"] / med:.2f} km/s; onsets from '
          f'{np.quantile(picked, 0.1):.2f} to '
          f'{np.quantile(picked, 0.9):.2f} s '
          f'(10th to 90th percentile)')

    ## the spectra: the blast above the noise in the passband only
    psd, pax = load('psd.rsf')                    # window, trace, freq
    freq     = times(pax[0])
    noise    = np.median(psd[sorted(quiet)][:, live], axis=(0, 1))
    bla      = np.median(psd[blast, live], axis=0)
    gin      = band_gain(freq, bla, noise, c['flo'], c['fhi'])
    gout     = band_gain(freq, bla, noise, *BAND_OUT)
    ok      &= report('the passband', min(gin) >= GAIN_IN
                      and max(np.abs(gout)) <= GAIN_OUT,
                      f'the blast over the noise {min(gin):.1f} to '
                      f'{max(gin):.1f} dB in each 1 Hz band from '
                      f'{c["flo"]} to {c["fhi"]} Hz, at least {GAIN_IN}; '
                      f'{min(gout):+.1f} to {max(gout):+.1f} dB from '
                      f'{BAND_OUT[0]} to {BAND_OUT[1]} Hz, within '
                      f'{GAIN_OUT}')

    ## the figures: pngs of the size asked for
    want = tuple(round(s * c['dpi']) for s in c['size'])
    for png in ('record.png', 'blast.png', 'spectra.png'):
        head = Path(png).read_bytes()[:24]
        size = (struct.unpack('>II', head[16:24])
                if head[:8] == PNG_SIG else None)
        ok  &= report(png, size == want, f'png of {size} pixels, want {want}')

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
