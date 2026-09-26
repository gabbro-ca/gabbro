# ADR 0048: A trusted input may be fingerprinted by its stat alone, never read, while content stays the default

**Status:** accepted
**Date:** 2026-09-17
**Deciders:** aaronjgirard
**Related:** `docs/phase-7-plan-review.md` sect. 2 item 6 ("D-hash"),
sect. 3 and sect. 4, `PLAN.md` sect. 6.4 and sect. 10 (the hashing
risk), ADR 0008 (the section "Reopened, 2026-09-25", finding 2.3),
ADR 0011 (amendment of 2026-09-26)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/phase-7-plan-review.md` sect. 2
item 6 ("Decision for the maintainer (D-hash)", "Ruled 2026-09-17:
accepted") and the sect. 6.4 amendment accepted the same day.

## Context

`PLAN.md` sect. 10 rates "Hashing hundreds of GB makes the flow
engine unusable" high likelihood, high impact, and it showed up. A
trusted `fetch` of the three raw WA DNR cubes read all 373 GB once to
fingerprint them, because the engine follows an rsf header to its
binary so that a binary edited behind a header never reads as
current. At the cluster's 400 MB/s that is a quarter of an hour of
planning before the first task, once per workdir. `trust` meant
"never rehashed after the first time", not "never read".

## Decision

The plan review's recommendation, accepted on 2026-09-17: add a
stat-only first fingerprint for trusted inputs, the user having
declared the data immutable, and leave the default as it is; "a wrong
trust is the user's statement". `fetch(..., trust='stat')` and
`gb plan --trust-by stat` digest path, size and mtime and never read
the file; content stays the default. `PLAN.md` sect. 6.4 carries the
rule.

## Consequences

- Planning over hundreds of gigabytes of trusted raw data costs one
  stat per file, and the engine never reads the file. A later edit
  goes unseen until a verification pass re-stats it, and an edit that
  keeps path, size and mtime goes unseen even then.
- The trust is the user's declaration, as the fetch docstring already
  said; the engine does not second-guess it.
- Later amendments sharpened the edge. Since the external review of
  2026-09-25 (finding 2.3), `--verify=hash` beats trust: a
  content-trusted input is rehashed and a stat-trusted one re-stat'ed,
  still never read (`PLAN.md` sect. 6.4). ADR 0011's amendment of
  2026-09-26 covers a trusted input the sbatch worker read afresh.
