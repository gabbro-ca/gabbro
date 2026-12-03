# ADR 0026: The engine recognises an rsf header by its structure, never by the state of its binary

**Status:** accepted
**Date:** 2026-08-31
**Deciders:** the phase 3 gate's reviewer, not named in `docs/phase-3-review.md` sect. 8; the record is `e8c8aa1`, committed under aaronjgirard's sign-off
**Related:** `docs/phase-3-review.md` sect. 3.5, 5 item 1 and 8
item 1, `docs/phase-4-handoff.md` sect. 4, `PLAN.md` sect. 6.4,
ADR 0008 (the section "Reopened, 2026-09-25", finding 2.4)

Updated 2026-12-02 09:54 MST

Backfilled on 2026-09-26 from `docs/phase-3-review.md` sect. 8
item 1 and `docs/phase-4-handoff.md` sect. 4 ("The size-equality
trap").

## Context

The phase 3 adversarial suite found the engine hashing only the file
a task names, while an rsf file is two files: six attacks through the
binary were critical false negatives. The fix, `Cache.file_digest()`,
folds the binary a header's `in=` names into every input and output
digest. To do that it must first decide whether a file is a header,
and it cannot rely on a `.rsf` extension, which misses real headers
under other names. The packet's heuristic (at most 64 KB, printable
ascii, no inline separator, binds `in=`) could take a text file that
happened to bind `in=` for a header, an over-rebuild risk only.

## Decision

The heuristic stood for the gate, amended to tighten on structure:
a candidate must bind `n1` and `esize` or `data_format` alongside
`in=` (built in phase 4, adversarial scenarios a10 to a13). Since the
amendment of 2026-12-02 below, an axis and `in=` are enough.

A size-equality gate, in which the binary's bytes must equal the
product of the dimensions, was considered and rejected: a truncated
binary would fail the equality, declassify the header, and reopen the
false negative that scenarios a03 and a04 closed. The phase 4 handoff
made the rule general: "Classification may only ever tighten on
structure, never on binary state."

## Consequences

- A text input that is structurally a header costs at most an
  over-rebuild, never a stale result.
- A header whose binary is truncated or replaced is still a header,
  so the damage is caught through the folded binary's stat and hash
  rather than hidden by declassification. Scenario a13 is the tripwire
  against a future size check.
- Any new digest path must go through `Cache.file_digest()` or repeat
  its two-file treatment (`docs/phase-4-handoff.md` sect. 4).
- The 64 KB bound was itself a hole: a header over 64 KB was
  classified as self-contained and its binary never hashed. The
  external review of 2026-09-25 found it (finding 2.4) and the cap was
  raised to `GB_HDR_MAX`; ADR 0008's reopened section records it.
- Amended 2026-10-12: the one header grammar, `python/gabbro/header.py`,
  classifies on any axis key `n1` to `n9` beside `esize` or
  `data_format`, as the C reader does, so a header with `n2` and no
  `n1` is a header in both (the 2026-10-10 review, P2).
- Amended 2026-12-02 09:54 MST, on the maintainer's ruling of
  2026-12-01 on issue #164 (Joseph Capriotti's outside review of that
  day): the engine follows the readers. Both readers open a header
  that binds an axis and neither `esize` nor `data_format`, reading
  it as `native_float`, while the engine asked for one of the two
  and so left such a header's binary out of the task key, where a
  binary edited behind it read as up to date. An axis (`n1` to `n9`)
  and `in=` are now enough for `is_header`, and no reader refuses
  anything it reads. A text file that binds `in=` and no axis is
  still a header to none of them. Scenario a37 holds the binary edit,
  and `tests/flow/test_real_tool.py` holds the two readers and the
  engine to one answer for the same files. A file that already bound
  `esize` or `data_format` keys as before; a flow that reads a header
  with neither rebuilds what reads it once, since its key now folds
  the binary.
