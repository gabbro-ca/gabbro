# ADR 0082: `gabbro-active` widens to the active processing of a land reflection line, and all migration and imaging, time migration and LSRTM included, go to `gabbro-image`

**Status:** accepted
**Date:** 2026-12-21 (the maintainer's rulings of that day, at about
09:41 MST, and his answers at about 09:58 and 10:12 MST)
**Deciders:** aaronjgirard
**Amends:** ADR 0080 (the scope of `gabbro-active`), ADR 0031 (its
hold, lifted in full), ADR 0070 (the place of LSRTM, and the order
of `gabbro-image`)
**Related:** ADR 0016 (the family), ADR 0014 (the sibling layout),
ADR 0079 (FWI in `gabbro-inversion`), issue #522 (post-stack time
migration), gabbro-ca/gabbro-active#7 (residual statics, the core's
#521 before it moved), issue #595 (the path of a 2-D land line to a
migrated stack), `PLAN.md` sect. 8 (phase 11),
`docs/design/wave-suite.md`

Updated 2026-12-21 11:56 MST

## Context

ADR 0080 set `gabbro-active` out small: the chain of issue #520
(refraction statics), end to end, "and nothing ahead of need". A 2-D
land reflection line needs more than that chain between its shots and
a migrated stack. Issue #595 sets out the path: the near-surface
model, refraction statics, ground-roll attenuation, deconvolution,
velocity analysis, NMO and stack, residual statics, and a post-stack
time migration. Residual statics was filed in the core as #521 and
moved to `gabbro-active` as its issue #7; the other active steps had
no home.

Nor had the last step. ADR 0031 deferred the imaging half of phase 5:
`stolt`, `phaseshift`/`gazdag`, full `kirmig` and `radon` stay
"options, not commitments", and nobody picks one up "without a fresh
word from him", with a small Kirchhoff in the core for QC recorded as
a maybe. ADR 0070 set `gabbro-image`'s order as RTM 2-D, RTM 3-D, the
small Kirchhoff for QC and ETRI, and put LSRTM in `gabbro-inversion`;
RTM waits on wavefield snapshots or checkpoints from `gabbro-wave`
that are not built yet (`docs/design/wave-suite.md` sect. 4). Issue
#522 asked whether a 2-D post-stack time migration moves ahead of RTM
in `gabbro-image` or goes into the core, and which operator comes
first.

## Decision

The maintainer's rulings of 2026-12-21, at about 09:41 MST:

1. "widen the scope of gabbro-active and stop 522 from holding
   gabbro-image anymore";
2. on where 2-D time migration (#522) goes: "all migration and
   imaging in gabbro-image";
3. on how wide the scope of `gabbro-active` gets: "everything needed
   except the time migration goes to gabbro-image. The 'focus is
   passive' still holds, we want the passive to drive this package
   but there is also active stuff usable."

His answers at about 09:58 MST, on what those rulings left:

4. LSRTM goes to `gabbro-image`.
5. ADR 0031's hold on `radon` is lifted too; the rulings do not place
   it.
6. CMP binning, under that name, stays in `gabbro-active`: "If we use
   it for station-pair data then it basically gets wrapped in a
   different name with different parameter needs."
7. Dip moveout goes to `gabbro-active`.
8. The small Kirchhoff for QC of ADR 0031 is the Kirchhoff time
   migration of `gabbro-image`, one tool.

His answers at about 10:12 MST:

9. "LSRTM after rtm2d instead": LSRTM comes right after RTM 2-D.
10. "lift kirchoff too": ADR 0031's hold is lifted for full Kirchhoff
    depth migration (`kirmig`) as well, which goes to `gabbro-image`
    with the rest of migration.

**`gabbro-active` takes every active-processing step a 2-D land
reflection line needs, migration and imaging excepted.** Beside #520's
chain, already built there:

- surface-consistent residual statics (gabbro-ca/gabbro-active#7);
- ground-roll attenuation, among it a prediction of the ground roll
  from its measured dispersion, subtracted trace by trace (#595,
  step 3);
- surface-consistent deconvolution, and surface-consistent amplitude
  correction;
- CMP binning, the binning of a crooked line's traces to common
  midpoints;
- dip moveout, a prestack moveout correction, with the other
  moveout and stacking steps (answer 7);
- the other steps of the same kind that a line asks for.

A midpoint tool for station-pair data would be a different tool, with
its own name and its own parameters, placed by ADR 0080's rule like
any other (answer 6).

ADR 0080's "nothing ahead of need" no longer bounds the scope. The
steps are built as a line needs them, each from an issue, as #520's
chain and residual statics were; this ADR says where they go, not in
what order.

**The core keeps what serves passive records too**, by ADR 0080's
rule, unchanged: `fbpick`, `timeshift`, `geometry`, the SEG-Y and
SEG-D readers, and the tools a stack is made with (`sort`, `mutter`,
`nmo`, `velan`, `stack`, `deco`, `agc`). A new step goes to the core
when it serves passive records too, and to `gabbro-active` when only
active surveys need it.

**The focus stays passive, and the passive products drive this
sibling where they can.** The near-surface shear-velocity model and
the measured dispersion of the surface waves, which the core's
surface-wave chain makes from passive and active records alike, are
inputs to the statics and to the ground-roll attenuation (#595).
`gabbro-active` serves a line's active records; the passive work
leads.

**All migration and imaging go to `gabbro-image`, time migration and
LSRTM included.** The core ships no migration operator, and
`gabbro-active` none either. The small Kirchhoff for QC that ADR 0031
contemplated for the core is the Kirchhoff time migration of
`gabbro-image`, one tool, so the core ships no Kirchhoff either.
LSRTM moves from `gabbro-inversion`, where ADR 0070 put it, to
`gabbro-image`, right after RTM 2-D (answer 9), ahead of the
plane-wave tools and RTM 3-D. Kirchhoff depth migration goes to
`gabbro-image` too (answer 10); this ADR gives it no place in the
order. `gabbro-inversion` keeps the FWI gradient and FWI (ADR 0079)
beside TDBayes.

**ADR 0031's hold is lifted in full.** These rulings are the fresh
word ADR 0031 waits for, for every item it held: the three operators
of a post-stack time migration, phase-shift (Gazdag, 1978), Stolt
(Stolt, 1978) and Kirchhoff time migration; full Kirchhoff depth
migration, `kirmig` (answer 10); and `radon` (answer 5). #522 no
longer waits on a ruling, and it no longer holds `gabbro-image`: a
stack in time needs no wave engine, so time migration waits for none
of `gabbro-wave`'s items and comes first in `gabbro-image`'s order,
ahead of RTM 2-D. All three are built in `gabbro-image`, phase-shift
first, then Kirchhoff time migration, then Stolt
(gabbro-ca/gabbro-image#4 and gabbro-ca/gabbro-image#5). Each
time-migration operator is gated as #522 asks, by a point diffractor
collapsed to its apex time and position, and by the dot-product test
of its adjoint. The rulings do not place `radon`: when it is built,
ADR 0080's rule decides, the core if it serves passive data as well,
as `slant` does, and `gabbro-active` if only active surveys need it.

**What does not change.** After time migration, ADR 0070's order of
the imaging items, as amended on 2026-12-20, follows, with LSRTM
placed in it and the small Kirchhoff for QC taken into time
migration; phase 11's exit is unchanged. ADR 0079's FWI, in
`gabbro-inversion`, is not changed by this ADR. 1.0's promise is
unchanged: a passive and continuous processing framework, and nothing
here gates the release.

## Consequences

- ADR 0080's status reads "accepted, amended by ADR 0082
  (2026-12-21)". Its list of what stays in the core stands; its
  sentence "The sibling holds #520's chain, end to end, and nothing
  ahead of need" is superseded.
- ADR 0031's status names this ADR; its hold is lifted in full.
- ADR 0070's status reads "accepted, amended by ADR 0082
  (2026-12-21)", and a dated amendment under its order of work places
  LSRTM in `gabbro-image` right after RTM 2-D, puts Kirchhoff depth
  migration there too, and takes the small Kirchhoff for QC into time
  migration.
- `PLAN.md` sect. 8 phase 11 carries an amendment of 2026-12-21.
  `docs/design/wave-suite.md` sect. 3 and `docs/phase-11-handoff.md`
  sect. 4 already put time migration first (pull request #597); they
  now put LSRTM right after RTM 2-D, and `wave-suite.md` sect. 1 names
  this ADR.
- The README of `gabbro-active` and its package description name the
  wider scope; the README of `gabbro-image`, which already puts time
  migration first, cites this ADR and puts LSRTM right after RTM 2-D.
  The README of `gabbro-inversion` names no LSRTM and is unchanged.
- `phaseshift`, merged in `gabbro-image` on 2026-12-21
  (gabbro-ca/gabbro-image#4), meets #522's condition; `kirchhoff` and
  `stolt` followed the same day (gabbro-ca/gabbro-image#5), and
  `docs/design/wave-suite.md` records all three as built (pull request
  #604).
- The family stays eight names (ADR 0016, ADR 0080), and both
  siblings keep ADR 0014's layout and their pins.

## References

- Gazdag, J., 1978, Wave equation migration with the phase-shift
  method: Geophysics, 43, 1342-1351.
- Stolt, R. H., 1978, Migration by Fourier transform: Geophysics, 43,
  23-48.
