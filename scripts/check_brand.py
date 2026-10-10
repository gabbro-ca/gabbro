#!/usr/bin/env python3
# check_brand: the brand is swappable, PLAN.md sect. 7.5.3 gate 9c.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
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
check_brand: the brand is swappable, PLAN.md sect. 7.5.3 gate 9c.

In a copy of the tree, the hero is replaced by a blank rectangle and
the tagline by "x" in meta/project.toml, and nothing else is touched.
The site must still build under strict mode, pass scripts/check_site.py's
link check, carry the tagline "x" exactly once above the fold (one
tagline element in the landing page's hero, reading "x"), serve the
blank hero, and hold the original tagline on no page. A rebrand that
needs any other edit fails here (sect. 7.6.4).

    scripts/check_brand.py [--keep]
'''
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

BLANK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
         '<rect width="10" height="10" fill="#ffffff"/></svg>\n')


def copy_tree(dest):
    '''the tracked files, and those not yet committed, as the tree has them.'''
    p = subprocess.run(['git', 'ls-files', '--cached', '--others',
                        '--exclude-standard'], cwd=repo_root,
                       capture_output=True, text=True, check=True)
    for rel in p.stdout.splitlines():
        src = repo_root / rel
        if not src.is_file():
            continue
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--keep', action='store_true',
                    help='keep the scratch tree and print where it is')
    args = ap.parse_args()

    with open(repo_root / 'meta/project.toml', 'rb') as fp:
        brand = tomllib.load(fp)['brand']
    work = Path(tempfile.mkdtemp(prefix='gb-brand-'))
    problems = []
    try:
        copy_tree(work)
        (work / brand['hero']).write_text(BLANK)
        meta = work / 'meta/project.toml'
        text = meta.read_text()
        new  = re.sub(r'^tagline\s*=.*$', 'tagline  = "x"', text, count=1,
                      flags=re.M)
        if new == text:
            print('check_brand: no tagline line in meta/project.toml',
                  file=sys.stderr)
            return 2
        meta.write_text(new)

        env = dict(os.environ, NO_MKDOCS_2_WARNING='1', GB_GALLERY='')
        p = subprocess.run([sys.executable, '-m', 'mkdocs', 'build'],
                           cwd=work, env=env, capture_output=True, text=True)
        if p.returncode != 0:
            problems.append(f'the rebranded site does not build:\n{p.stderr[-2000:]}')
        else:
            q = subprocess.run([sys.executable, 'scripts/check_site.py',
                                '--untracked-ok'], cwd=work,
                               capture_output=True, text=True)
            ## the copy is no git checkout, so page provenance cannot be
            ## read there; the link and index checks are what this gate asks.
            fails = [l for l in q.stderr.splitlines()
                     if l.startswith('FAIL') and 'not tracked' not in l]
            problems += [f'check_site: {l}' for l in fails]
            site  = work / 'build-site/site'
            index = (site / 'index.html').read_text()
            hero  = re.search(r'<section class="gb-hero">(.*?)</section>',
                              index, re.S)
            tags  = re.findall(r'<p class="gb-tagline">(.*?)</p>',
                               hero.group(1) if hero else '', re.S)
            if tags != ['x']:
                problems.append(f'the hero carries taglines {tags}, '
                                f'not ["x"] once')
            served = site / Path(brand['hero']).relative_to('docs')
            if not served.is_file() or served.read_text() != BLANK:
                problems.append(f'the blank hero is not what the site serves '
                                f'at {served.relative_to(site)}')
            for html in site.rglob('*.html'):
                if brand['tagline'] in html.read_text():
                    problems.append(f'{html.relative_to(site)} still holds the '
                                    f'original tagline')
    finally:
        if args.keep:
            print(f'scratch tree kept at {work}')
        else:
            shutil.rmtree(work, ignore_errors=True)

    if problems:
        for pr in problems:
            print('FAIL ' + pr, file=sys.stderr)
        return 1
    print('ok   blank hero and tagline "x": the site builds, its links '
          'resolve, the hero says "x" once, and the old tagline is gone')
    return 0


if __name__ == '__main__':
    sys.exit(main())
