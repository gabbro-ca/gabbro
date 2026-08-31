# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the DAG, the plan, and the explanation.

PLAN.md sect. 6. The invariant this exists to hold is the one sect. 10
calls release-blocking: never report a target up to date when it is
not. Everything here is arranged around that, and the two rules it
produces are worth stating outright.

**A cache hit is not enough.** A key found in the cache says only that
this task once produced something. The output has to still be there and
still hash to what was recorded, or the answer is rebuild. Without that
check, changing a parameter, running, and changing it back reports up
to date while the file on disk holds the other run's bytes. That is
perturbation scenario 23 and it is the sharpest false negative here.

**Rebuild propagates at plan time.** If an upstream task will run, its
consumers are flagged without computing their keys, because their
inputs do not exist yet in the form they will have. This is what lets
`plan` show the whole set that will run rather than the first layer of
it.
'''
import json
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path

from . import keys
from .cache import Cache


@dataclass
class ToolInfo:
    '''what the engine knows about a tool, ordinarily read from
    `<tool> --describe` (PLAN sect. 5.2).'''
    name:        str
    tool_id:     str  = ''
    binary:      str  = None    # path, hashed lazily through the cache
    binary_hash: str  = None    # or a digest supplied outright
    defaults:    dict = field(default_factory=dict)

    def identity_hash(self, cache, verify='stat'):
        if self.binary_hash is not None:
            return self.binary_hash
        if self.binary is None:
            return None
        try:
            return cache.content_hash(self.binary, verify=verify)
        except OSError:
            return None


@dataclass
class Task:
    name:    str
    tool:    str
    inputs:  list
    output:  str
    params:  dict     = field(default_factory=dict)
    action:  object   = None    # callable(inputs, output, params)


class Flow:
    def __init__(self, workdir, env=None, allowlist=(),
                 engine_version=keys.ENGINE_VERSION):
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.cache   = Cache(self.workdir / 'cache.db')
        self.tasks   = []
        self.by_name = {}
        self.by_out  = {}
        self.tools   = {}
        self.env     = dict(env or {})
        self.allowlist      = list(allowlist)
        self.engine_version = engine_version

    ## ---- construction ---------------------------------------------

    def tool(self, info: ToolInfo):
        self.tools[info.name] = info
        return info

    def add(self, task: Task):
        self.tasks.append(task)
        self.by_name[task.name] = task
        self.by_out[task.output] = task
        return task

    def _tool_of(self, task):
        return self.tools.get(task.tool, ToolInfo(name=task.tool,
                                                  tool_id=task.tool))

    ## ---- keys ------------------------------------------------------

    def _parts(self, task, verify):
        '''the five components, as data, so that `why` can say which
        one moved rather than only that the key did.'''
        info = self._tool_of(task)
        return {
            'engine_version': self.engine_version,
            'tool': keys.tool_identity(info.tool_id or task.tool,
                                       info.identity_hash(self.cache, verify)),
            'params': keys.canonical_params(task.params, info.defaults),
            'inputs': [self.cache.file_digest(p, verify=verify)
                       for p in task.inputs],
            'env': keys.env_subset(self.allowlist, self.env),
        }

    def _key(self, parts):
        return keys.key_of_parts(parts)

    ## ---- ordering --------------------------------------------------

    def _toposort(self):
        order, seen = [], set()

        def visit(t):
            if t.name in seen:
                return
            seen.add(t.name)
            for inp in t.inputs:
                producer = self.by_out.get(inp)
                if producer is not None:
                    visit(producer)
            order.append(t)

        for t in self.tasks:
            visit(t)
        return order

    ## ---- the decision ----------------------------------------------

    def _explain_miss(self, task, parts):
        '''a key that is not in the cache means either this task has
        never run, or something about it moved. saying which thing moved
        is the whole point of `why`; "no cached result" is a true
        statement that helps nobody.'''
        row = self.cache.get_recent(task.output)
        if row is None:
            return 'this task has not run before'
        try:
            old = json.loads(row[1])
        except (TypeError, ValueError):
            return 'the previous result cannot be read'
        changed = keys.explain_difference(old, parts)
        if not changed:
            return 'the task key changed'
        return '; '.join(changed)

    def _reason(self, task, will_rebuild, verify):
        '''why this task must run, or None if it need not.'''
        for inp in task.inputs:
            producer = self.by_out.get(inp)
            if producer is not None and producer.name in will_rebuild:
                return f'upstream {producer.name} will rebuild'

        for inp in task.inputs:
            if self.by_out.get(inp) is None and not Path(inp).exists():
                return f'input {inp} is missing and no task produces it'

        try:
            parts = self._parts(task, verify)
        except FileNotFoundError as exc:
            return f'input {exc.filename} is missing'

        cached = self.cache.get_task(self._key(parts))
        if cached is None:
            return self._explain_miss(task, parts)

        out_path, want_hash, _old_parts, _wall = cached
        ## the key does not contain the output path, so a renamed
        ## target matches the old result while the newly named file
        ## does not exist at all (adversarial a14). the recorded
        ## result must be for this task's output, not just this key.
        if out_path != str(task.output):
            return (f'the recorded result is {out_path}, '
                    f'not {task.output}')
        if not Path(out_path).exists():
            return f'output {out_path} is missing'

        ## a key match is not enough. the file has to be the file this
        ## key produced, payload sidecar included, or a parameter
        ## changed and changed back leaves the wrong bytes in place
        ## forever.
        try:
            have_hash = self.cache.file_digest(out_path, verify=verify)
        except FileNotFoundError as exc:
            return f'output {exc.filename} is missing'
        if have_hash != want_hash:
            return f'output {out_path} does not match the cached result'

        return None

    def plan(self, verify='stat'):
        '''[(task, needs_rebuild, reason)] in dependency order.'''
        self.cache.forget()
        out, will_rebuild = [], set()
        for t in self._toposort():
            reason = self._reason(t, will_rebuild, verify)
            if reason is not None:
                will_rebuild.add(t.name)
            out.append((t, reason is not None, reason))
        return out

    def stale(self, verify='stat'):
        return {t.name for t, need, _ in self.plan(verify=verify) if need}

    ## ---- explanation -------------------------------------------------

    def why(self, name, verify='stat'):
        '''the causal chain, not just the verdict. PLAN sect. 6.4 makes
        this a feature rather than a debugging aid.'''
        if name not in self.by_name:
            return f'no task named {name}'

        reasons, will_rebuild = {}, set()
        for t in self._toposort():
            r = self._reason(t, will_rebuild, verify)
            reasons[t.name] = r
            if r is not None:
                will_rebuild.add(t.name)

        if reasons.get(name) is None:
            return f'{name} is up to date'

        lines  = [f'{name} will rebuild because:']
        indent = '  '
        seen   = set()
        cur    = name
        while cur is not None and cur not in seen:
            seen.add(cur)
            lines.append(f'{indent}{reasons[cur]}')
            nxt = None
            r   = reasons[cur] or ''
            if r.startswith('upstream '):
                nxt = r.split()[1]
                lines.append(f'{indent}... which rebuilds because:')
                indent += '  '
            cur = nxt
        return '\n'.join(lines)

    ## ---- execution ---------------------------------------------------

    def run(self, verify='stat', executor=None, jobs=None):
        '''bring every target up to date.

        one pass in dependency order. by the time a task is reached its
        inputs are final, so its own state is the whole question and no
        upstream propagation is needed here. recomputing the entire plan
        after every task would be quadratic and would answer nothing the
        single check does not.

        concurrency is a property of the executor (PLAN sect. 6.5), so
        jobs defaults to the executor's own `jobs` attribute; an
        explicit argument overrides it. jobs above 1 runs the wavefront
        of _run_pool, which makes the same per-task decision this loop
        does.
        '''
        if jobs is None:
            jobs = getattr(executor, 'jobs', 1)
        if jobs > 1:
            return self._run_pool(verify, executor, int(jobs))

        done = 0
        for task in self._toposort():
            ## an upstream task that just ran changed a file this one
            ## reads, so the memoized fingerprints are stale.
            self.cache.forget()
            if self._reason(task, set(), verify) is None:
                continue

            Path(task.output).parent.mkdir(parents=True, exist_ok=True)
            t0 = time.time()
            self._execute(task, executor)
            wall_ms = int((time.time() - t0) * 1000)
            self._record(task, verify, t0, wall_ms)
            done += 1
        return done

    def _execute(self, task, executor):
        if executor is not None:
            executor.run(task)
        else:
            task.action(task.inputs, task.output, task.params)

    def _record(self, task, verify, t0, wall_ms):
        '''hash what the task produced and remember it under its key.'''
        self.cache.forget()
        parts    = self._parts(task, verify)
        out_hash = self.cache.file_digest(task.output, verify='hash')
        self.cache.put_task(
            self._key(parts), task.output, out_hash,
            json.dumps(parts, sort_keys=True, default=str), wall_ms)
        self._write_prov(task, parts, out_hash, t0, wall_ms)

    def _run_pool(self, verify, executor, jobs):
        '''the wavefront: admit any task whose producers are settled,
        at most `jobs` in flight at once.

        every cache decision and every record happens on this thread;
        the workers only execute tasks, so the sqlite connection is
        never shared. a failure stops admission, drains what is in
        flight (finished work is recorded, not wasted), marks
        everything downstream of the failure as unrunnable, and then
        raises the first error, exactly as the serial loop raises its
        only one.
        '''
        order     = self._toposort()
        producers = {t.name: {self.by_out[i].name for i in t.inputs
                              if i in self.by_out}
                     for t in order}
        pending      = list(order)
        done, failed = set(), set()
        running      = {}                       # future -> (task, t0)
        first_err    = None
        ran          = 0

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            while pending or running:
                before = len(pending)
                if first_err is None:
                    left = []
                    for t in pending:
                        ups = producers[t.name]
                        if ups & failed:
                            failed.add(t.name)
                        elif ups <= done and len(running) < jobs:
                            self.cache.forget()
                            if self._reason(t, set(), verify) is None:
                                done.add(t.name)
                            else:
                                Path(t.output).parent.mkdir(
                                    parents=True, exist_ok=True)
                                fut = pool.submit(self._execute, t, executor)
                                running[fut] = (t, time.time())
                        else:
                            left.append(t)
                    pending = left

                if running:
                    finished, _ = wait(running, return_when=FIRST_COMPLETED)
                    for fut in finished:
                        t, t0 = running.pop(fut)
                        wall_ms = int((time.time() - t0) * 1000)
                        try:
                            fut.result()
                        except Exception as exc:
                            failed.add(t.name)
                            if first_err is None:
                                first_err = exc
                            continue
                        self._record(t, verify, t0, wall_ms)
                        done.add(t.name)
                        ran += 1
                elif first_err is not None:
                    break
                elif pending and len(pending) == before:
                    raise RuntimeError(
                        f'{len(pending)} task(s) unreachable; the flow '
                        f'has a dependency cycle')

        if first_err is not None:
            raise first_err
        return ran

    def _write_prov(self, task, parts, out_hash, t0, wall_ms):
        '''one .prov.json sidecar per output, schema gabbro.prov/1.

        the sidecar restates what the cache recorded, in a file that
        travels with the data instead of living in .gabbro/cache.db.
        see docs/specs/gabbro-prov-1.md; PLAN sect. 6.7 is the sketch
        it descends from. consumed by nothing yet, so it stays minimal
        and versioned, like the describe schema.
        '''
        prov = {
            'schema':         'gabbro.prov/1',
            'target':         str(task.output),
            'task':           task.name,
            'key':            self._key(parts),
            'tool':           task.tool,
            'tool_id':        parts['tool']['id'],
            'tool_hash':      parts['tool']['binary'],
            'params':         parts['params'],
            'inputs':         [{'path': str(p), 'hash': h}
                               for p, h in zip(task.inputs, parts['inputs'])],
            'output_hash':    out_hash,
            'env':            parts['env'],
            'engine_version': parts['engine_version'],
            'started':        time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                            time.gmtime(t0)),
            'elapsed_s':      wall_ms / 1000.0,
        }
        Path(f'{task.output}.prov.json').write_text(
            json.dumps(prov, sort_keys=True, indent=1, default=str) + '\n')
