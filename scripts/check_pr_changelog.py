#!/usr/bin/env python3
# check_pr_changelog: a pull request's description carries the changelog its release notes are built from.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_pr_changelog: a pull request's description carries the
changelog its release notes are built from.

The description has a "## Changelog" section (the pull request
template puts one there) holding at least one bullet, each opening
with a category and a colon, or the single bullet "none" when nothing
a user sees changes:

    ## Changelog

    - added: `gb foo` stacks traces by offset
    - fixed **breaking**: `gb bar` reads o2 as metres, not kilometres

The categories are those of a release's notes (docs/maintaining.md):
added, changed, deprecated, removed, fixed, security. "**breaking**"
after the category marks a change that breaks something written
against the last release (docs/versioning.md). HTML comments, which
the template's hints are, do not count.

    PR_BODY="..." scripts/check_pr_changelog.py
    scripts/check_pr_changelog.py --file body.md
    scripts/check_pr_changelog.py --self-test
'''
import argparse
import os
import re
import sys

CATEGORIES = ('added', 'changed', 'deprecated', 'removed', 'fixed',
              'security')
BULLET     = re.compile(r'^\s*[-*]\s+(.*\S)\s*$')
ENTRY      = re.compile(r'^(' + '|'.join(CATEGORIES) +
                        r')(\s+\*\*breaking\*\*)?\s*:\s*\S')
HEADING    = re.compile(r'^#{1,6}\s')

HINT = ('add a "## Changelog" section to the pull request description '
        'with one bullet per change a user sees, each opening with ' +
        ', '.join(CATEGORIES) + ' and a colon (for example '
        '"- fixed: gb window keeps the last sample"), or the single '
        'bullet "- none"')


def section(body):
    '''the lines of the Changelog section, comments removed, or None.'''
    body  = re.sub(r'<!--.*?-->', '', body or '', flags=re.S)
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if re.match(r'^#{1,6}\s+changelog\s*$', line.strip(), re.I):
            out = []
            for rest in lines[i + 1:]:
                if HEADING.match(rest):
                    break
                out.append(rest)
            return out
    return None


def problems(body):
    lines = section(body)
    if lines is None:
        return ['no "## Changelog" section']
    bullets = [m.group(1) for m in map(BULLET.match, lines) if m]
    if not bullets:
        return ['the Changelog section has no bullet']
    if [b.lower() for b in bullets] == ['none']:
        return []
    bad = [b for b in bullets if not ENTRY.match(b)]
    return [f'"- {b}" does not open with a category and a colon'
            for b in bad]


def self_test():
    cases = {
        'ok':        ('## Changelog\n\n- added: a tool\n- fixed: a bug\n', 0),
        'breaking':  ('## Changelog\n- changed **breaking**: o2 in m\n', 0),
        'none':      ('## Changelog\n<!-- hint -->\n- none\n', 0),
        'later':     ('## Description\nx\n## Changelog\n- added: y\n'
                      '## Checklist\n- [ ] z\n', 0),
        'missing':   ('## Description\njust words\n', 1),
        'empty':     ('## Changelog\n<!-- - added: a hint, not a bullet -->\n', 1),
        'nocat':     ('## Changelog\n- made it faster\n', 1),
        'none_plus': ('## Changelog\n- none\n- added: x\n', 1),
        'nobody':    (None, 1),
    }
    bad = {k: problems(b) for k, (b, n) in cases.items()
           if bool(problems(b)) != bool(n)}
    if bad:
        print(f'self-test failed: {bad}', file=sys.stderr)
        return 1
    print(f'ok: self-test: {len(cases)} descriptions, each passed or '
          f'refused as it should be.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--file', help='read the description from a file '
                                   'rather than $PR_BODY')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    body = (open(args.file).read() if args.file
            else os.environ.get('PR_BODY', ''))
    bad = problems(body)
    for b in bad:
        print(f'FAIL {b}', file=sys.stderr)
    if bad:
        print(HINT, file=sys.stderr)
        return 1
    print('ok: the description carries its changelog.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
