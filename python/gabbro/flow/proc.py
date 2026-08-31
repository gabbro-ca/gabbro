# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the seam between the engine and a real tool.

Until this existed, everything the engine ever executed was a python
callable writing a mock payload, so the library, the tools, and the
engine were three separately correct components with no integration
between any of them, and that gap was invisible in every test result
(phase 1 review, sect. 5.3). This is the code that turns a Task into
`gbdd type=int a.rsf b.rsf` and runs it.

Two pieces. describe() reads a tool's own `--describe` report and
builds the ToolInfo the engine hashes into the task key, which is what
ToolInfo's docstring always said would ordinarily happen; the declared
parameter defaults come along, so stating a default and omitting it
produce the same key. ProcExecutor plugs into Flow.run(executor=...)
and runs each task as its tool's command line: parameters in key=value
form, then the inputs, then the output, which is the grammar every
tool shares.

A task that fails must not leave a plausible output behind: the engine
hashes whatever file is present, and a partial payload with a healthy
header would be recorded as this key's result and reported up to date
forever after. So on any failure the output and its sidecar are
removed before the error is raised.
'''
import json
import os
import subprocess
from pathlib import Path

from .graph import ToolInfo


class ProcError(RuntimeError):
    pass


def describe(binary):
    '''a ToolInfo built from what the tool says about itself.'''
    p = subprocess.run([str(binary), '--describe'], capture_output=True)
    if p.returncode != 0:
        raise ProcError(f'{binary} --describe failed: '
                        f'{p.stderr.decode().strip()}')
    try:
        d = json.loads(p.stdout)
    except ValueError as exc:
        raise ProcError(f'{binary} --describe is not json: {exc}') from None
    defaults = {q['name']: q['default'] for q in d.get('params', ())
                if q.get('default') is not None}
    return ToolInfo(name=d['name'],
                    tool_id=f"{d['name']}@{d.get('version', '')}",
                    binary=str(binary),
                    defaults=defaults)


class ProcExecutor:
    '''runs each task as its tool's command line.

    env defaults to the caller's with DATAPATH cleared, so the payload
    lands in a sidecar beside the output header, which is what the
    engine's content hashing expects to find.
    '''

    def __init__(self, flow, env=None):
        self.flow = flow
        self.env  = {**os.environ, 'DATAPATH': '', **(env or {})}

    def argv(self, task):
        info = self.flow.tools.get(task.tool)
        if info is None or info.binary is None:
            raise ProcError(f'task {task.name}: no binary registered '
                            f'for tool {task.tool!r}')
        return ([info.binary] +
                [f'{k}={v}' for k, v in sorted(task.params.items())] +
                [str(p) for p in task.inputs] + [str(task.output)])

    def run(self, task):
        argv = self.argv(task)
        p = subprocess.run(argv, capture_output=True, env=self.env)
        if p.returncode != 0:
            self._discard(task.output)
            raise ProcError(f'task {task.name}: {" ".join(argv)} '
                            f'exited {p.returncode}: '
                            f'{p.stderr.decode().strip()}')
        if not Path(task.output).exists():
            raise ProcError(f'task {task.name}: exited 0 but wrote '
                            f'no {task.output}')

    @staticmethod
    def _discard(output):
        ## the payload sidecar and the provenance sidecar go with the
        ## header: a surviving .prov.json would describe a result that
        ## no longer exists.
        for path in (Path(output), Path(f'{output}@'),
                     Path(f'{output}.prov.json')):
            try:
                path.unlink()
            except FileNotFoundError:
                pass


class LocalExecutor(ProcExecutor):
    '''PLAN sect. 6.5's local pool, as a concurrency budget.

    `jobs` is the most tasks the engine may have in flight at once;
    Flow.run reads it and schedules accordingly. the parallelism is
    the tool subprocesses themselves, the threads that tend them are
    bookkeeping. admission control is by count until Resources lands
    with the cluster ladder, at which point it weighs Resources.cpus.
    '''

    def __init__(self, flow, jobs=1, env=None):
        super().__init__(flow, env=env)
        self.jobs = max(1, int(jobs))
