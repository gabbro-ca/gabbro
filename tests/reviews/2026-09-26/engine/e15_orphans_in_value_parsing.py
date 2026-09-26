# !/usr/bin/env python3 E15: datapath._in_value reads in= only as a whole line, double-quoted or bare.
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
## E15: datapath._in_value reads in= only as a whole line, double-quoted
## or bare. a header whose in= shares a line with other keys, or is
## single-quoted, is read fine by the C library (gbattr) but gb orphans
## reports the binary as unreadable or detached (detached is stale, so
## --remove deletes a binary in use). exit 1 when present.
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e15'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
GB  = f'{ROOT}/build-make/gb'
env = {**os.environ, 'GB_DATAPATH': str(WORK / 'dp'), 'PYTHONPATH': f'{ROOT}/python'}

def run(*argv):
    p = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=WORK)
    return p.returncode, (p.stdout + p.stderr).strip()

bad = 0
for label, name, rewrite in (
        ('in= mid-line', 'one.rsf',
         lambda lines: [' '.join(l for l in lines if not l.startswith('#'))]),
        ('single-quoted in=', 'two.rsf',
         lambda lines: [l.replace('in="', "in='").replace('@"', "@'") for l in lines])):
    run(GB, 'spike', 'n1=10', 'pack=n', name)
    hdr = WORK / name
    hdr.write_text('\n'.join(rewrite(hdr.read_text().splitlines())) + '\n')
    attr = run(GB, 'attr', name)[0]
    rc, rep = run(GB, 'orphans')
    status = next((l.split()[0] for l in rep.splitlines() if name in l and l.split()[0] in
                   ('orphan', 'renamed', 'detached', 'unreadable')), 'ok')
    print(f'{label:18s}: gbattr rc={attr} (the library reads it); gb orphans status {status!r}'
          + ('  stale, --remove would delete it' if status == 'detached' else '')
          + ('  wrong report' if status == 'unreadable' else ''))
    bad |= attr == 0 and status != 'ok'
    hdr.unlink()
    for p in (WORK / 'dp').rglob('*@'):
        p.unlink()
sys.exit(1 if bad else 0)
