#!/usr/bin/env python3
# the delaytime tool: the near-surface model of refraction statics from first-break picks (issue #520, step 2).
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
the delaytime tool: the near-surface model of refraction statics from
first-break picks (issue #520, step 2).

run() is the tool: a table of head-wave picks in, the delay time, the
refractor's velocity and, with v1=, the refractor's depth along the
line out, and the residual of every pick, as stores held in memory by
name with out first (ADR 0046, the amendment of 2026-12-01). main(argv)
is its command line, which the C shim (tools/delaytime) execs.

Every pick is t = D(xs) + D(xr) + the integral of the refractor's
slowness S from xs to xr, scaled to the true source-receiver distance
(the least-squares form of the plus-minus method; Palmer, 1986;
Lawton, 1989): D on a grid of ddel= metres and S on one of dslo=
metres, each linear between its nodes and held at its ends, smoothed
by second differences weighted lamd= and lams=, S damped toward 1/v0=
by 1e-3 lams=, and the fit reweighted niter= times by Huber's weights
of width huber= seconds so that stray picks do not pull it. The depth
under a node is D V1 V2 / sqrt(V2^2 - V1^2).
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG    = 'delaytime'
OUTPUTS = ('resout', 'slowout')
FLOATS  = ('ddel', 'dslo', 'lamd', 'lams', 'v0', 'v1', 'huber', 'x0', 'x1')
NSUB    = 200               # points of each path's integral


def grid_of(x0, x1, step):
    '''nodes from the multiple of step at or below x0, step apart, while below x1 + step (np.arange's nodes), two at least'''
    lo = np.floor(x0 / step) * step
    g  = np.arange(lo, x1 + step, step)
    return g if g.size >= 2 else np.array([lo, lo + step])


def interp_matrix(xq, grid):
    '''the linear interpolation from grid values to the points xq, held at the grid's ends'''
    xq = np.clip(xq, grid[0], grid[-1])
    i  = np.clip(np.searchsorted(grid, xq) - 1, 0, grid.size - 2)
    w  = (xq - grid[i]) / (grid[i + 1] - grid[i])
    a  = np.zeros((xq.size, grid.size))
    a[np.arange(xq.size), i] = 1.0 - w
    a[np.arange(xq.size), i + 1] = w
    return a


def path_matrix(x0, x1, grid):
    '''the integral from x0 to x1 of a field linear on grid, by the mean of NSUB points times the length'''
    a = np.zeros((x0.size, grid.size))
    for k in range(x0.size):
        xs   = np.linspace(x0[k], x1[k], NSUB)
        a[k] = interp_matrix(xs, grid).mean(0) * abs(x1[k] - x0[k])
    return a


def second_diff(n):
    '''the second-difference operator on n points'''
    d = np.zeros((max(n - 2, 0), n))
    for i in range(n - 2):
        d[i, i:i + 3] = (1.0, -2.0, 1.0)
    return d


def invert(xs, xr, dist, t, dgrid, sgrid, lamd, lams, s0, niter, huber):
    '''(delay on dgrid, slowness on sgrid, residuals, weights)'''
    ad  = interp_matrix(xs, dgrid) + interp_matrix(xr, dgrid)
    asl = path_matrix(xs, xr, sgrid) * (dist / np.maximum(np.abs(xr - xs), 1e-3))[:, None]
    a   = np.hstack([ad, asl])
    nd, ns = dgrid.size, sgrid.size
    damp = np.zeros((ns, nd + ns))
    damp[:, nd:] = np.eye(ns) * 1e-3 * lams
    reg  = np.vstack([np.hstack([second_diff(nd) * lamd, np.zeros((max(nd - 2, 0), ns))]),
                      np.hstack([np.zeros((max(ns - 2, 0), nd)), second_diff(ns) * lams]), damp])
    rhs  = np.concatenate([np.zeros(max(nd - 2, 0) + max(ns - 2, 0)), damp[:, nd:] @ np.full(ns, s0)])
    w    = np.ones(t.size)
    for _ in range(max(niter, 1)):
        m   = np.linalg.lstsq(np.vstack([a * w[:, None], reg]), np.concatenate([t * w, rhs]), rcond=None)[0]
        res = t - a @ m
        w   = np.where(np.abs(res) <= huber, 1.0, np.sqrt(huber / np.maximum(np.abs(res), 1e-300)))
    return m[:nd], m[nd:], res, w


def run(picks, *, ddel=10.0, dslo=50.0, lamd=3.0, lams=300.0, v0=None, v1=None, niter=6, huber=0.004,
        x0=None, x1=None):
    '''
    A refractor's delay times and slowness along a line from head-wave
    picks, by regularised least squares.

    Args:
        picks (str or Store): the picks, n1 = 4 (xs, xr, the source-receiver distance, time) or 3 (xs, xr, time), n2 = picks
        ddel  (float): the delay grid's step [m]
        dslo  (float): the slowness grid's step [m]
        lamd  (float): the weight of the delays' second differences
        lams  (float): the weight of the slowness's second differences [m]
        v0    (float): the refractor velocity the slowness is damped toward [m/s]; must be given
        v1    (float): the velocity above the refractor [m/s], for the depth
        niter (int):   the passes of the Huber reweighting
        huber (float): the width of Huber's weights [s]
        x0    (float): the grids' first position [m], default the least position of the picks
        x1    (float): the grids' last position [m], default the greatest

    Returns:
        (dict): name to MemoryStore, out first: out the model on the delay grid (n1 = 3: delay [s], V2 [m/s],
        depth [m], zero without v1=; n2 = nodes at their positions), resout every pick's residual [s],
        slowout the slowness on its own grid [s/m]

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    note = cliargs.notes(PROG)
    call = dict(ddel=ddel, dslo=dslo, lamd=lamd, lams=lams, v0=v0, v1=v1, niter=niter, huber=huber, x0=x0, x1=x1)
    sg.given(fail, 'v0', v0)
    ddel, dslo, lamd, lams, v0 = float(ddel), float(dslo), float(lamd), float(lams), float(v0)
    huber, niter = float(huber), int(niter)
    if min(ddel, dslo, v0, huber) <= 0 or min(lamd, lams) < 0 or niter < 1:
        fail('ddel=, dslo=, v0= and huber= are positive, lamd= and lams= not negative, and niter= 1 or more')
    if v1 is not None and float(v1) <= 0:
        fail('v1=, the velocity above the refractor, is positive')
    f = store.as_store(picks)
    a = np.asarray(f.array, '=f8').reshape(-1, f.axes[0].n)
    kind = '=f8' if np.dtype(f.dtype).itemsize == 8 else '=f4'          # double in, double out (issue #195)
    if f.axes[0].n not in (3, 4):
        fail(f'the picks are n1 = 4 (xs, xr, distance, time) or 3 (xs, xr, time), not n1 = {f.axes[0].n}')
    xs, xr = a[:, 0], a[:, 1]
    dist   = a[:, 2] if a.shape[1] == 4 else np.abs(xr - xs)
    t      = a[:, -1]
    ok     = np.isfinite(t) & (t > 0) & np.isfinite(xs) & np.isfinite(xr) & np.isfinite(dist) & (dist > 0)
    if ok.sum() < 3:
        fail(f'{int(ok.sum())} picks have a time and a distance above zero; the model needs more')
    if (~ok).any():
        note.info(f'{int((~ok).sum())} of {ok.size} picks with no time or no distance are left out')
    xs, xr, dist, t = xs[ok], xr[ok], dist[ok], t[ok]
    lo = float(np.min(np.r_[xs, xr])) if x0 is None else float(x0)
    hi = float(np.max(np.r_[xs, xr])) if x1 is None else float(x1)
    if hi <= lo:
        fail('x1= is beyond x0=')
    dgrid, sgrid = grid_of(lo, hi, ddel), grid_of(lo, hi, dslo)
    dl, sl, res, w = invert(xs, xr, dist, t, dgrid, sgrid, lamd, lams, 1.0 / v0, niter, huber)
    v2  = 1.0 / np.maximum(interp_matrix(dgrid, sgrid) @ sl, 1e-12)
    dep = np.zeros(dgrid.size)
    if v1 is not None:
        v1  = float(v1)
        ok2 = v2 > v1
        dep[ok2] = dl[ok2] * v1 * v2[ok2] / np.sqrt(v2[ok2] ** 2 - v1 ** 2)
        if (~ok2).any():
            note.info(f'{int((~ok2).sum())} of {dgrid.size} nodes have a refractor no faster than v1=; their depth is 0')
    note.info(f'{t.size} picks, {dgrid.size} delay and {sgrid.size} slowness nodes; rms residual '
              f'{1e3 * np.sqrt(np.mean(res ** 2)):.2f} ms, {int(np.sum(w < 1))} picks down-weighted')
    line = cliargs.stamp_call(PROG, call, [picks])
    out  = np.stack([dl, v2, dep], axis=1)
    keys = {'delaytime_columns': '"delay,v2,depth"'}
    return {'out':     store.MemoryStore(out.astype(kind), [rsf.Axis(3, 1, 0, 'Column', None),
                                                             rsf.Axis(dgrid.size, ddel, float(dgrid[0]), 'Distance', 'm')],
                                         header=keys, history=[line]),
            'resout':  store.MemoryStore(res.astype(kind), [rsf.Axis(res.size, 1, 0, 'Pick', None)], history=[line]),
            'slowout': store.MemoryStore(sl.astype(kind), [rsf.Axis(sgrid.size, dslo, float(sgrid[0]), 'Distance', 'm')],
                                         history=[line])}


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
        t     = sg.Tool(PROG, opt)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one table of picks, named')
        if out in (None, '-', ''):
            t.fail('the model is written to a named file: out=m.rsf or a second positional')
        kw = {name: t.f(name) for name in FLOATS if name in opt}
        if 'niter' in opt:
            kw['niter'] = t.i('niter')
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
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
