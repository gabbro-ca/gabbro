# Phase 11 handoff: wave modelling and imaging

Updated 2026-12-21 11:56 MST

The prompt for whoever runs the next piece of phase 11, human or
agent: read this first. Written 2026-12-20 09:27 MST, with items 1 to 3 of ADR 0070
built in `gabbro-wave` and awaiting review, as part of step 0 of the
phase.

Read before touching anything: ADR 0070 (the phase, its order and its
exit), ADR 0069 (the two roles), ADR 0079 (FWI on `gabbro-wave`'s
engines), ADR 0082 (all migration and imaging in `gabbro-image`, time
migration first and LSRTM right after RTM 2-D), ADR 0015 (what 1.0
promises), ADR 0014 and ADR 0016 (the
sibling family and its pin), ADR 0075 (outside engines at arm's
length), `CLEANROOM.md`, `PLAN.md` sect. 8's phase 11 entry and
sect. 9, `docs/design/wave-suite.md` (the map), and in `gabbro-wave`
the two specifications, `docs/specs/acoustic2d-v1.md` and
`docs/specs/elastic2d-v1.md`. `meta/project.toml` is the only place
the brand is named.

## 1. Where things stand

Phase 11 runs beside phase 10 and gates nothing in the release.

In `gabbro-wave`, pinned at the core's `v0.1.0`:

- `acoustic2d`: 2-D acoustic staggered finite differences, orders 2
  to 16, a convolutional perfectly matched layer, a cpu backend and
  a cuda backend that write the same bytes under `flush=n`. Gates W1
  to W9.
- `elastic2d`: 2-D elastic velocity-stress with a free surface by
  stress imaging, forces and explosions, a cpu backend and a cuda
  backend. Gates E1 to E9.

They are five branches, stacked, each awaiting the maintainer's
review as of this writing: `acoustic-2d-cpu`, `acoustic-2d-cuda`,
`elastic-2d`, `elastic-2d-explosion`, `elastic-2d-cuda`. Check which
are merged before you start; `docs/design/wave-suite.md` sect. 3 has
the table.

`gabbro-image` was scaffolded on 2026-11-09 and `gabbro-inversion`
holds the TDBayes track (ADR 0070 records both). This document's
writer did not look at either: check them before you start.

## 2. Which role you are

ADR 0069 has two, and no session holds both.

- **A reader** opens `~/CWP_CTEAM` at the audit's pinned commit and
  writes specifications and audit rows: no code, no pseudocode that
  follows the source, no identifier but command-line parameter names.
  A reader writes nothing under `src/`, `python/`, `tools/` or any
  sibling's code tree.
- **A writer** implements from specifications and the literature, and
  never sees the tree: no path under `~/CWP_CTEAM` is read, quoted or
  attached. A writer session that has seen the tree is closed and its
  work discarded.

Decide which you are before the first command, say so in your first
status line, and do not change. Madagascar's own source is unread by
both.

## 3. Step 0, and what is left of it

ADR 0070 asks for three things before any specification. The
maintainer waived them for items 1 to 3 on 2026-12-19; they are due
before item 4.

| part | state |
|---|---|
| `docs/design/wave-suite.md`, the map | written 2026-12-20 09:27 MST by a writer session, from the audit as pinned at `6811150` and the ADRs |
| `docs/phase-11-handoff.md`, this document | written the same day |
| The audit re-pinned at `3678185`, with a scan of what moved since `6811150` (`hsethi/`, 162 files; `yikang/`; `yidan/`; the `jshragge/` modesep and vsgstack additions; the restored `cwp_gpu/kernelwfld3dgpu.cu`), headers and filenames only | **not done: a reader's work** |

**The next session for step 0 is therefore a reader.** Its work, in
order: confirm `~/CWP_CTEAM` is at `3678185` or note what it is at;
run the header and licence scan of the audit's first pass over what
moved, bodies unread; add the rows and the pin history to
`docs/design/cwp-cteam-audit.md`; rewrite sect. 2.3 of
`wave-suite.md` from those rows; record the files read, the commit,
the date and the session in `PROVENANCE.md`. A file that declares a
Madagascar derivation, or is a headerless program over the RSF
library's header, is flagged and stays unread unless a specification
of it is wanted, and then it is read under ADR 0069's reader rules
and the result reviewed before any writer sees it.

## 4. The items, in ADR 0070's order

Modelling, in `gabbro-wave`:

1. 2-D acoustic on the cpu. Built.
2. Its CUDA backend. Built.
3. 2-D elastic with a free surface. Built, with an explosive source
   and a CUDA backend beyond what the item asked.
4. **3-D acoustic and elastic. Next, after step 0's re-pin.** Domain
   decomposition only where the Overthrust runs demand it; ADR 0039
   settled the partition pattern for `xcorr`.
5. Topography through the mimetic fully-staggered-grid line. Last.

Imaging, in `gabbro-image`: post-stack time migration of a 2-D stack
first (phase shift, then Kirchhoff and Stolt; the maintainer's word of
2026-12-21, issue #522), its Kirchhoff the small Kirchhoff for QC of
ADR 0031 (ADR 0082); RTM 2-D on the acoustic engine (the dot-product
test first, a point diffractor second, the Marmousi check by hand
once); LSRTM right after it (ADR 0082); RTM 3-D and the Overthrust
gate; ETRI after RTM. Kirchhoff depth migration goes here too
(ADR 0082), not yet placed in the order.

Inversion, in `gabbro-inversion`: the FWI gradient once the adjoints
exist; FWI by ADR 0079.

What RTM 2-D and the FWI gradient need from `gabbro-wave` first, none
of it built: wavefield snapshots or checkpoints, and for the elastic
tool pressure or stress receivers. `wave-suite.md` sect. 4 lists what
the engines give and do not give.

## 5. Rules that bind

- **The clean room**, sect. 2 above, and for every role: no source of
  Madagascar, and none of Deepwave, SPECFEM or Devito. An outside
  engine may be run as a black box to cross-check a result, never
  imported by code or tests that ci runs (ADR 0075, ADR 0079).
- **Spec before code** (`CONTRIBUTING.md`): the specification in
  `docs/specs/` of the sibling, with its gates and tolerances, before
  the tool; amendments marked with their date and time where they
  were made.
- **Gates are tests** that would fail without the work, each with its
  reference computed inside the test from a closed form or an
  independently computed answer. A gate restated from what was
  measured says so.
- **No survey data** in tests or examples: synthetic models with
  known answers.
- **One tool, two backends** (the core's
  `docs/design/gpu-device-story.md`): the cpu backend is the
  reference and the card is held to it at `rtol=1e-4` by an agreement
  gate that skips out loud without a card. Both tools go further and
  write the same bytes on the two backends with `flush=n`; a new
  backend should be held to that too.
- **The card is shared.** The development machine's GPU also runs
  other jobs and the ci runner: look before using it, and give way.
- **One branch and one pull request per item**, commits signed off,
  no AI assistant credited, the sibling's checks and the core's
  policy gates run against the tree before each push as ci runs
  them. Text that speaks for the maintainer waits for his yes. Never
  merge.
- **The maintainer's five rules** decide every implementation choice,
  and the specification says which rule decided it: reproducibility;
  correct and smart computation, fast where it matters;
  interoperability; minimal dependencies; documentation a user can
  work from.

## 6. Not yet decided at the time of writing

For the maintainer, each also in `wave-suite.md` sect. 6:

1. ~~Where the viscoelastic line with the double absorbing boundary
   (Powell, 2017), one-way migration, the plane-wave encode and
   inject tools (Young, 2022) and the extended imaging condition go
   in the order above.~~ Ruled 2026-12-20 and recorded in ADR 0070:
   attenuation after item 4, the double absorbing boundary with item
   5, the plane-wave tools between RTM 2-D and RTM 3-D, the extended
   imaging condition with ETRI, one-way migration last.
2. Whether `flush=y` stays the default of both tools: it was his
   choice on 2026-12-20 that it does, and a 3-D tool should ask
   again, since the factor it buys on the cpu differs by scheme (1.3
   to 1.7 acoustic, about 4 elastic, in 2-D).
3. The name and the layout of the 3-D tools: one tool per dimension,
   as `acoustic2d` suggests, or a dimension parameter.

## 7. Exit

ADR 0070's, unchanged: RTM on the SEG/EAGE Overthrust model meets the
criterion of `docs/design/overthrust-model-pin.md`; the GPU kernel
reaches 60 percent of a measured roofline on an A100 or H100, which
needs Wendian; cpu and GPU agree to `rtol=1e-4`.
