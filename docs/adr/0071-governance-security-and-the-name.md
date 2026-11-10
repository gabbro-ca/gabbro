# ADR 0071: Governance, security reporting, and the name

**Status:** accepted by aaronjgirard; jshragge to confirm
**Date:** 2026-11-09
**Deciders:** aaronjgirard
**Related:** ADR 0001 (the name), ADR 0005 (the maintainers), ADR
0067 (ownership), `PLAN.md` sect. 11 item 7, `docs/phase-10-handoff.md`
sect. 3.1 item 5, `GOVERNANCE.md`, `SECURITY.md`, `TRADEMARK.md`

Updated 2026-11-09 17:51 MST

## Context

`PLAN.md` sect. 11 item 7 asked for a governance model "before there
are contributors, not after", and `CONTRIBUTING.md` sect. 5 read "Not
yet decided", the repository owner arbitrating merges. In practice
the tree has run one way since July: the maintainer rules, and an ADR
records the ruling. Phase 10 item 5 asks for that practice written
down, a private route for vulnerability reports before the
repositories go public, and a statement of what use of the name and
the artwork is permitted.

## Decision

The maintainer took the recommended terms on 2026-11-09 ("take your
recs"), to be discussed with Jeffrey Shragge.

- **Governance.** The two maintainers of ADR 0005 decide together,
  and an ADR records each decision about what the project is. When
  they disagree, Aaron Girard decides. A maintainer joins or leaves
  with both maintainers' agreement, as ADR 0005 already requires. The
  model is reviewed when three people outside the maintainers
  contribute regularly.
- **Security.** Reports come through GitHub's private vulnerability
  reporting, switched on for each repository when it is made public;
  there is no public security email. Only the latest release receives
  fixes. A report is acknowledged within 7 days.
- **The name and the artwork.** Aaron Girard holds the name and the
  hero artwork, unregistered (ADR 0001, ADR 0067). Anyone may use the
  name to refer to the project. A modified version that is
  distributed takes another name. The artwork may not serve as
  another project's logo.

## Consequences

- `GOVERNANCE.md`, `SECURITY.md` and `TRADEMARK.md` at the root say
  the above; `CONTRIBUTING.md` sect. 5 points to them, and `PLAN.md`
  sect. 11 item 7 is answered.
- `scripts/check_hardcoded_name.py` allows the three files, as the
  policy files at the root that ADR 0001 allows.
- Turning on private vulnerability reporting joins the maintainer's
  go-public steps (`docs/phase-10-handoff.md` sect. 3.2 already lists
  it).
- Until Jeffrey Shragge confirms, the status above says so; his
  confirmation, or a change he asks for, is an addendum here.
