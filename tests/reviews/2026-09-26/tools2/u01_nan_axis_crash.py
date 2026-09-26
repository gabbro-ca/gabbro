# !/usr/bin/env python3 U1: a nan or inf axis origin or interval in the header reaches an (int) conversion and indexes memory: nmo, velan, resamp, stretch and slant die with SIGSEGV.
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
## U1: a nan or inf axis origin or interval in the header reaches an
## (int) conversion and indexes memory: nmo, velan, resamp, stretch and
## slant die with SIGSEGV. reachable through gbput o1=nan, so any
## upstream tool can plant it. exit 0 when every tool refuses, 1 when
## one still crashes.
##   u01_nan_axis_crash.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')

CASES = [
    ('nmo',     'o1=nan', ['v=1']),
    ('nmo',     'o2=nan', ['v=1']),
    ('velan',   'o1=inf', ['v0=0.5', 'dv=0.5', 'nv=2']),
    ('resamp',  'o1=nan', ['d1=0.5']),
    ('stretch', 'd1=inf', []),
    ('slant',   'o2=nan', ['p0=0', 'dp=1', 'np=2']),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u01-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    crashed = []
    for tool, key, args in CASES:
        cmd = (f'gbspike n1=8 n2=2 d1=1 | gbput {key} | '
               f'timeout 10 gb{tool} {" ".join(args)} out=o.rsf pack=y')
        p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env, capture_output=True, text=True)
        rc = p.returncode
        state = 'SIGSEGV' if rc == 139 else ('refused' if rc == 1 else f'rc={rc}')
        print(f'{tool:<8} {key:<7} {state:<8} {p.stderr.strip().splitlines()[-1][:60] if p.stderr.strip() else ""}')
        if rc >= 128:
            crashed.append(tool)
    print('defect present: ' + ', '.join(crashed) if crashed else 'every tool refuses a nan or inf axis')
    return 1 if crashed else 0


if __name__ == '__main__':
    sys.exit(main())
