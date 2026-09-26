# ADR 0049: The correlator gains a coherency estimator as `norm=coherency`, with `decon=y` kept as a synonym for `norm=decon`

**Status:** accepted; a ruling on its name is pending (see Consequences)
**Date:** 2026-09-23
**Deciders:** not named in the source (the spec says "decided 2026-09-23, 17:00 MDT"); committed under aaronjgirard's sign-off, gabbro-passive `652c8b8`
**Related:** `gabbro-passive/docs/specs/xcorr-v1.md` sect. 2
(`norm`), sect. 3 ("Cross-coherency"), sect. 4 (the addendum of
2026-09-23), anchor A10, and sect. 11 items 5 and 6;
`docs/design/critic-review-2026-09-25.md` findings 3.6 and 3.7;
ADR 0040

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `xcorr-v1.md` sect. 11 item 5, "The
coherency estimator, decided 2026-09-23, 17:00 MDT", and the
sections it points to.

## Context

A comparison against an external reference product built with
cross-coherency showed a frequency-dependent difference in the
array-median dispersion, about +12 percent at 0.5 Hz to -10 percent
at 5 Hz, for which the estimator was the leading candidate. The
correlator offered the raw stack and master-side deconvolution only,
so the two products could not be compared like for like.

## Decision

`norm=` takes `none`, `decon`, or `coherency`. Under `coherency` each
window's cross-spectrum is divided by both amplitude spectra, the
estimator of Prieto, Lawrence and Beroza (2009), the per-pair form of
Bensen and others' (2007) whitening:

$$C^{coh}_{ij}(m, r;\ \omega) = \sum_{w}
\frac{X_{i,m,w}\,\overline{X_{j,r,w}}}
{|X_{i,m,w}|\,|X_{j,r,w}| + \varepsilon\,\sqrt{P_i P_j}}.$$

`decon=y` stays a synonym for `norm=decon`, "so every existing command
line, header, and anchor means what it did and writes the same bytes".
The water level's reference is $\sqrt{P_i P_j}$, the geometric mean of
the mean master powers, rather than the mean of the amplitude product,
so the two modes share one first pass and `eps=` keeps one meaning;
under rotation the power reference is invariant where a mean
amplitude is not. The symmetry shortcut stays on under coherency,
since the denominator is symmetric in the pair. The flow's estimator
is a config key.

## Consequences

- The stack under coherency is phase alone: every window contributes a
  unit-magnitude phasor per frequency, within the water level, and
  $|C^{coh}| \le N_W$. The stack stays a sum, as in the other two
  modes, where Prieto and others write $1/N_W$ in front.
- The header adds `xcorr_norm=coherency` beside `xcorr_decon=0`; the
  older modes' headers are unchanged.
- Flagged with the decision and not done then: `ellipticity` should
  refuse a coherency volume, whose blocks carry no amplitude and so no
  $H/V$, as it refuses a deconvolved one.
- The external review of 2026-09-25 found that `ellipticity` accepts a
  coherency volume and reports $H/V = 1$ (finding 3.6), and that what
  is built is per-window whitening rather than Prieto's coherency
  (finding 3.7). A ruling on the name, rename or re-derive, is pending
  (`docs/design/critic-review-2026-09-26.md` sect. 9).
- Both `norm=decon` and `norm=coherency` divide by a single-window
  periodogram; whether to smooth that denominator is `xcorr-v1.md`
  sect. 11 item 6, raised on 2026-09-24 and not decided.
