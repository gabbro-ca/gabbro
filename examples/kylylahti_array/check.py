#!/usr/bin/env python3
# the Kylylahti example's claims, checked on the record, the tables and the flow's outputs.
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
the Kylylahti example's claims, checked on the record, the tables and
the flow's outputs.

The record is the excerpt the README describes, and the tables hold
the published positions: their digests, the record's axes, its
absolute time, its dead stations by peg. The array's power is where
the survey's own paper puts it, the recordings end below their
Nyquist frequency as resampled data do, and the loud stations are at
the mine and along the roads. A vehicle drives the road at a road's
speed. The beam of the array at 3 to 5 Hz is a ring at a surface
wave's slowness. The correlation of a line with its first station
moves out toward that station, and not away from it, at a surface
wave's speed. The figures
are pngs of the size asked for. Run after gb run, in the flow's
directory, with GB_EXAMPLE_DATA set as for the run; exits 1 when any
claim fails.
'''
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

import gabbro

## the flow's parameters and measures, read from its source: no byte
## code is written, so an edit to flow.py can never be shadowed by a
## stale one
sys.dont_write_bytecode = True
from flow import (CFG, along, crossing, groups, line_of, moveout,  # noqa: E402
                  outlines, record_path, ring, stations, vehicle)

IN_BAND   = 0.90    # the least share of the power from flo to fhi
STOP      = (110.0, 125.0)  # [Hz] past the resampling filter's corner
STOP_MAX  = 1.0e-3  # the most power there, over the band's
LOUD      = 0.10    # the share of stations called loud
LOUD_MIN  = 0.80    # the least share of them near the mine or a road
SPEED     = (15.0, 30.0)    # [m/s] a vehicle on a rural road, 54 to 108 km/h
R2_MIN    = 0.98    # the least R squared of its track
SIDE_MIN  = 15      # the fewest roadside stations past the crossing
SURFACE   = (2.3, 3.3)      # [km/s] a surface wave's phase in crystalline rock
RING_MIN  = 5.0     # the ring's mean over the panel's median, at least
GROUP     = (2.0, 3.3)      # [km/s] the speed its envelope moves at
TOWARD    = 2.0     # the envelope toward the first station over away from it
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


def main():
    c  = CFG
    ok = True

    ## the record and the tables: the ones the README describes
    path   = record_path(c)
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    rec    = gabbro.open(path)
    a1, a2 = rec.axes
    pegs, lines, xy = stations(c['stations'])
    shapes = outlines(c['outlines'])
    live   = np.abs(np.asarray(rec.array)).max(axis=1) > 0
    dead   = tuple(p for p, on in zip(pegs, live) if not on)
    got    = (a1.n, a1.d, a1.o, a2.n, int(live.sum()), str(rec.epochs[0]))
    want   = (c['nt'], c['dt'], 0.0, c['ntr'], c['nlive'],
              str(np.datetime64(c['epoch'].rstrip('Z'), 'ns')))
    same   = digest == c['sha256']
    ok    &= report('the record', same and got == want and dead == c['dead'],
                    f'sha256 {digest[:12]}... {"as" if same else "not as"} '
                    f'in CFG; (n1, d1, o1, n2, live, epoch1) = {got}, '
                    f'want {want}; no record at pegs {", ".join(dead)}')
    sums   = {n: hashlib.sha256(Path(n).read_bytes()).hexdigest()
              for n in c['tables']}
    ok    &= report('the tables', sums == c['tables'],
                    f'{len(pegs)} stations on lines {lines.min()} to '
                    f'{lines.max()}, outlines {", ".join(shapes)}; sha256 '
                    + ', '.join(f'{n} {s[:12]}...' for n, s in sums.items())
                    + (' as' if sums == c['tables'] else ' not as')
                    + ' in CFG')

    ## the first look: where the power is in frequency, and on the map
    psd, pax = load('psd.rsf')                    # window, trace, freq
    freq     = times(pax[0])
    med      = np.median(psd[:, live], axis=(0, 1))
    band     = (freq >= c['flo']) & (freq <= c['fhi'])
    stop     = (freq >= STOP[0]) & (freq <= STOP[1])
    share    = med[band].sum() / med.sum()
    drop     = med[stop].mean() / med[band].mean()
    ok      &= report('the band', share >= IN_BAND and drop <= STOP_MAX,
                      f'{share:.1%} of the median spectrum\'s power from '
                      f'{c["flo"]:g} to {c["fhi"]:g} Hz, at least '
                      f'{IN_BAND:.0%}; from {STOP[0]:g} to {STOP[1]:g} Hz '
                      f'{drop:.1e} of the band\'s level, at most '
                      f'{STOP_MAX:.0e}')
    rms, _   = load('rms.rsf')
    rms      = rms.ravel()
    mine, road, rest = groups(xy, shapes, c)
    nloud    = int(round(LOUD * live.sum()))
    loud     = np.argsort(np.where(live, rms, 0.0))[::-1][:nloud]
    near     = float(np.mean((mine | road)[loud]))
    base     = float(np.mean((mine | road)[live]))
    ok      &= report('the loud stations', near >= LOUD_MIN,
                      f'{near:.0%} of the {nloud} loudest are within '
                      f'{c["reach"]:g} m of the mine\'s fence or a road, at '
                      f'least {LOUD_MIN:.0%}; {base:.0%} of all stations '
                      f'are')
    print(f'     the loudest: peg {pegs[loud[0]]}, '
          f'{20 * np.log10(rms[loud[0]] / np.median(rms[live])):.0f} dB '
          f'over the median station')

    ## the vehicle: a line through the times the roadside stations are
    ## loudest, past where the roads cross
    tpeak, _  = load('tpeak.rsf')
    arc, dist = along(shapes[c['road']], xy)
    start     = crossing(shapes[c['road']], shapes[c['cross']])
    v, r2, use, miss = vehicle(tpeak.ravel(), arc, dist, live, c, start)
    ok       &= report('the vehicle', SPEED[0] <= v <= SPEED[1]
                       and r2 >= R2_MIN and use.size >= SIDE_MIN,
                       f'{v:.1f} m/s ({3.6 * v:.0f} km/h) along the road, '
                       f'want {SPEED[0]:g} to {SPEED[1]:g}; R squared '
                       f'{r2:.3f} on {use.size} stations within '
                       f'{c["side"]:g} m of it, at least {R2_MIN} on '
                       f'{SIDE_MIN}')
    print(f'     from {arc[use].min():.0f} to {arc[use].max():.0f} m '
          f'along the road (the roads cross at {start:.0f} m) between '
          f'{tpeak.ravel()[use].min():.0f} and '
          f'{tpeak.ravel()[use].max():.0f} s; misfit {miss:.0f} m rms')

    ## the beam: a ring at a surface wave's slowness
    beam, bax = load('beam.rsf')
    p         = times(bax[0])
    panel     = beam.reshape(bax[1].n, bax[0].n)
    r, top, _, _ = ring(panel, p, c)
    speed     = 1.0 / r / 1e3
    ok       &= report('the beam', SURFACE[0] <= speed <= SURFACE[1]
                       and top >= RING_MIN,
                       f'a ring at {r * 1e3:.2f} s/km, {speed:.2f} km/s, '
                       f'want {SURFACE[0]} to {SURFACE[1]}; its mean '
                       f'{top:.1f} times the panel\'s median, at least '
                       f'{RING_MIN}')
    j, i      = np.unravel_index(np.argmax(panel), panel.shape)
    print(f'     the largest value, {panel.max():.2f}, is at '
          f'{np.hypot(p[i], p[j]) * 1e3:.2f} s/km, travelling toward '
          f'{np.degrees(np.arctan2(p[i], p[j])) % 360:.0f} degrees east '
          f'of north')

    ## the correlation: energy moving toward the first station, up to
    ## where the road crosses the line
    cc, cax   = load('corr.rsf')
    lag       = times(cax[0])
    cc        = cc.reshape(-1, cax[0].n)
    first, count = line_of(c, c['stations'])
    lxy       = xy[first:first + count]
    off       = np.hypot(*(lxy - lxy[0]).T)
    at        = int(np.argmin(along(shapes[c['road']], lxy)[1]))
    on        = np.abs(cc).max(axis=1) > 0
    cc        = cc / np.maximum(np.abs(cc).max(axis=1, keepdims=True), 1e-30)
    span      = np.flatnonzero(on & (np.arange(count) > 0)
                               & (np.arange(count) < at))
    vm, peak  = moveout(cc, lag, off, span, c)
    ok       &= report('the correlation',
                       GROUP[0] <= vm / 1e3 <= GROUP[1] and peak >= TOWARD,
                       f'line {c["line"]} against its first station moves '
                       f'out at {vm / 1e3:.2f} km/s toward it over '
                       f'{span.size} stations, want {GROUP[0]} to '
                       f'{GROUP[1]}; the envelope along that line '
                       f'{peak:.2f} times that along its mirror at positive '
                       f'lags, at least {TOWARD}')
    print(f'     the road crosses the line at its station {at + 1} of '
          f'{count} (peg {pegs[first + at]}), {off[at]:.0f} m from the '
          f'first')

    ## the figures: pngs of the size asked for
    want = tuple(round(s * c['dpi']) for s in c['size'])
    for png in ('map.png', 'spectra.png', 'track.png', 'beam.png',
                'corr.png'):
        head = Path(png).read_bytes()[:24]
        size = (struct.unpack('>II', head[16:24])
                if head[:8] == PNG_SIG else None)
        ok  &= report(png, size == want, f'png of {size} pixels, want {want}')

    del rest
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
