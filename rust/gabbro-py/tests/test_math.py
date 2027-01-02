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


## the single-cube methods: Cube.abs() is math --result=abs(input)
NUMPY = {"abs": np.abs, "re": np.real, "im": np.imag, "arg": np.angle, "conj": np.conj,
         "sqrt": np.sqrt, "exp": np.exp, "log": np.log, "log10": np.log10,
         "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos,
         "atan": np.arctan, "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh}
REAL_OF_COMPLEX = {"abs", "re", "im", "arg"}


def a_cube(dt):
    rng = np.random.default_rng(8)
    x = rng.uniform(0.1, 0.9, (3, 10))
    if np.dtype(dt).kind == "c":
        x = x + 1j * rng.uniform(-0.9, 0.9, (3, 10))
    return g.Cube(x.astype(dt), axes=[g.Axis(10, 0.004, 0.0, "Time", "s"), g.Axis(3, 50.0, 100.0)])


@pytest.mark.parametrize("name", sorted(NUMPY))
@pytest.mark.parametrize("dt", [np.float32, np.float64, np.complex64, np.complex128])
def test_each_method_is_numpys_function_in_double_rounded_once(name, dt):
    c = a_cube(dt)
    got = getattr(c, name)()
    x = np.asarray(c).astype(np.complex128 if np.dtype(dt).kind == "c" else np.float64)
    want = NUMPY[name](x)
    if np.dtype(dt).kind == "c" and name in REAL_OF_COMPLEX:
        assert got.dtype == (np.float32 if dt == np.complex64 else np.float64)
    else:
        assert got.dtype == dt
    assert isinstance(got, g.Cube) and got.axes == c.axes
    np.testing.assert_allclose(np.asarray(got), want.astype(got.dtype), rtol=1e-6 if np.dtype(dt).itemsize <= 8 else 1e-13)


def test_floor_and_ceil_take_a_real_cube_and_refuse_a_complex_one():
    c = g.Cube(np.array([[-1.5, 0.5, 2.0]], np.float32))
    np.testing.assert_array_equal(np.asarray(c.floor()), [[-2.0, 0.0, 2.0]])
    np.testing.assert_array_equal(np.asarray(c.ceil()), [[-1.0, 1.0, 2.0]])
    with pytest.raises(ValueError, match=r"floor\(\) takes a real value"):
        a_cube(np.complex64).floor()


def test_abs_and_negation_are_the_operators():
    c = a_cube(np.complex64)
    np.testing.assert_array_equal(np.asarray(abs(c)), np.asarray(c.abs()))
    np.testing.assert_array_equal(np.asarray(-c), -np.asarray(c))
    assert "math" in (-c).history[-1] and "result:-input" in (-c).history[-1]


## the operators: every operand is a cube over the cube's axes, taken lazily
def f64(x):
    return np.asarray(x).astype(np.complex128 if np.iscomplexobj(x) else np.float64)


def matches(got, want, power=False):
    '''got is want exactly, or within an ulp for a power: numpy's own pow
    on some x86-64 Linux builds rounds an exact power near a rounding
    boundary the other way, where the port gives the correctly rounded one'''
    if power:
        np.testing.assert_array_max_ulp(np.asarray(got), want, maxulp=1)
    else:
        np.testing.assert_array_equal(np.asarray(got), want)


def test_a_cube_with_a_cube_is_numpys_arithmetic_in_double_rounded_once():
    a, b = a_cube(np.float32), g.Cube(np.asarray(a_cube(np.float32))[::-1].copy(), axes=a_cube(np.float32).axes)
    for got, want, power in [(a + b, f64(a) + f64(b), False), (a - b, f64(a) - f64(b), False),
                             (a * b, f64(a) * f64(b), False), (a / b, f64(a) / f64(b), False),
                             (a ** b, f64(a) ** f64(b), True)]:
        assert isinstance(got, g.Cube) and got.dtype == np.float32 and got.axes == a.axes
        matches(got, want.astype(np.float32), power)


def test_an_array_on_either_side_gives_a_cube_with_the_cubes_header():
    c = a_cube(np.float32)
    x = np.random.default_rng(9).standard_normal(c.shape)
    for got, want in [(c + x, f64(c) + x), (x + c, x + f64(c)), (c - x, f64(c) - x), (x - c, x - f64(c)),
                      (x / c, x / f64(c)), (np.abs(x) ** c, np.abs(x) ** f64(c))]:
        assert isinstance(got, g.Cube) and got.dtype == np.float64 and got.axes == c.axes
        matches(got, want, power="^" in got.history[-1])
    assert "math" in (x - c).history[-1] and "result:b-input" in (x - c).history[-1]


def test_a_number_is_written_into_the_expression():
    c = a_cube(np.float32)
    for got, want in [(c * 2, f64(c) * 2), (2 - c, 2 - f64(c)), (c / 0.1, f64(c) / 0.1), (c ** 2, f64(c) ** 2),
                      (2 ** c, 2 ** f64(c)), (c + 1e-300, f64(c) + 1e-300), (-1.5 * c, -1.5 * f64(c))]:
        assert got.dtype == np.float32
        matches(got, want.astype(np.float32), power="^" in got.history[-1])
    assert "result:input*(2.0)" in (c * 2).history[-1]


def test_a_complex_operand_makes_the_cube_complex():
    c = a_cube(np.float32)
    got = c * 1j
    assert got.dtype == np.complex64
    np.testing.assert_array_equal(np.asarray(got), (f64(c) * 1j).astype(np.complex64))
    assert (c + float("inf")).dtype == np.float32
    z = a_cube(np.complex64)
    got = z * np.asarray(c)
    assert got.dtype == np.complex64
    np.testing.assert_allclose(np.asarray(got), f64(z) * f64(c), rtol=1e-6)


def test_a_numpy_array_broadcasts_and_an_int_one_is_read_as_the_cubes_float():
    c = a_cube(np.float32)
    taper = np.hanning(c.shape[-1])
    np.testing.assert_array_equal(np.asarray(c * taper), f64(c) * taper)
    mask = (np.arange(c.shape[-1]) % 2).astype(np.int64)
    got = c * mask
    assert got.dtype == np.float32
    np.testing.assert_array_equal(np.asarray(got), (f64(c) * mask).astype(np.float32))
    with pytest.raises(ValueError):
        c + np.ones(7)


def test_what_is_no_array_of_numbers_is_pythons_type_error():
    with pytest.raises(TypeError):
        a_cube(np.float32) + "abc"
    with pytest.raises(TypeError):
        a_cube(np.float32) * None


def test_a_zarr_array_is_streamed_not_loaded(tmp_path):
    zarr = pytest.importorskip("zarr")
    c = a_cube(np.float64)
    z = zarr.create_array(tmp_path / "b.zarr", shape=c.shape, dtype="f8", chunks=(1, 10))
    x = np.random.default_rng(10).standard_normal(c.shape)
    z[:] = x
    got = c * z
    np.testing.assert_array_equal(np.asarray(got), f64(c) * x)
    got = z - c
    np.testing.assert_array_equal(np.asarray(got), x - f64(c))
