# ADR 0032: The chunked store is Zarr v3, not HDF5

**Status:** accepted
**Date:** 2026-07-09 (the plan's recommendation), 2026-09-07 (built), 2026-09-08 (approved at the phase 6 gate)
**Deciders:** not recorded as a ruling on `PLAN.md` sect. 11 item 5; the plan named Zarr v3 in its phase 6 entry, and aaronjgirard approved the phase 6 gate that built it
**Related:** `PLAN.md` sect. 4.4, sect. 8 (phase 6) and sect. 11
item 5, `docs/specs/chunkstore-v1.md`,
`docs/design/dependency-policy.md` (Zarr v3),
`docs/phase-6-review.md` sect. 3.5 and 8

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `PLAN.md` sect. 4.4, the phase 6
entry of `PLAN.md` sect. 8, and `docs/phase-6-review.md`. `PLAN.md`
sect. 7.5.4 names "the Zarr-vs-HDF5 choice" as one that must have an
ADR.

## Context

RSF's flat binary "is excellent for pipes and terrible for: random
chunk access, compression, cloud object stores, and concurrent
writes from a SLURM array" (`PLAN.md` sect. 4.4). The plan called for
a second backend behind a `Store` interface, named two candidates,
"Zarr v3 (MIT) or HDF5 (BSD-3 via h5py)", and listed the choice among
the decisions the human must make (sect. 11 item 5).

## Decision

Zarr v3. The reasoning on record is the plan's one sentence:
"Recommendation: Zarr v3. HDF5's parallel story requires MPI-IO and
its C library is a maintenance burden."

The plan's phase 6 entry named "`ChunkStore` on Zarr v3" from its
first draft (2026-07-09). Phase 6 built it on 2026-09-07 as one Zarr
v3 array per cube through zarr-python 3 (`docs/specs/chunkstore-v1.md`),
and the maintainer approved the gate on 2026-09-08.

We found no record that HDF5 was re-examined after the plan was
written, or that sect. 11 item 5 was answered as a question in its
own right. The decision was taken by building what the plan named,
and the recorded reasoning is thin.

## Consequences

- zarr-python 3 (MIT) is an optional extra, imported only by
  `io/zarr_store.py`, so the core works without it.
- The store holds what RSF cannot (float64, 64-bit integers), which is
  where the SEG-Y sample formats the RSF conversion refuses go.
- There is no HDF5 reader or writer. HDF5-based formats, such as the
  vendor DAS formats `docs/design/ecosystem-interop.md` mentions,
  reach gabbro, if at all, through other libraries.
- Pipes still force RSF (`PLAN.md` sect. 4.4).
