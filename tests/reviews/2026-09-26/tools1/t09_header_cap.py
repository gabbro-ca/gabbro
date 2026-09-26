# T9: the writer never checks GB_HDR_MAX, so a header near the cap gains a stamp line, crosses it, and the reader then truncates it silently: the output is unreadable, or misread, with exit 0.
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
T9: the writer never checks GB_HDR_MAX, so a header near the cap
gains a stamp line, crosses it, and the reader then truncates it
silently: the output is unreadable, or misread, with exit 0.

src/libgb/file.c gb_flush_header re-emits every inherited history
line and adds its own with no length check; slurp_header stops at
GB_HDR_MAX (1 MB) and gb_hdr_parse binds whatever keys lie inside
the first megabyte. because the writer emits in= last, the cut lands
on in= and every reader refuses the output; the tool that wrote it
exited 0. an input whose header is 1048575 bytes reads back (120
elements); clip writes it plus one stamp line and its output reads
"header declares no axes" or "no in= key", exit 0.
'''
import common
import os

HDR_MAX = 1 << 20


def prose(need):
    line = b'# ' + b'h' * 77 + b'\n'
    head = line * (need // len(line))
    rest = need % len(line)
    if rest < 3:
        head = head[:-len(line)]
        rest += len(line)
    return head + b'# ' + b'h' * (rest - 3) + b'\n'


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't09')
    keys = common.rsfw.base_keys((20, 6))
    data = common.rsfw.float_ramp((20, 6)).tobytes()
    bad  = 0

    ## 1. one byte under the cap in, over the cap out
    src  = e.path('under.rsf')
    tail = len(common.rsfw.header_text(keys + [('in', '"under.rsf@"')]))
    common.rsfw.write_split(src, keys, data, prose(HDR_MAX - 1 - tail))
    rc, out, err = e.run([e.gb('attr'), 'want=total', src])
    ok_in = rc == 0 and out.strip() == b'120'
    dst = e.path('clip.rsf')
    rc, _, err = e.run([e.gb('clip'), 'clip=0.5', src, dst, 'pack=y'])
    rc2, out2, err2 = e.run([e.gb('in'), dst])
    size = common.os.path.getsize(dst) if common.os.path.exists(dst) else 'no'
    bad += common.verdict(ok_in and rc == 0 and rc2 != 0,
                          f'clip on a {HDR_MAX - 1}-byte header: rc={rc}, its output is '
                          f'{size} bytes and in says '
                          f'{common.first_line(err2)!r} (rc={rc2})')

    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
