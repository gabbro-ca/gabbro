# Phase 4 SLURM handover (temporary)

**This file is a machine handover, not project documentation.** It
exists so a fresh Claude Code session on the SLURM cluster can pick
up phase 4 where the workstation session left it, without that
machine's session memory or the user's global config. Delete it in
the same commit that closes the phase 4 packet.

The prompt for the new session: read this file, then
`docs/phase-4-handoff.md` (the phase prompt; its sect. 4 rules are
binding), then `PLAN.md` sect. 6.5 and sect. 8, then `CLEANROOM.md`,
then `docs/phase-3-review.md` sect. 8, before touching anything.

**Second cluster session (2026-09-02 or later): start at sect. 0.**
It records what the workstation verified after the first cluster
session pushed, supersedes the stale numbers in sect. 1 and sect. 3,
and states the remaining work. Sections 2, 2.1, 2.2, 4, and 5
remain binding as written.

## 0. Second cluster session (written 2026-09-01 on the workstation)

The workstation session that wrote this section did everything
`docs/phase-4-workstation-handover.md` sect. 2 asked and ends with
this commit, so nothing else is pushing to main. Pull once at the
start; no mid-session pulls are needed unless the user says a
workstation session is active again.

### 0.1 What the workstation verified (all green at `271c9d5`)

- **ci is fully green, including `real slurm end to end`**, which
  had never executed before today (the first cluster session had
  no `gh` and could not watch it). It now passes with
  `real_slurm: 6 checks, 0 failed` in about 4 minutes, on every
  push. The three failures it took to get there were all runner
  packaging (sect. 0.2); no engine, tool, or library change was
  needed, and `tests/flow/test_slurm_real.py` is unchanged.
- `make test WERROR=1` on the workstation toolchain (clang,
  macOS): every C suite, and tools_smoke 293.
- `make asan`: the whole suite clean under the address and
  undefined sanitizers. This was the battery item the cluster
  machine could not run (no ASAN runtime there).
- `make crosscheck CORPUS=~/dispersion_picker`: 702 checks, 0
  failed; 54/54 corpus files agree between the C core and the
  python implementation.
- `make corpus CORPUS=~/dispersion_picker`: 54/54 round-trip.
- `scripts/parity_in.py ~/dispersion_picker --gbin <path>`:
  54/54 byte-identical against the reference binary. Note the
  script changes directory, so `--gbin` must be an absolute path;
  a relative one fails on every file.
- Flow suites at exactly the counts sect. 2.1 records: flowcli
  104, flowpipe 28, flowres 19, flowslurm 54, flowmap 14,
  realtool 25, adversarial 14, scenarios 28 (serial and
  `--jobs 2`), tools_smoke 293.

The u64 fingerprint fix (`a5105c3`), the array executor
(`16fa7dc`), and the boxy edge work all came through the
workstation battery untouched: engine changes moved nothing in
gbin parity, which is exactly why that battery exists.

### 0.2 The ci slurm job: what was wrong, and what to know here

The job failed three runs in a row the same way: array element
`1_0` stuck in completing state, node drained, everything behind
it pending, and the failure-diagnostics step silent. Two commits
fixed it:

- `909d9ad`: the log-dump step ran `tail -50 file1 file2`, which
  GNU tail rejects when given two files ("option used in invalid
  context"), so the daemon logs never printed. It now runs
  `tail -n 50` and dumps `sinfo -R` and `scontrol show node`
  first. The same commit moved `ProctrackType` from
  `proctrack/linuxproc` to `proctrack/pgid` (the safer pairing
  with `TaskPlugin=task/none`); defensible, but it was not the
  cause.
- `13157cd`: the actual cause, read straight from the now-visible
  slurmd log: `Security violation, batch launch RPC from uid
  64030 ... Do you have SlurmUser configured as uid 64030?`. The
  debian package runs slurmctld as user `slurm` (uid 64030), and
  the generated slurm.conf never set `SlurmUser`, which defaults
  to root, so slurmd rejected every controller RPC: the batch
  launch (element `1_0` never ran; its `TIME 0:00` was literal),
  the kill that would have cleared the completing state, and the
  ping that kept the node marked up. One line, `SlurmUser=slurm`,
  fixed all three symptoms.

What this means on the cluster machine:

- ci now genuinely exercises the executors against a live queue
  on every push. There is still no `gh` here: a red run surfaces
  as a github failure email to the user, or is verified later
  from the workstation. Do not assume a push is green; keep
  `make flowslurm` and `make flowmap` green locally before every
  push, since they are the fast proxy.
- If the ci job regresses, its failure step now prints the drain
  reason (`sinfo -R`, `scontrol show node`) and the last 50 lines
  of both daemon logs. Read those before editing the yaml;
  today's first fix was pushed blind and only the second one,
  made after reading the logs, was real.

### 0.3 Housekeeping facts learned today

- The HISTORY.md post-commit hook skips commits that touch only
  HISTORY.md, so a ledger-only commit (`git add HISTORY.md &&
  git commit -s`) retires the pending line and leaves the tree
  clean. Use that before ending a session.
- The pending-line-versus-pull conflict the workstation handover
  predicted did happen. The resolution: stash the pending line,
  pull, pop, and keep both sides of the conflict in commit order
  (the remote catch-up commit had not included the local line).
  Prefer merge over `git pull --rebase`, as before.
- `docs/phase-4-workstation-handover.md` is consumed; both
  temporary handover files still die in the commit that lands the
  phase 4 review packet.

### 0.4 The remaining work: ladder items 4 and 5

In the handoff's order, with sect. 2's placements still ruled:

1. **`SrunExecutor`** (ladder item 4): the driver lives inside an
   allocation and dispatches `srun --exclusive -n1 -c<cpus>` per
   task. Unlike the submit executors the driver stays alive, so
   the pool's wavefront scheduling and the driving-side cache
   rules of ADR 0011 apply as under `--jobs`, with srun as the
   worker launcher; admission should weigh `Resources.cpus`
   against the allocation, not the login node. Probe `srun`
   behavior inside `salloc` on geop before designing; record
   what the executor assumes in the ADR that introduces it.
2. **`gb status` and `gb cancel`** (ladder item 5), `sacct`
   scraping into the prov sidecars (`slurm_job`, `max_rss_mb`,
   host), and `gb resources suggest` from prior `MaxRSS`.
   **`f.result` lands with `gb status`**: both are reporting
   surface, and a result is a named group of outputs, never a
   plot. Reap `DependencyNeverSatisfied` after a cancel; requeue
   on `NODE_FAIL` and `PREEMPTED`, never on nonzero exit.
3. `--cas` (PLAN sect. 6.4) only if time allows; phase 4 scope
   but not critical path.

Sect. 2.2 binds all of it: multi-output stays a noted design item
and nothing new may bake in single-output assumptions silently;
high fan-in is the norm; every test job uses `partition=geop`,
`account=2506251314`; ask the user before the first real
submission and before queueing more than a handful of jobs.

When item 5 lands and the local battery is green, write the phase
4 review packet in the shape of `docs/phase-3-review.md`. The
criterion evidence already recorded for it: the 2,000-task run
(sect. 2.1), the docker-free ci substitution and its first green
run (sect. 0.1 and 0.2). Delete both handover files in the packet
commit.

## 1. Where things stand (2026-09-01, ci green at `0d3a8e3`)

The local half of phase 4 is done, reviewed, and ci-green on both
platforms:

- `gb plan --tree / --boxy / --dot`, stdout only, never a file.
- The pool: `gb run --jobs N`, a wavefront scheduler in
  `Flow._run_pool`; every cache/sqlite decision stays on the driving
  thread, workers only execute tasks. Measured 3.5x on four
  independent branches at `--jobs 4`.
- The header history line: `# <tool> <version> <params> < <inputs>`,
  deterministic (no clock, cwd, or user), `=` rendered `:` so it is
  prose to every parser. Normative in `docs/specs/rsf-v1.md`.
- The header heuristic tightened structurally (`n1` and
  `esize`/`data_format` alongside `in=`); adversarial a10 to a13
  enforce it, a13 is the anti-size-equality tripwire.
- Orphan-aware `gb clean --orphans`, and the renamed-target false
  negative its test surfaced (a14): the recorded result must be for
  this task's output, not merely this key.
- The pipeline DSL (PLAN sect. 6.3): `f.run(target, inputs=...,
  pipeline=[(tool, params), ...])` is one DAG node run as one shell
  pipe, intermediates never on disk, output inline. Per-stage key
  components; plan-time param validation with did-you-mean; open
  tools (`--describe` carries `"open"`) defer validation to the
  tool; stage stderr spools to files (a chatty stage deadlocked a
  pipe once); params are keyed as the command line renders them
  (`keys.cli_params`, bools as `y`/`n`), for plain binary-backed
  tasks too.

Suite counts a fresh checkout should reproduce: flowcli 95,
flowpipe 28, realtool 25, adversarial 14, scenarios 28 (serial and
`--jobs 2`), tools_smoke 293. The flow package is 1648 lines
against ADR 0008's 2 kLOC rescope line.

## 2. What this machine is for

The cluster ladder, PLAN sect. 6.5 and sect. 8, in the handoff's
order:

1. `Resources` (cpus, mem, time, gpus, partition, constraint,
   account), per task with a flow-level default; the pool's
   admission control starts weighing `Resources.cpus`.
2. `SlurmSubmitExecutor`: one `sbatch` per task with
   `--dependency=afterok:<jobids>`, submit everything, exit. The
   driver does not stay alive; `gb status` polls `sacct`.
3. `SlurmArrayExecutor` and `f.map()` (with `f.fetch`, see below):
   N tasks as one `sbatch --array=0-N%K`, chunked at the site's
   `MaxArraySize`.
4. `SrunExecutor`: the driver inside an allocation, dispatching
   `srun --exclusive -n1 -c<cpus>`.
5. `gb status`, `gb cancel`, `sacct` scraping into the prov
   sidecars (`slurm_job`, `max_rss_mb`, host), `gb resources
   suggest` from prior `MaxRSS`.
6. `--cas` (PLAN sect. 6.4's content-addressed store) if time
   allows; it is phase 4 scope but not on the critical path.

Placement already ruled (phase-4-handoff sect. 5): **`f.fetch`
lands with `f.map()`** (its digest-and-trust story must agree with
`--trust-inputs` before thousands of gathers ride on it), and
**`f.result` lands with `gb status`** (both reporting surface; a
result is a named group of outputs, never a plot).

SLURM specifics PLAN sect. 6.5 requires: chunk arrays at
`MaxArraySize` (often 1001); prefer arrays plus `afterok` on the
array over long dependency chains; reap `DependencyNeverSatisfied`
after a cancel; requeue on `NODE_FAIL` and `PREEMPTED`, never on
nonzero exit; stdout/stderr to `.gabbro/logs/<taskkey>/`, never the
flow directory; a pipeline node cannot span nodes (document, do not
work around).

**Exit criterion (PLAN sect. 8, verbatim intent):** a 2,000-task
`f.map()` runs end-to-end on a real cluster as at most 3 `sbatch`
submissions; killing the driver mid-run loses no work; resuming
skips completed tasks; the containerized-Slurm ci test
(`slurm-docker-cluster`) passes. Then a review packet like
`docs/phase-3-review.md`, and the human gate.

## 2.1 Progress on this machine (2026-09-01)

Ladder items 1 and 2 are done, reviewed against the battery, and
pushed:

- **`Resources`** (`4b5517d`): the PLAN sect. 6.5 dataclass, per
  task with a flow-level default, `resources=` on the pipeline DSL,
  out of the task key; the pool treats `--jobs N` as a budget of N
  cpus and a task wider than the budget runs alone.
- **`SlurmSubmitExecutor`** (`903a2b2`, ADR 0011): `gb run
  --executor slurm`, one `sbatch --parsable` per rebuilding task,
  afterok on the argv, resources as `#SBATCH` directives in
  resubmittable scripts under `.gabbro/slurm/`, logs in
  `.gabbro/logs/<task>/`. Jobs run a worker that never opens the
  shared cache.db (sqlite over the shared filesystem); each drops
  an atomic record into `.gabbro/pending/` and
  `Cache.absorb_pending()` folds them in driving-side after
  re-verifying the output digest. Kill the driver, lose nothing.
- **Verified end-to-end on Wendian's geop partition** (3-task
  smoke, account 2506251314): submit, dependency wait, resume
  submitting only what is missing, clean final plan. The run found
  and `a5105c3` fixed a real bug: Lustre inode numbers past 2^63
  overflowed the sqlite fingerprint bind; dev and inode now wrap
  two's-complement, losslessly.
- **Boxy edge drawing** (`db3cb92`, `edf2eee`, both
  maintainer-commissioned): connectors between unwrapped adjacent
  layers (stubs, buses, `+` crossings, a `v` per child), then
  margin lanes for layer-skipping edges, ruled in against the
  Kilauea multicomp shape. Wrapped layers keep the plain arrow,
  ruled fine ("it's an extra; resize the terminal").

Suite counts now: flowcli 98, flowpipe 28, realtool 25,
adversarial 14, scenarios 28 (serial and `--jobs 2`), tools_smoke
293, plus the new flowres 19 and flowslurm 41 (`make flowres`,
`make flowslurm`, both in ci). `make asan` is not runnable on this
machine (no ASAN runtime under system gcc 11, module gcc 12, or
any clang); ci covers it. No `gh` here either, so ci runs need
verifying from the workstation. ADR 0008's 2 kLOC rescope line was
crossed (2076 lines) and ruled **soft** by the maintainer; the
ruling is recorded in the ADR's 2026-09-01 amendment.

Ladder item 3 landed the same day (`16fa7dc`): `f.map` (per-element
keys, {stem}/{i} templates, group tags, tuple elements), `f.fetch`
plus `--trust-inputs` (one shared trust set, hashed once, never
rehashed, the sharp edge asserted deliberately), and
`SlurmArrayExecutor` (manifest-indexed sbatch arrays, chunked at
1000, `--throttle`, dense renumbering on resume, afterok on whole
arrays, atomic group submission). New flowmap suite (14) and array
checks in flowslurm (54 total); flowcli 104.

**The 2,000-task exit-criterion run happened on geop, 2026-09-01:**
2000 shots through a two-level map (2000 proc, 40 tiles, 1 stack),
2041 tasks as 4 sbatch submissions, the 2000-element map itself as
exactly 2 (criterion: at most 3). Submission took 10 s. With the
driver dead since submission, a mid-run `gb plan` absorbed 934
completed elements in 15 s and reported the remainder; the final
replan is 0 of 2041 in 4 s and the stack mean is exactly 2000. A
deliberate bonus lesson: the first tiling used 100 inputs against
gbadd's cap of 64, all 20 tiles failed with the tool's own message
in their logs, the stack was reaped by kill-on-invalid-dep, nothing
plausible was left behind, and the fixed retile resubmitted 41
jobs, not 2041.

The criterion's "containerized-Slurm ci test" was ruled
**docker-free** by the maintainer (2026-09-01): the ci `slurm` job
turns the runner itself into a one-node cluster (slurm-wlm from
apt) and runs `tests/flow/test_slurm_real.py`, the same script a
real site runs (`GB_SLURM_PARTITION`/`GB_SLURM_ACCOUNT`, --workdir
on a node-visible path). The script passed on geop and its checks
were mutation-verified against the real queue: with afterok wiring
dropped, the stack ran against incomplete inputs and the script
caught it. Record this substitution for the phase gate. Still open:
ladder items 4 and 5.

## 2.2 Items future steps must not lose (user-ruled 2026-09-01)

- **Multi-output tasks.** The Kilauea xcorr SConstructs routinely
  bind several targets to one command (`Flow(comp+'xcorr '
  +comp+'rms', ...)`, `Flow(['RR','TT','RT','TR'], ...)`), and
  gabbro's `Task` has exactly one `output`, so the multicomp
  cross-correlation cannot yet be expressed as one task. Touches
  the task key, the per-output digests and sidecars, `gb clean`,
  and `f.map()`. Ruled: note it and continue the ladder as
  ordered; design it when the multicomp flow is actually ported,
  and **do not let `SlurmArrayExecutor` or `f.map()` bake in
  single-output assumptions silently**.
- **High fan-in is the norm, not the edge case.** 5, 6, and more
  inputs per task are expected (see `/projects/cwp/Kilauea`,
  particularly `02.1_xcorr` and `02.2_xcorr_new`). The engine and
  boxy handle it today (a bus is one row however many parents);
  keep it true through `f.fetch` and the array executor, whose
  many-input ingestion is exactly this shape at scale.
- **SLURM test jobs on this cluster** always use `partition=geop`,
  `account=2506251314`.

## 3. First moves on this machine

- `git config user.name / user.email`, then
  `scripts/install_git_hooks.sh` (the HISTORY.md post-commit hook;
  its uncommitted line rides with the next commit, by design).
- Build: `make` then `make test WERROR=1`. A C99 compiler and make
  only; the flow engine is stdlib python. Check for a conda env
  before running python anything, but the engine needs none.
- Runnable battery here: `make test WERROR=1`, `make asan`,
  `make golden`, `make realtool`, `make flowcli`, `make flowpipe`,
  `make adversarial`, `run_scenarios.py` (plus `--jobs 2` and both
  mutants, exit codes checked), `run_adversarial.py --engine
  mutant-never` (must fail, and no single scenario may pass),
  `bench.py`, and the five gate scripts.
- **Not runnable here:** `make crosscheck`, `make corpus`, and
  `scripts/parity_in.py`. The reference binaries and the corpus
  live on the workstation only (`~/CODE/RSF4.2/bin`,
  `~/dispersion_picker`). Do not fetch Madagascar to this machine
  for any reason; if its module happens to be installed here,
  running binaries on our own data is fine, reading its source or
  its SCons machinery is never fine (`CLEANROOM.md`).
- Probe the site before designing: `sinfo`, `sacct -e`,
  `scontrol show config | grep -i -e maxarray -e maxjob`,
  partitions, accounts, QOS. Record what the executors assume in
  the ADR that introduces them (PLAN sect. 11 item 10 is still
  open: which SLURM versions to support).
- Be a good citizen: develop against tiny arrays with short time
  limits; `SlurmArrayExecutor` exists precisely because one
  `sbatch` per shot gets you banned. Ask the user before the first
  real submission and before anything that queues more than a
  handful of jobs.

## 4. Working rules (distilled from the user's global config)

The user's global CLAUDE.md lives in `~/claude-config`
(`git@github.com:aaronjgirard/claude-config.git`); if it is cloned
onto this machine it supersedes this distillation. Until then:

- **Style:** never emojis; never em-dashes, anywhere (en-dashes for
  ranges are fine); `snake_case`, never camelCase; lowercase
  comments; `##` for block comments, `#` inline (mainly units);
  column-align similar assignments and their comments; short names
  (`pred`, `obsd`, `xdat`); docstrings with Args/Returns blocks.
- **Scope:** only the task asked. Surface anything else as a
  one-line follow-up and wait. A completed task plus unrequested
  changes is a regression.
- **Verification:** run the closest available check before
  claiming anything done; report failures verbatim; never "done"
  on the strength of an edit alone.
- **Git:** DCO sign-off (`git commit -s`) on every commit; never
  Claude as author or co-author; commit messages a lawyer could
  read in discovery and be bored by. Push and watch the run
  (`gh run watch`), then verify the run's own conclusion, not just
  the watcher's exit code.
- **Reruns:** preserve expensive intermediates; guard with
  exists-checks or skip flags; ask before deleting anything
  uncertain. On this machine that includes queued and completed
  SLURM jobs.
- **The mutation rule:** every new check is confirmed failing
  before its feature exists or its fix is trusted; for the
  adversarial suite it binds per scenario (ci greps that no
  scenario passes against `mutant-never`).
- Python one-liners carry no `#` comments; avoid zsh process
  substitution in commands.

## 5. Facts the workstation session carried in memory

- Maintainers per ADR 0005: Aaron Girard and Jeffrey Shragge
  (jshragge@mines.edu, Colorado School of Mines).
- Phase gates require a human review with a packet (claims,
  commands to verify them, deviations to push back on); sect. 8 of
  the packet is written only after the review happens.
- Windows is deferred indefinitely per ADR 0007; do not add
  Windows anything.
- The name `gabbro` is provisional but locked (ADR 0001); the old
  `m7s`/Mauritius idea is rejected, do not resurface it.
- The `.gabbro/` cache directory at the repo root trips the local
  name and provenance gates if a demo flow is run in the repo
  itself; run demo flows in scratch directories.
