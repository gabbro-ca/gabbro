# the membrane tool: Green's functions of the 2D membrane wave equation on local phase-velocity maps.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e script
#             memsim.py, a maintainer's program; membrane surface waves
#             after Tanimoto (1990), Geophysical Journal International
#             102(1):89-100, doi:10.1111/j.1365-246X.1990.tb00532.x; the
#             perfectly matched layer by coordinate stretching after
#             Chew and Weedon (1994), Microwave and Optical Technology
#             Letters 7(13):599-604, doi:10.1002/mop.4650071304; the
#             ordering after George (1973), SIAM Journal on Numerical
#             Analysis 10(2):345-363, doi:10.1137/0710032; the
#             interpolation after Keys (1981), IEEE Transactions on
#             Acoustics, Speech, and Signal Processing 29(6):1153-1160,
#             doi:10.1109/TASSP.1981.1163711.
'''
the membrane tool: docs/specs/noise-synthetics-v1.md sect. 3.

run() is the tool: typed arguments in, the Green's functions out as a
store held in memory (ADR 0046, the amendment of 2026-12-01).
main(argv) is its command line, which the C shim (tools/membrane)
execs after validating the call against the registry: it parses, calls
run() and writes. Per frequency of the input maps the scalar
Helmholtz equation

    div(grad u) + k_h^2 u = -delta,   k_h^2 = 4 (1 - J0(k h)) / h^2,
    k = 2 pi f / c(x, y)

is solved on a square grid with a perfectly matched layer, in the
e^{-i w t} convention, so the free-space solution is (i/4) H0(1)(k r).
One sparse LU per frequency, ordered by geometric nested dissection,
then one solve per station; by reciprocity the field of a point
source at a station, read at a target, is G(station, target).

Needs numpy and scipy (the sparse LU, the ordinary interpolation of
the map, and J0); the tool refuses without scipy.

run() reports the line of each frequency (its grid, factor and
residual) on the logger at DEBUG and the summary at INFO; the command
line prints the first with verbose=y or on a terminal, and the second
always.
'''
import logging
import sys
import time

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG   = 'membrane'
FLOATS = ('ppw', 'hmax', 'margin', 'xc', 'yc', 'half', 'pmlwl', 'rpml')
INTS   = ('pmlmin', 'leaf', 'chunk', 'nproc')


def need_scipy(fail):
    '''the scipy modules the solver needs, or the tool's refusal.'''
    try:
        import scipy.sparse as sp
        import scipy.sparse.linalg as spla
        from scipy.ndimage import map_coordinates
        from scipy.special import j0
    except ImportError:
        fail('needs scipy (pip install scipy, or the sim extra: '
             'pip install gabbro[sim])')
    return sp, spla, map_coordinates, j0


## ---- the numerics, pure functions the reference test repeats ----------

def cell_fill(m, bg, sp, spla):
    '''
    The unmodelled cells of a slowness map (nan) by harmonic
    interpolation, the grid edge held at the background.

    Args:
        m  (array): [ny, nx] slowness [s/m], nan where unmodelled
        bg (float): background slowness [s/m]

    Returns:
        array: the filled map
    '''
    m   = m.copy()
    ny, nx = m.shape
    unk = np.isnan(m)
    if not unk.any():
        return m
    idx = -np.ones((ny, nx), int)
    idx[unk] = np.arange(unk.sum())
    rows, cols, vals = [], [], []
    rhs = np.zeros(unk.sum())
    for jy, jx in np.argwhere(unk):
        k = idx[jy, jx]
        rows.append(k)
        cols.append(k)
        vals.append(4.0)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            qy, qx = jy + dy, jx + dx
            if qy < 0 or qy >= ny or qx < 0 or qx >= nx:
                rhs[k] += bg
            elif unk[qy, qx]:
                rows.append(k)
                cols.append(idx[qy, qx])
                vals.append(-1.0)
            else:
                rhs[k] += m[qy, qx]
    A = sp.csr_matrix((vals, (rows, cols)), shape=(unk.sum(), unk.sum()))
    m[unk] = spla.spsolve(A, rhs)
    return m


def grid_for(f, cmin, cbg, xc, yc, half, par):
    '''
    The grid at frequency f.

    Returns:
        tuple: step h [m], PML thickness L [m], nodes per side n, x0, y0 [m]
    '''
    h  = min(par['hmax'], cmin / f / par['ppw'])
    L  = max(par['pmlwl'] * cbg / f, par['pmlmin'] * h)
    W  = half + L
    n  = int(np.ceil(2.0 * W / h)) + 1
    x0 = xc - 0.5 * (n - 1) * h
    y0 = yc - 0.5 * (n - 1) * h
    return h, L, n, x0, y0


def medium(m, bg, n, h, x0, y0, xax, yax, map_coordinates):
    '''slowness at the nodes [n*n], bilinear from the cell centres,
    the background beyond the map.'''
    xa = x0 + h * np.arange(n)
    ya = y0 + h * np.arange(n)
    fx = (xa - xax.o) / xax.d
    fy = (ya - yax.o) / yax.d
    FY, FX = np.meshgrid(fy, fx, indexing='ij')
    return map_coordinates(m, [FY.ravel(), FX.ravel()], order=1,
                           mode='constant', cval=bg)


def stretch(n, h, x0, L, w, cbg, rpml):
    '''the PML stretch at the nodes and half a step either side.'''
    xa = x0 + h * np.arange(n)
    xh = xa + 0.5 * h
    x1 = xa[-1]
    s0 = 1.5 * cbg * np.log(1.0 / rpml) / L

    def stretch_at(x):
        d = np.maximum(0.0, np.maximum((x0 + L) - x, x - (x1 - L)))
        return 1.0 + 1j * s0 * (d / L) ** 2 / w
    return stretch_at(xa), stretch_at(xh), stretch_at(xa - 0.5 * h)


def assemble(slo, n, h, x0, y0, L, f, cbg, rpml, sp, j0):
    '''
    The Helmholtz operator with the PML on n by n nodes (index
    iy*n + ix), complex symmetric, zero beyond the last nodes.

    Returns:
        scipy.sparse.csc_matrix
    '''
    w = 2.0 * np.pi * f
    sx, sxp, sxm = stretch(n, h, x0, L, w, cbg, rpml)
    sy, syp, sym = stretch(n, h, y0, L, w, cbg, rpml)
    k   = w * slo.reshape(n, n)
    kh  = 4.0 * (1.0 - j0(k * h)) / h ** 2
    SX, SY = np.meshgrid(sx, sy)
    axp = (SY / sxp[None, :]) / h ** 2
    axm = (SY / sxm[None, :]) / h ** 2
    ayp = (SX / syp[:, None]) / h ** 2
    aym = (SX / sym[:, None]) / h ** 2
    diag = -(axp + axm + ayp + aym) + SX * SY * kh
    N = n * n
    I = np.arange(N).reshape(n, n)
    r = [I.ravel(), I[:, :-1].ravel(), I[:, 1:].ravel(), I[:-1, :].ravel(), I[1:, :].ravel()]
    c = [I.ravel(), I[:, 1:].ravel(), I[:, :-1].ravel(), I[1:, :].ravel(), I[:-1, :].ravel()]
    v = [diag.ravel(), axp[:, :-1].ravel(), axm[:, 1:].ravel(), ayp[:-1, :].ravel(), aym[1:, :].ravel()]
    return sp.csc_matrix((np.concatenate(v), (np.concatenate(r), np.concatenate(c))),
                         shape=(N, N))


def keys(d, a=-0.5):
    '''the cubic-convolution kernel at distance d [nodes].'''
    d = np.abs(d)
    return np.where(d <= 1.0, (a + 2.0) * d ** 3 - (a + 3.0) * d ** 2 + 1.0,
                    np.where(d < 2.0, a * d ** 3 - 5.0 * a * d ** 2 + 8.0 * a * d - 4.0 * a, 0.0))


def interp(xp, yp, n, h, x0, y0, sp):
    '''sparse cubic-convolution interpolation [npoint, n*n], 4 by 4 nodes.'''
    fx  = (np.asarray(xp) - x0) / h
    fy  = (np.asarray(yp) - y0) / h
    ix  = np.clip(np.floor(fx).astype(int), 1, n - 3)
    iy  = np.clip(np.floor(fy).astype(int), 1, n - 3)
    tx, ty = fx - ix, fy - iy
    off = np.arange(-1, 3)
    wx  = keys(tx[:, None] - off[None, :])
    wy  = keys(ty[:, None] - off[None, :])
    npt = len(fx)
    cols = ((iy[:, None, None] + off[None, :, None]) * n
            + (ix[:, None, None] + off[None, None, :])).reshape(npt, 16)
    vals = (wy[:, :, None] * wx[:, None, :]).reshape(npt, 16)
    rows = np.repeat(np.arange(npt), 16)
    return sp.csr_matrix((vals.ravel(), (rows, cols.ravel())), shape=(npt, n * n))


def nd_order(nx, ny, leaf=64):
    '''geometric nested-dissection ordering of an nx by ny grid.'''
    out   = []
    stack = [(0, nx, 0, ny, False)]
    while stack:
        xa, xb, ya, yb, done = stack.pop()
        w, hh = xb - xa, yb - ya
        if w <= 0 or hh <= 0:
            continue
        if done:
            if w >= hh:
                xm = (xa + xb) // 2
                out.extend(iy * nx + xm for iy in range(ya, yb))
            else:
                ym = (ya + yb) // 2
                out.extend(ym * nx + ix for ix in range(xa, xb))
            continue
        if w * hh <= leaf:
            out.extend(iy * nx + ix for iy in range(ya, yb) for ix in range(xa, xb))
            continue
        stack.append((xa, xb, ya, yb, True))
        if w >= hh:
            xm = (xa + xb) // 2
            stack.append((xm + 1, xb, ya, yb, False))
            stack.append((xa, xm, ya, yb, False))
        else:
            ym = (ya + yb) // 2
            stack.append((xa, xb, ym + 1, yb, False))
            stack.append((xa, xb, ya, ym, False))
    return np.array(out, dtype=np.int64)


def solve_one(cmap, f, xax, yax, sxy, txy, xc, yc, half, par, mods):
    '''
    Green's functions at one frequency.

    Args:
        cmap (array): [ny, nx] phase velocity [m/s], nan where unmodelled
        f    (float): frequency [Hz]
        xax, yax:     the map's axes
        sxy  (array): stations [nsta, 2] [m]
        txy  (array): targets [ntgt, 2] [m]
        xc, yc, half (float): the interior square's centre and half width [m]
        par  (dict):  the solver's parameters
        mods (tuple): sp, spla, map_coordinates, j0

    Returns:
        tuple: G [ntgt, nsta] complex64, diagnostics dict
    '''
    sp, spla, map_coordinates, j0 = mods
    t0  = time.time()
    ok  = np.isfinite(cmap)
    slo = np.where(ok, 1.0 / np.where(ok, cmap, 1.0), np.nan)
    bg  = float(np.median(slo[ok]))
    m   = cell_fill(slo, bg, sp, spla)
    cbg = 1.0 / bg
    cmin = float(np.nanmin(cmap))
    h, L, n, x0, y0 = grid_for(f, cmin, cbg, xc, yc, half, par)
    s   = medium(m, bg, n, h, x0, y0, xax, yax, map_coordinates)
    A   = assemble(s, n, h, x0, y0, L, f, cbg, par['rpml'], sp, j0)
    p   = nd_order(n, n, par['leaf'])
    Ap  = A[p][:, p].tocsc()
    t1  = time.time()
    lu  = spla.splu(Ap, permc_spec='NATURAL', diag_pivot_thresh=0.0,
                    options=dict(SymmetricMode=True))
    t2  = time.time()
    Ps  = interp(sxy[:, 0], sxy[:, 1], n, h, x0, y0, sp)
    Pt  = interp(txy[:, 0], txy[:, 1], n, h, x0, y0, sp)[:, p]
    nsta = len(sxy)
    out = np.zeros((len(txy), nsta), np.complex64)
    res = np.nan
    for a in range(0, nsta, par['chunk']):
        b = slice(a, min(a + par['chunk'], nsta))
        B = -(Ps[b].T.toarray() / h ** 2)[p].astype(complex)
        U = lu.solve(B)
        if a == 0:
            res = float(np.linalg.norm(Ap @ U - B) / np.linalg.norm(B))
        out[:, b] = (Pt @ U).astype(np.complex64)
    t3 = time.time()
    return out, dict(f=float(f), h=float(h), n=int(n), pml=float(L),
                     nnz=int(lu.L.nnz + lu.U.nnz), t_factor=t2 - t1,
                     t_solve=t3 - t2, t_build=t1 - t0, resid=res)


_JOB = {}


def _solve_k(k):
    j = _JOB
    return k, solve_one(j['c'][k], j['f'][k], j['xax'], j['yax'], j['sxy'], j['txy'],
                        j['xc'], j['yc'], j['half'], j['par'], j['mods'])


def run(c, *, recs=None, srcs=None, ppw=12.0, hmax=200.0, margin=500.0, xc=None, yc=None,
        half=None, pmlwl=1.0, pmlmin=12, rpml=1e-6, leaf=64, chunk=64, nproc=1):
    '''
    Green's functions of the 2D membrane wave equation on local
    phase-velocity maps.

    Args:
        c      (str or Store): the phase velocity [m/s]: x and y on axes 1 and 2 [m], frequency on axis 3 [Hz]
        recs   (str or Store): the stations: n1 = 2 (x, y [m]), n2 = stations
        srcs   (str or Store): the targets: n1 >= 2 (x, y [m], as noisesrc writes them)
        ppw    (float):        grid steps per slowest wavelength, at least 4
        hmax   (float):        the coarsest grid step [m]
        margin (float):        interior beyond the farthest station or target when half is None [m]
        xc     (float):        x of the grid's centre [m]; the middle of the stations' and targets' box when None
        yc     (float):        y of the grid's centre [m]; the middle of the stations' and targets' box when None
        half   (float):        the interior's half width [m]; the farthest station or target plus margin when None
        pmlwl  (float):        the absorbing layer's thickness in background wavelengths
        pmlmin (int):          the absorbing layer's least thickness in grid steps
        rpml   (float):        the absorbing layer's nominal reflection, between 0 and 1
        leaf   (int):          nodes in a leaf of the nested-dissection order
        chunk  (int):          stations solved together
        nproc  (int):          frequencies solved at once, each in its own forked process

    Returns:
        (MemoryStore): complex64, stations on axis 1, targets on axis 2, the input's frequencies on axis 3; a result over half of gabbro.io.store.mem_budget() is held in a temporary file, not in memory

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    call = dict(recs=None if recs is None else cliargs.name_of(recs),
                srcs=None if srcs is None else cliargs.name_of(srcs),
                ppw=ppw, hmax=hmax, margin=margin, xc=xc, yc=yc, half=half, pmlwl=pmlwl,
                pmlmin=pmlmin, rpml=rpml, leaf=leaf, chunk=chunk, nproc=nproc)
    sg.given(fail, 'recs', recs)
    sg.given(fail, 'srcs', srcs)
    par = dict(ppw=float(ppw), hmax=float(hmax), pmlwl=float(pmlwl), pmlmin=int(pmlmin),
               rpml=float(rpml), leaf=int(leaf), chunk=int(chunk))
    nproc  = int(nproc)
    margin = float(margin)
    if par['ppw'] < 4 or par['hmax'] <= 0 or par['pmlwl'] <= 0 or par['pmlmin'] < 1:
        fail('need ppw >= 4, hmax > 0, pmlwl > 0 and pmlmin >= 1')
    if not (0 < par['rpml'] < 1) or par['leaf'] < 4 or par['chunk'] < 1 or nproc < 1:
        fail('need 0 < rpml < 1, leaf >= 4, chunk >= 1 and nproc >= 1')
    if margin < 0:
        fail('need margin >= 0')
    mods = need_scipy(fail)

    cv, ax = sg.read_field(c, fail, 'the phase-velocity volume')
    if ax[0].d <= 0 or ax[1].d <= 0 or ax[0].n < 2 or ax[1].n < 2:
        fail('axes 1 and 2 must be x and y, at least 2 cells each with d > 0')
    f = sg.centres(ax[2])
    if not (np.all(f > 0) and np.all(np.isfinite(f))):
        fail('axis 3 must be frequency, every sample above 0 Hz')
    cv = np.where(sg.modelled(cv), cv, np.nan)
    for k in range(len(f)):
        if not np.isfinite(cv[k]).any():
            fail(f'no modelled cell at {f[k]:g} Hz: a map of zeros')
    sxy = sg.read_table(recs, 2, fail, 'recs=')[:, :2]
    txy = sg.read_table(srcs, 2, fail, 'srcs=')[:, :2]
    allxy = np.vstack([sxy, txy])
    xc = 0.5 * (allxy[:, 0].min() + allxy[:, 0].max()) if xc is None else float(xc)
    yc = 0.5 * (allxy[:, 1].min() + allxy[:, 1].max()) if yc is None else float(yc)
    reach = float(np.max(np.abs(allxy - [xc, yc])))
    half  = reach + margin if half is None else float(half)
    if half < reach:
        fail(f'half={half:g} leaves a station or target outside the '
             f'grid\'s interior: it needs at least {reach:g} m')

    axes = [rsf.Axis(len(sxy), 1.0, 0.0, 'Station', None),
            rsf.Axis(len(txy), 1.0, 0.0, 'Target', None),
            rsf.Axis(len(f), ax[2].d, ax[2].o, 'Frequency', 'Hz')]
    _JOB.update(c=cv, f=f, xax=ax[0], yax=ax[1], sxy=sxy, txy=txy, xc=xc, yc=yc,
                half=half, par=par, mods=mods)
    order = sorted(range(len(f)), key=lambda k: -f[k])
    t0    = time.time()
    G     = store.result_array((len(f), len(txy), len(sxy)), np.complex64)
    if nproc == 1:
        it   = map(_solve_k, order)
        pool = None
    else:
        import multiprocessing as mp
        pool = mp.get_context('fork').Pool(nproc, maxtasksperchild=1)
        it   = pool.imap_unordered(_solve_k, order, chunksize=1)
    worst = 0.0
    for k, (gk, d) in it:
        G[k]  = gk
        worst = max(worst, d['resid'])
        log.debug(f'{d["f"]:.4g} Hz  h {d["h"]:.4g} m  n {d["n"]}  '
                  f'nnz {d["nnz"]:.3g}  factor {d["t_factor"]:.1f} s  '
                  f'solve {d["t_solve"]:.1f} s  resid {d["resid"]:.1e}')
    if pool is not None:
        pool.close()
        pool.join()
    log.info(f'{len(f)} frequencies, {len(sxy)} stations, {len(txy)} '
             f'targets in {time.time() - t0:.0f} s; largest solve residual '
             f'{worst:.1e}')
    line = cliargs.stamp_call(PROG, call, [c])
    return store.MemoryStore(G, axes, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out  = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one phase-velocity volume, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the Green\'s functions are written to a named file: out=g.rsf '
                   'or a second positional')
        kw = {name: opt[name] for name in ('recs', 'srcs') if name in opt}
        kw.update({name: t.f(name) for name in FLOATS if name in opt})
        kw.update({name: t.i(name) for name in INTS if name in opt})
        with cliargs.notes_on_stderr(PROG) as log:
            ## the line of each frequency, on a terminal or when asked
            if verb or sys.stderr.isatty():
                log.setLevel(logging.DEBUG)
                for h in log.handlers:
                    h.setLevel(logging.DEBUG)
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
