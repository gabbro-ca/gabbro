# doit flow-engine spike.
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
doit flow-engine spike. throwaway. the counterpart to
spikes/flow_bespoke/, built to answer the question PLAN sect. 6.2
actually asked and docs/design/flow-engine-tradeoff.md only half
answered: can an existing python task engine carry the parts we
called differentiators?

same 50-node reference flow, same perturbation scenarios, same
measurements. the only thing that changes is who owns the graph.

doit is MIT, so this is an engineering-fit question, not a licence
question.
'''
import hashlib
import struct
from pathlib import Path

from doit.task import dict_to_task
from doit.tools import config_changed

engine_version = '0.1-doit-spike'

def _hash_of(paths, params):
    h = hashlib.blake2b(digest_size=16)
    for p in paths:
        h.update(Path(p).read_bytes())
    h.update(repr(sorted(params.items())).encode())
    return h.digest()

def mock_tool(name: str, inputs, output, params):
    '''identical to the bespoke spike's mock tool, so the two engines
    are compared over the same work.'''
    binary = name.encode() + _hash_of(inputs, params)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_bytes(binary)

stages = ['dd', 'window', 'bandpass', 'nmo', 'stack']
stage_params = {
    'dd':       {'form': 'native_float'},
    'window':   {'n1': 400, 'j1': 2, 'f1': 0},
    'bandpass': {'flo': 3.0, 'fhi': 40.0},
    'nmo':      {'velfile': 'v.rsf'},
    'stack':    {'axis': 2},
}

def _task_dict(name, tool, inputs, output, params, tool_id):
    '''one doit task.

    the task key we specified in PLAN sect. 6.4 is
    H(tool_identity || params || input_digests || env || engine_version).
    doit splits that: file_dep covers the input digests through its own
    (timestamp, size, md5) checker, and config_changed covers everything
    else. the union is the same key, computed by two mechanisms rather
    than one.'''
    return {
        'name':     name,
        'actions':  [(mock_tool, [tool, inputs, output, params])],
        'file_dep': list(inputs),
        'targets':  [output],
        'uptodate': [config_changed({
            'tool_id':        tool_id,
            'params':         params,
            'engine_version': engine_version,
        })],
    }

def build_dicts(workdir: Path, n_shots: int = 10):
    '''the 50-node reference flow: n_shots x 5 stages.'''
    workdir.mkdir(parents=True, exist_ok=True)
    raw_dir = workdir / 'raw'
    raw_dir.mkdir(exist_ok=True)
    for s in range(n_shots):
        (raw_dir / f'shot_{s:02d}.rsf').write_bytes(struct.pack('!I', s) * 16)

    out = []
    for s in range(n_shots):
        prev = str(raw_dir / f'shot_{s:02d}.rsf')
        for stage in stages:
            target = str(workdir / 'work' / f'{stage}_{s:02d}.rsf')
            out.append(_task_dict(f'{stage}_{s:02d}', stage, [prev], target,
                                  stage_params[stage], f'{stage}@0.1'))
            prev = target
    return out

def build_synthetic_dicts(workdir: Path, n_nodes: int):
    '''a linear chain, for the planning-cost headroom check.'''
    workdir.mkdir(parents=True, exist_ok=True)
    raw = workdir / 'raw'
    raw.mkdir(exist_ok=True)
    (raw / 'seed.rsf').write_bytes(b'seed')

    out  = []
    prev = str(raw / 'seed.rsf')
    for i in range(n_nodes):
        target = str(workdir / 'work' / f'node_{i:05d}.rsf')
        out.append(_task_dict(f'node_{i:05d}', 'node', [prev], target,
                              {'i': i}, 'node@0.1'))
        prev = target
    return out

def to_tasks(dicts):
    return [dict_to_task(d) for d in dicts]
