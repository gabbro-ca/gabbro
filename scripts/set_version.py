#!/usr/bin/env python3
# set_version: write a version into every copy check_version holds.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
set_version: write a version into every copy check_version holds.

The copies of the version itself (the string and the three numbers of
src/libgb/include/gb/version.h, CMakeLists.txt and the package's
__init__.py) take the new version, and so does every version a page
of check_version.PRINTED shows a tool printing. A release also writes
itself into CITATION.cff and the clone lines of docs/install.md and
docs/index.md; a dev version leaves them naming the last release
(docs/versioning.md sect. 1). CITATION.cff's date-released, the
HISTORY.md entry and docs/api/c.md, which scripts/codegen.py writes
from the header, are not written here: docs/maintaining.md, Each
release, says when each is done.

    scripts/set_version.py 0.2.0        the release, before its tag
    scripts/set_version.py 0.3.0.dev0   main, once v0.2.0 is tagged
    scripts/set_version.py --self-test
'''
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_version                                    # noqa: E402

repo_root = check_version.repo_root
SOURCE    = check_version.SOURCE
CLONE     = r'^(git clone --branch v)\S+( )'


def write(root, new):
    '''
    Write a version into the tree's copies.

    Args:
        root (Path): the tree
        new  (str):  the version, MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCH.devN

    Returns:
        (list): the files changed, relative to root
    '''
    parts = check_version.split(new)
    if parts is None:
        raise SystemExit(f'set_version: {new!r} is neither MAJOR.MINOR.PATCH '
                         f'nor MAJOR.MINOR.PATCH.devN (docs/versioning.md '
                         f'sect. 1)')
    nums, dev = parts
    base      = '.'.join(map(str, nums))
    subs      = [(SOURCE, rf'^(#define GB_VERSION_{k}\s+)\d+', rf'\g<1>{n}')
                 for k, n in zip(('MAJOR', 'MINOR', 'PATCH'), nums)]
    subs     += [(SOURCE, r'^(#define GB_VERSION\s+")[^"]+(")', rf'\g<1>{new}\g<2>'),
                 ('CMakeLists.txt', r'(project\([^)]*VERSION\s+)[0-9][0-9A-Za-z.+-]*',
                  rf'\g<1>{base}'),
                 (check_version.PKG_INIT, r"^(__version__\s*=\s*')[^']+(')",
                  rf'\g<1>{new}\g<2>')]
    if not dev:
        subs += [('CITATION.cff', r'^(version:\s*"?)[^"\s]+', rf'\g<1>{new}'),
                 ('docs/install.md', CLONE, rf'\g<1>{new}\g<2>'),
                 ('docs/index.md',   CLONE, rf'\g<1>{new}\g<2>')]
    texts = {}
    for rel, pat, rep in subs:
        text = texts.get(rel, (root / rel).read_text())
        texts[rel] = re.sub(pat, rep, text, count=1, flags=re.M)
    for top in check_version.PRINTED:
        for page in sorted((root / top).glob('**/*.md')):
            rel        = page.relative_to(root).as_posix()
            texts[rel] = check_version.TOOL_VER.sub(
                lambda m: m.group(1) + new, page.read_text())
    changed = []
    for rel, text in texts.items():
        if (root / rel).read_text() != text:
            (root / rel).write_text(text)
            changed.append(rel)
    return changed


def self_test():
    '''a copy of the tree takes a release and then the next dev
    version, and passes check_version after each.'''
    work = Path(tempfile.mkdtemp(prefix='gb-setversion-'))
    for rel in check_version.COPIES:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(repo_root / rel, work / rel)
    page = work / 'docs/guide/page.md'
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text('# spike 0.0.1 n1:4\nwindow@0.0.1\ngb 0.0.1\n')
    nums, _ = check_version.split(check_version.versions(work)[SOURCE])
    rel_ver = f'{nums[0]}.{nums[1] + 1}.0'
    dev_ver = f'{nums[0]}.{nums[1] + 2}.0.dev0'
    write(work, rel_ver)
    rel_bad, rel_got = check_version.check(work)
    write(work, dev_ver)
    dev_bad, dev_got = check_version.check(work)
    shown = page.read_text()
    try:
        write(work, f'{rel_ver}-rc1')
        refused = False
    except SystemExit:
        refused = True
    shutil.rmtree(work, ignore_errors=True)
    ok = (not rel_bad and not dev_bad and refused
          and set(rel_got.values()) == {rel_ver}
          and dev_got['CITATION.cff'] == rel_ver
          and dev_got['docs/install.md'] == rel_ver
          and dev_got['CMakeLists.txt'] == dev_ver.rsplit('.', 1)[0]
          and dev_got[SOURCE] == dev_ver
          and shown == f'# spike {dev_ver} n1:4\nwindow@{dev_ver}\ngb {dev_ver}\n')
    if ok:
        print(f'ok: self-test: {rel_ver} writes every copy and passes; '
              f'{dev_ver} after it keeps the citation and the clone line on '
              f'{rel_ver} and passes; a page\'s printed versions follow; '
              f'a third form is refused.')
        return 0
    print(f'self-test failed: release {rel_bad} {rel_got}, dev {dev_bad} '
          f'{dev_got}, page {shown!r}, refused {refused}', file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('version', nargs='?',
                    help='MAJOR.MINOR.PATCH, or MAJOR.MINOR.PATCH.devN')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.version:
        ap.error('a version is required')
    old     = check_version.versions(repo_root)[SOURCE]
    changed = write(repo_root, args.version)
    for rel in changed:
        print(f'wrote {rel}')
    bad, _ = check_version.check(repo_root)
    if bad:
        return 1
    print(f'ok: {old} -> {args.version}; next, scripts/codegen.py writes '
          f'docs/api/c.md from the header')
    return 0


if __name__ == '__main__':
    sys.exit(main())
