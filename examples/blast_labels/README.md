# Blast labels on an array record: from SEG-Y to a label and a place

Updated 2026-12-17 12:01 MST

We label two events of an array record as a blast or not, and place
them, from the field file on: the events found on a band, their P
onsets picked, the first motion of every pick read, a label for each
event, and its place from the same picks. This is the chain of
`docs/specs/blast-labels-v1.md` (sect. 3) that the Lalor Lake check of
its sect. 5 runs on real records, at the size of a test, on a
synthetic made for it: the Lalor records (Geological Survey of
Canada, provided by Saeid Cheraghi and Gilles Bellefleur) are not in
the repository.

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
On an Apple M4 Pro, `gb run` takes 2.2 s wall and `gb repro`
reproduces the 25 tasks bit for bit.

## The record

A python action writes 60 s at 2 ms from an 80-station surface array,
8 by 10 stations 150 m apart: an explosion at 20 s, 800 m below the
array, and a vertical strike-slip at 40 s, 900 m below it, in white
noise of rms 1, the P velocity 5000 m/s. Each arrival is a 40 Hz
sine decaying over 30 ms, its peak 40 times the noise. The
explosion's P is a compression at every station; the slip's is a
compression in two quadrants and a dilatation in the other two, each
station's arrival scaled by its radiation, so that stations near its
nodal planes record little. The samples follow the SEG standard, an
upward motion of the ground written as a negative number, as an
exploration recorder writes it.

## The steps, their parameters and why

**1. The field file.** `gbconvert` writes the record to SEG-Y and
reads it back as a field file is read: `gbconvert from=segy to=rsf
record.sgy raw.rsf hdr=none`. A field SEG-Y file needs `hdr=`, a table
of the trace headers or `none` to say they are dropped. The sample
interval comes from the reel header; the start does not, so `gbput
epoch1=2013-03-06T12:00:00.000Z` gives it, the UTC time of the first
sample. The reading says in one line that the file, a rev 1 file,
has no byte-order constant (rev 2 added one) and was read as
big-endian. A SEG-D record (`gbconvert from=segd`) gives its start
itself, and each trace's receiver line and point in its header table
(`hdr=`); a miniSEED one (`from=mseed`) its start and its channels'
`mseed_ids`. A field SEG-Y file whose traces hold
more than 65535 samples, as every Lalor hour does, is read with
`ns=`.

**2. The events, on a band.** `gbbandpass flo=20 fhi=100 nlo=4 nhi=4
pad=y`, the band where the arrivals stand above the noise; `pad=y` so
the end of each trace does not wrap onto its start. `gbstalta
sta=0.05 lta=10 on=4 off=1.5 coin=20 win=1 sigmas=5`: a short average
of 50 ms, a few periods of the band, a long one of 10 s, the trigger
on at 4 and off at 1.5; an event where 20 stations, a quarter of the
array, trigger within 1 s, longer than the moveout across it.
`sigmas=5` raises `coin=` above the count of trigger starts chance
gives within `win=` when that count is larger; here chance gives
2.54 and `coin=20` stands, but in a busy record it does not.

**3. The P onsets, on the record high-passed.** `gbbandpass flo=2
nlo=4 pad=y`, a decade below the band's low corner, then `gbpickphase
method=aic before=0.3 after=0.15 trig=trig.rsf eventsout=ev.rsf`: the
AIC onset from 0.3 s before each trigger to 0.15 s after it. Not on
the band: a zero-phase band spreads an arrival ahead of its onset, and
the AIC picks early there, the earlier the stronger the arrival
(`phase-picking-v1.md` sect. 1, issue #500).

**4. The first motions, on the record as recorded.** `gbfirstmotion
up=-1 nmin=10 picks=picks.rsf events=ev.rsf polout=pol.rsf rec.rsf
labels.rsf`. For each pick the level and the noise are the mean and
the rms of the 0.5 s before it (`before=`), and the first motion is
the sign of the first departure from the level of at least 3 times
the noise (`snr=`) within 0.02 s of the pick (`after=`). An event
with 78 percent or more of its first motions upward (`frac=`) is a
blast. These are the defaults the Lalor check set. Not on the band
nor on the high-passed record: a filter can put a lobe of the other
sign ahead of the arrival.

`nmin=` is set for the array. The default, 60, is for an array of
hundreds of stations, as Lalor's 336 are; on 80 every event would be
unknown at it. The spec's rule is twice the most first motions noise
alone gives an event, so the flow reads the same picks on the
record's noise alone, the same seed with the arrivals left out
(`noise.rsf`): at most 5 an event, so `nmin=10`.

**5. The place.** `gbttfield stations=stations.rsf vp.rsf ttp.rsf` on
a uniform 5000 m/s cube made with `gbmath`, 50 m between nodes, the
stations' x, y and depth in the cube's frame; then `gbhypoloc
ttp=ttp.rsf ground=vp.rsf hypo=start.rsf vpvs=1.73 picks.rsf
places.rsf`. `pickphase`'s picks are what `hypoloc` reads, with no step
between: the station is the trace's index, and the origin shift takes
up the times being from each event's start. `hypo=` holds one start,
which `hypoloc` takes for every event, and says so in one line.

**6. The figures.** For each event, `gbwindow min1= max1=` of the
record and `gbwiggle skip=2 picks=`, its picks as red bars; and a map
of its first motions, as `gbgraph points=pol.rsf stations=stations.rsf
color=motion event=` draws it. Two python actions serve them: one
writes an event's picks as the two columns (trace, time on the record)
that `wiggle` reads, since `wiggle` takes no event to choose; the
other calls the plotting `graph` runs, since a flow hands a task's
first input to its tool by position and `graph` would draw that as a
curve too.

The tools' lines from `gb run`:

```
read: convert: record.sgy: no byte-order constant in the reel header; read as big-endian, settled by the format code (endian= overrides)
events: stalta: 80 traces, 127 triggers, 2 events of 20 stations or more within win=1 (126 triggers in them), 0.0 s
events: stalta: coin=20 of coin=20 and sigmas=5: 127 trigger starts give 2.54 within win=1 by chance
picks: pickphase: 126 picks of 2 events written, from 126 triggers: 0 at the edge of their window, 0 in a window too short or flat; 0 events with fewer than four picks at three stations left out, 0.0 s
labels: firstmotion: 2 events labelled, 1 blast, 1 not a blast and 0 unknown; 125 of 126 P picks with a first motion, 100 up and 25 down, and of the rest 1 with no sample at snr= times the noise, 0 with a noise window under three samples or constant, 0 outside the record and 0 at a sample that is nan or inf; 0 picks of other phases passed over, 0.0 s
noise: firstmotion: 2 events labelled, 0 blasts, 0 not blasts and 2 unknown; 9 of 126 P picks with a first motion, 2 up and 7 down, and of the rest 117 with no sample at snr= times the noise, 0 with a noise window under three samples or constant, 0 outside the record and 0 at a sample that is nan or inf; 0 picks of other phases passed over, 0.0 s
hypoloc: hypoloc: hypo= holds one start, taken for each of the 2 events the picks name
hypoloc: hypoloc: 2 events, 126 picks, 1 start; converged 2, median misfit 0.0006 s
```

`gb plan --tree` on a fresh copy:

```
synthetic                              run  this task has not run before
`-- segy                               run  upstream synthetic will rebuild
    `-- read                           run  upstream segy will rebuild
        `-- rec                        run  upstream read will rebuild
            |-- band                   run  upstream rec will rebuild
            |   `-- events             run  upstream band will rebuild
            |       `-- picks          run  upstream hp and events will rebuild
            |           |-- labels     run  upstream rec and picks will rebuild
            |           |   |-- map0   run  upstream labels and stations will rebuild
            |           |   `-- map1   run  upstream labels and stations will rebuild
            |           |-- noise      run  upstream quiet and picks will rebuild
            |           |-- hypoloc    run  upstream picks, ttp, vp and start will rebuild
            |           |-- picks0     run  upstream picks will rebuild
            |           |   `-- draw0  run  upstream shown0 and picks0 will rebuild
            |           `-- picks1     run  upstream picks will rebuild
            |               `-- draw1  run  upstream shown1 and picks1 will rebuild
            |-- hp                     run  upstream rec will rebuild
            |   `-- picks              ...  shown above
            |-- labels                 ...  shown above
            |-- shown0                 run  upstream rec will rebuild
            |   `-- draw0              ...  shown above
            `-- shown1                 run  upstream rec will rebuild
                `-- draw1              ...  shown above
noise_alone                            run  this task has not run before
`-- quiet                              run  upstream noise_alone will rebuild
    `-- noise                          ...  shown above
vp                                     run  this task has not run before
|-- ttp                                run  upstream vp and stations will rebuild
|   `-- hypoloc                        ...  shown above
`-- hypoloc                            ...  shown above
stations                               run  this task has not run before
|-- ttp                                ...  shown above
|-- map0                               ...  shown above
`-- map1                               ...  shown above
start                                  run  this task has not run before
`-- hypoloc                            ...  shown above
25 of 25 task(s) would run
```

`gb repro` does not compare `ev.rsf`, `pol.rsf` and `trig.rsf`, and
says so: side outputs written through parameters have no sidecars.

## What check.py asserts

```
event 0 at 20.148 s (blast): label 1, 79 up, 1 down, frac 0.988; placed at 1500 1500 798 m, put at 1500 1500 800 m, 2.3 m away
  on the noise alone: label -1, 4 first motions
  with up=1 its fraction upward would be 0.013
event 1 at 40.206 s (slip): label 0, 21 up, 24 down, frac 0.467; placed at 1353 1652 872 m, put at 1350 1650 900 m, 28.1 m away
  on the noise alone: label -1, 5 first motions
the noise alone gives an event at most 5 first motions; nmin=10
```

- **`stalta` finds the two events and no other**, each starting
  within a second after the time it was put in, a second being the
  coincidence window.
- **The explosion is labelled a blast and the slip not a blast**, at
  the Lalor defaults with `up=-1`, the sense the record was written
  in. The slip's 46 picks are its stations away from the nodal
  planes; those near them did not trigger.
- **With `up=1` the explosion would read not a blast** (0.013 upward),
  which is why `up=` has no default.
- **The noise alone leaves both events unknown**, with at most half
  `nmin=` first motions an event, the rule `nmin=` is set by.
- **The explosion is placed within 20 m** of where it was put (2.3 m),
  and **the slip within one node of the cube, 50 m** (28.1 m): the
  slip's arrivals are weak near its nodal planes, so its picks there
  are less sure.

## Which sign is up

`up=` has no default; the manual of `firstmotion` says how to tell,
under this same title: from the record's metadata (the dip of the
vertical channel in its StationXML, SAC's `cmpinc`; a SEG-Y header's
impulse polarity code is a hint only), from the recording system's
convention (the SEG standard's, `up=-1`, as here and at Lalor), or
from an event whose first motion is known: run with `up=1`, and if a
blast reads downward at most stations, the sense is `up=-1`. Here,
with `up=1`, the explosion's fraction upward would be 0.013.

## What the label is evidence of

A blast where the array lies over or around its sources, as here and
at Lalor, so that its stations sample the P leaving the source in many
directions. On an array to one side of its events the label says only
how the P left toward the array: the WA DNR check of the spec's sect.
5 labels two quarry blasts not blasts and a shallow earthquake a
blast (#530). The defaults were set on Lalor labels not yet checked
against the mine's record of its blasts (#529).

## The figures

The flow writes [event0.png](event0.png) and
[event1.png](event1.png), each event as recorded with its P picks as
red bars, and [map0.png](map0.png) and [map1.png](map1.png), each
event's first motions on a map of the stations, upward red and
downward blue: the explosion upward at all but one station, the slip
in its four quadrants.

<!-- figure: event0.png -->
<!-- figure: map0.png -->
<!-- figure: event1.png -->
<!-- figure: map1.png -->

The figures are not kept in the repository: `gb run` draws them beside
this page, and the project site shows the ones drawn from the commit
the site was built from.

## What the Lalor check needs beyond this

Every step of the chain above is a gabbro tool, and so are the ones
the real check adds: the overlap of an hour with the hours beside it
(`gbwindow`, then `gbcat axis=1`, which refuses inputs that do not
follow on), the likeness of two events (`gbcorrelate minlag=` and
`gbstack op=argmax`), and the record's start and each trace's
receiver from its SEG-D original. Outside gabbro still: the time base's teleseism, whose
global travel time and instrument response no tool gives.
