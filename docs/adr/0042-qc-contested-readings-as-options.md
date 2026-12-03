# ADR 0042: Three contested readings of the QC method become options, with the v1 reading as the default

**Status:** accepted
**Date:** 2026-09-16
**Deciders:** aaronjgirard
**Related:** `docs/specs/qc-chain-v1.md` sect. 4 and 5, sect. 7
anchors Q2 to Q4, sect. 8, sect. 10 D2, D3 and D4, and the note
"The maintainer's rulings of 2026-09-16 on sect. 10"; ADR 0041

Updated 2026-11-30 12:17 MST

Backfilled on 2026-09-26 from `docs/specs/qc-chain-v1.md` sect. 10,
D2 to D4, ruled together: "D2, D3 and D4 became options, each with
its own anchor in Q2 to Q4".

## Context

Three pins in the QC chain chose one reading of Girard (2019) ch. 3
where the text supports two:

- **D2.** `winselect` selected by window RMS against one global
  threshold alone; the short-term over long-term average the thesis
  mentions "to prioritise high-energy windows for removal" was not
  applied.
- **D3.** `deburst` took "reduced to the selected value without
  clipping, while those with lower amplitudes are unaffected"
  literally, a gain of $\min(1, R/a)$ on the envelope. The other
  reading is Claerbout's soft clip, $g = 1/\sqrt{1 + (a/R)^2}$, the
  penalty function the thesis cites, which also touches amplitudes
  below $R$.
- **D4.** `deburst domain=freq` took one threshold per trace, a
  percentile of the whole magnitude spectrum. On a strongly coloured
  spectrum that threshold reaches the low frequencies before the
  monochromatic peaks, where a local background (a running median over
  a bandwidth) would not.

## Decision

The maintainer ruled on 2026-09-16 that each becomes an option, with
its own anchor, and the v1 reading stays the default:

- `winselect stat=rms|stalta`, where `stalta` ranks each window by its
  RMS over the mean RMS of its `lta=` neighbours (default 120, about
  an hour of 30 s windows); `keep=` and `thresh=` apply to that ratio
  (anchor Q2).
- `deburst clip=hard|soft`, hard by default (anchor Q3).
- `deburst back=global|local`, global by default; `local` takes a
  threshold per bin, `ratio=` times the running median over `rect=`
  bins, and is refused in the time domain (anchor Q4).

## Consequences

- The literal reading of each sentence is what a user gets without
  asking; the alternative is one parameter away and tested.
- Hard and soft clipping differ only near $R$: a burst ten times $R$
  comes out at $R$ under hard and $0.995\thinspace R$ under soft, and soft
  touches every sample.
- Three parameters and three anchors were added rather than one
  reading chosen; the ruling records no preference between the
  readings beyond keeping the v1 pins as defaults.
