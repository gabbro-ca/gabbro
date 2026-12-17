# Blast labels for the picker's events: spec, v1

Updated 2026-12-17 01:39 MST

Status: proposed 2026-12-14 22:12 MST; D1 to D6 ruled by the
maintainer the same evening, between about 23:05 and 23:40 MST (sect.
7). Built 2026-12-15 as `firstmotion`, with S1 to S6 of sect. 4 in the
reference suite; the Lalor check of sect. 5 is still to run. The
maintainer ruled on 2026-12-14 (issue
#403) that the picker does not label a blast as one: that is a step of
its own, after the events and their picks, checked on the Lalor Lake
records, and to be built as soon as those records are in hand ("if we
have Lalor available then lets do it now"). They are. The spec is
accepted once the Lalor check has set the defaults of sect. 3 (D3).

**Changed 2026-12-17 01:39 MST (issue #403): the first motion is read
from the level of the noise window, not from zero.** The Lalor records
as recorded carry an offset: on the hour from 13:00 UTC of 6 March
2013, 88 percent of the P picks have a negative mean over the half
second before the pick, at 331 of the 336 stations, a median 0.06 of
the noise's rms. With `up=-1` a negative sample is upward, so read from
zero the first motions of noise alone came out upward at a median
0.67 of each window (`snr=3` and `after=` 0.02 to 0.1 s, the windows
of five first motions or more of 1,140 over 228 hours), and those of
the events that are not blasts at a median 0.58, nearer the blasts
than their motions make them. The level $\mu$ is now the mean of the noise
window, $\sigma$ the rms about it, and the first motion the sign of a
sample's departure from $\mu$ (sect. 2); a constant noise window gives
$\sigma = 0$ as one of zeros did. S8 holds it.

**Changed 2026-12-15 00:49 MST (issue #403): the spec says what
`firstmotion` does where it was silent.** The pick's sample and its
windows (sect. 2), the numbering of the events and `record_epoch1` on
both tables (sect. 3 Output), the spellings of `up=` it takes, the
refusal of a table given for the other and of an `events=` start
outside the record, and the line for a short `before=` (sect. 3
Refusals); and S1 and D3 carry the noise the placeholders let
through.

**Changed 2026-12-15 00:21 MST (issue #403): what building it
showed.** The chain of sect. 3 gave no `up=`, which D4 makes
required, so it was refused; it now gives `up=1`. A noise window of
zeros alone, as a gap is, gives $\sigma = 0$, under which every sample
clears `snr=` times $\sigma$ and the ratio of `polout=` has no value;
such a pick, and one with a nan or an inf among the samples read, now
has no first motion (sect. 2). And the outputs say what they hold
where nothing decided: $f$ is nan for an event with no first motion,
and the ratio of `polout=` is 0 for a pick without one (sect. 3).

## 1. What a label is

An event of `stalta`, with the P picks `pickphase` made in it
(`phase-picking-v1.md`), is given one label: a blast, not a blast, or
unknown, with the counts that decided it. "Not a blast" covers an
earthquake and an event a mine induces. An event whose evidence is too
thin is unknown, never a guess, and the counts that made each label are
written beside it, so a reader can see why and redraw the line.

The labels serve two uses. A catalogue of earthquakes or of a mine's
induced events is cleaned of its blasts before its rates or locations
are read. And the blasts themselves are sources of known kind, often of
known time and place: Girard and Shragge (2020b) masked the Lalor Lake
mine's blasts out of the ambient record because they dominate any
correlation.

## 2. The evidence: the first motion of P

An explosion pushes the rock outward in every direction, so the first
motion of its P wave is a compression at every station (Stein and
Wysession, 2003). A P wave reaches the surface from below, so a
compression moves a vertical sensor up. A shear slip sends
compressions into two quadrants and dilatations into the other two,
and a mine also has sources whose first motions are dilatations, such
as a collapse (Hasegawa et al., 1989; Gibowicz and Kijko, 1994). An
array that surrounds and overlies its sources samples enough
directions to tell these apart: the Lalor Lake records are 336
vertical geophones over and around the mine (Girard and Shragge,
2020b).

**The first motion of one pick.** For each P pick (phase 0) at a time
$t_p$ on a station, the pick's sample is the one nearest $t_p$; over
the `before=` seconds of samples before it, the level $\mu$ is their
mean and the noise $\sigma$ their root mean square about $\mu$. The
first motion is the sign of the departure from $\mu$ of the first
sample from the pick's on, its own included (the pick of `pickphase`
is the onset, the first sample of the arrival), within `after=`
seconds, whose departure from $\mu$ is at least `snr=` times
$\sigma$, multiplied by `up=` (sect. 3) so that $+1$ is upward. The
level is the record's own offset, which a record as recorded can
carry: read from zero, the first motions of noise alone take the
offset's sign, and so do an event's weakest (sect. 5). A pick with no
such sample, with a noise window shorter than three samples or
constant ($\sigma = 0$, as in a gap of zeros), with a nan or an inf
among the samples read, or outside the record, has no first motion
and is not counted.

**The label of one event.** Of its picks with a first motion, $n_u$
are upward and $n_d$ downward, $n = n_u + n_d$. With $n$ below
`nmin=` the event is unknown. Otherwise it is a blast when the
fraction $f = n_u / n$ is at least `frac=`, and not a blast when it is
below. A collapse ($f$ near 0) and a slip (mixed) are both not blasts;
the counts say which kind of not.

**Other evidence, not used in v1.** Blasts follow a mine's or a
quarry's working hours, and Wiemer and Baer (2000) map them in a
catalogue by the ratio of events by day to events by night. The
spectra of a ripple-fired blast, many charges fired in a short
sequence, carry bands that are periodic in frequency and the same at
every time of the coda (Hedlin et al., 1989, 1990), and the ratio of
spectral amplitudes between bands separates quarry blasts from
earthquakes in southern California (Allmann et al., 2008). Mine
seismology also classifies records by statistical models over many
measured parameters (Malovichko, 2012; Vallejos and McKinnon, 2013;
Dong et al., 2016), which need a labelled set to train on. v1 reports
each event's start, so the hour can be read from it, and leaves the
rest out (sect. 6).

## 3. Interface

One tool, `firstmotion` (D1):

```
gbbandpass ... rec.rsf band.rsf
gbstalta ... trigout=trig.rsf band.rsf events.rsf
gbpickphase trig=trig.rsf eventsout=ev.rsf band.rsf picks.rsf
gbfirstmotion up=1 after=0.1 picks=picks.rsf events=ev.rsf \
    polout=pol.rsf rec.rsf labels.rsf
```

**Inputs.** The record as recorded (time in seconds on axis 1, one
trace per station on axis 2), not the band `pickphase` picked: the
picks are made on the band and the first motions are read on the
record the band was cut from. A zero-phase filter, as `bandpass` is,
spreads an arrival ahead of its onset in lobes of alternating sign,
so a first motion read on its output can be the sign of a lobe
rather than of the arrival (S7, sect. 4). A pick made on such a band
falls before the onset, the earlier the stronger the arrival (issue
#500), so `after=` must reach from the pick to the onset. The picks
(`picks=`, n1 = 5,
`pickphase_columns=event,station,phase,time,unc`) and the events
(`events=`, `pickphase`'s `eventsout=`, n1 = 3: the event, its start,
its picks). A pick's time on axis 1 is its event's start plus its
time. Phases other than 0 are passed over. The keys `record_epoch1`
and `record_mseed_ids` are held to the record as `pickphase` holds
`trig=`.

**Parameters.** `before=` (0.5 s), `after=` (0.05 s), `snr=` (3),
`nmin=` (8), `frac=` (0.9): placeholders until the Lalor check of
sect. 5 sets them (D3). `up=` has no default and must be given (D4):
`up=1` reads a positive sample as upward ground motion, `up=-1` as
downward.

**Which sign is up.** Recording systems differ in the sign they give
an upward motion, and a wrong `up=` turns every blast into one that is
not, with $f$ near 0, so the tool asks rather than assumes. There are
three ways to tell, and the manual of `firstmotion` carries them under
this same title:

- The record's metadata. For FDSN data, the dip of the vertical
  channel in its StationXML: $-90$ degrees means a positive sample is
  upward (`up=1`), $+90$ downward (`up=-1`). For SAC, the header's
  `cmpinc`: 0 means upward (`up=1`), 180 downward (`up=-1`).
- The recording system's convention. Exploration recorders follow the
  SEG standard, under which an upward motion of a geophone is written
  as a negative number (Thigpen et al., 1975), so `up=-1`, unless a
  conversion or a processing step has changed the sign since.
- An event whose first motion is known: a blast, a shot of an active
  survey, or a teleseism from an earthquake of known mechanism. Run
  with `up=1`; if `polout=` gives its first motions downward at most
  of the stations where they should be upward, the sense is `up=-1`.

**Output.** The labels, double, n1 = 6 (the event, numbered as the
rows of `events=` and so as the picks number it, its start on axis 1,
the label: 1 a blast, 0 not a blast, $-1$ unknown, $n_u$, $n_d$, $f$,
nan where no pick has a first motion), n2 = events,
`firstmotion_columns=event,start,label,up,down,frac`, with
`record_epoch1` and `record_mseed_ids` carried on both tables when an
input binds them, so the absolute start of an event is
`record_epoch1` plus its start, and the station of a row of
`polout=` is the id at that index of `record_mseed_ids`, counted
from 0.
`polout=`: double,
n1 = 4 (the event, the station, the first motion: 1, $-1$ or 0 for
none, and the magnitude of the departure from $\mu$ of the sample that
decided it over $\sigma$, 0 for none),
n2 = P picks, `firstmotion_polcolumns=event,station,motion,ratio`. A
station whose first motion is downward on every blast is a reversed
channel or a wrong `up=`, and `polout=` is where it shows.

**Refusals**, in one line each. Each says what was wrong and, where
the user is to choose a value, what each choice means and where the
manual says how to choose (D4). A run with no `up=`, or with one other
than 1 or $-1$, is refused with this line, word for word:

```
firstmotion: up= must be given: up=1 when a positive sample is
upward ground motion, up=-1 when it is downward; "Which sign is up"
in the manual says how to tell from StationXML, SAC, the SEG
standard or an event of known first motion
```

(one line on stderr; it is broken here only to fit the page). Only
the integers 1 and $-1$ are taken; `+1`, `1.0` and any other spelling
get the line too. The others: axis 1 not in seconds; a `picks=` or
`events=` not of its layout, or naming an event or station the record
does not hold, the row named; a table given for the other, known by
its columns key (`stalta`'s events are n1 = 3 as well); an `events=`
start outside the record by more than half a sample; `before=` or
`after=` not positive and finite, or `after=` shorter than one
sample; `snr=` not positive and finite; `nmin=` below 1; `frac=` not
in (0.5, 1]; and the key disagreements `pickphase` refuses. A
`before=` that spans fewer than three samples is not refused: one line
on stderr says that no pick has a noise window, and every event is
unknown.

## 4. Verification on synthetics

- **S1, an explosion.** An isotropic source under a surface array of
  the Lalor count (336 stations on a 16 by 21 grid over 3 km; the
  array's coordinates are not in the repository), its P arrivals all
  upward at an amplitude falling with distance, under white noise of
  a known level: every event a blast once its upward motions clear
  `snr=`, and unknown below that. It runs at `snr=5`. At the
  placeholders (`snr=3`, `after=0.05` at 2 ms), white noise alone gives
  a first motion at about 7 percent of picks, 24 of 336 an event, above
  `nmin=8`, so an event of noise alone on that many stations comes out
  not a blast rather than unknown (built 2026-12-15).
- **S2, a slip.** The far-field P radiation of a double couple (Aki and
  Richards, 2002) at the same stations: mixed first motions, not a
  blast, for every orientation whose nodal planes split the array.
- **S3, a collapse.** All first motions downward: not a blast, $f = 0$.
- **S4, a reversed channel.** S1 with one trace negated: still a blast
  at the default `frac=`, and that station downward in `polout=`.
- **S5, the sense.** S1 with every trace negated and `up=-1`: the same
  labels as S1.
- **S6, the refusal.** A run without `up=` is refused with the line of
  sect. 3, word for word, and so is one with `up=2`.
- **S7, the record as recorded.** Causal arrivals whose first swing is
  downward (a one-sided ground pulse through a 10 Hz geophone of
  damping 0.7) under white noise, 56 traces at each of the strengths
  10, 30, 100, 300 and 1000 (the arrival's largest magnitude over the
  noise rms), through the chain of sect. 3 at the Lalor check's
  parameters (`bandpass flo=20 fhi=100 nlo=4 nhi=4 pad=y`, `stalta`
  and `pickphase` on the band). Read on the record as recorded with
  the band's picks at `after=0.1` and `snr=5`, every pick at every
  strength is downward. Two controls show why: the same picks read on
  the band give most first motions at strengths 10 and 30 upward, the
  wrong sense; and at the placeholder `after=0.05` the read on the
  record as recorded finds no first motion at most picks at strengths
  300 and 1000, whose band picks fall 48 to 80 ms before the onset.
- **S8, an offset.** S1's record at `snr=5` and its noise alone at the
  defaults, each with and without half the noise's level added to
  every sample: the same labels and first motions, the ratios to
  $10^{-9}$, and the first motions of the noise alone upward at about
  half. The control: read from zero, nine in ten or more of them are
  upward.

## 5. Verification on records

- **Lalor Lake.** The hourly records of 1 to 10 March 2013 (n1 =
  1,800,000 samples at 2 ms, n2 = 336 or 335 stations), run through
  `bandpass`, `stalta`, `pickphase` and this tool. There are no
  blasting records (the maintainer, 2026-12-14), so the blasts and the
  events that are not blasts are picked by hand, each pick naming how
  it was made, and on evidence other than the first motions, so that
  the check does not test the tool against itself: the hour (the mine
  fired at least twice a day; Girard and Shragge, 2020b), the place at
  the mine's workings, and the likeness of one blast's record to
  another's. A session proposes the labels from that evidence, and the
  maintainer reviews a sample of each kind and every event where the
  three disagree, before they count (D6). First the sense of every
  recorder, from a hand-picked blast beyond doubt, so that `up=` and
  any reversed channel are known. Then the measures that count:
  the share of the blasts
  labelled blasts, the share of the events that are not blasts
  labelled blasts, and the share left unknown. The defaults of sect. 3
  are set from this check.
- **WA DNR.** The nine events of the SRL data paper's table on the
  150-node array, seven earthquakes and two quarry blasts: every
  earthquake not a blast and both blasts blasts, on the vertical
  components.

The records are not in the repository; the scripts, the hand picks and
the measures are kept with the check, and the figures above are
written into this section when it is run.

## 6. Out of scope, on purpose

- Spectral evidence (Hedlin et al., 1989, 1990; Allmann et al., 2008):
  `method=` is its place in a later version, once the Lalor check shows
  what the first motions miss.
- Statistical models over many parameters (Vallejos and McKinnon,
  2013; Dong et al., 2016): they need a labelled set, which the Lalor
  check would give.
- The hour of the day as evidence (Wiemer and Baer, 2000): it would tie
  a label to one site's schedule; v1 writes the start, from which the
  hour is read.
- S picks and S to P amplitude ratios: #403's step 3 comes first.
- Focal mechanisms beyond the count of up and down: `polout=` holds
  what a mechanism needs, for a later tool.

## 7. Decisions, ruled by the maintainer 2026-12-14

Put to the maintainer one at a time, each with its options and a
recommendation, between about 23:05 and 23:40 MST.

- **D1, the tool.** Ruled: a tool of its own, named `firstmotion`
  (the maintainer's words, "A" and "firstmotion"), rather than an
  output of `pickphase`, since #403's ruling makes the blast a step of
  its own and the first motions serve focal mechanisms too.
- **D2, the evidence of v1.** Ruled: the first motions of P alone
  ("A"): one measure a reader can check station by station, no new
  dependency, and a label that says why. A spectral measure comes in a
  later version only if the Lalor check leaves many events unknown.
- **D3, the defaults.** Ruled: placeholders until the Lalor check sets
  them, before this spec is accepted ("A"). `frac=` where the blasts'
  fraction of upward first motions parts from that of the other
  events, `snr=` where wrong first motions on the blasts become rare,
  `nmin=` where the fraction is steady, and `before=` and `after=` from
  the same runs. Together `snr=`, `after=` and `nmin=` must keep the
  first motions that noise alone gives an event well below `nmin=`
  (S1). The WA DNR events test the values without changing them.
- **D4, the sense.** Ruled: no default ("B"), since a wrong sense gives
  a wrong output; a run without `up=` is refused. And the maintainer:
  "we need clear information so when a user gets a refusal they know
  where to look and what to learn and how". Hence the refusal line of
  sect. 3, word for word, the section "Which sign is up" it points to,
  and check S6.
- **D5, the hour.** Ruled: written as the start only, never used for
  the label ("A").
- **D6, the Lalor check's ground truth, and the records' use.** There
  are no blasting records (the maintainer). Ruled ("A"): a session
  proposes the labels from evidence other than the first motions (the
  hour, the place at the mine's workings, the likeness of records), and
  the maintainer reviews a sample of each kind and every event where
  the three disagree, before they count. The records were provided by
  Saeid Cheraghi and Gilles Bellefleur of the Geological Survey of
  Canada, and any use of them here thanks them. Whether cuts of them
  may go in the repository as test files: which we haven't clarified
  yet; the maintainer is asking, and until then the synthetics of sect.
  4 are the tests.

**Changed 2026-12-15 20:19 MST (issue #403): the record as
recorded.** Ruled by the maintainer at 12:51 MST from the first blast
of the Lalor check (6 March 2013, 07:12:54.87 CST): `firstmotion`
reads the record as recorded, with the picks `pickphase` made on the
band, and the tool's code is unchanged. With `up=-1`, the blast read
on the check's zero-phase band of 20 to 100 Hz gave 218 of 320 first
motions upward (0.68), a label of not a blast; read on the record as
recorded with the same picks, 309 of 319 (0.97), a blast. At 95 of
the stations the band's deciding sample was a lobe ahead of the
arrival. Hence sect. 3's Inputs and its chain, and S7, whose
synthetic shows the flip with a known first motion. S7 also shows
that the band's picks fall before the onset, by a median 14 ms at
strength 10 and 74 ms at 1000 (issue #500), past the placeholder
`after=0.05` at 300 and 1000; `after=0.1` reaches the onset at every
strength from 10 to 1000, so D3 sets `after=` with the rest, at 0.1
s or more.

## 8. Papers

- Aki, K., and P. G. Richards, 2002, Quantitative Seismology, 2nd ed.:
  University Science Books.
- Allmann, B. P., P. M. Shearer, and E. Hauksson, 2008, Spectral
  discrimination between quarry blasts and earthquakes in southern
  California: Bulletin of the Seismological Society of America, 98,
  2073-2079, doi:10.1785/0120070215.
- Dong, L., J. Wesseloo, Y. Potvin, and X. Li, 2016, Discriminant
  models of blasts and seismic events in mine seismology: International
  Journal of Rock Mechanics and Mining Sciences, 86, 282-291,
  doi:10.1016/j.ijrmms.2016.04.021.
- Gibowicz, S. J., and A. Kijko, 1994, An Introduction to Mining
  Seismology: Academic Press.
- Girard, A. J., and J. Shragge, 2020a, Direct migration of ambient
  seismic data: Geophysical Prospecting, 68, 270-292,
  doi:10.1111/1365-2478.12792.
- Girard, A. J., and J. Shragge, 2020b, Automated processing strategies
  for ambient seismic data: Geophysical Prospecting, 68, 293-312,
  doi:10.1111/1365-2478.12794.
- Hasegawa, H. S., R. J. Wetmiller, and D. J. Gendzwill, 1989, Induced
  seismicity in mines in Canada: an overview: Pure and Applied
  Geophysics, 129, 423-453, doi:10.1007/BF00874518.
- Hedlin, M. A. H., J. B. Minster, and J. A. Orcutt, 1989, The
  time-frequency characteristics of quarry blasts and calibration
  explosions recorded in Kazakhstan, USSR: Geophysical Journal
  International, 99, 109-122, doi:10.1111/j.1365-246X.1989.tb02019.x.
- Hedlin, M. A. H., J. B. Minster, and J. A. Orcutt, 1990, An automatic
  means to discriminate between earthquakes and quarry blasts: Bulletin
  of the Seismological Society of America, 80, 2143-2160,
  doi:10.1785/BSSA08006B2143.
- Malovichko, D., 2012, Discrimination of blasts in mine seismology:
  Proceedings of the Sixth International Seminar on Deep and High
  Stress Mining, Australian Centre for Geomechanics, 161-172,
  doi:10.36487/ACG_rep/1201_11_Malovichko.
- Stein, S., and M. Wysession, 2003, An Introduction to Seismology,
  Earthquakes, and Earth Structure: Blackwell.
- Thigpen, B. B., A. E. Dalby, and R. Landrum, 1975, Special report of
  the Subcommittee on Polarity Standards: Geophysics, 40, 694-699,
  doi:10.1190/1.1440562.
- Vallejos, J. A., and S. D. McKinnon, 2013, Logistic regression and
  neural network classification of seismic records: International
  Journal of Rock Mechanics and Mining Sciences, 62, 86-95,
  doi:10.1016/j.ijrmms.2013.04.005.
- Wiemer, S., and M. Baer, 2000, Mapping and removing quarry blast
  events from seismicity catalogs: Bulletin of the Seismological
  Society of America, 90, 525-530, doi:10.1785/0119990104.
