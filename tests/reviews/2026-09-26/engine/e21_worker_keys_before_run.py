# E21: the sbatch worker must key a task from the inputs as they were before it ran (review 2026-09-25, 2.1).
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
E21: the sbatch worker must key a task from the inputs as they were
before it ran (review 2026-09-25, 2.1). the action rewrites its own
input after reading it; the pending record's key must equal the key
the driver planned with, not one taken from the rewritten input.
exit 1 when the recorded key is the post-run key.
'''
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path
ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e21'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'raw.txt').write_text('version A\n')
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text())
    Path(inputs[0]).write_text('version B, replaced while the job ran\\n')
def build(f):
    f.add(Task(name='t', tool='py', inputs=['raw.txt'], output='out.txt', action=act))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
PROBE = '''
import sys, os
os.chdir(sys.argv[1]); sys.path.insert(0, os.getcwd())
from gabbro.flow.cli import load_flow
f = load_flow('flow.py', '.gabbro'); t = f.by_name['t']
print(f._key(f._parts(t, 'stat')))
'''
before = subprocess.run([sys.executable, '-B', '-c', PROBE, str(WORK)], capture_output=True,
                        text=True, env=env).stdout.strip()
subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.slurm', '--worker', '--flow', 'flow.py',
                '--workdir', '.gabbro', '--task', 't'], cwd=WORK, env=env, capture_output=True)
rec = json.loads(next((WORK / '.gabbro' / 'pending').glob('*.json')).read_text())
after = subprocess.run([sys.executable, '-B', '-c', PROBE, str(WORK)], capture_output=True,
                       text=True, env=env).stdout.strip()
print(f'planned key {before[:12]}; worker recorded {rec["key"][:12]}; post-run key {after[:12]}; '
      f'output holds {(WORK / "out.txt").read_text().strip()!r}')
sys.exit(1 if rec['key'] != before else 0)
