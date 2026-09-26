# E16: two tasks with different names and the same output are accepted (graph._declare and Flow.add check the name only; by_out keeps the last).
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
E16: two tasks with different names and the same output are accepted
(graph._declare and Flow.add check the name only; by_out keeps the
last). under the pool both run at once, the file holds whichever
finished last, and _record reads the file after the race, so the
loser's record vouches for the winner's bytes: gb plan then reports
both up to date while one task's output is not on disk. serially
(--jobs 1) the two flip the file and rebuild forever. exit 1 when present.
'''
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e16'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def mk(tag):
    def act(inputs, output, params):
        Path(output).write_text(tag)
    return act
def build(f):
    f.add(Task(name='a', tool='py', inputs=[], output='out.txt', params={'v': 1}, action=mk('from a')))
    f.add(Task(name='b', tool='py', inputs=[], output='out.txt', params={'v': 2}, action=mk('from b')))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}

def gb(*argv):
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', *argv], cwd=WORK,
                       capture_output=True, text=True, env=env)
    return p.returncode, (p.stdout + p.stderr).strip().splitlines()

rc0, r0 = gb('plan')
refused = rc0 != 0
if refused:
    print(f'plan refused the flow: {r0[-1]!r}')
    sys.exit(0)
gb('run', '--jobs', '2')
gb('run', '--jobs', '2')
o1 = (WORK / 'out.txt').read_text()
rc2, p2 = gb('plan')
gb('run', '--jobs', '1')
o2 = (WORK / 'out.txt').read_text()
rc3, p3 = gb('plan')
print(f'plan accepted both tasks: {not refused}; after run --jobs 2: out={o1!r}, plan: {p2[-1]!r}; '
      f'after run --jobs 1: out={o2!r}, plan: {p3[-1]!r}')
lost = not refused and p2[-1].startswith('0 of')
sys.exit(1 if lost else 0)
