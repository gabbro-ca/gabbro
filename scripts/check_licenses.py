#!/usr/bin/env python3
# check_licenses: no GPL-family package in the resolved dependency tree.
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
check_licenses: no GPL-family package in the resolved dependency tree.

PLAN.md sect. 7.4 gate 3. The tree is what pyproject.toml declares,
required and optional, followed through each installed distribution's
Requires-Dist. pip-licenses reports it when installed; when it is
not, the step says so and the standard library reads the same
metadata (importlib.metadata: License-Expression, License, and the
licence classifiers), so a GPL, LGPL or AGPL package fails the gate
either way and the gate is never silently absent. A declared package
that is not installed is reported and skipped, since ci installs the
optional ones per job.

    scripts/check_licenses.py                the tree of this pyproject
    scripts/check_licenses.py --self-test    a fake GPL distribution fails
'''
import argparse
import importlib.metadata as md
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

GPL_FAMILY = re.compile(r'\b(?:A|L)?GPL\b|GNU (?:Affero |Lesser |Library )?'
                        r'General Public', re.IGNORECASE)
EXTRA_RE   = re.compile(r';.*extra\s*==')
NAME_RE    = re.compile(r'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)')


def declared(pyproject):
    with open(pyproject, 'rb') as fp:
        proj = tomllib.load(fp)['project']
    reqs = list(proj.get('dependencies', []))
    for group in proj.get('optional-dependencies', {}).values():
        reqs += list(group)
    return [NAME_RE.match(r).group(1) for r in reqs if NAME_RE.match(r)]


def licence_of(dist):
    '''the licence a distribution states: the SPDX expression when it
    has one, else its licence classifiers, else the first line of the
    free-text License field (a package that pastes its whole licence
    file there, third-party notices included, is not thereby under
    every licence the text mentions).'''
    meta = dist.metadata
    expr = (meta.get('License-Expression') or '').strip()
    if expr:
        return expr
    classifiers = [c for c in meta.get_all('Classifier', [])
                   if c.startswith('License ::')]
    if classifiers:
        return ' | '.join(classifiers)
    return (meta.get('License') or '').strip().split('\n', 1)[0]


def resolve(roots, path=None):
    '''(name -> licence text, missing names) over the tree the roots
    require, transitively, through what is installed on path.'''
    seen, missing, todo = {}, [], list(roots)
    while todo:
        name = todo.pop()
        key  = name.lower().replace('_', '-')
        if key in seen or key in missing:
            continue
        found = [d for d in md.distributions(name=name, path=path)] if path \
            else None
        try:
            dist = found[0] if found else (None if path else md.distribution(name))
        except md.PackageNotFoundError:
            dist = None
        if dist is None:
            missing.append(key)
            continue
        seen[key] = licence_of(dist)
        for req in dist.requires or []:
            if EXTRA_RE.search(req):
                continue
            m = NAME_RE.match(req)
            if m:
                todo.append(m.group(1))
    return seen, missing


def sweep(roots, path=None):
    tree, missing = resolve(roots, path)
    bad = {n: lic for n, lic in tree.items() if GPL_FAMILY.search(lic)}
    for n in sorted(missing):
        print(f'skipped: {n} is declared but not installed here')
    for n, lic in sorted(bad.items()):
        print(f'FAIL {n}: {lic}', file=sys.stderr)
    return bad, tree


def pip_licenses_report():
    exe = shutil.which('pip-licenses')
    if exe is None:
        print('skipped: pip-licenses not installed; the standard library '
              'reads the same metadata below')
        return
    p = subprocess.run([exe, '--format=plain', '--with-license-file',
                        '--no-license-path'], capture_output=True, text=True)
    print(p.stdout.rstrip()[:4000])


def self_test():
    '''a fake distribution under the GPL, on its own path, must fail.'''
    work = Path(tempfile.mkdtemp(prefix='gb-licenses-'))
    info = work / 'fakegpl-1.0.dist-info'
    info.mkdir()
    (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: fakegpl\n'
                                   'Version: 1.0\nLicense: GPL-3.0-only\n'
                                   'Requires-Dist: fakemit\n')
    info2 = work / 'fakemit-1.0.dist-info'
    info2.mkdir()
    (info2 / 'METADATA').write_text('Metadata-Version: 2.1\nName: fakemit\n'
                                    'Version: 1.0\nClassifier: License :: OSI '
                                    'Approved :: MIT License\n')
    bad, tree = sweep(['fakegpl'], path=[str(work)])
    shutil.rmtree(work, ignore_errors=True)
    ok = set(bad) == {'fakegpl'} and 'fakemit' in tree
    print('ok: self-test: the GPL distribution fails, its MIT dependency '
          'does not' if ok else f'self-test failed: bad={bad} tree={tree}',
          file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--pyproject', default=str(repo_root / 'pyproject.toml'))
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    pip_licenses_report()
    roots = declared(args.pyproject)
    bad, tree = sweep(roots)
    if bad:
        print(f'{len(bad)} GPL-family package(s) in the resolved tree of '
              f'{args.pyproject}', file=sys.stderr)
        return 1
    print(f'ok: {len(tree)} distributions in the resolved tree, none under a '
          f'GPL-family licence.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
