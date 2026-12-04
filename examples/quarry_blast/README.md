# A quarry blast on a nodal array: a real record

Updated 2026-12-03 21:59 MST

We take eight minutes of a real record, the vertical component at the
144 stations of a nodal array while a quarry blast 101 km away went
off, and do the first things done with any record: look at it, find
its loud windows, take its spectra, filter it, and check its first
arrival against the catalogue that lists the blast. Unlike the other
examples, the flow does not make its data: the record is not in the
repository until it is published, so the example needs a copy of it
on disk and `GB_EXAMPLE_DATA` naming the directory that holds it.

## The record

The array is the long-duration array of the WA DNR survey (the
Washington State Department of Natural Resources) in the Horse Heaven
Hills, Washington: 150 three-component 2 Hz nodes deployed in August
2025, of which 144 are in the record, kept as continuous volumes at
50 Hz. The record will be released openly with the survey's data
paper; until then it is not in this repository.

Published record: **(address to be added when the record is
released)**

The blast is the explosion the Pacific Northwest Seismic Network
catalogued as uw62192836: origin 22:31:04.770 UTC on 22 September
2025, at 45.6307 N, 121.1700 W, 1 km north-northeast of Dallesport,
Washington. It is 98.34 to 104.35 km from the stations, 101.45 km
from the median one.

The excerpt is `wadnr_quarry_blast_z.rsf`, one packed rsf file of
13,824,193 bytes: 24,000 samples of 0.02 s on axis 1 and one trace
per station on axis 2, in the order of the file it is cut from. Its
time axis is zero at the catalogued origin, so it runs from
$-184.77$ s to $295.21$ s, and its header names that instant as
`epoch1="2025-09-22T22:31:04.770Z"`: the absolute time of a sample
is the epoch plus its time. Thirteen of the 144 traces are zero
throughout. The samples are in the units of the array's volumes,
which we haven't clarified yet; nothing below depends on them.

`make_excerpt.py` cuts it from two of the survey's files: the
event-window file of this blast (`quarry_cache.npz`, the three
components of the 144 stations for 480 s from 22:28:00 UTC, cut from
the array's continuous volumes) and the station table (a csv with
`STATION`, `LAT` and `LON` for the same 144 stations, which gives the
distances). It refuses a file whose sizes, sample interval or start
time are not the ones `CFG` in `flow.py` names, writes the vertical
component, and writes its sha256 beside it. From this directory, with
the two paths and the directory filled in:

```sh
export GB_EXAMPLE_DATA=/a/directory/outside/the/repository
python3 make_excerpt.py /path/to/quarry_cache.npz \
    /path/to/144_stations_processed_with_data_latlon_w_running_days_LiDAR_elev.csv \
    --out "$GB_EXAMPLE_DATA"
```

prints:

```
wrote wadnr_quarry_blast_z.rsf and wadnr_quarry_blast_z.rsf.sha256: 144 traces of 24000 samples, 131 live, 13824193 bytes
sha256 204eeef5d72a33eec9cd04fdd8785bc5df050243ee619be987e7712083423697
distance from the blast: 98.34 to 104.35 km, median 101.45 km
```

Two runs write the same bytes. Keep the excerpt outside the
repository: it must not be committed before the record is released.

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
export GB_EXAMPLE_DATA=/the/directory/holding/the/excerpt
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the record and the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Without the variable the flow stops before it plans anything:

```
flow.py: this example reads a real record that is not in the repository: set GB_EXAMPLE_DATA to the directory holding wadnr_quarry_blast_z.rsf (README.md says how to make it)
```

The example check, `scripts/test_examples.py --flows examples`, skips
this example out loud when the variable is unset, because `flow.py`
names it in `NEEDS_ENV`; `--require-data` fails it instead, for a
machine that holds the record.

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py` and `make_excerpt.py` read theirs from
there too.

## The flow

`f.fetch` brings the record in from `GB_EXAMPLE_DATA` as a trusted
raw input. One task tapers the first and last 5 s of every trace with
`taper` and filters it with `bandpass` from 2 to 10 Hz, fourth order
at both corners, with `pad=y`. The traces carry a large constant
offset, and without the taper the padded filter rings on the step at
each end: the first and last second of the filtered traces come out
at 1.4 times their noise rms on the median trace and 7 times on the
worst. `envelope` takes the filtered record's envelope.

`segment` cuts the filtered record into 24 windows of 20 s, and
`transp plane=23` puts the windows on axis 3, the layout `winselect`
reads. `winselect keep=75` keeps the windows whose rms over all their
traces is at or below the 75th percentile, and writes which it kept
(`keepout=kept.rsf`) and every window's rms (`rmsout=winrms.rsf`).
The same `segment` and `transp`, then `psd`, give the one-sided power
spectral density of every window of every trace of the unfiltered
record, with a Hann taper.

For the figures, `smooth rect1=25` smooths the envelope over half a
second and `scale axis=1` brings each trace's largest value to one, so
a quiet station and a loud one draw alike; `window` cuts the filtered
record from 10 to 25 s and `scale axis=1` does the same to it. Three
python actions draw the figures.

`gb plan --tree` on a fresh copy:

```
filtered                 run  this task has not run before
|-- envelope             run  upstream filtered will rebuild
|   `-- section          run  upstream envelope will rebuild
|       `-- draw-record  run  upstream section and windows will rebuild
|-- windows              run  upstream filtered will rebuild
|   |-- quiet            run  upstream windows will rebuild
|   `-- draw-record      ...  shown above
`-- closeup              run  upstream filtered will rebuild
    `-- draw-blast       run  upstream closeup will rebuild
psd                      run  this task has not run before
`-- draw-spectra         run  upstream psd will rebuild
10 of 10 task(s) would run
```

`kept.rsf` and `winrms.rsf` are side outputs, written through
`winselect`'s parameters: they have no sidecars, `gb repro` names
them and does not compare them, and `gb clean --all` leaves them in
the directory.

`segment` and `transp` carry `epoch1` forward unchanged, so in
`windows.rsf` it is still bound to axis 1, which there is the time
within each window, and no longer names that axis's zero. Read
absolute times from the record, `filtered.rsf`, `envelope.rsf` or
`closeup.rsf`, where axis 1 is still the record's time.

## What check.py asserts, and why

```
ok   the record: sha256 204eeef5d72a... as in CFG; (n1, d1, o1, n2, live, epoch1) = (24000, 0.02, -184.77, 144, 131, '2025-09-22T22:31:04.770000000'), want (24000, 0.02, -184.77, 144, 131, '2025-09-22T22:31:04.770000000')
ok   winselect: dropped [8, 9, 10, 11, 12, 14] of 24; the blast's window is 10, the quiet ones [0, 1, 2, 3, 4, 5]; kept are those at or below 4.06e-07, the 75th percentile: True
ok   the loudest window: window 8 (-24.77 to -4.77 s), 98.9% of its energy on trace 62, more than 50%
ok   first arrival: median onset 17.25 s after the catalogued origin on 118 of 131 live traces, want 15.37 to 18.79 s (101.45 km at 6.0 km/s, 10% either way)
     apparent speed 5.88 km/s; onsets from 16.89 to 17.69 s (10th to 90th percentile)
ok   the passband: the blast over the noise 2.5 to 9.0 dB in each 1 Hz band from 2.0 to 10.0 Hz, at least 2.0; +0.5 to +1.0 dB from 13.0 to 20.0 Hz, within 1.5
ok   record.png: png of (800, 600) pixels, want (800, 600)
ok   blast.png: png of (800, 600) pixels, want (800, 600)
ok   spectra.png: png of (800, 600) pixels, want (800, 600)
```

- **The record is the one described here.** Its sha256 is the one in
  `CFG`, so every number below is about these bytes; its axes are
  50 Hz for 480 s at 144 stations, its `epoch1` is the catalogued
  origin, and 131 of its traces are live.
- **`winselect` drops the blast's window.** The catalogue puts the
  P arrival at the median station $101.45 / 6.0 = 16.91$ s after the
  origin, inside window 10 (15.23 to 35.23 s). `winselect`, which
  knows nothing of the catalogue, drops it, keeps windows 0 to 5 (all
  that end by $-60$ s, the quiet windows the spectra use), and keeps
  exactly the windows at or below the 75th percentile of the window
  rms that numpy's `quantile` gives, the dashed line of `record.png`.
- **The loudest window is not the blast's.** Window 8, from 25 to 5 s
  before the origin, has 8.7 times the median window's rms, and 98.9%
  of its energy is on one trace, number 62: a burst at that station
  that no other station recorded. An arrival the whole array recorded
  would spread its energy over the 131 live traces, about 1% on each,
  so more than half on one trace means one station. `winselect`
  judges a window by the rms of all its traces, so it drops this
  window and the next for that one station.
- **The first arrival comes when the catalogue says.** On each live
  trace the onset is the first sample from 10 to 25 s (the span of the
  close-up) at which the envelope reaches 4 times its own rms over the
  quiet span, from $-179.77$ s (past the taper) to $-60$ s; 118 of the
  131 live traces reach it there. Their median, 17.25 s, must be the
  travel time to the median station at 6.0 km/s, the speed allowed
  10% either way: 15.37 to 18.79 s. That allows for the P speeds of
  the upper crust, and a clock or an origin wrong by 2 s either way,
  the S wave, or another event fails it. The median onset gives
  5.88 km/s.
- **The passband is where the blast is.** For the window holding the
  P arrival and for the quiet windows, `check.py` takes the median
  density over the live stations, and compares their mean in each
  1 Hz band. From 2 to 10 Hz the blast's window carries 2.5 to 9.0 dB
  more than the quiet ones, at least 2 dB in every band; from 13 to
  20 Hz it carries 0.5 to 1.0 dB more, within 1.5 dB, so the blast
  adds almost nothing above the filter's high corner. These are this
  record's numbers, not a law: the smallest gain in the passband is at
  5 to 6 Hz, where a narrow line near 5.45 Hz in the first three quiet
  windows raises the noise. The blast is also 3 to 5 dB over the noise
  from 1 to 2 Hz, below the low corner, which is at the nodes' 2 Hz
  natural frequency.
- **The figures are pictures of the size asked for:** a PNG
  signature and a header of $8 \times 100$ by $6 \times 100$ pixels.

Changing `vp` to 3.3, `dist` to 150, `keep` to 90, `fhi` to 14,
`origin`, `nlive` or `size` in `CFG` after a run makes the matching
claim fail, which is how we know each one can.

## The figures

The flow writes [record.png](record.png): on the left the smoothed
envelope of the whole record, each trace scaled to its own largest
value, time down; on the right the rms of each window over the median
window's, with the level `keep=75` sets as a dashed line.

<!-- figure: record.png -->

The P arrival is the dark line across the array at about 17 s, and
the S arrival the dark band near 31 s; the 13 dead traces are white
columns. Trace 62 is nearly white: its largest value is its own burst,
near $-15$ s, and everything else on it is small beside that. Traces
11, 44, 55, 60, 69, 105, 113 and 137 are dark throughout: their
largest value is 2 to 5 times their noise, where the median live
trace's is 7.5 times. In the right panel windows 8 and 9 are the
burst, 8.7 and 5.1 times the median, and windows 10 and 11 are the
blast and its coda, 1.9 and 1.3 times.

[blast.png](blast.png) is the close-up, 10 to 25 s of the filtered
record, each trace scaled to its own largest value, with the P time
the catalogue predicts for the median station as a dashed line.

<!-- figure: blast.png -->

The onset is sharp on most traces, at the line or a few tenths of a
second after it; `check.py` puts eight in ten of them from 16.89 to
17.69 s, and the stations' distances from the blast differ by 6 km, a
second at 6 km/s.

[spectra.png](spectra.png) is the median density over the live
stations of the quiet windows and of the blast's window, the passband
shaded.

<!-- figure: spectra.png -->

The two curves are within about 1 dB of each other below 1 Hz and
above 13 Hz; between them the blast's window is above the quiet ones,
most from 2 to 5 Hz. Narrow lines near 4.1 and 5.5 Hz are in both and
change from window to window.

The figures are not kept in the repository: `gb run` draws them
beside this page.
