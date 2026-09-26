# T5: a secondary output (detrend trendout=, eventmask maskout=) named the same as the input truncates the input, exit 0.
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
T5: a secondary output (detrend trendout=, eventmask maskout=) named
the same as the input truncates the input, exit 0.

src/cli/gbcli.c gbcli_output refuses an output that is also an input
("a tool cannot read and overwrite one file"), but tools/detrend/main.c
opens trendout= and tools/eventmask/main.c opens maskout= with
gb_open_write straight from the parameter, so the guard is bypassed:
fopen("wb") truncates the input while it is being read. the same
shape exists in winselect keepout=/rmsout=, offgather, pickpanel.
naming the same file as the primary output is also accepted, and
the two handles then write one header in turn.
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't05')
    v = common.rsfw.float_ramp((100, 1))
    bad = 0

    src = e.path('din.rsf')
    common.rsfw.write_packed(src, common.rsfw.base_keys((100, 1), d=[1, 1]), v.tobytes())
    before = open(src, 'rb').read()
    rc, _, err = e.run([e.gb('detrend'), 'knot=10', 'smooth=0', f'trendout={src}', src,
                        e.path('dout.rsf'), 'pack=y'])
    after = open(src, 'rb').read()
    bad += common.verdict(after != before or rc == 0,
                          f'detrend trendout=<input>: rc={rc} input {len(before)} -> {len(after)} bytes '
                          f'stderr={common.first_line(err)!r}')

    src2 = e.path('ein.rsf')
    common.rsfw.write_packed(src2, common.rsfw.base_keys((100, 1), d=[1, 1]), v.tobytes())
    before = open(src2, 'rb').read()
    rc, _, err = e.run([e.gb('eventmask'), 'len=0', 'pct=25', 'ramp=0', f'maskout={src2}', src2,
                        e.path('eout.rsf'), 'pack=y'])
    after = open(src2, 'rb').read()
    bad += common.verdict(after != before or rc == 0,
                          f'eventmask maskout=<input>: rc={rc} input {len(before)} -> {len(after)} bytes '
                          f'stderr={common.first_line(err)!r}')

    src3 = e.path('din3.rsf')
    common.rsfw.write_packed(src3, common.rsfw.base_keys((100, 1), d=[1, 1]), v.tobytes())
    out3 = e.path('dout3.rsf')
    rc, _, err = e.run([e.gb('detrend'), 'knot=10', 'smooth=0', f'trendout={out3}', src3, out3,
                        'pack=y'])
    bad += common.verdict(rc == 0,
                          f'detrend trendout=<output>: rc={rc} stderr={common.first_line(err)!r} '
                          f'(two handles on one file, accepted)')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
