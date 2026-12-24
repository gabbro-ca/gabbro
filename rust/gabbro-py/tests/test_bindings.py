# tests of the python bindings: the tools' options as keywords, which dtypes they take, and that the layout of the input never changes the answer.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

import re

import numpy as np
import pytest

import gabbro_rs as g

RNG = np.random.default_rng(0)
A = RNG.standard_normal((6, 50, 64))

KERNELS = {
    "smooth": lambda x: g.smooth(x, rect=(5, 3)),
    "bandpass": lambda x: g.bandpass(x, d={1: 0.004}, flo=5, fhi=60),
    "fft1": g.fft1,
    "window": lambda x: g.window(x, f={1: 3}, n={1: 40}, j={2: 2}),
    "transp": lambda x: g.transp(x, plane=13),
    "envelope": g.envelope,
    "hilbert": lambda x: g.envelope(x, hilbert=True),
    "detrend": lambda x: g.detrend(x, knot=7),
    "detrend-gauss": lambda x: g.detrend(x, type="gauss", smooth=4),
    "filter": lambda x: g.filter(x, d={1: 0.004}, f=[5, 10, 40, 50], a=[0, 1, 1, 0]),
    "psd": lambda x: g.psd(x, d={1: 0.004}),
    "deburst": lambda x: g.deburst(x, domain="time"),
    "deburst-freq": lambda x: g.deburst(x, domain="freq", back="local", rect=4),
    "eventmask": lambda x: g.eventmask(x, len=10, rect=3),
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


@pytest.mark.parametrize("dt, want", [("f8", np.float64), ("f4", np.float32)])
def test_precision(dt, want):
    assert g.smooth(A.astype(dt), rect={1: 3}).dtype == want


def test_a_list_runs_in_double():
    assert g.smooth(A[0, 0].tolist(), rect={1: 3}).dtype == np.float64


@pytest.mark.parametrize("dt, err", [("i4", ValueError), ("c8", ValueError), ("u2", ValueError), ("f2", TypeError), ("?", TypeError)])
def test_refuses_what_the_cli_refuses(dt, err):
    # smooth takes float or double, as gb smooth does (another sample type
    # is a ValueError); a dtype with no sample type at all is a TypeError
    with pytest.raises(err):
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


@pytest.mark.parametrize("dt", ["i2", ">f8", "c16", "u1"])
def test_moving_tools_keep_the_dtype(dt):
    a = (A * 10).astype(dt)
    native = a.dtype.newbyteorder("=")
    assert g.transp(a).dtype == native
    assert np.array_equal(g.transp(a), np.swapaxes(a, -1, -2))
    w = g.window(np.asfortranarray(a), n={1: 7})
    assert w.dtype == native and np.array_equal(w, a[..., :7])


def test_out_writes_a_file_as_gb_would(tmp_path):
    a = A.astype("f4")
    assert g.smooth(a, rect={1: 3}, out=tmp_path / "s.zarr") is None
    np.testing.assert_array_equal(g.open(tmp_path / "s.zarr").data, g.smooth(a, rect={1: 3}))


def test_out_takes_only_a_path(tmp_path):
    a = A.astype("f4")
    g.smooth(a, rect={1: 3}, out=str(tmp_path / "s.rsf"))
    cube = g.open(tmp_path / "s.rsf")
    for target in (cube, np.empty_like(a)):
        with pytest.raises(TypeError, match=f"not an? {type(target).__name__} .*comes back"):
            g.smooth(a, rect={1: 3}, out=target)
        with pytest.raises(TypeError, match="out is the path"):
            g.chain(a, "smooth --rect=1=3", out=target)


def test_every_registered_tool_is_a_function_with_the_cli_help():
    for name in g.kernels.tool_names():
        f = getattr(g, name)
        assert f.__name__ == name and "Usage:" in f.__doc__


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
    (lambda a: g.bandpass(a, flo=5, fhi=60, pad="yes"), TypeError),  # a flag takes True or False
    (lambda a: g.bandpass(a, flo=True), TypeError),
    (lambda a: g.window(a, n={1: 3}, out=3), TypeError),
    (lambda a: g.window(a, n={"x": 3}), TypeError),
])
def test_per_axis_arguments_are_checked(call, err):
    with pytest.raises(err):
        call(np.zeros((4, 8), "f4"))


@pytest.mark.parametrize("shape", [(0, 4), (3, 0), (0, 6, 50)])
@pytest.mark.parametrize("name", list(KERNELS))
def test_an_empty_array_gives_an_empty_one(name, shape):
    if name == "window" or (name in ("fft1", "psd") and shape[-1] == 0) or (name == "eventmask" and shape[-1] < 20):
        pytest.skip("asks for samples the empty axis doesn't have")
    if name == "detrend" and 0 < shape[-1] < 14:
        pytest.skip("a trace of 4 samples is shorter than two knots of 7, refused before the input is looked at")
    out = np.asarray(KERNELS[name](np.zeros(shape, dtype=np.float32)))
    assert out.size == 0


@pytest.mark.parametrize("dt, tol", [("c8", 1e-5), ("c16", 1e-13)])
def test_fft3_is_numpy_fft_along_its_axis_centred(dt, tol):
    a = (A + 1j * A[::-1]).astype(dt)
    for axis in (1, 2, 3):
        # gabbro's axis 1 is numpy's last
        ax = a.ndim - axis
        want = np.fft.fftshift(np.fft.fft(a.astype("c16"), axis=ax), axes=ax)
        got = g.fft3(a, axis=axis)
        assert got.dtype == a.dtype
        assert np.max(np.abs(got - want)) <= tol * np.max(np.abs(want)), axis
        back = g.fft3(got, axis=axis, inv=True)
        assert np.max(np.abs(back - a)) <= tol * np.max(np.abs(a)), axis
    for label, x in layouts(a):
        assert np.array_equal(g.fft3(x), g.fft3(a)), label
    # an odd length centres one bin past the middle, as fftshift does
    odd = a[..., :5, :]
    want = np.fft.fftshift(np.fft.fft(odd.astype("c16"), axis=-2), axes=-2)
    assert np.max(np.abs(g.fft3(odd) - want)) <= tol * np.max(np.abs(want))
    assert np.max(np.abs(g.fft3(g.fft3(odd), inv=True) - odd)) <= tol * np.max(np.abs(odd))


def test_fft3_takes_complex_samples_only():
    with pytest.raises(ValueError, match="complex samples only"):
        g.fft3(A)


@pytest.mark.parametrize("shape", [(3, 0), (0, 6, 50)])
def test_fft3_of_an_empty_array_is_empty(shape):
    assert np.asarray(g.fft3(np.zeros(shape, "c8"))).size == 0
    # an empty axis to transform has no spectrum axis to give
    with pytest.raises(ValueError, match="empty"):
        g.fft3(np.zeros((0, 4), "c8"))


def test_deburst_brings_the_spectrum_and_the_envelope_to_the_threshold():
    a = A.astype("f8")
    # one pass in frequency: every bin's magnitude at most r, the phase kept
    x = np.fft.rfft(a, axis=-1)
    r = np.percentile(np.abs(x), 70, axis=-1, keepdims=True)
    want = np.fft.irfft(x * np.minimum(1, r / np.maximum(np.abs(x), 1e-300)), n=a.shape[-1], axis=-1)
    got = g.deburst(a, domain="freq")
    assert got.dtype == a.dtype
    assert np.max(np.abs(got - want)) < 1e-12
    # in time, one pass gains each sample by min(1, r / its envelope)
    def envelope(v):
        n = v.shape[-1]
        h = np.zeros(n)
        h[0] = 1
        h[1 : (n + 1) // 2] = 2
        if n % 2 == 0:
            h[n // 2] = 1
        return np.abs(np.fft.ifft(np.fft.fft(v, axis=-1) * h, axis=-1))
    e = envelope(a)
    want = a * np.minimum(1, 0.5 / np.maximum(e, 1e-300))
    assert np.max(np.abs(g.deburst(a, domain="time", thresh=0.5) - want)) < 1e-12
    r = np.percentile(e, 70, axis=-1, keepdims=True)
    want = a / np.sqrt(1 + (e / r) ** 2)
    assert np.max(np.abs(g.deburst(a, domain="time", clip="soft") - want)) < 1e-12
    assert np.array_equal(g.deburst(a, domain="time", thresh=100), a)


def test_deburst_refuses_what_its_domain_does_not_use():
    for kw, says in [
        ({"domain": "freq", "niter": 3}, "--niter is --domain=time's"),
        ({"domain": "freq", "back": "local", "rect": 3, "pct": 50}, "--pct sets one threshold a trace, which --back=local replaces"),
        ({"domain": "time", "rect": 3}, "--rect sets the running median"),
        ({"domain": "time", "back": "local", "rect": 3}, "--back is --domain=freq's"),
    ]:
        with pytest.raises(ValueError, match=re.escape(says)):
            g.deburst(A, **kw)


def test_eventmask_masks_each_window_by_its_stacked_envelope():
    a = A.astype("f8")
    n1, ln, pct, ramp = a.shape[-1], 10, 20.0, 10.0
    h = np.zeros(n1)
    h[0] = 1
    h[1 : (n1 + 1) // 2] = 2
    if n1 % 2 == 0:
        h[n1 // 2] = 1
    env = np.abs(np.fft.ifft(np.fft.fft(a, axis=-1) * h, axis=-1))
    stk = env.mean(axis=-2)
    stk = np.maximum(stk - np.sqrt((stk**2).mean(axis=-1, keepdims=True)), 0)
    t = np.sin(np.pi * np.arange(1, ln + 1) / (2 * (ln + 1))) ** 2
    stk[:, :ln] *= t
    stk[:, n1 - ln :] *= t[::-1]
    lo = np.percentile(stk, 100 - pct - ramp, axis=-1, keepdims=True)
    hi = np.percentile(stk, 100 - pct, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        ramped = 0.5 * (1 + np.cos(np.pi * (stk - lo) / (hi - lo)))
    mask = np.where(stk <= lo, 1.0, np.where(stk >= hi, 0.0, ramped))
    got = g.eventmask(a, len=ln)
    assert got.dtype == a.dtype
    assert np.max(np.abs(got - a * mask[:, None, :])) < 1e-12


def test_eventmask_leaves_maskout_to_the_tool():
    with pytest.raises(ValueError, match="--maskout is written by gb eventmask itself"):
        g.eventmask(A, len=10, maskout="m.rsf")
