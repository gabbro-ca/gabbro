#!/usr/bin/env python3
# parity of the jointvs start column with the maintainer's Kilauea program.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
parity of `jointvs startrule=powerlaw alphav=` with the program's
start column (docs/specs/joint-vs-v1.md sect. 6, P6 and D4). The
program's tables are outside this repository, so this script is not
part of make check: it runs where a checkout of Kilauea_ambient is,
rebuilds the array rows the start was fitted to, runs the tool and
prints every number it compares.

    python3 tests/tools/parity_start_column.py --orig <Kilauea_ambient> \\
        [--build build-make] [--work DIR] [--rows record|frozen]

P6 the start column of run1 and run5, REV2/c17_joint/run1/c17_run1_start.npz
   (made 2026-10-07 04:26 MDT): fit_column of c9_invert/invert_joint.py
   on the array rows of the c16 rule of that morning, the sets c11 (the
   eikonal array medians), c13 (fjdisp) and c14 (the GTI H/V median);
   the c15 P refraction left out (start_skip_types), Vp/Vs held at 1.8.

--rows frozen makes the column with the same settings on the array rows
   of the frozen data vector instead, REV2/c16_agree/c16_data.txt as
   rewritten 2026-10-08 13:36 MDT (the sets c13 and c15), less the types
   run1's parameter file leaves out of the start (start_skip_types): the
   column the Kilauea flow would start from on those rows (D4, point 2).
   It is no parity check: it prints the column, its pick and how far it
   lies from the start of record, and fails only when the tool does.

The table, the column and the ladder (ladder.rsf) are packed files, kept
in --work when it is given.
'''
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402

TYPES = ('rayleigh_phase', 'rayleigh_group', 'hvsr_peak', 's_refraction', 'p_refraction')

## the program's settings of the start (invert_volume_run1.py PAR, run1/c17_run1_par.json, invert_joint.py PAR)
PAR = {
    'zsurf'   : 1090.0,                                       # [m] the array column's surface
    'betas'   : '0.01,0.03,0.1,0.3,1,3,10,30,100,300',       # col_betas
    'alphav'  : 0.3,                                          # col_alpha, toward the start
    'alphak'  : 1e6,                                          # Vp/Vs held at kappa0 = 1.8
    'niter'   : 20,                                           # col_niter
    'vmax'    : 4000.0,                                       # [m/s] col_vmax
    'felo'    : 0.4,                                          # [Hz] the program's fixed ellipticity grid
    'fehi'    : 4.0,
    'ne'      : 48,
    'tol'     : 0.01,                                         # relative, per layer
}

fails = 0


def report(name, ok, detail=''):
    global fails
    fails += 0 if ok else 1
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, (': ' + detail) if detail else ''))


def meas(path):
    '''a c9e-format table: (f, value, sigma, type, mode, the comment)'''
    out = []
    for line in open(path):
        body, _, note = line.partition('#')
        s = body.split()
        if len(s) >= 4:
            out.append((float(s[0]), float(s[1]), float(s[2]), s[3], int(s[4]) if len(s) > 4 else 0, s[5:] + [note]))
    return out


def array_rows(orig):
    '''the array rows of the c16 rule before 2026-10-07 without the P refraction, the table's form (cell -1)'''
    rev2 = orig / 'REV2'
    rows = meas(rev2 / 'c11_eik/c11_meas_array.txt') + meas(rev2 / 'c13_fjdisp/c13_meas_fjdisp.txt')
    rows += [r for r in meas(rev2 / 'c14_hvsr/c14_meas_hvsr.txt') if 'GTI' in r[5]]
    return np.array([[f, v, s, TYPES.index(t), m, -1, 0.0] for f, v, s, t, m, _ in rows])


def frozen_rows(orig):
    '''the array rows of the frozen vector (cell 'array' of c16_data.txt) less run1's start_skip_types, the table's form'''
    rev2 = orig / 'REV2'
    skip = json.load(open(rev2 / 'c17_joint/run1/c17_run1_par.json')).get('start_skip_types', [])
    out  = []
    for f, v, s, t, m, extra in meas(rev2 / 'c16_agree/c16_data.txt'):
        if extra[0] != 'array' or t in skip:
            continue
        out.append([f, v, s, TYPES.index(t), m, -1, float(extra[1]) if t.endswith('refraction') else 0.0])
    return np.array(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--orig',  default=os.path.expanduser('~/Kilauea_ant/Kilauea_ambient'))
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--work',  default=None)
    ap.add_argument('--rows',  default='record', choices=('record', 'frozen'))
    arg  = ap.parse_args()
    orig = Path(arg.orig)
    ref  = np.load(orig / 'REV2/c17_joint/run1/c17_run1_start.npz')
    with tempfile.TemporaryDirectory(prefix='gb-startcol-') as tmp:
        work = Path(arg.work or tmp)
        work.mkdir(parents=True, exist_ok=True)
        tab  = array_rows(orig) if arg.rows == 'record' else frozen_rows(orig)
        kind = {TYPES[t]: int((tab[:, 3] == t).sum()) for t in np.unique(tab[:, 3]).astype(int)}
        print(f'P6 ({arg.rows} rows): {len(tab)} array rows {kind}')
        tp = work / 'table.rsf'
        with rsf.create(tp, axes=[rsf.Axis(7, 1, 0, 'field', None), rsf.Axis(len(tab), 1, 0, 'row', None)],
                        data_format='native_double', pack=True) as w:
            w.array[:] = tab
        out = work / 'column.rsf'
        cmd = [str(Path(arg.build) / 'gb'), 'jointvs', 'startrule=powerlaw', f'zsurf={PAR["zsurf"]:g}',
               f'betas={PAR["betas"]}', f'alphav={PAR["alphav"]:g}', f'alphak={PAR["alphak"]:g}',
               f'niter={PAR["niter"]}', f'vmax={PAR["vmax"]:g}', 'fewin=0', f'felo={PAR["felo"]:g}',
               f'fehi={PAR["fehi"]:g}', f'ne={PAR["ne"]}', 'tolcost=0', 'warm=n', 'flat=corner', 'nprobe=0',
               'quiet=y', 'pack=y', f'ladderout={work / "ladder.rsf"}', str(tp), str(out)]
        pr = subprocess.run(cmd, capture_output=True, text=True)
        report('P6 jointvs runs', pr.returncode == 0, pr.stderr.strip().splitlines()[-1] if pr.stderr else '')
        if pr.returncode:
            return 1
        got = np.array(rsf.RsfFile(out).array, float).ravel()
        h   = rsf.RsfFile(out).header
        want = 1e3 * ref['vs0']
        rel  = np.abs(got / want - 1)
        print('  gabbro  ' + ' '.join('%.0f' % v for v in got))
        print('  program ' + ' '.join('%.0f' % v for v in want))
        if arg.rows == 'record':
            report('P6 the pick', float(h['jointvs_beta_ver']) == float(ref['beta']),
                   f'beta {h["jointvs_beta_ver"]} against {float(ref["beta"]):g}; rms {h["jointvs_rms"]} against {float(ref["rms"]):.6g}')
            report(f'P6 the start column within {100 * PAR["tol"]:g} per cent per layer', rel.max() < PAR['tol'],
                   f'largest {100 * rel.max():.2f} per cent (layer {int(rel.argmax())}), median {100 * np.median(rel):.3f}')
        else:
            print(f'  the pick beta {h["jointvs_beta_ver"]} (the record\'s {float(ref["beta"]):g} on the rows of 2026-10-07); '
                  f'rms {h["jointvs_rms"]} on these rows; from the start of record: largest {100 * rel.max():.2f} per cent '
                  f'(layer {int(rel.argmax())}), median {100 * np.median(rel):.3f}')
    print('\nparity_start_column: %s' % ('every comparison passed' if fails == 0 else f'{fails} failed'))
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
