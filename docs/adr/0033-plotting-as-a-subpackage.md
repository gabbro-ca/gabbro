# ADR 0033: Plotting ships as `gabbro.plot`, an optional extra of the core package, not a separate repository

**Status:** accepted
**Date:** 2026-09-08
**Deciders:** aaronjgirard
**Related:** ADR 0002, ADR 0016, `PLAN.md` sect. 5.7 and 7.1,
`docs/phase-6-handoff.md` sect. 2, `docs/phase-6-review.md` sect. 5
item 4 and 8 item 4, `pyproject.toml` (`plot` extra), ADR 0007
(amendment of 2026-09-11)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-6-review.md` sect. 5
item 4 and sect. 8 item 4.

## Context

`PLAN.md` sect. 5.7 names `gabbro-plot` "a thin, optional package",
and ADR 0002 lists it in the package family with the consequence that
"Each subpackage still lives in its own repo". The phase 6 handoff
asked for it to be kept out of the core's dependency set. The plan's
repository layout (sect. 7.1) meanwhile shows `plot/` inside
`python/gabbro/` as an optional extra.

## Decision

Accepted at the phase 6 gate: plotting is the subpackage
`gabbro.plot` (`grey`, `wiggle`, `graph`) with three registry tools,
and matplotlib is an optional extra (`pip install gabbro[plot]`),
imported only under `gabbro/plot/`. The handoff's real demand, out of
the core dependency set, is met without a second repository; "the
repo split can happen whenever wanted". 3D through PyVista is
deferred.

## Consequences

- The core imports no plotting library, and a user who never plots
  never installs matplotlib.
- The `gabbro-plot` PyPI name stays reserved (ADR 0016) and unused,
  and the gate recorded the seam as clean if the split is ever
  wanted.
- The library never chooses a matplotlib backend; only the CLI plot
  tools force Agg (ADR 0007, amendment of 2026-09-11).
- 3D arrives, when it does, as a `plot3d` optional extra under the
  same rule (`docs/phase-7-handoff.md` sect. 1).
