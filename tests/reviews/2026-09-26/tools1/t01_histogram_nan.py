# T1: histogram crashes on a NaN sample, and on min=nan.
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
T1: histogram crashes on a NaN sample, and on min=nan.

tools/histogram/main.c: a NaN passes the `v < lo || v > hi` drop test,
`k = (int)((v - lo) / width)` is undefined and lands at INT_MIN on
x86-64, and `cnt[k]++` writes far outside the bin array. exit 0 with
the NaN dropped and tallied, or a clean refusal, would be correct.
'''
import numpy as np

import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't01')
    v = np.array([0.5, np.nan, 0.25, 0.75], dtype='<f4')
    src = e.path('nan.rsf')
    common.rsfw.write_packed(src, common.rsfw.base_keys((4,), d=[1]), v.tobytes())
    ok = np.array([0.5, 0.2, 0.25, 0.75], dtype='<f4')
    good = e.path('ok.rsf')
    common.rsfw.write_packed(good, common.rsfw.base_keys((4,), d=[1]), ok.tobytes())

    bad = 0
    for label, inp, args in (('NaN sample, explicit range', src, ['n1=10', 'min=0', 'max=1']),
                             ('NaN sample, data range',     src, ['n1=10']),
                             ('min=nan on clean data',      good, ['n1=4', 'min=nan', 'max=1'])):
        rc, _, err = e.run([e.gb('histogram')] + args + [inp, e.path('h.rsf'), 'pack=y'])
        bad += common.verdict(common.crashed(rc),
                              f'histogram {label}: rc={rc} stderr={common.first_line(err)!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
