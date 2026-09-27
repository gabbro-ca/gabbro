# Phase 8 progress

Updated 2026-09-27 14:05 MDT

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

## 2026-09-27 14:05 MDT: the paper's results paragraph

- At the maintainer's request, the paragraph of `docs/paper/paper.md`
  after the WA DNR run is rewritten: it traces the 29.8 percent to the
  cycle slips above 2 Hz and the near-field reading of pairs under
  0.383 wavelengths, and gives the map with the re-pick and the floor.
  The body is 1750 words, JOSS's ceiling.
- The figure it quotes, measured for it: the wa_dnr synthetic as the
  72.8 and 29.8 percent were measured (64 windows, 8 stations, seed
  2026, `neps` 30), with `repick=y` and `minlam=0.383`, and the same
  measure (per frequency, the mean over crossed cells against $c(f)$;
  the mean of its absolute value over 46 frequencies): 2.7 percent,
  the worst +4.8 at 2.5 Hz, and +3.5, +0.2 and +2.4 at 3, 4 and 5 Hz.

## 2026-09-27 13:56 MDT: the exit's first words ruled

- The maintainer: "It is ok to require the make." `PLAN.md` sect. 8's
  exit now reads "from a source checkout built with `make`", with a
  dated note; the review's sect. 2.1 and the testers' protocol say so.
  What phase 8 waits on is now the three testers and the human review
  of `docs/phase-8-review.md`, with the core tag and gabbro-passive's
  fast-forward beside them.

## 2026-09-27 12:42 MDT: what phase 8 waits on

- gabbro-passive's examples index installs numpy and matplotlib in a
  `venv` too, and its `.gitignore` ignores one (b0739d8, designated
  branch), run verbatim from a fresh clone.
- `docs/phase-8-review.md` sect. 5 adds two caveats: `PLAN.md` sect.
  7.5.5's "last verified against version X" stamp is not emitted by
  anything, its natural home the phase 9 site build; and the paper
  draft's results paragraph predates ADR 0066.
- Everything left is the maintainer's: the ruling on the exit's first
  words ("from `pip install gabbro`", sect. 2.1 of the review), the
  three testers (`docs/phase-8-user-test.md`), the human review of
  `docs/phase-8-review.md`, the core tag `pin-2026-09-27` at 14aa54f
  and gabbro-passive's fast-forward, and the paper's sentence.

## 2026-09-27 12:35 MDT: the review written, the exit's first clause open

- `docs/phase-8-review.md`: clauses 2 and 3 of the exit are met (137
  and 7 `[[example]]`s, 70 tools documented, all in ci); clause 1 is
  open on two counts. Its first words, "from `pip install gabbro`",
  describe a path ADR 0009's pure wheel does not give (no tools), a
  ruling for the maintainer with a recommendation; and its three
  testers have not run. `docs/phase-8-user-test.md` is their protocol.
- The path a tester follows was rehearsed from a fresh clone: 13 s of
  `pip`, 5 s of `make`, 2 s for the shot gather example with its
  check and `gb repro`. It found that `README.md` and
  `docs/getting-started.md` did not point to the examples; both do
  now, and `README.md` says phase 8 is in review.
- ADR 0066 records two-station D8, with an addendum to ADR 0044.
- All 127 finding scripts of the 2026-09-26 review exit 0 on `main`.
- gabbro-passive's designated branch (247e5be) sets `repick=y` and
  `minlam=0.383` in wa_dnr's configuration, claims its picks and map
  from 0.5 to 5 Hz (held on seeds 2026, 7 and 11), and pins
  `pin-2026-09-27` at 14aa54f (ci run 200, green); the tag and the
  fast-forward are the maintainer's.

## 2026-09-27 12:17 MDT: the two defaults ruled; the phase 8 close-out begun

- The maintainer merged `fix/tutorial-wait` (e2a7016) and ruled the
  two defaults of two-station D8: "repick+ is set only in the wa_dnr
  config", read as `repick=y` and `minlam=0.383` in the wa_dnr
  configuration, with neither tool default changed. The triage rows
  33 and 34 and D8 record it; `n07` asks for `repick=y`, its
  reference being the exact curve, and passes.
- The maintainer asked for phase 8's completion while away for about
  four hours. In order: the wa_dnr configuration and its claims
  (gabbro-passive, pinned to a core tag the maintainer creates), an
  audit of the exit's three clauses and the deliverables, then
  `docs/phase-8-review.md` and a protocol for the three testers.
- The local tree was cleaned at the maintainer's request: 23 clean
  worktrees and 38 merged branches removed, none holding a commit
  that is not on `main`.

## 2026-09-27 11:06 MDT: rulings 33 and 34 as `repick=`, two defaults flagged

- The maintainer ruled re-picking over dropping, and asked for the
  0.5 Hz shift the re-pick showed to be found and fixed. `pickdisp
  repick=` landed (d41359b): tier 1 re-picks a candidate more than
  half a cycle from `ref=` around the reference, tier 2 moves a curve
  more than a cycle off to the nearest zero-crossing branch, stderr
  counts both, nothing is dropped.
- It is off by default. Re-picking trusts `ref=` to half a cycle,
  and on a reference 10 percent off with gaps a re-pick after any gap
  put 767 of 1117 picks more than 3 percent off (the ridge alone: 9).
  Without it every output is byte for byte as before on wa_dnr.
- The 0.5 Hz shift is tier 1's near-field bias, which the re-pick
  exposed by keeping two pairs of 0.09 and 0.19 wavelengths in tier 1.
  A floor at 0.383 wavelengths fixes it (+2.0 percent at 0.5 Hz at 192
  windows, $-1.5$ at 64) and drops no pick within 3 percent of $c(f)$;
  as `minlam=`'s default it would reverse the D7 ruling, so it is
  flagged in two-station D8 and not built.
- `make check` passed on the branch (test_reference 725 checks);
  `n07` passes under `repick=y` and stays open at the default. Core ci
  run 196 on b8b3efb: 8 of 9 jobs green; the slurm job was cancelled
  in the queue before a step ran and is re-running.
- gabbro-passive can use `repick=` once a core tag carries it; its
  wa_dnr flow does not set it yet.

## 2026-09-27 10:19 MDT: rulings 35 to 39 landed, 33 and 34 back to the maintainer

- The maintainer took rulings 35 to 39 as recommended (triage
  sect. 9c). In the core: the `raytomo` process pool and its
  convergence record (865bd9e), `offgather stackout=`'s wording
  (f83f9dd), `two-station-v1.md` sect. 3b as the code has it
  (681fdf5). In gabbro-passive: wa_dnr picks its reference only up
  to `pick.fmax` (555a738, on the designated branch).
- `make check` passed on the rulings branch before the merge; in
  gabbro-passive `make test` and `make exampleflows` passed against
  that core, and the policy gates passed.
- Rulings 33 and 34 were not taken: a pick refused by default and
  never picked again may leave too little data. An alternative that
  re-picks a slipped pick goes back to the maintainer, and n07 stays
  open.
- Passive `main` wants a fast-forward to 555a738. Its ci runs the
  core at `pin-2026-09-26c`, which `555a738` needs nothing beyond;
  the `raytomo` pool reaches gabbro-passive with the next core tag.

## 2026-09-26 17:48 MDT: gabbro-passive at pin-2026-09-26c, the card green

- The maintainer created the core tag `pin-2026-09-26c` at 48e0317 and
  fast-forwarded gabbro-passive `main` to 54e4afb. Its ci run 30:
  the cuda job passed A7, with the zero-power cell, and H5 on the
  card, so ruling 30 landed as verified; the dco job, now the core's
  `check_commits.py` at the pin, passed; the policy gates passed.
- The anchors job failed in the ci contract alone: D2 ran the core's
  script by the relative `--core build-core` from inside its scratch
  repository (10 of 56 checks). Fixed on the designated branch at
  1633efb (the path resolved first; 10 failed before, 0 after, with
  `--core build-core` as ci passes it); passive `main` takes it with
  the next fast-forward.
- The triage marks rulings 9, 11 and 30 landed.
- `/dev/null` in this container is a device again.

## 2026-09-26 15:57 MDT: the streaming rewrites merged

- **Item 6.** `clip`, `gain`, `agc`, `eventmask` and `deburst` stream
  (merge d931cd0; triage sect. 6 has the numbers). Core `main` is at
  the records commit after 4a94759; `make check` with OpenMP, ctest
  and the tool review scripts pass there.
- This container's `/dev/null` is a plain file, so the Makefile's
  OpenMP probe fails and a plain `make` builds without threads; every
  build since about 15:30 MDT was checked again with `OPENMP=y`.
- Next: a core tag at a green `main`, gabbro-passive's pin moved to
  it (passive tools link the core's libgb, and so need the
  `gb_discard` fix), passive `main` fast-forwarded, then the Part 3
  report.

## 2026-09-26 15:48 MDT: the follow-ups after the review response

The maintainer asked for items 1 to 6 of the response's "what is
next" before a Wendian run. Core `main` is at 311e52f.

- **Item 1.** Core tag `pin-2026-09-26b` at 2785d74 (the maintainer's
  push); gabbro-passive's `meta/CORE_PIN` names it (4f805dd), its dco
  job runs the core's `check_commits.py` at the pin (bda033d), and it
  runs the review's f18 to f20 (cc6bbad). All sit on gabbro-passive's
  designated branch at c6417b5; passive `main` is still 50d1e20, so
  the fast-forward, ci on the card (A7's zero-power cell, H5) and
  rulings 9, 11 and 30 landed wait on it.
- **Item 2.** n07 and the map above 2 Hz are diagnosed with no commit:
  both are the pickers' pinned design, so both are rulings (triage
  sect. 9b, rows 33 and 34, with the measured maps).
- **Item 4.** `offgather`'s independent line, the review's fixtures in
  `make check` and ci, the codegen probes in a scratch worktree;
  `scale axis=0` unchanged, as its peers behave. Found on the way:
  `gb_discard` deleted a refused output that was a device, which is how
  this container lost `/dev/null`; fixed (4ac3c0a). `/dev/null` is
  still a plain file here and needs the maintainer to recreate it.
- **Item 5.** The four observations are the methods' behaviour, each
  said in its README with an independent check (e582797; passive
  f0a8d07 and ededd72); `raytomo` is a ruling (rows 35 and 36), and so
  is windowing wa_dnr's panel to `pick.fmax` (row 37).
- **Item 6.** The streaming rewrites of `clip`, `gain`, `agc`,
  `eventmask` and `deburst` are in progress on `stream-tools`.
- **Item 3,** the Part 3 report, follows item 6.

## 2026-09-26 12:20 MDT: the core rulings merged, a core tag wanted

- The core's rulings are on `main`: `rulings-picks` (c80a59e: rulings
  12, 14, 17, 18, 20 and the stale spec records), `rulings-engine`
  (4560d1c: rulings 1 to 4 and the engine follow-ups),
  `rulings-tools` (3f34471: rulings 6, 7, 8, 22, 23, 10's venvs, the
  sign-off and AI-credit check of ruling 32, and the tool follow-ups),
  and the paper's ORCIDs, author order and the maintainer's
  bibliography (07aa890, 1c2975e). Sect. 9a of the triage marks each
  row landed with its commit (e8dc918, f524d75).
- ci run 188 on 293cf8f was red on one leg, ubuntu24's tutorials: its
  python 3.13 makes `pathlib` a package, so the rebuild guide's
  `/pathlib.py` expectation never matched. Reproduced under a local
  3.13, fixed in 28f3896 (merge 5bd1e8e), and every tutorial and guide
  page passes under 3.11 and 3.13 (385 checks).
- Passive rulings 9, 11, 30 and 10's venvs, the passive examples, the
  item-32 documents and the xcorr stack kernel's quotient fix wait
  together on the passive designated branch (aa33f03). They need the
  core's `--flows` gate and the sign-off script, which landed after
  `pin-2026-09-26`, so they reach passive `main` with the next core
  tag and the pin moved to it.
- Next: a core tag at a green `main`, the maintainer's to push (the
  session's proxy refuses tag pushes); then the pin, the passive
  gates at that tag, and passive `main` fast-forwarded.

## 2026-09-26 11:14 MDT: gabbro-passive main green on the card

- Passive `main` carries batch 2 at the tag `pin-2026-09-26`: 8c632ae
  (the fast-forward), d5ffbd1 (an H5 report naming the row, receiver
  and frequency of a disagreement, and unsmoothed variants), 50d1e20
  (the card's hvsr transforms and ratios in double precision, since
  the unsmoothed log std row carried float32 rounding past H5's 1e-4).
  ci run 29 is green on all four jobs, the cuda agreement gate on the
  card included.
- The passive examples (32e8ed2) and the item-32 documents (e16d76b)
  are on the designated branch, not on passive `main`: the examples'
  gate needs the core's `--flows` mode, which landed after the tag, so
  passive `main` takes them with the next core tag.

## 2026-09-26 10:44 MDT: rulings in progress, and the follow-ups disposed

The maintainer ruled on the triage's 32 items (sect. 9a of
`docs/design/critic-review-2026-09-26.md`), created the core tag
`pin-2026-09-26`, and asked for the recommended follow-ups to be
done. gabbro-passive `main` was fast-forwarded to 8c632ae (batch 2,
the pin moved); its examples (wa_dnr gated at 192 windows by 8
stations, hvsr_peak, xcorr_lag) are on its designated branch at
32e8ed2. In flight, each followed by its share of the follow-ups:

- `rulings-engine`: rulings 1 (E8), 2 (E14), 3 (E19), 4 (E25); then
  the `__file__` key, `gb clean --orphans` on a nested flow, `gb
  status` without USER, compressed sacct array rows, the budget under
  `salloc`, a task's Resources winning over `SBATCH_*` (so
  getting-started's sentence becomes true), `gb why` naming the
  variable, `gb plan --tree` naming every upstream, a lost sidecar
  rebuilding, `gb lineage` resolving from the run directory and its
  cosmetics, `gb repro`'s wording for single files and split outputs
  and its refusal of `../` inputs, and the small engine docs.
- `rulings-tools`: rulings 6, 7, 8, 22, 23 and 10's venvs; then the
  tool count derived rather than hardcoded, `gbheader.py`'s author
  from git, `stamp_headers.py`'s shebang, banner and toml spacing,
  `check_no_m8r.py` scanning tracked files only, `rsf.create`
  removing its file on an exception, `gbattr` naming the file, the
  name gate allowing `nightly.yml`, and the example gate failing on
  missing dependencies in ci.
- `rulings-picks`: rulings 12, 14 (a user-set quality floor, off by
  default), 17, 18, 20; then dated notes on the stale spec records
  (qc-chain sect. 4 and 8, tomography D5 and sect. 5, two-station D6's
  pointer, chain-tools line 158, surface-wave D5, ADR 0062's Fresnel
  line).
- `passive-rulings`: rulings 9, 11, 30 and 10's venvs; then the hvsr
  citation marked published and the Makefile's doubled header.
- Landed on main (`fc1a873`): the differences page's flow table in
  words, the provenance spec's six-component key, and dated notes on
  ADR 0015 (ADR 0047 holds the exit), ADR 0012 (ADR 0028 holds the
  docker-free ruling), PLAN.md sect. 7.3, pet-peeve 18, and the
  passive-suite design's HVSR line.

Left as notes, with the reason:

- Tomography D7's status: the records disagree on whether it was
  ruled (backfill sect. 3); the maintainer's to settle.
- PLAN.md sect. 5.4 says a program with no GPU backend is a core
  registry tool, yet `ellipticity` lives in gabbro-passive, and sect.
  5.1's seam reasons fit neither `convert` nor `grey`: a placement
  question, the maintainer's.
- `CLA/README.md` says "initial maintainer" and holds a looser review
  rule than `CONTRIBUTING.md` sect. 1b: legal text, the maintainers'.
- Commit 7940f89's message says "All eighteen stay pinned" though
  three changed behaviour: published history, not rewritten.
- `convert`'s `hdr=` table and every side output are outputs a task
  cannot declare, and `gb clean --all` leaves them: the fix is
  multi-output tasks, deferred by ADR.
- A picture tool cannot be a plain pipeline stage, and task names
  from output stems collide (`g.rsf`, `g.png`): design, noted.
- `inmo` refusing a linearly rising rms velocity is its documented
  non-monotone case; a `.pyc` served stale within one second is
  python's own rule; tutorial 5's `git describe` needs a checkout.
- To investigate, not yet diagnosed: `velan`'s semblance peak 2 to 3
  samples off $t_0$ on a tilted ridge, hvsr_peak's H/V 2 to 3 percent
  above the analog response, `pickpanel`'s reference above 6 Hz on
  the synthetic, and `raytomo`'s single-threaded share of the wa_dnr
  run.
- `check_no_m8r.py` exempts `docs/` although PLAN.md sect. 7.5.3 gate
  10 asks it to check prose there; a check for lifted phrasing needs
  the text it would compare against, which the clean room forbids
  reading. The maintainer's.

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
