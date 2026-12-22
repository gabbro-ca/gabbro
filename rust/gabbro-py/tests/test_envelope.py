# tests of the envelope binding: numpy's analytic signal, both outputs, even and odd lengths, float and double.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the envelope binding: numpy's analytic signal, both outputs,
even and odd lengths, float and double.'''
import numpy as np
import pytest

import gabbro_rs as g


def analytic(x):
    n = x.shape[-1]
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[1:(n + 1) // 2] = 2.0
    return np.fft.ifft(np.fft.fft(x.astype(np.float64)) * h)


@pytest.mark.parametrize("n", [64, 63])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_envelope_and_quadrature_match_numpy(n, dt, tol):
    x = np.random.default_rng(n).standard_normal((5, n)).astype(dt)
    z = analytic(x)
    e = g.envelope(x)
    h = g.envelope(x, hilbert=True)
    assert e.dtype == dt and h.dtype == dt
    np.testing.assert_allclose(e, np.abs(z), rtol=tol, atol=tol)
    np.testing.assert_allclose(h, z.imag, rtol=tol, atol=tol)


def test_a_single_sample_is_its_own_analytic_signal():
    x = np.array([[-3.0], [0.5], [2.0]], np.float32)
    np.testing.assert_array_equal(g.envelope(x), np.abs(x))
    np.testing.assert_array_equal(g.envelope(x, hilbert=True), np.zeros_like(x))
