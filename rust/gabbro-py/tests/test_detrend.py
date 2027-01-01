# tests of the detrend binding: numpy references for the spline through smoothed knots and the Gaussian running mean, float and double, and its refusals.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the detrend binding: numpy references for the spline through smoothed knots and the Gaussian running mean, float and double, and its refusals.'''
import numpy as np
import pytest

import gabbro_rs as g

D = 0.5


def extend(v, h):
    '''v with h samples at each end along the least-squares line through the h + 1 samples nearest that end.'''
    n, m = len(v), min(h + 1, len(v))
    out = np.empty(n + 2 * h)
    out[h:h + n] = v
    if h:
        for i0, idx in ((0, np.arange(-h, 0)), (n - m, np.arange(n, n + h))):
            b, a = np.polyfit(np.arange(i0, i0 + m, dtype=float), v[i0:i0 + m], 1)
            out[idx + h] = a + b * idx
    return out


def spline_trend(y, ks, sig):
    '''one pass: the natural cubic spline through the Gaussian means at knots every ks samples (ks whole).'''
    n = len(y)
    kx = np.arange(0, n, ks, dtype=float)
    if kx[-1] != n - 1:
        kx = np.append(kx, n - 1)
    h = int(np.ceil(3 * sig))
    xe = np.arange(n + 2 * h, dtype=float)
    w = np.exp(-0.5 * ((xe[:, None] - (kx + h)) / sig) ** 2)
    w[np.abs(xe[:, None] - (kx + h)) > 3 * sig] = 0
    ky = (w * extend(y, h)[:, None]).sum(0) / w.sum(0)
    m, hk = len(kx), np.diff(kx)
    A, rhs = np.zeros((m, m)), np.zeros(m)
    A[0, 0] = A[-1, -1] = 1
    for i in range(1, m - 1):
        A[i, i - 1:i + 2] = hk[i - 1], 2 * (hk[i - 1] + hk[i]), hk[i]
        rhs[i] = 6 * ((ky[i + 1] - ky[i]) / hk[i] - (ky[i] - ky[i - 1]) / hk[i - 1])
    M = np.linalg.solve(A, rhs)
    x = np.arange(n, dtype=float)
    s = np.clip(np.searchsorted(kx, x, side='right') - 1, 0, m - 2)
    t = kx[s + 1] - kx[s]
    a, b = (kx[s + 1] - x) / t, (x - kx[s]) / t
    return a * ky[s] + b * ky[s + 1] + ((a ** 3 - a) * M[s] + (b ** 3 - b) * M[s + 1]) * t ** 2 / 6


def gauss_trend(y, sig):
    h = int(np.ceil(3 * sig))
    k = np.exp(-0.5 * (np.arange(-h, h + 1) / sig) ** 2)
    return np.convolve(extend(y, h), k / k.sum(), mode='valid')


def traces(n, dt):
    t = np.arange(n) * D
    rng = np.random.default_rng(5)
    return np.stack([3 * np.sin(2 * np.pi * t / 400 + k) + 0.02 * t + 0.3 * rng.standard_normal(n) for k in range(3)]).astype(dt)


@pytest.mark.parametrize("n", [600, 601])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-4), (np.float64, 1e-11)])
def test_spline_matches_numpy(n, dt, tol):
    x = traces(n, dt)
    ref = np.stack([r - spline_trend(r.astype(float), 60, 30) for r in x])
    y = g.detrend(x, d={1: D}, knot=30)
    assert y.dtype == dt
    np.testing.assert_allclose(y, ref, atol=tol * np.abs(x).max())


@pytest.mark.parametrize("n", [600, 601])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-4), (np.float64, 1e-11)])
def test_gauss_matches_numpy(n, dt, tol):
    x = traces(n, dt)
    ref = np.stack([gauss_trend(r.astype(float), 25 / D) for r in x])
    y = g.detrend(x, d={1: D}, type="gauss", smooth=25, no_subtract=True)
    assert y.dtype == dt
    np.testing.assert_allclose(y, ref, atol=tol * np.abs(x).max())


@pytest.mark.parametrize("kw", [dict(knot=30), dict(knot=17.3, smooth=0), dict(type="gauss", smooth=15)])
def test_a_line_comes_off_exactly(kw):
    line = (0.01 * np.arange(600) * D + 3.0)[None, :]
    assert np.abs(g.detrend(line, d={1: D}, **kw)).max() < 1e-9


def test_passes_add_up_to_the_trend():
    x = traces(600, np.float64)
    kw = dict(d={1: D}, knot=30, npass=3, conv=0)
    np.testing.assert_allclose(g.detrend(x, **kw) + g.detrend(x, no_subtract=True, **kw), x, atol=1e-12)


@pytest.mark.parametrize("kw, said", [
    (dict(knot=2000, smooth=0), "shorter than two knots"),
    (dict(), "needs --knot"),
    (dict(type="gauss"), "needs --smooth positive"),
    (dict(knot=0.25), "closer than a sample"),
    (dict(knot=30, taper=200), "--taper covers more than the trace"),
    (dict(knot=30, npass=0), "--npass must be at least 1"),
    (dict(knot=30, trendout="t.rsf"), "a step of a chain cannot"),
])
def test_refusals(kw, said):
    with pytest.raises(Exception, match=said):
        g.detrend(np.zeros((2, 600)), d={1: D}, **kw)
