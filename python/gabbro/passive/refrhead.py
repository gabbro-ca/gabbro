# the refrhead tool: a refraction's velocity, intercept and depth from an in-line virtual-source gather.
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
#             c15_refr/c15_headwave.py and c15_caldera.py, a
#             maintainer's programs; the slant stack after Park, Miller
#             and Xia (1998), SEG Technical Program Expanded Abstracts,
#             1377-1380, doi:10.1190/1.1820161; the intercept-time
#             depth of a refractor after Telford, Geldart and Sheriff
#             (1990), Applied Geophysics, 2nd edition, sect. 4.3; the
#             bootstrap after Efron and Tibshirani (1993), An
#             Introduction to the Bootstrap; the band after Butterworth
#             (1930), Experimental Wireless and the Wireless Engineer
#             7:536-541.
'''
the refrhead tool: docs/specs/joint-vs-v1.md sect. 5. One in-line
virtual-source gather of a persistent source (lag on axis 1, offset
on axis 2): an f-k window on apparent velocity, one lag side, a
zero-phase band, the envelope of each offset bin scaled to unit peak
in its own arrival range, the linear-moveout stack S(U, t0) of those
envelopes, the phase-only slant stack for the phase velocity c, and
the intercept of the stack at U = c (a head wave travels at its
phase velocity); errors by the bootstrap over the offset bins; the
refractor depth under an overburden column by the intercept-time
formula iterated to a fixed point; the gates of the shifted window
and of two independent half gathers. numpy only.

run() is the tool: typed arguments in, the measurement, the moveout
stack and the slant stack out as stores held in memory (ADR 0046, the
amendment of 2026-12-01). main(argv) is its command line, which the C
shim (tools/refrhead) execs after validating the call against the
registry: it parses, calls run() and writes; a piped gather is read
through rsf.spool_stdin. run() reports the measurement on the logger
at INFO, and the command line prints it once the outputs are written.
'''
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp

PROG    = 'refrhead'
OUTPUTS = ('stackout', 'beamout')

## the fields of the output, in order
FIELDS = ('c', 'sig_c', 'hw_c', 't0_c', 'sig_t0_c', 's_c', 'u', 'sig_u', 't0', 'sig_t0', 's_max',
          'depth', 'sig_depth', 'v1', 'bins', 'gate_t0', 'gate_shift', 'gate_split', 'refraction')

PAR = {
    't_allow'  :    1.5,    # [s] the envelope is searched to r/vlo + t_allow
    'nboot'    :  200,      # bootstrap draws of the moveout stack
    'nboot_c'  :   50,      # bootstrap draws of the slant stack
    'v_lo_fac' :    0.70,   # the U grid spans the window times these
    'v_hi_fac' :    1.50,
    'nv'       :  181,
    't0_lo'    :   -1.0,    # [s] the intercept grid
    't0_hi'    :    3.5,
    'dt0'      :    0.025,
    'seed'     :    0,
    'fk_taper' :    0.15,   # fractional slowness width of the window's edges
    'min_fold' :    3,      # pairs a bin needs
    'cmin'     :  500.0,    # [m/s] slant-stack velocities
    'cmax'     : 8000.0,
    'nc'       :  751,
    'nc_boot'  :  301,
    'nfft'     : 2048,      # the slant stack's transform length
    'shift'    :    0.10,   # the shifted-window gate
    'h_start'  : 1000.0,    # [m] start of the depth iteration
    'h_damp'   :    0.5,    # its damping
    'order'    :    4,      # the band's Butterworth order
}


fail = cp.refusal(PROG)


## ---------------------------------------------------------------- the gather

def cos_taper(n, ntap):
    '''ones of length n with cosine ramps of ntap samples at both ends'''
    w = np.ones(n)
    if ntap > 0:
        ramp = 0.5 * (1.0 - np.cos(np.pi * np.arange(ntap) / ntap))
        w[:ntap]  = ramp
        w[-ntap:] = ramp[::-1]
    return w


def fk_window(gath, dt, dx, vlo, vhi, taper, tlag_tap=2.0, nx_tap=5):
    '''
    the f-k window on apparent velocity: unit gain from vlo to vhi
    (slowness 1/vhi to 1/vlo), half-cosine edges of fractional slowness
    width taper, zero outside; both lag sides kept.

    Args:
        gath (array): [nx, nt] the gather, offset by lag
        dt, dx (float): [s] and [m] the sampling
        vlo, vhi (float): [m/s] the window
        taper (float): the edges' fractional width

    Returns:
        array: [nx, nt] the windowed gather
    '''
    nx, nt = gath.shape
    g   = gath * cos_taper(nx, nx_tap)[:, None] * cos_taper(nt, int(round(tlag_tap / dt)))[None, :]
    npx = 1 << int(np.ceil(np.log2(2 * nx)))
    npt = 1 << int(np.ceil(np.log2(2 * nt)))
    G   = np.fft.fft(np.fft.rfft(g, npt, axis=1), npx, axis=0)
    f   = np.fft.rfftfreq(npt, dt)
    k   = np.fft.fftfreq(npx, dx)
    with np.errstate(divide='ignore', invalid='ignore'):
        p = np.abs(k)[:, None] / np.where(f[None, :] > 0, f[None, :], np.inf)
    plo, phi = 1.0 / vhi, 1.0 / vlo
    up  = np.clip((p - plo * (1.0 - taper)) / (plo * 2.0 * taper), 0.0, 1.0)
    dn  = np.clip((phi * (1.0 + taper) - p) / (phi * 2.0 * taper), 0.0, 1.0)
    W   = 0.5 * (1.0 - np.cos(np.pi * up)) * 0.5 * (1.0 - np.cos(np.pi * dn))
    W[:, 0] = 0.0
    return np.fft.irfft(np.fft.ifft(G * W, axis=0), npt, axis=1)[:nx, :nt].real


def one_side(gath, lag, side):
    '''the causal (pos) or the time-reversed acausal (neg) side, lags >= 0'''
    it0  = int(np.argmin(np.abs(lag)))
    npos = len(lag) - it0
    if side == 'pos':
        return gath[:, it0:it0 + npos], lag[it0:it0 + npos]
    return gath[:, it0::-1][:, :npos], lag[it0:it0 + npos]


def bandpass(x, dt, band, order):
    '''
    the zero-phase Butterworth band along axis 1: the squared magnitude
    of the digital filter (the bilinear map of the analog prototype)
    applied in the frequency domain on a transform twice the trace.
    '''
    nt  = x.shape[-1]
    nfft = 1 << int(np.ceil(np.log2(2 * nt)))
    f   = np.fft.rfftfreq(nfft, dt)
    fs  = 1.0 / dt
    w   = np.tan(np.pi * np.minimum(f, 0.5 * fs * (1 - 1e-12)) / fs)
    w1, w2 = np.tan(np.pi * band[0] / fs), np.tan(np.pi * band[1] / fs)
    with np.errstate(divide='ignore', over='ignore'):
        lam = (w * w - w1 * w2) / ((w2 - w1) * np.where(w > 0, w, 1e-300))
        h2  = 1.0 / (1.0 + lam ** (2 * order))
    h2[0] = 0.0
    return np.fft.irfft(np.fft.rfft(x, nfft, axis=-1) * h2, nfft, axis=-1)[..., :nt]


def envelope(x):
    '''the magnitude of the analytic signal along axis 1, by the transform of the trace's own length'''
    n = x.shape[-1]
    X = np.fft.fft(x, n, axis=-1)
    h = np.zeros(n)
    if n % 2 == 0:
        h[0] = h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[0] = 1.0
        h[1:(n + 1) // 2] = 2.0
    return np.abs(np.fft.ifft(X * h, axis=-1))


## ---------------------------------------------------------------- the fits

def slant_beam(xb, off, dt, band, cax, nfft):
    '''
    the phase-only slant stack B(f, c) of the traces over the band and
    its band mean; the peak of the mean is the phase velocity, its half
    width at half height the aperture's resolution

    Returns:
        (array, array, array, float, float): f, B, mean, c, half width
    '''
    fb = np.fft.rfftfreq(nfft, dt)
    ib = (fb >= band[0]) & (fb <= band[1])
    X  = np.fft.rfft(xb, nfft, axis=1)[:, ib]
    X  = X / np.maximum(np.abs(X), 1e-30)
    f  = fb[ib]
    ph = np.exp(1j * 2 * np.pi * off[:, None, None] * f[None, :, None] / cax[None, None, :])
    B  = np.abs((X[:, :, None] * ph).sum(axis=0)) / len(off)
    Bm = B.mean(axis=0)
    k  = int(np.argmax(Bm))
    half = Bm >= 0.5 * Bm[k]
    lo = hi = k
    while lo > 0 and half[lo - 1]:
        lo -= 1
    while hi < len(cax) - 1 and half[hi + 1]:
        hi += 1
    return f, B, Bm, cax[k], 0.5 * (cax[hi] - cax[lo])


def lmo_stack(env, lpos, off, vgrid, t0grid, tmin, tmax):
    '''
    the linear-moveout stack of the envelopes, each scaled to unit peak
    in its own range tmin to tmax_i: S(U, t0) the mean over the traces
    of env_i(r_i / U + t0), and the per-trace terms E for the bootstrap.
    '''
    dt = lpos[1] - lpos[0]
    nt = len(lpos)
    en = env.copy()
    for i in range(len(off)):
        w = (lpos >= tmin) & (lpos <= tmax[i])
        en[i, ~w] = 0.0
        m = en[i].max()
        en[i] = en[i] / m if m > 0 else 0.0
    t   = off[:, None, None] / vgrid[None, :, None] + t0grid[None, None, :]
    x   = t / dt
    i0  = np.floor(x).astype(int)
    w   = x - i0
    ok  = (t >= tmin) & (t <= tmax[:, None, None]) & (i0 >= 0) & (i0 + 1 < nt)
    i0c = np.clip(i0, 0, nt - 2)
    rows = np.arange(len(off))[:, None, None]
    E   = np.where(ok, en[rows, i0c] * (1.0 - w) + en[rows, i0c + 1] * w, 0.0)
    return E.mean(axis=0), E


def lmo_max(S, vgrid, t0grid):
    k = np.unravel_index(int(np.argmax(S)), S.shape)
    return vgrid[k[0]], t0grid[k[1]], S[k]


def analyse(gw, lag, off, fold, side, dt, par, band, vwin, roff, tmin, rng, boot=True):
    '''
    one windowed gather: the moveout stack and its maximum (U, t0), the
    slant-stack phase velocity c, the intercept at U = c, and the
    bootstrap over the offset bins for their errors.

    Args:
        gw   (array): [nx, nt] the windowed gather
        lag  (array): [s] the lags
        off  (array): [m] the offsets
        fold (array): pairs per bin
        side (str)  : pos or neg
        dt   (float): [s]
        par  (dict) : the constants
        band (tuple): [Hz] the band
        vwin (tuple): [m/s] the window, which sets the U grid and the search range
        roff (tuple): [m] the offsets fitted
        tmin (float): [s] the earliest lag searched
        rng  (RandomState): the bootstrap's generator

    Returns:
        dict: n, U, t0, smax, sU, st0, c, hw, sc, t0_c, st0_c, s_c, t0cb, S, vgrid, t0grid, f, B
    '''
    sel = (fold >= par['min_fold']) & (off >= roff[0]) & (off <= roff[1])
    out = dict(n=int(sel.sum()))
    nan = dict(U=np.nan, t0=np.nan, sU=np.nan, st0=np.nan, c=np.nan, hw=np.nan, sc=np.nan, t0_c=np.nan,
               st0_c=np.nan, s_c=np.nan, smax=np.nan, t0cb=np.full(1, np.nan))
    if sel.sum() < 8:
        out.update(nan)
        return out
    xs, lpos = one_side(gw[sel], lag, side)
    xb  = bandpass(xs, dt, band, par['order'])
    env = envelope(xb)
    r   = off[sel]
    tmax   = r / vwin[0] + par['t_allow']
    vgrid  = np.linspace(vwin[0] * par['v_lo_fac'], vwin[1] * par['v_hi_fac'], par['nv'])
    t0grid = np.arange(par['t0_lo'], par['t0_hi'] + 1e-9, par['dt0'])
    S, E   = lmo_stack(env, lpos, r, vgrid, t0grid, tmin, tmax)
    U, t0, smax = lmo_max(S, vgrid, t0grid)
    cax = np.linspace(par['cmin'], par['cmax'], par['nc'])
    f, B, Bm, c, hw = slant_beam(xb, r, dt, band, cax, par['nfft'])
    ## the intercept at the phase velocity: U fixed at c, the stack over t0 alone
    ic   = int(np.argmin(np.abs(vgrid - c)))
    t0_c = t0grid[int(np.argmax(S[ic]))]
    s_c  = S[ic].max()
    Ub, t0b, t0cb = (np.full(par['nboot'], np.nan) for _ in range(3))
    cb = np.full(par['nboot_c'], np.nan)
    if boot:
        n = len(r)
        for b in range(par['nboot']):
            cnt = np.bincount(rng.randint(0, n, n), minlength=n).astype(float)
            Sb  = np.tensordot(cnt, E, axes=(0, 0)) / n
            Ub[b], t0b[b], _ = lmo_max(Sb, vgrid, t0grid)
            t0cb[b] = t0grid[int(np.argmax(Sb[ic]))]
        cax_b = np.linspace(par['cmin'], par['cmax'], par['nc_boot'])
        for b in range(par['nboot_c']):
            sidx  = rng.randint(0, n, n)
            cb[b] = slant_beam(xb[sidx], r[sidx], dt, band, cax_b, par['nfft'])[3]
    out.update(U=U, t0=t0, smax=smax, sU=np.nanstd(Ub), st0=np.nanstd(t0b), c=c, hw=hw, sc=np.nanstd(cb),
               t0_c=t0_c, st0_c=np.nanstd(t0cb), s_c=s_c, t0cb=t0cb, S=S, vgrid=vgrid, t0grid=t0grid, f=f, B=B)
    return out


def within10(a, sa, b, sb, tol):
    '''|a - b| within the larger of the combined error and tol'''
    if not (np.isfinite(a) and np.isfinite(b)):
        return False
    s = np.sqrt(np.nan_to_num(sa) ** 2 + np.nan_to_num(sb) ** 2)
    return abs(a - b) <= max(s, tol)


## ---------------------------------------------------------------- the depth

def v_avg(h, th, v):
    '''the time-average velocity [m/s] of the column from the surface to depth h [m], the last layer continued'''
    rem, t = h, 0.0
    for k in range(len(th)):
        d = min(th[k], rem)
        if d <= 0:
            break
        t   += d / v[k]
        rem -= d
    if rem > 0:
        t += rem / v[-1]
    return h / t if t > 0 else np.nan


def refractor_depth(t0, v2, th, v, par):
    '''
    the depth h = t0 v1 v2 / (2 sqrt(v2^2 - v1^2)) of a refractor of
    velocity v2 under the column (th, v), v1 the time-average velocity
    to h, by a damped fixed-point iteration to 1 m.

    Returns:
        (float, float, str): h [m], v1 [m/s], why there is none ('' if one)
    '''
    if not np.isfinite(t0) or not np.isfinite(v2) or t0 <= 0:
        return np.nan, np.nan, 'no positive intercept'
    h  = par['h_start']
    v1 = np.nan
    for _ in range(60):
        v1 = v_avg(h, th, v)
        if v1 >= v2:
            return np.nan, v1, 'the overburden reaches %.0f m/s at %.0f m, at or above the refractor' % (v1, h)
        hn = t0 * v1 * v2 / (2.0 * np.sqrt(v2 ** 2 - v1 ** 2))
        hn = h + par['h_damp'] * (hn - h)
        if abs(hn - h) < 1.0:
            return hn, v_avg(hn, th, v), ''
        h = hn
        if h > 20000.0:
            return np.nan, v1, 'diverged beyond 20 km'
    return np.nan, v1, 'no convergence in 60 iterations'


def depth_with_error(m, th, v, par):
    '''the depth at (c, t0_c) and its error from the bootstrap draws and c -+ sig_c in quadrature'''
    h, v1, why = refractor_depth(m['t0_c'], m['c'], th, v, par)
    if not np.isfinite(h):
        return h, np.nan, v1, why
    hb   = np.array([refractor_depth(t, m['c'], th, v, par)[0] for t in m['t0cb'] if np.isfinite(t)])
    h_lo = refractor_depth(m['t0_c'], m['c'] - m['sc'], th, v, par)[0]
    h_hi = refractor_depth(m['t0_c'], m['c'] + m['sc'], th, v, par)[0]
    sb   = np.nanstd(hb) if np.isfinite(hb).sum() > 10 else 0.0
    sv   = 0.5 * abs(h_hi - h_lo) if np.isfinite(h_lo) and np.isfinite(h_hi) else 0.0
    return h, float(np.sqrt(np.nan_to_num(sb) ** 2 + sv ** 2)), v1, why


## ---------------------------------------------------------------- the tool

def measure(gath, lag, off, fold, side, par, band, vwin, roff, tmin, column, split=None):
    '''
    the measurement of one gather with its gates, as a dict of FIELDS
    (and the main fit under 'main'); the generator is seeded once and
    drawn in the order main, shifted up, shifted down, split halves.
    '''
    rng = np.random.RandomState(par['seed'])
    dt, dx = lag[1] - lag[0], off[1] - off[0]
    gw = fk_window(gath, dt, dx, vwin[0], vwin[1], par['fk_taper'])
    m  = analyse(gw, lag, off, fold, side, dt, par, band, vwin, roff, tmin, rng)
    fc = 0.5 * (band[0] + band[1])
    tol_t0 = 0.5 / fc
    tolc   = par['shift'] * abs(m['c']) if np.isfinite(m['c']) else 0.0
    sh = {}
    for key, s in (('up', 1.0 + par['shift']), ('dn', 1.0 - par['shift'])):
        gws = fk_window(gath, dt, dx, vwin[0] * s, vwin[1] * s, par['fk_taper'])
        sh[key] = analyse(gws, lag, off, fold, side, dt, par, (band[0] * s, band[1] * s),
                          (vwin[0] * s, vwin[1] * s), roff, tmin, rng)
    g_shift = bool(all(within10(sh[k]['c'], sh[k]['sc'], m['c'], m['sc'], tolc) and
                       within10(sh[k]['t0_c'], sh[k]['st0_c'], m['t0_c'], m['st0_c'], tol_t0) for k in ('up', 'dn')))
    g_split = -1
    if split is not None:
        sp = []
        for gs, fs in split:
            gwx = fk_window(gs, dt, dx, vwin[0], vwin[1], par['fk_taper'])
            sp.append(analyse(gwx, lag, off, fs, side, dt, par, band, vwin, roff, tmin, rng))
        g_split = int(within10(sp[0]['c'], sp[0]['sc'], sp[1]['c'], sp[1]['sc'], tolc) and
                      within10(sp[0]['t0_c'], sp[0]['st0_c'], sp[1]['t0_c'], sp[1]['st0_c'], tol_t0))
    g_t0 = bool(np.isfinite(m['t0_c']) and m['t0_c'] + m['st0_c'] >= 0)
    h, sh_h, v1, why = (np.nan, np.nan, np.nan, 'no column') if column is None else depth_with_error(m, column[0], column[1], par)
    refr = -1 if g_split < 0 else int(g_t0 and g_shift and g_split == 1)
    vals = dict(c=m['c'], sig_c=m['sc'], hw_c=m['hw'], t0_c=m['t0_c'], sig_t0_c=m['st0_c'], s_c=m['s_c'], u=m['U'],
                sig_u=m['sU'], t0=m['t0'], sig_t0=m['st0'], s_max=m['smax'], depth=h, sig_depth=sh_h, v1=v1,
                bins=m['n'], gate_t0=int(g_t0), gate_shift=int(g_shift), gate_split=g_split, refraction=refr)
    return vals, m, why


def open_input(name, scratch):
    if name not in (None, '-'):
        return rsf.open(name)
    if sys.stdin.isatty():
        fail('no input: name a gather or pipe one in')
    return rsf.spool_stdin(scratch)


def parse_args(argv):
    return cliargs.parse_args(argv, fail=fail, doc=__doc__, outputs=OUTPUTS)


def getpair(opt, name):
    if name not in opt:
        fail(f'{name}= must be given, two numbers separated by a comma')
    try:
        a = [float(v) for v in opt[name].split(',')]
    except ValueError:
        fail(f'{name}= takes two numbers separated by a comma, not {opt[name]!r}')
    if len(a) != 2 or not (0 <= a[0] < a[1]):
        fail(f'{name}= takes two increasing numbers, not {opt[name]!r}')
    return tuple(a)


def getnum(opt, name, default, kind=float):
    if name not in opt:
        return default
    try:
        return kind(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def gather_of(f):
    '''[nx, nt] the gather, the lags [s] and the offsets [m] of an rsf file'''
    ax = f.axes
    if len(ax) < 2:
        fail('the gather needs lag on axis 1 and offset on axis 2')
    a   = np.asarray(f.array, dtype='=f8').reshape(-1, ax[1].n, ax[0].n)
    lag = ax[0].o + ax[0].d * np.arange(ax[0].n)
    off = ax[1].o + ax[1].d * np.arange(ax[1].n)
    return a, lag, off


def run(gath, *, vwin=None, band=None, roff=None, tmin=0.5, tallow=1.5, side='pos', fold=None,
        minfold=3.0, fktaper=0.15, cmin=500.0, cmax=8000.0, nc=751, nboot=200, nbootc=50,
        seed=0, shift=0.1, column=None, vfac=1.0, split=None, splitfold=None):
    '''
    A refraction's velocity, intercept and depth from an in-line
    virtual-source gather.

    Args:
        gath      (str or Store): the gather: lag on axis 1 [s], offset on axis 2 [m]
        vwin      (tuple):        the f-k window on apparent velocity, slow then fast [m/s]
        band      (tuple):        the zero-phase band, low then high [Hz]
        roff      (tuple):        the offsets fitted, near then far [m]
        tmin      (float):        the earliest lag searched [s]
        tallow    (float):        the envelope is searched to r / vwin[0] plus this [s]
        side      (str):          the lag side measured: pos or neg
        fold      (str or Store): the pairs of each offset bin; minfold everywhere when None
        minfold   (float):        the pairs a bin needs
        fktaper   (float):        the fractional slowness width of the window's edges
        cmin      (float):        the slowest velocity of the slant stack [m/s]
        cmax      (float):        the fastest velocity of the slant stack [m/s]
        nc        (int):          the velocities of the slant stack
        nboot     (int):          the bootstrap draws of the moveout stack
        nbootc    (int):          the bootstrap draws of the slant stack
        seed      (int):          the seed of the bootstrap's generator
        shift     (float):        the fractional shift of the window and the band for the shift gate
        column    (str or Store): the overburden: n1 = 2 (thickness [m], velocity [m/s]), n2 = layers; no depth when None
        vfac      (float):        the factor on the column's velocities
        split     (str or Store): two gathers of independent halves on axis 3; no split gate when None
        splitfold (str or Store): their folds, n2 = 2; minfold everywhere when None

    Returns:
        (dict): name to MemoryStore, float32, float64 each when the gather or split= is double: out the 19 fields of refrhead_fields=, zero for a value that does not exist; stackout the moveout stack (intercept on axis 1 [s], moveout velocity on axis 2 [m/s]) and beamout the slant stack (phase velocity on axis 1 [m/s], frequency on axis 2 [Hz]), both left out when the gather holds too few bins to fit

    Raises:
        ToolError: the refusal the command line prints
    '''
    log   = cliargs.notes(PROG)
    gnam  = cliargs.name_of(gath)
    name  = {k: None if v is None else cliargs.name_of(v)
             for k, v in (('fold', fold), ('column', column), ('split', split),
                          ('splitfold', splitfold))}
    pairs = {}
    for key, val in (('vwin', vwin), ('band', band), ('roff', roff)):
        if val is None:
            fail(f'{key}= must be given, two numbers separated by a comma')
        a = [float(v) for v in np.atleast_1d(val)]
        if len(a) != 2 or not (0 <= a[0] < a[1]):
            fail(f'{key}= takes two increasing numbers, not {cliargs.spell(a)!r}')
        pairs[key] = tuple(a)
    vwin, band, roff = pairs['vwin'], pairs['band'], pairs['roff']
    call = dict(vwin=list(vwin), band=list(band), roff=list(roff), tmin=tmin, tallow=tallow,
                side=side, fold=name['fold'], minfold=minfold, fktaper=fktaper, cmin=cmin,
                cmax=cmax, nc=nc, nboot=nboot, nbootc=nbootc, seed=seed, shift=shift,
                column=name['column'], vfac=vfac, split=name['split'],
                splitfold=name['splitfold'])
    if vwin[0] <= 0 or band[0] <= 0:
        fail('vwin= and band= must be positive')
    if side not in ('pos', 'neg'):
        fail(f'side={side} is not pos or neg')
    par = dict(PAR)
    par.update(nboot=int(nboot), seed=int(seed), fk_taper=float(fktaper),
               min_fold=float(minfold), cmin=float(cmin), cmax=float(cmax), nc=int(nc),
               shift=float(shift), t_allow=float(tallow), nboot_c=int(nbootc))
    tmin = float(tmin)
    vfac = float(vfac)
    if par['nboot'] < 2 or par['nboot_c'] < 2 or not (0 < par['cmin'] < par['cmax']) or par['nc'] < 3:
        fail('need nboot and nbootc at least 2, 0 < cmin < cmax and nc at least 3')
    gath, lag, off = gather_of(gsrc := store.as_store(gath))
    if gath.shape[0] != 1:
        fail('one gather: lag on axis 1, offset on axis 2, nothing above')
    gath = gath[0]
    if not (lag[0] < 0 < lag[-1]) and side == 'neg':
        fail('side=neg needs negative lags')
    if fold is None:
        fold = np.full(len(off), par['min_fold'])
    else:
        fold = np.asarray(store.as_store(fold).array, dtype='=f8').ravel()
        if len(fold) != len(off):
            fail(f'fold= holds {len(fold)} bins for {len(off)} offsets')
    if column is not None:
        cf = store.as_store(column)
        if cf.axes[0].n != 2:
            fail('column= holds n1 = 2 (thickness m, velocity m/s), n2 = layers')
        ca = np.asarray(cf.array, dtype='=f8').reshape(-1, 2)
        if np.any(ca[:, 0] <= 0) or np.any(ca[:, 1] <= 0):
            fail('column= needs positive thicknesses and velocities')
        column = (ca[:, 0], ca[:, 1] * vfac)
    if split is not None:
        sg, sl, so = gather_of(ssrc := store.as_store(split))
        if sg.shape != (2,) + gath.shape:
            fail('split= holds two gathers of the gather\'s shape on axis 3')
        sf = np.full((2, len(off)), par['min_fold'])
        if splitfold is not None:
            sf = np.asarray(store.as_store(splitfold).array, dtype='=f8').reshape(2, -1)
        split = [(sg[0], sf[0]), (sg[1], sf[1])]
    vals, m, why = measure(gath, lag, off, fold, side, par, band, vwin, roff, tmin, column, split)
    line = cliargs.stamp_call(PROG, call, [gnam])
    row  = np.array([vals[k] for k in FIELDS], float)
    if cp.out_type(gsrc, *([] if split is None else [ssrc])) == '=f4':
        res  = {'out': store.MemoryStore(np.where(np.isfinite(row), row, 0.0).astype('=f4'),
                                         [rsf.Axis(len(FIELDS), 1.0, 0.0, 'field', None)],
                                         header={'refrhead_fields': ','.join(FIELDS)},
                                         history=[line])}
        if 'S' in m:
            res['stackout'] = store.MemoryStore(
                m['S'].astype('=f4'),
                [rsf.Axis(len(m['t0grid']), par['dt0'], m['t0grid'][0], 'intercept', 's'),
                 rsf.Axis(len(m['vgrid']), m['vgrid'][1] - m['vgrid'][0], m['vgrid'][0],
                          'moveout velocity', 'm/s')], history=[line])
        if 'B' in m:
            cax   = np.linspace(par['cmin'], par['cmax'], par['nc'])
            fstep = m['f'][1] - m['f'][0] if len(m['f']) > 1 else 1.0
            res['beamout'] = store.MemoryStore(
                m['B'].astype('=f4'),
                [rsf.Axis(len(cax), cax[1] - cax[0], cax[0], 'phase velocity', 'm/s'),
                 rsf.Axis(len(m['f']), fstep, m['f'][0], 'Frequency', 'Hz')], history=[line])
    else:
        ## a double gather or split= (issue #195): every output in double;
        ## fold=, splitfold= and column= are tables and do not decide. the
        ## float lines above keep their text and their line numbers, so
        ## that a warning numpy prints for float input is as before
        res  = {'out': store.MemoryStore(np.where(np.isfinite(row), row, 0.0),
                                         [rsf.Axis(len(FIELDS), 1.0, 0.0, 'field', None)],
                                         header={'refrhead_fields': ','.join(FIELDS)},
                                         history=[line])}
        if 'S' in m:
            res['stackout'] = store.MemoryStore(
                m['S'],
                [rsf.Axis(len(m['t0grid']), par['dt0'], m['t0grid'][0], 'intercept', 's'),
                 rsf.Axis(len(m['vgrid']), m['vgrid'][1] - m['vgrid'][0], m['vgrid'][0],
                          'moveout velocity', 'm/s')], history=[line])
        if 'B' in m:
            cax   = np.linspace(par['cmin'], par['cmax'], par['nc'])
            fstep = m['f'][1] - m['f'][0] if len(m['f']) > 1 else 1.0
            res['beamout'] = store.MemoryStore(
                m['B'],
                [rsf.Axis(len(cax), cax[1] - cax[0], cax[0], 'phase velocity', 'm/s'),
                 rsf.Axis(len(m['f']), fstep, m['f'][0], 'Frequency', 'Hz')], history=[line])
    log.info(f'{vals["bins"]} bins: c {vals["c"]:.0f} +- {vals["sig_c"]:.0f} m/s (half width {vals["hw_c"]:.0f}), '
             f't0 at U = c {vals["t0_c"]:.2f} +- {vals["sig_t0_c"]:.2f} s; free maximum U {vals["u"]:.0f} m/s, '
             f't0 {vals["t0"]:.2f} s; depth {vals["depth"]:.0f} +- {vals["sig_depth"]:.0f} m'
             + (f' ({why})' if why else '') + f'; gates t0 {vals["gate_t0"]}, shift {vals["gate_shift"]}, '
             f'split {vals["gate_split"]}', extra=cp.CLOSING)
    return res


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
            fail(f'one gather; got {len(files)}')
        if out in (None, '-', ''):
            fail('the measurement is written to a named file: out=refr.rsf or a second positional')
        kw = {name: getpair(opt, name) for name in ('vwin', 'band', 'roff')}
        kw.update({name: opt[name] for name in ('fold', 'column', 'split', 'splitfold')
                   if opt.get(name)})
        if 'side' in opt:
            kw['side'] = opt['side']
        for name, kind in (('nboot', int), ('seed', int), ('fktaper', float), ('minfold', float),
                           ('cmin', float), ('cmax', float), ('nc', int), ('shift', float),
                           ('tallow', float), ('nbootc', int), ('tmin', float), ('vfac', float)):
            if name in opt:
                kw[name] = getnum(opt, name, None, kind)
        with tempfile.TemporaryDirectory(prefix='gb-refrhead-') as scratch, \
                cp.notes_on_stderr(PROG, False):
            name = files[0] if files else None
            src  = name if name not in (None, '-') else cp.Piped(lambda: open_input(None, scratch))
            res  = run(src, **kw)
            line = cliargs.stamp(PROG, opt, files)
            store.write(out, res['out'], history=line, pack=pack)
            for name in OUTPUTS:
                if opt.get(name) and name in res:
                    store.write(opt[name], res[name], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
