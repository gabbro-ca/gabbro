# !/usr/bin/env python3 U11: the raw-copying tools move gb_esize() bytes per element, which trusts the header's esize over data_format (review 4.9), but the output header they write carries the format's own esize (gb_format_set, file.c:307).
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
## U11: the raw-copying tools move gb_esize() bytes per element, which
## trusts the header's esize over data_format (review 4.9), but the
## output header they write carries the format's own esize
## (gb_format_set, file.c:307). with esize=8 data_format=native_float
## and a binary of n*8 bytes, pad, put, reverse, rotate, spray, transp
## and window write n*8 bytes under a header saying esize=4, exit 0;
## with esize=4 data_format=native_complex they write n*4 bytes under
## esize=8. either output is refused by every reader. exit 0 when
## refused or consistent, 1 when a header lies.
##   u11_esize_raw_copy.py --build <dir>
import argparse
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
SEP = b'\x0c\x0c\x04'
ES  = {'native_float': 4, 'native_int': 4, 'native_complex': 8, 'native_uchar': 1, 'xdr_float': 4}


def hdr(esize, fmt, binary):
    return (f'n1=8\nn2=2\nd1=1\nesize={esize}\ndata_format="{fmt}"\nin="stdin"\n\n').encode() + SEP + binary


def consistent(raw):
    at   = raw.find(SEP)
    keys = dict(t.split('=', 1) for t in raw[:at].decode().split() if '=' in t and not t.startswith('#'))
    n    = int(keys['n1']) * int(keys.get('n2', 1)) * int(keys.get('n3', 1))
    fmt  = keys.get('data_format', 'native_float').strip('"')
    return n * ES[fmt] == len(raw) - at - len(SEP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u11-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    tools = [('pad', ['end1=1']), ('put', ['label1=x']), ('reverse', []), ('rotate', ['rot1=1']),
             ('spray', ['axis=3', 'n=2']), ('transp', ['plane=12']), ('window', ['f1=1', 'n1=2'])]
    inputs = [('esize=8 native_float', hdr(8, 'native_float', struct.pack('<32f', *range(32)))),
              ('esize=4 native_complex', hdr(4, 'native_complex', struct.pack('<16f', *range(16))))]
    bad = []
    for label, stdin in inputs:
        for tool, args in tools:
            p = subprocess.run([f'gb{tool}'] + args + ['pack=y'], cwd=work, env=env, input=stdin, capture_output=True)
            if p.returncode == 0:
                ok = consistent(p.stdout)
                print(f'{label:<24} {tool:<8} rc=0 output {"consistent" if ok else "LIES about its size"}')
                if not ok:
                    bad.append(f'{tool} ({label})')
            else:
                print(f'{label:<24} {tool:<8} rc={p.returncode} {p.stderr.decode().strip()[:50]}')
    print('defect present: ' + ', '.join(bad) if bad else 'esize and data_format are reconciled')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
