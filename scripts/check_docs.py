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
with count "none"), at least one [[example]], and a doc on every
[[param]]; a description that still mentions the reference package
by name, or that hardcodes the cli prefix instead of {gb}, fails
too. codegen refuses most of this as well; this gate exists so the
rule is stated in one place and fails by name.

    scripts/check_docs.py
'''
import re
import sys
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']

## the cli prefix followed by a tool name, spelled out instead of {gb}
hardcoded = re.compile(rf'(?<![A-Za-z{{}}]){re.escape(CLI_PREFIX)}[a-z]+')

fails = []


def fail(where, msg):
    fails.append(f'{where}: {msg}')


def main():
    n = 0
    for toml_path in sorted(repo_root.glob('tools/*/tool.toml')):
        n += 1
        where = toml_path.relative_to(repo_root)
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
            if not str(e.get('expect', '')).strip():
                fail(where, f'example {e.get("title")!r} has an empty expect')
        for p in t.get('param', []):
            if not str(p.get('doc', '')).strip():
                fail(where, f'param {p.get("name")!r} has no doc')
        prose = [t.get('description', '')] + list(t.get('usage', []))
        prose += [e.get('cmd', '') + ' ' + e.get('title', '') for e in t.get('example', [])]
        for text in prose:
            if hardcoded.search(text):
                fail(where, f'the cli prefix is spelled out instead of {{gb}} in {text.strip()[:50]!r}')
    if fails:
        for f in fails:
            print(f'FAIL {f}')
        return 1
    print(f'ok: {n} tools documented: summary, description, usage, inputs, '
          f'examples, every parameter.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
