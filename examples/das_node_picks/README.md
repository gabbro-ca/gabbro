# P and S picks with an SNR class, on a downhole fibre and 3C nodes

Updated 2026-12-19 11:36 MST

We pick P and S on a DAS record and a 3C node array, and give every
pick the SNR around it and a class, good, nominal or bad. The class
says how far a pick can be trusted. Catalogued events (a mine
catalogue, a surface shot) are picked in windows predicted from the
catalogue; detection with `stalta` finds events on its own. The
record is a synthetic made for it, where every onset is known; the
same flow picks real records from a directory named by
`DAS_NODE_DATA` (see "Your records" below).

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py` reads its known answers from there too.
On an Apple M4 Pro, `gb run` takes about 2 s.

## The record

Python actions write 24 s of a fibre down a vertical hole and back up,
56 channels 20 m apart at 2000 Hz (channels 0 and 55 at the surface,
27 and 28 at 540 m), and 8 surface 3C nodes at 1000 Hz, in white noise
of rms 1. Four sources: a shot at the surface 30 m from the hole at
4 s, and three events at 8, 13 and 18 s, 760, 1290 and 1860 m from
the deepest channel. P travels at 4750 m/s and S at 2750 m/s. On the
fibre the P is scaled by the squared cosine of the angle between the
ray and the fibre, the S by the sine of twice that angle, so the P is
weak and the S strong, as on a vertical fibre under events to one
side. On the nodes the P is on Z and the S on the horizontals. The
shot has no S. The peaks over the noise fall with distance, 8 and 24
(P and S) for the near event, 3 and 9, then 1.2 and 3. The catalogue
(`catalog.csv`) and the receivers (`das_receivers.csv`,
`geo_receivers.csv`) are written as csv, as a real catalogue would
be.

## The steps, their parameters and why

**1. The band and the high-pass.** `gbbandpass flo=40 fhi=250 nlo=4
nhi=4 pad=y` on the fibre (20 to 200 Hz on the nodes): the band where
the arrivals stand above the noise, for detection and for the SNR.
`gbbandpass flo=4 nlo=4 pad=y` (2 Hz on the nodes), a decade below the
band's low corner, for the picks: a zero-phase band spreads an
arrival ahead of its onset, and the AIC picks early on it
(`docs/specs/phase-picking-v1.md` sect. 1). The node horizontals are
one trace a node for the S, the length of (N, E): `gbmath
east=geo_e.rsf result="sqrt(input*input+east*east)" geo_n.rsf`.

**2. Detection.** `gbstalta sta=0.01 lta=2 on=4 off=1.5 coin=15
win=0.3 sigmas=5 none=empty trigout=das_trig.rsf`: a short average of
10 ms, a few periods of the band; `on=4` on the squared samples, a
ratio of 2 in amplitude; 15 channels, about 8 depths of the fold,
since each depth has a channel on the way down and one on the way
back up. A `win=` of 0.3 s, longer than the array's S less P time
(0.29 s at 1860 m), keeps each event's S inside its event.
`gbpickphase before=0.05 after=0.03 none=empty` then picks the first
arrival of each event on the high-passed record (`detected.csv`). A
record where `stalta` finds no event, or where no event detected
keeps four picks at three stations, gives tables of no rows
(`none=empty`), and the run goes on.

**3. The catalogue route.** A python action writes, for each
catalogued event and each trace, a trigger at the predicted P (or S)
time, in the layout of `stalta`'s `trigout=`; `gbpickphase` searches
from `before=` ahead of it to `after=` past it (0.03 s for P, 0.05 s
for S). The P is picked on the fibre and the node Z, the S on the
fibre and the node horizontals. A trace whose predicted S less P is
under 0.05 s, the S search's reach, gets no S window, so that window
never holds the P: the shot's near channels. A record and phase where
no event has a window on four traces or more, the fewest `gbpickphase`
keeps an event with, is not picked, and `gb plan` and `gb run` say so
in a line: a catalogue of a surface shot alone gives no S on a short
fibre. A phase picked where no event keeps four picks at three
stations, as for a catalogue of events off the record, is written
with no picks (`gbpickphase none=empty`), and the run goes on to the
tables and the figure.

**4. The SNR and the class.** For each pick, the rms of the band over
the 30 ms from the pick over the rms of the 50 ms ending 5 ms before
it. Good at 5 or more, bad below 2, nominal between. For an S pick
the denominator is the P coda, so the S counts only where it stands
above what precedes it. `picks.csv` holds every pick (event, record,
trace, phase, time, UTC, SNR, class), `events.csv` one row per event,
record and phase (magnitude, distance to the nearest receiver,
picks, median SNR and its class), and `events.png` each event on the
fibre with its picks.

## Your records

Set `DAS_NODE_DATA` to a directory holding these, and run `gb run`:

| file | what | needed |
| --- | --- | --- |
| `das.rsf` | the fibre, time in s on axis 1, a channel per trace, `epoch1` the UTC of axis 1's zero (the first sample is at `epoch1` plus `o1`) | yes |
| `catalog.csv` | `id, kind, origin_utc` and `x, y, z` or `lon, lat, depth`, and `mag` | yes |
| `das_receivers.csv` | `trace` and `x, y, z` or `lon, lat, depth` (or `elev`), in trace order | yes |
| `geo_z.rsf`, `geo_n.rsf`, `geo_e.rsf` | the nodes over the same window, a node per trace, `epoch1` | all four node files, or none |
| `geo_receivers.csv` | as `das_receivers.csv`, for the nodes | |

Positions are metres with z down, or longitude and latitude, made
metres east and north of the first DAS channel. A DAS patch read with
another package becomes `das.rsf` through `gabbro.create`, the samples
transposed so that time runs along axis 1, `o1=0` and the patch's
start written as `epoch1`. The records are hashed once, on the first
run; the csv tables on every `gb plan` and `gb run`, so an edit of the
catalogue or the receivers reruns what reads them. A record replaced
under the same name needs `gb run --verify=hash`. Node records in
miniSEED go through `gbconvert from=mseed channel=*Z` (and the two
horizontals), which puts nodes on one record only when they share a
start, a sample interval and a length, and names any that does not.
`check.py` has no truth to hold real picks to, and says so.

The tools' lines from `gb run`:

```
das_events: stalta: 56 traces, 247 triggers, 4 events of 15 stations or more within win=0.3 (174 triggers in them), 0.0 s
das_events: stalta: coin=15 of coin=15 and sigmas=5: 247 trigger starts give 3.37 within win=0.3 by chance
das_first: pickphase: 170 picks of 4 events written, from 174 triggers: 4 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
das_p: pickphase: 191 picks of 4 events written, from 224 triggers: 33 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
das_s: pickphase: 179 picks of 4 events written, from 190 triggers: 11 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
geo_p: pickphase: 30 picks of 4 events written, from 32 triggers: 2 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
geo_s: pickphase: 28 picks of 4 events written, from 29 triggers: 1 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
```

and the line each event's picks print, from the `picks` task:

```
das  shot1  P   45 picks  median snr   1.23  bad
das  ev_g   P   54 picks  median snr   2.65  nominal
das  ev_n   P   47 picks  median snr   1.00  bad
das  ev_b   P   45 picks  median snr   0.94  bad
das  shot1  S   19 picks  median snr   1.05  bad
das  ev_g   S   56 picks  median snr  11.11  good
das  ev_n   S   56 picks  median snr   4.84  nominal
das  ev_b   S   48 picks  median snr   1.56  bad
geo  shot1  P    8 picks  median snr   1.21  bad
geo  ev_g   P    7 picks  median snr   2.72  nominal
geo  ev_n   P    8 picks  median snr   1.00  bad
geo  ev_b   P    7 picks  median snr   1.22  bad
geo  shot1  S    5 picks  median snr   0.87  bad
geo  ev_g   S    8 picks  median snr   4.06  nominal
geo  ev_n   S    8 picks  median snr   3.62  nominal
geo  ev_b   S    7 picks  median snr   1.45  bad
```

`gb plan --tree` on a fresh copy:

```
das                       run  this task has not run before
|-- das_band              run  upstream das will rebuild
|   |-- das_events        run  upstream das_band will rebuild
|   |   `-- das_first     run  upstream das_hp and das_events will rebuild
|   |       `-- detected  run  upstream catalog, das_band and das_first will rebuild
|   |-- detected          ...  shown above
|   |-- picks             run  upstream catalog, das_band, das_p, das_s, geoz_band, geo_p, geoh_band and geo_s will rebuild
|   |   |-- events        run  upstream picks, catalog, das_rx and geo_rx will rebuild
|   |   `-- draw          run  upstream das_band, picks and catalog will rebuild
|   `-- draw              ...  shown above
|-- das_hp                run  upstream das will rebuild
|   |-- das_first         ...  shown above
|   |-- das_p             run  upstream das_hp and das_pwin will rebuild
|   |   `-- picks         ...  shown above
|   `-- das_s             run  upstream das_hp and das_swin will rebuild
|       `-- picks         ...  shown above
|-- das_pwin              run  upstream das, catalog and das_rx will rebuild
|   `-- das_p             ...  shown above
`-- das_swin              run  upstream das, catalog and das_rx will rebuild
    `-- das_s             ...  shown above
geo_z                     run  this task has not run before
|-- geoz_hp               run  upstream geo_z will rebuild
|   `-- geo_p             run  upstream geoz_hp and geo_pwin will rebuild
|       `-- picks         ...  shown above
|-- geoz_band             run  upstream geo_z will rebuild
|   `-- picks             ...  shown above
|-- geo_pwin              run  upstream geo_z, catalog, geo_rx and das_rx will rebuild
|   `-- geo_p             ...  shown above
`-- geo_swin              run  upstream geo_z, catalog, geo_rx and das_rx will rebuild
    `-- geo_s             run  upstream geoh_hp and geo_swin will rebuild
        `-- picks         ...  shown above
geo_n                     run  this task has not run before
`-- geo_h                 run  upstream geo_n and geo_e will rebuild
    |-- geoh_hp           run  upstream geo_h will rebuild
    |   `-- geo_s         ...  shown above
    `-- geoh_band         run  upstream geo_h will rebuild
        `-- picks         ...  shown above
geo_e                     run  this task has not run before
`-- geo_h                 ...  shown above
catalog                   run  this task has not run before
|-- detected              ...  shown above
|-- das_pwin              ...  shown above
|-- das_swin              ...  shown above
|-- geo_pwin              ...  shown above
|-- geo_swin              ...  shown above
|-- picks                 ...  shown above
|-- events                ...  shown above
`-- draw                  ...  shown above
das_rx                    run  this task has not run before
|-- das_pwin              ...  shown above
|-- das_swin              ...  shown above
|-- geo_pwin              ...  shown above
|-- geo_swin              ...  shown above
`-- events                ...  shown above
geo_rx                    run  this task has not run before
|-- geo_pwin              ...  shown above
|-- geo_swin              ...  shown above
`-- events                ...  shown above
28 of 28 task(s) would run
```

## What check.py asserts

```
good       88 picks,  97% within 5 samples, median error   0.9 samples
nominal   114 picks,  82% within 5 samples, median error   1.3 samples
bad       226 picks,   9% within 5 samples, median error  40.2 samples
ev_g das S: good
ev_n das S: nominal
ev_b das P: bad
ev_b das S: bad
detection: 4 events, starting at 4.006, 8.161, 13.470, 18.570 s
detection, ev_g: 55 first arrivals, median +0.5 samples from its P
detection, ev_n: 56 first arrivals, median +0.8 samples from its S
detection, ev_b: 38 first arrivals, median -1.5 samples from its S
own records, shot1 alone on a fibre at 10 m: exit 0, picked [('das', 'P')], S not picked
own records, events before, after and at the start: exit 0, drawn shot1, ev_g, ev_early, ev_early from -0.01025 s
own records, the catalogue edited: detected, das_pwin, das_p, das_swin, das_s, picks, events, draw would run
own records, one event after the record: exit 0, 0 picks, 2 phases written with no rows
own records, noise alone: exit 0, 0 detected, 0 picked, tables of no rows from stalta (1) and pickphase (3)
own records, o1=1 and epoch1 1 s earlier: exit 0, 370 of 370 picks at the same utc, 370 on the synthetic
ok
```

- **The class says how far a pick can be trusted.** Of the catalogue
  route's picks, 90% or more of the good ones and 70% or more of the
  nominal ones lie within 5 samples of the true onset, and 30% or
  fewer of the bad ones. The margins under the 97%, 82% and 9%
  measured leave room for another draw of the noise, and fail a
  picker that moves off its onsets or an SNR that no longer sorts
  them.
- **The classes follow distance.** On the fibre the near event's S is
  good, the middle one's nominal, and the far one's P and S bad.
- **Detection takes the S for the P where the P is weak.** `stalta`
  finds the four sources; the near event's first arrivals are on its
  P (within 5 samples), and the two far events' on their S (within
  10 samples), 0.2 and 0.3 s after the P. Their SNR is high, so the
  class does not flag them: catalogued events are picked by the
  catalogue route, and a detected event's first arrival is held to
  its predicted P or to its moveout across the fibre before it is
  called a P.
- **The flow runs on records of one's own.** From the synthetic's
  fibre and tables, `check.py` makes six directories for
  `DAS_NODE_DATA` and runs the flow in each, under 10 s in all. A shot
  alone on a fibre at 10 m, where no S window reaches four traces, is
  picked for its P, with a line saying the S is not. Events before,
  after and at the start of the record run through, and the figure
  draws the three on the record, the one at the start from its first
  sample, 0.01 s before its origin. An edit of an origin time in the
  catalogue reruns its windows, picks, tables and figure. A catalogue
  of one event after the record runs through with no picks, its P and
  S written with no rows, and a record of noise alone with nothing
  detected or picked. A record with `o1=1` and `epoch1` a second
  earlier puts every pick at the same UTC.

## The figure

`events.png`: each source on the fibre from 0.05 s before its origin
to 0.75 s after it, the band in grey, the P picks in blue and the S
picks in red, each panel titled with its classes. A window is cut to
the record, and an event with none of its window on the record is
left out. The good and nominal picks lie on the arrivals; the bad
ones scatter. The figure is written by the flow and is not kept in
the repository.
