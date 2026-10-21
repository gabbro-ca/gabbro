# Phase 3 review packet

Updated 2026-10-20 22:13 MDT

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until phase
N's criterion is demonstrably met **and a human has reviewed**. This
is what there is to review, how to check each claim yourself rather
than take my word for it, and what I think you should push back on.

Written 2026-08-31. The phase 3 work is the commits from `6be5caa`
(the adversarial suite and the fixes it forced) through `99ff972`
(a feature-macro portability fix the first ci run demanded: two
ubuntu runners under the same label disagreed about which macro
declares realpath), on top of an engine that ADR 0008 built early
and that has held green through two phases. ci is green on both
platforms at `99ff972`, sanitizers included. Sect. 8 records the
review, held 2026-08-31, as in `docs/phase-2-review.md`.

---

## 1. The claim

Phase 3 asked for the flow engine v1: DAG, task keys, tiered
hashing, the sqlite cache, an executor that runs real tools, the
four verbs, and provenance sidecars, with five exit conditions.

| Exit condition | Claim | Check it with |
|---|---|---|
| 50-node flow plans < 100 ms; 5000-node < 2 s | 1.7 ms and 1.9 ms, measured every ci run | §3.1 |
| exact rebuilds across 20 perturbation scenarios, `why` explaining each | 28 scenarios, 28 pass, 0 gaps | §3.2 |
| `gb plan`, `gb why`, `gb run`, `gb clean` exist as commands | ADR 0010; 40 end-to-end checks through the built binary | §3.3 |
| `.prov.json` provenance sidecars | schema `gabbro.prov/1`, normative spec, tested | §3.4 |
| zero false-negative rebuilds, tested adversarially | a 9-scenario adversarial suite; six CRITICAL failures found and fixed | §3.5 |

The fifth condition is the one PLAN sect. 10 calls release-blocking,
and §3.5 is the section of this packet that earns the phase: the
adversarial suite found the engine hashing only the file a task
names, and an rsf file is two files.

---

## 2. Five minutes, if that is all you have

```sh
make tools
python3 -B tests/flow/run_scenarios.py          # 28 pass, 0 fail, 0 gaps
python3 -B tests/flow/run_adversarial.py        # 9 pass, 0 fail
python3 -B tests/flow/bench.py                  # both budgets, ~50x headroom
python3 -B tests/flow/test_cli.py               # the four verbs, 40 checks
git show 6be5caa -- tests/flow/README.md        # what failed before the fix
```

Then, in an empty directory with `build-make` on `PATH`, the
30-second version of the user experience: copy the flow file from
`docs/getting-started.md` sect. "A first flow", and run `gb plan`,
`gb run`, `gb run` again, edit a parameter, `gb why wind.rsf`,
`gb clean`.

---

## 3. The evidence, condition by condition

### 3.1 The timing budgets

`tests/flow/bench.py`, run on every ci push with its numbers written
to the job's step summary, which answers the handoff's item 4 (the
claim is measured where a reviewer can rerun it, not asserted):

| | measured (this machine) | budget |
|---|---|---|
| 50-node reference flow, plan, warm cache | 1.67 ms | 100 ms |
| 5000-node linear chain, plan | 1.89 ms | 2000 ms |

The warm number includes the binary-aware digests of §3.5, which
roughly doubled it (0.71 ms before). Correctness bought with a
millisecond, against a budget of one hundred.

### 3.2 The perturbation scenarios

`tests/flow/run_scenarios.py`: 28 scenarios, exact expected rebuild
sets, under-rebuild marked CRITICAL. PLAN asks for 20; the eight
extra sit between its seven named categories, where caching bugs
live (`tests/flow/README.md` explains each). Scenarios 26 to 28 are
the `why` half of the condition: the specific cause must appear, and
the chain must walk back to a cause four stages upstream.

The suite proves it can fail: `--engine mutant-never` (reports
everything up to date) and `--engine mutant-always` (rebuilds
unconditionally) both fail it, ci runs both inversions, and the
mutants wrap the real engine so the proof is against the thing
shipped.

### 3.3 The verbs

ADR 0010 is the decision the handoff asked to be written before
building: the verbs are `gb` subcommands that exec
`python3 -B -m gabbro.flow.cli`, the flow is a python file defining
`build(f)` against the engine's own API, and the launcher finds the
package from its own real path so a clean checkout works with a
stock python3, nothing installed, no `PYTHONPATH`, from any
directory. `tests/flow/test_cli.py` (ci, `make flowcli`) drives all
four verbs through the built binary end to end, including `--json`,
`why` by output path, `clean --targets`/`--all`, the launcher found
via bare `PATH` lookup, and error shapes. `make test` remains
c99-and-make only; without python the flow verbs fail with a clear
message and everything else keeps working.

`scripts/codegen.py` now rejects a tool named after any subcommand
(`plan why run clean list doc find`), because the dispatch order
would silently shadow the tool. Mutation-tested: a `tools/plan/`
fixture fails the check.

### 3.4 The provenance sidecars

One `<output>.prov.json` per target, written by `Flow.run()` after
the cache record; `docs/specs/gabbro-prov-1.md` is the normative
schema (`gabbro.prov/1`), including growth rules for the Phase 4
fields. A failing task discards the sidecar with the output and
binary, so a `.prov.json` never describes a result that no longer
exists. Covered in `tests/flow/test_real_tool.py` (six checks) and
`test_cli.py`; both the writer and the discard were mutation-tested
(disable each, watch the checks fail, restore).

### 3.5 The adversarial suite, and what it found

`tests/flow/adversarial.py`, nine scenarios: binary edited behind
an unchanged header, the same with size and mtime_ns preserved, an
intermediate binary corrupted, a final binary deleted, an input
binary missing, a same-size swap with a backdated mtime, the tool
binary swapped in place with stat preserved, the cache db corrupted,
and the cache db deleted mid-run.

**Run before any fix, six were CRITICAL false negatives and one
crashed the engine.** The engine hashed only the file a task names;
every attack through the rsf binary succeeded. The fixes:

- `Cache.file_digest()` resolves a header's `in=` binding
  (conservatively: small, all-ascii-printable, no inline separator)
  and folds the binary into every input and output digest, header
  hashed in full, binary through the stat tiering, which is PLAN
  sect. 6.4's rsf note implemented.
- A corrupt `cache.db` is moved aside with a warning and the run
  starts empty (a full rebuild); an unreadable task record reads as
  a miss. Losing the cache may cost time, never correctness, never
  a crash.

The two stat-preserving scenarios (a02, a07) carry the same contract
as perturbation scenario 06: `verify=stat` is designed to miss them,
`verify=hash` must not, and the suite asserts the hash tier first
never sees a corrected fingerprint. The mutation rule binds here
too: `--engine mutant-never` fails all nine, ci asserts the
inversion scenario by scenario, and the pre-fix failure output is
recorded in `tests/flow/README.md` and in `6be5caa`'s message.

---

## 4. The numbers

| suite | checks | where |
|---|---|---|
| perturbation scenarios | 28 pass, 0 gaps | ci (flow job) + 2 mutant inversions |
| adversarial scenarios | 9 pass | ci (flow job) + mutant inversion |
| flow CLI end to end | 40 | ci (c-core job), `make flowcli` |
| realtool integration | 21 | ci (c-core job), `make realtool` |
| planning budgets | 2, ~50x headroom | ci, numbers in step summary |
| c suites + smoke | 100 + 282 | `make test WERROR=1`, also asan |
| local-only battery | crosscheck 702, corpus 54/54, parity 54 byte-identical | this machine, 2026-08-31 |

---

## 5. Deliberate deviations, in the order you should care

1. **The binary detection is a heuristic.** `file_digest()` treats
   a file as an rsf header if it is at most 64 KB, decodes as
   printable ascii, has no inline-binary separator, and binds
   `in=`. A text input that coincidentally matches folds the named
   file into its digest: strictly an over-rebuild risk, never an
   under-rebuild, and only when the named path exists. The
   alternative, only trusting `.rsf` extensions, misses real headers
   with other names. I chose content over extension; push back if
   you want both (extension as a fast path, content as the
   fallback).
2. **`gb run` is serial.** PLAN sect. 8 lists `LocalExecutor` in
   phase 3, and sect. 6.5 describes it as a process pool with
   `--jobs N` admission control. What ships is the dispatching
   executor running one task at a time. My reading: phase 3's
   substance is the rebuild decision, phase 4 is execution at scale,
   and a serial executor decides identically; the pool belongs with
   `f.map()` and Resources. If you read the criterion as requiring
   the pool now, that is the one place this packet falls short of
   the letter.
3. **The DSL is `f.add(Task(...))`, not sect. 6.3's
   `f.run(pipeline=[...])`.** Pipelines-as-one-node, `f.fetch`,
   `f.result`, and plan-time param validation against `--describe`
   are unbuilt. ADR 0010 keeps them orthogonal to the verb shape.
   Nothing in the exit criterion names them; they are phase 4+ work
   in my reading, but the criterion's "flow engine v1" is loose
   enough that you should confirm.
4. **No RSF history-line append.** PLAN sect. 6.7 wants a history
   line in the output header as well as the sidecar, so a bare
   `.rsf` stays self-describing when the sidecar is lost. Not done:
   the engine would have to rewrite tool output after the tool
   closed it, which collides with the output-hash-then-record order.
   Doing it properly belongs inside the tools or a header-append
   step before hashing. Flagged rather than hacked in.
5. **`gb plan --dot` is missing.** Sect. 6.6 calls it the most
   useful debugging tool; only `--json` shipped. Cheap to add on
   top of the same plan data; I stopped at the exit criterion's
   list.
6. **The adversarial suite imports the engine directly** rather
   than going through the adapter surface of `scenarios.py`. The
   attacks target binary semantics and the sqlite file, which the
   adapter vocabulary cannot express. The mutation rule still binds
   through the runner's `--engine mutant-never`.

---

## 6. Known debt, not blocking

- The github actions deprecation warnings carried from phase 2
  (checkout/setup-python node 20); bump when ci.yml is next touched
  for a real reason. It was touched this phase for real reasons and
  I still did not bump them, to keep the diffs single-purpose; say
  the word and it is a one-line commit.
- Per-tool `_params.h` typed parsers stay deferred from phase 2; no
  consumer has appeared.
- ADR 0008's rescope trigger: the flow package is now 965 lines
  (`wc -l python/gabbro/flow/*.py`, docstrings and comments
  included), against the 1 kLOC line that ADR says should prompt a
  re-read. About 190 of those lines are the CLI, which the ADR's
  budget predates, and roughly a third of the total is prose. The
  trigger has not fired but it is within sight, and the reviewer
  should decide whether the next feature lands here or reopens the
  ADR.

---

## 7. How to run the whole battery

```sh
make test WERROR=1              # c suites + smoke
make asan                       # same, sanitized
make golden                     # gbin vs committed baselines
make realtool                   # flow engine drives real binaries
make flowcli                    # the four verbs through gb
make adversarial                # the false-negative hunt
python3 -B tests/flow/run_scenarios.py
python3 -B tests/flow/run_scenarios.py --engine mutant-never   # must fail
python3 -B tests/flow/run_scenarios.py --engine mutant-always  # must fail
python3 -B tests/flow/run_adversarial.py --engine mutant-never # must fail
python3 -B tests/flow/bench.py
make crosscheck CORPUS=~/dispersion_picker      # local-only
make corpus     CORPUS=~/dispersion_picker      # local-only
make properties PYTHON=<venv with hypothesis>
python3 -B scripts/parity_in.py ~/dispersion_picker \
    --gbin "$PWD/build-make/gbin" --sfin ~/CODE/RSF4.2/bin/sfin
python3 -B scripts/check_build_lists.py
python3 -B scripts/codegen.py --check
python3 -B scripts/check_provenance.py
python3 -B scripts/check_no_m8r.py
python3 -B scripts/check_hardcoded_name.py
```

Everything above ran clean on this machine on 2026-08-31 except
`make properties`, which needs a hypothesis venv this machine's
default python lacks; it runs in ci on every push. Push and watch
the run: macOS passing proves nothing about ubuntu.

---

## 8. The review

**The review happened 2026-08-31 and the gate is passed.** The full
battery of sect. 7 was rerun fresh during the review, local-only
suites included: 28 scenarios pass with 0 gaps, 9 adversarial pass,
all three mutant inversions fail as required (exit codes checked,
not tail output), 40 CLI checks, 100 + 282 c checks under
`WERROR=1` and again under asan, 9 golden matches, 21 realtool
checks, crosscheck 702, corpus 54/54, parity 54 byte-identical, and
the plan budgets at 1.53 ms and 1.79 ms against 100 and 2000. The
sect. 2 walkthrough ran in an empty directory: plan explained, the
second run was a no-op, `why` named the edited parameter, a failing
task discarded its output and sidecar, and the sidecars carry the
`header+binary` dual digests of §3.5. The subcommand-shadow guard
was independently mutation-tested (a `tools/plan/tool.toml` fixture
fails codegen with the ADR 0010 message). ci green at `99ff972` was
confirmed, including that the one red run is this packet's own
commit, fixed exactly as §1 narrates.

Disposition of the sect. 5 items, in order:

1. **Amended.** The content heuristic stands for the gate; phase 4
   tightens classification structurally, requiring the candidate to
   bind `n1` and `esize`/`data_format` alongside `in=`, which kills
   the coincidental-text false positive with no false-negative
   risk. A size-equality gate (binary bytes must equal the product
   of the dimensions) was considered and rejected: a truncated
   binary would fail the equality, declassify the header, and
   reopen the exact hole scenarios a03/a04 closed. Dimension-size
   disagreement is already caught through the folded binary stat
   and hash.
2. **Upheld.** Phase 3 passes with the serial executor; the rebuild
   decision is what the criterion tests and it is executor-
   independent. `LocalExecutor` with `--jobs N` admission control is
   an explicit phase 4 entry item, not an aspiration.

   *Amended 2026-10-20 22:13 MDT: `LocalExecutor`, named here and in sect. 5
   item 2, was removed on 2026-10-20 (`a4d9285`, the outside review
   of 2026-10-15, N8), since nothing in the package ran it; the local
   pool with `--jobs N` is the cli's `DispatchExecutor`.*
3. **Upheld.** `f.add(Task(...))` is the v1 surface; pipelines-as-
   one-node, `f.fetch`, `f.result`, and plan-time param validation
   are phase 4+ work.
4. **Amended.** The history line is ruled in, written by the tools
   themselves in the shared rsf-writing layer so every tool gets it
   in one place and the line exists before the engine hashes the
   output, dissolving the ordering collision sect. 5 flagged. The
   header line is deterministic (tool, version, params, inputs, no
   clock); timestamps stay in the sidecar. A bare `.rsf` that loses
   its sidecar remains reproducible, and byte-identical parity and
   the golden baselines survive. Phase 4.
5. **Amended, twice, and the packet's proposal is dead.** No
   picture files: the reviewer rejected generated svg outright
   (orphaned files across many runs, notebook-detection magic).
   Phase 4 step 1 is `gb plan --tree`, an ascii DAG on stdout with
   the rebuild cause on each line (`gb why` woven into the
   picture), plus `--boxy` for a layered box rendering that
   degrades by wrapping when a layer outgrows the terminal.
   `--dot` ships as the stdout-only escape hatch for whoever has
   graphviz. Nothing ever writes a file.
6. **Upheld.** The direct imports are justified by what the attacks
   target, the wrapper only drives the same public surface `gb`
   uses, and the mutation rule was re-verified during the review.

The sect. 6 debt, disposed:

- The actions-deprecation note was **stale**: `c4363e5` (phase 2)
  already bumped checkout to v5 and setup-python to v6, and the
  latest run carries zero deprecation warnings. Closed as already
  done.
- `_params.h` stays deferred; still no consumer.
- The ADR 0008 trigger is **resolved by amendment** (same date, in
  the ADR): the rescope line rises to 2 kLOC, measured the same
  way, covering the commissioned phase 4 work; the other two
  triggers stand.

Surfaced during the review, beyond the packet:

- **Orphaned outputs on rename.** Renaming a target mid-project
  leaves the old output and sidecar on disk; `gb clean` only knows
  the current flow's targets. The sidecars make the fix cheap: a
  gabbro-made file is one with a `.prov.json`, so `gb clean` can
  learn to spot files no current task claims and offer removal.
  Added to phase 4. The engine's contract held everywhere else the
  reviewer probed: renames and deletions cost a rebuild or a clear
  error, never a stale result, never a crash.
- A docs nit: `docs/getting-started.md` suggests editing `j1` from
  2 to 4 under `n1=400`, and a subsequent `gb run` correctly
  refuses (250 samples remain after decimation). `gb why` answers
  as documented, so the text is not wrong, but the example's next
  step is an error the doc does not mention. Fix when that page is
  next touched.

Phase 3 is closed. Phase 4 opens with, in order: `gb plan --tree`
and `--boxy`, then the pool, the history line, the heuristic
tightening, and orphan-aware `gb clean`, alongside whatever
PLAN sect. 8 already lists for it.
