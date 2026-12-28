# The wave suite: modelling, imaging and inversion on finite differences

Updated 2026-12-24 12:24 MST

Written 2026-12-20 09:27 MST as part of step 0 of phase 11 (ADR 0070), the
counterpart of `passive-suite.md`: the map of where each wave and
imaging capability goes, in which sibling, by which route, and in
what state.

**Who wrote it, and what that limits.** A writer session under
ADR 0069, the one that built items 1 to 3 in `gabbro-wave`. It did not
open `~/CWP_CTEAM`, so everything here about that tree is taken from
`docs/design/cwp-cteam-audit.md` as pinned at `6811150` and from the
ADRs, and is cited to them. Step 0 has three parts, and this document
is one. `docs/phase-11-handoff.md` is the second. The third, the
re-pin of the audit at `3678185` and the scan of what moved since
`6811150`, is a reader's work. It was done on 2026-12-20, at `3678185`
and then at `b355e42` (#585, merged 2026-12-21), and sect. 2.3 holds
its rows (noted 2026-12-24 02:00 MST).

## TL;DR

- Phase 11 runs beside phase 10 (ADR 0070). Nothing in it gates 1.0,
  and 1.0's promise is unchanged (ADR 0015).
- Three siblings: `gabbro-wave` models, `gabbro-image` images on
  `gabbro-wave`'s engines, `gabbro-inversion` inverts on them
  (ADR 0016, ADR 0079).
- **No wave or imaging code crosses from the tree.** The 62 files
  that declare a Madagascar derivation are every FD and migration
  kernel in it (the audit's first-pass scan). The capability is
  rebuilt from the literature, and from a reader's specification
  where the literature does not say (ADR 0069).
- Items 1 to 3 of ADR 0070 are built from the literature alone, each
  on its gates: `acoustic2d` and `elastic2d`, each with a cpu and a
  cuda backend, all merged into `gabbro-wave`'s `main`
  (gabbro-wave#4 to #9), with the five additions the adjoints need
  (gabbro-wave#10 to #14). Sect. 3 says which.
- Step 0's re-pin is done (sect. 2.3). Before item 4: the Kristek
  stencils in `elastic2d` (sect. 6).

## 1. The rulings that bind

- **ADR 0015**: 1.0 is a passive and continuous processing
  framework; modelling and imaging are 1.x siblings.
- **ADR 0070**: phase 11 opened on 2026-10-30 beside phase 10, with
  the order of work sect. 3 follows, and the exit of sect. 5.
- **ADR 0069** (accepted 2026-12-03): two roles that no session,
  person or context ever holds together. A reader opens the tree and
  writes a functional specification with no code in it; a reviewer
  checks it; a writer implements from the specification and the
  literature and never sees the tree. A writer session that has seen
  the tree is closed and its work discarded. Madagascar's own source
  stays unread by everyone, readers included (`CLEANROOM.md` sect. 1).
- **ADR 0079** (2026-12-19): full-waveform inversion is built in
  `gabbro-inversion` on `gabbro-wave`'s own engines. An outside
  engine may be run at arm's length to cross-check, never depended
  on (ADR 0075).
- **ADR 0031**: a small Kirchhoff migration for QC belongs with the
  imaging work.
- **ADR 0082** (2026-12-21): all migration and imaging go to
  `gabbro-image`, post-stack time migration, Kirchhoff depth
  migration and LSRTM included. Time migration comes first there,
  ahead of RTM 2-D, since a stack in time needs no wave engine, and
  its Kirchhoff is the small Kirchhoff for QC of ADR 0031. LSRTM comes
  right after RTM 2-D. ADR 0031's hold is lifted in full.
- **The maintainer's ruling of 2026-12-19**: step 0 was waived for
  items 1 to 3, which were written from the literature, and is due
  before item 4. Both specifications in `gabbro-wave` record the
  waiver.
- Another author's original work in the tree crosses only with that
  author's consent on record (ADR 0035, and ADR 0069 as accepted),
  and after the first public release (ADR 0067, addendum of
  2026-12-03).

## 2. Inventory

What the tree is recorded to hold, by capability. Each entry names
where the audit records it; nothing here was read from the tree.

### 2.1 Barred as code, wanted as capability

| capability | where the audit records it | the route |
|---|---|---|
| Elastic FD modelling, the `ewefd*` family | among the 62 declared derivatives (`cwp_gpu` 30, `coren` 17, `adesh` 11, `claude` 4; "The first-pass scan") | the literature first (Virieux, Levander and the papers `gabbro-wave`'s specifications cite); a reader's specification for what the group's programs do that the literature does not say |
| Elastic time-reverse imaging, the `efdtri*` family and ETRI | "Clean-room hazard, do not read"; barred at any price as code | the literature the audit pins: Pels, Shragge and Girard (2026), and the 2024 paper the audit names beside it ("Pels (2026) is time-reverse imaging, not dispersion") |
| One-way wave-equation migration, the `wem*` and `pwem*` families | among the 62 declared derivatives | the literature; a reader's specification if the group's programs are wanted as the model of behaviour |
| Viscoelastic and elastic FD with the double absorbing boundary, standard and fully staggered grids, orders 2 and 4 | `cameron/`, flagged and held, bodies unread | Powell (2017), M.Phil. thesis, University of Western Australia, which the audit identifies and holds. The audit corrects its own earlier gloss: `ndab` is the boundary's width in grid points, not a damping coefficient |
| Plane-wave source and receiver encoding, and injection onto the grid | `cullenyoung/`; verdict of 2026-09-14, reimplement from CWP-990 | Young (2022), CWP-990. The audit already states what phase 11 builds: an encode tool and an inject tool, each with its gate ("What phase 11 builds") |
| The extended imaging condition, correlation of P and S wavefields over lags | `MexCorr`, `MexCorr3D`, placed in phase 11 by the audit's correction of the passive inventory | the literature; the audit records them as UWA 2014 |

### 2.2 Already in the family, at arm's length

| capability | where | use in phase 11 |
|---|---|---|
| The SPECFEM2D bridge | `docs/specs/specfem2d-bridge-v1.md`; the audit's `m8r_specfem2d/` | an outside engine to cross-check `gabbro-wave` on the same models (ADR 0075), never a dependency |
| The SPECFEM3D bridge | `docs/specs/specfem3d-bridge-v1.md`; the audit's `sem3d_bridge` | the same, for item 4 and for topography (item 5) |

### 2.3 What moved between the pins: scanned 2026-12-20

Rewritten 2026-12-20 10:37 MST by the reader session that re-pinned the
audit at `3678185`, from the rows of its section "The re-pin at
`3678185`", and again 2026-12-20 11:07 MST after the second re-pin, at
`b355e42`, the tree's head. Headers and filenames only; no body was
read.

| what moved | what the audit's rows say | bearing on phase 11 |
|---|---|---|
| `e3dtopo/`, new at `b355e42`: anisotropic elastic propagators in 2-D and 3-D on a fully staggered grid, with summation-by-parts operators, a free surface and optional topography, on the GPU, and a survey driver | fourteen files with no licence text; four programs flagged and held, bodies unread; an exported release of a repository of its own; no author's consent on record | the group's 3-D engine and its topography line in one family: items 4 and 5. If either engine of `gabbro-wave` is to behave as it does, this is the family a reader's specification is written of. Whether it is, is the maintainer's |
| `hsethi/mfd`: 2-D mimetic finite differences on a Cartesian grid, acoustic and elastic, TTI, a coupled acoustic and elastic domain, a perfectly matched layer, a GPU twin of the acoustic program | sixteen programs with no header at all, flagged and held, bodies unread; no author's consent on record | the nearest thing in the tree to item 5's mimetic line, but 2-D, and by its names without topography. Nothing for item 4. Whether it is wanted, and by which route, is the maintainer's |
| one more ETRI program, `coren/Mefdtrips3dgpu_fixed.cu` | a declared derivative, flagged and held | joins the ETRI row of sect. 2.1; the route does not change |
| the restored `cwp_gpu/kernelwfld3dgpu.cu` | 175 lines with no header of any kind, flagged and held | a 3-D wavefield kernel by its name, and the scan can say no more |
| the modesep additions | three links to a directory outside the repository: the code is not in the tree | nothing to place |
| the vsgstack additions | changes to two files of `ifdgfield/` that already have rows (I-FDG, deferred) | not phase 11 |
| `yikang/` | a third party's first-arrival traveltime tomography programs and a rewrite of three of them onto the RSF library; flagged and held | not wave modelling; nothing wanted |
| `yidan/` | a deburst family that names Madagascar's files as its origin, and two xcorr copies; flagged and held | not phase 11; nothing wanted |
| vendored third-party software under `hsethi/` | `nvshmem_0.3.0`, an MPL-2.0 package (`mfd/mamec`) and two ODEPACK files, named and left alone | none |

What ADR 0070 calls "`hsethi/`, 162 files" is 162 deletions of
generated data; no source of that directory changed between the
pins. The audit's section has the counts for every directory.

**Does item 4 need a specification.** Read as the 3-D forms of
items 1 and 3, built from the literature as they were, no: the scan
shows nothing that asks for one. `e3dtopo/` is the one family a
specification would be written of, and only if the maintainer wants
the 3-D or the topography engine to follow the group's. The audit's
last section has it under what waits on him.

**The maintainer's word of 2026-12-20 (added 2026-12-20 11:22 MST): item 4 can go
forward.** No specification of `e3dtopo/` was asked for. For item 5
it is not yet said.

Also new at `b355e42` and not phase 11: seven dispersion and gather
programs in `yidan/`, and a licence and a notice in `m8r_specfem2d/`.

Two directories the audit has already closed and phase 11 does not
want: `jihyun/` (flagged and held, nothing wanted) and `tugrul/`
(empty).

## 3. Where each capability goes

The order is ADR 0070's. "Built" means on its gates, with the
specification beside it; the state is as of the date above, and the
merges of items 1 to 3 are noted 2026-12-24 02:00 MST.

### `gabbro-wave`: modelling

| ADR 0070 item | tool | state | gates |
|---|---|---|---|
| 1. 2-D acoustic FD on the cpu | `acoustic2d` | built; merged (gabbro-wave#4, 2026-12-20) | W1 to W8: the 2-D Green's function of a line source (0.05 percent), measured convergence order, the layer's reflection against a model too large to return anything ($10^{-5}$), reciprocity in a heterogeneous model ($2\times10^{-6}$), the stability limit, the dispersion line, linearity, the refusals |
| 2. Its CUDA backend | `acoustic2d`, `device=` | built; merged (gabbro-wave#5, 2026-12-20) | W9: the card against the cpu at $10^{-4}$, and the same bytes with `flush=n` |
| 3. 2-D elastic velocity-stress with a free surface | `elastic2d` | built; merged (gabbro-wave#6, 2026-12-24) | E1 to E7: Lamb's problem against its closed form (1.3 percent at 36 points per shortest S wavelength), a layer over a half-space against a reflectivity reference, the two references against each other, reciprocity, the stability limit, linearity, the refusals |
| (3, continued) an explosive source | `elastic2d`, `source=explosion` | built; merged (gabbro-wave#7, 2026-12-24) | E8: a whole space against the closed form, and Garvin's (1956) buried line source (1.3 percent) |
| (3, continued) its CUDA backend | `elastic2d`, `device=` | built; merged (gabbro-wave#8, 2026-12-24) | E9: the card against the cpu at $10^{-4}$, and the same bytes with `flush=n` |
| (for the adjoints) a free surface for the acoustic tool | `acoustic2d`, `free=` | built; merged (gabbro-wave#10, 2026-12-24) | W10: the source less its image (0.09 percent), the run against the whole space mirrored with a negative image ($8\times10^{-7}$), the layer beside the surface, reciprocity just under it ($5\times10^{-6}$), the stability limit |
| (for the adjoints) velocity receivers and force sources | `acoustic2d`, `comp=`, `source=` | built; merged (gabbro-wave#11, 2026-12-24) | W11: a volume source's velocity and a force's pressure against their closed forms (0.05 percent; 0.09 under the free surface), reciprocity between the two ($2\times10^{-6}$) |
| (for the adjoints) pressure and stress receivers | `elastic2d`, `comp=` | built; merged (gabbro-wave#12, 2026-12-24) | E10: an explosion read as $p$ and the three stresses against the closed form ($8\times10^{-4}$), reciprocity with a force ($2.2\times10^{-6}$; 2.4 percent with a point on the free surface) |
| (for the adjoints) wavefield snapshots | both tools, `snapout=`, `jsnap=` | built; merged (gabbro-wave#13, 2026-12-24) | W12 and E11: every component against receivers on its points, bit for bit, the gather unchanged by `snapout=` |
| (for the adjoints) a double-precision build of the cpu backend | both tools, `make WAVE_DOUBLE=1` | built; merged (gabbro-wave#14, 2026-12-24) | W13 and E12: double against single ($1.0\times10^{-6}$ to $3.0\times10^{-6}$), and order 8 measured at 7.88 in double |
| 4. 3-D acoustic and elastic; domain decomposition only where the Overthrust runs demand it | `acoustic3d` and `elastic3d`, sharing `src/wave` (ruled 2026-12-21, sect. 6) | not started; step 0's re-pin is done and item 4 may go forward (sect. 2.3), after the Kristek stencils in `elastic2d` (sect. 6); noted 2026-12-24 00:35 MST | to be stated in its specification: an analytic solution in a homogeneous medium, a measured order, the layer, reciprocity, and the card against the cpu, as in 2-D. ADR 0039 settled the partition pattern |
| 5. Topography through the mimetic fully-staggered-grid line | not named yet | not started; last, and the most dependent on the literature | to be stated in its specification |

Placed by the maintainer's ruling of 2026-12-20 (ADR 0070, amended
that day; noted here 2026-12-20 11:03 MST): the audit's "phase 11 viscoelastic
line" (Powell, 2017) is two things. Attenuation comes after item 4
and before item 5, written once for the 2-D and the 3-D tools, or
sooner as an addition to `elastic2d` if the FWI work asks for it.
The double absorbing boundary comes with item 5, on the fully
staggered grid, gated against the present layer's measured
reflection.

### `gabbro-image`: imaging

| ADR 0070's order | state | gates |
|---|---|---|
| Post-stack time migration of a 2-D stack: phase shift, then Kirchhoff, then Stolt | built: `phaseshift`, `kirchhoff` (rms velocity that may vary along the line) and `stolt` (constant velocity), each with its adjoint, and the worked example `examples/poststack_migration` | a point diffractor and a dipping plane against their closed forms, a diffractor below a velocity step against times traced by Snell's law, two diffractors under different velocities along the line, Kirchhoff's and Stolt's images against phase shift's, the dot-product test (the sibling's `docs/specs/time-migration-v1.md`) |
| RTM 2-D on the acoustic engine | not started; the wavefield snapshots it needs are built (sect. 4) | the dot-product test first, a point diffractor second; the Marmousi check run by hand once, the day it first produces an image (ADR 0015) |
| LSRTM (ADR 0082) | not started; right after RTM 2-D, on its operators and their adjoints, ahead of the plane-wave tools and RTM 3-D | to be stated in its specification |
| RTM 3-D | not started; after item 4 | the criterion of `docs/design/overthrust-model-pin.md` |
| ETRI | not started; after RTM, since it shares the elastic engine and the imaging condition | to be stated in its specification, from the literature of sect. 2.1 |
| Kirchhoff depth migration (ADR 0082) | not started; not yet placed in the order | to be stated in its specification |

Placed by the same ruling: the plane-wave encode and inject tools
(Young, 2022) after RTM 2-D and before RTM 3-D; the extended imaging
condition as part of ETRI's specification; one-way migration, which
`PLAN.md` sect. 5.4 names, last, after ETRI. Post-stack time
migration goes first, ahead of RTM 2-D, by the maintainer's word of
2026-12-21 (issue #522): a stack in time needs no wave engine.

### `gabbro-inversion`: inversion

The FWI gradient once the adjoints exist (ADR 0070), beside the
TDBayes track already there; FWI itself by ADR 0079, on
`gabbro-wave`'s engines. LSRTM went to `gabbro-image` by ADR 0082.

## 4. What the engines give the later items, and what they do not yet

For the sessions that build the adjoints (RTM, LSRTM, FWI). Each
statement is from `gabbro-wave`'s specifications, which say more.

- **Both time loops are separate linear operators on plain arrays**
  (the half steps, the layer's correction to each, injection,
  sampling), and injection and sampling are one table of nodes and
  weights used in two directions. `acoustic2d-v1.md` sect. 9 says how
  the adjoint follows.
- **The acoustic scheme is reciprocal to rounding**, the layer
  included, so the adjoint field of a pressure residual is a forward
  run with the receivers as sources, each fired with its own
  time-reversed residual. A wavelet of one trace per source is there
  for that.
- **The elastic scheme is reciprocal to rounding away from a free
  surface and to 1.5 percent with a point on it.** On the surface
  rows the transposed stencils are not the forward ones; an exact
  discrete adjoint transposes those rows as written. A horizontal
  force on the surface row takes twice the weight.
- **A Rayleigh wave wants a fine grid whatever `order=` is**: the
  free surface is second order on its own rows, about 1.2 percent of
  error per S wavelength of offset at 18 points per shortest S
  wavelength and a quarter of that at 36.
- **The two backends do the same arithmetic**: with `flush=n` the cpu
  and the card write the same bytes, for both tools.
- **Built since for the adjoints** (gabbro-wave#10 to #14, merged
  2026-12-24): wavefield snapshots (`snapout=`); pressure and stress
  receivers for `elastic2d` (`comp=`); velocity receivers, force
  sources and a free surface for `acoustic2d` (`comp=`, `source=`,
  `free=`); a double-precision build of the cpu backend for a
  gradient check by finite differences (`make WAVE_DOUBLE=1`).
  Checkpointing, the other route the earlier list named, is not
  built. *Noted 2026-12-24 12:24 MST.*

## 5. Verification

The exit of phase 11 is ADR 0070's, unchanged: RTM on the SEG/EAGE
Overthrust model meets the criterion of
`docs/design/overthrust-model-pin.md`; the GPU kernel reaches 60
percent of a measured roofline on an A100 or H100; cpu and GPU agree
to `rtol=1e-4`. The roofline number needs Wendian; an RTX 4000 is
enough for 2-D development.

The pattern every item so far has followed, and the later ones
should: the specification first, with its gates and tolerances stated
before the code; each gate a test whose reference is computed in
numpy inside the test, from a closed form or an independently
computed answer; a gate between two references wherever a reference
is itself long enough to be wrong; measured values recorded beside
the tolerance the day a gate first passes; and a restated gate marked
as restated, with what was measured. No survey data in any test or
example.

## 6. What this needs, and from whom

**A reader session (ADR 0069), before item 4:**

1. ~~Re-pin `docs/design/cwp-cteam-audit.md` at `3678185` and scan
   what moved since `6811150`, headers and filenames only, into rows
   of the audit. Then rewrite sect. 2.3 here from those rows.~~ Done
   2026-12-20, at `3678185` and then at `b355e42` (#585, merged
   2026-12-21): sect. 2.3.
2. For each family of sect. 2.1 whose behaviour the literature does
   not settle, a functional specification under `docs/specs/`,
   reviewed before a writer sees it. Which families need one is a
   judgment the reader makes after the scan; items 1 to 3 needed
   none, and by the scan item 4 needs none (sect. 2.3). For item 5
   it is not yet said.

*Noted 2026-12-24 00:35 MST.*

**The maintainer:**

1. ~~Where the viscoelastic line, one-way migration, the plane-wave
   tools and the extended imaging condition go in ADR 0070's order.~~
   Ruled 2026-12-20: sect. 3.
2. The journal DOI of Pels, Shragge and Girard (2026) when it
   appears, which the audit asks for.
3. The reviews of the `gabbro-wave` branches of sect. 3.
4. ~~What a writer reads of the re-pin, the layout of the 3-D tools,
   where the adjoint propagation lives, and when the adjusted
   free-surface stencils come.~~ Ruled 2026-12-21 10:54 MST (ADR 0070,
   amended): a writer reads the re-pin's merged documents on `main`,
   never the reader's notes, drafts or branches; item 4 is two new
   tools, `acoustic3d` and `elastic3d`, sharing `src/wave`, the 2-D
   tools unchanged; the adjoint propagation is written in
   `gabbro-wave` beside the forward loop, its dot-product test a gate
   there, with `gabbro-image` keeping the RTM operator's and
   `gabbro-inversion` the FWI gradient (ADR 0079, amended); the
   stencils of Kristek and others (2002) go into `elastic2d` after
   the five additions of sect. 4 (merged 2026-12-24) and before `elastic3d`,
   at order 4 only. *Noted 2026-12-23 23:15 MST.*
