# Phase 10 handoff: 1.0

The prompt for whoever runs phase 10, human or agent: paste or read
this first. Written 2026-10-30 23:50 MDT, the day phase 8 closed.

Read before touching anything: `PLAN.md` sect. 8's phase 10 entry,
sect. 9 (the rules for the agent) and sect. 11 (the decisions);
`CLEANROOM.md`; `docs/phase-8-review.md` and `docs/phase-9-review.md`
(what closed, what is built and not public, what each carried
forward); ADR 0015 (what 1.0 promises), ADR 0067 (ownership),
ADR 0023 and ADR 0024 (the licences, DCO and the CLA draft),
ADR 0005 (maintainers), ADR 0001 to ADR 0003 (name, naming, the
GitHub org), ADR 0009 (`pip install gabbro` installs the python
package alone), ADR 0014 and ADR 0016 (the sibling family), and
ADR 0070 (phase 11 runs beside this phase). `meta/project.toml` is
the only place the brand is named; write nothing that hardcodes it.

## 1. Where things stand

Phases 0 through 8 are closed. Phase 9 is built and checked on every
push and pull request, its deploy switched off behind `SITE_DEPLOY`,
public when the maintainer says so. The two outside reviews
(2026-10-08 and 2026-10-15) are answered and merged; the core is
tagged `pin-2026-10-12` and `gabbro-passive` sits on it. The core
registry holds 68 tools, `gabbro-passive` 4, every one documented
and every `[[example]]` green in ci.

**The datasets are public.** The maintainer's word of 2026-10-30: the
WA DNR data and the Kilauea 2023 data are public, with DOIs to come.
Until a DOI arrives, write `[DOI pending]` where one belongs and list
the spot in sect. 5; invent nothing.

## 2. What 1.0 is

"gabbro 1.0 is a passive and continuous processing framework. It
does not promise a modeling or imaging capability" (ADR 0015,
`PLAN.md` sect. 8). Phase 11 runs beside this phase (ADR 0070) and
nothing in it gates the release; the announcement may say the
modelling and imaging siblings are in progress.

## 3. The items, and who does each

`PLAN.md` sect. 8 lists: a semantic versioning commitment, a stable
C ABI, PyPI and conda-forge, a governance document, a security
policy, a trademark policy, an SBOM (CycloneDX) per release, the
`CLAUDE.md` release gate, and counsel's review before anything is
public. Split by who can do it.

### 3.1 Agent work, one session and one pull request each

1. **The versioning commitment** (`docs/versioning.md`, linked from
   `CONTRIBUTING.md`): what the public surface is (the `gb`
   command-line grammar and the `--describe` schema, the `gabbro`
   python API, the `libgb` C ABI, the RSF and `.prov.json` formats),
   what major, minor and patch mean for each, and the deprecation
   rule (a release of warning before removal).
2. **The C ABI**: an exported-symbol list (`gb_` prefix) checked in
   ci against the public headers, a version macro, and a statement
   of which structs are opaque. A gate, not new code.
3. **The release workflow**: on a tag, build the sdist and the
   universal wheel, run the full gate, publish to PyPI through
   trusted publishing (the maintainer registers the publisher,
   sect. 3.2), attach the SBOM, and open the tag's section in
   `HISTORY.md`. The SBOM: CycloneDX for the python package by a
   generator from the dependency policy's approved list, plus a
   hand-maintained components list for `libgb` and
   `third_party/pocketfft`. Every new dependency needs its
   `docs/design/dependency-policy.md` entry first (`PLAN.md` sect. 9
   rule 5).
4. **The conda-forge recipe**, drafted in the repository for the
   maintainer to submit once the first PyPI release exists.
5. **`GOVERNANCE.md`** (the maintainers of ADR 0005; how decisions
   are made, which is what the tree already practises: the
   maintainer rules and an ADR records it), **`SECURITY.md`**
   (private vulnerability reporting, supported versions), and
   **`TRADEMARK.md`** (the name and the artwork, what use is
   permitted; ADR 0001's search is the record).
6. **The release checklist**, `docs/release-checklist.md`, ending in
   the `CLAUDE.md` deletion across every repository of the family
   that carries one and the REUSE gate green in each.
7. **The DOI sweep**, when the maintainer supplies the DOIs: the
   wa_dnr `README.md`, the Kilauea material when it exists, the
   paper drafts.

The site needs nothing from this phase: phase 9 deploys when the
maintainer sets `SITE_DEPLOY`.

### 3.2 The maintainer's work

- **Counsel.** The review of `PLAN.md` sect. 1 and sect. 3,
  `CLEANROOM.md` (as amended by ADR 0069, if accepted),
  `PROVENANCE.md` and the CLA draft, before the first public release.
  Not Mines (the ruling of 2026-10-13); the choice of counsel is his.
- **PyPI.** The `gabbro` name is registered and nothing is published.
  Configure a trusted publisher on the project (GitHub Actions: the
  org, the repository, the workflow file, the environment name) so
  the release workflow of 3.1 item 3 can upload without a token.
- **conda-forge.** Submit the staged-recipes pull request from his
  account after the first PyPI release; the recipe of 3.1 item 4.
- **The GitHub org.** Make the repositories public at release; turn
  on private vulnerability reporting (what `SECURITY.md` points to);
  link the core repository to Zenodo so the release mints the DOI
  `PLAN.md` sect. 7.6.5 puts "at 1.0".
- **Hosting.** `PLAN.md` sect. 11 item 11 is still open: where
  `gabbro.ca` is served and its DNS.
- **The authorship offers**, `docs/design/authorship-offers.md`:
  seven owed and unsent, one conditional.
- **The dataset DOIs**, when they arrive, to the agent for the sweep.
- **ADR 0069**, accept or reject, and the `CLEANROOM.md` amendment
  that follows acceptance.
- **The `CLAUDE.md` gate's reach** (ADR 0070): five repositories, not
  two. Confirm.
- **The release**: its date, its number, the announcement, and
  `SITE_DEPLOY`.

## 4. Rules that still bind

Everything in the phase 5 to 9 handoffs' rules sections; one pull
request per logical change; nothing lands without its gate run; no
dependency without its policy entry; timestamps with the zone on
every living document; no `CLAUDE.md` survives the release.

## 5. Open at the time of writing

- `[DOI pending]` spots: the wa_dnr `README.md`; the Kilauea example
  when it exists. None written yet.
- The passive suite II and the `gabbro-inversion` forward-model ADR
  (`docs/phase-9-review.md` sect. 7): under discussion with the
  maintainer on 2026-10-30, not ruled.
- Carried from phase 8 (`docs/phase-8-review.md` sect. 6): the
  `oracle/` SPECFEM decks to replace, the parked
  `wip/pickdisp-pool`, the open D items named there.

## 6. Exit

`PLAN.md` sect. 8: it ships, and no `CLAUDE.md` is present in any
repository of the family.
