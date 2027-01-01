# tests of the math binding: numpy's arithmetic in double rounded once, bound files, coordinates, and complex values.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the math binding: numpy's arithmetic in double rounded once,
bound files, coordinates, and complex values.'''
import numpy as np
import pytest

import gabbro_rs as g


def test_arithmetic_is_in_double_and_rounded_once():
    rng = np.random.default_rng(5)
    x = rng.standard_normal((3, 50)).astype(np.float32)
    got = g.math(x, result="input*3 - input/7 + 1")
    x64 = x.astype(np.float64)
    want = (x64 * 3 - x64 / 7 + 1).astype(np.float32)
    assert got.dtype == np.float32
    np.testing.assert_array_equal(got, want)


def test_a_bound_file_is_read_beside_the_input(tmp_path):
    rng = np.random.default_rng(6)
    x = rng.standard_normal((4, 20))
    y = rng.standard_normal((4, 20)).astype(np.float32)
    g.cp(y, out=tmp_path / "y.zarr")
    got = g.math(x, result="input*y", bind={"y": tmp_path / "y.zarr"})
    assert got.dtype == np.float64
    np.testing.assert_array_equal(got, x * y.astype(np.float64))


def test_the_coordinates_are_o_plus_i_d():
    got = g.math(np.zeros((2, 4), np.float32), result="x1 + 10*x2", d={1: 0.5, 2: 2.0}, o={1: 1.0, 2: -1.0})
    want = np.array([[1.0, 1.5, 2.0, 2.5], [1.0, 1.5, 2.0, 2.5]]) + 10 * np.array([[-1.0], [1.0]])
    np.testing.assert_array_equal(got, want.astype(np.float32))


@pytest.mark.parametrize("dt, real", [(np.complex64, np.float32), (np.complex128, np.float64)])
def test_the_output_is_real_or_complex_as_the_expression_is(dt, real):
    rng = np.random.default_rng(7)
    z = (rng.standard_normal((2, 16)) + 1j * rng.standard_normal((2, 16))).astype(dt)
    power = g.math(z, result="abs(input)^2")
    assert power.dtype == real
    np.testing.assert_allclose(power, np.abs(z.astype(np.complex128)) ** 2, rtol=1e-6)
    conj = g.math(z, result="input*conj(input)")
    assert conj.dtype == dt
    np.testing.assert_allclose(conj.real, np.abs(z.astype(np.complex128)) ** 2, rtol=1e-6)
    assert g.math(z, result="re(input) + im(input)").dtype == real


def test_a_complex_quotient_and_a_real_factor():
    z = np.array([[3 + 4j, -1 + 2j, 1e300 + 1e300j]], np.complex128)
    q = g.math(z, result="input/input")
    np.testing.assert_allclose(q, np.ones_like(z), atol=1e-15)
    np.testing.assert_array_equal(g.math(z, result="2*input"), 2 * z)


def test_a_bad_expression_is_refused_before_anything_runs():
    with pytest.raises(ValueError, match="bind it with --bind=z=FILE"):
        g.math(np.ones(4, np.float32), result="input+z")
    with pytest.raises(ValueError, match=r"floor\(\) takes a real value"):
        g.math(np.ones(4, np.complex64), result="floor(input)")
    with pytest.raises(ValueError, match="missing '\\)'"):
        g.math(np.ones(4, np.float32), result="(input")
