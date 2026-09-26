# ADR 0062: `raytomo` keeps straight, thin rays and Laplacian roughness by default, and names eikonal tomography, not ray bending, as its successor

**Status:** accepted
**Date:** 2026-09-16 (D3 first ruled), 2026-09-25 (D1 and D3 ruled)
**Deciders:** aaronjgirard
**Related:** `docs/specs/tomography-v1.md` the rulings note of
2026-09-25 09:04 MDT, sect. 1, sect. 3 items 3 to 5, sect. 5 and
sect. 8 D1 and D3 (and D7), `tools/raytomo/tool.toml`,
`docs/specs/two-station-v1.md` D2, ADR 0057,
`docs/design/critic-review-2026-09-25.md` finding 3.3

Updated 2026-09-26 11:13 MDT

Backfilled on 2026-09-26 from `docs/specs/tomography-v1.md` sect. 8
D1, "RULED 2026-09-25: stays pinned, item rewritten, because its
stated successor was wrong", and D3, "RULED AGAIN 2026-09-25: stays
pinned, with D1's note attached". Both are among the eighteen D items
ruled on 2026-09-24 and 2026-09-25; the spec couples them ("D1 to D3
on what the smoothing is really doing"), so one ADR records both.

## Context

`raytomo` inverts two-station phase velocities for a map per
frequency along straight rays between stations, with a roughness
penalty. The v1 draft had seislib's first differences as the default
roughness; the maintainer's pointer of 2026-09-16 to Shragge's
`sraytomofd_freg` and its report made the 5-point Laplacian under
Neumann edges the default, with first differences kept as `reg=diff`.
D1 pinned straight rays and named ray bending as "a later tool if a
dataset shows the need".

## Decision

**D1, stays pinned, rewritten.** Two approximations are bundled and
only one was written down. Straight, meaning no bending, fails past
roughly 10 to 20 percent velocity contrast. Infinitesimally thin,
meaning no finite-frequency width, usually bites first for ambient
noise at the low end: at 0.5 Hz and 1000 m/s over a 5 km path the
Fresnel zone is about $\sqrt{\lambda r / 2} \approx 2.2$ km wide,
comparable to the structure being imaged. A user reading a map cannot
tell which regime produced it, so the caveat "belongs in
`tools/raytomo/tool.toml` as well as here".

The successor is not ray bending. The maintainer's own
`Meikonal_ant.c`, read 2026-09-25, is eikonal tomography: every station
a virtual source, the phase times made continuous outward from it,
and the local gradient of the traveltime surface giving the slowness.
"No ray matrix, no regularisation weight, no branch integer." That
dissolves D1, D3 and two-station D2 rather than refining them, and it
has its own literature anchor in the phase-front-tracking line, so a
gabbro implementation would owe that file nothing. "Name eikonal, not
bending, as what comes next."

**D3, stays pinned with D1's note attached.** Laplacian roughness is
the default. The roughness does double duty: it is regularisation,
and it also stands in for the smoothing that finite-frequency
sensitivity would impose physically. "Those are not the same thing,
and conflating them is why the weight ends up tuned until the map
looks right rather than chosen for a stated reason."

## Consequences

- Maps are straight-ray, infinitely thin, Laplacian-smoothed products,
  and the finite-frequency caveat is part of reading them.
- The next tomography tool, when there is one, is eikonal, and it has
  no roughness weight to tune and no reference-curve branch to choose.
- The weight's tuning problem is D7's subject (a dimensionless
  weight), whose status the records do not agree on; see the backfill
  inventory.
- The external review of 2026-09-25 reports the Fresnel caveat D1
  ordered into `tools/raytomo/tool.toml` as missing (finding 3.3,
  queued for work).

## Addendum (2026-09-26 11:13 MDT): the Fresnel caveat landed

The last consequence above, that the Fresnel caveat D1 ordered into
`tools/raytomo/tool.toml` is missing, is stale: it landed in 0600dfb
(2026-09-26 08:20 MDT, the first review's 3.3), with the numbers of
D1, and a smoke check in `src/cli/tools_smoke.sh` holds the sentence
there. Found by the ADR backfill of 2026-09-26
(`docs/adr/backfill-2026-09-26.md`).
