# ADR 0043: A permissively licensed library, vendored by manifest, may be the basis of a derived tool, and `pickdisp` tier 2 is a translation of seislib

**Status:** accepted
**Date:** 2026-09-16 (two-station D1 closed), 2026-09-17 (`PLAN.md` sect. 3.2 amended)
**Deciders:** aaronjgirard (the plan amendment); the D1 closure followed the audit of 2026-09-16
**Related:** `docs/specs/two-station-v1.md` status line, sect. 3b,
sect. 6 and sect. 8 D1, `docs/design/cwp-cteam-audit.md` ("The
BHP/Ocelot picking work on Wendian", "ANT, ledger item 12"),
`docs/phase-7-plan-review.md` sect. 2 item 3 and sect. 4,
`PLAN.md` sect. 3.2, `CLEANROOM.md` sect. 2 and 3, ADR 0017

Updated 2026-09-26 11:11 MDT

Backfilled on 2026-09-26 from `two-station-v1.md` D1 ("closed
2026-09-16"), the audit's "Consequence for tier 2", and
`docs/phase-7-plan-review.md` sect. 2 item 3 with the amendment the
maintainer accepted on 2026-09-17.

## Context

The audit's ANT ruling of 2026-09-14 took the lighter route for
two-station picking: "from Magrini's papers, with seislib as a
reference implementation", with an `original work.` header. The
audit of the maintainer's BHP/Ocelot notebooks on 2026-09-16 then
found that the tier 2 fallback, seislib's kernel-density picker, rests
on mechanics the papers do not describe (the ellipse kernels, the
thresholds, the restart rules), so a reimplementation "from the
papers" would misdescribe a translation. seislib 1.1.4 is MIT, already
a permitted source. `PLAN.md` sect. 3.2 listed permitted sources of
knowledge but did not name "a permissively licensed library, vendored
by manifest, as the basis of a derived tool".

## Decision

Two-station D1 closed on 2026-09-16: tier 2's picker
(`python/gabbro/passive/seislib_pick.py`) is a translation of three
seislib routines onto numpy under
`derived from seislib (MIT), see third_party/seislib/MANIFEST.toml`,
with the licence carried and `NOTICE` naming seislib, "never a
claimed reimplementation from the papers". What changed in
translation is listed in the spec: scipy and obspy calls replaced
with numpy and a taper of our own, and the plotting, manual picking
and horizontal-polarization branches dropped. The sweeps around it
are the maintainer's own notebook design, `original work`.

The maintainer accepted the general rule on 2026-09-17, and
`PLAN.md` sect. 3.2 now carries it: "A permissively licensed library
(MIT, BSD, Apache-2.0, CC-BY-4.0 per ADR 0017) may be the basis of a
derived tool when vendored under `third_party/<name>/` with a
manifest and named in the tool's `Provenance:` line; the `Algorithm:`
line still cites the literature."

## Consequences

- `pickdisp` carries two headers: tier 1 is `original work` after the
  papers, tier 2's picker is `derived from seislib`, each with the
  same `Algorithm:` line.
- The translation keeps seislib's units inside, kilometres and km/s,
  because several of its thresholds are kilometre numbers; the tool
  converts on the way in and out, and anchor T7 holds the picker to
  seislib's own output to $10^{-9}$ km/s when seislib is importable.
- obspy, which seislib requires, stays barred (LGPL); the translation
  replaces every obspy call rather than depending on seislib.
- The tree's C picker took the same route "without the paperwork";
  the manifest, the licence text and the header are the paperwork.

## Addendum (2026-09-26 11:11 MDT): the sweeps' early exit scales with the cycle

Ruling 17 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a): "scale it to
half the local cycle jump". The sweeps' early exit on a
reference-seeded curve was 0.4 km/s RMS from `ref=` for every pair,
wider than a cycle on a long one; it is now an RMS within half the
local cycle jump, each pick at its own frequency, and the doubled
test that skips the flat sweeps is one jump in the same measure.
Nothing else of the maintainer's sweeps, and nothing of the
translated picker, changed. Recorded in `two-station-v1.md` (the
note of 2026-09-26 11:11 MDT, sect. 3b and T6).
