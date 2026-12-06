# the srclocate tool: a point source and velocity fitted by grid search to the peak lags of one-sided pairs.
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
# Algorithm:  after Girard (2026), Kilauea_ambient SRCTEST script
#             src_locate.py, a maintainer's program; the source grid
#             search after Shapiro, Ritzwoller and Bensen (2006),
#             Geophysical Research Letters 33:L18310,
#             doi:10.1029/2006GL027010.
'''
the srclocate tool: docs/specs/source-location-v1.md sect. 3 items 5
and 6.

run() is the tool: typed arguments in, the cost map, the velocity map
and the best node out as stores held in memory (ADR 0046, the
amendment of 2026-12-01). main(argv) is its command line, which the C
shim (tools/srclocate) execs after validating the call against the
registry: it parses, calls run() and writes. The one-sided pairs of a
pairasym table, those with a large enough asymmetry and
signal-to-noise ratio, are fitted by a point source: at every grid
node and every velocity of the scan the predicted lag of each pair is
the difference of the source's distances to its master and receiver
over the velocity, and the node's cost is the smallest median absolute
difference between the predicted and the measured peak lags. The
diffuse model, lag equal to distance over velocity, is fitted
alongside for comparison. numpy only.

run() reports the sign test and the summary on the logger at INFO,
and its progress at DEBUG; the command line prints the first always,
the summary once the maps are written, and the second with verbose=y
or on a terminal.
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp

PROG    = 'srclocate'
OUTPUTS = ('vout', 'bestout')
FLOATS  = ('dx', 'dy', 'margin', 'vmin', 'vmax', 'amin', 'smin', 'refx', 'refy')
INTS    = ('nv', 'nsub', 'seed')

fail = cp.refusal(PROG)


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


## ---- the numerics, pure functions the reference test repeats ----------

def node_costs(x0, y0, xm, ym, xr, yr, t, signs, vels):
    '''
    The median absolute lag residual of a source at (x0, y0) for every
    (sign, velocity), sect. 3 items 5 and 6.

    Args:
        x0, y0 (float): the node [m]
        xm, ym (array): masters of the pairs [m]
        xr, yr (array): receivers of the pairs [m]
        t      (array): measured peak lags [s]
        signs  (list):  lag signs, +1 first
        vels   (array): velocities [m/s], ascending

    Returns:
        array: residuals [len(signs) * len(vels)], sign major [s]
    '''
    dd  = np.hypot(x0 - xm, y0 - ym) - np.hypot(x0 - xr, y0 - yr)
    sv  = np.array([[s / v for v in vels] for s in signs]).reshape(-1, 1)
    return np.median(np.abs(t[None, :] - sv * dd[None, :]), axis=1)


def diffuse_cost(t, r, vels):
    '''the diffuse model |lag| = r / v at its best velocity [s].'''
    return min(np.median(np.abs(np.abs(t) - r / v)) for v in vels)


def run(tab, *, recs=None, dx=None, dy=None, margin=0.0, vmin=None, vmax=None, nv=17,
        amin=0.5, smin=3.0, nsub=40000, seed=1, sign='1', refx=None, refy=None):
    '''
    A point source and a velocity fitted by grid search to the peak
    lags of the one-sided pairs of a pairasym table.

    Args:
        tab    (str or Store): the pairasym table: n1 = 9, one pair per row
        recs   (str or Store): the stations: x, y [m] per column, n1 = 2
        dx     (float):        the grid step along x [m]
        dy     (float):        the grid step along y [m]; dx when None
        margin (float):        the grid's reach beyond the stations [m]
        vmin   (float):        the slowest velocity of the scan [m/s]
        vmax   (float):        the fastest velocity of the scan [m/s]
        nv     (int):          the velocities of the scan
        amin   (float):        the least |asymmetry| of a one-sided pair
        smin   (float):        the least signal-to-noise ratio of a one-sided pair
        nsub   (int):          the most pairs fitted, a draw of them beyond
        seed   (int):          the seed of that draw, zero or more
        sign   (str):          the lag signs scanned: 1, -1 or both
        refx   (float):        x of a reference source for the sign test [m]; none when None
        refy   (float):        y of a reference source for the sign test [m]; none when None

    Returns:
        (dict): name to MemoryStore, float32, float64 each when the table is double: out the cost map (x on axis 1, y on axis 2 [m]) [s], vout the signed best velocity at each node [m/s], bestout the best node (x, y, velocity, sign, residual, diffuse residual, residual at the reference, pairs fitted)

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(recs=None if recs is None else cliargs.name_of(recs), dx=dx, dy=dy,
                margin=margin, vmin=vmin, vmax=vmax, nv=nv, amin=amin, smin=smin, nsub=nsub,
                seed=seed, sign=sign, refx=refx, refy=refy)
    for name, val in (('recs', recs), ('dx', dx), ('vmin', vmin), ('vmax', vmax)):
        if val is None:
            fail(f'{name}= must be given')
    dx     = float(dx)
    dy     = dx if dy is None else float(dy)
    margin = float(margin)
    vmin   = float(vmin)
    vmax   = float(vmax)
    nv     = int(nv)
    amin   = float(amin)
    smin   = float(smin)
    nsub   = int(nsub)
    seed   = int(seed)
    signs  = cp.signs_of(sign, fail)
    ## a grid or a scan needs finite numbers; dmax= and the like may be inf (D17)
    for name, val in (('dx', dx), ('dy', dy), ('margin', margin), ('vmin', vmin),
                      ('vmax', vmax)):
        if not np.isfinite(val):
            fail(f'{name}={cliargs.spell(val)} is not a finite number')
    if dx <= 0 or dy <= 0 or margin < 0:
        fail('need positive dx and dy and margin >= 0')
    if not (0 < vmin <= vmax) or nv < 1 or (nv > 1 and vmin == vmax):
        fail('need 0 < vmin <= vmax and nv >= 1, vmin < vmax when nv > 1')
    if nsub < 1:
        fail('need nsub >= 1')
    haveref = (refx is not None) or (refy is not None)
    if haveref and not (refx is not None and refy is not None):
        fail('refx= and refy= go together')

    name = cliargs.name_of(tab)
    src  = cp.volume(tab, fail)
    if src.axes[0].n != 9:
        fail('the input must be a pairasym table, n1 = 9')
    tab = np.asarray(src.array, dtype='=f8').reshape(-1, 9)
    if len(tab) == 0:
        fail(f'{name} holds no pair')
    xy  = cp.read_recs(recs, None, fail)
    cp.finite_recs(xy, cliargs.name_of(recs), fail)
    ## an index that is not finite is refused before the cast, which
    ## takes a NaN as the platform likes; then master and receiver
    ## alike must name a station (D19)
    sta = tab[:, :2]
    k   = np.nonzero(~np.isfinite(sta).all(axis=1))[0]
    if len(k):
        fail(f'row {k[0]} of {name} names master {sta[k[0], 0]:g} and receiver '
             f'{sta[k[0], 1]:g}, which are not both station indices')
    im  = tab[:, 0].astype(np.int64)
    ir  = tab[:, 1].astype(np.int64)
    k   = np.nonzero((np.minimum(im, ir) < 0) | (np.maximum(im, ir) >= len(xy)))[0]
    if len(k):
        fail(f'the table names stations beyond the {len(xy)} of recs=: row {k[0]} has '
             f'master {sta[k[0], 0]:g} and receiver {sta[k[0], 1]:g}')
    r, asym, tpk, snr = tab[:, 2], tab[:, 3], tab[:, 4], tab[:, 6]
    one = (snr >= smin) & (np.abs(asym) >= amin)
    sel = np.nonzero(one)[0]
    if len(sel) == 0:
        fail(f'no one-sided pair (|asymmetry| >= {amin:g}, snr >= {smin:g}) '
             f'among {len(tab)}: lower amin= or smin=')
    ## a median over the pairs has no value at any node when a lag is NaN
    k   = sel[np.isnan(tpk[sel])]
    if len(k):
        fail(f'the peak lag of row {k[0]} of {name}, a one-sided pair, is not a number')
    nside = len(sel)
    if nside > nsub:
        if seed < 0:
            fail(f'seed={seed} is negative, where the draw of {nsub} pairs of {nside} '
                 f'takes a seed of zero or more')
        sel = np.random.default_rng(seed).choice(sel, nsub, replace=False)
    xm, ym = xy[im[sel], 0], xy[im[sel], 1]
    xr, yr = xy[ir[sel], 0], xy[ir[sel], 1]
    t      = tpk[sel]
    vels   = np.linspace(vmin, vmax, nv)
    gx, gy = cp.source_grid(xy, dx, dy, margin, fail)

    nvv  = len(vels)
    cost = np.empty((len(gy), len(gx)))
    vbst = np.empty((len(gy), len(gx)))
    best = (np.inf, 0, 0, 0)
    prog = cp.Progress(PROG, 'rows', len(gy), log)
    prog.step(0)
    for iy, y0 in enumerate(gy):
        for ix, x0 in enumerate(gx):
            res = node_costs(x0, y0, xm, ym, xr, yr, t, signs, vels)
            k   = int(np.argmin(res))
            cost[iy, ix] = res[k]
            vbst[iy, ix] = signs[k // nvv] * vels[k % nvv]
            if res[k] < best[0]:
                best = (res[k], iy, ix, k)
        prog.step(iy + 1)
    res0 = diffuse_cost(t, r[sel], vels)
    _, iy, ix, k = best
    bsign, bvel = signs[k // nvv], vels[k % nvv]
    rref = 0.0
    if haveref:
        refx, refy = float(refx), float(refy)
        rref = cost[int(np.argmin(np.abs(gy - refy))), int(np.argmin(np.abs(gx - refx)))]
        dref = (np.hypot(refx - xy[im, 0], refy - xy[im, 1])
                - np.hypot(refx - xy[ir, 0], refy - xy[ir, 1]))
        sg   = np.sign(dref)
        use  = one & (sg != 0)
        agr  = (np.sign(asym[use]) == sg[use]).mean() if use.any() else np.nan
        log.info(f'sign test on {int(use.sum())} one-sided pairs against '
                 f'({refx:g}, {refy:g}): {agr:.3f} follow a source there under sign=1 '
                 f'({1 - agr:.3f} under sign=-1); 0.5 is no directionality')

    line = cliargs.stamp_call(PROG, call, [name])
    axes = [rsf.Axis(len(gx), dx, float(gx[0]), 'x', 'm'), rsf.Axis(len(gy), dy, float(gy[0]), 'y', 'm')]
    if cp.out_type(src) == '=f4':
        row  = np.array([[gx[ix], gy[iy], bvel, bsign, best[0], res0, rref, len(sel)]],
                        dtype='=f4')
        res  = {'out':     store.MemoryStore(cost.astype('=f4'), axes, history=[line]),
                'vout':    store.MemoryStore(vbst.astype('=f4'), axes, history=[line]),
                'bestout': store.MemoryStore(row, [rsf.Axis(8, 1.0, 0.0, None, None),
                                                   rsf.Axis(1, 1.0, 0.0, None, None)],
                                             history=[line])}
    else:
        ## a double table (issue #195): the three outputs in double. the
        ## float lines above keep their text and their line numbers, so
        ## that a warning numpy prints for float input is as before
        row  = np.array([[gx[ix], gy[iy], bvel, bsign, best[0], res0, rref, len(sel)]], dtype='=f8')
        res  = {'out':     store.MemoryStore(cost, axes, history=[line]),
                'vout':    store.MemoryStore(vbst, axes, history=[line]),
                'bestout': store.MemoryStore(row, [rsf.Axis(8, 1.0, 0.0, None, None),
                                                   rsf.Axis(1, 1.0, 0.0, None, None)],
                                             history=[line])}
    said = (f'{nside} one-sided pairs of {len(tab)}' if len(sel) == nside else
            f'{len(sel)} pairs fitted of {nside} one-sided, of {len(tab)}')
    log.info(f'{said}; best source at '
             f'({gx[ix]:g}, {gy[iy]:g}) m, {bvel:g} m/s, sign {int(bsign):+d}, median '
             f'|lag residual| {best[0]:.3g} s; diffuse model {res0:.3g} s', extra=cp.CLOSING)
    return res


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=fail, doc=__doc__, outputs=OUTPUTS)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb  = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1 or files[0] == '-':
            fail('one pairasym table, named: the input is read whole')
        if 'recs' not in opt:
            fail('recs= must be given')
        if out in (None, '-', ''):
            fail('the cost map is written to a named file: out=cost.rsf or a '
                 'second positional')
        kw = {name: opt[name] for name in ('recs', 'sign') if name in opt}
        kw.update({name: getf(opt, name) for name in FLOATS if name in opt})
        kw.update({name: geti(opt, name, None) for name in INTS if name in opt})
        ## a number that is not finite, named as it was typed
        for name in ('dx', 'dy', 'margin', 'vmin', 'vmax'):
            if name in kw and not np.isfinite(kw[name]):
                fail(f'{name}={opt[name]} is not a finite number')
        with cp.notes_on_stderr(PROG, verb):
            res  = run(files[0], **kw)
            line = cliargs.stamp(PROG, opt, files)
            store.write(out, res['out'], history=line, pack=pack)
            for name in OUTPUTS:
                if opt.get(name):
                    store.write(opt[name], res[name], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
