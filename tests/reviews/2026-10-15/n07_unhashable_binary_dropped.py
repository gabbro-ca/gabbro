# N7: a tool binary that is there but cannot be read silently drops out of the task key, so a replaced binary is no longer seen.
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
N7: a tool binary that is there but cannot be read silently drops out
of the task key, so a replaced binary is no longer seen.
ToolInfo.identity_hash returned None on any OSError, and the key then
carried no tool identity while an execute-only binary still ran
(outside review 2026-10-15, N7). a binary not there yet keeps its
identity of nothing by design (review 2026-09-26, 1.10). the flow here
registers a tool whose binary is mode 0111. exit 0 when gb plan
refuses naming the binary (or when running as root, which reads it
anyway), 1 otherwise.
'''
import os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[3])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-10-15' / 'n07'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
gone = WORK / 'gbsealed'
gone.write_text('#!/bin/sh\nexit 0\n')
gone.chmod(0o111)
if os.access(gone, os.R_OK):
    print('running as root: the execute-only binary stays readable, so nothing drops')
    sys.exit(0)
(WORK / 'flow.py').write_text(f'''
from gabbro.flow import Task, ToolInfo
def build(f):
    f.tool(ToolInfo(name='sealed', binary={str(gone)!r}))
    f.add(Task(name='a', tool='sealed', inputs=[], output='a.rsf'))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
p   = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', 'plan'], cwd=WORK,
                     capture_output=True, text=True, env=env)
out = (p.stdout + p.stderr).strip().splitlines()
ok  = (p.returncode != 0 and any(str(gone) in l for l in out)
       and not any('Traceback' in l for l in out))
print(f'gb plan exit {p.returncode}: {out[-1] if out else ""!r}')
sys.exit(0 if ok else 1)
