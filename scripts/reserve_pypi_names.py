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

usage:
    scripts/reserve_pypi_names.py [--out DIR]

does not upload. run the printed twine commands manually with a scoped
api token. see PLAN.md sect. 11.2 and docs/adr/0001-name.md.
'''
import argparse
import subprocess
import sys
from pathlib import Path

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
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    built = []
    for name, desc in names:
        d = write_pkg(args.out, name, desc)
        if build_sdist(d) != 0:
            print(f'build failed for {name}', file=sys.stderr)
            return 1
        built.append(d)

    print()
    print('all placeholders built. next steps:')
    print()
    print('  1. generate a pypi api token at:')
    print('     https://pypi.org/manage/account/token/')
    print('     scope: entire account (narrow later, per project)')
    print()
    print('  2. run these uploads (one at a time is fine):')
    for d in built:
        print(f'     python3 -m twine upload {d}/dist/*')
    print()
    print('  3. at the prompt, use username `__token__` and paste the token.')
    print()
    print('  4. once uploaded, re-scope the token to per-project tokens.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
