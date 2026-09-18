# the shape of a flow, described independently of any engine.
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
the shape of a flow, described independently of any engine.

the twenty perturbation scenarios in scenarios.py are the Phase 3 exit
criterion (PLAN.md sect. 8). they are written before the engine so that
the engine is built against them rather than the other way round, and
they are written against this vocabulary rather than against a
particular implementation so that the same suite can judge the bespoke
core, the doit-backed alternative in spikes/flow_doit/, or anything
that supersedes either.

nothing here imports an engine. stdlib only, so the suite runs on a
machine with nothing installed.
'''
import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path

STAGES = ['dd', 'window', 'bandpass', 'nmo', 'stack']

DEFAULT_PARAMS = {
    'dd':       {'form': 'native_float'},
    'window':   {'n1': 400, 'j1': 2, 'f1': 0},
    'bandpass': {'flo': 3.0, 'fhi': 40.0},
    'nmo':      {'velfile': 'v.rsf'},
    'stack':    {'axis': 2},
}

## every tool has parameters it did not need to be told. a flow that
## states one of these explicitly must produce the same key as a flow
## that leaves it out, per PLAN sect. 6.4.
IMPLICIT_DEFAULTS = {
    'window':   {'squeeze': True},
    'bandpass': {'phase': 'zero'},
    'dd':       {},
    'nmo':      {},
    'stack':    {},
}

## the environment an engine is allowed to notice. anything outside
## this list must not affect a task key, or the cache never hits. a
## neutral name: the thread count is not one (ADR 0018), since a
## threaded tool writes the same bytes at any count.
ENV_ALLOWLIST = ['GB_SITE_SWITCH']


@dataclass
class TaskSpec:
    name:     str
    tool:     str
    inputs:   list
    output:   str
    params:   dict = field(default_factory=dict)
    tool_id:  str  = ''
    env:      dict = field(default_factory=dict)


@dataclass
class FlowSpec:
    root:  Path
    tasks: list = field(default_factory=list)

    def by_name(self, name):
        for t in self.tasks:
            if t.name == name:
                return t
        raise KeyError(name)

    def names(self):
        return [t.name for t in self.tasks]


def mock_binary(tool, input_paths, params):
    '''what a tool writes: its own name plus a digest of everything it
    read and every parameter it was given. chaining the inputs this way
    means a wrong rebuild order or a stale input shows up as wrong
    bytes, not merely as a wrong timestamp.'''
    h = hashlib.blake2b(digest_size=16)
    for p in input_paths:
        h.update(Path(p).read_bytes())
    h.update(repr(sorted(params.items())).encode())
    return tool.encode() + h.digest()


def reference_flow(root: Path, n_shots: int = 10) -> FlowSpec:
    '''the 50-node flow from PLAN sect. 6.2: ten shots, five stages,
    the shape of real shot processing at the small end.'''
    root = Path(root)
    raw  = root / 'raw'
    raw.mkdir(parents=True, exist_ok=True)
    for s in range(n_shots):
        (raw / f'shot_{s:02d}.rsf').write_bytes(struct.pack('!I', s) * 16)

    spec = FlowSpec(root=root)
    for s in range(n_shots):
        prev = str(raw / f'shot_{s:02d}.rsf')
        for stage in STAGES:
            out = str(root / 'work' / f'{stage}_{s:02d}.rsf')
            spec.tasks.append(TaskSpec(
                name=f'{stage}_{s:02d}',
                tool=stage,
                inputs=[prev],
                output=out,
                params=dict(DEFAULT_PARAMS[stage]),
                tool_id=f'{stage}@0.1'))
            prev = out
    return spec


def linear_flow(root: Path, n_nodes: int) -> FlowSpec:
    '''a chain, for the planning-cost headroom check.'''
    root = Path(root)
    raw  = root / 'raw'
    raw.mkdir(parents=True, exist_ok=True)
    (raw / 'seed.rsf').write_bytes(b'seed')

    spec = FlowSpec(root=root)
    prev = str(raw / 'seed.rsf')
    for i in range(n_nodes):
        out = str(root / 'work' / f'node_{i:05d}.rsf')
        spec.tasks.append(TaskSpec(name=f'node_{i:05d}', tool='node',
                                   inputs=[prev], output=out,
                                   params={'i': i}, tool_id='node@0.1'))
        prev = out
    return spec


def downstream_of(spec: FlowSpec, name: str) -> set:
    '''every task that transitively consumes a task's output, plus the
    task itself. the expected rebuild set for most perturbations.'''
    produced = {t.output: t.name for t in spec.tasks}
    reach    = {name}
    changed  = True
    while changed:
        changed = False
        for t in spec.tasks:
            if t.name in reach:
                continue
            for inp in t.inputs:
                if produced.get(inp) in reach:
                    reach.add(t.name)
                    changed = True
                    break
    return reach


def shot_chain(shot: int) -> set:
    return {f'{s}_{shot:02d}' for s in STAGES}
