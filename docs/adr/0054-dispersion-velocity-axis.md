# ADR 0054: The phase-velocity axis of `dispersion` is uniform in velocity, and `nv=` is required

**Status:** accepted, with a caveat recorded for reassessment
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/surface-wave-v1.md` sect. 2 and sect. 9 D2,
`tools/dispersion/tool.toml`, ADR 0053 (D1), ADR 0056 (D4),
ADR 0058 (two-station D3)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/surface-wave-v1.md` sect. 9
D2, "RULED 2026-09-24, the maintainer: stays pinned, with the caveat
written down so it can be reassessed later", one of the eighteen D
items ruled on 2026-09-24 and 2026-09-25.

## Context

The panel's second axis could be sampled uniformly in velocity or in
slowness. v1 pinned velocity, with `nv=` required rather than
defaulted, since no default is right for both a 10 m geophone line and
a 3 km node grid.

The spec records that the sampling argument cuts the other way. The
transform's phase is linear in slowness and an array resolves slowness
uniformly, so equal information per column means equal steps in $p$,
which a velocity-uniform axis does not give. On the WA DNR axis, 316
samples from 200 to 3980 m/s, the step is 6 percent of the velocity at
the slow end and 0.3 percent at the fast end: twenty times coarser
where surface waves live than where nothing is.

## Decision

Stays pinned. Three reasons are recorded: uniform velocity is the
cited anchor (Park, Miller and Xia; the MASWaves implementation);
picking, plotting and every downstream consumer expect a velocity
axis; and "above all" the imbalance is not a property of the tool but
of choosing `vmax=` far above the modes of interest.
`vmin=200 vmax=1000 nv=316` gives 2.5 m/s steps, 1.25 percent at the
slow end. "The cost of the pin is wasted columns, never a wrong
answer."

The guidance is written where a user meets it, in the tool's
description and so in the generated `docs/tools/dispersion.md`.

## Consequences

- `dispersion` samples uniformly in velocity while `beamsteer` samples
  uniformly in slowness. That is deliberate, the reasoning is at D4
  (ADR 0056), and "the two are not to be harmonised".
- Reassess if a flow needs a wide velocity range at genuine resolution
  across all of it, or if the slow end is ever shown to be
  undersampled on real data rather than on this argument; a
  slowness-uniform option can be added then without disturbing the
  default.
- The same cell floor limits `pickdisp`'s reported precision, which
  two-station D3 records as the piece to revisit (ADR 0058).
