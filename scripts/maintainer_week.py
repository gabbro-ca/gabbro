#!/usr/bin/env python3
# maintainer_week: the body of the weekly maintainer issue, a checklist with live links.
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
maintainer_week: the body of the weekly maintainer issue, a checklist
with live links.

.github/workflows/maintainer.yml opens one issue a week from this
text, assigned to the maintainer, and closes the week before's. It
is the reminder of docs/maintaining.md, not a gate: every link is a
search on the repository, so the issue shows the week as it stands
when it is opened, and clicking shows it as it stands now. The first
week of a month adds the monthly list. A week is named by its Monday
whatever day the run starts, since GitHub starts a scheduled run
hours late and a Monday's run can start on Tuesday, UTC.

    scripts/maintainer_week.py --repo OWNER/NAME [--date YYYY-MM-DD]
    scripts/maintainer_week.py --title [--date YYYY-MM-DD]
    scripts/maintainer_week.py --self-test
'''
import argparse
import datetime as dt
import sys
from urllib.parse import quote


def link(repo, path, query=None):
    base = f'https://github.com/{repo}/{path}'
    return base + ('?q=' + quote(query, safe=':+') if query else '')


def monday(day):
    '''the monday of the week holding day.'''
    return day - dt.timedelta(days=day.weekday())


def title(day):
    '''the issue's title for the week holding day.'''
    return f'Maintainer: the week of {monday(day).isoformat()}'


def body(repo, day):
    '''the checklist for the week holding day.'''
    day   = monday(day)
    guide = link(repo, 'blob/main/docs/maintaining.md')
    pr    = lambda q: link(repo, 'pulls', 'is:pr is:open ' + q)       # noqa: E731
    iss   = lambda q: link(repo, 'issues', 'is:issue is:open ' + q)   # noqa: E731
    out = [
        f'The week of {day.isoformat()}. Tick what is done; the next '
        f'issue closes this one. The steps behind each line are in '
        f'[docs/maintaining.md]({guide}).',
        '',
        '## Every week',
        '',
        f'- [ ] [Pull requests marked ready]({pr("label:ready_for_review")}): '
        f'checks green, bots read, clean room checked, then squash and merge '
        f'([the steps]({guide}#every-pull-request))',
        f'- [ ] [Pull requests waiting on me]({pr("review-requested:@me")})',
        f'- [ ] [Issues nobody has labelled]({iss("no:label")}): label, answer, '
        f'or close as a duplicate',
        f'- [ ] [Decisions waiting on me]({iss("label:decision")}): rule one, '
        f'or say what it waits on',
        f'- [ ] [Discussions]({link(repo, "discussions")}): answer a question '
        f'or turn it into an issue',
        f'- [ ] [The nightly run]({link(repo, "actions/workflows/nightly.yml")}): '
        f'green, or the red step read',
    ]
    if day.day <= 7:
        out += [
            '',
            '## This month (the first week)',
            '',
            f'- [ ] [Dependabot\'s update]({pr("author:app/dependabot")}): '
            f'merge it once its checks are green',
            f'- [ ] [The runners]({link(repo, "settings/actions/runners")}): '
            f'every self-hosted one idle, none offline',
            f'- [ ] [Unreleased changes]({link(repo, "compare")}): is it '
            f'time for a release? ([the steps]({guide}#each-release))',
        ]
    out += [
        '',
        'Turn these issues off when the routine is yours: Settings, '
        'Secrets and variables, Actions, Variables, set '
        '`MAINTAINER_REMINDERS` to `off`.',
    ]
    return '\n'.join(out) + '\n'


def self_test():
    repo  = 'owner/name'
    first = body(repo, dt.date(2026, 12, 7))
    later = body(repo, dt.date(2026, 12, 14))
    late  = body(repo, dt.date(2026, 12, 8))
    ok = ('This month' in first and 'This month' not in later
          and 'label:ready_for_review' in first
          and 'label:decision' in later
          and first.count('- [ ]') == 9 and later.count('- [ ]') == 6
          and 'docs/maintaining.md#every-pull-request' in later
          and late == first and 'The week of 2026-12-07.' in late
          and title(dt.date(2026, 12, 8)) == title(dt.date(2026, 12, 7))
          and title(dt.date(2026, 12, 13)).endswith('2026-12-07')
          and title(dt.date(2026, 12, 14)).endswith('2026-12-14'))
    if ok:
        print('ok: self-test: the first week of a month carries the monthly '
              'list and a later week does not; every line is a link; a run '
              'that starts a day late keeps its week.')
        return 0
    print('self-test failed:\n' + first, file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--repo')
    ap.add_argument('--date', help='a day of the week (default: today)')
    ap.add_argument('--title', action='store_true',
                    help="print the issue's title, not its body")
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    day = (dt.date.fromisoformat(args.date) if args.date
           else dt.date.today())
    if args.title:
        print(title(day))
        return 0
    if not args.repo:
        ap.error('--repo is required')
    sys.stdout.write(body(args.repo, day))
    return 0


if __name__ == '__main__':
    sys.exit(main())
