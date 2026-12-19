# ADR 0081: A task runs on another host by ssh, inside the engine, and the host is lineage, not identity

**Status:** proposed
**Date:** 2026-12-18 22:34 MST (proposed as 0078), 2026-12-19 08:34 MST (renumbered 0081, since 0078 to 0080 are taken by other pull requests)
**Deciders:** aaronjgirard
**Related:** issue #550 and the maintainer's ruling on it of
2026-12-18 22:05 MST (in the engine, not in a recipe for python
actions), ADR 0011 (the sbatch executor), ADR 0012 (srun and the
reporting verbs), ADR 0019 (hash while writing), ADR 0020 (the local
budget), `docs/specs/gabbro-prov-1.md`,
`docs/guide/resources-and-executors.md`

Updated 2026-12-19 08:34 MST

## Context

`gb run` ran a task in the local pool, as an srun step of an
allocation, or as an sbatch job. A flow whose heavy step needs a GPU
on a workstation without SLURM (a CUDA wave-equation code) had no
executor for it. The way round was a python action that copied its
inputs to the workstation with rsync, ran there over ssh, and copied
the output back. It works and needs no gabbro on the workstation, but
the engine saw a local task: the sidecar named the driver's machine,
not the workstation, its python or its card, and `gb status` and `gb
cancel` knew nothing of the process on the other machine. Issue #550
asked whether this belongs in the engine or in a recipe for actions;
the maintainer ruled the engine.

## Decision

1. `Resources` gains `host`, the name of a machine the task runs on.
   A flow registers how to reach it with `f.host(Host(name, ssh,
   workdir, python, path, jobs))`; a name never registered is taken
   as an ssh destination with the defaults. Like every field of
   `Resources`, `host` moves the work and not the bytes, so it is not
   part of the task key.
2. The local pool's dispatcher and the srun driver run such a task
   from the driver (`gabbro.flow.remote`): a directory of its own on
   the host under `Host.workdir`, the inputs sent there by rsync at
   the paths the task names them by (outside the flow's directory
   under `ext/`, the task told its new spelling), the task run there,
   every file it wrote brought back by rsync into the workdir and
   moved into place, and the directory removed. A failure keeps the
   directory and names it.
3. On the host a runner of the standard library alone
   (`remote_runner.py`, copied with the task) starts the task in a
   session of its own. It says its pid first, which
   `.gabbro/remote.json` keeps while the task runs, so `gb status`
   reads the task as running there and `gb cancel` sends that pid
   SIGTERM, which stops the task's process group. The runner also
   stops the task when its stdin closes: an interrupt of `gb run`, a
   driver that dies, a dropped connection.
4. A python action is sent pickled, so it is imported on the host by
   its name, with the source of the flow's own modules (every module
   loaded that is not the environment) beside it. The host needs
   python3 and the packages the action imports, and no gabbro unless
   the action's module imports it. A tool's task runs each tool by its
   name on the host's `PATH` (with `Host.path` in front); a host
   without the tool refuses naming it.
5. The host is lineage. The sidecar's `host` is the host's own name,
   and a new key `remote` keeps the ssh destination, the python, the
   versions of the packages the action imported or each tool's
   `--describe` there, and the cards `nvidia-smi` names. A tool the
   host runs that is not this machine's build is said beside the
   task's stderr. `gabbro.prov/1` grows by the key.
6. A task on a host takes no cpus or cards of the local budget; the
   pool admits it against `Host.jobs` of its host. The sbatch
   executor refuses a flow that would submit one, before submitting
   anything. A task on a host writes its output packed (`pack=False`
   is refused at plan time).
7. Transport is the ssh and rsync on `PATH`, ssh in batch mode; no
   dependency is added.

## Consequences

- A flow runs its GPU step on a workstation and every other step
  here, and the same flow without `host=` runs everything here or on
  a cluster, with the same keys: nothing replans when the setting
  comes or goes.
- The key covers the code and the inputs, which are this machine's
  and are what ran. It does not cover the host's packages or its
  tools' builds, which differ from this machine's; the sidecar names
  them, and a different tool build is said at the run. Keying them
  would make a result depend on where it ran, which `Resources`
  never does.
- Inputs cross the network for each task, and nothing is kept on the
  host between tasks.
- A file a task on a host writes by an absolute path that is neither
  its output nor a file of the flow's stays on the host.
- The tests run without a second machine: a stand-in for ssh on
  `PATH` runs the far half here, with the real rsync
  (`tests/flow/test_remote.py`, `make flowremote`).

## Alternatives considered

- **A recipe for python actions, as before.** Works, but the engine
  records the driver's machine, and status and cancel cannot see the
  remote process; ruled out by the maintainer.
- **An `ssh` executor chosen by `gb run --executor ssh`.** One
  executor for the whole run sends every task to the host; the case
  is one step of a flow on another machine and the rest here, which
  is a property of the task, as `gpus` is.
- **gabbro on the host running `gb run` for one task, as an sbatch
  job's worker does.** Needs gabbro and the flow's whole environment
  on the host, which a GPU workstation set up for one code need not
  have.
- **Keying the host or its software.** Would rerun every result that
  moves between machines, and would make `Resources` change bytes.
