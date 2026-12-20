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
the P is weak on the fibre. Then the flow is run on records of one's
own, made from the synthetic's: a shot alone, events off the record,
an edited catalogue, one event after the record alone, a record of
noise alone and a record whose o1 is not zero. Run after gb run, in
the flow's directory, with gb on PATH; exits 1 when any claim fails.
With DAS_NODE_DATA set there is no truth to hold the picks to, and it
says so.
'''
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

import gabbro

sys.dont_write_bytecode = True
from flow import (CFG, DATA_VAR, fibre_xyz, node_xyz, record_info,  # noqa: E402
                  shown_windows)

HERE = Path(__file__).resolve().parent

NEAR = 5                                         # [samples] a pick on its onset
FRAC = {'good': (0.90, 1.0), 'nominal': (0.70, 1.0), 'bad': (0.0, 0.30)}
SNEAR = 10                                       # [samples] a detected pick on the s


def rows(path):
    '''the rows of a csv as dicts.'''
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def write_rows(path, rows):
    '''write dicts as a csv, the keys of the first the header.'''
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def gb(work, *args):
    '''gb with args in work, DAS_NODE_DATA its data/; the finished process.'''
    env = dict(os.environ, GB_DATAPATH=str(work / 'datapath'))
    env[DATA_VAR] = str(work / 'data')
    return subprocess.run(['gb', *args], cwd=work, env=env, capture_output=True, text=True)


def own(root, name, cat, rx, das='das.rsf'):
    '''
    A directory of one's own records under root, with the flow beside
    them, and gb run in it.

    Args:
        root    (Path): where the directory is made
        name    (str): its name
        cat     (list): catalog.csv's rows, as dicts
        rx      (list): das_receivers.csv's rows, as dicts
        das     (str or callable): the record to copy as das.rsf, or a
                callable that writes it at the path it is given

    Returns:
        (Path, CompletedProcess): the directory and gb run's process
    '''
    work = root / name
    (work / 'data').mkdir(parents=True)
    (work / 'datapath').mkdir()
    shutil.copy(HERE / 'flow.py', work / 'flow.py')
    write_rows(work / 'data' / 'catalog.csv', cat)
    write_rows(work / 'data' / 'das_receivers.csv', rx)
    if callable(das):
        das(work / 'data' / 'das.rsf')
    else:
        shutil.copy(das, work / 'data' / 'das.rsf')
    return work, gb(work, 'run')


def utc(s):
    '''the utc s [s] after the synthetic's epoch, as the catalogue writes it.'''
    ep = np.datetime64(CFG['epoch'].rstrip('Z'), 'ns')
    return f"{ep + np.timedelta64(int(round(s * 1e9)), 'ns')}Z"


def shifted(path, sec=1.0):
    '''the synthetic fibre written at path with o1=sec and epoch1 sec earlier.'''
    src = gabbro.open('das.rsf')
    h   = src.header
    ep, o1, d1, ntr = record_info('das.rsf')
    axes = [gabbro.Axis(n=int(h['n1']), d=d1, o=o1 + sec, label='Time', unit='s'),
            gabbro.Axis(n=ntr, d=1.0, o=0.0, label='Channel')]
    out = gabbro.create(str(path), axes, pack=True,
                        keys={'epoch1': f"{ep - np.timedelta64(int(round(sec * 1e9)), 'ns')}Z"})
    out.array[:] = np.asarray(src.array)
    out.close()


def quiet(path, seed=1):
    '''the synthetic fibre's axes and epoch1 written at path, holding noise alone.'''
    h    = gabbro.open('das.rsf').header
    ep, o1, d1, ntr = record_info('das.rsf')
    axes = [gabbro.Axis(n=int(h['n1']), d=d1, o=o1, label='Time', unit='s'),
            gabbro.Axis(n=ntr, d=1.0, o=0.0, label='Channel')]
    out  = gabbro.create(str(path), axes, pack=True, keys={'epoch1': f'{ep}Z'})
    out.array[:] = np.random.default_rng(seed).standard_normal(out.array.shape)
    out.close()


def own_records(bad):
    '''
    The flow on records of one's own, made from the synthetic's, each
    claim printed and its failure added to bad.

    Args:
        bad (list): the failures so far

    Returns:
        None
    '''
    if shutil.which('gb') is None:
        bad.append('gb is not on PATH, and the runs on records of one\'s own need it')
        return
    cat = rows('catalog.csv')
    rx  = rows('das_receivers.csv')
    with tempfile.TemporaryDirectory(prefix='das-node-picks-') as tmp:
        root = Path(tmp)

        ## a shot alone on a fibre at 10 m: no s window reaches 4 traces
        rx10 = [{'trace': i, 'x': x, 'y': y, 'z': z}
                for i, (x, y, z) in enumerate(fibre_xyz(dict(CFG, dz=10.0)))]
        work, r = own(root, 'shot', cat[:1], rx10)
        got = {(p['record'], p['phase']) for p in rows(work / 'picks.csv')} if r.returncode == 0 else set()
        print(f'own records, {cat[0]["id"]} alone on a fibre at 10 m: exit {r.returncode}, '
              f'picked {sorted(got)}, S {"not picked" if "das S: not picked" in r.stderr else "picked"}')
        if r.returncode != 0 or got != {('das', 'P')} or 'das S: not picked' not in r.stderr:
            bad.append(f'a shot alone: exit {r.returncode}, picked {sorted(got)}, not P only with a line '
                       f'for the S; stderr ends {r.stderr[-300:]!r}')

        ## events before, after and at the start of the record
        g   = next(e for e in cat if e['id'] == 'ev_g')
        off = [dict(g, id='ev_early', origin_utc=utc(0.01)),
               dict(g, id='ev_late', origin_utc=utc(CFG['dur'] + 100)),
               dict(g, id='ev_before', origin_utc=utc(-100))]
        work, r = own(root, 'off', cat[:2] + off, rx)
        ids, top = [], None
        if r.returncode == 0:
            band = str(work / 'das_band.rsf')
            ep, o1, d1, ntr = record_info(band)
            nt  = int(gabbro.open(band).header['n1'])
            on  = shown_windows(rows(work / 'data' / 'catalog.csv'), ep, o1, d1, nt, CFG['shown'])
            ids = [w[0]['id'] for w in on]
            top = next((w[4] for w in on if w[0]['id'] == 'ev_early'), None)
        print(f'own records, events before, after and at the start: exit {r.returncode}, '
              f'drawn {", ".join(ids)}' + (f', ev_early from {top:+.5f} s' if top is not None else ''))
        want = -0.01 - CFG['d1_das'] / 2
        if (r.returncode != 0 or not (work / 'events.png').exists()
                or ids != [cat[0]['id'], cat[1]['id'], 'ev_early'] or top is None or abs(top - want) > 1e-9):
            bad.append(f'events off the record: exit {r.returncode}, drawn {ids}, ev_early from {top} s, '
                       f'not {want} s; stderr ends {r.stderr[-300:]!r}')

        ## the catalogue edited: what reads it runs again
        if r.returncode == 0:
            edit = rows(work / 'data' / 'catalog.csv')
            edit[2]['origin_utc'] = utc(0.02)
            write_rows(work / 'data' / 'catalog.csv', edit)
            plan = gb(work, 'plan', '--json')
            redo = [t['task'] for t in json_rows(plan.stdout) if t.get('rebuild')]
            print(f'own records, the catalogue edited: {", ".join(redo)} would run')
            if not {'das_pwin', 'das_swin', 'picks', 'events', 'draw'} <= set(redo):
                bad.append(f'the catalogue edited: only {redo} would run')

        ## a catalogue of one event after the record: no picks, and the
        ## run goes on to the tables and the figure
        work, r = own(root, 'late', [off[1]], rx)
        n    = len(rows(work / 'picks.csv')) if r.returncode == 0 else None
        said = r.stderr.count('none=empty, so the picks and eventsout= are written with no rows')
        print(f'own records, one event after the record: exit {r.returncode}, {n} picks, '
              f'{said} phases written with no rows')
        if r.returncode != 0 or n != 0 or said != 2 or not (work / 'events.png').exists():
            bad.append(f'one event after the record: exit {r.returncode}, {n} picks, {said} phases '
                       f'written with no rows, not 0 and 2 with the figure; stderr ends {r.stderr[-300:]!r}')

        ## a record of noise alone, with that catalogue: nothing detected
        ## or picked, and the run goes on to the tables and the figure
        work, r = own(root, 'quiet', [off[1]], rx, das=quiet)
        n    = {k: len(rows(work / f'{k}.csv')) for k in ('detected', 'picks')} if r.returncode == 0 else {}
        said = {k: r.stderr.count(f'none=empty, so the {w} are written with no rows')
                for k, w in (('stalta', 'events and trigout='), ('pickphase', 'picks and eventsout='))}
        print(f'own records, noise alone: exit {r.returncode}, {n.get("detected")} detected, '
              f'{n.get("picks")} picked, tables of no rows from stalta ({said["stalta"]}) '
              f'and pickphase ({said["pickphase"]})')
        if (r.returncode != 0 or n != {'detected': 0, 'picks': 0} or said != {'stalta': 1, 'pickphase': 3}
                or not (work / 'events.png').exists()):
            bad.append(f'noise alone: exit {r.returncode}, {n} rows, written with no rows {said}, not '
                       f'0 and 0, once by stalta and 3 times by pickphase, with the figure; '
                       f'stderr ends {r.stderr[-300:]!r}')

        ## a record whose o1 is 1 s and epoch1 1 s earlier: the same utc
        work, r = own(root, 'o1', cat, rx, das=shifted)
        mine = {(p['id'], p['trace'], p['phase']): p['utc'] for p in rows('picks.csv') if p['record'] == 'das'}
        them = {(p['id'], p['trace'], p['phase']): p['utc'] for p in rows(work / 'picks.csv')} \
            if r.returncode == 0 else {}
        same = sum(mine.get(k) == v for k, v in them.items())
        print(f'own records, o1=1 and epoch1 1 s earlier: exit {r.returncode}, '
              f'{same} of {len(them)} picks at the same utc, {len(mine)} on the synthetic')
        if r.returncode != 0 or not them or same != len(them) or len(them) != len(mine):
            bad.append(f'o1 not zero: {same} of {len(them)} picks at the same utc, '
                       f'{len(mine)} on the synthetic; stderr ends {r.stderr[-300:]!r}')


def json_rows(text):
    '''gb plan --json's rows, or none when it printed no json.'''
    try:
        return json.loads(text)
    except ValueError:
        return []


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

    ## the flow on records of one's own
    own_records(bad)
    for b in bad:
        print('FAIL:', b)
    print('ok' if not bad else f'{len(bad)} claim(s) failed')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
