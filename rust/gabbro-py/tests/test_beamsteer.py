# tests of the beamsteer binding: numpy's own beam steer, a plane wave at its slowness, the stack, and the refusals.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the beamsteer binding: numpy's own beam steer, a plane wave
at its slowness, the stack, and the refusals.'''
import numpy as np
import pytest

import gabbro_rs as g

DT = 0.004
XY = np.array([[0.0, 0.0], [180.0, 10.0], [-150.0, 40.0], [20.0, 170.0], [-30.0, -160.0]])


@pytest.fixture
def recs(tmp_path):
    path = tmp_path / "recs.rsf"
    g.cp(XY, out=path)
    return str(path)


def steer(win, pmax, n, fmin=0.0, fmax=None):
    """The semblance panels of win (windows, receivers, time), every phasor
    computed whole."""
    n1 = win.shape[-1]
    df = 1.0 / (n1 * DT)
    fmax = 0.5 / DT if fmax is None else fmax
    k = np.arange(int(np.ceil(fmin / df - 1e-9)), min(int(np.floor(fmax / df + 1e-9)), n1 // 2) + 1)
    spec = np.fft.rfft(win.astype(np.float64), axis=-1)[..., k]
    rel = XY - XY.mean(axis=0)
    p = np.linspace(-pmax, pmax, n)
    # tau[j, iy, ix], px along the last axis
    tau = p[None, None, :] * rel[:, 0, None, None] + p[None, :, None] * rel[:, 1, None, None]
    shift = np.exp(2j * np.pi * k * df * tau[..., None])
    beam = np.einsum("wjk,jyxk->wyxk", spec, shift)
    energy = (np.abs(spec) ** 2).sum(axis=(1, 2)) / len(XY)
    return (np.abs(beam) ** 2).sum(axis=-1) / len(XY) ** 2 / energy[:, None, None]


def ricker(n1, f, t0, tau):
    a = (np.pi * f * (np.arange(n1) * DT - t0 - tau)) ** 2
    return (1 - 2 * a) * np.exp(-a)


@pytest.mark.parametrize("dt, tol", [(np.float32, 1e-5), (np.float64, 1e-11)])
def test_panels_match_numpy(recs, dt, tol):
    win = np.random.default_rng(1).standard_normal((3, len(XY), 128)).astype(dt)
    got = g.beamsteer(win, recs=recs, pmax=2e-3, np=7, fmin=10, fmax=80, d={1: DT})
    assert got.dtype == dt and got.shape == (3, 7, 7)
    np.testing.assert_allclose(got, steer(win, 2e-3, 7, 10, 80), rtol=tol, atol=tol)
    stacked = g.beamsteer(win, recs=recs, pmax=2e-3, np=7, fmin=10, fmax=80, stack=True, d={1: DT})
    assert stacked.shape == (1, 7, 7)
    np.testing.assert_allclose(stacked[0], got.astype(np.float64).sum(axis=0), rtol=10 * tol, atol=10 * tol)


def test_a_plane_wave_peaks_at_its_slowness(recs):
    px, py = 6e-4, -4e-4
    win = np.array([ricker(256, 20.0, 0.4, px * x + py * y) for x, y in XY])[None]
    got = g.beamsteer(win, recs=recs, pmax=1e-3, np=11, d={1: DT})[0]
    iy, ix = np.unravel_index(np.argmax(got), got.shape)
    assert (ix, iy) == (8, 3)
    assert abs(got[iy, ix] - 1.0) < 1e-6


@pytest.mark.parametrize("kw, match", [
    ({"np": 4}, "must be odd"),
    ({"pmax": 0.0}, "not a finite number above zero"),
    ({"ref": 5}, "names a receiver the input lacks"),
    ({"fmin": 200.0}, "no frequency bin"),
])
def test_refusals(recs, kw, match):
    win = np.zeros((2, len(XY), 64), np.float32)
    with pytest.raises(ValueError, match=match):
        g.beamsteer(win, **{"recs": recs, "pmax": 1e-3, "d": {1: DT}, **kw})


def test_receivers_must_match_axis_2(recs):
    with pytest.raises(ValueError, match="n1=2 by n2=4"):
        g.beamsteer(np.zeros((4, 64), np.float32), recs=recs, pmax=1e-3, d={1: DT})
