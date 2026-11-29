#!/usr/bin/env python3
# parity of datavec with the maintainer's Kilauea programs it ports.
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
parity of datavec with the programs it ports
(docs/specs/data-vector-v1.md sect. 6, Q1, Q2 and Q4). The programs'
tables are outside this repository, so this script is not part of
make check: it runs where a checkout of Kilauea_ambient is, rebuilds
the maps of sect. 2 from the tables the programs read, runs the tool
and prints every number it compares.

    python3 tests/tools/parity_data_vector.py --orig <Kilauea_ambient> \\
        [--build build-make] [--work DIR]

Q1 run3's parameters against REV2/c16_agree/c16_data.txt and c16_cells.txt.
Q2 run5's parameters against REV3/run5/data/c16_data_run5.txt and
   c16_cells_run5.txt, and the counts of sect. 5.
Q4 agreeout= against REV2/c16_agree/c16_agreement_stations.txt.
Q3 (Q2's table through jointvs on the box of joint-vs-v1.md P3) is a
long jointvs run and is not here.
'''
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402

TYPES = ('rayleigh_phase', 'rayleigh_group', 'hvsr_peak', 's_refraction', 'p_refraction')

## the program's grid and frame (c16_agree.py PAR, the c11 header)
GRID = {
    'cx'   : 261385.0,    # [m] UTM origin of the array frame
    'cy'   : 2146170.0,
    'ox'   : -6300.0,     # [m] left edge of cell 0
    'oy'   : -6900.0,
    'dx'   : 100.0,       # [m]
    'nx'   : 135,
    'ny'   : 135,
    'tol'  : 10.0,        # [m] station match by position
    'xs'   : -411.0,      # [m] the caldera source, centre of the hole rectangle (D3)
    'ys'   : 1658.0,
    'wx'   : 2600.0,      # [m] the rectangle's width and height
    'wy'   : 2400.0,
}

fails = 0


def report(name, ok, detail=''):
    global fails
    fails += 0 if ok else 1
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, (': ' + detail) if detail else ''))


## ---------------------------------------------------------------- the programs' tables

def body_rows(path):
    '''the rows of a text table: (tokens before the comment, the comment)'''
    out = []
    for line in open(path):
        if line.startswith('#') or not line.strip():
            continue
        body, _, note = line.partition('#')
        out.append((body.split(), note.strip()))
    return out


def read_c11(path):
    hdr, rows = None, []
    for line in open(path):
        if line.startswith('##') or not line.split():
            continue
        if hdr is None:
            hdr = line.split()
            continue
        rows.append([float(v) for v in line.split()])
    a     = np.array(rows)
    bands = [float(h.split('_')[2]) for h in hdr if h.startswith('c_')]
    tags  = [h.split('_')[1] for h in hdr if h.startswith('c_')]
    get   = lambda pre: np.array([a[:, hdr.index('%s_%s_%.3f' % (pre, p, f))] for p, f in zip(tags, bands)]).T
    return dict(x=a[:, 1] * 1e3, y=a[:, 2] * 1e3, z=a[:, 3], ix=a[:, 4].astype(int), iy=a[:, 5].astype(int),
                bands=np.array(bands), c=get('c'), u=get('U'), s=get('s'), n=get('n'))


def read_c12(path):
    f, sta, hole = None, [], []
    for line in open(path):
        if line.startswith('## bands'):
            f = [float(v) for v in line.split(':')[1].split()]
            continue
        if line.startswith('#'):
            continue
        s = line.split()
        if len(s) < 4 or f is None:
            continue
        nb  = len(f)
        rec = dict(x=float(s[2]) - GRID['cx'], y=float(s[3]) - GRID['cy'],
                   tomo=np.array([float(s[4 + 2 * k]) for k in range(nb)]),
                   flag=np.array([1.0 if s[5 + 2 * k] == '1' else 0.0 for k in range(nb)]))
        (sta if int(s[0]) >= 0 else hole).append(rec)
    return np.array(f), sta, hole


def read_c14(path):
    hdr, rows = None, []
    for line in open(path):
        if line.startswith('#') or not line.split():
            continue
        if hdr is None:
            hdr = line.split()
            continue
        rows.append(line.split())
    g  = lambda k: [r[hdr.index(k)] for r in rows]
    fv = lambda v: np.nan if v == 'nan' else float(v)
    return dict(x=np.array([fv(v) for v in g('x_m')]), y=np.array([fv(v) for v in g('y_m')]),
                f=np.array([fv(v) for v in g('f_site')]), in1099=np.array([int(v) for v in g('in_1099')]),
                dec=np.array([int(v) for v in g('decoupled')]), flag=np.array(g('flag')))


def match_xy(x0, y0, x1, y1, tol):
    out = np.full(len(x0), -1)
    for i in range(len(x0)):
        d = np.hypot(x1 - x0[i], y1 - y0[i])
        j = int(np.argmin(d))
        if d[j] <= tol:
            out[i] = j
    return out


def cell_of(name):
    m = re.fullmatch(r'c(\d+)_(\d+)', name)
    return int(m.group(1)), int(m.group(2))


## ---------------------------------------------------------------- the maps of sect. 2

def write(path, arr, axes, keys=None):
    with rsf.create(path, axes, data_format='native_double', keys=keys, pack=True) as w:
        w.array[:] = arr
    return str(path)


def build_inputs(orig, work):
    '''the maps and tables of sect. 2 from the programs' input tables'''
    R   = orig / 'REV2'
    e   = read_c11(R / 'c11_eik/c11_station_table.txt')
    f12, s12, h12 = read_c12(R / 'c12_tomo/c12_station_table.txt')
    h14 = read_c14(R / 'c14_hvsr/c14_hvsr_stations.txt')
    nb  = len(e['bands'])
    nx, ny, dx = GRID['nx'], GRID['ny'], GRID['dx']
    shp = (nb, ny, nx)
    eik, grp, scat, hits = (np.zeros(shp) for _ in range(4))
    tomo, chk = np.zeros(shp), np.zeros(shp)
    holes = np.zeros((ny, nx))
    k12 = [int(np.argmin(np.abs(f12 - f))) for f in e['bands']]
    if np.abs(f12[k12] - e['bands']).max() > 1e-6:
        raise SystemExit('c11 and c12 bands differ')
    j12 = match_xy(e['x'], e['y'], np.array([r['x'] for r in s12]), np.array([r['y'] for r in s12]), GRID['tol'])
    print('c11 %d stations, %d bands; c12 matched %d, %d hole cells' % (len(e['x']), nb, (j12 >= 0).sum(), len(h12)))
    seen, differ = set(), 0
    for i in range(len(e['x'])):
        ix, iy = e['ix'][i], e['iy'][i]
        if (ix, iy) in seen:
            differ += int(not (np.array_equal(eik[:, iy, ix], e['c'][i])
                               and (j12[i] < 0 or np.array_equal(tomo[:, iy, ix],
                                                                np.where(s12[j12[i]]['tomo'][k12] > 0,
                                                                         s12[j12[i]]['tomo'][k12], 0.0)))))
            continue
        seen.add((ix, iy))
        ## the program's rows take a cell's values from its first station
        eik[:, iy, ix], grp[:, iy, ix], scat[:, iy, ix], hits[:, iy, ix] = e['c'][i], e['u'][i], e['s'][i], e['n'][i]
        if j12[i] >= 0:
            r = s12[j12[i]]
            tomo[:, iy, ix] = np.where(r['tomo'][k12] > 0, r['tomo'][k12], 0.0)
            chk[:, iy, ix]  = r['flag'][k12]
    print('station cells %d; cells whose stations carry different values: %d' % (len(seen), differ))
    for r in h12:
        ix = int(np.floor((r['x'] - GRID['ox']) / dx))
        iy = int(np.floor((r['y'] - GRID['oy']) / dx))
        tomo[:, iy, ix] = np.where(r['tomo'][k12] > 0, r['tomo'][k12], 0.0)
        chk[:, iy, ix]  = r['flag'][k12]
        holes[iy, ix]   = 1.0
    ## holes= as the Kilauea flow writes it (D3): c12's rectangle by cell centre
    xc   = GRID['ox'] + dx * (np.arange(nx) + 0.5)
    yc   = GRID['oy'] + dx * (np.arange(ny) + 0.5)
    rect = ((np.abs(xc[None, :] - GRID['xs']) <= 0.5 * GRID['wx'])
            & (np.abs(yc[:, None] - GRID['ys']) <= 0.5 * GRID['wy'])).astype(float)
    occ  = np.zeros((ny, nx), bool)
    occ[e['iy'], e['ix']] = True
    print('holes=: D3\'s rectangle holds %d cells, %d without a station; c12\'s hole cells %d, differing %d'
          % (rect.sum(), (rect.astype(bool) & ~occ).sum(), holes.sum(), ((rect.astype(bool) & ~occ) != (holes > 0)).sum()))
    holes = rect
    bands = write(work / 'bands.rsf', e['bands'], [rsf.Axis(nb, 1.0, 0.0, 'frequency', 'Hz')])
    axes  = [rsf.Axis(nx, dx, GRID['ox'] + 0.5 * dx, 'x', 'm'), rsf.Axis(ny, dx, GRID['oy'] + 0.5 * dx, 'y', 'm'),
             rsf.Axis(nb, 1.0, 0.0, 'frequency', 'Hz')]
    keys  = {'coord3': bands}
    p = {k: write(work / f'{k}.rsf', v, axes, keys) for k, v in
         (('eik', eik), ('eikgroup', grp), ('eikscat', scat), ('eikhits', hits), ('tomo', tomo), ('checker', chk))}
    p['holes'] = write(work / 'holes.rsf', holes, axes[:2])
    p['recs']  = write(work / 'recs.rsf', np.column_stack([e['x'], e['y'], e['z']]),
                       [rsf.Axis(3), rsf.Axis(len(e['x']), 1.0, 0.0, 'station', None)])
    jh = match_xy(e['x'], e['y'], h14['x'], h14['y'], GRID['tol'])
    print('c14 matched %d of %d' % ((jh >= 0).sum(), len(jh)))
    hv = np.full((len(jh), 2), np.nan)
    hv[:, 1] = 0.0
    for i, k in enumerate(jh):
        if k >= 0:
            hv[i, 1] = h14['in1099'][k]
            if h14['flag'][k] == 'site' and h14['dec'][k] == 0 and np.isfinite(h14['f'][k]):
                hv[i, 0] = h14['f'][k]
    p['hv'] = write(work / 'hv.rsf', hv, [rsf.Axis(2), rsf.Axis(len(hv), 1.0, 0.0, 'station', None)])
    d = rsf.open(R / 'c16_agree/data/dem25.rsf')
    z = np.asarray(d.array, dtype='=f8').copy()
    z[z <= float(d.header.get('nodata', -9999)) + 1] = np.nan
    p['dem'] = write(work / 'dem.rsf', z, list(d.axes[:2]))
    ## the array rows: c13's fundamental, c15's all-pair P refraction with its depth
    arr = [[float(s[0]), float(s[1]), float(s[2]), TYPES.index(s[3]), int(s[4]), -1, 0.0]
           for s, _ in body_rows(R / 'c13_fjdisp/c13_meas_fjdisp.txt')]
    for s, note in body_rows(R / 'c15_refr/c15_meas_refr.txt'):
        if s[3] == 'p_refraction' and s[5] != 'nan' and ' all ' in ' ' + note + ' ':
            arr.append([float(s[0]), float(s[1]), float(s[2]), 4, int(s[4]), -1, float(s[5])])
    p['array'] = write(work / 'array.rsf', np.array(arr), [rsf.Axis(7), rsf.Axis(len(arr), 1.0, 0.0, 'row', None)])
    ## the first-mode rows of c23's run4 table and the lines of c22
    lj   = json.load(open(R / 'c22_tdbayes/out/section/lines.json'))
    gid  = {k: g for g, k in enumerate(sorted(lj))}
    lin  = [[gid[k]] + list(cell_of(c)) for k in sorted(lj) for c in lj[k]]
    m1   = []
    for s, note in body_rows(R / 'c23_multimode/out/run4/c23_run4_data.txt'):
        if len(s) < 6 or s[3] != 'rayleigh_phase' or int(s[4]) != 1:
            continue
        ix, iy = cell_of(s[5])
        m1.append([float(s[0]), float(s[1]), float(s[2]), 0, 1, ix, iy, gid[re.search(r'line ([AB])', note).group(1)]])
    p['mode1'] = write(work / 'mode1.rsf', np.array(m1), [rsf.Axis(8), rsf.Axis(len(m1), 1.0, 0.0, 'row', None)])
    p['lines'] = write(work / 'lines.rsf', np.array(lin, float), [rsf.Axis(3), rsf.Axis(len(lin), 1.0, 0.0, 'cell', None)])
    ## the parameters the programs read: c11's admitted bands, c12's band errors
    m11 = body_rows(R / 'c11_eik/c11_meas_array.txt')
    m12 = body_rows(R / 'c12_tomo/c12_meas_array.txt')
    par = dict(phase=','.join(s[0] for s, _ in m11 if s[3] == 'rayleigh_phase'),
               group=','.join(s[0] for s, _ in m11 if s[3] == 'rayleigh_group'),
               tomoerr=','.join('%s:%s' % (s[0], s[2]) for s, _ in m12))
    ## the station cells the tool computes against the c11 table's
    six = np.floor((e['x'] - GRID['ox']) / dx).astype(int)
    siy = np.floor((e['y'] - GRID['oy']) / dx).astype(int)
    print('station cells by floor((x - edge)/d) equal to the c11 table\'s: %d of %d'
          % (int(((six == e['ix']) & (siy == e['iy'])).sum()), len(six)))
    return p, par


## ---------------------------------------------------------------- the comparisons

def parse_text(path):
    '''the rows of a c16 text table as token lists (f, value, sigma, type, mode, cell, depth) and their sources'''
    out = []
    for s, note in body_rows(path):
        if len(s) < 6:
            continue
        out.append((s[:6] + [s[6] if len(s) > 6 else ''], note.split(' ')[0].rstrip(',')))
    return out


def compare_rows(prog, tool, name):
    a, b = parse_text(prog), parse_text(tool)
    report(f'{name} row count', len(a) == len(b), f'program {len(a)}, datavec {len(b)}')
    bad = {k: 0 for k in ('f', 'value', 'sigma', 'type', 'mode', 'cell', 'depth')}
    first = None
    dmax  = dict(value=0.0, sigma=0.0)
    for (ra, _), (rb, _) in zip(a, b):
        for j, k in enumerate(bad):
            if k in ('f', 'value', 'sigma'):
                ok = float(ra[j]) == float(rb[j])
                if k in dmax:
                    dmax[k] = max(dmax[k], abs(float(ra[j]) - float(rb[j])))
            elif k == 'depth':
                ok = (ra[j] == '' and rb[j] == '') or (ra[j] != '' and rb[j] != '' and float(ra[j]) == float(rb[j]))
            else:
                ok = ra[j] == rb[j]
            if not ok:
                bad[k] += 1
                if first is None:
                    first = f'{ra} against {rb}'
    report(f'{name} every row equal in order, f, value, sigma, type, mode, cell and depth at the text\'s precision',
           len(a) == len(b) and not any(bad.values()),
           f'{len(a)} rows; differing {bad}; largest |d value| {dmax["value"]:g}, |d sigma| {dmax["sigma"]:g}'
           + (f'; first {first}' if first else ''))
    return b


def compare_cells(prog, tool_rsf, name):
    a = [l.split() for l in open(prog) if l.strip() and not l.startswith('#')]
    b = np.asarray(rsf.open(tool_rsf).array, dtype='=f8').reshape(-1, 5)
    bad = 0
    for ca, cb in zip(a, b):
        want = (int(ca[1]), int(ca[2]), float(ca[3]), float(ca[4]), float(ca[5]))
        got  = (int(round(cb[0])), int(round(cb[1])), float('%9.4f' % (cb[2] / 1e3)), float('%9.4f' % (cb[3] / 1e3)),
                float('%7.4f' % (cb[4] / 1e3)))
        bad += int(want != got)
    report(f'{name} every cell equal (ix, iy, x, y, surface at the text\'s precision)', len(a) == len(b) and bad == 0,
           f'program {len(a)} cells, datavec {len(b)}, differing {bad}')


def compare_agree(prog, tool_rsf):
    rows = [l.split() for l in open(prog) if l.strip() and not l.startswith('#')]
    a = np.asarray(rsf.open(tool_rsf).array, dtype='=f8')
    ns, nb = a.shape[0], a.shape[1]
    bad = dict(ratio=0, spread=0, admitted=0)
    for i, r in enumerate(rows):
        for b in range(nb):
            t = r[5 + 8 * b:13 + 8 * b]
            bad['ratio']    += int(float(t[5]) != float('%6.3f' % a[i, b, 5]))
            bad['spread']   += int(float(t[6]) != float('%6.3f' % a[i, b, 6]))
            bad['admitted'] += int(int(t[7]) != int(a[i, b, 7]))
    report('Q4 ratio, spread and admission equal at the text\'s precision', len(rows) == ns and not any(bad.values()),
           f'{len(rows)} stations by {nb} bands; differing {bad}')


def counts_q2(rows, cells_rsf):
    n = {}
    for r, src in rows:
        key = 'mode1 %s' % r[2] if src == 'mode1' else ('%s/%s' % (r[3], src))
        n[key] = n.get(key, 0) + 1
    want = {'rayleigh_phase/tomo': 10676, 'rayleigh_phase/eik': 2415, 'hvsr_peak/hvsr': 1039,
            'rayleigh_phase/array': 7, 'p_refraction/array': 1, 'mode1 0.9367': 1092, 'mode1 1.0392': 720}
    got = {k: n.get(k, 0) for k in want}
    c = np.asarray(rsf.open(cells_rsf).array).reshape(-1, 5)
    used = len({r[5] for r, _ in rows if r[5] != 'array'})
    report('Q2 the counts of sect. 5', got == want and len(rows) == 15950 and len(c) == 2126 and used == 2118,
           f'{len(rows)} rows {got}; {len(c)} cells, {used} carry rows')


def run_tool(build, p, args, out, extra):
    cmd = [str(Path(build) / 'gb'), 'datavec'] + [f'{k}={v}' for k, v in p.items()] + args + extra + [str(out)]
    pr  = subprocess.run(cmd, capture_output=True, text=True)
    print(pr.stderr.rstrip())
    if pr.returncode != 0:
        raise SystemExit(f'datavec failed: {pr.returncode}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--orig',  default=os.path.expanduser('~/Kilauea_ant/Kilauea_ambient'))
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--work',  default=None)
    arg  = ap.parse_args()
    orig = Path(arg.orig)
    with tempfile.TemporaryDirectory(prefix='gb-datavec-') as tmp:
        work = Path(arg.work or tmp)
        work.mkdir(parents=True, exist_ok=True)
        p, par = build_inputs(orig, work)
        base   = {k: v for k, v in p.items() if k not in ('mode1', 'lines')}
        common = [f'phase={par["phase"]}', f'tomoerr={par["tomoerr"]}']
        print('\nQ1: run3 (group=%s)' % par['group'])
        run_tool(arg.build, base, common + [f'group={par["group"]}'], work / 'q1.rsf',
                 [f'cellsout={work / "q1_cells.rsf"}', f'agreeout={work / "q1_agree.rsf"}', f'textout={work / "q1.txt"}'])
        compare_rows(orig / 'REV2/c16_agree/c16_data.txt', work / 'q1.txt', 'Q1')
        compare_cells(orig / 'REV2/c16_agree/c16_cells.txt', work / 'q1_cells.rsf', 'Q1')
        compare_agree(orig / 'REV2/c16_agree/c16_agreement_stations.txt', work / 'q1_agree.rsf')
        print('\nQ2: run5')
        run_tool(arg.build, p, common + ['tomodrop=0.45,0.50,1.145', 'onephase=y', 'psig=0.10', 'm1sig=0.15'],
                 work / 'q2.rsf', [f'cellsout={work / "q2_cells.rsf"}', f'textout={work / "q2.txt"}'])
        rows = compare_rows(orig / 'REV3/run5/data/c16_data_run5.txt', work / 'q2.txt', 'Q2')
        compare_cells(orig / 'REV3/run5/data/c16_cells_run5.txt', work / 'q2_cells.rsf', 'Q2')
        counts_q2(rows, work / 'q2_cells.rsf')
    print('\nparity_data_vector: %s' % ('every comparison passed' if fails == 0 else f'{fails} failed'))
    print('Q3 (Q2\'s table through jointvs at fixed weights on the P3 box) is not run here: a long jointvs run')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
