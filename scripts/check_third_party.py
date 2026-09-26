#!/usr/bin/env python3
# check_third_party: every vendored tree is byte for byte what its MANIFEST.toml says.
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

# check_third_party: every vendored tree is byte for byte what its MANIFEST.toml says.
'''
check_third_party: every vendored tree is byte for byte what its
MANIFEST.toml says.

PLAN.md sect. 7.4 gate 5 asks for a licence scan of third_party/
with its output committed. This is that gate in the form the tree
can actually enforce: each directory under third_party/ carries a
MANIFEST.toml naming its upstream, its commit, its licence (one of
the permissive licences CLEANROOM.md sect. 2 permits), and the sha256
of every file kept beside it. The check fails when a hash no longer
matches (someone edited an upstream file, which the policy forbids:
adaptations go in a wrapper of our own), when a file sits in the
tree unlisted, when the licence is not a permitted one, when the
named licence file is absent, or when NOTICE has stopped naming the
upstream (the attribution the licence obliges).

    scripts/check_third_party.py               check the tree (ci)
    scripts/check_third_party.py --self-test   prove the check can fail

The self-test copies the tree, breaks it four ways, and asserts each
break is caught; a check that cannot fail is worse than none.
'''
import argparse
import re
import hashlib
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## CLEANROOM.md sect. 2: the licences a vendored file may carry.
allowed_licenses = {'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'MIT', 'ISC',
                    'Zlib', 'BSL-1.0', 'Unlicense', 'CC0-1.0',
                    'CC-BY-4.0'}       # ADR 0017, attribution in the header

required_keys = ('name', 'url', 'commit', 'license', 'license_file',
                 'copyright', 'fetched')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def check_tree(tp_root, notice_text):
    '''(problems, ntrees, nfiles) for every vendored directory under
    tp_root; a top-level file there is not a tree and is ignored.'''
    problems = []
    ntrees   = 0
    nfiles   = 0
    for tree in sorted(p for p in tp_root.iterdir() if p.is_dir()):
        rel      = tree.relative_to(tp_root.parent).as_posix()
        manifest = tree / 'MANIFEST.toml'
        ntrees  += 1
        if not manifest.is_file():
            problems.append(f'{rel}: no MANIFEST.toml')
            continue
        try:
            with open(manifest, 'rb') as fp:
                m = tomllib.load(fp)
        except (tomllib.TOMLDecodeError, OSError) as e:
            problems.append(f'{rel}/MANIFEST.toml: unreadable: {e}')
            continue
        up = m.get('upstream', {})
        for k in required_keys:
            if not up.get(k):
                problems.append(f'{rel}/MANIFEST.toml: [upstream] lacks {k}')
        lic = up.get('license')
        if lic and lic not in allowed_licenses:
            problems.append(f'{rel}/MANIFEST.toml: licence {lic} is not one of '
                            f'{sorted(allowed_licenses)} (CLEANROOM.md sect. 2)')
        listed = {}
        for f in m.get('file', []):
            path = f.get('path')
            want = f.get('sha256')
            if not path or not want:
                problems.append(f'{rel}/MANIFEST.toml: a [[file]] lacks path or sha256')
                continue
            listed[path] = want
        if up.get('license_file') and up['license_file'] not in listed:
            problems.append(f'{rel}/MANIFEST.toml: license_file {up["license_file"]} '
                            f'is not among the listed files')
        for path, want in sorted(listed.items()):
            full = tree / path
            if not full.is_file():
                problems.append(f'{rel}/{path}: listed in the manifest but absent')
                continue
            nfiles += 1
            got = sha256(full)
            if got != want:
                problems.append(f'{rel}/{path}: sha256 {got[:12]}... but the manifest '
                                f'says {want[:12]}...: an upstream file was edited')
        on_disk = {p.relative_to(tree).as_posix() for p in tree.rglob('*')
                   if p.is_file() and p.name != 'MANIFEST.toml'}
        for extra in sorted(on_disk - set(listed)):
            problems.append(f'{rel}/{extra}: on disk but not in the manifest')
        name = up.get('name')
        if name and not re.search(rf'(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])',
                                  notice_text, re.IGNORECASE):
            problems.append(f'{rel}: NOTICE does not name {name} as a word; '
                            f'the licence obliges the attribution')
    return problems, ntrees, nfiles


def run(root):
    tp = root / 'third_party'
    if not tp.is_dir():
        print('ok: no third_party/ tree to check.')
        return 0
    notice = (root / 'NOTICE').read_text() if (root / 'NOTICE').is_file() else ''
    problems, ntrees, nfiles = check_tree(tp, notice)
    if problems:
        print('third_party problems:', file=sys.stderr)
        for p in problems:
            print('  ' + p, file=sys.stderr)
        print('', file=sys.stderr)
        print('a vendored file is kept byte for byte; an adaptation goes in a',
              file=sys.stderr)
        print('wrapper of our own (CLEANROOM.md sect. 3 and sect. 4).',
              file=sys.stderr)
        return 1
    print(f'ok: {ntrees} vendored tree(s), {nfiles} files, every hash and '
          f'licence as the manifests say, every upstream named in NOTICE.')
    return 0


def self_test():
    '''four breaks, each of which must be caught.'''
    src = repo_root / 'third_party'
    if not src.is_dir() or not any(p.is_dir() for p in src.iterdir()):
        print('self-test needs at least one vendored tree', file=sys.stderr)
        return 1
    notice = (repo_root / 'NOTICE').read_text()
    fails  = []

    def scenario(label, mutate, expect_fragment):
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp) / 'third_party'
            shutil.copytree(src, tp)
            tree = sorted(p for p in tp.iterdir() if p.is_dir())[0]
            text = mutate(tree)
            problems, _, _ = check_tree(tp, notice if text is None else text)
            if not any(expect_fragment in p for p in problems):
                fails.append(f'{label}: not caught (problems: {problems})')

    def edit_byte(tree):
        with open(tree / 'MANIFEST.toml', 'rb') as fp:
            first = tomllib.load(fp)['file'][0]['path']
        with open(tree / first, 'ab') as fp:
            fp.write(b'\n')

    def add_file(tree):
        (tree / 'shim.c').write_text('int gb_shim(void) { return 0; }\n')

    def drop_manifest(tree):
        (tree / 'MANIFEST.toml').unlink()

    def blank_notice(tree):
        return 'gabbro\nCopyright 2026 The gabbro authors\n'

    ## and the unbroken copy must pass, or the four above prove nothing.
    with tempfile.TemporaryDirectory() as tmp:
        tp = Path(tmp) / 'third_party'
        shutil.copytree(src, tp)
        problems, _, _ = check_tree(tp, notice)
        if problems:
            fails.append(f'the unbroken tree fails: {problems}')

    scenario('an edited upstream file', edit_byte,     'sha256')
    scenario('an unlisted file',        add_file,      'not in the manifest')
    scenario('a missing manifest',      drop_manifest, 'no MANIFEST.toml')
    scenario('an unattributed upstream', blank_notice, 'NOTICE does not name')

    if fails:
        print('self-test failed:', file=sys.stderr)
        for f in fails:
            print('  ' + f, file=sys.stderr)
        return 1
    print('ok: self-test: the unbroken tree passes and each of four breaks '
          'is caught.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root),
                    help='repository root (default: this checkout)')
    ap.add_argument('--self-test', action='store_true',
                    help='break a copy of the tree four ways and expect each caught')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    return run(Path(args.root).resolve())


if __name__ == '__main__':
    sys.exit(main())
