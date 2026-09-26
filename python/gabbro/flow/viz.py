# plan visualizations: --tree, --boxy, --dot.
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
plan visualizations: --tree, --boxy, --dot.

The phase 3 gate ruled out generated picture files outright, so
everything here is a pure function from a plan to a string the CLI
prints; nothing in this module touches the filesystem. --tree is the
default picture, the DAG as an ascii tree with the rebuild cause on
every line, which is `why` woven into the drawing. --boxy is a
layered rendering, one row of boxes per DAG depth, with the edges
between adjacent layers drawn as stubs, buses, and arrowheads when
both layers fit the terminal unwrapped, and an edge that skips
layers riding a margin lane down the right edge into its child's
bus; a layer that outgrows the terminal wraps rather than
overflows and keeps a plain arrow (--tree stays the full wiring).
--dot is the
stdout-only escape hatch for graphviz owners (`gb plan --dot | dot
-Tsvg`); its output is pure dot, no summary line, because it feeds a
parser rather than a person.

A plan is what Flow.plan() returns, [(task, needs_rebuild, reason)]
in dependency order, and by_out maps an output path to its producing
task. Every rendering is deterministic for a given flow and cache
state: task order is plan order throughout, and nothing here reads a
clock.
'''
import shutil


def _children(plan, by_out):
    '''consumers of each task's output, in plan order, deduplicated.'''
    kids = {t.name: [] for t, _, _ in plan}
    for t, _, _ in plan:
        for inp in t.inputs:
            producer = by_out.get(inp)
            if producer is not None and t not in kids[producer.name]:
                kids[producer.name].append(t)
    return kids


def tree(plan, by_out, verdicts=True):
    '''the plan as an ascii tree, verdict and reason on every row;
    verdicts=False leaves the verdict out (a lineage is not a plan).'''
    kids  = _children(plan, by_out)
    info  = {t.name: (need, reason) for t, need, reason in plan}
    roots = [t for t, _, _ in plan
             if not any(by_out.get(i) is not None for i in t.inputs)]

    ## a diamond means a task is reachable twice; it is drawn in full
    ## the first time and named with a marker after that, so the tree
    ## stays finite and every task still appears under every parent.
    rows, seen = [], set()

    def walk(t, stem, branch):
        label = stem + branch + t.name
        if t.name in seen:
            rows.append((label, '...', 'shown above'))
            return
        seen.add(t.name)
        need, reason = info[t.name]
        rows.append((label, 'run' if need else 'ok', reason or ''))
        below = stem + ('    ' if branch == '`-- ' else
                        '|   ' if branch == '|-- ' else '')
        cs = kids[t.name]
        for i, c in enumerate(cs):
            walk(c, below, '`-- ' if i == len(cs) - 1 else '|-- ')

    for r in roots:
        walk(r, '', '')
    w = max((len(label) for label, _, _ in rows), default=0)
    if not verdicts:
        return '\n'.join(f'{label:<{w}}  {reason}'.rstrip()
                         for label, _, reason in rows)
    return '\n'.join(f'{label:<{w}}  {verdict:<4} {reason}'.rstrip()
                     for label, verdict, reason in rows)


def boxy(plan, by_out, width=None, verdicts=True):
    '''the plan as layered boxes, each naming its task and verdict;
    verdicts=False leaves the verdict out (a lineage is not a plan).'''
    if width is None:
        width = shutil.get_terminal_size((80, 24)).columns

    ## depth is the longest path from a source, so every edge points
    ## strictly downward; plan order is topological, so one pass.
    depth   = {}
    layers  = []
    verdict = {}
    parents = {}
    for t, need, _ in plan:
        ups = [by_out[i].name for i in t.inputs
               if by_out.get(i) is not None]
        d = max((depth[u] for u in ups), default=-1) + 1
        depth[t.name]   = d
        verdict[t.name] = 'run' if need else 'ok'
        parents[t.name] = ups
        while len(layers) <= d:
            layers.append([])
        layers[d].append(t.name)

    def box(name):
        w    = max(len(name), len(verdict[name]) if verdicts else 0)
        line = [f'| {verdict[name]:<{w}} |'] if verdicts else []
        return ([f'+-{"-" * w}-+', f'| {name:<{w}} |'] + line
                + [f'+-{"-" * w}-+'])

    def pack(names):
        '''visual rows of (name, start column), wrapped to the width.'''
        rows, row, used = [], [], 0
        for name in names:
            w     = len(box(name)[0])
            start = used + 2 if row else 0
            if row and start + w > width:
                rows.append(row)
                row, used, start = [], 0, 0
            row.append((name, start))
            used = start + w
        if row:
            rows.append(row)
        return rows

    def center(name, start):
        return start + len(box(name)[0]) // 2

    def render(chars):
        return ''.join(chars.get(i, ' ') for i in range(max(chars) + 1))

    def joints(prev_row, cur_row, departs, arrives, passes):
        '''the connector art between two unwrapped rows: a stub under
        each parent, one horizontal bus per multi-parent child (a
        crossing vertical becomes +), and a v into every child.
        departs are (parent col, lane col) margin-lane departures
        drawn below the buses; arrives maps a child to lane cols that
        join its bus; passes are lane cols riding straight through.'''
        px  = {n: center(n, s) for n, s in prev_row}
        eds = []                             # (child center, parent cols)
        for n, s in cur_row:
            ps = sorted([px[u] for u in parents[n] if u in px]
                        + arrives.get(n, []))
            ## one edge landing inside the child's top edge is drawn
            ## straight down there, not jogged over to the centre
            cx = center(n, s)
            if len(ps) == 1 and s < ps[0] < s + len(box(n)[0]) - 1:
                cx = ps[0]
            if ps:
                eds.append((cx, ps))
        buses    = [(cx, ps) for cx, ps in eds
                    if not (len(ps) == 1 and ps[0] == cx)]
        straight = {cx for cx, ps in eds if len(ps) == 1 and ps[0] == cx}
        always = {c: '|' for c in passes}

        def over(chars, cols, lo=1, hi=0):
            for c in cols:
                if c < lo or c > hi:
                    chars[c] = '|'
                elif chars.get(c) == '-':
                    chars[c] = '+'

        lines = [render({c: '|' for _, ps in eds for c in ps}
                        | {c: '|' for c, _ in departs} | always)]
        for k, (cx, ps) in enumerate(buses):
            lo, hi = min([cx] + ps), max([cx] + ps)
            chars  = {i: '-' for i in range(lo, hi + 1)}
            for c in ps + [cx]:
                chars[c] = '+'
            over(chars, ({c for _, ps2 in buses[k + 1:] for c in ps2}
                         | {cx2 for cx2, _ in buses[:k]} | straight
                         | {c for c, _ in departs} | set(passes)), lo, hi)
            lines.append(render(chars))
        for j, (c0, lane) in enumerate(departs):
            chars = {i: '-' for i in range(c0, lane + 1)}
            chars[c0], chars[lane] = '+', '+'
            over(chars, ({cx for cx, _ in buses} | straight
                         | {c for c, _ in departs[j + 1:]}
                         | {c for _, c in departs[:j]} | set(passes)),
                 c0, lane)
            lines.append(render(chars))
        lines.append(render({cx: 'v' for cx, _ in eds}
                            | {c: '|' for _, c in departs} | always))
        return lines

    packed = [pack(layer) for layer in layers]

    def drawable(g):
        return len(packed[g - 1]) == 1 and len(packed[g]) == 1

    ## an edge from more than one layer up cannot reach its child
    ## through the adjacent-layer art, so it rides a margin lane: out
    ## to the right on a departure row, straight down past everything
    ## in between, and into the child's bus. drawn only when both end
    ## blocks are drawn; a wrapped end keeps the edge undrawn and
    ## --tree stays the full wiring.
    maxw = max((r[-1][1] + len(box(r[-1][0])[0])
                for rows in packed for r in rows), default=0)
    lanes = []                # (depart gap, arrive gap, px, child, col)
    for d, layer in enumerate(layers):
        for n in layer:
            for u in parents[n]:
                du = depth[u]
                if du < d - 1 and drawable(du + 1) and drawable(d):
                    src = dict(packed[du][0])
                    col = maxw + 2 + 2 * len(lanes)
                    lanes.append((du + 1, d, center(u, src[u]), n, col))

    def lane_pad(line, cols):
        for c in sorted(cols):
            line = (f'{line:<{c}}|' if len(line) <= c
                    else line[:c] + '|' + line[c + 1:])
        return line

    active = set()
    lines  = []
    for i, rows in enumerate(packed):
        if i:
            departs = [(px, c) for dg, _, px, _, c in lanes if dg == i]
            arrives = {}
            for _, ag, _, child, c in lanes:
                if ag == i:
                    arrives.setdefault(child, []).append(c)
            ended = {c for cs in arrives.values() for c in cs}
            if drawable(i):
                lines += joints(packed[i - 1][0], rows[0], departs,
                                arrives, sorted(active - ended))
            else:
                ## a wrapped layer keeps the plain arrow; a wider
                ## terminal gets the full art back.
                lines += [lane_pad(l, active) for l in ('  |', '  v')]
            active = (active - ended) | {c for _, c in departs}
        for vrow in rows:
            bs = [box(n) for n, _ in vrow]
            lines.extend(lane_pad('  '.join(t), active)
                         for t in zip(*bs))
    return '\n'.join(lines)


def dot(plan, by_out):
    def esc(s):
        return str(s).replace('\\', '\\\\').replace('"', '\\"')

    lines = ['digraph flow {',
             '    rankdir=LR;',
             '    node [shape=box];']
    for t, need, reason in plan:
        if need:
            lines.append(f'    "{esc(t.name)}" '
                         f'[label="{esc(t.name)}\\n{esc(reason)}" '
                         f'color=red];')
        else:
            lines.append(f'    "{esc(t.name)}" [color=gray];')
    kids = _children(plan, by_out)
    for t, _, _ in plan:
        for c in kids[t.name]:
            lines.append(f'    "{esc(t.name)}" -> "{esc(c.name)}";')
    lines.append('}')
    return '\n'.join(lines)
