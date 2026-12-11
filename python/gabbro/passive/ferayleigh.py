# the fundamental Rayleigh mode of a layered column by finite elements, with its variational kernels.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_frame
#             fe_rayleigh.py, a maintainer's program; the Rayleigh
#             pencil after Lysmer (1970), Bulletin of the Seismological
#             Society of America 60(1):89-104, doi:10.1785/BSSA0600010089;
#             the root by Brent's method after Brent (1973), Algorithms
#             for Minimization without Derivatives, Prentice-Hall, ch. 4.
'''
The fundamental Rayleigh mode of a layered elastic column over a half
space by the finite-element method, and its variational sensitivity
kernels: docs/specs/joint-vs-v1.md sect. 3, solver=fe of the rayleigh
tool. An independent check of the kernel of surfwave.py, not its
replacement.

Displacements u_x = U(z) cos(kx - wt), u_z = W(z) sin(kx - wt);
Hamilton's principle on the depth integral gives the symmetric pencil

    (k^2 K2 + k K1 + K0) u = w^2 M u

with quadratic Lagrange elements (three nodes, consistent mass, three-
point Gauss quadrature, exact for these integrands), the free surface
natural and the base rigid, n_lam half-space S wavelengths below the
half-space top. The pencil is reduced once per frequency to a standard
symmetric problem through the Cholesky factor of the mass matrix,
M = L L': C(k) = L^-1 (k^2 K2 + k K1 + K0) L^-T, dense, whose lowest
eigenvalue numpy's eigvalsh gives; its vector u = L^-T y, with y the
lowest eigenvector of C(k), has u'Mu = 1. At a frequency the
fundamental is the k at which that eigenvalue equals w^2, found by
Brent's method (written out here) on a bracket that holds it. The group
velocity is variational, U = u'(2k K2 + K1)u / (2 w u'Mu), and so are
the kernels: at fixed k, d(w^2)/dp = u'(dA/dp - w^2 dM/dp)u / u'Mu per
element, turned into d ln c / d ln p at fixed w by (c/U) / (2 w^2), and
from (lambda, mu) to (Vp, Vs) at fixed density. Group kernels follow
from the phase kernels, K_U = K_c + (U/c) dK_c/d ln w (a central
difference in ln w on one mesh). Units: km, km/s, g/cm^3, Hz. numpy
only: each eigenvalue solve is dense, of order n^3 in the n unknowns
of the mesh.
'''
import numpy as np

PAR = {
    'ppw'      : 60.0,     # quadratic elements per local S wavelength in the layers and at the half-space top
    'ppw_deep' : 15.0,     # elements per half-space S wavelength at depth (the size grows to this)
    'grow'     :  1.05,    # growth of the element size with depth in the half space
    'n_lam'    :  6.0,     # depth of the rigid base below the half-space top [half-space S wavelengths]
    'eps_w'    :  1.0e-3,  # half step in ln w of the group kernel
    'c_lo_fac' :  0.80,    # bracket: the lowest phase velocity searched, times the slowest layer's Vs
    'xtol'     :  1.0e-14, # Brent tolerance on k, relative
    'maxit'    :  200,     # Brent's steps before the root counts as not found
}

## the quadratic element on [-1, 1]: nodes -1, 0, 1; three-point Gauss
_GX = np.array([-np.sqrt(0.6), 0.0, np.sqrt(0.6)])
_GW = np.array([5.0, 8.0, 5.0]) / 9.0
_N  = np.array([0.5 * _GX * (_GX - 1.0), 1.0 - _GX ** 2, 0.5 * _GX * (_GX + 1.0)])     # [shape, point]
_DN = np.array([_GX - 0.5, -2.0 * _GX, _GX + 0.5])                                    # d N / d xi


def elem_mats(h):
    '''int Na Nb dz, int Na' Nb' dz and int Na Nb' dz of one element of length h [km]'''
    nn = (h / 2.0) * np.einsum('ap,bp,p->ab', _N, _N, _GW)
    dd = (2.0 / h) * np.einsum('ap,bp,p->ab', _DN, _DN, _GW)
    nd = np.einsum('ap,bp,p->ab', _N, _DN, _GW)
    return nn, dd, nd


def build_mesh(th, vs, f, par=PAR):
    '''
    The element edges and the layer of each element at frequency f.

    Args:
        th  (array): thicknesses [km], the last the half space (its value unused)
        vs  (array): Vs [km/s] per layer
        f   (float): frequency [Hz]
        par (dict) : the mesh constants

    Returns:
        dict: edges [km] (ne + 1), layer (ne), z_hs, z_base [km]
    '''
    edges, layer = [0.0], []
    for j in range(len(th) - 1):
        n = max(1, int(np.ceil(th[j] / (vs[j] / f / par['ppw']))))
        edges += list(edges[-1] + th[j] * np.arange(1, n + 1) / n)
        layer += [j] * n
    z_hs   = edges[-1]
    lam    = vs[-1] / f
    z_base = z_hs + par['n_lam'] * lam
    h = min(lam / par['ppw'], (edges[-1] - edges[-2]) * par['grow'] if len(edges) > 1 else lam / par['ppw'])
    h = lam / par['ppw'] if len(th) == 1 else h
    while edges[-1] < z_base - 1e-12:
        h = min(h * par['grow'], lam / par['ppw_deep'])
        edges.append(min(edges[-1] + h, z_base))
        layer.append(len(th) - 1)
    return dict(edges=np.array(edges), layer=np.array(layer, int), z_hs=z_hs, z_base=z_base)


def assemble(mesh, vp, vs, rho):
    '''
    The global matrices K2, K1, K0 and M, dense, the rigid base's two
    unknowns (the last two) removed, the pencil reduced through the
    Cholesky factor L of M, and the per-element data of the kernels.

    Returns:
        dict: C2, C1, C0 (L^-1 K L^-T of each K), Li (L^-1), M; lam,
              mu, rho per element, nn, dd, nd (ne, 3, 3), dof (ne, 6;
              -1 for a removed unknown), ndof
    '''
    e, L  = mesh['edges'], mesh['layer']
    ne    = len(L)
    lam_e = rho[L] * (vp[L] ** 2 - 2.0 * vs[L] ** 2)
    mu_e  = rho[L] * vs[L] ** 2
    rho_e = rho[L]
    n_all = 2 * (2 * ne + 1)
    n     = n_all - 2
    NN, DD, ND = (np.array(a) for a in zip(*(elem_mats(e[i + 1] - e[i]) for i in range(ne))))
    nodes  = 2 * np.arange(ne)[:, None] + np.arange(3)
    du, dw = 2 * nodes, 2 * nodes + 1
    dof    = np.concatenate([du, dw], 1)
    dof    = np.where(dof < n, dof, -1)
    l, m, r = lam_e[:, None, None], mu_e[:, None, None], rho_e[:, None, None]
    k1    = -l * ND + m * ND.transpose(0, 2, 1)
    mats  = {key: np.zeros((n_all, n_all)) for key in ('K2', 'K1', 'K0', 'M')}
    for key, a, b, blk in (('M',  du, du, r * NN), ('M',  dw, dw, r * NN),
                           ('K2', du, du, (l + 2 * m) * NN), ('K2', dw, dw, m * NN),
                           ('K0', du, du, m * DD), ('K0', dw, dw, (l + 2 * m) * DD),
                           ('K1', du, dw, k1), ('K1', dw, du, k1.transpose(0, 2, 1))):
        np.add.at(mats[key], (a[:, :, None], b[:, None, :]), blk)
    M  = mats['M'][:n, :n]
    Li = np.linalg.inv(np.linalg.cholesky(M))
    red = {'C' + key[1]: Li @ mats[key][:n, :n] @ Li.T for key in ('K2', 'K1', 'K0')}
    return dict(red, Li=Li, M=M, lam=lam_e, mu=mu_e, rho=rho_e, nn=NN, dd=DD, nd=ND, dof=dof, ndof=n)


def lowest(sysm, k, vector=True):
    '''
    the lowest eigenvalue w^2 of the pencil at wavenumber k [1/km], and
    with vector its M-normalized vector
    '''
    C = (k * k) * sysm['C2'] + k * sysm['C1'] + sysm['C0']
    if not vector:
        return float(np.linalg.eigvalsh(C)[0])
    w2, y = np.linalg.eigh(C)
    u = sysm['Li'].T @ y[:, 0]
    u = u / np.sqrt(u @ (sysm['M'] @ u))
    return float(w2[0]), u


def brent(g, a, b, ga, gb, xtol, rtol, maxit):
    '''
    The zero of g between a and b, where g(a) = ga and g(b) = gb have
    opposite signs, by Brent's method: a step of inverse quadratic or
    linear interpolation when it falls well inside the bracket and
    shrinks fast enough, a bisection otherwise. Stops when half the
    bracket is within (xtol + rtol |x|) / 2 of the best point x.

    Returns:
        float: the zero

    Raises:
        ValueError: no zero within maxit steps
    '''
    c, gc = a, ga
    d = e = b - a
    for _ in range(maxit):
        if (gb > 0 and gc > 0) or (gb < 0 and gc < 0):
            c, gc = a, ga
            d = e = b - a
        if abs(gc) < abs(gb):
            a, b, c    = b, c, b
            ga, gb, gc = gb, gc, gb
        tol = 0.5 * (xtol + rtol * abs(b))
        half = 0.5 * (c - b)
        if gb == 0.0 or abs(half) <= tol:
            return b
        if abs(e) >= tol and abs(ga) > abs(gb):
            ## interpolate: linear through a and b, or inverse quadratic
            ## through a, b and c when the three differ
            s = gb / ga
            if a == c:
                p, q = 2.0 * half * s, 1.0 - s
            else:
                q, t = ga / gc, gb / gc
                p = s * (2.0 * half * q * (q - t) - (b - a) * (t - 1.0))
                q = (q - 1.0) * (t - 1.0) * (s - 1.0)
            q = -q if p > 0 else q
            p = abs(p)
            if 2.0 * p < min(3.0 * half * q - abs(tol * q), abs(e * q)):
                e, d = d, p / q
            else:
                d = e = half
        else:
            d = e = half
        a, ga = b, gb
        b += d if abs(d) > tol else (tol if half > 0 else -tol)
        gb = g(b)
    raise ValueError(f'Brent\'s method found no zero in {maxit} steps')


def root_k(sysm, w, vs, par=PAR):
    '''the wavenumber of the fundamental mode at angular frequency w (Brent on w0(k)^2 - w^2)'''
    k_lo = w / vs.max()
    k_hi = w / (par['c_lo_fac'] * vs.min())
    g    = lambda k: lowest(sysm, k, vector=False) - w * w
    g_lo, g_hi = g(k_lo), g(k_hi)
    if not (g_lo < 0 < g_hi):
        raise ValueError('the fundamental is not bracketed: g(k_lo) %.3g, g(k_hi) %.3g' % (g_lo, g_hi))
    return brent(g, k_lo, k_hi, g_lo, g_hi, par['xtol'] * k_hi, 4 * np.finfo(float).eps, par['maxit'])


def elem_forms(sysm, u):
    '''per element the forms of the vector: int U^2, W^2, U'^2, W'^2, U W', W U' '''
    d  = sysm['dof']
    uu = np.where(d >= 0, u[np.maximum(d, 0)], 0.0)
    U, W = uu[:, :3], uu[:, 3:]
    q = lambda a, B, b: np.einsum('ea,eab,eb->e', a, B, b)
    return dict(nnu=q(U, sysm['nn'], U), nnw=q(W, sysm['nn'], W), ddu=q(U, sysm['dd'], U), ddw=q(W, sysm['dd'], W),
                nd=q(U, sysm['nd'], W), dn=q(W, sysm['nd'], U))


def phase_kernels(sysm, mesh, w, k, u, nlay):
    '''
    The phase and group velocity and the variational phase kernels at
    (w, k) with vector u.

    Returns:
        dict: c, U [km/s], K_vp, K_vs, K_rho (nlay: d ln c / d ln p at fixed w, the other two fixed)
    '''
    q = elem_forms(sysm, u)
    l, m, r = sysm['lam'], sysm['mu'], sysm['rho']
    dl = k * k * q['nnu'] - 2.0 * k * q['nd'] + q['ddw']                                     # d(w^2) / d lambda
    dm = k * k * (2.0 * q['nnu'] + q['nnw']) + 2.0 * k * q['dn'] + q['ddu'] + 2.0 * q['ddw']  # d(w^2) / d mu
    dr = -w * w * (q['nnu'] + q['nnw'])                                                      # d(w^2) / d rho
    k2 = ((l + 2 * m) * q['nnu'] + m * q['nnw']).sum()
    k1 = (-2.0 * l * q['nd'] + 2.0 * m * q['dn']).sum()
    U  = (2.0 * k * k2 + k1) / (2.0 * w)
    c  = w / k
    fac = (c / U) / (2.0 * w * w)
    vp2, vs2 = (l + 2 * m) / r, m / r
    kvp = fac * 2.0 * r * vp2 * dl
    kvs = fac * 2.0 * r * vs2 * (dm - 2.0 * dl)
    krh = fac * (l * dl + m * dm + r * dr)
    agg = lambda a: np.bincount(mesh['layer'], weights=a, minlength=nlay)
    return dict(c=c, U=U, K_vp=agg(kvp), K_vs=agg(kvs), K_rho=agg(krh))


def solve(th, vp, vs, rho, f, par=PAR, group=False):
    '''
    The fundamental Rayleigh mode at frequency f and its kernels.

    Args:
        th, vp, vs, rho (array): the column (thicknesses [km] with the half space last, km/s, g/cm^3)
        f     (float): frequency [Hz]
        par   (dict) : the constants
        group (bool) : also the group kernels (two more roots at w exp(+-eps_w), one mesh)

    Returns:
        dict: f, c, U, k, K_vp, K_vs, K_rho (phase), and KU_vp, KU_vs, KU_rho when group; ndof
    '''
    th, vp, vs, rho = (np.asarray(a, float) for a in (th, vp, vs, rho))
    mesh = build_mesh(th, vs, f, par)
    sysm = assemble(mesh, vp, vs, rho)

    def at(w):
        k = root_k(sysm, w, vs, par)
        w2, u = lowest(sysm, k)
        return phase_kernels(sysm, mesh, np.sqrt(w2), k, u, len(th)), k
    w = 2.0 * np.pi * f
    out, k = at(w)
    out.update(f=f, k=k, ndof=sysm['ndof'])
    if group:
        e = par['eps_w']
        hi, _ = at(w * np.exp(e))
        lo, _ = at(w * np.exp(-e))
        for p in ('vp', 'vs', 'rho'):
            out['KU_' + p] = out['K_' + p] + (out['U'] / out['c']) * (hi['K_' + p] - lo['K_' + p]) / (2.0 * e)
    return out
