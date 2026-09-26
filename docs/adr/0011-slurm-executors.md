# ADR 0011: SLURM execution submits and exits, and workers never touch the cache

**Status:** accepted
**Date:** 2026-09-01
**Updated:** 2026-09-26 11:04 MDT
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.5, sect. 8 (Phase 4), sect. 11 item 10,
`docs/phase-4-handoff.md` sect. 5, ADR 0008, ADR 0010

## Context

Phase 4's ladder starts with `Resources` and `SlurmSubmitExecutor`
(PLAN sect. 6.5): one `sbatch` per task with
`--dependency=afterok:<jobids>`, submit everything, exit. The exit
criterion demands that killing the driver mid-run loses no work and
that resuming skips completed tasks.

The constraint that shaped the design is the cache. `Cache` opens
sqlite in WAL mode and writes on reads (the fingerprint memo), and
sqlite's own documentation rules its locking untrustworthy on the
network filesystems cluster flows actually live on. The engine's
phase 3 discipline, every cache and sqlite decision on the driving
thread, already encodes the answer: the cache has exactly one
writer, ever.

Two shapes were considered for recording completion:

1. **Jobs write the cache themselves.** Each job opens
   `.gabbro/cache.db`, records its result, exits. Rejected: N
   concurrent sqlite writers over NFS is a corruption lottery, and a
   corrupted cache is a full rebuild of a run that just cost cluster
   hours.
2. **Jobs drop records, the driver absorbs them.** Accepted, below.

## Decision

**`SlurmSubmitExecutor` (`gb run --executor slurm`)** walks the
plan and emits one `sbatch --parsable` per rebuilding task, wiring
`--dependency=afterok` to the already-submitted producers on the
argv. Everything else is `#SBATCH` directives in a per-task script
under `.gabbro/slurm/<task>.sb`, which a user can read and resubmit
by hand. Resources map directly: `--cpus-per-task`, `--mem`,
`--time`, `--gpus`, `--partition`, `--constraint`, `--account`,
omitted when unset. Job stdout/stderr land in
`.gabbro/logs/<task>/%j.{out,err}`, never the flow directory. A
failed `sbatch` cancels everything queued so far and raises, leaving
the site queue as it was found. Submitted jobids are recorded in
`.gabbro/slurm_jobs.json` for the coming `gb status` and
`gb cancel`.

**The worker** (`python3 -B -m gabbro.flow.slurm --worker`) is what
each job runs: it rebuilds the flow against a private scratch cache
in `$TMPDIR`, executes exactly one task, writes the `.prov.json`
sidecar, and drops one completion record into `.gabbro/pending/` by
atomic same-directory rename, which is safe where sqlite locking is
not. It never opens the shared `cache.db`. A failing task discards
its output and sidecars and leaves no record.

**Absorption.** `Cache.absorb_pending()` runs at the head of every
driving-side decision (`plan`, `why`, `run`): each pending record is
re-verified by hashing the output it names, folded into the cache on
a match, and discarded on a mismatch, which costs a rebuild, never a
stale result. This is what makes submit-and-exit resumable with no
driver alive.

**Requeue policy:** every job carries `--requeue`, so SLURM requeues
it on `NODE_FAIL` and `PREEMPTED`; a nonzero exit never requeues
(that is SLURM's own default, and `RequeueExit` is left alone).
`--kill-on-invalid-dep=yes` reaps dependents of a cancelled or
failed producer even on sites without `kill_invalid_depend` in
`DependencyParameters`.

**Supported SLURM (PLAN sect. 11 item 10):** the flags used
(`--parsable`, `--requeue`, `--kill-on-invalid-dep`, `--gpus`)
require slurm >= 19.05, which is the support line this ADR proposes.
Developed and probed against slurm 26.05.1 on Wendian (CSM):
`MaxArraySize=1001`, `MaxJobCount=150000`,
`DependencyParameters=kill_invalid_depend`, `JobRequeue=0` (hence
the explicit `--requeue`), `PreemptMode=REQUEUE`. Array chunking at
`MaxArraySize` binds on `SlurmArrayExecutor`, later in the ladder.

## Consequences

- Killing the driver loses nothing: completed jobs have already
  dropped their records, and the next `gb plan` or `gb run` absorbs
  them and skips those tasks.
- No cross-job early cutoff: a job runs its task unconditionally,
  because its private cache cannot see prior results. A byte-identical
  upstream rebuild therefore does not spare its downstream job, which
  local runs do spare. Correct, and the price of no shared writer.
- The pending records live in the same trust domain as `cache.db`
  itself; absorption's digest check is hygiene and defense in depth,
  not a security boundary. The adversarial suite's contract (a
  tampered or lost record costs a rebuild, never a stale result)
  holds through the engine's own output verification either way.
- A pipeline task runs as one shell pipe inside one job; a pipeline
  node cannot span nodes. Documented, not worked around (PLAN sect.
  6.5).
- The worker re-imports the flow file on the compute node, so the
  flow file and its inputs must be visible from the nodes, which is
  the normal shape of a cluster flow directory.

## Amendment, 2026-09-26: a trusted input the worker read afresh

The driver keys a trusted input (`f.fetch`, `--trust-inputs`) by the
digest it recorded at first sight and never re-reads it; the worker
keys the same task from a private empty cache, which reads the file.
A trusted input replaced on disk therefore gave the worker a key the
driver never computed, the record was absorbed under that key and
never matched, and every `gb run --executor slurm` resubmitted the
task until `--verify=hash` (review 2026-09-26, 1.3). Absorption now
compares a verified record's parts with the driver's own: when they
differ in nothing but a trusted input's digest, the driver adopts the
worker's digest as that input's fingerprint (the one re-read trust
permits, the same `--verify=hash` would have made) and stores the
record under the key it then computes, which is the worker's. Any
other difference leaves the record under the worker's key, a miss
and a rebuild, as before. The worker still keys before it executes
and still never opens `cache.db`.

## Amendment, 2026-09-26: the plan is read against the queue too

`gb run --executor slurm` planned against the cache alone, so a
second run while the first submission still waited in the queue
submitted the whole DAG again, two jobs then wrote one output, and
`slurm_jobs.json` kept only the second set, so `gb cancel` knew
nothing of the first (review 2026-09-25, 2.7). The submitter now
asks `squeue` (and `sacct`) about the jobs its last submission
recorded: a rebuilding task whose job is still pending, running,
requeued, suspended, configuring or completing is not submitted
again, and a task downstream of it takes `afterok` on that job. A
site without the commands knows nothing and submits as before.
`slurm_jobs.json` is appended to, never overwritten: `jobs` holds
each task's newest id and `history` the ids it had before; the flat
file of earlier versions reads as `jobs` alone.

## Amendment, 2026-09-26 11:04 MDT: the job manifest carries the planned inputs

The worker re-imports the flow file on the compute node, so
`f.fetch`'s glob is expanded again there; a raw file that appeared
between submit and run shifted every `f.map` element onto another
input, and the jobs computed a map `gb plan` never showed (review
2026-09-26, E25). Ruled by the maintainer
(`docs/design/critic-review-2026-09-26.md` sect. 9a item 4): every
job now has a manifest beside its script under `.gabbro/slurm/`, one
json line per array element (one line for a plain job) naming the
task and the input paths the driver planned for it, and the script
hands the worker the manifest and its line (`--manifest`, `--index
"$SLURM_ARRAY_TASK_ID"` for an array) in place of the `sed` lookup
of a task name. The worker reloads the flow, compares the task's
inputs with the planned ones, and when they differ refuses before
anything is written: exit 1, one sentence naming the task and the
first differing path, no output, no sidecar, no pending record. The
next `gb run` plans the new glob afresh. The worker's pending record
also carries the input paths it ran on, and absorption adopts a
trusted input's digest (the amendment above) only when those paths
are the driver's task's own: a glob that grew after a job completed
puts another file at the same position, and adopting the old file's
digest for it would call the old output current.
