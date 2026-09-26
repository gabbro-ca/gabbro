#!/usr/bin/env python3
# gbheader: the one file header every source file carries.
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
gbheader: the one file header every source file carries.

A header states, in this order: what the file is for (one line),
who wrote it, where, and when, when it was last changed, the
copyright, the Apache 2.0 notice, and the three machine-checked
lines (the SPDX licence, the SPDX copyright, the Provenance form of
CLEANROOM.md sect. 3). The written and updated months come from git
history, so they are true and stay true: scripts/stamp_headers.py
writes them, the pre-commit hook refreshes them, and ci refuses a
stale one. scripts/codegen.py renders the same header onto the
files it generates, through this module, so the two cannot differ.

The attribution is the maintainer's ruling of 2026-09-04 (name and
group on every file, the copyright holder unchanged until counsel
has ruled on ownership).
'''
import datetime
import re
import subprocess
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

import tomllib

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    _PROJECT = tomllib.load(_fp)['project']['name']

AUTHOR    = 'Aaron Girard'
INSTITUTE = 'Center for Wave Phenomena, Colorado School of Mines'
HOLDER    = f'The {_PROJECT} authors'
LICENSE   = 'Apache-2.0'

NOTICE = '''Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.'''

## the comment marker per file kind; c gets a block comment.
STYLES = {'.c': 'c', '.h': 'c', '.py': '#', '.sh': '#', '.toml': '#',
          'Makefile': '##', 'CMakeLists.txt': '##', '.mk': '##',
          '.cmake': '##', '.bash': '#'}


def style_of(path):
    p = Path(path)
    if p.name in STYLES:
        return STYLES[p.name]
    return STYLES.get(p.suffix)


## the tree whose git history dates the headers: this one, or a
## sibling checked with --root (ADR 0014), whose files date from its
## own history and whose paths are relative to it.
tree_root = repo_root


def set_root(root):
    global tree_root
    tree_root = Path(root).resolve()


def _git(*args):
    p = subprocess.run(['git', *args], cwd=tree_root, capture_output=True,
                       text=True)
    return p.stdout if p.returncode == 0 else ''


def months(path, now=None):
    '''(written, updated) as "Month Year", from git: the first and the
    last commit touching the file, following renames. a file that
    differs from HEAD in the working tree, or is not in git at all,
    is being changed now, so its updated month is this month; a new
    file's written month is too.'''
    now = now or datetime.date.today().strftime('%B %Y')
    rel = str(Path(path).resolve().relative_to(tree_root))
    ## every file opens with the same twenty-line header, so at git's
    ## default 50% a small new file reads as a copy of some older one
    ## and inherits its month; at 90% only a rename with light edits
    ## qualifies, which is the case --follow is here for.
    log = _git('log', '--follow', '-M90%', '--format=%ad',
               '--date=format:%B %Y', '--', rel).split()
    log = [' '.join(log[i:i + 2]) for i in range(0, len(log), 2)]
    if not log:
        return now, now
    written = log[-1]
    dirty   = _git('status', '--porcelain', '--', rel).strip() != ''
    updated = now if dirty else log[0]
    return written, updated


def body_lines(purpose, written, updated, provenance, extra=()):
    '''the header's lines, without comment markers.'''
    out = [purpose, '']
    out.append(f'Written by {AUTHOR}, {INSTITUTE.split(", ")[0]},')
    out.append(f'{INSTITUTE.split(", ", 1)[1]}, {written}.')
    if updated != written:
        out.append(f'Updated {updated}.')
    out += ['', f'Copyright {written.split()[-1]} {HOLDER}', '']
    out += NOTICE.splitlines()
    out += ['', f'SPDX-License-Identifier: {LICENSE}',
            f'SPDX-FileCopyrightText: {written.split()[-1]} {HOLDER}',
            f'Provenance: {provenance}']
    out += list(extra)
    return out


def render(lines, style):
    if style == 'c':
        body = ['/* ' + lines[0]] + [(' * ' + l).rstrip() for l in lines[1:]]
        return '\n'.join(body) + '\n */\n'
    mark = style
    return '\n'.join((f'{mark} {l}').rstrip() for l in lines) + '\n'


def header(path, purpose, provenance='original work.', extra=(), style=None,
           now=None):
    '''the complete header text for path.'''
    written, updated = months(path, now)
    return render(body_lines(purpose, written, updated, provenance, extra),
                  style or style_of(path))


## ---- reading a header back -------------------------------------------

HEADER_RE = {
    'c':  re.compile(r'\A(?P<shebang>)(?P<head>/\*.*?\*/\n)', re.S),
    '#':  re.compile(r'\A(?P<shebang>#![^\n]*\n)?(?P<head>(?:#(?: [^\n]*)?\n)+)'),
    '##': re.compile(r'\A(?P<shebang>#![^\n]*\n)?(?P<head>(?:##(?: [^\n]*)?\n)+)'),
}


def split(text, style):
    '''(shebang, header, rest): the leading comment block a file
    carries, whatever its shape, so it can be replaced whole.'''
    m = HEADER_RE[style].match(text)
    if not m:
        return '', '', text
    return m.group('shebang') or '', m.group('head'), text[m.end():]


def strip_markers(head, style):
    lines = []
    for raw in head.splitlines():
        if style == 'c':
            l = re.sub(r'^/\*\s?|^\s\*/\s*$|^\s\*\s?', '', raw)
            if raw.strip() == '*/':
                continue
        else:
            l = re.sub(rf'^{re.escape(style)}\s?', '', raw)
        lines.append(l.rstrip())
    return lines


def fields(head, style):
    '''what a header says: purpose (its first line, when the header is
    already in this form), provenance, and any lines after it such as
    a Decision: pointer. an old three-line header has no purpose.'''
    lines = strip_markers(head, style)
    prov  = next((l.split(':', 1)[1].strip() for l in lines
                  if l.startswith('Provenance:')), None)
    extra  = []
    banner = []
    seen   = False
    newform = 'Written by' in ' '.join(lines)
    for l in lines:
        if seen and l.strip() and not l.startswith(('generated by', 'do not edit')):
            ## a Decision: pointer and its indented continuation stay in
            ## the header; anything else after the SPDX block in an old
            ## header is the file's own banner and goes back to the body
            if re.match(r'^[A-Z][a-z]+:', l) or (extra and l.startswith(' ')):
                extra.append(l)
            else:
                banner.append(l)
        elif seen and not l.strip() and banner:
            banner.append('')
        if l.startswith('Provenance:'):
            seen = True
    while banner and not banner[-1].strip():
        banner.pop()
    purpose = None
    if lines and newform and lines[0].strip():
        purpose = lines[0].strip()
    return purpose, prov, extra, banner
