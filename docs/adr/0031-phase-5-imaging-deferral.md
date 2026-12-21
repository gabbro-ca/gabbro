# ADR 0031: Phase 5 defers the imaging tools, and its exit count is read against the deferral

**Status:** accepted; where imaging eventually goes is superseded by ADR 0015, and its hold is lifted in full by ADR 0082 (2026-12-21)
**Date:** 2026-09-06 (ruled), 2026-09-07 (the exit read against it at the phase 5 gate)
**Deciders:** aaronjgirard
**Related:** `docs/phase-5-progress.md` (2026-09-06),
`docs/phase-5-review.md` sect. 1, 5 item 1 and 8 item 1,
`docs/phase-6-handoff.md` sect. 1, `PLAN.md` sect. 5.4 and sect. 8
(phases 5 and 11), ADR 0015

Updated 2026-12-21 11:56 MST

Backfilled on 2026-09-26 from `docs/phase-5-progress.md` (the
paragraph on "Aaron's ruling of 2026-09-06") and
`docs/phase-5-review.md` sect. 8 item 1.

## Context

The phase 5 exit asked for at least forty Tier 2 tools, and the Tier
2 list of `PLAN.md` sect. 5.4 included an imaging half: `stolt`,
`phaseshift`/`gazdag`, `kirchhoff`/`kirmig`, and `radon`.

## Decision

The maintainer's ruling of 2026-09-06: the imaging half of phase 5
item 5 is deferred. When imaging is wanted "it will basically be RTM
and ETRI (his words)", in the separate wave and image packages rather
than the core, "plus maybe a small kirchhoff in the core for the
simplicity of other tasks (a quick QC migration to lean on)".
`stolt`, `phaseshift`/`gazdag`, full `kirmig`, and `radon` proper
stay on the list "as options, not commitments", and nobody picks one
up as next "without a fresh word from him".

At the gate on 2026-09-07 the exit condition was read against the
deferral: 27 new tools and a registry of 52 "satisfy the condition as
amended".

## Consequences

- The core ships no migration operator. The one core imaging tool
  contemplated is a small Kirchhoff for QC, recorded as a maybe.
- ADR 0015 (2026-09-13) later moved all wave and imaging work to phase
  11, after 1.0, and `PLAN.md` sect. 8 phase 11 now lists Kirchhoff,
  phase-shift and Stolt under `gabbro-image` beside RTM and ETRI.
- The phase 5 exit was judged against the amended count, and the gate
  record says so.
