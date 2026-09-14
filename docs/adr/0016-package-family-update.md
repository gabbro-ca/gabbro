# ADR 0016: The package family gains `gabbro-passive` and `gabbro-inversion`

**Status:** accepted
**Date:** 2026-09-13
**Deciders:** aaronjgirard
**Related:** ADR 0002 (package naming), ADR 0014 (phase 7 repos),
ADR 0015 (phase split), `scripts/reserve_pypi_names.py`

## Context

ADR 0002 set the naming rule (one brand, boring descriptive
suffixes) and listed the family as `gabbro`, `gabbro-plot`,
`gabbro-wave`, `gabbro-image`, and `gabbro-fwi`. Two names have
since been required that the list does not carry:

- ADR 0014 introduced `gabbro-passive` for the GPU interferometry
  and HVSR kernels, and required its PyPI name reserved before
  scaffolding. ADR 0015 makes it the first sibling built.
- The maintainer's directive of 2026-09-13: the inversion work is
  unlikely to be full-waveform inversion. The intended direction
  is Bayesian, specifically the trans-dimensional family that is
  standard for surface-wave dispersion inversion and therefore
  sits directly downstream of phase 7's dispersion picks.
  `gabbro-fwi` names a method the project may never implement.

## Decision

**The family is seven names.** ADR 0002's naming rule is
unchanged; only its list is extended.

- Core: `gabbro`
- Plotting: `gabbro-plot`
- Wave modeling: `gabbro-wave`
- Imaging / migration: `gabbro-image`
- Passive-seismic GPU kernels: `gabbro-passive`
- Inversion, Bayesian and deterministic: `gabbro-inversion`
- Full-waveform inversion: `gabbro-fwi`

**`gabbro-inversion` is the intended home** for the inversion
work, including the straight-ray tomography that phase 7's ANT
chain ends on, should that outgrow a core registry tool.

**`gabbro-fwi` stays reserved and unused.** Holding it costs one
placeholder upload and denies the name to a squatter sitting
adjacent to the brand. It carries no commitment that FWI is ever
implemented. If it is, it belongs under `gabbro-inversion` unless
a later decision separates them.

`scripts/reserve_pypi_names.py` is the list of record for what is
held, and is kept in sync with this ADR rather than with ADR
0002's original five.

## Consequences

- Two placeholder uploads, `gabbro-passive` and
  `gabbro-inversion`, both built by the script and both names
  confirmed free on 2026-09-13.
- A new project cannot be created with a project-scoped PyPI
  token; the first upload of each name needs an account-scoped
  token, narrowed afterwards. This is what the script's step 1
  and step 4 already describe.
- The script emits PEP 639 `License-Expression` metadata, which
  needs twine 7 or newer. Twine 6.2.0 rejects it as a malformed
  field.
- ADR 0002 is extended, not superseded. Its reasoning, one brand
  and descriptive suffixes rather than a mineral family, is why
  both new names look the way they do.
