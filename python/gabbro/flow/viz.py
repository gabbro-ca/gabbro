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
layered rendering, one row of boxes per DAG depth, and a layer that
outgrows the terminal wraps rather than overflows. --dot is the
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
    depth  = {}
    layers = []
    for t, need, _ in plan:
        ups = [depth[by_out[i].name] for i in t.inputs
               if by_out.get(i) is not None]
        d = max(ups) + 1 if ups else 0
        depth[t.name] = d
        while len(layers) <= d:
            layers.append([])
        layers[d].append((t.name, 'run' if need else 'ok'))

    def box(name, verdict):
        w = max(len(name), len(verdict))
        return [f'+-{"-" * w}-+',
                f'| {name:<{w}} |',
                f'| {verdict:<{w}} |',
                f'+-{"-" * w}-+']

    def pack(boxes):
        '''rows of side-by-side boxes, wrapped to the terminal.'''
        out, row, used = [], [], 0
        for b in boxes:
            w = len(b[0])
            if row and used + 2 + w > width:
                out.extend('  '.join(t) for t in zip(*row))
                row, used = [], 0
            row.append(b)
            used += w + (2 if used else 0)
        if row:
            out.extend('  '.join(t) for t in zip(*row))
        return out

    lines = []
    for i, layer in enumerate(layers):
        if i:
            lines += ['  |', '  v']
        lines += pack([box(name, verdict) for name, verdict in layer])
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
