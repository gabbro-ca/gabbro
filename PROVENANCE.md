# Provenance log

Running record of every external source consulted, per module. Updated
in the same PR as the code that consulted it. See `CLEANROOM.md`
section 2 for the list of permitted sources.

Format per entry:

```
### <module or file path>
- source:      <paper / spec / standard / repo (with license)>
- consulted:   <YYYY-MM-DD>
- by:          <contributor>
- what:        <what fact or method was extracted>
- copied?:     <no; or "yes, verbatim, under <license>, at path X">
```

---

## Phase 0

### PLAN.md
- source:    author's own design notes and legal reasoning
- consulted: 2026-07-09
- by:        aaronjgirard
- what:      full project plan; sections 1 (legal foundation) and 3
             (clean-room protocol) are the normative reference
- copied?:   no. this is original work.

### meta/project.toml, docs/adr/0001-name.md, docs/adr/0002-package-naming.md
- source:    PLAN.md sect. 2.4
- consulted: 2026-07-09
- what:      the naming decision (gabbro, gb prefix), the m7s/mauritius
             rejection reasoning, the one-brand naming policy
- copied?:   no. paraphrased from our own PLAN.md.

### docs/adr/0001-name.md registration status
- source:    USPTO Trademark Search (tmsearch.uspto.gov)
- consulted: 2026-07-09
- what:      three live registrations of "GABBRO" exist, all in
             unrelated classes (33 wine, 28 games/mountaineering,
             16 books). no live class-9 (software) or class-42
             (SaaS) mark. cleared for software use.
- copied?:   no, fact extraction (class numbers and goods listings
             are non-copyrightable facts).

### docs/adr/0003-github-org.md
- source:    GitHub public REST API, `gh api /users/gabbro`
- consulted: 2026-07-09
- what:      the `gabbro` slot is held by a dormant user account
             (id 4134672, last activity 2020, 1 public repo, no orgs).
             decided to use `gabbro-ca` as the org name while a
             support ticket for the dormant account is pending.
- copied?:   no.

### scripts/reserve_pypi_names.py
- source:    PLAN.md sect. 11.2, ADR 0002
- consulted: 2026-07-09
- what:      list of names to hold on pypi against squatting.
- copied?:   no. original work.
