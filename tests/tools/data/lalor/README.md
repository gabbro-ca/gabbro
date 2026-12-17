# The Lalor Lake blast of 6 March 2013: a test cut

Updated 2026-12-17 12:10 MST

Geological Survey of Canada, provided by Saeid Cheraghi and Gilles
Bellefleur. Included with the permission of Gilles Bellefleur of the
Geological Survey of Canada, 2026-12-17, on condition that it is
credited to the Geological Survey of Canada; it is not under gabbro's
licence (`LICENSES/LicenseRef-GSC-Lalor-cut.txt`,
ADR 0077).

A short cut of the records of the Lalor Lake mine site, Manitoba,
that the blast labels check of `docs/specs/blast-labels-v1.md` sect. 5
ran on: the blast the maintainer ruled the check's blast (sect. 7,
D6), an underground round under the array. `test_firstmotion_lalor`
of `tests/tools/test_reference.py` reads it.

Three Zarr v3 stores, as `gbconvert from=rsf to=zarr` writes them
(one chunk each, zstd), which `gbconvert from=zarr to=rsf` reads back
to the cut as it was made, byte for byte; the test reads them that
way, so it needs the `zarr` extra and says so when it is missing.

| store | what | bytes | sha256 of its chunk `c/0/0` |
|---|---|---|---|
| `lalor_blast.zarr` | the record as recorded, float32: 336 stations (10 Hz geophones, in the trace order of the hour's SEG-Y file) by 907 samples at 2 ms, `epoch1` 2013-03-06T13:12:53.510Z | 464,472 | `9f2265eaddad9d165343a74e8be463c4eb199c9b5c1283244c7d509b9865356b` |
| `lalor_blast_picks.zarr` | its 325 P picks, as `pickphase` writes them, the event numbered 0 | 2,674 | `c80e28d524a08de6ea1c5cd3259736ae48492b306a5c6fe1221c946ba597c7a8` |
| `lalor_blast_ev.zarr` | its event, as `pickphase`'s `eventsout=` writes it, starting 0.77 s into the cut (13:12:54.280 UTC) | 1,097 | `a44d017fe8e88845abcc9dfc50a9553a829fb840d9cff90b106112dd03c81f9a` |

Where it comes from: the hour file `128.03.06.13` (6 March 2013, 13:00
UTC), as the check read it with 20 s of the hour before, and the
picks of the check's chain (issue #500: `pickphase method=aic
before=0.3 after=0.15 unc=0.01` on the record high-passed at 2 Hz,
with the triggers of `stalta` on the band). The cut keeps every
station and the samples from the earliest pick less 0.52 s to the
latest plus 0.04 s (`before=` and `after=` of the defaults with 0.02 s
to spare), with `epoch1` its first sample and `o1` 0; the tables keep
the one event, its start rebased to the cut, and carry the cut's
`record_epoch1`.

The proof that the cut is the check's: `firstmotion` at the defaults
(`before=0.5 after=0.02 snr=3 nmin=60 frac=0.78`) gives on the whole
hour and on the cut the same label, counts and fraction, and the same
325 rows of `polout=`:

| `up=` | label | up | down | frac |
|---|---|---|---|---|
| -1 (the records' sense) | 1, a blast | 308 | 11 | 0.965517 |
| 1 | 0, not a blast | 11 | 308 | 0.034483 |

Six of the 325 picks have no first motion at `snr=3`.
