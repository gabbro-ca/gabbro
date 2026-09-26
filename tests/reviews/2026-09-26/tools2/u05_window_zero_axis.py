# !/usr/bin/env python3 U5: window's squeeze (main.c:209-233) keeps axes with n > 1 and axes with n == 1, so an axis with n = 0 vanishes from the output header: on an n1=8 n2=0 n3=2 input, window f1=1 n1=2 writes a header declaring 2 x 2 x 2 = 8 elements over 0 bytes, exit 0.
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
## U5: window's squeeze (main.c:209-233) keeps axes with n > 1 and
## axes with n == 1, so an axis with n = 0 vanishes from the output
## header: on an n1=8 n2=0 n3=2 input, window f1=1 n1=2 writes a header
## declaring 2 x 2 x 2 = 8 elements over 0 bytes, exit 0. exit 0 when
## the output is consistent or refused, 1 when the header lies.
##   u05_window_zero_axis.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
SEP = b'\x0c\x0c\x04'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u05-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    hdr   = b'n1=8\nn2=0\nn3=2\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n' + SEP
    p = subprocess.run(['gbwindow', 'f1=1', 'n1=2', 'out=o.rsf', 'pack=y'], cwd=work, env=env,
                       input=hdr, capture_output=True)
    raw = open(os.path.join(work, 'o.rsf'), 'rb').read() if os.path.exists(os.path.join(work, 'o.rsf')) else b''
    at  = raw.find(SEP)
    keys = dict(t.split('=', 1) for t in raw[:at].decode().split() if '=' in t and not t.startswith('#'))
    declared = 1
    for k in ('n1', 'n2', 'n3'):
        declared *= int(keys.get(k, 1))
    have = len(raw) - at - len(SEP) if at >= 0 else 0
    print(f'window rc={p.returncode}; output header n1={keys.get("n1")} n2={keys.get("n2")} '
          f'n3={keys.get("n3")} declares {declared} elements, binary holds {have} bytes')
    bad = p.returncode == 0 and declared * 4 != have
    print('defect present' if bad else 'output consistent')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
