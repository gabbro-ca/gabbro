#!/usr/bin/env python3
# parity of rayleigh, jointvs and refrhead with the maintainer's Kilauea programs they port.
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
parity of the ported tools with the programs they port
(docs/specs/joint-vs-v1.md sect. 6, P1 to P4). The programs are the
maintainer's own (Kilauea_ambient REV2), outside this repository, so
this script is not part of make check: it runs where a checkout of
them is, and prints every number it compares.

    python3 tests/tools/parity_joint_vs.py --orig <Kilauea_ambient> \\
        [--work DIR] [--cells ix0,ix1,iy0,iy1] [--nproc 2] [--skip-volume]

P1 the kernel at one model against the program's forward (disba).
P2 the volume at fixed weights with disba as the forward inside
   jointvs: the solver, the smoothing and the posterior alone.
P3 the volume at fixed weights, end to end, the native kernel.
P4 refrhead's fit against c15_headwave.analyse on synthetic gathers.
P5 with --ladder: the program's ladder of 1, 10, 100 and jointvs's
   (native, then with disba inside), the picks and the volumes.
The program needs disba and scipy; the tools need numpy only.
'''
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402
from gabbro.passive import jointvs as jv                      # noqa: E402

TYPES = jv.TYPES


def subset(orig, ix, iy, work):
    '''the frozen run5 vector cut to the cells in a box, as the program's text and as jointvs's rsf'''
    r5    = orig / 'REV3/run5/data'
    cells = [l.split() for l in open(r5 / 'c16_cells_run5.txt') if l.strip() and not l.startswith('#')]
    keep  = [c for c in cells if ix[0] <= int(c[1]) <= ix[1] and iy[0] <= int(c[2]) <= iy[1]]
    ids   = {c[0]: i for i, c in enumerate(keep)}
    rows  = []
    with open(work / 'data.txt', 'w') as t:
        for line in open(r5 / 'c16_data_run5.txt'):
            s = line.split('#')[0].split()
            if len(s) < 6 or not (s[5] in ids or s[5] == 'array'):
                continue
            t.write(line)
            rows.append([float(s[0]), float(s[1]), float(s[2]), TYPES.index(s[3]), int(s[4]),
                         ids.get(s[5], -1), float(s[6]) if len(s) > 6 else 0.0])
    with open(work / 'cells.txt', 'w') as t:
        for c in keep:
            t.write(' '.join(c) + '\n')
    a = np.array(rows, float)
    with rsf.create(work / 'data.rsf', [rsf.Axis(7, 1, 0, 'field', None), rsf.Axis(len(a), 1, 0, 'row', None)],
                    data_format='native_double', pack=True) as w:
        w.array[:] = a
    c = np.array([[int(q[1]), int(q[2]), 1e3 * float(q[3]), 1e3 * float(q[4]), 1e3 * float(q[5])] for q in keep])
    with rsf.create(work / 'cells.rsf', [rsf.Axis(5, 1, 0, 'field', None), rsf.Axis(len(c), 1, 0, 'cell', None)],
                    data_format='native_double', pack=True) as w:
        w.array[:] = c
    return len(keep), len(a)


def program(orig):
    sys.path.insert(0, str(orig / 'REV2/c17_joint'))
    import invert_volume as iv                                  # noqa: E402
    P = dict(iv.PAR)
    P.update(json.load(open(orig / 'REV2/c17_joint/run3/c17_run3_par.json')))
    return iv, P


def disba_forward(iv, P):
    '''the program's forward behind jointvs's forward_batch'''
    def fb(th, vs, kap, data, par_):
        d = iv.make_data(data['f'], data['val'], data['sig'], [TYPES[t] for t in data['typ']], data['mode'],
                         ['x'] * len(data['f']), data['depth'])
        return np.array([iv.forward(th, vs[i], kap[i], d, P) for i in range(vs.shape[0])])
    return fb


def p1(orig, work):
    '''the kernel at the program's own solution, row by row'''
    iv, P = program(orig)
    sol   = np.load(work / 'orig.npz', allow_pickle=True)
    data  = jv.read_table(work / 'data.rsf')
    cells, _ = jv.build_cells(data, jv.read_cells(work / 'cells.rsf'), jv.PAR)
    worst = {}
    for i, c in enumerate(cells):
        d  = c['data']
        pn = jv.forward_batch(c['th'], sol['vs'][i][None], sol['kappa'][i][None], d, jv.PAR)[0]
        po = disba_forward(iv, P)(c['th'], sol['vs'][i][None], sol['kappa'][i][None], d, None)[0]
        for t in np.unique(d['typ']):
            k = d['typ'] == t
            worst[TYPES[t]] = max(worst.get(TYPES[t], 0.0), float(np.nanmax(np.abs(pn[k] / po[k] - 1))))
    for t, v in worst.items():
        print(f'P1 {t:15s} largest relative difference from the program at its solution: {v:.2e}')


def volume(orig, work, mode, nproc):
    '''jointvs at the program's fixed weights, 30 and 10, from the run1 start column'''
    iv, P = program(orig)
    if mode == 'disba':
        jv.forward_batch = disba_forward(iv, P)
        nproc = 1
    par   = dict(jv.PAR, n_probe=8)
    data  = jv.read_table(work / 'data.rsf')
    cells, _ = jv.build_cells(data, jv.read_cells(work / 'cells.rsf'), par)
    vs0   = np.load(orig / 'REV2/c17_joint/run1/c17_run1_start.npz')['vs0']
    t0    = time.time()
    res   = jv.invert(data, cells, par, vs0, nproc=nproc, fixed=(30.0, 10.0))
    post  = jv.posterior(res['run'], res['ops'], par, 8)
    sol   = np.load(work / 'orig.npz', allow_pickle=True)
    nl    = len(cells[0]['th'])
    m     = res['run']['m']
    dv    = np.abs(np.exp(m[:, :nl]) / sol['vs'] - 1)
    dk    = np.abs(np.exp(m[:, nl:]) / sol['kappa'] - 1)
    tag   = 'P2 (disba inside jointvs)' if mode == 'disba' else 'P3 (native kernel)'
    print(f'{tag}: {time.time() - t0:.0f} s; rms {res["run"]["rms"]:.6f}, the program {float(sol["rms"]):.6f}')
    print(f'{tag}: Vs largest relative difference {dv.max():.2e}, median {np.median(dv):.2e}; Vp/Vs {dk.max():.2e}')
    print(f'{tag}: block-Jacobi sd {np.nanmax(np.abs(post["sd_bj"][:, :nl] / sol["sd_vs_bj"] - 1)):.2e}, '
          f'Hutchinson sd {np.nanmax(np.abs(post["sd_hut"][:, :nl] / sol["sd_vs_hut"] - 1)):.2e}, sensitivity '
          f'{np.nanmax(np.abs(jv.sensitivity(res["run"])[:, :nl] / sol["sens_vs"] - 1)):.2e}')


def p5(orig, work, nproc):
    '''the ladder of 1, 10, 100, warm started from the smoothest rung, with the companion'''
    if not (work / 'orig_ladder.npz').exists():
        par = json.load(open(orig / 'REV2/c17_joint/run3/c17_run3_par.json'))
        par.update(n_probe=8, betas=[1.0, 10.0, 100.0])
        json.dump(par, open(work / 'par_ladder.json', 'w'))
        subprocess.run([sys.executable, str(orig / 'REV2/c17_joint/invert_volume.py'), '--table', str(work / 'data.txt'),
                        '--cells', str(work / 'cells.txt'), '--par', str(work / 'par_ladder.json'), '--out',
                        str(work / 'orig_ladder'), '--start', str(orig / 'REV2/c17_joint/run1/c17_run1_start.npz'),
                        '--companion', '--nproc', str(nproc)], check=True, capture_output=True)
    sol = np.load(work / 'orig_ladder.npz', allow_pickle=True)
    iv, P = program(orig)
    P['betas'] = [1.0, 10.0, 100.0]
    for mode in ('native', 'disba'):
        if mode == 'disba':
            jv.forward_batch = disba_forward(iv, P)
        par  = dict(jv.PAR, betas=[1.0, 10.0, 100.0], verbose=False)
        data = jv.read_table(work / 'data.rsf')
        cells, _ = jv.build_cells(data, jv.read_cells(work / 'cells.rsf'), par)
        vs0  = np.load(orig / 'REV2/c17_joint/run1/c17_run1_start.npz')['vs0']
        res  = jv.invert(data, cells, par, vs0, nproc=1 if mode == 'disba' else nproc, companion=True)
        nl   = len(cells[0]['th'])
        dv   = np.abs(np.exp(res['run']['m'][:, :nl]) / sol['vs'] - 1)
        print(f'P5 ({mode}): picks {[p[:3] for p in res["lad"]["picks"]]}, the program\'s '
              f'({float(sol["beta_lat"]):g}, {float(sol["beta_ver"]):g}); rms {res["run"]["rms"]:.4f} against '
              f'{float(sol["rms"]):.4f}; Vs largest relative difference {dv.max():.2e}, median {np.median(dv):.2e}')


def p4(orig):
    '''refrhead's fit against the program's on synthetic gathers'''
    try:
        from gabbro.passive import refrhead as rh               # noqa: E402
    except ImportError:
        print('P4 skipped: refrhead is not in this tree')
        return
    for p in ('REV2/c15_refr', 'NEW_CODES', 'REV1/c3_vsg', 'REV1/c4_disp'):
        sys.path.insert(0, str(orig / p))
    import c15_headwave as hw                                   # noqa: E402
    from c15_caldera import fk_window as fk0                    # noqa: E402
    for c0, t00, typ in ((4430.0, 1.03, 'p_refr'), (3600.0, 0.6, 'p_refr'), (2500.0, 0.4, 's_refr')):
        rng = np.random.default_rng(int(c0))
        lag = (np.arange(1001) - 500) * 0.02
        off = np.arange(201) * 50.0
        g   = np.zeros((len(off), len(lag)))
        f0  = 1.55 if typ == 'p_refr' else 2.1
        for i, r in enumerate(off):
            ta = r / c0 + t00
            g[i] += np.exp(-((lag - ta) * f0 * 1.2) ** 2) * np.cos(2 * np.pi * f0 * (lag - ta))
            g[i] += 1.5 * np.exp(-(lag - r / 900.0) ** 2) * np.cos(2 * np.pi * 1.4 * (lag - r / 900.0))
            g[i] += 0.3 * rng.standard_normal(len(lag))
        cfg  = hw.TYPES[typ]
        fold = np.full(len(off), 10.0)
        a = hw.analyse(fk0(g, 0.02, 50.0, cfg['win'][0], cfg['win'][1], hw.PAR['fk_taper']), lag, off, fold, 'pos',
                       0.02, hw.PAR, cfg['band'], cfg['win'], cfg['roff'], cfg['tmin'], np.random.RandomState(0),
                       boot_c=True)
        b = rh.analyse(rh.fk_window(g, 0.02, 50.0, cfg['win'][0], cfg['win'][1], rh.PAR['fk_taper']), lag, off, fold,
                       'pos', 0.02, rh.PAR, cfg['band'], cfg['win'], cfg['roff'], cfg['tmin'], np.random.RandomState(0))
        print(f'P4 {typ} {c0:.0f} m/s, t0 {t00} s: ' + ', '.join(
            f'{k} {a[k]:.4g}/{b[k]:.4g}' for k in ('c', 'hw', 'sc', 't0_c', 'st0_c', 'U', 'sU', 't0', 'st0')))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--orig', required=True, help='a checkout of Kilauea_ambient')
    ap.add_argument('--work', default='')
    ap.add_argument('--cells', default='58,61,109,112', help='ix0,ix1,iy0,iy1 of the box of cells')
    ap.add_argument('--nproc', type=int, default=2)
    ap.add_argument('--skip-volume', action='store_true')
    ap.add_argument('--ladder', action='store_true', help='also P5, about 15 minutes')
    a    = ap.parse_args()
    orig = Path(a.orig).expanduser()
    work = Path(a.work or tempfile.mkdtemp(prefix='parity-jv-'))
    work.mkdir(parents=True, exist_ok=True)
    box  = [int(v) for v in a.cells.split(',')]
    nc, nr = subset(orig, box[:2], box[2:], work)
    print(f'subset: {nc} cells, {nr} rows in {work}')
    if not (work / 'orig.npz').exists():
        par = json.load(open(orig / 'REV2/c17_joint/run3/c17_run3_par.json'))
        par['n_probe'] = 8
        json.dump(par, open(work / 'par.json', 'w'))
        subprocess.run([sys.executable, str(orig / 'REV2/c17_joint/invert_volume.py'), '--table', str(work / 'data.txt'),
                        '--cells', str(work / 'cells.txt'), '--par', str(work / 'par.json'), '--out', str(work / 'orig'),
                        '--start', str(orig / 'REV2/c17_joint/run1/c17_run1_start.npz'), '--beta_lat', '30',
                        '--beta_ver', '10', '--nproc', str(a.nproc)], check=True, capture_output=True)
    p1(orig, work)
    if not a.skip_volume:
        volume(orig, work, 'native', a.nproc)
        volume(orig, work, 'disba', 1)
    p4(orig)
    if a.ladder:
        p5(orig, work, a.nproc)


if __name__ == '__main__':
    main()
