# E19: the phase 4 rule (docs/phase-4-handoff.md) says gb plan never writes a file.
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
E19: the phase 4 rule (docs/phase-4-handoff.md) says gb plan never
writes a file. plan() calls cache.absorb_pending(), which writes
task rows to cache.db and unlinks the pending records, and every
content_hash miss inserts a fingerprint row. exit 1 when gb plan
writes cache.db or consumes a pending record.

amended 2026-09-26 11:05 MDT to the ruled behaviour
(docs/design/critic-review-2026-09-26.md sect. 9a item 3): the rule
names the work directory's cache as the one place gb plan may write,
and absorbing stays. the script digests the flow directory less
.gabbro before and after a fresh plan and a plan that absorbs a
pending record, and exits 1 when anything outside .gabbro changed;
cache.db written and the record consumed are reported, and allowed.
'''
import hashlib, json, os, shutil, subprocess, sys, time
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e19'
if WORK.exists():
    shutil.rmtree(WORK)
WORK.mkdir(parents=True)
(WORK / 'raw.txt').write_text('raw\n')
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def act(inputs, output, params):
    Path(output).write_text('x')
def build(f):
    f.add(Task(name='t', tool='py', inputs=['raw.txt'], output='out.txt', action=act))
''')
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python'}

def gb(*argv):
    return subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', *argv], cwd=WORK,
                          capture_output=True, text=True, env=env)

def state():
    ## every path under the flow directory but .gabbro, files by digest and mtime
    out = {}
    for d, dirs, files in os.walk(WORK):
        dirs[:] = [x for x in dirs if not (Path(d) == WORK and x == '.gabbro')]
        for f in files:
            q = Path(d) / f
            out[str(q.relative_to(WORK))] = (hashlib.blake2b(q.read_bytes()).hexdigest(),
                                             q.stat().st_mtime_ns)
        for x in dirs:
            out[str((Path(d) / x).relative_to(WORK)) + '/'] = None
    return out

db = WORK / '.gabbro' / 'cache.db'
s0 = state()
gb('plan')
s1 = state()
import sqlite3
rows = sqlite3.connect(db).execute('select count(*) from fingerprint').fetchone()[0] if db.exists() else 0
## a pending record from a cluster worker
gb('run')
(WORK / '.gabbro' / 'pending').mkdir(exist_ok=True)
rec = WORK / '.gabbro' / 'pending' / 'deadbeef.json'
rec.write_text(json.dumps({'key': 'deadbeef', 'output': 'out.txt', 'output_hash': 'nope', 'parts': {}, 'wall_ms': 1}))
s2 = state()
gb('plan')
s3 = state()
consumed = not rec.exists()
outside  = sorted(k for a, b in ((s0, s1), (s2, s3)) for k in set(a) | set(b) if a.get(k) != b.get(k))
print(f'a fresh gb plan created cache.db={db.exists()} with {rows} fingerprint row(s); '
      f'gb plan consumed a pending record: {consumed}; '
      f'written outside .gabbro: {outside or "nothing"}')
sys.exit(1 if outside else 0)
