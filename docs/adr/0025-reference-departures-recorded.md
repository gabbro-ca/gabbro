# ADR 0025: The tools keep their deliberate departures from the reference, and `docs/m8r-differences.md` records each one

**Status:** accepted
**Date:** 2026-08-28
**Deciders:** the phase 2 gate's reviewer, not named in `docs/phase-2-review.md` sect. 8; the record is `c9052b5`, committed under aaronjgirard's sign-off
**Related:** `docs/phase-2-review.md` sect. 5 and 8,
`docs/m8r-differences.md`, `docs/design/pet-peeves.md`,
`PLAN.md` sect. 5.1, 5.2 and 5.5, ADR 0006

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-2-review.md` sect. 5 (the
nine departures as argued) and sect. 8 (the ruling on each).

## Context

Phase 2 built the 25 Tier 1 tools. Where a reference binary behaved
in a way the author judged unsafe, or where `PLAN.md` sect. 5.1 was
read loosely, the tool departed, and the gate packet listed nine
such departures "in the order you should care". A ported script
meets every one of them, so the question was not only whether each
stands but where a porting user finds them.

## Decision

The gate ruled on all nine at one sitting on 2026-08-28.

- **Upheld.** Multi-input tools (`cat`, `add`, `interleave`) read
  stdin only where `-` names it, because auto-including a piped stdin
  makes a forgotten redirect a silent extra input (item 4). Defaults
  that differ from the reference stand (item 5). Strictness the
  reference lacks stands: `put` refuses to resize, and `window`,
  `pad` and `cut` refuse out-of-range selections the reference
  answers with corrupt headers (item 6). `noise` keeps its own seeded
  generator, since matching the reference sample for sample would
  require reading its source, which the clean room forbids (item 7).
  `headermath` stays a redesign (item 9). Per-tool `_params.h`
  parsers stay deferred until a consumer wants one (item 3).
- **Overturned.** `math`'s expression is `output=`, as tradition has
  it, with `expr=` a synonym (item 1). `--help` ends with the
  generated parameter reference, the plan's literal reading (item 2).
- **Amended.** Bash completions stand, and fish is removed from
  `PLAN.md` sect. 5.1 outright rather than deferred (item 8).
- **Where they are recorded.** Item 5's ruling asked for the
  documentation, and `docs/m8r-differences.md` became the record of
  every deliberate behavioural difference, one entry each, for anyone
  porting a pipeline.

## Consequences

- Every deliberate difference from the reference gets an entry in
  `docs/m8r-differences.md`, which describes each entry as "a
  deliberate decision, recorded here so nothing surprises silently".
  Later phases kept the rule: the phase 5 handoff (sect. 2) asks for a
  line there wherever a tool's grammar or behaviour differs, and a
  pet-peeve row when the difference is a refusal of something the
  reference quietly accepted.
- Ported pipelines need edits (a `-` for stdin, an explicit `which=`
  for `reverse`), and the porting user is told so rather than
  surprised.
- Item 6's line, refuse rather than write a plausible wrong file,
  became a standing rule for every later tool ("Refuse before
  writing", `docs/phase-5-handoff.md` sect. 4).
- Item 1 did not stay settled: `math` has taken `result=` for its
  expression since the maintainer's ruling of 2026-09-06
  (`docs/phase-5-review.md` sect. 3.4), and `docs/m8r-differences.md`
  carries the current grammar.
