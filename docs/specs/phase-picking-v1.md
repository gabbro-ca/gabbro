# The classic phase picker, detection and P picks: spec, v1

Updated 2026-12-19 08:33 MST

Status: accepted 2026-12-13 about 22:15 MST, D1 to D7 ruled as built
(sect. 7); proposed earlier that day, issue #403. The maintainer ruled
on 2026-12-13 that steps 1 and 2 of the issue's plan are built now:
detection by a recursive STA/LTA trigger with a coincidence count
across stations, and P picks by the AIC of the trace inside each
event. S picks, the kurtosis method, the rule for the uncertainty and
the association (steps 3 to 5) are later steps. Every choice this
spec makes that the issue does not is listed in sect. 7, each ruled
by the maintainer as built.

**Changed 2026-12-17 12:03 MST (issue #508): sect. 1 names an example.**
`examples/blast_labels` runs the chain of sect. 1, with `firstmotion`
after `pickphase`, from a SEG-Y field file to a place for each event.
Nothing in the spec's rules changed.

**Changed 2026-12-17 01:35 MST (issue #403): the check that
`pickphase`'s tables carry the record's `mseed_ids` is A9.** It was A8
on the branch of #499, and issue #500's chain took A8 on main first.
No check and no behaviour changed.

**Changed 2026-12-16 15:15 MST (issue #500, ruled by the maintainer
2026-12-16): `pickphase` picks the record high-passed a decade below
the band, not the band.** `bandpass` is zero-phase, so it spreads an
arrival's energy ahead of its onset, and the AIC on the band found the
start of that spread: on the issue's causal arrivals, a median 14 ms
early at 10 times the noise and 74 ms at 1000, the stronger the
earlier, so the stations nearest a source were picked earliest and no
origin shift takes it up. On the record as recorded the picks are on
the onset on white noise, but noise below the band draws the AIC away:
with noise below 1 Hz ten times the white, the weakest arrivals were
picked a median 30 to 42 samples early. A zero-phase high-pass a
decade below the band's low corner keeps the onset and removes that
noise (sect. 1). `stalta` still runs on the band. A8 (sect. 6) holds
the chain and both controls; every other check of sect. 6 picks a
record with no filter and is as it was. The Kilauea paragraph of
sect. 6 was measured with the chain before this change and has not
been measured again.

**Changed 2026-12-15 22:34 MST (issue #509, ruled by the maintainer
2026-12-15 about 22:30 MST): `coin=` above chance, by `sigmas=`.** In a
busy record the triggers of noise alone reach `coin=` within `win=` by
chance: in the working hours at the Lalor Lake mine (#499's check)
`coin=40` of 336 stations was near chance, and the check ran `stalta`
twice an hour, raising `coin=` by a rule of its own read from the
first run's summary line. `sigmas=` does it in one run (sect. 3 item
3), writes the `coin=` it used on both tables as `stalta_coin=`, and
says it in a line; without `sigmas=` nothing changes. T12 holds it.

**Changed 2026-12-15 10:28 MST (issues #489 and #403): the table of
sect. 6 lists T11, A7 and A9.** The reference suite has held them
since the changes they came with, T11 and A7 with issue #489 and A9
with the change of 2026-12-15 01:16 MST below, and the table did not
list them. No check and no behaviour changed.

**Changed 2026-12-15 01:16 MST (issue #403): `pickphase`'s tables
carry the record's `mseed_ids`.** A record that names its channels in
`mseed_ids`, as `gbconvert from=mseed` writes it, gave `stalta`'s
tables the key `record_mseed_ids` and `pickphase`'s picks and
`eventsout=` only `record_epoch1`, so `firstmotion`, which holds both
to its record (`blast-labels-v1.md` sect. 3), said on every such run
that the station order of `picks=` was not checked. The picks and
`eventsout=` now carry the record's `mseed_ids` as `record_mseed_ids`,
as they are, as `stalta`'s tables do (sect. 2, "The record and its
trigger table"): on such a record the chain `stalta`, `pickphase`,
`firstmotion` prints no line that something is not checked, and
`firstmotion` refuses either table made on another station order. A
record without `mseed_ids` gives the tables as before, to the byte:
of 409 runs of `pickphase`, the reference suite's and a grid of the
keys a record and its `trig=` can carry, under the build before the
change and after it, the 77 that wrote tables from a record with
`mseed_ids` differ in that one header line alone, and the other 332
are identical, headers included, the 27 on a record without
`mseed_ids` among them. A9 holds the key.

**Changed 2026-12-14 21:50 MST (issue #74): the Kilauea paragraph
of sect. 6 names the nodes' FDSN deposits by their DOIs.**

**Changed 2026-12-14 15:41 MST (issue #489): the Kilauea paragraph
of sect. 6 measured again.** With the rules of 2026-12-14 15:32 MST,
three of the five windows declare a later event, the S wave, where
two did; the first events and their picks are unchanged. The
paragraph said the count was not measured again after the rule of
2026-12-13 23:38 MST: on main at `d6221a49` it was still two.

**Changed 2026-12-14 15:40 MST (issue #489, decided on the maintainer's
rules): the record is held to seconds, and `trig=` to its record.**
Neither tool looked at `unit1`, though `unc=` and `hypoloc`'s times
are seconds, and `pickphase` took a trigger table of any record. Both
now refuse an axis 1 whose `unit1` is not `"s"`, naming it (a record
without `unit1` is read as seconds, as before); `stalta` carries the
record's `mseed_ids` as `record_mseed_ids`; and `pickphase` refuses a
`trig=` whose `record_epoch1` or `record_mseed_ids` disagrees with
the record's `epoch1` or `mseed_ids`, naming the values (sect. 2,
"The record and its trigger table"). A record without these keys
gives what it gave, and so does every check of sect. 6 as it was; A7
holds the refusals.

**Changed 2026-12-14 15:32 MST (issue #403, ruled by the maintainer
2026-12-14): a long trigger hides no later event.** A trigger stayed on
until its ratio fell below `off=`, so a second event that arrived while
it was on, in the coda of a large first one under a long `lta=`, began
no trigger of its own, and the triggers that did begin before the
event's window ended belonged to no other event: the second was lost.
Two rules now find it. Inside a trigger whose ratio has fallen below
`on=`, a sample where the short average reaches `on=` times its own
value `sta=` before ends the trigger on the sample before and begins a
new one (sect. 3 item 2): inside a long trigger the long average no
longer stands for the background, so the onset is measured against the
trigger's own recent energy, by the factor a trigger needs over the
background. A coda that decays, or a burst that grows by less than
`on=` within `sta=`, never splits. And the sweep goes on from the first
trigger after the first one plus `win=`, whether or not the window
has ended; an event that begins inside the window of the one before
ends that window on the sample before it (sect. 3 item 3). The first
event of each window keeps its start, its stations, its triggers'
begins and so its picks; only its end, and the ends of its triggers,
can move. Of the 98 runs of the checks of sect. 6 as they were, the
outputs of all 98 are identical to the byte, and stderr differs in two
run times only. T10
holds the rules; the Kilauea paragraph of sect. 6 is measured again.

**Changed 2026-12-13 23:45 MST (issue #403, decided on the maintainer's
rules 2026-12-13): an `lta=` that rounds to the record, and "1
station".** An `lta=` shorter than the record that rounds to its
length in samples left no sample where a trigger could begin, and the
run ended in "the ratio reached on= on no trace"; it is now refused in
a sentence about `lta=` (sect. 2). And a count of one reads "1
station" in the two lines that count stations. Only those lines
change: of the 89 runs of the checks of sect. 6 as they were, 31 differ
in their stderr alone (T1's summary, T6's thirty refusals), and every
output is identical to the byte. T9 holds both.

**Changed 2026-12-13 23:42 MST (issue #403, decided on the maintainer's
rules 2026-12-13): the tables carry the record's `epoch1`.** A record
a day long, as `gbconvert from=mseed` writes it, has `o1` 0 and its
first sample's UTC time in `epoch1`; the tables kept only times on
axis 1, so an absolute time needed the record again. `stalta`'s events
and `trigout=`, and `pickphase`'s picks and `eventsout=`, now carry
its value as `record_epoch1` (sect. 2), and the picks' times stay
relative to their event's start. A record without `epoch1` gives the
tables as before, to the byte: the 89 runs of the checks of sect. 6 as
they were are identical, headers included. T8 and A6 hold the key.

**Changed 2026-12-13 23:38 MST (issue #403, decided on the
maintainer's rules 2026-12-13): an event ends where fewer than `coin=`
of its stations remain triggered.** Its window ran to the latest end
of its triggers, and every trigger that began before that end belonged
to no other event, so one station's long trigger (a noise burst, a
coda) hid a later event at the others. The window now ends at the
`coin=`-th latest end of its triggers, and not before the last of them
begins; a trigger that outlasts it is cut there in `trigout=` (sect. 3
item 3). T7 (sect. 6) holds the review's case: the event the burst hid
is declared. The ends of the windows and of the triggers move, and
nothing else: of the 89 runs of the checks of sect. 6 as they were,
the 12 of `pickphase`, `hypoloc` and `ttfield` (E1's picks,
`eventsout=` and locations among them) and 37 of the 77 of `stalta`
are identical to the byte, and the other 40 differ only in the end
column of the events and of the triggers. The measurement on real
records (sect. 6) was made before this rule: the first event of each
window and its picks do not depend on where the window ends, and the
count of later events was not measured again.

**Changed 2026-12-13 23:03 MST (issue #403): a gap, and `win=` in whole
samples.** A record of zeros followed by plain noise declared an event
of every station: through a run of zeros both averages decay to
nothing, so the ratio jumped where the data began again. A run of
`sta=` or more of exact zeros, as a gap filled with zeros is, is now a
gap: at the first sample after it both averages start again as at the
start of a trace, and no trigger begins within `lta=` after it (sect.
3 items 1 and 2). And whether a trigger exactly `win=` after the first
joined the coincidence hung on the rounding of their times
($2.3 + 0.3 < 2.6$ in double): the window is now counted in whole samples
(sect. 3 item 3). Where neither arises the outputs are as they were to
the byte: the events, triggers, ratio, picks and `eventsout=` of E1,
of A2's records at the three ratios and at SNR 5 under twenty seeds,
and of T3 with both windows, 26 runs, are identical before and after
the change. T5 and T6 (sect. 6) hold the two rules.

## 1. Two tools, and where they are

`gbhypoloc` and `gbddreloc` (`earthquake-location-v1.md`) read a
`picks.rsf` that until now had to be made outside gabbro. This spec
makes the first two steps of the chain that writes one:

- `stalta` (C): the events of a continuous record, each the window in
  which the triggers of enough stations begin together, and the
  trigger of each station in it.
- `pickphase` (C): the P onset of each of those triggers by the AIC of
  the trace around it, written as the picks `hypoloc` reads.

Both are in the core, CPU only, beside `hypoloc`, and both are C: the
recursive averages are a loop over every sample of a record that may
be days long on hundreds of stations, which numpy cannot vectorise
and the seam (ADR 0046) is not for. The machine-learning picker is a
separate, later plan (gabbro-ca/gabbro-passive#19).

A chain from a continuous record to locations:

```
gbbandpass flo=2 fhi=15 < rec.rsf > band.rsf
gbbandpass flo=0.2 < rec.rsf > hp.rsf
gbstalta sta=0.5 lta=10 on=4 off=1.5 coin=6 win=3 trigout=trig.rsf \
    band.rsf events.rsf
gbpickphase trig=trig.rsf eventsout=ev.rsf hp.rsf picks.rsf
gbhypoloc ttp=ttp.rsf ground=vel.rsf hypo=start.rsf picks.rsf hypo.rsf
```

`stalta` finds the events on the band, where the arrivals stand out of
the noise; `pickphase` picks the record high-passed a decade below the
band's low corner, with those triggers (issue #500). Not the band:
`bandpass` is zero-phase, and it spreads each arrival ahead of its
onset, so the AIC there picks early, by more the stronger the arrival.
Not the record as recorded either, where noise below the band, the
microseisms of a broadband record, draws the AIC away from a weak
onset. The high-pass is zero-phase too, but a decade below the band it
spreads nothing the AIC sees (A8, sect. 6): its corner is chosen below
the band and above the noise. Noise that reaches up to the corner
still spoils weak arrivals, and a corner nearer the band spreads strong
ones ahead (6 ms at 5 Hz under a 20 to 100 Hz band, on the issue's
records).

`examples/blast_labels` runs this chain on a synthetic record, from a
SEG-Y field file to a place for each event, with `firstmotion`
(`blast-labels-v1.md`) labelling each a blast or not after
`pickphase`.

`start.rsf`, one start for each event written, is the association's
to make (step 5); until it is built, a start at the station picked
first is what sect. 6 E1 uses.

## 2. Interface

**The record.** Float or double, time on axis 1 with a positive
spacing, one trace per station on axis 2, in the order of the
stations of `ttfield stations=`, so that a trace's index is the
station index of the picks (column 2, the index on axis 4 of the
fields). An axis beyond 2 with more than one index is refused by both
tools, the axis named. Times are in seconds on axis 1:
$t_i = o_1 + i\thinspace d_1$. A record whose `unit1` names another
unit is refused by both tools, the unit named, since `unc=`, `hypoloc`'s
times and the papers' parameters are seconds; a record without `unit1`
is read as seconds.

**`stalta`**: `sta=` (0.5), `lta=` (10), `on=` (4), `off=` (1.5),
`coin=` (4), `win=` (2), `sigmas=` (off), `none=` (`refuse`),
`trigout=`, `ratioout=`.
Output: the events,
double, n1 = 3 (the start of the window, its end, the stations in
it), n2 = events, the header key `stalta_columns=start,end,stations`.
`trigout=`: double, n1 = 4 (event, station, the time the trigger
began, the time it ended or the end of the event's window, whichever
is earlier), n2 = triggers, by event and then by the time each began,
`stalta_columns=event,station,on,off`. With `sigmas=`, both tables
carry the `coin=` used as `stalta_coin=`. `ratioout=`:
the ratio of the averages, the shape and the type of the record.

`stalta` refuses, in one line each: axis 1 not in seconds; `sta=`,
`lta=`, `on=`, `off=` or `win=` not finite; an `off=` that is not
positive or is above `on=`; a negative `win=`; a `coin=` below 1 or
above the traces; a `sigmas=` not positive and finite, or one that
raises `coin=` above the traces; a `sta=` shorter than one sample; a `lta=` not
longer than `sta=`, or not shorter than the record, or that rounds to
its length in samples (no trigger could begin); a sample that is nan
or inf, named with its trace and time; and a record with no event,
saying how many stations began a trigger within `win=` at most (or
that no trace reached `on=`). `ratioout=` is written in full before
that last refusal. With `none=empty` a record with no event, and a
`sigmas=` that raises `coin=` above the traces, is no error: the same
line ends by saying so, the events and `trigout=` are written with no
rows (n2 = 0), and the run exits 0 (D4).

**`pickphase`**: `trig=` (must be given), `method=` (`aic`, the only
one), `before=` (1), `after=` (0.5), `unc=` (0.05 s), `none=`
(`refuse`), `eventsout=`.
Output: the picks, n1 = 5 (event, station, phase 0, the time in
seconds after the event's start, `unc=`), n2 = picks, by event, float
for a float record and double for a double one,
`pickphase_columns=event,station,phase,time,unc`. `eventsout=`:
double, n1 = 3 (the event's index in `stalta`'s tables, its start on
axis 1, its picks), n2 = events written.

`pickphase` refuses, in one line each: axis 1 not in seconds; no
`trig=`; a `trig=` whose `record_epoch1` or `record_mseed_ids`
disagrees with the record (below); a `trig=` that is not n1 = 4,
holds a nan or an inf, or names an event that is not a whole number
of 0 or more, or a station that is not a trace of the record, the row
named; a `before=` or `after=` that spans fewer than
three samples; a `unc=` that is not positive and finite; a sample
that is nan or inf inside a window it searches; and a run that writes
no event. With `none=empty` a run that writes no event is no error:
the same line ends by saying so, the picks and `eventsout=` are
written with no rows (n2 = 0), and the run exits 0 (D4). A `trig=` of
no rows, as `stalta none=empty` writes it, is a run with no event.

**Absolute times.** A record that binds `epoch1`, the UTC time of the
zero of axis 1 (`rsf-v1.md`, `epoch<i>`; `gbconvert from=mseed` writes
it with `o1` 0), gives tables that carry its value as `record_epoch1`:
`stalta`'s events and `trigout=`, `pickphase`'s picks and
`eventsout=`. The key is bound to no axis, since axis 1 of a table is
its columns, where a reader would ignore an `epoch1` with a warning.
The absolute time of a time $t$ of `stalta`'s tables or of a start of
`eventsout=` is `record_epoch1` $+\thinspace t$, and of a pick `record_epoch1`
$+$ its event's start $+$ its time. A record without `epoch1` gives
tables without the key.

**The record and its trigger table.** A record that names its
channels in `mseed_ids` (`gbconvert from=mseed`, in the order of axis
2) gives tables that carry them as `record_mseed_ids`, as they are:
`stalta`'s events and `trigout=`, and `pickphase`'s picks and
`eventsout=` (issue #403), which `firstmotion` holds to its record
(`blast-labels-v1.md` sect. 3). A record without `mseed_ids` gives
tables without the key. `pickphase` holds `trig=` to the record it is
given where both say (issue #489): a `record_epoch1` that names
another instant than the record's `epoch1` (compared as instants, so
`.12` and `.120` are one) is refused, both values named, since a
trigger table of another record gives wrong picks; and a
`record_mseed_ids` that differs from the record's `mseed_ids` is
refused, naming the first trace where they differ and its two ids,
since its picks would go to the wrong stations. Where only one of the
two carries a key, one line on stderr says that it is not checked.
Nothing ties the order of axis 2 to `ttfield stations=`, which names
no station.

## 3. Detection, pinned (`stalta`)

1. **The averages.** On each trace the characteristic function is the
   square of the samples, $e_i = x_i^2$. With $n_s$ = `sta=` and $n_l$
   = `lta=` in samples (rounded), the short and the long average are
   recursive (Allen 1978; Withers et al. 1998):
   $$S_i = S_{i-1} + \frac{e_i - S_{i-1}}{n_s}, \qquad L_i = L_{i-1} + \frac{e_i - L_{i-1}}{n_l},$$
   both starting from the mean square of the first $m = \min(n_l, n_1)$
   samples, $S_{-1} = L_{-1} = \frac{1}{m}\sum_{i<m} e_i$, in
   double, and again after a gap (item 2). The ratio is
   $r_i = S_i / L_i$, and 0 where $L_i = 0$ (a trace of zeros triggers
   nothing).
2. **The triggers.** A trigger begins at the first sample $i \ge n_l$
   where $r_i \ge$ `on=` and ends at the first later sample where
   $r_i <$ `off=`; one still on at the last sample ends there. No
   trigger begins in the first $n_l$ samples, while the long average
   settles. Once the ratio of a trigger has fallen below `on=`, a
   sample $i$ where $S_i \ge$ `on=` $\cdot\thinspace S_{i - n_s}$, with
   $i - n_s$ at or after the trigger's first sample, ends the trigger
   on sample $i - 1$ and begins a new one at $i$, which may split
   again by the same rule: a later event inside a long trigger begins
   a trigger of its own. The long average lags far behind a long
   trigger, so the short one is compared with itself $n_s$ samples
   before, by the factor `on=` that a trigger needs over the
   background; a coda that decays, or a burst that grows by less than
   `on=` within `sta=`, never splits. A gap is a run of $n_s$ samples
   or more that are exactly zero, as a gap filled with zeros is: at
   the first sample $g$ after it, both averages start again from the
   mean square of the $\min(n_l, n_1 - g)$ samples from $g$, a trigger
   still on ends on the gap's last sample, and no trigger begins
   before $g + n_l$. A run of fewer zeros changes nothing. The times
   written are $t_i$, snapped to 15 significant digits (`gb_snap`).
3. **The coincidences.** The triggers of every trace are sorted by the
   time each began (then by trace). From the first, the stations whose
   triggers begin within `win=` of it are counted, each station once:
   in whole samples, a trigger $k$ samples after the first is within
   it when $k \le \lfloor w/d_1 + 10^{-6} \rfloor$, $w$ = `win=`, so
   that a trigger exactly `win=` after the first is within it whatever
   the rounding of their times. The end of a window is compared in
   samples too.
   With `coin=` or more, an event is declared: each such station enters
   it with its first trigger in that span; the window runs from the
   first trigger to where fewer than `coin=` of its stations remain
   triggered, the `coin=`-th latest end of their triggers, and not
   before the last of them begins. A trigger that outlasts the window
   is cut at its end, so that one long trigger, a noise burst or a coda
   at one station, does not hide a later event at the others. The sweep
   then goes on from the first trigger that begins after the first
   trigger plus `win=`: a trigger that begins within it belongs to no
   other event. A later event may begin before the window of the one
   before has ended; that window then ends on the sample before the
   later event's first trigger, and its triggers that outlast it are
   cut there (ruled 2026-12-14: a long trigger must not hide a later
   event). With fewer, the sweep goes on from the next trigger. Events
   do not overlap.
   With `sigmas=` $s$, `coin=` is first raised above what chance gives:
   of the $N$ triggers of every trace, begun in the $n_1 - n_l$ samples
   after the first `lta=` of each, chance puts
   $m = N w / ((n_1 - n_l) d_1)$ trigger starts within `win=`, and
   `coin=` becomes $\max(c, \lceil m + s\sqrt{m} - 10^{-9}\rceil)$, $c$
   the `coin=` given: the count of trigger starts within `win=` taken
   as a Poisson count, $s$ of its standard deviations above its mean.
   A station that triggers twice within `win=` counts once in a
   coincidence and twice in $N$, so the rule errs high.
4. **What it holds.** One trace of the record, as double, and its
   ratio; the triggers of every trace until the end.

## 4. P picks, pinned (`pickphase`)

1. **The window.** For a trigger that began at $t_\mathrm{on}$ on
   station $s$, with $j = \mathrm{round}((t_\mathrm{on} - o_1)/d_1)$,
   $n_b$ = `before=` and $n_a$ = `after=` in samples (rounded), the
   samples $j - n_b$ to $j + n_a$ of trace $s$, clipped to the trace.
   A window of fewer than seven samples is no pick.
2. **The AIC** (Maeda 1985; Sleeman and van Eck 1999). For a window
   $x_0, \ldots, x_{n-1}$ and each split $k$, $2 \le k \le n - 2$,
   $$\mathrm{AIC}(k) = k \ln \mathrm{var}(x_0, \ldots, x_{k-1}) + (n - k - 1) \ln \mathrm{var}(x_k, \ldots, x_{n-1}),$$
   the variances the population's (divided by the count), by Welford's
   recurrence forward and backward, each floored at $10^{-12}$ times the
   variance of the window. A window with no variance is no pick. The
   onset is $x_k$, the first sample of the second part, at the least
   $\mathrm{AIC}(k)$, the earliest of equal values. A least value at
   $k = 2$ or $k = n - 2$, the edges, is no pick: the onset lies outside
   the window, or there is none.
3. **The uncertainty.** Column 5 is `unc=` for every pick, until step 4
   of the plan fixes a rule (sect. 5).
4. **The events written.** An event's start is the earliest time any
   of its triggers began, column 1 of `stalta`'s events. An event with
   four picks or more at three stations or more is written, the rule
   `hypoloc` holds every event to (its D8); the others are left out and
   counted on stderr. The events written are numbered from 0 in the
   order of their index in `trig=`, and `eventsout=` gives that index.
   Column 4 is the pick's time less the start, snapped as in sect. 3
   item 2. `hypoloc`'s origin shift $\tau$ is then the origin time less
   the start, and the origin on axis 1 of the record is start
   $+ \tau$.
5. **What it holds.** The trigger table, and one trace of the record
   as double.

## 5. Out of scope, on purpose

- S picks (plan step 3): on the horizontals after `rotate`, searched
  after the P pick.
- The kurtosis method (plan step 2, second method): `method=` is its
  place; only `aic` is a choice today.
- A rule for the uncertainty (plan step 4), from the width of the AIC
  minimum or from the signal to noise ratio around the pick.
- The association (plan step 5): grouping picks into events across
  arrivals and writing a start `hypo=`. Until it is built, an S wave
  that arrives after the first trigger plus `win=`, either after the
  trigger of its P has ended or as a rise by `on=` within `sta=`
  inside it (sect. 3 item 2), declares an event of its own (sect. 6
  T3); a `win=` longer than the S less P time of the array keeps it in
  its event.
- Allen's (1978) characteristic function with its derivative term,
  $x_i^2 + C (x_i - x_{i-1})^2$: the square alone is built.
- Labelling a quarry blast as such (the issue's decision on blasts).

## 6. Verification

The reference suite (`tests/tools/test_reference.py`, `--only stalta
pickphase`) holds both tools to these, on synthetic records: unit
gaussian noise on every trace and, from each onset $t_0$, a decaying
sine $A \sin(2\pi f u)\thinspace e^{-u/\tau_d}$ with $u = t - t_0 \ge 0$, zero
before it. The signal to noise ratio is $A$ over the noise's deviation.

| id | holds | to |
|---|---|---|
| T1 | `ratioout=` against a plain float64 loop of sect. 3 item 1 | $10^{-6}$ |
| T2 | six stations, onsets over 0.66 s, SNR 20, 8 and 5 ($f$ = 8 Hz, $\tau_d$ = 0.6 s, `sta=0.2 lta=4 win=1`): one event of six, each trigger at or after its onset | within 0.05, 0.1 and 0.4 s |
| T3 | two events with a second arrival 1.5 s after the first on every station: two events with `win=2`, four with `win=1` (sect. 5); times on an axis from $o_1$ = 90 s | the counts |
| T4 | `coin=` over the traces, three stations of `coin=4`, a nan, `off=` above `on=` | one line each |
| T5 | a gap of zeros at the start and inside a record of noise: no event, and the ratio against the plain loop with the restart; onsets 10 s after a gap found; ten zeros, fewer than `sta=`, no gap | no event; $10^{-6}$; within 0.05 s |
| T6 | two triggers $k$ = 1, 2, 3 samples apart at ten first samples, $d_1$ = 0.1 s: one event with `win=` $k d_1$, none with one sample more | all 60 runs |
| T7 | the review's case: four stations with events at 20 and 23 s, a fifth with a noise burst from 20.3 s that outlasts the first: two events, of five stations and of four; the first window ends at the fourth latest end of its triggers (each trace alone with `coin=1` gives them uncut), and the burst's trigger is cut there | exact |
| T8 | a record with `epoch1`: the events and `trigout=` carry it as `record_epoch1`, the rows those of T7; a record without it, no key | exact |
| T9 | an `lta=` that rounds to the record length; one station that began a trigger, and `coin=1` | one line each |
| T10 | six stations, an event at 30 s whose coda ($\tau_d$ = 6 s) keeps every trigger on past 34 s under `lta=20`, and a second event at 34 s: two events of six, each trigger of the second 0 to 0.2 s after its onset, and pickphase's picks of it within 4 samples; the first event's start, stations, triggers and picks those of the record without the second, its window ending on the sample before the second's start; the coda alone, one trigger a station | exact; 0.2 s; 4 samples |
| T11 | one trace and one trigger: the summary line reads "1 trace" and "1 trigger", and so does its count of the triggers in the events; two traces read "2 traces" | exact |
| T12 | forty stations of unit noise with bursts of their own at random times, about ten trigger starts a second in all, and one event on every station at 60 s (`sta=0.2 lta=5 win=1`): at `coin=6` the chance coincidences are events and no table carries `stalta_coin=`; with `sigmas=5`, `stalta_coin=` on both tables is $\lceil m + 5\sqrt{m}\rceil$ of the run's own trigger count, the line says it, and the event at 60 s is the only one; a larger `coin=` is kept; `sigmas=` of 0, $-1$, nan, inf, and one that raises `coin=` past the traces, refused | exact; one line each |
| T13 | each way to no event (no trace reaches `on=`, three stations of `coin=4`, a `sigmas=` that raises `coin=` past the traces) with `none=empty`: exit 0, the line of the refusal ending in what is written, the events and `trigout=` double with no rows; without it, refused in that line and no table | exact |
| A1 | each pick is the least of the AIC of its window with each variance taken directly in numpy | $10^{-9}$ of the least value |
| A2 | eight stations, SNR 20, 8 and 5: picks against the onsets | within 2, 4 and 10 samples; 8, 8 and 6 picked at least |
| A3 | an event of three triggers is left out, the others numbered from 0, `eventsout=` names them | exact |
| A4 | a double record gives double picks, the float run's | $10^{-6}$ s |
| A5 | a station beyond the traces, a table not n1 = 4, a `before=` under three samples | one line each |
| A6 | a record with `epoch1`: the picks and `eventsout=` carry it as `record_epoch1`, and each pick's absolute time, `record_epoch1` plus its event's start plus its time, is its onset's; a record without it, no key | within 2 samples |
| A7 | the record and `trig=` against each other: axis 1 not in seconds refused by both tools, the unit named; `stalta` carries the record's `mseed_ids` into both tables as `record_mseed_ids`; `pickphase` takes a `trig=` of the record itself and says nothing more, refuses one whose `record_epoch1` is another instant than the record's `epoch1` or whose station order differs, the values named, takes one instant written with other digits (`.120` and `.12`), and says on stderr when only one of the two carries a key | one line each |
| A8 | the chain of sect. 1 (issue #500): a causal arrival as a geophone records it (a one-sided ground pulse through a 10 Hz geophone), eight traces at each strength of 10, 30, 100, 300 and 1000 times the noise, $d_1$ = 2 ms, on white noise and with noise below 1 Hz ten times the white added; `stalta` on `bandpass flo=20 fhi=100`, `pickphase before=0.3 after=0.15` on `bandpass flo=2`: each strength's median pick, and every pick from 30 on; the controls, the band's picks of the strongest and the weakest picks on the record as recorded under the low noise | within 2 samples, six of eight picked at least; 10 samples early or more; more than 2 samples away |
| A9 | the picks and `eventsout=` carry the record's `mseed_ids` as `record_mseed_ids`, as they are, and a record without it gives neither the key; the chain `stalta`, `pickphase`, `firstmotion` on a record with `mseed_ids` prints each tool's summary alone, no "not checked" line; `firstmotion` refuses either of `pickphase`'s tables made on another station order, with its line | exact; one line each |
| A10 | `stalta`'s `trig=` of no rows, and one event of three picks, with `none=empty`: exit 0, the line of the refusal ending in what is written, the picks float as the record and `eventsout=` double, with no rows; without it, refused in that line and nothing written; `firstmotion` and `hypoloc` refuse the tables of no rows | exact; one line each |
| E1 | the chain end to end (below) | 60 m, 15 ms |

Measured over 20 seeds of A2's records (8 stations, 160 onsets for
each ratio, `win=1.2`): at SNR 20 every trigger began 0.01
to 0.02 s after its onset, and every pick was on the onset (7) or one
sample after it (153); at SNR 8 the triggers began 0.02 to 0.04 s
after, and the picks were 4 samples early (1), 2 early (1), 1 early
(4), on it (13), 1 late (138) and 2 late (3); at SNR 5 the triggers
began 0.03 to 0.33 s after, 154 of 160 onsets were picked, and the
picks ran from 10 samples early to 2 late, 114 of them on the onset
or one sample after it. The sample after the onset is the first that
carries the sine, whose value at the onset is zero, so a pick one
sample late is the first sample of the arrival; `hypoloc`'s origin
shift takes up a delay common to every pick of an event.

A8 as measured (pick less onset, samples, median and range, eight
picked at every strength): the chain on white noise, +1 at every
strength (0 to +1 at 10, +1 to +1 above); with the noise below 1 Hz,
0 (-3 to +1) at 10 and +1 to +1 from 30 on. The onset sample of the
arrival is zero, so +1 is its first sample, as in A2. The band's picks,
-7, -10, -12, -25 and -37 from 10 to 1000; the record as recorded under
the low noise, -30 (-64 to +7) at 10, -42 (-68 to +1) at 30, and +1
from 100 on. On the issue's 336 traces (56 at each strength, the same
band and parameters) the chain gave +1 sample at every strength from
10 to 1000 on white noise, and kept that median with noise below 1 Hz
ten and thirty times the white; with noise reaching up to 5 Hz, at ten
times the white, its weakest picks fell a median 32 samples early.

**E1, end to end.** The eight surface stations and the 3000 m/s cube
of `hypoloc`'s own tests (41 nodes of 50 m on each axis), three events
at (1000, 1000, 600), (700, 1300, 900) and (1300, 800, 400) m with
origins at 10, 25 and 40 s, each station's record the noise and the
onsets of the straight rays at 250 samples a second, SNR 20 ($f$ = 15
Hz, $\tau_d$ = 0.1 s). `stalta sta=0.05 lta=2 win=1`, `pickphase
before=0.3 after=0.15`, a start at the station picked first at 500 m
depth, and `hypoloc` in `ttfield`'s fields. Every station is picked
within 5.2 ms (1.3 samples). The events are located 10.9, 45.9 and
8.6 m from where they were made, the origins (start plus origin
shift) 5.1, 12.0 and 2.7 ms late; the exact arrival times through the
same fields and starts put them 9.7, 4.8 and 5.8 m away and 2.3 ms
early to 0.0 ms, the error of the fields themselves. The deepest
event, 900 m under a 2 km array of surface stations only, trades its
depth against its origin time and moves most.

**Real records, measured locally.** Five events of the 2023 Kilauea
Seismic Imaging Experiment (catalogue events 1632, 2318, 2328, 2484
and 2743 of Roecker, Denlinger and O'Connell, 2026, doi
10.5066/P1WQ3UHP), on the vertical of the nodes at 250 samples a
second that cover each event's window (40 to 57 nodes an event, 236
in all; the nodes' records are FDSN networks 6F, doi
10.7914/gqdb-hs97, and 8M, doi 10.7914/fnv9-9r38, which DataCite
lists as available from 2028-01-21), `bandpass flo=4 fhi=20`,
`stalta sta=0.1 lta=1 on=3 off=1.5 coin=10 win=3`, `pickphase
before=0.3 after=0.2`: 233 of the 236 nodes were picked in the first
event declared, the picks less the catalogue's P a median of
$-0.008$ s with a median absolute deviation of 0.008 s; 72 percent
within 0.05 s, 79 percent within 0.1 s, and 73
percent within the catalogue's own uncertainty of each pick (a median
of 0.02 to 0.09 s by event). Measured again 2026-12-14 with the rules
of that day (sect. 3 items 2 and 3, issue #489): three of the five
windows declared a second event later in them, at 4.05, 4.14 and
4.20 s into windows of 7.2 to 7.3 s, of 13, 10 and 23 nodes, each
inside the catalogue's S times of its window's nodes (3.7 to 5.5 s):
the S wave of sect. 5, which now begins a trigger of its own inside
the trigger of its P as well as after it. Under the rules before,
both those of 2026-12-13 23:38 MST and the ones before them, two of
the five did (of 12 and 21 nodes on main at `d6221a49`). The first
event of each window, its 233 picks and every figure above are the
same under all three. The records, the script
and the catalogue are not in the repository; the comparison over the
catalogue, the S picks and the nine WA DNR events of the SRL data
paper are the issue's validation, with steps 3 to 5.

## 7. Decisions, ruled by the maintainer 2026-12-13 about 22:15 MST

- **D1, the tools.** Ruled by the maintainer 2026-12-13, as built. One
  tool for each step, as the issue's first option: `stalta`, the issue's
  own name and the statistic `winselect stat=stalta` already names;
  `pickphase`, not the issue's `aicpick`, since the pickers of the core
  are named for what they pick (`pickdisp`, `pickpanel`, `pickheatmap`)
  and the plan puts a second method behind `method=`. Step 3 would be
  `pickphase phase=s`.
- **D2, double tables of times.** Ruled by the maintainer 2026-12-13, as
  built. `stalta`'s tables and `pickphase eventsout=` are double
  whatever the record: a record a day long at 250 samples a second has
  times to 86400 s, where float's spacing is 7.8 ms, two samples.
- **D3, picks after the event's start.** Ruled by the maintainer
  2026-12-13, as built. Column 4 is the time after the event's first
  trigger, not after an origin time no one knows yet, so that it is
  small enough for float to hold to the sample and `hypoloc`'s origin
  shift is the origin less the start.
- **D4, no event is refused.** Ruled by the maintainer 2026-12-13, as
  built. A record with no event is refused, as `winselect` refuses
  keeping nothing, since an empty table cannot be written; `ratioout=`
  is written first. Amended by the maintainer's ruling of 2026-12-19:
  both writers write a table of no rows (`rsf-v1.md`), and `none=empty`
  on either tool writes its tables so for a run with no event and
  exits 0, its line on stderr saying so, so that a flow over many
  records goes on past a quiet one. The
  refusal stays the default, so a chain to `hypoloc` is unchanged;
  `hypoloc` and `firstmotion` refuse a table of no rows in one line.
- **D5, the events written.** Ruled by the maintainer 2026-12-13, as
  built. `pickphase` writes only the events `hypoloc` locates (four
  picks at three stations), numbered again, with `eventsout=` to map
  them back, so that its output goes to `hypoloc` as it is.
- **D6, a station's first trigger.** Ruled by the maintainer 2026-12-13,
  as built. A station enters an event with its first trigger within
  `win=`, and a later arrival within an event's `win=` or window
  declares no other event (sect. 3 item 3). Amended by the
  maintainer's ruling of 2026-12-14 that a long trigger must not hide
  a later event: a later arrival within `win=` still declares none,
  and one after `win=` can, inside the window too (sect. 3 items 2
  and 3).
- **D7, the uncertainty.** Ruled by the maintainer 2026-12-13, as built.
  It is one value for every pick, `unc=`, until step 4.

## 7a. First breaks of a gather: `fbpick`

*Added 2026-12-18 17:44 MST, issues #520 (step 1) and #403, decided on the
maintainer's rules.* An active gather's first arrival moves out with
offset, so `pickphase`, which picks about one trigger per event, does
not fit it. `fbpick` picks each trace in a window about a guide (the
moveout $t_0 + |x| / v$ or a time per trace), by the AIC of step 2
above with the split from 2 to $n - 3$ and the variances floored at
$10^{-30}$, and then refines against a pilot of the neighbouring
traces of the same side by cross-correlation; its manual
(`docs/tools/fbpick.md`) states each rule, and the reference test holds
it to a numpy statement of the same rules. It is a core tool: picking
first breaks is not only active work (a virtual-source gather has
them too), so it does not wait on where #520's near-surface and
statics tools go. Rounding to a sample is to the nearest, half to
even. A stack of gathers moved to a common moveout, which a weak
arrival needs, is made before it.

## 8. Provenance

Original work from the papers below. No code of ObsPy, SeisBench,
Madagascar or any other picker was read (`CLEANROOM.md`).

## 9. Papers

- Allen, R. V., 1978, Automatic earthquake recognition and timing from
  single traces: Bulletin of the Seismological Society of America, 68,
  1521-1532, doi:10.1785/BSSA0680051521.
- Withers, M., Aster, R., Young, C., Beiriger, J., Harris, M., Moore,
  S., and Trujillo, J., 1998, A comparison of select trigger algorithms
  for automated global seismic phase and event detection: Bulletin of
  the Seismological Society of America, 88, 95-106,
  doi:10.1785/BSSA0880010095.
- Maeda, N., 1985, A method for reading and checking phase times in
  autoprocessing system of seismic wave data: Zisin (Journal of the
  Seismological Society of Japan), 38, 365-379,
  doi:10.4294/zisin1948.38.3_365.
- Sleeman, R., and van Eck, T., 1999, Robust automatic P-phase picking:
  an on-line implementation in the analysis of broadband seismogram
  recordings: Physics of the Earth and Planetary Interiors, 113,
  265-275, doi:10.1016/S0031-9201(99)00007-2.
