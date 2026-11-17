# the recovery tool: the anomaly of a recovered field in disks against a ring, and the share of the true anomaly it holds.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e scripts
#             d1_common.py and d1_metrics.py, a maintainer's program.
'''
the recovery tool: docs/specs/noise-synthetics-v1.md sect. 7.

The C shim (tools/recovery) validates the call against the registry
and execs this module. For a field v on x, y and a third axis, the
anomaly of a zone C at slice k is

    a_C(v, k) = mean over C of ln v  -  mean over R of ln v,

C a disk (xz=, yz=, rz=) and R the ring r1= <= r <= r2= about (xr=,
yr=), over the cells holding a value (finite, above zero). The
output per zone and slice: the recovered anomaly a(rec) - a(rec0),
the reference anomaly a(ref) - a(ref0), their ratio where the
reference's size is at least amin=, whether it was, and the cells
of the zone. A column model is read at elevations by elevslice
first. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'recovery'


## ---- the numerics, pure functions the reference test repeats ----------

def anomalies(lnv, zones, ringmask):
    '''
    a_C per zone and slice.

    Args:
        lnv      (array): [n3, ny, nx] ln v, nan where empty
        zones    (list):  [ny, nx] boolean masks
        ringmask (array): [ny, nx] the reference ring

    Returns:
        tuple: a [nzone, n3], cells [nzone, n3]
    '''
    n3 = lnv.shape[0]
    a  = np.full((len(zones), n3), np.nan)
    nc = np.zeros((len(zones), n3), int)
    for k in range(n3):
        fin = np.isfinite(lnv[k])
        rr  = ringmask & fin
        if not rr.any():
            continue
        ref = np.mean(lnv[k][rr])
        for i, zm in enumerate(zones):
            sel = zm & fin
            nc[i, k] = int(sel.sum())
            if sel.any():
                a[i, k] = np.mean(lnv[k][sel]) - ref
    return a, nc


def along3(lnv, a3, want):
    '''ln v interpolated linearly along axis 3 to the coordinates want.'''
    if len(a3) == len(want) and np.allclose(a3, want, rtol=1e-6, atol=1e-9):
        return lnv
    out = np.empty((len(want),) + lnv.shape[1:])
    for j, w in enumerate(want):
        i = int(np.clip(np.searchsorted(a3, w) - 1, 0, len(a3) - 2))
        u = (w - a3[i]) / (a3[i + 1] - a3[i])
        out[j] = (1.0 - u) * lnv[i] + u * lnv[i + 1]
    return out


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out  = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one recovered field, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the table is written to a named file: out=rec.rsf or a second '
                   'positional')
        if 'ref' not in opt:
            t.fail('ref= must be given')
        xz, yz, rz = t.floats('xz'), t.floats('yz'), t.floats('rz')
        if not (len(xz) == len(yz) == len(rz)) or not xz:
            t.fail('xz=, yz= and rz= list the same number of zones')
        if min(rz) <= 0:
            t.fail('need every rz > 0')
        xr, yr = t.f('xr'), t.f('yr')
        r1, r2 = t.f('r1'), t.f('r2')
        amin   = t.f('amin', 0.0)
        if not (0 <= r1 < r2) or amin < 0:
            t.fail('need 0 <= r1 < r2 and amin >= 0')

        names = {'rec': files[0], 'ref': opt['ref']}
        for k in ('rec0', 'ref0'):
            if k in opt:
                names[k] = opt[k]
        flds = {k: sg.read_field(p, t.fail, f'{k}=' if k != 'rec' else 'the input')
                for k, p in names.items()}
        ax = flds['rec'][1]
        for k, (v, bx) in flds.items():
            if not sg.same_plane(ax, bx):
                t.fail(f'{k}= must share the input\'s x and y axes')

        want = sg.centres(ax[2])
        lnv  = {}
        for k, (v, bx) in flds.items():
            lv = np.where(sg.modelled(v), np.log(np.where(sg.modelled(v), v, 1.0)), np.nan)
            a3 = sg.centres(bx[2])
            if bx[2].n != ax[2].n or not np.allclose(a3, want, rtol=1e-6, atol=1e-9):
                if bx[2].n < 2 or want.min() < a3.min() - 1e-9 * abs(a3).max() \
                        or want.max() > a3.max() + 1e-9 * abs(a3).max():
                    t.fail(f'{k}= covers axis 3 from {a3.min():g} to {a3.max():g}, '
                           f'not the input\'s {want.min():g} to {want.max():g}')
                lv = along3(lv, a3, want)
            lnv[k] = lv
        a3ax = ax[2]

        x = sg.centres(ax[0])
        y = sg.centres(ax[1])
        zones = [np.hypot(x[None, :] - a, y[:, None] - b) <= r for a, b, r in zip(xz, yz, rz)]
        rr    = np.hypot(x[None, :] - xr, y[:, None] - yr)
        ring  = (rr >= r1) & (rr <= r2)
        a  = {k: anomalies(lv, zones, ring) for k, lv in lnv.items()}
        num = a['rec'][0] - (a['rec0'][0] if 'rec0' in a else 0.0)
        den = a['ref'][0] - (a['ref0'][0] if 'ref0' in a else 0.0)
        use = np.isfinite(num) & np.isfinite(den) & (np.abs(den) >= amin) & (den != 0)
        rat = np.where(use, num / np.where(use, den, 1.0), 0.0)
        tab = np.stack([np.nan_to_num(num), np.nan_to_num(den), rat, use.astype(float),
                        a['rec'][1].astype(float)], axis=-1)          # [zone, slice, 5]
        line = cliargs.stamp(PROG, opt, files)
        axes = [rsf.Axis(5, 1.0, 0.0, None, None),
                rsf.Axis(len(zones), 1.0, 0.0, 'Zone', None), a3ax]
        with rsf.create(out, axes, dtype='float32', history=line, pack=pack) as g:
            g.array[:] = np.transpose(tab, (1, 0, 2)).astype('=f4')
        nleft = int((~use).sum())
        print(f'{PROG}: {len(zones)} zones by {a3ax.n} slices; {nleft} ratios left out '
              f'(reference anomaly below amin={amin:g} or a zone without cells)',
              file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
