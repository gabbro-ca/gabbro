# 50-node reference flow: shot-processing shape.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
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
50-node reference flow: shot-processing shape.

10 shots, each passed through 5 stages (dd, window, bandpass, nmo,
stack). the fanout matches what a real f.map() over shot gathers
looks like, at the small end.

tools are mock: they write a tiny binary output that depends on
their inputs (hash chained) and their params. this lets the cache
tests exercise real content-hash logic without any seismic code.
'''
import hashlib
import os
import struct
from pathlib import Path
from engine import Flow, Task

def _hash_of(paths, params):
    h = hashlib.blake2b(digest_size=16)
    for p in paths:
        h.update(Path(p).read_bytes())
    h.update(repr(sorted(params.items())).encode())
    return h.digest()

def mock_tool(name: str):
    '''return a function(inputs, output, params) that writes a tiny
    binary derived from its inputs and params.'''
    def _run(inputs, output, params):
        binary = name.encode() + _hash_of(inputs, params)
        Path(output).write_bytes(binary)
    return _run

def build(workdir: Path, n_shots: int = 10):
    '''build a n_shots x 5 = 50-node flow rooted at raw shot files.'''
    workdir.mkdir(parents=True, exist_ok=True)
    raw_dir = workdir / 'raw'
    raw_dir.mkdir(exist_ok=True)
    ## seed raw shot files. each one has n_shots unique bytes so
    ## content-changing a shot produces a distinct hash.
    for s in range(n_shots):
        (raw_dir / f'shot_{s:02d}.rsf').write_bytes(struct.pack('!I', s) * 16)

    f = Flow(workdir=workdir / '.flow')

    stages = ['dd', 'window', 'bandpass', 'nmo', 'stack']
    stage_params = {
        'dd':       {'form': 'native_float'},
        'window':   {'n1': 400, 'j1': 2, 'f1': 0},
        'bandpass': {'flo': 3.0, 'fhi': 40.0},
        'nmo':      {'velfile': 'v.rsf'},
        'stack':    {'axis': 2},
    }

    for s in range(n_shots):
        prev = str(raw_dir / f'shot_{s:02d}.rsf')
        for stage in stages:
            out = str(workdir / 'work' / f'{stage}_{s:02d}.rsf')
            f.add(Task(
                name=f'{stage}_{s:02d}',
                fn=mock_tool(stage),
                inputs=[prev],
                params=stage_params[stage],
                output=out,
                tool_id=f'{stage}@0.1'))
            prev = out

    return f

def build_synthetic(workdir: Path, n_nodes: int):
    '''build a linear chain of n_nodes tasks. used for O(n) planning
    scalability checks.'''
    workdir.mkdir(parents=True, exist_ok=True)
    raw = workdir / 'raw'
    raw.mkdir(exist_ok=True)
    (raw / 'seed.rsf').write_bytes(b'seed')

    f = Flow(workdir=workdir / '.flow')
    prev = str(raw / 'seed.rsf')
    for i in range(n_nodes):
        out = str(workdir / 'work' / f'node_{i:05d}.rsf')
        f.add(Task(
            name=f'node_{i:05d}',
            fn=mock_tool('node'),
            inputs=[prev],
            params={'i': i},
            output=out,
            tool_id='node@0.1'))
        prev = out
    return f
