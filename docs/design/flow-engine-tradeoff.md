# Flow engine tradeoff

**Status:** stub. Requires a spike before Phase 3 begins.

Phase 0 owes this document a written comparison of candidate flow
engines, benchmarked on a realistic 50-node seismic flow with real
data volumes. Recommendation and decision to be recorded here.

## Target workload

A typical flow is **about 50 DAG nodes** over datasets in the **tens
to low hundreds of GB**. A single node may fan out via `f.map()` over
a few thousand shot gathers. This is the design point.

Synthetic 5,000-node graphs appear in the test suite only as headroom
checks (they are free to generate and they catch accidental O(n^2)
planning). Nobody has a real 10^6-node flow. Do not build for one.

## Candidates

| Candidate  | License     | Notes                                                                 |
|------------|-------------|-----------------------------------------------------------------------|
| bespoke    | (ours)      | full control, roughly 2 to 3 kLOC, we own the bugs                    |
| doit       | MIT         | Python-native, small, task-based, weak cluster story                  |
| Snakemake  | MIT         | mature, SLURM executors, but rule/wildcard DSL is not Python-native   |
| Parsl      | Apache-2.0  | excellent HPC executors, Python-native, weak rebuild avoidance        |
| Dask       | BSD-3       | great for arrays, wrong shape for file-level task graphs              |
| redun      | Apache-2.0  | good content-addressing model, small community                        |
| Luigi      | Apache-2.0  | dated                                                                 |
| Ninja      | Apache-2.0  | interesting as a fast backend, not as a frontend                      |

## Provisional recommendation

A bespoke DAG core (roughly 2 to 3 kLOC) implementing the graph, the
cache, and the `gb why` explanation, with pluggable executors. One
executor wraps Parsl for HPC. One wraps a local process pool.

Rationale: rebuild avoidance and provenance are the differentiators
and must be ours. Scheduling is a commodity and can be borrowed.

The spike may overturn this. See `PLAN.md` sect. 6.

## Spike deliverables

Before Phase 3 begins:

1. A 50-node reference flow (real data, realistic tools) implemented
   in each of the top two candidates.
2. Wall-clock plan time and rebuild-detection correctness against 20
   perturbation scenarios (param change, input touch, input content
   change, tool rebuild, env change, output deleted, output corrupted,
   plus a few nasty ones).
3. A short section here recording the results and the decision.

## References

- `PLAN.md` sect. 6 (the flow engine)
- `PLAN.md` sect. 6.4 (rebuild avoidance, the actual hard problem)
