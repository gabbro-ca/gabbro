# ADR 0037: A GPU tool runs locally through the pool, carries a mandatory cpu backend, and never falls back silently

**Status:** accepted
**Date:** 2026-09-13 (the directive), 2026-09-14 (the device story, specified and built)
**Deciders:** aaronjgirard (the directive); the device story implements it
**Related:** `docs/phase-7-handoff.md` sect. 1 (standing rulings)
and sect. 5, `docs/design/gpu-device-story.md`,
`docs/design/cuda-toolchain-pin.md`, `PLAN.md` sect. 6.5, ADR 0014,
ADR 0015, ADR 0018

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from the local-GPU standing ruling in
`docs/phase-7-handoff.md` sect. 1 and from
`docs/design/gpu-device-story.md`, the spec that implements it.

## Context

Phase 7 became GPU-first (ADR 0015). The engine's cluster path is
SLURM, and `Resources.gpus` already reached `sbatch` as `--gpus=`,
but the local pool admitted work against a cpu budget only. The
maintainer's own development card is a local 8 GB RTX 4000, and the
tree being ported carried cpu and gpu versions of one method as
683-line copy-paste twins.

## Decision

The maintainer's directive of 2026-09-13: "Local GPU execution is a
requirement, not an option", because the kernels are gpu-bound, not
scheduler-bound. A GPU tool runs on any machine with a card through
the local pool and never assumes SLURM; a tool that falls back to cpu
says so on stderr, once per run, with the reason, and "a silent
fallback is a bug". Macs run the cpu path, and Metal is never
promised.

The device story (`docs/design/gpu-device-story.md`, 2026-09-14)
implements it:

- A device-capable tool declares `[device] kinds = ["cpu", "cuda"]`
  in its `tool.toml`. `kinds` must contain `"cpu"`: the cpu backend is
  the reference the agreement gate holds the kernel to and the path
  every machine without a card runs, and codegen refuses a table
  without it. One tool, one shared numerical core, two backends that
  are dispatch and memory movement only.
- The generated `device=` parameter takes `auto` (the default),
  `cuda` (refuse before writing if unusable), or `cpu` (silent, since
  forcing the cpu path on purpose is not a fallback).
- The pool gains a gpu budget beside the cpu budget, probed or set by
  `gb run --gpus N`; a task runs when both fit, leases concrete device
  indices exported as `CUDA_VISIBLE_DEVICES`, and a task wider than
  the capacity is refused at plan time. `CUDA_VISIBLE_DEVICES` stays
  out of the task key: it moves work and cannot change bytes.
- The cpu/gpu agreement gate runs on any workstation with a card
  through the same make target; the cluster is not in the loop.

## Consequences

- Every GPU tool is a CPU tool with a fast path ("A GPU tool is a CPU
  tool with a fast path", phase 7 handoff sect. 5), and its agreement
  tolerance is stated in its own spec.
- `device=` is an ordinary parameter and is in the task key, so a cpu
  run and a gpu run of one task are the same task only if their
  outputs agree to the spec's tolerance.
- Metal, HIP and SYCL stay out until an ADR admits them; `kinds` is
  the extension point, and `cuda` is its only non-cpu value.
- The toolkit is pinned to the CUDA 12.x line so that V100 (`sm_70`)
  stays reachable (`docs/design/cuda-toolchain-pin.md`).
- ADR 0018 later applied the same key rule to `OMP_NUM_THREADS`,
  citing this exclusion of `CUDA_VISIBLE_DEVICES`.
