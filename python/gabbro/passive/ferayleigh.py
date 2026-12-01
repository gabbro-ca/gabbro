# the fundamental Rayleigh mode of a layered column by finite elements, with its variational kernels.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_frame
#             fe_rayleigh.py, a maintainer's program; the Rayleigh
#             pencil after Lysmer (1970), Bulletin of the Seismological
#             Society of America 60(1):89-104, doi:10.1785/BSSA0600010089.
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
half-space top. At a frequency the fundamental is the k at which the
lowest eigenvalue of the pencil equals w^2 (Brent's method on a bracket
that holds it). The group velocity is variational,
U = u'(2k K2 + K1)u / (2 w u'Mu), and so are the kernels: at fixed k,
d(w^2)/dp = u'(dA/dp - w^2 dM/dp)u / u'Mu per element, turned into
d ln c / d ln p at fixed w by (c/U) / (2 w^2), and from (lambda, mu) to
(Vp, Vs) at fixed density. Group kernels follow from the phase kernels,
K_U = K_c + (U/c) dK_c/d ln w (a central difference in ln w on one
mesh). Units: km, km/s, g/cm^3, Hz. numpy and scipy.
'''
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.optimize import brentq

PAR = {
    'ppw'      : 60.0,     # quadratic elements per local S wavelength in the layers and at the half-space top
    'ppw_deep' : 15.0,     # elements per half-space S wavelength at depth (the size grows to this)
    'grow'     :  1.05,    # growth of the element size with depth in the half space
    'n_lam'    :  6.0,     # depth of the rigid base below the half-space top [half-space S wavelengths]
    'eps_w'    :  1.0e-3,  # half step in ln w of the group kernel
    'c_lo_fac' :  0.80,    # bracket: the lowest phase velocity searched, times the slowest layer's Vs
    'xtol'     :  1.0e-14, # Brent tolerance on k, relative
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
    The global matrices K2, K1, K0, M (the rigid base's two unknowns
    removed) and the per-element data of the kernels.

    Returns:
        dict: K2, K1, K0, M (csr), lam, mu, rho per element, nn, dd, nd
              (ne, 3, 3), dof (ne, 6; -1 for a removed unknown), ndof
    '''
    e, L = mesh['edges'], mesh['layer']
    ne   = len(L)
    lam_e = rho[L] * (vp[L] ** 2 - 2.0 * vs[L] ** 2)
    mu_e  = rho[L] * vs[L] ** 2
    rho_e = rho[L]
    ndof_all = 2 * (2 * ne + 1)
    keep = np.ones(ndof_all, bool)
    keep[[ndof_all - 2, ndof_all - 1]] = False
    newi = -np.ones(ndof_all, int)
    newi[keep] = np.arange(keep.sum())
    rows = {k: [] for k in ('K2', 'K1', 'K0', 'M')}
    cols = {k: [] for k in rows}
    vals = {k: [] for k in rows}
    NN, DD, ND = np.zeros((ne, 3, 3)), np.zeros((ne, 3, 3)), np.zeros((ne, 3, 3))
    DOF = np.zeros((ne, 6), int)
    for i in range(ne):
        nn, dd, nd = elem_mats(e[i + 1] - e[i])
        NN[i], DD[i], ND[i] = nn, dd, nd
        nodes  = 2 * i + np.arange(3)
        du, dw = newi[2 * nodes], newi[2 * nodes + 1]
        DOF[i] = np.r_[du, dw]
        l, m, r = lam_e[i], mu_e[i], rho_e[i]
        blocks = (('M',  du, du, r * nn), ('M',  dw, dw, r * nn),
                  ('K2', du, du, (l + 2 * m) * nn), ('K2', dw, dw, m * nn),
                  ('K0', du, du, m * dd), ('K0', dw, dw, (l + 2 * m) * dd),
                  ('K1', du, dw, -l * nd + m * nd.T), ('K1', dw, du, (-l * nd + m * nd.T).T))
        for key, a, b, blk in blocks:
            for ia in range(3):
                for ib in range(3):
                    if a[ia] < 0 or b[ib] < 0:
                        continue
                    rows[key].append(a[ia])
                    cols[key].append(b[ib])
                    vals[key].append(blk[ia, ib])
    n    = int(keep.sum())
    mats = {k: sp.csr_matrix((vals[k], (rows[k], cols[k])), shape=(n, n)) for k in rows}
    return dict(mats, lam=lam_e, mu=mu_e, rho=rho_e, nn=NN, dd=DD, nd=ND, dof=DOF, ndof=n)


def lowest(sysm, k):
    '''the lowest eigenvalue w^2 of the pencil at wavenumber k [1/km] and its M-normalized vector'''
    A = (k * k) * sysm['K2'] + k * sysm['K1'] + sysm['K0']
    w2, v = spla.eigsh(A.tocsc(), k=1, M=sysm['M'].tocsc(), sigma=0.0, which='LM')
    u = v[:, 0]
    u = u / np.sqrt(u @ (sysm['M'] @ u))
    return float(w2[0]), u


def root_k(sysm, w, vs, par=PAR):
    '''the wavenumber of the fundamental mode at angular frequency w (Brent on w0(k)^2 - w^2)'''
    k_lo = w / vs.max()
    k_hi = w / (par['c_lo_fac'] * vs.min())
    g    = lambda k: lowest(sysm, k)[0] - w * w
    g_lo, g_hi = g(k_lo), g(k_hi)
    if not (g_lo < 0 < g_hi):
        raise ValueError('the fundamental is not bracketed: g(k_lo) %.3g, g(k_hi) %.3g' % (g_lo, g_hi))
    return brentq(g, k_lo, k_hi, xtol=par['xtol'] * k_hi, rtol=4 * np.finfo(float).eps, maxiter=200)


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
