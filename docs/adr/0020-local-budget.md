# ADR 0020: The local budget defaults to the node's cores less two, and cpus=0 takes all of it

**Status:** accepted
**Date:** 2026-09-18 21:30 MDT (proposed), 2026-09-25 12:39 MDT (accepted)
**Updated:** 2026-12-05 21:52 MST
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.5 (`LocalExecutor`, `Resources`),
ADR 0012 (the srun budget), ADR 0018 (the thread count), ADR 0019
(the driver's copy loops), `tests/flow/test_resources.py`,
`tests/flow/test_slurm.py`, `docs/getting-started.md`

## Context

Under the local executor `--jobs` defaulted to 1, so a flow on a
24-core node ran one task at a time unless the user stated a cpu
budget by hand, and the WA DNR flow had to. Nothing in the engine
knew how many cores the node had, or how many of them a slurm
allocation or a cgroup cpuset had actually granted the process.

A flow's tail is one task left with the node otherwise idle, and a
few tools scale across the node; `Resources.cpus` had no way to
say "whatever the budget is" without pinning a number that is
wrong on the next machine.

## Decision

- **The default budget is the node's usable cpus less two.**
  `proc.node_cpus()` is the smallest of `os.cpu_count()`, the
  scheduler's affinity mask, the cgroup cpuset (v2's
  `cpuset.cpus.effective` under the cgroup `/proc/self/cgroup`
  names, else v1's `cpuset.cpus`), and `SLURM_CPUS_ON_NODE` when
  set; `proc.local_budget()` is that less `DRIVER_CPUS` (2), never
  under 1. The two spare cores are the driver's: its planning and
  recording, and the copy loops that hash outputs as they are
  written (ADR 0019). `gb run` prints the budget once, and where it
  came from, before running; `--jobs N` overrides it and is printed
  as such. `LocalExecutor` and the cli's `DispatchExecutor` take
  the same default when built without `jobs`. The srun executor
  keeps ADR 0012's default, the allocation's cpus.
- **`Resources(cpus=0)` (`ALL_CPUS`) takes all of the budget.** The
  pool admits such a task only when nothing else is running, and
  admits nothing beside it while it runs: it is weighed as the
  budget's full width, so the existing rule (a task wider than the
  budget runs alone) does the work. At admission the engine hands
  the executor the budget, which becomes the task's
  `OMP_NUM_THREADS`; under the serial path the budget is one. Under
  srun the step asks `-c<budget>` and is told `--cpus <budget>`;
  under sbatch the job asks for an exclusive node
  (`--exclusive`, no `--cpus-per-task`) and its worker sets the
  thread count from the node it finds itself on (`node_cpus()`).
  `Resources` stays out of the task key, as before.

*Amended 2026-10-20 19:35 MDT: `LocalExecutor`, named above and in the Related
line, was removed on 2026-10-20 (`a4d9285`, the outside review of
2026-10-15, N8), since nothing in the package ran it; the cli's
`DispatchExecutor` is the local pool and keeps the default this
decision gives it.*

*Amended 2026-12-05 21:52 MST: `DispatchExecutor` moved from the cli into the
engine on 2026-12-05 (issue #241, `6f1ab37a`); it is the public
`gabbro.flow.DispatchExecutor` and the default executor of `f.run()`,
which builds it with one cpu unless `jobs=` says more, as `f.run()`
with no executor always ran; `gb run` keeps this decision's default.*

## Consequences

- A flow that states no `--jobs` runs its wavefront on the node it
  is on, two cores short; a laptop with four cores runs two cpus'
  worth, a 24-core node twenty-two. Inside a slurm allocation of
  eight cpus on that node the local pool sees eight less two, so a
  local run inside `salloc` no longer oversubscribes the
  allocation.
- `cpus=0` is for a tool that scales across the node, and for the
  tail of a run; a single-threaded tool under it idles the node
  just as it would under `cpus=24`, and a task declares what its
  tool uses (ADR 0018). The WA DNR flow declares it nowhere yet:
  the correlator's host side, `pickdisp`, and `raytomo` are single
  threads as they stand.
- A test can bound the probe without a cgroup or an allocation:
  `node_cpus(env=, cgroup=, procfile=, cores=)` takes every input
  by argument, and the resources suite drives each bound.

## Amendment, 2026-09-26 11:14 MDT: `salloc <cmd>` is bounded by the first node's count

`salloc <cmd>` runs the command on the submit host inside the
allocation without `SLURM_CPUS_ON_NODE`, so the local budget there
fell back to the host's cores and ignored the allocation; inside a
step or a batch job the variable is set and the bound held (the
tutorial writers' rough edge 5, `docs/phase-8-progress.md`). When
`SLURM_CPUS_ON_NODE` is absent and `SLURM_JOB_ID` is set, the
allocation now bounds the count through `SLURM_JOB_CPUS_PER_NODE`,
the first node's count (`4`, `4(x2)`, `8,4(x2)` read as 4, 4 and 8),
which is what the allocation granted a node, so a driver run under
`salloc` keeps to what it was given.
`SLURM_CPUS_ON_NODE` still wins when present, and outside a job the
per-node list is ignored.
