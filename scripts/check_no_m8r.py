#!/usr/bin/env python3
# check_no_m8r: greps the tree for madagascar identifier patterns and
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
check_no_m8r: greps the tree for madagascar identifier patterns and
selfdoc-style prose that should not appear in our sources.

not a hard fail on its own; every hit is a review flag that a human
must clear. see PLAN.md sect. 7.4 gate 6 and gate 10.

exempt: PLAN.md, CLEANROOM.md, and anything under docs/ that
legitimately discusses the relationship (adrs, migration guide).
'''
import re
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## identifier patterns and file-name fragments that hint at m8r.
## adjust as we learn what actually causes false positives.
patterns = [
    r'\bsf_[a-zA-Z_]\w*\b',      # sf_getpar, sf_error, etc.
    r'\bsffile\b',
    r'\bsfwindow\b',
    r'\bsfattr\b',
    r'\bsfin\b',
    r'\bsftransp\b',
    r'\blibrsf\b',
    r'\brsf\.proj\b',
    r'\bvplot\b',
    r'\blibvplot\b',
    r'\bsfpen\b',
    r'\bahay\b',
]
regex = re.compile('|'.join(patterns))

## files where these strings are legitimate (discussing what we do NOT do,
## or intentionally invoking m8r binaries as a black box).
allow_files = {
    'PLAN.md',
    'CLEANROOM.md',
    'CONTRIBUTING.md',
    'PROVENANCE.md',
    'README.md',
    'HISTORY.md',
    'scripts/check_no_m8r.py',
    'scripts/rsf_probe.py',
    'scripts/generate_corner_cases.sh',
    'scripts/probe_m8r_formatting.sh',
    'scripts/probe_m8r_tools.py',
    'scripts/parity_in.py',
    'scripts/rsf_reader_prototype.py',
    '.github/workflows/ci.yml',
}
allow_dirs = {'docs', '.git'}
skip_dirs  = {'.git', '.claude', '.venv', 'venv', '__pycache__',
              'node_modules', 'build', 'dist'}

## an out-of-source build tree can be named anything; catch the
## conventional spellings so that generated artefacts and scratch data
## are never scanned.
skip_dir_prefixes = ('build', 'cmake-build')

def is_skipped(path) -> bool:
    for part in path.parts:
        if part in skip_dirs or part.startswith(skip_dir_prefixes):
            return True
    return False

def is_allowed(rel: str) -> bool:
    if rel in allow_files:
        return True
    for d in allow_dirs:
        if rel == d or rel.startswith(d + '/'):
            return True
    return False

def main() -> int:
    ## --root: sweep a sibling tree with this same gate (ADR 0014:
    ## the script grows an argument, never a fork in the sibling).
    root = repo_root
    argv = sys.argv[1:]
    if argv and argv[0] == '--root':
        if len(argv) < 2:
            print('usage: check_no_m8r.py [--root DIR]', file=sys.stderr)
            return 2
        root = Path(argv[1]).resolve()

    hits = []
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if is_skipped(path.relative_to(root)):
            continue
        if is_allowed(rel):
            continue
        try:
            text = path.read_text(errors='ignore')
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            m = regex.search(line)
            if m:
                hits.append(f'{rel}:{i}: [{m.group(0)}] {line.strip()}')

    if hits:
        print('m8r-shaped identifier or filename fragments found:', file=sys.stderr)
        for h in hits:
            print('  ' + h, file=sys.stderr)
        print('', file=sys.stderr)
        print('these are review flags, not necessarily failures. a human must', file=sys.stderr)
        print('confirm each is either intentional (in a docs/adr file discussing', file=sys.stderr)
        print('the relationship) or must be removed.', file=sys.stderr)
        return 1

    print('ok: no m8r-shaped identifiers found in code paths.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
