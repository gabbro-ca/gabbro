#!/usr/bin/env python3
# stamp_headers: every source file carries the uniform header, with its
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
stamp_headers: every source file carries the uniform header, with its
written and updated months true to git.

The header is scripts/gbheader.py's; this script puts it on files
and checks it. A file's purpose line is read from its existing
header, or, for a file that has never had one, from the first line
of its docstring (a python file) or else of its banner comment; a
file with neither is reported and must be given one by hand. The Provenance line and any Decision
lines after it are kept as they are.

    scripts/stamp_headers.py              stamp every source file
    scripts/stamp_headers.py --check      fail if any header is missing
                                          or stale (ci)
    scripts/stamp_headers.py --staged     stamp the files staged for
                                          commit and re-stage them
                                          (the pre-commit hook)
    scripts/stamp_headers.py FILE ...     stamp just these
    scripts/stamp_headers.py --root DIR --check   a sibling tree (ADR 0014)
    scripts/stamp_headers.py --author NAME ...    name NAME on new headers
    scripts/stamp_headers.py --root DIR --institution TEXT --holder NAME
                             --license SPDX       a tree of someone
                                          else's: its headers state
                                          these, not the project's
                                          (issue #308); pass them on
                                          every run, --check too
    scripts/stamp_headers.py --self-test  the stamper on a throwaway repo

A header already on a file keeps its author; a new one names --author,
else GIT_AUTHOR_NAME, else git's user.name. A shebang stays line 1; a purpose taken from a
banner comment leaves the banner, so it is not said twice, while a
python file's banner above its docstring stays as written unless it
is the docstring's first sentence; and a
header is its own block, a blank line between it and what follows
unless that is a python docstring or C.

Generated files (src/cli/tools.c and the rest codegen writes) get
their header from codegen through the same module and are skipped
here.
'''
import argparse
import datetime
import os
import re
import shutil
import subprocess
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
    return GENERATED | {f'python/{pkg}/tools/__init__.py',
                        f'python/{pkg}/fileparams.py'}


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


DOCSTRING = ("'''", '"""')


def drop_sentence(body, sentence):
    '''the body without the first sentence of its leading comment,
    which a derived purpose line now carries, so the header does not
    repeat the banner below it; the banner's other lines stay as they
    are, and a banner that was that one sentence goes.'''
    words = sentence.split()
    lines = body.split('\n')
    k = 0
    while k < len(lines) and not lines[k].strip():
        k += 1
    while words and k < len(lines):
        m = re.match(r'^(##|#)\s?(.*)$', lines[k])
        if not m:
            break
        toks = m.group(2).split()
        n = 0
        while n < len(toks) and words and toks[n] == words[0]:
            n += 1
            words.pop(0)
        if n == len(toks):
            del lines[k]
            continue
        lines[k] = m.group(1) + ' ' + ' '.join(toks[n:])
        break
    return '\n'.join(lines).lstrip('\n')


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
    fresh = not head
    purpose, prov, extra, banner = (H.fields(head, style) if head
                                    else (None, None, [], []))
    body = rest if head else text[len(shebang):]
    if banner:
        ## the description an old header carried after its SPDX lines
        ## returns to the body as the file's banner comment.
        body = H.render(banner, style) + body
    if purpose is None:
        purpose = derive_purpose(path, body, style)
        ## a purpose taken from the banner leaves it, so the header
        ## does not say it twice (a docstring keeps its first line). a
        ## python file's purpose is its docstring's, and the banner
        ## above that docstring is left as written unless it opens
        ## with that same sentence (issue 311).
        if (purpose is not None and style in ('#', '##')
                and Path(path).name != 'tool.toml'
                and not body.lstrip('\n').startswith(DOCSTRING)
                and first_sentence(leading_comment(body, style)) == purpose):
            body = drop_sentence(body, purpose)
    if purpose is None:
        return 'no purpose line: add a first comment line saying what the file is for'
    if style != 'c' and body.startswith(style):
        ## a blank line keeps the header a block of its own, so the
        ## banner below it is never read back as part of it.
        body = '\n' + body
    elif (fresh and style != 'c' and body.strip()
          and not body.startswith(('\n',) + DOCSTRING)):
        ## and sets it apart from code, a tool.toml's name = among it;
        ## a python docstring follows its header directly.
        body = '\n' + body
    if check and (not head or 'Written by' not in head):
        return 'missing'
    want = H.header(path, purpose, prov or 'original work.', extra, style, now)
    if head == want:
        return None
    if check:
        return 'missing' if not head or 'Written by' not in head else 'stale'
    path.write_text(shebang + want + body)
    return 'stamped'


SELF_TEST_FILES = {
    'scripts/new.py':      '#!/usr/bin/env python3\n"""\nnew: a new script.\n"""\nimport sys\n',
    'scripts/banner.sh':   '#!/bin/sh\n## banner: builds a thing. it needs\n## make and nothing else.\n\nset -eu\n',
    'scripts/one.sh':      '## one: a one-sentence banner.\n\nset -eu\n',
    'tools/foo/tool.toml': 'name    = "foo"\nsummary = "Do foo."\n',
    'scripts/theirs.py':   '"""\ntheirs: someone else\'s script.\n"""\n',
    'scripts/whiten.py':   ("# the whiten tool: each trace's spectrum flattened, its phase kept.\n"
                            "'''\nthe whiten tool, as a function and as a command line.\n'''\nimport sys\n"),
    'scripts/twice.py':    "# twice: said twice.\n'''\ntwice: said twice.\n'''\nimport sys\n",
}


def self_test():
    '''the stamper on a throwaway repository: a new file names git's
    user.name, or --author, and a restamp keeps it; a shebang stays
    line 1 over a docstring and over a banner of the other marker; a
    banner's first sentence is not repeated below the header it went
    into; a tool.toml gets a blank line before name =; and the result
    passes --check. then a file of a tree of someone else's (issue
    #308): with no institution and a holder and a license of its own
    the header goes from the author to the month, fields() reads it, a
    restamp keeps it and its author, and --root with the three flags
    passes --check on it, where --root alone, which expects the
    project's values, calls it stale.'''
    work = Path(tempfile.mkdtemp(prefix='gb-headers-'))
    ## git's own override would outrank the repository's user.name
    was  = os.environ.pop('GIT_AUTHOR_NAME', None)

    def git(*args):
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null',
                        '-c', 'commit.gpgsign=false', *args],
                       cwd=work, check=True, capture_output=True)

    git('init', '-q')
    git('config', 'user.name', 'Pat Newcomer')
    git('config', 'user.email', 'pat@example.org')
    H.set_root(work)
    for rel, text in SELF_TEST_FILES.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text)
        if rel != 'scripts/theirs.py':
            stamp(work / rel)
    H.set_author('Robin Override')
    stamp(work / 'scripts/theirs.py')
    H.set_author(None)
    git('add', '-A')
    git('commit', '-q', '-m', 'stamped')
    stamp(work / 'scripts/theirs.py')
    got  = {rel: (work / rel).read_text() for rel in SELF_TEST_FILES}
    new  = got['scripts/new.py']
    sh   = got['scripts/banner.sh']
    one  = got['scripts/one.sh']
    toml = got['tools/foo/tool.toml']
    cases = [
        ("a new file names git's user.name",
         '# Written by Pat Newcomer, ' in new),
        ('--author names its author, and a restamp keeps it',
         '# Written by Robin Override, ' in got['scripts/theirs.py']),
        ('a shebang over a docstring stays line 1',
         new.startswith('#!/usr/bin/env python3\n# new: a new script.\n')
         and '# Provenance: original work.\n"""\nnew: a new script.' in new),
        ("a shebang over a banner stays line 1, the banner's the purpose",
         sh.startswith('#!/bin/sh\n# banner: builds a thing.\n')),
        ('the banner is not repeated below the header',
         sh.count('builds a thing') == 1
         and ('# Provenance: original work.\n\n## it needs\n'
              '## make and nothing else.\n\nset -eu\n') in sh),
        ('a one-sentence banner goes into the header whole',
         one.count('a one-sentence banner') == 1
         and '# Provenance: original work.\n\nset -eu\n' in one),
        ('a python banner sharing its opening words with the docstring stays whole',
         got['scripts/whiten.py'].startswith(
             '# the whiten tool, as a function and as a command line.\n')
         and ("# Provenance: original work.\n\n# the whiten tool: each trace's "
              "spectrum flattened, its phase kept.\n'''\n") in got['scripts/whiten.py']),
        ("a python banner that is the docstring's sentence goes",
         got['scripts/twice.py'].count('twice: said twice.') == 2
         and "# Provenance: original work.\n'''\ntwice: said twice.\n" in got['scripts/twice.py']),
        ('a tool.toml has a blank line before name =',
         '# Provenance: original work.\n\nname    = "foo"\n' in toml),
        ('the stamped files pass --check',
         all(stamp(work / rel, check=True) is None
             for rel in SELF_TEST_FILES)),
    ]
    ## a tree of someone else's: no institution, its own holder and
    ## license, by set_owner and then by the flags that reach it
    now  = datetime.date.today().strftime('%B %Y')
    year = now.split()[-1]
    path = work / 'scripts/own.sh'
    path.write_text('## own: of a tree of its own.\n\nset -eu\n')
    H.set_owner('', 'Pat Newcomer', 'MIT')
    stamp(path)
    own  = path.read_text()
    _, head, _ = H.split(own, '#')
    H.set_author('Robin Override')
    again = stamp(path)
    H.set_author(None)
    H.set_owner()

    def cli(*flags):
        p = subprocess.run([sys.executable, '-B', __file__, '--root', str(work),
                            *flags, '--check', str(path)],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    cases += [
        ('a header with no institution goes from the author to the month, '
         'the holder and the license its own',
         own.startswith('# own: of a tree of its own.\n#\n'
                        f'# Written by Pat Newcomer, {now}.\n#\n'
                        f'# Copyright {year} Pat Newcomer\n#\n'
                        ## REUSE-IgnoreStart: a header under test, not this file's own
                        '# SPDX-License-Identifier: MIT\n'
                        f'# SPDX-FileCopyrightText: {year} Pat Newcomer\n'
                        ## REUSE-IgnoreEnd
                        '# Provenance: original work.\n\nset -eu\n')),
        ('fields() reads it: the purpose and the provenance',
         H.fields(head, '#')[:2] == ('own: of a tree of its own.',
                                     'original work.')),
        ('a restamp leaves it as it is, its author kept', again is None),
        ('--root with --institution, --holder and --license passes --check '
         'on it',
         cli('--institution', '', '--holder', 'Pat Newcomer',
             '--license', 'MIT')[0] == 0),
        ("--root alone expects the project's values, and calls it stale",
         (lambda rc, out: rc == 1 and 'scripts/own.sh: stale' in out)(*cli())),
    ]
    ## an author with an institution of their own (AFFILIATIONS) names
    ## it in the checkout, and a restamp keeps it and the author
    H.AFFILIATIONS['Kim Elsewhere'] = 'Example Lab'
    H.set_author('Kim Elsewhere')
    path = work / 'scripts/aff.sh'
    path.write_text('## aff: by an author from elsewhere.\n\nset -eu\n')
    stamp(path)
    H.set_author(None)
    aff  = path.read_text()
    cases += [
        ("an author's own institution replaces the project's",
         f'# Written by Kim Elsewhere, Example Lab,\n# {now}.\n' in aff),
        ('a restamp leaves it as it is', stamp(path, check=True) is None),
    ]
    del H.AFFILIATIONS['Kim Elsewhere']
    os.environ['GIT_AUTHOR_NAME'] = 'Sam Envname'
    (work / 'scripts/env.sh').write_text('## env: named by git.\n\nset -eu\n')
    stamp(work / 'scripts/env.sh')
    cases.append(("GIT_AUTHOR_NAME outranks user.name, as git has it",
                  '# Written by Sam Envname, ' in (work / 'scripts/env.sh').read_text()))
    os.environ.pop('GIT_AUTHOR_NAME')
    if was is not None:
        os.environ['GIT_AUTHOR_NAME'] = was
    for name, ok in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
    H.set_root(H.repo_root)
    shutil.rmtree(work, ignore_errors=True)
    return 0 if all(ok for _, ok in cases) else 1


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
    ap.add_argument('--author', default=None, metavar='NAME',
                    help='the author a new header names; unset, git '
                         'config user.name. a header already on a file '
                         'keeps its own')
    H.add_owner_flags(ap)
    ap.add_argument('--self-test', action='store_true',
                    help='stamp a throwaway repository and hold the '
                         'result to what this script promises')
    args = ap.parse_args()
    if args.author:
        H.set_author(args.author)
    if args.self_test:
        return self_test()
    H.use_owner_flags(ap, args)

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
