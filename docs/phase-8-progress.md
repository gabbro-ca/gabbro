# Phase 8 progress

Updated 2026-09-26 08:38 MDT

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

## 2026-09-26 08:38 MDT: `gb repro` merged

- `5243de8` merges `phase8-repro`: `gb repro [-f flow.py] [targets]`
  reruns the flow in a scratch tree under the work directory, links
  the flow directory into it except the outputs, copies every file
  a tool parameter names, runs `gb run`'s own local path there, and
  compares each target's fresh sidecar with the recorded one. ADR
  0021 (proposed) records the design and its caveats; PLAN sect. 6.6
  is amended (`gb lock` not built, since the sidecar tree is the
  lock; `gb graph --html` struck under ADR 0010's reserved-name
  rule). `tests/flow/test_repro.py`, 145 checks, runs in `make
  check` and ci.
- On the 119-task WA DNR synthetic (64 windows, 8 stations, the
  pre-batch-2 builds), `gb repro --jobs 4` reproduced 119 of 119
  targets bit for bit in 60 s, exit 0, and named the seven side
  outputs the flow writes through parameters (they have no
  sidecars and are not compared). A digest of every file in the
  flow directory, content and mtime, was identical before and
  after. The first version wrote those seven side outputs through
  its links into the originals (it detected this and exited 1);
  the fix above is what the second run exercised.
- `phase8-examples` (`/home/user/wt/core-examples`) started from the
  repro branch: at least eight core examples, each `flow.py`,
  `README.md` and `check.py`, the flow mode of
  `scripts/test_examples.py` (run, check, nothing left to run, `gb
  repro` exit 0), and a nightly workflow.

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
