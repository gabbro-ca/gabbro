# ADR 0067: The code and documentation are the maintainer's

**Status:** accepted
**Date:** 2026-10-09
**Deciders:** aaronjgirard
**Related:** ADR 0023 (the licences), ADR 0024 (DCO and CLA),
`docs/design/maintainer-attestation.md` sect. 3, `HISTORY.md`
(2026-09-04), `AUTHORS`, `NOTICE`, `REUSE.toml`

Updated 2026-12-01 14:14 MST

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
names the people listed in `AUTHORS`, at present Aaron Girard alone.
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
