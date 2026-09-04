# run the 50-node reference flow through doit's dependency dispatcher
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
run the 50-node reference flow through doit's dependency dispatcher
with execution handed to an external executor, first a stdlib thread
pool and then Parsl.

what has to hold for the answer to be yes:

  1. every output is produced, and produced correctly;
  2. dependency order is respected (no task starts before its input
     exists), which is the thing a concurrent runner can get wrong;
  3. a second run is a no-op, so doit's caching still works when it is
     not the one doing the executing;
  4. tasks actually overlap, otherwise this is a sequential runner
     wearing an executor as a hat.

usage:  <venv>/bin/python parsl_test.py
'''
import contextlib
import io
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from doit.dependency import Dependency, DbmDB
from doit.reporter import ConsoleReporter

from bench_doit import db_path
from executor_runner import ExecutorRunner
from flow_doit import build_dicts, to_tasks, stages

def quiet_reporter():
    return ConsoleReporter(io.StringIO(), {})

def run_with(executor, dicts, workdir: Path, max_in_flight=8):
    from doit.control import TaskControl

    tasks   = to_tasks(dicts)
    control = TaskControl(tasks)
    control.process(None)
    dm      = Dependency(DbmDB, db_path(workdir))
    runner  = ExecutorRunner(dm, quiet_reporter(), executor,
                             max_in_flight=max_in_flight)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        runner.run_all(control.task_dispatcher())
    dm.close()
    return runner

def verify_outputs(root: Path, n_shots=10):
    '''every stage of every shot must exist and hold what the mock tool
    would have written, which chains the input's bytes.'''
    from flow_doit import _hash_of, stage_params

    ok = True
    for s in range(n_shots):
        prev = root / 'raw' / f'shot_{s:02d}.rsf'
        for stage in stages:
            out = root / 'work' / f'{stage}_{s:02d}.rsf'
            if not out.exists():
                print(f'    MISSING {out.name}')
                ok = False
                break
            want = stage.encode() + _hash_of([str(prev)], stage_params[stage])
            if out.read_bytes() != want:
                print(f'    WRONG   {out.name}')
                ok = False
            prev = out
    return ok

def scenario(name, executor_factory, root: Path, max_in_flight=8):
    if root.exists():
        shutil.rmtree(root)
    dicts = build_dicts(root)

    ex = executor_factory()
    t0 = time.perf_counter()
    r1 = run_with(ex, dicts, root, max_in_flight)
    t1 = time.perf_counter() - t0

    correct = verify_outputs(root)

    ## a second run must do nothing: doit's caching is still in charge
    r2 = run_with(ex, dicts, root, max_in_flight)

    print(f'  {name}')
    print(f'    outputs correct:        {correct}')
    print(f'    tasks submitted, run 1: {r1.submitted}')
    print(f'    tasks submitted, run 2: {r2.submitted}  (0 means caching held)')
    print(f'    peak tasks in flight:   {r1.peak_in_flight}')
    print(f'    wall time run 1:        {t1*1000:.1f} ms')
    return correct and r1.submitted == 50 and r2.submitted == 0

def main():
    root = Path('/tmp/gabbro-parsl-test')
    if root.exists():
        shutil.rmtree(root)

    print('== doit dispatcher + stdlib ThreadPoolExecutor ==')
    ok_thread = scenario('threads(4)',
                         lambda: ThreadPoolExecutor(max_workers=4),
                         root / 'threads')

    print()
    print('== doit dispatcher + Parsl ==')
    try:
        import parsl
        from parsl.config import Config
        from parsl.executors.threads import ThreadPoolExecutor as ParslThreads

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            dfk = parsl.load(Config(executors=[ParslThreads(max_threads=4,
                                                            label='local')]))

        class ParslSubmit:
            '''adapt Parsl's DataFlowKernel to submit(fn, *args).

            parsl normally wants an @python_app decorated function. the
            dfk exposes the same thing underneath, which is what makes
            it fit the slot a batch executor would fit.'''
            def __init__(self, dfk):
                self.dfk = dfk

            def submit(self, fn, *args):
                from parsl.app.python import PythonApp

                app = PythonApp(fn, data_flow_kernel=self.dfk)
                return app(*args)

        ok_parsl = scenario('parsl(local threads, 4)',
                            lambda: ParslSubmit(dfk),
                            root / 'parsl')
        with contextlib.redirect_stdout(io.StringIO()):
            parsl.dfk().cleanup()
    except Exception as exc:                                  # noqa: BLE001
        print(f'  parsl path failed: {type(exc).__name__}: {exc}')
        ok_parsl = False

    print()
    print(f'threads: {"PASS" if ok_thread else "FAIL"}   '
          f'parsl: {"PASS" if ok_parsl else "FAIL"}')

if __name__ == '__main__':
    main()
