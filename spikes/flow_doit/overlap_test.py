# does work actually overlap, or does doit's dispatcher serialize it?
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
does work actually overlap, or does doit's dispatcher serialize it?

parsl_test.py reports several tasks in flight, but its mock tools
finish in microseconds, so that number could be an artifact of
submitting faster than tasks retire. this uses tasks that sleep, where
overlap is the difference between a wall time of N*d and N*d/workers,
and cannot be faked.

it also checks the opposite: a chain of dependent tasks must NOT
overlap, or the dispatcher would be handing out work whose inputs do
not exist yet.
'''
import contextlib
import io
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from doit.control import TaskControl
from doit.dependency import Dependency, DbmDB
from doit.reporter import ConsoleReporter
from doit.task import dict_to_task

from bench_doit import db_path
from executor_runner import ExecutorRunner

SLEEP = 0.10

def slow_tool(output, inputs=()):
    for p in inputs:
        if not Path(p).exists():
            raise RuntimeError(f'input {p} does not exist yet: order violated')
    time.sleep(SLEEP)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_bytes(b'x')

def independent(root: Path, n=8):
    '''n tasks with no dependencies at all. these may all overlap.'''
    return [{
        'name':    f'ind_{i}',
        'actions': [(slow_tool, [str(root / 'work' / f'ind_{i}.rsf')])],
        'targets': [str(root / 'work' / f'ind_{i}.rsf')],
    } for i in range(n)]

def chained(root: Path, n=8):
    '''a strict chain. none of these may overlap.'''
    out  = []
    prev = None
    for i in range(n):
        target = str(root / 'work' / f'chain_{i}.rsf')
        out.append({
            'name':     f'chain_{i}',
            'actions':  [(slow_tool, [target, [prev] if prev else []])],
            'targets':  [target],
            'file_dep': [prev] if prev else [],
        })
        prev = target
    return out

def run(dicts, root: Path, workers):
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    control = TaskControl([dict_to_task(d) for d in dicts])
    control.process(None)
    dm  = Dependency(DbmDB, db_path(root))
    ex  = ThreadPoolExecutor(max_workers=workers)
    r   = ExecutorRunner(dm, ConsoleReporter(io.StringIO(), {}), ex,
                         max_in_flight=workers)
    t0  = time.perf_counter()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        r.run_all(control.task_dispatcher())
    el = time.perf_counter() - t0
    dm.close()
    return el, r

def main():
    root = Path('/tmp/gabbro-overlap')
    if root.exists():
        shutil.rmtree(root)

    n = 8
    print(f'== {n} independent tasks, each sleeping {SLEEP*1000:.0f} ms ==')
    seq  = n * SLEEP
    for workers in (1, 4):
        el, r = run(independent(root / f'ind{workers}', n),
                    root / f'ind{workers}', workers)
        print(f'  workers={workers}: {el*1000:7.1f} ms '
              f'(sequential would be {seq*1000:.0f} ms)  '
              f'submitted={r.submitted}')

    print()
    print(f'== {n} strictly chained tasks, each sleeping {SLEEP*1000:.0f} ms ==')
    print('  (these must NOT overlap; the tool raises if its input is absent)')
    el, r = run(chained(root / 'chain', n), root / 'chain', workers=4)
    print(f'  workers=4: {el*1000:7.1f} ms '
          f'(sequential is {seq*1000:.0f} ms, and must stay that way)  '
          f'submitted={r.submitted}')
    ok_order = el >= seq * 0.9
    print(f'  dependency order respected: {ok_order}')

if __name__ == '__main__':
    main()
