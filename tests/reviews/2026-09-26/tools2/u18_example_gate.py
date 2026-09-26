# !/usr/bin/env python3 U18: scripts/test_examples.py:84-89 checks the last command's exit status and an unanchored substring.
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
## U18: scripts/test_examples.py:84-89 checks the last command's exit
## status and an unanchored substring. beyond the echo trick the first
## review named, examples pass for the wrong reason today: nmo's
## expect is the untouched zero-offset trace, so the example passes
## with v=2; mask min=2, spike n1=6, winselect keep=51 and eleven more
## pass with their own first numeric parameter bumped; three expects
## are one character ('4', '6'); four examples put a ; before a last
## command that is not the tool, so the tool's exit status is not
## checked. exit 0 when every probe fails as it should, 1 otherwise.
##   u18_example_gate.py --build <dir>
import argparse
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')

## (tool, expect, the example with its own parameter changed)
MUTATED = [
    ('nmo',       '0:             0            0            0            1            0',
     'gbspike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | gbnmo v=2 | gbdisfil'),
    ('mask',      '0            0            1            0            0',
     'gbspike n1=5 k1=3 mag=5 | gbmask min=2 | gbdisfil'),
    ('spike',     '0            3            0            0            0',
     'gbspike n1=6 k1=2 mag=3 | gbdisfil'),
    ('winselect', '0:             1            1            2            2',
     'gbspike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | gbwinselect keep=51 | gbdisfil'),
    ('velan',     '0:             1',
     'gbspike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | gbvelan v0=0.5 dv=0.5 nv=3 rect=1 | gbwindow n2=1 f2=1 f1=3 n1=1 | gbdisfil'),
    ('spike',     '4',
     'gbspike n1=14 | gbattr want=total'),
    ('cp',        '4',
     'gbspike n1=4 pack=y > a.rsf; gbcp a.rsf b.rsf; false; gbin b.rsf'),
]


def run(build, cmd):
    work = tempfile.mkdtemp(prefix='u18-')
    env  = dict(os.environ, PATH=f'{build}:{os.environ.get("PATH", "")}',
                GB_DATAPATH=tempfile.mkdtemp(prefix='u18dp-'))
    p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env, capture_output=True, text=True)
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(env['GB_DATAPATH'], ignore_errors=True)
    return p.returncode, p.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    bad = []
    for tool, want, cmd in MUTATED:
        rc, out = run(build, cmd)
        passes = rc == 0 and want in out
        print(f'{tool:<10} {"PASSES" if passes else "fails "} the gate with: {cmd[-70:]}')
        if passes:
            bad.append(tool)
    print(f'defect present: {len(bad)} wrong commands satisfy their example' if bad else 'the gate rejects every wrong command')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
