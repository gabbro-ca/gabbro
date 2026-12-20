#!/usr/bin/env python3
# the f-k filter example's claims, checked on the flow's outputs.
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
the f-k filter example's claims, checked on the flow's outputs.

The chain fft1, fft3, add mode=mul and the two inverses gives the
gather back under a mask of ones, to ROUND of its peak; and under the
mask of the slow side of the boundary it keeps the slow event, within
KEEP of its energy, and removes the fast one, leaving less than DROP
of it, both away from the ends of the line (EDGE traces), where the
transform along the traces wraps. Run after gb run, in the flow's
directory; exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

ROUND = 1e-5        # largest difference after the round trip, a fraction of the gather's peak
KEEP  = 0.10        # largest misfit to the slow event alone, a fraction of its norm
DROP  = 0.10        # largest share of the fast event left
EDGE  = 16          # [traces] left out at each end of the line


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
    '''the samples of path in numpy order, float64.'''
    return np.asarray(gabbro.open(path).array, dtype=np.float64)


def main():
    gather = load('gather.rsf')
    slow   = load('slow.rsf')
    kept   = load('kept.rsf')
    same   = load('same.rsf')
    mid    = slice(EDGE, CFG['nx'] - EDGE)
    ok     = True

    err = float(np.abs(same - gather).max() / np.abs(gather).max())
    ok &= report('a mask of ones gives the gather back', err <= ROUND, f'{err:.2e} of the peak, at most {ROUND:.0e}')
    mis  = float(np.linalg.norm(kept[mid] - slow[mid]) / np.linalg.norm(slow[mid]))
    fast = gather[mid] - slow[mid]
    left = float(np.linalg.norm(kept[mid] - slow[mid]) / np.linalg.norm(fast))
    ok &= report(f"the {CFG['vslow']:g} m/s event kept", mis <= KEEP, f'misfit {mis:.3f} of its norm, at most {KEEP}')
    ok &= report(f"the {CFG['vfast']:g} m/s event removed", left <= DROP, f'{left:.3f} of it left, at most {DROP}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
