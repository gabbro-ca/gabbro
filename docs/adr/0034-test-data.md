# ADR 0034: Real test data is the maintainer's own open data, continuous and passive first, used black-box in scratch and committed nowhere

**Status:** accepted
**Date:** 2026-09-08
**Deciders:** aaronjgirard
**Related:** `docs/phase-6-review.md` sect. 8 item 1,
`docs/phase-7-handoff.md` sect. 1 (standing rulings),
`docs/design/passive-suite.md` sect. 4,
`docs/design/overthrust-model-pin.md`, `PLAN.md` sect. 5.5 and
sect. 9 rule 4, ADR 0015, ADR 0047 (the phase 7 exit)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-6-review.md` sect. 8 item 1
and the standing ruling as `docs/phase-7-handoff.md` sect. 1 restates
it.

## Context

The phase 6 exit named a Teapot Dome or Stratton line. Both mirrors
were dead, and phase 6 substituted two public-domain USGS lines. Late
in the phase the maintainer supplied a real continuous-recording
vendor line, which improved the SEG-Y spec three times
(`docs/phase-6-review.md` sect. 7b). `PLAN.md` already kept parity
outputs out of the tree (sect. 5.5) and barred any fixture whose
licence cannot be stated (sect. 9 rule 4).

## Decision

At the phase 6 gate the maintainer accepted the USGS substitution and
set a direction "stronger than the old names: test on his own open
datasets, with a focus on continuous and ambient/passive data". The
phase 7 handoff carries it as a standing ruling: "the maintainer's
own open datasets, continuous and ambient/passive focus; black-box in
scratch, commit nothing. Every real file so far has improved a spec;
expect that and welcome it."

## Consequences

- Real data is a verification anchor run by hand in scratch, never a
  committed fixture; ci runs on generated fixtures and closed forms.
  A real run is recorded by its hashes and commands
  (`docs/phase-7-evidence.md`), not by its data.
- The ruling named continuous and passive data as the corpus, which
  ADR 0015 cites among its reasons for making phase 7 the passive
  phase.
- Real files are expected to veto specs, and the phase 7 specs say so
  in their status lines ("real data holds the veto").
- Data that is not the maintainer's own, or not open, needs its own
  permission: the WA DNR raw cubes ran in scratch on the principal
  investigator's grant (`docs/design/wa-dnr-reproduction.md` sect. 5,
  D1), and the proprietary BHP Ocelot volumes are not used even in
  scratch (`docs/specs/two-station-v1.md` T5).
