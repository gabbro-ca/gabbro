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
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import keys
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
    ## bool defaults normalize to the y/n the wrappers put on a
    ## command line, so stating one is the same stage as omitting it
    ## whatever the tool.toml spelling ("true") was. the type is
    ## known here, so no string param can be caught by this.
    defaults = {}
    for q in d.get('params', ()):
        v = q.get('default')
        if v is None:
            continue
        if q.get('type') == 'bool':
            v = 'y' if str(v)[:1].lower() in ('y', 't', '1') else 'n'
        defaults[q['name']] = v
    ## an open-parameter tool takes keys nobody declared, so its
    ## stage params cannot be validated from the declaration; empty
    ## param_names defers them to the tool, like the C parser does.
    names = () if d.get('open') else tuple(q['name']
                                           for q in d.get('params', ()))
    return ToolInfo(name=d['name'],
                    tool_id=f"{d['name']}@{d.get('version', '')}",
                    binary=str(binary),
                    defaults=defaults,
                    param_names=names)


def find_tool(tool):
    '''the binary for a tool name nobody registered.

    the launcher exports GB_BIN (its own directory, where the tool
    symlinks live) and GB_PREFIX before it execs this module, so
    `gb run` resolves tools from its own build without any PATH
    setup. run as plain python, the generated gabbro.tools carries
    the same prefix, and PATH is the fallback.
    '''
    prefix = os.environ.get('GB_PREFIX')
    if not prefix:
        try:
            from ..tools import CLI_PREFIX as prefix
        except ImportError:
            prefix = ''
    name   = f'{prefix}{tool}'
    bindir = os.environ.get('GB_BIN')
    if bindir:
        cand = Path(bindir) / name
        if os.access(cand, os.X_OK):
            return str(cand)
    hit = shutil.which(name)
    if hit:
        return hit
    raise ProcError(f'no binary found for tool {tool!r}: looked for '
                    f'{name} in $GB_BIN and on PATH')


def resolve(tool):
    '''find_tool plus describe: the resolver the cli hands the engine
    so a pipeline may name any built tool without registration.'''
    return describe(find_tool(tool))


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
        ## the same rendering the key saw: text, bools as y/n.
        rendered = keys.cli_params(task.params)
        return ([info.binary] +
                [f'{k}={v}' for k, v in sorted(rendered.items())] +
                [str(p) for p in task.inputs] + [str(task.output)])

    def run(self, task):
        if task.pipeline:
            return self._run_pipe(task)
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

    def _run_pipe(self, task):
        '''the whole point of a pipeline task: one shell pipe, the
        intermediates never on disk. the first stage gets the task's
        inputs as positionals, the last writes stdout into the output,
        so the result is a single self-contained file with its payload
        inline. any stage failing discards the output, because a
        partial file with a healthy header would be recorded as this
        key's result.'''
        argvs = []
        for i, (tool, params) in enumerate(task.pipeline):
            info = self.flow.tools.get(tool)
            if info is None or info.binary is None:
                raise ProcError(f'task {task.name}: no binary registered '
                                f'for tool {tool!r}')
            argv = ([info.binary] +
                    [f'{k}={v}' for k, v in sorted(params.items())])
            if i == 0:
                argv += [str(p) for p in task.inputs]
            argvs.append(argv)

        procs = []
        errfs = []
        try:
            with open(task.output, 'wb') as out:
                prev = subprocess.DEVNULL
                for i, argv in enumerate(argvs):
                    last = i == len(argvs) - 1
                    ## stderr spools to a temp file, never to a pipe
                    ## nobody is draining yet: a stage flooding a
                    ## 64 KB pipe buffer would stop consuming stdin
                    ## and deadlock the whole pipe.
                    ef = tempfile.TemporaryFile()
                    errfs.append(ef)
                    p = subprocess.Popen(
                        argv, stdin=prev,
                        stdout=out if last else subprocess.PIPE,
                        stderr=ef, env=self.env)
                    if prev is not subprocess.DEVNULL:
                        prev.close()
                    prev = p.stdout
                    procs.append(p)
        except OSError as exc:
            ## a stage that cannot start: kill what did start, leave
            ## nothing plausible behind, and name the stage.
            for p in procs:
                p.kill()
            for p in procs:
                p.wait()
            for ef in errfs:
                ef.close()
            self._discard(task.output)
            i = len(procs)
            raise ProcError(f'task {task.name}: cannot start stage '
                            f'{i + 1} ({task.pipeline[i][0]}): '
                            f'{exc}') from None
        rcs  = [p.wait() for p in procs]
        errs = []
        for ef in errfs:
            ef.seek(0)
            errs.append(ef.read().decode().strip())
            ef.close()

        if any(rcs):
            self._discard(task.output)
            ## a stage killed by SIGPIPE died because its consumer
            ## did; blame the stage that failed on its own account
            ## when there is one.
            culprits = [i for i, rc in enumerate(rcs) if rc not in (0, -13)]
            i  = culprits[0] if culprits else rcs.index(
                next(rc for rc in rcs if rc))
            raise ProcError(
                f'task {task.name}: stage {i + 1} '
                f'({task.pipeline[i][0]}) exited {rcs[i]}: {errs[i]}')
        if Path(task.output).stat().st_size == 0:
            self._discard(task.output)
            raise ProcError(f'task {task.name}: the pipeline exited 0 '
                            f'but wrote nothing to {task.output}')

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
