#!/usr/bin/env python3
# nightly_report: the issue a night that is not green files, written from the run's jobs.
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
nightly_report: the issue a night that is not green files, written
from the run's jobs.

.github/workflows/nightly.yml runs this in its report job when a
night's example flows did not all pass. It reads the run's jobs as
GitHub's API lists them and writes the issue's text: one row a leg,
and for each leg that was not green, what happened to it. A leg no
runner took (no runner name, no step run) is named as that, since in
the Actions tab it reads like any other cancelled night. The workflow
files the text as an issue labelled nightly, or as a comment on the
one already there.

    scripts/nightly_report.py --repo OWNER/NAME --run ID --jobs FILE
                              [--comment]
    scripts/nightly_report.py --self-test
'''
import argparse
import datetime as dt
import json
import sys

WORDS = {'failure': 'failed', 'timed_out': 'timed out'}


def stamp(text):
    '''github's timestamp as a datetime, None when there is none.'''
    if not text:
        return None
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00'))


def lasted(job):
    '''from the job's creation to its end, in words.'''
    beg, end = stamp(job.get('created_at')), stamp(job.get('completed_at'))
    if not beg or not end:
        return 'an unknown time'
    mins = (end - beg).total_seconds() / 60
    return f'{mins / 60:.1f} h' if mins >= 120 else f'{mins:.0f} min'


def what(job):
    '''what happened to a leg, nothing for a green one.'''
    res   = job.get('conclusion')
    steps = job.get('steps') or []
    word  = WORDS.get(res, res)
    if res == 'success':
        return ''
    if not job.get('runner_name') and not steps:
        return f'no runner took it in {lasted(job)}'
    bad = [s['name'] for s in steps if s.get('conclusion') == res]
    if bad:
        return f'{word} at the step "{bad[0]}"'
    return f'{word} after {lasted(job)}'


def legs(jobs):
    '''the finished jobs by name; the report job is still running.'''
    done = [j for j in jobs if j.get('status') == 'completed']
    return sorted(done, key=lambda j: j['name'])


def body(repo, run, jobs, comment=False):
    '''the text of the issue, or of a comment on the one already there.'''
    rows = legs(jobs)
    day  = min((j['created_at'] for j in rows if j.get('created_at')),
               default='')[:10]
    url  = f'https://github.com/{repo}/actions/runs/{run}'
    out  = [
        f'The nightly run of {day} (UTC) did not finish green: '
        f'[run {run}]({url}).',
        '',
        '| leg | result | what happened |',
        '|---|---|---|',
    ]
    for j in rows:
        out.append(f'| [{j["name"]}]({j.get("html_url", url)}) '
                   f'| {j.get("conclusion")} | {what(j)} |')
    if not comment:
        guide = f'https://github.com/{repo}/blob/main/docs/maintaining.md'
        out += [
            '',
            'A leg no runner took is a runner offline or busy, not the '
            'code: **Settings, Actions, Runners** shows which. For a '
            'failed step, the leg\'s link shows its log. '
            f'[docs/maintaining.md]({guide}#every-week) has the steps.',
            '',
            'Close this issue with a comment that says what the cause '
            'was. Until it is closed, each later night that is not green '
            'is a comment here.',
        ]
    return '\n'.join(out) + '\n'


def self_test():
    flows = 'every example flow runs, checks its claim, and reproduces'
    jobs  = [
        dict(name='example flows (rocky9)', status='completed',
             conclusion='success', runner_name='runner-a',
             created_at='2026-11-26T18:58:34Z',
             completed_at='2026-11-26T19:01:07Z',
             steps=[dict(name='build the tools', conclusion='success')]),
        dict(name='example flows (ubuntu24)', status='completed',
             conclusion='cancelled', runner_name='',
             created_at='2026-11-26T18:58:34Z',
             completed_at='2026-11-27T18:55:08Z', steps=[]),
        dict(name='example flows (macos)', status='completed',
             conclusion='failure', runner_name='runner-b',
             created_at='2026-11-26T18:58:34Z',
             completed_at='2026-11-26T19:03:00Z',
             steps=[dict(name='build the tools', conclusion='success'),
                    dict(name=flows, conclusion='failure')]),
        dict(name='a night that is not green files an issue',
             status='in_progress', conclusion=None, runner_name='runner-c',
             created_at='2026-11-27T18:55:10Z', completed_at=None, steps=[]),
    ]
    text  = body('owner/name', 7, jobs)
    short = body('owner/name', 7, jobs, comment=True)
    rows  = [ln for ln in text.splitlines() if ln.startswith('| [')]
    ok = (len(rows) == 3
          and 'no runner took it in 23.9 h' in text
          and f'failed at the step "{flows}"' in text
          and '| success |  |' in text
          and 'files an issue' not in text
          and 'The nightly run of 2026-11-26 (UTC)' in text
          and 'actions/runs/7' in text
          and 'Close this issue' in text
          and 'Close this issue' not in short
          and short.count('| [') == 3)
    if ok:
        print('ok: self-test: a leg no runner took is named as that, a '
              'failed leg names its step, and the report job itself is '
              'left out.')
        return 0
    print('self-test failed:\n' + text, file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--repo')
    ap.add_argument('--run', help='the id of the nightly run')
    ap.add_argument('--jobs', help="the run's jobs, as github's api lists them")
    ap.add_argument('--comment', action='store_true',
                    help='the text of a comment: the closing notes left out')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not (args.repo and args.run and args.jobs):
        ap.error('--repo, --run and --jobs are required')
    with open(args.jobs) as f:
        jobs = json.load(f).get('jobs', [])
    sys.stdout.write(body(args.repo, args.run, jobs, comment=args.comment))
    return 0


if __name__ == '__main__':
    sys.exit(main())
