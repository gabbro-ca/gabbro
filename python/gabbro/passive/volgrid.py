#!/usr/bin/env python3
# the volgrid tool: a field of a joint inversion's cells gridded and hung from the ground, on samples of elevation.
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
the volgrid tool: docs/specs/joint-vs-v1.md sect. 4.

The C shim (tools/volgrid) validates the call against the registry and
execs this module. A field of jointvs (layer, x, y; the cells where it is
finite and above zero) is carried onto a regular grid layer by layer: a
thin-plate spline with smoothing (of the log for a positive field), a
gaussian, and a mask beyond maskr= of the nearest cell. The grid's
columns hang from the ground (the DEM smoothed and corrected to the
cells' surfaces, or the DEM itself) with the inversion's layer depths,
and each sample of elevation takes the layer that holds it. numpy only:
the spline, the gaussian, the bilinear sampling and the nearest distance
are written here to the definitions SciPy documents for
RBFInterpolator(kernel='thin_plate_spline'), ndimage.gaussian_filter
(truncate 4) and map_coordinates(order=1).
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'volgrid'
EPS  = 1e-6                 # [m] a node at maskr= exactly is inside: the positions come from axes rounded in their last bits


## ---------------------------------------------------------------- the numerics

def tps_kernel(r):
    '''the thin-plate kernel r^2 ln r, 0 at r = 0'''
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.where(r > 0, r * r * np.log(np.where(r > 0, r, 1.0)), 0.0)


def tps(px, py, v, qx, qy, smooth, chunk=4096):
    '''
    the thin-plate spline of v at (px, py) with smoothing, read at (qx, qy):
    sum w_i phi(|q - p_i|) + c0 + c1 xs + c2 ys, the linear part on the
    coordinates shifted and scaled to [-1, 1], the system
    [[K + smooth I, P], [P^T, 0]] solved directly.
    '''
    p   = np.column_stack([px, py]).astype(float)
    lo, hi = p.min(0), p.max(0)
    sh, sc = (lo + hi) / 2, np.where(hi > lo, (hi - lo) / 2, 1.0)
    n   = len(p)
    K   = tps_kernel(np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1]))
    P   = np.column_stack([np.ones(n), (p - sh) / sc])
    A   = np.zeros((n + 3, n + 3))
    A[:n, :n] = K + smooth * np.eye(n)
    A[:n, n:] = P
    A[n:, :n] = P.T
    sol = np.linalg.solve(A, np.r_[v, np.zeros(3)])
    w, c = sol[:n], sol[n:]
    q   = np.column_stack([np.ravel(qx), np.ravel(qy)]).astype(float)
    out = np.empty(len(q))
    for i in range(0, len(q), chunk):
        qq = q[i:i + chunk]
        Kq = tps_kernel(np.hypot(qq[:, None, 0] - p[None, :, 0], qq[:, None, 1] - p[None, :, 1]))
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


def hang(stack, th_cum, zsurf, zel):
    '''vol[k, iy, ix]: the layer of the column under zsurf that holds zel[k], nan above the surface, the last layer to the bottom'''
    dep = zsurf[None, :, :] - zel[:, None, None]
    k   = np.clip(np.searchsorted(th_cum, dep.ravel(), side='right') - 1, 0, len(th_cum) - 1).reshape(dep.shape)
    vol = np.take_along_axis(stack, k, axis=0)
    vol[dep < 0] = np.nan
    return vol


## ---------------------------------------------------------------- the tool

def cube_cells(path, fail, what):
    '''a (layer, x, y) field: values (cells, layers), x and y of every column, the axes'''
    f = rsf.open(path)
    if len(f.axes) != 3:
        fail(f'{what} must be (layer, x, y) as jointvs writes it')
    nl, nx, ny = [ax.n for ax in f.axes]
    a  = np.asarray(f.array, '=f8').reshape(ny * nx, nl)
    xs = f.axes[1].o + f.axes[1].d * np.arange(nx)
    ys = f.axes[2].o + f.axes[2].d * np.arange(ny)
    gx, gy = np.meshgrid(xs, ys)
    return a, gx.ravel(), gy.ravel(), f.axes


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__)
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
        for name in ('top', 'dem', 'x0', 'y0', 'dx', 'nx', 'ny'):
            if name not in opt:
                t.fail(f'{name}= must be given')
        x0, y0, dx = t.f('x0'), t.f('y0'), t.f('dx')
        nx, ny = t.i('nx'), t.i('ny')
        ztop, zbot, dz = t.f('ztop', 1300.0), t.f('zbot', -4000.0), t.f('dz', 25.0)
        smooth, sig, maskr = t.f('rbf', 1.0), t.f('sig', 300.0), t.f('maskr', 600.0)
        demsig, rawrbf = t.f('demsig', 100.0), t.f('rawrbf', 0.05)
        hang_to = t.choice('hang', ('cells', 'dem'), 'cells')
        log = opt.get('log', 'y').lower() in ('y', '1', 'true')
        if dx <= 0 or dz <= 0 or nx < 2 or ny < 2 or ztop <= zbot or smooth < 0 or sig < 0 or maskr <= 0:
            t.fail('need dx, dz and maskr positive, nx and ny at least 2, ztop above zbot, rbf and sig not negative')
        val, cx, cy, ax = cube_cells(files[0], t.fail, 'the field')
        top, _, _, tax = cube_cells(opt['top'], t.fail, 'top=')
        if [a.n for a in tax] != [a.n for a in ax]:
            t.fail('top= must have the field\'s axes')
        has = np.all(np.isfinite(top), axis=1) & (np.abs(top).sum(1) > 0) & np.any(sg.modelled(val), axis=1)
        if has.sum() < 4:
            t.fail(f'{int(has.sum())} cells hold a value and their layer tops; the spline needs 4')
        px, py, top, val = cx[has], cy[has], top[has], val[has]
        nl     = val.shape[1]
        nfin   = nl - 1
        zc     = top[:, 0]                                                    # [m] each cell's surface
        th     = top[:, :-1] - top[:, 1:]                                     # [m] its layers
        th_med = np.median(th[:, :nfin - 1], axis=0)
        if np.abs(th[:, :nfin - 1] - th_med).max() > 1e-2:
            print(f'{PROG}: the finite layers above the last differ between cells by up to '
                  f'{np.abs(th[:, :nfin - 1] - th_med).max():.3g} m; their median is used', file=sys.stderr)
        th_cum = np.r_[0.0, np.cumsum(th_med)]                                 # [m] tops of the finite layers below the surface

        ## the grid, the DEM on it and at the cells, and the ground the columns hang from
        xax = x0 + dx * np.arange(nx)
        yax = y0 + dx * np.arange(ny)
        zel = np.arange(ztop, zbot - 0.5 * dz, -dz)
        gx, gy = np.meshgrid(xax, yax)
        dem = rsf.open(opt['dem'])
        da  = np.asarray(dem.array, '=f8').reshape(dem.axes[1].n, dem.axes[0].n)
        nod = float(str(dem.header.get('nodata', '-9999')).strip('"'))
        da[(da <= nod + 1e-6) | ~np.isfinite(da)] = np.nan
        da  = np.where(np.isfinite(da), da, np.nanmedian(da))
        ddx, ddy = dem.axes[0].d, dem.axes[1].d
        if demsig > 0:
            da = gauss2(da, demsig / ddx, 'reflect')

        def dem_at(qx, qy):
            return bilinear(da, (qy - dem.axes[1].o) / ddy, (qx - dem.axes[0].o) / ddx)
        zdem = dem_at(gx, gy)
        if hang_to == 'cells':
            dzc   = zc - dem_at(px, py)
            corr  = grid_level(px, py, dzc, gx, gy, rawrbf, 0.0, maskr, dx, False)
            zsurf = zdem + np.where(np.isfinite(corr), corr, 0.0)
        else:
            zsurf = zdem
        dist  = nearest_dist(px, py, gx, gy)
        stack = np.array([grid_level(px, py, val[:, l], gx, gy, smooth, sig, maskr, dx, log, dist) for l in range(nfin)])
        vol   = hang(stack, th_cum, zsurf, zel)
        line  = cliargs.stamp(PROG, opt, files)
        axes  = [rsf.Axis(nx, dx, x0, 'x', 'm'), rsf.Axis(ny, dx, y0, 'y', 'm'), rsf.Axis(len(zel), -dz, ztop, 'Elevation', 'm')]
        res   = np.where(np.isfinite(vol), vol, 0.0)                         # (z, y, x) in memory: x fastest
        with rsf.create(out, axes, dtype='float32', history=line, pack=pack) as g:
            g.array[:] = res.astype('=f4')
        if opt.get('fillout'):
            fill = np.where(dist < 1.0, 1, np.where(dist <= maskr + EPS, 2, 0)).astype('=f4')
            with rsf.create(opt['fillout'], axes[:2], dtype='float32', history=line, pack=pack) as g:
                g.array[:] = fill
        if opt.get('surfout'):
            with rsf.create(opt['surfout'], axes[:2], dtype='float32', history=line, pack=pack) as g:
                g.array[:] = zsurf.astype('=f4')
        fin = np.isfinite(vol)
        print(f'{PROG}: {int(has.sum())} cells, {nfin} finite layers onto {nx} by {ny} by {len(zel)}; '
              f'{int(fin.sum())} of {fin.size} samples hold a value', file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
