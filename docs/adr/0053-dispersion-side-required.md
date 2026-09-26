# ADR 0053: `dispersion` refuses to fold a two-sided gather silently; `side=` must say which branch

**Status:** accepted
**Date:** 2026-09-24 (ruled), 2026-09-25 (built)
**Deciders:** aaronjgirard
**Related:** `docs/specs/surface-wave-v1.md` the change note of
2026-09-24 22:17 MDT, sect. 2 and sect. 9 D1; ADR 0015, ADR 0040
(`side=` in `ellipticity`), ADR 0054 (D2), ADR 0057 (two-station
D2); `docs/design/critic-review-2026-09-25.md` finding 3.10

Updated 2026-09-26 11:20 MDT

Backfilled on 2026-09-26 from `docs/specs/surface-wave-v1.md` sect. 9
D1, "RULED 2026-09-24, the maintainer: the default serves the passive
case", one of the eighteen D items ruled on 2026-09-24 and
2026-09-25.

## Context

v1 of the phase-shift transform took offsets by magnitude,
multiplying by $\exp(+i\omega |x|/c)$ unconditionally, so both
branches of a virtual-shot gather imaged the same moveout. That is
right for a split-spread active-source gather. For a directional noise
field the two branches differ in amplitude, and sometimes in apparent
moveout, because the source distribution is asymmetric rather than
the structure; folding then averages two branches that disagree and
says nothing about having done so. ADR 0015 puts passive and
continuous data at the centre of what gabbro is, "so the default must
not be the one aimed at the other user".

## Decision

The tool refuses to guess. If the offsets are one-sided there is no
question and nothing changes. If they carry both signs, `side=` is
required: `fold` (the v1 magnitude behaviour), `causal` (positive
offsets), or `acausal` (negative offsets). Offsets come from
`o2`/`d2` or from `x=`, so which case holds is known before any
transform runs.

Two precedents are cited as making this the house pattern: surface-wave
D2 already requires `nv=` rather than defaulting it, "on the same
reasoning that no single default is right for both kinds of survey",
and `side=causal`/`side=acausal` is already the project's vocabulary
from the ellipticity consumer.

## Consequences

- A split-spread gather that needed no parameter now needs
  `side=fold`: one parameter landing on the rarer case, with the
  refusal message naming the fix.
- `fold` is the v1 code path unchanged, so a gather that worked before
  works identically once the parameter is given.
- Built 2026-09-25 with `test_dispersion_side`: on a synthetic whose
  branches move out at 400 and 600 m/s, each side recovers its own
  velocity within a bin, and the fold returns 605 m/s, a velocity
  neither branch has, on a worse panel than either.
- The external review of 2026-09-25 reports that `side=` is read as
  the lag branch and that `dispersion` ignores the time origin
  (finding 3.10, queued for work).
- Amended 2026-09-26 11:20 MDT: the parameter is `offsets=`, the maintainer's
  ruling of 2026-09-26 (`docs/design/critic-review-2026-09-26.md`
  sect. 9a, item 23), since its values are the offset's sign; `side=`
  is kept as an alias, so a flow that says `side=` works unchanged
  and one that says both is refused as a parameter given twice.
