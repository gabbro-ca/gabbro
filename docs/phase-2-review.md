# Phase 2 review packet

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until phase
N's criterion is demonstrably met **and a human has reviewed**. This
is what there is to review, how to check each claim yourself rather
than take my word for it, and what I think you should push back on.

Written 2026-08-26. The tree is clean at `f52a6b0`, ci green on both
platforms at that commit.

**The review happened 2026-08-28 and the gate is passed.** Sections
1 through 7 are the packet as written for the gate, kept intact as
the record of what was claimed. Section 8, added after, records what
the review ruled and the disposition of every item in sect. 5.

---

## 1. The claim

Phase 2 asked for the tool framework (`tool.toml` codegen, the
multicall `gb`, `--describe`) and all 25 Tier 1 tools, with three
exit conditions.

| Exit condition | Claim | Check it with |
|---|---|---|
| `gbspike \| gbwindow \| gbsmooth \| gbattr` correct against an analytic reference | met, at PLAN sizes, closed forms | §3.1 |
| `gb describe` schema stable and versioned | `gabbro.tool/1`, three consumers | §3.2 |
| every Tier 1 tool tested against an independent reference | 25/25, none against committed reference output | §3.3 |

The PLAN sect. 5.1 deliverables around them: codegen emits the C
tables and registry, both build lists, `docs/tools/*.md`, the typed
python wrappers, and bash completions, all committed and
drift-checked. Two deliberate readings of 5.1 and one deferral are
in §5, which is the section that needs your judgment.

---

## 2. Five minutes, if that is all you have

```sh
make test WERROR=1              # c suites + 277 smoke checks
make reference                  # 133 numpy/analytic reference checks
build-make/gb list | wc -l      # 25
build-make/gb doc window        # the generated reference
build-make/gbspike n1=1000 n2=100 k1=500 mag=2 | \
  build-make/gbwindow f1=300 n1=400 j2=2 | \
  build-make/gbsmooth rect1=3 | build-make/gbattr
```

For that last pipeline the closed forms are: total 20000, nonzero
250, mean 0.005, max 2/3. The derivation is in
`tests/tools/test_reference.py` under `test_pipeline`, short enough
to re-derive on paper.

---

## 3. The evidence, condition by condition

### 3.1 The exit pipeline

One spike of 2 per trace lands at local index 199 after the window,
well inside 0..399, so the smoothed trace is the exact triangle
2,4,6,4,2 over 9 and every statistic attr reports has a closed form.
`test_pipeline` states those forms rather than computing them with a
second implementation; the small hand-derivable copy runs inside
`make test` so the gate is measured without python too.

```sh
make reference                  # includes the pipeline block
make test WERROR=1              # includes the small copy
```

### 3.2 The describe schema

Every tool's `--describe` is tagged `gabbro.tool/1` and carries
name, version, summary, params (name, type, default, doc), and the
universal options. Three consumers parse it: the flow engine
(`gabbro.flow.proc.describe`), the smoke suite, and now `make
wrappers`, which holds the generated python signatures to it, so the
schema cannot drift in any direction without a failure. The comment
above `gbcli_describe` states the rule: changing the shape is a
schema version bump, not an edit.

```sh
build-make/gb window --describe | python3 -m json.tool | head
make wrappers
```

### 3.3 Independent references, all 25 tools

`tests/tools/test_reference.py` (ci, both platforms) holds every
compute tool to numpy or a closed form; nothing anywhere compares
against another implementation's committed output. By tool:

- exact (values move, no arithmetic): spike, window, cat, transp,
  pad, reverse, put, spray, rotate, cut, mask, interleave, sort.
- rtol 1e-6 float64 numpy: smooth (independent triangle with the
  mirror built by hand), attr, scale, add, math, headermath, stack.
- statistical, because an rng cannot be matched value for value:
  noise, with 100k-draw mean and variance within five standard
  errors, the uniform strictly inside its range, and two exact
  structural identities (same seed same bytes; added equals input
  plus replaced).
- report-only tools (in, disfil, dd, cp) carry their phase 1
  goldens, the corpus round-trip, and parity_in.

Local-only, by policy: every tool that has a reference binary was
also black-box compared against it during development (binaries
byte-identical on the probed cases); those runs are not in ci and
their outputs are not in the tree.

```sh
make reference
grep -c 'def test_' tests/tools/test_reference.py
```

### 3.4 The process claims

Every new check was mutation-tested: a deliberately broken build per
batch, every mutation required to fail at least one check before the
suite was trusted. The rounds caught three real blind spots on the
way in (cat's order-blind identical-input checks, smooth's
rect=2-indistinguishable mirror, sort's magnitude check masking the
comparator) and the reviews caught three real bugs (cat silently
dropping a hidden extra axis, math's `output=` collision writing
files named after expressions, `-x^2` binding as `(-x)^2`). Those
six are worth reading as a sample of what the process does and
misses: `git log --grep=mutation`, `git show 43d2cc7`.

---

## 4. The numbers

| suite | count |
|---|---|
| smoke checks (`make test`, no python needed) | 277 |
| cli unit checks | 98 |
| numpy/analytic reference checks | 133 |
| wrapper checks | 13 |
| crosscheck (two rsf implementations) | 702 |
| corpus round-trip / parity_in | 54/54 both |
| flow scenarios | 28 |
| tools | 25 of 25 |

ASAN+UBSAN clean; ubuntu and macos ci both green at `f52a6b0`.

---

## 5. Deliberate deviations, in the order you should care

Each of these is a choice I made that a reviewer could reasonably
unmake. None is load-bearing for the exit criteria.

1. **`math` takes `expr=`, not the reference's `output=`.** Our
   grammar already means `output` as the universal destination; the
   collision made the expression become a filename. Renaming the
   universal key instead was the other option and would touch every
   tool. Decide this one first because scripts ported from m8r hit
   it immediately.
2. **`--help` stays curated; the generated reference is `gb doc`.**
   PLAN 5.1 reads "codegen emits --help text". I kept each tool's
   `--help` as written usage and examples and put the
   generated parameter reference in `gb doc <tool>`, on the view
   that examples cannot be generated and a reference should not be
   hand-maintained. If you want literal PLAN compliance, the
   `gb doc` body could be appended to every `--help`.
3. **Per-tool `_params.h` deferred.** Every tool reads through typed
   `gbcli_*` getters against the generated table; no consumer wants
   a compile-time struct yet. This is the one 5.1 deliverable not
   built at all.
4. **`cat`/`add`/`interleave` take stdin only where `-` names it.**
   The reference binaries auto-include stdin when piped, which is
   script-hostile (a forgotten redirect silently becomes an input).
   Ported pipelines need a `-` added.
5. **Defaults that differ from the reference:** `reverse` flips axis
   1 by default (reference: axis 2); `stack` uses one `op=` enum in
   place of `norm=/rms=/min=/max=/prod=` flags; `scale axis=` and
   `dscale=` are mutually exclusive; a `cat`-created axis gets
   d=1,o=0 where the reference leaves the keys unset; `sort` gained
   `absolute=n` (default matches the reference's magnitudes).
6. **Strictness the reference lacks:** `put` refuses to resize and
   refuses `in=`/`esize=`/`data_format=`; `window`/`pad`/`cut`
   refuse out-of-range selections that the reference tool answers
   with corrupt headers; most compute tools are float-only and say
   "run dd first" rather than converting.
7. **`noise` is our own rng** (splitmix64 + polar method, seed=0
   default, no time anywhere). Outputs will never match `sfnoise`
   numerically; determinism and the statistical reference are the
   contract.
8. **Completions are bash-only** (zsh via bashcompinit). fish is not
   emitted; PLAN 5.1 lists it.
9. **`headermath` is a redesign, not a copy.** Row names come from
   the input header's `key1=..keyN=` string keys and `N` is the
   0-based trace index; the reference's exact interface could not be
   learned black-box beyond that shape. Real segy workflows arrive
   in phase 6; expect this tool to grow then.

---

## 6. Known debt, not blocking

- `transp`, `reverse`, `rotate`, `sort`, `smooth`, and `math`'s
  whole-file paths hold the input in memory. Fine for Tier 1 sizes,
  wrong for out-of-core; the streaming rewrite belongs with the
  phase where a consumer hits it.
- The smoke suite's python-skip counters are hand-maintained
  (`skips=$((skips + N))`); a miscount would misreport, not misfail.
- `docs/tools/*.md` regenerate under `--check`, but nothing renders
  them anywhere yet.
- The phase 1 deferrals stand: counsel sign-off, `cla@` alias,
  `gabbro-fwi` reservation.

---

## 7. How to run the whole battery

```sh
make test WERROR=1
make asan
make golden
make reference
make wrappers
make realtool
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

All green locally at `f52a6b0` on 2026-08-26; everything except the
corpus and parity runs is what ci executes on every push.

---

## 8. The review

**The review happened 2026-08-28 and the gate is passed.** The
reviewer ran sect. 2 in person: `make test WERROR=1` (277 checks at
the time, 282 after the review's changes), `make reference` (133),
`gb doc window`, and the exit pipeline, whose report matched every
closed form including the ones the packet did not print (rms
0.0484322, 2-norm 6.84935, variance 0.0023208, max at 1-based index
200). Sections 1 through 7 above stand as written for the gate.

Disposition of the sect. 5 items, in order:

1. **Overturned.** `output=` is the expression, as tradition has it;
   `expr=` stays as a synonym, both at once refused. math resolves
   its own destination (`out=`, positional, redirect) and its
   `--help` and `docs/m8r-differences.md` say plainly that `-o` and
   `--output` cannot name it there. Landed in `68e4e6f`.
2. **Overturned.** `--help` now ends with the generated parameter
   reference (`gbcli_usage_tail`, the registry the toml built),
   which is the literal PLAN 5.2 reading; the curated usage and
   examples stay above it, the bare-tool selfdoc stays short.
   Landed in `9a30e5b`.
3. **Upheld.** `_params.h` stays deferred: the typed `gbcli_*`
   getters against the generated table already give checked access,
   and no consumer wants a compile-time struct. Revisit when one
   appears.
4. **Upheld.** Stdin joins multi-input tools only where `-` names
   it; the script-safety argument carried. Documented in the
   porting notes.
5. **Upheld**, with the documentation the ruling asked for:
   `docs/m8r-differences.md` (also `9a30e5b`) records every
   deliberate behavioral difference for anyone porting a pipeline.
6. **Upheld.** The extra strictness stands as designed.
7. **Upheld**, after the tradeoff was explained: a sample-for-sample
   match with `sfnoise` would require reading its source, which the
   cleanroom forbids, so exact seed-reproducibility plus ci-verified
   statistics is the contract. The porting notes say to re-generate
   noise, never compare it.
8. **Amended.** Bash completions stand (zsh via bashcompinit); fish
   is removed from PLAN sect. 5.1 outright rather than deferred.
9. **Upheld.** headermath's redesign stands; expect it to grow with
   the segy work in phase 6.

Nothing else surfaced. The tree at the close of the review carries
all four ruling-driven changes, every suite green, ci green on both
platforms. Phase 2 is closed; the flow engine work that phase 3
would open is already largely in place (ADR 0008), so the next
session starts from `PLAN.md` sect. 8's phase 3 exit criteria and
`docs/phase-2-handoff.md`.
