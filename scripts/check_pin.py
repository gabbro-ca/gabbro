#!/usr/bin/env python3
# check_pin: say when a sibling's core pin is behind the core's latest release.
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
check_pin: say when a sibling's core pin is behind the core's latest
release.

Ruled by the maintainer 2026-12-01 on issue #189: a sibling takes the
core at a pinned commit, moves its pin at each core release and at
once for a security fix, and a check in its ci says when the pin is
behind the core's latest release (ADR 0014). The sibling's ci checks
the core out at the pin with its full history and tags (build-core),
so the answer is git's: the latest release is the highest tag
vX.Y.Z, and the pin is behind it when that release is not among the
pin's ancestors. Behind is said, as a warning in a ci log, and the
check passes; --strict makes it fail.

    scripts/check_pin.py --root <sibling> [--core <core checkout>] [--strict]
    scripts/check_pin.py --self-test
'''
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RELEASE = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')


def git(core, *args):
    '''(exit status, stdout stripped) of git in the core checkout.'''
    p = subprocess.run(['git', '-C', str(core), *args], capture_output=True, text=True)
    return p.returncode, p.stdout.strip()


def latest_release(core):
    '''the highest vX.Y.Z tag of the core checkout, or None.'''
    rc, out = git(core, 'tag', '--list', 'v*')
    tags = [t for t in out.split() if RELEASE.match(t)] if rc == 0 else []
    if not tags:
        return None
    return max(tags, key=lambda t: tuple(int(x) for x in RELEASE.match(t).groups()))


def verdict(core, pin_tag, pin_sha):
    '''
    Where the pin is against the latest release.

    Args:
        core    (Path): a core checkout with its history and tags
        pin_tag (str):  the tag the sibling's meta/CORE_PIN names
        pin_sha (str):  the sha beside it

    Returns:
        tuple: (behind, sentence); behind is True when the latest
        release is not an ancestor of the pin
    '''
    rel = latest_release(core)
    if rel is None:
        return False, f'the core has no release yet; the pin is {pin_tag}'
    rc, rel_sha = git(core, 'rev-parse', f'{rel}^{{commit}}')
    if rc != 0:
        return False, f'{rel} does not resolve in {core}'
    if rel_sha == pin_sha:
        return False, f'the pin {pin_tag} is the latest release, {rel}'
    rc, _ = git(core, 'merge-base', '--is-ancestor', rel_sha, pin_sha)
    if rc == 0:
        return False, f'the pin {pin_tag} holds the latest release, {rel}'
    if rc != 1:
        return False, f'{pin_sha[:12]} is not in {core}; cannot place the pin against {rel}'
    _, n = git(core, 'rev-list', '--count', f'{pin_sha}..{rel_sha}')
    return True, (f'the pin {pin_tag} is behind the latest release {rel} by {n} '
                  f'commit(s); move it (ADR 0014, the ruling of #189)')


def read_pin(root):
    '''(tag, sha) of a sibling's meta/CORE_PIN.'''
    fields = (Path(root) / 'meta' / 'CORE_PIN').read_text().split()
    if len(fields) != 2 or not re.fullmatch(r'[0-9a-f]{40}', fields[1]):
        raise ValueError(f'{root}/meta/CORE_PIN is one line, the tag and its 40-hex sha')
    return fields[0], fields[1]


def say(behind, sentence):
    '''one line; a warning annotation where github actions reads the log.'''
    if behind and os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::warning title=core pin::{sentence}')
    print(f'{"behind" if behind else "ok"}: {sentence}')


def self_test():
    '''a throwaway core with a release before, at and after the pin.'''
    work = Path(tempfile.mkdtemp(prefix='check-pin-'))
    env  = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
            'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}

    def run(*args):
        return subprocess.run(['git', '-C', str(work), *args], capture_output=True,
                              text=True, env=env, check=True).stdout.strip()

    run('init', '-q')
    shas = []
    for i in range(4):
        run('commit', '-q', '--allow-empty', '-m', f'c{i}')
        shas.append(run('rev-parse', 'HEAD'))
    run('checkout', '-q', '-b', 'side', shas[1])
    run('commit', '-q', '--allow-empty', '-m', 'side')
    side = run('rev-parse', 'HEAD')
    bad  = 0

    def case(what, pin, want):
        nonlocal bad
        got, sentence = verdict(work, 'pin-x', pin)
        bad += got != want
        print(f'{"ok  " if got == want else "FAIL"} {what}: {sentence}')

    case('no release: nothing behind', shas[1], False)
    run('tag', 'v0.1.0', shas[2])
    run('tag', 'v0.1.1rc1', shas[3])            # not a release by the pattern
    case('a pin before the release is behind', shas[1], True)
    case('a pin at the release is not', shas[2], False)
    case('a pin after the release is not', shas[3], False)
    case('a pin off the release line is behind', side, True)
    run('tag', 'v0.2.0', shas[0])
    run('tag', 'v0.10.0', shas[3])
    case('v0.10.0 is later than v0.2.0 and v0.1.0', shas[2], True)
    shutil.rmtree(work, ignore_errors=True)
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', help='the sibling tree, which holds meta/CORE_PIN')
    ap.add_argument('--core', help='the core checkout at the pin (default ROOT/build-core)')
    ap.add_argument('--strict', action='store_true', help='fail when the pin is behind')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.root:
        ap.error('--root is required')
    core = Path(args.core) if args.core else Path(args.root) / 'build-core'
    try:
        tag, sha = read_pin(args.root)
    except (OSError, ValueError) as exc:
        print(f'check_pin: {exc}', file=sys.stderr)
        return 2
    behind, sentence = verdict(core, tag, sha)
    say(behind, sentence)
    return 1 if behind and args.strict else 0


if __name__ == '__main__':
    sys.exit(main())
