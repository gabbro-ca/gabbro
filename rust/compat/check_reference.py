#!/usr/bin/env python3
# a test adapter, not part of the product: tests/tools/test_reference.py
# against the mixed build, held to the departures the port makes on purpose.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
    python3 rust/compat/check_reference.py --build <mixed dir>

runs the reference suite and compares the checks that fail with the
ones listed in departures.txt beside this file. a failure not listed
is a regression, and a listed one that passes (unless it is marked as
one that may) means the list is stale:
either way the run fails, so the list always says exactly where the
port leaves the C tools. under --only, which skips most of them, only
a new failure counts. the suite's own output passes through.
'''
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent.parent / 'tests' / 'tools' / 'test_reference.py'
FAIL = re.compile(r'^FAIL (.*)$')


def listed():
    '''the departures, one check name a line, # for the reason: the
    ones that must fail, and the ones ("? " in front) that may'''
    must, may = set(), set()
    text = (HERE / 'departures.txt').read_text(encoding='utf-8')
    for ln in text.splitlines():
        s = ln.split('#', 1)[0].strip()
        if s.startswith('? '):
            may.add(s[2:].strip())
        elif s:
            must.add(s)
    return must, may


def main():
    must, may = listed()
    p = subprocess.Popen([sys.executable, '-B', str(SUITE)] + sys.argv[1:],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding='utf-8', errors='replace')
    failed = set()
    for line in p.stdout:
        sys.stdout.write(line)
        m = FAIL.match(line.rstrip('\n'))
        if m:
            failed.add(m.group(1))
    rc = p.wait()
    ## a run narrowed by --only skips most departures, so only new
    ## failures count there
    new = sorted(failed - must - may)
    gone = [] if '--only' in sys.argv else sorted(must - failed)
    for name in new:
        print(f'check_reference: a new failure: {name}')
    for name in gone:
        print(f'check_reference: listed in departures.txt, and now passes: {name}')
    if rc not in (0, 1):
        print(f'check_reference: the suite stopped with exit code {rc}')
        return rc
    if new or gone:
        return 1
    print(f'check_reference: {len(failed)} failed, each a listed departure')
    return 0


if __name__ == '__main__':
    sys.exit(main())
