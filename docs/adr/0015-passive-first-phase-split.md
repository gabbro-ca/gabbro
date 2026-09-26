# ADR 0015: Phase 7 splits: the passive and GPU work leads, the wave and imaging work follows

Updated 2026-09-26 10:44 MDT

**Status:** accepted
**Date:** 2026-09-13
**Deciders:** aaronjgirard
**Related:** ADR 0014 (phase 7 repos), `docs/design/passive-suite.md`,
`docs/design/overthrust-model-pin.md`, PLAN.md sect. 5.4 and
sect. 8, `docs/phase-7-handoff.md`

## Context

PLAN sect. 5.4 drafted phase 7 as the heavy-kernel phase: FD
modeling, then RTM, with CUDA backends and MPI where warranted.
The passive suite became committed scope later (the maintainer's
directive of 2026-09-10, mapped in `docs/design/passive-suite.md`)
and was appended as a parallel work stream inside the same phase,
explicitly interleavable and explicitly not blocking the FD line.

That ordering no longer matches what gabbro is. The project's
centre of mass is passive and continuous data: the test-data
ruling of 2026-09-08 names continuous and ambient/passive as the
corpus, the DASCore interop is continuous-data shaped, and the
maintainer's own datasets are the verification anchors. Forward
modeling and RTM are not the point of this codebase; they are a
capability it should eventually have.

The maintainer's directive of 2026-09-13: lead with the passive
work, GPU cross-correlation first, then ANT and HVSR, and pause
the forward-modeling and imaging line.

A single phase cannot express that. Phase 7's exit bundles RTM
reproducing an image, a GPU kernel at 60 percent of roofline on
an A100/H100, CPU/GPU agreement at rtol 1e-4, and the
ambient-noise chain running end to end. Pausing the imaging half
leaves an exit that cannot be met however well the passive half
goes.

## Decision

**Phase 7 becomes the passive and GPU phase. The wave and imaging
work becomes phase 11, after 1.0.** Phases 8, 9, and 10 (narrative
documentation, the website, and the 1.0 release) are untouched and
keep their numbers.

The placement follows from what gabbro is. If the centre of mass is
passive and continuous data, then 1.0 ships that framework, and FD
modeling, RTM, and ETRI are 1.x capability work. Putting them before
1.0 would hold the release behind kernels the codebase does not need
in order to be useful, and would renumber three finishing phases to
do it.

### Phase 7, restated

The QC and preprocessing chain, CPU and GPU cross-correlation,
correlation post-processing, dispersion transforms and pickers,
HVSR, and straight-ray tomography. CPU programs land as core
registry tools through `tool.toml` and codegen; the GPU kernels
land in `gabbro-passive`, which ADR 0014 already established and
which is now the first sibling repo to be scaffolded rather than
the third.

**Exit:** the ambient-noise chain (QC, correlation, stacking,
dispersion, picking, tomography) runs end to end under the flow
engine on an open continuous dataset and produces a velocity map;
CPU and GPU cross-correlation agree to a tolerance stated in the
spec; and the GPU correlator meets a roofline target stated per
kernel class (see Consequences).

### Phase 11, carried forward unchanged in substance

2D/3D acoustic and elastic FD modeling with absorbing boundaries
in `gabbro-wave`; RTM and ETRI in `gabbro-image`; CUDA backends;
MPI domain decomposition where warranted.

**Exit:** RTM on the SEG/EAGE Overthrust model meets the imaging
criterion of `docs/design/overthrust-model-pin.md`; the GPU
kernel reaches 60 percent of roofline on an A100/H100; CPU and
GPU agree to rtol 1e-4.

`gabbro-wave` and `gabbro-image` are not scaffolded until phase 11
opens. Their PyPI names stay reserved meanwhile.

## Consequences

- **The CWP_CTEAM provenance audit moves onto the critical path.**
  It was a prerequisite for work that sat fifth in phase 7's
  order; it is now the only thing between the project and its
  first phase 7 commit, because every program the new phase 7
  names lives in that tree. Nothing crosses until it is recorded
  in `docs/design/`.
- **The CUDA toolkit install stops being deferrable.** It was
  deferred on 2026-09-13 until phase 7 started, on the reasoning
  that the toolkit version should follow what the kernels target.
  The kernels phase 7 targets are now the correlators, so the
  install proceeds. CI will not see `nvcc` until
  `/usr/local/cuda/bin` enters the runner's pinned `.path`.
- **The 8 GB RTX 4000 fits this phase better than it fitted the
  old one.** Compute 7.5 with 8 GB was a real limit for 3D FD;
  for windowed cross-correlation development it is adequate, and
  the local-GPU directive of 2026-09-13 is satisfied without the
  cluster. Any roofline number still needs Wendian.
- **One roofline number does not span both phases.** FD stencils
  are low arithmetic intensity and bandwidth-bound, where 60
  percent is a meaningful bar. Time-domain correlation over many
  station pairs is high arithmetic intensity and behaves closer
  to a batched GEMM; the FFT route is bound differently again.
  Phase 7 states its own target against a measured roofline for
  the correlator as built, and does not inherit phase 11's number.
- **The Overthrust pin holds and gains value.** The canonical AWS
  bucket is already dead; deferring imaging lengthens the gap
  before first use, which is an argument for having pinned early,
  not against it. The hashes are recorded in
  `docs/design/overthrust-model-pin.md`.
- **Marmousi is settled as a non-gating check.** It is run once,
  by hand, the day RTM first produces an image, to catch the
  shared-discretization blind spot that arises when `gabbro-wave`
  models the data and `gabbro-image` migrates it with the same
  scheme. It is not in any exit criterion and never runs in ci.
  Overthrust remains the gate.
- Phase 8 is untouched, and its ANT-chain example now follows the
  phase that produces it, which is the more natural order. Its
  "ADRs backfilled for every decision made in Phases 0 through 7"
  requirement is unaffected, since phase 7 still precedes it.
- **1.0 no longer implies a modeling or imaging capability.** That
  is the substantive half of this decision and should be stated
  plainly in any release messaging: gabbro 1.0 is a passive and
  continuous processing framework.

## Addendum (2026-09-26 10:44 MDT): the exit's dataset

The exit above says "an open continuous dataset". `PLAN.md` sect. 8
was amended on 2026-09-17, and ADR 0047 records the exit as met on
a real continuous array dataset, with the same flow on open data as
phase 8's first example. This ADR's exit text is kept as it was
decided; ADR 0047 is the record that stands. Found by the ADR
backfill of 2026-09-26 (`docs/adr/backfill-2026-09-26.md`).
