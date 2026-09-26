# ADR 0038: A passive program with a GPU backend lands wholly in `gabbro-passive`, its cpu path included

**Status:** accepted
**Date:** 2026-09-14 (the correlator), 2026-09-16 (HVSR), 2026-09-17 (the general rule, `PLAN.md` sect. 5.4 amended)
**Deciders:** aaronjgirard
**Related:** `gabbro-passive/docs/specs/xcorr-v1.md` sect. 1 and
sect. 11 item 1, `docs/specs/surface-wave-v1.md` sect. 7 and D5,
`gabbro-passive/docs/specs/hvsr-v1.md` sect. 7 D1,
`docs/phase-7-plan-review.md` sect. 2 items 1 and 8 and sect. 4,
`docs/phase-7-handoff.md` sect. 2, `PLAN.md` sect. 5.4, ADR 0014,
ADR 0015, ADR 0037

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `xcorr-v1.md` sect. 11 item 1,
`surface-wave-v1.md` D5, `hvsr-v1.md` D1, and
`docs/phase-7-plan-review.md` sect. 2 item 1 with its sect. 4
amendment. This ADR lives in the core, as ADR 0014 and ADR 0015 do,
because `gabbro-passive` has no `docs/adr/` of its own.

## Context

ADR 0014 and ADR 0015 said the passive CPU programs land as core
registry tools and the GPU kernels land in `gabbro-passive`;
`docs/design/passive-suite.md` sect. 3 listed "HVSR CPU" among the
core tools. The device story (ADR 0037) makes a GPU tool one tool
with two backends, whose cpu path is the agreement reference, and the
phase 7 plan as written would have put those two backends in two
repositories.

## Decision

- **The correlator, 2026-09-14.** "RULED 2026-09-14, the maintainer
  approved: the whole tool, cpu backend included, lives in this
  repository." ADR 0015's line that CPU programs land as core registry
  tools "is refined for this one tool; the other passive CPU tools land
  in the core as written." The reason recorded is that splitting
  its backends across two repositories "would recreate the twins with
  a version skew added" (`xcorr-v1.md` sect. 1).
- **HVSR, 2026-09-16.** Flagged as surface-wave D5 on the correlator's
  precedent, then "proposed 2026-09-16 and acted on the same day; the
  maintainer can still move it" (`hvsr-v1.md`), its D1 "Confirmed by
  action, reversible by moving four files." The plan review records it
  as ruled on 2026-09-16.
- **The general rule, 2026-09-17.** The plan review found the plan's
  sentence "wrong twice" and proposed one rule, which the maintainer
  accepted and `PLAN.md` sect. 5.4 now carries: "A passive program with
  a GPU backend lands wholly in `gabbro-passive`, its cpu path
  included, as one tool with two backends; a program with no GPU
  backend is a core registry tool." The same amendment made the
  registry, not the plan's tier lists, the inventory from phase 7 on.

## Consequences

- `xcorr` and `hvsr` live in `gabbro-passive`; the QC chain, the
  dispersion tools, the pickers and `raytomo` are core registry tools.
  `ellipticity`, which has no GPU backend, also lives in the sibling,
  as the consumer that fixes the correlator's rotation convention
  (`xcorr-v1.md` sect. 8).
- A tool's two backends version together and are held to each other
  by one agreement gate in one repository.
- A user without a card still installs the sibling to get the cpu
  correlator; there is no cpu-only correlator in the core.
- Moving HVSR back would be moving four files, as its spec says.
