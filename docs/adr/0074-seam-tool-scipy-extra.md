# ADR 0074: A seam tool that needs a sparse direct solver may import SciPy, as an optional extra it names

**Status:** accepted, as proposed
**Date:** 2026-11-16 (proposed), 2026-11-17 09:43 MST (accepted)
**Deciders:** aaronjgirard
**Amends:** ADR 0046 (the python seam, numpy-only at runtime)
**Related:** `docs/specs/noise-synthetics-v1.md` sect. 3 and D2,
`docs/design/dependency-policy.md` (NumPy and SciPy, BSD-3, approved),
`pyproject.toml` (the zarr and plot extras), ADR 0032

Updated 2026-11-17 09:43 MST

## Context

ADR 0046 admits a registry tool that hands its work to the python
package through the seam when the algorithm is a translation whose
value is in staying close to its source, or is sparse linear algebra,
and makes such a tool numpy-only at runtime. `raytomo` met that rule
with an iterative solver written on numpy.

`membrane` (`docs/specs/noise-synthetics-v1.md` sect. 3) solves the 2D
Helmholtz equation with a perfectly matched layer, once per frequency,
for a point source at every station: about 1800 right-hand sides on
up to 1.1 million unknowns at the Kilauea array's highest frequency.
An iterative solver does not converge usefully on that indefinite,
complex operator without a preconditioner that is itself a direct
factorisation; a factor once and many solves is the method. numpy has
no sparse matrix and no sparse factorisation, and a dense or banded
one written on numpy costs hours per frequency where the sparse LU
costs minutes (the D1 log: 248 s for the 1812 solves at 1.6 Hz). The
stencil's dispersion correction also needs $J_0$, which numpy lacks.

SciPy is BSD-3 and already on the approved list of
`docs/design/dependency-policy.md`; it is not a dependency of the
package. The package has two optional extras imported by one module
each and refused out loud elsewhere: zarr (`io/zarr_store.py`) and
matplotlib (`plot/`).

## Decision

**A seam tool may import SciPy when it needs a sparse direct solver,
and only then.** The import sits inside the tool's module, in the
function that needs it; the tool refuses with a line naming the extra
when scipy is absent; the extra is `sim` in `pyproject.toml`
(`pip install gabbro[sim]`); every `[[example]]` that runs the tool
says `needs = ["scipy"]`, and its reference tests skip out loud
without it, as the zarr suite does. The package's runtime dependency
stays numpy alone.

The first and, for now, only such tool is `membrane`. The other five
tools of the same spec are numpy only.

## Consequences

- `pip install gabbro` runs every tool but `membrane`; `membrane`
  says what to install.
- ci's python environments that run `test_reference.py` and
  `test_examples.py` need scipy for `membrane`'s checks to run rather
  than skip; where they lack it the skips are counted.
- A second tool that wants scipy for anything but a sparse direct
  solve is a new decision, not this one.
- If the maintainer places `membrane` in `gabbro-wave` instead (the
  spec's D1), this ADR moves with it as that sibling's dependency
  rule and ADR 0046 stands unamended.
