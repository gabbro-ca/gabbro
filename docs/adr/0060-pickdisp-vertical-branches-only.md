# ADR 0060: Two-station picking uses the vertical-component ($J_0$) branches only, until each horizontal form has its own anchor

**Status:** superseded by ADR 0072 (2026-11-17)
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 3b, sect. 5 and
sect. 8 D5, `docs/specs/surface-wave-v1.md` sect. 9 D6,
`gabbro-passive/docs/specs/xcorr-v1.md` sect. 3 (rotation),
`PLAN.md` sect. 9 rule 1, ADR 0043

Updated 2026-11-17 09:43 MST

Backfilled on 2026-09-26 from `docs/specs/two-station-v1.md` sect. 8
D5, "RULED 2026-09-24, the maintainer: stays pinned, with the two
notes below", one of the eighteen D items ruled on 2026-09-24 and
2026-09-25.

## Context

`pickdisp` measures Rayleigh phase velocity from the ZZ correlation,
whose diffuse-field cross-spectrum is $J_0$-shaped. The seislib
routines it translates also carry horizontal-polarization branches
($J_0 - J_2$ forms for Love and radial Rayleigh), which the
translation drops. The correlator already writes all nine
component blocks with rotation.

## Decision

Stays pinned: vertical-component branches only, "on anchors, not on
effort". The generalization is not one formula with a component
index. Each component pair has its own Bessel form, and they split by
wave type, Rayleigh from ZZ against Love from TT and the radial pairs,
out of the Aki SPAC relations and the Kästle and Magrini line already
cited. Each needs its own anchor pinned. Writing them from a general
recollection of SPAC is what `PLAN.md` sect. 9 rule 1 forbids, and a
wrong sign or a missing $J_2$ term yields a plausible curve rather
than an obvious failure. Nothing is foreclosed by waiting: the
horizontal forms are a pure consumer addition, with no upstream
change to regret.

## Consequences

- **Note 1, the trigger is approaching.** The maintainer's Kilauea
  tree carries a multicomponent plan, so "waits for a use" is unlikely
  to hold. When it fires, the gating item is the citation, not the
  code: identify the anchors before anyone is in a hurry.
- **Note 2, an otherwise invisible dependency.** Love from TT requires
  the handedness of T, and the WA DNR comparison found exactly that
  mismatch: the reference takes T clockwise from R where gabbro takes
  it counterclockwise. For ZZ the difference does not show; the moment
  TT is used it is a sign error in the measurement. This item
  therefore depends on surface-wave D6 (a directional convention
  recorded in the output header) being settled first, and D6 was
  raised on 2026-09-24 and is not decided.
