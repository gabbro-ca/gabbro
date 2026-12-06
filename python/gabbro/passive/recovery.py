# the recovery tool: the anomaly of a recovered field in disks against a ring, and the share of the true anomaly it holds.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e scripts
#             d1_common.py and d1_metrics.py, a maintainer's program.
'''
the recovery tool: docs/specs/noise-synthetics-v1.md sect. 7.

run() is the tool: typed arguments in, the table out as a store held
in memory (ADR 0046, the amendment of 2026-12-01). main(argv) is its
command line, which the C shim (tools/recovery) execs after
validating the call against the registry: it parses, calls run() and
writes. For a field v on x, y and a third axis, the anomaly of a zone
C at slice k is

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

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG   = 'recovery'
LISTS  = ('xz', 'yz', 'rz')
FLOATS = ('xr', 'yr', 'r1', 'r2', 'amin')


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


def run(rec, *, ref=None, rec0=None, ref0=None, xz=None, yz=None, rz=None, xr=None, yr=None,
        r1=None, r2=None, amin=0.0):
    '''
    The anomaly of a recovered field in disks against a ring, and the
    share of the reference anomaly it holds.

    Args:
        rec  (str or Store): the recovered field: x and y on axes 1 and 2 [m], any third axis
        ref  (str or Store): the reference field, a true or an observed model
        rec0 (str or Store): a recovered field whose anomaly is taken from rec's; none when None
        ref0 (str or Store): a reference field whose anomaly is taken from ref's; none when None
        xz   (list):         x of each zone's centre [m]
        yz   (list):         y of each zone's centre [m]
        rz   (list):         each zone's radius [m]
        xr   (float):        x of the reference ring's centre [m]
        yr   (float):        y of the reference ring's centre [m]
        r1   (float):        the ring's inner radius [m]
        r2   (float):        the ring's outer radius [m]
        amin (float):        the least size of the reference anomaly a ratio is taken over

    Returns:
        (MemoryStore): float32, n1 = 5 (the recovered anomaly, the reference anomaly, the ratio, 1 where it was taken, the zone's cells), zones on axis 2, rec's axis 3 on axis 3

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    zl   = {k: None if v is None else [float(z) for z in np.atleast_1d(v)]
            for k, v in (('xz', xz), ('yz', yz), ('rz', rz))}
    call = dict(ref=None if ref is None else cliargs.name_of(ref),
                rec0=None if rec0 is None else cliargs.name_of(rec0),
                ref0=None if ref0 is None else cliargs.name_of(ref0),
                **zl, xr=xr, yr=yr, r1=r1, r2=r2, amin=amin)
    sg.given(fail, 'ref', ref)
    xz, yz, rz = (sg.given(fail, k, zl[k]) for k in LISTS)
    if not (len(xz) == len(yz) == len(rz)) or not xz:
        fail('xz=, yz= and rz= list the same number of zones')
    if min(rz) <= 0:
        fail('need every rz > 0')
    xr   = float(sg.given(fail, 'xr', xr))
    yr   = float(sg.given(fail, 'yr', yr))
    r1   = float(sg.given(fail, 'r1', r1))
    r2   = float(sg.given(fail, 'r2', r2))
    amin = float(amin)
    if not (0 <= r1 < r2) or amin < 0:
        fail('need 0 <= r1 < r2 and amin >= 0')

    names = {'rec': rec, 'ref': ref}
    for k, p in (('rec0', rec0), ('ref0', ref0)):
        if p is not None:
            names[k] = p
    flds = {k: sg.read_field(p, fail, f'{k}=' if k != 'rec' else 'the input')
            for k, p in names.items()}
    ax = flds['rec'][1]
    for k, (v, bx) in flds.items():
        if not sg.same_plane(ax, bx):
            fail(f'{k}= must share the input\'s x and y axes')

    want = sg.centres(ax[2])
    lnv  = {}
    for k, (v, bx) in flds.items():
        lv = np.where(sg.modelled(v), np.log(np.where(sg.modelled(v), v, 1.0)), np.nan)
        a3 = sg.centres(bx[2])
        if bx[2].n != ax[2].n or not np.allclose(a3, want, rtol=1e-6, atol=1e-9):
            if bx[2].n < 2 or want.min() < a3.min() - 1e-9 * abs(a3).max() \
                    or want.max() > a3.max() + 1e-9 * abs(a3).max():
                fail(f'{k}= covers axis 3 from {a3.min():g} to {a3.max():g}, '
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
    axes = [rsf.Axis(5, 1.0, 0.0, None, None),
            rsf.Axis(len(zones), 1.0, 0.0, 'Zone', None), a3ax]
    nleft = int((~use).sum())
    log.info(f'{len(zones)} zones by {a3ax.n} slices; {nleft} ratios left out '
             f'(reference anomaly below amin={amin:g} or a zone without cells)')
    line = cliargs.stamp_call(PROG, call, [rec])
    return store.MemoryStore(np.ascontiguousarray(np.transpose(tab, (1, 0, 2)), dtype='=f4'),
                             axes, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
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
        kw = {name: opt[name] for name in ('ref', 'rec0', 'ref0') if name in opt}
        kw.update({name: t.floats(name) for name in LISTS if name in opt})
        kw.update({name: t.f(name) for name in FLOATS if name in opt})
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
