#!/usr/bin/env python3
# the das and node picks example's claims, checked on the flow's outputs.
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
the das and node picks example's claims, checked on the flow's outputs.

On the catalogue route the snr class says how far a pick can be
trusted: most good and nominal picks are within 5 samples of the true
onset, few bad ones are. The classes of the events follow their
distance. Detection finds the shot and the three events, picks the
near event's P, and takes the S for the P on the two far ones, where
the P is weak on the fibre. Run after gb run, in the flow's directory;
exits 1 when any claim fails. With DAS_NODE_DATA set there is no
truth to hold the picks to, and it says so.
'''
import csv
import os
import sys

import numpy as np

import gabbro

sys.dont_write_bytecode = True
from flow import CFG, DATA_VAR, fibre_xyz, node_xyz            # noqa: E402

NEAR = 5                                         # [samples] a pick on its onset
FRAC = {'good': (0.90, 1.0), 'nominal': (0.70, 1.0), 'bad': (0.0, 0.30)}
SNEAR = 10                                       # [samples] a detected pick on the s


def rows(path):
    '''the rows of a csv as dicts.'''
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def onset(rec, trace, ev, ph):
    '''[s] the true onset of phase ph of event ev at a trace.'''
    xyz = fibre_xyz(CFG) if rec == 'das' else node_xyz(CFG)
    d   = np.linalg.norm(xyz[trace] - np.array(ev[3:6], dtype=float))
    return ev[2] + d / (CFG['vp'] if ph == 'P' else CFG['vs'])


def main():
    '''hold the outputs to the claims; 0 when every one holds.'''
    if os.environ.get(DATA_VAR):
        print(f'{DATA_VAR} is set: the picks are of real records, with no truth to hold them to')
        return 0
    bad = []
    evs = {e[0]: e for e in CFG['events']}
    d1  = {'das': CFG['d1_das'], 'geo': CFG['d1_geo']}

    ## the catalogue route: the share of each class on its onset
    for cls, (lo, hi) in FRAC.items():
        err = [(float(r['time_s']) - onset(r['record'], int(r['trace']), evs[r['id']], r['phase']))
               / d1[r['record']] for r in rows('picks.csv') if r['class'] == cls]
        on  = np.mean(np.abs(err) <= NEAR)
        print(f'{cls:8s} {len(err):4d} picks, {100 * on:3.0f}% within {NEAR} samples, '
              f'median error {np.median(np.abs(err)):5.1f} samples')
        if not lo <= on <= hi:
            bad.append(f'{cls} picks: {100 * on:.0f}% on their onset, not within '
                       f'{100 * lo:.0f}% to {100 * hi:.0f}%')

    ## the classes of the events on the fibre, by distance
    cls  = {(r['id'], r['record'], r['phase']): r['class'] for r in rows('events.csv')}
    want = {('ev_g', 'das', 'S'): 'good', ('ev_n', 'das', 'S'): 'nominal',
            ('ev_b', 'das', 'P'): 'bad', ('ev_b', 'das', 'S'): 'bad'}
    for k, v in want.items():
        print(f'{k[0]} {k[1]} {k[2]}: {cls.get(k)}')
        if cls.get(k) != v:
            bad.append(f'{k[0]} {k[1]} {k[2]} classed {cls.get(k)}, not {v}')

    ## detection: four events, the near one's p, the s for the p beyond
    ev = np.asarray(gabbro.open('das_events.rsf').array, dtype=np.float64).reshape(-1, 3)
    print(f'detection: {len(ev)} events, starting at ' + ', '.join(f'{t:.3f}' for t in ev[:, 0]) + ' s')
    if len(ev) != len(CFG['events']):
        bad.append(f'detection found {len(ev)} events, {len(CFG["events"])} were put in')
    det = rows('detected.csv')
    for eid, ph, tol in (('ev_g', 'P', NEAR), ('ev_n', 'S', SNEAR), ('ev_b', 'S', SNEAR)):
        e   = evs[eid]
        sel = [r for r in det if e[2] < float(r['time_s']) < e[2] + 1.0]
        err = np.median([(float(r['time_s']) - onset('das', int(r['trace']), e, ph)) / d1['das']
                         for r in sel]) if sel else np.inf
        print(f'detection, {eid}: {len(sel)} first arrivals, median {err:+.1f} samples from its {ph}')
        if not abs(err) <= tol:
            bad.append(f'detection, {eid}: first arrivals {err:+.1f} samples from its {ph}, '
                       f'not within {tol}')
    for b in bad:
        print('FAIL:', b)
    print('ok' if not bad else f'{len(bad)} claim(s) failed')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
