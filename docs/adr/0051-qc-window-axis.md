# ADR 0051: The window axis is the last axis: `eventmask` treats every index past axis 2 as a window, and `winselect` compacts axis 3 alone

**Status:** accepted
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/qc-chain-v1.md` sect. 2, sect. 4
(correction 3) and sect. 10 D7; ADR 0050 (D6)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/qc-chain-v1.md` sect. 10
D7, "RULED 2026-09-24, the maintainer: stays as pinned", one of the
eighteen D items ruled on 2026-09-24 and 2026-09-25.

## Context

The canonical windowed volume is three-dimensional, but inputs with
trailing axes exist; a three-component survey could be laid out
window by component. Building `winselect` showed that compacting a
flattened index leaves axes 3 and 4 saying something false (the
spec's correction 3 of 2026-09-16), so v1 treated the two tools
differently.

## Decision

Stays as pinned. The recorded reasoning is that the asymmetry
follows from what each tool does to the axis. `eventmask` acts on
each window independently and renumbers nothing, so trailing indices
are irrelevant to it and generality is free: every index beyond axis
2 is a window, and a 4-D volume with components on axis 4 masks
$n_3 n_4$ windows. `winselect` compacts, which is well defined along
one axis only, and a two-dimensional window-by-component index space
has no unambiguous compaction: it selects along axis 3 alone and
refuses a populated axis beyond it, with the advice to `put` or
`transp` first.

The WA DNR flow is cited as the evidence: it ran the three components
as separate 3-D volumes, decided the selection on Z and applied the
drop list to N and E, which keeps the components consistent by
construction and "is a better answer than a 4-D layout would have
given".

## Consequences

- A component-aware layout is the correlator's concern, not this
  chain's; the flow transposes if it must.
- A multicomponent selection is made on one component and applied to
  the others by the flow, through `winselect drop=`.
- The two tools accept different input shapes, and the refusal names
  the fix.
