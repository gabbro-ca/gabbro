# ADR 0065: The L-curve weight is chosen per frequency and per run, which holds only while the weight carries units

**Status:** accepted; entangled with tomography D7, whose status the records do not agree on
**Date:** 2026-09-25
**Deciders:** aaronjgirard
**Related:** `docs/specs/tomography-v1.md` the rulings note of
2026-09-25 09:04 MDT, sect. 2 (`epsmode=`), sect. 3 item 5 and
sect. 8 D6 and D7, ADR 0062, `docs/adr/backfill-2026-09-26.md`

Updated 2026-09-26 11:05 MDT

Backfilled on 2026-09-26 from `docs/specs/tomography-v1.md` sect. 8
D6, "RULED 2026-09-25: stays pinned, and it is entangled with D7",
one of the eighteen D items ruled on 2026-09-24 and 2026-09-25.

## Context

Under `epsmode=lcurve`, `raytomo` inverts once per weight of a
log-spaced sweep, records misfit and roughness, and takes the corner
(the triangle method by default), independently at each frequency, as
Shragge's report does. Nothing is shared across frequencies, and
smoothing along the frequency axis was left as a later addition "if
the maps ask for it".

The roughness weight $\rho$ multiplies a slowness difference per cell
(s/m) against traveltimes in seconds, so its useful range scales with
the ray lengths (D7): on the synthetic WA DNR array the map settles
only between $\rho = 10^4$ and $10^5$, and the default sweep of 0.1 to
1000 never reaches it.

## Decision

Stays pinned: per frequency and per run. The ruling states the
condition: "Per frequency is right *while the weight is dimensional*,
because the corner then sits in a different place at each frequency
for reasons that are units rather than physics, which is what D7
measured. **So D6 is safe only while D7 is unresolved.** If D7's
dimensionless scaling lands, sharing along the frequency axis becomes
worth revisiting."

## Consequences

- Each frequency picks its own corner, and some of the variation
  between corners is units rather than physics.
- The two items "look independent and are not": a change to D7 reopens
  this one.
- Until D7 changes, a flow sets `epsmin=` and `epsmax=` explicitly to
  bracket the useful range.
- The records disagree on whether D7 has been ruled; the backfill
  inventory lists it as open for that reason.

## Addendum (2026-09-26 11:05 MDT): `lcurve` is the default

Ruling 20 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a): "make lcurve
the default now that the sweep reaches the corner". `epsmode=` now
defaults to `lcurve`, where it was `fixed`; the choice stays per
frequency and per run as decided above, and `rdamp=` is read only
under `fixed` and `coverage`. Recorded in `tomography-v1.md` (the
note of 2026-09-26 11:05 MDT, sect. 2 and D6).
