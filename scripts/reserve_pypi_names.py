#!/usr/bin/env python3
# reserve_pypi_names: build placeholder source distributions for each
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
# Updated September 2026.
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
reserve_pypi_names: build placeholder source distributions for each
package name we want to hold on pypi, then print the twine upload
commands to run.

only names not already on pypi are built and printed. uploading a
version that already exists is refused with a bare `400 Bad Request`
and no explanation, so printing an upload line for a held name is a
guaranteed failure that looks like a real one.

usage:
    scripts/reserve_pypi_names.py [--out DIR] [--no-check]

does not upload. run the printed twine commands manually with a scoped
api token. note that a NEW project cannot be created with a
project-scoped token; the first upload of a name needs an
account-scoped one. see PLAN.md sect. 11.2, docs/adr/0001-name.md, and
docs/adr/0016-package-family-update.md.
'''
import argparse
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

pypi_json = 'https://pypi.org/pypi/{name}/json'
http_timeout = 15       # [s] per-name check; the whole list should not hang a build

## packages to hold. keep in sync with docs/adr/0002-package-naming.md.
names = [
    ('gabbro',           'the core package'),
    ('gabbro-plot',      'plotting extra'),
    ('gabbro-wave',      'wave-equation modeling (tier 3)'),
    ('gabbro-image',     'imaging and migration (tier 3)'),
    ('gabbro-fwi',       'full-waveform inversion (tier 3)'),
    ('gabbro-passive',   'passive-seismic gpu kernels (tier 3)'),
    ('gabbro-inversion', 'inversion: bayesian and deterministic (tier 3)'),
]

project_url = 'https://github.com/gabbro-ca/gabbro'
author_name = 'Aaron Girard'
author_mail = 'aaron.j.girard@gmail.com'

## PEP 621 metadata. license is a plain SPDX string per PEP 639;
## the deprecated `{text = "..."}` table form is avoided (setuptools
## drops it 2027-02-18).
pyproject_tmpl = '''[build-system]
requires      = ["setuptools>=61"]
build-backend = "setuptools.build_meta"

[project]
name            = "{name}"
version         = "0.0.0"
description     = "Placeholder. {desc}. See {url}."
readme          = "README.md"
requires-python = ">=3.10"
license         = "Apache-2.0"
authors         = [ {{ name = "{author}", email = "{mail}" }} ]

[project.urls]
Homepage = "{url}"
'''

readme_tmpl = '''# {name}

Placeholder for the {name} package. {desc}.

See {url}.

The project is in Phase 0. This slot is reserved against squatters.
'''

def write_pkg(out: Path, name: str, desc: str) -> Path:
    d = out / name
    d.mkdir(parents=True, exist_ok=True)
    (d / 'pyproject.toml').write_text(pyproject_tmpl.format(
        name=name, desc=desc, url=project_url,
        author=author_name, mail=author_mail))
    (d / 'README.md').write_text(readme_tmpl.format(
        name=name, desc=desc, url=project_url))
    return d

def on_pypi(name: str) -> bool | None:
    '''
    Ask pypi whether a project name is already registered.

    Args:
        name    (str): the pypi project name to look up

    Returns:
        bool | None: True if held, False if free, None if the check
        could not be made (offline, timeout, pypi unreachable).
    '''
    try:
        with urllib.request.urlopen(pypi_json.format(name=name),
                                    timeout=http_timeout) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None

def build_sdist(pkg_dir: Path) -> int:
    print(f'building {pkg_dir.name} ...')
    r = subprocess.run(
        [sys.executable, '-m', 'build', '--sdist', str(pkg_dir)],
        capture_output=False)
    return r.returncode

def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument('--out', type=Path, default=Path('/tmp/gabbro-reserve'),
                   help='where to stage the placeholder packages')
    p.add_argument('--no-check', action='store_true',
                   help='skip the pypi lookup and stage every name')
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    ## partition the list before building anything. a held name is
    ## skipped; an unknown one (offline, pypi down) is built and
    ## flagged, so a network failure never blocks the work.
    todo, held, unknown = [], [], []
    for name, desc in names:
        state = None if args.no_check else on_pypi(name)
        if   state is True:  held.append(name)
        elif state is False: todo.append((name, desc))
        else:                todo.append((name, desc)); unknown.append(name)

    if held:
        print(f'already on pypi, skipping {len(held)}: ' + ', '.join(held))
    if unknown:
        print(f'could not check {len(unknown)}: ' + ', '.join(unknown))
        print('  staged anyway; an upload that 400s means the name is held.')
    if not todo:
        print()
        print('every name is already held. nothing to build or upload.')
        return 0

    built = []
    for name, desc in todo:
        d = write_pkg(args.out, name, desc)
        if build_sdist(d) != 0:
            print(f'build failed for {name}', file=sys.stderr)
            return 1
        built.append(d)

    print()
    print(f'{len(built)} placeholder(s) built. next steps:')
    print()
    print('  1. generate a pypi api token at:')
    print('     https://pypi.org/manage/account/token/')
    print('     scope: entire account. a project-scoped token CANNOT')
    print('     create a name that does not exist yet; it 403s.')
    print()
    print('  2. run these uploads (one at a time is fine):')
    for d in built:
        print(f'     python3 -m twine upload {d}/dist/*')
    print()
    print('  3. at the prompt, use username `__token__` and paste the')
    print('     token. do not stage it in a file.')
    print()
    print('  4. once uploaded, delete the token or re-scope it per project.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
