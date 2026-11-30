#!/usr/bin/env python3
# sync_labels: the repository's issue and pull-request labels, kept here and pushed with gh.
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
sync_labels: the repository's issue and pull-request labels, kept
here and pushed with gh.

The list below is the record; .github/workflows/housekeeping.yml runs
this on every push to main that changes it, and the maintainer can
run it by hand. A label is created, or its colour and description
set; a label not listed is left alone. docs/maintaining.md says what
each is for.

    scripts/sync_labels.py [--repo OWNER/NAME] [--dry-run]
'''
import argparse
import subprocess
import sys

## name, colour, what it means
LABELS = [
    ('ready_for_review', '0e8a16', 'the author says it is done: the maintainer reviews and merges'),
    ('wip',              'fbca04', 'work in progress: not ready for review'),
    ('breaking',         'b60205', 'breaks something written against the last release (docs/versioning.md)'),
    ('bug',              'd73a4a', 'something does what it should not'),
    ('documentation',    '0075ca', 'the docs, the site, or the tutorials'),
    ('dependencies',     '0366d6', "Dependabot's monthly update of the pinned actions"),
    ('good first issue', '7057ff', 'a small, well-described first contribution'),
    ('help wanted',      '008672', 'the maintainer would welcome a pull request'),
    ('question',         'd876e3', 'a question rather than a change; Discussions may suit it better'),
    ('duplicate',        'cfd3d7', 'already reported; the comment links the original'),
    ('wontfix',          'ffffff', 'out of scope or decided against; the comment says why'),
    ('maintainer-week',  'ededed', "the maintainer's weekly checklist (.github/workflows/maintainer.yml)"),
    ('decision',         '5319e7', 'waits on the maintainer: a ruling, or a step only the maintainer can take'),
    ('release',          '1d76db', 'a step of a release (docs/release-checklist.md)'),
    ('ci',               'bfd4f2', 'the tests, the workflows, or the runners'),
    ('nightly',          'e99695', 'a nightly run that failed or was cancelled (.github/workflows/nightly.yml)'),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--repo', help='OWNER/NAME (default: the current one)')
    ap.add_argument('--dry-run', action='store_true',
                    help='print the gh commands instead of running them')
    args = ap.parse_args()
    bad = 0
    for name, colour, desc in LABELS:
        cmd = ['gh', 'label', 'create', name, '--color', colour,
               '--description', desc, '--force']
        if args.repo:
            cmd += ['--repo', args.repo]
        if args.dry_run:
            print(' '.join(cmd))
            continue
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            bad += 1
            print(f'FAIL {name}: {r.stderr.strip()}', file=sys.stderr)
    if not args.dry_run:
        print(f'{"ok" if not bad else "FAIL"}: {len(LABELS) - bad} of '
              f'{len(LABELS)} labels set.')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
