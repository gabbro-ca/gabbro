#!/usr/bin/env python3
# the independent numerical fixtures of the 2026-09-26 review, run as a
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
the independent numerical fixtures of the 2026-09-26 review, run as a
suite: each f*.py under tests/reviews/2026-09-26/numerics builds its
expectation from the analytic or hand-worked answer rather than from
the tool's loop (review sect. 4.9), and exits 0 when the tool agrees.
The core runs the fixtures of core tools; gabbro-passive runs the
three of its own tools (--passive) from the core checkout at its pin.

    tests/tools/test_fixtures.py --build <core build> [--passive <passive build>]
'''
import argparse
import subprocess
import sys
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / 'reviews' / '2026-09-26' / 'numerics'
PASSIVE  = ('f18', 'f19', 'f20')    # xcorr, ellipticity and hvsr, gabbro-passive's tools


def main():
    '''run the fixtures for one repository's tools.

    Returns:
        0 when every fixture agrees with its tool, 1 otherwise
    '''
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build',   required=True,
                    help='the core build directory, beside its python/')
    ap.add_argument('--passive', default=None,
                    help='the passive tools; runs the passive fixtures alone')
    a     = ap.parse_args()
    build = str(Path(a.build).resolve())
    names = sorted(p for p in FIXTURES.glob('f[0-9][0-9]_*.py')
                   if (p.name[:3] in PASSIVE) == (a.passive is not None))
    fails = []
    for p in names:
        argv = [sys.executable, '-B', str(p), '--build', build]
        if a.passive is not None:
            argv += ['--passive', str(Path(a.passive).resolve())]
        r    = subprocess.run(argv, capture_output=True, text=True)
        last = (r.stdout + r.stderr).strip().splitlines()[-1:] or ['']
        if r.returncode != 0:
            fails.append(p.name)
            print(f'  FAIL {p.name}: {last[0][:160]}', file=sys.stderr)
    print(f'fixtures: {len(names)} run, {len(fails)} failed', file=sys.stderr)
    return 1 if fails or not names else 0


if __name__ == '__main__':
    sys.exit(main())
