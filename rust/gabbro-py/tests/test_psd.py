# tests of the psd binding: numpy's periodogram and its hann-tapered construction, float and double, and parseval.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the psd binding: numpy's periodogram and its hann-tapered construction, float and double, and parseval.'''
import numpy as np
import pytest

import gabbro_rs as g

D = 0.01


def reference(x, taper):
    n = x.shape[-1]
    w = np.sin(np.pi * np.arange(1, n + 1) / (n + 1)) ** 2 if taper == "hann" else np.ones(n)
    u = np.mean(w ** 2)
    p = 2.0 * D / (n * u) * np.abs(np.fft.rfft(w * x.astype(np.float64))) ** 2
    p[..., 0] *= 0.5
    if n % 2 == 0:
        p[..., -1] *= 0.5
    return p, w, u


@pytest.mark.parametrize("n", [64, 63])
@pytest.mark.parametrize("taper", ["hann", "none"])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_psd_matches_numpy_and_obeys_parseval(n, taper, dt, tol):
    x = np.random.default_rng(n).standard_normal((5, n)).astype(dt)
    ref, w, u = reference(x, taper)
    p = g.psd(x, d={1: D}, taper=taper)
    assert p.dtype == dt and p.shape == (5, n // 2 + 1)
    np.testing.assert_allclose(p, ref, rtol=tol, atol=tol * ref.max())
    total = p.astype(np.float64).sum(axis=-1) / (n * D)
    np.testing.assert_allclose(total, np.mean((w * x.astype(np.float64)) ** 2, axis=-1) / u, rtol=1e-5)


def test_a_single_sample_is_its_zero_bin():
    np.testing.assert_array_equal(g.psd(np.array([[3.0], [-2.0]]), d={1: 0.5}), [[4.5], [2.0]])


def test_an_unknown_taper_is_refused():
    with pytest.raises(Exception, match="tukey"):
        g.psd(np.zeros((2, 8)), d={1: D}, taper="tukey")
