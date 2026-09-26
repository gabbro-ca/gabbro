# T3: a window half-width near INT_MAX overflows `2 * rect - 1` and `i + r - 1`, so agc, dip and eventmask crash, and agc's "a window wider than its axis is refused" is bypassed by a large rect.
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
T3: a window half-width near INT_MAX overflows `2 * rect - 1` and
`i + r - 1`, so agc, dip and eventmask crash, and agc's "a window
wider than its axis is refused" is bypassed by a large rect.

tools/agc/main.c (the refusal `2 * rect[ax] - 1 > n[ax]` and box_line's
`hi = i + r - 1`), tools/dip/main.c box_line, tools/eventmask/main.c
(`2 * len > n1`, `2 * rect - 1 > n1`, and the taper loop indexing
stk[n1 - 1 - i]). a refusal for any rect or len past the axis would be
correct.
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't03')
    v = common.rsfw.float_ramp((8, 4))
    src = e.path('in.rsf')
    common.rsfw.write_packed(src, common.rsfw.base_keys((8, 4)), v.tobytes())
    bad = 0
    cases = [
        ('agc rect1=2147483647',            'agc',       ['rect1=2147483647']),
        ('dip rect1=2147483647',            'dip',       ['rect1=2147483647']),
        ('eventmask len=2147483647',        'eventmask', ['len=2147483647', 'pct=25', 'ramp=0']),
        ('eventmask len=0 rect=2147483647', 'eventmask', ['len=0', 'rect=2147483647', 'pct=25', 'ramp=0']),
    ]
    for label, tool, args in cases:
        rc, _, err = e.run([e.gb(tool)] + args + [src, e.path('out.rsf'), 'pack=y'])
        bad += common.verdict(common.crashed(rc),
                              f'{label}: rc={rc} stderr={common.first_line(err)!r}')
    ## the refusal bypass: 2 * 1500000000 - 1 wraps negative, so a
    ## window of three thousand million samples on an axis of eight
    ## is accepted and silently clipped to the whole axis
    rc, _, err = e.run([e.gb('agc'), 'rect1=1500000000', src, e.path('out2.rsf'), 'pack=y'])
    bad += common.verdict(rc == 0,
                          f'agc rect1=1500000000 on n1=8: rc={rc} stderr={common.first_line(err)!r} '
                          f'(the toml promises a refusal for a window wider than its axis)')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
