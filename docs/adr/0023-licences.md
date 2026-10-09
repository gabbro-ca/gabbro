# ADR 0023: Code is Apache-2.0 and documentation is CC-BY-4.0

**Status:** accepted
**Date:** 2026-07-23
**Deciders:** not named in the source; `8d15fea`, which landed both licences, is aaronjgirard's; confirmed by aaronjgirard on 2026-10-09 (ADR 0067)
**Related:** `PLAN.md` sect. 1.4 and sect. 11 items 1 and 12,
`LICENSE`, `LICENSE-docs`, `CLEANROOM.md` sect. 3, ADR 0017,
ADR 0024 (DCO and CLA)

Updated 2026-10-09 13:16 MDT

Backfilled on 2026-09-26 from `HISTORY.md` (the event of
2026-07-23, "LICENSE landed: Apache-2.0 for code, CC-BY-4.0 for
docs") and `PLAN.md` sect. 11 items 1 and 12, which carry the only
recorded reasoning.

## Context

The project exists because a copyleft dependency graph, not a file
format, fixed Madagascar's licence (`PLAN.md` sect. 1.4), so the code
licence had to be permissive. The question was which one.

`PLAN.md` sect. 11 put two licence questions to the maintainer
before phase 1. Item 1: "Apache-2.0 (recommended, patent grant) vs
BSD-3-Clause (simpler, symmetric with SU) vs MIT. If any corporate
sponsor may want to build proprietary derivatives, Apache-2.0 and a
CLA." Item 12: "CC-BY-4.0 (recommended, requires attribution) vs
CC0 (public domain, maximally reusable). CC-BY on docs plus
Apache-2.0 on code is the common pairing and is what SEG-adjacent
projects expect."

## Decision

Both recommendations were taken on 2026-07-23, the day phase 0
exited: `LICENSE` is Apache-2.0 for code and `LICENSE-docs` is
CC-BY-4.0 for documentation. Every source file carries
<!-- REUSE-IgnoreStart -->`SPDX-License-Identifier: Apache-2.0`<!-- REUSE-IgnoreEnd -->; Markdown under `docs/` and the
policy files at the root are covered by `LICENSE-docs` and carry no
per-file header (`CLEANROOM.md` sect. 3).

No ruling text survives beyond the `HISTORY.md` line and the commit.
The reasoning on record is the plan's one line per option: the
patent grant for Apache-2.0, attribution and the customary pairing
for CC-BY-4.0. We found no record that BSD-3-Clause, MIT or CC0 was
weighed further than that.

## Consequences

- Every contribution carries Apache-2.0's patent grant from its
  contributor. ADR 0017 depends on this: a tool derived from a CC-BY
  work carries the grant from the gabbro contributor alone.
- BSD-3-Clause's symmetry with Seismic Un*x is given up. A vendored
  SU file would keep its own licence under `third_party/su/`, with a
  `NOTICE` entry (`CLEANROOM.md` sect. 4).
- Reuse of the documentation requires attribution; CC0's
  unconditional reuse is ruled out. ADR 0017 keeps this split for
  gabbro's own releases while admitting CC-BY-4.0 as a source licence.
- Relicensing later needs every contributor's consent unless a CLA is
  in force (ADR 0024).
- The copyright holder in source headers stays "The gabbro authors"
  until counsel rules on ownership (`HISTORY.md`, 2026-09-04), and
  `PLAN.md` sect. 11 item 8 (who is counsel) is still open.

*Amended 2026-10-09 13:16 MDT: the maintainer confirmed Apache-2.0 for
the code and ruled that the work is his (ADR 0067). The copyright
holder in the headers, "The gabbro authors", is the list in
`AUTHORS`, and no longer waits on counsel's ruling on ownership; who
counsel is (`PLAN.md` sect. 11 item 8) is still open.*
