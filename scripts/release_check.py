#!/usr/bin/env python3
# release_check: what a tag must be before the release workflow builds it.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
release_check: what a tag must be before the release workflow builds it.

A release tag is vMAJOR.MINOR.PATCH and names the version the tree
already carries (scripts/check_version.py holds the copies to
src/libgb/include/gb/version.h), so a tree between releases, whose
version ends in .devN, is refused until scripts/set_version.py writes
the release into it; the tagged commit is on main; no
CLAUDE.md is in the tree (PLAN.md phase 10); and HISTORY.md's
Releases section has the tag's entry, whose text is the release's
notes (docs/versioning.md sect. 6 puts deprecations there).

    scripts/release_check.py --tag v0.1.0 [--notes FILE] [--main REF]
    scripts/release_check.py --self-test
'''
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_version                                    # noqa: E402
import set_version                                      # noqa: E402

repo_root = Path(__file__).resolve().parent.parent

TAG      = re.compile(r'^v(\d+)\.(\d+)\.(\d+)$')
RELEASES = '## Releases'
ENTRY    = re.compile(r'^- (v\d+\.\d+\.\d+) \((\d{4}-\d{2}-\d{2})\): ')


def notes(root, tag):
    '''the tag's entry in HISTORY.md's Releases section, its first line
    and every indented line under it, or None.'''
    text = (root / 'HISTORY.md').read_text()
    if RELEASES not in text:
        return None
    body = text.split(RELEASES, 1)[1].split('\n## ', 1)[0]
    out  = None
    for line in body.splitlines():
        m = ENTRY.match(line)
        if m:
            if out is not None:
                break
            if m.group(1) == tag:
                out = [line[2:]]
        elif out is not None and (line.startswith('  ') or not line):
            out.append(line[2:])
        elif out is not None:
            break
    return '\n'.join(out).strip() if out else None


def on_main(root, ref):
    '''1 when HEAD is reachable from ref, 0 when not, None when git
    cannot say (ref unknown).'''
    r = subprocess.run(['git', 'merge-base', '--is-ancestor', 'HEAD', ref],
                       cwd=root, capture_output=True)
    return {0: 1, 1: 0}.get(r.returncode)


def check(root, tag, main_ref='origin/main', git=True):
    '''the list of reasons the tag cannot be released; empty when it can.'''
    bad = []
    if not TAG.match(tag):
        bad.append(f'{tag}: a release tag is vMAJOR.MINOR.PATCH')
    got   = check_version.versions(root)
    have  = got[check_version.SOURCE]
    parts = check_version.split(have)
    if parts and parts[1]:
        base = '.'.join(map(str, parts[0]))
        bad.append(f'the tree carries {have}, a version between releases; '
                   f'scripts/set_version.py {base} writes the release '
                   f'first (docs/maintaining.md, Each release)')
    elif any(v != have for v in got.values()):
        bad.append(f'the version copies disagree: {got}')
    if tag != f'v{have}':
        bad.append(f'{tag} names a version the tree does not carry: '
                   f'{check_version.SOURCE} says {have}')
    if (root / 'CLAUDE.md').exists():
        bad.append('CLAUDE.md is in the tree; it does not ship (PLAN.md '
                   'phase 10)')
    if notes(root, tag) is None:
        bad.append(f'HISTORY.md has no entry for {tag} under "{RELEASES}"; '
                   f'add "- {tag} (YYYY-MM-DD): ..." first')
    if git:
        state = on_main(root, main_ref)
        if state != 1:
            bad.append(f'the tagged commit is not on {main_ref}'
                       if state == 0 else f'git cannot find {main_ref}')
    return bad


def self_test():
    '''a copy of the tree, released as the version it carries, passes
    on a fake entry, and each defect is caught on its own.'''
    work = Path(tempfile.mkdtemp(prefix='gb-release-'))
    rels = list(check_version.COPIES) + ['HISTORY.md', 'meta/project.toml']
    for rel in rels:
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(repo_root / rel, work / rel)
    ## the copy is released as the tree's next release, when the tree
    ## is between releases, and as itself when it is one
    nums, dev = check_version.split(check_version.versions(work)[check_version.SOURCE])
    ver  = '.'.join(map(str, nums))
    dver = f'{nums[0]}.{nums[1] + 1}.0.dev0'
    set_version.write(work, ver)
    tag  = f'v{ver}'
    hist = work / 'HISTORY.md'
    text = hist.read_text()
    if RELEASES not in text:
        text = text.replace('## Events', f'{RELEASES}\n\n## Events', 1)
    text = text.replace(RELEASES, f'{RELEASES}\n\n- {tag} (2026-11-09): '
                        f'the notes.\n  - a second line.\n', 1)
    hist.write_text(text)

    results = {'clean': check(work, tag, git=False)}
    results['notes'] = notes(work, tag)
    results['form']  = check(work, 'release-1', git=False)
    results['other'] = check(work, 'v9.9.9', git=False)
    (work / 'CLAUDE.md').write_text('x')
    results['claude'] = check(work, tag, git=False)
    (work / 'CLAUDE.md').unlink()
    hist.write_text(text.replace(f'- {tag} (', '- v0.0.9 ('))
    results['entry'] = check(work, tag, git=False)
    hist.write_text(text)
    set_version.write(work, dver)
    results['dev']   = check(work, f'v{dver.rsplit(".", 1)[0]}', git=False)
    shutil.rmtree(work, ignore_errors=True)

    ok = (results['clean'] == []
          and results['notes'] == 'v' + ver + ' (2026-11-09): the notes.\n'
                                  '- a second line.'
          and len(results['form']) == 3
          and len(results['other']) == 2
          and len(results['claude']) == 1
          and len(results['entry']) == 1
          and len(results['dev']) == 3
          and 'between releases' in results['dev'][0]
          and on_main(repo_root, 'HEAD') == 1)
    if ok:
        print('ok: self-test: a tag of the carried version passes; a bad '
              'form, another version, a CLAUDE.md, a missing entry and a '
              'tree between releases each fail, and the notes read whole.')
        return 0
    print(f'self-test failed: {results}', file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--tag')
    ap.add_argument('--notes', help='write the release notes here')
    ap.add_argument('--main', default='origin/main',
                    help='the ref the tagged commit must be on')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.tag:
        ap.error('--tag is required')
    bad = check(repo_root, args.tag, args.main)
    for b in bad:
        print(f'FAIL {b}', file=sys.stderr)
    if bad:
        return 1
    if args.notes:
        Path(args.notes).write_text(notes(repo_root, args.tag) + '\n')
    print(f'ok: {args.tag} is the version the tree carries, on '
          f'{args.main}, with its HISTORY.md entry and no CLAUDE.md.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
