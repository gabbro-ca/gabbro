# ADR 0036: An authorship offer follows access to an external author's unpublished work, not the name of a header field

**Status:** accepted; amended 2026-11-30 (the timing clause ruled, two acknowledgments, the third and fourth authors)
**Date:** 2026-09-11 (the rule), 2026-09-14 (the trigger ruled, the timing clause provisional)
**Deciders:** aaronjgirard
**Related:** `docs/design/cwp-cteam-audit.md` ("Authorship" and its
two rulings of 2026-09-14), `docs/design/authorship-offers.md`,
`docs/design/passive-suite.md` sect. 1, `CLEANROOM.md` sect. 3,
ADR 0035

Updated 2026-11-30 23:05 MST

*Amended 2026-11-30 23:05 MST, the maintainer's rulings of 2026-11-30, the day
before the first public release. (1) The provisional timing clause of
the Decision is ruled the other way: an offer follows work that is
done, so a tool that is not written brings no offer yet, and the
person is taken up again when it is written (Pels, Davis, Oren and
Powell today). (2) Young and Pandey are acknowledged in the paper and
made no offer. (3) Ahmed M. Ahmed, who accepted on 2026-09-25, is the
third author, after the two maintainers, and Daniel R. H. O'Connell,
offered and accepted on 2026-11-30 for the HVSR code the HVSR tool was
built from, is the fourth. The
trigger below stands as the test of who is considered at all;
`docs/design/authorship-offers.md` holds where each person stands.*

Backfilled on 2026-09-26 from `docs/design/cwp-cteam-audit.md`,
"Authorship", "RULING 2026-09-14: what triggers an offer" and
"RULING 2026-09-14, provisional: the paper-timing conflict".

## Context

The Seismica software report is drafted outside this repository. The
maintainer's rule of 2026-09-11 attached an authorship offer to every
provenance header naming an external upstream author: offers are
opt-in, a declined offer becomes an acknowledgment, and authors are
ordered with direct committers first by lines added, then ported-from
authors by the line count of the tools whose provenance names them.

The audit's literature route then exposed a gap: a tool written from
the papers emits an `Algorithm:` line rather than a `Provenance:`
line, so it named people and triggered nothing, even where their
unpublished code sat in the tree.

## Decision

The maintainer's ruling of 2026-09-14: "the trigger is access to
unpublished work, not the name of the header field."

| situation | offer |
|---|---|
| `Provenance:` line names an external author | yes |
| `Algorithm:` line, and we held that author's unpublished code | yes |
| `Algorithm:` line, published literature at arm's length | no, citation only |

The test for the middle row is factual: is that author's unpublished
code in the tree gabbro's maintainers hold? If yes, the offer is owed
even when nothing was copied and the files are never opened, since
measuring by reading would deny an offer to exactly the authors whose
directories are too m8r-contaminated to open.

Provisional, on the maintainer's own qualification: the offer follows
committed intent, not merged code, so a tool with an accepted spec
naming an upstream author counts at submission even where its port is
unwritten. The reason given is that the alternative defers people to
a second paper that may never be written; it is to be revisited when
the first offer comes back.

## Consequences

- Citing published literature carries no authorship claim, however
  central the paper; the maintainers' own work triggers nothing.
- Offers are the maintainer's to send and block no code.
  `docs/design/authorship-offers.md` holds their state; the audit
  holds the rules.
- Relicensing consent is a separate question asked in the same
  conversation (ADR 0035).
