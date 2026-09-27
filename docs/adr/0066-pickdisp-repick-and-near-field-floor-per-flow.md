# ADR 0066: `pickdisp` re-picks a walked pick on the reference's branch only when asked, and the near-field floor is a flow's setting

**Status:** accepted
**Date:** 2026-09-27
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` the head note of
2026-09-27 11:04 MDT, sect. 3 item 5, sect. 3b and sect. 8 D8;
`docs/design/critic-review-2026-09-26.md` sect. 9b and 9c, rows 33
and 34; ADR 0044, ADR 0057

Updated 2026-09-27 12:30 MDT

## Context

The internal review of 2026-09-26 found two cycle walks. On a 10.5 km
pair with the exact reference, tier 2 returned a curve two and a half
cycles fast (`n07`); on the wa_dnr synthetic, tier 1's ridge chain
slipped one to five cycles fast above 2 Hz, and the map there was 12
to 17 percent high at 192 windows. The first recommendation was to
refuse a pick more than a cycle from `ref=`. The maintainer ruled
against dropping picks by default: "I am afraid that default dumping
of picks and not coming back to them results in worse results from
potentially not enough data input", and asked for a re-pick instead,
and for the 0.5 Hz shift the re-pick showed to be found and fixed.

Two measurements shaped the decision. First, a re-pick onto the
reference's branch trusts the reference to half a cycle, which the
tool cannot check: with a reference 10 percent off and six unpicked
columns in each of 40 noisy images, a rule that re-picked after any
gap put 767 of 1117 picks more than 3 percent off, where the ridge
alone put 9. Second, the 0.5 Hz shift was not the re-pick's. It kept
two pairs 0.09 and 0.19 wavelengths long in tier 1, whose far-field
phase reads low in the near field: a median pick error of $-36$,
$-20$, $-10$ and $-7.5$ percent for pairs under 0.2, 0.2 to 0.3, 0.3
to 0.383 and 0.383 to 0.5 wavelengths on the synthetic, and $-9$,
$-7$, $-3$ and $-2$ on an ideal $J_0$ volume. The two volumes
disagree, so a model of the near-field phase would not carry to real
data; 0.383 wavelengths, the first zero of $J_0$ over $2\pi$, is
also where tier 2 finds no zero crossing.

## Decision

- `repick=` (y or n, n by default). Under `y`, a tier 1 candidate
  more than half a local cycle from `ref=` is chosen again around the
  reference and held to `jump=` against it, and a tier 2 curve more
  than a cycle from `ref=` is moved whole by the number of
  zero-crossing branches, $\pi$ each in $2\pi f r / c$, that brings
  it nearest. Both are counted on stderr; nothing is dropped.
- Ruled 2026-09-27 12:16 MDT, "repick+ is set only in the wa_dnr
  config", read as the re-pick and the floor together: the wa_dnr
  flow sets `repick=y` and `minlam=0.383` in its configuration, and
  neither tool default changes. ADR 0044's gate stays off by
  default.

## Consequences

- Without `repick=` every output is as before, byte for byte on the
  wa_dnr synthetic.
- On wa_dnr's 192 windows the map at 3, 4 and 5 Hz goes from +12,
  +16 and +13 percent to +2, +2 and 0, and at 0.5 Hz to +2.1; its
  `check.py` now claims the picks and the map from 0.5 to 5 Hz, and
  held on seeds 2026, 7 and 11.
- `n07` asks for `repick=y`, its reference being the exact curve, and
  passes: tier 2's worst miss goes from +18.2 to +0.7 percent on the
  same 38 columns.
- A flow whose reference is not its own, a regional model or another
  array's curve, keeps the ridge's continuity and the walks with it;
  the knob is there when the reference can be argued to half a cycle.
- Every pick the floor removed on the wa_dnr synthetic was more than
  3 percent off $c(f)$; a small array loses its shortest pairs at its
  lowest frequencies, which is what it can no longer measure.
