#!/usr/bin/env python3
# test_examples: every [[example]] in every tool.toml runs, and prints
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
test_examples: every [[example]] in every tool.toml runs, and prints
what it says it prints.

PLAN.md sect. 7.5.2: a documented example that does not run is a bug
of the same severity as a segfault, so the manuals' examples are
executed here and in ci rather than trusted. Each example is a shell
command (the {gb} placeholder is the cli prefix) run in a fresh
directory with the built tools first on PATH and a private
GB_DATAPATH, and `expect` must appear in its stdout; an example
marked `refuses = true` must exit nonzero with `expect` on stderr.

    scripts/test_examples.py --build build-make [--tool window]
'''
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--tool', default=None, help='only this tool')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='run a sibling tree\'s examples (ADR 0014): '
                         'its tools/ globbed, --build still the one '
                         'directory whose binaries are on PATH')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    root  = Path(args.root).resolve() if args.root else repo_root
    build = Path(args.build).resolve()
    if not args.root and not (build / CLI_PREFIX).exists():
        print(f'no {CLI_PREFIX} in {build}; run make first', file=sys.stderr)
        return 77

    total = failed = 0
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        with open(toml_path, 'rb') as fp:
            t = tomllib.load(fp)
        if args.tool and t['name'] != args.tool:
            continue
        for e in t.get('example', []):
            total += 1
            cmd  = e['cmd'].replace('{gb}', CLI_PREFIX)
            want = e['expect'].replace('{gb}', CLI_PREFIX)
            work = tempfile.mkdtemp(prefix='gb-example-')
            env  = dict(os.environ,
                        PATH=f'{build}:{os.environ.get("PATH", "")}',
                        GB_DATAPATH=tempfile.mkdtemp(prefix='gb-datapath-'))
            p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env,
                               capture_output=True, text=True)
            if e.get('refuses'):
                ok = p.returncode != 0 and want in p.stderr
            else:
                ok = p.returncode == 0 and want in p.stdout
            shutil.rmtree(work, ignore_errors=True)
            shutil.rmtree(env['GB_DATAPATH'], ignore_errors=True)
            if not ok:
                failed += 1
                print(f'FAIL {t["name"]}: {e["title"]}\n'
                      f'  $ {cmd}\n  wanted: {want!r}\n'
                      f'  exit {p.returncode}\n'
                      f'  stdout: {p.stdout.strip()[:300]!r}\n'
                      f'  stderr: {p.stderr.strip()[:300]!r}')
            elif args.verbose:
                print(f'ok   {t["name"]}: {e["title"]}')
    print(f'examples: {total} run, {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
