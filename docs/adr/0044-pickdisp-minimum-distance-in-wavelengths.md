# ADR 0044: `pickdisp` gates short pairs in wavelengths, per tier, with fractions allowed and the gate off by default

**Status:** accepted
**Date:** 2026-09-17
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 2 (`minlam=`,
`minlam2=`) and sect. 8 D7, `docs/phase-7-plan-review.md` sect. 5,
ADR 0043

Updated 2026-11-30 12:28 MST

Backfilled on 2026-09-26 from `two-station-v1.md` D7, "Ruled
2026-09-17 and built: the maintainer accepted it with two changes".

## Context

`dmin=` is a distance in metres for every frequency. Running the
chain as a flow on the synthetic array, a pair 560 m apart at 0.7 Hz
(a quarter wavelength) picked 360 m/s where the field's curve says
1650 m/s, and the tomography built its map on that. The literature's
rule is a distance of at least two or three wavelengths (Bensen and
others 2007 use three). The proposal was a `minlam=` parameter: a pair
with $r < \texttt{minlam}\mkern5mu c_\mathrm{ref}(f)/f$ is unpicked at that
frequency, the reference curve supplying $c_\mathrm{ref}$.

## Decision

Accepted on 2026-09-17 with two changes by the maintainer:

- Small arrays at low frequency need pairs below a wavelength, so
  `minlam=` takes fractions and is off by default (0).
- The Bessel picture of tier 2 holds below a wavelength where tier 1's
  far-field phase does not, so tier 2 has its own gate, `minlam2=`,
  defaulting to `minlam=`.

A column nearer than the gate is unpicked; a pair with fewer than
`minpicks=` columns left is not tried by that tier; `dmin=` stays as
an absolute floor.

## Consequences

- The wavelength rule is available but not imposed; a flow that wants
  the literature's two or three wavelengths sets it.
- The gate depends on the reference curve, which `ref=` already
  requires (ADR 0057).
- Also recorded with the ruling: `tier=auto` on 14 pairs takes minutes
  on a laptop because every ridge failure runs the fallback's full
  sweep, so a full run wants `tier=1` first and the fallback only on
  the pairs it lost.

## Addendum (2026-09-26 11:12 MDT): a second per-column gate, on the lag axis

Ruling 18 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a): "unpick a
column whose arrival $r\thinspace \mathrm{d}(f/c_{\mathrm{ref}})/\mathrm{d}f$ lies
past the last lag, counted and said". It is not a D item; it is
recorded here because it unpicks columns through the same per-tier
masks as `minlam=` and `minlam2=`, a column gated by either being
unpicked, and a tier left with fewer than `minpicks=` columns not
tried. Unlike this ADR's gate it has no parameter and is always on:
the fold's last lag is a property of the input, not a choice.
Recorded in `two-station-v1.md` (the note of 2026-09-26 11:12 MDT, sect. 3
item 9, sect. 3b and T4).

## Addendum (2026-09-27 12:29 MDT): the default stays off; wa_dnr sets 0.383

Two-station D8, ruled 2026-09-27 12:16 MDT (ADR 0066): tier 1's
far-field phase reads low below about half a wavelength, and a floor
at 0.383 wavelengths, the first zero of $J_0$ over $2\pi$, removed no
pick within 3 percent of $c(f)$ on the wa_dnr synthetic while taking
its map at 0.5 Hz from $-6.8$ to $+2.1$ percent. Making it this gate's
default would have reversed the ruling above, so it is set in the
wa_dnr flow's configuration only, `minlam=0.383`, and `minlam=` stays
off by default for the small arrays that need their short pairs.
