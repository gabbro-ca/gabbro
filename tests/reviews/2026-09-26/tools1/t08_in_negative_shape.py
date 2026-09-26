# T8: in reports "-1 elements -4 bytes" and exits 0 on a header whose shape is negative or overflows int64, when it arrives on a pipe.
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
T8: in reports "-1 elements -4 bytes" and exits 0 on a header whose
shape is negative or overflows int64, when it arrives on a pipe.

tools/in/main.c report_text prints gb_size() as a count; gb_size
returns -1 for a negative n or an overflowing product (src/libgb/
file.c product()), and check_binary skips an inline binary "present
by construction". attr and disfil accept the same header and report
on whatever bytes arrive. a refusal naming the axis would be correct.
'''
import numpy as np

import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't08')
    bad = 0
    cases = [
        ('n1=-20 n2=6',        common.rsfw.base_keys((-20, 6))),
        ('n1..n5=70000',       common.rsfw.base_keys((70000,) * 5)),
    ]
    for label, keys in cases:
        stream = common.rsfw.packed_bytes(keys, np.zeros(120, '<f4').tobytes())
        rc, out, err = e.run([e.gb('in')], stdin=stream)
        text = out.decode('utf-8', 'replace')
        tail = [l for l in text.splitlines() if 'elements' in l]
        bad += common.verdict(rc == 0,
                              f'in on {label} over a pipe: rc={rc} printed {tail[0].strip() if tail else text!r}')
        rc, out, err = e.run([e.gb('attr'), 'want=total'], stdin=stream)
        bad += common.verdict(rc == 0,
                              f'attr want=total on {label} over a pipe: rc={rc} printed {out.decode().strip()!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
