#!/usr/bin/env python3
# run the adversarial false-negative suite against the flow engine.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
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
run the adversarial false-negative suite against the flow engine.

    tests/flow/run_adversarial.py [--engine mutant-never] [--workdir DIR]

Outcomes are the same as run_scenarios.py: pass means the exact
expected behaviour, FAIL means the wrong behaviour, and a FAIL that
under-rebuilds is CRITICAL because that is stale output surviving a
run, which PLAN.md sect. 10 calls release-blocking.

The mutation rule applies to this suite as to every other check in the
project: --engine mutant-never must fail every scenario, and ci runs
that inversion. A scenario the mutant passes is a scenario that tests
nothing.

stdlib only. exits nonzero if anything failed.
'''
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import adversarial                                            # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--engine', default='flow',
                    choices=['flow', 'mutant-never'])
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()

    eng  = (adversarial.MutantNever() if args.engine == 'mutant-never'
            else adversarial.Engine())
    auto = args.workdir is None
    root = Path(args.workdir or tempfile.mkdtemp(prefix='flow-adversarial-'))

    passed, failed, critical = [], [], []
    for i, fn in enumerate(adversarial.ALL, 1):
        case_dir = root / f'case_{i:02d}'
        try:
            res = fn(eng, case_dir)
        except Exception as exc:                              # noqa: BLE001
            failed.append((fn.__name__, f'{type(exc).__name__}: {exc}'))
            print(f'  ERROR {fn.__name__}: {type(exc).__name__}: {exc}')
            continue
        if res.passed:
            passed.append(res)
            extra = f'  ({res.detail})' if res.detail else ''
            print(f'  pass  {res.name}{extra}')
        else:
            failed.append((res.name, res.detail))
            tag = 'CRITICAL' if res.critical else 'FAIL'
            print(f'  {tag:8s} {res.name}: {res.detail}')
            if res.critical:
                critical.append(res.name)

    total = len(adversarial.ALL)
    print()
    print(f'adversarial: {total}  pass: {len(passed)}  fail: {len(failed)}')
    if critical:
        print()
        print('CRITICAL (under-rebuilt, stale output would survive):')
        for c in critical:
            print(f'  {c}')
    if auto and not failed:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
