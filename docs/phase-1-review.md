# Phase 1 review packet

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until phase
N's criterion is demonstrably met **and a human has reviewed**. This is
what there is to review, how to check each claim yourself rather than
take my word for it, and what I think you should push back on.

Written 2026-08-25. The tree is clean at `92a66b3`.

**The review happened and the gate is passed.** Sections 1 through 7
are the packet as written for the gate, kept intact as the record of
what was claimed. Section 8, added after, records what the review
found, what changed because of it, and the disposition of every item
in sect. 5. Phase 2 entered 2026-08-26.

---

## 1. The claim

Phase 1 asked for `libgb`, `gabbro.io.rsf`, and the five tools
`gbin gbattr gbdisfil gbcp gbdd`, with four exit conditions.

| Exit condition | Claim | Check it with |
|---|---|---|
| `gbin` agrees with `sfin` on 100% of the corpus | 54/54, byte-identical at the time; on values since 2026-09-03, see §8.6 | §3.1 |
| Hypothesis round-trip suite green | both properties hold | §3.2 |
| ASAN clean | yes, plus UBSAN | §3.3 |
| Wheel builds on three platforms | one universal wheel instead | §3.4 |

The fourth is not what was asked for. It is discussed in §5.1 and it is
the first thing you should decide about.

---

## 2. Five minutes, if that is all you have

```sh
make test                       # the C core and the tools
make crosscheck CORPUS=~/dispersion_picker
```

The first needs a C compiler and `make` and nothing else. The second
needs NumPy. If both pass, the load-bearing parts work. Everything
below is detail.

---

## 3. Checking each exit condition

### 3.1 `gbin` against `sfin`

This is the one criterion that compares us to the reference
implementation, and it is a literal byte comparison, not a prose claim.

```sh
make tools
python3 scripts/parity_in.py ~/dispersion_picker \
    --gbin  "$PWD/build-make/gbin" \
    --sfin  "$HOME/CODE/RSF4.2/bin/sfin"
```

Expect `total: 54  byte-identical: 54  fields agree: 54` at the
gate. Since 2026-09-03 (§8.6) the byte-identical count is allowed to
fall wherever a header value has more than six digits; `fields agree`
is the criterion.

**Look closely at this one.** An earlier version of that script counted
two files where *both* tools produced no output as agreement, so it
reported 54/54 when the truth was 52 real matches and 2 vacuous ones.
It now runs both tools from the corpus directory, so relative binaries
resolve, and treats empty output as a failure. If you want to satisfy
yourself the check can fail, break something in `tools/in/main.c` and
rerun it.

Running the reference binaries is permitted fact-finding, not copying;
`CLEANROOM.md` sect. 2. No Madagascar source was read at any point and
none is present in this tree.

### 3.2 The property suite

`read(write(x)) == x`, exactly, for generated axes, dtypes and values.
Needs `hypothesis`, which is a test dependency only.

```sh
pip install hypothesis            # or: pip install -e '.[test]'
make properties
# or point at any interpreter that has it:
make properties PYTHON=/path/to/venv/bin/python
```

Expect `all properties held`.

This is the criterion that had never been touched before this session,
and it found three real bugs immediately. They are listed in §4 because
they tell you more about the state of things than the passing result
does.

### 3.3 Sanitizers

```sh
make asan                       # ASAN + UBSAN, all suites
```

Leak detection is Linux-only, so locally this is ASAN and UBSAN without
LeakSanitizer; CI runs the leak check on Ubuntu.

### 3.4 The wheel

```sh
python3 -m pip wheel . --no-deps --wheel-dir /tmp/gbwheel
ls /tmp/gbwheel                 # gabbro-0.0.0-py3-none-any.whl

python3 -m venv /tmp/gbtest
/tmp/gbtest/bin/pip install /tmp/gbwheel/gabbro-0.0.0-py3-none-any.whl
cd /tmp && /tmp/gbtest/bin/python -c "
import gabbro
f = gabbro.open('$HOME/dispersion_picker/hvsr.rsf')
print(f, f.shape, float(f.array.mean()))
print('zero copy:', f.array.base is not None)"
```

One wheel, `py3-none-any`, NumPy the only dependency, no compiler
involved.

### 3.5 Everything else at once

```sh
make test                                   # C: 6 suites
make crosscheck CORPUS=~/dispersion_picker  # C and python agree
make properties PYTHON=<one with hypothesis>
make corpus     CORPUS=~/dispersion_picker  # 54/54 round-trip
make asan
python3 tests/flow/run_scenarios.py         # 28/28, phase 3 work
python3 scripts/check_hardcoded_name.py
python3 scripts/check_no_m8r.py
python3 scripts/check_provenance.py
```

---

## 4. What the checks found, which matters more than that they pass

Three bugs surfaced in this session, all by tests rather than by
reading code. They are the honest measure of how much confidence the
green results deserve.

**`-0.0` did not survive a round trip.** The Python writer's shortcut
for integral values computes `int(-0.0)`, which is `0`, so it wrote
`"0"` and lost the sign. The C writer keeps it. The two implementations
disagreed and the 54-file corpus could not show it, because no file in
it contains a negative zero.

**`inf` and `nan` crashed the Python writer**, since `int()` raises on
them. ADR 0006 says the writer emits non-finite values rather than
rejecting them, so they have to survive.

**`gbin --json` emitted invalid JSON.** Header tokens went out raw, so
an axis with `d=inf` produced `{"d":inf}`, and so did any non-numeric
token such as `d=abc`. Anything that is not a strict JSON number is now
emitted as a string.

There is also a fourth finding that is about method rather than code,
and I would rather you heard it from me. While mutation-testing the
cross-check I reported two failures and attributed them to stale
bytecode **without looking at them**. They were real stale bytecode, as
it turned out, but I had not checked. The mechanism: the mutation and
its restore had identical file size and landed in the same mtime
second, and Python's `.pyc` invalidation checks exactly those two
things. Every Python entry point now runs with `-B`.

That is the third check in this project that could not fail: the parity
script counting two empty outputs as agreement, a mutant test adapter
whose delegation never fired, and this. All three were found by asking
what the test would do if the thing it watches were broken. It is worth
your scepticism that there may be a fourth.

---

## 5. What you should push back on

### 5.1 The wheel criterion was reinterpreted, not met

PLAN asked for wheels on three platforms. There is one universal wheel,
because ADR 0009 made `gabbro.io.rsf` pure Python over `np.memmap`
rather than a binding onto the C core. The requirement's *purpose* is
satisfied more completely than the requirement's letter: it installs on
platforms we never tested, without a compiler.

The cost is that RSF is now implemented twice and the two can drift.
`tests/io/crosscheck.py` exists to make drift a failed build, and it
caught nothing because it was written in the same commit as the second
implementation, but the property suite immediately found two drifts it
had missed. That should tell you the cross-check is necessary and not
sufficient.

**Decide whether you accept ADR 0009.** If not, the work to undo it is
a nanobind extension and a cibuildwheel matrix, and it is cheaper to
change now than later.

### 5.2 We are off the roadmap

Phase 2 was skipped entirely, and Phase 3's flow engine was built
before it. That was deliberate each time and you approved each step,
but no document says the phase ordering has been abandoned. It should
either be written down or corrected.

### 5.3 The flow engine has never run a real tool

Everything the engine executes in its 28 passing scenarios is a Python
callable writing a mock binary. There is no code anywhere that turns
a task into `gbwindow n1=400 < a.rsf > b.rsf`. So `libgb`, the tools,
and the engine are three separately correct things with no integration
between any of them, and that gap is invisible in every test result on
this page.

I think this is the highest-value next hour in the project.

### 5.4 Things PLAN asks for that are absent

- `tool.toml` codegen (Phase 2). The parameter tables are hand-written
  in `src/cli/tools.c`, and there is a CI check whose existence is an
  admission that the tool list lives in three places.
- Twenty of the twenty-five Tier 1 tools.
- `.prov.json` and `gb repro`, which PLAN calls the reproducibility
  claim with teeth. Without them this is a build tool.
- `gb plan` / `gb why` / `gb run` as commands. The engine is a library
  with no CLI.
- The CMake build has not been run locally since CMake was uninstalled
  at your request. CI covers it; I have never watched it work.

---

## 6. Where things live

| | |
|---|---|
| `src/libgb/` | the C99 core, no dependencies |
| `src/cli/`, `tools/` | the multicall launcher and five tools |
| `python/gabbro/io/rsf.py` | the second implementation, pure Python |
| `python/gabbro/flow/` | the flow engine (Phase 3, ahead of schedule) |
| `tests/io/crosscheck.py` | holds the two implementations against each other |
| `tests/io/test_properties.py` | `read(write(x)) == x` |
| `tests/flow/` | the 28 perturbation scenarios |
| `scripts/parity_in.py` | `gbin` against `sfin`, local only |
| `docs/adr/` | nine decisions, 0004 superseded by 0008 |

Decisions made this phase: **ADR 0006** (output compatibility),
**0007** (platforms), **0008** (flow engine, replacing 0004's
reasoning after measurement falsified all three of its arguments),
**0009** (pure-Python RSF).

---

## 7. If you approve

Phase 2 is the tool framework: `tool.toml`, codegen, and the remaining
Tier 1 tools. I would argue for doing §5.3 first regardless of which
phase it belongs to, because until the engine runs a real tool nothing
in this project is connected to anything else.

---

## 8. Review outcome (added 2026-08-26)

The review was conducted 2026-08-25/26: every command in sect. 2 and
sect. 3 was rerun and every claim reproduced, and then the checks were
attacked the way sect. 4 asks. The scepticism invited there paid out
in full.

### 8.1 The fourth vacuous check existed

Sect. 4 warned there might be a fourth check that could not fail.
There was, and it was the headline criterion: `parity_in.py` parsed
both tools' output through regexes that reduce any unmatched text to
the same empty skeleton, so two tools emitting *different nonempty
garbage* compared equal and scored 54/54. The earlier fix guarded
`empty == empty` and not `unparseable == unparseable`. A parse must
now be substantive (type line, element count, at least one axis) to
count as agreement. The real 54/54 was re-verified against all 54
parses individually and stands.

Two smaller findings from the same session: `gbin --json` emitted a
signed zero as the json integer `-0`, which every strict parser reads
back as `0`, the same bug class sect. 4 describes one layer further
out; and the crosscheck's axis tolerance could never catch it, since
`|0 - (-0.0)|` is zero under every tolerance. Both fixed, both now
regression-tested.

### 8.2 CI had never run

The claim in sect. 5.4 that "CI covers it" was weaker than written:
the phase 1 workflow had never executed at all. The last CI run
predated phase 1 entirely. The first real push failed three jobs, all
linux-only, all invisible to every local result on this page: the
flow job importing numpy through an eager package `__init__`, and
glibc rejecting the test suite's `realpath` use twice (a fortify
abort at -O2, a missing declaration under strict c99). A fourth
latent failure was found before it could fire: the inline ci tool-list
check's sed also matched the parameter tables, so its comparison
could never hold. All fixed; the workflow now runs green on both
platforms, and has been watched doing it.

### 8.3 What the criterion gained in defence

The gate's weakest property was that nothing would notice regression.
That is no longer true:

- `tests/io/synth.py` + `tests/io/golden/`: a committed synthetic
  corpus (every format, 3-D, the signed zero, non-finite tokens) with
  gbin's byte-exact reports, verified 9/9 against the reference
  binary before commit, compared on every push. Recording it measured
  something the real corpus never could: the reference prints `?` for
  infinite axis values. gbin now matches.
- The ci crosscheck reads the synthetic corpus too (196 checks, was
  116), with exact sign- and nan-aware comparison.
- `scripts/check_build_lists.py` holds every hand-written source list
  to every other copy, both directions, runnable locally.
- `make test` is now honest about its dependencies: the smoke fixture
  is pure shell, and the json checks skip out loud without python3.

### 8.4 Disposition of sect. 5

- **5.1, the wheel.** ADR 0009 accepted; the review recommended it
  and phase 2 proceeds on it. The session's own evidence argued for
  it: the property suite caught drift the crosscheck missed, which is
  a case for more independent checks, not for a binding.
- **5.2, the roadmap.** Phase 2 begins now, so the ordering deviation
  is closed rather than documented away: phase 3's engine was built
  early, phase 2 starts 2026-08-26, and this section is the record.
- **5.3, the integration gap.** Closed. `gabbro.flow.proc` turns a
  Task into a real command line; the engine has now run `dd` and `cp`
  against the built binaries, incremental rebuilds and `why` included,
  in a stdlib-only test that ci runs. Probing its failure path found
  a real bug: `dd` and `cp` accepted truncated binaries, exited 0,
  and propagated the corruption. The size check now lives in
  `gb_open_read`, once, so no tool can forget it.
- **5.4, the absences.** Now phase 2's scope: `tool.toml` codegen,
  the remaining Tier 1 tools, `.prov.json` and the `gb` verbs. The
  cmake build is no longer unwatched; it runs in ci on both platforms
  and has been observed passing.

### 8.5 Where the new things live

| | |
|---|---|
| `tests/io/synth.py`, `tests/io/golden/` | the synthetic corpus and baselines |
| `tests/io/golden.py` | the comparison, `--record`, `--reference` |
| `tests/flow/test_real_tool.py` | the engine driving real binaries |
| `python/gabbro/flow/proc.py` | describe() and ProcExecutor |
| `scripts/check_build_lists.py` | source lists held to each other |
| `make golden`, `make realtool` | the local entry points |

### 8.6 The display diverges deliberately (added 2026-09-03)

The maintainer ruled, in review of pet-peeves 16 and 17, that gabbro
never writes exponent notation and never shows fewer digits than a
file holds (ADR 0006, amendment of 2026-09-03). `gbin` now prints an
axis value with every digit of the stored token, positionally, where
`sfin` prints six with `%g`: `d2=0.0000001` and `o2=3.14159265`
where the reference shows `1e-07` and `3.14159`. `gbattr` and
`gbdisfil` print the same way. The exit condition "agrees with
`sfin`" is therefore met on values, to the six significant digits
the reference shows, which is what `scripts/parity_in.py` has always
scored as `fields agree` and always exited on; byte identity was a
bonus the script reported and is no longer expected. The maintainer's
words on the gate as first written: it was a mistake to hold a
display to a byte-for-byte match with the reference in the first
place. The goldens were re-recorded; one of nine changed, and only
in those two tokens.
