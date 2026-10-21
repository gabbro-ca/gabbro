# Maintainer attestation: Madagascar exposure, self-authored programs, ownership

Updated 2026-10-20 22:04 MDT

**Status: signed by Aaron Girard, 2026-09-25 20:40 MDT.** Drafted by the agent
from the maintainer's rulings of 2026-09-25 in response to the
external review's sect. 1.1 (`docs/design/critic-review-2026-09-25.md`);
the maintainer confirmed the factual sentence in sect. 1 and directed
that it be signed in the same session. This is the record
`CONTRIBUTING.md` sect. 2 asks for.

## 1. Exposure, in the form CONTRIBUTING.md sect. 2 prescribes

> I have written programs against the Madagascar API (`rsf.h`) within
> the last 12 months, and read programs of my own that do the same:
> the `hvsr_DRHO` port of 2026-05-07 and the eleven WA DNR programs
> (`docs/design/wa-dnr-reproduction.md`). I have not read the
> implementation of Madagascar's library (`librsf`, `api/`) or the
> source of programs other than my own in that window. My
> contributions cover every part of this tree, `src/libgb/` and
> `python/gabbro/io/rsf*` included. The reading above is of the API's
> parameter vocabulary, which `CLEANROOM.md` sect. 2 permits, and of
> my own code, which sect. 2 below rules on.
>
> Aaron Girard, 2026-09-25

## 2. Ruling: a Madagascar program the maintainer wrote himself is clean

An `M*.c` program the maintainer wrote himself is clean and may be
read, by him and by the agent. Rule 2 of the CWP_CTEAM audit
(`docs/design/cwp-cteam-audit.md`) flags the *shape* of a Madagascar
user program so that an upstream author's file is not read before
its provenance is known; it does not make the maintainer's own
programs against that API a derivative of the library, and reading
them is reading his own work. Recorded as audit rule 4 on
2026-09-25. It resolves the contradiction the review named: the
hvsr port's reading of `Mhvsr.c`, `Mhvsr_gpu.c` and `Mhvsr_env.c`
was permitted, and the audit's `A, crosses` rows for them stand.

The ruling covers the maintainer's own programs only. Another
author's `M*.c` is flagged as before, and the `cullenyoung/` reading
of 2026-09-14 stays recorded as it is in the audit.

## 3. Ownership: the maintainer's position

A program the maintainer wrote and never published is owned by him
and is put to gabbro. The projects and manuscripts that used it are
cited only where necessary.

This is the maintainer's position, recorded so that it is on the
record before any public release. It does not close the question
`HISTORY.md` carries ("copyright holder stays The gabbro authors
until counsel rules on ownership") or the audit's finding that work
done at the Center for Wave Phenomena may belong to the Center; the
source headers keep "Copyright 2026 The gabbro authors" and the CLA
stays not in force until counsel rules. What counsel is asked is
narrower for it: whether unpublished programs written by the
maintainer at CWP are his to grant, which is the claim above.

## 4. What this file does not settle

- The hvsr provenance headers in `gabbro-passive/tools/hvsr/*` name
  the CC-BY upstream document, which was never fetched, and not the
  maintainer's programs, which were read. Under sect. 2 the honest
  header names both; queued in the review triage (batch 3).
- Whether the m8r `--help` text may be read: three documents
  disagree (`CLEANROOM.md`, `PLAN.md` sect. 1.2, the phase 2
  handoff). Not ruled here.

## Addendum 2026-10-09 13:16 MDT

The maintainer ruled on ownership on 2026-10-09: the work is his, and
the code is Apache-2.0 (ADR 0067). Sect. 3's position is now the
project's ruling. The copyright holder in the headers, "The gabbro
authors", is the list in `AUTHORS`, and the hold "until counsel rules
on ownership" is lifted. The text above is left as it was signed.

## Addendum 2026-10-20 22:04 MDT

The maintainer stated on 2026-10-20 that `MdetrendSpline.c`, one of
the eleven WA DNR programs sect. 1 names, is Jeffrey Shragge's alone,
as its byline says, and that he read it. Sect. 1 is corrected
accordingly: ten of the eleven are programs of the maintainer's own,
and the eleventh, a program of Shragge's against the Madagascar API,
is an exception to its statement that he read no program other than
his own in that window. It is not a reading of Madagascar's library,
and sect. 2's ruling, which covers the maintainer's own programs
only, does not clear it. Shragge is the co-maintainer (ADR 0005).
`tools/detrend/` takes from the program only what
`docs/specs/chain-tools-v1.md` records of it, what it does and the
parameters the deliverable ran it with, and the audit rules the
program C (`docs/design/cwp-cteam-audit.md`, the section of
2026-10-20 13:27 MDT and its amendment of 2026-10-20 22:04 MDT).
The text above is left as it was signed.
