#!/usr/bin/env python3
# the su suite: the reel-less trace format, both byte orders, both ways.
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
# Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md
'''
the su suite: the reel-less trace format, both byte orders, both
ways, with fixtures built by struct.pack alone, never by the module
under test, and the converter driven through argv on top.

    python3 -B tests/io/test_su.py
'''
import contextlib
import io
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.io import convert, rsf, segy, su                  # noqa: E402

CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def refuses(fn, what, needle=''):
    try:
        fn()
    except segy.SegyError as exc:
        check(needle in str(exc),
              f'{what}: message {str(exc)!r} lacks {needle!r}')
    else:
        check(False, f'{what}: no refusal')


def run(*argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = convert.main(list(argv))
    return rc, err.getvalue()


def build_su(path, ntraces=3, ns=5, little=False, ns_override=None,
             junk=False):
    '''an SU file from struct.pack alone.'''
    bo = '<' if little else '>'
    out = bytearray()
    for t in range(ntraces):
        hdr = bytearray(240)
        hdr[0:4]     = struct.pack(bo + 'i', t + 1)
        hdr[28:30]   = struct.pack(bo + 'h', 1)
        hdr[36:40]   = struct.pack(bo + 'i', 10 * (t + 1))
        hdr[114:116] = struct.pack(bo + 'h',
                                   ns if ns_override is None
                                   else ns_override[t])
        hdr[116:118] = struct.pack(bo + 'h', 2000)
        hdr[108:110] = struct.pack(bo + 'h', 40)
        if junk:
            hdr[234] = 5
        out += hdr
        for s in range(ns):
            out += struct.pack(bo + 'f', (t + 1) + s / 8.0)
    Path(path).write_bytes(bytes(out))
    return bytes(out)


def main():
    with tempfile.TemporaryDirectory(prefix='gb-su-') as td:
        tmp = Path(td)

        ## both byte orders read; values and rows come out the same.
        for little in (False, True):
            path = tmp / f'l{int(little)}.su'
            original = build_su(path, little=little)
            f = su.open(path)
            check(f.little == little,
                  f'byte order {little}: settled {f.little}')
            check(f.ntraces == 3 and f.ns == 5,
                  f'geometry {f.ntraces}x{f.ns}')
            check(f.data[1, 4] == np.float32(2.5), 'sample value wrong')
            check(list(f.headers[:, 11]) == [10, 20, 30],
                  'offset rows wrong')
            check((f.headers[:, 39] == 2000).all()
                  and (f.headers[:, 35] == 40).all(),
                  'dt or delrt rows wrong')

            ## the round trip is byte-identical in the stated order.
            out = tmp / f'l{int(little)}_out.su'
            su.write(out, f.data, headers=f.headers, little=f.little)
            check(out.read_bytes() == original,
                  f'byte order {little}: round trip not '
                  f'byte-identical')

        ## endian= forces the order; a wrong forcing refuses.
        path = tmp / 'l0.su'
        check(su.open(path, endian='big').ntraces == 3,
              'endian=big refused a big file')
        refuses(lambda: su.open(path, endian='little'),
                'wrong endian forced', 'whole trace records')

        ## refusals: truncation and varying ns; vendor bytes in
        ## 233-240 are carried, not refused (every byte has a row).
        cut = tmp / 'cut.su'
        cut.write_bytes(path.read_bytes()[:-3])
        refuses(lambda: su.open(cut), 'truncated', 'whole trace')
        vary = tmp / 'vary.su'
        build_su(vary, ns_override=[5, 4, 5])
        refuses(lambda: su.open(vary).headers, 'varying ns', 'varying')
        junk = tmp / 'junk.su'
        jbytes = build_su(junk, junk=True)
        fj = su.open(junk)
        check((fj.headers[:, 90] == 5 << 8).all(),
              'su bytes 233-240 not carried in the thn rows')
        jout = tmp / 'junk_out.su'
        su.write(jout, fj.data, headers=fj.headers, little=fj.little)
        check(jout.read_bytes() == jbytes,
              'su thn bytes did not round trip')

        ## writer refusals.
        refuses(lambda: su.write(tmp / 'w.su',
                                 np.zeros((0, 5), np.float32)),
                'no traces', 'no traces')
        refuses(lambda: su.write(tmp / 'w.su',
                                 np.zeros((1, 40000), np.float32)),
                'ns too large', 'two-byte ns')

        ## the converter: su to rsf to su, byte-identical, and the
        ## time axis from the dt and delrt rows.
        cube, hdr = tmp / 'c.rsf', tmp / 'h.rsf'
        rc, err = run('from=su', 'to=rsf', str(path), str(cube),
                      f'hdr={hdr}', 'pack=y')
        check(rc == 0, f'su to rsf rc={rc}: {err.strip()!r}')
        f = rsf.open(cube)
        check(f.axes[0].d == 0.002 and f.axes[0].o == 0.04,
              f'time axis {f.axes[0].d} {f.axes[0].o}')
        check(f.header.get('su_endian') == 'big', 'su_endian missing')
        back = tmp / 'back.su'
        rc, err = run('from=rsf', 'to=su', str(cube), str(back),
                      f'hdr={hdr}')
        check(rc == 0, f'rsf to su rc={rc}: {err.strip()!r}')
        check(back.read_bytes() == path.read_bytes(),
              'su -> rsf -> su is not byte-identical')

        ## a little-endian file keeps its order through the trip.
        lpath = tmp / 'l1.su'
        lcube = tmp / 'lc.rsf'
        lhdr = tmp / 'lh.rsf'
        lback = tmp / 'lback.su'
        run('from=su', 'to=rsf', str(lpath), str(lcube),
            f'hdr={lhdr}', 'pack=y')
        rc, err = run('from=rsf', 'to=su', str(lcube), str(lback),
                      f'hdr={lhdr}')
        check(rc == 0 and lback.read_bytes() == lpath.read_bytes(),
              'little-endian su did not round trip byte for byte')

        ## int data refuses toward su by name.
        icube = tmp / 'i.rsf'
        with rsf.create(icube, (rsf.Axis(4), rsf.Axis(2)),
                        dtype='int32', pack=True) as w:
            w.array[:] = 1
        rc, err = run('from=rsf', 'to=su', str(icube), str(tmp / 'x.su'))
        check(rc == 1 and 'floats only' in err,
              f'int to su: rc={rc}, {err.strip()!r}')

        ## hdr= is demanded on read, as for segy.
        rc, err = run('from=su', 'to=rsf', str(path), str(tmp / 'x.rsf'))
        check(rc == 1 and 'hdr=' in err,
              f'hdr demanded: rc={rc}, {err.strip()!r}')

    print(f'test_su: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
