# ADR 0077: A short cut of a real blast, the Lalor Lake blast of 6 March 2013, is committed as a test file

**Status:** accepted
**Date:** 2026-12-17 11:54 MST (accepted on the maintainer's word of
about 11:50 MST)
**Deciders:** aaronjgirard
**Related:** issue #403, `docs/specs/blast-labels-v1.md` sect. 5 and
sect. 7 (D3, D6), `tests/tools/data/lalor/README.md`,
`LICENSES/LicenseRef-GSC-Lalor-cut.txt`, the standing test-data
direction of 2026-09-08 (`docs/design/overthrust-model-pin.md`)

Updated 2026-12-17 12:10 MST

## Context

The test-data direction of 2026-09-08 is to use real data as a black
box and commit nothing: a real data set is fetched to scratch and
checked against a pinned hash, and the repository holds only
synthetic files written for the tests. Every data file in the
repository so far is synthetic.

`firstmotion` labels an event a blast from the first motions of its P
picks, and its defaults were set on the Lalor Lake records (the
spec's sect. 5 and D3). Its synthetic checks hold the rule of the
spec, but only a real blast checks the label on what a recorder writes:
the record's offset, its sense, a reversed channel, and picks that are
not all on their onsets. The Lalor records are not open data and are
far too large to fetch in ci. Gilles Bellefleur of the Geological
Survey of Canada gave permission on 2026-12-17 for short cuts of them
to be included in gabbro, on condition that they are credited to the
Geological Survey of Canada.

## Decision

1. One short cut of the Lalor blast of 6 March 2013 (its event starts
   at 13:12:54.280 UTC; the check's blast of D6) is committed under
   `tests/tools/data/lalor/`: the record as recorded at every station
   (336 traces, 907 samples at 2 ms, float32), with the picks and the
   event the check's chain gave it, rebased to the cut. All three are
   Zarr v3 stores (one zstd chunk each, 0.47 MB in all), on the
   maintainer's word of 2026-12-17 that the data gabbro hosts be Zarr;
   `gbconvert from=zarr to=rsf` reads them back to the cut as it was
   made, byte for byte.
2. It is credited "Geological Survey of Canada, provided by Saeid
   Cheraghi and Gilles Bellefleur" in its README and in its licence,
   `LicenseRef-GSC-Lalor-cut`, which states the permission and claims
   no rights for the gabbro authors; REUSE.toml binds the files to
   it. gabbro's Apache-2.0 does not cover them.
3. `test_firstmotion_lalor` of the reference suite runs `firstmotion`
   on it at the defaults: with `up=-1` a blast, 308 first motions up
   and 11 down, as on the whole hour, and with `up=1` not a blast with
   every first motion turned.
4. This is an exception to the direction of 2026-09-08, not a change
   of it. Any further real data needs a permission of its own, a
   licence file, and an ADR or a note here.

## Consequences

- The reference suite checks the label on a real blast offline, in
  ci and on every machine, with no fetch.
- The repository grows by 0.47 MB; the record's chunk, 463 KB, is its
  largest file.
- The test reads the stores through `gbconvert`, so it needs the
  `zarr` extra; without it the test is skipped and says so, and ci
  installs it before the reference suite.
- The cut is the check's, not a new measurement: the hour's labels
  and first motions and the cut's are the same (the proof is in the
  README), so a change to `firstmotion` that moves them moves the
  check's figures too.
- Whoever copies gabbro copies the cut with its licence file; the
  credit goes with it.

## Alternatives considered

- A fetch from a pinned source, as for the Overthrust model. The
  records are not published anywhere a fetch can reach, so there is
  nothing to pin.
- A synthetic blast built to look like the real one. It would check
  the rule against itself, which the synthetic checks S1 to S8 do
  already.
