# Phase 8 progress

Updated 2026-09-26 10:10 MDT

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

## 2026-09-26 10:10 MDT: tutorial 5, the provenance guide, the migration guide, the paper

- `890cb72` merges `phase8-docs2`: `docs/tutorials/05-reproducible-result.md`
  (a run, its sidecar read field by field, `gb lineage`, a clean `gb
  repro`, then each failure it names: a parameter changed, a raw
  input edited, a nondeterministic action, a lost sidecar, a refused
  output path) and `docs/guide/provenance.md`.
- `87874cd` merges `phase8-migration`: `docs/migrating/from-madagascar.md`,
  written from PLAN.md sect. 5.4's names and our own examples only,
  with no code or prose of the other package and a link to ahay.org
  for anything about it. Its table maps the 52 names that PLAN.md
  sect. 5.4 lists and `tools/` holds (one, `taper`, points at the
  differences page); 15 tools claim no counterpart. The shot gather
  example runs in the page; the passive chain is quoted from
  gabbro-passive at 8c632ae and was run by hand (119 tasks, 3 min 36
  s on 4 cpus at the synthetic's default size), not in ci.
- `bce4628` merges `phase8-paper`: `docs/paper/`, a JOSS draft (1745
  words, 27 references) with placeholders for the date, the ORCIDs
  and the acknowledgments. It moved from `paper/` to `docs/paper/`,
  where the name gate allows the project's name.
- `dcf0747` merges `fix-ci-main`, and the runner gained a fixed
  collation: ci on main was red on four legs from this phase's
  merges. The tutorial runner failed on the Linux runners because
  `ls` sorts by locale (the runner now sets `LC_COLLATE=C`; under
  `en_US.UTF-8`, 3 failures before, 0 after), and the repro suite
  failed on macOS, whose `/var` is a link (the scratch root is now
  its real path; a new check runs `--into` under a linked parent).
- On main: `make check` passes under `en_US.UTF-8`, the page runner
  at 381 checks over five tutorials, five guide pages and the
  migration guide, and every policy gate.

Rough edges found by tutorial 5, not fixed: `gb repro` calls a change
of `pack=` alone nondeterminism (the layout is in no key); it calls a
single-file output "the packed file"; a nondeterministic split output
reads "the header and the binary differ" since the `in=` line is
struck only when the binaries agree; `gb repro > report.txt` inside
the flow directory exits 1 naming the report; an output whose
sidecar is lost stays current and the sidecar never returns (`gb
clean --targets` then `gb run` recovers it); `gb lineage` resolves
recorded inputs only against the file's directory and the cwd; an
action reading `__file__` folds its absolute path into the key.

## 2026-09-26 09:24 MDT: ten example flows merged; batch 2 landed, the tag not pushed

- `bc18c9a` merges `phase8-examples`: ten examples under
  `examples/` (shot_gather, the exit criterion's windowed, filtered,
  plotted shot gather; velocity_analysis; spectra; slant_stack;
  fk_3d; gain_agc; deconvolution; smooth_vs_filter; dip_smoothing;
  segy_roundtrip), each `flow.py`, `README.md` and `check.py`, and
  `scripts/test_examples.py --flows examples`, which copies each,
  runs `gb plan` and `gb run`, runs `check.py` (the example's claim,
  with a tolerance), requires a rehashing plan to find nothing to
  run, and requires `gb repro` to reproduce every target. On main:
  10 run, 0 failed, 20.8 s; its self-test catches five broken
  examples at the step meant to. Wired into `make check`
  (`exampleflows`), ci's c-core job, and a new
  `.github/workflows/nightly.yml` on all four legs, which has not
  yet run on a runner. The branch's helper could not merge main into
  its branch (the permission system refused the merge); the branch
  was merged into main from the main checkout instead, and the gate
  passes there with the revised `gb repro`.
- Batch 2 is on core main (`75782d2`) and on the passive designated
  branch (8c632ae). The core tag `pin-2026-09-26` (199eb2d) exists
  locally only, since the session's git proxy refuses tag pushes
  (403); passive `main` takes the branch once the tag is on the
  remote. The passive ci's jobs were run by hand at the tag and
  pass (triage sect. 6).
- The wa_dnr map on the 64-window synthetic, re-derived after batch
  2: the map's mean bias against the true curve fell from 72.8 to
  29.8 percent and the picks' median error from +65.7 to +12.6
  percent; the map follows the curve below about 2 Hz and is still
  high above it (triage sect. 6). The flow needed one change, the
  fold stated as `reverse opt=n`, since `add` now refuses two grids.
- Unblocked by batch 2 and not yet started: tutorial 5 (make a
  result reproducible, with `gb repro`), the guide's provenance and
  `gb repro` section, the migration guide, and the passive examples
  (wa_dnr cut to ci size in gabbro-passive).

Rough edges the examples found, not fixed: `convert`'s `hdr=` table
is a second output a task cannot declare (segy_roundtrip reads with
`hdr=none` and says why); `check_no_m8r.py` reads binary outputs and
flags identifiers spelled by random bytes after an in-place run;
`stamp_headers.py` mishandles a new file that opens with a shebang;
`velan`'s highest-semblance sample sits 2 to 3 samples off $t_0$ on
a tilted ridge; `inmo` refuses an rms velocity rising linearly from
$t = 0$; a `check.py` importing `flow.py` read a stale `.pyc` within
one second of an edit; `gb plan --tree` names one upstream as the
rebuild reason of a task with several inputs.

## 2026-09-26 09:00 MDT: tutorials 1 to 4 and four guide sections merged

- `01afc64` merges `phase8-docs`: `docs/tutorials/01` to `04` (read
  and plot; a first flow; the same flow on SLURM; a first tool), the
  guide's data model, axis ordering, rebuild model and `gb why`, and
  resources and executors (`docs/guide/`), and
  `tests/docs/run_tutorials.py`, which runs every block the pages
  mark and holds the output they show. It runs in `make check` and
  in ci's c-core job; pushes touching `docs/tutorials/` or
  `docs/guide/` now trigger ci. 218 checks, 0 failed, on merged
  main; a one-character change to an expected line fails it.
- Tutorial 3 ran against a real one-node SLURM 23.11.4 (slurmctld,
  slurmd, slurmdbd with MariaDB accounting) started by hand in the
  container: `run_tutorials.py --real-slurm`, 218 checks, 0 failed,
  and the output it shows is that cluster's. ci runs the same
  blocks against the stubbed scheduler; the tutorial says so.
- `36a31bb` merges `fix-slurm-real`: `tests/flow/test_slurm_real.py`
  still read `slurm_jobs.json` as a flat map after the engine's
  batch 3 made it `{jobs, history}` (b7d45ee), so ci's real-slurm
  job would have failed; on the live cluster it crashed before the
  fix and passes 20 checks after.
- Axis ordering appears three times: tutorial 1 (python), tutorial
  4 (the C loop), and `docs/guide/axis-ordering.md`; ADR 0022
  records why.

Rough edges the tutorials found, reproduced, not fixed (scope):

1. `docs/getting-started.md` says a `Resources` partition wins over
   `SBATCH_PARTITION`; on the real cluster the environment won,
   since the engine writes `#SBATCH` lines, which sbatch's
   environment overrides. The resources guide states what happens.
2. `gb clean --orphans` walks subdirectories and removed a nested
   flow's output and sidecar (`python/gabbro/flow/cli.py`,
   `_orphans`).
3. `gb status` reads the queue only for `USER` or `LOGNAME`; with
   neither set, pending jobs show as unknown (`slurm.py`,
   `queue_state`).
4. A cancelled array's elements come back from sacct as one
   compressed row (`66_[0,2-3%2]`), which `gb status` does not
   expand, so they show as unknown.
5. Under `salloc <cmd>` the command runs without
   `SLURM_CPUS_ON_NODE`, so ADR 0020's allocation bound does not
   apply there; inside a step or batch job it holds.
6. Adding a tool fails `make test` until the tool count (67) is
   bumped in `src/cli/tests/test_cli.c` and `tools_smoke.sh`;
   getting-started says "67 links".
7. `scripts/gbheader.py` writes the maintainer's name as author on
   every file it stamps, a new contributor's included.
8. `stamp_headers.py` puts the header above a shebang followed
   directly by a docstring, repeats a banner comment, and leaves no
   blank line before `name =` in a stamped `tool.toml`.
9. A `with rsf.create(...)` block that raises leaves a full-size
   file of zeros behind.
10. A picture tool cannot be a plain pipeline stage, and task names
    from output stems make `g.rsf` and `g.png` collide.
11. `gb why` says "env changed" without the variable; `gbattr`'s
    short-binary refusal does not name the file; the prov spec's
    table still says "five-component".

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
