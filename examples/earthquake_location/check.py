#!/usr/bin/env python3
# the earthquake-location example's claims, checked on the flow's outputs.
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
the earthquake-location example's claims, checked on the flow's outputs.

Every event converges from the catalogue's rough positions and the
three start depths, and for most of them the starts agree on the
depth. The station delays the model lacks move every absolute
location, but most of that error is shared by the cluster: the double
difference, which differences it away, brings the events' positions
about the cluster's centroid closer to the truth's than the absolute
locations do, while the centroid itself stays near the absolute one.
Run after gb run, in the flow's directory; exits 1 when any claim
fails.
'''
import sys

import numpy as np

import gabbro

sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

ZRANGE_MAX = 10.0      # [m] largest median spread of depth over the near-best starts
GAIN_MAX   = 0.75      # double-difference error about the centroid over the absolute one, at most
CENTRE_MAX = 50.0      # [m] largest move of the cluster's centroid by the double difference


def report(name, ok, detail):
    '''print one claim's verdict.

    Args:
        name   : what is claimed
        ok     : whether it holds
        detail : the numbers behind the verdict

    Returns:
        ok
    '''
    print(f'{"ok  " if ok else "FAIL"} {name}: {detail}')
    return ok


def load(path):
    '''the table as (columns, rows), float64'''
    return np.asarray(gabbro.open(path).array, dtype=np.float64)


def about_centre(pos):
    '''positions less their centroid'''
    return pos - pos.mean(0)


def main():
    ok  = True
    tr  = load('truth.rsf')
    ab  = load('abs.rsf')
    dd  = load('dd.rsf')
    n   = CFG['nev']

    ok &= report('every event converges', int(ab[:, 8].sum()) == n, f'{int(ab[:, 8].sum())} of {n}')
    zr  = float(np.median(ab[:, 12] - ab[:, 11]))
    ok &= report('the starts agree on the depth for most events', zr <= ZRANGE_MAX,
                 f'median spread {zr:.2f} m, at most {ZRANGE_MAX:g}')
    ok &= report('every event is relocated', int(dd[:, 4].sum()) == n, f'{int(dd[:, 4].sum())} of {n}')
    ea  = np.median(np.linalg.norm(about_centre(ab[:, :3]) - about_centre(tr[:, :3]), axis=1))
    ed  = np.median(np.linalg.norm(about_centre(dd[:, :3]) - about_centre(tr[:, :3]), axis=1))
    ok &= report('the double difference sharpens the cluster', ed <= GAIN_MAX * ea,
                 f'median error about the centroid {ed:.1f} m against {ea:.1f} m, at most {GAIN_MAX:g} of it')
    mv  = float(np.linalg.norm(dd[:, :3].mean(0) - ab[:, :3].mean(0)))
    ok &= report('the centroid stays near the absolute one', mv <= CENTRE_MAX,
                 f'moved {mv:.1f} m, at most {CENTRE_MAX:g}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
