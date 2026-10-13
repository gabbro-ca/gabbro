#!/usr/bin/env python3
# check_history: every commit line of HISTORY.md names a commit in the history of HEAD.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_history: every commit line of HISTORY.md names a commit in the history of HEAD.

The post-commit hook writes a commit's sha into HISTORY.md when the
commit is made; a rebase or an amend afterwards gives the commit a new
sha and leaves the line naming one that main never carries (0bd3169
for 7d9cc6b, found by hand on 2026-10-12). This gate reads each line
of the Commits section, `- `SHA` (DATE) SUBJECT`, and fails on a sha
that is no commit reachable from HEAD, naming the line and, where one
commit reachable from HEAD has the line's subject, the sha it should
read. The subject itself is not held to the commit's: a few lines
annotate or reword theirs on purpose. It needs the full history (ci's
checkout takes fetch-depth: 0).

    scripts/check_history.py              HISTORY.md against HEAD
    scripts/check_history.py --self-test  a stale sha fails, and is named
'''
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

LINE_RE = re.compile(r'^- `([0-9a-f]{7,40})` \((\d{4}-\d\d-\d\d)\) (.*)$')
MARKER  = '<!-- commits: newest first; the post-commit hook inserts below this line -->'


def reachable(root, rev='HEAD'):
    '''{full sha: subject} for every commit reachable from rev.'''
    out = subprocess.run(['git', '-C', str(root), 'log', '--format=%H %s', rev],
                         capture_output=True, text=True, check=True).stdout
    return dict(l.split(' ', 1) if ' ' in l else (l, '')
                for l in out.splitlines())


def commit_lines(text):
    '''(line number, sha, subject) for each commit line under the marker.'''
    lines = text.splitlines()
    try:
        start = lines.index(MARKER) + 1
    except ValueError:
        return None
    out = []
    for i, l in enumerate(lines[start:], start + 1):
        m = LINE_RE.match(l)
        if m:
            out.append((i, m.group(1), m.group(3)))
    return out


def check(text, commits):
    '''the problems of one HISTORY.md text against {sha: subject}.'''
    rows = commit_lines(text)
    if rows is None:
        return ['HISTORY.md has no commits marker'], 0
    by_subject = {}
    for sha, subj in commits.items():
        by_subject.setdefault(subj, []).append(sha)
    shas = sorted(commits)
    bad  = []
    for i, sha, subj in rows:
        i_lo = _bisect(shas, sha)
        if i_lo < len(shas) and shas[i_lo].startswith(sha):
            continue
        cand = by_subject.get(subj, [])
        hint = (f'; the commit with this subject is {cand[0][:len(sha)]}'
                if len(cand) == 1 else '')
        bad.append(f'HISTORY.md:{i}: {sha} is no commit in the history '
                   f'of HEAD{hint}')
    return bad, len(rows)


def _bisect(shas, prefix):
    lo, hi = 0, len(shas)
    while lo < hi:
        mid = (lo + hi) // 2
        if shas[mid] < prefix:
            lo = mid + 1
        else:
            hi = mid
    return lo


def self_test():
    commits = reachable(repo_root)
    text    = (repo_root / 'HISTORY.md').read_text()
    ok      = not check(text, commits)[0]
    count = {}
    for subj in commits.values():
        count[subj] = count.get(subj, 0) + 1
    head, subj = next((h, s) for h, s in commits.items() if count[s] == 1)
    stale = 'f' * 7 if not any(s.startswith('f' * 7) for s in commits) else '0' * 7
    with tempfile.TemporaryDirectory(prefix='gb-history-') as work:
        bad_text = text.replace(MARKER, f'{MARKER}\n- `{stale}` (2026-01-01) {subj}', 1)
        (Path(work) / 'HISTORY.md').write_text(bad_text)
        bad = check((Path(work) / 'HISTORY.md').read_text(), commits)[0]
    named = (len(bad) == 1 and stale in bad[0] and head[:7] in bad[0])
    if ok and named:
        print('ok: self-test: HISTORY.md passes, and a stale sha fails with '
              'the sha its subject names.')
        return 0
    print(f'self-test failed: tree passes {ok}, stale line {bad}', file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    bad, n = check((repo_root / 'HISTORY.md').read_text(), reachable(repo_root))
    for b in bad:
        print(f'FAIL {b}', file=sys.stderr)
    if bad:
        return 1
    print(f'ok: {n} commit lines of HISTORY.md name commits in the history of HEAD.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
