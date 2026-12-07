#!/usr/bin/env python3
# check_docs: the documentation coverage gate, PLAN.md sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_docs: the documentation coverage gate, PLAN.md sect. 7.5.3.

Every tool.toml must carry a summary, a description, at least one
usage line, at least one [[input]] block (a generator declares one
with count "none"), at least one [[example]] whose expect is a line
of at least eight characters (a shorter one is a digit or a key
name that any output contains) and whose cmd has no line over 80
characters (a command per line, a long list broken with a
backslash), and a doc of more than one word on
every [[param]]; a description or a doc that names the reference
package, or that hardcodes the cli prefix before a tool name instead
of {gb}, fails too. codegen refuses most of this as well; this gate
exists so the rule is stated in one place and fails by name.

A tool whose main.c names an Algorithm: in its header took its method
from a published source, so its tool.toml must carry references, the
list the manual prints; without it the attribution reaches no reader
(the 2026-10-10 review, C1).

    scripts/check_docs.py [--root DIR]
    scripts/check_docs.py --self-test     the gate fails a tool it should
'''
import argparse
import re
import shutil
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']

## the reference package, by either of its names, in prose meant for
## our users (the m8r-differences page is where that discussion lives)
reference = re.compile(r'\b(?:madagascar|m8r)\b', re.IGNORECASE)

EXPECT_MIN = 8          # [chars] the shortest expect that names a line
CMD_WIDTH  = 80         # [chars] the longest line of an example's cmd

fails = []


def fail(where, msg):
    fails.append(f'{where}: {msg}')


## a main.c header line naming the method's published source
ALGORITHM = re.compile(r'^\s*\*\s*Algorithm:', re.M)


def cites_algorithm(tool_dir):
    '''does the tool's main.c carry an Algorithm: header line?'''
    main_c = tool_dir / 'main.c'
    return main_c.is_file() and ALGORITHM.search(main_c.read_text()) is not None


def check_tree(root):
    '''every tool.toml under root against the rules; the failures go to
    fails, and the count of tools checked comes back.'''
    ## the cli prefix followed by one of this tree's tool names, spelled
    ## out instead of {gb}; a word that merely begins with the prefix
    ## (gbps, gbyte) is prose.
    names = sorted((p.name for p in root.glob('tools/*') if p.is_dir()),
                   key=len, reverse=True)
    hardcoded = re.compile(rf'(?<![A-Za-z{{}}]){re.escape(CLI_PREFIX)}'
                           rf'(?:{"|".join(map(re.escape, names))})\b')
    n = 0
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        n += 1
        where = toml_path.relative_to(root)
        with open(toml_path, 'rb') as fp:
            t = tomllib.load(fp)
        for key in ('summary', 'description'):
            if not str(t.get(key, '')).strip():
                fail(where, f'no {key}')
        if not t.get('usage'):
            fail(where, 'no usage lines')
        if not t.get('input'):
            fail(where, 'no [[input]] block (a generator declares count = "none")')
        if not t.get('example'):
            fail(where, 'no [[example]] block')
        if cites_algorithm(toml_path.parent) and not t.get('references'):
            fail(where, 'main.c names an Algorithm: source but the tool.toml '
                        'has no references; add the citation there, where the '
                        'manual prints it')
        for e in t.get('example', []):
            want = str(e.get('expect', '')).strip()
            if not want:
                fail(where, f'example {e.get("title")!r} has an empty expect')
            elif len(want) < EXPECT_MIN:
                fail(where, f'example {e.get("title")!r} expects {want!r}, '
                            f'shorter than {EXPECT_MIN} characters; expect '
                            f'the whole line the tool prints')
            for line in str(e.get('cmd', '')).split('\n'):
                if len(line) > CMD_WIDTH:
                    fail(where, f'example {e.get("title")!r} has a cmd line '
                                f'of {len(line)} characters, over '
                                f'{CMD_WIDTH}; write a command per line and '
                                f'break a long list with a backslash')
        for p in t.get('param', []):
            doc = str(p.get('doc', '')).strip()
            if not doc:
                fail(where, f'param {p.get("name")!r} has no doc')
            elif len(doc.split()) < 2:
                fail(where, f'param {p.get("name")!r} doc is one word: {doc!r}')
        prose = [t.get('description', '')] + list(t.get('usage', []))
        prose += [e.get('cmd', '') + ' ' + e.get('title', '') for e in t.get('example', [])]
        prose += [str(p.get('doc', '')) for p in t.get('param', [])]
        for text in prose:
            if hardcoded.search(text):
                fail(where, f'the cli prefix is spelled out instead of {{gb}} in {text.strip()[:50]!r}')
            if reference.search(text):
                fail(where, f'the reference package is named in {text.strip()[:50]!r}; '
                            f'that discussion belongs in docs/m8r-differences.md')
    return n


TOOL_TOML = '''name    = "foo"
summary = "Do foo."
usage   = ["{gb}foo < in.rsf > out.rsf"]
description = "Does foo, at length."

[[input]]
name   = "in.rsf"
count  = "one"
format = "any"
doc    = "the data"

[[example]]
title  = "foo runs"
cmd    = "{gb}foo"
expect = "a line long enough"
'''

MAIN_C = '''/* the foo tool.
 *
 * Provenance: original work.
 * Algorithm:  Someone (1999), Some Journal, 1, 1-2.
 */
'''


def self_test():
    '''a tool whose main.c names an Algorithm: fails without references
    and passes with them; one whose main.c names none passes without;
    an example cmd with a line over 80 characters fails, and the same
    command over several lines passes.

    Returns:
        0 when all five hold, 1 otherwise
    '''
    work = Path(tempfile.mkdtemp(prefix='gb-check-docs-'))
    tool = work / 'tools/foo'
    tool.mkdir(parents=True)
    (tool / 'tool.toml').write_text(TOOL_TOML)
    (tool / 'main.c').write_text(MAIN_C)

    def run():
        fails.clear()
        check_tree(work)
        return list(fails)

    without = run()
    ## at the top of the file, as a key after [[example]] would be the example's
    (tool / 'tool.toml').write_text('references = ["Someone (1999)"]\n' + TOOL_TOML)
    with_refs = run()
    (tool / 'tool.toml').write_text(TOOL_TOML)
    (tool / 'main.c').write_text(MAIN_C.replace(' * Algorithm:  Someone (1999), Some Journal, 1, 1-2.\n', ''))
    no_algo = run()
    long_cmd = '{gb}foo ' + ' '.join(f'k{i}=1' for i in range(20))
    (tool / 'tool.toml').write_text(TOOL_TOML.replace('"{gb}foo"', f'"{long_cmd}"'))
    one_line = run()
    split = long_cmd[:40] + ' \\\n    ' + long_cmd[41:]
    (tool / 'tool.toml').write_text(TOOL_TOML.replace('"{gb}foo"', f"'''\n{split}'''"))
    two_lines = run()
    fails.clear()
    shutil.rmtree(work, ignore_errors=True)
    cases = [('an Algorithm: line without references fails, by name',
              any('no references' in f for f in without), without),
             ('the same tool with references passes', not with_refs, with_refs),
             ('a tool with no Algorithm: line needs none', not no_algo, no_algo),
             ('an example cmd line over 80 characters fails, by name',
              any('cmd line of' in f for f in one_line), one_line),
             ('the same cmd over two lines passes', not two_lines, two_lines)]
    for name, ok, why in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            print('\n'.join(why), file=sys.stderr)
    return 0 if all(ok for _, ok, _ in cases) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root), metavar='DIR',
                    help='check a sibling tree (ADR 0014); the cli prefix '
                         "stays the core's")
    ap.add_argument('--self-test', action='store_true',
                    help='the gate fails a tool it should and passes one it should')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    n = check_tree(root)
    if fails:
        for f in fails:
            print(f'FAIL {f}')
        return 1
    print(f'ok: {n} tools documented: summary, description, usage, inputs, '
          f'examples, every parameter.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
