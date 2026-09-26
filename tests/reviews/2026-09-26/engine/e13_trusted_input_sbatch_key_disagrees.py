# E13: a trusted input (f.fetch default) replaced on disk: the driver keys the task with the digest it recorded at first sight (tier 'trust', never re-read), the sbatch worker keys it from a private empty cache, which reads the file.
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
'''
E13: a trusted input (f.fetch default) replaced on disk: the driver
keys the task with the digest it recorded at first sight (tier
'trust', never re-read), the sbatch worker keys it from a private
empty cache, which reads the file. the pending record lands under the
worker's key, the driver never finds it, and every gb run --executor
slurm resubmits the task until --verify=hash. the stub sbatch runs
the job script synchronously. exit 1 when present.
'''
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e13'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'stub').mkdir()
sbatch = WORK / 'stub' / 'sbatch'
## a stub that runs the job script to completion, then prints a jobid
sbatch.write_text('#!/bin/sh\ndir=$(dirname "$0")\nn=$(cat "$dir/count" 2>/dev/null || echo 100)\n'
                  'echo $((n + 1)) > "$dir/count"\nfor last; do :; done\nsh "$last" > /dev/null 2>&1\necho "$n"\n')
sbatch.chmod(0o755)
(WORK / 'stub' / 'scancel').write_text('#!/bin/sh\nexit 0\n')
(WORK / 'stub' / 'scancel').chmod(0o755)
FLOW = '''
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text() + '|' + str(params['v']))
def build(f):
    raw = f.fetch('raw.txt')
    f.add(Task(name='t', tool='py', inputs=[raw], output='out.txt', params={'v': %d}, action=act))
'''
(WORK / 'raw.txt').write_text('version A\n')
(WORK / 'flow.py').write_text(FLOW % 1)
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python',
       'PATH': f'{WORK}/stub:{os.environ.get("PATH", "")}'}

def gb(*argv):
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', *argv], cwd=WORK,
                       capture_output=True, text=True, env=env)
    return (p.stdout + p.stderr).strip().splitlines()

gb('run')                                                   # local: records the trusted digest
(WORK / 'raw.txt').write_text('version B, longer\n')          # a colleague replaces the raw file
(WORK / 'flow.py').write_text(FLOW % 2)                     # and a param edit forces a rebuild
first  = gb('run', '--executor', 'slurm')
plan1  = gb('plan')
second = gb('run', '--executor', 'slurm')
plan2  = gb('plan')
fixed  = gb('plan', '--verify=hash')
n_sub  = int((WORK / 'stub' / 'count').read_text()) - 100
print(f'after the worker ran: gb plan says {plan1[0]!r}; submissions so far {n_sub}; '
      f'second gb run: {second[0][:40]!r}; plan --verify=hash: {fixed[-1]!r}')
loops = plan1[0].startswith('run') and n_sub >= 2
sys.exit(1 if loops else 0)
