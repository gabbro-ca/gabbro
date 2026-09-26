# ADR 0047: Phase 7's exit is met on a real continuous array dataset, and the same flow on open data is phase 8's first example

**Status:** accepted; amends the first clause of ADR 0015's phase 7 exit
**Date:** 2026-09-17
**Deciders:** aaronjgirard
**Related:** ADR 0015 ("Phase 7, restated", **Exit**),
`docs/phase-7-plan-review.md` sect. 2 item 4, sect. 3 and sect. 4,
`PLAN.md` sect. 8 (phases 7 and 8), `docs/phase-7-review.md` (the
correction of 2026-09-25), `docs/phase-7-evidence.md`,
`docs/design/wa-dnr-reproduction.md` sect. 5, ADR 0034

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-7-plan-review.md` sect. 2
item 4 and the sect. 4 amendment the maintainer accepted on
2026-09-17.

## Context

ADR 0015 set phase 7's exit: the ambient-noise chain "runs end to end
under the flow engine on an open continuous dataset and produces a
velocity map". By 2026-09-17 the chain had run on the WA DNR cubes,
the strongest possible test of the passive line but the
maintainer's own project data, run in scratch on the principal
investigator's grant and not redistributable at the time. The open
GSN pair (II.COCO and II.KAPI) is two stations, one path, and gives
no map. As written, the exit could not be met on open data until WA
DNR agreed to a subset or another open array was found.

## Decision

The plan review proposed, and the maintainer accepted on 2026-09-17,
two sentences in place of one. `PLAN.md` sect. 8 now reads, for phase
7: the chain "runs end to end under the flow engine on a real
continuous array dataset and produces a velocity map, recorded in the
review packet with hashes and commands and committed nowhere"; and,
appended to phase 8: "The passive chain flow on an open dataset,
nightly, is the first of the ten reproducible examples."

The review's reason: close the phase against a criterion it can meet,
and hand phase 8 the open-data obligation explicitly, since phase 8 is
already where the plan puts nightly examples.

## Consequences

- Phase 7 closed on 2026-09-25 against the amended clause, on the WA
  DNR Horse Heaven Hills array, 144 stations by 1200 hourly windows.
  The first signed closure quoted ADR 0015's original wording instead,
  and `docs/phase-7-review.md` carries the correction of 2026-09-25.
- The packet stays off-repo by design; `docs/phase-7-evidence.md`
  commits its hashed summary so a reader can check the closure
  without it.
- Phase 8 owes the chain on an open dataset, nightly. The WA DNR data
  is expected to become public with a DOI in October 2026, which is
  what makes that example citable (`docs/phase-8-handoff.md` sect. 4).
- The synthetic generator in the example directory keeps the flow
  runnable anywhere in the meantime.
