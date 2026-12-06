#!/usr/bin/env python3
# check_python_floor: a script of scripts/ under a python older than 3.11 stops with one sentence, not a traceback.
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
check_python_floor: a script of scripts/ under a python older than 3.11 stops with one sentence, not a traceback.

The scripts read toml with tomllib, which python carries from 3.11.
Where python3 is older (3.9 is the system's on macOS and on Rocky 9),
each stopped at its import line with a four-line traceback that named
a module and not a version (#301). Each now imports tomllib in a try
that stops it with one sentence naming the version it needs and the
one it was given. This gate holds that three ways:

1. every script of scripts/ that imports tomllib does so in the guard;
2. each such script, run by this python with tomllib withheld, exits 1
   with the one sentence and no traceback;
3. each such script, run by an older python where the machine has one
   (python 3.9 or 3.10: /usr/bin/python3, python3.10, python3.9), does
   the same. With none it says so and passes.

    scripts/check_python_floor.py                  the three checks
    scripts/check_python_floor.py --python PATH    use PATH as the older python
'''
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

GUARD_RE = re.compile(r'^try:\n    import tomllib\nexcept ModuleNotFoundError:\n', re.M)
SAID_RE  = re.compile(r'^(\S+\.py): needs python 3\.11 or newer, which carries '
                      r'tomllib; this is python (\S+)$')
OLDER    = ('/usr/bin/python3', 'python3.10', 'python3.9')

## run a script with tomllib withheld, as an older python would lack it
WITHHELD = ('import runpy, sys\n'
            'sys.modules["tomllib"] = None\n'
            'path = sys.argv[1]\n'
            'sys.argv = [path, "--help"]\n'
            'runpy.run_path(path, run_name="__main__")\n')


def importers():
    '''
    The scripts of scripts/ that import tomllib, and those that do it
    outside the guard.

    Returns:
        (tuple): the paths that import it, the paths that do it unguarded
    '''
    found, bare = [], []
    for p in sorted((repo_root / 'scripts').glob('*.py')):
        text = p.read_text()
        if not re.search(r'^\s*import tomllib\b', text, re.M):
            continue
        found.append(p)
        if not GUARD_RE.search(text):
            bare.append(p)
    return found, bare


def said(proc, want_version=None):
    '''
    Whether a run stopped as the guard stops it.

    Args:
        proc         (CompletedProcess): the run
        want_version (str): the version the sentence must name, if any

    Returns:
        (str): '' when it did, else what was wrong
    '''
    err = proc.stderr.strip()
    if proc.returncode != 1:
        return f'exit {proc.returncode}, not 1'
    if 'Traceback' in err:
        return 'a traceback'
    lines = err.splitlines()
    if len(lines) != 1:
        return f'{len(lines)} lines on stderr, not one'
    m = SAID_RE.match(lines[0])
    if not m:
        return f'the sentence reads {lines[0]!r}'
    if want_version and m.group(2) != want_version:
        return f'it names python {m.group(2)}, not {want_version}'
    return ''


def older_python(given):
    '''
    An interpreter of python 3.9 or 3.10, the given one or the first of
    OLDER that the machine has.

    Args:
        given (str): a path from --python, or None

    Returns:
        (tuple): (path, version), or (None, None) when there is none
    '''
    for cand in ([given] if given else OLDER):
        path = shutil.which(cand)
        if not path:
            continue
        p = subprocess.run([path, '-c', 'import platform; '
                            'print(platform.python_version())'],
                           capture_output=True, text=True)
        version = p.stdout.strip()
        parts   = tuple(int(x) for x in version.split('.')[:2] if x.isdigit())
        if p.returncode == 0 and (3, 9) <= parts < (3, 11):
            return path, version
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--python', help='an older python to run the scripts with')
    args = ap.parse_args()

    fails = []
    found, bare = importers()
    for p in bare:
        fails.append(f'{p.name}: imports tomllib outside the guard')
    if not found:
        fails.append('no script of scripts/ imports tomllib: the gate has nothing to hold')

    for p in found:
        run = subprocess.run([sys.executable, '-B', '-c', WITHHELD, str(p)],
                             capture_output=True, text=True, cwd=repo_root)
        why = said(run)
        if why:
            fails.append(f'{p.name} with tomllib withheld: {why}')

    old, version = older_python(args.python)
    if old is None:
        print('check_python_floor: no python 3.9 or 3.10 on this machine; the '
              'run under an older python is skipped')
    else:
        for p in found:
            run = subprocess.run([old, '-B', str(p), '--help'],
                                 capture_output=True, text=True, cwd=repo_root)
            why = said(run, version)
            if why:
                fails.append(f'{p.name} under {old} ({version}): {why}')

    for f in fails:
        print(f'FAIL {f}', file=sys.stderr)
    if fails:
        return 1
    older = f'and under python {version} ({old})' if old else 'and no older python here'
    print(f'ok: {len(found)} scripts import tomllib in the guard; each stops in '
          f'one sentence with tomllib withheld, {older}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
