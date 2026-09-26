# ADR 0050: The QC chain has no windowing tool in v1; `put` and `transp` build the windowed volume

**Status:** accepted
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/qc-chain-v1.md` sect. 2, sect. 8 and sect. 10
D6, and its note of 2026-09-24 21:04 MDT on three senses of the
word window; ADR 0051 (D7)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/qc-chain-v1.md` sect. 10
D6, "RULED 2026-09-24, the maintainer: stays pinned, no trigger
fired", one of the eighteen D items ruled on 2026-09-24 and
2026-09-25.

## Context

The QC tools read a windowed volume, `n1` samples within a window,
`n2` receivers, `n3` windows, the layout the correlator takes. A
continuous cube becomes that volume with existing tools:
`put n1=4096 n2=<nwin> n3=<nrec>` after `window` has trimmed the
remainder, then `transp plane=23`. The chain's spec pinned no
dedicated windowing tool and left overlap and many-file archives to
the flow. The sentence was then read as though the chain could not
crop, which it can.

The spec's note of 2026-09-24 separates three operations that share
the word: **crop** (keep a sub-range of an axis; the `window` tool),
**segment** (cut a continuous record into analysis windows; `put`, a
relabelling in which no byte moves), and **select** (keep or drop
whole windows on a QC verdict; `winselect`). D6 concerns only the
second. Segmenting into disjoint windows is free because `put` never
resizes, and that is also its boundary: overlapping windows duplicate
samples, so the output is larger than the input and no header edit
can express them.

## Decision

Stays pinned, no trigger fired. `put` and `transp` build the windowed
volume, and overlap and many-file archives wait for a flow to show
what they need. The reasons recorded: the WA DNR flow ran end to end
without a windowing tool, and the Kilauea array, whose 61-minute
windows advance 60 minutes, does not force one either, since those
windows arrive already cut and the duplicated minute comes off with
a `window f1=` crop after the per-window filtering, not at ingest.

## Consequences

- The trigger is stated: it fires only if gabbro must *produce*
  overlapping windows from a continuous record, "which nothing in hand
  asks for".
- Disjoint segmentation costs nothing: `put` relabels, and no byte
  moves.
- No tool in the chain produces overlapping windows today.
