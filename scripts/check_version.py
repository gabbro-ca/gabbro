#!/usr/bin/env python3
# check_version: the three version literals agree with src/cli/gbcli.h.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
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
check_version: the three version literals agree with src/cli/gbcli.h.

GB_VERSION in src/cli/gbcli.h is the version (the Makefile, the
modulefile and every history line read it there). cmake and
setuptools each want a literal of their own and neither reads a C
header, so CMakeLists.txt and python/<name>/__init__.py (which
pyproject.toml reads as its dynamic version) carry copies, and this
gate holds the copies to the source: three sources that agree by
coincidence are one source and two checks (the 2026-09-26 review,
p03). The number itself, 0.0.0, is a ruling and not this script's.

    scripts/check_version.py              the tree
    scripts/check_version.py --self-test  a drifted copy fails
'''
import argparse
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    PKG_NAME = tomllib.load(_fp)['project']['name']
PKG_INIT = f'python/{PKG_NAME}/__init__.py'

SOURCES = {
    'src/cli/gbcli.h': re.compile(r'^#define GB_VERSION "([^"]+)"', re.M),
    'CMakeLists.txt':  re.compile(r'project\([^)]*VERSION\s+([0-9][0-9A-Za-z.+-]*)', re.M),
    PKG_INIT:          re.compile(r"^__version__\s*=\s*'([^']+)'", re.M),
}


def versions(root):
    out = {}
    for rel, pat in SOURCES.items():
        m = pat.search((root / rel).read_text())
        out[rel] = m.group(1) if m else None
    return out


def check(root):
    got = versions(root)
    source = got['src/cli/gbcli.h']
    bad = [rel for rel, v in got.items() if v is None or v != source]
    for rel in bad:
        print(f'FAIL {rel}: version {got[rel]!r}, src/cli/gbcli.h says '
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
    shutil.rmtree(work, ignore_errors=True)
    if ok and drifted == [PKG_INIT]:
        print('ok: self-test: the tree passes and a drifted __init__.py fails.')
        return 0
    print(f'self-test failed: unbroken {ok}, drifted {drifted}', file=sys.stderr)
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
    print(f"ok: version {got['src/cli/gbcli.h']} in src/cli/gbcli.h, "
          f'CMakeLists.txt and {PKG_INIT}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
