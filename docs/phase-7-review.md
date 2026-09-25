# Phase 7 review: closed 2026-09-25

**Phase 7 is closed.** `PLAN.md` sect. 8 asks that the exit criterion
be demonstrably met and that a human review it; both hold as of
2026-09-25 12:39 MDT.

**The packet itself is not in this repository, by design.** ADR 0015's
exit says the run is "recorded in the review packet with hashes and
commands and committed nowhere", and the packet carries scratch paths,
hashes and timings from the maintainer's own runs. It lives beside the
run at `gabbro_wa_timing/phase-7-review.md`, sect. 1 to 10. This file
is the repository's record that the phase closed, and what it closed
on.

## The exit, in three clauses (ADR 0015)

| clause | verdict |
|---|---|
| the ambient-noise chain runs end to end under the flow engine on an open continuous dataset and produces a velocity map | **met** |
| CPU and GPU cross-correlation agree to a tolerance stated in the spec | **met** |
| the GPU correlator meets a roofline target measured against the correlator as built | **met** |

The first clause was the last to settle. The run was on the WA DNR
Horse Heaven Hills array, 144 stations by 1200 hourly windows, three
124 GB raw cubes, 119 tasks, through to a velocity map. The exit asks
for an *open* dataset, and that data is open, public with a DOI in
October 2026. The plan review's proposed amendment, moving the
open-data obligation to phase 8, is therefore not needed, and
`wa-dnr-reproduction.md` D2 is moot.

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
