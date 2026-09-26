# ADR 0012: The srun executor keeps the driver alive, and the reporting verbs trust the cache before the queue

Updated 2026-09-26 10:44 MDT

**Status:** accepted
**Date:** 2026-09-01
**Updated:** 2026-09-26 06:45 MDT
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.5, sect. 6.6, sect. 8 (Phase 4), ADR 0010,
ADR 0011, `docs/phase-4-handoff.md` sect. 4 and 5

## Context

ADR 0011 settled the submit-and-exit shape: one sbatch per task or
array, workers that never open the shared `cache.db`, completion
records absorbed driving-side. Two things remained on the phase 4
ladder. PLAN sect. 6.5's third executor, the driver running inside
an allocation and dispatching `srun` steps, wanted for many short
tasks where sbatch latency and queue wait dominate. And PLAN sect.
6.6's reporting verbs: `gb status`, `gb cancel`, `sacct` scraped
into the provenance sidecars, `gb resources suggest`, with
`f.result` as the thing status reports on.

Three facts shaped the answers. Sites differ in what they keep:
the ci cluster (a one-node slurm-wlm, ADR 0011's docker-free
ruling) runs `accounting_storage/none`, so `sacct` is not a thing
there, while Wendian keeps slurmdbd with `MinJobAge=30`, so a
finished job leaves the controller's memory half a minute later
and `squeue -j` rejects a whole request when one id in it has aged
out. The release-blocking invariant (never report a target up to
date when it is not) must not acquire a second source of truth.
And the allocation an srun driver runs in is the user's own
session, which no verb of ours may cancel.

## Decision

**`SrunExecutor` (`gb run --executor srun [--jobs N]`)** runs the
wavefront pool of `Flow._run_pool` against a budget of the
allocation's cpus (`SLURM_JOB_CPUS_PER_NODE`, or `--jobs`), and
dispatches each task as

    srun --exclusive -n1 -N1 -c<cpus> [--gpus=<n>] --job-name=gb:<task>
        python3 -B -m gabbro.flow.slurm --step ...

The step executes exactly one task and nothing else; the driver,
alive on the driving thread, hashes and records the result as a
local run would, so no pending records and no second cache writer
exist in this mode. `--exclusive` makes slurm itself keep steps off
each other's cores and defer one that does not fit; probed on slurm
26.05.1, three 12-cpu steps on a 24-cpu allocation ran as two
rounds (`--exact` is the newer spelling, which `--exclusive`
implies). Memory, time, partition, account, and constraint are
properties of the allocation, not of a step, and are not passed.
The step announces `gb-step job=<J.S> host=<node>` on its first
stdout line, so the driver can name the logs it writes
(`.gabbro/logs/<task>/<J.S>.{out,err}`) and the sidecar even when
the step then fails. Outside an allocation the executor refuses
with the salloc hint. Step ids are recorded in
`.gabbro/slurm_jobs.json` like any job.

**The sidecars grow three keys**, additions within `gabbro.prov/1`
as the spec reserved: `host` on every sidecar; `slurm_job` on one
written under slurm (`A_i` for an array element, `J.S` for a step,
`J` for a plain job), by the worker or the step; `max_rss_mb`,
written by `gb status` from `sacct`. An executor hands the engine
what only it knows through `_execute`'s return value, and it goes
into the sidecar and nowhere else.

**`gb status`** answers per task from three sources in a fixed
order of trust. The cache decides `done`: a task the plan would not
run. Only for the rest does slurm speak: `squeue -r -u <user>`
(per user, never per id, for the aged-out reason above) gives the
live state, and `sacct -n -P -j <bases>` the history, the exit
code, the node, and the peak rss (the maximum over the job's step
rows, where slurm keeps it). Either source may be absent and the
verdict degrades to what the other knows. The states are `done`,
`running`, `pending` (with slurm's reason), `failed` (with the exit
code and the log directory), `unverified` (slurm says COMPLETED but
no verified record exists, which is a rebuild, not a result),
`unknown` (nothing in the queue, nothing in the accounting, nothing
in the cache), and `stale` (never submitted). A job pending on
`DependencyNeverSatisfied` is reported `failed` and named, for
sites without `kill_invalid_depend`. Status then amends the
sidecars of `done` tasks with the scraped facts, reports each
`f.result` as *n of m up to date*, and offers `--json`.

**`gb cancel`** without targets cancels every submission whole
(an array as one id), except that a step's id names the user's
own allocation and is cancelled as the step, never the job. With
`--targets`, it cancels those tasks' jobs plus everything
downstream of them, which is the reaping PLAN sect. 6.5 asks for:
a dependent of a cancelled producer can never be satisfied.

**`gb resources suggest`** reads the sidecars, sizes a mapped
group by its widest and longest element, and prints sbatch values:
memory at a quarter over the peak rss, rounded up to 64M (whole G
above 4G); time at half again the wall time, rounded up to a
minute, never under five. Stdout only; nothing is edited.

**`f.result(name, outputs)`** is a named group of outputs this flow
produces (a Task or its path; an unmade output is refused at plan
time). Status reports it. It is never a plot (PLAN sect. 5.7, the
phase 3 gate).

**The launcher** dispatches `status`, `cancel`, and `resources`
before tool lookup like the four verbs of ADR 0010, and `codegen`
reserves the names.

## Consequences

- The two executors are opposites on purpose. Under sbatch the
  driver may die and nothing is lost; under srun the steps are the
  driver's children and die with it or with the allocation, and
  what was already recorded is kept while the rest rebuilds. The
  choice is the user's: sbatch for long or many-hour work, srun for
  many short tasks inside an allocation already held.
- A step carries no memory limit of its own; a task that outgrows
  the allocation's share is the allocation's problem, and the
  `Resources.mem` it declares only matters when it is next run
  under sbatch.
- `MaxRSS` is what slurm sampled (`JobAcctGatherFrequency`, 30 s
  on the probed site), so a task shorter than the sampling interval
  under-reports; the suggestion's floors absorb the common case,
  and the number is advice, never a key.
- `done` never comes from slurm. The reporting surface cannot
  introduce a false negative: a COMPLETED job without a verified
  record is `unverified`, and the plan still rebuilds it.
- What the verbs assume of a site: `sacct -n -P` with the
  `JobID,State,ExitCode,Elapsed,MaxRSS,NodeList` columns and K/M/G
  suffixes on `MaxRSS`; `squeue -h -r -u` with `%i|%T|%M|%R`;
  `scancel <id>` on job, array element, and step ids; srun's
  step-level `--exclusive`. All within the slurm >= 19.05 line
  ADR 0011 proposed (PLAN sect. 11 item 10).

## Amendment, 2026-09-26: a sidecar is amended by rename

`gb status` amends a `done` task's sidecar with what `sacct` said.
It wrote the file in place; a reader arriving mid-write, or a
status interrupted there, met a truncated sidecar (review
2026-09-25, 2.10). Each sidecar is now written whole to a temp file
beside it and renamed into place, the same-directory rename the
worker's pending record already relies on: a reader sees the old
sidecar or the new one, never a half of either. The verb still
touches nothing else. In the same review item: the job scripts'
`#SBATCH` values are shell-quoted, so a flow directory with a space
parses; the array executor reads `MaxArraySize` from `scontrol show
config` and falls back to 1000 without it; log directories stay by
task name, since the key of a task downstream of a rebuilding
producer does not exist at submit time and a directory sbatch's
`--output` needs cannot be named by it.

## Addendum (2026-09-26 10:44 MDT): where the docker-free ruling is

The context above credits "ADR 0011's docker-free ruling"; ADR 0011
does not contain it. The ruling that the ci cluster is a one-node
slurm-wlm install rather than a containerized one is recorded in ADR
0028, backfilled on 2026-09-26 from `docs/phase-4-review.md` sect. 3.6
and 8.6.
