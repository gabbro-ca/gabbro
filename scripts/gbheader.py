#!/usr/bin/env python3
# gbheader: the one file header every source file carries.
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
gbheader: the one file header every source file carries.

A header states, in this order: what the file is for (one line),
who wrote it, where, and when, when it was last changed, the
copyright, and the three machine-checked lines (the SPDX licence,
the SPDX copyright, the Provenance form of CLEANROOM.md sect. 3).
The eleven-line Apache notice the headers carried until 2026-10-12
said what the SPDX line says, and the maintainer dropped it on the
2026-10-10 review's L22 (CONTRIBUTING.md sect. 4); fields() still
reads a header that has it. The written and updated months come from git
history, so they are true and stay true: scripts/stamp_headers.py
writes them, the pre-commit hook refreshes them, and ci refuses a
stale one. scripts/codegen.py renders the same header onto the
files it generates, through this module, so the two cannot differ.

The attribution is the maintainer's ruling of 2026-09-04 (name and
group on every file, the copyright holder unchanged until counsel
has ruled on ownership). The name is whoever wrote the file: the one
its header already gives, else the --author a caller passes, else
git's user.name, never a literal, so a new contributor's file
carries their own.
'''
import datetime
import os
import re
import subprocess
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    _PROJECT = tomllib.load(_fp)['project']['name']

INSTITUTE = 'Center for Wave Phenomena, Colorado School of Mines'
HOLDER    = f'The {_PROJECT} authors'
LICENSE   = 'Apache-2.0'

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
## own history and whose paths are relative to it. a caller that
## finds that history cut (shallow) can have each header keep the
## months it states instead (keep_months).
tree_root = repo_root
_kept     = False


def set_root(root):
    global tree_root, _kept
    tree_root = Path(root).resolve()
    _kept     = False


def _git(*args):
    p = subprocess.run(['git', *args], cwd=tree_root, capture_output=True,
                       text=True)
    return p.stdout if p.returncode == 0 else ''


def shallow():
    '''whether tree_root is a shallow git checkout (git clone --depth,
    or actions/checkout at its default depth of 1): its history is
    cut, so git log there cannot give a file's first commit.'''
    return ((tree_root / '.git').exists()
            and _git('rev-parse', '--is-shallow-repository').strip() == 'true')


def keep_months():
    '''from here on, a header keeps the months it states, as in a tree
    with no history, except that a file being changed now is updated
    this month: for a tree_root whose history is cut (shallow).
    set_root undoes it.'''
    global _kept
    _kept = True


## files a caller is about to rewrite: codegen marks a generated file
## whose content it will change, so its updated month is this month
## before the write, as git status will say after it. without the
## mark a clean file was dated from its last commit, written, and
## then found stale by the check that followed, because by then it
## was dirty (the 2026-10-10 review, D1).
_changing = set()


def mark_changed(path):
    _changing.add(Path(path).resolve())


def _dirty(path, rel):
    '''whether path is being changed now: marked by a caller
    (mark_changed), differing from HEAD in the working tree, or not in
    git at all.'''
    return (Path(path).resolve() in _changing
            or _git('status', '--porcelain', '--', rel).strip() != '')


def stated_months(path):
    '''the months a file's own header states.

    Args:
        path : the file whose header is read

    Returns:
        (written, updated) as "Month Year", or None when the file has
        no header that states them
    '''
    p     = Path(path)
    style = style_of(p)
    if style is None or not p.is_file():
        return None
    _, head, _ = split(p.read_text(), style)
    text  = '\n'.join(strip_markers(head, style))
    where = re.escape(INSTITUTE.split(', ', 1)[1])
    w     = re.search(rf'^{where}, (\w+ \d{{4}})\.$', text, re.M)
    u     = re.search(r'^Updated (\w+ \d{4})\.$', text, re.M)
    if w is None:
        return None
    return w.group(1), (u.group(1) if u else w.group(1))


def months(path, now=None):
    '''(written, updated) as "Month Year", from git: the first and the
    last commit touching the file, following renames. a file that
    differs from HEAD in the working tree, or is not in git at all,
    or that a caller has marked as about to change (mark_changed),
    is being changed now, so its updated month is this month; a new
    file's written month is too. a tree that is no checkout at all, a
    source tarball, has no history, and a header there keeps the
    months it states. so does a header in a shallow checkout whose
    caller has asked for it (keep_months), its history cut, except
    that a file being changed there is updated this month.'''
    now = now or datetime.date.today().strftime('%B %Y')
    if not (tree_root / '.git').exists():
        return stated_months(path) or (now, now)
    rel = str(Path(path).resolve().relative_to(tree_root))
    if _kept:
        stated = stated_months(path)
        if stated is None:
            return now, now
        return stated[0], (now if _dirty(path, rel) else stated[1])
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
    updated = now if _dirty(path, rel) else log[0]
    return written, updated


## the author a new header names, when a caller says (--author);
## otherwise git's own choice for a commit's author: GIT_AUTHOR_NAME,
## then user.name in the tree being stamped.
_author = None


def set_author(name):
    global _author
    _author = name


def current_author():
    '''the author of a file being written now: the override, else
    GIT_AUTHOR_NAME, else git config user.name, else a refusal naming
    both.'''
    if _author:
        return _author
    name = os.environ.get('GIT_AUTHOR_NAME', '').strip() or \
        _git('config', 'user.name').strip()
    if not name:
        raise SystemExit('gbheader: no author for a new header: set git '
                         'config user.name, or pass --author')
    return name


def author_in(head, style):
    '''the name an existing header gives as its author, or None.'''
    text = ' '.join(strip_markers(head, style))
    m = re.search(r'Written by (.+?), ' + re.escape(INSTITUTE.split(', ')[0])
                  + ',', text)
    return m.group(1) if m else None


def author_for(path, style=None):
    '''who a header for path names: the author the file's own header
    already gives, so a restamp or a regenerated file keeps it, else
    the author of a file being written now.'''
    p = Path(path)
    style = style or style_of(p)
    if style and p.is_file():
        _, head, _ = split(p.read_text(), style)
        name = author_in(head, style) if head else None
        if name:
            return name
    return current_author()


def body_lines(purpose, written, updated, provenance, extra=(),
               author=None):
    '''the header's lines, without comment markers.'''
    out = [purpose, '']
    out.append(f'Written by {author}, {INSTITUTE.split(", ")[0]},')
    out.append(f'{INSTITUTE.split(", ", 1)[1]}, {written}.')
    if updated != written:
        out.append(f'Updated {updated}.')
    out += ['', f'Copyright {written.split()[-1]} {HOLDER}']
    ## REUSE-IgnoreStart
    out += ['', f'SPDX-License-Identifier: {LICENSE}',
            f'SPDX-FileCopyrightText: {written.split()[-1]} {HOLDER}',
            f'Provenance: {provenance}']
    ## REUSE-IgnoreEnd
    out += list(extra)
    return out


def render(lines, style):
    if style == 'c':
        body = ['/* ' + lines[0]] + [(' * ' + l).rstrip() for l in lines[1:]]
        return '\n'.join(body) + '\n */\n'
    mark = style
    return '\n'.join((f'{mark} {l}').rstrip() for l in lines) + '\n'


def header(path, purpose, provenance='original work.', extra=(), style=None,
           now=None, author=None):
    '''the complete header text for path.'''
    written, updated = months(path, now)
    style = style or style_of(path)
    return render(body_lines(purpose, written, updated, provenance, extra,
                             author or author_for(path, style)), style)


## ---- reading a header back -------------------------------------------

HEADER_RE = {
    'c':  re.compile(r'\A(?P<shebang>)(?P<head>/\*.*?\*/\n)', re.S),
    '#':  re.compile(r'\A(?P<shebang>#![^\n]*\n)?(?P<head>(?:#(?: [^\n]*)?\n)+)'),
    '##': re.compile(r'\A(?P<shebang>#![^\n]*\n)?(?P<head>(?:##(?: [^\n]*)?\n)+)'),
}


def split(text, style):
    '''(shebang, header, rest): the leading comment block a file
    carries, whatever its shape, so it can be replaced whole. a
    shebang is its own part even with no comment block after it (a
    docstring, a banner of another marker), so it stays line 1.'''
    m = HEADER_RE[style].match(text)
    if m:
        return m.group('shebang') or '', m.group('head'), text[m.end():]
    if style != 'c' and text.startswith('#!'):
        end = text.find('\n') + 1 or len(text)
        return text[:end], '', text[end:]
    return '', '', text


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
