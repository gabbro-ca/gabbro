# !/usr/bin/env python3 U2: an axis of length zero is divided by before the size guard runs: offgather (n1=0), pickpanel (n1=0), rotate (n1=0 or n2=0) and scale axis=1 (n1=0) die with SIGFPE; scale has already created the output and leaves a 0-byte file.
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
## U2: an axis of length zero is divided by before the size guard runs:
## offgather (n1=0), pickpanel (n1=0), rotate (n1=0 or n2=0) and
## scale axis=1 (n1=0) die with SIGFPE; scale has already created the
## output and leaves a 0-byte file. exit 0 when all refuse, 1 otherwise.
##   u02_zero_axis_sigfpe.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
SEP = b'\x0c\x0c\x04'

CASES = [
    ('offgather', (0, 2, 2), ['recs=recs.rsf', 'doff=100']),
    ('pickpanel', (0, 3, 1), []),
    ('rotate',    (0, 3, 1), ['rot1=1']),
    ('rotate',    (3, 0, 1), ['rot1=1']),
    ('scale',     (0, 3, 1), ['axis=1']),
]


def header(n1, n2, n3):
    return (f'n1={n1}\nn2={n2}\nn3={n3}\nd1=1\nesize=4\n'
            f'data_format="native_float"\nin="stdin"\n\n').encode() + SEP


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u02-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    subprocess.run(['bash', '-c', 'gbspike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=100 pack=y > recs.rsf'],
                   cwd=work, env=env, capture_output=True)
    crashed = []
    for tool, shape, args in CASES:
        out = os.path.join(work, 'o.rsf')
        if os.path.exists(out):
            os.unlink(out)
        p = subprocess.run(['timeout', '10', f'gb{tool}'] + args + ['out=o.rsf', 'pack=y'],
                           cwd=work, env=env, input=header(*shape), capture_output=True)
        rc    = p.returncode if p.returncode >= 0 else 128 - p.returncode
        left  = os.path.exists(out)
        state = 'SIGFPE' if rc == 136 else ('refused' if rc == 1 else f'rc={rc}')
        print(f'{tool:<10} n1,n2,n3={shape} {" ".join(args):<22} {state:<8} output left: {left}')
        if rc >= 128:
            crashed.append(tool)
    print('defect present: ' + ', '.join(crashed) if crashed else 'every tool refuses a zero-length axis')
    return 1 if crashed else 0


if __name__ == '__main__':
    sys.exit(main())
