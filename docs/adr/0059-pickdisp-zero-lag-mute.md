# ADR 0059: The zero-lag mute is a hard window at $r/v_{f\max}$ with a cosine roll-on

**Status:** accepted, with a floor recorded as the reassess item
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 2 (`mute=`),
sect. 3 item 1, sect. 5 and sect. 8 D4, ADR 0057 (D2)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/two-station-v1.md` sect. 8
D4, "RULED 2026-09-24, the maintainer: stays pinned, with a floor
flagged as the reassess item", one of the eighteen D items ruled on
2026-09-24 and 2026-09-25.

## Context

Before picking, each pair's correlation is muted around zero lag.
v1 zeroes $|\tau| < r/v_{f\max}$ and rolls on with a cosine of
`mute=` times that length. The maintainer's tree also applied a
Gaussian taper whose width scaled with distance in a way tuned to one
survey.

## Decision

Stays pinned, for D2's reason. "`r/vfmax=` is a physical criterion,
everything arriving faster than the fastest plausible surface wave,
and it travels to any survey"; a Gaussian with constants tuned to one
survey does not, and tuned constants are the same trap as a borrowed
reference curve. The cosine roll-on meets the real concern behind the
tree's Gaussian, that a hard edge rings through the band-pass.

## Consequences

- The ruling records a gap, "the one the Kilauea array is stuck on".
  A mute proportional to $r$ shrinks to nothing at short distance: at
  $r = 300$ m with $v_{f\max} = 3500$ m/s the muted half-width is
  0.086 s. The zero-lag artifact does not shrink with distance; its
  width is set by the measurement bandwidth, roughly $1/(2\pi b f_k)$,
  about 2 s at a 0.4 Hz centre with $b = 0.2$. Short pairs are
  under-muted by more than an order of magnitude.
- Two causes with two scalings, $\propto r$ for the too-fast arrivals
  and $\propto 1/\text{bandwidth}$ for the band-limited spike, are
  served by one distance-proportional rule.
- Reassess with a floor, $\max(r/v_{f\max}, w)$ for a $w$ set by the
  bandwidth of the consumer's band set, when short-offset pairs are
  seen to misbehave. It is not specified now because $w$ depends on a
  band set this spec does not own and has not been measured.
