# ADR 0028: The SLURM ci test runs on a one-node slurm-wlm cluster, not a containerized one

**Status:** accepted
**Date:** 2026-09-01 (ruled), 2026-09-03 (accepted at the phase 4 gate)
**Deciders:** aaronjgirard
**Related:** `PLAN.md` sect. 7.3 and sect. 8 (phase 4 exit),
`docs/phase-4-review.md` sect. 1, 3.6, 5 item 6 and 8 item 6,
ADR 0011, ADR 0012

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-4-review.md` sect. 3.6
("The ci test, and the docker-free ruling") and sect. 8 item 6.

## Context

The phase 4 exit requires that "The containerized-Slurm CI test
passes", and `PLAN.md` sect. 7.3 names `slurm-docker-cluster` for it,
on the principle "Untested cluster code is broken cluster code."

## Decision

Ruled docker-free by the maintainer on 2026-09-01: the ci `slurm`
job installs `slurm-wlm` from apt, generates `slurm.conf` from
`slurmd -C`, becomes a one-node cluster, and runs
`tests/flow/test_slurm_real.py`, the same script a real site runs
with its own partition, account, and a node-visible workdir. The
phase 4 gate recorded the substitution and accepted it on 2026-09-03.

The source records the substitution and how it was made to work. It
does not record why docker was set aside, so the reasoning on record
is thin.

## Consequences

- The script ci runs is the script run against Wendian's queue (20
  checks, both executor shapes).
- The ci cluster keeps no accounting (`accounting_storage/none`), so
  paths that need `sacct` run there only in their absent form; ADR
  0012's reporting verbs degrade to what `squeue` knows, and the stub
  suite drives the other combinations.
- The job depends on the runner's distribution package: the debian
  package runs `slurmctld` as user `slurm`, and the generated
  configuration has to say so (`909d9ad`, `13157cd`).
