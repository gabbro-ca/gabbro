# Phase 7 review: closed 2026-09-25

Updated 2026-09-25 20:40 MDT

**Phase 7 is closed.** `PLAN.md` sect. 8 asks that the exit criterion
be demonstrably met and that a human review it; both hold as of
2026-09-25 12:39 MDT.

**The packet itself is not in this repository, by design.** The exit
says the run is "recorded in the review packet with hashes and
commands and committed nowhere", and the packet carries scratch
paths, per-run notes and 226 MB of comparison cubes from the
maintainer's own runs. It lives beside the run at
`gabbro_wa_timing/phase-7-review.md`, sect. 1 to 10. **What a
reviewer needs from it is committed:** `docs/phase-7-evidence.md`
carries the runs, the output digests, the comparison numbers, the
commands, and a digest manifest of every packet file, so the packet
a reader is handed can be shown to be the one the phase closed on.

## The exit, in three clauses (`PLAN.md` sect. 8 as amended 2026-09-17)

| clause | verdict |
|---|---|
| the ambient-noise chain (QC, correlation, stacking, dispersion, picking, tomography) runs end to end under the flow engine on a real continuous array dataset and produces a velocity map, recorded in the review packet with hashes and commands and committed nowhere | **met** |
| CPU and GPU cross-correlation agree to a tolerance stated in the spec | **met** |
| the GPU correlator meets a roofline target stated against a measured roofline for the correlator as built | **met** |

The first clause was the last to settle. The run was on the WA DNR
Horse Heaven Hills array, 144 stations by 1200 hourly windows, three
124 GB raw cubes, 119 tasks, through to a velocity map, three full
runs with identical output digests and a fourth under the slurm
executor (`docs/phase-7-evidence.md` sect. 2). That is a real
continuous array dataset, which is what the amended clause asks for.

**A correction, 2026-09-25 20:40 MDT.** The version of this file signed at 12:39
quoted ADR 0015's original wording, "an open continuous dataset",
marked it met because the data will be public with a DOI in October
2026, and called the plan review's amendment "not needed". That was
wrong on the record in two ways, both named by the external review
of 2026-09-25 (`docs/design/critic-review-2026-09-25.md`, 1.3): the
amendment to "a real continuous array dataset" had already been
applied to `PLAN.md` sect. 8 on 2026-09-17, so the closure quoted a
clause the plan no longer carried; and the data is not open today
(`wa-dnr-reproduction.md` sect. 3, redistribution to be confirmed
with the principal investigator). The phase was judged, and is
judged, on the amended clause, which the data meets now; the
October DOI makes the same run citable and is the phase 8 nightly
example's business, not this closure's. The maintainer ruled on
2026-09-25 to rewrite this file to say so and to commit the hashed
summary. `wa-dnr-reproduction.md` D2 (an open subset) stays moot
for a different reason: the whole dataset becomes public.

Retired with it: the II.COCO and II.KAPI GSN pair, which three
documents carried as the fallback candidate. Two stations is one path
and a velocity map needs crossing paths; `tomography-v1.md` R7 said so
already.

## What the phase produced

Registry 67 core tools, 56 at the phase's opening. Sibling
`gabbro-passive`: `xcorr`, `hvsr`, `ellipticity`, cpu and cuda
backends. Four specs written before their code (`qc-chain-v1.md`,
`surface-wave-v1.md`, `two-station-v1.md`, `tomography-v1.md`), and
the `CWP_CTEAM` audit complete for everything the phase named.

## What had to be repaired before it could be signed

ADRs 0018, 0019 and 0020 stood "proposed" while their code sat in
`main`, and all three cite `tests/flow/test_slurm.py`. That suite was
failing five runs in six. The cause was not in the suite: `load_flow`
ran a flow file through importlib's `SourceFileLoader`, which
validates its `__pycache__` entry by source mtime and size, so a flow
edited without changing its size and re-run inside one second executed
the **previous** flow and nothing replanned. That is sect. 6.4's
release-blocking silently-stale failure, reached above the engine
rather than inside it, which is why the adversarial suite could not
see it. `load_flow` now compiles the source itself, the behaviour is
anchored in `tests/flow/test_cli.py`, and the anchor is verified to
fail without the fix.

The three ADRs were accepted after that, not before. Their green was
not meaningful until it.

## Carried into phase 8, none blocking

- The debt in the packet's sect. 6.
- `tomography-v1.md` D7 (the weight rule), the default estimator, and
  the low-frequency cut.
- Raised and undecided: `surface-wave-v1.md` D6 and D7,
  `xcorr-v1.md` sect. 11 item 6.
- Seven authorship offers owed and unsent
  (`docs/design/authorship-offers.md`); Ahmed Ahmed's is accepted.
- The `oracle/` SPECFEM decks of `m8r_specfem2d`, verdict C, to be
  replaced rather than abandoned if that bridge is built.

Phase 8 is narrative documentation and reproducible examples. Its
first reproducible example is this chain on an open dataset, nightly,
which the October DOI makes citable.
