# Flow engine tradeoff

**Status:** the decision below stands; its reasoning does not. See the
2026-08-25 addendum at the foot of this document, which measures the
alternative that the analysis above only asserted about, and see
**ADR 0008**, which supersedes ADR 0004 and states the reasoning that
actually holds. The body of this document is left as written, because
the addendum is a correction of it and correcting it in place would
hide what was believed.

## Target workload

- **50-node DAGs** over datasets in the tens to low hundreds of GB.
- A single node may fan out (`f.map()`) over a few thousand shot
  gathers.
- Synthetic 5,000-node graphs exist only as headroom checks; nobody
  has a real 10^6-node flow.

## Candidates

| Candidate       | License     | Verdict                                                              |
|-----------------|-------------|----------------------------------------------------------------------|
| **bespoke**     | ours (TBD)  | 2 to 3 kLOC target, full control of rebuild logic and `gb why`       |
| **Snakemake**   | MIT         | mature, has SLURM executors, rule/wildcard DSL is not Python-native  |
| **Parsl**       | Apache-2.0  | excellent HPC executors, Python-native, weak rebuild-avoidance       |
| **doit**        | MIT         | small, Python-native, weak cluster story                             |
| **redun**       | Apache-2.0  | content-addressing built in, small community                         |
| **Dask**        | BSD-3       | great for arrays, wrong shape for file-level task graphs             |
| **Luigi**       | Apache-2.0  | dated                                                                |
| **Ninja**       | Apache-2.0  | interesting as a backend, not as a frontend                          |

## Evaluation criteria

Weighted by what actually matters for this project:

1. **Zero false-negative rebuilds.** Silently stale output is the one
   defect that destroys the project's reason to exist (`PLAN.md`
   sect. 10, risk register). Non-negotiable.
2. **Explainability.** `gb why <target>` must say what changed and
   why the target will rebuild. `PLAN.md` sect. 6.4.
3. **Cluster execution as a first-class concept**, not shell-scripted.
   SLURM specifically: submit-and-exit, srun-in-allocation, job arrays,
   requeue policy.
4. **Rebuild avoidance at seismic scale.** Hashing 100 GB inputs on
   every `gb run` is unusable. Tiered `stat` fingerprint plus lazy
   content hash is essential.
5. **Python-native DSL.** Importable, testable, typeable. No
   magic-globals `SConstruct` shape.
6. **Small enough to own the bugs.** If we adopt an external engine,
   its bugs become ours to work around, forever.

## The bespoke spike (2026-07-10)

`spikes/flow_bespoke/` contains a throwaway ~330-line implementation
of the core mechanism. It has:

- `engine.py` (207 lines): `Task`, `Flow`, `Cache` (SQLite),
  `task_key`, `plan()`, `run()`, `why()`. Content hashing is
  tiered (stat fingerprint plus BLAKE2b-128 lazy hash) per
  `PLAN.md` sect. 6.4.
- `reference_flow.py`: builds a 50-node flow shaped like real shot
  processing (10 shots x 5 stages: dd, window, bandpass, nmo,
  stack). Also builds synthetic linear chains for scale testing.
- `bench.py`: measures plan time and runs 7 perturbation scenarios.

### Measured numbers

    == 50-node reference flow ==
      plan time (cold cache, 3 iters, median):   0.17 ms
      plan time (warm cache, 5 iters, median):   1.01 ms
      up-to-date after warm run: 50/50

    == headroom: synthetic linear chains ==
      n=  500  plan (cold, median of 3):     0.17 ms  (0.3 us/node)
      n= 5000  plan (cold, median of 3):     2.04 ms  (0.4 us/node)

Both comfortably beat the `PLAN.md` sect. 8 Phase 3 exit criterion
(50 nodes in < 100 ms; 5000 nodes in < 2 s). The warm-cache 1 ms
number is the load-bearing one; that includes topo sort, key
computation for every task, sidecar hash verification, and SQLite
lookup per node.

### Rebuild-detection scenarios

    [OK] param change on window_00 flagged
    [OK] mtime touch alone does not force rebuild
    [OK] content change of shot_04 rebuilds all 5 stages
    [OK] delete nmo_07 -> {nmo_07, stack_07} rebuild
    [OK] corrupt bandpass_02 -> {bandpass_02, nmo_02, stack_02}
    [OK] no change -> zero rebuilds (no false-negative)
    [OK] why(stack_01.rsf) returns an explanation string

All seven pass, including the critical no-false-negative check.
Downstream propagation is conservative: when an upstream task is
flagged for rebuild, its transitive descendants are flagged too
without needing to compute keys against not-yet-existing files.

### What the spike does not cover (yet)

- SLURM executor (submit-and-exit, srun-in-allocation, arrays).
- Provenance JSON emit (`out.rsf.prov.json` per PLAN sect. 6.7).
- `gb plan --dot` and `--json` outputs.
- The full 20 perturbation scenarios listed in `PLAN.md` sect. 8
  Phase 3 exit (env-subset changes, tool-binary change, etc.).
- Optional content-addressed store (`--cas`) per PLAN sect. 6.4.

None of these change the tradeoff conclusion. They are Phase 3 work.

## Comparison against Snakemake

Snakemake's strengths are real: production-grade SLURM executor
including cluster autoconfig, active community, well-tested job
arrays, and a mature test suite. It would legitimately save
implementation effort on the executor side.

But:

- The **Snakefile DSL is not Python** in any meaningful sense.
  Rules use string-templated wildcards and shell fragments; the
  file is executed but not naturally importable. `PLAN.md` sect.
  2.2 makes Python-native DSL a hard design goal.
- **Rebuild avoidance is timestamp-based** by default. Snakemake
  supports checksum-based rebuild avoidance but it is opt-in and
  not the recommended path. Silently-stale output is exactly the
  failure mode `PLAN.md` sect. 10 marks fatal.
- **`gb why`-equivalent explainability is absent.** Snakemake will
  tell you *what* it plans to run; it does not narrate *why* in
  terms of upstream input hashes changing.
- **Pipe-heavy flows are awkward.** A `pipeline=[...]` in our DSL
  compiles to one shell pipeline (`gbdd | gbwindow | gbsmooth`)
  and is one DAG node. In Snakemake this is a per-rule shell
  string; the intermediate materialization or non-materialization
  is opaque to the rebuild engine.

Estimated cost to adopt Snakemake and cover the gaps: build a
Snakefile emitter from our schema, wrap rebuild avoidance in an
external checksum store, and stack a `gb why` translator on top
of Snakemake's log output. That is not less work than the
bespoke core; it is more work, and the result is Snakemake with
our shims lashed onto it.

## Comparison against Parsl

Parsl's strengths: excellent HPC executors (SLURM, Flux, PBS,
LSF, Cobalt), Python-native `@python_app`/`@bash_app` decorators,
Apache-2.0.

But:

- **Rebuild avoidance is weak.** Parsl has a `checkpointing` module
  but it is task-completion-based, not content-hash-based. Same
  false-negative risk.
- **Provenance is per-run, not per-task-key.** Parsl records job
  metadata; it does not compute a task key that could match across
  runs or across users of a shared cache.

Parsl is the right tool for the *executor* layer. That is why the
bespoke plan wraps it as one of several executor plugins (PLAN
sect. 6.5). It is the wrong tool as the frontend.

## Decision

**Build the bespoke DAG core, wrap Parsl for HPC.**

This preserves the two capabilities that differentiate the project
(content-addressed rebuild avoidance and `gb why`) as ours, and
borrows the cluster-execution machinery that is a commodity.

> **Correction (2026-08-25).** The decision holds; this justification
> does not. Content-addressed rebuild avoidance is not a
> differentiator, because doit does the same tiering, and `gb why` has
> a starting point in doit's structured reasons. See the addendum and
> ADR 0008.

### Rescope triggers

Reasons to reopen this decision:

- The bespoke core grows past 3 kLOC. That is the ceiling in
  `PLAN.md` sect. 10 risk register.
- The Phase 3 exit criterion (`PLAN.md` sect. 8) slips twice. In
  that case, adopt Snakemake and accept its rebuild-avoidance
  limitations, or invest heavily in a Snakemake-compatible
  content-addressed store.
- Community bandwidth for the flow engine drops below the level
  needed to maintain 2 to 3 kLOC of custom code plus tests.

> **Superseded by ADR 0008.** The ceiling is now 1 kLOC, since the core
> measures 171 lines rather than thousands, and the fallback is doit
> rather than Snakemake, since the migration path is mapped in
> `spikes/flow_doit/`.

## Addendum: the doit spike (2026-08-25)

The comparison above measured one candidate and reasoned about seven.
`PLAN.md` sect. 6.2 asked for a spike of the **top two**. This addendum
supplies the missing half, against `doit`, which the table above
dismissed in six words. `spikes/flow_doit/` holds the code: the same
50-node reference flow, the same seven perturbation scenarios, the same
measurements.

### What the original analysis got wrong

**Tiered hashing is not a differentiator.** The claim above is that
hashing large inputs on every run is what makes an existing engine
unusable. doit's default checker is `(timestamp, size, md5)`: if the
timestamp matches it does not hash at all, if the size differs it
skips the hash, and it only computes a digest for the same-size,
different-timestamp case. That is the same three-tier shape as
`PLAN.md` sect. 6.4, arrived at independently. The criticism is
accurate about SCons and was carried over to doit without checking.

**doit already reports structured reasons.** `get_status(...,
get_log=True)` returns e.g.
`{'missing_target': ['/.../stack_01.rsf']}`. That is a usable
foundation for `gb why`, not the blank slate assumed above.

**"Weak cluster story" is not disqualifying on its own,** because ADR
0004 already delegates cluster execution to Parsl. A component that was
never going to schedule SLURM jobs cannot be rejected for scheduling
SLURM jobs badly. The real question is whether Parsl can be driven from
underneath doit's runner, which this spike did not resolve.

### Measured, doit vs bespoke

| | doit | bespoke |
|---|---|---|
| 50-node plan, cold | 0.47 ms | 0.20 ms |
| 50-node plan, warm | **0.66 ms** | 1.02 ms |
| 5000-node plan | 49.0 ms | 1.6 ms |
| per node at 5000 | 9.8 us | 0.3 us |

Both clear the Phase 3 exit criterion (50 nodes < 100 ms, 5000 < 2 s)
by a wide margin. At the stated design point of 50 nodes doit is
**faster warm than the bespoke spike**. The 30x per-node gap at 5000
nodes is real and irrelevant: nobody has that flow, and 49 ms is not a
number anyone notices.

### The seven scenarios

Five pass unmodified. Two need comment.

| scenario | doit | note |
|---|---|---|
| param change flagged | pass | via `config_changed` |
| mtime touch does not rebuild | pass | the tiering works |
| upstream content change | **plan-time only** | see below |
| output deleted | pass | |
| output corrupted | **fails by default** | see below |
| no change, zero rebuilds | pass | |
| explanation available | pass | structured reasons |

**Upstream content change** reports only the first stage at plan time,
not all five. This is a difference in *when the answer is known*, not
in what the run does: doit's `get_status` is a point-in-time query and
its runner re-evaluates as it goes. Verified by running it
(`corruption_test.py`): after a full run all five stages had been
regenerated. The bespoke engine propagates at plan time, which is
better for `gb plan`, and is roughly twenty lines of graph walking on
top of doit.

**Output corruption is a real false negative.** doit tracks whether a
target exists, not what it contains. Corrupting an intermediate and
running again leaves the corrupted bytes in place *and* rebuilds the
downstream task from them. That is exactly the failure mode
`PLAN.md` sect. 10 marks fatal.

It is also fixable. A `uptodate` checker that hashes a task's own
targets and compares against the values saved by its last successful
run closes it completely (`target_verify.py`): the corrupted file is
restored, the downstream becomes consistent with it, and a clean rerun
still rebuilds nothing. The fix is about fifteen lines.

### Parsl underneath doit: settled, and the answer is yes

This was the largest unknown and the strongest remaining argument for
owning the core. `spikes/flow_doit/executor_runner.py` resolves it.

doit's dispatcher is a generator with a small protocol:
`node = generator.send(processed_node)`, yielding either a node to run
or the string `"hold on"` meaning nothing is runnable until something
in flight finishes. Nothing in that protocol requires execution to be
local or synchronous. A runner may hold many nodes in flight and feed
completed ones back one at a time.

`ExecutorRunner` is that runner, in **91 lines of code**, written
against the stdlib `submit(fn, *args) -> future` protocol so that a
thread pool, a Parsl `DataFlowKernel`, or a batch-system wrapper all
drop into the same slot. doit keeps the DAG, the up-to-date decisions,
and the result recording; only the transport changes.

Measured with real Parsl (2026.08.10) over the 50-node reference flow:

| | threads | Parsl |
|---|---|---|
| outputs correct | yes | yes |
| tasks run, first pass | 50 | 50 |
| tasks run, second pass | 0 | 0 |
| peak tasks in flight | 8 | 8 |

The second pass running nothing is the load-bearing one: doit's caching
still holds when doit is not the thing doing the executing.

Concurrency was then verified with work that takes measurable time,
since mock tools finishing in microseconds can make a sequential runner
look concurrent (`overlap_test.py`, 8 tasks each sleeping 100 ms):

| | wall time |
|---|---|
| 8 independent, 1 worker | 851 ms |
| 8 independent, 4 workers | **215 ms** |
| 8 strictly chained, 4 workers | **852 ms** |

Independent work overlaps roughly fourfold. Chained work does not
overlap at all, and the mock tool raises if its input is absent, so
dependency order is respected rather than merely appearing to be.

**Caveats.** The actions ran in-process (thread pool, Parsl local
threads). A real batch executor has to ship the work to another host,
which means the action must be serializable. Our tools are subprocesses
(`gbwindow n1=400 < a.rsf > b.rsf`), so what gets shipped is an argv,
which is easier than shipping a Python closure, but that was not
tested. No real SLURM was involved; `PLAN.md` sect. 7.3 puts a
containerized SLURM test in CI, and that remains Phase 4 work either
way. Parsl's own dependency tracking and data staging are bypassed by
design: it is used purely as a submission endpoint, because doit owns
the graph.

### Task-key semantics

Ours specifies resolved defaults and an environment allowlist so a
shared cache can hit across users. doit's `config_changed` hashes
whatever dict it is handed, so those semantics are ours to impose under
either choice. A cross-user shared cache was not tested.

### Where that leaves the sizes

| | code lines |
|---|---|
| bespoke core (`engine.py`) | 171 |
| doit executor runner | 91 |
| doit target-verifying checker | ~15 |
| doit task construction from our DSL | ~40 |

So roughly **150 lines of glue against doit** versus **171 lines of
bespoke core**, both before executors beyond the local one, provenance
emit, and the flow CLI, which cost the same under either choice.

That is close to a wash, which is the opposite of what the original
analysis implied. It also sharpens the question: after supplying a
runner, a target checker, plan-time transitive visibility, and a `why`
translation layer, what remains that doit is contributing? Mainly its
dispatcher generator and its dependency database, which are the two
pieces the bespoke spike already implements in its 171 lines.

### Revised cost estimate

The bespoke core in `spikes/flow_bespoke/engine.py` is **194 lines**
and already covers the DAG, task keys, tiered hashing, the SQLite
cache, `plan`, `run`, and `why`. The 2 to 3 kLOC figure in ADR 0004 and
in `PLAN.md` sect. 10 looks inflated by an order of magnitude for the
core; most of that budget is executors and provenance, which are needed
under either choice.

So the honest framing is not "200 lines of glue versus 3000 lines of
engine". It is closer to "200 lines of glue plus a dependency and an
unresolved executor question" versus "400 to 900 lines and no
dependency". That is a much narrower decision than the original
analysis implied, and it should be made on the executor question rather
than on rebuild avoidance.

## References

- `PLAN.md` sect. 6 (the flow engine)
- `PLAN.md` sect. 6.4 (rebuild avoidance)
- `PLAN.md` sect. 6.5 (executors)
- `PLAN.md` sect. 8 Phase 3 exit criteria
- `spikes/flow_bespoke/` (the working spike used to produce the
  numbers above)
