# !/usr/bin/env python3 E14: a split header moved to another directory (mv a/x.rsf b/x.rsf) keeps an absolute in= and reads its binary fine; gb orphans looks for a claimant only in the directory the mirror inverts to, classifies the binary as orphan, and --remove deletes it: the moved header is then unreadable.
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
## E14: a split header moved to another directory (mv a/x.rsf b/x.rsf)
## keeps an absolute in= and reads its binary fine; gb orphans looks for
## a claimant only in the directory the mirror inverts to, classifies the
## binary as orphan, and --remove deletes it: the moved header is then
## unreadable. exit 1 when present.
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e14'
if WORK.exists():
    shutil.rmtree(WORK)
(WORK / 'a').mkdir(parents=True)
(WORK / 'b').mkdir()
GB  = f'{ROOT}/build-make/gb'
env = {**os.environ, 'GB_DATAPATH': str(WORK / 'dp'), 'PYTHONPATH': f'{ROOT}/python'}

def run(*argv):
    p = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=WORK)
    return p.returncode, (p.stdout + p.stderr).strip()

run(GB, 'spike', 'n1=10', 'pack=n', 'a/x.rsf')
os.replace(WORK / 'a' / 'x.rsf', WORK / 'b' / 'x.rsf')
inline = next(l for l in (WORK / 'b' / 'x.rsf').read_text().splitlines() if l.startswith('in='))
before = run(GB, 'attr', 'b/x.rsf')[0]
rc, rep = run(GB, 'orphans', '--remove')
status = next((l.split()[0] for l in rep.splitlines() if l.strip().startswith(('orphan', 'renamed', 'detached', 'ok'))), '?')
after  = run(GB, 'attr', 'b/x.rsf')
gone   = not any(p.name == 'x.rsf@' for p in (WORK / 'dp').rglob('*'))
print(f'moved header in= is absolute ({inline[:20]}...); gbattr before --remove rc={before}; '
      f'gb orphans classified it {status!r}; binary deleted={gone}; gbattr after rc={after[0]}: {after[1].splitlines()[-1][:60]}')
sys.exit(1 if (before == 0 and gone and after[0] != 0) else 0)
