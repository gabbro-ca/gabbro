# T2: inmo and nmo crash on a header whose o1 is nan.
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
T2: inmo and nmo crash on a header whose o1 is nan.

tools/inmo/main.c: `ax1.o < 0.0` is false for nan, so the origin check
passes; the moveout map tmap[] is all nan, the monotone check
`tmap[i] <= tmap[i - 1]` never fires, `p` is nan and `k = (int)p` is
undefined (INT_MIN on x86-64), and src[k] reads far outside the trace.
nmo has the same shape. a refusal naming o1 would be correct.
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't02')
    v = common.rsfw.float_ramp((20, 6))
    src = e.path('onan.rsf')
    common.rsfw.write_packed(src, common.rsfw.base_keys((20, 6), o=['nan', 0]), v.tobytes())
    bad = 0
    for tool in ('inmo', 'nmo'):
        rc, _, err = e.run([e.gb(tool), 'v=1', src, e.path(f'{tool}.rsf'), 'pack=y'])
        bad += common.verdict(common.crashed(rc),
                              f'{tool} v=1 on o1=nan: rc={rc} stderr={common.first_line(err)!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
