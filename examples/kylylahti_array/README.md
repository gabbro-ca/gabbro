# The Kylylahti array: two minutes of ambient noise over a mine

Updated 2026-12-30 01:39 MST

We take two minutes of a real continuous record, 994 stations on 19
lines over a working mine in eastern Finland, and do four things with
it: look at it on the map and in frequency, follow a vehicle along a
road, steer the whole array as a beam, and correlate one line with
its first station. The recordings are published and openly licensed,
but an hour of them is 6.8 GB, so the record is not in the repository:
the example needs a copy of it on disk and `GB_EXAMPLE_DATA` naming the
directory that holds it. The station positions and the outlines of the
roads and the mine are small, and are the two tables beside this page.

## The data

The Kylylahti 3D passive survey recorded ambient noise in August and
September 2016 at the Kylylahti polymetallic mine in Polvijärvi,
Finland: 994 stations over 3.5 by 3 km, on 19 lines 200 m apart with a
station every 50 m, each a recorder with six 10 Hz vertical geophones
bunched together, for 20 hours a day over 30 days. The published
recordings are that data resampled from 2 ms to 4 ms, the mean removed
and the gaps filled with zeros, as 600 hourly MATLAB files of one
matrix each, 994 traces of 900,000 samples. Their units are not
stated; nothing below depends on them.

- **The set:** "Kylylahti 3D virtual seismic survey (unprocessed
  ambient-noise recordings)", version 2, Fairdata,
  <https://doi.org/10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe>,
  licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **The paper** that describes the survey and what was made of it:
  Solid Earth, 13, 705-723 (2022),
  <https://doi.org/10.5194/se-13-705-2022>.
- **The page to download from:**
  <https://etsin.fairdata.fi/dataset/a5a04b82-6270-4e44-b357-a1344180bc1f/data>.
  The page checks for a browser before a download; its "Download
  options" button gives a `wget` line for one file that can be run on
  another machine.

Two of its files are used:

| file | bytes | sha256, as the publisher gives it |
|---|---|---|
| `Ambient-noise recordings/gather_228.02.mat` | 6,833,714,441 | `19f455a16597049aa232c38f5893e6ce678fd8d0eb3d6ade78d564ba3e3abd6c` |
| `Ambient-noise recordings/Supporting files/Kylylahti_array_coordinates.mat` | 12,721 | `5caac69ea6becd5c82d79261ede816b1a1335ea2e463e2b0dacb37f09cbd1ac7` |

`gather_228.02.mat` is the hour from 02:05 to 03:05 UTC on 15 August
2016, day 228 of the year: each file starts five minutes after the
hour its name gives, and local time was three hours ahead, so 05:05 to
06:05 on a Monday morning. It is not among the 76 hours the set lists
as holding active shots.

## The record

The record is `kylylahti_228_02_0249.rsf`, one packed rsf file of
119,280,212 bytes: 30,000 samples of 0.004 s on axis 1 and one trace
per station on axis 2, in the order of the gather's columns, which is
line 1 to line 19. It is the two minutes from 2640 s into the hour:
its time axis starts at zero and its header names that instant as
`epoch1="2016-08-15T02:49:00Z"`, as exact as the five minutes above.
The samples are the file's doubles rounded to single precision, a
change of at most $6 \times 10^{-8}$ of each value. Nine of the 994
traces are zero throughout.

`make_excerpt.py` cuts it. It holds the gather to the publisher's
sha256 first, reads the window with `gabbro.io.hdf5` (a MATLAB 7.3 file
is HDF5, and only the chunks of the window are read), and writes the
record with its sha256 beside it. From this directory:

```sh
export GB_EXAMPLE_DATA=/a/directory/outside/the/repository
python3 make_excerpt.py /path/to/gather_228.02.mat --out "$GB_EXAMPLE_DATA"
```

prints:

```
wrote kylylahti_228_02_0249.rsf and kylylahti_228_02_0249.rsf.sha256: 994 traces of 30000 samples, 985 live, 119280212 bytes
sha256 d9afc15887a2ef0800ec8ce455d5bab1d015f30e9ccc3df9911a56709f290ab9
```

It needs gabbro's python package and numpy, and nothing of MATLAB.

## The tables

`stations.csv` has a row per station in the order of the record's
traces: its peg (the line's number, then the station's place on the
line in two digits: `101` to `1960`), its line, and its `x` and `y` in
metres. `outlines.csv` has the points of three outlines: `road_1` and
`road_2`, the two roads that cross in the middle of the array, and
`mine_fence`, the fence of the mine. The coordinates are those of the
set's own file, in a national grid it does not name (the description
of the set's processed companion names KKJ zone 4 for its
coordinates, and these fit it); the set gives no elevations.

`make_tables.py` wrote both from `Kylylahti_array_coordinates.mat`,
a MATLAB level 5 file that `gabbro.io.mat5` reads, with every number
as the shortest text that reads back to the same double:

```sh
python3 make_tables.py /path/to/Kylylahti_array_coordinates.mat
```

```
wrote stations.csv: 994 rows, sha256 198416d64b521e11b638b0fb3f8ecf75775f2874334e31443fb32c1b8366b85c
wrote outlines.csv: 83 rows, sha256 e30f18319b38fbbacf730af21d603f300525a26bd9b18d3936c7453d3bb862be
```

The tables are part of the set, under its licence, with the changes
this section states; the credit is at the end of this page.

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
export GB_EXAMPLE_DATA=/the/directory/holding/the/record
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the record and the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Without the variable the flow stops before it plans anything:

```
flow.py: this example reads a record that is not in the repository: set GB_EXAMPLE_DATA to the directory holding kylylahti_228_02_0249.rsf (README.md says how to make it)
```

The example check, `scripts/test_examples.py --flows examples`, skips
this example out loud when the variable is unset, because `flow.py`
names it in `NEEDS_ENV`; `--require-data` fails it instead, for a
machine that holds the record. A run takes about two seconds and
leaves about 310 MB of outputs beside the flow, which `gb clean --all`
removes.

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py`, `make_excerpt.py` and `make_tables.py`
read theirs from there too.

## The flow

`f.fetch` brings the record in from `GB_EXAMPLE_DATA` as a trusted raw
input, and the two tables as inputs that may change. `gb plan --tree`
on a fresh copy:

```
rms                    run  this task has not run before
`-- draw-map           run  upstream rms will rebuild
psd                    run  this task has not run before
`-- draw-spectra       run  upstream psd will rebuild
envelope               run  this task has not run before
|-- tpeak              run  upstream envelope will rebuild
|   `-- draw-track     run  upstream envelope and tpeak will rebuild
`-- draw-track         ...  shown above
recs                   run  this task has not run before
`-- beam               run  upstream beamwin and recs will rebuild
    `-- draw-beam      run  upstream beam will rebuild
beamwin                run  this task has not run before
`-- beam               ...  shown above
linewin                run  this task has not run before
|-- source             run  upstream linewin will rebuild
|   `-- corr           run  upstream linewin and source will rebuild
|       `-- draw-corr  run  upstream corr will rebuild
`-- corr               ...  shown above
15 of 15 task(s) would run
```

The flow has four parts, each a result that `gb run` can be asked for
by name (`look`, `vehicle`, `beam`, `line`).

**A first look.** `stack axis=1 op=rms` gives the rms of each trace.
`segment` cuts the record into 12 windows of 10 s, `transp plane=23`
puts the windows on axis 3, and `psd` takes the power spectral
density of every window of every trace. Two python actions draw the
rms on the map and the spectra of three groups of stations.

**A vehicle on the road.** `bandpass` from 8 to 30 Hz, `envelope`,
and `smooth rect1=500` (two seconds) give how loud each station is
through time in the band of road noise; `stack axis=1 op=argmax`
then gives, for each station, the time at which it is loudest. An
action draws the envelopes of the stations within 60 m of `road_2` in
order along the road.

**The beam.** An action writes the stations' positions as
`beamsteer` reads them (`recs.rsf`, n1 = 2). The record is band-passed
from 3 to 5 Hz, cut into the same 10 s windows, and each trace of each
window is divided by its largest value with `scale axis=1`.
`beamsteer` then steers the 994 traces over a grid of horizontal
slowness, 41 values each way to 1 s/km, and sums the panels of the 12
windows. The scaling is what makes the beam the array's and not a few
stations': the loudest station, 9 m from the road, is 55 dB over the
median one, and without the scaling the ring below is 1.1 times the
panel's median, where with it it is 11.6.

**One line against its first station.** `window` takes the 59
stations of line 16, `bandpass` 4 to 12 Hz, and `segment`, `transp`
and `scale` cut six windows of 20 s with each trace scaled.
`window n2=1` and `spray` repeat the line's first trace beside every
other, `correlate maxlag=500` cross-correlates each trace with it over
lags of 2 s either way, and `stack axis=3` sums the six windows.

## What check.py asserts, and why

```
ok   the record: sha256 d9afc15887a2... as in CFG; (n1, d1, o1, n2, live, epoch1) = (30000, 0.004, 0.0, 994, 985, '2016-08-15T02:49:00.000000000'), want (30000, 0.004, 0.0, 994, 985, '2016-08-15T02:49:00.000000000'); no record at pegs 118, 147, 337, 341, 827, 912, 1554, 1635, 1817
ok   the tables: 994 stations on lines 1 to 19, outlines road_1, road_2, mine_fence; sha256 stations.csv 198416d64b52..., outlines.csv e30f18319b38... as in CFG
ok   the band: 94.9% of the median spectrum's power from 10 to 90 Hz, at least 90%; from 110 to 125 Hz 1.1e-04 of the band's level, at most 1e-03
ok   the loud stations: 92% of the 98 loudest are within 250 m of the mine's fence or a road, at least 80%; 42% of all stations are
     the loudest: peg 1439, 55 dB over the median station
ok   the vehicle: 21.8 m/s (78 km/h) along the road, want 15 to 30; R squared 0.995 on 23 stations within 60 m of it, at least 0.98 on 15
     from 1984 to 3814 m along the road (the roads cross at 1805 m) between 23 and 109 s; misfit 42 m rms
ok   the beam: a ring at 0.35 s/km, 2.86 km/s, want 2.3 to 3.3; its mean 11.6 times the panel's median, at least 5.0
     the largest value, 0.25, is at 0.34 s/km, travelling toward 63 degrees east of north
ok   the correlation: line 16 against its first station moves out at 2.35 km/s toward it over 37 stations, want 2.0 to 3.3; the envelope along that line 2.56 times that along its mirror at positive lags, at least 2.0
     the road crosses the line at its station 40 of 59 (peg 1641), 2013 m from the first
ok   map.png: png of (800, 600) pixels, want (800, 600)
ok   spectra.png: png of (800, 600) pixels, want (800, 600)
ok   track.png: png of (800, 600) pixels, want (800, 600)
ok   beam.png: png of (800, 600) pixels, want (800, 600)
ok   corr.png: png of (800, 600) pixels, want (800, 600)
```

- **The record and the tables are the ones described here.** Their
  sha256 are those in `CFG`, so every number below is about these
  bytes; the record's axes are 250 samples a second for 120 s at 994
  stations, its `epoch1` is 02:49:00 UTC, and the nine stations with
  no record are named by peg.
- **The power is where the survey's paper puts it.** The median
  spectrum over the 985 live stations has 94.9% of its power from 10
  to 90 Hz; the paper finds the most energy from 25 to 90 Hz, in two
  regimes, 10 to 30 and 40 to 90 Hz.
  From 110 to 125 Hz the level is $10^{-4}$ of the band's, the mark
  of the filter that came before the resampling to 250 samples a
  second: a record with content up to its Nyquist frequency would
  fail this.
- **The loud stations are at the mine and along the roads.** Of the
  98 loudest stations by rms, one in ten, 92% are within 250 m of the
  mine's fence or of a road, where 42% of all stations are. The paper
  names the same sources: the mine, and two busy roads that meet at a
  roundabout in the middle of the array.
- **A vehicle drives the road at a road's speed.** South of where the
  roads cross, the 23 stations within 60 m of `road_2` are each
  loudest at a time that grows steadily along the road: a straight
  line through those times fits with $R^2 = 0.995$ and a misfit of
  42 m, and its slope is 21.8 m/s, 78 km/h. The claim allows 15 to
  30 m/s. Nothing but a source moving along the road gives that
  line; the roads' outlines are the set's, not fitted here.
- **The beam is a ring of surface waves.** Summed over 12 windows,
  the 3 to 5 Hz beam is largest on a ring of slowness 0.35 s/km,
  2.86 km/s, 11.6 times the panel's median: waves crossing the array
  at one speed from many directions. That is a surface wave's phase
  speed in crystalline rock: the survey's paper beamforms the same
  band and reads its arrivals from 1 to 3 km/s as surface waves. The
  claim allows 2.3 to 3.3 km/s.
- **The correlation moves out toward the first station.** Between
  the line's first station and where `road_2` crosses the line, 2 km
  along it, the correlation's envelope lies along lag = $-$distance
  / speed with a speed of 2.35 km/s, and is 2.56 times as large
  there as along the mirror line at positive lags. So the energy
  travels one way, from the road toward the line's end, at a surface
  wave's speed; the envelope moves at the group speed, which is why
  the range allowed starts lower than the beam's, at 2.0 km/s.
- **The figures are pictures of the size asked for.**

Changing `nlive`, `reach` to 40, `fhi` to 40, `side` to 400, `dring`
to 0.0003, `vscan` to start at 3400, or `size` in `CFG` after a run
makes the matching claim fail, which is how we know each one can.

## What the correlation is not

The correlation of the last part is the first step of seismic
interferometry, and two minutes of it are not a virtual-source
gather. A gather of that kind needs noise arriving from all around,
or enough time for it to average out; the survey's paper stacks
hundreds of hours and selects the panels it keeps. Here one road
carries most of the energy in the band, so the correlation shows the
road: every station between the first one and the road hears the
same waves later the farther it is from the road, and the moveout is
one-sided. Past the crossing the pattern breaks up. A flow that
reads a one-sided moveout as a velocity without asking where the
sources are has measured the sources.

## The figures

The flow writes [map.png](map.png): the stations coloured by their
rms over the median station's, the two roads in black, the mine's
fence in red, and the nine stations with no record as crosses.

<!-- figure: map.png -->

The lines run west-north-west to east-south-east, line 1 in the
north. The loud stations trace both roads and fill the mine's fence;
between them, most stations are within a few dB of the median.

[spectra.png](spectra.png) is the median power spectral density of
three groups: the 128 stations within 250 m of the mine's fence, the
290 within 250 m of a road and not of the mine, and the 567 others.

<!-- figure: spectra.png -->

All three rise from 2 Hz to a plateau from 10 Hz to near 100 Hz and
fall steeply above it. The stations by the roads are the loudest
from 10 to 30 Hz; those at the mine carry narrow lines near 8.6 and
30 Hz, which the others lack.

[track.png](track.png) shows the envelopes of the roadside stations
of `road_2` against time, ordered by distance along the road, with
the time each is loudest south of the crossing and the line through
them.

<!-- figure: track.png -->

The vehicle passes the crossing near 15 s and leaves the array at
110 s. North of the crossing a second trace runs the other way, from
1.3 km at 57 s to 0.35 km at 95 s: another vehicle, driving north,
which the check does not use.

[beam.png](beam.png) is the slowness panel of the beam, with the ring
the check finds as a dashed circle.

<!-- figure: beam.png -->

The ring is brightest to the north-east, waves travelling that way
from sources to the south-west. The fainter patches at the panel's
upper and lower edges are the same ring repeated: the lines are
200 m apart, and at 4 Hz a slowness 1.25 s/km larger across the
lines gives the same delays.

[corr.png](corr.png) is the correlation of line 16 with its first
station, each trace scaled to its own largest value, with the line
the check fits and the place where `road_2` crosses.

<!-- figure: corr.png -->

The dark and light bands that slope up to the right are the moveout;
they end at the road. One column near 1.7 km is grey: one of the
nine stations with no record.

The figures are not kept in the repository: `gb run` draws them
beside this page.

## Credit

The record and the two tables are taken from "Kylylahti 3D virtual
seismic survey (unprocessed ambient-noise recordings)", version 2,
published through Fairdata,
<https://doi.org/10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe>, and
used under the Creative Commons Attribution 4.0 International
licence, <https://creativecommons.org/licenses/by/4.0/>. The page the
DOI opens names the set's creators and rights holders. Changes made
here: the record is a two-minute window of one hourly file, in single
precision, as an rsf file; the tables are the positions, pegs and
outlines of the set's coordinates file as text. The survey is
described in Solid Earth, 13, 705-723 (2022),
<https://doi.org/10.5194/se-13-705-2022>.
