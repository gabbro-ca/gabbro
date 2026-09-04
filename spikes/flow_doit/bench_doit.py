# run the same benchmark and the same seven perturbation scenarios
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
run the same benchmark and the same seven perturbation scenarios
against doit that spikes/flow_bespoke/bench.py runs against the
bespoke engine, so the two can be compared line for line.

usage:  <venv>/bin/python bench_doit.py
'''
import contextlib
import io
import os
import shutil
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from doit.cmd_base import TaskLoader2
from doit.dependency import Dependency, DbmDB
from doit.doit_cmd import DoitMain

from flow_doit import build_dicts, build_synthetic_dicts, to_tasks

class Loader(TaskLoader2):
    '''hands doit a prebuilt task list instead of a dodo.py, so the
    spike controls the graph the same way the bespoke one does.'''
    def __init__(self, tasks, db_path):
        super().__init__()
        self._tasks   = tasks
        self._db_path = str(db_path)

    def setup(self, opt_values):
        pass

    def load_doit_config(self):
        return {'verbosity': 0, 'dep_file': self._db_path, 'backend': 'dbm'}

    def load_tasks(self, cmd, pos_args):
        return self._tasks

def median_ms(times):
    return statistics.median(times) * 1000.0

def clean(p: Path):
    if p.exists():
        shutil.rmtree(p)

def report(name, ok):
    print(f'  [{"OK " if ok else "FAIL"}] {name}')

def touch(path):
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 2))

def bytes_replace_first(path, new_first_byte):
    b = Path(path).read_bytes()
    Path(path).write_bytes(bytes([new_first_byte]) + b[1:])

def db_path(workdir: Path):
    return str(workdir / '.doit.db')

def dep_manager(workdir: Path):
    return Dependency(DbmDB, db_path(workdir))

def plan(tasks, dm):
    '''the doit analogue of Flow.plan(): ask the dependency manager for
    each task's status, in the order the tasks were declared, which for
    these flows is already dependency order.'''
    tasks_dict = {t.name: t for t in tasks}
    out = []
    for t in tasks:
        res = dm.get_status(t, tasks_dict)
        out.append((t.name, res.status))
    return out

def rebuilt_names(tasks, dm):
    return [n for n, s in plan(tasks, dm) if s != 'up-to-date']

def bench_plan(tasks, dm, iters=5):
    ts = []
    for _ in range(iters):
        t0 = time.perf_counter()
        plan(tasks, dm)
        ts.append(time.perf_counter() - t0)
    return median_ms(ts)

def execute(dicts, workdir: Path):
    '''run the flow to completion through doit's own runner. its
    reporter writes a line per task, which is noise here.'''
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = DoitMain(Loader(to_tasks(dicts), db_path(workdir))).run(['run'])
    if rc != 0:
        print(buf.getvalue())
        raise SystemExit(f'doit run failed with {rc}')

def main():
    root = Path('/tmp/gabbro-doit-bench')
    clean(root)

    print('== 50-node reference flow (doit) ==')
    ref    = root / 'ref'
    dicts  = build_dicts(ref)
    tasks  = to_tasks(dicts)
    dm     = dep_manager(ref)
    print(f'  tasks: {len(tasks)}')

    t_cold = bench_plan(tasks, dm, iters=3)
    print(f'  plan time (cold cache, 3 iters, median): {t_cold:6.2f} ms')
    dm.close()

    execute(dicts, ref)

    dm     = dep_manager(ref)
    tasks  = to_tasks(dicts)
    t_warm = bench_plan(tasks, dm, iters=5)
    print(f'  plan time (warm cache, 5 iters, median): {t_warm:6.2f} ms')
    n_ok = sum(1 for _, s in plan(tasks, dm) if s == 'up-to-date')
    print(f'  up-to-date after warm run: {n_ok}/{len(tasks)}')
    dm.close()

    print()
    print('== headroom check: synthetic linear chains ==')
    for n in (500, 5000):
        d = root / f'syn_{n}'
        clean(d)
        sdicts = build_synthetic_dicts(d, n_nodes=n)
        stasks = to_tasks(sdicts)
        sdm    = dep_manager(d)
        t      = bench_plan(stasks, sdm, iters=3)
        print(f'  n={n:5d}  plan (cold, median of 3): {t:8.2f} ms  '
              f'({t/n*1000:.1f} us/node)')
        sdm.close()

    print()
    print('== perturbation scenarios ==')
    pert = root / 'pert'

    def fresh(mutate_params=None):
        clean(pert)
        d = build_dicts(pert)
        if mutate_params:
            mutate_params(d)
        execute(d, pert)
        return d

    ## 1. param change on one task
    d = fresh()
    for entry in d:
        if entry['name'] == 'window_00':
            from doit.tools import config_changed
            entry['uptodate'] = [config_changed({
                'tool_id': 'window@0.1',
                'params': {**stage_params_of(entry), 'j1': 4},
                'engine_version': '0.1-doit-spike'})]
            break
    dm = dep_manager(pert)
    names = rebuilt_names(to_tasks(d), dm)
    report('param change on window_00 flagged', 'window_00' in names)
    dm.close()

    ## 2. mtime touch only, content identical
    d  = fresh()
    touch(str(pert / 'raw' / 'shot_03.rsf'))
    dm = dep_manager(pert)
    n  = len(rebuilt_names(to_tasks(d), dm))
    report(f'mtime touch alone does not force rebuild (rebuilt={n})', n == 0)
    dm.close()

    ## 3. input content change
    d = fresh()
    bytes_replace_first(str(pert / 'raw' / 'shot_04.rsf'), 0xAB)
    dm    = dep_manager(pert)
    names = rebuilt_names(to_tasks(d), dm)
    expected = {f'{s}_04' for s in ['dd', 'window', 'bandpass', 'nmo', 'stack']}
    report(f'content change of shot_04 rebuilds all 5 stages (got {sorted(names)})',
           expected.issubset(set(names)))
    dm.close()

    ## 4. output deletion
    d = fresh()
    Path(pert / 'work' / 'nmo_07.rsf').unlink()
    dm    = dep_manager(pert)
    names = rebuilt_names(to_tasks(d), dm)
    report(f'delete nmo_07 -> {{nmo_07, stack_07}} rebuild (got {sorted(names)})',
           set(names) == {'nmo_07', 'stack_07'})
    dm.close()

    ## 5. output corruption
    d = fresh()
    Path(pert / 'work' / 'bandpass_02.rsf').write_bytes(b'corrupted')
    dm    = dep_manager(pert)
    names = rebuilt_names(to_tasks(d), dm)
    report(f'corrupt bandpass_02 -> {{bandpass_02, nmo_02, stack_02}} '
           f'(got {sorted(names)})',
           set(names) == {'bandpass_02', 'nmo_02', 'stack_02'})
    dm.close()

    ## 6. false-negative check
    d  = fresh()
    dm = dep_manager(pert)
    n  = len(rebuilt_names(to_tasks(d), dm))
    report(f'no change -> zero rebuilds (got {n})', n == 0)
    dm.close()

    ## 7. explanation for a single target
    d = fresh()
    Path(pert / 'work' / 'stack_01.rsf').unlink()
    dm    = dep_manager(pert)
    tasks = to_tasks(d)
    tdict = {t.name: t for t in tasks}
    res   = dm.get_status(tdict['stack_01'], tdict, get_log=True)
    detail = {'status': res.status,
              'reasons': getattr(res, 'reasons', None),
              'error': getattr(res, 'error_reason', None)}
    report(f'why(stack_01) detail: {detail}', res.status != 'up-to-date')
    dm.close()

def stage_params_of(entry):
    from flow_doit import stage_params
    return stage_params[entry['name'].rsplit('_', 1)[0]]

if __name__ == '__main__':
    main()
