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
GB_DATAPATH, under bash -e -o pipefail so no command in a pipe or a
chain can fail unseen. `expect` is matched against whole lines of
stdout, whitespace runs collapsed, every line of a multi-line expect
in order; an example marked `refuses = true` must exit nonzero with
`expect` a whole line of its stderr. The tool under test must appear
in its own command. A substring, a stray `; echo`, or a failing
middle command no longer passes (the 2026-09-26 review, U18).

    scripts/test_examples.py --build build-make [--tool window]
    scripts/test_examples.py --self-test      prove the gate can fail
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

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']


def norm(line):
    return ' '.join(line.split())


def matches(want, text):
    '''every line of want, whitespace-normalised, as consecutive whole
    lines of text; blank lines on either side are not lines.'''
    wl = [norm(x) for x in want.split('\n') if norm(x)]
    tl = [norm(x) for x in text.split('\n') if norm(x)]
    n  = len(wl)
    return bool(wl) and any(tl[i:i + n] == wl for i in range(len(tl) - n + 1))


def run_example(build, tool, cmd, want, refuses):
    '''(ok, p) for one example: the command under the strict shell,
    the tool named in it, the expect a whole line of the right stream.'''
    if not re.search(rf'{re.escape(CLI_PREFIX)}(?: +|){re.escape(tool)}\b', cmd):
        return False, None
    work = tempfile.mkdtemp(prefix='gb-example-')
    env  = dict(os.environ,
                PATH=f'{build}:{os.environ.get("PATH", "")}',
                GB_DATAPATH=tempfile.mkdtemp(prefix='gb-datapath-'))
    p = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', cmd], cwd=work,
                       env=env, capture_output=True, text=True)
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(env['GB_DATAPATH'], ignore_errors=True)
    if refuses:
        return p.returncode != 0 and matches(want, p.stderr), p
    return p.returncode == 0 and matches(want, p.stdout), p


## the wrong commands the old gate passed; each must fail now.
SELF_TEST = [
    ('a substring of a line',
     'spike', '{gb}spike n1=6 k1=2 mag=3 | {gb}disfil', '3            0', False),
    ('an echo after the tool',
     'spike', '{gb}spike n1=abc; echo "0:             0            3"',
     '0:             0            3', False),
    ('a failing middle command',
     'cp', '{gb}spike n1=4 pack=y > a.rsf; {gb}cp a.rsf b.rsf; false; {gb}in b.rsf',
     'n1=4           d1=0.004       o1=0          label1="Time" unit1="s"', False),
    ('a failing head of a pipe',
     'disfil', '{gb}spike n1=abc | {gb}disfil; echo "0:             0"',
     '0:             0', False),
    ('the tool absent from its own example',
     'window', 'echo "0:             0"', '0:             0', False),
    ('a refusal fragment',
     'window', '{gb}spike n1=4 | {gb}window n1=5', 'more than the axis', True),
]


def self_test(build):
    bad = []
    for title, tool, cmd, want, refuses in SELF_TEST:
        ok, _p = run_example(build, tool, cmd.replace('{gb}', CLI_PREFIX),
                             want, refuses)
        if ok:
            bad.append(title)
    ## and a right one still passes, so the gate is not simply broken.
    ok, p = run_example(build, 'spike', f'{CLI_PREFIX}spike n1=6 k1=2 mag=3 | '
                        f'{CLI_PREFIX}disfil',
                        '0:             0            3            0            0            0',
                        False)
    if not ok:
        bad.append('a correct example (stdout was ' + repr(p.stdout[:80] if p else None) + ')')
    for b in bad:
        print(f'FAIL self-test: {b} passed the gate', file=sys.stderr)
    if bad:
        return 1
    print(f'ok: self-test: {len(SELF_TEST)} wrong commands refused, one right '
          f'one accepted.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--tool', default=None, help='only this tool')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='run a sibling tree\'s examples (ADR 0014): '
                         'its tools/ globbed, --build still the one '
                         'directory whose binaries are on PATH')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--self-test', action='store_true',
                    help='the wrong commands the old gate passed must fail')
    args = ap.parse_args()

    root  = Path(args.root).resolve() if args.root else repo_root
    build = Path(args.build).resolve()
    if not args.root and not (build / CLI_PREFIX).exists():
        print(f'no {CLI_PREFIX} in {build}; run make first', file=sys.stderr)
        return 77
    if args.self_test:
        return self_test(build)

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
            ok, p = run_example(build, t['name'], cmd, want,
                                bool(e.get('refuses')))
            if not ok:
                failed += 1
                if p is None:
                    print(f'FAIL {t["name"]}: {e["title"]}\n  $ {cmd}\n'
                          f'  the tool under test is not in its own example')
                    continue
                print(f'FAIL {t["name"]}: {e["title"]}\n'
                      f'  $ {cmd}\n  wanted (a whole line): {want!r}\n'
                      f'  exit {p.returncode}\n'
                      f'  stdout: {p.stdout.strip()[:300]!r}\n'
                      f'  stderr: {p.stderr.strip()[:300]!r}')
            elif args.verbose:
                print(f'ok   {t["name"]}: {e["title"]}')
    print(f'examples: {total} run, {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
