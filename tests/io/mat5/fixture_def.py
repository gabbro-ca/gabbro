# the mat5 fixture's contents: the variables scipy was asked to save.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the mat5 fixture's contents: the variables scipy was asked to save.

Every number is whole-number arithmetic, exact in its type, so the
suite makes the same values without scipy and holds what
gabbro.io.mat5 reads from the fixture to them. make_fixtures.py
writes the file from this page; tests/io/test_mat5.py reads it.
'''
import numpy as np


def ramp(shape, dtype, step=7919, span=2003):
    '''an array of the shape and type whose values are exact: a
    sawtooth of whole numbers, an eighth of them for floats.'''
    n = int(np.prod(shape))
    x = (np.arange(n, dtype=np.int64) * step) % span - span // 2
    if np.dtype(dtype).kind == 'f':
        return (x / 8.0).astype(dtype).reshape(shape)
    if np.dtype(dtype).kind == 'u':
        return (x % 251).astype(dtype).reshape(shape)
    return x.astype(dtype).reshape(shape)


def variables():
    '''{name: value} as gabbro.io.mat5 returns each.'''
    pegs = np.empty((5, 1), dtype=object)
    for k in range(5):
        pegs[k, 0] = str(101 + k)
    mixed = np.empty((1, 3), dtype=object)
    mixed[0, 0] = 'text'
    mixed[0, 1] = ramp((2, 2), 'i2')
    mixed[0, 2] = pegs[:2].copy()
    return {
        'coords':  ramp((6, 2), 'f8'),
        'single':  ramp((3, 4), 'f4'),
        'whole':   np.arange(12.0).reshape(3, 4),
        'int32s':  ramp((2, 5), 'i4'),
        'bytes':   ramp((2, 3), 'u1'),
        'wide':    np.array([[2 ** 40, -5]], dtype='i8'),
        'cube':    ramp((2, 3, 4), 'f8'),
        'cplx':    ramp((2, 3), 'f8') + 1j * ramp((2, 3), 'f8', step=31),
        'flags':   np.array([[True, False], [False, True]]),
        'title':   'a station table',
        'rows':    ['abc', 'def', 'ghi'],
        'pegs':    pegs,
        'mixed':   mixed,
        'site':    {'name': 'mine', 'xy': ramp((1, 2), 'f8'),
                    'more': {'depth': np.array([[800.0]])}},
        'nothing': np.zeros((0, 3)),
        'one':     np.array([[3.5]]),
    }
