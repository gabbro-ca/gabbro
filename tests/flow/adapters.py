# the contract an engine must satisfy to be judged by scenarios.py, and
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
the contract an engine must satisfy to be judged by scenarios.py, and
one adapter for the throwaway engine in spikes/flow_bespoke/.

writing the adapter before the engine is the point: the methods below
are the surface Phase 3 has to provide, and the scenarios decide what
each one has to mean. an adapter raises Unsupported for a capability
its engine lacks, and the runner reports that as a gap rather than as
a pass or a failure, because "cannot answer" and "answered wrongly"
are different findings.
'''
import os
from pathlib import Path

from spec import mock_binary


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


class FlowAdapter(EngineAdapter):
    '''the real engine, python/gabbro/flow.

    every perturbation the suite can express is expressible here, which
    is the point: the four gaps and the failure against the spike were
    the four things its task key was missing.
    '''

    name = 'gabbro.flow'

    def __init__(self, module, spec_module, jobs=1):
        self.mod  = module
        self.spec = spec_module
        self.jobs = jobs

    def build(self, spec):
        flow = self.mod.Flow(workdir=spec.root / '.flow',
                             env=dict(os.environ),
                             allowlist=list(self.spec.ENV_ALLOWLIST))
        for tool in self.spec.STAGES + ['node']:
            flow.tool(self.mod.ToolInfo(
                name=tool,
                tool_id=f'{tool}@0.1',
                ## the binary is not a real file in this suite, so the
                ## digest is supplied outright. a real flow points at
                ## the executable and lets the cache hash it.
                binary_hash=f'{tool}-binary-v1',
                defaults=dict(self.spec.IMPLICIT_DEFAULTS.get(tool, {}))))
        for t in spec.tasks:
            flow.add(self._task(t))
        return {'flow': flow, 'spec': spec}

    def _task(self, t):
        tool = t.tool
        mock = self.spec.mock_binary

        def action(inputs, output, params, _tool=tool):
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            Path(output).write_bytes(mock(_tool, inputs, params))

        return self.mod.Task(name=t.name, tool=tool, inputs=list(t.inputs),
                             output=t.output, params=dict(t.params),
                             action=action)

    def run(self, handle):
        handle['flow'].run(jobs=self.jobs)

    def plan(self, handle, verify='stat'):
        return handle['flow'].stale(verify=verify)

    def why(self, handle, task_name):
        return handle['flow'].why(task_name)

    def set_params(self, handle, task_name, params):
        handle['flow'].by_name[task_name].params = dict(params)

    def set_tool_id(self, handle, tool, tool_id):
        handle['flow'].tools[tool].tool_id = tool_id

    def set_tool_hash(self, handle, tool, digest):
        handle['flow'].tools[tool].binary_hash = digest

    def set_env(self, handle, env):
        handle['flow'].env.update(env)

    def set_engine_version(self, handle, version):
        handle['flow'].engine_version = version

    def drop_cache(self, handle):
        flow = handle['flow']
        flow.cache.close()
        db = Path(flow.cache.path)
        if db.exists():
            db.unlink()
        for extra in (db.with_suffix('.db-wal'), db.with_suffix('.db-shm')):
            if extra.exists():
                extra.unlink()
        flow.cache = self.mod.Cache(db)

    def add_task(self, handle, name, tool, inputs, output, params, tool_id):
        t = self.spec.TaskSpec(name=name, tool=tool, inputs=list(inputs),
                               output=output, params=dict(params),
                               tool_id=tool_id)
        handle['spec'].tasks.append(t)
        handle['flow'].add(self._task(t))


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
            Path(output).write_bytes(mock_binary(_tool, inputs, params))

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
