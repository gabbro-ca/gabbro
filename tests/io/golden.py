#!/usr/bin/env python3
# gbin's report over the synthetic corpus, held to a committed baseline.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
gbin's report over the synthetic corpus, held to a committed baseline.

The phase 1 exit criterion is that gbin agrees with the reference
tool over a real corpus: on values, since ADR 0006 as amended
2026-09-03 has gbin print every digit positionally where the
reference prints six with %g (scripts/parity_in.py). It can only be
measured locally: the corpus is user data and the reference binary
is not a build dependency (PLAN sect. 5.5). So the criterion had no
defence in ci at all; gbin could regress and nothing would notice
until a human reran the parity script by hand.

This is the defence. tests/io/golden/ holds gbin's exact text output
over the synthetic corpus in synth.py, and this script regenerates the
corpus and compares byte for byte against that baseline. The goldens
are our own tool's output, recorded with --record and checked locally
against the reference binary with --reference (which now differs in
spelling wherever a value has more than six digits, and in nothing
else) before being committed. Program output is not covered by the
program's copyright (CLEANROOM sect. 2), and nothing here reads or
ships reference output in any case.

    tests/io/golden.py --build build-make              compare (ci)
    tests/io/golden.py --build build-make --record     rewrite baselines
    tests/io/golden.py --reference <reference binary>  hold the goldens
                                                       to the reference

Each tool is run with the file on stdin from inside the corpus
directory, which keeps every byte of the report path-independent.
'''
import argparse
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'golden: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import synth                                                  # noqa: E402

GOLDEN = HERE / 'golden'

## the files that did not match their golden, or would not record
fails = []


def report(tool, path):
    '''one tool's report over one file, bytes, path-independent.'''
    with open(path, 'rb') as fin:
        p = subprocess.run([str(tool)], stdin=fin, capture_output=True,
                           timeout=60, cwd=path.parent,
                           env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
    return p.returncode, p.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--record', action='store_true',
                    help='rewrite the baselines from the current gbin')
    ap.add_argument('--reference', default=None,
                    help='compare this binary against the goldens instead')
    ap.add_argument('--workdir', default=None,
                    help='where the synthetic files go (default: a fresh '
                         'temporary directory, never a fixed /tmp path '
                         'two runs on one machine would share)')
    args = ap.parse_args()
    if args.workdir is None:
        args.workdir = tempfile.mkdtemp(prefix='rsf-golden-')
        atexit.register(tidy, args.workdir)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'golden: keeps the datapath {GB_DATAPATH_DIR}')

    ## absolute, because report() runs it from the corpus directory.
    ## absolute() rather than resolve(): gbin is a symlink onto the
    ## multicall launcher, and following it would break argv[0] dispatch.
    tool = (Path(args.reference) if args.reference
            else Path(args.build) / 'gbin').absolute()
    if not tool.exists():
        print(f'{tool} does not exist; run make first', file=sys.stderr)
        return 77

    names = synth.write_corpus(args.workdir)

    if args.record:
        GOLDEN.mkdir(exist_ok=True)
        for name in names:
            rc, out = report(tool, Path(args.workdir) / name)
            if rc != 0 or not out.strip():
                print(f'refusing to record {name}: rc={rc}, '
                      f'{len(out)} bytes', file=sys.stderr)
                fails.append(name)
                return 1
            (GOLDEN / f'{name}.txt').write_bytes(out)
            print(f'recorded {name}')
        return 0

    total = ok = 0
    for name in names:
        total += 1
        want_path = GOLDEN / f'{name}.txt'
        if not want_path.exists():
            print(f'MISSING {name}: no golden; run --record')
            fails.append(name)
            continue
        want = want_path.read_bytes()
        rc, got = report(tool, Path(args.workdir) / name)
        if rc != 0:
            print(f'FAIL  {name}: exit {rc}')
            fails.append(name)
            continue
        if got != want:
            print(f'DIFF  {name}')
            fails.append(name)
            for x, y in zip(got.decode(errors='replace').splitlines(),
                            want.decode(errors='replace').splitlines()):
                if x != y:
                    print(f'        got  {x!r}')
                    print(f'        want {y!r}')
            continue
        ok += 1

    label = args.reference or 'gbin'
    print(f'\ngolden: {total} files, {ok} match ({label})')
    return 0 if ok == total else 1


if __name__ == '__main__':
    sys.exit(main())
