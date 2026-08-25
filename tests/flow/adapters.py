# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the contract an engine must satisfy to be judged by scenarios.py, and
one adapter for the throwaway engine in spikes/flow_bespoke/.

writing the adapter before the engine is the point: the methods below
are the surface Phase 3 has to provide, and the scenarios decide what
each one has to mean. an adapter raises Unsupported for a capability
its engine lacks, and the runner reports that as a gap rather than as
a pass or a failure, because "cannot answer" and "answered wrongly"
are different findings.
'''
from pathlib import Path

from spec import mock_payload


class Unsupported(Exception):
    '''this engine has no way to express the thing being perturbed.'''


class EngineAdapter:
    name = 'abstract'

    def build(self, spec):
        '''return an opaque handle for a flow described by a FlowSpec.'''
        raise NotImplementedError

    def run(self, handle):
        '''bring every target up to date.'''
        raise NotImplementedError

    def plan(self, handle, verify='stat'):
        '''return the set of task names that would run. must not run
        anything.'''
        raise NotImplementedError

    def why(self, handle, task_name):
        '''return a human-readable explanation for one task.'''
        raise NotImplementedError

    ## the perturbations. each mutates the flow or its surroundings.
    def set_params(self, handle, task_name, params):
        raise Unsupported('set_params')

    def set_tool_id(self, handle, tool, tool_id):
        raise Unsupported('set_tool_id')

    def set_tool_hash(self, handle, tool, digest):
        raise Unsupported('set_tool_hash')

    def set_env(self, handle, env):
        raise Unsupported('set_env')

    def set_engine_version(self, handle, version):
        raise Unsupported('set_engine_version')

    def drop_cache(self, handle):
        raise Unsupported('drop_cache')

    def add_task(self, handle, name, tool, inputs, output, params, tool_id):
        raise Unsupported('add_task')


class MutantAdapter(EngineAdapter):
    '''a deliberately broken engine, used to check that the suite is
    not vacuous.

    `mode='never'` claims everything is always up to date, which is the
    fatal defect in its purest form. `mode='always'` rebuilds
    everything unconditionally, which is correct but useless. a suite
    worth having must fail both, and must mark the first one critical.

    this exists because a parity check earlier in the project counted
    two empty outputs as agreement. a test that cannot fail is worse
    than no test, because it is believed.
    '''

    def __init__(self, inner, mode='never'):
        self.inner = inner
        self.mode  = mode
        self.name  = f'mutant-{mode}'

    def build(self, spec):
        return self.inner.build(spec)

    def run(self, handle):
        return self.inner.run(handle)

    def plan(self, handle, verify='stat'):
        if self.mode == 'never':
            return set()
        return {t.name for t in handle['spec'].tasks}

    def why(self, handle, task_name):
        return 'mutant'

    ## every perturbation is delegated explicitly. __getattr__ would not
    ## do it: the base class defines these as real methods, so attribute
    ## lookup succeeds and the fallback never fires. the mutant must
    ## differ from the real engine in plan() and nowhere else, or it
    ## proves nothing.
    def set_params(self, handle, task_name, params):
        return self.inner.set_params(handle, task_name, params)

    def set_tool_id(self, handle, tool, tool_id):
        return self.inner.set_tool_id(handle, tool, tool_id)

    def set_tool_hash(self, handle, tool, digest):
        return self.inner.set_tool_hash(handle, tool, digest)

    def set_env(self, handle, env):
        return self.inner.set_env(handle, env)

    def set_engine_version(self, handle, version):
        return self.inner.set_engine_version(handle, version)

    def drop_cache(self, handle):
        return self.inner.drop_cache(handle)

    def add_task(self, handle, name, tool, inputs, output, params, tool_id):
        return self.inner.add_task(handle, name, tool, inputs, output,
                                   params, tool_id)


class BespokeSpikeAdapter(EngineAdapter):
    '''spikes/flow_bespoke/engine.py. deliberately incomplete: it has no
    notion of a tool hash, of the environment, or of a per-flow engine
    version, so several scenarios come back as gaps. that list is the
    work Phase 3 has to do.'''

    name = 'bespoke-spike'

    def __init__(self, engine_module):
        self.engine = engine_module

    def build(self, spec):
        flow = self.engine.Flow(workdir=spec.root / '.flow')
        for t in spec.tasks:
            flow.add(self._task(t))
        handle = {'flow': flow, 'spec': spec}
        return handle

    def _task(self, t):
        tool, params = t.tool, dict(t.params)

        def action(inputs, output, params, _tool=tool):
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            Path(output).write_bytes(mock_payload(_tool, inputs, params))

        return self.engine.Task(name=t.name, fn=action, inputs=list(t.inputs),
                                params=params, output=t.output,
                                tool_id=t.tool_id)

    def run(self, handle):
        handle['flow'].run()

    def plan(self, handle, verify='stat'):
        return {t.name for t, need, _ in handle['flow'].plan(verify=verify)
                if need}

    def why(self, handle, task_name):
        spec = handle['spec']
        return handle['flow'].why(spec.by_name(task_name).output)

    def set_params(self, handle, task_name, params):
        for t in handle['flow'].tasks:
            if t.name == task_name:
                t.params = dict(params)
                return
        raise KeyError(task_name)

    def set_tool_id(self, handle, tool, tool_id):
        for t in handle['flow'].tasks:
            if t.tool_id.split('@')[0] == tool:
                t.tool_id = tool_id

    def set_engine_version(self, handle, version):
        ## the spike keeps this as a module global, which is itself a
        ## finding: it cannot be varied per flow.
        self.engine.engine_version = version

    def drop_cache(self, handle):
        flow = handle['flow']
        flow.cache.conn.close()
        db = Path(flow.cache.db_path)
        if db.exists():
            db.unlink()
        flow.cache = self.engine.Cache(db)

    def add_task(self, handle, name, tool, inputs, output, params, tool_id):
        from spec import TaskSpec

        t = TaskSpec(name=name, tool=tool, inputs=list(inputs), output=output,
                     params=dict(params), tool_id=tool_id)
        handle['spec'].tasks.append(t)
        handle['flow'].add(self._task(t))
