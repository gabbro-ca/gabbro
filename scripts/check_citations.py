#!/usr/bin/env python3
# check_citations: a tool's header, its tool.toml references and PROVENANCE.md cite the same sources.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_citations: a tool's header, its tool.toml references and
PROVENANCE.md cite the same sources.

A tool states what it cites in three places: the Algorithm: line of
its source headers (main.c, the tool.toml banner, any other source
file in the tool's directory), the references of its tool.toml (what
the manual prints, so what a user cites), and its line in
PROVENANCE.md's per-tool list (what the clean-room record says). The
2026-10-15 review (N9) found the three drifting apart: a header
naming a source the toml did not, a toml the log did not quote, and
no Algorithm: line in the log at all. Per tool, this gate holds:

    1. every dated citation in an Algorithm: line, "Surname (1999)",
       "A and B (1999)", "A, B and C (1999)", "A and others (1999)",
       is a tool.toml reference with that first author and year and
       every surname named, unless the citation is marked as
       unpublished ("unpublished", "a maintainer's program", "the
       maintainers' program"), which is no reference a user can
       cite and is recorded in PROVENANCE.md instead;
    2. an Algorithm: line cites at least one dated source;
    3. PROVENANCE.md has a line "- `tools/<name>/`: ..." for the tool,
       quoting its Provenance: claim and every Algorithm: line its
       headers carry, word for word;
    4. that line's "its tool.toml cites ..." names the toml's
       references by first author and year, no more and no fewer,
       or says "no reference" when the toml has none;
    5. every document or C source a manual names (a name ending in .md,
       .c or .h in a string of the tool.toml, which gb doc and the
       tool's page print) is a file the repository tracks, so a reader
       can follow the pointer.

    scripts/check_citations.py [--root DIR]
    scripts/check_citations.py --self-test   the gate fails each case it should
'''
import argparse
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
from collections import Counter
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

HEAD_LINES = 40         # [lines] a header field past this is body text

SOURCE_EXT = {'.c', '.h', '.cu', '.py', '.sh', '.toml'}

## a header field and its continuation lines: the comment marker of
## the file's style, then the field, then lines indented past the
## marker that carry on its text
FIELD = re.compile(r'^[ \t]*(?:\*|#+|//|/\*)[ \t]*(Algorithm|Provenance):[ \t]*(.*?)[ \t]*$')
CONT  = re.compile(r'^[ \t]*(?:\*|#+|//)[ \t]{4,}(\S.*?)[ \t]*$')

## a surname, with the particles a surname can carry (de Boor)
NAME = r"(?:(?:de|van|von|der|den|du|da|di|del|la|le)\s+)*[A-Z][A-Za-z'\-À-ſ]+"
CITE = re.compile(rf'(?P<auth>{NAME}(?:,\s+{NAME})*'
                  rf'(?:,?\s+and\s+(?:others|{NAME})|\s+et\s+al\.)?)'
                  rf'\s+\((?P<year>\d{{4}})[a-z]?\)')
SPLIT = re.compile(r',\s+|,?\s+and\s+|\s+et\s+al\.')

UNPUBLISHED = re.compile(r"unpublished|a maintainer's program|the maintainers' program")

## a tool.toml reference: its authors, then the year
REF = re.compile(r'^(?P<auth>.*?),\s*(?P<year>\d{4})[a-z]?,')

## a file named in a manual: a path or a bare name ending in .md, .c or .h
DOC_NAME = re.compile(r'(?<![\w./-])([\w./-]*\w\.(?:md|c|h))(?![\w/-])')

BULLET = re.compile(r'^- `tools/(?P<name>[^/`]+)/`: (?P<body>.*)$', re.M)

fails = []


def fail(where, msg):
    fails.append(f'{where}: {msg}')


def squash(text):
    '''whitespace collapsed and a final period dropped, so a header
    wrapped at 72 columns and a log line on one line compare equal.'''
    return re.sub(r'\s+', ' ', text).strip().rstrip('.')


def header_fields(path):
    '''the Algorithm: and Provenance: fields of a file's header, each
    joined across its continuation lines.

    Args:
        path (Path): a source file

    Returns:
        dict: field name to a list of joined texts
    '''
    out   = {'Algorithm': [], 'Provenance': []}
    lines = path.read_text(errors='replace').splitlines()[:HEAD_LINES]
    i = 0
    while i < len(lines):
        m = FIELD.match(lines[i])
        if not m:
            i += 1
            continue
        parts = [m.group(2)]
        i += 1
        while i < len(lines) and not FIELD.match(lines[i]):
            c = CONT.match(lines[i])
            if not c:
                break
            parts.append(c.group(1))
            i += 1
        out[m.group(1)].append(squash(' '.join(parts)))
    return out


def citations(text):
    '''the dated citations in a text.

    Args:
        text (str): an Algorithm: line or a log line

    Returns:
        list: (surnames, others, year, unpublished) per citation, in order
    '''
    found = list(CITE.finditer(text))
    out   = []
    for k, m in enumerate(found):
        names  = [n for n in SPLIT.split(m.group('auth')) if n]
        others = 'others' in names or 'et al.' in m.group('auth')
        names  = [n for n in names if n != 'others']
        end    = found[k + 1].start() if k + 1 < len(found) else len(text)
        tail   = text[m.end():end].split(';')[0]
        out.append((names, others, m.group('year'), bool(UNPUBLISHED.search(tail))))
    return out


def toml_refs(t):
    '''(author part, first surname, year) for each tool.toml reference;
    an entry that does not read "Surname, I., ..., 1999, ..." is None.'''
    out = []
    for r in t.get('references', []):
        m = REF.match(r)
        if not m:
            out.append(None)
            continue
        auth = m.group('auth')
        out.append((auth, auth.split(',')[0].strip(), m.group('year')))
    return out


def in_refs(names, year, refs):
    '''is a header citation one of the toml's references?'''
    for ref in refs:
        if ref is None:
            continue
        auth, first, y = ref
        if y != year or first != names[0]:
            continue
        if all(re.search(rf'(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])', auth) for n in names):
            return True
    return False


def strings(v):
    '''every string a parsed toml value holds, nested or not.'''
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def tracked_files(root):
    '''the files git tracks under root, relative to it; every file on
    disk when root is no git checkout (the self-test's tree).'''
    p = subprocess.run(['git', 'ls-files'], cwd=root, capture_output=True,
                       text=True)
    if p.returncode == 0:
        return set(p.stdout.splitlines())
    return {q.relative_to(root).as_posix() for q in root.rglob('*') if q.is_file()}


def check_tool(root, tool, bullets, tracked=None):
    '''one tool's header, toml and log line against rules 1 to 5.'''
    where = f'tools/{tool.name}'
    with open(tool / 'tool.toml', 'rb') as fp:
        t = tomllib.load(fp)
    if tracked is not None:
        named = sorted({m for s in strings(t) for m in DOC_NAME.findall(s)})
        for name in named:
            if name not in tracked:
                fail(where, f'the manual names {name}, which the repository '
                            f'does not hold; point at a tracked file or say '
                            f'the rule in words')
    refs = toml_refs(t)
    for k, ref in enumerate(refs):
        if ref is None:
            fail(where, f'tool.toml reference {k + 1} does not read '
                        f'"Surname, I., ..., year, title"; the gate cannot match it')
    refs = [r for r in refs if r is not None]

    algos, claim = [], None
    for path in sorted(tool.iterdir()):
        if path.suffix not in SOURCE_EXT or not path.is_file():
            continue
        f = header_fields(path)
        for a in f['Algorithm']:
            if a not in algos:
                algos.append(a)
        if f['Provenance'] and (claim is None or path.name == 'main.c'):
            claim = f['Provenance'][0]

    for a in algos:
        cites = citations(a)
        if not cites:
            fail(where, f'the Algorithm: line {a[:60]!r} cites no dated source; '
                        f'name it as Surname (year), as the toml reference reads')
        for names, others, year, unpub in cites:
            if unpub or in_refs(names, year, refs):
                continue
            who = ', '.join(names) + (' and others' if others else '')
            fail(where, f'the header cites {who} ({year}), which no tool.toml '
                        f'reference carries; add it there, where the manual '
                        f'prints it, or mark it unpublished')

    body = bullets.get(tool.name)
    if body is None:
        fail(where, 'PROVENANCE.md has no "- `tools/' + tool.name + '/`: ..." line')
        return
    flat = squash(body)
    if claim is not None and f'Provenance: {claim}' not in flat:
        fail(where, f'the PROVENANCE.md line does not quote the header\'s '
                    f'"Provenance: {claim}"')
    for a in algos:
        if f'Algorithm: {a}' not in flat:
            fail(where, f'the PROVENANCE.md line does not quote the header\'s '
                        f'Algorithm: line {a[:60]!r} word for word')
    said = flat.split('its tool.toml cites', 1)
    if len(said) < 2:
        fail(where, 'the PROVENANCE.md line does not say what its tool.toml cites')
        return
    said = said[1]
    if not refs:
        if not said.strip().startswith('no reference'):
            fail(where, 'the tool.toml has no references but the PROVENANCE.md '
                        'line names some')
        return
    logged = Counter((c[0][0], c[2]) for c in citations(said))
    wanted = Counter((first, y) for _, first, y in refs)
    if logged != wanted:
        miss  = sorted((wanted - logged).elements())
        extra = sorted((logged - wanted).elements())
        fail(where, 'the PROVENANCE.md line\'s references disagree with the '
                    'tool.toml: ' +
                    '; '.join([f'missing {a} ({y})' for a, y in miss] +
                              [f'not in the toml {a} ({y})' for a, y in extra]))


def check_tree(root):
    '''every tool under root; the failures go to fails, and the count
    of tools checked comes back.'''
    log = root / 'PROVENANCE.md'
    bullets = {}
    if log.is_file():
        for m in BULLET.finditer(log.read_text()):
            bullets[m.group('name')] = m.group('body')
    else:
        fail('PROVENANCE.md', 'absent')
    tracked = tracked_files(root)
    n = 0
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        n += 1
        check_tool(root, toml_path.parent, bullets, tracked)
    return n


TOOL_TOML = '''# the foo tool: Do foo.
#
# Provenance: original work.
# Algorithm:  after Someone and Other (1999), Some Journal 1:1-2.

references = [
    "Someone, A., and Other, B., 1999, A title: Some Journal, 1, 1-2.",
]
'''

MAIN_C = '''/* the foo tool: Do foo.
 *
 * Provenance: original work.
 * Algorithm:  after Someone and Other (1999), Some Journal 1:1-2.
 */
'''

LOG = '''# Provenance log

- `tools/foo/`: its header reads `Provenance: original work` and `Algorithm: after Someone and Other (1999), Some Journal 1:1-2.`; its tool.toml cites Someone and Other (1999).
'''


def self_test():
    '''the tree as written passes, each of eight breaks fails by name,
    and an unpublished source and a document and a C file the tree
    holds pass.

    Returns:
        0 when every case holds, 1 otherwise
    '''
    work = Path(tempfile.mkdtemp(prefix='gb-check-citations-'))
    tool = work / 'tools/foo'
    tool.mkdir(parents=True)

    def run(main_c=MAIN_C, toml=TOOL_TOML, log=LOG):
        (tool / 'main.c').write_text(main_c)
        (tool / 'tool.toml').write_text(toml)
        (work / 'PROVENANCE.md').write_text(log)
        fails.clear()
        check_tree(work)
        return list(fails)

    stray = MAIN_C.replace('1:1-2.\n', '1:1-2;\n *             and Third (2005), Elsewhere.\n')
    unpub = MAIN_C.replace('1:1-2.\n', '1:1-2;\n *             after Third (2005), bar, a maintainer\'s program.\n')
    cases = [
        ('the tree as written passes', run(), None),
        ('a header citation the toml lacks fails, by name',
         run(main_c=stray, log=LOG.replace('1:1-2.`', '1:1-2; and Third (2005), Elsewhere.`')),
         'Third (2005), which no tool.toml'),
        ('an unpublished source needs no toml reference',
         run(main_c=unpub, log=LOG.replace('1:1-2.`', '1:1-2; after Third (2005), bar, a maintainer\'s program.`')),
         None),
        ('an Algorithm: line with no dated source fails',
         run(main_c=MAIN_C.replace('after Someone and Other (1999), Some Journal 1:1-2.', 'the usual way.'),
             log=LOG.replace('after Someone and Other (1999), Some Journal 1:1-2.', 'the usual way.')),
         'cites no dated source'),
        ('a log line without the Algorithm: line fails',
         run(log=LOG.replace(' and `Algorithm: after Someone and Other (1999), Some Journal 1:1-2.`', '')),
         'word for word'),
        ('a log line naming a reference the toml lacks fails',
         run(log=LOG.replace('cites Someone and Other (1999).', 'cites Someone and Other (1999); Third (2005).')),
         'not in the toml Third (2005)'),
        ('a tool with no log line fails',
         run(log='# Provenance log\n'), 'has no'),
        ('a manual naming a document the tree does not hold fails, by name',
         run(toml=TOOL_TOML + 'description = "the rule (METHODS.md sect. 5)"\n'),
         'names METHODS.md'),
        ('a manual naming a document the tree holds passes',
         run(toml=TOOL_TOML + 'description = "the rule (PROVENANCE.md)"\n'),
         None),
        ('a manual naming a C file the tree does not hold fails, by name',
         run(toml=TOOL_TOML + 'description = "ported from the maintainer\'s Mfoo_disp.c"\n'),
         'names Mfoo_disp.c'),
        ('a manual naming a C file the tree holds passes',
         run(toml=TOOL_TOML + 'description = "as tools/foo/main.c writes it"\n'),
         None),
        ('a toml reference out of form fails',
         run(toml=TOOL_TOML.replace('"Someone, A., and Other, B., 1999,', '"Someone and Other (1999)')),
         'does not read'),
    ]
    shutil.rmtree(work, ignore_errors=True)
    fails.clear()
    ok_all = True
    for name, got, want in cases:
        ok = (not got) if want is None else any(want in g for g in got)
        ok_all &= ok
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            print('\n'.join(got) or '  (nothing failed)', file=sys.stderr)
    return 0 if ok_all else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root), metavar='DIR',
                    help='check a sibling tree (ADR 0014)')
    ap.add_argument('--self-test', action='store_true',
                    help='the gate fails each case it should and passes the rest')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    n = check_tree(Path(args.root).resolve())
    if fails:
        for f in fails:
            print(f'FAIL {f}')
        return 1
    print(f'ok: {n} tools cite the same sources in header, tool.toml and '
          f'PROVENANCE.md, and every file their manuals name is tracked.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
