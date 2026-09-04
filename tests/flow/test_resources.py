#!/usr/bin/env python3
# Resources and the pool's admission control (PLAN sect.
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
Resources and the pool's admission control (PLAN sect. 6.5).

A task states what it needs (cpus, mem, time, gpus, partition,
constraint, account), per task with a flow-level default, and the
pool weighs Resources.cpus against the --jobs budget when admitting
work. Resources never enter the task key: they change where a task
runs, never its bytes.

The concurrency checks run action-backed tasks whose only job is to
record how many of them were inside the pool at once, so the suite
needs no built tools and no cluster.

    tests/flow/test_resources.py
'''
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import Flow, FlowError, Resources, Task, ToolInfo  # noqa: E402

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


class gauge:
    '''counts how many gauged actions are running at once.'''

    def __init__(self):
        self.cur  = 0
        self.peak = 0
        self.lock = threading.Lock()

    def action(self, dur=0.25):
        def act(inputs, output, params):
            with self.lock:
                self.cur  = self.cur + 1
                self.peak = max(self.peak, self.cur)
            time.sleep(dur)
            with self.lock:
                self.cur = self.cur - 1
            Path(output).write_text('x')
        return act


def pool_flow(work, n, res, g, flow_res=None):
    '''n independent gauged tasks, each asking for `res`.'''
    flow = Flow(workdir=work / '.gabbro')
    if flow_res is not None:
        flow.resources = flow_res
    for i in range(n):
        flow.add(Task(name=f't{i}', tool='gauge', inputs=[],
                      output=str(work / f't{i}.rsf'),
                      action=g.action(), resources=res))
    return flow


def run_pool(work, n, res, jobs, flow_res=None):
    g = gauge()
    flow = pool_flow(work, n, res, g, flow_res=flow_res)
    done = flow.run(jobs=jobs)
    return done, g.peak


def main():
    work = Path(tempfile.mkdtemp(prefix='gb-resources-'))
    try:
        return body(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def body(work):
    ## the dataclass and its defaults, the shape the executors map to
    ## sbatch flags later in the ladder.
    r = Resources()
    check('cpus defaults to 1',            r.cpus == 1)
    check('mem defaults to 4G',            r.mem == '4G')
    check('time defaults to an hour',      r.time == '01:00:00')
    check('gpus default to 0',             r.gpus == 0)
    check('partition defaults to None',    r.partition is None)
    check('constraint defaults to None',   r.constraint is None)
    check('account defaults to None',      r.account is None)

    ## a flow carries a default and a task without resources gets it.
    flow = Flow(workdir=work / '.gabbro-defaults')
    check('a flow has a Resources default',
          isinstance(flow.resources, Resources))
    t = Task(name='bare', tool='x', inputs=[], output='o.rsf')
    check('a bare task carries no resources of its own',
          t.resources is None)
    check('resources_of falls back to the flow default',
          flow.resources_of(t) is flow.resources)
    t2 = Task(name='own', tool='x', inputs=[], output='p.rsf',
              resources=Resources(cpus=3))
    check('resources_of prefers the task\'s own',
          flow.resources_of(t2).cpus == 3)

    ## the pipeline DSL attaches resources at declaration.
    flow = Flow(workdir=work / '.gabbro-decl')
    flow.tool(ToolInfo(name='fake', tool_id='fake@0', param_names=()))
    task = flow.run(str(work / 'd.rsf'), pipeline=[('fake', {})],
                    resources=Resources(cpus=3, partition='geop'))
    check('f.run(pipeline=...) attaches resources',
          task.resources is not None and task.resources.cpus == 3,
          repr(task.resources))
    ## and the executing call refuses them, like executor= and jobs=.
    try:
        flow.run(resources=Resources())
        check('flow.run() rejects resources=', False, 'no error')
    except FlowError:
        check('flow.run() rejects resources=', True)

    ## admission control. --jobs N is a budget of N cpus; a task takes
    ## Resources.cpus of it. four single-cpu tasks fill a budget of 4.
    done, peak = run_pool(work / 'a', 4, None, jobs=4)
    check('cpus=1 tasks fill the budget', done == 4 and peak == 4,
          f'done {done} peak {peak}')

    ## two cpus each against a budget of 2: strictly one at a time.
    done, peak = run_pool(work / 'b', 3, Resources(cpus=2), jobs=2)
    check('cpus=2 tasks serialize under --jobs 2',
          done == 3 and peak == 1, f'done {done} peak {peak}')

    ## a task wider than the whole budget still runs, alone.
    done, peak = run_pool(work / 'c', 2, Resources(cpus=8), jobs=2)
    check('a task wider than the budget runs alone',
          done == 2 and peak == 1, f'done {done} peak {peak}')

    ## the flow-level default governs tasks that state nothing.
    done, peak = run_pool(work / 'd', 3, None, jobs=2,
                          flow_res=Resources(cpus=2))
    check('the flow default drives admission',
          done == 3 and peak == 1, f'done {done} peak {peak}')

    ## and a task's own resources override that default.
    done, peak = run_pool(work / 'e', 4, Resources(cpus=1), jobs=4,
                          flow_res=Resources(cpus=4))
    check('per-task resources override the flow default',
          done == 4 and peak == 4, f'done {done} peak {peak}')

    ## the serial path ignores resources entirely.
    done, peak = run_pool(work / 'f', 2, Resources(cpus=8), jobs=1)
    check('serial execution is untouched', done == 2 and peak == 1,
          f'done {done} peak {peak}')

    print(f'resources: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
