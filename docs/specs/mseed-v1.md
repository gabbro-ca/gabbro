# miniSEED data records, read only: spec, v1

Updated 2026-12-14 15:26 MST

**Status: proposed 2026-12-13 (issue #452, route (a) as the maintainer
ruled it on 2026-12-13), not yet accepted.** Written from the published
format descriptions: the FDSN SEED Reference Manual, version 2.4
(chapter 3 for the binary types and BTIME, chapter 8 for the fixed
section of the data header and blockettes 100, 1000 and 1001, and
appendix B for Steim-1 and Steim-2), the FDSN miniSEED 3
specification (the record layout and the data encodings pages), and
the FDSN Source Identifiers specification, all read on 2026-12-13 from
fdsn.org and docs.fdsn.org. No ObsPy, libmseed or other reader's
source was consulted. ObsPy 1.4.2 was run as a black box on the Mac:
it wrote files in every encoding, byte order and record length, which
`gabbro.io.mseed` reads to the same samples and times, and it read
real files (Steim-1 and Steim-2 strong-motion day files of the HV
network, a SmartSolo float32 day file) to the same samples as
`gabbro.io.mseed`. ObsPy is not a dependency and makes no committed
fixture: `tests/io/test_mseed.py` writes its own files from this page.

**Changed 2026-12-14 15:26 MST (issue #452, ruled by the maintainer
2026-12-14): `fill=`.** Until now a gap in a channel was refused by
`gbconvert` in one sentence naming its size and time, and `read`
returned the pieces apart. `gbconvert from=mseed fill=V` (and
`read(path, fill=V)`) joins across a gap instead, its samples set to
V, and lists the gaps in the header (sect. 3, sect. 4). Without
`fill=` nothing is joined or written that was not before; the gap's
refusal names `fill=` in a parenthesis. An overlap is refused either
way.

**Changed 2026-12-14 15:23 MST (issue #452, ruled by the maintainer
2026-12-14): the refusal of a drift past one sample says what to do.**
The sentence, which names the channel, the first record more than one
sample off and its drift in samples, now ends by saying to cut the
file at that record and convert the parts apart (`channel=` converts
the channel apart from the others), or to read the series from python
with `gabbro.io.mseed.read`. What is written and what is refused do
not change: a drift up to one sample is written with the line.

**Changed 2026-12-13 23:52 MST (issue #452, decided on the
maintainer's rules 2026-12-13): a drift past one sample is refused.**
Each record joins when it starts within half a sample of the end of
the one before, so a channel's record times could stray from the grid
of its first sample without bound, and `gbconvert` wrote the samples
on that grid with one line on stderr: in the review's case thirty
records, each 0.4 sample late on the one before, were written 11.6
samples off. Once the drift passes one sample the conversion is now
refused, in one sentence that names the first record that far off and
its drift (sect. 3, sect. 4); up to one sample it is written with the
line, as before. `read` joins as before and gives the record as
`Trace.stray`. Nothing else changes: the 93 reads and conversions of
`tests/io/test_mseed.py` as it was are identical, the headers,
samples, exit status and stderr of each, but for its file of thirty
records each 0.2 sample late, 5.8 samples off at the last, now
refused.

**Changed 2026-12-13 23:03 MST (the review of 2026-12-13, issue #452).** One rate
stated two ways was refused as a rate change ("from 250 to 250"):
rates are now one within a relative $10^{-6}$ (sect. 2). A file
continuous across a positive leap second was refused as an overlap of
1 s: the activity flags' leap second bits now join that step, with a
line that names it (sect. 3). A file cut inside a blockette ended in a
traceback and is now refused in one sentence (sect. 4). A gap is
measured from the end of the last record before it, not from the
grid, and the refusal of an encoding not read names `channel=`.

`gabbro.io.mseed` reads; `gbconvert from=mseed to=rsf` writes what it
read as one RSF file. Nothing writes miniSEED.

## 1. Records

A file is a sequence of records, read in file order, each standing
alone. A record that begins with the bytes `MS` and the version byte
3 is a miniSEED 3 record; any other is read as a version 2 data
record. The two may be mixed in one file.

**Version 2.** The 48-byte fixed section of the data header: a
six-character sequence number (digits, spaces or NUL), the quality
indicator `D`, `R`, `Q` or `M`, the station, location, channel and
network codes, the start time (BTIME), the sample count, the sample
rate factor and multiplier, the activity flags, the number of
blockettes, the time correction, the offset of the data and the
offset of the first blockette. The header is in either byte order,
settled per record by the start year and day: the order in which the
year lies in 1900 to 2100 and the day in 1 to 366. The blockette
chain is walked from the first blockette by each one's next offset:

| blockette | read |
|:--|:--|
| 1000 | required: the encoding, the word order of the data (1 big-endian, 0 little-endian), and the record length, 2 to the power its exponent |
| 1001 | the microsecond offset, added to the start time |
| 100 | the actual sample rate, which overrides the factor and multiplier, as chapter 8 says, where it differs from them by more than the tolerance of sect. 2; within it the factor and multiplier are kept |

Every other blockette is passed over. The data are the bytes from
the data offset to the end of the record.

**Version 3.** The 40-byte header, little-endian: the start time in
nanoseconds, year, day of year, hour, minute and second, the
encoding, the sample rate (a positive value in samples per second, a
negative value the sample period in seconds), the sample count, the
lengths of the identifier, of the extra headers and of the payload.
The CRC is not checked, and the extra headers (JSON) are passed over.

## 2. Values

- **Channel.** `NET.STA.LOC.CHA`, each code without its padding, so an
  empty location reads `IU.ANMO..BHZ`. A version 3 identifier
  `FDSN:NET_STA_LOC_B_S_SS` reads as `NET.STA.LOC.BSSS`, the band,
  source and subsource joined into the channel; any other identifier
  is kept whole.
- **Time.** UTC as POSIX time counts it, without leap seconds: a
  BTIME second of 60 is the next minute's first second. Version 2
  adds the 0.0001 s field, the blockette 1001 microseconds, and the
  time correction (in 0.0001 s) when bit 1 of the activity flags says
  it has not been applied. Times are kept as integer nanoseconds.
- **Rate.** The factor and multiplier by the four cases of chapter 8,
  kept exact as a fraction: 3306 and -10 are 330.6 samples per
  second, -60 and 1 one sample a minute. A record with samples and
  no rate is refused. Two rates are one when they differ by at most
  $10^{-6}$ of the larger: a version 3 period of 0.004 s and a rate
  of 250, or the four-byte float 0.1 of blockette 100 and the factor
  1 and multiplier -10, or an actual rate that wanders from 100.00002
  to 99.99998. A series takes the rate of its first record, and a
  refusal prints each rate with every digit that tells it apart.
- **Encodings.** int16 (1), int32 (3), float32 (4), float64 (5),
  Steim-1 (10) and Steim-2 (11), in the byte order blockette 1000
  states, and in version 3 little-endian for the four fixed sizes and
  big-endian for Steim. Steim frames are 64 bytes, word 0 holding the
  sixteen 2-bit codes, c0 the highest; words 1 and 2 of a record's
  first frame are the forward and reverse integration constants; the
  record's first difference is replaced by the forward constant and
  the differences after it are summed; differences past the sample
  count are ignored. A little-endian Steim record, which the manual
  has not allowed since 2003 but writers make on request, swaps each
  field on its own: a 32-bit word whole, each 16-bit difference of
  Steim-1 within its half, and four 8-bit differences not at all (as
  ObsPy writes it, observed as a black box). Every other code is
  refused by its number and name.
- **Integrity.** A Steim record whose last sample is not its reverse
  integration constant is reported, in one sentence that counts such
  records and names the first by its byte offset, and its samples are
  kept as decoded.

## 3. Series

The records of one channel, those with samples, are put in time order
(by start time, then file order) and joined while each starts within
half a sample of where the one before ends: start plus count times
interval. A record that starts later begins a new series after a gap,
one that starts earlier a new series after an overlap; nothing is
joined across either, and no sample is dropped, filled or moved.
With `fill` (`read(path, fill=V)`, `gbconvert ... fill=V`) a gap is
joined instead: the samples from the end of the record before to the
start of the record after, rounded to the nearest whole number of
samples (at least one, since a gap is more than half a sample), are
set to V, and `Trace.gaps` lists each as (first sample, count). The
records after a gap stay on the grid of the first sample, so its
rounding counts toward the drift below. An overlap is never filled.
Integers stay integers when V is a whole number their type holds,
float32 stays float32 when it holds V, and otherwise the samples
become float64 (`nan` among them).
`read` returns every series, by channel and then by time, each with
its first sample time, interval, samples and notes. A channel whose
rate changes from one record to the next, by more than the tolerance
of sect. 2, is refused.

A version 2 record that states a positive leap second (bit 4 of the
activity flags, "a 61 second minute") is followed, in POSIX time, by
a record that starts one second before its own samples end; one that
states a negative leap second (bit 5) by one that starts a second
after. That step joins, within the same half sample, and `read` adds
a note that names the record: on the grid, which has no leap seconds,
the samples after it are one second late (or early). Version 3 has no
such flag.

Each joined record may start up to half a sample from the grid of the
record before. When the record times of a series stray further than
half a sample from the grid of its first sample, and at most one
sample, `gbconvert` says so in one line and writes the samples on the
grid. Past one sample it refuses the conversion: on the grid that
`epoch1` and `d1` state, the samples of that record would be off their
times by more than a sample. `read` still returns the series, with
`drift`, the largest offset, and `stray`, the byte offset, start and
offset of the first record more than one sample off the grid (`None`
when there is none).

## 4. To RSF

`gbconvert from=mseed to=rsf in.mseed out.rsf` writes:

- **Axis 1**, time: `n1` the sample count, `d1` the interval in
  seconds, `o1` 0, `label1="Time"`, `unit1="s"`, and `epoch1` the UTC
  time of the first sample with nine fraction digits, by the
  `epoch<i>` convention of `rsf-v1.md`.
- **Axis 2**, the channels, `label2="Channel"`, in id order (`n2=1`
  for one), with their ids in that order as `mseed_ids`, a comma list.
- **The samples** in their own type: `native_short`, `native_int`
  (Steim too), `native_float` or `native_double`; channels or records
  of more than one type become the type numpy promotes them to, which
  holds each exactly (int32 with float32 is float64).
- **The gaps filled**, with `fill=` and only when one was: `mseed_fill`
  the value and `mseed_gaps` a comma list with an entry
  `first+count@NET.STA.LOC.CHA` for each gap filled, `first` the
  index on axis 1 of its first filled sample, from 0, and `count` the
  samples filled; `200+50@XX.N01.00.HHZ` is samples 200 to 249 of
  that channel. A line on stderr counts the gaps and samples filled
  for each channel.

It refuses, each in one sentence that names what it found:

- a channel read as more than one series: the first gap or overlap,
  its size in seconds and samples from the end of the last record
  before it, its time, and how many more there are; the pieces are for
  `gabbro.io.mseed.read`, from python, and `fill=` joins across a gap
  (with `fill=` only an overlap is refused here);
- a channel whose record times stray more than one sample from the
  grid of its first sample (sect. 3): the first record that far off,
  by byte offset and start time, and its offset in seconds and
  samples, and to cut the file at that record or read the series from
  python;
- channels that differ in interval, first sample time or sample
  count, naming the first that differs; `channel=` picks the channels
  to convert, a comma list of ids that may hold `*` and `?`;
- a `channel=` entry that matches no channel, naming the channels the
  file holds.

The reader refuses, each by byte offset: an empty file, bytes that
start no record, a SEED control header (a full SEED volume is not
read), a record without blockette 1000, a start date that reads in
neither byte order, a record longer than what is left of the file, a
blockette chain that leaves its record or goes back, a record cut
short inside a blockette (the bytes it needs and the bytes left), an
encoding not read (naming `channel=`, which leaves such a channel
out), a sample count larger than the data hold, and a Steim-2 word
whose decode bits name no layout.

## 5. Tests

`tests/io/test_mseed.py` writes its files with a writer of its own
from this page and checks: the six encodings in every pairing of
header and data byte order; every Steim layout in both word orders and
in records of 512 and 4096 bytes; the integrity report; blockette
1001, the time correction applied and not, the rate cases and
blockette 100; the joins (a gap and an overlap refused with their
sizes, jitter within half a sample joined, records out of order joined
in time order, a rate change refused, a drift of 0.8 and of exactly
one sample written with the line, and one of 5.8 samples refused,
naming the seventh record, the first more than one sample off (1.2
samples)); three channels on axis 2 with `epoch1` and `mseed_ids`,
`channel=`, and a span refused; `fill=` across one gap (int32 kept,
`mseed_gaps` and `mseed_fill`) and across two (`nan`, so float64, and
from `read` with -1, int32 kept), a gap of 50.3 samples filled with
50, an overlap still refused with `fill=`, a `fill=` that is no number
refused, and a filled channel beside a whole one; version 3 in every
encoding, with a period, an empty location and a file of both versions
joined; each refusal of sect. 4; and the cases of the review of
2026-12-13: one rate stated two ways (a period and a rate, blockette
100 beside the factor and multiplier, a wandering actual rate), two
rates told apart, a positive leap second joined with its note and its
flag cleared refused, a record cut inside its first blockette, and a
text channel beside the data.

A day of 500 samples per second (43.2 million samples) of Steim-2 in
512-byte records reads in about 1.5 s on the Mac, and `gbconvert`
writes it in under 2 s, timed on 2026-12-13 with other jobs running.
