# gb lineage: the ancestry of one file, drawn from what is on disk.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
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
gb lineage: the ancestry of one file, drawn from what is on disk.

A file made by a flow carries a provenance sidecar naming its task,
its tool chain, and its inputs by path and digest; those inputs carry
their own, and so on back to the raw data. Walking that chain gives
the DAG that produced the file, with no flow.py in sight, which is
the question "where did this come from" asked of a file found on
disk months later. A file with no sidecar still says how it was made
in its header's history lines (docs/specs/rsf-v1.md): the tool chain
and the named inputs, though not their digests. A file with neither
is a leaf: raw data, or made by something else.

The result is rendered by the same drawings gb plan uses (--tree,
--boxy, --dot), so a lineage reads exactly like a plan. No clock, no
network, nothing written.
'''
import json
import os
from pathlib import Path

from .graph import Task

SEPARATOR = b'\x0c\x0c\x04'
HDR_MAX   = 1 << 20          # GB_HDR_MAX in src/libgb/hdr.h


def _header_text(path):
    '''the text part of an rsf header, packed or not; None when the
    file is not text at all.'''
    try:
        with open(path, 'rb') as f:
            head = f.read(HDR_MAX)
    except OSError:
        return None
    head = head.split(SEPARATOR, 1)[0]
    try:
        return head.decode('ascii')
    except UnicodeDecodeError:
        return None


def _split(body):
    '''(head, the inputs text) of one history line: split at the
    last ` < ` whose tail reads as input names alone, so a parameter
    value that holds ` < ` (math expr="a < b") is not read as the
    input list (review 2026-09-26, E27). an input name never carries
    `=` or a quote (docs/specs/rsf-v1.md, the history line); a line
    with no such split names no input.'''
    i = body.rfind(' < ')
    while i >= 0:
        tail = body[i + 3:]
        if not any(c in tail for c in '="\''):
            return body[:i], tail
        i = body.rfind(' < ', 0, i)
    return body, ''


def _history(text):
    '''(tools, inputs) from the `# tool version params < inputs`
    lines: the tools in order, and every named input that is not the
    pipe itself.'''
    tools, inputs = [], []
    for line in text.splitlines():
        if not line.startswith('# '):
            continue
        body = line[2:]
        head, tail = _split(body)
        tok = head.split()
        if tok:
            tools.append(tok[0])
        for name in tail.split():
            if name != '-' and name not in inputs:
                inputs.append(name)
    return tools, inputs


def _display(path, base):
    '''a path as the drawing names it: relative to base when it is
    under it, absolute otherwise.'''
    p = Path(path)
    try:
        return str(p.resolve().relative_to(base))
    except ValueError:
        return str(p.resolve())


def _run_dir(path, target):
    '''the directory the flow ran in, from a sidecar's own place and
    the target it records: out/stack.rsf found at /p/flow/out/stack.rsf
    ran in /p/flow. None when the target is absolute or is not the
    tail of the path.'''
    if not target or Path(target).is_absolute():
        return None
    t = Path(target)
    parts = Path(os.path.abspath(path)).parts
    tail  = t.parts
    if len(parts) <= len(tail) or parts[-len(tail):] != tail:
        return None
    return Path(*parts[:-len(tail)])


def load(target):
    '''[(task, need, reason)] in dependency order plus by_out, the two
    things the viz renderers take. need is always False; reason says
    where the record came from.'''
    base  = Path.cwd().resolve()
    nodes = {}
    order = []

    def visit(path, dirs):
        p = Path(path)
        if not p.is_absolute():
            ## an input is recorded as the flow saw it, relative to
            ## the directory the flow ran in, which the sidecar naming
            ## it says (_run_dir); the file's own directory and the
            ## cwd are the fallbacks, for a history line.
            cand = [d / p for d in dirs] + [Path.cwd() / p]
            p = next((c for c in cand if c.exists()), cand[0])
        key = str(p.resolve())
        if key in nodes:
            return nodes[key]
        name = _display(p, base)
        prov = Path(f'{p}.prov.json')
        tool, inputs, reason = '(raw)', [], 'raw: no record'
        where = [p.parent]
        if prov.exists():
            try:
                d = json.loads(prov.read_text())
                tool   = d.get('tool') or tool
                inputs = [i['path'] for i in d.get('inputs', ())]
                reason = f'sidecar: task {d.get("task", "?")}'
                run    = _run_dir(p, d.get('target'))
                if run is not None:
                    where = [run, p.parent]
            except (OSError, ValueError, KeyError, TypeError):
                reason = 'sidecar unreadable'
        elif p.exists():
            text = _header_text(p)
            tools, inputs = _history(text) if text else ([], [])
            if tools:
                tool   = '|'.join(tools)
                reason = 'header history, no sidecar'
        else:
            reason = 'missing'
        node = Task(name=name, tool=tool, inputs=[], output=name)
        nodes[key] = node
        for inp in inputs:
            child = visit(inp, where)
            node.inputs.append(child.output)
        order.append((node, False, reason))
        return node

    visit(target, [Path.cwd()])
    by_out = {t.output: t for t, _, _ in order}
    return order, by_out


def describe(target):
    '''one line per ancestor, for a plain listing.'''
    order, _ = load(target)
    w  = max((len(t.name) for t, _, _ in order), default=0)
    tw = max((len(t.tool) for t, _, _ in order), default=0)
    return '\n'.join(f'{t.name:<{w}}  {t.tool:<{tw}}  {reason}'
                     for t, _, reason in order)
