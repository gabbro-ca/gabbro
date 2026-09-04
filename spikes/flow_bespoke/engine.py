# bespoke flow-engine spike.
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
bespoke flow-engine spike. throwaway. see PLAN sect. 6.

implements: DAG, task key, tiered content hashing, sqlite cache,
plan()/run()/why(). one executor: in-process, sequential.

NOT the production engine. this is here to produce benchmark
numbers for docs/design/flow-engine-tradeoff.md.
'''
import hashlib
import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

engine_version = '0.1-spike'

@dataclass
class Task:
    name:    str
    fn:      Callable                          # callable(inputs, output, params)
    inputs:  list          = field(default_factory=list)
    params:  dict          = field(default_factory=dict)
    output:  str           = ''
    tool_id: str           = 'unknown@0'       # tool_name + version, informs the key

class Cache:
    '''sqlite-backed fingerprint (stat) + content-hash + task-result cache.'''
    def __init__(self, db_path: Path):
        self.db_path = str(db_path)
        self.conn    = sqlite3.connect(self.db_path)
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS fingerprint(
                path         TEXT PRIMARY KEY,
                dev          INTEGER,
                inode        INTEGER,
                size         INTEGER,
                mtime_ns     INTEGER,
                content_hash TEXT
            );
            CREATE TABLE IF NOT EXISTS task(
                task_key     TEXT PRIMARY KEY,
                output       TEXT,
                output_hash  TEXT,
                wall_ms      INTEGER,
                ts           INTEGER
            );
        ''')
        self.conn.commit()

    def content_hash(self, path: str, verify: str = 'stat') -> str:
        '''return blake2b-128 of the file. tiered:
             verify=stat  ->  reuse cached hash if (dev,inode,size,mtime) match
             verify=hash  ->  always recompute
        '''
        st  = os.stat(path)
        row = self.conn.execute(
            'SELECT dev,inode,size,mtime_ns,content_hash FROM fingerprint WHERE path=?',
            (path,)).fetchone()
        if verify == 'stat' and row and row[:4] == (
                st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns):
            return row[4]
        h = hashlib.blake2b(digest_size=16)
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        digest = h.hexdigest()
        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, digest))
        self.conn.commit()
        return digest

    def get_task(self, key):
        return self.conn.execute(
            'SELECT output, output_hash, wall_ms FROM task WHERE task_key=?',
            (key,)).fetchone()

    def put_task(self, key, output, output_hash, wall_ms):
        self.conn.execute(
            'INSERT OR REPLACE INTO task VALUES(?,?,?,?,?)',
            (key, output, output_hash, wall_ms, int(time.time())))
        self.conn.commit()

def task_key(task: Task, cache: Cache, verify: str = 'stat') -> str:
    '''key = H( engine_version || tool_id || sorted_params || input_content_hashes ).'''
    parts = {
        'engine_version': engine_version,
        'tool_id':        task.tool_id,
        'params':         task.params,
        'inputs':         [cache.content_hash(p, verify=verify) for p in task.inputs],
    }
    blob = json.dumps(parts, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.blake2b(blob, digest_size=16).hexdigest()

class Flow:
    def __init__(self, workdir: Path):
        self.workdir   = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.cache     = Cache(self.workdir / 'cache.db')
        self.tasks     = []
        self.by_output = {}

    def add(self, task: Task) -> Task:
        self.tasks.append(task)
        self.by_output[task.output] = task
        return task

    def _toposort(self):
        order, seen = [], set()
        def visit(t):
            if t.output in seen:
                return
            for inp in t.inputs:
                if inp in self.by_output:
                    visit(self.by_output[inp])
            seen.add(t.output)
            order.append(t)
        for t in self.tasks:
            visit(t)
        return order

    def plan(self, verify: str = 'stat'):
        '''return [(task, needs_rebuild, reason), ...] in dependency order.
        upstream-rebuild propagates downstream: a task whose input is
        produced by a task that will rebuild is itself flagged, without
        needing to compute a content-hash key for a not-yet-existing input.'''
        results        = []
        rebuild_output = set()
        for t in self._toposort():
            reason = self._reason(t, rebuild_output, verify)
            if reason is not None:
                rebuild_output.add(t.output)
            results.append((t, reason is not None, reason))
        return results

    def _reason(self, t: Task, rebuild_output: set, verify: str):
        ## upstream will rebuild (or is not yet built)
        for inp in t.inputs:
            if inp in self.by_output and inp in rebuild_output:
                return f'upstream {inp} will rebuild'
        ## any input missing on disk that this flow does not produce
        for inp in t.inputs:
            if inp not in self.by_output and not Path(inp).exists():
                return f'input {inp} missing and not produced by any task'
        ## compute the task key and look it up in the cache
        try:
            key = task_key(t, self.cache, verify=verify)
        except FileNotFoundError as e:
            return f'input {e.filename} missing'
        cached = self.cache.get_task(key)
        if not cached:
            return 'no cache entry for this task key'
        out_path, expected_hash, _ = cached
        if not Path(out_path).exists():
            return f'output {out_path} missing on disk'
        actual = self.cache.content_hash(out_path, verify=verify)
        if actual != expected_hash:
            return f'output {out_path} content differs from cached hash'
        return None

    def why(self, output_path: str, verify: str = 'stat') -> str:
        t = self.by_output.get(output_path)
        if not t:
            return f'no task produces {output_path}'
        ## compute the set of rebuilds up to this task, in topo order
        rebuild = set()
        for u in self._toposort():
            r = self._reason(u, rebuild, verify)
            if r is not None:
                rebuild.add(u.output)
            if u.output == output_path:
                if r is None:
                    return f'{output_path} up to date'
                return f'{output_path} rebuild required: {r}'
        return f'no task produces {output_path}'

    def run(self, verify: str = 'stat'):
        for t, need, _reason in self.plan(verify=verify):
            if not need:
                continue
            Path(t.output).parent.mkdir(parents=True, exist_ok=True)
            t0 = time.time()
            t.fn(t.inputs, t.output, t.params)
            wall_ms = int((time.time() - t0) * 1000)
            oh  = self.cache.content_hash(t.output, verify='hash')
            key = task_key(t, self.cache, verify=verify)
            self.cache.put_task(key, t.output, oh, wall_ms)
