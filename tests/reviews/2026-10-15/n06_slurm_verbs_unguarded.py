# N6: gb status and gb cancel on a host without the slurm client tools end in a FileNotFoundError traceback, not a sentence.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
N6: gb status and gb cancel on a host without the slurm client tools
end in a FileNotFoundError traceback, not a sentence. the submission
path was guarded (review 2026-10-10, P3) so a missing command names
itself in one line; sacct, squeue and scancel under the status and
cancel verbs were not (outside review 2026-10-15, N6). the flow here
records one submitted job, and PATH holds none of the three commands.
exit 0 when both verbs exit nonzero with one line naming the missing
command and no traceback, 1 otherwise.
'''
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[3])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-10-15' / 'n06'
if WORK.exists():
    shutil.rmtree(WORK)
(WORK / 'bin').mkdir(parents=True)
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text('a')
def build(f):
    f.add(Task(name='a', tool='py', inputs=[], output='a.txt', action=act))
''')
(WORK / '.gabbro').mkdir()
(WORK / '.gabbro' / 'slurm_jobs.json').write_text(json.dumps({'a': '424242'}))
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python', 'PATH': str(WORK / 'bin')}

def gb(*argv):
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', *argv], cwd=WORK,
                       capture_output=True, text=True, env=env)
    return p.returncode, p.stderr.strip().splitlines()

ok = True
## gb cancel asks the queue before it cancels (issue #236), so the
## first missing command it meets may be sacct or squeue
for verb, cmds in (('status', ('sacct',)),
                   ('cancel', ('sacct', 'squeue', 'scancel'))):
    rc, err = gb(verb)
    good = (rc != 0 and not any('Traceback' in l for l in err)
            and any(c in l for c in cmds for l in err))
    print(f'gb {verb}: exit {rc}, {err[-1] if err else ""!r}')
    ok = ok and good
sys.exit(0 if ok else 1)
