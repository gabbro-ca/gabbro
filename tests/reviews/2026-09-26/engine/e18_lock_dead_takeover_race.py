# !/usr/bin/env python3 E18: RunLock.acquire takes over a dead holder's lock by unlinking it and linking its own; two gb runs that both read the dead lock before either relinks both unlink (the second removes the first's fresh lock) and both end up holding the flow.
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
## E18: RunLock.acquire takes over a dead holder's lock by unlinking it
## and linking its own; two gb runs that both read the dead lock before
## either relinks both unlink (the second removes the first's fresh lock)
## and both end up holding the flow. the race window is widened with a
## sleep inside _dead, nothing else is patched. exit 1 when present.
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e18'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
PROG = '''
import json, os, socket, sys, time
sys.path.insert(0, sys.argv[2])
from gabbro.flow import lock
real = lock.RunLock._dead
def slow(self, holder):
    r = real(self, holder)
    time.sleep(1.0)
    return r
lock.RunLock._dead = slow
rl = lock.RunLock(sys.argv[1], 'run', argv=[])
try:
    rl.acquire()
    print('held', os.getpid(), flush=True)
    time.sleep(2.0)
    rl.release()
except lock.LockHeld as exc:
    print('refused', os.getpid())
'''
## a lock left by a pid that no longer exists on this host
dead = 2 ** 22 - 7
(WORK / 'run.lock').write_text(json.dumps({'host': __import__('socket').gethostname(), 'pid': dead,
                                           'started': 'x', 'command': 'gb run'}))
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}
procs = [subprocess.Popen([sys.executable, '-B', '-c', PROG, str(WORK), f'{ROOT}/python'],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) for _ in range(2)]
outs = [p.communicate()[0].strip() for p in procs]
held = sum(1 for o in outs if o.startswith('held'))
print(f'two runs racing on a dead lock: {outs[0]!r} / {outs[1]!r}: {held} holder(s)')
sys.exit(1 if held == 2 else 0)
