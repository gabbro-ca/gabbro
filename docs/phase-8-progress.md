# Phase 8 progress

Updated 2026-09-26 08:26 MDT

The running record of where phase 8 stands, for whoever picks it up
next. `docs/phase-8-handoff.md` is the brief, read with the
maintainer's six amendments of 2026-09-26 (tutorials 1 to 4 and the
guide's core sections first; `gb repro` built before the provenance
section; tutorial 5, the migration guide's passive example and every
passive example wait for batch 2; the migration guide is a
clean-room document; every example is a `flow.py` plus `README.md`
gated by `scripts/test_examples.py` and run nightly; ADRs backfilled
from the phase 7 D items). This file says which items are done, what
landed with each, and what is next. Newest entry first.

## 2026-09-26 08:26 MDT: ADRs merged, `gb repro` in fixes, docs in progress

Landed on main:

- `2348603` merges `phase8-adr`: ADRs 0022 to 0065, backfilled from
  phases 0 to 7, and their inventory, `docs/adr/backfill-2026-09-26.md`.
  The six specs hold 38 decision items; the eighteen ruled on
  2026-09-24 and 2026-09-25 are all in the four core specs. The
  inventory lists what has no ADR and why, and eight places where
  the specs, PLAN.md and the ADRs disagree (reported, not fixed).

In flight, each on its own branch and worktree:

- `phase8-repro` (`/home/user/wt/core-repro`): `gb repro`, ADR 0021
  (proposed), PLAN sect. 6.6 amended (`gb lock` not built, `gb graph
  --html` struck), `tests/flow/test_repro.py`. A run on the 119-task
  WA DNR synthetic reproduced 119 of 119 targets bit for bit, but
  side outputs named through tool parameters were written through
  the scratch tree's links into the originals (detected, exit 1).
  The fix, copying parameter-named files rather than linking them,
  is being made; verify it on that flow before merging.
- `phase8-docs` (`/home/user/wt/core-docs`): tutorials 1 to 4 in
  `docs/tutorials/`, the guide's data model, axis ordering, rebuild
  model and resources sections in `docs/guide/`, and
  `tests/docs/run_tutorials.py`, which executes every marked block.
  Tutorial 3 runs against a real one-node slurm if one can be
  started in the container, else the stubbed scheduler, and says
  which.

Not started, and why:

- The examples under `examples/` and their nightly job: after `gb
  repro` merges, so the gate can hold each example to its sidecars.
- Tutorial 5, the guide's provenance section, the migration guide's
  passive example and the passive examples: after batch 2 (core
  `fix-numerics`, passive `fix-passive`) merges, per amendment 3.
- The three human testers of the exit criterion: only the
  maintainer can recruit them.
