#!/usr/bin/env python3
# coverage_summary: the line coverage of the C core and the python package, as a table and as Codecov's upload.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
coverage_summary: the line coverage of the C core and the python
package, as a table and as Codecov's upload.

`make coverage` builds the C with --coverage, runs every suite of
`make check` under coverage.py, and then runs this script, which

- reads the C counts with `gcov -t` (gcc's gcov or llvm-cov's), one
  .gcda at a time, keeping the sources under src/ and tools/ that are
  not tests;
- reads the python counts from `coverage json`;
- prints a markdown table, lines run over lines that can run, by
  directory, which ci appends to the job summary;
- with --codecov, writes the C counts in Codecov's custom format
  (https://docs.codecov.com/docs/codecov-custom-coverage-format), the
  python counts going up as coverage.py's own xml.

It reports and never fails on a number (the maintainer's ruling of
2026-11-09: report-only).

    scripts/coverage_summary.py --build build-make-cov \\
        --python-json build-make-cov/cov/python.json \\
        --codecov build-make-cov/cov/c.json \\
        --table build-make-cov/cov/summary.md
    scripts/coverage_summary.py --self-test
'''
import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict

## a gcov -t line: count, line number, text. the count is "-" for a
## line that cannot run, "#####" or "=====" for one that never ran,
## and a number, perhaps starred by gcc, for one that did.
LINE   = re.compile(r'^\s*(-|#####|=====|\d+)\*?:\s*(\d+):')
SOURCE = re.compile(r'^\s*-:\s*0:Source:(.*)$')


def c_kept(path):
    '''a C source the table counts: under src/ or tools/, not a test.'''
    return path.startswith(('src/', 'tools/')) and '/tests/' not in path


def parse_gcov(text, root, hits):
    '''add the counts of one `gcov -t` stream to hits[path][line].'''
    path = None
    for raw in text.splitlines():
        m = SOURCE.match(raw)
        if m:
            src  = m.group(1).strip()
            src  = os.path.relpath(src, root) if os.path.isabs(src) else src
            path = os.path.normpath(src) if c_kept(os.path.normpath(src)) else None
            continue
        m = LINE.match(raw)
        if not m or path is None or m.group(2) == '0' or m.group(1) == '-':
            continue
        n = 0 if m.group(1) in ('#####', '=====') else int(m.group(1))
        hits[path][int(m.group(2))] += n


def c_hits(build, root, gcov):
    '''hits[path][line] over every .gcda under build.'''
    hits = defaultdict(lambda: defaultdict(int))
    for d, _, files in os.walk(build):
        for f in sorted(files):
            if not f.endswith('.gcda'):
                continue
            r = subprocess.run([gcov, '-t', os.path.join(d, f)], cwd=root,
                               capture_output=True, text=True)
            if r.returncode != 0:
                print(f'warning: {gcov} on {f}: {r.stderr.strip()}',
                      file=sys.stderr)
                continue
            parse_gcov(r.stdout, root, hits)
    return hits


def py_hits(json_path, root):
    '''hits[path][line] from coverage.py's json report.'''
    hits = defaultdict(lambda: defaultdict(int))
    with open(json_path) as fh:
        data = json.load(fh)
    for path, f in data.get('files', {}).items():
        path = os.path.relpath(path, root) if os.path.isabs(path) else path
        for n in f.get('executed_lines', []):
            hits[path][n] = 1
        for n in f.get('missing_lines', []):
            hits[path][n] = 0
    return hits


def area(path):
    '''the row a file counts in: its directory, two levels deep, the
    C tools together.'''
    parts = path.split('/')
    if parts[0] == 'tools':
        return 'tools'
    if parts[0] == 'python' and len(parts) > 3:
        return '/'.join(parts[:3])
    if parts[0] == 'python':
        return '/'.join(parts[:2]) + ' (top)'
    return '/'.join(parts[:2])


def rows(hits):
    '''(area, run, total) per area, sorted, with the overall last.'''
    run   = defaultdict(int)
    total = defaultdict(int)
    for path, lines in hits.items():
        a = area(path)
        total[a] += len(lines)
        run[a]   += sum(1 for n in lines.values() if n > 0)
    out = [(a, run[a], total[a]) for a in sorted(total)]
    out.append(('all', sum(run.values()), sum(total.values())))
    return out


def pct(r, t):
    return f'{100.0 * r / t:5.1f}%' if t else '    -'


def table(c, py):
    '''the markdown summary.'''
    lines = ['### line coverage (report only)', '',
             '| where | lines run | lines | coverage |',
             '|---|---:|---:|---:|']
    for name, hits in (('C', c), ('python', py)):
        if not hits:
            lines.append(f'| {name}: no data | | | |')
            continue
        for a, r, t in rows(hits):
            label = f'**{name}, all**' if a == 'all' else f'`{a}`'
            lines.append(f'| {label} | {r} | {t} | {pct(r, t)} |')
    return '\n'.join(lines) + '\n'


def codecov(hits):
    '''Codecov's custom format: {"coverage": {path: {line: hits}}}.'''
    return {'coverage': {p: {str(n): h for n, h in sorted(lines.items())}
                         for p, lines in sorted(hits.items())}}


def self_test():
    '''proves the parser keeps, drops and sums what it should.'''
    stream = '\n'.join([
        '        -:    0:Source:src/libgb/hdr.c',
        '        -:    0:Graph:x.gcno',
        '        3:    1:int f(void) {',
        '    #####:    2:    return 1;',
        '        2*:   3:    return 0;',
        '        -:    4:}',
        '        -:    0:Source:src/libgb/tests/test_hdr.c',
        '        5:    1:int main(void) {',
        '        -:    0:Source:/abs/root/src/cli/gbcli.c',
        '    =====:    7:    exit(1);',
        '        -:    0:Source:third_party/pocketfft/pocketfft.c',
        '        9:    1:x;',
        '        -:    0:Source:tools/math/main.c',
        '        1:    5:    y;'])
    hits = defaultdict(lambda: defaultdict(int))
    parse_gcov(stream, '/abs/root', hits)
    parse_gcov(stream, '/abs/root', hits)
    want = {'src/libgb/hdr.c': {1: 6, 2: 0, 3: 4},
            'src/cli/gbcli.c': {7: 0},
            'tools/math/main.c': {5: 2}}
    got  = {p: dict(v) for p, v in hits.items()}
    bad  = []
    if got != want:
        bad.append(f'parsed {got}, wanted {want}')
    r = rows(hits)
    if r[-1] != ('all', 3, 5):
        bad.append(f'overall row {r[-1]}, wanted (all, 3, 5)')
    if area('tools/math/main.c') != 'tools':
        bad.append('C tools area')
    if area('python/pkg/flow/engine.py') != 'python/pkg/flow':
        bad.append('python area')
    if codecov(hits)['coverage']['src/libgb/hdr.c'] != {'1': 6, '2': 0, '3': 4}:
        bad.append('codecov format')
    if bad:
        print('self-test failed: ' + '; '.join(bad), file=sys.stderr)
        return 1
    print('ok: self-test: the gcov parser keeps src/ and tools/, drops '
          'tests and vendored code, and sums across objects.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--build', help='the coverage build directory')
    ap.add_argument('--root', default='.', help='the repository root')
    ap.add_argument('--gcov', default=os.environ.get('GCOV', 'gcov'))
    ap.add_argument('--python-json', help="coverage.py's json report")
    ap.add_argument('--codecov', help='write the C counts here')
    ap.add_argument('--table', help='write the table here as well')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.build:
        ap.error('--build is required')
    root = os.path.abspath(args.root)
    c    = c_hits(os.path.abspath(args.build), root, args.gcov)
    py   = py_hits(args.python_json, root) if args.python_json else {}
    if args.codecov:
        with open(args.codecov, 'w') as fh:
            json.dump(codecov(c), fh)
    md = table(c, py)
    if args.table:
        with open(args.table, 'w') as fh:
            fh.write(md)
    sys.stdout.write(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
