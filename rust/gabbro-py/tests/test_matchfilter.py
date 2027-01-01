# tests of the matchfilter binding: numpy's Wiener matching filter, a known wavelet back, and the refusals.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the matchfilter binding: numpy's Wiener matching filter, a
known wavelet back, and the refusals.'''
import numpy as np
import pytest

import gabbro_rs as g


def reference(d, gr, dt, eps, j0, j1, nf):
    '''W = sum conj(G) D / (sum |G|^2 + eps mean), over the whole band,
    at the lags j0 to j1'''
    D, G = np.fft.rfft(d, nf, axis=1), np.fft.rfft(gr, nf, axis=1)
    den = np.sum(np.abs(G) ** 2, 0)
    W = np.sum(np.conj(G) * D, 0) / (den + eps * den.mean())
    return np.fft.irfft(W, nf)[np.arange(j0, j1 + 1) % nf]


def green(tmp_path, x, dt):
    p = tmp_path / "g.zarr"
    g.smooth(x, rect={1: 1}, d={1: dt}, out=p)
    return p


@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_the_filter_is_numpys(tmp_path, dt, tol):
    rng = np.random.default_rng(5)
    d = rng.standard_normal((6, 50)).astype(dt)
    gr = rng.standard_normal((6, 50)).astype(dt)
    got = g.matchfilter(d, green=green(tmp_path, gr, 0.004), eps=0.05, tmin=-0.04, tmax=0.08, d={1: 0.004})
    want = reference(d.astype(float), gr.astype(float), 0.004, 0.05, -10, 20, 100)
    assert got.dtype == dt and got.shape == (1, 31)
    np.testing.assert_allclose(got[0], want, atol=tol * np.abs(want).max())


def test_a_known_wavelet_comes_back(tmp_path):
    rng = np.random.default_rng(6)
    n, dt = 200, 0.004
    gr = np.zeros((12, n))
    for row in gr:
        row[rng.choice(np.arange(50, 140), 15, replace=False)] = rng.standard_normal(15)
    lag = np.arange(-50, 51) * dt
    a = (np.pi * 25.0 * (lag - 0.03)) ** 2
    w = (1 - 2 * a) * np.exp(-a)
    d = np.array([np.convolve(row, w)[50:50 + n] for row in gr])
    got = g.matchfilter(d, green=green(tmp_path, gr, dt), eps=1e-6, tmin=-0.2, tmax=0.2, d={1: dt})
    np.testing.assert_allclose(got[0], w, atol=1e-4)


def test_the_refusals(tmp_path):
    x = np.ones((2, 50))
    p = green(tmp_path, x, 0.004)
    with pytest.raises(ValueError, match="--eps must not be negative"):
        g.matchfilter(x, green=p, eps=-1, d={1: 0.004})
    with pytest.raises(ValueError, match="input's time axis"):
        g.matchfilter(np.ones((2, 40)), green=p, d={1: 0.004})
    with pytest.raises(ValueError, match="--specout"):
        g.matchfilter(x, green=p, specout=tmp_path / "w.rsf", d={1: 0.004})
