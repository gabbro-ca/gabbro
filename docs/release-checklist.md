# Release checklist: 0.1.0, the first public release

Updated 2026-12-07 01:10 MST

The one-time path from a private tree to the first public release,
0.1.0, in order, and who does each step. `PLAN.md` phase 10 and
`docs/phase-10-handoff.md` sect. 3 hold the reasons, and issue #102
holds the order of the steps, which sect. 2 follows. Every release
after it follows [maintaining.md](maintaining.md), "Each release";
the repository settings are its "Once, at going public". A box is
ticked by the pull request that does the step, with its date.

*Ruled 2026-12-06, shortly after 23:00 MST, the maintainer: the first
public release is 0.1.0 ("set release number to 0.1"), and he names
the day. This page said 1.0.0 until 2026-11-29 23:18 MST, 0.1.0, on
2026-12-01, from then until 2026-12-03 14:31 MST, and 1.0.0 again
from then until 2026-12-06 23:13 MST. The steps below are unchanged
but for the number. [versioning.md](versioning.md) sect. 8 records
the three rulings; issue #99 records the five conditions that the
ruling of 2026-11-29 had set and where each stood.*

*Ruled 2026-12-03, the maintainer, and replaced by the ruling above:
the first public release is 1.0.0, once the issues that can be fixed
are fixed, and he names the day.*

*Amended 2026-12-05 00:45 MST: sect. 2 gives the steps of issue #102,
with its numbers and in its order, where it gave the maintainer's
seven steps until then. Two changes of 2026-12-03 are in it: the
hosted ci run (#56) comes after going public, since the Actions
minutes of the private repositories were used up that day (#314),
and `release.yml`, disabled with them, is enabled again before the
tag, on the maintainer's word and for the release alone. Step 10
gives the edit of the tag day. Issues #56 to #62 cite the old
numbers: old step 1 (PyPI) is step 3, 2 (public) is 6 and 8, 3 (the
site) is 5 and 9, 4 (the release entry) is 4 and 10, 5 (the tag) is
11 and 12, 6 (the paper) is 13, and 7 (conda-forge) is after the day.
The hosted run's box, the last of sect. 1 until then, is step 7.*

## 1. In the tree, before going public

- [x] The versioning commitment, `docs/versioning.md` (handoff
  item 1).
- [x] The C ABI gate, `scripts/check_abi.py` (item 2).
- [x] The release workflow and the bill of materials,
  `.github/workflows/release.yml` (item 3). Dry run green on
  2026-11-10, run 42869515698.
- [x] `GOVERNANCE.md`, `SECURITY.md`, `TRADEMARK.md` (item 5).
- [x] CI off the maintainer's machines once public (#21, #22),
  coverage (#23), and the cpu/gpu agreement gate run nightly on the
  card's machine (gabbro-passive #9), 2026-11-10.
- [x] The version is 0.1.0 in `src/libgb/include/gb/version.h` and
  its copies, 2026-12-06 (it was 1.0.0 there from 2026-11-10, 0.1.0
  from 2026-11-29 and 1.0.0 again from 2026-12-03).
- [x] The conda-forge recipe, drafted in the repository (item 4),
  `packaging/conda-forge/`, 2026-11-10.
- [x] The siblings' CI off the maintainer's machines once public, as
  #22 did for the core: gabbro-passive #10, gabbro-inversion #2,
  gabbro-wave #1, gabbro-image #1, 2026-11-10.
- [x] No `CLAUDE.md` in any repository of the family (`PLAN.md`
  phase 10, the release gate): none on any repository's main, and
  the gabbro-passive branch `kilauea-arraybeam` dropped its own
  (a24fb2c), 2026-11-10. `scripts/release_check.py` refuses a tag
  while one is in the tree.
- [x] REUSE lint green in each repository going public: gabbro,
  gabbro-passive, gabbro-inversion, gabbro-wave and gabbro-image,
  2026-11-10. gabbro-workshop-2027 stays private at the release (the
  maintainer's ruling of 2026-11-10), so its missing licence
  information does not gate the release.
- [x] The history sweep of every repository going public, and the
  ruling on its findings (sect. 3), 2026-11-10.

## 2. The steps, in order

The steps of #102 and who does each: the maintainer, or a session
acting on his word where the step says so. "The day" is the day he
names, and no day is named yet.

### Before the day

- [x] **1. The four pull requests merged** (session): #92, #94 and
  #98, the fixes of the first audit, then #101, the version,
  2026-11-30.
- **2. The hosted ci run** is step 7 now, after going public.
- [x] **3. The trusted publisher on PyPI** (maintainer, in the
  browser, the first box of #60): owner `gabbro-ca`, repository
  `gabbro`, workflow `release.yml`, environment `pypi`, confirmed
  2026-11-30.
- [x] **4. The release entry drafted** (session, #59): on main since
  2026-12-05 with #411, from the branch `release-1.0.0`, which
  replaced #115 (the branch was named under the ruling of
  2026-12-03), and renumbered with #443. HISTORY.md's Releases section has the
  entry `- v0.1.0 (YYYY-MM-DD): ...`, and `CITATION.cff` has the line
  `# date-released: YYYY-MM-DD`; both take the day's date in step 10.
- [x] **5. The front door's version strings say 0.1.0** (session,
  #58), in `gabbro-ca/gabbro.ca` (moved there from
  `aaronjgirard/gabbro` on 2026-11-11): its branch `site-0.1.0`,
  built and its links checked on 2026-12-06, and held until step 12,
  since a push to that repository's main publishes at once.

### The day, when the maintainer names it

The day is the day the repositories are made public: 2026-12-07 if
the first run on GitHub's runners allows it, and before the
afternoon of 2026-12-09 in any case (the maintainer, 2026-12-06).
Two points of order that the numbers of the steps do not show. The
pull request of step 10 is made ready beforehand and its last
commit, the day's date, is pushed after step 6: a run keeps the
event that started it, so only a commit pushed after going public
runs on GitHub's runners, and that run is step 7 for the core. And
`SITE_DEPLOY` of step 9 is set before that pull request is merged:
the address at the root of docs.gabbro.ca is set only by a push to
main with the variable on, and a tag deploys `stable` alone.

- [ ] **6. Public, and the settings** (maintainer, in the browser,
  #57): gabbro, gabbro-passive, gabbro-inversion, gabbro-wave and
  gabbro-image made public (gabbro-workshop-2027 stays private), then
  the settings of [maintaining.md](maintaining.md), "Once, at going
  public". The code of conduct is pushed to `gabbro-ca/.github` (the
  organization's public profile repository; committed in its local
  clone and held, so every repository shows it from going public, not
  before).
- [ ] **7. The hosted ci run, and the first public ci run green**
  (session, #56 and the last box of #57). Once a repository is public
  every job of ci runs on GitHub's runners with no input, and those
  runs cost no minutes (#314): ci is run by hand in each of the five
  repositories, on main as it will be tagged, and the session watches
  it. A run dispatched on main waits behind main's own push run and
  is cancelled by the next push to main (#56, 2026-12-03), so it is
  dispatched on a branch made at main's commit, and nothing is pushed
  to main while it runs. Green so far, every job on GitHub's runners
  with **hosted** ticked while private: 2026-11-10 in all five (the
  core's run 42967065798, and gabbro-passive's nightly with it);
  2026-11-30 in all five (the core's run 46486259722 on main at
  83ce1a8, its eleven jobs every one on GitHub's runners, the four
  c-core legs among them; gabbro-passive's 46486266143,
  gabbro-inversion's 46486271875, gabbro-wave's 46486277891 and
  gabbro-image's 46486283906); and 2026-12-03 in all five (the
  core's run 47211407968, of the tree of main at f42c95fa).
- [ ] **8. Zenodo's link to the core switched on** (maintainer, in
  the browser, #57), before any tag.
- [ ] **9. The site live** (#58). The maintainer sets the repository
  variable `SITE_DEPLOY` to `true` and points `docs.gabbro.ca` at it:
  a Cloudflare DNS record `docs`, CNAME to `gabbro-ca.github.io`, DNS
  only, and the custom domain `docs.gabbro.ca` in this repository's
  Settings, Pages. The session then merges the front door at
  `gabbro.ca` (step 5): install, documentation, packages, community,
  cite and about, every address in its `_variables.yml`. Its draft
  release post goes live in step 12.
- [ ] **10. The release entry merged with the day's date** (session,
  #59), and what was merged since 2026-11-29 swept (sect. 3). The edit
  of the tag day, in the pull request of step 4, is the date in two
  lines:
  - in `HISTORY.md`, `- v0.1.0 (YYYY-MM-DD): the first public
    release. ...` becomes `- v0.1.0 (<the day>): the first public
    release. ...`;
  - in `CITATION.cff`, `# date-released: YYYY-MM-DD` becomes
    `date-released: <the day>`, the same date, with no `#`.

  The same day, the entry's list of what is known and not fixed is
  read against the issues labelled `bug`: an issue closed since comes
  out, and one filed since goes in. `scripts/release_check.py --tag
  v0.1.0` refuses the entry while its date is `YYYY-MM-DD` and passes
  once the day is written. The release workflow refuses a tag
  without the entry, the entry is the GitHub release's notes, and
  Zenodo reads `CITATION.cff` at the tag.
- [ ] **10a. `release.yml` enabled again** (session, on the
  maintainer's word, #314): `gh workflow enable release.yml`. It was
  disabled on 2026-12-03 with the three other workflows that run on
  GitHub's runners, and comes back for the release alone (his ruling
  of 2026-12-03 21:34 MST); whether it stays enabled after the release
  is his call. On a public repository its runs cost no minutes.
- [ ] **11. The tag** (session, on the maintainer's word "tag it",
  #60): `git tag -a v0.1.0 -m v0.1.0` on main, pushed. It cannot be
  taken back: PyPI never takes a file name twice.
- [ ] **12. The checks after the tag** (session, #60):
  [maintaining.md](maintaining.md), "Each release", steps 4 and 5.
  PyPI shows 0.1.0, the GitHub release carries the wheel, the sdist,
  the bill of materials and the sums, and Zenodo has minted the DOI.
  The site's release post then takes the tag's date and the DOI and
  drops its `draft` line, and `cite.qmd` takes the DOI.
  `CITATION.cff` takes Zenodo's concept DOI, the one that always
  resolves to the newest version, as `doi`, so no later release edits
  it. #102 closes when this step is ticked.
- [ ] **13. The paper** (maintainer for the paper, session for the
  README, #61): the DOI goes to the Seismica software paper and to
  the README's citation. Once the paper has a DOI of its own,
  `CITATION.cff` takes it as a `preferred-citation` block.

### After the day, not gating it

- [ ] **conda-forge** (maintainer, #62): the staged-recipes pull
  request from the maintainer's account, from the recipe of sect. 1,
  once PyPI serves the sdist.
- [x] The merged branches deleted from origin, and the backup branch
  kept off GitHub (session, on the maintainer's word, #64),
  2026-11-30.

Not gating the release: the dataset DOIs and their sweep (handoff
item 7). The maintainer's calls before step 6 are made: the
authorship offers are settled, none is owed and not sent
(`docs/design/authorship-offers.md`, 2026-12-03, #73); the release
does not wait on a statement from Mines or the Center on ownership
(#184); and the five issues that name his machines by host name stay
as they are unless he says otherwise (sect. 3).

## 3. The history sweep

Every blob and every path each repository's history holds, all refs,
checked for credentials (token and key patterns, assigned passwords),
files over 5 MB, sensitive paths (`CLAUDE.md`, data formats, office
documents, key files, the names of the restricted collections), the
people the commits name, and co-author trailers.

Results of 2026-11-10, all six repositories of the family:

- no credential, and no file over 5 MB, anywhere in any history;
- the deleted `CLAUDE.md` of gabbro and gabbro-passive names no host,
  address, private path or credential;
- the commits name Aaron Girard, GitHub and Dependabot, with one
  exception below;
- an AI assistant is credited in 16 commits, all on main: as
  co-author in 10 of gabbro and 5 of gabbro-passive, all between
  2026-09-17 and 2026-09-26, before the sign-off check refused such
  credit, and as the author of one in gabbro-inversion (9e960ff,
  2026-10-14).

Ruled by the maintainer on 2026-11-10: the 15 commits of gabbro and
gabbro-passive stay as they are, since a rewrite of gabbro changes the
id of every commit since 2026-09-17, and gabbro-passive's core pin,
the `pin-*` tags, HISTORY.md's commit list and every document citing a
commit id would need redoing. The gabbro-inversion commit is rewritten
with Aaron Girard as its author and a sign-off, its content and dates
unchanged (428d3e9, and the commit after it a014cc7); nothing cited
either old id.

Brought up to date on 2026-11-29 23:25 MST, for the commits since the sweep of
2026-11-10 on all refs (205 in gabbro, 9 in gabbro-passive, none in
the other three): no credential; no file over 5 MB; no private path
or address in any added line; no restricted collection named; and the
one co-author line is Dependabot's. The text of every issue and pull
request of gabbro was read for the same on that day: no address, path
or secret, and five name the maintainer's machines by host name (#1,
#3, #9, #76, #78). What is merged between then and the release is
swept again on the day.

Brought up to date on 2026-12-06 23:23 MST, for the commits since
2026-11-29 on all refs (1717 in gabbro, 24 in gabbro-passive, 2 in
gabbro-inversion, 3 in gabbro-wave and 3 in gabbro-image): no
credential; no file over 5 MB; no private path or address in any
added line; no sensitive path; no co-author line. The commits name
Aaron Girard, and in gabbro also Joseph Capriotti (the branch of
#393), Ahmed Ahmed and Jeffrey Shragge. The text of every issue and
pull request of the five repositories and of their comments was
read for the same on that day: no private path, key or other
person's account, no e-mail but the project's own and the
maintainer's in one issue of gabbro-passive; the maintainer's
machines are named by host name in 31 issues and pull requests of
gabbro, and #402 quotes a scheduler account number. The commits of
the last rounds and of the tag-day pull request are swept once more
before the tag.
