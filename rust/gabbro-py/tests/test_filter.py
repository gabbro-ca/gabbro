# tests of the filter binding: numpy's interpolated response on the rfft bins, float and double, and its refusals.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the filter binding: numpy's interpolated response on the rfft bins, float and double, and its refusals.'''
import numpy as np
import pytest

import gabbro_rs as g

D = 0.004


@pytest.mark.parametrize("f, a", [([5, 10, 40, 50], [0, 1, 1, 0]), ([20, 30, 40], [1, 0, 1]), ([0, 100], [1, 0])])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_filter_matches_numpy(f, a, dt, tol):
    x = np.random.default_rng(7).standard_normal((4, 64)).astype(dt)
    h = np.interp(np.fft.rfftfreq(64, D), f, a)
    ref = np.fft.irfft(np.fft.rfft(x.astype(np.float64)) * h, 64)
    y = g.filter(x, d={1: D}, f=f, a=a)
    assert y.dtype == dt
    np.testing.assert_allclose(y, ref, rtol=tol, atol=tol)


def test_a_single_sample_is_scaled_by_the_response_at_zero():
    x = np.array([[4.0], [-2.0]])
    np.testing.assert_array_equal(g.filter(x, d={1: D}, f=[0, 10], a=[0.5, 1]), x / 2)


@pytest.mark.parametrize("kw, said", [
    (dict(f=[5, 10], a=[1]), "one amplitude per frequency"),
    (dict(f=[10, 5], a=[0, 1]), "ascend strictly"),
    (dict(f=[5, 10], a=[2, 2]), "a plain scale"),
    (dict(f=[5, 200], a=[0, 1]), "past the Nyquist"),
])
def test_refusals(kw, said):
    with pytest.raises(Exception, match=said):
        g.filter(np.zeros((2, 64)), d={1: D}, **kw)
