# E28: under the pool a failing action stops admission (by design), the work in flight is recorded, and gb run exits nonzero.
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
E28: under the pool a failing action stops admission (by design), the
work in flight is recorded, and gb run exits nonzero. the defect: an
exception raised by a python action reaches the user as a bare
traceback instead of the one-line 'error: task a: ...' every other
failure prints (cli._run catches FlowError and ProcError only).
exit 1 when the traceback is bare.
'''
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path
ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e28'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'flow.py').write_text('''
import time
from pathlib import Path
from gabbro.flow import Task
def ok(inputs, output, params):
    time.sleep(0.3); Path(output).write_text('ok')
def bad(inputs, output, params):
    raise RuntimeError('boom')
def build(f):
    a = f.add(Task(name='a', tool='py', inputs=[], output='a.txt', action=bad))
    f.add(Task(name='b', tool='py', inputs=['a.txt'], output='b.txt', action=ok))
    f.add(Task(name='c', tool='py', inputs=[], output='c.txt', action=ok))
    f.add(Task(name='d', tool='py', inputs=['c.txt'], output='d.txt', action=ok))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'run', '--jobs', '3'], cwd=WORK,
                   capture_output=True, text=True, env=env)
q = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'plan'], cwd=WORK,
                   capture_output=True, text=True, env=env).stdout.strip().splitlines()
ok_lines = [l.split()[1] for l in q if l.startswith('ok')]
print(f'gb run rc={p.returncode}, stderr {p.stderr.strip()[:60]!r}; up to date after: {ok_lines}; '
      f'b.txt exists={(WORK / "b.txt").exists()}')
good = p.returncode != 0 and 'boom' in p.stderr and 'c' in ok_lines and not (WORK / 'b.txt').exists() \
    and not p.stderr.lstrip().startswith('Traceback')
sys.exit(0 if good else 1)
