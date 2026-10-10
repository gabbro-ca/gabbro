#!/usr/bin/env python3
# build_gallery: run every example flow and keep the figures it draws for the site.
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
build_gallery: run every example flow and keep the figures it draws.

PLAN.md sect. 9, the rendered example gallery. Each example under
examples/ is copied to scratch, as scripts/test_examples.py --flows
copies it, run with `gb run`, and held to its own check.py; the png
files of a run whose check passed are copied to OUT/<example>/, where
scripts/site_hooks.py publishes them beside the example's page. A
figure is never kept in the repository (examples/README.md): the
site draws it from the commit it is built from.

    scripts/build_gallery.py [--build build-make] [--out build-site/gallery]

Exits nonzero when an example fails to run or fails its check, so a
site with a stale or missing figure is not built quietly.
'''
import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_examples import flow_env, made_by_a_run, CLI_PREFIX  # noqa: E402

repo_root = Path(__file__).resolve().parent.parent


def run_one(src, build, out, timeout):
    '''run one example in scratch; returns (figures kept, problem or None).'''
    scratch  = Path(tempfile.mkdtemp(prefix='gb-gallery-'))
    datapath = tempfile.mkdtemp(prefix='gb-datapath-')
    work     = scratch / src.name
    try:
        shutil.copytree(src, work, ignore=made_by_a_run)
        env = flow_env(build, datapath)
        for argv in ([str(build / CLI_PREFIX), 'run'],
                     [sys.executable, 'check.py']):
            p = subprocess.run(argv, cwd=work, env=env, capture_output=True,
                               text=True, timeout=timeout)
            if p.returncode != 0:
                tail = '\n'.join((p.stderr or p.stdout).splitlines()[-8:])
                return 0, f'{Path(argv[-1]).name} exit {p.returncode}\n{tail}'
        dest = out / src.name
        if dest.exists():
            shutil.rmtree(dest)
        kept = 0
        for png in sorted(work.glob('*.png')):
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png, dest / png.name)
            kept += 1
        return kept, None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.rmtree(datapath, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build',    default='build-make',
                    help='the build directory holding gb and its links')
    ap.add_argument('--examples', default='examples',
                    help='the directory of example flows')
    ap.add_argument('--out',      default='build-site/gallery',
                    help='where the figures go, one directory per example')
    ap.add_argument('--timeout',  type=float, default=300.0,
                    help='seconds allowed to one step of one example')
    args = ap.parse_args()

    build = (repo_root / args.build).resolve()
    out   = (repo_root / args.out).resolve()
    if not (build / CLI_PREFIX).exists():
        print(f'build_gallery: no {CLI_PREFIX} in {build}; run make first',
              file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    examples = sorted(p.parent for p in (repo_root / args.examples).glob('*/flow.py'))
    failed, figs, t0 = [], 0, time.monotonic()
    for src in examples:
        kept, why = run_one(src, build, out, args.timeout)
        figs += kept
        state = 'ok  ' if why is None else 'FAIL'
        print(f'{state} {src.name:18s} {kept} figure(s)')
        if why:
            print('     ' + why.replace('\n', '\n     '))
            failed.append(src.name)
    print(f'{len(examples) - len(failed)} of {len(examples)} examples ran and '
          f'passed their checks; {figs} figure(s) in '
          f'{out.relative_to(repo_root)} ({time.monotonic() - t0:.1f} s)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
