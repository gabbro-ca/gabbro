# ADR 0030: One `gb run` or `gb clean` at a time per flow, held by a lock file that names its holder

**Status:** accepted
**Date:** 2026-09-03
**Deciders:** aaronjgirard
**Related:** `docs/design/pet-peeves.md` rows 15 and 18,
`HISTORY.md` (2026-09-03), `docs/phase-5-handoff.md` sect. 1,
`docs/getting-started.md`, ADR 0011 (amendment of 2026-09-26)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `HISTORY.md` (2026-09-03, "Ruled in
review of pet-peeves 15 and 16: a second gb run on one flow is
refused (a lock file naming the holder)") and `docs/design/pet-peeves.md`
row 15.

## Context

Two runs on one flow at once race on the cache (pet-peeve 15). The
engine's design keeps one writer to the cache, on the driving thread
(ADR 0011).

## Decision

Ruled in review of pet-peeves 15 and 16 on 2026-09-03: `gb run` and
`gb clean` take `.gabbro/run.lock`, which records host, pid, start
time, and command; a second run or clean is refused and names the
first. A dead holder on the same host is taken over; one on another
host is honoured until the file is removed by hand.

The race is the whole of the recorded reasoning.

## Consequences

- Two runs of one flow cannot overlap; flows in different directories
  are unaffected.
- A holder that died on another host leaves a lock that a person
  must remove by hand.
- The lock covers the submission window only. Under `--executor
  slurm` the jobs outlive it, which is why a second submission while
  the first was queued resubmitted everything (pet-peeve 18); ADR
  0011's amendment of 2026-09-26 addresses that by reading the queue.
- The internal review of 2026-09-26 found a race in the takeover
  (`HISTORY.md`, 2026-09-26).
