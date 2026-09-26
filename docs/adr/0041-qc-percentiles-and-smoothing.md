# ADR 0041: `eventmask` reads the thesis's percentiles as counted from the top, and leaves the stacked envelope unsmoothed by default

**Status:** accepted
**Date:** 2026-09-16
**Deciders:** aaronjgirard
**Related:** `docs/specs/qc-chain-v1.md` sect. 3 steps 5 and 6,
sect. 10 D1 and D5, and the note "The maintainer's rulings of
2026-09-16 on sect. 10"; ADR 0042 (D2 to D4)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/qc-chain-v1.md` sect. 10,
D1 and D5, confirmed together: "D1 and D5 confirmed as pinned".

## Context

The QC chain reimplements the four-step workflow of Girard (2019)
ch. 3 from its published descriptions. The spec pins each sentence
that admits more than one mechanical reading and lists the pins for
the maintainer, who wrote the method. Two concern `eventmask`'s mask.
The thesis says the "top 20% of energy is set to zero, the bottom 70%
is left untouched, and the intervening 10% has a cosine taper
applied", and also speaks of "20th and 30th percentiles" (D1). It
calls the curve a "Scaled smoothed enveloped stack" without saying
how it is smoothed (D5).

## Decision

Both pins confirmed by the maintainer on 2026-09-16.

- **D1.** The percentiles are counted from the top: v1 reads them as
  the 80th and 70th percentiles from the bottom and parameterises the
  mask by the zeroed fraction `pct=` (default 20) and the ramped
  fraction `ramp=` (default 10).
- **D5.** The smoothing is exposed as `rect=`, a box smooth of the
  excess with the `smooth` tool's clipped box, default 1, which is no
  smoothing.

## Consequences

- The defaults reproduce the thesis's stated fractions, and a user
  changes them by the fraction of samples zeroed or ramped rather than
  by percentile rank.
- A quiet window still loses its loudest `pct` percent of samples. That
  is the published method's behaviour, and anchor Q1 pins it so it is
  not "fixed" by accident.
- The smoothing the text names but does not specify stays off unless
  a user asks for it with `rect=`.
