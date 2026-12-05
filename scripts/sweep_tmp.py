#!/usr/bin/env python3
# sweep_tmp: remove the folders old suite runs left under the temp root.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
sweep_tmp: remove the folders old suite runs left under the temp root.

A suite removes what it made under the temp root once it passes, and
keeps it, naming it, when a check failed (#207). A kept folder was
never removed after that, and a run stopped by a signal or a timeout
skips its exit handlers and keeps everything, so on a machine that
runs the suites all day the temp root filled anyway (#389). This
sweep removes a folder directly under the temp root when its name is
one the suites give (gb-*, rsf-*, flow-*), it belongs to the user
running the sweep, and nothing in it has changed for --hours (24 by
default): a failed run's folder stays a day for reading. gb-worker-*
is the private cache of a live slurm step (flow/slurm.py)
and is never touched. Every suite target of the Makefile runs it
first; TMP_HOURS there sets the hours.

    scripts/sweep_tmp.py [--root DIR] [--hours H] [--dry-run]
    scripts/sweep_tmp.py --self-test
'''
import argparse
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

NAMES = re.compile(r'(gb|rsf|flow)-')
KEEP  = re.compile(r'gb-worker-')


def newest(path):
    '''the latest mtime of the folder and anything below it, links
    read as links.'''
    t = path.lstat().st_mtime
    for top, dirs, files in os.walk(path):
        for name in dirs + files:
            try:
                t = max(t, os.lstat(os.path.join(top, name)).st_mtime)
            except OSError:
                pass
    return t


def stale(root, hours, now=None):
    '''the folders directly under root a sweep would remove.'''
    now = time.time() if now is None else now
    uid = os.getuid()
    out = []
    for p in sorted(Path(root).iterdir()):
        if not NAMES.match(p.name) or KEEP.match(p.name):
            continue
        try:
            st = p.lstat()
        except OSError:
            continue
        if not p.is_dir() or p.is_symlink() or st.st_uid != uid:
            continue
        if now - newest(p) > hours * 3600:
            out.append(p)
    return out


def sweep(root, hours, dry=False):
    '''remove the stale folders; the count and the bytes removed.'''
    n, size = 0, 0
    for p in stale(root, hours):
        for top, _, files in os.walk(p):
            for name in files:
                try:
                    size += os.lstat(os.path.join(top, name)).st_size
                except OSError:
                    pass
        if not dry:
            shutil.rmtree(p, ignore_errors=True)
        n += 1
    return n, size


def self_test():
    '''old and fresh folders of each kind under a scratch root.'''
    root = Path(tempfile.mkdtemp(prefix='sweep-self-'))
    try:
        old = time.time() - 48 * 3600
        for name in ('gb-review-a', 'rsf-golden-b', 'flow-bench-c',
                     'gb-worker-d', 'tmpabc', 'other-e', 'gb-fresh-f',
                     'gb-deep-g'):
            (root / name).mkdir()
            (root / name / 'x').write_text('x')
            os.utime(root / name / 'x', (old, old))
            os.utime(root / name, (old, old))
        ## a fresh file deep in an old folder keeps the folder
        (root / 'gb-deep-g' / 'sub').mkdir()
        (root / 'gb-deep-g' / 'sub' / 'y').write_text('y')
        os.utime(root / 'gb-deep-g', (old, old))
        os.utime(root / 'gb-fresh-f', None)
        (root / 'gb-file-h').write_text('a file, not a folder')
        os.utime(root / 'gb-file-h', (old, old))
        want = {'gb-review-a', 'rsf-golden-b', 'flow-bench-c'}
        got  = {p.name for p in stale(root, 24)}
        if got != want:
            print(f'sweep_tmp: self-test FAIL, would remove {sorted(got)}, '
                  f'want {sorted(want)}', file=sys.stderr)
            return 1
        sweep(root, 24)
        left = {p.name for p in root.iterdir()}
        if left & want or len(left) != 6:
            print(f'sweep_tmp: self-test FAIL, left {sorted(left)}', file=sys.stderr)
            return 1
        print('sweep_tmp: self-test ok')
        return 0
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0].strip())
    ap.add_argument('--root',      default=tempfile.gettempdir())
    ap.add_argument('--hours',     type=float, default=24.0)
    ap.add_argument('--dry-run',   action='store_true')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    n, size = sweep(args.root, args.hours, args.dry_run)
    if n:
        verb = 'would remove' if args.dry_run else 'removed'
        noun = 'folder' if n == 1 else 'folders'
        print(f'sweep_tmp: {verb} {n} {noun} ({size / 2**20:.0f} MB) '
              f'unchanged for {args.hours:g} h under {args.root}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
