# ADR 0061: `pickdisp` emits each pick's quality and a tier marker; the quality floor and `raytomo`'s data weights wait on it

**Status:** accepted
**Date:** 2026-09-24 (two-station D6), 2026-09-25 (tomography D5, and the build)
**Deciders:** aaronjgirard
**Related:** `docs/specs/two-station-v1.md` sect. 2 (`qout=`,
`tierout=`), sect. 3b and sect. 8 D6; `docs/specs/tomography-v1.md`
the rulings note of 2026-09-25 09:04 MDT and sect. 8 D5;
ADR 0043, ADR 0058; `docs/design/critic-review-2026-09-25.md`
finding 3.2

Updated 2026-09-26 11:10 MDT

Backfilled on 2026-09-26 from `two-station-v1.md` D6, "RULED
2026-09-24, the maintainer: split it, and do the cheap half", and
`tomography-v1.md` D5, "RULED 2026-09-25: stays pinned, and blocked on
`two-station-v1.md` D6". Both are among the eighteen D items ruled on
2026-09-24 and 2026-09-25, and each spec records the coupling to the
other, so one ADR records both.

## Context

`tier=auto` calls the seislib fallback exactly on the pairs the ridge
could not follow, the marginal ones. The fallback's flat-velocity
sweeps can return a curve from a noise-only pair, and `pickdisp`
discarded every quality number; a correction of 2026-09-24 found it
had no quality output for either tier. `raytomo` reads zero as "no
pick" but applies no data weights, so "a noise-only pick reaches the
velocity map weighted like a clean measurement. Quality discarded, no
floor, no downstream weight."

## Decision

**Two-station D6, split.** Emit the quality (decided): "Discarding a
number the fallback already computes is the defect; nothing else can
be calibrated until the distribution of those values can be seen."
Built 2026-09-25 as two new outputs. `qout=` carries each pick's
quality on the curves' own axes, zero where there is no pick: tier 1
writes the image value at the pick, in $[-1, 1]$, and tier 2 the
kernel-density amplitude, which its own threshold test uses. The two
"are not the same quantity and must not be compared", so `tierout=`
marks each pair 1 or 2. Defer the floor (decided): "A threshold is
policy and there is no basis for one yet", and choosing one now would
be inventing a constant tuned to nothing, which D2 and D4 both
refused.

**Tomography D5, stays pinned and blocked.** `raytomo` applies no
data weights; "this item cannot move until that lands, and when it
does the weight column follows here."

## Consequences

- The tier 2 translation returns a third column, the kernel-density
  amplitude, interpolated and smoothed along the velocity's path;
  anchor T7 still compares columns 0 and 1 against seislib and asserts
  the third finite and positive.
- A consumer that weights or thresholds reads `tierout=` beside
  `qout=`, and none does yet: the floor and the weights are both open
  follow-ups, not decisions.
- The external review of 2026-09-25 reports that tier 1's `qout` is
  one for noise (finding 3.2, queued for work).

## Addendum (2026-09-26 11:10 MDT): the floor is the user's

Ruling 14 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a), against the
recommendation of a hard 0.5: "I don't want to drop that
automatically. It needs a user-set parameter rather than a hard
0.5." The deferred floor is now `qfloor=` on `pickdisp`, off unless
given; set, it drops a tier 1 pair whose mean quality is under it,
names it and counts it on stderr, and does not try the fallback on
it. The measured ranges (noise-only pairs 0.03 to 0.43, signal pairs
0.93 and above) are guidance in its documentation, not a default.
The quality it reads is tier 1's as the first review's 3.2 rebuilt
it (6c0e1c8), the image averaged around the pick, not the image
value at the pick that the decision above describes. `raytomo`'s
weights (tomography D5) are unchanged. Recorded in
`two-station-v1.md` (the note of 2026-09-26 11:10 MDT, sect. 2,
sect. 3 item 8, T4 and D6).
