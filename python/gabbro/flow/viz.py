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
both layers fit the terminal unwrapped; a layer that outgrows the
terminal wraps rather than overflows and keeps a plain arrow, and
an edge that skips layers is never drawn (--tree has the full
wiring). --dot is the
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


def tree(plan, by_out):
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
    return '\n'.join(f'{label:<{w}}  {verdict:<4} {reason}'.rstrip()
                     for label, verdict, reason in rows)


def boxy(plan, by_out, width=None):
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
        w = max(len(name), len(verdict[name]))
        return [f'+-{"-" * w}-+',
                f'| {name:<{w}} |',
                f'| {verdict[name]:<{w}} |',
                f'+-{"-" * w}-+']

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

    def joints(prev_row, cur_row):
        '''the connector art between two unwrapped rows: a stub under
        each parent, one horizontal bus per multi-parent child (a
        crossing vertical becomes +), and a v into every child. an
        edge from a deeper ancestor is not drawn; --tree has it.'''
        px  = {n: center(n, s) for n, s in prev_row}
        eds = []                             # (child center, parent cols)
        for n, s in cur_row:
            ps = sorted(px[u] for u in parents[n] if u in px)
            if ps:
                eds.append((center(n, s), ps))
        buses    = [(cx, ps) for cx, ps in eds
                    if not (len(ps) == 1 and ps[0] == cx)]
        straight = {cx for cx, ps in eds if len(ps) == 1 and ps[0] == cx}
        lines = [render({c: '|' for _, ps in eds for c in ps})]
        for k, (cx, ps) in enumerate(buses):
            lo, hi = min([cx] + ps), max([cx] + ps)
            chars  = {i: '-' for i in range(lo, hi + 1)}
            for c in ps + [cx]:
                chars[c] = '+'
            through = ({c for _, ps2 in buses[k + 1:] for c in ps2}
                       | {cx2 for cx2, _ in buses[:k]} | straight)
            for c in through:
                if c < lo or c > hi:
                    chars[c] = '|'
                elif chars.get(c) == '-':
                    chars[c] = '+'
            lines.append(render(chars))
        lines.append(render({cx: 'v' for cx, _ in eds}))
        return lines

    packed = [pack(layer) for layer in layers]
    lines  = []
    for i, rows in enumerate(packed):
        if i:
            ## connectors need one visual row on each side; a wrapped
            ## layer keeps the plain arrow, and a wider terminal gets
            ## the full art back.
            if len(packed[i - 1]) == 1 and len(rows) == 1:
                lines += joints(packed[i - 1][0], rows[0])
            else:
                lines += ['  |', '  v']
        for vrow in rows:
            bs = [box(n) for n, _ in vrow]
            lines.extend('  '.join(t) for t in zip(*bs))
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
