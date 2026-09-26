# ADR 0035: The maintainer's `CWP_CTEAM` tree may be ported, file by file, after a provenance audit

**Status:** accepted
**Date:** 2026-09-10 (the ruling), 2026-09-11 (the attestation), 2026-09-13 and 2026-09-14 (the audit's rules)
**Deciders:** aaronjgirard
**Related:** `docs/design/passive-suite.md` sect. 1,
`docs/design/cwp-cteam-audit.md` (preamble, rules 1 to 3),
`docs/phase-7-handoff.md` sect. 1, `CLEANROOM.md` sect. 1 and 2,
ADR 0015, ADR 0017, ADR 0036 (authorship offers)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/design/passive-suite.md` sect. 1
("The ruling and its limits"), the rules at the head of
`docs/design/cwp-cteam-audit.md`, and the standing rulings of
`docs/phase-7-handoff.md` sect. 1.

## Context

The passive processing the maintainer wrote at the Center for Wave
Phenomena lives in `~/CWP_CTEAM`, an unpublished tree of 817 source
files whose programs call the Madagascar API (`rsf.h`), and every
program phase 7 names lives in it (ADR 0015). Reading Madagascar
source breaches the clean room (`CLEANROOM.md` sect. 1), and a spot
check found two files in the tree carrying the University of Texas
at Austin copyright header that Madagascar uses. Not every directory
in the tree is the maintainer's.

## Decision

The maintainer's directive of 2026-09-10: "the codes in
`~/CWP_CTEAM` are not published, so gabbro can pull from them without
worrying about m8r." `docs/design/passive-suite.md` reads it as "his own
unpublished authorship is his to relicense under Apache-2.0, and
reading it does not breach the clean room the way reading Madagascar
source would", and bounds it with four limits: files carrying
Madagascar's header, other authors' directories, `hvsr/`'s upstream,
and vendored third-party blobs. His attestation of 2026-09-11 reads
the UT Austin headers as pasted boilerplate on code he wrote from
scratch, and sets the expectation without replacing the audit ("we
will need to go through each one when it is time").

Nothing crosses until a per-file audit records a verdict, under
rules settled from 2026-09-13 to 2026-09-14:

1. A header grep over the whole tree runs first, and a file it flags
   as a declared Madagascar derivative stays unread by any agent
   until an attestation for that file is on record.
2. An `M*.c` program that includes `rsf.h` and carries no licence
   text is flagged on the same footing (amended 2026-09-14): absence
   of a header is absence of evidence.
3. Relicensing consent and the authorship offer are separate
   questions, recorded per upstream author.

The walkthrough is live, the maintainer attesting file by file in
the session (2026-09-13), and copyright notices in the tree "are not
evidence of dates, ownership, or order" (standing ruling 2026-09-14).

## Consequences

- The audit became phase 7's critical path (ADR 0015). Its outcome
  for everything phase 7 names: every stream took the literature
  route, and nothing crossed from the tree except the HVSR core,
  admitted as CC-BY-4.0 by ADR 0017.
- Flagged files stay unread even where reading one would be
  convenient; the literature route bypasses them.
- Another author's directory needs that author's consent on record;
  the maintainer cannot give it for them.
- A later rule belongs to phase 8, not to this backfill: the
  maintainer's ruling of 2026-09-25 that an `M*.c` program he wrote
  himself is clean and may be read (audit rule 4,
  `docs/design/maintainer-attestation.md`).
