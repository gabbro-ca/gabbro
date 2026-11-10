#!/usr/bin/env python3
# check_commits: every commit an event adds is signed off and credits no AI assistant.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_commits: every commit an event adds is signed off and credits
no AI assistant.

The maintainer's rulings of 2026-09-26: merges need a sign-off and ci
checks pushes too, and no AI assistant is a user, author, or
co-author of a commit. Every commit the event introduces is checked,
merge commits included, and existing history is not: on a pull
request the commits in base..head; on a push those in before..after,
or, when before is all zeros (a new branch), those not reachable
from the default branch. A commit fails, by hash and subject, when
its message has no Signed-off-by line, or when its author, its
committer, or a Co-Authored-By trailer names an AI assistant. A
commit Dependabot authored needs no sign-off: it moves a pinned
version and nothing else, it cannot sign, and the maintainer who
merges it answers for it (docs/maintaining.md; ruled 2026-11-09).

    scripts/check_commits.py --pr BASE HEAD
    scripts/check_commits.py --push BEFORE AFTER [--default-branch main]
    scripts/check_commits.py --self-test
'''
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

## the DCO line, as CONTRIBUTING.md asks for it
SIGNED = re.compile(r'^Signed-off-by: .+ <.+@.+>\s*$', re.M)

## the one pattern for an AI assistant named as a commit's author,
## committer, or co-author; it enforces CONTRIBUTING.md's rule that
## no AI assistant is a user, author, or co-author of a commit. a
## name that is Claude alone, or Claude followed by a product or model
## word, or Anthropic's noreply address; a person who happens to be
## called Claude Dupont is not matched.
AI_NAME  = re.compile(r'^\s*claude(?:\s+(?:code|opus|sonnet|haiku|ai|\d\S*)\b.*)?\s*$',
                      re.I)
AI_EMAIL = re.compile(r'noreply@anthropic\.com', re.I)
COAUTHOR = re.compile(r'^co-authored-by:\s*(.*?)\s*(?:<([^>]*)>)?\s*$', re.I | re.M)

ZERO = re.compile(r'^0+$')

## Dependabot's address on github.com, the author of its commits and of
## the squash that merges one.
BOT = re.compile(r'^\d+\+dependabot\[bot\]@users\.noreply\.github\.com$',
                 re.I)


def git(*args, cwd=None):
    '''a git command's stdout, or a failure naming it.'''
    p = subprocess.run(['git', *args], cwd=cwd, capture_output=True,
                       text=True)
    if p.returncode != 0:
        raise SystemExit(f'check_commits: git {" ".join(args)}: '
                         f'{p.stderr.strip()}')
    return p.stdout


def is_ai(name, email):
    '''whether a name and address name an AI assistant.'''
    return bool(AI_NAME.match(name or '') or AI_EMAIL.search(email or ''))


def revisions(args, cwd=None):
    '''the commits the event introduces, merges included, oldest first.

    Args:
        args : the parsed arguments, --pr or --push
        cwd  : the repository

    Returns:
        list of commit hashes
    '''
    if args.pr:
        base, head = args.pr
        spec = [f'{base}..{head}']
    else:
        before, after = args.push
        if ZERO.match(before):
            spec = [after, '--not', f'{args.remote}/{args.default_branch}']
        else:
            spec = [f'{before}..{after}']
    return git('rev-list', '--reverse', *spec, cwd=cwd).split()


def problems(sha, cwd=None):
    '''what is wrong with one commit, as sentences; empty when nothing.

    Args:
        sha : the commit
        cwd : the repository

    Returns:
        list of str
    '''
    raw = git('show', '-s', '--format=%an%x00%ae%x00%cn%x00%ce%x00%B', sha,
              cwd=cwd)
    an, ae, cn, ce, body = raw.split('\0', 4)
    out = []
    if not SIGNED.search(body) and not BOT.match(ae):
        out.append('no Signed-off-by line')
    if is_ai(an, ae):
        out.append(f'the author is an AI assistant ({an} <{ae}>)')
    if is_ai(cn, ce):
        out.append(f'the committer is an AI assistant ({cn} <{ce}>)')
    for m in COAUTHOR.finditer(body):
        if is_ai(m.group(1), m.group(2)):
            out.append(f'a Co-Authored-By trailer names an AI assistant '
                       f'({m.group(0).strip()})')
    return out


def check(shas, cwd=None, lead='FAIL', out=None):
    '''print every failing commit; the count that failed.'''
    bad = 0
    for sha in shas:
        why = problems(sha, cwd)
        if why:
            bad += 1
            subject = git('show', '-s', '--format=%s', sha, cwd=cwd).strip()
            print(f'{lead} {sha[:12]} {subject}: {"; ".join(why)}',
                  file=out or sys.stderr)
    return bad


def self_test():
    '''a throwaway repository: an unsigned merge fails, a
    Co-Authored-By: Claude trailer fails, and a signed history with a
    signed merge and a human co-author named Claude passes.'''
    work = tempfile.mkdtemp(prefix='gb-commits-')
    env  = dict(os.environ, GIT_AUTHOR_NAME='A Tester',
                GIT_AUTHOR_EMAIL='tester@example.org',
                GIT_COMMITTER_NAME='A Tester',
                GIT_COMMITTER_EMAIL='tester@example.org')
    sign = '\n\nSigned-off-by: A Tester <tester@example.org>'

    def run(*args):
        p = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null',
                            '-c', 'commit.gpgsign=false', *args], cwd=work,
                           env=env, capture_output=True, text=True)
        if p.returncode != 0:
            raise SystemExit(f'check_commits self-test: git {args}: '
                             f'{p.stderr.strip()}')
        return p.stdout.strip()

    def commit(msg):
        run('commit', '-q', '--allow-empty', '-m', msg)
        return run('rev-parse', 'HEAD')

    def merge(branch, msg):
        run('merge', '-q', '--no-ff', branch, '-m', msg)
        return run('rev-parse', 'HEAD')

    run('init', '-q')
    run('symbolic-ref', 'HEAD', 'refs/heads/main')
    base = commit('base' + sign)
    run('checkout', '-q', '-b', 'side')
    commit('a signed change on a branch' + sign)
    run('checkout', '-q', 'main')
    commit('a signed change on main' + sign)
    head = merge('side', 'an unsigned merge')
    unsigned = check(revisions(argparse.Namespace(pr=(base, head)), work),
                     work, '  caught', sys.stdout)

    run('checkout', '-q', '-b', 'ai', base)
    ai = commit('a change credited to an assistant' + sign +
                '\nCo-Authored-By: Claude <noreply@anthropic.com>')
    credited = check(revisions(argparse.Namespace(pr=(base, ai)), work),
                     work, '  caught', sys.stdout)

    run('checkout', '-q', '-b', 'clean', base)
    run('checkout', '-q', '-b', 'clean-side')
    commit('a signed change with a human co-author' + sign +
           '\nCo-Authored-By: Claude Dupont <cd@example.org>')
    run('checkout', '-q', 'clean')
    commit('a signed change' + sign)
    env.update(GIT_AUTHOR_NAME='dependabot[bot]', GIT_AUTHOR_EMAIL=
               '49699333+dependabot[bot]@users.noreply.github.com')
    commit('ci: bump the actions group, unsigned as Dependabot commits are')
    env.update(GIT_AUTHOR_NAME='A Tester', GIT_AUTHOR_EMAIL='tester@example.org')
    good = merge('clean-side', 'a signed merge' + sign)
    clean = check(revisions(argparse.Namespace(pr=(base, good)), work),
                  work, '  wrongly caught', sys.stdout)

    shutil.rmtree(work, ignore_errors=True)
    ok = unsigned == 1 and credited == 1 and clean == 0
    print(f'check_commits self-test: an unsigned merge failed {unsigned} '
          f'commit (want 1), a Co-Authored-By: Claude trailer failed '
          f'{credited} (want 1), a signed history with a signed merge '
          f'and an unsigned Dependabot commit failed {clean} (want 0): '
          f'{"ok" if ok else "FAIL"}')
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    g  = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--pr', nargs=2, metavar=('BASE', 'HEAD'),
                   help='a pull request: the commits in BASE..HEAD')
    g.add_argument('--push', nargs=2, metavar=('BEFORE', 'AFTER'),
                   help='a push: the commits in BEFORE..AFTER, or, when '
                        'BEFORE is all zeros, those not on the default '
                        'branch')
    g.add_argument('--self-test', action='store_true',
                   help='prove the check fails on an unsigned merge and on '
                        'a Co-Authored-By: Claude trailer, and passes a '
                        'clean history')
    ap.add_argument('--default-branch', default='main',
                    help='the branch a new branch is measured against')
    ap.add_argument('--remote', default='origin',
                    help='the remote the default branch is read from')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    shas = revisions(args)
    bad  = check(shas)
    if bad:
        print(f'check_commits: {bad} of {len(shas)} commit(s) fail; sign '
              f'off with git commit -s and credit no AI assistant '
              f'(CONTRIBUTING.md)', file=sys.stderr)
        return 1
    print(f'ok: {len(shas)} commit(s) signed off, none crediting an AI '
          f'assistant.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
