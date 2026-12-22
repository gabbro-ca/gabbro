# tests of the options clap types, a name a tool takes and a count, given from python as the keyword's string or number.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the options clap types, a name a tool takes and a count,
given from python as the keyword's string or number.'''
import re

import numpy as np
import pytest

import gabbro_rs as g

A = np.random.default_rng(0).standard_normal((3, 5, 16)).astype("f4")


def test_a_name_is_given_as_its_string():
    np.testing.assert_array_equal(g.stack(A, op="median")[:, 0, :], np.median(A, axis=1))
    lin = g.mutter(A, t0=4, tlen=4)
    np.testing.assert_array_equal(g.mutter(A, t0=4, tlen=4, taper="linear"), lin)
    assert not np.array_equal(g.mutter(A, t0=4, tlen=4, taper="cosine"), lin)


def test_a_count_is_given_as_its_number():
    assert g.pwsmooth(A, p=0.5, rect=2).shape == A.shape
    assert g.dip(A, rect1=3, rect2=2, niter=1).shape == A.shape


@pytest.mark.parametrize("call, words", [
    (lambda: g.stack(A, op="middle"), "[possible values: mean, sum, rms"),
    (lambda: g.mutter(A, t0=4, taper="hann"), "[possible values: linear, cosine]"),
    (lambda: g.pwd(A), "the following required arguments were not provided"),
    (lambda: g.pwd(A, p=0.5, dip="dip.rsf"), "cannot be used with"),
    (lambda: g.pwsmooth(A, p=0.5, rect=0), "0 is not a count; it must be at least 1"),
    (lambda: g.dip(A, niter=-2), "-2 is not a count; it must be at least 1"),
])
def test_clap_refuses_what_it_can_check(call, words):
    with pytest.raises(ValueError, match=re.escape(words)):
        call()
