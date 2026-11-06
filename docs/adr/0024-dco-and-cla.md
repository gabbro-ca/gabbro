# ADR 0024: Every commit carries a DCO sign-off, and a CLA is wanted but stays a draft until counsel reviews it

**Status:** accepted; the CLA half superseded 2026-11-06 (addendum): no CLA
**Date:** 2026-07-23
**Deciders:** not named in the source; the CLA drafts landed the same day as ADR 0005, under aaronjgirard's sign-off
**Related:** `PLAN.md` sect. 3.5 and sect. 11 items 1 and 4,
`CONTRIBUTING.md` sect. 1a and 1b, `CLA/README.md`, ADR 0005,
ADR 0023

Updated 2026-11-06 13:59 MST

Backfilled on 2026-09-26 from `CONTRIBUTING.md` sect. 1b,
`CLA/README.md` ("Why a CLA in addition to DCO" and "Activation"),
and `HISTORY.md` (2026-07-23, "CLA drafts landed (DRAFT status)").

## Context

`PLAN.md` sect. 3.5 requires a DCO sign-off on every commit, "lighter
than a CLA and sufficient". Sect. 11 item 4 asks whether a CLA is
also wanted, observing that "DCO alone forecloses future
relicensing, which is arguably a feature". Item 1 pairs the two: "If
any corporate sponsor may want to build proprietary derivatives,
Apache-2.0 and a CLA."

## Decision

Both, in sequence. The DCO is required now, on every commit
(`CONTRIBUTING.md` sect. 1a). A CLA derived from the Apache ICLA and
CCLA is wanted, and was drafted on 2026-07-23 (`CLA/ICLA.md`,
`CLA/CCLA.md`), but it is not in force.

The reasons recorded: the DCO alone forecloses relicensing, and "we
want to keep the option of relicensing open (for example, if a
corporate sponsor requires it, or if the community later chooses a
different permissive license)" (`CONTRIBUTING.md` sect. 1b); the CLA
also restates the patent grant and covers a contributor whose
employer holds the relevant rights (`CLA/README.md`).

Activation needs four things (`CLA/README.md`, "Activation"): counsel
review of the adapted text, a named receiving party (ADR 0005 names
the two maintainers for now), a signing workflow, and an ADR that
flips the status from draft to in force.

## Consequences

- Until activation, contributions from anyone other than the initial
  maintainers are held in review (`CONTRIBUTING.md` sect. 1b).
- The relicensing option covers only contributions made after a CLA
  is in force. Everything merged under the DCO alone keeps the
  consent problem the CLA exists to avoid.
- Activation waits on `PLAN.md` sect. 11 item 8 (who is counsel, and
  when they review), which is open.

## Addendum, 2026-11-06 13:59 MST

The maintainer, 2026-11-06: no CLA. The DCO sign-off of
`CONTRIBUTING.md` sect. 1a is the only legal step a contribution
takes, and contributions from anyone are reviewed on their merits, not
held for a signature. The relicensing option is given up: moving the
code to another licence would need the consent of every contributor,
which `PLAN.md` sect. 11 item 4 already called "arguably a feature".
Apache-2.0 carries its own patent grant. The drafts stay in `CLA/` as
a record, marked not adopted, and the activation steps above will not
be taken.
