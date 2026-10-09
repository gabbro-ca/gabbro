#!/usr/bin/env python3
# check_provenance: every source file must carry an SPDX licence line, an
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated October 2026.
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
check_provenance: every source file must carry an SPDX licence line, an
SPDX copyright line, and a Provenance line in one of exactly three
forms.

see PLAN.md sect. 7.4 gate 2 and CLEANROOM.md sect. 3.

documentation (markdown, plus the root prose files) is covered by
LICENSE-docs and is exempt, as are vendored files under third_party/,
which keep their upstream headers byte-for-byte and are accounted for
in their own MANIFEST.toml.
'''
import re
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## extensions that count as source and therefore need a header.
source_ext = {'.c', '.h', '.cc', '.cpp', '.hpp', '.cu', '.py', '.sh'}

## build files are source too, but carry banner comments rather than
## spdx headers; they are checked for the licence line only.
build_names = {'CMakeLists.txt', 'Makefile'}

skip_dirs = {'.git', '.claude', '.hypothesis', '.venv', 'venv', '__pycache__',
             'node_modules', 'build', 'dist', 'third_party'}

## a build directory can sit anywhere; catch the conventional spellings.
skip_dir_prefixes = ('build', 'cmake-build')

## REUSE-IgnoreStart
license_re   = re.compile(r'SPDX-License-Identifier:\s*(\S+)')
copyright_re = re.compile(r'SPDX-FileCopyrightText:\s*\S+')
## REUSE-IgnoreEnd
## a header line: the comment marker of the file's style, then the
## field. anchored so a Provenance: inside a string literal in the
## body (a test fixture, say) is text, not a claim.
prov_re      = re.compile(r'^[ \t]*(?:#+|//|/\*|\*)[ \t]*Provenance:[ \t]*(.+?)[ \t]*$',
                          re.MULTILINE)

## the three permitted forms, verbatim from CLEANROOM.md sect. 3.
prov_forms = [
    re.compile(r'^original work\.$'),
    re.compile(r'^derived from .+, .+, see third_party/[^/]+/MANIFEST\.toml$'),
    re.compile(r'^implements .+, see docs/specs/[^/]+\.md$'),
]

allowed_licenses = {'Apache-2.0'}

def is_skipped(rel: Path) -> bool:
    for part in rel.parts[:-1]:
        if part in skip_dirs or part.startswith(skip_dir_prefixes):
            return True
    return False

def head(path: Path, nlines: int = 40) -> str:
    '''the header must be at the top; do not scan a whole file for a
    line that happens to look like one.'''
    try:
        with open(path, errors='ignore') as f:
            return ''.join(f.readline() for _ in range(nlines))
    except OSError:
        return ''

def check_file(path: Path, rel: str, problems: list) -> None:
    text    = head(path)
    is_build = path.name in build_names

    m = license_re.search(text)
    if m is None:
        problems.append(f'{rel}: no SPDX-License-Identifier in the first 40 lines')
    elif m.group(1) not in allowed_licenses:
        problems.append(f'{rel}: SPDX licence is {m.group(1)}, expected one of '
                        f'{sorted(allowed_licenses)}')

    if copyright_re.search(text) is None:
        problems.append(f'{rel}: no SPDX-FileCopyrightText in the first 40 lines')

    if is_build:
        return

    ## every Provenance line in the head is held to the forms, and there
    ## is exactly one: a second line saying something else would be a
    ## claim the first one hides.
    claims = [m.group(1) for m in prov_re.finditer(text)]
    if not claims:
        problems.append(f'{rel}: no Provenance line in the first 40 lines')
        return
    if len(claims) > 1:
        problems.append(f'{rel}: {len(claims)} Provenance lines in the first '
                        f'40 lines; a file states its provenance once')
    for claim in claims:
        if not any(form.match(claim) for form in prov_forms):
            problems.append(f'{rel}: Provenance "{claim}" matches none of the '
                            f'three permitted forms (CLEANROOM.md sect. 3)')

def main() -> int:
    ## --root: check a sibling tree with this same gate (ADR 0014:
    ## the core is the tooling's single home, and a script that
    ## assumed the core's paths grows an argument instead of a fork).
    root = repo_root
    argv = sys.argv[1:]
    if argv and argv[0] == '--root':
        if len(argv) < 2:
            print('usage: check_provenance.py [--root DIR]',
                  file=sys.stderr)
            return 2
        root = Path(argv[1]).resolve()

    problems = []
    checked  = 0

    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if is_skipped(rel):
            continue
        if path.suffix not in source_ext and path.name not in build_names:
            continue
        checked += 1
        check_file(path, rel.as_posix(), problems)

    if problems:
        print('provenance header problems:', file=sys.stderr)
        for p in problems:
            print('  ' + p, file=sys.stderr)
        print('', file=sys.stderr)
        print('every source file needs an SPDX licence line, an SPDX copyright',
              file=sys.stderr)
        print('line, and a Provenance line in one of the three forms in',
              file=sys.stderr)
        print('CLEANROOM.md sect. 3.', file=sys.stderr)
        return 1

    print(f'ok: {checked} source files carry a valid SPDX and Provenance header.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
