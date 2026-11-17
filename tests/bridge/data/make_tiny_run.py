#!/usr/bin/env python3
# the tiny stored SPECFEM3D run of the bridge suite, from closed forms.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the tiny stored SPECFEM3D run of the bridge suite, from closed forms.

Writes tiny_run/: a station_map.csv of two stations and the nine run
folders of one position, p1_<source>/OUTPUT_FILES/, each with the
three ASCII seismograms of each station (east X, north Y, up Z, two
columns of time and sample, eight samples at 0.05 s from -0.2 s for
the moment tensors and from -0.15 s for the forces, as the solver
starts a Heaviside force later than a moment tensor) and a done
marker. Every sample is a closed form of the station, source,
channel and sample index (sample() below), so the suite states the
expected Green's functions without this file. Run once; the output is
committed.

    python3 tests/bridge/data/make_tiny_run.py
'''
from pathlib import Path

SOURCES = ('Mrr', 'Mtt', 'Mpp', 'Mrt', 'Mrp', 'Mtp', 'Fe', 'Fs', 'Fz')
STATS   = [('S0001', 'XX.A01.', 19.4300, -155.2700),
           ('S0002', 'XX.B02.00', 19.4050, -155.3000)]
NT      = 8                     # samples
T0      = -0.2                  # [s] first sample, moment tensors
T0F     = -0.15                 # [s] first sample, forces
DT      = 0.05                  # [s] sample interval


def sample(ista, jsrc, chan, k):
    '''the closed form: a distinct value per station, source, channel, sample.'''
    return (ista + 1) * 1000.0 + (jsrc + 1) * 100.0 + 'XYZ'.index(chan) * 10.0 + k


def main():
    root = Path(__file__).resolve().parent / 'tiny_run'
    root.mkdir(exist_ok=True)
    with open(root / 'station_map.csv', 'w') as g:
        g.write('code,id,lat,lon,x_km,y_km\n')
        for code, sid, la, lo in STATS:
            g.write('%s,%s,%.4f,%.4f,0,0\n' % (code, sid, la, lo))
    for j, s in enumerate(SOURCES):
        out = root / ('p1_%s' % s) / 'OUTPUT_FILES'
        out.mkdir(parents=True, exist_ok=True)
        (out / 'done').write_text('1 s\n')
        for i, (code, _, _, _) in enumerate(STATS):
            for c in 'XYZ':
                t0   = T0F if s.startswith('F') else T0
                rows = ['%14.6f %16.8e' % (t0 + DT * k, sample(i, j, c, k)) for k in range(NT)]
                (out / ('GB.%s.BX%s.semd' % (code, c))).write_text('\n'.join(rows) + '\n')


if __name__ == '__main__':
    main()
