# Phase 2 handoff

Updated 2026-09-26 10:52 MDT

**Phase 2 is closed: the gate review passed 2026-08-28**
(`docs/phase-2-review.md` sect. 8 is the record). This document
stays as the working map of how the phase was built; the next
session starts from PLAN sect. 8's phase 3 criteria, much of whose
engine already exists (ADR 0008).

For whoever picks this up next, human or agent. Written 2026-08-26,
tree clean at `caac498`, ci green on both platforms. Read `PLAN.md`
sect. 5 and sect. 8, then `CLEANROOM.md`, before touching anything.
`docs/phase-1-review.md` sect. 8 records how phase 1 closed and is
worth ten minutes; several of its lessons are encoded below as rules.

## 1. Where things stand

Phase 1 is passed and gated. Phase 3's flow engine was built early
(ADR 0008) and is done through the 28-scenario perturbation suite,
including driving real binaries (`tests/flow/test_real_tool.py`).
Phase 2 entered 2026-08-26 and its foundation is landed:

- `tools/<name>/tool.toml` is the single source of truth for a
  tool's interface (PLAN sect. 5.1). `scripts/codegen.py` generates
  `src/cli/tools.c` (param tables + registry), `tools_decl.h`,
  `tools.mk`, and `tools.cmake`. Generated files are committed and
  marked; `codegen.py --check` fails ci if they drift from the toml.
- All 25 Tier 1 tools exist (PLAN sect. 5.4): `in attr disfil cp
  dd spike window smooth cat transp pad reverse put scale add math
  stack spray rotate sort cut mask interleave noise headermath`.
  The expression engine behind math and headermath is shared
  (src/cli/gbexpr.c); window and cut share gbcli_axis_window.
- `put` and `math` carry `open_params = true` in their tomls: the
  parser admits keys nobody declared, because put's business is
  exactly those keys and math binds them to files. math refuses a
  key its expression never uses, so a typo still cannot ride.
  Everything else stays strict. math's expression is `output=`, the
  traditional spelling (`expr=` a synonym), so for math alone the
  destination is out=, a positional, or the redirect; the review's
  ruling 1 settled it and docs/m8r-differences.md carries the note.

**Phase 2 exit (PLAN sect. 8):** `gbspike | gbwindow | gbsmooth |
gbattr` correct against an analytic reference; `gb describe` schema
stable and versioned; every Tier 1 tool tested against an
*independent* reference (analytic or scipy/numpy, never another
implementation's output committed to the tree).

The first of those is met: the pipeline runs at the PLAN sizes and
matches closed-form statistics in `tests/tools/test_reference.py`
(`make reference`, also in ci), with a small hand-derivable copy in
the smoke suite. That file is where each new compute tool's
independent-reference test goes.

## 2. Adding a tool, the recipe

1. `tools/<name>/tool.toml`: name, summary, `[[param]]` blocks. Bool
   params need a default. Doc strings are written by us, never pasted
   from anywhere (CLEANROOM sect. 1).
2. `tools/<name>/main.c`: implements `gb_tool_<name>(argc, argv)`.
   Follow an existing tool; `gbcli_parse` + the generated table give
   you both grammars, `--describe`, and unknown-option rejection for
   free. Positional grammar is params, then inputs, then output,
   which is what the flow engine's ProcExecutor assumes.
3. `scripts/codegen.py` and commit the regenerated files with it.
   Nothing else to edit: both build systems include the generated
   list.
4. Tests, all of which exist and want extending, not new frameworks:
   - `src/cli/tests/tools_smoke.sh`: end-to-end checks whose
     expectations are arithmetic done in the test. Gate any
     python3-dependent check on `$PY` and count the skip.
   - an independent-reference test per the exit criterion.
   - if the tool writes rsf that a case in `tests/io/synth.py` could
     exercise, extend the synthetic corpus; goldens re-record with
     `tests/io/golden.py --record` and must be re-verified against
     the reference binary with `--reference` before commit.

## 3. The verification battery

Run before claiming anything works. All local, a few minutes total:

```sh
make test WERROR=1              # c suites + smoke
make asan                       # same, sanitized
make golden                     # gbin vs committed baselines
make realtool                   # flow engine drives real binaries
make crosscheck CORPUS=~/dispersion_picker
make corpus     CORPUS=~/dispersion_picker
make properties PYTHON=<venv with hypothesis>
python3 -B tests/flow/run_scenarios.py
python3 -B scripts/parity_in.py ~/dispersion_picker \
    --gbin "$PWD/build-make/gbin" --sfin ~/CODE/RSF4.2/bin/sfin
python3 -B scripts/check_build_lists.py
python3 -B scripts/codegen.py --check
python3 -B scripts/check_provenance.py
python3 -B scripts/check_no_m8r.py
python3 -B scripts/check_hardcoded_name.py
```

The corpus and the reference binaries are local-only by policy (PLAN
sect. 5.5); everything else runs in ci. Push and *watch the run*
(`gh run watch`), do not assume it: the phase 1 workflow sat unrun
for a month and failed its first execution three ways, all
linux-only (glibc fortify at -O2, missing declarations under strict
c99, a numpy import in the stdlib-only flow job). macOS passing
proves nothing about the ubuntu jobs.

## 4. Rules this project enforces, learned the hard way

- **Every new check gets mutation-tested.** Break the thing it
  watches and watch it fail before trusting it green. Four checks in
  this project's history could not fail (empty-vs-empty parity,
  unparseable-vs-unparseable parity, a mutant adapter that never
  delegated, a ci sed that matched the wrong tables). All four were
  found by asking what the test would do if the thing it watches
  were broken. Assume there is a fifth.
- **Exact comparisons for parsed-token numerics.** A tolerance
  accepts a lost sign on zero forever and can never accept nan; see
  `same_num` in `tests/io/crosscheck.py`. `-0.0`, `inf`, `nan` have
  each found a real bug here; they are in the synthetic corpus so
  they cannot regress silently.
- **`--describe` output is a contract.** The goldens, the smoke
  checks, and `gabbro.flow.proc.describe()` all consume it. Changing
  its shape is a schema version bump, not an edit.
- **`make test` needs a c99 compiler and make, nothing else.** No
  python in fixtures. Python-dependent checks skip out loud.
- **Generated files are never edited by hand.** Change the toml,
  regenerate, commit both. ci enforces it.
- **Failure must leave nothing plausible behind.** gb_open_read
  rejects binaries whose measurable size disagrees with the header
  (both directions); ProcExecutor removes outputs on failure. Keep
  new tools consistent with both.
- **Cleanroom:** never read Madagascar source, wiki, or selfdoc.
  Running `~/CODE/RSF4.2/bin/*` binaries as black boxes is permitted
  fact-finding; the source tree beside them is off-limits. *(Amended
  2026-09-26 10:52 MDT: reading their `--help` output is permitted too, and
  none of its text is copied; `CLEANROOM.md` sect. 2.)* Every new
  source file carries SPDX + Provenance lines. DCO sign-off
  (`git commit -s`) on every commit; no Claude attribution ever.
- **HISTORY.md:** the post-commit hook appends; stage it with the
  next commit. External events via `scripts/history_add.sh`.

## 5. Suggested order of work

1. Done: `spike`, `window`, `smooth`. The exit pipeline measures
   green; see sect. 1.
2. Done: `cat transp pad reverse put`.
3. Done: `scale add math`, then `stack spray rotate sort cut mask
   interleave`, then `noise` (own deterministic rng: splitmix64 and
   the polar method, statistical reference tests), then
   `headermath`. Tier 1 is complete; what remains of phase 2 is the
   codegen items below and the phase gate review.
4. Done, with one deliberate reading and one deferral. codegen now
   also emits `docs/tools/*.md` with an index, the typed python
   wrappers (`gabbro.tools.window(n1=..., j1=...)`, checked against
   `--describe` by `make wrappers`), and `completions/gb.bash`; all
   committed, all under `codegen.py --check`, orphaned doc pages
   included. The generated "--help" lives in `gb doc <tool>` rather
   than replacing each tool's curated usage text: the reference is
   generated, the examples stay written. Per-tool `_params.h` typed
   parsers are deferred: every tool reads through the typed
   `gbcli_*` getters against the generated table already, and no
   consumer wants a config struct yet; revisit if one appears.
5. Done: `gb doc <tool>` prints the registry's parameter reference,
   `gb find <pattern>` greps names, summaries, and parameters,
   grep-like exit status included.

Known cosmetic debt, do not fix unprompted: github actions warn that
checkout@v4 / setup-python@v5 target deprecated node 20; bump the
action versions whenever ci.yml is next touched for a real reason.
