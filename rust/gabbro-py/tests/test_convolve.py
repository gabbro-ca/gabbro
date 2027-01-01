# tests of the convolve binding: numpy's convolution on the input's grid, causal and zero-phase filters, float and double.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the convolve binding: numpy's convolution on the input's
grid, causal and zero-phase filters, float and double.'''
import numpy as np
import pytest

import gabbro_rs as g


def on_grid(x, f, lag):
    '''out(i) = sum over k of f(k) x(i - lag - k): numpy's full
    convolution shifted by the first tap's lag and cut to the input.'''
    full = np.convolve(x.astype(np.float64), f.astype(np.float64))
    out = np.zeros(len(x))
    for i in range(len(x)):
        j = i - lag
        if 0 <= j < len(full):
            out[i] = full[j]
    return out


@pytest.mark.parametrize("lag", [0, -3, 2, -40])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-12)])
def test_every_trace_is_numpys_convolution_at_the_filters_lag(tmp_path, lag, dt, tol):
    rng = np.random.default_rng(3)
    x = rng.standard_normal((4, 30)).astype(dt)
    f = rng.standard_normal(7).astype(dt)
    g.smooth(f, rect={1: 1}, o={1: lag * 1.0}, out=tmp_path / "f.zarr")
    c = g.convolve(x, filter=tmp_path / "f.zarr")
    assert c.dtype == dt and c.shape == x.shape
    for k in range(4):
        np.testing.assert_allclose(c[k], on_grid(x[k], f, lag), rtol=tol, atol=tol)


def test_a_double_filter_makes_the_output_double(tmp_path):
    g.smooth(np.ones(3), rect={1: 1}, out=tmp_path / "f.zarr")
    assert g.convolve(np.ones((2, 5), np.float32), filter=tmp_path / "f.zarr").dtype == np.float64


def test_a_filter_off_the_grid_is_refused(tmp_path):
    g.smooth(np.ones(3), rect={1: 1}, o={1: 0.5}, out=tmp_path / "f.zarr")
    with pytest.raises(ValueError, match="not on the data's grid"):
        g.convolve(np.ones((2, 5)), filter=tmp_path / "f.zarr")


def test_the_filter_must_be_named_and_a_file():
    with pytest.raises(ValueError, match="--filter"):
        g.convolve(np.ones((2, 5)))
    with pytest.raises(ValueError, match="from a file"):
        g.convolve(np.ones((2, 5)), filter="-")
