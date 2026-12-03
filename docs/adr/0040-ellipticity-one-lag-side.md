# ADR 0040: `ellipticity` can keep one side of the lag axis before the ratio, and `side=both` stays the default

**Status:** accepted
**Date:** 2026-09-15
**Deciders:** aaronjgirard
**Related:** `gabbro-passive/docs/specs/xcorr-v1.md` sect. 8 and
sect. 11 item 4 (and corrections 5 to 8), ADR 0038, ADR 0053
(`dispersion side=`)

Updated 2026-11-30 12:17 MST

Backfilled on 2026-09-26 from `xcorr-v1.md` sect. 11 item 4 ("RULED
2026-09-15, the maintainer approved the one-side option") and
sect. 8, "One lag side, `side=`".

## Context

`ellipticity` estimates the Rayleigh $H/V$ ratio from the nine-block
rotated correlation volume, entirely in the frequency domain:
$\alpha = \tfrac12 (-i\thinspace C_{ZR} + i\thinspace C_{RZ})\thinspace\overline{C_{ZZ}} / (|C_{ZZ}|^2 + \varepsilon Q)$. Working the formula through a
synthetic showed the ratio is $H/V$ only for a one-way field. With
energy crossing the pair from both ends the two directions enter the
numerator with opposite signs: a balanced two-sided field gives
$-i\thinspace\eta \tan(kD)$ and an isotropic field
$-i\thinspace\eta\thinspace J_1(kD)/J_0(kD)$, neither of them $H/V$, and real ambient
noise is rarely one-way.

## Decision

The maintainer approved the one-side option on 2026-09-15.
`side=causal` keeps the positive lags (energy travelling receiver to
master) and `side=acausal` the negative lags, by a window applied in
lag to each of ZR, RZ and ZZ before the ratio; the two windows sum to
one, so the causal and acausal blocks add back to the unwindowed
ones exactly. `side=both`, the default, stays the frequency-domain
ratio of the ruling that admitted the tool, with its one-way reading.

## Consequences

- For pairs whose arrivals sit clear of zero lag and of the wrap, one
  side is one-way by construction, and in-line arrivals give
  $+\tfrac12(\eta_m + \eta_r)$ on the causal side and its negative on
  the acausal side, balanced field or not.
- An isotropic field's one side departs from $H/V$ by a near-field
  term of relative size $1/(2kD)$, and a self-pair stays two-sided,
  since the window halves its zero-lag arrival in both directions.
- The window is sharp; tapering belongs upstream.
- The default is the formula that is exact only for a one-way field;
  a user with a two-sided field has to ask for a side.
- `side=causal` and `side=acausal` became the project's vocabulary,
  which `dispersion` later reused (ADR 0053).
