# def keys_of(flowdir, seed='1', run=False): ## the keys as one gb process would compute them; seed varies hash randomization env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python', 'PYTHONHASHSEED': seed} argv = [sys.executable, '-B', '-c', PROBE, str(flowdir)] + (['run'] if run else []) p = subprocess.run(argv, capture_output=True, text=True, env=env) if p.returncode != 0: return {'ERROR': p.stderr.strip().splitlines()[-1]} return json.loads(p.stdout)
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
## E3: an action that is a callable class instance or a bound method is
## keyed by its class source only: an attribute set in __init__ (the
## constructor argument), a module-level helper __call__ reaches, and a
## method reached through self are all invisible to the key. exit 1 when
## an edit that changes the output leaves the key unchanged.
NAME = 'e03_callable_instance_and_bound_method'
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path

ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / NAME
PROBE = '''
import json, os, sys
os.chdir(sys.argv[1]); sys.path.insert(0, os.getcwd())
from gabbro.flow.cli import load_flow
flow = load_flow('flow.py', '.gabbro')
if len(sys.argv) > 2 and sys.argv[2] == 'run':
    flow.run()
out = {}
for t in flow.tasks:
    flow.cache.forget()
    out[t.name] = flow._key(flow._parts(t, 'stat'))
print(json.dumps(out))
'''

def keys_of(flowdir, seed='1', run=False):
    ## the keys as one gb process would compute them; seed varies hash randomization
    env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python', 'PYTHONHASHSEED': seed}
    argv = [sys.executable, '-B', '-c', PROBE, str(flowdir)] + (['run'] if run else [])
    p = subprocess.run(argv, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return {'ERROR': p.stderr.strip().splitlines()[-1]}
    return json.loads(p.stdout)

def fresh(files):
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    write(files)
    return WORK

def write(files):
    for fn, txt in files.items():
        p = WORK / fn
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt)

FLOW = '''
from pathlib import Path
from gabbro.flow import Task
%(pre)s
def build(f):
    f.add(Task(name='t', tool='py', inputs=[], output='out.txt', params=%(params)s, action=%(action)s))
'''
def flow(pre, action='act', params='{}'):
    return FLOW % dict(pre=pre, action=action, params=params)


CLS = """
from pathlib import Path
def helper(x):
    return x * %(mult)d
class Scale:
    def __init__(self, k):
        self.k = k
    def __call__(self, inputs, output, params):
        Path(output).write_text(str(helper(self.k)))
act = Scale(%(k)d)
"""
BM = """
from pathlib import Path
class Proc:
    def __init__(self, k):
        self.k = k
    def inner(self):
        return self.k * %(mult)d
    def run(self, inputs, output, params):
        Path(output).write_text(str(self.inner()))
act = Proc(%(k)d).run
"""
bad = 0
for label, src, v1, v2 in (('instance: __init__ argument 3 -> 4', CLS, dict(mult=1, k=3), dict(mult=1, k=4)),
                           ('instance: helper __call__ reaches edited', CLS, dict(mult=1, k=3), dict(mult=2, k=3)),
                           ('bound method: self.k 3 -> 4', BM, dict(mult=1, k=3), dict(mult=1, k=4)),
                           ('bound method: self.inner() edited', BM, dict(mult=1, k=3), dict(mult=2, k=3))):
    fresh({'flow.py': flow('from steps import act'), 'steps.py': src % v1})
    k1 = keys_of(WORK, '1', run=True)
    out1 = (WORK / 'out.txt').read_text()
    write({'steps.py': src % v2})
    k2 = keys_of(WORK, '1')
    moved = k1 != k2
    print(f'{label:42s} output was {out1!r}; key {"moved" if moved else "UNCHANGED (false negative)"}')
    bad |= not moved
sys.exit(1 if bad else 0)
