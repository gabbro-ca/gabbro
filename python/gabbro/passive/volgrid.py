#!/usr/bin/env python3
# the volgrid tool: a field of a joint inversion's cells gridded and hung from the ground, on samples of elevation.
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
the volgrid tool: docs/specs/joint-vs-v1.md sect. 4.

run() is the tool: typed arguments in, the volume, the fill class and
the ground out as stores held in memory, by name with out first (ADR
0046, the amendment of 2026-12-01). main(argv) is its command line,
which the C shim (tools/volgrid) execs after validating the call
against the registry: it parses, calls run() and writes out and the
side outputs it names (fillout=, surfout=). A field of jointvs (layer,
x, y; the cells where it is finite and above zero) is carried onto a
regular grid layer by layer: a thin-plate spline with smoothing (of the
log for a positive field), a gaussian, and a mask beyond maskr= of the
nearest cell. The grid's columns hang from the ground (the DEM smoothed
and corrected to the cells' surfaces, or the DEM itself) with the
inversion's layer depths, and each sample of elevation takes the layer
that holds it. numpy only: the spline, the gaussian, the bilinear
sampling and the nearest distance are written here to the definitions
SciPy documents for RBFInterpolator(kernel='thin_plate_spline'),
ndimage.gaussian_filter (truncate 4) and map_coordinates(order=1).

run() reports on the logger at INFO when the cells' layers differ, the
DEM's samples that held no value and took the median, the nodes and
cells beyond the DEM that took its edge, and the summary; the command
line prints each.
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG    = 'volgrid'
OUTPUTS = ('fillout', 'surfout')
FLOATS  = ('x0', 'y0', 'dx', 'ztop', 'zbot', 'dz', 'rbf', 'sig', 'maskr', 'demsig', 'rawrbf')
HANGS   = ('cells', 'dem')
EPS     = 1e-6              # [m] a node at maskr= exactly is inside: the positions come from axes rounded in their last bits
DEM_TOL = 1e-6              # [samples] a node this far past the DEM's edge is on it, for the same reason
LINE_TOL = 1e-9             # cells whose spread across a line is at most this of their spread along it lie on it


## ---------------------------------------------------------------- the numerics

def tps_kernel(r):
    '''the thin-plate kernel r^2 ln r, 0 at r = 0'''
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.where(r > 0, r * r * np.log(np.where(r > 0, r, 1.0)), 0.0)


def on_line(p):
    '''
    the centre and unit direction of the line the points p (n, 2) lie on,
    or None when they span the plane: the second singular value of the
    centred points at most LINE_TOL of the first
    '''
    c  = p.mean(0)
    _, sv, vt = np.linalg.svd(p - c, full_matrices=False)
    if sv[0] > 0 and sv[1] <= LINE_TOL * sv[0]:
        return c, vt[0]
    return None


def dists(a, b):
    '''the distances between the rows of a (n, d) and those of b (m, d), d 1 or 2'''
    if a.shape[1] == 1:
        return np.abs(a[:, None, 0] - b[None, :, 0])
    return np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])


def tps(px, py, v, qx, qy, smooth, chunk=4096):
    '''
    the thin-plate spline of v at (px, py) with smoothing, read at (qx, qy):
    sum w_i phi(|q - p_i|) + c0 + c1 xs + c2 ys, the linear part on the
    coordinates shifted and scaled to [-1, 1], the system
    [[K + smooth I, P], [P^T, 0]] solved directly. Points on one line
    leave c2 free and the system singular (#536): the spline is then the
    same kernel along the line with c0 + c1 s on the distance s along it,
    and a query point reads it at its foot on the line.
    '''
    p   = np.column_stack([px, py]).astype(float)
    q   = np.column_stack([np.ravel(qx), np.ravel(qy)]).astype(float)
    ln  = on_line(p)
    if ln is not None:
        p, q = ((p - ln[0]) @ ln[1])[:, None], ((q - ln[0]) @ ln[1])[:, None]
    lo, hi = p.min(0), p.max(0)
    sh, sc = (lo + hi) / 2, np.where(hi > lo, (hi - lo) / 2, 1.0)
    n   = len(p)
    m   = 1 + p.shape[1]
    K   = tps_kernel(dists(p, p))
    P   = np.column_stack([np.ones(n), (p - sh) / sc])
    A   = np.zeros((n + m, n + m))
    A[:n, :n] = K + smooth * np.eye(n)
    A[:n, n:] = P
    A[n:, :n] = P.T
    sol = np.linalg.solve(A, np.r_[v, np.zeros(m)])
    w, c = sol[:n], sol[n:]
    out = np.empty(len(q))
    for i in range(0, len(q), chunk):
        qq = q[i:i + chunk]
        Kq = tps_kernel(dists(qq, p))
        out[i:i + chunk] = Kq @ w + np.column_stack([np.ones(len(qq)), (qq - sh) / sc]) @ c
    return out.reshape(np.shape(qx))


def gauss1(a, sigma, axis, mode):
    '''the gaussian of standard deviation sigma [samples] along one axis, truncated at 4 sigma, edges 'nearest' or 'reflect' '''
    rad = int(4.0 * sigma + 0.5)
    x   = np.arange(-rad, rad + 1)
    k   = np.exp(-0.5 * (x / sigma) ** 2)
    k  /= k.sum()
    a   = np.moveaxis(a, axis, -1)
    pad = np.pad(a, [(0, 0)] * (a.ndim - 1) + [(rad, rad)], mode='edge' if mode == 'nearest' else 'symmetric')
    out = np.zeros_like(a, dtype=float)
    for j, kj in enumerate(k):
        out += kj * pad[..., j:j + a.shape[-1]]
    return np.moveaxis(out, -1, axis)


def gauss2(a, sigma, mode):
    '''the separable gaussian of a 2D array, sigma [samples]'''
    return gauss1(gauss1(np.asarray(a, float), sigma, 0, mode), sigma, 1, mode)


def bilinear(a, fy, fx):
    '''a sampled at fractional indices (fy, fx) by bilinear weights, indices beyond the array clamped to its edge'''
    ny, nx = a.shape
    fy, fx = np.clip(fy, 0, ny - 1), np.clip(fx, 0, nx - 1)
    y0, x0 = np.clip(np.floor(fy).astype(int), 0, ny - 1), np.clip(np.floor(fx).astype(int), 0, nx - 1)
    y1, x1 = np.minimum(y0 + 1, ny - 1), np.minimum(x0 + 1, nx - 1)
    ty, tx = fy - y0, fx - x0
    return ((1 - ty) * ((1 - tx) * a[y0, x0] + tx * a[y0, x1]) + ty * ((1 - tx) * a[y1, x0] + tx * a[y1, x1]))


def nearest_dist(px, py, qx, qy, chunk=4096):
    '''the distance from each query point to the nearest data point'''
    q   = np.column_stack([np.ravel(qx), np.ravel(qy)])
    out = np.empty(len(q))
    for i in range(0, len(q), chunk):
        qq = q[i:i + chunk]
        out[i:i + chunk] = np.sqrt(((qq[:, None, 0] - px[None]) ** 2 + (qq[:, None, 1] - py[None]) ** 2).min(1))
    return out.reshape(np.shape(qx))


def grid_level(px, py, val, gx, gy, smooth, sig, maskr, dx, log, dist=None):
    '''one layer on the grid: the spline (of the log when log), the gaussian of sig [m], nan beyond maskr of a cell'''
    ok = np.isfinite(val) & ((val > 0) if log else True)
    if ok.sum() < 4:
        return np.full(gx.shape, np.nan)
    v  = np.log(val[ok]) if log else val[ok]
    lv = tps(px[ok], py[ok], v, gx, gy, smooth)
    if sig > 0:
        lv = gauss2(lv, sig / dx, 'nearest')
    d   = nearest_dist(px[ok], py[ok], gx, gy) if dist is None or not ok.all() else dist
    out = np.exp(lv) if log else lv
    out[d > maskr + EPS] = np.nan
    return out


def hang_columns(stack, th_cum, zsurf, zel):
    '''vol[k, iy, ix]: the layer of the column under zsurf that holds zel[k], nan above the surface, the last layer to the bottom'''
    dep = zsurf[None, :, :] - zel[:, None, None]
    k   = np.clip(np.searchsorted(th_cum, dep.ravel(), side='right') - 1, 0, len(th_cum) - 1).reshape(dep.shape)
    vol = np.take_along_axis(stack, k, axis=0)
    vol[dep < 0] = np.nan
    return vol


## ---------------------------------------------------------------- the tool

def cube_cells(src, fail, what):
    '''a (layer, x, y) field, a path or a store: values (cells, layers), x and y of every column, the axes'''
    f = store.as_store(src)
    if len(f.axes) != 3:
        fail(f'{what} must be (layer, x, y) as jointvs writes it')
    nl, nx, ny = [ax.n for ax in f.axes]
    a  = np.asarray(f.array, '=f8').reshape(ny * nx, nl)
    xs = f.axes[1].o + f.axes[1].d * np.arange(nx)
    ys = f.axes[2].o + f.axes[2].d * np.arange(ny)
    gx, gy = np.meshgrid(xs, ys)
    return a, gx.ravel(), gy.ravel(), f.axes


def run(f, *, top=None, dem=None, x0=None, y0=None, dx=None, nx=None, ny=None, ztop=1300.0,
        zbot=-4000.0, dz=25.0, rbf=1.0, sig=300.0, maskr=600.0, demsig=100.0, rawrbf=0.05,
        hang='cells', log=True):
    '''
    A field of a joint inversion's cells gridded and hung from the
    ground, on samples of elevation.

    Args:
        f      (str or Store): the field: layers on axis 1, x and y on axes 2 and 3, as jointvs writes it
        top    (str or Store): the layer tops of jointvs (topout=), elevation [m], on the field's axes
        dem    (str or Store): the ground's elevation [m] on an x, y grid of the field's frame; its key nodata (default -9999) marks a hole, filled with the median and counted; a node beyond it takes its nearest edge and is counted
        x0     (float):        the first grid node's x [m]
        y0     (float):        the first grid node's y [m]
        dx     (float):        the grid step in x and y [m]
        nx     (int):          the grid's nodes in x
        ny     (int):          the grid's nodes in y
        ztop   (float):        the highest sample of elevation [m]
        zbot   (float):        the lowest sample of elevation [m]
        dz     (float):        the step of elevation [m]
        rbf    (float):        the thin-plate spline's smoothing
        sig    (float):        the gaussian after the spline [m]; 0 for none
        maskr  (float):        a node farther than this from a cell is left empty [m]
        demsig (float):        the gaussian of the DEM before it is read on the grid [m]
        rawrbf (float):        hang=cells: the smoothing of the spline of the cells' surface less the DEM
        hang   (str):          cells, the DEM corrected to the cells' surfaces, or dem, the DEM itself
        log    (bool):         the spline of the natural log of the field (a positive field)

    Returns:
        (dict): name to MemoryStore, float32, out first: out the volume (x and y on axes 1 and 2 [m], elevation descending on axis 3 [m], zero where empty), fillout the fill class of each node (1 a cell's node, 2 interpolated, 0 empty), surfout the ground the columns hang from [m]

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    note = cliargs.notes(PROG)
    call = dict(top=None if top is None else cliargs.name_of(top),
                dem=None if dem is None else cliargs.name_of(dem),
                x0=x0, y0=y0, dx=dx, nx=nx, ny=ny, ztop=ztop, zbot=zbot, dz=dz, rbf=rbf, sig=sig,
                maskr=maskr, demsig=demsig, rawrbf=rawrbf, hang=hang, log=log)
    for name, val in (('top', top), ('dem', dem), ('x0', x0), ('y0', y0), ('dx', dx), ('nx', nx),
                      ('ny', ny)):
        sg.given(fail, name, val)
    x0, y0, dx         = float(x0), float(y0), float(dx)
    nx, ny             = int(nx), int(ny)
    ztop, zbot, dz     = float(ztop), float(zbot), float(dz)
    smooth, sig, maskr = float(rbf), float(sig), float(maskr)
    demsig, rawrbf     = float(demsig), float(rawrbf)
    if hang not in HANGS:
        fail(f'hang={hang} is not one of {", ".join(HANGS)}')
    log = bool(log)
    if dx <= 0 or dz <= 0 or nx < 1 or ny < 1 or ztop <= zbot or smooth < 0 or sig < 0 or maskr <= 0:
        fail('need dx, dz and maskr positive, nx and ny at least 1, ztop above zbot, rbf and sig not negative')
    val, cx, cy, ax = cube_cells(f, fail, 'the field')
    tops, _, _, tax = cube_cells(top, fail, 'top=')
    if [a.n for a in tax] != [a.n for a in ax]:
        fail('top= must have the field\'s axes')
    has = np.all(np.isfinite(tops), axis=1) & (np.abs(tops).sum(1) > 0) & np.any(sg.modelled(val), axis=1)
    if has.sum() < 4:
        fail(f'{int(has.sum())} cells hold a value and their layer tops; the spline needs 4')
    px, py, tops, val = cx[has], cy[has], tops[has], val[has]
    nl     = val.shape[1]
    nfin   = nl - 1
    zc     = tops[:, 0]                                                       # [m] each cell's surface
    th     = tops[:, :-1] - tops[:, 1:]                                       # [m] its layers
    th_med = np.median(th[:, :nfin - 1], axis=0)
    if np.abs(th[:, :nfin - 1] - th_med).max() > 1e-2:
        note.info(f'the finite layers above the last differ between cells by up to '
                  f'{np.abs(th[:, :nfin - 1] - th_med).max():.3g} m; their median is used')
    th_cum = np.r_[0.0, np.cumsum(th_med)]                                    # [m] tops of the finite layers below the surface

    ## the grid, the DEM on it and at the cells, and the ground the columns hang from
    xax = x0 + dx * np.arange(nx)
    yax = y0 + dx * np.arange(ny)
    zel = np.arange(ztop, zbot - 0.5 * dz, -dz)
    gx, gy = np.meshgrid(xax, yax)
    ds  = store.as_store(dem)
    ## a DEM of one axis is a profile in x, the same ground at every y (#536)
    yaxis = ds.axes[1] if len(ds.axes) > 1 else None
    da  = np.array(ds.array, '=f8').reshape(1 if yaxis is None else yaxis.n, ds.axes[0].n)
    nod = float(str(ds.header.get('nodata', '-9999')).strip('"'))
    da[(da <= nod + 1e-6) | ~np.isfinite(da)] = np.nan
    ddx = ds.axes[0].d
    dex = [rsf._fmt(float(a.o + a.d * k)) for a in ds.axes[:2] for k in (0, a.n - 1)]
    if yaxis is None:
        span = spans = f'x {dex[0]} to {dex[1]} m at every y'
    else:
        span, spans = f'x {dex[0]} to {dex[1]} m, y {dex[2]} to {dex[3]} m', f'x {dex[0]} to {dex[1]} m and y {dex[2]} to {dex[3]} m'

    def dem_ix(qx, qy):
        fy = np.zeros(np.shape(qy)) if yaxis is None else (qy - yaxis.o) / yaxis.d
        return fy, (qx - ds.axes[0].o) / ddx

    def beyond(qx, qy):
        fy, fx = dem_ix(qx, qy)
        return int(np.sum((fy < -DEM_TOL) | (fy > da.shape[0] - 1 + DEM_TOL)
                          | (fx < -DEM_TOL) | (fx > da.shape[1] - 1 + DEM_TOL)))
    ## the samples the nodes read, the clamp included: with none of them
    ## finite, the ground of every node would be the median of samples
    ## from elsewhere, or nothing (#374)
    hole = ~np.isfinite(da)
    if not np.any(bilinear((~hole).astype(float), *dem_ix(gx, gy)) > 0):
        fail(f'dem= holds no finite sample under the grid: it spans {spans}, '
             f'the grid x {rsf._fmt(xax[0])} to {rsf._fmt(xax[-1])} m and '
             f'y {rsf._fmt(yax[0])} to {rsf._fmt(yax[-1])} m, and every sample the nodes read is nodata '
             f'({rsf._fmt(nod)}) or not finite; give a DEM that holds elevations there')
    if hole.any():
        note.info(f'{int(hole.sum())} of {hole.size} samples of dem= are nodata ({rsf._fmt(nod)}) or not finite '
                  f'and took the median of the others, {rsf._fmt(float(np.nanmedian(da)))} m')
    off = [f'{n} of {m} {what}' for n, m, what in ((beyond(gx, gy), gx.size, 'grid nodes'),
                                                   (beyond(px, py) if hang == 'cells' else 0, len(px), 'cells'))
           if n]
    if off:
        note.info(f'dem= ({span}) does not cover '
                  f'{" and ".join(off)}, which took the elevation of its nearest edge')
    da  = np.where(np.isfinite(da), da, np.nanmedian(da))
    if demsig > 0:
        da = gauss2(da, demsig / ddx, 'reflect')

    def dem_at(qx, qy):
        return bilinear(da, *dem_ix(qx, qy))
    zdem = dem_at(gx, gy)
    if hang == 'cells':
        dzc   = zc - dem_at(px, py)
        corr  = grid_level(px, py, dzc, gx, gy, rawrbf, 0.0, maskr, dx, False)
        zsurf = zdem + np.where(np.isfinite(corr), corr, 0.0)
    else:
        zsurf = zdem
    dist  = nearest_dist(px, py, gx, gy)
    stack = np.array([grid_level(px, py, val[:, l], gx, gy, smooth, sig, maskr, dx, log, dist) for l in range(nfin)])
    vol   = hang_columns(stack, th_cum, zsurf, zel)
    axes  = [rsf.Axis(nx, dx, x0, 'x', 'm'), rsf.Axis(ny, dx, y0, 'y', 'm'), rsf.Axis(len(zel), -dz, ztop, 'Elevation', 'm')]
    res   = np.where(np.isfinite(vol), vol, 0.0)                             # (z, y, x) in memory: x fastest
    fill  = np.where(dist < 1.0, 1, np.where(dist <= maskr + EPS, 2, 0))
    fin   = np.isfinite(vol)
    note.info(f'{int(has.sum())} cells, {nfin} finite layers onto {nx} by {ny} by {len(zel)}; '
              f'{int(fin.sum())} of {fin.size} samples hold a value')
    line = cliargs.stamp_call(PROG, call, [f])
    return {'out':     store.MemoryStore(res.astype('=f4'), axes, history=[line]),
            'fillout': store.MemoryStore(fill.astype('=f4'), axes[:2], history=[line]),
            'surfout': store.MemoryStore(zsurf.astype('=f4'), axes[:2], history=[line])}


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
            t.fail('one field, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the volume is written to a named file: out=v.rsf or a second positional')
        kw = {name: opt[name] for name in ('top', 'dem', 'hang') if name in opt}
        kw.update({name: t.f(name) for name in FLOATS if name in opt})
        kw.update({name: t.i(name) for name in ('nx', 'ny') if name in opt})
        if 'log' in opt:
            kw['log'] = opt['log'].lower() in ('y', '1', 'true')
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
