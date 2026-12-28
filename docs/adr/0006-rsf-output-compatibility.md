# ADR 0006: RSF output compatibility with m8r

**Status:** accepted
**Date:** 2026-08-17
**Deciders:** aaronjgirard
**Related:** ADR 0004 (flow engine), `docs/specs/rsf-v1.md`

Updated 2026-12-27 21:40 MST

## Context

`PLAN.md` sect. 11 item 9 asks: *is bit-compatible RSF output with m8r a
requirement for any downstream consumer?* The plan notes that a yes
"constrains float formatting in ASCII headers", and the decision has to
be made before the Phase 1 writer is coded, not after.

The question was under-specified, because "bit-compatible" can mean
three different things. Before deciding, we measured what the m8r writer
actually emits, by driving installed binaries as a black box
(`scripts/probe_m8r_formatting.sh`, no m8r source read, permitted under
`CLEANROOM.md` sect. 2). Findings are recorded in `docs/specs/rsf-v1.md`
sect. "Third pass"; the load-bearing ones:

- Header numeric tokens are formatted with C `%g` at default precision,
  that is **six significant digits**. `0.0041234567891234` is written as
  `0.00412346`.
- Header float values are held in **single precision**. `1e-45` comes
  back as `1.4013e-45`, the nearest float32 denormal, and `1e40`
  overflows float32, whereupon the parameter is rejected outright and
  the tool's default is used instead.
- Six significant digits is fewer than the nine needed to round-trip a
  float32 exactly. **The m8r header writer is itself lossy.**
- The header opens with a history line carrying the tool version, the
  working directory, `user@host`, and a wall-clock timestamp. The `in=`
  token carries an absolute `DATAPATH`-derived path.
- The reader accepts a tab-free, history-free, full-precision header
  written by hand, and reports it correctly through `sfin`.

## Decision

**Define compatibility as binary byte identity plus value equivalence.
Do not pursue byte-identical header text.**

Three levels, decided separately:

- **L1, binary byte identity: required.** For `native_*` and `xdr_*`,
  the bytes gabbro writes are byte-for-byte what m8r would write for the
  same array. This is the level that actually matters to a downstream
  consumer, and it is free.
- **L2, value equivalence: required.** Any m8r tool reading a gabbro
  file sees axis and header values identical to what gabbro intended,
  to float32 exactness. Verified by parity test, not assumed.
- **L3, header byte identity: rejected as a goal.**

Consequently, gabbro writes header floats using the **shortest decimal
representation that round-trips the value exactly** (`to_chars` /
Ryu-style; a trimmed `%.17g` is an acceptable fallback). For ordinary
values such as `0.004`, `0.1`, and `0`, this is byte-identical to m8r's
`%g` output anyway. It diverges only where m8r would have lost digits.

`ascii_float` binaries use the same shortest-round-trip tokens, laid out
eight per line with a trailing space before each newline, matching m8r's
layout so that diffs between the two align. Byte identity is not claimed
for this format, for the same precision reason.

gabbro does not emit an m8r-style history line (a prose command line
with a timestamp whose tokens parse as bindings). It emits its own
stamp, one prose line per tool that no reader parses as a binding
and that carries nothing from a clock (the amendment below;
`docs/specs/rsf-v1.md`, the gabbro history line). Provenance is
recorded in that stamp and in `.prov.json` (`PLAN.md` sect. 6.7).

## Why

**L3 is impossible, not merely expensive.** The history line embeds a
timestamp, a hostname, and a working directory. No writer can reproduce
another writer's header bytes when those bytes include when and where
the other writer ran. Adopting L3 as a requirement would have committed
Phase 1 to a criterion that cannot be met.

**Matching `%g` would break a stated invariant.** `PLAN.md` sect. 7.3
requires the property `read(write(x)) == x` for any axes and values,
tested with Hypothesis. Six significant digits cannot round-trip a
float32, let alone the `double` that `gb_axis` carries per sect. 4.2. To
imitate m8r's formatting we would have to write a value we cannot read
back. Fidelity to our own reader beats cosmetic similarity to m8r's
output.

**The divergence is safe in the direction that matters.** m8r parses our
longer tokens without complaint and rounds them to float32 on read, as
measured. So a gabbro file is readable by m8r, and a gabbro file read
back by gabbro is exact. The reverse direction, m8r file read by gabbro,
inherits whatever precision m8r already threw away; that loss is
upstream of us and nothing we write can recover it.

## Consequences

- `gb_axis.d` and `gb_axis.o` stay `double` in the C API. The writer
  formats from the double, not from a float32 narrowing.
- The Phase 1 writer needs a shortest-round-trip float formatter. In C99
  this is not free; `%.17g` plus a trim loop is the fallback, and the
  choice is an implementation detail behind one function.
- A parity check asserts that `sfin` and `sfattr` agree with `gbin`
  and `gbattr` on every file gabbro writes. Per `PLAN.md` sect. 5.5
  it is local-only, never in CI, with no committed fixtures: the
  check is `scripts/parity_in.py` against the local corpus, and the
  committed texts of `tests/io/golden.py` pin what `gbin` prints
  (there is no pytest marker; the tree carries no pytest suite).
- The Phase 1 exit criterion is unchanged. "`gbin` output agrees with
  `sfin` on 100% of the corpus" is a read-side criterion and is
  unaffected by this decision.
- Anyone who later produces a downstream consumer that genuinely needs
  L3 has to reopen this ADR, and will find that L3 is unreachable for
  the history line regardless.

## Amendment (2026-09-03): never exponent form

**Decided by:** aaronjgirard, in review of pet-peeve 16.

The shortest-round-trip rule above let the formatter pick the
exponent form when it was the shorter token: `1e-05`, `1e+20`. It
no longer does. gabbro writes every numeric token positionally
(`0.00001`, `100000000000000000000`), with the same fewest
significant digits that round-trip the value, in headers and in
`ascii_float` binaries alike, from both writers.

The reason is the one that motivated this ADR in the first place,
seen from the other side. The reference writer's `%g` costs a UTM
coordinate its metres and a fine sample interval its digits, and a
user who sees `5.12346e+05` in a header cannot tell what was lost.
A positional token with every digit present cannot mislead that
way. Longer columns for the rare tiny or huge value are a cost
worth paying; those values are rare.

The rule is asymmetric on purpose:

- **Reading stays lenient.** `1e-05` in a header written by the
  reference, or typed as a float parameter (`d1=1e-3`), is read as
  the value it names; a float parameter also takes an integer
  literal (`d1=1` is `1.0`). Nothing warns.
- **An integer parameter takes digits only.** `n1=1e2` and
  `n1=100.0` are refused at parse time, naming the value; an int is
  an int.
- **What a user typed is converted on the way to the header.**
  `put d1=1e-3` writes `d1=0.001`, silently: every tool writes
  numbers through the formatter, never by copying the text.

The displays follow, decided the same day: `gbin` prints an axis
value with every digit of the stored token, `gbattr` its statistics
with the nine digits a float32 needs in the text summary and the
full double in `--json`, and `gbdisfil` each float with the fewest
digits that name it, all positional, where each had printed six
digits with `%g`. This reopened the Phase 1 parity criterion,
which had been scored byte-identical against `sfin`; it is now
scored on values, to the six digits the reference shows, which is
what the parity script's `fields agree` level always measured and
exited on (`docs/phase-1-review.md` §8.6). The history line stamps
a parameter value the same way the header carries it, so `d1=1e-3`
typed is `d1:0.001` stamped; an inherited history line is never
re-rendered.

Showing every digit exposed one more thing: an origin a tool derives
in double arithmetic carries the arithmetic's noise (`pad beg1=20`
on `o1=0.2 d1=0.004` computed `0.12000000000000001`), and the writer
stored it faithfully. A derived axis value is now snapped to the
nearest 15-significant-digit decimal before it is stored
(`gb_snap`, used by `pad`, `window`, and `reverse`): one ulp of
drift goes, fifteen real digits stay, and a value the user typed is
never touched. The writer itself is unchanged, so `read(write(x))`
is still `x` for every double.

## Amendment (2026-12-27): a typed value is kept where converting it would drop digits

The maintainer's ruling of 2026-12-27, recorded 21:09 MST and
reworded 21:40 MST: "what a user typed is converted on the way to
the header" holds for the Rust core's `gb put` except where the
conversion would drop digits, which is where the decimal number typed
is not the one the formatter's token for its double spells. There the
typed token is kept, in the header and in the history line alike and
in the form typed, exponent form included:
`gb put --t0=1362117600.123456789` writes `t0=1362117600.123456789`
and not the formatter's `1362117600.1234567`, while a value whose
token spells the same number is converted as before (`0.50` is `0.5`,
`1e-3` is `0.001`). The rule is for a free key and an axis's own keys
are as they were. The C tool still converts every typed number: its
`put t0=1362117600.123456789` writes `t0=1362117600.1234567`.

## References

- `scripts/probe_m8r_formatting.sh`, the reproducible evidence base.
- `docs/specs/rsf-v1.md`, sect. "Third pass (2026-08-17, writer
  conventions)".
- `PLAN.md` sect. 4.1, sect. 4.2, sect. 5.5, sect. 7.3, sect. 11 item 9.
- `CLEANROOM.md` sect. 2 (black-box binary observation is permitted).
