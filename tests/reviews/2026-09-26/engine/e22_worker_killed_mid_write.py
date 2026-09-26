# !/usr/bin/env python3 E22: a worker killed mid-write (NODE_FAIL, then --requeue) leaves a partial output with a plausible header on disk and no pending record.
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
## E22: a worker killed mid-write (NODE_FAIL, then --requeue) leaves a
## partial output with a plausible header on disk and no pending record.
## the next driver plan must rebuild, and the requeued worker must
## overwrite the partial output and record it. exit 1 when the partial
## output reads as up to date or survives the requeue.
import json, os, shutil, signal, subprocess, sys
import tempfile
from pathlib import Path
ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e22'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'raw.txt').write_text('raw\n')
(WORK / 'flow.py').write_text('''
import os, signal
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text('n1=4\\nesize=1\\ndata_format="native_uchar"\\nin="stdin"\\n\\x0c\\x0c\\x04ab')
    if os.environ.get('E22_KILL') == '1':
        os.kill(os.getpid(), signal.SIGKILL)
    Path(output).write_text('n1=4\\nesize=1\\ndata_format="native_uchar"\\nin="stdin"\\n\\x0c\\x0c\\x04abcd')
def build(f):
    f.add(Task(name='t', tool='py', inputs=['raw.txt'], output='out.rsf', action=act))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
def worker(kill):
    e = {**env, 'E22_KILL': '1' if kill else '0'}
    return subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.slurm', '--worker', '--flow',
                           'flow.py', '--workdir', '.gabbro', '--task', 't'], cwd=WORK, env=e,
                          capture_output=True, text=True).returncode
def plan():
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'plan'], cwd=WORK, env=env,
                       capture_output=True, text=True)
    return p.stdout.strip().splitlines()[-1]
rc1     = worker(True)
partial = (WORK / 'out.rsf').exists() and (WORK / 'out.rsf').read_bytes().endswith(b'ab')
recs1   = list((WORK / '.gabbro' / 'pending').glob('*.json')) if (WORK / '.gabbro' / 'pending').exists() else []
plan1   = plan()
rc2     = worker(False)
recs2   = list((WORK / '.gabbro' / 'pending').glob('*.json'))
whole   = (WORK / 'out.rsf').read_bytes().endswith(b'abcd')
plan2   = plan()
print(f'killed worker rc={rc1}: partial output left={partial}, records={len(recs1)}, plan: {plan1!r}; '
      f'requeued worker rc={rc2}: output whole={whole}, records={len(recs2)}, plan: {plan2!r}')
ok = partial and not recs1 and plan1.startswith('1 of') and whole and len(recs2) == 1 and plan2.startswith('0 of')
sys.exit(0 if ok else 1)
