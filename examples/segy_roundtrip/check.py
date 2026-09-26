#!/usr/bin/env python3
# the SEG-Y example's claim, checked on the flow's outputs.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the SEG-Y example's claim, checked on the flow's outputs.

Every SEG-Y file is a 3600-byte reel header and one 240-byte header
per trace ahead of its 4-byte samples. IEEE floats (format 5) come
back bit for bit, axes included. IBM floats (format 1) come back
rounded, never by more than 2^-21 of a sample, since an IBM single
keeps at least 21 significant bits and the writer rounds to nearest.
And the IBM cube read back and written again gives the first SEG-Y
file byte for byte. Run after gb run, in the flow's directory; exits
1 when any claim fails.
'''
import sys
from pathlib import Path

import numpy as np

import gabbro

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

REEL     = 3600     # [bytes] textual and binary reel headers
TRACE    = 240      # [bytes] one trace header
SAMPLE   = 4        # [bytes] one sample, IBM or IEEE
IBM_BITS = 21       # least significant bits of a normalized IBM single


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


def axes_of(f):
    '''(n, d, o) of every axis of an open rsf file.'''
    return [(a.n, a.d, a.o) for a in f.axes]


def main():
    c    = CFG
    ok   = True
    cube = gabbro.open('cube.rsf')
    orig = np.asarray(cube.array)

    ## the files are the layout the standard fixes
    want = REEL + c['ntr'] * (TRACE + SAMPLE * c['nt'])
    for name in ('ibm.sgy', 'ieee.sgy', 'ibm-again.sgy'):
        size = Path(name).stat().st_size
        ok  &= report(f'{name} layout', size == want,
                      f'{size} bytes, want {want}')

    ## IEEE: bit for bit
    back = gabbro.open('ieee-back.rsf')
    same = np.array_equal(np.asarray(back.array).view(np.uint32),
                          orig.view(np.uint32))
    ok  &= report('IEEE round trip', same and axes_of(back) == axes_of(cube),
                  f'samples bit for bit: {same}; axes {axes_of(back)}, '
                  f'want {axes_of(cube)}')

    ## IBM: rounded, within half a unit in the 21st bit
    back = np.asarray(gabbro.open('ibm-back.rsf').array, dtype=np.float64)
    rel  = np.abs(back - orig) / np.abs(orig)
    ok  &= report('IBM round trip', 0 < rel.max() <= 2.0 ** -IBM_BITS,
                  f'largest relative error {rel.max():.3e}, at most 2^-21 = '
                  f'{2.0 ** -IBM_BITS:.3e}; {np.mean(rel > 0):.0%} of '
                  f'samples rounded')

    ## SEG-Y to RSF to SEG-Y: byte for byte
    same = Path('ibm.sgy').read_bytes() == Path('ibm-again.sgy').read_bytes()
    ok  &= report('SEG-Y, RSF, SEG-Y', same,
                  f'ibm-again.sgy is ibm.sgy byte for byte: {same}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
