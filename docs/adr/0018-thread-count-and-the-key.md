# ADR 0018: The thread count comes from Resources.cpus and leaves the task key

**Status:** accepted
**Date:** 2026-09-18 (proposed), 2026-09-25 12:39 MDT (accepted)
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.4 and sect. 6.5, ADR 0013 (`GB_DATAPATH`
out of the key), `docs/design/gpu-device-story.md`
(`CUDA_VISIBLE_DEVICES` out of the key), `tests/flow/spec.py`
scenarios 15 and 16, `tests/tools/test_reference.py` (`test_threads`)

## Context

PLAN sect. 6.4 named `OMP_NUM_THREADS` as the example of the key's
environment allowlist, and the cli's default allowlist carried it
from the engine's first commit. A run made with a different thread
count therefore replanned every task, and `gb why` answered "env
changed" for outputs whose bytes could not have moved.

Nothing set the variable for a task. A flow declared
`Resources(cpus=8)` and the local pool admitted against that
budget, but the tools ran with whatever `OMP_NUM_THREADS` the shell
had, usually nothing, so a 24-core node ran three single-threaded
tasks at a time for three hours on the WA DNR chain
(`docs/design/wa-dnr-reproduction.md`).

The threaded tools (psd, then bandpass, detrend, scale, fft1, and
winselect) each process a block of traces in parallel and write the
block in order, one plan and one scratch set per thread, and each
is held to the same bytes at any thread count by the reference
suite. The engine already exports the pool's gpu lease as
`CUDA_VISIBLE_DEVICES` and keeps it out of the key, and `Resources`
never enter the key: they change where a task runs, not its bytes.

## Decision

- **The engine sets the thread count.** Every subprocess a task
  runs (a plain task, and every stage of a pipeline) gets
  `OMP_NUM_THREADS` equal to the task's `Resources.cpus`, over
  whatever the shell had: locally, in an sbatch worker, and in an
  srun step, since all three run the task through `ProcExecutor`.
  `--cpus-per-task` and `srun -c` already ask slurm for the same
  number, so the cores a task is given are the cores its tools use.
  An in-process python action is not touched; it runs on the
  driver's thread and manages its own parallelism.
- **`OMP_NUM_THREADS` leaves the default allowlist.** It moves
  work, it cannot change bytes: that is a tested contract of every
  threaded tool (`test_threads` runs each at one and three threads
  and compares the packed outputs byte for byte), the same
  exclusion as `CUDA_VISIBLE_DEVICES` and `GB_DATAPATH`. With the
  count derived from `Resources.cpus`, keeping it in the key would
  have made `cpus=` a key input by the back door, against the rule
  that resources never are. The default allowlist is now empty.
- **The mechanism stays.** A flow file may still append to
  `f.allowlist` inside `build()`, and the spec's scenario 15 keeps
  testing it with a neutral name (`GB_SITE_SWITCH`). A flow that
  runs a tool whose output legitimately depends on the thread count
  (none shipped) appends `OMP_NUM_THREADS` itself.
- **A tool that is not the same bytes at every thread count is a
  bug in the tool**, caught by `test_threads`; a new threaded tool
  joins that test before it merges.

*Changed 2026-12-13 22:11 MST (issue #435, ruled by the maintainer
2026-12-13): every process a task runs also gets
`OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `VECLIB_MAXIMUM_THREADS`
set to 1, over whatever the shell had, so numpy's BLAS in a python
tool runs on one thread at any `cpus`. At another count a BLAS can
round a dense factorization differently in the last bits
(`gbrayleigh solver=fe kernelout=` wrote other float64 kernels at 1,
3 and 14 OpenBLAS threads); held to one, it writes the same bytes at
any `cpus` with an OpenBLAS built on pthreads, MKL or Accelerate. A
python tool's cores are those of its own pool, sized from
`OMP_NUM_THREADS`, where it has one. The exception is an OpenBLAS
built on OpenMP, which reads
`OMP_NUM_THREADS` alone and so takes the task's count: there a change
of `cpus` can move the last bits of a python tool's dense algebra,
the library's rounding and not a bug in the tool, and it still
replans nothing.*

*Changed 2026-12-13 23:28 MST (issue #435, decided on the maintainer's
rules 2026-12-13): the exception above is closed. A python-backed
tool's process (`graph.PYTHON_SEAM`, started by `proc.seam_start`) gets
`OMP_NUM_THREADS=1` as well, so an OpenBLAS built on OpenMP runs on
one thread there too, and every process a task runs gets the task's
cpus as `GB_CPUS`, a variable of the engine's own. The python tools
that size a pool of worker processes (`gbraytomo`, `gbjointvs`) read
`GB_CPUS` first, then `OMP_NUM_THREADS`, so they keep their speed;
C tools and programs a flow registers keep `OMP_NUM_THREADS` equal to
the cpus. No library is added for this (threadpoolctl would have held
the BLAS from inside the process). Neither variable enters the key.*

## Consequences

- A change of `cpus=` in a flow, or of `--jobs`, never replans.
- A cache built while the shell had `OMP_NUM_THREADS` set replans
  once after this change (the env part of every key drops the
  variable) and `gb why` says "env changed"; a cache built without
  it set is untouched, since its env part was already empty.
- The `env` field of a provenance sidecar (`gabbro.prov/1`) is
  empty unless the flow allowlisted something.
- A task's `cpus` is now a statement about the tool as well as the
  scheduler: a single-threaded tool under `cpus=8` wastes seven
  cores of the budget, and a threaded one under `cpus=1` runs on
  one thread. Flows declare what the tool uses (the WA DNR example
  does, per task).
