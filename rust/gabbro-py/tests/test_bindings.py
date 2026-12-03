# tests of the python bindings: which arrays are used in place, which are
# converted, and that the layout of the input never changes the answer.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

import numpy as np
import pytest

import gabbro_rs as g

RNG = np.random.default_rng(0)
A = RNG.standard_normal((6, 50, 64))

KERNELS = {
    "smooth": lambda x: g.smooth(x, rect=(5, 3)),
    "bandpass": lambda x: g.bandpass(x, 0.004, flo=5, fhi=60),
    "fft1": g.fft1,
    "window": lambda x: g.window(x, f={1: 3}, n={1: 40}, j={2: 2}),
    "transp": lambda x: g.transp(x, plane=13),
}


def layouts(a):
    """The same values in layouts a kernel can't take as a slice."""
    yield "fortran", np.asfortranarray(a)
    yield "strided", np.ascontiguousarray(np.repeat(a, 2, axis=-1))[..., ::2]
    yield "big-endian", a.astype(a.dtype.newbyteorder(">"))
    buf = np.empty(a.nbytes + 1, np.uint8)
    mis = buf[1:].view(a.dtype).reshape(a.shape)  # misaligned, as in a packed RSF memmap
    mis[...] = a
    yield "misaligned", mis


@pytest.mark.parametrize("name", KERNELS)
@pytest.mark.parametrize("dt", ["f4", "f8"])
def test_layout_does_not_change_the_answer(name, dt):
    a = A.astype(dt)
    want = KERNELS[name](a)
    for label, x in layouts(a):
        assert np.array_equal(x, a)
        got = KERNELS[name](x)
        assert got.dtype == want.dtype or name in ("window", "transp"), label
        assert np.array_equal(got, want), label


@pytest.mark.parametrize("dt, want", [("f8", np.float64), ("f4", np.float32), ("f2", np.float32), ("i4", np.float32), ("u2", np.float32)])
def test_precision(dt, want):
    assert g.smooth(A.astype(dt), rect={1: 3}).dtype == want


def test_a_list_runs_in_double():
    assert g.smooth(A[0, 0].tolist(), rect={1: 3}).dtype == np.float64


@pytest.mark.parametrize("dt", ["c8", "?"])
def test_refuses_non_real(dt):
    with pytest.raises(TypeError):
        g.smooth(np.zeros(8, dt), rect={1: 3})


@pytest.mark.parametrize("dt", ["f4", "f8"])
def test_ifft1_round_trip(dt):
    a = A.astype(dt)
    spec = g.fft1(a)
    assert spec.dtype == (np.complex64 if dt == "f4" else np.complex128)
    for _, s in layouts(spec):
        back = g.ifft1(s, n1=a.shape[-1])
        assert back.dtype == a.dtype
        assert np.allclose(back, a, atol=1e-5 if dt == "f4" else 1e-12)


def test_aligned_c_input_is_used_in_place():
    # reading and writing the same array in one call can only conflict if the
    # input was borrowed in place rather than copied
    a = A.astype("f4")
    with pytest.raises(ValueError, match="shares memory"):
        g.smooth(a, rect={1: 3}, out=a)
    # a converted input is a copy, so out= the original is fine
    f = np.asfortranarray(a)
    o = np.empty_like(a)
    g.smooth(f, rect={1: 3}, out=o)
    assert np.array_equal(o, g.smooth(a, rect={1: 3}))


def test_out_must_be_c_ordered():
    a = A.astype("f4")
    with pytest.raises(TypeError, match="C-contiguous"):
        g.smooth(a, rect={1: 3}, out=np.empty_like(a, order="F"))
    with pytest.raises(TypeError):
        g.smooth(a, rect={1: 3}, out=np.empty_like(a, dtype="f8"))
    ro = np.empty_like(a)
    ro.flags.writeable = False
    with pytest.raises(TypeError):
        g.smooth(a, rect={1: 3}, out=ro)


@pytest.mark.parametrize("dt", ["i2", ">f8", "c16", "u1"])
def test_any_dtype_tools_keep_the_dtype(dt):
    a = (A * 10).astype(dt)
    assert g.transp(a).dtype == a.dtype
    assert np.array_equal(g.transp(a), np.swapaxes(a, -1, -2))
    w = g.window(np.asfortranarray(a), n={1: 7})
    assert w.dtype == a.dtype and np.array_equal(w, a[..., :7])


def test_per_axis_arguments_take_a_mapping_or_a_sequence():
    a = np.random.default_rng(3).standard_normal((6, 5, 40)).astype("f4")
    np.testing.assert_array_equal(g.smooth(a, rect={1: 5, 2: 3}), g.smooth(a, rect=(5, 3)))
    np.testing.assert_array_equal(g.smooth(a, rect={2: 3}), g.smooth(a, rect=[None, 3]))
    np.testing.assert_array_equal(g.window(a, n={1: 7}, j={3: 2}), g.window(a, n=(7,), j=(None, None, 2)))
    assert g.window(a, n={1: 7}, j={3: 2}).shape == (3, 5, 7)


@pytest.mark.parametrize("call, err", [
    (lambda a: g.smooth(a, rect1=3), TypeError),            # the old keywords are gone
    (lambda a: g.window(a, n1=3), TypeError),
    (lambda a: g.window(a, n={0: 3}), ValueError),          # axes count from 1
    (lambda a: g.window(a, n={10: 3}), ValueError),
    (lambda a: g.window(a, n=3), TypeError),                # a bare number names no axis
    (lambda a: g.window(a, n={"x": 3}), TypeError),
])
def test_per_axis_arguments_are_checked(call, err):
    with pytest.raises(err):
        call(np.zeros((4, 8), "f4"))
