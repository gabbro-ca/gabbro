# ADR 0057: `pickdisp` requires a reference curve; there is no built-in default

**Status:** accepted
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 2 (`ref=`) and
sect. 8 D2, `tools/pickdisp/tool.toml`, ADR 0053 (surface-wave D1),
ADR 0054 (surface-wave D2), ADR 0059 (D4), ADR 0062 (tomography D1)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/two-station-v1.md` sect. 8
D2, "RULED 2026-09-24, the maintainer: stays pinned, with one
documentation addition", one of the eighteen D items ruled on
2026-09-24 and 2026-09-25.

## Context

The two-station phase measurement is ambiguous by whole cycles, and
the reference curve chooses the branch: tier 1 follows the ridge from
the reference's value, with a proximity width of half the local cycle
jump. The maintainer's tree had a built-in default curve, an
ocean-bottom-node curve that does not travel to other surveys.

## Decision

Stays pinned: `ref=` is required. The flow makes a reference from the
virtual-shot gather with `dispersion` and `pickpanel`, or the user
supplies one.

The ruling calls this the house pattern for the third time, after
`nv=` (surface-wave D2) and `side=` (surface-wave D1): refuse to guess
where no default is right. The reason recorded is that it matters
most here. A wrong reference does not fail visibly: it returns a
smooth, plausible curve on the wrong cycle, which inverts to a smooth,
plausible, wrong model. "Silent and systematic is the worst failure
class available", and an ocean-bottom-node default shipped to someone
working a volcano flank or a geophone line would be that trap. The
ergonomic cost is near zero, because the flow builds the reference
from two tools it already runs.

The documentation addition, done 2026-09-24: `tools/pickdisp/tool.toml`
now says what a wrong reference costs, not only how `ref=` is used.

## Consequences

- Every `pickdisp` run states its reference, and the minimum-distance
  gate in wavelengths reads the same curve (ADR 0044).
- The cycle ambiguity is managed, not removed: a reference a full
  cycle off at the top of the band is a documented failure of tier 1
  (anchor T2).
- The eikonal route named as tomography's successor has no branch
  integer and would dissolve this item rather than refine it
  (ADR 0062).
