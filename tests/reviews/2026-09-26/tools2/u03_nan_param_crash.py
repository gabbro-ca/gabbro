# !/usr/bin/env python3 U3: a parameter at its boundary reaches an (int) conversion or an int overflow and indexes memory: winselect keep=nan dies in percentile() (main.c:94-98); stretch power=1e300 in interp() (main.c:70-73); slant p0=nan and velan dv=inf in their (int)q (slant/main.c:243, velan/main.c:186); velan rect=2147483647 overflows i + rect - 1 (velan/main.c:205) and reads pfx[] below zero.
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
## U3: a parameter at its boundary reaches an (int) conversion or an
## int overflow and indexes memory: winselect keep=nan dies in
## percentile() (main.c:94-98); stretch power=1e300 in interp()
## (main.c:70-73); slant p0=nan and velan dv=inf in their (int)q
## (slant/main.c:243, velan/main.c:186); velan rect=2147483647
## overflows i + rect - 1 (velan/main.c:205) and reads pfx[] below
## zero. quantile pct=nan wraps to data[0] and writes nan, exit 0.
## exit 0 when every case refuses, 1 when one crashes.
##   u03_nan_param_crash.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')

CASES = [
    ('winselect keep=nan',     'gbspike n1=8 n2=4 n3=2 | gbwinselect keep=nan out=o.rsf pack=y'),
    ('stretch power=1e300',    'gbspike n1=4 d1=1 o1=2 | gbstretch power=1e300 out=o.rsf pack=y'),
    ('slant p0=nan',           'gbspike n1=8 n2=4 d1=1 | gbslant p0=nan dp=1 np=2 out=o.rsf pack=y'),
    ('velan dv=inf',           'gbspike n1=8 n2=4 d1=1 | gbvelan v0=1 dv=inf nv=2 out=o.rsf pack=y'),
    ('velan rect=2147483647',  'gbspike n1=8 n2=4 d1=1 | gbvelan v0=1 dv=1 nv=2 rect=2147483647 out=o.rsf pack=y'),
    ('resamp o1=nan',          'gbspike n1=8 d1=1 | gbresamp d1=0.5 o1=nan out=o.rsf pack=y'),
    ('quantile pct=nan',       'gbspike n1=5 | gbquantile pct=nan | gbdisfil'),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u03-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    bad = []
    for name, cmd in CASES:
        cmd = cmd.replace('| gb', '| timeout 10 gb', 1)
        p  = subprocess.run(['bash', '-c', cmd + '; echo rc=${PIPESTATUS[1]}'], cwd=work, env=env,
                            capture_output=True, text=True)
        rc = int(p.stdout.strip().split('rc=')[-1])
        state = 'SIGSEGV' if rc == 139 else ('refused' if rc == 1 else f'rc={rc}')
        tail  = p.stdout.strip().splitlines()[0][:50] if 'quantile' in name else p.stderr.strip()[:60]
        print(f'{name:<24} {state:<8} {tail}')
        if rc >= 128:
            bad.append(name)
    print('defect present: ' + ', '.join(bad) if bad else 'boundary parameters are refused')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
