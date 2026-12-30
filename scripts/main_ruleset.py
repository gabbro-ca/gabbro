#!/usr/bin/env python3
# main_ruleset: the rules on main of the core and of each sibling, kept here and pushed with gh on the day the repositories go public.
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
main_ruleset: the rules on main of the core and of each sibling, kept
here and pushed with gh on the day the repositories go public.

GitHub refuses a ruleset on a private repository of an organization
on the free plan, so main is protected when it is public
(docs/maintaining.md, "Once, at going public", step 2). Ruled by the
maintainer 2026-12-02, amended 2026-12-07: a pull request is
required, with one approval by a code owner (.github/CODEOWNERS names
the organization's owners), and the checks below must pass; a force
push and a deletion of main are refused; the organization's owners
bypass the rules, so a maintainer's local merge (signed off, its
commits the ones HISTORY.md names) still goes onto main.

The owners are the bypass actor because GitHub's documentation gives
no id for the built-in repository role Admin; on 2026-12-02 the
owners were the two repository admins.

    scripts/main_ruleset.py               print each repository's ruleset
    scripts/main_ruleset.py --apply       create it, or replace the one named main
    scripts/main_ruleset.py --check       read each back and compare
    scripts/main_ruleset.py --self-test
    scripts/main_ruleset.py --owner ORG   another organization
'''
import argparse
import json
import subprocess
import sys
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
RULESET   = 'main'

## the checks each repository's ci reports once public: the job names
## of its .github/workflows/ci.yml, the c core legs as the hosted
## matrix names them ("c core / <leg>": ci.yml's job, then the leg of
## c-core.yml it calls). the core's mac leg, "c core / macos" of
## macos.yml, is not required: github's hosted pool leaves it unplaced
## for hours at a time (the maintainer's word of 2026-12-29). a
## repository is the project's name and a suffix.
## the gpu agreement job of the passive sibling skips on hosted
## runners and is not required.
CHECKS = {
    '': ['lint', 'policy gates', 'DCO sign-off, and no AI assistant credited',
         'c core / ubuntu-latest', 'c core / rocky9', 'c core / rhel8',
         'flow engine'],
    '-passive':   ['policy gates at the core pin', 'build at the core pin, run the anchors',
                   'DCO sign-off, and no AI assistant credited'],
    '-inversion': ['policy gates at the core pin', 'DCO sign-off, and no AI assistant credited'],
    '-wave':      ['policy gates at the core pin', 'DCO sign-off, and no AI assistant credited'],
    '-image':     ['policy gates at the core pin', 'DCO sign-off, and no AI assistant credited'],
}


def project_name():
    with open(repo_root / 'meta' / 'project.toml', 'rb') as f:
        return tomllib.load(f)['project']['name']


def body(checks):
    '''
    The ruleset of one repository, as the REST API takes it.

    Args:
        checks (list): the names of the checks that must pass

    Returns:
        dict: the request body of POST or PUT .../rulesets
    '''
    return {
        'name':          RULESET,
        'target':        'branch',
        'enforcement':   'active',
        'conditions':    {'ref_name': {'include': ['~DEFAULT_BRANCH'], 'exclude': []}},
        'bypass_actors': [{'actor_id': 1, 'actor_type': 'OrganizationAdmin',
                           'bypass_mode': 'always'}],
        'rules': [
            {'type': 'deletion'},
            {'type': 'non_fast_forward'},
            {'type': 'pull_request',
             'parameters': {'dismiss_stale_reviews_on_push':     False,
                            'require_code_owner_review':         True,
                            'require_last_push_approval':        False,
                            'required_approving_review_count':   1,
                            'required_review_thread_resolution': False}},
            {'type': 'required_status_checks',
             'parameters': {'strict_required_status_checks_policy': False,
                            'required_status_checks': [{'context': c} for c in checks]}},
        ],
    }


def gh(args, data=None):
    '''gh api with a json body on stdin; (exit status, parsed output or text).'''
    cmd = ['gh', 'api'] + args + (['--input', '-'] if data is not None else [])
    p   = subprocess.run(cmd, input=json.dumps(data) if data is not None else None,
                         capture_output=True, text=True)
    try:
        out = json.loads(p.stdout) if p.stdout.strip() else None
    except ValueError:
        out = p.stdout
    return p.returncode, out if p.returncode == 0 else (p.stderr.strip() or p.stdout.strip())


def existing(repo):
    '''the id of the ruleset named main, None if there is none; a refusal raises.'''
    rc, out = gh([f'repos/{repo}/rulesets'])
    if rc != 0:
        raise RuntimeError(f'{repo}: {out}')
    for r in out or []:
        if r.get('name') == RULESET:
            return r['id']
    return None


def same(want, got):
    '''what of a ruleset read back differs from the one sent, as sentences.'''
    out = []
    if got.get('enforcement') != want['enforcement']:
        out.append(f'enforcement is {got.get("enforcement")}')
    if got.get('conditions') != want['conditions']:
        out.append(f'conditions are {got.get("conditions")}')
    actors = [(a.get('actor_type'), a.get('bypass_mode')) for a in got.get('bypass_actors') or []]
    if actors != [('OrganizationAdmin', 'always')]:
        out.append(f'the bypass list is {actors}')
    rules = {r['type']: r.get('parameters') for r in got.get('rules') or []}
    for r in want['rules']:
        if r['type'] not in rules:
            out.append(f'no {r["type"]} rule')
        elif r['type'] == 'required_status_checks':
            have = {c['context'] for c in rules[r['type']]['required_status_checks']}
            need = {c['context'] for c in r['parameters']['required_status_checks']}
            if have != need:
                out.append(f'required checks {sorted(have)}, not {sorted(need)}')
        elif r['type'] == 'pull_request':
            for k in ('required_approving_review_count', 'require_code_owner_review'):
                if rules[r['type']].get(k) != r['parameters'][k]:
                    out.append(f'{k} is {rules[r["type"]].get(k)}')
    return out


def self_test():
    '''the bodies are well formed and the comparison catches each change.'''
    cases = []
    for suffix, checks in CHECKS.items():
        b = body(checks)
        cases.append((f'the ruleset of "{suffix or "core"}" is json and names its checks',
                      json.loads(json.dumps(b)) == b and
                      [c['context'] for c in b['rules'][3]['parameters']['required_status_checks']]
                      == checks))
    want = body(CHECKS[''])
    cases.append(('a ruleset read back as sent passes', same(want, json.loads(json.dumps(want))) == []))
    broken = json.loads(json.dumps(want))
    broken['rules'][3]['parameters']['required_status_checks'].pop()
    cases.append(('a missing required check is caught', len(same(want, broken)) == 1))
    broken = json.loads(json.dumps(want))
    broken['bypass_actors'] = []
    cases.append(('an empty bypass list is caught', len(same(want, broken)) == 1))
    broken = json.loads(json.dumps(want))
    broken['rules'][2]['parameters']['required_approving_review_count'] = 0
    cases.append(('a pull request with no approval is caught', len(same(want, broken)) == 1))
    broken = json.loads(json.dumps(want))
    broken['rules'] = broken['rules'][1:]
    cases.append(('a missing rule is caught', len(same(want, broken)) == 1))
    for what, ok in cases:
        print(f'{"ok  " if ok else "FAIL"} {what}')
    return 0 if all(ok for _, ok in cases) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--owner', help='the organization (default: the owner of this checkout)')
    ap.add_argument('--apply', action='store_true', help='create or replace each ruleset')
    ap.add_argument('--check', action='store_true', help='read each ruleset back and compare')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    owner = args.owner
    if not owner:
        p = subprocess.run(['gh', 'repo', 'view', '--json', 'owner', '--jq', '.owner.login'],
                           capture_output=True, text=True, cwd=repo_root)
        owner = p.stdout.strip()
        if p.returncode != 0 or not owner:
            print(f'main_ruleset: no owner from gh repo view: {p.stderr.strip()}', file=sys.stderr)
            return 2
    name = project_name()
    bad  = 0
    for suffix, checks in CHECKS.items():
        repo = f'{owner}/{name}{suffix}'
        want = body(checks)
        if not (args.apply or args.check):
            print(f'## {repo}\n{json.dumps(want, indent=2)}')
            continue
        try:
            rid = existing(repo)
        except RuntimeError as exc:
            print(f'FAIL {exc}', file=sys.stderr)
            bad += 1
            continue
        if args.apply:
            path = f'repos/{repo}/rulesets' + (f'/{rid}' if rid else '')
            rc, out = gh(['-X', 'PUT' if rid else 'POST', path], want)
            if rc != 0:
                print(f'FAIL {repo}: {out}', file=sys.stderr)
                bad += 1
                continue
            rid = out['id']
            print(f'{"replaced" if path.endswith(str(rid)) else "created"} {repo} ruleset {rid}')
        if rid is None:
            print(f'FAIL {repo}: no ruleset named {RULESET}', file=sys.stderr)
            bad += 1
            continue
        rc, got = gh([f'repos/{repo}/rulesets/{rid}'])
        diff = same(want, got) if rc == 0 else [str(got)]
        for d in diff:
            print(f'FAIL {repo}: {d}', file=sys.stderr)
        if diff:
            bad += 1
        else:
            print(f'ok   {repo}: main needs a pull request, a code owner\'s approval and '
                  f'{len(checks)} checks; the owners bypass')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
