# ADR 0070: Phase 11 opens beside phase 10, acoustic first

**Status:** accepted, amended by ADR 0082 (2026-12-21)
**Date:** 2026-10-30
**Deciders:** aaronjgirard
**Related:** ADR 0015 (phase 11 placed after 1.0), ADR 0014 and
ADR 0016 (the sibling family), ADR 0031 (the imaging deferral),
ADR 0069 (the two-team protocol, accepted 2026-12-03), `PLAN.md` sect. 5.4 and
sect. 8, `docs/design/overthrust-model-pin.md`,
`docs/design/cwp-cteam-audit.md`, `docs/phase-10-handoff.md`

Updated 2026-12-23 23:15 MST

## Context

ADR 0015 placed the wave and imaging work after 1.0 so that the
release would not wait on kernels the codebase did not need to be
useful. On 2026-10-30 the finishing phases stand thus: phase 8 closed
by ruling that day; phase 9 built and checked on every push, public
when the maintainer says so; phase 10 unopened, and most of its
items are the maintainer's own actions (counsel, PyPI, conda-forge,
the org, the offers) rather than code. Holding phase 11 behind them
would idle the build work on decisions only one person can make.

The maintainer's rulings of 2026-10-30: close phase 8; wait on
phase 9; get phase 10 done; take the recommended order for phase 11
and run it, "eventually all need to go forward".

## Decision

**Phase 11 opens on 2026-10-30 beside phase 10**, the way phase 9
opened beside phase 8 on 2026-10-09. ADR 0015's placement is
superseded in that one respect; its substance stands: **1.0's promise
is unchanged**, a passive and continuous processing framework, and
no phase 11 item gates the release. `gabbro-wave` and `gabbro-image`
ship as 1.x siblings.

**Order inside phase 11.** Modelling, in `gabbro-wave`:

1. 2-D acoustic finite differences on the CPU. Gates: the
   homogeneous-medium analytic solution, a measured convergence
   order, the absorbing boundary's reflection coefficient,
   reciprocity; the core's `wavelet` tool supplies the source.
2. The CUDA backend of the same tool, one tool with two backends as
   `gabbro-passive` does it, held to the CPU path at `rtol=1e-4`.
3. 2-D elastic velocity-stress with a free surface. Gates: Lamb's
   problem against its analytic solution, and a layer over a
   half-space against a reflectivity reference.
4. 3-D acoustic and elastic; domain decomposition only where the
   Overthrust runs demand it (ADR 0039 settled the partition pattern
   for `xcorr`).
5. Topography through the mimetic fully-staggered-grid line, last:
   the largest specification and the most dependent on the
   literature.

Imaging, in `gabbro-image`: RTM 2-D on the acoustic engine, the
dot-product test as its first gate and a point diffractor its
second, with the Marmousi check run by hand once the day it first
produces an image (ADR 0015); then RTM 3-D and the Overthrust gate;
the small Kirchhoff for QC contemplated in ADR 0031; ETRI after RTM,
since it shares the elastic engine and the imaging condition.
Inversion, in `gabbro-inversion`: LSRTM and the FWI gradient once
the adjoints exist, beside the TDBayes track already recorded there.

*Amended 2026-12-20 11:03 MST, the maintainer's ruling of 2026-12-20, which places
what the order above did not name
(`docs/design/wave-suite.md` sect. 2 says where the record holds
each):*

- *Attenuation, the viscoelastic line of Powell (2017): after item 4
  and before item 5, so that it is written once for the 2-D and the
  3-D tools; sooner, as an addition to the 2-D elastic tool, only
  if the FWI work of ADR 0079 asks for it.*
- *The double absorbing boundary of the same thesis: with item 5, on
  the fully staggered grid, gated against the measured reflection of
  the layer the tools have.*
- *The plane-wave encode and inject tools (Young, 2022, CWP-990):
  after RTM 2-D and before RTM 3-D, since encoding is what makes
  the 3-D runs affordable in shots.*
- *The extended imaging condition: part of ETRI's specification.*
- *One-way migration: last in `gabbro-image`, after ETRI. It shares
  nothing with the finite-difference engines and no part of the
  exit needs it.*

*Amended 2026-12-21 09:48 MST, the maintainer's word of 2026-12-21 (issue #522),
which puts post-stack time migration first in `gabbro-image`:*

- *Post-stack time migration of a 2-D stack goes ahead of RTM 2-D,
  since a stack in time needs no wave engine and does not wait for
  `gabbro-wave`: phase shift (Gazdag, 1978) first, then Kirchhoff
  time migration, then Stolt (1978). `gabbro-image`'s
  `docs/specs/time-migration-v1.md` holds their specification.*

*Amended 2026-12-21 11:56 MST, the maintainer's rulings of 2026-12-21 (ADR 0082): the small Kirchhoff for QC above is that Kirchhoff time migration. LSRTM goes to `gabbro-image`, right after RTM 2-D and ahead of the plane-wave tools and RTM 3-D, and not to `gabbro-inversion`, which keeps the FWI gradient beside TDBayes. Kirchhoff depth migration goes to `gabbro-image` too, not yet placed in the order.*

*Amended 2026-12-23 23:15 MST, the maintainer's four rulings of 2026-12-21 10:54 MST,
made while `gabbro-wave` built what the adjoints need from items 1 to 3
(a free surface and velocity receivers for `acoustic2d`, pressure and
stress receivers for `elastic2d`, wavefield snapshots for both, and a
double-precision build):*

- *A writer session may read the merged documents of step 0's re-pin
  on the core's `main` (`docs/design/cwp-cteam-audit.md` as pinned at
  `b355e42`, and `docs/design/wave-suite.md` sect. 2.3), and never the
  reader's notes, drafts or branches.*
- *Item 4 is two new tools in `gabbro-wave`, `acoustic3d` and
  `elastic3d`, sharing `src/wave` with the 2-D tools, which stay as
  they are.*
- *The adjoint propagation is written in `gabbro-wave`, beside the
  forward loop it transposes, and its dot-product test is a gate
  there. `gabbro-image` keeps the dot-product test of the RTM
  operator, and `gabbro-inversion` the FWI gradient (ADR 0079).*
- *The adjusted free-surface stencils of Kristek and others (2002) go
  into `elastic2d` after the five additions above and before
  `elastic3d`, at order 4 only.*

**Method.** The literature first, as `PLAN.md` sect. 8 says; the
reader-team specifications of ADR 0069 once it is accepted, for what
the literature does not say. Until it is accepted, no session opens
`CWP_CTEAM` for phase 11 beyond filenames and headers. (ADR 0069 was
accepted on 2026-12-03, with each author's consent on record in
place of its institutional licence; noted here 2026-12-03 14:56 MST.)

**Step 0 of the phase**, before any specification: re-pin
`docs/design/cwp-cteam-audit.md` at `3678185` and scan what moved
since `6811150` (`hsethi/`, 162 files; `yikang/`; `yidan/`; the
`jshragge/` modesep and vsgstack additions; the restored
`cwp_gpu/kernelwfld3dgpu.cu`), headers and filenames only;
`docs/design/wave-suite.md` as the landing map, the counterpart of
`passive-suite.md`; `docs/phase-11-handoff.md` as the next agent's
prompt.

**Exit, unchanged:** RTM on the SEG/EAGE Overthrust model meets the
criterion of `docs/design/overthrust-model-pin.md`; the GPU kernel
reaches 60 percent of a measured roofline on an A100 or H100; CPU and
GPU agree to `rtol=1e-4`. The roofline number needs Wendian; the
RTX 4000 is enough for 2-D development.

## Consequences

- `gabbro-wave` and `gabbro-image` are scaffolded now, on the ADR
  0014 layout (the core pinned at a tag, the core the tooling's one
  home). Their PyPI names are already reserved.
  *Amended 2026-11-09 13:09 MST: scaffolded that day, not on
  2026-10-30 (gabbro-wave 0eae401, gabbro-image ad4ccdf, both pinned
  at pin-2026-10-20); the GitHub repositories follow on the
  maintainer's word.*
- Two phases run at once, 10 and 11, in different trees for the most
  part; where they meet (the core's release tag), the shared-tree
  rule of 2026-09-06 binds.
- The phase 10 release gate on `CLAUDE.md` (`PLAN.md` sect. 8, "both
  repos") now has to cover every repository of the family that
  carries one, five rather than two. `docs/phase-10-handoff.md`
  records it; the maintainer confirms.
- Release messaging says what ADR 0015 asked it to say, and may add
  that modelling and imaging are in progress as siblings.
