# the question the doit evaluation left open: can an external executor,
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
the question the doit evaluation left open: can an external executor,
Parsl in particular, be driven from underneath doit's runner?

PLAN sect. 6.5 wants five executors (local pool, SLURM submit-and-exit,
srun-in-allocation, SLURM array, Parsl). doit ships a sequential runner
and a multiprocessing one, neither of which submits to a batch system.
The tradeoff addendum flagged this as the one argument for owning the
core that measurement had not touched.

doit's dispatcher is a generator with a small protocol:

    node = generator.send(processed_node)

It yields an ExecNode to run, or the string "hold on" meaning nothing
is runnable until something in flight finishes. The sequential runner
does send -> execute -> record -> send. Nothing in that protocol
requires the execution to be local or synchronous: a runner may hold
several nodes in flight and feed completed ones back one at a time.

ExecutorRunner is that runner. It is written against the stdlib
`submit(fn, *args) -> future` protocol, so a ThreadPoolExecutor, a
Parsl DataFlowKernel, or a SLURM wrapper all drop into the same slot.
'''
from concurrent.futures import FIRST_COMPLETED, wait

from doit.runner import Runner


class ExecutorRunner(Runner):
    '''doit keeps the DAG, the up-to-date decisions, and the result
    recording. only the transport changes.'''

    def __init__(self, dep_manager, reporter, executor, max_in_flight=8,
                 **kwargs):
        super().__init__(dep_manager, reporter, **kwargs)
        self.executor      = executor
        self.max_in_flight = max_in_flight
        self.node_of       = {}
        self.submitted     = 0
        self.peak_in_flight = 0

    def _submit(self, node):
        self.reporter.execute_task(node.task)
        if node.task.teardown:
            self.teardown_list.append(node.task)
        fut = self.executor.submit(node.task.execute, self.stream)
        self.node_of[fut] = node
        self.submitted += 1
        return fut

    def _collect(self, in_flight, block=True):
        '''retire at least one in-flight task and return its node, so
        the caller can hand it back to the dispatcher.'''
        done, still = wait(in_flight,
                           return_when=FIRST_COMPLETED if block else 0)
        retired = []
        for fut in done:
            node = self.node_of.pop(fut)
            try:
                base_fail = fut.result()
            except Exception as exc:                          # noqa: BLE001
                base_fail = self._handle_task_error(node, exc)
            self.process_task_result(node, base_fail)
            retired.append(node)
        return retired, still

    def run_tasks(self, task_dispatcher):
        gen       = task_dispatcher.generator
        in_flight = set()
        pending   = []            # completed nodes not yet fed back
        send_back = None

        while True:
            try:
                nxt = gen.send(send_back)
            except StopIteration:
                break
            send_back = None

            if nxt == 'hold on':
                ## nothing is runnable until something finishes. if
                ## nothing is running either, the graph cannot advance.
                if not pending and not in_flight:
                    break
                if not pending:
                    retired, in_flight = self._collect(in_flight, block=True)
                    pending.extend(retired)
                send_back = pending.pop(0)
                continue

            if not self.select_task(nxt, task_dispatcher.tasks):
                ## up to date, or failed its own checks. it still counts
                ## as processed, so hand it straight back.
                send_back = nxt
                continue

            in_flight.add(self._submit(nxt))
            self.peak_in_flight = max(self.peak_in_flight, len(in_flight))

            ## keep the pipeline full: only stop pulling new work when
            ## the executor is saturated.
            if len(in_flight) >= self.max_in_flight:
                retired, in_flight = self._collect(in_flight, block=True)
                pending.extend(retired)
                if pending:
                    send_back = pending.pop(0)

        ## drain whatever is still running
        while in_flight or pending:
            if not pending:
                retired, in_flight = self._collect(in_flight, block=True)
                pending.extend(retired)
            while pending:
                pending.pop(0)

        return self.finish()
