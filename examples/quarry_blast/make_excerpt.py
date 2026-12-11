#!/usr/bin/env python3
# the quarry-blast example's record: the excerpt cut from the project's files.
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
the quarry-blast example's record: the excerpt cut from the project's
files.

Reads the event-window file of the WA DNR long-duration array (an
.npz holding one float32 array per component, stations by samples,
and the window's start time in POSIX seconds) and the array's station
table (a csv with STATION, LAT and LON), and writes the vertical
component as one packed rsf file: time on axis 1, its zero at the
catalogued origin of the blast with epoch1 naming that instant, and
one trace per station on axis 2 in the table's order. Beside it goes
the file's sha256, which flow.py holds the fetched record to. Prints
the distance from the blast to the stations, the number CFG['dist']
takes.

    python3 make_excerpt.py CACHE.npz STATIONS.csv [--out DIR]
'''
import argparse
import csv
import datetime
import hashlib
import sys
from pathlib import Path

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

EARTH = 6371.0      # [km] mean earth radius, for the distances
TOL_T = 0.001       # [s] the cache's own origin against the catalogue's


def utc(text):
    '''POSIX seconds of an ISO 8601 UTC instant ending in Z.'''
    t = datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
    return t.timestamp()


def distances(lat0, lon0, lat, lon):
    '''great-circle distances from one point to many.

    Args:
        lat0, lon0 : [deg] the point
        lat, lon   : [deg] arrays of the others

    Returns:
        [km] array of distances
    '''
    p0, p1 = np.radians(lat0), np.radians(lat)
    dl     = np.radians(lon - lon0)
    a      = (np.sin((p1 - p0) / 2) ** 2
              + np.cos(p0) * np.cos(p1) * np.sin(dl / 2) ** 2)
    return 2 * EARTH * np.arcsin(np.sqrt(a))


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('cache',    help='the event-window .npz of the blast')
    ap.add_argument('stations', help='the station table, a csv with '
                                     'STATION, LAT and LON')
    ap.add_argument('--out',    default='.', help='directory to write to')
    args = ap.parse_args()
    c    = CFG

    z   = np.load(args.cache, allow_pickle=False)
    tr  = np.ascontiguousarray(z[c['comp']], dtype=np.float32)
    d1  = float(z['d1'])
    t0  = utc(c['origin'])
    o1  = round(float(z['t_start']) - t0, 3)
    with open(args.stations, newline='') as fp:
        rows = list(csv.DictReader(fp))

    ## the file is the one the example describes, or nothing is written
    want = {'traces': (c['ntr'], tr.shape[0]),
            'samples': (c['nt'], tr.shape[1]),
            'stations': (c['ntr'], len(rows)), 'd1': (c['dt'], d1),
            'origin': (0.0, round(float(z['t0_ref']) - t0, 3)),
            'o1': (c['o1'], o1)}
    bad  = [f'{k} {got} (want {w})' for k, (w, got) in want.items()
            if abs(got - w) > TOL_T]
    if bad:
        sys.exit('make_excerpt: not the record the example describes: '
                 + '; '.join(bad))

    lat  = np.array([float(r['LAT']) for r in rows])
    lon  = np.array([float(r['LON']) for r in rows])
    dist = distances(c['lat'], c['lon'], lat, lon)

    out  = Path(args.out) / c['record']
    out.parent.mkdir(parents=True, exist_ok=True)
    axes = [gabbro.Axis(n=tr.shape[1], d=d1, o=o1, label='Time', unit='s'),
            gabbro.Axis(n=tr.shape[0], d=1, o=0, label='Trace')]
    keys = {'epoch1': c['origin']}
    hist = f'# make_excerpt.py comp={c["comp"]}'
    with gabbro.create(out, axes, keys=keys, pack=True, history=hist) as w:
        w.array[:] = tr

    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    Path(f'{out}.sha256').write_text(f'{digest}  {out.name}\n')
    live = int(np.count_nonzero(np.abs(tr).max(axis=1)))
    print(f'wrote {out.name} and {out.name}.sha256: {tr.shape[0]} traces '
          f'of {tr.shape[1]} samples, {live} live, '
          f'{out.stat().st_size} bytes')
    print(f'sha256 {digest}')
    print(f'distance from the blast: {dist.min():.2f} to {dist.max():.2f} km, '
          f'median {np.median(dist):.2f} km')
    return 0


if __name__ == '__main__':
    sys.exit(main())
