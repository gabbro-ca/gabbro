# ADR 0006: RSF output compatibility with m8r

**Status:** accepted
**Date:** 2026-08-17
**Deciders:** aaronjgirard
**Related:** ADR 0004 (flow engine), `docs/specs/rsf-v1.md`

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

**Define compatibility as payload byte identity plus value equivalence.
Do not pursue byte-identical header text.**

Three levels, decided separately:

- **L1, payload byte identity: required.** For `native_*` and `xdr_*`,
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

`ascii_float` payloads use the same shortest-round-trip tokens, laid out
eight per line with a trailing space before each newline, matching m8r's
layout so that diffs between the two align. Byte identity is not claimed
for this format, for the same precision reason.

gabbro does not emit an m8r-style history line. Provenance is recorded
in gabbro's own keys and in `.prov.json` (`PLAN.md` sect. 6.7).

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
- A parity test asserts that `sfin` and `sfattr` agree with `gbin` and
  `gbattr` on every file gabbro writes. Per `PLAN.md` sect. 5.5 these
  are `@pytest.mark.parity`, local-only, never in CI, no committed
  fixtures.
- The Phase 1 exit criterion is unchanged. "`gbin` output agrees with
  `sfin` on 100% of the corpus" is a read-side criterion and is
  unaffected by this decision.
- Anyone who later produces a downstream consumer that genuinely needs
  L3 has to reopen this ADR, and will find that L3 is unreachable for
  the history line regardless.

## References

- `scripts/probe_m8r_formatting.sh`, the reproducible evidence base.
- `docs/specs/rsf-v1.md`, sect. "Third pass (2026-08-17, writer
  conventions)".
- `PLAN.md` sect. 4.1, sect. 4.2, sect. 5.5, sect. 7.3, sect. 11 item 9.
- `CLEANROOM.md` sect. 2 (black-box binary observation is permitted).
