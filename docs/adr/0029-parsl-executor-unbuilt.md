# ADR 0029: `ParslExecutor` stays optional and unbuilt until a site needs a scheduler other than SLURM

**Status:** accepted
**Date:** 2026-09-03
**Deciders:** aaronjgirard
**Related:** ADR 0004, ADR 0008, `PLAN.md` sect. 6.2, 6.5 and
sect. 8 (phase 4), `docs/phase-4-review.md` sect. 5 item 2 and 8
item 2, `docs/design/dependency-policy.md` (Parsl)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-4-review.md` sect. 8
item 2.

## Context

ADR 0004 decided "build the bespoke DAG core, wrap Parsl for HPC
execution", and ADR 0008 kept that decision while replacing its
reasoning; the spike there ran Parsl underneath a runner in 91 lines.
`PLAN.md` sect. 8 lists `ParslExecutor` as optional in phase 4. By
the phase 4 gate the SLURM ladder (sbatch, arrays, srun) had been
built natively, and no site in reach ran Flux, PBS, LSF or Cobalt.

## Decision

"Accepted, not built. `ParslExecutor` was the optional adapter for
schedulers other than SLURM (Flux, PBS, LSF, Cobalt) through the
Parsl library. No site in reach runs one; it stays optional and
unbuilt until one does." (`docs/phase-4-review.md` sect. 8 item 2)

## Consequences

- The "wrap Parsl" half of ADR 0008's decision is not exercised.
  Every executor gabbro ships is its own (the local pool, sbatch,
  arrays, srun), and SLURM is the only cluster scheduler supported.
- Parsl stays on the dependency policy's approved list as an optional
  HPC executor, and no code depends on it.
- The trigger to build it is a named site that runs a non-SLURM
  scheduler.
