# tests of the dd binding: every type to every other, with narrowing's truncation and saturation, and complex made real.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''tests of the dd binding: every type to every other, with narrowing's
truncation and saturation, and complex made real.'''
import numpy as np
import pytest

import gabbro_rs as g

TYPES = {'float': np.float32, 'double': np.float64, 'complex': np.complex64,
         'int': np.int32, 'short': np.int16, 'uchar': np.uint8}


def narrowed(x, to):
    '''numpy's value of x as `to`, by dd's rule: toward zero, at the limits, nan as 0'''
    r = np.real(x).astype(np.float64)
    if np.issubdtype(to, np.integer):
        info = np.iinfo(to)
        r = np.nan_to_num(np.trunc(r), nan=0.0)
        return np.clip(r, info.min, info.max).astype(to)
    return r.astype(to)


@pytest.mark.parametrize("src", list(TYPES))
@pytest.mark.parametrize("to", list(TYPES))
def test_every_type_to_every_other(src, to):
    rng = np.random.default_rng(7)
    x = (rng.standard_normal((3, 16)) * 300).astype(np.float64)
    x = x + 1j * x[::-1] if src == 'complex' else x
    x = narrowed(x, TYPES[src]) if src != 'complex' else x.astype(np.complex64)
    y = g.dd(x, type=to)
    assert y.dtype == TYPES[to]
    if to == 'complex':
        want = x.astype(np.complex64)
    else:
        want = narrowed(x, TYPES[to])
    np.testing.assert_array_equal(y, want)


def test_narrowing_truncates_saturates_and_zeroes_nan():
    x = np.array([[2.7, -2.7, 1e10, -1e10, np.nan, 300.0]], dtype=np.float32)
    np.testing.assert_array_equal(g.dd(x, type='int'), [[2, -2, 2**31 - 1, -2**31, 0, 300]])
    np.testing.assert_array_equal(g.dd(x, type='uchar'), [[2, 0, 255, 0, 0, 255]])
    np.testing.assert_array_equal(g.dd(x, type='short'), [[2, -2, 32767, -32768, 0, 300]])


def test_the_type_is_kept_unless_said_and_bad_names_are_refused():
    x = np.arange(6, dtype=np.int16).reshape(2, 3)
    y = g.dd(x)
    assert y.dtype == np.int16
    np.testing.assert_array_equal(y, x)
    with pytest.raises(Exception, match='bogus'):
        g.dd(x, type='bogus')
    with pytest.raises(Exception, match='form'):
        g.dd(x, data_format='xdr_float')
    assert g.dd(x, data_format='native_double').dtype == np.float64
