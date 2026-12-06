#!/usr/bin/env python3
# check_code_width: no shell line on the reader's pages is wider than a code box.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_code_width: no shell line on the reader's pages is wider than a code box.

A code box of the site holds 80 characters at every desktop width and
cuts the rest of a line, which the reader sees only by scrolling the
block sideways (issue #273). A command is the one thing a reader types
from a page, so every line of a sh, bash or shell block of the front
pages, the tutorials, the guide, the migrating pages and the example
READMEs is held to WIDTH characters; a longer command is broken with
a trailing backslash or after a pipe, which bash and
tests/docs/run_tutorials.py both run as one command. Output blocks (text) are not held: they show what a
tool printed, and the site wraps them (docs/theme/site.css).

    scripts/check_code_width.py [--root DIR]
    scripts/check_code_width.py --self-test     the gate fails a line it should
'''
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

WIDTH  = 80             # [chars] what a code box of the site shows
SHELLS = {'sh', 'bash', 'shell'}
PAGES  = ['README.md', 'docs/index.md', 'docs/install.md',
          'docs/getting-started.md', 'docs/tutorials/*.md', 'docs/guide/*.md',
          'docs/migrating/*.md', 'examples/README.md', 'examples/*/README.md']

FENCE = re.compile(r'^(\s*)(`{3,}|~{3,})\s*([A-Za-z0-9_+-]*)')


def pages(root):
    '''the pages the gate reads, in a fixed order.'''
    out = []
    for pat in PAGES:
        out += sorted(p for p in root.glob(pat) if p.is_file())
    return out


def long_lines(path, width=WIDTH):
    '''(line number, length) of every line of a shell block of path that
    is longer than width, measured from the fence's indent.

    Args:
        path  (Path): a markdown page
        width (int):  the widest line allowed

    Returns:
        list: (int, int) pairs, in page order
    '''
    out, fence, lang, indent = [], None, None, 0
    for i, line in enumerate(path.read_text(encoding='utf-8').split('\n'), 1):
        m = FENCE.match(line)
        if fence is None:
            if m:
                indent, fence, lang = len(m.group(1)), m.group(2), m.group(3)
            continue
        if m and m.group(2)[0] == fence[0] and len(m.group(2)) >= len(fence) \
                and not m.group(3) and line.strip() == m.group(2):
            fence = None
            continue
        body = line[indent:] if line[:indent].strip() == '' else line.lstrip()
        if lang in SHELLS and len(body) > width:
            out.append((i, len(body)))
    return out


def check_tree(root):
    '''every page under root; returns (pages read, failures).'''
    fails, read = [], pages(root)
    for p in read:
        rel = p.relative_to(root).as_posix()
        for at, n in long_lines(p):
            fails.append(f'{rel}:{at}: a shell line of {n} characters, over '
                         f'{WIDTH}; break it with a trailing backslash or after a pipe')
    return read, fails


def self_test():
    '''a page with a long shell line fails by file and line; the same
    line broken with a backslash, a long text block, and a long line
    inside a sh block quoted in a longer fence all pass.

    Returns:
        int: 0 when every case holds, 1 otherwise
    '''
    work = Path(tempfile.mkdtemp(prefix='gb-check-width-'))
    page = work / 'docs/guide/a.md'
    page.parent.mkdir(parents=True)
    cmd  = 'gbspike n1=4 ' + 'x=1 ' * 20 + '> a.rsf'

    def run(text):
        page.write_text(text)
        return check_tree(work)[1]

    over   = run(f'# a\n\n```sh\n{cmd}\n```\n')
    broken = run(f'# a\n\n```sh\n{cmd[:40]} \\\n    {cmd[40:]}\n```\n')
    text   = run(f'# a\n\n```text\n{cmd}\n```\n')
    nested = run(f'# a\n\n````markdown\n```sh\n{cmd}\n```\n````\n')
    indent = run(f'1. a\n\n    ```bash\n    {cmd}\n    ```\n')
    shutil.rmtree(work, ignore_errors=True)
    cases = [('a shell line over the width fails, by file and line',
              len(over) == 1 and over[0].startswith('docs/guide/a.md:4:'), over),
             ('the same command broken with a backslash passes', not broken, broken),
             ('a long line of a text block is not held', not text, text),
             ('a sh block quoted inside a markdown block is not a shell block',
              not nested, nested),
             ('an indented shell block is held too', len(indent) == 1, indent)]
    for name, ok, why in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            print('\n'.join(why) or '(no failure reported)', file=sys.stderr)
    return 0 if all(ok for _, ok, _ in cases) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root), metavar='DIR',
                    help='the checkout to read')
    ap.add_argument('--self-test', action='store_true',
                    help='the gate fails a line it should and passes one it should')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    read, fails = check_tree(Path(args.root).resolve())
    for f in fails:
        print(f'FAIL {f}')
    if fails:
        print(f'check_code_width: {len(fails)} shell line(s) over {WIDTH} '
              f'characters', file=sys.stderr)
        return 1
    print(f'ok: {len(read)} pages, no shell line over {WIDTH} characters.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
