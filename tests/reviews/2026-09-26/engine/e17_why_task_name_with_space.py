# !/usr/bin/env python3 E17: a task named from an output stem with a space ('my file.rsf' gives the name 'my file') is accepted at declaration; gb why on a consumer parses 'upstream my file will rebuild' with split()[1] and dies with KeyError: 'my'.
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
## E17: a task named from an output stem with a space ('my file.rsf'
## gives the name 'my file') is accepted at declaration; gb why on a
## consumer parses 'upstream my file will rebuild' with split()[1] and
## dies with KeyError: 'my'. exit 1 when present.
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e17'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text('x')
def build(f):
    f.add(Task(name=Path('my file.rsf').stem, tool='py', inputs=[], output='my file.rsf', action=act))
    f.add(Task(name='stack', tool='py', inputs=['my file.rsf'], output='stack.rsf', action=act))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'why', 'stack'], cwd=WORK,
                   capture_output=True, text=True, env=env)
last = (p.stderr.strip() or p.stdout.strip()).splitlines()[-1]
crash = p.returncode != 0 and 'KeyError' in last
print(f'gb why stack (upstream task named "my file"): rc={p.returncode} {last}')
sys.exit(1 if crash else 0)
