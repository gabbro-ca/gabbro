#!/usr/bin/env python3
# stamp_headers: every source file carries the uniform header, with its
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
stamp_headers: every source file carries the uniform header, with its
written and updated months true to git.

The header is scripts/gbheader.py's; this script puts it on files
and checks it. A file's purpose line is read from its existing
header, or, for a file that has never had one, from the first line
of its docstring or banner comment; a file with neither is reported
and must be given one by hand. The Provenance line and any Decision
lines after it are kept as they are.

    scripts/stamp_headers.py              stamp every source file
    scripts/stamp_headers.py --check      fail if any header is missing
                                          or stale (ci)
    scripts/stamp_headers.py --staged     stamp the files staged for
                                          commit and re-stage them
                                          (the pre-commit hook)
    scripts/stamp_headers.py FILE ...     stamp just these
    scripts/stamp_headers.py --root DIR --check   a sibling tree (ADR 0014)

Generated files (src/cli/tools.c and the rest codegen writes) get
their header from codegen through the same module and are skipped
here.
'''
import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import gbheader as H

repo_root = H.repo_root

skip_dirs = {'.git', '.claude', '.hypothesis', '.venv', 'venv', '__pycache__',
             'node_modules', 'dist', 'third_party', 'runinfo'}
skip_prefixes = ('build', 'cmake-build')

## codegen renders these itself, through gbheader; stamping them here
## would fight it.
GENERATED = {'src/cli/tools.c', 'src/cli/tools_decl.h', 'src/cli/tools.mk',
             'src/cli/tools.cmake', 'completions/gb.bash'}


def generated_paths():
    ## the project name is the core's, whichever tree is checked
    with open(H.repo_root / 'meta/project.toml', 'rb') as fp:
        pkg = tomllib.load(fp)['project']['name']
    return GENERATED | {f'python/{pkg}/tools/__init__.py'}


def is_skipped(rel):
    return any(part in skip_dirs or part.startswith(skip_prefixes)
               for part in rel.parts[:-1])


def source_files():
    out = []
    for p in sorted(repo_root.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(repo_root)
        if is_skipped(rel):
            continue
        if H.style_of(p) is None:
            continue
        if str(rel) in generated_paths():
            continue
        out.append(p)
    return out


## a full stop that ends one of these ends no sentence.
ABBREVIATIONS = {'sect', 'e.g', 'i.e', 'cf', 'vs', 'fig', 'eq', 'no', 'vol',
                 'pp', 'p', 'et al', 'ch', 'app', 'approx', 'ref', 'rev'}


def first_sentence(text):
    '''the first sentence: up to a full stop followed by whitespace
    (or the end), unless the word it ends is an abbreviation, so
    "PLAN.md sect. 7.5.3" keeps its number.'''
    text = ' '.join(text.split())
    for m in re.finditer(r'\.(?=\s|$)', text):
        word = text[:m.start()].rsplit(None, 1)[-1] if text[:m.start()].strip() else ''
        if word.lower().rstrip('.') in ABBREVIATIONS or \
                word.lower().split('.')[-1] in ABBREVIATIONS and '.' in word:
            continue
        return text[:m.end()].strip()
    return text.strip()


def leading_comment(rest, style):
    '''the text of the comment block a body opens with, joined.'''
    out = []
    for line in rest.lstrip('\n').splitlines():
        m = re.match(r'^(?:##|#)\s?(.*)$', line)
        if not m:
            break
        if not m.group(1).strip():
            if out:
                break
            continue
        out.append(m.group(1).strip())
    return ' '.join(out)


def derive_purpose(path, rest, style):
    '''a purpose for a file that never had a header line: the first
    sentence of a python docstring, of the banner comment, or the
    tool summary for a tool.toml.'''
    p = Path(path)
    if p.name == 'tool.toml':
        with open(p, 'rb') as fp:
            t = tomllib.load(fp)
        return f'the {t["name"]} tool: {t["summary"]}'
    if p.suffix == '.py':
        m = re.search(r"^(?:'''|\"\"\")\s*\n?(.+?)(?:\n\s*\n|'''|\"\"\")", rest, re.M | re.S)
        if m:
            return first_sentence(m.group(1))
    if style in ('#', '##'):
        text = leading_comment(rest, style)
        if text:
            return first_sentence(text)
    if style == 'c' and rest.lstrip().startswith('/*'):
        m = re.match(r'\s*/\*\s*(\S[^\n]*)', rest)
        if m:
            return first_sentence(m.group(1).rstrip('*/ '))
    return None


def stamp(path, check=False, now=None):
    '''returns None when the file is right, 'stale' or 'missing'
    when it is not, and writes the header unless checking.'''
    style = H.style_of(path)
    text  = path.read_text()
    shebang, head, rest = H.split(text, style)
    if head and 'SPDX-License-Identifier' not in head:
        ## a leading comment that is not a header is the file's own
        ## banner; it stays, below the header, and names the purpose.
        rest, head = head + rest, ''
    purpose, prov, extra, banner = (H.fields(head, style) if head
                                    else (None, None, [], []))
    body = rest if head else text[len(shebang):]
    if banner:
        ## the description an old header carried after its SPDX lines
        ## returns to the body as the file's banner comment.
        body = H.render(banner, style) + body
    if style != 'c' and body.startswith(style):
        ## a blank line keeps the header a block of its own, so the
        ## banner below it is never read back as part of it.
        body = '\n' + body
    if purpose is None:
        purpose = derive_purpose(path, body, style)
    if purpose is None:
        return 'no purpose line: add a first comment line saying what the file is for'
    want = H.header(path, purpose, prov or 'original work.', extra, style, now)
    if head == want:
        return None
    if check:
        return 'missing' if not head or 'Written by' not in head else 'stale'
    path.write_text(shebang + want + body)
    return 'stamped'


def staged_files():
    p = subprocess.run(['git', 'diff', '--cached', '--name-only',
                        '--diff-filter=ACMR'], cwd=repo_root,
                       capture_output=True, text=True, check=True)
    return [repo_root / f for f in p.stdout.split()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('files', nargs='*')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--staged', action='store_true')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='stamp or check a sibling tree (ADR 0014): its '
                         'files, its git history, the same header')
    args = ap.parse_args()

    if args.root:
        global repo_root
        repo_root = Path(args.root).resolve()
        H.set_root(repo_root)

    if args.staged:
        ## the same exclusions as a full run: a vendored file under
        ## third_party/ is kept byte for byte, and stamping it at
        ## commit time is exactly the edit the policy forbids.
        files = [f for f in staged_files()
                 if H.style_of(f) and str(f.relative_to(repo_root)) not in generated_paths()
                 and f.exists() and not is_skipped(f.relative_to(repo_root))]
    elif args.files:
        files = [Path(f).resolve() for f in args.files]
    else:
        files = source_files()

    bad = []
    changed = []
    for f in files:
        r = stamp(f, check=args.check)
        if r is None:
            continue
        if r == 'stamped':
            changed.append(f)
        else:
            bad.append((f.relative_to(repo_root), r))
    if args.staged and changed:
        subprocess.run(['git', 'add', '--'] + [str(f) for f in changed],
                       cwd=repo_root, check=True)
    for f, r in bad:
        print(f'FAIL {f}: {r}')
    if bad:
        print('run scripts/stamp_headers.py and commit the result',
              file=sys.stderr)
        return 1
    if args.check:
        print(f'ok: {len(files)} source files carry the uniform header, '
              f'months true to git.')
    else:
        print(f'stamped {len(changed)} of {len(files)} files')
    return 0


if __name__ == '__main__':
    sys.exit(main())
