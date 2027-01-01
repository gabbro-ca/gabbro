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
@pytest.mark.parametrize("n", [64, 63])
def test_filter_matches_numpy(f, a, dt, tol, n):
    x = np.random.default_rng(7).standard_normal((4, n)).astype(dt)
    h = np.interp(np.fft.rfftfreq(n, D), f, a)
    ref = np.fft.irfft(np.fft.rfft(x.astype(np.float64)) * h, n)
    y = g.filter(x, d={1: D}, f=f, a=a)
    assert y.dtype == dt
    np.testing.assert_allclose(y, ref, rtol=tol, atol=tol)


@pytest.mark.parametrize("f, a", [([5, 10, 40, 50], [0, 1, 1, 0]), ([0, 62.5], [1, 3])])
@pytest.mark.parametrize("n", [50, 51])
def test_pad_is_the_linear_convolution(f, a, n):
    # the padded filter against a long transform, which leaves no wrap to
    # speak of: the two differ by the padding's residue, about 1e-2 of the rms
    x = np.random.default_rng(3).standard_normal((3, n))
    big = 1 << 16
    h = np.interp(np.fft.rfftfreq(big, D), f, a)
    ref = np.fft.irfft(np.fft.rfft(x, big) * h, big)[:, :n]
    y = g.filter(x, d={1: D}, f=f, a=a, pad=True)
    assert np.abs(y - ref).max() < 2e-2 * np.sqrt(np.mean(ref**2))


def test_the_breakpoints_may_be_a_numpy_array():
    x = np.random.default_rng(7).standard_normal((2, 64))
    kw = dict(d={1: D})
    want = g.filter(x, f=[5, 10, 40, 50], a=[0, 1, 1, 0], **kw)
    got = g.filter(x, f=np.array([5.0, 10, 40, 50]), a=np.array([0, 1, 1, 0]), **kw)
    np.testing.assert_array_equal(got, want)


def test_a_single_sample_is_scaled_by_the_response_at_zero():
    x = np.array([[4.0], [-2.0]])
    np.testing.assert_array_equal(g.filter(x, d={1: D}, f=[0, 10], a=[0.5, 1]), x / 2)


@pytest.mark.parametrize("kw, said", [
    (dict(f=[5, 10], a=[1]), "one amplitude per frequency"),
    (dict(f=[10, 5], a=[0, 1]), "ascend strictly"),
    (dict(f=[5, 10], a=[2, 2]), "a plain scale"),
    (dict(f=[5, 200], a=[0, 1]), "past the Nyquist"),
    (dict(f=[5, float("nan")], a=[0, 1]), "not a number"),
    (dict(f=[5, 10], a=[0, float("inf")]), "not a number"),
])
def test_refusals(kw, said):
    with pytest.raises(Exception, match=said):
        g.filter(np.zeros((2, 64)), d={1: D}, **kw)
