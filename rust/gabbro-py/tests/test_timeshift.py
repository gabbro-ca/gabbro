# tests of the timeshift binding: whole shifts move samples, the shift theorem moves a band-limited trace, linear halves a spike.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the timeshift binding: whole shifts move samples, the shift
theorem moves a band-limited trace, linear halves a spike.'''
import numpy as np
import pytest

import gabbro_rs as g


def table(tmp_path, shifts, dt=np.float64):
    p = tmp_path / "s.zarr"
    g.smooth(np.asarray(shifts, dt), rect={1: 1}, out=p)
    return p


@pytest.mark.parametrize("dt", [np.float32, np.float64])
def test_whole_shifts_move_the_samples(tmp_path, dt):
    x = np.random.default_rng(4).standard_normal((4, 16)).astype(dt)
    ks = [0, 3, -2, 20]
    got = g.timeshift(x, shifts=table(tmp_path, ks), d={1: 1.0})
    assert got.dtype == dt
    for row, k in enumerate(ks):
        t = np.arange(16) - k
        want = np.where((t >= 0) & (t < 16), x[row, np.clip(t, 0, 15)], 0)
        np.testing.assert_array_equal(got[row], want)


def test_the_shift_theorem_moves_a_band_limited_trace(tmp_path):
    t = np.arange(256) * 0.002
    def ricker(t0):
        a = (np.pi * 10.0 * (t - t0)) ** 2
        return (1 - 2 * a) * np.exp(-a)
    x = np.array([ricker(0.25)] * 2)
    got = g.timeshift(x, shifts=table(tmp_path, [0.0173, -0.0391]), d={1: 0.002})
    np.testing.assert_allclose(got[0], ricker(0.25 + 0.0173), atol=1e-9)
    np.testing.assert_allclose(got[1], ricker(0.25 - 0.0391), atol=1e-9)


def test_half_a_sample_linear_shares_a_spike(tmp_path):
    x = np.zeros((1, 6))
    x[0, 2] = 1.0
    got = g.timeshift(x, shifts=table(tmp_path, [0.125]), interp="linear", d={1: 0.25})
    np.testing.assert_array_equal(got[0], [0, 0, 0.5, 0.5, 0, 0])


def test_one_shift_for_each_trace(tmp_path):
    with pytest.raises(ValueError, match="holds 2 values and the input 3 traces"):
        g.timeshift(np.ones((3, 8)), shifts=table(tmp_path, [0.0, 1.0]))
    with pytest.raises(ValueError, match="--shifts"):
        g.timeshift(np.ones((3, 8)))
