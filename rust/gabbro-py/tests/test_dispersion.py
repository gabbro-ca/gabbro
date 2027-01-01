# tests of the dispersion binding: numpy's own phase-shift transform, the live count in the header, and the refusals.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the dispersion binding: numpy's own phase-shift transform,
the live count in the header, and the refusals.'''
import numpy as np
import pytest

import gabbro_rs as g

DT = 0.004
D2 = 5.0


def phase_shift(gathers, vmin, vmax, nv, norm=True):
    """The panels of gathers (gathers, traces, time), offsets j D2, every
    phasor computed whole and each bin divided by its live traces."""
    n1 = gathers.shape[-1]
    spec = np.fft.rfft(gathers.astype(np.float64), axis=-1) * DT
    mag = np.abs(spec)
    live = (mag > 0).sum(axis=1)
    if norm:
        spec = np.where(mag > 0, spec / np.where(mag > 0, mag, 1), 0)
    w = 2 * np.pi * np.fft.rfftfreq(n1, DT)
    x = np.arange(gathers.shape[1]) * D2
    c = np.linspace(vmin, vmax, nv)
    shift = np.exp(1j * w[None, None, :] * x[None, :, None] / c[:, None, None])
    total = np.abs(np.einsum("gjk,vjk->gvk", spec, shift))
    return np.where(live[:, None, :] > 0, total / np.maximum(live[:, None, :], 1), 0)


@pytest.mark.parametrize("norm", [True, False])
@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-11)])
def test_panels_match_numpy(norm, dt, tol):
    a = np.random.default_rng(2).standard_normal((3, 12, 128)).astype(dt)
    got = g.dispersion(a, vmin=100, vmax=800, nv=15, d={1: DT, 2: D2}, no_norm=not norm)
    want = phase_shift(a, 100, 800, 15, norm)
    assert got.dtype == dt and got.shape == want.shape
    np.testing.assert_allclose(got, want, rtol=tol, atol=tol * want.max())


def test_the_header_counts_the_fewest_live_traces(tmp_path):
    a = np.random.default_rng(3).standard_normal((2, 6, 64)).astype(np.float32)
    a[1, 2:] = 0.0  # the second gather has two traces left
    g.dispersion(a, vmin=100, vmax=800, nv=5, d={1: DT, 2: D2}, out=tmp_path / "p.rsf")
    keys = g.open(tmp_path / "p.rsf").keys
    assert keys["dispersion_live"] == 2  # a bare RSF number reads back as one
    assert keys["dispersion_norm"] == "y" and keys["dispersion_fnorm"] == "n"


@pytest.mark.parametrize("kw, match", [
    ({"nv": 1}, "must be at least 2"),
    ({"vmin": 900}, "need 0 <"),
    ({"fmin": 200.0}, "is below --fmin"),
    ({"pad": 32}, "is shorter than n1"),
])
def test_refusals(kw, match):
    a = np.zeros((4, 64), np.float32)
    with pytest.raises(ValueError, match=match):
        g.dispersion(a, **{"vmin": 100, "vmax": 800, "nv": 5, "d": {1: DT, 2: D2}, **kw})


def test_a_two_sided_gather_must_say_which_branch():
    a = np.random.default_rng(4).standard_normal((5, 64)).astype(np.float32)
    kw = {"vmin": 100, "vmax": 800, "nv": 5, "d": {1: DT, 2: D2}, "o": {2: -10.0}}
    with pytest.raises(ValueError, match="--offsets must be given"):
        g.dispersion(a, **kw)
    causal = g.dispersion(a, offsets="causal", **kw)
    np.testing.assert_allclose(causal, g.dispersion(a[3:], **{**kw, "o": {2: 5.0}}), rtol=1e-6)
