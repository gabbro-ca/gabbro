#!/usr/bin/env python3
# a test adapter, not part of the product: tests/tools/test_reference.py against the mixed build, held to the departures the port makes on purpose.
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
    python3 rust/compat/check_reference.py --build <mixed dir>

runs the reference suite and compares the checks that fail with the
ones listed in departures.txt beside this file. a failure not listed
is a regression, and a listed one that passes (unless it is marked as
one that may) means the list is stale:
either way the run fails, so the list always says exactly where the
port leaves the C tools. under --only, which skips most of them, only
a new failure counts. the suite's own output passes through.
'''
import platform
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent.parent / 'tests' / 'tools' / 'test_reference.py'
FAIL = re.compile(r'^FAIL (.*)$')
## the platform a departures line may name, as linux-aarch64 or darwin-arm64
HERE_ON = f'{sys.platform}-{platform.machine().lower()}'
TOTAL = re.compile(r'^test_reference: \d+ checks, \d+ failed')


def shim():
    '''the shim beside this file (gb, which has no .py) as a module, for
    its list of ported tools and its mapping of C's keys'''
    import importlib.util
    from importlib.machinery import SourceFileLoader
    loader = SourceFileLoader('gb_shim', str(HERE / 'gb'))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('gb_shim', loader))
    loader.exec_module(mod)
    return mod


def listed(name='departures.txt'):
    '''the departures in `name` beside this file, one check name a line,
    and a line that starts # for the reason (a # later in a line is the
    check's own, as in "issue #270"): the ones that must fail, and the
    ones ("? " in front) that may. a line that starts "@<platform> "
    counts on that platform alone'''
    must, may = set(), set()
    text = (HERE / name).read_text(encoding='utf-8')
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith('#'):
            continue
        if s.startswith('@'):
            on, _, s = s[1:].partition(' ')
            if on != HERE_ON:
                continue
            s = s.strip()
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
    failed, finished = set(), False
    for line in p.stdout:
        sys.stdout.write(line)
        m = FAIL.match(line.rstrip('\n'))
        if m:
            failed.add(m.group(1))
        finished = finished or bool(TOTAL.match(line))
    rc = p.wait()
    ## a traceback exits 1 as failures do, so the suite has finished only
    ## when it has printed its totals
    if not finished:
        print(f'check_reference: the suite stopped before its totals (exit code {rc})')
        return rc or 2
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
