# tests of the correlate binding: numpy's full correlation, a window of lags, one second trace or one per trace.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the correlate binding: numpy's full correlation, a window of
lags, one second trace or one per trace.'''
import numpy as np
import pytest

import gabbro_rs as g


def full(a, b):
    '''numpy's full correlation at the lags -(len - 1) .. len - 1 of the
    longer trace, zero past the overlap.'''
    n = max(len(a), len(b)) - 1
    c = np.correlate(a.astype(np.float64), b.astype(np.float64), "full")
    lags = np.arange(-n, n + 1)
    at = lags + len(b) - 1
    ok = (at >= 0) & (at < len(c))
    out = np.zeros(lags.size)
    out[ok] = c[at[ok]]
    return out


@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_one_second_trace_correlates_with_every_trace(tmp_path, dt, tol):
    rng = np.random.default_rng(1)
    a = rng.standard_normal((4, 20)).astype(dt)
    b = rng.standard_normal(7).astype(dt)
    g.smooth(b, rect={1: 1}, out=tmp_path / "b.zarr")
    c = g.correlate(a, with_=tmp_path / "b.zarr")
    assert c.dtype == dt and c.shape == (4, 39)
    for k in range(4):
        np.testing.assert_allclose(c[k], full(a[k], b), rtol=tol, atol=tol)


def test_a_trace_each_and_a_window_of_lags(tmp_path):
    rng = np.random.default_rng(2)
    a = rng.standard_normal((3, 12))
    b = rng.standard_normal((3, 12))
    g.smooth(b, rect={1: 1}, out=tmp_path / "b.zarr")
    c = g.correlate(a, with_=tmp_path / "b.zarr", maxlag=4, minlag=-2)
    assert c.shape == (3, 7)
    for k in range(3):
        np.testing.assert_allclose(c[k], full(a[k], b[k])[11 - 2:11 + 5], rtol=1e-12, atol=1e-12)


def test_a_double_second_input_makes_the_output_double(tmp_path):
    a = np.ones((2, 5), np.float32)
    g.smooth(np.ones(3), rect={1: 1}, out=tmp_path / "b.zarr")
    assert g.correlate(a, with_=tmp_path / "b.zarr").dtype == np.float64


def test_the_second_input_must_be_named(tmp_path):
    with pytest.raises(ValueError, match="--with"):
        g.correlate(np.ones((2, 5)))


def test_the_second_input_is_a_file_not_standard_input():
    with pytest.raises(ValueError, match="from a file"):
        g.correlate(np.ones((2, 5)), with_="-")
