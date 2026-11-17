# ADR 0046: A registry tool may hand its work to the python package through the seam, numpy-only, with every gate a C tool carries

**Status:** accepted, amended by ADR 0074 (2026-11-17)
**Date:** 2026-09-17
**Deciders:** aaronjgirard
**Related:** `docs/phase-7-plan-review.md` sect. 2 item 2 and sect. 4,
`PLAN.md` sect. 5.1, `docs/phase-7-handoff.md` sect. 1,
`docs/specs/two-station-v1.md` sect. 1, `docs/specs/tomography-v1.md`
sect. 1, ADR 0009, ADR 0043

Updated 2026-11-17 09:43 MST

Backfilled on 2026-09-26 from `docs/phase-7-plan-review.md` sect. 2
item 2 and the sect. 5.1 amendment the maintainer accepted on
2026-09-17.

## Context

`PLAN.md` sect. 5 assumed a C tool behind every `tool.toml`. Phase 6
had already built a seam through which a registry tool's C shim hands
the work to the python package (`gbcli_python_tool`, used by
`convert` and `grey`), but the plan never named the rule for when the
seam is the right choice. Phase 7 put two core tools through it,
`pickdisp` and `raytomo`.

## Decision

The plan review's reasons for the two tools: "`pickdisp` tier 2 is a
translation of a MIT library (seislib, `third_party/seislib`) whose
value is in staying close to the original, and `raytomo` is sparse
linear algebra where C buys nothing." The maintainer accepted the
amendment on 2026-09-17, and `PLAN.md` sect. 5.1 now carries it: "A
tool may hand its work to the python package through the seam
(`gbcli_python_tool`) when the algorithm is a translation whose value
is in staying close to its source or is sparse linear algebra; such a
tool is numpy-only at runtime, writes named outputs, and carries every
gate a C tool carries."

## Consequences

- The seam is a first-class tool kind: `tool.toml`, codegen,
  executable examples, anchors and the docs gate apply unchanged
  ("Both carry the same gates as every tool").
- A seam tool needs a python interpreter with numpy at runtime, and
  writes named outputs rather than streaming.
- The rule names two reasons to use the seam; the phase 6 seam tools
  `convert` and `grey` predate it.
