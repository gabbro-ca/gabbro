# the jointvs tool: a shear-velocity volume from phase velocities, array dispersion, H/V peaks and refractions.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV2
#             c17_joint/invert_volume.py and c9_invert/invert_joint.py,
#             a maintainer's programs; Gauss-Newton with the step
#             halving and the Levenberg-Marquardt retry after Marquardt
#             (1963), Journal of the Society for Industrial and Applied
#             Mathematics 11(2):431-441, doi:10.1137/0111030; the
#             preconditioned conjugate gradients after Hestenes and
#             Stiefel (1952), Journal of Research of the National Bureau
#             of Standards 49(6):409-436, doi:10.6028/jres.049.044; the
#             posterior diagonal by the estimator of Hutchinson (1990),
#             Communications in Statistics, Simulation and Computation
#             19(2):433-450, doi:10.1080/03610919008812866; the L-curve
#             corner after Hansen (1992), SIAM Review 34(4):561-580,
#             doi:10.1137/1034115; density after Gardner, Gardner and
#             Gregory (1974), Geophysics 39(6):770-780,
#             doi:10.1190/1.1440465.
'''
the jointvs tool: docs/specs/joint-vs-v1.md. Every cell at once:
unknowns ln Vs and ln(Vp/Vs) per layer per cell, the layers hung from
each cell's surface; a lateral graph Laplacian and a vertical second
difference in place of damping toward a reference; Vp/Vs pulled
toward kappa0; the Rayleigh kernel of surfwave.py as the forward;
Gauss-Newton with a capped, projected and halved step and a
Levenberg-Marquardt retry; the Jacobian per cell by finite
differences, block diagonal, with the array-scale rows a dense
low-rank term kept apart; the normal system by block-Jacobi
preconditioned conjugate gradients; the two smoothing weights picked
on a ladder by the discrepancy rule; the posterior standard deviation
by block-Jacobi and Hutchinson estimates; the sensitivity per cell and
layer. numpy only.

run() is the tool: typed arguments in, the volume and its side outputs
out as stores held in memory by name (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/jointvs) execs after validating the call against the registry:
it parses, calls run() and writes the outputs the call names, the
model first and the slow diagnostics after it, as the program always
did; a piped table is spooled only once run() has checked its
parameters. A side output is computed the first time it is read, so
the functionals and the Hutchinson posterior cost nothing until then.
run() reports the lines of the run, per iteration, rung and pick, on
the logger gabbro.tool.jointvs, the lines the command line prints on
stderr. On more than one cpu the cells are worked in a pool of
processes forked from the caller, so no interpreter is started.
'''
import concurrent.futures as cf
import multiprocessing as mp
import os
import sys
import tempfile
import time

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp
from . import surfwave as sw

PROG    = 'jointvs'
TYPES   = ('rayleigh_phase', 'rayleigh_group', 'hvsr_peak', 's_refraction', 'p_refraction')
DISP    = (0, 1)
## the page's th= [m]; run() given this very tuple reads PAR's th_top,
## as the command line does without th=
TH      = (30.0, 40.0, 50.0, 60.0, 80.0, 100.0, 120.0, 150.0, 180.0, 220.0, 250.0, 270.0,
           300.0, 350.0, 400.0, 400.0)
BETAS   = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0)
OUTPUTS = ('kappaout', 'sdout', 'sdkout', 'sdbjout', 'sensout', 'senskout', 'topout',
           'predout', 'compout', 'ladderout', 'funcout')
## the arguments of run() that name a file or a directory
FILES   = ('start', 'cells', 'ckpt', 'init', 'initk', 'funcs', 'vpfix')
## the arguments of run() that par_from() reads, by the page's names
PARS    = ('th', 'thdeep', 'ndeep', 'hang', 'zbottom', 'zsurf', 'kappa0', 'alphak', 'alphaknop',
           'arraypall', 'ksmooth', 'rnb', 'lapnorm', 'betas', 'ladder', 'disctol', 'flat', 'warm',
           'desc', 'budget', 'compdiv', 'fewin', 'fegrow', 'felo', 'fehi', 'ne', 'refrpm',
           'misssig', 'maskfail', 'halffloor', 'mindisp', 'fdvs', 'fdk', 'vmin', 'vmax', 'kmin',
           'kmax', 'stepcap', 'nhalf', 'nlm', 'niter', 'tolstep', 'tolcost', 'tolrms', 'finaljac',
           'cgtol', 'cgmaxit', 'pcfloor', 'nprobe', 'hutmaxit', 'seed', 'sensanom', 'garda',
           'gardb', 'dc', 'quiet', 'polish', 'kfloor', 'alphav', 'startrule')

## the defaults: the settings of the Kilauea run of record (the
## program's PAR with the run3 parameter file over it)
PAR = {
    'th_top'       : [0.03, 0.04, 0.05, 0.06, 0.08, 0.10, 0.12, 0.15, 0.18, 0.22, 0.25, 0.27, 0.30, 0.35, 0.40, 0.40],   # [km] the upper layers
    'th_deep'      : 0.40,       # [km] layers continued below them
    'n_deep'       : 5,          # how many
    'depth_mode'   : 'hang_abs', # the last finite layer stretched to z_bottom, or 'hang_fixed'
    'z_bottom'     : -4.0,       # [km] elevation of the half-space top under hang_abs
    'h_half'       : 10.0,       # [km] nominal half-space thickness (unused by the kernel)
    'kappa0'       : 1.8,        # Vp/Vs prior
    'gard_a'       : 0.31,       # Gardner rho = a (Vp [m/s]) ** b [g/cm3]
    'gard_b'       : 0.25,
    'fe_lo'        : 0.2,        # [Hz] fixed ellipticity grid of the H/V peak
    'fe_hi'        : 3.0,
    'ne'           : 24,         # its points
    'fe_win'       : 2.0,        # the peak searched within f_obs / fe_win to f_obs * fe_win (0: the fixed grid)
    'fe_grow'      : 0,          # times a window whose largest |el| is an end grows by fe_win that side (0: the program's rule)
    'refr_pm'      : 1,          # layers either side of a refractor depth
    'miss_sig'     : 3.0,        # a datum in play without a prediction counts this many sigma
    'fd_vs'        : 0.02,       # finite-difference step in ln Vs
    'fd_k'         : 0.02,       # finite-difference step in ln(Vp/Vs)
    'vmin'         : 0.15,       # [km/s] bounds on Vs
    'vmax'         : 5.00,
    'kmin'         : 1.50,       # bounds on Vp/Vs
    'kmax'         : 2.60,
    'step_cap'     : 0.30,       # cap on the step in ln units
    'n_half'       : 6,          # halvings of the step
    'n_lm'         : 3,          # Levenberg-Marquardt retries
    'niter'        : 12,         # Gauss-Newton iterations per rung
    'n_polish'     : 0,          # the pick continued at its weights up to this many iterations, tol_cost off (0: none)
    'tol_step'     : 1e-3,       # stop when the largest step is below this
    'tol_rms'      : 0.0,        # stop when the rms moves by less than this fraction (0: off)
    'tol_cost'     : 0.002,      # stop when the objective falls by less than this fraction with an uncapped step (0: off)
    'final_jac'    : False,      # a fresh Jacobian at the solution (else the last iteration's)
    'min_disp'     : 2,          # dispersion rows a cell needs
    'array_p_all'  : True,       # an array P refraction counts as a P datum in every cell
    'mask_fail'    : True,       # a datum whose forward fails is out of play for the iteration
    'half_floor'   : 'none',     # the half-space Vs floored at the layer 'above' it, at the column's 'max', or 'none'
    'alpha_k'      : 3.0,        # Vp/Vs pull in a cell with a P datum
    'alpha_k_nop'  : 3.0,        # and without one
    'alpha_v'      : 0.0,        # pull of ln Vs toward the start column (0: none)
    'start_rule'   : 'file',     # the start column from start= ('file') or the power law through the lambda/3 points ('powerlaw')
    'start_frac'   : 1.0 / 3.0,  # powerlaw: a phase velocity c at f samples the depth start_frac c / f
    'start_vr'     : 0.92,       # powerlaw: and the Vs c / start_vr there
    'start_zhalf'  : 0.5,        # [km] powerlaw: the half space's Vs taken this far below its top
    'k_smooth'     : 1.0,        # Vp/Vs smoothing weight relative to Vs
    'r_nb'         : 2.5,        # [cells] lateral neighbourhood radius
    'lap_norm'     : True,       # the Laplacian as the deviation from the neighbour mean
    'betas'        : [0.3, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0],
    'ladder_mode'  : 'alt',      # 'alt' (diagonal, lateral, vertical scans) or 'grid'
    'disc_tol'     : 1.10,       # discrepancy bar
    'flat_fallback': 'keep',     # a saturated scan: 'keep' the incoming weight or the L-curve 'corner'
    'companion_div': 10.0,       # the companion's weights are the pick's over this
    'warm_start'   : True,       # each rung starts from the previous rung's model
    'scan_desc'    : True,       # each scan runs from the smoothest rung down
    'budget_s'     : 0.0,        # [s] ladder budget, the vertical scan skipped beyond it (0: none)
    'cg_tol'       : 1e-6,       # relative residual of the conjugate gradients
    'cg_maxit'     : 10000,
    'pc_floor'     : 1e-6,       # floor on the preconditioner blocks, relative to their largest diagonal
    'n_probe'      : 256,        # Hutchinson probes (0: block-Jacobi only)
    'hut_maxit'    : 2000,       # CG iterations per probe
    'sens_anom'    : 0.20,       # sensitivity floor 1 / sens_anom
    'seed'         : 11,         # the probes' generator seed
    'verbose'      : True,
}


def fail(msg):
    raise ToolError(PROG, msg)


def say(msg):
    '''a line of the run on the logger gabbro.tool.jointvs, which the command line prints on stderr'''
    cliargs.notes(PROG).info(msg)


## ---------------------------------------------------------------- layers

def layer_thickness(z_surf, par):
    '''
    the thicknesses [km] of one cell's layers, the half space last.

    Args:
        z_surf (float): the cell's surface elevation [km]
        par    (dict) : the constants

    Returns:
        array: thicknesses [km], the last the nominal half space
    '''
    th = list(par['th_top']) + [par['th_deep']] * par['n_deep']
    if par['depth_mode'] == 'hang_abs':
        zb     = z_surf - par['z_bottom']
        th[-1] = zb - sum(th[:-1])
        if th[-1] < 0.5 * par['th_deep']:
            raise ValueError('hang_abs: the last layer is %.2f km thick under a surface at %.2f km; lower n_deep'
                             % (th[-1], z_surf))
    return np.append(np.asarray(th, float), par['h_half'])


def layer_tops(th):
    '''the depths [km] of the layer tops below the surface'''
    return np.concatenate([[0.0], np.cumsum(th[:-1])])


## ---------------------------------------------------------------- data

def make_data(f, val, sig, typ, mode=None, cell=None, depth=None):
    '''
    the data as a dict of arrays.

    Args:
        f     (array): [Hz] frequency (nan where it has no meaning)
        val   (array): the value, m/s for velocities, Hz for hvsr_peak
        sig   (array): relative error
        typ   (array): the type's index in TYPES
        mode  (array): the mode (0 the fundamental)
        cell  (array): the cell index, -1 for an array row
        depth (array): [km] the refractor depth (nan elsewhere)

    Returns:
        dict: f, val, sig, typ, mode, cell, depth, row (the input order)
    '''
    n = len(f)
    return dict(f=np.asarray(f, float), val=np.asarray(val, float), sig=np.asarray(sig, float),
                typ=np.asarray(typ, int),
                mode=np.zeros(n, int) if mode is None else np.asarray(mode, int),
                cell=np.full(n, -1, int) if cell is None else np.asarray(cell, int),
                depth=np.full(n, np.nan) if depth is None else np.asarray(depth, float),
                row=np.arange(n))


def select(data, keep):
    return {k: v[keep] for k, v in data.items()}


def check_data(data):
    '''the refusals of the program's reader, with the row named'''
    for i in range(len(data['f'])):
        if data['typ'][i] not in range(len(TYPES)):
            fail(f'row {i}: type {data["typ"][i]} is not 0 to {len(TYPES) - 1}')
        if not (data['val'][i] > 0 and data['sig'][i] > 0):
            fail(f'row {i}: a value and a sigma must be positive (got {data["val"][i]:g}, {data["sig"][i]:g})')
        if data['typ'][i] in (3, 4) and not np.isfinite(data['depth'][i]):
            fail(f'row {i}: a refraction row needs its depth')


def build_cells(data, cells, par):
    '''
    the data and the layers attached to every cell; a cell without data,
    or with fewer than min_disp dispersion rows, is dropped.

    Args:
        data  (dict): the table
        cells (list): dicts ix, iy, x, y, z [km], or None for the single
                      array column (z_surf in par)
        par   (dict): the constants

    Returns:
        (list, list): the cells kept (keys id, ix, iy, x, y, z, th, data,
                      has_p) and the dropped ones' descriptions
    '''
    single = cells is None
    if single:
        cells = [dict(id=-1, ix=0, iy=0, x=0.0, y=0.0, z=par['z_surf'])]
    p_arr = (not single) and par['array_p_all'] and bool(((data['cell'] == -1) & (data['typ'] == 4)).any())
    out, dropped = [], []
    for c in cells:
        d = select(data, data['cell'] == c['id'])
        if len(d['f']) == 0:
            continue
        ndisp = int(np.isin(d['typ'], DISP).sum())
        if not single and ndisp < par['min_disp']:
            dropped.append('cell %d (%d, %d): %d rows' % (c['id'], c['ix'], c['iy'], len(d['f'])))
            continue
        c = dict(c)
        c['th']    = layer_thickness(c['z'], par)
        c['data']  = d
        c['has_p'] = bool((d['typ'] == 4).any()) or p_arr
        out.append(c)
    if len(out) == 0:
        fail('no cell carries data')
    return out, dropped


## ---------------------------------------------------------------- forward

def kpar_of(par):
    '''the kernel's settings'''
    return {k: par[k] for k in sw.DEFAULTS if k in par}


def _roots(f, cols, mi, mode, kp):
    '''
    the roots of one mode at points of the columns mi, column 0 by the
    scan and every other next to column 0's root at the same frequency
    (a finite-difference column is a small step from column 0)
    '''
    out  = np.full(len(f), np.nan)
    base = mi == 0
    if base.any():
        out[base] = sw.roots(f[base], cols, mi[base], mode, par=kp)
    rest = ~base
    if rest.any():
        ref   = dict(zip(f[base].tolist(), out[base].tolist()))
        guess = np.array([ref.get(q, np.nan) for q in f[rest].tolist()])
        out[rest] = sw.roots(f[rest], cols, mi[rest], mode, guess=guess, par=kp)
    return out


def _ellip_on(grids, cols, M, kp):
    '''the fundamental ellipticity of the M columns on each grid, a list of (M, len(grid))'''
    F  = np.concatenate(grids)
    ff = np.tile(F, M)
    mi = np.repeat(np.arange(M), len(F))
    c  = _roots(ff, cols, mi, 0, kp)
    el = sw.ellipticity_at(ff, c, cols, mi, kp).reshape(M, len(F))
    o  = np.cumsum([0] + [len(g) for g in grids])
    return [el[:, o[a]:o[a + 1]] for a in range(len(grids))]


def edge_side(el):
    '''
    -1 or +1 when the largest |el| on a grid is its first or last sample
    (peak_of then returns the end itself, not a peak), else 0; 0 too
    when fewer than three samples carry a value
    '''
    a  = np.abs(np.asarray(el, float))
    ok = np.isfinite(a) & (a > 0)
    if ok.sum() < 3:
        return 0
    i = int(np.argmax(np.where(ok, a, -1.0)))
    return -1 if i == 0 else 1 if i == len(a) - 1 else 0


def grow_grid(fe, side, win):
    '''
    the frequencies that continue a log-spaced grid fe by a factor win
    below it (side -1) or above it (+1) at its own step, so that the
    grown grid stays evenly spaced in log f (peak_of's parabola takes
    the first step as the grid's)
    '''
    dl = np.log(fe[1] / fe[0])
    n  = int(np.ceil(np.log(win) / dl - 1e-9))
    j  = np.arange(1, n + 1)
    return fe[0] * np.exp(-dl * j[::-1]) if side < 0 else fe[-1] * np.exp(dl * j)


def forward_batch(th, vs, kap, data, par):
    '''
    the predicted value of every datum of one cell for M columns.

    Args:
        th   (array): thicknesses [km], the half space last (nl,)
        vs   (array): Vs [km/s] (M, nl); column 0 is the reference the
                      others are a small step from
        kap  (array): Vp/Vs (M, nl)
        data (dict) : the cell's rows
        par  (dict) : the constants

    Returns:
        array: (M, nd) predictions, m/s for velocities and Hz for
               hvsr_peak; nan where the column has no prediction
    '''
    M, nl = vs.shape
    vp   = kap * vs
    rho  = sw.gardner(vp, par['gard_a'], par['gard_b'])
    cols = sw.columns(np.broadcast_to(th, vs.shape), vp, vs, rho)
    kp   = kpar_of(par)
    nd   = len(data['f'])
    pred = np.full((M, nd), np.nan)
    mods = np.arange(M)
    for code in np.unique(data['typ']):
        k = np.flatnonzero(data['typ'] == code)
        if code == 2:
            ## the H/V peak: the ellipticity maximum, searched within an
            ## octave of the measured peak (fe_win) or on the fixed grid
            if par['fe_win'] > 0:
                grids = [np.exp(np.linspace(np.log(fo / par['fe_win']), np.log(fo * par['fe_win']), par['ne']))
                         if np.isfinite(fo) else np.exp(np.linspace(np.log(par['fe_lo']), np.log(par['fe_hi']), par['ne']))
                         for fo in data['val'][k]]
            else:
                grids = [np.exp(np.linspace(np.log(par['fe_lo']), np.log(par['fe_hi']), par['ne']))] * len(k)
            els = _ellip_on(grids, cols, M, kp)
            ## fe_grow: a window whose largest |el| of column 0 is an end
            ## grows by another fe_win on that side at the grid's step
            for _ in range(par['fe_grow']):
                side = [edge_side(e[0]) for e in els]
                todo = [a for a, s in enumerate(side) if s]
                if not todo:
                    break
                ext  = [grow_grid(grids[a], side[a], par['fe_win']) for a in todo]
                new  = _ellip_on(ext, cols, M, kp)
                for a, g, e in zip(todo, ext, new):
                    lo       = side[a] < 0
                    grids[a] = np.r_[g, grids[a]] if lo else np.r_[grids[a], g]
                    els[a]   = np.c_[e, els[a]] if lo else np.c_[els[a], e]
            for a, kk in enumerate(k):
                stuck = par['fe_grow'] > 0 and edge_side(els[a][0]) != 0
                for i in range(M):
                    pred[i, kk] = np.nan if stuck else sw.peak_of(grids[a], els[a][i])
        elif code in (3, 4):
            for kk in k:
                for i in range(M):
                    v = vs[i] if code == 3 else vp[i]
                    pred[i, kk] = 1e3 * sw.refraction_average(th, v, data['depth'][kk], par['refr_pm'], par['th_deep'])
        else:
            for m in np.unique(data['mode'][k]):
                kk = k[data['mode'][k] == m]
                fu, inv = np.unique(data['f'][kk], return_inverse=True)
                ff = np.tile(fu, M)
                mi = np.repeat(mods, len(fu))
                c  = _roots(ff, cols, mi, int(m), kp)
                if code == 1:
                    c = sw.group_from_phase(ff, c, cols, mi, kp)
                pred[:, kk] = 1e3 * c.reshape(M, len(fu))[:, inv]
    return pred


def floor_half(vs, how):
    '''
    columns of Vs or ln Vs (..., nl) with the half space no slower than
    the layer above it ('above') or than the column's fastest layer
    ('max'); 'none' leaves them. A guided Rayleigh mode needs a half
    space faster than the phase velocity, so a floored column keeps
    its predictions where an unfloored one has none.
    '''
    if how == 'none' or vs.shape[-1] < 2:
        return vs
    vs  = np.array(vs, float)
    ref = vs[..., -2] if how == 'above' else vs[..., :-1].max(axis=-1)
    vs[..., -1] = np.maximum(vs[..., -1], ref)
    return vs


def split(m, nl):
    '''ln Vs and ln(Vp/Vs) of one cell'''
    return m[..., :nl], m[..., nl:]


def resid_of(pred, data, par):
    '''the weighted log residual of predictions, miss_sig where there is none'''
    ok = np.isfinite(pred)
    return np.where(ok, (np.log(data['val']) - np.log(np.where(ok, pred, 1.0))) / data['sig'], par['miss_sig']), ok


## ---------------------------------------------------------------- workers

_G = {}


def _init(g):
    _G.clear()
    _G.update(g)


def _forward_cell(cell, vs, kap):
    '''
    the predictions of the cell's own rows and, apart, of the array rows
    by the cell's columns, the half space floored: (M, nd) and (M, na)
    '''
    par  = _G['par']
    ad   = _G.get('adata')
    vs   = floor_half(vs, par['half_floor'])
    pred = forward_batch(cell['th'], vs, kap, cell['data'], par)
    if ad is None or len(ad['f']) == 0:
        return pred, np.zeros((vs.shape[0], 0))
    return pred, forward_batch(cell['th'], vs, kap, ad, par)


def _job_resid(job):
    '''the residual of one cell at m with its mask, and its predictions of the array rows'''
    c, m, mask = job
    cell = _G['cells'][c]
    par  = _G['par']
    nl   = len(cell['th'])
    lv, lk = split(m, nl)
    pred, ap = _forward_cell(cell, np.exp(lv)[None], np.exp(lk)[None])
    r, ok = resid_of(pred[0], cell['data'], par)
    if mask is None:
        mask = np.ones(len(r), bool)
    return c, np.where(mask, r, 0.0), ok, pred[0], ap[0]


def _job_jac(job):
    '''
    the residual and the finite-difference Jacobian (nd x 2 nl) of one
    cell at m, and the log derivatives of its predictions of the array
    rows (na x 2 nl). A datum whose forward fails at m is out of the
    mask with a zero row; a step that makes a datum fail gives it no
    derivative.
    '''
    c, m, _ = job
    cell = _G['cells'][c]
    par  = _G['par']
    nl   = len(cell['th'])
    nu   = 2 * nl
    h    = np.r_[np.full(nl, par['fd_vs']), np.full(nl, par['fd_k'])]
    mm   = np.vstack([m, m + np.diag(h)])
    lv, lk = split(mm, nl)
    P, A = _forward_cell(cell, np.exp(lv), np.exp(lk))
    nd, na = P.shape[1], A.shape[1]
    r0, ok = resid_of(P[0], cell['data'], par)
    mask = ok if par['mask_fail'] else np.ones(nd, bool)
    r    = np.where(mask, r0, 0.0)
    ap   = A[0]
    aok  = np.isfinite(ap)
    J    = np.zeros((nd, nu))
    Ja   = np.zeros((na, nu))
    for j in range(nu):
        rj, okj = resid_of(P[1 + j], cell['data'], par)
        good = mask & okj
        J[good, j] = (r[good] - rj[good]) / h[j]
        if na:
            apj = A[1 + j]
            g   = aok & np.isfinite(apj)
            Ja[g, j] = (np.log(apj[g]) - np.log(ap[g])) / h[j]
    return c, r, ok, P[0], J, mask, ap, Ja


def _chunk(func, jobs):
    return [func(j) for j in jobs]


class Pool:
    '''
    the cells' work in worker processes, the jobs cut into chunks in
    cell order so that the results do not depend on the count. the
    workers are forked from the caller, as membrane's and raytomo's
    are: no interpreter is started and the caller's script is not
    imported again, so a caller need not guard its top level.
    '''

    def __init__(self, g, nproc):
        self.nproc = max(1, int(nproc))
        self.ex    = None
        _init(g)
        if self.nproc > 1:
            self.ex = cf.ProcessPoolExecutor(max_workers=self.nproc, mp_context=mp.get_context('fork'),
                                             initializer=_init, initargs=(g,))

    def map(self, func, jobs):
        if self.ex is None:
            return [func(j) for j in jobs]
        n    = max(1, len(jobs) // (4 * self.nproc))
        cuts = [jobs[i:i + n] for i in range(0, len(jobs), n)]
        out  = []
        for part in self.ex.map(_chunk, [func] * len(cuts), cuts):
            out.extend(part)
        return out

    def close(self):
        if self.ex is not None:
            self.ex.shutdown()


## ---------------------------------------------------------------- operators

def neighbours(cells, r_nb):
    '''the neighbours of every cell within r_nb cells on the (ix, iy) grid'''
    pos  = {(c['ix'], c['iy']): i for i, c in enumerate(cells)}
    R    = int(np.floor(r_nb))
    offs = [(dx, dy) for dx in range(-R, R + 1) for dy in range(-R, R + 1)
            if (dx or dy) and np.hypot(dx, dy) <= r_nb + 1e-9]
    return [[pos[q] for q in ((c['ix'] + dx, c['iy'] + dy) for dx, dy in offs) if q in pos] for c in cells]


def operators(cells, par, vs0=None):
    '''
    the regularization on the stacked unknowns (cell, then field, then
    layer): the lateral graph Laplacian (rows, cols, vals over the
    cells), the vertical second difference of one cell scaled by the
    field weights (Kv), the field weights s, the pull alpha and prior
    m_k0 per unknown: Vp/Vs toward kappa0 and, under alpha_v, Vs toward
    the start column vs0 [km/s]. Without alpha_v (constants that lack it
    count as 0) the Vs half of both is zero, as it was before alpha_v.
    '''
    nc = len(cells)
    nl = len(cells[0]['th'])
    nb = neighbours(cells, par['r_nb'])
    rows, cols, vals = [], [], []
    for i, lst in enumerate(nb):
        if not lst:
            continue
        ## lap_norm: the deviation from the neighbour mean; else the sum of differences
        w = 1.0 / len(lst) if par['lap_norm'] else 1.0
        rows += [i] * (len(lst) + 1)
        cols += [i] + lst
        vals += [-w * len(lst)] + [w] * len(lst)
    s  = np.r_[np.ones(nl), np.full(nl, par['k_smooth'])]
    D2 = np.zeros((nl - 2, nl))
    for i in range(nl - 2):
        D2[i, i:i + 3] = (1.0, -2.0, 1.0)
    Kv = np.kron(np.eye(2), D2) * s[None, :]
    av    = par.get('alpha_v', 0.0)
    if av > 0 and vs0 is None:
        raise ValueError('the Vs pull alpha_v needs the start column')
    a_v   = np.full(nl, av) if av > 0 else np.zeros(nl)
    m_v0  = np.log(vs0) if av > 0 else np.zeros(nl)
    alpha = np.array([np.r_[a_v, np.full(nl, par['alpha_k'] if c['has_p'] else par['alpha_k_nop'])] for c in cells])
    m_k0  = np.tile(np.r_[m_v0, np.full(nl, np.log(par['kappa0']))], (nc, 1))
    lap   = (np.array(rows, int), np.array(cols, int), np.array(vals, float))
    dlat  = np.bincount(lap[1], weights=lap[2] ** 2, minlength=nc)
    return dict(lap=lap, Kv=Kv, Rv=Kv.T @ Kv, s=s, alpha=alpha, m_k0=m_k0, dlat=dlat, nb=nb,
                n_iso=int(sum(1 for q in nb if not q)))


def tied_operators(ops, nl):
    '''
    the regularization of the fixed-Vp mode (vpfix=): the unknowns are
    ln Vs alone, so the lateral and vertical smoothing act on the Vs
    field only and there is no Vp/Vs pull; the pull of ln Vs toward the
    start column (alphav=, the Vs half of alpha and m_k0, zero without
    it) is kept.
    '''
    Kv = ops['Kv'][:nl - 2, :nl]
    return dict(ops, Kv=Kv, Rv=Kv.T @ Kv, s=ops['s'][:nl], alpha=ops['alpha'][:, :nl], m_k0=ops['m_k0'][:, :nl])


def tie_rows(J, nl):
    '''the derivative along the fixed-Vp direction: ln Vs up, ln(Vp/Vs) down by the same'''
    return J[..., :nl] - J[..., nl:]


def lap_mv(lap, X, nc):
    '''the Laplacian over the cells applied to X (nc, nu)'''
    r, c, v = lap
    out = np.zeros((nc,) + X.shape[1:])
    np.add.at(out, r, v[:, None] * X[c])
    return out


def lap_rmv(lap, Y, nc):
    '''its transpose applied to Y'''
    r, c, v = lap
    out = np.zeros((nc,) + Y.shape[1:])
    np.add.at(out, c, v[:, None] * Y[r])
    return out


def rough(X, ops, nc):
    '''|L_lat x|^2 and |L_ver x|^2 of the stacked model X (nc, nu)'''
    L = lap_mv(ops['lap'], X * ops['s'], nc)
    V = X @ ops['Kv'].T
    return float((L * L).sum()), float((V * V).sum())


class Normal:
    '''
    the normal matrix A + U^T U of one Gauss-Newton step, never formed:
    A is the cell blocks of J^T J, the lateral and vertical smoothing,
    the Vp/Vs pull and a Levenberg-Marquardt diagonal; U the array rows.
    '''

    def __init__(self, B, ops, bl, bv, U, lam=0.0, dA=None):
        self.B, self.ops, self.bl, self.bv, self.U = B, ops, bl, bv, U
        self.nc, self.nu = B.shape[0], B.shape[1]
        self.lamd = None if lam == 0.0 else lam * dA

    def diag(self):
        '''the diagonal of A (without U^T U)'''
        o = self.ops
        d = (np.einsum('cii->ci', self.B) + self.bv * np.diag(o['Rv'])[None, :] + o['alpha']
             + self.bl * o['dlat'][:, None] * (o['s'] ** 2)[None, :])
        return d if self.lamd is None else d + self.lamd

    def mv(self, x):
        o = self.ops
        X = x.reshape(self.nc, self.nu)
        Y = np.einsum('cij,cj->ci', self.B, X) + self.bv * (X @ o['Rv']) + o['alpha'] * X
        if self.bl != 0.0:
            Y += self.bl * o['s'] * lap_rmv(o['lap'], lap_mv(o['lap'], X * o['s'], self.nc), self.nc)
        if self.lamd is not None:
            Y += self.lamd * X
        y = Y.ravel()
        if self.U is not None:
            y = y + self.U.T @ (self.U @ x)
        return y

    def blocks(self):
        '''the cell blocks of A + U^T U'''
        o   = self.ops
        out = self.B + self.bv * o['Rv'][None] + np.einsum('ci,ij->cij', o['alpha'], np.eye(self.nu))
        out = out + np.einsum('c,ij->cij', self.bl * o['dlat'], np.diag(o['s'] ** 2))
        if self.lamd is not None:
            out = out + np.einsum('ci,ij->cij', self.lamd, np.eye(self.nu))
        if self.U is not None:
            Uc  = self.U.reshape(self.U.shape[0], self.nc, self.nu)
            out = out + np.einsum('acj,ack->cjk', Uc, Uc)
        return out


def pcg(A, b, par, maxit=None):
    '''
    (A + U^T U) x = b by conjugate gradients with the inverse cell blocks
    as the preconditioner (each floored by pc_floor times its largest
    diagonal), from zero, until the residual is below cg_tol times |b|.

    Returns:
        (array, int, int): x, iterations, 0 when converged
    '''
    nu  = A.nu
    bl  = A.blocks()
    fl  = par['pc_floor'] * np.einsum('cii->ci', bl).max(axis=1)
    inv = np.linalg.inv(bl + fl[:, None, None] * np.eye(nu))
    psolve = lambda r: np.einsum('cij,cj->ci', inv, r.reshape(-1, nu)).ravel()
    maxit = par['cg_maxit'] if maxit is None else maxit
    x   = np.zeros_like(b)
    tol = par['cg_tol'] * np.linalg.norm(b)
    if np.linalg.norm(b) == 0:
        return b.copy(), 0, 0
    r   = b.copy()
    p   = None
    rho_prev = None
    for it in range(maxit):
        if np.linalg.norm(r) < tol:
            return x, it, 0
        z   = psolve(r)
        rho = r @ z
        p   = z.copy() if it == 0 else z + (rho / rho_prev) * p
        q   = A.mv(p)
        a   = rho / (p @ q)
        x  += a * p
        r  -= a * q
        rho_prev = rho
    return x, maxit, maxit


## ---------------------------------------------------------------- the array rows

def array_resid(aps, adata, par, Jas=None):
    '''
    the array-scale rows: the prediction the mean over the cells of the
    cells' predictions (a cell without one left out; a row with fewer
    than half the cells predicting it is missing), its weighted log
    residual and, with the cells' log derivatives Jas, the dense rows U
    (na x nc nu).
    '''
    na = 0 if adata is None else len(adata['f'])
    if na == 0:
        return np.zeros(0), np.zeros(0, bool), np.zeros(0), None
    A   = np.array(aps)
    okc = np.isfinite(A)
    nc  = A.shape[0]
    cnt = okc.sum(0)
    P   = np.where(cnt > 0, np.where(okc, A, 0.0).sum(0) / np.maximum(cnt, 1), np.nan)
    ok  = cnt >= 0.5 * nc
    r   = np.where(ok, (np.log(adata['val']) - np.log(np.where(ok, P, 1.0))) / adata['sig'], par['miss_sig'])
    if Jas is None:
        return r, ok, P, None
    nu  = Jas[0].shape[1]
    U   = np.zeros((na, nc * nu))
    for c in range(nc):
        w = np.where(okc[c], A[c] / np.where(ok, P, 1.0) / np.maximum(cnt, 1), 0.0) / adata['sig']
        U[:, c * nu:(c + 1) * nu] = (w * ok)[:, None] * Jas[c]
    return r, ok, P, U


def assemble(res, adata, par):
    '''the cells' residuals and Jacobian blocks in cell order, with the array rows'''
    res  = sorted(res, key=lambda t: t[0])
    r    = np.concatenate([t[1] for t in res])
    ok   = np.concatenate([t[2] for t in res])
    pred = np.concatenate([t[3] for t in res])
    Jb   = [t[4] for t in res]
    mask = [t[5] for t in res]
    ra, oka, Pa, U = array_resid([t[6] for t in res], adata, par, [t[7] for t in res])
    return np.r_[r, ra], np.r_[ok, oka], np.r_[pred, Pa], Jb, U, mask


## ---------------------------------------------------------------- gauss-newton

def gauss_newton(cells, ops, par, m0, bl, bv, pool, lnvp=None):
    '''
    Gauss-Newton on every cell at once with the lateral and vertical
    smoothing and the Vp/Vs pull; the step projected off active bounds,
    capped, halved, and retried with Levenberg-Marquardt damping. With
    lnvp (nc, nl: ln Vp [km/s], vpfix=) Vp is held fixed: the unknowns
    are ln Vs alone, ln(Vp/Vs) = ln Vp - ln Vs, the Jacobian taken along
    that direction, the smoothing on ln Vs alone and no Vp/Vs pull, the
    bounds per cell and layer ln Vp - ln kmax to ln Vp - ln kfloor
    within ln vmin to ln vmax; the start clipped into them.

    Args:
        cells (list) : build_cells output
        ops   (dict) : operators output
        par   (dict) : the constants
        m0    (array): the start (nc, 2 nl)
        bl, bv (float): the lateral and vertical weights
        pool  (Pool) : the workers
        lnvp  (array): ln Vp [km/s] per cell and layer, or None

    Returns:
        dict: m, rms, per (rms per type), nd, n_data, pred, r, ok, Jb (the
              cell blocks), U (the array rows), masks, rough_lat,
              rough_ver, hist, rms_hist, fail_hist, n_iter, beta_lat,
              beta_ver; with lnvp, Jb, U and ops are those of ln Vs
    '''
    nc = len(cells)
    nl = len(cells[0]['th'])
    nf = 2 * nl
    m0 = np.asarray(m0, float).reshape(nc, nf)
    if lnvp is None:
        nu   = nf
        lo   = np.tile(np.r_[np.full(nl, np.log(par['vmin'])), np.full(nl, np.log(par['kmin']))], (nc, 1)).ravel()
        hi   = np.tile(np.r_[np.full(nl, np.log(par['vmax'])), np.full(nl, np.log(par['kmax']))], (nc, 1)).ravel()
        full = lambda y: y
        red  = lambda J: J
        x0   = m0
    else:
        nu   = nl
        ops  = tied_operators(ops, nl)
        lo   = np.maximum(np.log(par['vmin']), lnvp - np.log(par['kmax'])).ravel()
        hi   = np.minimum(np.log(par['vmax']), lnvp - np.log(par['k_floor'])).ravel()
        if (lo > hi).any():
            fail('vpfix=: kfloor= and kmax= leave no Vs in %d cell layers' % int((lo > hi).sum()))
        full = lambda y: np.c_[y, lnvp - y]
        red  = lambda J: tie_rows(J, nl)
        x0   = np.clip(m0[:, :nl].ravel(), lo, hi).reshape(nc, nl)
    adata = _G.get('adata')
    na = 0 if adata is None else len(adata['f'])
    bl_eff = bl if nc > 1 else 0.0

    def total(m, r):
        rl, rv = rough(m, ops, nc)
        return float((r ** 2).sum() + bl_eff * rl + bv * rv + ((m - ops['m_k0']) ** 2 * ops['alpha']).sum())

    def resid_all(m, masks):
        res = sorted(pool.map(_job_resid, [(c, m[c], masks[c]) for c in range(nc)]), key=lambda t: t[0])
        ra, oka, Pa, _ = array_resid([t[4] for t in res], adata, par)
        return (np.r_[np.concatenate([t[1] for t in res]), ra], np.r_[np.concatenate([t[2] for t in res]), oka],
                np.r_[np.concatenate([t[3] for t in res]), Pa])

    def rms_of(r, masks):
        n_in = sum(int(k.sum()) for k in masks) + na
        return float(np.sqrt((r ** 2).sum() / max(n_in, 1)))

    def normal(Jb, U, m):
        B = np.array([J.T @ J for J in Jb])
        return Normal(B, ops, bl_eff, bv, U)

    def reduce(Jb, U):
        '''the cell blocks and array rows on the unknowns'''
        if lnvp is None:
            return Jb, U
        Uy = None if U is None else red(U.reshape(U.shape[0], nc, nf)).reshape(U.shape[0], nc * nl)
        return [red(J) for J in Jb], Uy

    def gradient(Jb, U, r, m):
        nrc = sum(len(J) for J in Jb)
        g, i0 = np.zeros((nc, nu)), 0
        for c, J in enumerate(Jb):
            g[c] = J.T @ r[i0:i0 + len(J)]
            i0  += len(J)
        g = g.ravel()
        if U is not None:
            g = g + U.T @ r[nrc:]
        X = m
        L = lap_rmv(ops['lap'], lap_mv(ops['lap'], X * ops['s'], nc), nc) * ops['s']
        return g - bl_eff * L.ravel() - bv * (X @ ops['Rv']).ravel() - (ops['alpha'] * (X - ops['m_k0'])).ravel()

    masks = [None] * nc
    m = x0.copy()
    m[:, :nl] = floor_half(m[:, :nl], par['half_floor'])
    r, ok, pred = resid_all(full(m), masks)
    masks = [np.ones(len(c['data']['f']), bool) for c in cells]
    cost = total(m, r)
    hist, rms_hist, fail_hist = [cost], [rms_of(r, masks)], []
    n_it, Jb, U = 0, None, None
    for it in range(par['niter']):
        mf  = full(m)
        res = pool.map(_job_jac, [(c, mf[c], None) for c in range(nc)])
        r, ok, pred, Jb, U, masks = assemble(res, adata, par)
        Jb, U  = reduce(Jb, U)
        cost   = total(m, r)
        n_fail = int(sum(int((~k).sum()) for k in masks))
        fail_hist.append(n_fail)
        x  = m.ravel()
        A  = normal(Jb, U, m)
        g  = gradient(Jb, U, r, m)
        dA = A.diag()
        ## the step, projected off active bounds and capped; on failure the same with damping, x10 per retry
        lam, accepted, n_lm, ncg = 0.0, False, 0, 0
        for lm in range(par['n_lm'] + 1):
            Al = A if lam == 0.0 else Normal(A.B, ops, bl_eff, bv, U, lam, dA)
            dm, ncg, info = pcg(Al, g, par)
            if info and par['verbose']:
                say('  cg: not converged after %d iterations' % ncg)
            act = ((x <= lo + 1e-9) & (dm < 0)) | ((x >= hi - 1e-9) & (dm > 0))
            dm[act] = 0.0
            dm = dm * min(1.0, par['step_cap'] / max(np.abs(dm).max(), 1e-12))
            step = 1.0
            for _ in range(par['n_half']):
                xt = np.clip(x + step * dm, lo, hi)
                mt = xt.reshape(nc, nu)
                mt[:, :nl] = floor_half(mt[:, :nl], par['half_floor'])
                rt, okt, pt = resid_all(full(mt), masks)
                ct = total(mt, rt)
                if ct < cost:
                    m, r, ok, pred, cost = mt, rt, okt, pt, ct
                    hist.append(cost)
                    accepted = True
                    break
                step *= 0.5
            if accepted:
                break
            lam  = 1e-2 if lam == 0.0 else 10.0 * lam
            n_lm = lm + 1
        n_it = it + 1
        rms_hist.append(rms_of(r, masks))
        big = np.abs(step * dm).max()
        if par['verbose']:
            say('    iter %2d: cost %.1f, rms %.4f, step %.3g, max |dm| %.3f, cg %d, lm retries %d, at bounds %d, '
                'data out of play %d%s' % (it + 1, cost, rms_hist[-1], step, big, ncg, n_lm, int(act.sum()), n_fail,
                                           '' if accepted else ' (no decrease)'))
        if not accepted or big < par['tol_step']:
            break
        if par['tol_cost'] > 0 and len(hist) >= 2 and (hist[-2] - hist[-1]) < par['tol_cost'] * hist[-2] \
                and big < 0.5 * par['step_cap']:
            break
        if par['tol_rms'] > 0 and abs(rms_hist[-2] - rms_hist[-1]) < par['tol_rms'] * rms_hist[-2]:
            break
    ## the Jacobian at the solution (final_jac False keeps the last iteration's, one step stale)
    if par['final_jac'] or Jb is None:
        mf  = full(m)
        res = pool.map(_job_jac, [(c, mf[c], None) for c in range(nc)])
        r, ok, pred, Jb, U, masks = assemble(res, adata, par)
        Jb, U = reduce(Jb, U)
    rms    = rms_of(r, masks)
    inplay = np.r_[np.concatenate(masks), np.ones(na, bool)]
    typ    = np.r_[np.concatenate([c['data']['typ'] for c in cells]), (adata['typ'] + 100 if na else np.zeros(0, int))]
    names  = {i: TYPES[i] for i in range(len(TYPES))}
    names.update({i + 100: TYPES[i] + '_array' for i in range(len(TYPES))})
    per    = {names[t]: float(np.sqrt((r[(typ == t) & inplay] ** 2).mean())) for t in np.unique(typ) if ((typ == t) & inplay).any()}
    rl, rv = rough(m, ops, nc)
    return dict(m=full(m), rms=rms, per=per, nd=int(inplay.sum()), n_data=len(r), pred=pred, r=r, ok=ok, Jb=Jb, U=U,
                masks=masks, rough_lat=float(np.sqrt(rl)) if nc > 1 else 0.0, rough_ver=float(np.sqrt(rv)),
                hist=hist, rms_hist=rms_hist, fail_hist=fail_hist, n_iter=n_it, beta_lat=bl, beta_ver=bv,
                ops=ops, tied=lnvp is not None)


## ---------------------------------------------------------------- ladder

def lcurve_corner(rough_, rms):
    '''the corner: the point farthest from the chord in (log rough, log rms), both scaled to [0, 1]'''
    x  = np.log(np.maximum(rough_, 1e-6))
    y  = np.log(np.maximum(rms, 1e-6))
    x  = (x - x.min()) / max(np.ptp(x), 1e-9)
    y  = (y - y.min()) / max(np.ptp(y), 1e-9)
    p0, p1 = np.array([x[0], y[0]]), np.array([x[-1], y[-1]])
    d  = np.abs((p1[0] - p0[0]) * (y - p0[1]) - (p1[1] - p0[1]) * (x - p0[0])) / max(np.linalg.norm(p1 - p0), 1e-9)
    return int(np.argmax(d))


def pick_rung(betas, rms, rough_, par, keep=None):
    '''
    the discrepancy pick on one scan: the smoothest rung within disc_tol
    of the best rms. A pick at an end of the ladder is refused: the
    incoming weight is kept under flat_fallback keep, else the L-curve
    corner is used, and a corner at an end is not selected.

    Returns:
        (int, str, bool, bool): index, note, selected, saturated
    '''
    rms, rough_, bet = np.asarray(rms), np.asarray(rough_), np.asarray(betas, float)
    ic    = lcurve_corner(rough_, rms) if len(rms) > 2 else int(np.argmin(rms))
    ok    = np.flatnonzero(rms <= par['disc_tol'] * rms.min())
    idisc = int(ok[np.argmax(bet[ok])]) if len(ok) else ic
    ends  = (int(np.argmin(bet)), int(np.argmax(bet)))
    pick, note, selected, sat = idisc, 'discrepancy', True, False
    if len(rms) > 2 and pick in ends:
        sat   = True
        where = 'rough end' if pick == ends[0] else 'smooth end'
        if par['flat_fallback'] == 'keep' and keep is not None:
            pick = keep
            note = ('discrepancy saturated at the %s of the ladder (rms %.3f to %.3f), the incoming weight kept'
                    % (where, rms.min(), rms.max()))
        else:
            pick = ic
            note = 'discrepancy saturated at the %s of the ladder, the corner used' % where
            if pick in ends:
                note += '; the corner also at an end: NOT SELECTED, extend the ladder'
                selected = False
    return pick, note, selected, sat


def ladder(cells, ops, par, m0, pool, ckpt=None):
    '''
    the two smoothing weights on the ladder. 'alt': the diagonal scanned
    and picked, then the lateral weight at the picked vertical, then the
    vertical at the picked lateral; 'grid': every pair, the smoothest
    product within the bar. A single column scans the vertical alone.

    Returns:
        dict: runs {(bl, bv): run}, pick, picks [(scan, bl, bv, note,
              selected)], companion, selected
    '''
    betas  = list(par['betas'])
    single = len(cells) == 1
    runs, picks, state = {}, [], dict(m=None)
    t_start = time.time()

    def run_set(pairs):
        for bl, bv in [p for p in pairs if p not in runs]:
            ms = state['m'] if (par['warm_start'] and state['m'] is not None) else m0
            t0 = time.time()
            q  = gauss_newton(cells, ops, par, ms, bl, bv, pool)
            runs[(bl, bv)] = q
            state['m'] = q['m']
            if ckpt:
                write_rung(ckpt, q)
            if par['verbose']:
                say('  rung beta_lat %-6g beta_ver %-6g: rms %.3f, rough lat %.3f ver %.3f, %d iterations, %.0f s%s; '
                    'rms per iteration %s; data out of play per iteration %s'
                    % (bl, bv, q['rms'], q['rough_lat'], q['rough_ver'], q['n_iter'], time.time() - t0,
                       ' (warm)' if ms is not m0 else '', ' '.join('%.4f' % v for v in q['rms_hist']),
                       ' '.join('%d' % v for v in q['fail_hist'])))

    def scan(pairs, which, label, keep=None, start_from=None):
        if start_from is not None and start_from in runs:
            state['m'] = runs[start_from]['m']
        run_set(pairs[::-1] if par['scan_desc'] else pairs)
        rms = [runs[p]['rms'] for p in pairs]
        rgh = [runs[p]['rough_ver'] if which == 'ver' else (runs[p]['rough_lat'] if which == 'lat'
               else np.hypot(runs[p]['rough_lat'], runs[p]['rough_ver'])) for p in pairs]
        i, note, sel, _ = pick_rung([p[0] if which == 'lat' else p[1] for p in pairs], rms, rgh, par,
                                    keep=(pairs.index(keep) if keep in pairs else None))
        picks.append((label, pairs[i][0], pairs[i][1], note, sel))
        if par['verbose']:
            say('  pick on the %s scan: beta_lat %g beta_ver %g (rms %.3f; ladder rms %.3f to %.3f): %s'
                % (label, pairs[i][0], pairs[i][1], rms[i], min(rms), max(rms), note))
        return pairs[i], sel

    if single:
        (bl, bv), sel = scan([(0.0, b) for b in betas], 'ver', 'vertical (single column)')
    elif par['ladder_mode'] == 'grid':
        pairs = [(a, b) for a in betas for b in betas]
        run_set(pairs)
        rms  = np.array([runs[p]['rms'] for p in pairs])
        prod = np.array([p[0] * p[1] for p in pairs])
        ok   = np.flatnonzero(rms <= par['disc_tol'] * rms.min())
        i    = int(ok[np.argmax(prod[ok])])
        sel  = not (pairs[i][0] in (betas[0], betas[-1]) or pairs[i][1] in (betas[0], betas[-1]))
        note = 'discrepancy on the 2D grid' + ('' if sel else ': at the edge of the ladder, NOT SELECTED')
        picks.append(('grid', pairs[i][0], pairs[i][1], note, sel))
        bl, bv = pairs[i]
        if par['verbose']:
            say('  pick on the grid: beta_lat %g beta_ver %g: %s' % (bl, bv, note))
    else:
        (b1, _), sel1 = scan([(b, b) for b in betas], 'both', 'diagonal')
        (bl, _), sel2 = scan([(b, b1) for b in betas], 'lat', 'lateral at beta_ver %g' % b1,
                             keep=(b1, b1), start_from=(b1, b1))
        elapsed  = time.time() - t_start
        per_rung = elapsed / max(len(runs), 1)
        if par['budget_s'] > 0 and elapsed + (len(betas) + 1) * per_rung > par['budget_s']:
            bv, sel3 = b1, True
            note = ('vertical scan skipped: %.0f s used, %d rungs at %.0f s each would exceed the budget %.0f s; '
                    'the diagonal pick beta_ver %g stands' % (elapsed, len(betas), per_rung, par['budget_s'], b1))
            picks.append(('vertical at beta_lat %g' % bl, bl, bv, note, True))
            if par['verbose']:
                say('  ' + note)
        else:
            (_, bv), sel3 = scan([(bl, b) for b in betas], 'ver', 'vertical at beta_lat %g' % bl,
                                 keep=(bl, b1), start_from=(bl, b1))
        sel = sel2 and sel3
    comp = (bl / par['companion_div'] if not single else 0.0, bv / par['companion_div'])
    if not par['warm_start']:
        run_set([comp])
    if par['verbose']:
        say('  final pick beta_lat %g beta_ver %g (%s); companion beta_lat %g beta_ver %g'
            % (bl, bv, 'selected' if sel else 'NOT SELECTED', comp[0], comp[1]))
    return dict(runs=runs, pick=(bl, bv), picks=picks, companion=comp, selected=sel)


## ---------------------------------------------------------------- posterior and sensitivity

def posterior(run, ops, par, n_probe):
    '''
    the posterior standard deviation per unknown [ln units] from the
    normal matrix: block-Jacobi (the diagonal of each cell block's
    inverse; inf for a singular block) and, with n_probe > 0, Hutchinson
    (Rademacher probes through the conjugate gradients).

    Returns:
        dict: sd_bj, sd_hut (nan when not run), each (nc, nu)
    '''
    B  = np.array([J.T @ J for J in run['Jb']])
    nc, nu = B.shape[0], B.shape[1]
    A  = Normal(B, ops, run['beta_lat'] if nc > 1 else 0.0, run['beta_ver'], run['U'])
    d  = np.zeros((nc, nu))
    ns = 0
    for c, blk in enumerate(A.blocks()):
        try:
            d[c] = np.diag(np.linalg.inv(blk))
        except np.linalg.LinAlgError:
            d[c] = np.inf
            ns  += 1
    if ns and par['verbose']:
        say('  posterior: %d singular cell blocks, unbounded there' % ns)
    out = dict(sd_bj=np.sqrt(np.maximum(d, 0.0)), sd_hut=np.full((nc, nu), np.nan))
    if n_probe > 0:
        rng = np.random.default_rng(par['seed'])
        Z   = rng.choice([-1.0, 1.0], size=(nc * nu, n_probe))
        Y   = np.column_stack([pcg(A, Z[:, k], par, maxit=par['hut_maxit'])[0] for k in range(n_probe)])
        out['sd_hut'] = np.sqrt(np.maximum((Z * Y).mean(1), 0.0)).reshape(nc, nu)
    return out


def sensitivity(run):
    '''the column norm of the weighted Jacobian per unknown (nc, nu), the array rows included'''
    s = np.array([(J * J).sum(0) for J in run['Jb']])
    if run['U'] is not None:
        s = s + (run['U'] ** 2).sum(0).reshape(s.shape)
    return np.sqrt(s)


def tied_pad(run, a):
    '''a per-unknown array (nc, nu), its Vp/Vs half NaN under vpfix=, where it has no unknown of its own'''
    return np.c_[a, np.full_like(a, np.nan)] if run['tied'] else a


def hvsr_gate(cells, pred):
    '''
    the predicted against the measured H/V peak per cell, as lines for
    stderr; an empty comparison says so and is not a pass.
    '''
    obs, prd, sig, i0 = [], [], [], 0
    for c in cells:
        d = c['data']
        for j in np.flatnonzero(d['typ'] == 2):
            obs.append(d['val'][j])
            prd.append(pred[i0 + j])
            sig.append(d['sig'][j])
        i0 += len(d['f'])
    obs, prd, sig = np.array(obs), np.array(prd), np.array(sig)
    if len(obs) == 0:
        return 'hvsr gate: no H/V rows (an empty comparison, not a pass)'
    ok = np.isfinite(prd)
    if ok.sum() == 0:
        return 'hvsr gate: %d H/V rows and no prediction (not a pass)' % len(obs)
    r  = prd[ok] / obs[ok]
    z  = np.abs(np.log(r)) / sig[ok]
    cc = np.corrcoef(np.log(obs[ok]), np.log(prd[ok]))[0, 1] if ok.sum() > 2 else np.nan
    return ('hvsr gate: %d cells compared (%d without a prediction); predicted over measured peak median %.3f, iqr %.3f; '
            'within one sigma %.0f per cent, two sigma %.0f per cent; log-log correlation %.2f'
            % (ok.sum(), (~ok).sum(), np.median(r), np.percentile(r, 75) - np.percentile(r, 25),
               100 * (z <= 1).mean(), 100 * (z <= 2).mean(), cc))


## ---------------------------------------------------------------- the driver

def task_cpus():
    '''the cpus the task was given: GB_CPUS (the engine's, issue #435), else OMP_NUM_THREADS, else those the process may use'''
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


def powerlaw_start(data, th, par):
    '''
    the start column of a single column (D4): ln Vs linear in ln depth
    through the points of the fundamental Rayleigh phase rows, a phase
    velocity c at f giving Vs = c / start_vr at the depth start_frac c / f,
    taken at each layer's mid-depth and start_zhalf below the half
    space's top, within vmin and vmax.

    Args:
        data (dict) : the column's rows
        th   (array): [km] its layers, the half space last
        par  (dict) : the constants

    Returns:
        array: Vs [km/s] per layer, the half space last
    '''
    k = (data['typ'] == 0) & (data['mode'] == 0)
    if k.sum() < 3:
        fail(f'startrule=powerlaw needs three fundamental phase rows; the column has {int(k.sum())}')
    c    = 1e-3 * data['val'][k]                                      # [km/s]
    b, a = np.polyfit(np.log(par['start_frac'] * c / data['f'][k]), np.log(c / par['start_vr']), 1)
    zt   = layer_tops(th)
    zm   = np.r_[0.5 * (zt[:-1] + zt[1:]), zt[-1] + par['start_zhalf']]
    return np.clip(np.exp(a + b * np.log(zm)), par['vmin'], par['vmax'])


def start_model(cells, vs0, par):
    '''every cell at the start column and Vp/Vs kappa0, (nc, 2 nl)'''
    nl = len(cells[0]['th'])
    return np.tile(np.r_[np.log(vs0), np.full(nl, np.log(par['kappa0']))], (len(cells), 1))


def invert(data, cells, par, vs0, nproc=1, fixed=None, ckpt=None, companion=False, m_init=None, lnvp=None,
           diag=True):
    '''
    the inversion: the operators, the ladder (or one fixed pair), the
    companion, and with diag the block-Jacobi posterior and the
    sensitivity.

    Args:
        data  (dict) : the table
        cells (list) : build_cells output
        par   (dict) : the constants
        vs0   (array): the start column [km/s]
        nproc (int)  : worker processes
        fixed (tuple): (beta_lat, beta_ver) in place of the ladder
        ckpt  (str)  : a directory for the rung models, or None
        companion (bool): also the run at the pick over companion_div
        m_init (array): a model (nc, 2 nl) to start from in place of the
                        start column (init=), or None
        lnvp  (array): ln Vp [km/s] (nc, nl) held fixed (vpfix=, with
                       fixed weights), or None
        diag  (bool) : also the block-Jacobi posterior and the
                       sensitivity; run() makes them when first read

    Returns:
        dict: run, lad, comp (or None), post, sens (each None without
        diag), m0, ops, cells, adata
    '''
    nl     = len(cells[0]['th'])
    if len(vs0) != nl:
        fail(f'the start column has {len(vs0)} layers; the parametrization has {nl}')
    ops    = operators(cells, par, vs0)
    m0     = start_model(cells, vs0, par) if m_init is None else np.asarray(m_init, float)
    single = len(cells) == 1 and cells[0]['id'] == -1
    adata  = None if single else select(data, data['cell'] == -1)
    na     = 0 if adata is None else len(adata['f'])
    if par['verbose']:
        nd = sum(len(c['data']['f']) for c in cells)
        say('volume: %d cells, %d layers, %d unknowns, %d rows in the cells and %d array rows (%s), %d isolated cells'
            % (len(cells), nl, len(cells) * 2 * nl, nd, na,
               ', '.join('%s %d' % (TYPES[t], (adata['typ'] == t).sum()) for t in np.unique(adata['typ'])) if na else 'none',
               ops['n_iso']))
    g    = dict(cells=cells, par=par, adata=adata)
    pool = Pool(g, nproc)
    try:
        if fixed is not None:
            run, lad = gauss_newton(cells, ops, par, m0, fixed[0], fixed[1], pool, lnvp), None
        else:
            lad = ladder(cells, ops, par, m0, pool, ckpt)
            run = lad['runs'][lad['pick']]
            if par['n_polish'] > 0:
                ## the pick iterated at its weights until the cost stops falling (D6)
                pick = run
                run  = gauss_newton(cells, ops, dict(par, niter=par['n_polish'], tol_cost=0.0), pick['m'],
                                    pick['beta_lat'], pick['beta_ver'], pool)
                run['polished'] = pick
                if par['verbose']:
                    say('polish of the pick %g/%g: %d iterations, cost %.1f to %.1f, rms %.4f to %.4f'
                        % (run['beta_lat'], run['beta_ver'], run['n_iter'], pick['hist'][-1], run['hist'][-1],
                           pick['rms'], run['rms']))
        comp = None
        if companion and lad is not None:
            cb = lad['companion']
            if cb in lad['runs'] and not par['warm_start']:
                comp = lad['runs'][cb]
            else:
                ## from the pick, so that it is the pick's rough end and not another path
                comp = gauss_newton(cells, ops, par, run['m'], cb[0], cb[1], pool)
            if par['verbose']:
                say('companion beta_lat %g beta_ver %g: rms %.3f (%s)' % (cb[0], cb[1], comp['rms'],
                    ', '.join('%s %.2f' % kv for kv in comp['per'].items())))
    finally:
        pool.close()
    post = {k: tied_pad(run, v) for k, v in posterior(run, run['ops'], par, 0).items()} if diag else None
    sens = tied_pad(run, sensitivity(run)) if diag else None
    return dict(run=run, lad=lad, comp=comp, post=post, sens=sens, m0=m0, ops=run['ops'], cells=cells, adata=adata)


def read_init(init, initk, cells, clist):
    """
    the model init= names, (nc, 2 nl) of ln Vs and ln(Vp/Vs): a rung of
    ckpt= (n1 = 2 nl, n2 = the cells, in their order), or a Vs cube of a
    run (layer, x, y; m/s) with its Vp/Vs cube initk=; each a path or a
    store.
    """
    nc, nl = len(cells), len(cells[0]['th'])
    f = store.as_store(init)
    n = [ax.n for ax in f.axes]
    while len(n) > 1 and n[-1] == 1:
        n.pop()
    if len(n) <= 2 and n[0] == 2 * nl:
        ncf = n[1] if len(n) == 2 else 1
        if ncf != nc:
            fail(f'init= holds {ncf} cells; this table and cells= give {nc}')
        return np.asarray(f.array, '=f8').reshape(nc, 2 * nl)
    if n[0] != nl:
        fail(f'init= is neither a rung of {2 * nl} unknowns per cell nor a Vs cube of {nl} layers (n1 = {n[0]})')
    if initk is None:
        fail('init= is a Vs cube: initk= must name its Vp/Vs cube')
    g = store.as_store(initk)
    if [ax.n for ax in g.axes] != [ax.n for ax in f.axes]:
        fail('initk= must have the axes of init=')

    def at_cells(h):
        a = np.asarray(h.array, '=f8').reshape(-1, nl)
        if clist is None:
            if len(a) != 1:
                fail(f'init= holds {len(a)} columns; without cells= it must hold one')
            return a
        nx = h.axes[1].n if len(h.axes) > 1 else 1
        return np.array([a[c['iy'] * nx + c['ix']] for c in cells])
    vs, kap = at_cells(f), at_cells(g)
    if not (np.all(vs > 0) and np.all(kap > 0)):
        fail('init= and initk= must be positive in every cell')
    return np.c_[np.log(1e-3 * vs), np.log(kap)]


def read_vpfix(vpfix, cells, clist):
    """vpfix=, a path or a store: Vp [m/s] per layer at every cell (a cube of init='s layout), as ln Vp [km/s] (nc, nl)"""
    nl = len(cells[0]['th'])
    f  = store.as_store(vpfix)
    if f.axes[0].n != nl:
        fail(f'vpfix= must hold {nl} layers on axis 1, not {f.axes[0].n}')
    a  = np.asarray(f.array, '=f8').reshape(-1, nl)
    if clist is None:
        if len(a) != 1:
            fail(f'vpfix= holds {len(a)} columns; without cells= it must hold one')
    else:
        nx = f.axes[1].n if len(f.axes) > 1 else 1
        a  = np.array([a[c['iy'] * nx + c['ix']] for c in cells])
    if not (np.isfinite(a).all() and (a > 0).all()):
        fail('vpfix= must be finite and positive in every layer of every cell')
    return np.log(1e-3 * a)


def layer_at_elev(cells, z_m):
    """the layer holding elevation z_m [m] in every cell, -1 where the cell's surface lies below it"""
    out = np.full(len(cells), -1, int)
    for i, c in enumerate(cells):
        dep = c['z'] - 1e-3 * z_m                       # [km] depth below the cell's surface
        if dep >= 0:
            out[i] = int(np.searchsorted(layer_tops(c['th']), dep, side='right') - 1)
    return out


def read_funcs(path, ncl):
    """
    funcs= : n1 = 4 (functional, cell, elevation m, side), n2 = rows; cell
    the row of cells=, side +1 for the set averaged and -1 for the set
    subtracted; a path or a store. Returns {functional: {elevation: (plus
    cells, minus cells)}}.
    """
    f = store.as_store(path)
    if f.axes[0].n != 4:
        fail(f'funcs= must have n1 = 4 (functional, cell, elevation, side); it has {f.axes[0].n}')
    tab = np.asarray(f.array, '=f8').reshape(-1, 4)
    out = {}
    for i, (k, c, z, s) in enumerate(tab):
        if k < 0 or k != int(k) or c != int(c) or not (0 <= c < ncl) or s not in (1.0, -1.0) or not np.isfinite(z):
            fail(f'funcs= row {i}: functional {k:g}, cell {c:g}, elevation {z:g}, side {s:g}: the functional a whole '
                 f'number from 0, the cell a row of cells= (0 to {ncl - 1}), the side +1 or -1')
        pm = out.setdefault(int(k), {}).setdefault(float(z), (set(), set()))
        pm[0 if s > 0 else 1].add(int(c))
    return out


def func_weights(funcs, cells):
    """
    the weight vector of each functional on the stacked unknowns (cell,
    then ln Vs, then ln Vp/Vs): at each elevation the mean ln Vs of the
    plus cells holding it less that of the minus cells, in the layer
    holding it; the functional the mean over its elevations, None (void)
    where an elevation has no cell on a side.
    """
    nc, nl = len(cells), len(cells[0]['th'])
    nu  = 2 * nl
    pos = {c['id']: i for i, c in enumerate(cells)}
    out = []
    for k in range(max(funcs) + 1 if funcs else 0):
        if k not in funcs:
            out.append((None, 0))
            continue
        ws = []
        for z, (plus, minus) in sorted(funcs[k].items()):
            lay = layer_at_elev(cells, z)
            ip  = np.array([pos[c] for c in plus if c in pos and lay[pos[c]] >= 0], int)
            im  = np.array([pos[c] for c in minus if c in pos and lay[pos[c]] >= 0], int)
            if len(ip) == 0 or len(im) == 0:
                ws = None
                break
            w = np.zeros(nc * nu)
            w[ip * nu + lay[ip]] += 1.0 / len(ip)
            w[im * nu + lay[im]] -= 1.0 / len(im)
            ws.append(w)
        out.append((None, len(funcs[k])) if ws is None else (np.mean(ws, axis=0), len(ws)))
    return out


_F = {}


def _func_solve(k):
    """one solve A x = w_k by the conjugate gradients: x, iterations, relative residual"""
    A, w, par = _F['A'], _F['W'][k], _F['par']
    x, it, info = pcg(A, w, par)
    return x, it, float(np.linalg.norm(A.mv(x) - w) / np.linalg.norm(w))


def func_stats(A, W, par, nproc=1):
    """
    the posterior standard deviation of each functional w at the normal
    operator A, sqrt(w^T A^-1 w), by one solve each: (sigma, iterations,
    relative residual) per w, None for a void one.
    """
    live = [k for k, w in enumerate(W) if w is not None]
    _F.update(A=A, W=W, par=par)
    try:
        if nproc > 1 and len(live) > 1:
            import multiprocessing as mp
            with mp.get_context('fork').Pool(min(nproc, len(live))) as pl:
                sol = pl.map(_func_solve, live, chunksize=1)
        else:
            sol = [_func_solve(k) for k in live]
    finally:
        _F.clear()
    out = [None] * len(W)
    for k, (x, it, rr) in zip(live, sol):
        out[k] = (float(np.sqrt(max(float(W[k] @ x), 0.0))), it, rr)
    return out


def write_rung(ckpt, q):
    '''one rung's model, ln Vs and ln(Vp/Vs) per cell, to the checkpoint directory'''
    os.makedirs(ckpt, exist_ok=True)
    nc, nu = q['m'].shape
    path = os.path.join(ckpt, 'rung_%g_%g.rsf' % (q['beta_lat'], q['beta_ver']))
    with rsf.create(path, [rsf.Axis(nu, 1.0, 0.0, 'unknown', None), rsf.Axis(nc, 1.0, 0.0, 'cell', None)],
                    dtype='float32', keys={'jointvs_rms': f'{q["rms"]:.6g}', 'jointvs_n_iter': str(q['n_iter'])},
                    pack=True) as w:
        w.array[:] = q['m'].astype('=f4')


## ---------------------------------------------------------------- the tool

def parse_args(argv):
    return cliargs.parse_args(argv, bools={'companion', 'quiet', 'arraypall', 'lapnorm', 'warm', 'desc', 'maskfail', 'finaljac'},
                             fail=fail, doc=__doc__, tool=PROG)


def getf(opt, name, default):
    if name not in opt:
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


def getlist(opt, name, default, scale=1.0):
    if name not in opt:
        return default
    try:
        return [float(v) * scale for v in opt[name].split(',') if v.strip()]
    except ValueError:
        fail(f'{name}= takes numbers separated by commas, not {opt[name]!r}')


def getbool(opt, name, default):
    if name not in opt:
        return default
    v = opt[name].lower()
    if v not in ('y', 'n', 'yes', 'no', '1', '0', 'true', 'false'):
        fail(f'{name}= takes y or n, not {opt[name]!r}')
    return v in ('y', 'yes', '1', 'true')


def spelled(val):
    '''a typed value as par_from() reads it: cliargs.spell, with a
    negative zero written -0, as the command line gives it'''
    if isinstance(val, (list, tuple)):
        return ','.join(spelled(v) for v in val)
    if isinstance(val, float) and val == 0 and np.signbit(val):
        return '-0'
    return cliargs.spell(val)


def par_from(opt):
    '''the constants from the command line, in the program's units (km)'''
    p = dict(PAR)
    p['th_top']    = getlist(opt, 'th', [1e3 * v for v in PAR['th_top']], 1e-3) if 'th' in opt else PAR['th_top']
    p['th_deep']   = getf(opt, 'thdeep', 1e3 * PAR['th_deep']) * 1e-3
    p['n_deep']    = geti(opt, 'ndeep', PAR['n_deep'])
    p['depth_mode'] = opt.get('hang', 'abs')
    if p['depth_mode'] not in ('abs', 'fixed'):
        fail(f'hang={p["depth_mode"]} is not abs or fixed')
    p['depth_mode'] = 'hang_' + p['depth_mode']
    p['z_bottom']  = getf(opt, 'zbottom', 1e3 * PAR['z_bottom']) * 1e-3
    p['z_surf']    = getf(opt, 'zsurf', np.nan) * 1e-3
    for key, name in (('kappa0', 'kappa0'), ('fe_lo', 'felo'), ('fe_hi', 'fehi'), ('fe_win', 'fewin'),
                      ('miss_sig', 'misssig'), ('fd_vs', 'fdvs'), ('fd_k', 'fdk'), ('kmin', 'kmin'), ('kmax', 'kmax'),
                      ('step_cap', 'stepcap'), ('tol_step', 'tolstep'), ('tol_rms', 'tolrms'), ('tol_cost', 'tolcost'),
                      ('alpha_k', 'alphak'), ('alpha_v', 'alphav'), ('k_smooth', 'ksmooth'), ('r_nb', 'rnb'), ('disc_tol', 'disctol'),
                      ('companion_div', 'compdiv'), ('budget_s', 'budget'), ('cg_tol', 'cgtol'), ('pc_floor', 'pcfloor'),
                      ('sens_anom', 'sensanom'), ('gard_a', 'garda'), ('gard_b', 'gardb')):
        p[key] = getf(opt, name, PAR[key])
    p['alpha_k_nop'] = getf(opt, 'alphaknop', p['alpha_k'])
    p['vmin'] = getf(opt, 'vmin', 1e3 * PAR['vmin']) * 1e-3
    p['vmax'] = getf(opt, 'vmax', 1e3 * PAR['vmax']) * 1e-3
    for key, name in (('ne', 'ne'), ('refr_pm', 'refrpm'), ('n_half', 'nhalf'), ('n_lm', 'nlm'), ('niter', 'niter'),
                      ('min_disp', 'mindisp'), ('cg_maxit', 'cgmaxit'), ('n_probe', 'nprobe'), ('hut_maxit', 'hutmaxit'),
                      ('seed', 'seed'), ('fe_grow', 'fegrow'), ('n_polish', 'polish')):
        p[key] = geti(opt, name, PAR[key])
    if p['n_polish'] < 0:
        fail('polish= must not be negative')
    if p['fe_grow'] < 0 or (p['fe_grow'] > 0 and p['fe_win'] <= 1):
        fail('fegrow= must not be negative, and grows the window by fewin=, which must then exceed 1')
    for key, name in (('final_jac', 'finaljac'), ('array_p_all', 'arraypall'), ('mask_fail', 'maskfail'),
                      ('lap_norm', 'lapnorm'), ('warm_start', 'warm'), ('scan_desc', 'desc')):
        p[key] = getbool(opt, name, PAR[key])
    p['betas'] = getlist(opt, 'betas', PAR['betas'])
    p['ladder_mode'] = opt.get('ladder', PAR['ladder_mode'])
    if p['ladder_mode'] not in ('alt', 'grid'):
        fail(f'ladder={p["ladder_mode"]} is not alt or grid')
    p['flat_fallback'] = opt.get('flat', PAR['flat_fallback'])
    if p['flat_fallback'] not in ('keep', 'corner'):
        fail(f'flat={p["flat_fallback"]} is not keep or corner')
    p['start_rule'] = opt.get('startrule', PAR['start_rule'])
    if p['start_rule'] not in ('file', 'powerlaw'):
        fail(f'startrule={p["start_rule"]} is not file or powerlaw')
    if p['alpha_v'] < 0:
        fail('alphav= must not be negative')
    p['half_floor'] = opt.get('halffloor', PAR['half_floor'])
    if p['half_floor'] not in ('none', 'above', 'max'):
        fail(f'halffloor={p["half_floor"]} is not none, above or max')
    p['dc'] = getf(opt, 'dc', sw.DEFAULTS['dc'])
    p['verbose'] = not getbool(opt, 'quiet', False)
    if p['ne'] < 3 or p['niter'] < 0 or len(p['betas']) < 1 or p['n_deep'] < 0 or p['th_deep'] <= 0:
        fail('need ne at least 3, niter not negative, a ladder, ndeep not negative and thdeep positive')
    if not (0 < p['vmin'] < p['vmax'] and 0 < p['kmin'] < p['kmax'] and p['kmin'] > np.sqrt(4.0 / 3.0)):
        fail('need 0 < vmin < vmax and sqrt(4/3) < kmin < kmax')
    if any(b < 0 for b in p['betas']):
        fail('betas= must not be negative')
    p['k_floor'] = getf(opt, 'kfloor', p['kmin'])
    if not p['kmin'] <= p['k_floor'] < p['kmax']:
        fail('need kmin <= kfloor < kmax')
    return p


def read_table(t):
    '''the data table, a path or a store: float, n1 = 7 (f, value, sigma, type, mode, cell, depth), n2 = rows'''
    t = store.as_store(t)
    a = np.asarray(t.array, dtype='=f8').reshape(-1, t.axes[0].n)
    if t.axes[0].n != 7:
        fail(f'the table has n1={t.axes[0].n}; it holds n1 = 7: f, value, sigma, type, mode, cell, depth')
    typ = np.rint(a[:, 3]).astype(int)
    dep = np.where(np.isin(typ, (3, 4)), a[:, 6] * 1e-3, np.nan)
    d   = make_data(a[:, 0], a[:, 1], a[:, 2], typ, np.rint(a[:, 4]).astype(int), np.rint(a[:, 5]).astype(int), dep)
    check_data(d)
    return d


def read_cells(path):
    '''the cells, a path or a store: float, n1 = 5 (ix, iy, x [m], y [m], z [m]), n2 = cells'''
    t = store.as_store(path)
    if t.axes[0].n != 5:
        fail(f'cells= has n1={t.axes[0].n}; it holds n1 = 5: ix, iy, x, y, z')
    a = np.asarray(t.array, dtype='=f8').reshape(-1, 5)
    return [dict(id=i, ix=int(round(r[0])), iy=int(round(r[1])), x=r[2], y=r[3], z=r[4] * 1e-3) for i, r in enumerate(a)]


def grid_axis(idx, pos):
    '''o and d of the cell centres along one axis, from the cells' indices and positions'''
    idx, pos = np.asarray(idx, float), np.asarray(pos, float)
    if np.ptp(idx) == 0:
        return float(pos[0] - idx[0]), 1.0
    d, o = np.polyfit(idx, pos, 1)
    return float(o), float(d)


class Later(store.Store):
    '''
    a side output computed the first time it is read: make() returns
    the store, held from then on. run() returns the side outputs so,
    and the command line reads only those it writes, as it always
    computed only those. it answers what a MemoryStore answers (ndim,
    size, indexing, numpy) from the store it holds; its repr makes
    nothing.
    '''

    path = None

    def __init__(self, make):
        self._make = make
        self._held = None

    def _store(self):
        if self._held is None:
            self._held = self._make()
        return self._held

    axes      = property(lambda self: self._store().axes)
    shape     = property(lambda self: self._store().shape)
    rsf_shape = property(lambda self: self._store().rsf_shape)
    header    = property(lambda self: self._store().header)
    history   = property(lambda self: self._store().history)
    array     = property(lambda self: self._store().array)
    dtype     = property(lambda self: self._store().dtype)
    ndim      = property(lambda self: self._store().ndim)
    size      = property(lambda self: self._store().size)

    def __getitem__(self, key):
        return self._store()[key]

    def __array__(self, dtype=None, copy=None):
        return self._store().__array__(dtype=dtype, copy=copy)

    def __repr__(self):
        return repr(self._held) if self._held is not None else '<Later, made when first read>'


def cube_of(cells, arr, axes, keys, hist, fill=0.0):
    '''a per-cell, per-layer array (nc, nl) on the (layer, x, y) grid as a float store, fill where no cell carries data'''
    nl, nx, ny = axes[0].n, axes[1].n, axes[2].n
    cube = np.full((ny, nx, nl), fill)
    for i, c in enumerate(cells):
        cube[c['iy'], c['ix'], :] = arr[i]
    cube = np.where(np.isfinite(cube), cube, fill)
    return store.MemoryStore(cube.astype('=f4'), axes, header=keys, history=hist)


def pred_table(res, cells, adata, n):
    '''
    the prediction and the residual (prediction over measurement, log,
    in sigma) of every input row, (n, 2), in the input's order; zero for
    a row of a dropped cell or without a prediction
    '''
    tab  = np.zeros((n, 2))
    i0   = 0
    rows = [c['data'] for c in cells] + ([adata] if adata is not None and len(adata['f']) else [])
    for d in rows:
        p  = res['pred'][i0:i0 + len(d['f'])]
        ok = np.isfinite(p)
        tab[d['row'][ok], 0] = p[ok]
        tab[d['row'][ok], 1] = (np.log(p[ok]) - np.log(d['val'][ok])) / d['sig'][ok]
        i0 += len(d['f'])
    return tab


def table_of(tab, cols, rows, dtype, keys, hist):
    '''a table of rows as a store: n1 the columns named by cols, n2 the rows named by rows'''
    axes = [rsf.Axis(tab.shape[1], 1.0, 0.0, cols, None), rsf.Axis(tab.shape[0], 1.0, 0.0, rows, None)]
    return store.MemoryStore(tab.astype(dtype), axes, header=keys, history=hist)


def func_table(funcs, cells, inv, par, nproc):
    '''the functionals of funcs= at the pick, a row each, with a line each and a closing line on the logger'''
    pick = inv['run']
    t1   = time.time()
    W    = func_weights(funcs, cells)
    B    = np.array([J.T @ J for J in pick['Jb']])
    A    = Normal(B, inv['ops'], pick['beta_lat'] if len(cells) > 1 else 0.0, pick['beta_ver'], pick['U'])
    st   = func_stats(A, [w for w, _ in W], par, nproc)
    mv   = pick['m'].ravel()
    tab  = np.full((len(W), 6), np.nan)
    for k, ((w, nz), s) in enumerate(zip(W, st)):
        tab[k, 5] = nz
        if w is not None:
            v = float(w @ mv)
            tab[k, :5] = [v, s[0], v / s[0] if s[0] > 0 else np.nan, s[1], s[2]]
        say('functional %d: %s' % (k, 'void (an elevation without cells on a side)' if w is None else
            'value %+.4f, sigma %.4f, value/sigma %+.2f (%d elevations, cg %d, residual %.1e)'
            % (tab[k, 0], tab[k, 1], tab[k, 2], nz, s[1], s[2])))
    say('functionals: %d, %.0f s' % (len(W), time.time() - t1))
    return tab


def run(table, *, start=None, cells=None, th=TH, thdeep=400.0, ndeep=5, hang='abs', zbottom=-4000.0,
        zsurf=None, kappa0=1.8, alphak=3.0, alphaknop=None, arraypall=True, ksmooth=1.0, rnb=2.5,
        lapnorm=True, betas=BETAS, betalat=None, betaver=None, ladder='alt', disctol=1.1, flat='keep',
        warm=True, desc=True, budget=0.0, companion=False, compdiv=10.0, fewin=2.0, fegrow=0,
        felo=0.2, fehi=3.0, ne=24, refrpm=1, misssig=3.0, maskfail=True, halffloor='none',
        mindisp=2, fdvs=0.02, fdk=0.02, vmin=150.0, vmax=5000.0, kmin=1.5, kmax=2.6, stepcap=0.3,
        nhalf=6, nlm=3, niter=12, tolstep=1e-3, tolcost=0.002, tolrms=0.0, finaljac=False,
        cgtol=1e-6, cgmaxit=10000, pcfloor=1e-6, nprobe=256, hutmaxit=2000, seed=11, sensanom=0.2,
        garda=0.31, gardb=0.25, dc=0.005, quiet=False, ckpt=None, polish=0, init=None, initk=None,
        funcs=None, vpfix=None, kfloor=None, alphav=None, startrule=None):
    '''
    A shear-velocity volume from phase velocities, array dispersion,
    H/V peaks and refractions: every cell at once, the smoothing
    weights picked on a ladder or given.

    On more than one cpu (GB_CPUS, which gb run sets to the task's
    cpus, else OMP_NUM_THREADS, else the cpus the process may use)
    the cells are worked in a pool of that many worker
    processes forked from the caller; the result does not depend on
    the count. Every side output is computed the first time it is
    read: sdout and sdkout run the Hutchinson posterior then when
    nprobe is above 0 (the block-Jacobi one at 0), sdbjout the
    block-Jacobi posterior, sensout and senskout the sensitivity, and
    funcout solves the functionals then.

    Args:
        table     (str or Store): the data: n1 = 7 (frequency [Hz], value, sigma, type, mode, cell, depth [m]), n2 = rows
        start     (str or Store): the start column: Vs [m/s] per layer, the half space last; must be given unless startrule is powerlaw
        cells     (str or Store): the cells: n1 = 5 (ix, iy, x [m], y [m], surface elevation [m]), n2 = cells; the array rows as one column when None
        th        (tuple):        the upper layers' thicknesses [m]
        thdeep    (float):        the thickness of the layers below them [m]
        ndeep     (int):          how many such layers
        hang      (str):          abs stretches each cell's last finite layer so the half space tops at zbottom; fixed keeps the thicknesses
        zbottom   (float):        hang=abs: the elevation of the half space's top [m]
        zsurf     (float):        without cells: the surface elevation of the single column [m]; must be given under hang=abs
        kappa0    (float):        the Vp/Vs the field is pulled toward and starts at
        alphak    (float):        the weight of the pull toward kappa0 per layer in a cell with a P datum
        alphaknop (float):        the same in a cell without one; alphak when None
        arraypall (bool):         an array-scale P refraction counts as a P datum in every cell
        ksmooth   (float):        the Vp/Vs field's smoothing weight relative to the Vs field
        rnb       (float):        the lateral neighbourhood radius, in cells
        lapnorm   (bool):         the lateral term is the deviation from the neighbour mean; False is the sum of the differences
        betas     (tuple):        the ladder of smoothing weights
        betalat   (float):        a fixed lateral weight in place of the ladder; 0 when only betaver is given
        betaver   (float):        a fixed vertical weight in place of the ladder; 0 when only betalat is given
        ladder    (str):          alt scans the diagonal, then the lateral, then the vertical weight; grid runs every pair
        disctol   (float):        the pick is the smoothest rung within this factor of the best rms
        flat      (str):          a pick at an end of the ladder keeps the incoming weight (keep) or takes the L-curve corner (corner)
        warm      (bool):         each rung starts from the previous rung's model
        desc      (bool):         each scan runs from the smoothest rung down
        budget    (float):        seconds for the ladder: the vertical scan is skipped when it would not fit; 0 is no budget [s]
        companion (bool):         also invert at the picked weights over compdiv, from the pick
        compdiv   (float):        the companion's weights are the pick's over this
        fewin     (float):        the H/V peak is searched from the measured peak over this to the peak times this; 0 uses felo to fehi
        fegrow    (int):          times the H/V search grows by fewin on the side where its largest ellipticity is at an end
        felo      (float):        fewin=0: the lowest frequency of the H/V search [Hz]
        fehi      (float):        fewin=0: the highest [Hz]
        ne        (int):          the H/V search's log-spaced frequencies, at least 3
        refrpm    (int):          the layers either side of a refractor depth averaged into a refraction datum
        misssig   (float):        a datum in play that the model cannot predict counts this many sigma
        maskfail  (bool):         a datum whose forward fails at the start of an iteration is out of play for that iteration
        halffloor (str):          the half-space Vs floored at the layer above it (above), at the column's fastest layer (max), or not (none)
        mindisp   (int):          the dispersion rows a cell needs; one with fewer is dropped
        fdvs      (float):        the finite-difference step in ln Vs
        fdk       (float):        the finite-difference step in ln(Vp/Vs)
        vmin      (float):        the least Vs [m/s]
        vmax      (float):        the greatest Vs [m/s]
        kmin      (float):        the least Vp/Vs, above 2/sqrt(3)
        kmax      (float):        the greatest Vp/Vs
        stepcap   (float):        the largest step of any unknown, ln units
        nhalf     (int):          halvings of the step before a damped retry
        nlm       (int):          Levenberg-Marquardt retries
        niter     (int):          Gauss-Newton iterations per rung; 0 with init evaluates the model
        tolstep   (float):        stop when the largest step is below this, ln units
        tolcost   (float):        stop when the objective falls by less than this fraction with an uncapped step; 0 is off
        tolrms    (float):        stop when the rms moves by less than this fraction; 0 is off
        finaljac  (bool):         a fresh Jacobian at the solution for the posterior and the sensitivity
        cgtol     (float):        the conjugate gradients stop at this residual relative to the right-hand side
        cgmaxit   (int):          their iteration limit
        pcfloor   (float):        the floor on each preconditioner block, relative to its largest diagonal
        nprobe    (int):          Hutchinson probes for sdout and sdkout; 0 gives the block-Jacobi estimate there
        hutmaxit  (int):          conjugate-gradient iterations per probe
        seed      (int):          the probes' generator seed
        sensanom  (float):        the sensitivity floor is its inverse, written to the header
        garda     (float):        Gardner's factor: density [g/cm^3] is garda (Vp [m/s]) ** gardb
        gardb     (float):        Gardner's exponent
        dc        (float):        the relative step of the kernel's root scan, as rayleigh's
        quiet     (bool):         leave out the lines per iteration, per rung and per pick
        ckpt      (str):          a directory written with every rung's model as each rung ends; none when None
        polish    (int):          the pick carried on at its weights for up to this many more iterations, tolcost off; 0 is none
        init      (str or Store): the model to start from, at betalat and betaver: a rung of ckpt, or a Vs cube with initk
        initk     (str or Store): init a Vs cube: its Vp/Vs cube, the same axes
        funcs     (str or Store): linear functionals of ln Vs: n1 = 4 (functional, cell, elevation [m], side +1 or -1), n2 = rows; needs cells
        vpfix     (str or Store): a Vp cube [m/s] of init's layout held fixed, at betalat and betaver, nprobe=0 and without funcs
        kfloor    (float):        with vpfix, the least Vp/Vs; kmin when None
        alphav    (float):        the weight of (ln Vs - ln start)^2 per layer, the pull toward the start column; none when None
        startrule (str):          file reads start; powerlaw makes the start of a single column (no cells) from its fundamental phase velocities; file when None

    Returns:
        (dict): name to store, in this order, each float32 but funcout: out, Vs [m/s] on (layer, x, y) with the run's keys (jointvs_beta_lat, jointvs_rms and the others); kappaout, Vp/Vs; sdout and sdkout, the posterior standard deviation of ln Vs and of ln Vp/Vs; sdbjout, the block-Jacobi standard deviation of ln Vs; sensout and senskout, the sensitivity of Vs and of Vp/Vs (sdkout and senskout zero under vpfix); topout, each layer top's elevation [m]; predout, the prediction and the residual of every row (n1 = 2); compout, the companion's Vs, when companion and a ladder; ladderout, the rungs (n1 = 6), with a ladder; funcout, float64, the functionals (n1 = 6), with funcs

    Raises:
        ToolError: the refusal the command line prints
    '''
    given = dict(locals())
    call  = {k: (cliargs.name_of(v) if k in FILES and v is not None else v)
             for k, v in given.items() if k != 'table'}
    ## th= given as the page's own tuple keeps PAR's thicknesses, as the command line does without th=
    opt   = {k: spelled(given[k]) for k in PARS
             if given[k] is not None and not (k == 'th' and th is TH)}
    if start is None and startrule in (None, 'file'):
        fail('start= must be given: the start column, Vs in m/s per layer (or startrule=powerlaw)')
    par   = par_from(opt)
    if par['start_rule'] == 'powerlaw' and (start is not None or cells is not None):
        fail('startrule=powerlaw makes the start of a single column: no start= and no cells=')
    data  = read_table(table)
    clist = read_cells(cells) if cells is not None else None
    if par['start_rule'] == 'file':
        st  = store.as_store(start)
        vs0 = np.asarray(st.array, dtype='=f8').ravel() * 1e-3
        if np.any(vs0 <= 0):
            fail('the start column must be positive')
    if clist is not None and len(clist) and data['cell'].max() >= len(clist):
        fail(f'a row names cell {data["cell"].max()}; cells= holds {len(clist)}')
    if clist is None and par['depth_mode'] == 'hang_abs' and not np.isfinite(par['z_surf']):
        fail('a single column under hang=abs needs zsurf=, the surface elevation in metres')
    if clist is None and (data['cell'] >= 0).any():
        say(f'{int((data["cell"] >= 0).sum())} rows name a cell and no cells= is given: '
            'only the array rows (cell -1) are inverted, as one column')
    try:
        cl, dropped = build_cells(data, clist, par)
    except ValueError as e:
        fail(str(e))
    if dropped:
        say('cells dropped, fewer than %d dispersion rows: %d: %s' % (par['min_disp'], len(dropped), '; '.join(dropped)))
    if par['start_rule'] == 'powerlaw':
        vs0 = powerlaw_start(cl[0]['data'], cl[0]['th'], par)
        say('start column: the power law through the lambda/3 points, Vs [m/s] '
            + ' '.join('%.0f' % (1e3 * v) for v in vs0))
    nd = np.array([len(c['data']['f']) for c in cl])
    say('data: %d rows: %s; cells with data %d, rows per cell %d to %d, with an H/V peak %d, with a P datum %d'
        % (len(data['f']), ', '.join('%s %d' % (TYPES[t], (data['typ'] == t).sum()) for t in np.unique(data['typ'])),
           len(cl), nd.min(), nd.max(), sum(1 for c in cl if (c['data']['typ'] == 2).any()),
           sum(1 for c in cl if c['has_p'])))
    fixed = None
    if betalat is not None or betaver is not None:
        fixed = (0.0 if betalat is None else float(betalat), 0.0 if betaver is None else float(betaver))
        if min(fixed) < 0:
            fail('betalat= and betaver= must not be negative')
    if par['niter'] == 0 and init is None:
        fail('niter=0 evaluates the model init= names; without init= give niter at least 1')
    fs = read_funcs(funcs, len(clist) if clist is not None else 1) if funcs is not None else None
    if fs is not None and clist is None:
        fail('funcs= needs cells=')
    if par['n_polish'] > 0 and fixed is not None:
        fail('polish= continues the pick of a ladder; with betalat= and betaver= raise niter= instead')
    m_init = None
    if init is not None:
        if fixed is None:
            fail('init= continues a model at fixed weights: give betalat= and betaver=')
        m_init = read_init(init, initk, cl, clist)
    lnvp = None
    if vpfix is not None:
        if fixed is None:
            fail('vpfix= inverts at fixed weights: give betalat= and betaver=')
        if fs is not None or par['n_probe'] > 0:
            fail('vpfix= gives no Vp/Vs unknowns: run it with nprobe=0 and without funcs=')
        lnvp = read_vpfix(vpfix, cl, clist)
    nproc = task_cpus()
    t0    = time.time()
    inv   = invert(data, cl, par, vs0, nproc=nproc, fixed=fixed, ckpt=ckpt,
                   companion=getbool({'companion': cliargs.spell(companion)}, 'companion', False),
                   m_init=m_init, lnvp=lnvp, diag=False)
    pick  = inv['run']
    nl    = len(cl[0]['th'])
    say(hvsr_gate(cl, pick['pred']))
    hist  = [cliargs.stamp_call(PROG, call, [table])]
    if clist is None:
        ox, dx, oy, dy, nx, ny = 0.0, 1.0, 0.0, 1.0, 1, 1
    else:
        ox, dx = grid_axis([c['ix'] for c in clist], [c['x'] for c in clist])
        oy, dy = grid_axis([c['iy'] for c in clist], [c['y'] for c in clist])
        nx, ny = max(c['ix'] for c in clist) + 1, max(c['iy'] for c in clist) + 1
    axes = [rsf.Axis(nl, 1.0, 0.0, 'layer', None), rsf.Axis(nx, dx, ox, 'x', 'm'), rsf.Axis(ny, dy, oy, 'y', 'm')]
    lad  = inv['lad']
    keys = {'jointvs_beta_lat': f'{pick["beta_lat"]:g}', 'jointvs_beta_ver': f'{pick["beta_ver"]:g}',
            'jointvs_rms': f'{pick["rms"]:.6g}', 'jointvs_nd': str(pick['nd']), 'jointvs_n_iter': str(pick['n_iter']),
            'jointvs_selected': 'y' if (lad is None or lad['selected']) else 'n',
            'jointvs_sens_floor': f'{1.0 / par["sens_anom"]:g}', 'jointvs_cost': f'{pick["hist"][-1]:.10g}'}
    keys.update({'jointvs_rms_' + k: f'{v:.6g}' for k, v in pick['per'].items()})
    if 'polished' in pick:
        keys['jointvs_polish_iter'] = str(pick['n_iter'])
        keys['jointvs_pick_rms'] = f'{pick["polished"]["rms"]:.6g}'
    if m_init is not None:
        keys['jointvs_init'] = cliargs.name_of(init)
    if lnvp is not None:
        keys['jointvs_vpfix'] = cliargs.name_of(vpfix)
        keys['jointvs_kfloor'] = f'{par["k_floor"]:g}'
    say('inversion %.0f s: beta_lat %g beta_ver %g, rms %.4f over %d data (%s)'
        % (time.time() - t0, pick['beta_lat'], pick['beta_ver'], pick['rms'], pick['nd'],
           ', '.join('%s %.3f' % kv for kv in pick['per'].items())))

    ## the side outputs, each made when first read; the Hutchinson
    ## posterior once for sdout and sdkout both, the block-Jacobi one
    ## and the sensitivity once each
    held = {}

    def bj():
        if 'bj' not in held:
            held['bj'] = {k: tied_pad(pick, v) for k, v in posterior(pick, inv['ops'], par, 0).items()}
        return held['bj']

    def sens():
        if 'sens' not in held:
            held['sens'] = tied_pad(pick, sensitivity(pick))
        return held['sens']

    def post_sd():
        if par['n_probe'] > 0 and 'post' not in held:
            t1 = time.time()
            held['post'] = posterior(pick, inv['ops'], par, par['n_probe'])
            say('posterior: Hutchinson, %d probes, %.0f s' % (par['n_probe'], time.time() - t1))
        post = held['post'] if 'post' in held else bj()
        return post['sd_hut'] if np.isfinite(post['sd_hut']).any() else post['sd_bj']

    def cube(arr):
        return Later(lambda: cube_of(cl, arr(), axes, keys, hist))

    m   = pick['m']
    res = {'out':      cube_of(cl, 1e3 * np.exp(m[:, :nl]), axes, keys, hist),
           'kappaout': cube(lambda: np.exp(m[:, nl:])),
           'sdout':    cube(lambda: post_sd()[:, :nl]),
           'sdkout':   cube(lambda: post_sd()[:, nl:]),
           'sdbjout':  cube(lambda: bj()['sd_bj'][:, :nl]),
           'sensout':  cube(lambda: sens()[:, :nl]),
           'senskout': cube(lambda: sens()[:, nl:]),
           'topout':   cube(lambda: np.array([1e3 * (c['z'] - layer_tops(c['th'])) for c in cl])),
           'predout':  Later(lambda: table_of(pred_table(pick, cl, inv['adata'], len(data['f'])),
                                              'prediction, residual', 'row', '=f4', keys, hist))}
    comp = inv['comp']
    if comp is not None:
        ck = dict(keys, jointvs_beta_lat=f'{comp["beta_lat"]:g}', jointvs_beta_ver=f'{comp["beta_ver"]:g}',
                  jointvs_rms=f'{comp["rms"]:.6g}', jointvs_n_iter=str(comp['n_iter']))
        res['compout'] = Later(lambda: cube_of(cl, 1e3 * np.exp(comp['m'][:, :nl]), axes, ck, hist))
    if lad is not None:
        rungs = sorted(lad['runs'].items())
        tab   = np.array([[bl, bv, q['rms'], q['rough_lat'], q['rough_ver'], q['n_iter']] for (bl, bv), q in rungs])
        res['ladderout'] = Later(lambda: table_of(tab, 'beta_lat, beta_ver, rms, rough_lat, rough_ver, iterations',
                                                  'rung', '=f4', keys, hist))
    if fs is not None:
        res['funcout'] = Later(lambda: table_of(func_table(fs, cl, inv, par, nproc),
                                                'value, sigma, value/sigma, cg iterations, residual, elevations',
                                                'functional', '=f8', keys, hist))
    return res


def open_table(scratch):
    '''the table piped in, spooled to scratch'''
    if sys.stdin.isatty():
        fail('no input: name a data table or pipe one in')
    return rsf.spool_stdin(scratch)


def main(argv):
    try:
        opt, pos = parse_args(argv)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one data table; got {len(files)}')
        if out in (None, '-', ''):
            fail('the volume is written to a named file: out=vs.rsf or a second positional')
        if 'start' not in opt and opt.get('startrule', 'file') == 'file':
            fail('start= must be given: the start column, Vs in m/s per layer (or startrule=powerlaw)')
        ## the typed arguments, read in the order par_from() reads them
        kw = {name: opt[name] for name in FILES if opt.get(name)}
        if 'th' in opt:
            kw['th'] = getlist(opt, 'th', None)
        for name in PARS + ('betalat', 'betaver', 'companion'):
            if name not in opt or name == 'th':
                continue
            if name in ('hang', 'ladder', 'flat', 'halffloor', 'startrule'):
                kw[name] = opt[name]
            elif name == 'betas':
                kw[name] = getlist(opt, name, None)
            elif name in ('arraypall', 'lapnorm', 'warm', 'desc', 'maskfail', 'finaljac', 'quiet', 'companion'):
                kw[name] = getbool(opt, name, None)
            elif name in ('ndeep', 'fegrow', 'ne', 'refrpm', 'mindisp', 'nhalf', 'nlm', 'niter', 'cgmaxit',
                          'nprobe', 'hutmaxit', 'seed', 'polish'):
                kw[name] = geti(opt, name, None)
            else:
                kw[name] = getf(opt, name, None)
        with tempfile.TemporaryDirectory(prefix='gb-jointvs-') as scratch, \
                cliargs.notes_on_stderr(PROG):
            name = files[0] if files else None
            src  = name if name not in (None, '-') else cp.Piped(lambda: open_table(scratch))
            res  = run(src, **kw)
            line = cliargs.stamp(PROG, opt, files)

            def put(key, path):
                store.write(path, res[key], history=line, pack=pack)
            ## the model first, then the slow diagnostics (the program's
            ## lesson); the Hutchinson posterior last. a side output is
            ## made only when its parameter names a file, as run() makes
            ## it only when read
            late = ('sdout', 'sdkout') if kw.get('nprobe', PAR['n_probe']) > 0 else ()
            if opt.get('ladderout') and 'ladderout' in res:
                put('ladderout', opt['ladderout'])
            put('out', out)
            for key in ('kappaout', 'sdout', 'sdkout', 'sdbjout', 'sensout', 'senskout', 'topout', 'predout'):
                if opt.get(key) and key not in late:
                    put(key, opt[key])
            if opt.get('compout') and 'compout' in res:
                put('compout', opt['compout'])
            if 'funcout' in res:
                ## funcs= asks for the functionals, and their lines on
                ## stderr answer it whether or not funcout= names a file
                if opt.get('funcout'):
                    put('funcout', opt['funcout'])
                else:
                    res['funcout'].array
            for key in late:
                if opt.get(key):
                    put(key, opt[key])
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
