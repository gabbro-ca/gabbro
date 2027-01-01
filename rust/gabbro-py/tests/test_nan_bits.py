# tests of a NaN's bits through the bindings: kept by a tool that only moves samples, the one pattern from one that computes.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of a NaN's bits through the bindings: kept by a tool that only
moves samples, the one pattern from one that computes (ADR 0083, amended
for issue #707).'''
import numpy as np

import gabbro_rs as g

# both signs, quiet and signaling, with and without a payload, among numbers
BITS = np.array([[0x7FC00001, 0xFFC00000, 0x7F800001, 0x3F800000],
                 [0xFF812345, 0x7FC00000, 0x7F800000, 0xC0400000]], dtype=np.uint32)
ONE = 0x7FC00000


def test_a_tool_that_moves_samples_keeps_each_nans_bits():
    x = BITS.view(np.float32)
    np.testing.assert_array_equal(g.cp(x).view(np.uint32), BITS)
    np.testing.assert_array_equal(g.window(x, f={1: 1}).view(np.uint32), BITS[:, 1:])
    np.testing.assert_array_equal(g.chain(x, "window --f=1=1", "cp").view(np.uint32),
                                  BITS[:, 1:])


def test_a_tool_that_computes_writes_every_nan_as_the_one_pattern():
    x = BITS.view(np.float32)
    for y in (g.scale(x, dscale=1), g.chain(x, "window --f=1=1", "scale --dscale=1")):
        bits = y.view(np.uint32)
        assert (bits[np.isnan(y)] == ONE).all()
        assert np.isnan(y).sum() == np.isnan(x[:, -y.shape[1]:]).sum()


def test_cube_write_keeps_each_nans_bits(tmp_path, monkeypatch):
    for k in ("HOME", "XDG_CACHE_HOME", "LOCALAPPDATA"):
        monkeypatch.setenv(k, str(tmp_path / k.lower()))
    g.Cube(BITS.view(np.float32)).write(tmp_path / "o.rsf")
    np.testing.assert_array_equal(np.asarray(g.open(tmp_path / "o.rsf").data).view(np.uint32), BITS)
