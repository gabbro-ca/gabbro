# ADR 0027: The flow engine draws its graphs on stdout and never writes a picture file

**Status:** accepted
**Date:** 2026-08-31
**Deciders:** the phase 3 gate's reviewer, not named in `docs/phase-3-review.md` sect. 8; the record is `e8c8aa1`, committed under aaronjgirard's sign-off
**Related:** `docs/phase-3-review.md` sect. 5 item 5 and sect. 8
item 5, `docs/phase-4-handoff.md` sect. 4 and 5 item 1,
`docs/phase-6-handoff.md` sect. 2, `PLAN.md` sect. 6.6, ADR 0010
(addendum, `gb lineage`)

Updated 2026-09-26 11:05 MDT

Backfilled on 2026-09-26 from `docs/phase-3-review.md` sect. 8
item 5 ("Amended, twice, and the packet's proposal is dead") and the
rule as the phase 4 handoff restated it.

## Context

`PLAN.md` sect. 6.6 calls `gb plan --dot | dot -Tsvg` "the single
most useful debugging tool you will ship". Phase 3 shipped only
`--json`, and the packet proposed generating picture files.

## Decision

The reviewer rejected generated picture files outright, on the two
grounds the review records: orphaned files across many runs, and
notebook-detection magic. Visualization is text on stdout:

- `gb plan --tree`, an ascii DAG with the rebuild cause on each line
  (`gb why` woven into the picture);
- `--boxy`, a layered box rendering that degrades by wrapping a layer
  when it outgrows the terminal;
- `--dot`, a stdout-only escape hatch for whoever has graphviz.

"Nothing ever writes a file." `--tree` and `--boxy` were ruled step 1
of phase 4 "because long flows are expected".

## Consequences

- A user who wants an image pipes `--dot` into their own graphviz. The
  engine owns no image formats, no output paths, and no cleanup of
  pictures.
- `gb lineage` and `gbin --tree|--boxy|--dot` reuse the same
  renderers under the same rule (ADR 0010 addendum).
- The rule is about the engine. Plots are the one place a picture file
  is the product (`docs/phase-6-handoff.md` sect. 2), so the plot tools
  write files.
- The phase 4 handoff phrased the rule as "`gb plan` never writes a
  file". The internal review of 2026-09-26 (E19,
  `docs/design/critic-review-2026-09-26.md` sect. 9) found that
  `gb plan` does write into the cache, absorbing pending records and
  inserting fingerprint rows; whether the rule names the cache
  directory as its one exception is a ruling still pending.

## Amendment, 2026-09-26 11:05 MDT: the cache directory is the one place `gb plan` writes

Ruled by the maintainer (`docs/design/critic-review-2026-09-26.md`
sect. 9a item 3, E19): the rule names the work directory's cache
(`.gabbro/`, or `--workdir`) as its one exception. `gb plan` absorbs
the pending records cluster workers leave there, consuming them, and
inserts fingerprint rows into `cache.db`; it writes nothing else, no
picture, no sidecar, nothing in the flow directory outside the cache.
Absorbing stays, because a read-only plan would report queued work
that has completed as missing. `tests/flow/test_slurm.py` holds the
rule: the flow directory, less the work directory, is byte for byte
the same after a plan that absorbs, under `.gabbro/` and under
`--workdir`.
