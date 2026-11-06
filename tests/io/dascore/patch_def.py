# the patch the dascore fixtures are written from, defined once.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the patch the dascore fixtures are written from, defined once.

numpy only: make_fixtures.py builds a DASCore patch from it, and
tests/io/test_interchange.py checks what gabbro reads against it,
so the data are ours and the suite never imports DASCore.
'''
import numpy as np

NDIST  = 6                                          # channels
NTIME  = 50                                         # samples per channel
DIST0  = 10.0                                       # [m] first channel
DDIST  = 2.0                                        # [m] channel spacing
DT_NS  = 4000000                                    # [ns] sample interval
START  = '2024-03-01T12:00:00.123456789'            # utc, first sample
ATTRS  = {'station': 'GB01', 'tag': 'fixture'}


def data():
    '''(distance, time) float64 values a float32 cast visibly rounds.'''
    d = np.arange(NDIST, dtype=np.float64)[:, None]
    t = np.arange(NTIME, dtype=np.float64)[None, :]
    return np.sin(0.3 * t + 0.7 * d) / 3.0 + 0.01 * d


def distance():
    '''[m] the channel positions.'''
    return DIST0 + DDIST * np.arange(NDIST, dtype=np.float64)


def time():
    '''datetime64[ns] of every sample.'''
    return (np.datetime64(START, 'ns')
            + np.arange(NTIME, dtype=np.int64) * np.timedelta64(DT_NS, 'ns'))
