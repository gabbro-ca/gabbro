#!/usr/bin/env python3
# the independent numerical fixtures of the 2026-09-26 review, run as a
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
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
Each fixture runs with a temp root of its own inside this run's, and
what a fixture that passes made is removed with it; a failing run
leaves the run's folder and names it (#207).

    tests/tools/test_fixtures.py --build <core build> [--passive <passive build>]
'''
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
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
    top   = Path(tempfile.mkdtemp(prefix='gb-fixtures-'))
    fails = []
    for p in names:
        argv = [sys.executable, '-B', str(p), '--build', build]
        if a.passive is not None:
            argv += ['--passive', str(Path(a.passive).resolve())]
        tmp  = tempfile.mkdtemp(prefix=f'{p.stem}-', dir=top)
        r    = subprocess.run(argv, capture_output=True, text=True,
                              env=dict(os.environ, TMPDIR=tmp))
        last = (r.stdout + r.stderr).strip().splitlines()[-1:] or ['']
        if r.returncode != 0:
            fails.append(p.name)
            print(f'  FAIL {p.name}: {last[0]}', file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f'fixtures: {len(names)} run, {len(fails)} failed'
          + (f'; left in {top}' if fails else ''), file=sys.stderr)
    if not fails:
        shutil.rmtree(top, ignore_errors=True)
    return 1 if fails or not names else 0


if __name__ == '__main__':
    sys.exit(main())
