# M2: Flow.add() accepts a second task under an existing name, and the task it shadows silently drops out of the plan.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
M2: Flow.add() accepts a second task under an existing name, and the
task it shadows silently drops out of the plan. add() refused two
tasks on one output but never two tasks of one name; the name registry
kept the last while both stayed in the task list, so gb plan counted
one task and the other never ran (outside review 2026-10-15, M2).
exit 0 when gb plan refuses the flow naming the duplicate, 1 otherwise.
'''
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[3])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-10-15' / 'm02'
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
    f.add(Task(name='sneaky', tool='py', inputs=[], output='one.txt', action=mk('one')))
    f.add(Task(name='sneaky', tool='py', inputs=[], output='two.txt', action=mk('two')))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
p   = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'plan'], cwd=WORK,
                     capture_output=True, text=True, env=env)
out = (p.stdout + p.stderr).strip().splitlines()
ok  = p.returncode != 0 and any('sneaky' in l for l in out)
print(f'gb plan exit {p.returncode}: {out[-1] if out else ""!r}')
sys.exit(0 if ok else 1)
