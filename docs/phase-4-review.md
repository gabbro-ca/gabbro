# Phase 4 review packet

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until phase
N's criterion is demonstrably met **and a human has reviewed**. This
is what there is to review, how to check each claim yourself rather
than take my word for it, and what I think you should push back on.

Written 2026-09-01. The phase 4 work is the commits from `3668c49`
(`gb plan --tree`, the gate-commissioned local half) through
`3d10867` (the reporting verbs), on top of the phase 3 engine at
`99ff972`. It was built on two machines: the workstation (the local
half, the pipeline DSL, the history line) and the SLURM cluster
(Resources, the three executors, `f.map`, the criterion run, the
reporting verbs). ci was confirmed fully green from the workstation
at `271c9d5`, the "real slurm end to end" job included, along with
the workstation-only battery (sect. 6). Everything after that
(`4c3e4f2`, `3d10867`, `3f659ce`, the merge `f762bf5`, and this
packet's own commit) was pushed from the cluster, which has no
`gh`, so **those runs are unverified by me** and the first thing
the reviewer should do is watch them (sect. 7). Sect. 8 is written
after the review, as in `docs/phase-3-review.md`.

## 1. The claim

Phase 4 asked for the cluster: `SlurmSubmitExecutor`,
`SrunExecutor`, `SlurmArrayExecutor`, `Resources`, `f.map()`,
`gb status`, `gb cancel`, `sacct` provenance scraping,
`gb resources suggest`, requeue policy, array chunking, an optional
`ParslExecutor`, and `--cas`; plus the local work the phase 3 gate
commissioned into it. Four exit conditions:

| Exit condition | Claim | Check it with |
|---|---|---|
| a 2,000-task `f.map()` runs end to end on a real cluster as at most 3 `sbatch` submissions | 2000 shots through a two-level map on Wendian's geop partition, 2026-09-01: 2041 tasks as 4 submissions, the 2000-element map itself as exactly 2 | sect. 3.3 |
| killing the driver mid-run loses no work | the driver exits at submission by design (ADR 0011); no driver was alive for the whole run, and a mid-run `gb plan` absorbed 934 completed elements | sect. 3.2, 3.3 |
| resuming skips completed tasks | the final replan was 0 of 2041; a deliberately broken tiling resubmitted 41 jobs, not 2041; the stub suite asserts dense renumbering of a resumed array | sect. 3.3 |
| the containerized-Slurm ci test passes | ruled docker-free by the maintainer: ci turns its runner into a one-node slurm-wlm cluster and runs `tests/flow/test_slurm_real.py`, which passed on geop today (20 checks, both executor shapes) | sect. 3.6 |

Everything on the sect. 8 list is built except the optional
`ParslExecutor` and `--cas` (sect. 5, items 1 and 2).

## 2. Five minutes, if that is all you have

```sh
make tools
make flowslurm                    # 110 checks: sbatch, arrays, srun, status,
                                  # cancel, suggest, against stubs
make flowmap flowres flowcli      # 17, 19, 114
python3 -B tests/flow/run_scenarios.py --jobs 2      # 28, through the pool
GB_SLURM_PARTITION=geop GB_SLURM_ACCOUNT=2506251314 \
python3 -B tests/flow/test_slurm_real.py --build build-make \
    --workdir /beegfs/scratch/$USER/gb-real         # 20 checks, ~20 s,
                                                     # 8 tiny jobs on geop
git show d01324f -- docs/phase-4-slurm-handover.md   # the criterion run,
                                                     # as recorded that day
```

Then the 30-second user experience, in a scratch directory on a
filesystem the compute nodes see, with `build-make` on `PATH`: the
cluster block of `docs/getting-started.md` (`gb run --executor
slurm`, wait, `gb status`, `gb resources suggest`), and inside an
`salloc`, `gb run --executor srun`.

## 3. The evidence, condition by condition

### 3.1 The local half the phase 3 gate commissioned

In the gate's order (`docs/phase-3-review.md` sect. 8):

- `gb plan --tree / --boxy / --dot` (`3668c49`, `db3cb92`,
  `edf2eee`): stdout only, never a file. `--tree` carries the
  rebuild cause per line; `--boxy` draws the edges between
  unwrapped layers (stubs, buses, `+` crossings, margin lanes for
  layer-skipping edges, ruled in against the Kilauea multicomp
  shape) and wraps a layer that outgrows the terminal; `--dot` is
  the graphviz escape hatch.
- The pool (`0d1fd7e`): `gb run --jobs N`, a wavefront in
  `Flow._run_pool`; every cache and sqlite decision stays on the
  driving thread, workers only execute. 3.5x on four independent
  branches at `--jobs 4`. The scenarios run through it too.
- The history line (`79e69ba`): stamped by the tools in the shared
  rsf-writing layer, deterministic (no clock, cwd, or user), `=`
  rendered `:` so it is prose to every parser; normative in
  `docs/specs/rsf-v1.md`. Golden baselines and parity survive.
- The heuristic tightening (`04ebd6f`): a header binds `n1` and
  `esize`/`data_format` alongside `in=`; adversarial a10 to a13
  enforce it, a13 is the anti-size-equality tripwire.
- Orphan-aware `gb clean --orphans` (`86345fc`), and the
  renamed-target false negative its test found (a14): the recorded
  result must be for this task's output, not merely this key.
- The pipeline DSL (`ade0dad` and fixes): `f.run(target,
  inputs=..., pipeline=[...])` is one node run as one shell pipe;
  per-stage keys; plan-time param validation with did-you-mean;
  open tools defer to the tool; stage stderr spools to files (a
  chatty stage deadlocked a pipe once); params keyed as the
  command line renders them.

### 3.2 Resources and the three executors

`Resources` (`4b5517d`): PLAN sect. 6.5's dataclass, per task with
a flow-level default (`f.resources`), accepted by `f.run`, `f.map`,
and `Task`; never part of the task key, because resources change
where a task runs, not its bytes. The pool treats `--jobs N` as a
budget of N cpus, and a task wider than the budget runs alone.

`SlurmSubmitExecutor` (`903a2b2`, ADR 0011): one `sbatch
--parsable` per rebuilding task, `afterok` on the argv, resources
as `#SBATCH` directives in resubmittable scripts under
`.gabbro/slurm/`, logs under `.gabbro/logs/<task>/`, `--requeue`
(NODE_FAIL and PREEMPTED, never a nonzero exit) and
`--kill-on-invalid-dep=yes`. The constraint that shaped it: sqlite
over a shared filesystem has one writer, ever. A job runs a worker
that never opens `cache.db`; it drops an atomic record into
`.gabbro/pending/`, and `Cache.absorb_pending()` folds it in
driving-side after re-verifying the output digest, discarding a
record that does not verify (a rebuild, never a stale result).

`SlurmArrayExecutor` (`16fa7dc`): a mapped group as one `sbatch
--array` per chunk of 1000 (the probed `MaxArraySize` is 1001),
manifest-indexed, `--throttle K`, dense renumbering of a resumed
group, `afterok` on whole arrays rather than element chains, and a
group submitted atomically once every producer of every member has
a jobid.

`SrunExecutor` (`4c3e4f2`, ADR 0012): the driver inside an
allocation, the same wavefront against the allocation's cpus, one
`srun --exclusive -n1 -N1 -c<cpus> [--gpus]` step per task running
the module's `--step` mode; the driver records on the driving
thread, the step writes the output and nothing else. Probed on
slurm 26.05.1: three 12-cpu steps on 24 cpus ran as two rounds, so
step-level `--exclusive` is honored. The two modes are opposites on
purpose (sbatch survives a dead driver; srun's steps die with it),
and the ADR says which to pick when.

### 3.3 The criterion run, and what preceded it

The first real submission was a 3-task smoke on geop (account
2506251314): submit, dependency wait, resume submitting only what
was missing, clean final plan. It found a real bug (`a5105c3`):
Lustre and BeeGFS hand out device and inode numbers past 2^63, and
the sqlite fingerprint bind overflowed inside the worker; the
values now wrap two's-complement, losslessly, and the stub suite
carries a shim that asserts it.

**The 2,000-task run, geop, 2026-09-01** (recorded in `d01324f`):
2000 shots through a two-level map (2000 proc, 40 tiles, 1 stack),
2041 tasks as 4 `sbatch` submissions, the 2000-element map itself
as exactly 2 (criterion: at most 3). Submission took 10 s. With the
driver dead since submission, a mid-run `gb plan` absorbed 934
completed elements in 15 s and reported the remainder; the final
replan is 0 of 2041 in 4 s and the stack mean is exactly 2000. A
bonus lesson, deliberate: the first tiling fed 100 inputs to a tool
capped at 64, all 20 tiles failed with the tool's own message in
their logs, the stack was reaped by `--kill-on-invalid-dep`,
nothing plausible was left behind, and the fixed retile
resubmitted 41 jobs, not 2041.

### 3.4 `f.map`, `f.fetch`, and the trust story

`f.map(target, inputs, pipeline=...)` fans one pipeline over N
inputs: per-element keys, outputs, and sidecars; `{stem}` and `{i}`
templates; tuple elements; a group tag the array executor submits
as one array. `f.fetch(pattern)` resolves a glob, fails at plan
time when nothing matches, and marks the files trusted, hashed once
and never rehashed, through the same set `--trust-inputs` fills so
the two stories cannot drift. The sharp edge is asserted on
purpose (`tests/flow/test_map.py`): an edit behind a trusted file
does not rebuild, and without trust it rebuilds exactly the element
and the stack.

### 3.5 The reporting surface

`gb status` (`3d10867`, ADR 0012) answers per task from three
sources in a fixed order of trust: the cache decides `done`;
`squeue` (per user, since a request naming an aged-out id is
rejected whole) gives the live state; `sacct` gives the history,
exit code, node, and peak rss. Either slurm source may be missing
and the verdict degrades to what is left; the ci cluster keeps no
accounting and the stub suite drives every combination. A
COMPLETED job without a verified record is `unverified`, never
`done`, so the reporting surface cannot introduce a false negative.
`DependencyNeverSatisfied` is named. Status amends the sidecars of
done tasks with `max_rss_mb` (and `slurm_job`, `host` when a
sidecar predates them), the additions `gabbro.prov/1` reserved for
this phase, and reports each `f.result` as *n of m up to date*.

`gb cancel` takes every submission whole (arrays as one; a step as
the step, never the user's own allocation), or `--targets` plus
everything downstream, which is the reaping PLAN sect. 6.5 asks
for. `gb resources suggest` sizes a mapped group by its widest and
longest element and prints sbatch values on stdout, nothing edited.
`f.result(name, outputs)` is a named group of outputs this flow
produces, refused at plan time when it names an unmade output, and
never a plot.

Every sidecar now carries `host`; one written under slurm carries
`slurm_job` (`A_i`, `J.S`, or `J`). Executors hand the engine what
only they know through `_execute`'s return value, and it goes into
the sidecar and nowhere else.

### 3.6 The ci test, and the docker-free ruling

PLAN's "containerized-Slurm ci test" was ruled **docker-free** by
the maintainer on 2026-09-01: the ci `slurm` job installs
`slurm-wlm` from apt, generates `slurm.conf` from `slurmd -C`, and
becomes a one-node cluster; then it runs
`tests/flow/test_slurm_real.py`, the same script a real site runs
(`GB_SLURM_PARTITION`, `GB_SLURM_ACCOUNT`, `--workdir` on a
node-visible path). The script drives a real array with a throttle,
a stack gated by real `afterok`, workers on real nodes dropping
records a fresh plan absorbs, a resubmission that finds nothing to
do, `gb status` over the drained queue (scraping rss where the site
keeps accounting), and the same flow as srun steps, inside the
allocation when there is one and through one `sbatch --wait`
otherwise. Its checks were mutation-verified against the real
queue: with the `afterok` wiring dropped, the stack ran against
incomplete inputs and the script caught it. Today both paths passed
on geop, 20 checks each, in about 19 s. In ci the job first went
green at `271c9d5` after two runner-packaging fixes read off its
own diagnostics (`909d9ad`, `13157cd`: the debian package runs
slurmctld as user `slurm`, and the generated conf had to say so),
6 checks in about 4 minutes; the 20-check version has not yet run
where anyone watched (sect. 7). Record this substitution for the
gate.

### 3.7 The mutation rule, this phase

Every new check was red before its feature: the srun section of
`test_slurm.py` failed on import, the reporting section on import
and the launcher suite on nine dispatch failures, before any of
`SrunExecutor`, `status`, `cancel`, or `resources` existed. The
real-slurm script's new checks were red only through the stub
suite's twins, not by running the script against the queue in the
red state, to avoid queueing jobs for the sake of a red run. The
adversarial suite (14 scenarios) and the perturbation suite (28,
serial and pooled) still fail per scenario against `mutant-never`
and `mutant-always`, exit codes checked, not tail output.

## 4. The numbers

| suite | checks | where |
|---|---|---|
| perturbation scenarios | 28 pass, 0 gaps, serial and `--jobs 2` | ci + 2 mutant inversions |
| adversarial scenarios | 14 pass (a10 to a14 new this phase) | ci + per-scenario inversion |
| flow CLI end to end | 114 | `make flowcli` |
| pipeline DSL | 28 | `make flowpipe` |
| map, fetch, trust, result | 17 | `make flowmap` |
| Resources and admission | 19 | `make flowres` |
| slurm executors and verbs, stubbed | 110 | `make flowslurm` |
| real slurm, both executor shapes | 20 | ci `slurm` job; geop 2026-09-01 |
| realtool integration | 25 | `make realtool` |
| c suites + smoke | 100 + 293 | `make test WERROR=1` |
| planning budgets | 4 ms warm 50-node, 9 ms cold 5000-node | `bench.py`, budgets 100 ms and 2 s |
| the criterion run | 2041 tasks, 4 submissions, map as 2 | geop 2026-09-01, `d01324f` |

The flow package is 2853 lines (`wc -l python/gabbro/flow/*.py`,
prose included) against ADR 0008's 2 kLOC line, ruled soft in that
ADR's 2026-09-01 amendment.

## 5. Deliberate deviations, in the order you should care

1. **`--cas` is not built.** PLAN sect. 6.4's content-addressed
   store is on the sect. 8 list; the SLURM handover ruled it phase
   4 scope but not on the critical path, and the ladder consumed
   the phase. Nothing else depends on it. Push back if the gate
   reads the list as binding.
2. **`ParslExecutor` is not built.** Marked optional in sect. 8;
   no site in reach runs Flux, PBS, LSF, or Cobalt.
3. **`gb status` writes.** The one verb besides `run` and `clean`
   that touches files: it amends `.prov.json` sidecars with what
   `sacct` knows. PLAN sect. 6.5 asks for the scrape "into the
   provenance record" and the sidecar is that record. If you would
   rather status stay read-only and the scrape be its own verb, say
   so; the split is a few lines.
4. **srun steps carry no memory limit.** `Resources.mem` becomes an
   `#SBATCH` directive under sbatch and is ignored under srun,
   where memory belongs to the allocation. Passing `--mem` per step
   works only on sites that track step memory and fails elsewhere;
   I chose portability. Documented in ADR 0012.
5. **Multi-output tasks remain unexpressed.** The Kilauea xcorr
   flows bind several targets to one command, and `Task` has one
   `output`. Ruled on 2026-09-01: note it, continue the ladder,
   design it when the multicomp flow is ported, and let neither
   `f.map` nor the array executor bake in single-output assumptions
   silently. They bake in none beyond `Task.output` itself; the
   design touches the key, the per-output digests and sidecars,
   `gb clean`, and `f.map`.
6. **The criterion's ci test is docker-free** (sect. 3.6). Already
   ruled; recorded here so the gate's record carries it.
7. **`MaxRSS` is what slurm sampled** (`JobAcctGatherFrequency`,
   30 s on the probed site), so tasks shorter than the interval
   under-report and `suggest`'s floors absorb the common case. The
   number is advice, never a key.

## 6. Known debt, not blocking, and what the machine handovers carried

- The ci runs pushed from the cluster after `271c9d5` are
  unverified (sect. 7). `make asan` is not runnable there (no ASAN
  runtime under any available compiler); the workstation ran it
  clean at `271c9d5`, with `make crosscheck` (702, 0 failed),
  `make corpus` (54/54), and `scripts/parity_in.py` (54/54
  byte-identical; pass `--gbin` an absolute path, the script
  changes directory). The srun and reporting commits since do not
  touch `gbin`, which is exactly why that battery should run once
  more at the gate.
- Per-tool `_params.h` typed parsers stay deferred; no consumer.
- `docs/getting-started.md`'s `j1` example whose next `gb run`
  correctly errors: now explained on that page, closed.
- High fan-in is the norm, not the edge case: 5, 6, and more inputs
  per task (Kilauea `02.1_xcorr`, `02.2_xcorr_new`). The engine,
  boxy, `f.fetch`, and the array executor handle it; keep it true.
- SLURM test jobs on Wendian use `partition=geop`,
  `account=2506251314`; develop against tiny arrays with short
  limits, and ask before queueing more than a handful. The site's
  Madagascar module is on `PATH` there; running its binaries on our
  own data is fine, reading its source or SCons machinery is never
  fine (`CLEANROOM.md`).
- ADR 0008's rescope line: 2853 lines against a soft 2 kLOC. The
  reviewer should say whether soft stays soft now that the ladder
  is done, or the next feature reopens the ADR.

## 7. How to run the whole battery

```sh
make test WERROR=1              # c suites + smoke
make asan                       # same, sanitized (workstation or ci)
make golden                     # gbin vs committed baselines
make realtool                   # flow engine drives real binaries
make flowcli                    # the seven verbs through gb
make flowpipe                   # the pipeline DSL
make flowmap                    # f.map, f.fetch, f.result, trust
make flowres                    # Resources and admission
make flowslurm                  # the executors and verbs, stubbed
make adversarial                # the false-negative hunt
python3 -B tests/flow/run_scenarios.py
python3 -B tests/flow/run_scenarios.py --jobs 2
python3 -B tests/flow/run_scenarios.py --engine mutant-never   # must fail
python3 -B tests/flow/run_scenarios.py --engine mutant-always  # must fail
python3 -B tests/flow/run_adversarial.py --engine mutant-never # must fail
python3 -B tests/flow/bench.py
python3 -B scripts/check_build_lists.py
python3 -B scripts/codegen.py --check
python3 -B scripts/check_provenance.py
python3 -B scripts/check_no_m8r.py
python3 -B scripts/check_hardcoded_name.py
GB_SLURM_PARTITION=geop GB_SLURM_ACCOUNT=2506251314 \
python3 -B tests/flow/test_slurm_real.py --build build-make \
    --workdir /beegfs/scratch/$USER/gb-real       # a real queue
make crosscheck CORPUS=~/dispersion_picker      # workstation-only
make corpus     CORPUS=~/dispersion_picker      # workstation-only
make properties PYTHON=<venv with hypothesis>   # or trust ci
python3 -B scripts/parity_in.py ~/dispersion_picker \
    --gbin "$PWD/build-make/gbin" --sfin ~/CODE/RSF4.2/bin/sfin
```

Everything above except the asan and workstation-only lines ran
clean on Wendian on 2026-09-01 at `3d10867`, the real-slurm script
twice (inside an allocation and through `sbatch --wait`). Then, from
a machine with `gh`: `gh run list`, and watch the runs for every
push since `0d3a8e3`, `9d23932`'s "real slurm end to end" job above
all, since it has never executed where I could see it. Verify the
run's own conclusion, not the watcher's exit code.

Verified on the workstation on 2026-09-03 at `ddb2ef2`, after the
day's number, lock, display, and recovery-kit work (`HISTORY.md`):
`make test WERROR=1` under clang (310 smoke checks), `make asan`
(address and undefined, every suite), `make crosscheck` (223),
`make golden` (9 of 9), `make properties` (both properties hold),
the cmake build with all seven ctest suites, `make corpus` over the
54-file corpus, and the parity script: `total: 54  byte-identical:
53  fields agree: 54`. The one byte difference is `hvsr.rsf`, whose
header holds `d1=0.026174496644295303`: `sfin` shows `0.0261745`
and `gbin` shows every digit, which is the amendment to ADR 0006
doing what it was asked to (phase 1 review §8.6). Four portability
slips from the 2026-09-02 layout and install work surfaced on that
first mac run, none of them in the code under review, all fixed the
same day: make 3.81's `#` inside `$(shell)`, bash 3.2's `case`
inside `$( )`, unrecorded executable bits on five scripts, and the
corpus round-trip writing a named output with no `GB_DATAPATH`.
The playground battery (`~/gabbro_tests/run_all.sh`) ran clean on
Wendian the same day, zero surprises, and so did
`tests/flow/test_slurm_real.py` on geop against `ddb2ef2` from
allocation 1384791: 20 checks, 0 failed, with `gb run` taking the
new run lock under both executor shapes. Nothing in sect. 7 remains
unrun against the code the ruling would cover.

## 8. The review

**The review happened 2026-09-03 and the gate is passed.** The
maintainer ruled on each sect. 5 item in conversation and accepted
this record as drafted, to be read and amended on the next pass;
nothing below was invented, and the evidence it rests on is the
sect. 7 verification of the same day. The full battery ran against
`ddb2ef2`, on the workstation (WERROR clang, asan, crosscheck 223,
golden 9 of 9, both properties, cmake with all seven ctest suites,
corpus 54, parity 54 of 54 on values) and on Wendian (every suite
and gate, the playground battery with zero surprises, the
real-slurm script from allocation 1384791: 20 of 20). Between the
packet and the ruling the number rule, the run lock, and the
recovery-kit coverage landed (`HISTORY.md`, 2026-09-03) and the
battery above covers them; four portability slips from the layout
work surfaced on the workstation's first run and were fixed the
same day, none in the executors under review.

Disposition of the sect. 5 items, in order:

1. **Deferred to phase 5.** `--cas`, the content-addressed store,
   moves onto the phase 5 list; it stays off the critical path and
   nothing built here assumes it.
2. **Accepted, not built.** `ParslExecutor` was the optional
   adapter for schedulers other than SLURM (Flux, PBS, LSF,
   Cobalt) through the Parsl library. No site in reach runs one;
   it stays optional and unbuilt until one does.
3. **Kept.** `gb status` goes on amending the provenance sidecars
   with what `sacct` knows; the sidecar is the provenance record
   PLAN sect. 6.5 names, and a separate scrape verb would be a
   second place to look.
4. **Accepted.** srun steps carry no per-step memory limit; the
   allocation owns its memory, and `Resources.mem` becomes an
   `#SBATCH` directive only under sbatch. Portable across sites
   that do not track step memory, documented in ADR 0012.
5. **Deferred, as ruled 2026-09-01.** Multi-output tasks are
   designed when the multicomp flow is ported; nothing in `f.map`
   or the array executor bakes in a single-output assumption
   beyond `Task.output` itself.
6. **Accepted, as ruled 2026-09-01.** The criterion's ci test is
   docker-free: the runner becomes a one-node slurm-wlm cluster.
7. **Accepted.** `MaxRSS` is whatever SLURM's accounting sampled at
   its `JobAcctGatherFrequency` (30 s on the probed site), so a
   task shorter than one interval reports less memory than it
   used, and `gb resources suggest` rounds up through its floors.
   The number is advice for the next submission and never enters
   a task key, so an under-report costs at most a retry with more
   memory, never a wrong result.

On sect. 6's line count: ADR 0008's 2 kLOC line stays soft. The
package is 2853 lines with the executor ladder complete, the
maintainer is content with the shape, and the next feature does
not reopen the ADR.

Phase 5 (Tier 2 tools and FFT, PLAN sect. 8) is entered. Its
handoff, in the shape of `docs/phase-4-handoff.md`, is the next
document to write, and carries `--cas` and pet-peeves 18 and 19
onto its list.
