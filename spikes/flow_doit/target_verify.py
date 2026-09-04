# can doit be taught to notice a corrupted output?
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated September 2026.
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
can doit be taught to notice a corrupted output?

out of the box it cannot: it tracks whether a target exists, not what
the target contains, so an intermediate that is edited or truncated in
place is never regenerated and its corruption feeds downstream. that is
the one defect PLAN.md sect. 10 calls fatal.

doit does expose an extension point. an uptodate callable receives the
values saved by the previous successful run, and a python action that
returns a dict has that dict saved. so a task can record the hashes of
its own targets and a checker can verify them on the next plan.

this measures whether that closes the gap, and what it costs.
'''
import contextlib
import hashlib
import io
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from doit.doit_cmd import DoitMain
from doit.task import dict_to_task
from doit.tools import config_changed

from bench_doit import Loader, db_path
from flow_doit import _hash_of, stages, stage_params

## ---- the extension: hash a task's own targets --------------------------

def target_hashes(task):
    out = {}
    for t in task.targets:
        p = Path(t)
        out[t] = (hashlib.blake2b(p.read_bytes(), digest_size=16).hexdigest()
                  if p.exists() else None)
    return out

def targets_unchanged(task, values):
    '''an uptodate checker: the targets must still hash to what they
    hashed to when this task last succeeded.'''
    prev = values.get('_target_hashes')
    if prev is None:
        return False
    return prev == target_hashes(task)

def verifying_tool(name, inputs, output, params):
    '''the same mock tool, but it returns the target hashes so doit
    saves them for the checker above.'''
    binary = name.encode() + _hash_of(inputs, params)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_bytes(binary)
    return {'_target_hashes': {
        output: hashlib.blake2b(binary, digest_size=16).hexdigest()}}

def build_verifying(workdir: Path, n_shots: int = 10):
    import struct

    workdir.mkdir(parents=True, exist_ok=True)
    raw_dir = workdir / 'raw'
    raw_dir.mkdir(exist_ok=True)
    for s in range(n_shots):
        (raw_dir / f'shot_{s:02d}.rsf').write_bytes(struct.pack('!I', s) * 16)

    out = []
    for s in range(n_shots):
        prev = str(raw_dir / f'shot_{s:02d}.rsf')
        for stage in stages:
            target = str(workdir / 'work' / f'{stage}_{s:02d}.rsf')
            out.append({
                'name':     f'{stage}_{s:02d}',
                'actions':  [(verifying_tool,
                              [stage, [prev], target, stage_params[stage]])],
                'file_dep': [prev],
                'targets':  [target],
                'uptodate': [config_changed({'tool_id': f'{stage}@0.1',
                                             'params': stage_params[stage],
                                             'engine_version': '0.1-doit-spike'}),
                             targets_unchanged],
            })
            prev = target
    return out

## ---- the test -----------------------------------------------------------

def run_quiet(dicts, workdir):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = DoitMain(Loader([dict_to_task(d) for d in dicts],
                             db_path(workdir))).run(['run'])
    return rc

def main():
    root = Path('/tmp/gabbro-target-verify')
    if root.exists():
        shutil.rmtree(root)

    dicts = build_verifying(root)
    run_quiet(dicts, root)

    victim = root / 'work' / 'bandpass_02.rsf'
    good   = victim.read_bytes()
    victim.write_bytes(b'corrupted')

    run_quiet(dicts, root)

    restored = victim.read_bytes() == good
    print('== doit with a target-verifying uptodate checker ==')
    print(f'  corrupted intermediate restored: {restored}')
    if not restored:
        print(f'  file still holds: {victim.read_bytes()!r}')

    ## and the downstream must be consistent with the restored file
    nmo = root / 'work' / 'nmo_02.rsf'
    expect = b'nmo' + _hash_of([str(victim)], stage_params['nmo'])
    print(f'  downstream nmo_02 consistent with it: {nmo.read_bytes() == expect}')

    ## the no-false-positive side: a clean run must still be a no-op
    before = {p: p.stat().st_mtime_ns
              for p in (root / 'work').glob('*.rsf')}
    run_quiet(dicts, root)
    after  = {p: p.stat().st_mtime_ns
              for p in (root / 'work').glob('*.rsf')}
    print(f'  a clean rerun rebuilds nothing: {before == after}')

if __name__ == '__main__':
    main()
