# ADR 0079: gabbro takes on full-waveform inversion, in gabbro-inversion, on gabbro-wave's own engine

**Status:** accepted
**Date:** 2026-12-19 (the maintainer's rulings of 2026-12-18 and
2026-12-19)
**Deciders:** aaronjgirard
**Related:** ADR 0016 (the family, and FWI judged unlikely), ADR 0070
(phase 11, and the FWI gradient placed in gabbro-inversion), ADR 0014
(the sibling layout), ADR 0075 (outside engines run at arm's length),
`docs/design/dependency-policy.md`, `docs/design/gpu-device-story.md`

Updated 2026-12-23 23:15 MST

## Context

ADR 0016 recorded the maintainer's direction of 2026-09-13 that the
inversion work was unlikely to be full-waveform inversion. It kept
`gabbro-fwi` reserved and unused, and said FWI, if it is ever built,
belongs under `gabbro-inversion` unless a later decision separates
them. ADR 0070 then put "the FWI gradient once the adjoints exist" in
`gabbro-inversion`, beside TDBayes, behind gabbro-wave's engines.

Work on a 2-D active-source line has since shown the need. The line's
processing runs in gabbro's tools up to an FWI-ready gather. The
inversion itself runs on an outside engine built on a machine-learning
framework, and so do the misfit, the optimiser, the parametrisation,
the frequency staging and the checks of the result. None of that is
gabbro code, so none of it is held to the family's tests. Two
questions were put to the maintainer on 2026-12-18: whether gabbro
takes on FWI at all, and on which engine.

## Decision

**gabbro takes on FWI, in `gabbro-inversion`.** ADR 0016's placement
stands. `gabbro-fwi` stays reserved and unused: the maintainer chose
`gabbro-inversion` over a sibling of its own on 2026-12-19.

**The engine is gabbro-wave's own.** It is built from ADR 0070's
items 1 to 3: 2-D acoustic finite differences on the CPU, their CUDA
backend, and 2-D elastic velocity-stress with a free surface, each on
its gates. No engine built on a machine-learning framework, Deepwave
among them, is ever a dependency of the family. One may be run at
arm's length, as a black box, to cross-check gabbro-wave on the same
models, as the SPECFEM bridges are run (ADR 0075).

The project's rules decide it:

- **Minimal dependencies.** A framework such as PyTorch is larger than
  the whole family. gabbro-image's RTM needs gabbro-wave's engine
  anyway, so the FWI adds no engine of its own.
- **Reproducibility.** The CPU path is the reference, and the GPU
  path is held to it at `rtol=1e-4` (`docs/design/gpu-device-story.md`).
  A framework's GPU kernels are not repeatable run to run unless
  forced into deterministic modes.
- **Fast and smart computation, and usable docs.** The gradient is
  built from operators whose adjoints are written in the family:
  source injection, receiver sampling, and any filter or trace
  normalisation inside the misfit. A reader can check every one of
  them by the dot-product test.

**The order.** First gabbro-wave's items 1 to 3, begun on 2026-12-19
in a session of their own. Then, in `gabbro-inversion`:

1. the adjoint-state gradient, with the dot-product test and a
   finite-difference check of the gradient as its gates;
2. the misfit functions;
3. the optimiser;
4. the parametrisation;
5. multiscale frequency staging;
6. validation on synthetic models whose answers are known (a
   checkerboard recovered, and a model recovered from its own data).

*Amended 2026-12-23 23:15 MST, the maintainer's ruling of 2026-12-21 10:54 MST
(ADR 0070, amended the same day): the adjoint propagation that step 1
runs is not written here. It is written in `gabbro-wave`, beside the
forward loop it transposes, and its dot-product test is a gate there.
Step 1 here is the gradient built on it, and its gates stay here.
`gabbro-image` keeps
the dot-product test of the RTM operator.*

**1.0's promise is unchanged:** a passive and continuous processing
framework. No FWI item gates the release.

## Consequences

- ADR 0016's judgement that FWI is unlikely is superseded. Its
  placement of FWI under `gabbro-inversion`, and the reservation of
  `gabbro-fwi`, stand.
- `gabbro-inversion` holds two tracks, TDBayes and FWI. Its README
  names the second when the first FWI piece is built, not before.
- gabbro-wave's engines are designed from the first item so that
  their adjoints can be written: linear operators, and the source
  injection and the receiver sampling written as transposable pairs.
- Until gabbro's FWI exists, inversions run on outside engines stay
  outside the family. Nothing of them enters its tests, examples or
  docs.
