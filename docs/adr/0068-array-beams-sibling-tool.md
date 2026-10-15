# ADR 0068: Array beams beyond Cole's semblance are a gabbro-passive tool; `beamsteer` stays as it is

**Status:** accepted
**Date:** 2026-10-14
**Deciders:** aaronjgirard
**Related:** ADR 0014 (three siblings, core pin), ADR 0015 (the
passive and GPU phase), ADR 0056 (`beamsteer`'s slowness
convention), `docs/tools/beamsteer.md`,
`docs/specs/surface-wave-v1.md` sect. 4, gabbro-passive
`docs/design/prompt-2026-10-14-array-beams.md`

Updated 2026-10-14 23:58 MDT

## Context

`beamsteer` is the thesis's fourth QC output: the plane-wave dip
spectrum of each window after Cole (1995), a trace-domain semblance
over a Cartesian slowness grid, one reference point, every receiver
of the input, one panel per window (px on axis 1, py on axis 2,
windows on axis 3). Its provenance is closed in
`docs/design/cwp-cteam-audit.md` item 11.

The Kilauea 2023 nodal array (irregular geometry, station-hours
dropped by a quality mask) needs five things it does not do: the
beam formed from the cross-spectral density matrix (CSDM) stacked
over segments and hours, so dead station-hours drop out of the
average by pairwise live counts; local beams at many reference
points, each over the receivers within a radius; a pair-distance
limit on the pairs entering the beam; point-source (matched-field)
beams on a source grid, Bartlett and Capon; and per-reference-point
peak vectors beside the panels. The question is whether these extend
`beamsteer` or make a new tool, and in which repository.

## Decision

A new tool in gabbro-passive, with a cpu backend as its reference
and a cuda backend; `beamsteer` is not changed. The spec for the new
tool is gabbro-passive `docs/specs/array-beams-v1.md`, and its name
is the spec's to propose.

The split rests on four grounds, each sufficient alone.

1. The engine differs. Three of the five items are operations on
   the CSDM, not on traces, and Capon is a matrix inverse with
   diagonal loading, not a semblance. Putting them in `beamsteer`
   makes the CSDM path the engine and the semblance a degenerate
   case, while the manual, its ci example and ADR 0056 still
   describe Cole's semblance. The property the manual states, one
   for a noise-free plane wave at its own slowness, would hold in
   some modes and not others.
2. The output differs. Local beams emit a field over reference
   points plus a peak vector per point; the point-source beam emits
   a map over a source grid with no slowness axes. A tool whose
   output layout depends on a mode flag is what ADR 0056 guards
   against.
3. The repository rule. ADR 0014 and 0015 put single-purpose CPU
   programs in the core registry and device-capable tools in
   gabbro-passive. The CSDM of 1812 nodes is about 3.3 million
   complex entries per frequency bin per band per window, and Capon
   over many local subarrays multiplies that by the reference-point
   count: `xcorr`-shaped work. A sibling takes the cpu reference, the
   cuda backend and the agreement gate from the house pattern, and
   leaves the core pin alone.
4. Provenance. `beamsteer`'s provenance is closed; a new tool
   written from the published literature carries its own statement.

## Consequences

- ADR 0056's convention binds the new tool: $\vec p$ along
  propagation, Cartesian grid, backazimuth the plot's conversion,
  the 180 degree hazard closed by a test.
- The new tool's plane-wave Bartlett beam with every receiver, no
  pair limit and amplitude preserved matches `beamsteer` up to the
  auto-exclusion normalisation; the spec states this and a synthetic
  agreement test between the two tools holds it.
- "Time-domain input remains supported" is met by the new tool
  taking the same windowed volume as `beamsteer` and forming the
  CSDM itself; `beamsteer` is not touched for it.
- The spec is written first and the maintainer approves it before
  any code (the prompt's sect. 3 item 5).
