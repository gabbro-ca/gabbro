# ADR 0058: A `pickdisp` curve is linear between picked columns and zero outside the picked span

**Status:** accepted, with grid quantisation recorded as the piece to revisit
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 3 item 6, sect. 5
and sect. 8 D3, `tools/raytomo/tool.toml`, ADR 0054 (surface-wave
D2), ADR 0061 (pick quality)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/two-station-v1.md` sect. 8
D3, "RULED 2026-09-24, the maintainer: stays pinned, with the
quantisation noted as the piece to revisit", one of the eighteen D
items ruled on 2026-09-24 and 2026-09-25.

## Context

The ridge follower picks some columns of the frequency grid and skips
others. The maintainer's tree put the result on the grid with a cubic
spline and extrapolated beyond the picked span along the end slopes.
v1 pinned a simpler form and left the spline as v2.

## Decision

Stays pinned. Three choices, kept for three recorded reasons:

- **Linear between picked columns** is "the honest interpolant": a
  cubic spline invents curvature the data did not supply, and
  curvature in a dispersion curve is what an inversion reads as
  structure.
- **Zero outside the picked span** is an unmistakable "no measurement
  here" sentinel. The tree's slope extrapolation is indistinguishable
  downstream from a measured value, which is how a confident velocity
  appears at a frequency nothing constrained; deferring it to v2
  "defers a hazard rather than a feature".
- **Consistent end to end**, confirmed 2026-09-24 against
  `tools/raytomo/tool.toml`, which reads its input as "phase velocity
  in m/s, zero where a pair has no pick".

## Consequences

- Anyone changing the sentinel must change `raytomo` in the same
  breath.
- Picks are reported on the `nv=` velocity grid with no sub-cell
  interpolation, so precision has a floor of one cell, and by
  surface-wave D2's arithmetic that floor is 6 percent of the velocity
  at the slow end of a 200 to 3980 m/s axis and 0.3 percent at the
  fast end: worst where the measurement matters most. Sub-cell
  interpolation is cheap and standard and would remove it.
- Reassess when the pick scatter across a frequency band is measured
  and found to approach the cell size; at that point the grid, not the
  data, is the limit.
