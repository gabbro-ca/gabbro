# the Rayleigh-wave kernel of a layered column: phase and group velocity, ellipticity, the H/V peak.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated January 2027.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  the motion-stress vector and the layer propagator after
#             Thomson (1950), Journal of Applied Physics 21(2):89-93,
#             doi:10.1063/1.1699629, Haskell (1953), Bulletin of the
#             Seismological Society of America 43(1):17-34,
#             doi:10.1785/BSSA0430010017, and Aki and Richards (2002),
#             Quantitative Seismology, ch. 7; the propagation of the
#             second compound (delta) matrix after Dunkin (1965),
#             Bulletin of the Seismological Society of America
#             55(2):335-358, doi:10.1785/BSSA0550020335; the H/V peak
#             of the ellipticity after Girard (2026), Kilauea_ambient
#             REV2 c17_joint/invert_volume.py, a maintainer's program.
'''
the Rayleigh-wave kernel of a layered column over a half space
(docs/specs/joint-vs-v1.md sect. 2). numpy only.

The motion-stress vector (U, W, T, N) of a P-SV wave
u_x = U exp(i(kx - wt)), u_z = i W exp(i(kx - wt)) obeys a real
system dy/dz = A y in each homogeneous layer (z down). The propagator
of a layer of thickness s, expm(-A s) upward, is written by
Cayley-Hamilton from cosh and sinh of the two vertical wavenumbers
(cos and sin where a wave propagates), with the stresses scaled by
the half space's rigidity times k so that every entry of A is of the
size of k. The two solutions that decay into the half space span a
plane, carried upward as its six 2 x 2 minors (the second compound,
Dunkin's delta matrix) through sublayers short enough that no step
grows by more than e^smax, each step rescaled by a positive number.
The free surface asks that the stress minor (T, N) vanish: that minor
is the secular function, real and continuous in c, and its roots
counted from below are the modes. At a root the surface displacement
of the null vector gives the ellipticity U/W from two minors.

Units inside: km, km/s, g/cm^3, Hz.
'''
import numpy as np

## the six index pairs of the second compound, in this order
PAIRS = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))

DEFAULTS = {
    'dc'    : 0.005,    # relative step of the root scan in c
    'c_lo'  : 0.85,     # the scan starts at c_lo times the least Vs
    'smax'  : 2.0,      # largest growth exponent of one propagation step
    'ftol'  : 1e-12,    # relative bracket width the bisection stops at
    'chunk' : 64,       # scan points evaluated per pass
    'dfg'   : 1e-4,     # relative frequency step of the group velocity
}


def columns(th, vp, vs, rho):
    '''
    one or more columns as float arrays of shape (M, nl), checked.

    Args:
        th  (array): thicknesses [km], the last (the half space) ignored
        vp  (array): P velocity [km/s] per layer
        vs  (array): S velocity [km/s] per layer
        rho (array): density [g/cm^3] per layer

    Returns:
        dict: th, vp, vs, rho, each (M, nl); a 1-D input is one column
    '''
    arr = [np.atleast_2d(np.asarray(a, dtype=np.float64)) for a in (th, vp, vs, rho)]
    th, vp, vs, rho = np.broadcast_arrays(*arr)
    if th.shape[1] < 1:
        raise ValueError('a column needs at least the half space')
    if np.any(vs <= 0) or np.any(rho <= 0) or np.any(vp <= vs * np.sqrt(4.0 / 3.0)):
        raise ValueError('every layer needs vs > 0, rho > 0 and vp > sqrt(4/3) vs')
    if th.shape[1] > 1 and np.any(th[:, :-1] <= 0):
        raise ValueError('every finite layer needs a positive thickness')
    return dict(th=th, vp=vp, vs=vs, rho=rho)


def _ch_sh(x, s):
    '''
    cosh(sqrt(x) s) and sinh(sqrt(x) s) / sqrt(x), entire in x (cos and
    sin / x^(1/2) where x < 0), for real arrays x and s.
    '''
    a  = np.sqrt(np.abs(x)) * s
    ev = x >= 0
    ch = np.where(ev, np.cosh(np.where(ev, a, 0.0)), np.cos(np.where(ev, 0.0, a)))
    sn = np.where(ev, np.sinh(np.where(ev, a, 0.0)), np.sin(np.where(ev, 0.0, a)))
    r  = np.where(a > 0, sn / np.where(a > 0, a, 1.0), 1.0)
    return ch, r * s


def _amat(k, w, vp, vs, rho, mu0):
    '''
    the scaled system matrix A (N, 4, 4) of one layer for wavenumbers k
    [1/km] and angular frequencies w [rad/s]; stresses over (mu0 k).
    '''
    mu  = rho * vs * vs
    lam = rho * vp * vp - 2.0 * mu
    l2m = lam + 2.0 * mu
    zt  = 4.0 * mu * (lam + mu) / l2m
    sc  = mu0 * k
    A   = np.zeros(k.shape + (4, 4))
    A[..., 0, 1] = k
    A[..., 0, 2] = sc / mu
    A[..., 1, 0] = -k * lam / l2m
    A[..., 1, 3] = sc / l2m
    A[..., 2, 0] = (k * k * zt - rho * w * w) / sc
    A[..., 2, 3] = k * lam / l2m
    A[..., 3, 1] = -rho * w * w / sc
    A[..., 3, 2] = -k
    return A


## the rows and columns of the second compound as index arrays
_I = np.array([[p[0] for q in PAIRS] for p in PAIRS])
_J = np.array([[p[1] for q in PAIRS] for p in PAIRS])
_K = np.array([[q[0] for q in PAIRS] for p in PAIRS])
_L = np.array([[q[1] for q in PAIRS] for p in PAIRS])


def _compound(P):
    '''the second compound (N, 6, 6) of a batch of 4 x 4 matrices'''
    return P[..., _I, _K] * P[..., _J, _L] - P[..., _I, _L] * P[..., _J, _K]


def _wedge(a, b):
    '''the six minors of the 4 x 2 matrix [a b] (N, 6)'''
    return np.stack([a[..., i] * b[..., j] - a[..., j] * b[..., i] for i, j in PAIRS], axis=-1)


def _halfspace(k, w, vp, vs, rho, mu0):
    '''
    the two solutions decaying into the half space, scaled as A is, as
    their six minors; P is (k, na, -2 mu k na, rho w^2 - 2 mu k^2) and S
    (nb, k, -mu (k^2 + nb^2), -2 mu k nb), na and nb the vertical
    decay rates [1/km].
    '''
    mu = rho * vs * vs
    na = np.sqrt(np.maximum(k * k - (w / vp) ** 2, 0.0))
    nb = np.sqrt(np.maximum(k * k - (w / vs) ** 2, 0.0))
    sc = mu0 * k
    ep = np.stack([k, na, -2.0 * mu * k * na / sc, (rho * w * w - 2.0 * mu * k * k) / sc], axis=-1)
    es = np.stack([nb, k, -mu * (k * k + nb * nb) / sc, -2.0 * mu * k * nb / sc], axis=-1)
    m  = _wedge(ep, es)
    return m / np.abs(m).max(axis=-1, keepdims=True)


def _step(k, w, vp, vs, rho, mu0, s):
    '''
    the compound propagator (N, 6, 6) of a step s [km] upward in one
    layer, from cosh and sinh of its two vertical wavenumbers.
    '''
    x  = k * k - (w / vp) ** 2             # [1/km^2] P decay rate squared
    y  = k * k - (w / vs) ** 2             # [1/km^2] S decay rate squared
    cx, sx = _ch_sh(x, s)
    cy, sy = _ch_sh(y, s)
    d  = x - y                             # > 0: vp > vs
    c2 = (cx - cy) / d
    c0 = cx - c2 * x
    s3 = (sx - sy) / d
    s1 = sx - s3 * x
    A  = _amat(k, w, vp, vs, rho, mu0)
    A2 = A @ A
    eye = np.eye(4)
    P  = c0[:, None, None] * eye - s1[:, None, None] * A + A2 @ (c2[:, None, None] * eye - s3[:, None, None] * A)
    return _compound(P)


def surface_minors(f, c, cols, mi, smax=DEFAULTS['smax']):
    '''
    the six minors of the decaying plane at the free surface, one row per
    point (f, c) of column mi, normalised to unit largest magnitude.

    Args:
        f    (array): frequencies [Hz], (N,)
        c    (array): phase velocities [km/s], below the half space's Vs
        cols (dict) : columns() output
        mi   (array): the column of each point, (N,) int
        smax (float): largest growth exponent of one step

    Returns:
        array: (N, 6) minors in the order of PAIRS; the secular
               function is column 5, the (T, N) minor
    '''
    th, vp, vs, rho = (cols[q][mi] for q in ('th', 'vp', 'vs', 'rho'))
    w   = 2.0 * np.pi * f
    k   = w / c
    mu0 = rho[:, -1] * vs[:, -1] ** 2
    m   = _halfspace(k, w, vp[:, -1], vs[:, -1], rho[:, -1], mu0)
    for j in range(vs.shape[1] - 2, -1, -1):
        g  = (np.sqrt(np.maximum(k * k - (w / vp[:, j]) ** 2, 0.0)) * th[:, j]).max()
        ns = max(1, int(np.ceil(g / smax)))
        C  = _step(k, w, vp[:, j], vs[:, j], rho[:, j], mu0, th[:, j] / ns)
        for _ in range(ns):
            m = np.einsum('nij,nj->ni', C, m)
            m = m / np.abs(m).max(axis=-1, keepdims=True)
    return m


def secular(f, c, cols, mi, smax=DEFAULTS['smax']):
    '''the secular function at the points (f, c) of columns mi: zero on a Rayleigh mode'''
    return surface_minors(f, c, cols, mi, smax)[:, 5]


def _angles(m):
    '''
    the turning of the decaying plane from its six minors: the argument
    of det(X + iY), X its displacements and Y its stresses, and the sum
    of the plane's two angles to the stress-free one, each in [0, pi).
    The two differ by a whole number of pi.
    '''
    a, b, c = m[:, 0], m[:, 2] - m[:, 3], m[:, 5]
    ## det(X cos p + Y sin p) = a cos^2 p + b sin p cos p + c sin^2 p is
    ## zero at two p, a quarter turn from the two angles
    r  = np.hypot(0.5 * (a - c), 0.5 * b)
    p0 = np.arctan2(0.5 * b, 0.5 * (a - c))
    h  = np.arccos(np.clip(-0.5 * (a + c) / np.where(r > 0, r, 1.0), -1.0, 1.0))
    al = sum(np.mod(0.5 * (p0 + q * h) - 0.5 * np.pi, np.pi) for q in (1.0, -1.0))
    return np.arctan2(b, a - c), al


def modes_below(f, c, cols, mi, phmax=0.2, gmax=0.5):
    '''
    the number of modes whose phase velocity is below c at every point,
    without a search in c: the plane of the two decaying solutions is
    Lagrangian (m02 + m13 = 0), and a mode is passed each time one of
    its two angles passes the stress-free plane on the way up. The sum
    of the angles is followed through steps of at most phmax radians of
    S phase and gmax of P growth, so the count is a whole number that no
    spacing of the modes can spoil. The half space alone has one, its
    Rayleigh wave.

    Args:
        f, c, cols, mi: as in surface_minors, c off a root
        phmax (float) : [rad] largest S phase of one step
        gmax  (float) : largest P growth exponent of one step

    Returns:
        array: (N,) int
    '''
    th, vp, vs, rho = (cols[q][mi] for q in ('th', 'vp', 'vs', 'rho'))
    w   = 2.0 * np.pi * f
    k   = w / c
    mu0 = rho[:, -1] * vs[:, -1] ** 2
    m   = _halfspace(k, w, vp[:, -1], vs[:, -1], rho[:, -1], mu0)
    n   = (m[:, 5] < 0).astype(int)
    a, al0 = _angles(m)
    al, turn = al0, np.zeros(len(f))
    for j in range(vs.shape[1] - 2, -1, -1):
        gp = (np.sqrt(np.maximum(k * k - (w / vp[:, j]) ** 2, 0.0)) * th[:, j]).max()
        ps = (np.sqrt(np.maximum((w / vs[:, j]) ** 2 - k * k, 0.0)) * th[:, j]).max()
        ns = max(1, int(np.ceil(max(gp / gmax, ps / phmax))))
        C  = _step(k, w, vp[:, j], vs[:, j], rho[:, j], mu0, th[:, j] / ns)
        for _ in range(ns):
            m    = np.einsum('nij,nj->ni', C, m)
            m    = m / np.abs(m).max(axis=-1, keepdims=True)
            b, al = _angles(m)
            turn = turn + np.mod(b - a + np.pi, 2.0 * np.pi) - np.pi
            a    = b
    return n + np.rint((turn - (al - al0)) / np.pi).astype(int)


def miscounted(f, c, cols, mi, mode, rel=1e-6):
    '''
    whether the scan of roots() took another mode for the one asked for:
    where the modes below c (1 + rel) are not mode + 1, or, where c is
    nan, where more than mode of them lie below the half space's Vs. Two
    modes inside one step of dc are both passed over, and it is so then.
    '''
    top  = cols['vs'][mi, -1] * (1.0 - 1e-9)
    have = np.isfinite(c)
    n    = modes_below(f, np.where(have, np.minimum(np.where(have, c, 1.0) * (1.0 + rel), top), top), cols, mi)
    return np.where(have, n != mode + 1, n > mode)


def _bisect(f, lo, hi, flo, fhi, cols, mi, par):
    '''
    the root in each bracket (lo, hi) of the secular function, flo and
    fhi its values at the ends; Illinois false position with a bisection
    every fourth step, to a relative width of ftol.
    '''
    lo, hi, flo, fhi = lo.copy(), hi.copy(), flo.copy(), fhi.copy()
    side = np.zeros(len(f), int)
    act  = np.arange(len(f))
    for it in range(200):
        act = act[hi[act] - lo[act] > par['ftol'] * hi[act]]
        if len(act) == 0:
            break
        a, b, fa, fb = lo[act], hi[act], flo[act], fhi[act]
        x   = np.where(fb != fa, b - fb * (b - a) / np.where(fb != fa, fb - fa, 1.0), 0.5 * (a + b))
        bad = ~((x > a) & (x < b)) | (it % 4 == 3)
        x   = np.where(bad, 0.5 * (a + b), x)
        fx  = secular(f[act], x, cols, mi[act], par['smax'])
        left = np.sign(fx) == np.sign(fa)
        ## the Illinois step: halve the value kept on the side that stays
        sd  = side[act]
        flo[act] = np.where(left, fx, np.where(sd == -1, 0.5 * fa, fa))
        fhi[act] = np.where(left, np.where(sd == 1, 0.5 * fb, fb), fx)
        side[act] = np.where(left, 1, -1)
        lo[act] = np.where(left, x, a)
        hi[act] = np.where(left, b, x)
    return 0.5 * (lo + hi)


def _scan(f, cols, mi, mode, par):
    '''
    the root of the given mode at every point by a scan upward in c from
    c_lo times the column's least Vs to its half space's Vs on steps of
    dc, counting sign changes, then refined; nan where fewer than
    mode + 1 roots lie below the half space's Vs.
    '''
    n    = len(f)
    out  = np.full(n, np.nan)
    if n == 0:
        return out
    c0   = par['c_lo'] * cols['vs'][mi].min(axis=1)
    c1   = cols['vs'][mi, -1] * (1.0 - 1e-9)
    nmax = np.ceil(np.log(np.maximum(c1 / c0, 1.0)) / np.log1p(par['dc'])).astype(int) + 1
    cnt  = np.zeros(n, int)
    lo, hi, flo, fhi = (np.full(n, np.nan) for _ in range(4))
    act  = np.flatnonzero(c0 < c1)
    prev = np.full(n, np.nan)
    if len(act):
        prev[act] = secular(f[act], c0[act], cols, mi[act], par['smax'])
    j0   = 1
    while len(act):
        seg  = np.arange(j0, j0 + par['chunk'])
        cc   = np.minimum(c0[act, None] * (1.0 + par['dc']) ** seg[None, :], c1[act, None])
        val  = secular(np.repeat(f[act], len(seg)), cc.ravel(), cols, np.repeat(mi[act], len(seg)), par['smax']).reshape(len(act), len(seg))
        ext  = np.column_stack([prev[act], val])
        cext = np.column_stack([np.where(j0 == 1, c0[act], c0[act] * (1.0 + par['dc']) ** (j0 - 1)), cc])
        live = seg[None, :] <= nmax[act, None]
        chg  = (np.sign(ext[:, :-1]) * np.sign(ext[:, 1:]) < 0) & live
        csum = np.cumsum(chg, axis=1) + cnt[act, None]
        hit  = chg & (csum == mode + 1)
        got  = hit.any(axis=1)
        if got.any():
            q = np.argmax(hit[got], axis=1)
            g = act[got]
            r = np.arange(len(act))[got]
            lo[g], hi[g]   = cext[r, q], cext[r, q + 1]
            flo[g], fhi[g] = ext[r, q], ext[r, q + 1]
        cnt[act] = csum[:, -1]
        prev[act] = val[:, -1]
        done = got | (j0 + par['chunk'] > nmax[act])
        act  = act[~done]
        j0  += par['chunk']
    ok = np.isfinite(lo)
    if ok.any():
        out[ok] = _bisect(f[ok], lo[ok], hi[ok], flo[ok], fhi[ok], cols, mi[ok], par)
    return out


def _local(f, cols, mi, guess, par, rel=0.02):
    '''
    the root nearest guess at every point, bracketed within guess
    (1 -+ rel), the bracket widened twice; nan where none is found.
    '''
    out  = np.full(len(f), np.nan)
    cmax = cols['vs'][mi, -1] * (1.0 - 1e-9)
    for r in (rel, 2.0 * rel, 4.0 * rel):
        need = np.flatnonzero(np.isnan(out) & np.isfinite(guess) & (guess < cmax))
        if len(need) == 0:
            break
        lo  = guess[need] * (1.0 - r)
        hi  = np.minimum(guess[need] * (1.0 + r), cmax[need])
        flo = secular(f[need], lo, cols, mi[need], par['smax'])
        fhi = secular(f[need], hi, cols, mi[need], par['smax'])
        ok  = np.sign(flo) * np.sign(fhi) < 0
        if ok.any():
            idx = need[ok]
            out[idx] = _bisect(f[idx], lo[ok], hi[ok], flo[ok], fhi[ok], cols, mi[idx], par)
    return out


def roots(f, cols, mi, mode=0, guess=None, par=None):
    '''
    the Rayleigh phase velocity of one mode at points (f, column).

    Args:
        f     (array): frequencies [Hz], (N,)
        cols  (dict) : columns() output
        mi    (array): the column of each point, (N,) int
        mode  (int)  : 0 the fundamental, 1 the first higher mode, ...
        guess (array): a phase velocity near the root per point (nan:
                       none); the root nearest it is taken, which is the
                       same mode only when the guess comes from a nearby
                       column of the same mode (a finite-difference step),
                       and the scan where none lies near it
        par   (dict) : DEFAULTS overrides

    Returns:
        array: phase velocity [km/s]; nan where the mode has no root
               below the half space's Vs
    '''
    p  = dict(DEFAULTS, **(par or {}))
    f  = np.asarray(f, dtype=np.float64).ravel()
    mi = np.asarray(mi, dtype=int).ravel()
    out = np.full(len(f), np.nan)
    todo = np.ones(len(f), bool)
    if guess is not None:
        guess = np.asarray(guess, dtype=np.float64).ravel()
        has   = np.isfinite(guess)
        if has.any():
            idx = np.flatnonzero(has)
            out[idx] = _local(f[idx], cols, mi[idx], guess[idx], p)
        ## a guided root that fails goes to the scan, as a point without a guess does
        todo = ~has | np.isnan(out)
    idx = np.flatnonzero(todo)
    if len(idx):
        out[idx] = _scan(f[idx], cols, mi[idx], mode, p)
    return out


def phase_velocity(f, th, vp, vs, rho, mode=0, par=None):
    '''
    the Rayleigh phase velocity of one mode of one column at every
    frequency.

    Args:
        f    (array): frequencies [Hz]
        th, vp, vs, rho (array): the column [km, km/s, g/cm^3], the last
                     layer the half space
        mode (int)  : 0 the fundamental, 1 the first higher mode, ...
        par  (dict) : DEFAULTS overrides

    Returns:
        array: phase velocity [km/s]; nan where the mode has no root
               below the half space's Vs
    '''
    cols = columns(th, vp, vs, rho)
    f    = np.atleast_1d(np.asarray(f, dtype=np.float64))
    return roots(f, cols, np.zeros(len(f), int), mode, par=par)


def group_from_phase(f, c, cols, mi, par=None):
    '''
    the group velocity dw/dk at points whose phase velocity c is known,
    by the centred difference of k = w / c over f (1 -+ dfg), the roots
    at the side steps found next to c.

    Returns:
        array: group velocity [km/s]; nan where c is nan or a side step
               has no root
    '''
    p  = dict(DEFAULTS, **(par or {}))
    h  = p['dfg']
    fm, fp = f * (1.0 - h), f * (1.0 + h)
    cm = _local(fm, cols, mi, c, p)
    cp = _local(fp, cols, mi, c, p)
    with np.errstate(invalid='ignore', divide='ignore'):
        return (fp - fm) / (fp / cp - fm / cm)


def group_velocity(f, th, vp, vs, rho, mode=0, par=None):
    '''
    the Rayleigh group velocity dw/dk of one mode of one column at every
    frequency.

    Returns:
        array: group velocity [km/s]; nan where the mode is absent
    '''
    cols = columns(th, vp, vs, rho)
    f    = np.atleast_1d(np.asarray(f, dtype=np.float64))
    mi   = np.zeros(len(f), int)
    c    = roots(f, cols, mi, mode, par=par)
    return group_from_phase(f, c, cols, mi, par)


def ellipticity_at(f, c, cols, mi, par=None):
    '''
    the ellipticity U/W at the surface at points whose fundamental phase
    velocity c is known: the horizontal over the vertical displacement
    amplitude, signed (the vertical leads by a quarter cycle), its
    magnitude the H/V ratio; nan where c is nan.
    '''
    p   = dict(DEFAULTS, **(par or {}))
    out = np.full(len(f), np.nan)
    ok  = np.isfinite(c)
    if not ok.any():
        return out
    m   = surface_minors(f[ok], c[ok], cols, mi[ok], p['smax'])
    ## the null vector of the T row gives (m02, m12), of the N row (m03,
    ## m13); at a root they agree, and the T row is used unless its pair
    ## vanishes beside the N row's
    use3 = np.abs(m[:, 1]) + np.abs(m[:, 3]) < 1e-6 * (np.abs(m[:, 2]) + np.abs(m[:, 4]))
    u    = np.where(use3, m[:, 2], m[:, 1])
    wz   = np.where(use3, m[:, 4], m[:, 3])
    with np.errstate(divide='ignore', invalid='ignore'):
        out[ok] = u / wz
    return out


def ellipticity(f, th, vp, vs, rho, par=None):
    '''
    the ellipticity U/W of the fundamental mode of one column at every
    frequency (ellipticity_at).
    '''
    cols = columns(th, vp, vs, rho)
    f    = np.atleast_1d(np.asarray(f, dtype=np.float64))
    mi   = np.zeros(len(f), int)
    return ellipticity_at(f, roots(f, cols, mi, 0, par=par), cols, mi, par)


def peak_of(fe, el):
    '''
    the frequency of the largest |el| on a log-spaced grid fe, refined by
    a parabola in log f through the log magnitudes about the largest
    sample (the sample itself on the ends of the grid); the samples
    without a value are dropped first, and the parabola's step is the
    grid's first step.

    Returns:
        float: [Hz] the peak; nan when fewer than three samples remain
    '''
    el = np.abs(el)
    ok = np.isfinite(el) & (el > 0)
    f, el = fe[ok], el[ok]
    if len(el) < 3:
        return np.nan
    i = int(np.argmax(el))
    if 0 < i < len(f) - 1:
        y0, y1, y2 = np.log(el[i - 1]), np.log(el[i]), np.log(el[i + 1])
        den = y0 - 2.0 * y1 + y2
        d   = 0.5 * (y0 - y2) / den if den != 0 else 0.0
        return float(np.exp(np.log(f[i]) + d * (np.log(f[1]) - np.log(f[0]))))
    return float(f[i])


def hv_peak(th, vp, vs, rho, f_lo, f_hi, ne, par=None):
    '''
    the H/V peak of one column: the frequency of the largest
    |ellipticity| of the fundamental mode on ne log-spaced frequencies
    from f_lo to f_hi (peak_of).

    Returns:
        float: [Hz] the peak; nan when fewer than three frequencies carry
               the mode
    '''
    fe = np.exp(np.linspace(np.log(f_lo), np.log(f_hi), int(ne)))
    return peak_of(fe, ellipticity(fe, th, vp, vs, rho, par))


def gardner(vp, a=0.31, b=0.25):
    '''Gardner density [g/cm^3] from Vp [km/s]: a (Vp [m/s]) ** b'''
    return a * (np.asarray(vp, dtype=np.float64) * 1000.0) ** b


def refraction_average(th, v, depth, pm=1, th_deep=0.4):
    '''
    the refraction datum of a column: the thickness-weighted mean of v
    over the layer holding depth and pm layers either side, the half
    space weighted as one layer of th_deep.

    Args:
        th    (array): thicknesses [km], the half space last
        v     (array): velocity per layer [km/s] (Vp for a P datum)
        depth (float): [km] the refractor depth below the surface
        pm    (int)  : layers either side
        th_deep (float): [km] the weight of the half space

    Returns:
        float: [km/s] the mean
    '''
    th = np.asarray(th, dtype=np.float64)
    v  = np.asarray(v, dtype=np.float64)
    zt = np.cumsum(th)
    i  = int(np.clip(np.searchsorted(zt, depth, side='right'), 0, len(v) - 1))
    lo, hi = max(i - pm, 0), min(i + pm, len(v) - 1)
    w  = th[lo:hi + 1].copy()
    w[-1] = min(w[-1], th_deep)
    return float((w * v[lo:hi + 1]).sum() / w.sum())
