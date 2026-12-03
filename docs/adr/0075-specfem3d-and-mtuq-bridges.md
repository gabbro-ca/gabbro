# ADR 0075: SPECFEM3D and MTUQ are run at arm's length through python bridges in the core

**Status:** accepted, as proposed
**Date:** 2026-11-16 (proposed), 2026-11-17 09:43 MST (accepted)
**Deciders:** aaronjgirard
**Related:** `docs/specs/specfem3d-bridge-v1.md`, `docs/specs/sac-v1.md`,
`docs/design/dependency-policy.md` (the SPECFEM and MTUQ rows),
ADR 0014 to ADR 0016 (placement), ADR 0070 (phase 11),
`docs/design/cwp-cteam-audit.md` (the `m8r_specfem2d/` section)

Updated 2026-12-02 10:16 MST

## Context

The moment tensors of the Kilauea onset paper (Nature Geoscience,
in preparation) come from Green's functions computed by SPECFEM3D
Cartesian in a 3D model and inverted by MTUQ through the maintainer's
r3_mt chain. On 2026-11-16 the maintainer asked for every tool of his
Kilauea papers to be in gabbro, and ruled for this step: "we can
absolutely just run SPECFEM and bring the results in. Just have the
python call it."

Two licences shape the answer. SPECFEM3D is GPL-3.0: the dependency
policy already lets a user's own installation run as a separate
program, with gabbro writing the files it reads. MTUQ is
BSD-2-Clause, but it imports ObsPy, which is LGPL-3.0 and barred as a
dependency; so a gabbro module that imports MTUQ would carry ObsPy
in by the back door.

Three homes were possible. `gabbro-wave` (ADR 0070) is the home of
the finite-difference engines gabbro writes itself; a bridge to an
outside engine holds no kernel and no device code. `gabbro-inversion`
is the home of gabbro's own inversions; the MTUQ bridge inverts
nothing. The core holds the CPU python tools and the format readers,
and the bridges are mostly format work: decks and seismograms in, RSF
out, SAC for MTUQ.

## Decision

1. **Both programs run at arm's length.** gabbro writes their input
   files, runs them as separate processes from the user's own
   installation (`SPECFEM_BIN` and `SPECFEM_LAUNCH`; `MTUQ_PYTHON` and
   `MTUQ_HOME`), and reads their output back as RSF. Nothing of either
   is linked, vendored, bundled or imported, and no gabbro module
   imports MTUQ or ObsPy.
2. **The bridges live in the core** as a python package,
   `gabbro.bridge` (`specfem3d`, `mtuq`, `geodesy`), with a SAC reader
   and writer in `gabbro.io.sac`, numpy only. They are a python API
   for flows, not registry tools, until the maintainer asks for tools.
3. **SPECFEM's parameter files are patched, never authored**: the
   user's own `Par_file` and `Mesh_Par_file` templates are changed key
   by key, and a template that lacks a key is refused. gabbro ships
   no SPECFEM text.
4. **The MTUQ driver is the user's.** The bridge runs any driver that
   meets the contract of `docs/specs/specfem3d-bridge-v1.md` sect. 7;
   the maintainer's r3_mt chain is the one the paper uses.

## Consequences

- The paper's moment tensors are computed through gabbro: model,
  deck, solver runs, import, export, inversion and posterior are each
  a task of one flow, with the outside programs as tools the flow
  calls.
- A user needs their own SPECFEM3D build and their own MTUQ
  environment; the bridges refuse, before anything runs, an
  installation they cannot resolve.
- The core's dependency set is unchanged (numpy).
- A native gabbro moment-tensor inversion (the r3_mt engine without
  MTUQ's processing, which is numpy) remains possible later; it
  would replace the driver, not the bridge's Green's functions.
- Ahmed Ahmed's SPECFEM2D bridge could join as
  `gabbro.bridge.specfem2d` once his Apache-2.0 grant of 2026-09-24
  (the audit) is in the files themselves; nothing of it is copied
  here.
- If the maintainer prefers `gabbro-wave`, the package moves whole:
  it imports nothing of the core but `gabbro.io`.

## Note, 2026-12-02 10:16 MST: the survey mode

The SPECFEM3D bridge gains a survey mode (`docs/specs/specfem3d-bridge-v1.md`
sect. 11): one source, its wavelet and receivers over a marine or a
land model, ported from Ahmed M. Ahmed's `sem3d_bridge` (Apache-2.0,
its `LICENSE` and `NOTICE` in `third_party/sem3d_bridge/`) on the
maintainer's ruling of 2026-12-02 (issue #194). It is one 3-D bridge,
not two: the code is `python/gabbro/bridge/specfem3d_survey.py`, a
file of its own for its provenance line, and its names are reached
from `gabbro.bridge.specfem3d`. Decisions 1 to 3 hold for it as they
stand: the solver runs from the user's installation through the same
`Install`, `run_mesher` and `run_solver`, and the user's own
`Par_file` and `Mesh_Par_file` are patched; the package's two
SPECFEM3D templates are not carried.
