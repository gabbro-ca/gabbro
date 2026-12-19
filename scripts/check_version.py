#!/usr/bin/env python3
# check_version: the version literals agree with src/libgb/include/gb/version.h.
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
check_version: the version literals agree with
src/libgb/include/gb/version.h.

GB_VERSION in src/libgb/include/gb/version.h is the version (the
Makefile, the modulefile and every history line read it there), and
GB_VERSION_MAJOR, _MINOR and _PATCH beside it must spell the same
number (docs/versioning.md sect. 1). cmake and
setuptools each want a literal of their own and neither reads a C
header, so CMakeLists.txt and python/<name>/__init__.py (which
pyproject.toml reads as its dynamic version) carry copies, as does
CITATION.cff, which github's citation and zenodo's record read, and
this gate holds the copies to the source: three sources that agree by
coincidence are one source and two checks (the 2026-09-26 review,
p03). The number itself is the maintainer's ruling and not this script's.

A release's version is MAJOR.MINOR.PATCH. Between releases main
carries the next release's with .dev0 on the end (0.2.0.dev0), the
form pip orders before 0.2.0, so a build of main never passes for a
release. The three numbers and cmake's copy, which takes numbers only,
are then the next release's. CITATION.cff and the clone line of
docs/install.md and docs/index.md name the release a reader can get:
the tree's own version when it is one, and otherwise the last, a
release before the next. The version a tool prints in the pages of
docs/guide, docs/tutorials, docs/api and docs/migrating (a history
line `# spike 0.1.0 n1:4`, a stage `window@0.1.0`, `gb 0.1.0`) is
the tree's. scripts/set_version.py writes every copy.

    scripts/check_version.py              the tree
    scripts/check_version.py --self-test  a drifted copy fails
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
    PKG_NAME = tomllib.load(_fp)['project']['name']
PKG_INIT = f'python/{PKG_NAME}/__init__.py'
SOURCE   = 'src/libgb/include/gb/version.h'
PARTS    = re.compile(r'^#define GB_VERSION_(MAJOR|MINOR|PATCH)\s+(\d+)\s*$', re.M)
FORM     = re.compile(r'^(\d+)\.(\d+)\.(\d+)(\.dev\d+)?$')

## the copies of the version itself
SOURCES = {
    SOURCE:            re.compile(r'^#define GB_VERSION\s+"([^"]+)"', re.M),
    'CMakeLists.txt':  re.compile(r'project\([^)]*VERSION\s+([0-9][0-9A-Za-z.+-]*)', re.M),
    PKG_INIT:          re.compile(r"^__version__\s*=\s*'([^']+)'", re.M),
}
## the copies that name the release a reader can get
RELEASED = {
    'CITATION.cff':    re.compile(r'^version:\s*"?([^"\s]+)"?\s*$', re.M),
    'docs/install.md': re.compile(r'^git clone --branch v(\S+) ', re.M),
    'docs/index.md':   re.compile(r'^git clone --branch v(\S+) ', re.M),
}
## the pages whose shown output carries the version a tool prints
PRINTED  = ('docs/guide', 'docs/tutorials', 'docs/api', 'docs/migrating')
TOOL_VER = re.compile(r'(\# [a-z][a-z0-9_]* |[a-z0-9]@|\bgb )'
                      r'(\d+\.\d+\.\d+(?:\.dev\d+)?)(?![\w.])')
COPIES   = {**SOURCES, **RELEASED}


def split(ver):
    '''
    The parts of a version.

    Args:
        ver (str): a version, 0.2.0 or 0.2.0.dev0

    Returns:
        (tuple): (MAJOR, MINOR, PATCH) as ints and whether it is a dev
            version, or None when ver has neither form
    '''
    m = FORM.match(ver or '')
    if not m:
        return None
    return tuple(int(x) for x in m.groups()[:3]), m.group(4) is not None


def printed(root):
    '''
    The versions the pages of PRINTED show a tool printing.

    Args:
        root (Path): the tree

    Returns:
        (list): (path relative to root, line number, version), one per
            occurrence
    '''
    out = []
    for top in PRINTED:
        for page in sorted((root / top).glob('**/*.md')):
            for i, line in enumerate(page.read_text().splitlines(), 1):
                out += [(page.relative_to(root).as_posix(), i, m.group(2))
                        for m in TOOL_VER.finditer(line)]
    return out


def versions(root):
    out = {}
    for rel, pat in COPIES.items():
        m = pat.search((root / rel).read_text())
        out[rel] = m.group(1) if m else None
    ## the three numbers, joined, stand as one more copy of the string
    parts = dict(PARTS.findall((root / SOURCE).read_text()))
    out[SOURCE + ' (MAJOR.MINOR.PATCH)'] = (
        '.'.join(parts[k] for k in ('MAJOR', 'MINOR', 'PATCH'))
        if len(parts) == 3 else None)
    return out


def check(root):
    got    = versions(root)
    source = got[SOURCE]
    parts  = split(source)
    if parts is None:
        print(f'FAIL {SOURCE}: version {source!r} is neither '
              f'MAJOR.MINOR.PATCH nor MAJOR.MINOR.PATCH.devN',
              file=sys.stderr)
        return [SOURCE], got
    nums, dev = parts
    base      = '.'.join(map(str, nums))
    want      = {rel: source for rel in got}
    want['CMakeLists.txt']                = base
    want[SOURCE + ' (MAJOR.MINOR.PATCH)'] = base
    bad = [rel for rel, v in got.items()
           if rel not in RELEASED and (v is None or v != want[rel])]
    for rel in bad:
        print(f'FAIL {rel}: version {got[rel]!r}, {SOURCE} says '
              f'{source!r}, so this copy is {want[rel]!r}', file=sys.stderr)
    for rel in RELEASED:
        v, last = got[rel], split(got[rel])
        if not dev and v != source:
            why = f'the tree is the release {source}, so this names it'
        elif dev and (last is None or last[1] or last[0] >= nums):
            why = (f'the tree is {source}, between releases, so this '
                   f'names the last release, one before {base}')
        else:
            continue
        bad.append(rel)
        print(f'FAIL {rel}: version {v!r}; {why}', file=sys.stderr)
    for rel, line, v in printed(root):
        if v != source:
            bad.append(f'{rel}:{line}')
            print(f'FAIL {rel}:{line}: a tool prints version {v!r} here, '
                  f'{SOURCE} says {source!r}', file=sys.stderr)
    return bad, got


def self_test():
    work = Path(tempfile.mkdtemp(prefix='gb-version-'))
    for rel in COPIES:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(repo_root / rel, work / rel)
    page = work / PRINTED[0] / 'page.md'
    page.parent.mkdir(parents=True, exist_ok=True)
    ver  = versions(work)[SOURCE]
    page.write_text(f'# spike {ver} n1:4\n')
    res  = {'ok': check(work)[0]}

    def broken(rel, pat, rep):
        path = work / rel
        text = path.read_text()
        path.write_text(re.sub(pat, rep, text, count=1, flags=re.M))
        bad  = check(work)[0]
        path.write_text(text)
        return bad

    res['drift'] = broken(PKG_INIT, r"^(__version__\s*=\s*')[^']+", r'\g<1>9.9.9')
    res['split'] = broken(SOURCE, r'^(#define GB_VERSION_MINOR\s+)\d+', r'\g<1>9')
    res['page']  = broken(page.relative_to(work), r'# spike \S+', '# spike 9.9.9')
    res['form']  = broken(SOURCE, r'^(#define GB_VERSION\s+")[^"]+', r'\g<1>1.0')
    ## a dev tree's citation names the next release, not the last
    nums, dev    = split(ver)
    base         = '.'.join(map(str, nums))
    res['cite']  = broken('CITATION.cff', r'^(version:\s*)\S+',
                          rf'\g<1>{base}' if dev else r'\g<1>9.9.9')
    shutil.rmtree(work, ignore_errors=True)
    want = {'ok': [], 'drift': [PKG_INIT], 'split': [SOURCE + ' (MAJOR.MINOR.PATCH)'],
            'page': [f'{PRINTED[0]}/page.md:1'], 'form': [SOURCE],
            'cite': ['CITATION.cff']}
    if res == want:
        print('ok: self-test: the tree passes, and a drifted __init__.py, a '
              'minor number unlike the string, a page printing another '
              'version, a third form and a dev tree citing its next release '
              'each fail.')
        return 0
    print(f'self-test failed: {res}', file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    bad, got = check(repo_root)
    if bad:
        return 1
    print(f'ok: version {got[SOURCE]} in {SOURCE} (string and numbers), '
          f'CMakeLists.txt, {PKG_INIT} and the pages\' printed output; '
          f'release {got["CITATION.cff"]} in CITATION.cff and the clone '
          f'lines.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
