# T7: a streaming tool whose input ends early exits 1 and leaves a partial output behind; a negative n on a pipe leaves an empty one.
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

#!/usr/bin/env python3
'''
T7: a streaming tool whose input ends early exits 1 and leaves a
partial output behind; a negative n on a pipe leaves an empty one.

tools/add, bandpass, cat, cut, detrend, fft1, fft3, headermath,
interleave open the output and write it block by block, then report
"the input ended early" and return 1 with the header and a partial
binary still on disk (a truncated packed file, or a split header
whose binary is short). add, cat, cp, dd and headermath open the
output before gb_copy_meta refuses a negative n, so an empty header
is left. the review's own standard is a refusal that leaves no
output, or removes it.
'''
import numpy as np
import os

import common

STREAMING = [
    ('add',        []),
    ('bandpass',   ['fhi=60']),
    ('cat',        ['axis=2']),
    ('cut',        ['f1=0', 'n1=3']),
    ('detrend',    ['knot=1', 'smooth=0']),
    ('fft1',       []),
    ('headermath', ['expr=N+1']),
]
NEGATIVE = [('add', []), ('cat', ['axis=2']), ('cp', []), ('dd', ['type=int']),
            ('headermath', ['expr=N+1'])]


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't07')
    keys = common.rsfw.base_keys((1000, 60))
    data = common.rsfw.float_ramp((1000, 60)).tobytes()
    full = common.rsfw.packed_bytes(keys, data)
    cut  = full[:len(full) - len(data) // 2]                    # half the binary
    bad  = 0
    for tool, args in STREAMING:
        out = e.path(f'{tool}_short.rsf')
        rc, _, err = e.run([e.gb(tool)] + args + ['-', 'pack=y', '-o', out], stdin=cut)
        left = common.os.path.exists(out) and common.os.path.getsize(out) > 0
        bad += common.verdict(rc != 0 and left,
                              f'{tool} on a half-delivered pipe: rc={rc}, output left '
                              f'{common.os.path.getsize(out) if left else 0} bytes, '
                              f'stderr={common.first_line(err)!r}')
    neg = common.rsfw.packed_bytes(common.rsfw.base_keys((-20, 6)),
                                   np.zeros(120, '<f4').tobytes())
    for tool, args in NEGATIVE:
        out = e.path(f'{tool}_neg.rsf')
        rc, _, err = e.run([e.gb(tool)] + args + ['-', 'pack=y', '-o', out], stdin=neg)
        left = common.os.path.exists(out)
        bad += common.verdict(rc != 0 and left,
                              f'{tool} on n1=-20 over a pipe: rc={rc}, output left={left}, '
                              f'stderr={common.first_line(err)!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
