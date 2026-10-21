# Phase 4 handoff

Updated 2026-10-20 22:13 MDT

The prompt for whoever runs phase 4, human or agent: paste or read
this first. Written 2026-08-31 at the close of phase 3
(`docs/phase-3-review.md` sect. 8 is that gate's record), ci green
on both platforms at `99ff972`, sanitizers included. Read `PLAN.md` sect. 6 and sect. 8, then `CLEANROOM.md`,
then the review's sect. 8, before touching anything; the rulings
there are binding on the phase 4 work and several encode design
decisions that are easy to get subtly wrong (sect. 4 below).

## 1. Where things stand

The flow engine v1 is shipped and gated: the DAG, task keys, tiered
hashing, the sqlite cache, an executor that runs real tools, the
four verbs as `gb` subcommands (ADR 0010: `plan why run clean`,
python found from the launcher's own path, nothing installed), and
`.prov.json` provenance sidecars under the normative
`docs/specs/gabbro-prov-1.md`. The package is 965 lines against ADR
0008's rescope line, which the gate amended from 1 to 2 kLOC to
cover the commissioned work below.

The fact that earns the phase, and that any future digest-path work
must never forget: **an rsf file is two files.** The adversarial
suite (`tests/flow/adversarial.py`, nine scenarios) found the
engine hashing only the file a task names; every attack through the
binary succeeded. `Cache.file_digest()` now resolves a
header's `in=` binding and folds the binary into every input and
output digest. The companion invariant: losing or corrupting
`.gabbro/cache.db` costs a rebuild, never correctness, never a
crash.

What phase 3 deliberately did not build: the process pool (`gb run`
is serial), pipelines-as-one-node and the sect. 6.3 DSL surface,
the header history line, any DAG visualization beyond `--json`.
All are ruled and scheduled, not forgotten; see sect. 5.

## 2. The shape of the flow work

- `python/gabbro/flow/*.py` is the whole engine; the CLI is
  `cli.py` inside it. `gb` execs `python3 -B -m gabbro.flow.cli`.
- A flow is a python file defining `build(f)`; tasks are
  `f.add(Task(...))` against tools registered via
  `f.tool(describe(path))`. `docs/getting-started.md` sect. "A
  first flow" is the canonical example.
- Never name a tool after a subcommand (`plan why run clean list
  doc find`): the dispatch order would shadow it. `codegen.py`
  enforces this and the check is mutation-tested.
- The perturbation suite (`tests/flow/run_scenarios.py`, 28
  scenarios) speaks an engine-neutral adapter vocabulary in
  `scenarios.py`; the adversarial suite imports the engine
  directly because its attacks (sqlite bytes, stat-preserving
  binary swaps) have no adapter words. Both must fail under
  `--engine mutant-never`; ci runs the inversions.

## 3. The verification battery

Run before claiming anything works. All local, a few minutes,
except the last block:

```sh
make test WERROR=1              # c suites + smoke
make asan                       # same, sanitized
make golden                     # gbin vs committed baselines
make realtool                   # flow engine drives real binaries
make flowcli                    # the four verbs through gb
make flowpipe                   # the pipeline DSL, PLAN sect. 6.3
make adversarial                # the false-negative hunt
python3 -B tests/flow/run_scenarios.py
python3 -B tests/flow/run_scenarios.py --jobs 2
python3 -B tests/flow/run_scenarios.py --engine mutant-never   # must fail
python3 -B tests/flow/run_scenarios.py --engine mutant-always  # must fail
python3 -B tests/flow/run_adversarial.py --engine mutant-never # must fail
python3 -B tests/flow/bench.py
python3 -B tests/flow/test_cli.py
python3 -B scripts/check_build_lists.py
python3 -B scripts/codegen.py --check
python3 -B scripts/check_provenance.py
python3 -B scripts/check_no_m8r.py
python3 -B scripts/check_hardcoded_name.py
make crosscheck CORPUS=~/dispersion_picker      # local-only
make corpus     CORPUS=~/dispersion_picker      # local-only
make properties PYTHON=<venv with hypothesis>   # or trust ci
python3 -B scripts/parity_in.py ~/dispersion_picker \
    --gbin "$PWD/build-make/gbin" --sfin ~/CODE/RSF4.2/bin/sfin
```

When checking that a must-fail suite fails, check its exit code,
not its tail output; the phase 3 review caught itself reading exit
codes off the wrong process. And the inversion binds per scenario,
not per suite: ci greps that no adversarial scenario passes against
mutant-never, so a scenario asserting only a non-rebuild must carry
a rebuild-demanding half a never-rebuild engine cannot satisfy
(a10 learned this from a red run). Push and watch the run (`gh run
watch`): macOS passing proves nothing about ubuntu, and this
phase's one red run was a glibc feature-macro disagreement between
two runners under the same label (`99ff972` has the story).

## 4. Rules this project enforces, learned the hard way

Everything in the phase 2 handoff's sect. 4 still binds
(mutation-test every check, exact comparisons for parsed-token
numerics, `--describe` is a contract, `make test` needs only c99
and make, generated files are never hand-edited, failure leaves
nothing plausible behind, cleanroom, DCO sign-off, no Claude
attribution, the HISTORY.md hook). Phase 3 adds:

- **Any new digest path folds the binary.** If code hashes a file
  that could be an rsf header, it must go through
  `Cache.file_digest()` or repeat its two-file treatment. The
  adversarial suite is the enforcement; extend it when adding
  digest paths.
- **The size-equality trap.** The gate ruled the header heuristic
  will be tightened structurally (require `n1` and
  `esize`/`data_format` alongside `in=`). It explicitly rejected
  gating on binary-size-equals-dimensions: a truncated binary
  fails the equality, declassifies the header, and reopens the
  false negative that scenarios a03/a04 closed. Classification may
  only ever tighten on structure, never on binary state.
- **Nothing in an output's bytes may be non-deterministic.** The
  golden baselines, the sfin parity check (54 byte-identical), and
  cheap cache verification all depend on it. This is why the ruled
  history line carries no clock; timestamps live in the sidecar.
- **`gb plan` never writes a file.** Visualization is stdout
  (`--tree`, `--boxy`, `--dot`); the reviewer rejected generated
  picture files outright.
  *Amended 2026-09-26 11:05 MDT: the work directory's cache (`.gabbro/`, or
  `--workdir`) is the one place `gb plan` may write, since it absorbs
  the pending records cluster workers leave there and inserts
  fingerprint rows into `cache.db`; it writes nothing else (review
  2026-09-26, E19, ruled in `docs/design/critic-review-2026-09-26.md`
  sect. 9a item 3). A read-only plan would report queued work that
  has completed as missing, so absorbing stays.*
- **User mistakes cost time or a clear error, never a stale
  result.** That contract, not any feature list, is what the 37
  scenarios defend. Keep new features inside it.

## 5. Suggested order of work

The gate commissioned local flow work that lands before or
alongside PLAN sect. 8's phase 4 cluster items; the pool is the
bridge between them.

1. **`gb plan --tree`**, an ascii DAG on stdout, rebuild cause on
   each line (`gb why` woven into the picture), plus **`--boxy`**,
   a layered box rendering that wraps a layer when it outgrows the
   terminal. Plain ascii, no files, no notebook detection. `--dot`
   as a stdout-only escape hatch for graphviz owners. Ruled step 1
   because long flows are expected.
2. **`LocalExecutor` with `--jobs N`** admission control (PLAN
   sect. 6.5), the phase 4 entry item the gate made explicit when
   accepting the serial executor.

   *Amended 2026-10-20 22:13 MDT: `LocalExecutor` was removed on 2026-10-20
   (`a4d9285`, the outside review of 2026-10-15, N8), since nothing
   in the package ran it; the local pool with `--jobs N` is the cli's
   `DispatchExecutor`.*
3. **The history line**, written by the tools themselves in the
   shared rsf-writing layer, so it exists before the engine hashes
   the output. Deterministic content only (sect. 4). A bare `.rsf`
   that loses its sidecar stays reproducible.
4. **The heuristic tightening** of sect. 4's second rule.
5. **Orphan-aware `gb clean`**: a gabbro-made file is one with a
   `.prov.json`; teach clean to spot files no current task claims
   and offer removal. Came from the reviewer's renaming concern.
6. Then the cluster ladder as PLAN sect. 8 lists it
   (`SlurmSubmitExecutor` onward, `Resources`, `f.map()`,
   `gb status`, `gb cancel`). Of the sect. 6.3 DSL surface,
   `pipeline=` and plan-time param validation landed 2026-09-01
   (`ade0dad` and fixes); what remains is placed, not floating:
   **`f.fetch` lands with `f.map()`** (both are many-input
   ingestion, and fetch's digest-and-trust story must agree with
   `--trust-inputs` and the cache before thousands of gathers ride
   on it), and **`f.result` lands with `gb status`** (both are
   reporting surface; a result is a named group of outputs to
   report on, never a plot, per PLAN sect. 5.7).

Known debt, do not fix unprompted: per-tool `_params.h` typed
parsers stay deferred (no consumer yet); `docs/getting-started.md`
suggests a `j1` edit whose subsequent `gb run` correctly errors,
fix when that page is next touched for a real reason.
