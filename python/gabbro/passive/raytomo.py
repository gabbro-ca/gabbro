# the raytomo tool: straight-ray phase-velocity tomography on a Cartesian grid, one inversion per frequency.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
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

run() is the tool: typed arguments in, the map and the five side
outputs out as stores held in memory (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/raytomo) execs after validating the call against the
registry: it parses, calls run() and writes the outputs the call
names. run() reports each frequency it skips or corrects, the
frequencies the iterations ran out on, and the count, on the logger
gabbro.tool.raytomo; the command line prints those lines on stderr.
'''
import os
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf, store
from .corrpairs import out_type

PROG    = 'raytomo'
OUTPUTS = ('slowout', 'hitsout', 'resout', 'epsout', 'lcurveout')
## the numbers of a call, in the order the command line reads them
NUMS    = ('nx', 'ny', 'rdamp', 'ndamp', 'niter', 'tol', 'minrays', 'epsmin', 'epsmax',
           'neps', 'vmin', 'vmax', 'dx', 'dy', 'ox', 'oy')
INTS    = ('nx', 'ny', 'niter', 'minrays', 'neps')


def fail(msg):
    raise ToolError(PROG, msg)


def parse_args(argv):
    '''the C front end's grammar, bound once for every python tool
    (gabbro.cliargs); the tool has no bool parameters of its own.'''
    return cliargs.parse_args(argv, fail=fail, doc=__doc__, tool=PROG)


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
    '''the named file as given, or stdin spooled to a file in scratch.'''
    if name not in (None, '-'):
        return name
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    return rsf.spool_stdin(scratch)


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
        iterations and relative residual, the lines it reports, and an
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
        out['msgs'].append(f'frequency {sh["fo"] + jf * sh["fd"]:g} Hz has '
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
        out['msgs'].append(f'{nb} cell{"" if nb == 1 else "s"} at {rsf._fmt(fq)} Hz '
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
    '''the cpus the task was given: GB_CPUS, which the engine sets from
    its Resources (ADR 0018) while it holds OMP_NUM_THREADS to 1 for
    the BLAS (issue #435), else OMP_NUM_THREADS, else those the process
    may use.'''
    for var in ('GB_CPUS', 'OMP_NUM_THREADS'):
        try:
            n = int(os.environ.get(var, ''))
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
    results do not depend on the count. the workers are forked, as
    membrane's are: no new interpreter starts and the caller's script
    is not imported again in each, so a caller need not guard its
    top level.'''
    nproc = min(task_cpus(), nfreq)
    if nproc <= 1:
        return [solve_frequency(jf, shared) for jf in range(nfreq)]
    import concurrent.futures as cf
    import multiprocessing as mp
    from gabbro.passive import raytomo as mod
    with cf.ProcessPoolExecutor(max_workers=nproc, mp_context=mp.get_context('fork'),
                                initializer=mod._init_worker, initargs=(shared,)) as pool:
        return list(pool.map(mod.solve_frequency, range(nfreq)))


## ---- the tool -------------------------------------------------------------

def run(cur, *, pairs=None, nx=None, ny=None, dx=None, dy=None, ox=None, oy=None, vref='mean',
        reg='laplacian', rdamp=0.0, epsmode='lcurve', corner='triangle', epsmin=100.0,
        epsmax=1e7, neps=25, ndamp=0.0, niter=200, tol=1e-8, minrays=4, vmin=None, vmax=None):
    '''
    Straight-ray phase-velocity maps on a grid, one inversion per
    frequency, with the slowness, the rays per cell, the residuals,
    the weights and the L-curves beside them.

    The frequencies are independent. On more than one cpu (the
    environment's GB_CPUS, which gb run sets to the task's cpus, else
    OMP_NUM_THREADS, else the cpus the process may use) they are solved
    in a pool of that many worker processes, forked from the caller,
    one at most per frequency; the result does not depend on the
    count. A count of 1 solves them in the caller.

    Args:
        cur     (str or Store): the phase-velocity curves from pickdisp: frequency on axis 1 [Hz], pairs on axis 2
        pairs   (str or Store): the pair geometry pickdisp wrote: n1 = 6, n2 = pairs
        nx      (int):          cells along x; 1 or 2 needs dx or ox
        ny      (int):          cells along y; 1 or 2 needs dy or oy
        dx      (float):        cell width [m]; the stations' box over nx - 2 when None
        dy      (float):        cell height [m]; the stations' box over ny - 2 when None
        ox      (float):        the left edge of cell 0 [m]; one cell below the box when None
        oy      (float):        the bottom edge of cell 0 [m]; one cell below the box when None
        vref    (str or float): the reference velocity: mean or median of each frequency's picks, or a velocity [m/s]
        reg     (str):          laplacian or diff
        rdamp   (float):        the roughness weight [m] under epsmode=fixed, the base weight under coverage
        epsmode (str):          lcurve, fixed or coverage
        corner  (str):          epsmode=lcurve: triangle or curvature
        epsmin  (float):        epsmode=lcurve: the smallest weight swept [m]
        epsmax  (float):        epsmode=lcurve: the largest weight swept [m]
        neps    (int):          epsmode=lcurve: weights in the sweep, log-spaced
        ndamp   (float):        the norm weight on the slowness perturbation [m]
        niter   (int):          CGLS iterations at most
        tol     (float):        CGLS stops when the relative residual falls below this
        minrays (int):          a frequency with fewer picked pairs is written as zeros
        vmin    (float):        a floor on the output velocity [m/s]; off when None
        vmax    (float):        a ceiling on the output velocity [m/s]; off when None

    Returns:
        (dict): name to MemoryStore, float32 each, float64 each but hitsout when the curves are double, in this order: out, the velocity map (x on axis 1 [m], y on axis 2 [m], frequency on axis 3); slowout, the slowness map [s/m]; hitsout, the rays per cell; resout, the RMS traveltime residual per frequency, before and after; epsout, the roughness weight used per frequency; lcurveout, the L-curves (n1 = 2, n2 = neps, n3 = frequency)

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(pairs=None if pairs is None else cliargs.name_of(pairs), nx=nx, ny=ny, dx=dx,
                dy=dy, ox=ox, oy=oy, vref=vref, reg=reg, rdamp=rdamp, epsmode=epsmode,
                corner=corner, epsmin=epsmin, epsmax=epsmax, neps=neps, ndamp=ndamp,
                niter=niter, tol=tol, minrays=minrays, vmin=vmin, vmax=vmax)
    if pairs is None:
        fail('pairs= must be given, the pair geometry pickdisp wrote')
    for name, val in (('nx', nx), ('ny', ny)):
        if val is None:
            fail(f'{name}= must be given')
    nx, ny = int(nx), int(ny)
    if nx < 1 or ny < 1:
        fail('nx= and ny= must be at least 1')
    rdamp   = float(rdamp)
    ndamp   = float(ndamp)
    niter   = int(niter)
    tol     = float(tol)
    minrays = int(minrays)
    if rdamp < 0 or ndamp < 0 or niter < 1 or tol < 0 or minrays < 1:
        fail('need rdamp and ndamp not negative, niter and minrays at least 1, tol not negative')
    if reg not in ('laplacian', 'diff'):
        fail(f'reg={reg} is not laplacian or diff')
    ## the L-curve by default since its sweep reaches the corner
    ## (tomography D6, ruled 2026-09-26; it was fixed)
    if epsmode not in ('fixed', 'coverage', 'lcurve'):
        fail(f'epsmode={epsmode} is not fixed, coverage, or lcurve')
    if corner not in ('triangle', 'curvature'):
        fail(f'corner={corner} is not triangle or curvature')
    epsmin = float(epsmin)
    epsmax = float(epsmax)
    neps   = int(neps)
    if epsmode == 'lcurve' and not (0 < epsmin < epsmax and neps >= 3):
        fail('epsmode=lcurve needs 0 < epsmin < epsmax and neps at least 3')
    vrefmode = vref
    if vrefmode not in ('mean', 'median'):
        try:
            float(vrefmode)
        except (TypeError, ValueError):
            fail(f'vref={vrefmode} is not mean, median, or a velocity')
    vmin = None if vmin is None else float(vmin)
    vmax = None if vmax is None else float(vmax)

    src = store.as_store(cur)
    ax  = src.axes
    if len(ax) < 2:
        fail('the curves need frequency on axis 1 and pairs on axis 2')
    nfreq, npair = ax[0].n, ax[1].n
    curves = np.asarray(src.array, dtype='=f8').reshape(-1, nfreq)[:npair]   # (pairs, freq)
    pf   = store.as_store(pairs)
    geom = np.asarray(pf.array, dtype='=f8').reshape(-1, 6)
    if geom.shape[0] != npair:
        fail(f'pairs= holds {geom.shape[0]} pairs for {npair} curves')
    xa, ya, xb, yb = geom[:, 2], geom[:, 3], geom[:, 4], geom[:, 5]
    dist = np.hypot(xb - xa, yb - ya)
    if np.any(dist <= 0):
        fail('a pair has zero distance')
    xs = np.concatenate([xa, xb])
    ys = np.concatenate([ya, yb])
    ## the default grid is the stations' box with a one-cell
    ## margin on each side, three cells at least: one or two on
    ## an axis whose d and o are both left to it are asked for
    ## (issue #156)
    for c, n, d, o in (('x', nx, dx, ox), ('y', ny, dy, oy)):
        if n < 3 and d is None and o is None:
            fail(f'n{c}={n} is too few cells for the default grid, the stations\' '
                 f'box with a one-cell margin on each side; give d{c}= and o{c}=')
    dx = (xs.max() - xs.min()) / max(nx - 2, 1) if dx is None else float(dx)
    dy = (ys.max() - ys.min()) / max(ny - 2, 1) if dy is None else float(dy)
    if not (dx > 0 and dy > 0):
        fail('dx= and dy= must be positive (a one-cell grid needs them given)')
    ox = xs.min() - dx if ox is None else float(ox)
    oy = ys.min() - dy if oy is None else float(oy)
    inside = (xs >= ox) & (xs <= ox + nx * dx) & (ys >= oy) & (ys <= oy + ny * dy)
    if not inside.all():
        fail(f'{int((~inside).sum())} station endpoints lie outside the grid; '
             'widen nx=, ny=, ox=, oy=, dx=, dy=')
    G = ray_operator(xa, ya, xb, yb, ox, oy, dx, dy, nx, ny)

    ncell   = nx * ny
    vel     = np.zeros((nfreq, ncell))
    slo     = np.zeros((nfreq, ncell))
    hits    = np.zeros((nfreq, ncell))
    res     = np.zeros((nfreq, 2))
    epsused = np.zeros(nfreq)
    lcurves = np.zeros((nfreq, neps, 2))
    iters   = np.zeros(nfreq, dtype=int)
    relres  = np.zeros(nfreq)
    shared  = dict(G=G, curves=curves, dist=dist, nx=nx, ny=ny, npair=npair,
                   minrays=minrays, vrefmode=vrefmode, epsmode=epsmode,
                   rdamp=rdamp, ndamp=ndamp, niter=niter, tol=tol, reg=reg,
                   epsmin=epsmin, epsmax=epsmax, neps=neps, corner=corner,
                   vmin=vmin, vmax=vmax, fo=ax[0].o, fd=ax[0].d)
    skipped = 0
    for out_f in solve_all(shared, nfreq):
        for msg in out_f['msgs']:
            log.info(msg)
        if out_f['error'] is not None:
            fail(out_f['error'])
        if out_f['skipped']:
            skipped += 1
            continue
        jf = out_f['jf']
        vel[jf]     = out_f['v']
        slo[jf]     = 1.0 / out_f['v']
        hits[jf]    = out_f['h']
        res[jf]     = out_f['res']
        epsused[jf] = out_f['eps']
        if out_f['lc'] is not None:
            lcurves[jf] = out_f['lc']
        iters[jf]  = out_f['it']
        relres[jf] = out_f['rel']
    ncap = int(np.sum((iters >= niter) & (relres > tol)))
    if ncap:
        log.info(f'{ncap} of {nfreq - skipped} frequencies stopped at '
                 f'niter={niter} before tol={tol:g}; the largest '
                 f'relative residual left was {rsf._fmt(float(f"{relres.max():.3g}"))} '
                 '(raytomo_relres= in the header)')
    hist = [cliargs.stamp_call(PROG, call, [cur])]
    fax  = rsf.Axis(nfreq, ax[0].d, ax[0].o, ax[0].label or 'Frequency', ax[0].unit or 'Hz')
    xax  = rsf.Axis(nx, dx, ox + 0.5 * dx, 'x', 'm')
    yax  = rsf.Axis(ny, dy, oy + 0.5 * dy, 'y', 'm')
    conv = {'raytomo_iters': ','.join(str(int(i)) for i in iters), 'raytomo_relres': ','.join(f'{r:.3g}' for r in relres)}
    grid = [xax, yax, fax]
    if out_type(src) == '=f4':
        out  = {'out':       store.MemoryStore(vel.reshape(nfreq, ny, nx).astype('=f4'), grid,
                                               header=conv, history=hist),
                'slowout':   store.MemoryStore(slo.reshape(nfreq, ny, nx).astype('=f4'), grid,
                                               history=hist),
                'hitsout':   store.MemoryStore(hits.reshape(nfreq, ny, nx).astype('=f4'), grid,
                                               history=hist),
                'resout':    store.MemoryStore(res.T.astype('=f4'),
                                               [fax, rsf.Axis(2, 1.0, 0.0, 'Stage', None)],
                                               history=hist),
                'epsout':    store.MemoryStore(epsused.astype('=f4'), [fax], history=hist),
                'lcurveout': store.MemoryStore(lcurves.astype('=f4'),
                                               [rsf.Axis(2, 1.0, 0.0, 'log10 misfit, log10 roughness',
                                                         None),
                                                rsf.Axis(neps, 1.0, 0.0, 'Sweep', None), fax],
                                               history=hist)}
    else:
        ## double curves (issue #195): every output in double but the
        ## counts of hitsout=, which are float as for float curves
        out  = {'out':       store.MemoryStore(vel.reshape(nfreq, ny, nx), grid, header=conv,
                                               history=hist),
                'slowout':   store.MemoryStore(slo.reshape(nfreq, ny, nx), grid, history=hist),
                'hitsout':   store.MemoryStore(hits.reshape(nfreq, ny, nx).astype('=f4'), grid,
                                               history=hist),
                'resout':    store.MemoryStore(res.T.copy(), [fax, rsf.Axis(2, 1.0, 0.0, 'Stage', None)],
                                               history=hist),
                'epsout':    store.MemoryStore(epsused, [fax], history=hist),
                'lcurveout': store.MemoryStore(lcurves,
                                               [rsf.Axis(2, 1.0, 0.0, 'log10 misfit, log10 roughness',
                                                         None),
                                                rsf.Axis(neps, 1.0, 0.0, 'Sweep', None), fax],
                                               history=hist)}
    log.info(f'{nfreq - skipped} frequencies inverted on {nx} by {ny} cells, '
             f'{skipped} skipped')
    return out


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
        kw = {name: opt[name] for name in ('pairs', 'vref', 'reg', 'epsmode', 'corner')
              if name in opt}
        kw.update({name: geti(opt, name) if name in INTS else getf(opt, name)
                   for name in NUMS if name in opt})
        with tempfile.TemporaryDirectory(prefix='gb-raytomo-') as scratch:
            cur = _open_input(files[0] if files else None, scratch)
            with cliargs.notes_on_stderr(PROG):
                res = run(cur, **kw)
            line = stamp(opt, files)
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
