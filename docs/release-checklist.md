# Release checklist: 0.1.0, the first public release

Updated 2026-11-30 12:18 MST

The one-time path from a private tree to the first public release,
0.1.0, in order, and who does each step. `PLAN.md` phase 10 and
`docs/phase-10-handoff.md` sect. 3 hold the reasons. Every release
after it follows [maintaining.md](maintaining.md), "Each release";
the repository settings are its "Once, at going public". A box is
ticked by the pull request that does the step, with its date.

*Ruled 2026-11-29, the maintainer: the first public release is 0.1.0,
on 2026-12-01, where this page said 1.0.0 until 2026-11-29 23:18 MST.
[versioning.md](versioning.md) sect. 8 says why, and how a release
before 1.0.0 is numbered; issue #99 holds the five conditions of
1.0.0. The steps below are unchanged but for the number.*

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
  its copies, 2026-11-29 (it was 1.0.0 there from 2026-11-10).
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
- [x] The day before: ci run by hand with **hosted** ticked, green
  ([maintaining.md](maintaining.md), "Once, at going public"). A
  first run on 2026-11-10 was green in all five repositories (the
  core's run 42967065798, every job on github's runners, and
  gabbro-passive's nightly with it). Run again on 2026-11-30, started
  11:37 MST, green in all five: the core's run 46486259722 on main at
  83ce1a8, its eleven jobs every one on github's runners (the four
  c-core legs among them), gabbro-passive's 46486266143,
  gabbro-inversion's 46486271875, gabbro-wave's 46486277891 and
  gabbro-image's 46486283906.

## 2. The maintainer's steps, in order

1. **PyPI.** A trusted publisher on the `gabbro` project: owner
   `gabbro-ca`, repository `gabbro`, workflow `release.yml`,
   environment `pypi`.
2. **Public.** Make the repositories public (all but
   gabbro-workshop-2027), then the settings of
   [maintaining.md](maintaining.md), "Once, at going public",
   Zenodo's link to the core among them, before any tag. Push the
   code of conduct to `gabbro-ca/.github` (the organisation's public
   profile repository; committed in its local clone and held, so
   every repository shows it from going public, not before).
3. **The site.** Set the repository variable `SITE_DEPLOY` to `true`,
   and point `docs.gabbro.ca` at it: a Cloudflare DNS record `docs`,
   CNAME to `gabbro-ca.github.io`, DNS only, and the custom domain
   `docs.gabbro.ca` in this repository's Settings, Pages. Then merge
   the front door at `gabbro.ca` (branch `full-site` of
   `gabbro-ca/gabbro.ca`, moved there from `aaronjgirard/gabbro` on
   2026-11-11): install, documentation,
   packages, community, cite and about, every address in its
   `_variables.yml`. Its draft release post goes live in step 5.
4. **The release entry.** HISTORY.md's Releases section gets
   `- v0.1.0 (YYYY-MM-DD): ...` with the day's date, and
   `CITATION.cff` gets `date-released: YYYY-MM-DD`, the same date, in
   the same pull request, merged to main; the release workflow
   refuses a tag without the entry, and the entry is the GitHub
   release's notes. Zenodo reads `CITATION.cff` at the tag.
5. **The tag.** `git tag -a v0.1.0 -m v0.1.0` on main, pushed; then
   [maintaining.md](maintaining.md), "Each release", steps 4 and 5:
   PyPI shows 0.1.0, the GitHub release carries the wheel, the sdist,
   the bill of materials and the sums, and Zenodo has minted the DOI.
   The site's release post then takes the tag's date and the DOI and
   drops its `draft` line, and `cite.qmd` takes the DOI.
   `CITATION.cff` takes Zenodo's concept DOI, the one that always
   resolves to the newest version, as `doi`, so no later release
   edits it.
6. **The paper.** The DOI goes to the Seismica software paper and to
   the README's citation. Once the paper has a DOI of its own,
   `CITATION.cff` takes it as a `preferred-citation` block.
7. **conda-forge.** The staged-recipes pull request from the
   maintainer's account, from the recipe of sect. 1.

Not gating the release: the dataset DOIs and their sweep (handoff
item 7) and the authorship offers.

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
