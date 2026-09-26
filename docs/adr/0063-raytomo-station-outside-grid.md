# ADR 0063: A station outside the `raytomo` grid refuses the run

**Status:** accepted
**Date:** 2026-09-25
**Deciders:** aaronjgirard
**Related:** `docs/specs/tomography-v1.md` sect. 2 (the grid
defaults), sect. 4 anchor R5 and sect. 8 D2

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/tomography-v1.md` sect. 8
D2, "RULED 2026-09-25: stays pinned, unchanged", one of the eighteen D
items ruled on 2026-09-24 and 2026-09-25.

## Context

`raytomo` inverts on a regular Cartesian grid whose defaults put every
station inside with a one-cell margin. A user can override `nx=`,
`dx=`, `ox=` and their y twins, and a station of a kept pair can then
fall outside. The ray length outside the grid could be credited to the
reference slowness silently, or the run refused.

## Decision

Stays pinned, unchanged: a station outside the grid refuses. The
reason recorded: "the alternative produces a map that looks correct
and is wrong in a way nothing downstream can detect. The refusal only
fires when a grid has been overridden, which is exactly when the user
wants telling."

## Consequences

- A default run never meets the refusal.
- An overridden grid must cover every station of every kept pair.
- The refusal is anchored in R5.
