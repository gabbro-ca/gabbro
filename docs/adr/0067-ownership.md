# ADR 0067: The code and documentation are the maintainer's

**Status:** accepted
**Date:** 2026-10-09
**Deciders:** aaronjgirard
**Related:** ADR 0023 (the licences), ADR 0024 (DCO and CLA),
`docs/design/maintainer-attestation.md` sect. 3, `HISTORY.md`
(2026-09-04), `AUTHORS`, `NOTICE`, `REUSE.toml`

Updated 2026-12-03 14:56 MST

## Context

Since 2026-09-04 every source header has read "Copyright 2026 The
gabbro authors", with the holder left there "until counsel rules on
ownership" (`HISTORY.md`). The maintainer's attestation of
2026-09-25 (sect. 3) recorded his position that programs he wrote and
put to gabbro are his, and left open the audit's finding that work
done at the Center for Wave Phenomena may belong to the Center. ADR
0023 took Apache-2.0 for the code and CC-BY-4.0 for the documentation
on 2026-07-23 and named no decider. Nothing in the tree said who "The
gabbro authors" are.

## Decision

On 2026-10-09 the maintainer ruled that the work is his: "I am ready
to take full ownership. It is mine at this point." He confirmed
Apache-2.0 for the code.

"The gabbro authors" in the headers, `NOTICE` and `REUSE.toml`
names the people listed in `AUTHORS`, at present Aaron Girard alone
(four people since the addendum of 2026-12-01).
The headers keep that form rather than a personal name, so a later
contributor joins `AUTHORS` without a pass over every file.

The licence is stated in four places that agree: `LICENSE`
(Apache-2.0) and `LICENSE-docs` (CC-BY-4.0) at the root; the texts
under `LICENSES/` that the REUSE specification reads; the SPDX
header of every source file; and `REUSE.toml` for the files that
cannot carry a header. `reuse lint` passes on the tree, and ci fails
when it does not; it used to skip the lint on a runner without the
tool.

## Consequences

- The hold of 2026-09-04 is lifted: the copyright holder no longer
  waits on counsel's ruling on ownership.
- The "Written by Aaron Girard, Center for Wave Phenomena, Colorado
  School of Mines" line in each header stays. It records where and
  when the work was written.
- `PLAN.md`'s requirement of counsel review of sect. 1, sect. 3 and
  `PROVENANCE.md` before the first public release is unchanged by
  this ruling, and so is the CLA's draft status (ADR 0024).
- A file vendored or translated from another project keeps its own
  holder and licence beside ours: PocketFFT's BSD-3-Clause and the
  seislib translation's MIT notice are recorded in `REUSE.toml`.

## Addendum, 2026-10-13 21:28 MDT

The maintainer, 2026-10-13: he needs no input from Colorado School of
Mines on the work, and the work is not funded by the Center for Wave
Phenomena. The audit's finding that work done at the Center may
belong to the Center, which `docs/design/maintainer-attestation.md`
sect. 3 left open, therefore does not apply, and counsel is not asked
the narrower question that section framed for it. The counsel review
of `PLAN.md` sect. 1, sect. 3 and `PROVENANCE.md` before the first
public release still stands, and so does the CLA's draft status (ADR
0024).

## Addendum, 2026-12-01 14:07 MST

The maintainer's ruling of 2026-12-01 12:21 MST on issue #182, which
an outside review raised: `AUTHORS` lists the authors of the software
paper, the four of `CITATION.cff` as ruled on 2026-11-30 (Aaron
Girard, Jeffrey Shragge, Ahmed M. Ahmed, Daniel R. H. O'Connell).
"The gabbro authors" of the headers, `NOTICE` and `REUSE.toml` names
those four.

The first line of `AUTHORS` called the people it lists "the holders
of the copyright". With four names that is no longer what the list
says: one of the four has no commit in the repository, and there is
no CLA (ADR 0024), so a contributor who is not listed keeps the
copyright in what they wrote and licenses it under Apache-2.0. The
line is reworded to say so. How a later contributor joins the list
was not asked and is not ruled here.

## Addendum, 2026-12-01 14:14 MST: counsel's review is not a gate

Two sentences above say that the counsel review of `PLAN.md` sect. 1,
sect. 3 and `PROVENANCE.md` stands "before the first public release":
the third consequence, and the addendum of 2026-10-13. Both were true
when written. `PLAN.md` was amended on 2026-11-05 22:32 MST (the
maintainer's ruling, under phase 9): counsel's review is not a gate on
making the repositories public or on any release, and the review may
still be sought, beside development rather than ahead of it. This ADR
is read with that amendment; an outside review of 2026-12-01 (issue
#183) found the two in disagreement. Whether and when the review is
sought stays the maintainer's.

## Addendum, 2026-12-03 14:26 MST: the repositories go public on this record

An outside review of 2026-12-01 asked whose the code is (issues #184
and #185), and the question was held. The maintainer ruled on
2026-12-03, asked whether it holds the first public release: "ok yes
if its only mine and ahmeds and dan's then its ok. Later we can add
other students once it is public."

What the five repositories going public hold, read the same day from
the `Provenance:` line of every source on their main branches (the
core at `2c2a6cf2`, gabbro-passive at `9ea7d9d`, gabbro-inversion at
`fe574a1`, gabbro-wave at `2a5944c`, gabbro-image at `619183c`):

- The maintainer's own work, and implementations of published format
  specifications.
- Two packages of Ahmed M. Ahmed, each ported with his permission and
  under the Apache-2.0 `LICENSE` and `NOTICE` he put on it:
  `third_party/m8r_specfem2d/` and `third_party/sem3d_bridge/`.
- The HVSR tool of gabbro-passive, which derives from the published
  code of Daniel R. H. O'Connell (O'Connell, 2026, Zenodo,
  doi:10.5281/zenodo.19929263, CC-BY-4.0; ADR 0017), through the
  maintainer's own `hvsr_DRHO`. The attribution is in every source of
  the tool, in that repository's `NOTICE` and in
  `third_party/hvsr/MANIFEST.toml`. He is the fourth author
  (the addendum of 2026-12-01 14:07 MST).
- Two published open-source works, each under its own licence beside
  ours, as the Consequences above record: PocketFFT (BSD-3-Clause,
  `third_party/pocketfft/`) and the translation of seislib (Fabrizio
  Magrini, MIT, `third_party/seislib/`).

No source in the five names the unpublished work of anyone else.

So the release does not wait on a statement from Colorado School of
Mines or from the Center for Wave Phenomena. Code of other authors
comes in after the release, each with its author's consent on record
(ADR 0035).

## Addendum, 2026-12-03 14:56 MST: how a contributor joins `AUTHORS`

The maintainer's ruling of 2026-12-03 on what issue #182 still asked,
which the addendum of 2026-12-01 14:07 MST left unruled: a
contributor joins `AUTHORS` when the maintainers add them to
`CITATION.cff` at a release. The two lists stay one list.
`CONTRIBUTING.md` sect. 5 says so.
