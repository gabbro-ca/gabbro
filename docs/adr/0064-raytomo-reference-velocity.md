# ADR 0064: `raytomo` linearises about one reference velocity per frequency, not a reference map

**Status:** accepted
**Date:** 2026-09-25
**Deciders:** aaronjgirard
**Related:** `docs/specs/tomography-v1.md` sect. 2 (`vref=`),
sect. 3 item 2 and sect. 8 D4

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/tomography-v1.md` sect. 8
D4, "RULED 2026-09-25: stays pinned", one of the eighteen D items
ruled on 2026-09-24 and 2026-09-25.

## Context

The inversion solves for a slowness perturbation about a uniform
reference, seislib's delay formulation: $d_k = t_k - r_k s_0$ with
$s_0 = 1/v_{\mathrm{ref}}$. v1 takes one reference velocity per
frequency: the mean of the picks by default (seislib's), the median
(the Shragge report's `velmode`), or a given value. A reference map is
not an input.

## Decision

Stays pinned. "Per frequency is right, since the point is that the
reference tracks dispersion. A reference *map* is the real upgrade,
since it linearises about a laterally varying model rather than a
constant, but that needs an iteration scheme this tool does not
have."

## Consequences

- Each frequency's map is a slowness perturbation about a uniform
  reference that tracks the dispersion from one frequency to the
  next.
- Reassess when the tool iterates.
