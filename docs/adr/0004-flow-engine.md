# ADR 0004: Flow engine architecture

**Status:** superseded by ADR 0008 (2026-08-25)
**Date:** 2026-07-10
**Updated:** 2026-12-05 21:52 MST
**Deciders:** aaronjgirard
**Related:** ADR 0001 (project name), ADR 0002 (package naming)

> **Superseded.** ADR 0008 keeps this decision, build the bespoke DAG
> core and wrap Parsl, and replaces its reasoning outright. All three
> arguments below were later measured and none held: doit already does
> tiered hashing, doit already reports structured reasons, and Parsl
> runs underneath doit's runner in 91 lines. The 2 to 3 kLOC estimate
> was too large by roughly an order of magnitude; the core is 171 lines
> of code. This document is kept unedited because the record should
> show what was believed and why it was wrong. Read ADR 0008 for the
> reasoning that is actually load-bearing.
>
> *Amended 2026-10-20 19:35 MDT: `LocalExecutor`, listed below, was removed on
> 2026-10-20 (`a4d9285`, the outside review of 2026-10-15, N8); the
> cli's `DispatchExecutor` is the local pool. The body is left as it
> was.*
>
> *Amended 2026-12-05 21:52 MST: `DispatchExecutor` moved from the cli into
> the engine on 2026-12-05 (issue #241, `6f1ab37a`); it is the public
> `gabbro.flow.DispatchExecutor` and the default executor of `f.run()`,
> and `gabbro.flow.cli` still names it.*

## Context

`PLAN.md` sect. 6 makes the flow engine the "heart of the project
and the part most likely to be gotten wrong". Phase 0 owes a written
decision on whether to build a bespoke engine or adopt an existing
tool (Snakemake, doit, Parsl, redun, etc.).

## Decision

**Build the bespoke DAG core. Wrap Parsl for HPC execution.**

The core (target 2 to 3 kLOC per `PLAN.md` sect. 10) owns:

- The DAG data model.
- Task-key computation and the tiered content-hash cache.
- `gb plan`, `gb why`, `gb run`, `gb status`, `gb clean`.
- The `Executor` protocol.

Pluggable executors implement:

- `LocalExecutor` (in-process pool).
- `SlurmSubmitExecutor` (submit-and-exit).
- `SrunExecutor` (in-allocation).
- `SlurmArrayExecutor` (`f.map()` fan-out).
- `ParslExecutor` (Flux, PBS, LSF, Cobalt, multi-site).

## Why

Detailed comparison and measured spike results are in
`docs/design/flow-engine-tradeoff.md`. Summary:

- **The differentiators are rebuild avoidance and explainability.**
  These are what fail to trigger the "silently stale output" bug
  that would destroy the project's trust. Neither Snakemake nor
  Parsl handles them the way this domain needs.
- **A 330-line spike** demonstrates the core mechanism, plans a
  50-node reference flow in 1 ms warm, and passes 7 rebuild
  scenarios including the load-bearing no-false-negative check.
- **Cluster execution is a commodity.** Delegating to Parsl for
  HPC saves ourselves from reimplementing SLURM/Flux drivers.

## Consequences

- We accept ownership of about 2 to 3 kLOC of scheduling and
  caching logic, plus its tests.
- Phase 3 exit criterion (`PLAN.md` sect. 8) drives the
  build-out: 20 perturbation scenarios all detected correctly,
  50-node flow plans in < 100 ms, 5000-node synthetic in < 2 s,
  provenance JSON emitted per target.
- If the LOC ceiling or a Phase 3 slip triggers a rescope, the
  fallback is Snakemake with a Snakefile emitter driven from
  `tool.toml`, accepting weaker rebuild avoidance.

## References

- `docs/design/flow-engine-tradeoff.md` for the full analysis and
  measured numbers.
- `spikes/flow_bespoke/` for the throwaway spike used to produce
  those numbers.
- `PLAN.md` sect. 6, sect. 6.4, sect. 6.5, sect. 8, sect. 10.
