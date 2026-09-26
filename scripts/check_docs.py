#!/usr/bin/env python3
# check_docs: the documentation coverage gate, PLAN.md sect.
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
check_docs: the documentation coverage gate, PLAN.md sect. 7.5.3.

Every tool.toml must carry a summary, a description, at least one
usage line, at least one [[input]] block (a generator declares one
with count "none"), at least one [[example]] whose expect is a line
of at least eight characters (a shorter one is a digit or a key
name that any output contains), and a doc of more than one word on
every [[param]]; a description or a doc that names the reference
package, or that hardcodes the cli prefix before a tool name instead
of {gb}, fails too. codegen refuses most of this as well; this gate
exists so the rule is stated in one place and fails by name.

    scripts/check_docs.py [--root DIR]
'''
import argparse
import re
import sys
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']

## the reference package, by either of its names, in prose meant for
## our users (the m8r-differences page is where that discussion lives)
reference = re.compile(r'\b(?:madagascar|m8r)\b', re.IGNORECASE)

EXPECT_MIN = 8          # [chars] the shortest expect that names a line

fails = []


def fail(where, msg):
    fails.append(f'{where}: {msg}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root), metavar='DIR',
                    help='check a sibling tree (ADR 0014); the cli prefix '
                         "stays the core's")
    args = ap.parse_args()
    root = Path(args.root).resolve()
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
        for e in t.get('example', []):
            want = str(e.get('expect', '')).strip()
            if not want:
                fail(where, f'example {e.get("title")!r} has an empty expect')
            elif len(want) < EXPECT_MIN:
                fail(where, f'example {e.get("title")!r} expects {want!r}, '
                            f'shorter than {EXPECT_MIN} characters; expect '
                            f'the whole line the tool prints')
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
    if fails:
        for f in fails:
            print(f'FAIL {f}')
        return 1
    print(f'ok: {n} tools documented: summary, description, usage, inputs, '
          f'examples, every parameter.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
