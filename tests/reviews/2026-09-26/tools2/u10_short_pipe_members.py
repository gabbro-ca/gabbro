# !/usr/bin/env python3 U10: the read-until-zero pattern of review 4.2 (dd, cp, noise, mask) has two more members, put (main.c:185-195) and scale axis=0 (main.c:138-148), and a mirror image nobody named: a stream with more bytes than the header declares makes mask, noise, scale and put write every element they read, so the output declares fewer elements than it holds, exit 0.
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
## U10: the read-until-zero pattern of review 4.2 (dd, cp, noise, mask)
## has two more members, put (main.c:185-195) and scale axis=0
## (main.c:138-148), and a mirror image nobody named: a stream with
## more bytes than the header declares makes mask, noise, scale and
## put write every element they read, so the output declares fewer
## elements than it holds, exit 0. exit 0 when each refuses, 1 otherwise.
##   u10_short_pipe_members.py --build <dir>
import argparse
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
SEP = b'\x0c\x0c\x04'


def hdr(n, binary):
    return (f'n1={n}\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n').encode() + SEP + binary


def consistent(raw):
    at   = raw.find(SEP)
    keys = dict(t.split('=', 1) for t in raw[:at].decode().split() if '=' in t and not t.startswith('#'))
    return int(keys['n1']) * 4 == len(raw) - at - len(SEP), int(keys['n1']), (len(raw) - at - 3) // 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u10-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    cases = [
        ('put short',   ['gbput', 'label1=x'],   hdr(64, struct.pack('<16f', *range(16)))),
        ('scale short', ['gbscale', 'dscale=2'], hdr(64, struct.pack('<16f', *range(16)))),
        ('mask long',   ['gbmask', 'min=0'],     hdr(16, struct.pack('<64f', *range(64)))),
        ('put long',    ['gbput', 'label1=x'],   hdr(16, struct.pack('<64f', *range(64)))),
        ('scale long',  ['gbscale', 'dscale=2'], hdr(16, struct.pack('<64f', *range(64)))),
    ]
    bad = []
    for name, args, stdin in cases:
        p = subprocess.run(args + ['pack=y'], cwd=work, env=env, input=stdin, capture_output=True)
        if p.returncode == 0:
            ok, declared, held = consistent(p.stdout)
            print(f'{name:<12} rc=0 output declares {declared} elements, holds {held}: {"consistent" if ok else "LIES"}')
            if not ok:
                bad.append(name)
        else:
            print(f'{name:<12} rc={p.returncode} {p.stderr.decode().strip()[:60]}')
    print('defect present: ' + ', '.join(bad) if bad else 'short and long streams are refused')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
