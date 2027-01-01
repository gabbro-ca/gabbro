# Maintaining

Updated 2026-12-29 16:48 MST

The maintainer's routine, written down so it can be followed before it
is habit. `GOVERNANCE.md` says who maintains and how decisions are
made; this page says what the maintainer does, and when. Two
reminders carry it for the first months: a weekly issue with this
page's checklist in it, and a comment on each pull request marked
ready (The reminders, below).

## Every pull request

1. **Read the description.** It says what changed and why, and its
   Changelog section lists what a user will see (the `changelog`
   check reads it).
2. **Wait for the checks.** A red one: open the pull request's
   **Checks** tab, click the red job, expand its first red step, and
   read the last lines. The table in What a red check means says what each check
   means and how its failure is fixed. Tell the author the line that
   matters, or fix it yourself on their branch.
3. **Read the bots.** CodeRabbit writes a summary and line comments;
   anyone can ask it a question by writing `@coderabbitai` in a
   comment. Each of its comments is fixed by the author, or answered
   and **Resolved**. Once public, Codecov comments how much of the
   code the tests run, and which lines the change left untested; it
   reports and never blocks. The bots advise; the maintainer decides.
4. **Check the clean room.** No bot can:
   - a contributor who has read Madagascar source has made the
     statement of `CONTRIBUTING.md` sect. 2;
   - a new dependency has its row in
     `docs/design/dependency-policy.md`;
   - nothing is said to be derived from Madagascar.
5. **Read the diff** in **Files changed**. Comment on lines; then
   **Review changes**, **Approve** or **Request changes**.
6. **Squash and merge.** In the message box:
   - keep the `Signed-off-by` lines;
   - delete any `Co-Authored-By` line naming an AI assistant, or the
     check on main turns red.

   The branch deletes itself.

A branch behind main is brought up to date on a clone, never with
GitHub's **Update branch** button. That button makes a merge commit
with no `Signed-off-by`, which turns the DCO check red on the pull
request and again on main, and it merges text without running
`scripts/codegen.py`: on #33 it left the generated files stale and
dropped a block of tests and a line of `tools_smoke.sh`. On a clone:

```sh
git fetch origin
git merge --signoff origin/main
python3 scripts/codegen.py
git add -u && git commit --amend --no-edit
git push
```

Run `make check` before the push when the merge had conflicts.

A Dependabot pull request (label `dependencies`) is the same, quicker:
green checks, then squash and merge. Its commits need no sign-off;
`scripts/check_commits.py` exempts them.

## Your own changes

The same steps:
- a branch, and a pull request with its Changelog;
- the `ready_for_review` label;
- green checks and the bots read;
- squash and merge.

## Every week

The Monday issue lists these with live links:

- the pull requests labelled `ready_for_review`, and those waiting on
  your review;
- issues nobody has labelled: label, answer, or close as a duplicate
  with a link to the original;
- the issues labelled `decision`: each waits on a ruling, or on a
  step only the maintainer can take, and says what closes it;
- Discussions: answer, or turn one into an issue;
- the nightly run: a red night that green pushes do not show is
  usually a runner or a network, not the code. A night that is not
  green files an issue labelled `nightly` (The reminders, below):
  read its table, write the cause in a comment, and close it.

## Every month

The first Monday's issue adds:

- **Dependabot's update** of the pinned actions: merge it once green.
- **The runners**, while any are self-hosted: Settings, Actions,
  Runners, every one idle.
- **Unreleased changes**: whether it is time for a release.

The python pins of `meta/ci-constraints.txt`, the hooks of
`.pre-commit-config.yaml`, and the two container images of the rocky 9
and rhel 8 legs (pinned by digest in `ci.yml` and `nightly.yml`) are
moved by hand: change the version there, let ci run, and merge.

## Each release

`.github/workflows/release.yml` does the mechanics; the steps around
it are:

1. Write the release's number into the tree,
   `python3 scripts/set_version.py X.Y.Z` (main carries X.Y.Z.dev0
   until then, `docs/versioning.md` sect. 1), then
   `python3 scripts/codegen.py`, and set `date-released` in
   `CITATION.cff` to the day. The version check names any copy left
   behind.
2. Write the tag's entry under HISTORY.md's Releases section, from the
   merged pull requests' Changelog bullets: Added, Changed,
   Deprecated, Removed, Fixed, Security, each with its pull request
   number, the breaking ones first. Merge it.
3. Tag main and push the tag:

       git tag -a vX.Y.Z -m vX.Y.Z
       git push origin vX.Y.Z

4. Watch **Actions**, workflow **release**, through its five jobs.
5. Check that PyPI shows the version, the GitHub release carries the
   wheel, the sdist, the bill of materials and the sums, and Zenodo
   has minted the DOI. Then set `version` in `_variables.yml` of
   `gabbro-ca/gabbro.ca` to it: the front page's version line and its
   clone lines read it.
6. Merge conda-forge's bot pull request on the feedstock.
7. Move main on, in a pull request of its own:
   `python3 scripts/set_version.py X.Y+1.0.dev0`, then
   `python3 scripts/codegen.py`. Until it is merged a build of main
   prints the release's number.

PyPI and the stable manual change only at a tag, so a release as soon
as a fix matters to users is what brings it to them.

A published tag is never moved or deleted: PyPI never takes a file
name twice, so a bad release is followed by a new patch number.

## What a red check means

| check | what it means | how it is fixed |
|---|---|---|
| **lint** | a lint hook found something: a python error or unused name, a misspelling in a page a reader sees, a mistake or a security hole in a workflow, stray whitespace | `pre-commit run --all-files`, commit what it fixed, fix the rest by hand (`CONTRIBUTING.md` sect. 4) |
| **changelog** | the description has no Changelog section, or a bullet does not open with a category | edit the description; the check reruns by itself |
| **DCO sign-off, and no AI assistant credited** | a commit has no `Signed-off-by`, or credits an AI | `git commit --amend -s` for the last commit, `git rebase --signoff main` for several, then push with `--force-with-lease` |
| **policy gates** | a licence header, the name, the version copies, the C API list, HISTORY.md, the build lists, the tool docs or citations | the failing step names the file and the script; run that script locally |
| **c core** (three linux legs in ci, **c core / macos** in the workflow **macos**) | the C build or its tests failed on that platform | `make test WERROR=1` locally; a failure on one leg only is that platform's compiler or C library. The macOS leg is not a check `main` requires, but a red one is a failure like any other. A pull request into `rust` has no macOS leg |
| **c core / macos** cancelled after 15 to 40 minutes with no step run | github's hosted pool had no macOS machine for it (the check's note says "not acquired by Runner of type hosted"), not a failed test | the workflow **macos rerun** (`scripts/ci_macos_rerun.sh`) runs it again by itself, as often as it takes, until six hours after the run was made; after that, **Re-run failed jobs** on the run's page, or `gh run rerun <run id> --failed` |
| **c core**, a leg stopped after 90 minutes | the runner has gone slow or stopped answering, not a failed test (a healthy leg takes 10 to 40 minutes) | look at that runner (its load, its disk, whether another job holds it), then run the leg again from the run's page |
| **asan + ubsan** | a memory or undefined-behaviour error the sanitizers caught | the log names the line; `make asan` reproduces it |
| **flow engine**, **real slurm end to end** | the flow engine's tests, or a real cluster run | the step names the test file; run it with `--build build-make` |
| **build and check the website** | the site does not build, or a link in it is broken | `make site` (needs `pip install -e ".[plot,docs]"`) |
| **line coverage (report only)** | a suite failed on the coverage build; a coverage number never turns it red, and it is not a required check. It runs on main only, after each merge (ruling of 2026-12-04 14:15 MST), so a pull request never shows it | `make coverage` (needs `pip install coverage`) |

## The reminders

- **The weekly issue.** `.github/workflows/maintainer.yml` opens one
  every Monday morning, assigned to the maintainer, and closes the
  week before's. GitHub starts a scheduled run hours late (9 to 11
  hours on this repository in November 2026), so the cron is set
  that much early, and the issue names its week by its Monday
  whenever the run starts. The nightly's cron allows for the same
  delay.
- **The ready comment.** `.github/workflows/housekeeping.yml` comments
  the steps of "Every pull request" once on each pull request labelled
  `ready_for_review`.
- **Turning them off.** Both stop when the repository variable
  `MAINTAINER_REMINDERS` is `off` (Settings, Secrets and variables,
  Actions, Variables).
- **Review requests.** `.github/CODEOWNERS` names the organization's
  owners, asks them to review every pull request, so each one is in
  their review queue and notifications, and is whose approval main's
  ruleset counts.
- **The nightly issue.** A scheduled night whose example flows did
  not all pass, a failed leg or a cancelled one, files an issue
  labelled `nightly` and assigned to the maintainer
  (`.github/workflows/nightly.yml`, its report job). Its table has a
  row for each leg and says what happened: the step that failed, or
  that no runner took the leg, which is a runner offline or busy and
  not the code. A night whose only legs not green are macOS legs
  that GitHub's hosted pool never placed files nothing while the
  **macos rerun** workflow still has a rerun to make: the issue comes
  from the last of its reruns, six hours after the night's run was
  made, if the leg found no machine by then. While that issue is not
  closed, each later night that is not green adds a comment to it. A night left waiting for a
  runner reports about a day late, when the next night's run cancels
  it. This one is a record, not a reminder, and has no switch.

## The labels

`scripts/sync_labels.py` keeps the list and sets it on GitHub.

| label | use |
|---|---|
| `ready_for_review` | the author says it is done; the maintainer's steps begin |
| `wip` | not ready |
| `breaking` | breaks something written against the last release |
| `bug`, `documentation`, `question` | what an issue is about |
| `good first issue`, `help wanted` | for newcomers; a good first issue says where to start |
| `dependencies` | Dependabot's update |
| `duplicate`, `wontfix` | closed, with a comment saying why |
| `maintainer-week` | the weekly checklist issues |
| `decision` | waits on the maintainer: a ruling, or a step only the maintainer can take |
| `release` | a step of a release; the milestone names which |
| `ci` | the tests, the workflows, or the runners |
| `nightly` | a nightly run that failed or was cancelled, filed by the run itself |

## Once, at going public

Once public, every ci job runs on GitHub's runners, not the
maintainer's machines: the workflows read whether the repository is
private and pick the runner themselves. The day before, run the
public configuration once while still private: **Actions**, workflow
**ci**, **Run workflow**, tick **hosted**. Green there is green on
the day.

After the first public run is green, the self-hosted runners serve
only the repositories still private. Once none is, remove them under
the organization's **Settings, Actions, Runners**.

The settings no file can carry:

1. **Settings, General, Pull Requests:**
   - "Allow squash merging", with "Pull request title and commit
     details";
   - "Allow rebase merging";
   - not "Allow merge commits": GitHub's merge commit carries no
     sign-off, which the check on main refuses;
   - "Automatically delete head branches".
2. **Settings, Rules:** a ruleset on `main` of every public
   repository that requires a pull request with one approval by a
   code owner (amended 2026-12-07; it was none)
   and the checks **lint**, **policy gates**, **DCO sign-off**,
   **c core** (its three linux legs; the macOS leg is not required
   since 2026-12-29) and **flow engine** (each sibling: its policy
   gates, its build where it has one, and DCO), and blocks force
   pushes and
   the deletion of `main`. The organization's owners bypass it, so a
   maintainer's local merge, signed off and with the commits
   `HISTORY.md` names, still goes onto `main` (ruled 2026-12-02).
   `scripts/main_ruleset.py` prints the five rulesets, `--apply`
   makes them in one command once the repositories are public (GitHub
   refuses a ruleset on a private repository of a free organization),
   and `--check` reads them back.
3. **Settings, Actions, General:** "Require approval for all outside
   collaborators".
4. **Settings, Code security:** "Private vulnerability reporting"
   (`SECURITY.md`).
5. **Settings, General, Features:** Discussions, with four
   categories: Q&A (answers can be marked), Announcements (only
   maintainers post), Ideas and Show and tell. The issue chooser
   sends questions to Q&A.
6. **The apps:** Zenodo (the DOI), CodeRabbit (the reviewer;
   `.coderabbit.yaml` is its configuration), and Codecov (main's
   coverage over time; `.github/codecov.yml`). Codecov needs no token:
   the coverage workflow proves itself by its OIDC identity.
