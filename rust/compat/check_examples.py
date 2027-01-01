#!/usr/bin/env python3
# the ported tools' tool.toml examples against the mixed build, held to the departures the port makes on purpose.
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the ported tools' tool.toml examples against the mixed build, held to
the departures the port makes on purpose.

    python3 rust/compat/check_examples.py --build <mixed dir>

runs scripts/test_examples.py for each tool the shim (rust/compat/gb)
sends to rust, and compares the examples that fail with the ones listed
in example-departures.txt beside this file, as check_reference.py does
for the reference suite: a failure not listed, or a listed one that
passes (unless marked as one that may), fails the run. the runner's
own output passes through. ADR 0078 point 5.
'''
import argparse
import re
import subprocess
import sys

from check_reference import HERE, listed, shim

RUNNER = HERE.parent.parent / 'scripts' / 'test_examples.py'
FAIL = re.compile(r'^FAIL (\S+: .*)$')
TOTAL = re.compile(r'^examples: \d+ run, \d+ failed')


def ported():
    '''the tools the shim sends to rust'''
    return sorted(shim().PORTED)


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', required=True, help='the mixed build directory')
    args = ap.parse_args()
    must, may = listed('example-departures.txt')
    failed, rc = set(), 0
    for tool in ported():
        p = subprocess.Popen([sys.executable, '-B', str(RUNNER), '--build', args.build, '--tool', tool],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace')
        finished = False
        for line in p.stdout:
            sys.stdout.write(line)
            m = FAIL.match(line.rstrip('\n'))
            if m:
                failed.add(m.group(1))
            finished = finished or bool(TOTAL.match(line))
        code = p.wait()
        if not finished or code not in (0, 1):
            print(f'check_examples: {tool}\'s examples stopped before their totals (exit code {code})')
            rc = rc or code or 2
    new = sorted(failed - must - may)
    gone = sorted(must - failed)
    for name in new:
        print(f'check_examples: a new failure: {name}')
    for name in gone:
        print(f'check_examples: listed in example-departures.txt, and now passes: {name}')
    if rc:
        return rc
    if new or gone:
        return 1
    print(f'check_examples: {len(failed)} failed, each a listed departure')
    return 0


if __name__ == '__main__':
    sys.exit(main())
