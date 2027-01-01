# the hdf5 fixtures' contents: what the HDF5 library was asked to write.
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
the hdf5 fixtures' contents: what the HDF5 library was asked to write.

Every array is whole-number arithmetic, exact in its type, so the
suite makes the same values without the library and holds what
gabbro.io.hdf5 reads from the fixtures to them. make_fixtures.py
writes the files from this page; tests/io/test_hdf5.py reads it.
'''
import numpy as np

MATLAB_HEAD = (b'MATLAB 7.3 MAT-file, Platform: PCWIN64, Created on: '
               b'Thu Jan  1 00:00:00 2026 HDF5 schema 1.00 .')
FILL        = -7.5              # the fill value of the dataset with holes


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


## library.h5: name -> (shape, dtype, what the library is asked for)
LIBRARY = {
    'plain':     ((6, 50), '<f8', {}),
    'packed':    ((5, 1003), '<i2', {'chunks': (2, 100), 'shuffle': True,
                                     'compression': 'gzip'}),
    'grid/cube': ((12, 30, 50), '>f4', {'chunks': (2, 5, 5)}),
    'bytes':     ((3, 40), '<u1', {'chunks': (3, 8),
                                   'compression': 'gzip'}),
    'wide':      ((2, 9), '>i8', {}),
}
## the dataset with holes: its shape, chunks, and the boxes written
HOLES       = ((4, 100), (2, 10))
HOLES_BOXES = (((0, 2), (20, 30), 1.0), ((3, 4), (95, 100), 2.0))
## matlab73.mat: the one dataset, as the real files hold theirs
GATHER      = ((7, 1200), '<f8', {'chunks': (7, 8), 'compression': 'gzip',
                                  'compression_opts': 3})
## the sawtooth's step for that dataset. compressed bytes read as text
## can spell a name scripts/check_no_m8r.py flags; make_fixtures.py
## refuses to write such a file, and another step here gives other bytes
GATHER_STEP = 7901


def gather():
    '''the dataset of matlab73.mat.'''
    return ramp(GATHER[0], GATHER[1], step=GATHER_STEP)


def holes():
    '''the dataset with holes as it reads: the fill value where no
    chunk was written.'''
    (shape, _) = HOLES
    out = np.full(shape, FILL)
    for (a, b), (c, d), val in HOLES_BOXES:
        out[a:b, c:d] = val
    return out
