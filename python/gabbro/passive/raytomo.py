# the raytomo tool: straight-ray phase-velocity tomography on a Cartesian grid, one inversion per frequency.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  Magrini, Lauro, Kastle and Boschi (2022), Geophysical
#             Journal International 231(2):1011-1030,
#             doi:10.1093/gji/ggac236; after Boschi and Dziewonski
#             (1999), Journal of Geophysical Research 104(B11):
#             25567-25594; the solver after Paige and Saunders (1982),
#             ACM TOMS 8(1):43-71; the Laplacian regularization, the
#             coverage rule, and the per-frequency L-curve after Shragge
#             (2026), sraytomofd_freg and its report, a maintainer's
#             program; the L-curve after Hansen (1992), SIAM Review
#             34(4):561-580, its corner after Castellanos, Gomez and
#             Guerra (2002), Applied Numerical Mathematics 43:359-373.
'''
the raytomo tool: docs/specs/tomography-v1.md. Straight rays between
the stations of each pair by the crossing method, the delay
formulation about a uniform reference slowness, Laplacian (Neumann)
or first-difference roughness and norm damping, CGLS on the
augmented system, one inversion per frequency with the roughness
weight fixed, scaled by coverage, or picked per frequency on an
L-curve by the triangle corner. numpy only.
'''
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

from .. import cliargs
from ..io import rsf

PROG = 'raytomo'


def fail(msg):
    raise rsf.RsfError(msg)


def parse_args(argv):
    '''the C front end's grammar, bound once for every python tool
    (gabbro.cliargs); the tool has no bool parameters of its own.'''
    return cliargs.parse_args(argv, fail=fail, doc=__doc__)


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


def stamp(opt, inputs):
    '''the history line the C tools write, with their skip list.'''
    return cliargs.stamp(PROG, opt, inputs)


def _open_input(name, scratch):
    if name not in (None, '-'):
        return rsf.open(name)
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    spool = Path(scratch) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    return rsf.open(spool)


## ---- the numerics, pure functions the reference test repeats ------------

def cell_of(x, y, ox, oy, dx, dy, nx, ny):
    ix = np.floor((x - ox) / dx).astype(int)
    iy = np.floor((y - oy) / dy).astype(int)
    ix = np.clip(ix, 0, nx - 1)
    iy = np.clip(iy, 0, ny - 1)
    return ix, iy


def ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny):
    '''the crossing method: rows (indptr, indices, lengths) of the
    straight ray from a to b through the cells, cell index iy*nx+ix;
    every endpoint must lie inside the grid.'''
    n = len(xa)
    indptr = [0]
    indices, lengths = [], []
    xg = ox + dx * np.arange(nx + 1)
    yg = oy + dy * np.arange(ny + 1)
    for k in range(n):
        x0, y0, x1, y1 = xa[k], ya[k], xb[k], yb[k]
        r = np.hypot(x1 - x0, y1 - y0)
        ts = [0.0, 1.0]
        if x1 != x0:
            t = (xg - x0) / (x1 - x0)
            ts += list(t[(t > 0) & (t < 1)])
        if y1 != y0:
            t = (yg - y0) / (y1 - y0)
            ts += list(t[(t > 0) & (t < 1)])
        ts = np.unique(np.array(ts))
        t0, t1 = ts[:-1], ts[1:]
        tm = 0.5 * (t0 + t1)
        xm = x0 + tm * (x1 - x0)
        ym = y0 + tm * (y1 - y0)
        ix, iy = cell_of(xm, ym, ox, oy, dx, dy, nx, ny)
        cells = iy * nx + ix
        seg = (t1 - t0) * r
        ## merge repeated cells (a crossing exactly at a corner)
        order = np.argsort(cells, kind='stable')
        cells, seg = cells[order], seg[order]
        uniq, start = np.unique(cells, return_index=True)
        sums = np.add.reduceat(seg, start) if len(seg) else seg
        keep = sums > 0
        indices += list(uniq[keep])
        lengths += list(sums[keep])
        indptr.append(len(indices))
    return (np.array(indptr, dtype=int), np.array(indices, dtype=int),
            np.array(lengths, dtype='=f8'))


def csr_matvec(indptr, indices, data, x, nrows):
    out = np.zeros(nrows)
    for i in range(nrows):
        a, b = indptr[i], indptr[i + 1]
        out[i] = np.dot(data[a:b], x[indices[a:b]])
    return out


def csr_rmatvec(indptr, indices, data, y, ncols):
    out = np.zeros(ncols)
    for i in range(len(y)):
        a, b = indptr[i], indptr[i + 1]
        if b > a:
            np.add.at(out, indices[a:b], data[a:b] * y[i])
    return out


def diff_ops(nx, ny):
    '''first differences between neighbouring cells along x and y:
    (rows_a, rows_b) index pairs, so D x = x[b] - x[a].'''
    idx = np.arange(nx * ny).reshape(ny, nx)
    ax = idx[:, :-1].ravel()
    bx = idx[:, 1:].ravel()
    ay = idx[:-1, :].ravel()
    by = idx[1:, :].ravel()
    return (ax, bx), (ay, by)


def laplacian(x, nx, ny):
    '''the 5-point Laplacian with Neumann edges: each cell's neighbours
    minus as many copies of itself as it has neighbours; self-adjoint.'''
    g = x.reshape(ny, nx)
    out = np.zeros_like(g)
    out[:, 1:] += g[:, :-1] - g[:, 1:]
    out[:, :-1] += g[:, 1:] - g[:, :-1]
    out[1:, :] += g[:-1, :] - g[1:, :]
    out[:-1, :] += g[1:, :] - g[:-1, :]
    return out.ravel()


def lcurve_corner(rho, eta, method='triangle'):
    '''the index of the corner of the L-curve (log10 misfit, log10
    roughness): the point farthest from the chord between the ends
    (triangle), or of largest curvature.'''
    x = np.log10(np.maximum(rho, 1e-300))
    y = np.log10(np.maximum(eta, 1e-300))
    n = len(x)
    if n < 3:
        return int(np.argmin(x + y))
    if method == 'curvature':
        dx = np.gradient(x)
        dy = np.gradient(y)
        ddx = np.gradient(dx)
        ddy = np.gradient(dy)
        k = (dx * ddy - dy * ddx) / np.maximum((dx * dx + dy * dy) ** 1.5, 1e-300)
        k[0] = k[-1] = -np.inf
        return int(np.argmax(k))
    vx, vy = x[-1] - x[0], y[-1] - y[0]
    norm = np.hypot(vx, vy)
    if norm == 0:
        return n // 2
    nxn, nyn = -vy / norm, vx / norm
    d = (x - x[0]) * nxn + (y - y[0]) * nyn
    return int(np.argmax(np.abs(d)))


def cgls(apply_a, apply_at, b, n, niter, tol):
    '''CGLS for min ||A x - b||, A given by its two products.

    Args:
        apply_a  : x -> A x
        apply_at : y -> A^T y
        b        : the right-hand side
        n        : the length of x
        niter    : the most iterations
        tol      : the relative fall of ||A^T r|| that stops it

    Returns:
        (x, iterations, ||A^T r|| relative to its start)
    '''
    x = np.zeros(n)
    r = b.copy()
    s = apply_at(r)
    p = s.copy()
    gamma = np.dot(s, s)
    gamma0 = gamma
    bnorm = np.linalg.norm(b)
    if bnorm == 0.0 or gamma == 0.0:
        return x, 0, 0.0
    it = 0
    last = gamma0
    for it in range(1, niter + 1):
        q = apply_a(p)
        qq = np.dot(q, q)
        if qq == 0.0:
            break
        alpha = gamma / qq
        x = x + alpha * p
        r = r - alpha * q
        s = apply_at(r)
        gamma_new = np.dot(s, s)
        last = gamma_new
        ## converged when the normal-equation residual A^T r has fallen
        ## by tol, or the data residual has (a consistent system); the
        ## regularized problem keeps a nonzero r, so the first is the one
        ## that stops it before roundoff takes over
        if gamma_new <= tol * tol * gamma0 or np.linalg.norm(r) <= tol * bnorm:
            break
        p = s + (gamma_new / gamma) * p
        gamma = gamma_new
    return x, it, float(np.sqrt(last / gamma0))


def invert(G, sel, dist, tt, nx, ny, s0, rdamp, ndamp, niter, tol, reg='laplacian'):
    '''sect. 3: the slowness perturbation for one frequency; returns
    (ds, hits, rms before, rms after, iterations, roughness norm,
    the normal-equation residual relative to its start).'''
    indptr, indices, data = G
    rows = np.nonzero(sel)[0]
    ncell = nx * ny
    ip = [0]
    ind, dat = [], []
    for k in rows:
        a, b = indptr[k], indptr[k + 1]
        ind.append(indices[a:b])
        dat.append(data[a:b])
        ip.append(ip[-1] + (b - a))
    ip = np.array(ip)
    ind = np.concatenate(ind) if ind else np.zeros(0, int)
    dat = np.concatenate(dat) if dat else np.zeros(0)
    nr = len(rows)
    d = tt[rows] - dist[rows] * s0
    (ax, bx), (ay, by) = diff_ops(nx, ny)
    lap = reg == 'laplacian'

    def rough(x):
        if lap:
            return [rdamp * laplacian(x, nx, ny)]
        return [rdamp * (x[bx] - x[ax]), rdamp * (x[by] - x[ay])]

    def apply_a(x):
        parts = [csr_matvec(ip, ind, dat, x, nr)]
        if rdamp > 0:
            parts += rough(x)
        if ndamp > 0:
            parts.append(ndamp * x)
        return np.concatenate(parts)

    def apply_at(y):
        out = csr_rmatvec(ip, ind, dat, y[:nr], ncell)
        off = nr
        if rdamp > 0:
            if lap:
                out += rdamp * laplacian(y[off:off + ncell], nx, ny)
                off += ncell
            else:
                yx = y[off:off + len(ax)]
                off += len(ax)
                np.add.at(out, bx, rdamp * yx)
                np.add.at(out, ax, -rdamp * yx)
                yy = y[off:off + len(ay)]
                off += len(ay)
                np.add.at(out, by, rdamp * yy)
                np.add.at(out, ay, -rdamp * yy)
        if ndamp > 0:
            out += ndamp * y[off:off + ncell]
        return out

    nrough = ncell if lap else len(ax) + len(ay)
    rhs = np.concatenate([d] + ([np.zeros(nrough)] if rdamp > 0 else [])
                         + ([np.zeros(ncell)] if ndamp > 0 else []))
    ds, it, rel = cgls(apply_a, apply_at, rhs, ncell, niter, tol)
    res_before = np.sqrt(np.mean(d ** 2)) if nr else 0.0
    res_after = np.sqrt(np.mean((csr_matvec(ip, ind, dat, ds, nr) - d) ** 2)) if nr else 0.0
    if lap:
        eta = np.linalg.norm(laplacian(ds, nx, ny))
    else:
        eta = np.sqrt(np.sum((ds[bx] - ds[ax]) ** 2) + np.sum((ds[by] - ds[ay]) ** 2))
    hits = np.zeros(ncell)
    if len(ind):
        np.add.at(hits, ind, 1.0)
    return ds, hits, res_before, res_after, it, eta, rel


## ---- one frequency, inline or in a worker process ------------------------

_shared = {}


def _init_worker(shared):
    '''a worker's copy of what every frequency reads.'''
    _shared.clear()
    _shared.update(shared)


def solve_frequency(jf, sh=None):
    '''sect. 3 at one frequency, independent of every other.

    Args:
        jf : the frequency index
        sh : what every frequency reads (the worker's copy when None)

    Returns:
        dict of the frequency's map, hits, residuals, weight, L-curve,
        iterations and relative residual, its stderr lines, and an
        error that stops the tool, if any
    '''
    sh   = _shared if sh is None else sh
    npair, minrays, neps = sh['npair'], sh['minrays'], sh['neps']
    nx, ny, dist, G      = sh['nx'], sh['ny'], sh['dist'], sh['G']
    out  = dict(jf=jf, msgs=[], error=None, skipped=False, lc=None)
    c    = sh['curves'][:, jf]
    sel  = c > 0
    if sel.sum() < minrays:
        out['skipped'] = True
        out['msgs'].append(f'{PROG}: frequency {sh["fo"] + jf * sh["fd"]:g} Hz has '
                           f'{int(sel.sum())} picked pairs, fewer than minrays={minrays}: zeros')
        return out
    vrefmode = sh['vrefmode']
    if vrefmode == 'mean':
        vref = float(np.mean(c[sel]))
    elif vrefmode == 'median':
        vref = float(np.median(c[sel]))
    else:
        vref = float(vrefmode)
    if vref <= 0:
        out['error'] = 'vref= must be positive'
        return out
    s0 = 1.0 / vref
    tt = np.where(sel, dist / np.where(sel, c, 1.0), 0.0)
    epsmode, rdamp, ndamp = sh['epsmode'], sh['rdamp'], sh['ndamp']
    niter, tol, reg       = sh['niter'], sh['tol'], sh['reg']
    if epsmode == 'fixed':
        eps = rdamp
    elif epsmode == 'coverage':
        eps = rdamp / np.sqrt(sel.sum() / npair)
    else:
        sweep = np.logspace(np.log10(sh['epsmin']), np.log10(sh['epsmax']), neps)
        rho, eta = np.zeros(neps), np.zeros(neps)
        for ie, e in enumerate(sweep):
            _, _, _, ra_e, _, eta_e, _ = invert(G, sel, dist, tt, nx, ny, s0, e,
                                                ndamp, niter, tol, reg)
            rho[ie] = ra_e * np.sqrt(sel.sum())
            eta[ie] = eta_e
        ic = lcurve_corner(rho, eta, sh['corner'])
        eps = float(sweep[ic])
        out['lc'] = np.column_stack([np.log10(np.maximum(rho, 1e-300)),
                                     np.log10(np.maximum(eta, 1e-300))])
    ds, h, rb, ra, it, _, rel = invert(G, sel, dist, tt, nx, ny, s0, eps, ndamp,
                                       niter, tol, reg)
    ## a slowness at or below zero has no velocity: the cell is set to
    ## the reference, said, and marked in hitsout= as -(1 + rays), so
    ## no map passes it off as a measurement
    s   = s0 + ds
    bad = ~(s > 0)
    if bad.any():
        nb = int(bad.sum())
        fq = float(f'{sh["fo"] + jf * sh["fd"]:.15g}')
        out['msgs'].append(f'{PROG}: {nb} cell{"" if nb == 1 else "s"} at {rsf._fmt(fq)} Hz '
                           'came out at a slowness of zero or below: set to the '
                           'reference 1/vref, marked -(1 + rays) in hitsout=')
    s = np.where(bad, s0, s)
    h = np.where(bad, -(h + 1.0), h)
    v = 1.0 / s
    if sh['vmin'] is not None:
        v = np.maximum(v, sh['vmin'])
    if sh['vmax'] is not None:
        v = np.minimum(v, sh['vmax'])
    out.update(v=v, h=h, res=(rb, ra), eps=eps, it=it, rel=rel)
    return out


def task_cpus():
    '''the cpus the task was given: OMP_NUM_THREADS, which the engine
    sets from its Resources (ADR 0018), else those the process may use.'''
    try:
        n = int(os.environ.get('OMP_NUM_THREADS', ''))
        if n >= 1:
            return n
    except ValueError:
        pass
    if hasattr(os, 'sched_getaffinity'):
        return max(1, len(os.sched_getaffinity(0)))
    return max(1, os.cpu_count() or 1)


def solve_all(shared, nfreq):
    '''every frequency, in order, inline on one cpu or in a pool of
    worker processes on more; the frequencies are independent, so the
    results do not depend on the count.'''
    nproc = min(task_cpus(), nfreq)
    if nproc <= 1:
        return [solve_frequency(jf, shared) for jf in range(nfreq)]
    import concurrent.futures as cf
    from gabbro.passive import raytomo as mod
    with cf.ProcessPoolExecutor(max_workers=nproc, initializer=mod._init_worker,
                                initargs=(shared,)) as pool:
        return list(pool.map(mod.solve_frequency, range(nfreq)))


## ---- the tool -------------------------------------------------------------

def main(argv):
    try:
        opt, pos = parse_args(argv)
        ## the launcher's pack=y packs every output; anything else
        ## leaves the datapath rule to the writer
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one curve file; got {len(files)}')
        if 'pairs' not in opt:
            fail('pairs= must be given, the pair geometry pickdisp wrote')
        if out in (None, '-', ''):
            fail('the map is written to a named file: out=map.rsf or a second '
                 'positional; a pipe holds nothing seekable')
        nx = geti(opt, 'nx')
        ny = geti(opt, 'ny')
        if nx < 1 or ny < 1:
            fail('nx= and ny= must be at least 1')
        rdamp = getf(opt, 'rdamp', 0.0)
        ndamp = getf(opt, 'ndamp', 0.0)
        niter = geti(opt, 'niter', 200)
        tol = getf(opt, 'tol', 1e-8)
        minrays = geti(opt, 'minrays', 4)
        if rdamp < 0 or ndamp < 0 or niter < 1 or tol < 0 or minrays < 1:
            fail('need rdamp and ndamp not negative, niter and minrays at least 1, tol not negative')
        reg = opt.get('reg', 'laplacian')
        if reg not in ('laplacian', 'diff'):
            fail(f'reg={reg} is not laplacian or diff')
        ## the L-curve by default since its sweep reaches the corner
        ## (tomography D6, ruled 2026-09-26; it was fixed)
        epsmode = opt.get('epsmode', 'lcurve')
        if epsmode not in ('fixed', 'coverage', 'lcurve'):
            fail(f'epsmode={epsmode} is not fixed, coverage, or lcurve')
        corner = opt.get('corner', 'triangle')
        if corner not in ('triangle', 'curvature'):
            fail(f'corner={corner} is not triangle or curvature')
        epsmin = getf(opt, 'epsmin', 1e2)
        epsmax = getf(opt, 'epsmax', 1e7)
        neps = geti(opt, 'neps', 25)
        if epsmode == 'lcurve' and not (0 < epsmin < epsmax and neps >= 3):
            fail('epsmode=lcurve needs 0 < epsmin < epsmax and neps at least 3')
        vrefmode = opt.get('vref', 'mean')
        if vrefmode not in ('mean', 'median'):
            try:
                float(vrefmode)
            except ValueError:
                fail(f'vref={vrefmode} is not mean, median, or a velocity')
        vmin = getf(opt, 'vmin', 0.0) if 'vmin' in opt else None
        vmax = getf(opt, 'vmax', 0.0) if 'vmax' in opt else None

        with tempfile.TemporaryDirectory(prefix='gb-raytomo-') as scratch:
            cur = _open_input(files[0] if files else None, scratch)
            ax = cur.axes
            if len(ax) < 2:
                fail('the curves need frequency on axis 1 and pairs on axis 2')
            nfreq, npair = ax[0].n, ax[1].n
            curves = np.asarray(cur.array, dtype='=f8').reshape(-1, nfreq)[:npair]   # (pairs, freq)
            pf = rsf.open(opt['pairs'])
            geom = np.asarray(pf.array, dtype='=f8').reshape(-1, 6)
            if geom.shape[0] != npair:
                fail(f'pairs= holds {geom.shape[0]} pairs for {npair} curves')
            xa, ya, xb, yb = geom[:, 2], geom[:, 3], geom[:, 4], geom[:, 5]
            dist = np.hypot(xb - xa, yb - ya)
            if np.any(dist <= 0):
                fail('a pair has zero distance')
            xs = np.concatenate([xa, xb])
            ys = np.concatenate([ya, yb])
            if 'dx' in opt:
                dx = getf(opt, 'dx')
            else:
                dx = (xs.max() - xs.min()) / max(nx - 2, 1)
            if 'dy' in opt:
                dy = getf(opt, 'dy')
            else:
                dy = (ys.max() - ys.min()) / max(ny - 2, 1)
            if not (dx > 0 and dy > 0):
                fail('dx= and dy= must be positive (a one-cell grid needs them given)')
            ox = getf(opt, 'ox', xs.min() - dx) if 'ox' in opt else xs.min() - dx
            oy = getf(opt, 'oy', ys.min() - dy) if 'oy' in opt else ys.min() - dy
            inside = (xs >= ox) & (xs <= ox + nx * dx) & (ys >= oy) & (ys <= oy + ny * dy)
            if not inside.all():
                fail(f'{int((~inside).sum())} station endpoints lie outside the grid; '
                     'widen nx=, ny=, ox=, oy=, dx=, dy=')
            G = ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)

            ncell = nx * ny
            vel = np.zeros((nfreq, ncell))
            slo = np.zeros((nfreq, ncell))
            hits = np.zeros((nfreq, ncell))
            res = np.zeros((nfreq, 2))
            epsused = np.zeros(nfreq)
            lcurves = np.zeros((nfreq, neps, 2))
            iters = np.zeros(nfreq, dtype=int)
            relres = np.zeros(nfreq)
            shared = dict(G=G, curves=curves, dist=dist, nx=nx, ny=ny, npair=npair,
                          minrays=minrays, vrefmode=vrefmode, epsmode=epsmode,
                          rdamp=rdamp, ndamp=ndamp, niter=niter, tol=tol, reg=reg,
                          epsmin=epsmin, epsmax=epsmax, neps=neps, corner=corner,
                          vmin=vmin, vmax=vmax, fo=ax[0].o, fd=ax[0].d)
            skipped = 0
            for out_f in solve_all(shared, nfreq):
                for msg in out_f['msgs']:
                    print(msg, file=sys.stderr)
                if out_f['error'] is not None:
                    fail(out_f['error'])
                if out_f['skipped']:
                    skipped += 1
                    continue
                jf = out_f['jf']
                vel[jf] = out_f['v']
                slo[jf] = 1.0 / out_f['v']
                hits[jf] = out_f['h']
                res[jf] = out_f['res']
                epsused[jf] = out_f['eps']
                if out_f['lc'] is not None:
                    lcurves[jf] = out_f['lc']
                iters[jf] = out_f['it']
                relres[jf] = out_f['rel']
            ncap = int(np.sum((iters >= niter) & (relres > tol)))
            if ncap:
                print(f'{PROG}: {ncap} of {nfreq - skipped} frequencies stopped at '
                      f'niter={niter} before tol={tol:g}; the largest '
                      f'relative residual left was {rsf._fmt(float(f"{relres.max():.3g}"))} '
                      '(raytomo_relres= in the header)', file=sys.stderr)
            line = stamp(opt, files)
            fax = rsf.Axis(nfreq, ax[0].d, ax[0].o, ax[0].label or 'Frequency', ax[0].unit or 'Hz')
            xax = rsf.Axis(nx, dx, ox + 0.5 * dx, 'x', 'm')
            yax = rsf.Axis(ny, dy, oy + 0.5 * dy, 'y', 'm')
            conv = {'raytomo_iters':  ','.join(str(int(i)) for i in iters),
                    'raytomo_relres': ','.join(f'{r:.3g}' for r in relres)}
            with rsf.create(out, [xax, yax, fax], dtype='float32', history=line,
                            keys=conv, pack=pack) as g:
                g.array[:] = vel.reshape(nfreq, ny, nx).astype('=f4')
            if opt.get('slowout'):
                with rsf.create(opt['slowout'], [xax, yax, fax], dtype='float32', history=line, pack=pack) as g:
                    g.array[:] = slo.reshape(nfreq, ny, nx).astype('=f4')
            if opt.get('hitsout'):
                with rsf.create(opt['hitsout'], [xax, yax, fax], dtype='float32', history=line, pack=pack) as g:
                    g.array[:] = hits.reshape(nfreq, ny, nx).astype('=f4')
            if opt.get('resout'):
                with rsf.create(opt['resout'], [fax, rsf.Axis(2, 1.0, 0.0, 'Stage', None)],
                                dtype='float32', history=line, pack=pack) as g:
                    g.array[:] = res.T.astype('=f4')
            if opt.get('epsout'):
                with rsf.create(opt['epsout'], [fax], dtype='float32', history=line, pack=pack) as g:
                    g.array[:] = epsused.astype('=f4')
            if opt.get('lcurveout'):
                with rsf.create(opt['lcurveout'],
                                [rsf.Axis(2, 1.0, 0.0, 'log10 misfit, log10 roughness', None),
                                 rsf.Axis(neps, 1.0, 0.0, 'Sweep', None), fax],
                                dtype='float32', history=line, pack=pack) as g:
                    g.array[:] = lcurves.astype('=f4')
            print(f'{PROG}: {nfreq - skipped} frequencies inverted on {nx} by {ny} cells, '
                  f'{skipped} skipped', file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
