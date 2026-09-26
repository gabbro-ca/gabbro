# ADR 0052: `eventmask` tapers the positive part of the excess, so every window keeps its ends

**Status:** accepted; the code had not caught up when ruled, and a follow-up ruling is pending (see Consequences)
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/qc-chain-v1.md` the change note of
2026-09-24 21:58 MDT, sect. 3 steps 4 to 7 (correction 2), anchor Q1,
and sect. 10 D8; `docs/design/critic-review-2026-09-25.md` finding
3.8; `docs/design/critic-review-2026-09-26.md` sect. 9; ADR 0041,
ADR 0051

Updated 2026-09-26 11:08 MDT

Backfilled on 2026-09-26 from `docs/specs/qc-chain-v1.md` sect. 10
D8, "RULED 2026-09-24, the maintainer: take the alternative", one of
the eighteen D items ruled on 2026-09-24 and 2026-09-25.

## Context

`eventmask` masks the loudest fraction of each window's samples,
judged by the excess of the stacked envelope over its own RMS,
$S_1(t) = S(t) - s$. The thesis tapers that curve at the window ends
to "forestall introduction of edge artefacts". Tapering $S_1$ itself,
the literal reading, brings the ends to zero excess. In a quiet window
that is below the mask's upper percentile and the ends survive. When
an event dominates the stack's RMS, most of the window sits below its
own RMS, the upper percentile is negative, and the ends are masked
along with the event (correction 2 of 2026-09-16), which `winselect`
then removes anyway.

## Decision

Take the alternative. The excess is clipped at zero before the
taper, $S_1^{+}(t) = \max(S_1(t), 0)$, and the percentiles and the
mask are computed from $S_1^{+}$. The count of zeroed samples in a
quiet window does not change; in an event-dominated window it becomes
"everything above the RMS".

The ruling turns on coupling rather than fidelity. The literal form is
harmless only because `winselect` runs afterwards with a threshold
that catches the affected windows, an implicit dependency between two
otherwise independent tools that breaks silently if the threshold is
loosened, if `winselect` is skipped, or if `eventmask` is used alone.
"A tool must be right standing by itself." The cost is recorded: this
departs from the thesis's literal wording, on the argument that the
thesis asks the taper to prevent edge artefacts and the literal form
produces them.

## Consequences

- The window ends are left untouched in every window, quiet or
  event-dominated.
- When ruled, the tool still implemented the literal form: "spec and
  code disagree until it is" rebuilt, with Q1 coverage for an
  event-dominated window's ends to be added.
- The external review of 2026-09-25 found no ramp in the windows the
  taper exists for and spec and code in disagreement (finding 3.8),
  and asked that D8 be settled in the spec first. That ruling is
  pending (`docs/design/critic-review-2026-09-26.md` sect. 9).

## Addendum (2026-09-26 11:08 MDT): the code's hard step is the anchor

Ruling 12 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a), the follow-up
ruling pending above: "the code's behaviour (a hard step at the RMS
crossing) is the anchor; the spec's "exactly zero" ends sentence
goes". Where fewer than `pct` + `ramp` percent of a window's samples
exceed the stack's RMS, the mask is a hard step there with no ramp,
and the window's ends stay at one. The code had caught up on
2026-09-25 (01974bb). `qc-chain-v1.md` strikes Q1's sentence and
records the anchor at D8 (the note of 2026-09-26 11:08 MDT), and
`test_eventmask` asserts the step.
