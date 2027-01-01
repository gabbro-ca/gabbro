# tests of the combine binding: inputs scaled, shifted and combined in order through math, complex joining real.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the combine binding: inputs scaled, shifted and combined in
order through math, complex joining real.'''
import numpy as np
import pytest

import gabbro_rs as g


def saved(tmp_path, name, a):
    '''a written to a store of its own, for with_'''
    path = tmp_path / f"{name}.zarr"
    g.math(a, result="input", out=path)
    return path


@pytest.mark.parametrize("mode, op", [("add", np.add), ("mul", np.multiply), ("div", np.divide)])
def test_inputs_are_scaled_shifted_and_combined_in_order(tmp_path, mode, op):
    rng = np.random.default_rng(7)
    x, y, z = (rng.standard_normal((3, 8)).astype(np.float32) for _ in "xyz")
    paths = [saved(tmp_path, n, a) for n, a in (("y", y), ("z", z))]
    got = g.combine(x, with_=paths, mode=mode, scale=[2, -1], add=[0.5, 0, 1])
    xd, yd, zd = (a.astype(np.float64) for a in (x, y, z))
    want = op(op(2 * (xd + 0.5), -yd), -(zd + 1)).astype(np.float32)
    assert got.dtype == np.float32
    np.testing.assert_array_equal(got, want)


def test_a_complex_input_makes_the_output_complex(tmp_path):
    rng = np.random.default_rng(8)
    z = (rng.standard_normal((2, 5)) + 1j * rng.standard_normal((2, 5))).astype(np.complex64)
    r = rng.standard_normal((2, 5)).astype(np.float32)
    got = g.combine(r, with_=saved(tmp_path, "z", z), mode="mul")
    assert got.dtype == np.complex64
    want = (r.astype(np.float64) * z.astype(np.complex128)).astype(np.complex64)
    np.testing.assert_allclose(got, want, rtol=1e-6)


def test_inputs_on_other_grids_are_refused(tmp_path):
    a = np.zeros((2, 4), np.float32)
    other = tmp_path / "o.zarr"
    g.math(a, result="input", o={1: 1.0}, out=other)
    with pytest.raises(ValueError, match="input2 has o1=1, the frame has 0"):
        g.combine(a, with_=other)
    with pytest.raises(ValueError, match="input2 has n1=4, the frame has 2"):
        g.combine(a.T.copy(), with_=other)
