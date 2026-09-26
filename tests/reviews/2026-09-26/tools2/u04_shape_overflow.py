# !/usr/bin/env python3 U4: spike, math (generating) and pad multiply the output shape in int64 with no overflow check (spike/main.c:187-188, math/main.c:278-279, pad/main.c:167-168).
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
## U4: spike, math (generating) and pad multiply the output shape in
## int64 with no overflow check (spike/main.c:187-188, math/main.c:278-279,
## pad/main.c:167-168). a product that wraps to zero writes a header
## whose product the reader computes as -1 over 0 bytes, exit 0; one
## that wraps positive runs until the disk is full. exit 0 when all
## three refuse, 1 otherwise.
##   u04_shape_overflow.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')

CASES = [
    ('spike', 'gbspike n1=1 n2=65536 n3=65536 n4=65536 n5=65536 pack=y out=o.rsf'),
    ('math',  'gbmath n1=1 n2=65536 n3=65536 n4=65536 n5=65536 result=1 pack=y out=o.rsf'),
    ('pad',   'gbspike n1=1 n2=1 n3=1 n4=1 n5=1 | gbpad end2=65535 end3=65535 end4=65535 end5=65535 pack=y out=o.rsf'),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u04-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    bad = []
    for tool, cmd in CASES:
        out = os.path.join(work, 'o.rsf')
        if os.path.exists(out):
            os.unlink(out)
        p  = subprocess.run(['bash', '-c', f'timeout 10 bash -c "{cmd}"; echo rc=$?'], cwd=work, env=env,
                            capture_output=True, text=True)
        rc = int(p.stdout.strip().split('rc=')[-1])
        a  = subprocess.run(['gbattr', 'o.rsf'], cwd=work, env=env, capture_output=True, text=True)
        verdict = a.stderr.strip()[:70] if os.path.exists(out) else 'no output'
        print(f'{tool:<6} rc={rc} output {os.path.getsize(out) if os.path.exists(out) else "-"} bytes; gbattr: {verdict}')
        if rc == 0 and a.returncode != 0:
            bad.append(tool)
    print('defect present: ' + ', '.join(bad) if bad else 'an overflowing shape is refused')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
