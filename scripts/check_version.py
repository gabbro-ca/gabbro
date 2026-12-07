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

SOURCES = {
    SOURCE:            re.compile(r'^#define GB_VERSION\s+"([^"]+)"', re.M),
    'CMakeLists.txt':  re.compile(r'project\([^)]*VERSION\s+([0-9][0-9A-Za-z.+-]*)', re.M),
    PKG_INIT:          re.compile(r"^__version__\s*=\s*'([^']+)'", re.M),
    'CITATION.cff':    re.compile(r'^version:\s*"?([^"\s]+)"?\s*$', re.M),
}


def versions(root):
    out = {}
    for rel, pat in SOURCES.items():
        m = pat.search((root / rel).read_text())
        out[rel] = m.group(1) if m else None
    ## the three numbers, joined, stand as one more copy of the string
    parts = dict(PARTS.findall((root / SOURCE).read_text()))
    out[SOURCE + ' (MAJOR.MINOR.PATCH)'] = (
        '.'.join(parts[k] for k in ('MAJOR', 'MINOR', 'PATCH'))
        if len(parts) == 3 else None)
    return out


def check(root):
    got = versions(root)
    source = got[SOURCE]
    bad = [rel for rel, v in got.items() if v is None or v != source]
    for rel in bad:
        print(f'FAIL {rel}: version {got[rel]!r}, {SOURCE} says '
              f'{source!r}', file=sys.stderr)
    return bad, got


def self_test():
    work = Path(tempfile.mkdtemp(prefix='gb-version-'))
    for rel in SOURCES:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(repo_root / rel, work / rel)
    ok = not check(work)[0]
    drift = work / PKG_INIT
    text  = drift.read_text()
    drift.write_text(re.sub(r"^__version__\s*=\s*'[^']+'", "__version__ = '9.9.9'", text, flags=re.M))
    drifted = check(work)[0]
    drift.write_text(text)
    hdr   = work / SOURCE
    htext = hdr.read_text()
    hdr.write_text(re.sub(r'^(#define GB_VERSION_MINOR\s+)\d+', r'\g<1>9', htext, flags=re.M))
    split = check(work)[0]
    shutil.rmtree(work, ignore_errors=True)
    if ok and drifted == [PKG_INIT] and split == [SOURCE + ' (MAJOR.MINOR.PATCH)']:
        print('ok: self-test: the tree passes, and a drifted __init__.py '
              'and a minor number unlike the string each fail.')
        return 0
    print(f'self-test failed: unbroken {ok}, drifted {drifted}, split {split}',
          file=sys.stderr)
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
          f'CMakeLists.txt, {PKG_INIT} and CITATION.cff.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
