# SEG-D field records, read only: spec, v1

Updated 2026-12-16 23:40 MST

**Status: proposed 2026-12-16 (issue #504), not yet accepted.**
Written from the published standards, read on 2026-12-16 from copies
the maintainer obtained (SEG's site and the Colorado School of Mines
library):

- SEG-D revision 1 (SEG Subcommittee on Field Tape Standards, 1994,
  Geophysics 59(4), 668-684): the changes, figures 4 to 10, and
  appendices A and D;
- SEG-D revision 2.0 (SEG Field Tape Standards, December 1996, with
  the minor revisions of January 2001 and August 2004): sections 2, 4,
  5, 6 and 8;
- SEG-D revision 2.1 (SEG Field Tape Standards, January 2006):
  section 2 and section 8.2;
- SEG-D revision 3.1 (SEG Field Tape Standards, October 2015):
  sections 2, 3.1, 3.3, 4.1, 5.1 to 5.3, 5.6, 7 and 8.1 to 8.20, read
  for sect. 8 below, with the leap seconds since 2015 from the IERS
  (Bulletin C 52 of 2016, and Bulletin C 72 of July 2026, which
  announces none at the end of 2026).

The revision 3.0 and 3.1 release letters and revision 3.1's appendix A
(the manufacturer codes) were read beside them. Revision 3.1 changed
3.0 only by adding little-endian samples and a coordinate block, so a
3.0 record is read by the 3.1 text. No other reader's
source was consulted (`CLEANROOM.md`). `tests/io/test_segd.py` writes
its own records from this page. A record of the Lalor Lake survey of
#499 (Geospace, revision 2.0) was read on waveform to check the layout
below against a real file, and nothing of it is in the repository.

Revision 3 (3.0 of 2009, revised to 2014; 3.1 of 2015) reworks
general header block 2, adds block 3 with a time zero to the
microsecond, and widens the channel set descriptor to 96 bytes; sect.
8 gives what it changes.
Sects. 1 to 7 are revisions 1 to 2.1, and hold for revision 3 where
sect. 8 says nothing else.

**What is not yet read.** A record of more than one scan type; in
revision 3, extended recording mode (each trace at its own timestamp,
gaps allowed), the general header blocks after block 3 (vessel,
survey, client, job and line names, the source descriptions,
positions and coordinate systems), the trace header extensions other
than extension 1 and the timestamp header, and the general trailer's
contents; and in any revision, the sample skew blocks' contents and
the gain-ranged formats.

## 1. A record

A SEG-D file read here holds one record. Its parts follow each other
with no gaps, in this order, every block 32 bytes:

1. **General header block 1**, then the additional general header
   blocks its byte 12 counts (high nibble): block 2, then any blocks
   N, one for each source set.
2. **The scan type header**: one channel set descriptor for each
   channel set, then the sample skew blocks (byte 30 of block 1
   counts them, 0 to 99).
3. **The extended header**: the blocks byte 31 of block 1 counts (or
   bytes 6-7 of block 2 when byte 31 is FF).
4. **The external header**: the blocks byte 32 of block 1 counts (or
   bytes 8-9 of block 2 when byte 32 is FF).
5. **The traces**, demultiplexed: for each, a 20-byte trace header,
   the 32-byte trace header extensions its byte 10 counts, then its
   samples. They come channel set by channel set, in the order of
   the descriptors, as many in each as the descriptor's bytes 9-10
   say.
6. **The general trailer**: the blocks bytes 13-14 of block 2 count.

Revision 2 puts a 128-byte storage unit label, in ASCII, at the start
of a tape: a file that opens with one (bytes 5-6 `SD`, byte 8 `.`, as
in `SD2.0`) has it stepped over, and its revision field is kept as
`segd_label_rev`. Byte 8 of general header block 1 is a BCD byte of
the general constants and never holds 2E, so the two cannot be taken
for each other.

Every value is big-endian: the standards number bits from 0, the most
significant, and bytes from 1, the first in the block. A field written
in packed BCD holds one decimal digit a nibble, the first digit in the
high nibble. The all-F values the standards use to send a field
elsewhere (FF, FFF, FFFF, FFFFFF) are read as that pointer. A nibble
above 9 elsewhere in a BCD field is refused when the layout or the
time rests on the field, and leaves the field unread, with a line on
stderr, when only a key does.

Byte numbers below count from 1 within their block, as the standards
count them.

## 2. General header block 1

| bytes | field | coding | read as |
|---|---|---|---|
| 1-2 | file number | 4 BCD digits | FFFF: block 2 bytes 1-3 |
| 3-4 | format code | 4 BCD digits | sect. 5 |
| 5-10 | general constants | 12 BCD digits | `segd_constants`, the digits |
| 11 | year | 2 BCD digits | sect. 4 |
| 12, high nibble | additional general header blocks | binary | 1 or more |
| 12, low nibble, and 13 | day of the year | 3 BCD digits | 1-366 |
| 14 | hour | 2 BCD digits | 0-23 |
| 15 | minute | 2 BCD digits | 0-59 |
| 16 | second | 2 BCD digits | 0-59 |
| 17 | manufacturer code | 2 BCD digits | `segd_manufacturer` (9 is Geo Space) |
| 18-19 | manufacturer serial number | 4 BCD digits | `segd_serial` |
| 20-22 | bytes per scan | 6 BCD digits | multiplexed only; zero in rev 2 |
| 23 | base scan interval | binary, 1/16 ms a count | sect. 3 |
| 24, high nibble | polarity | binary code | `segd_polarity` |
| 24, low nibble, and 25 | scans per block | binary | multiplexed only; unused in rev 2 |
| 26, high nibble | record type | binary code | `segd_record_type` (8 normal) |
| 26, low nibble, and 27 | record length | 3 BCD digits, one decimal, times 1.024 s | FFF: block 2 bytes 15-17 |
| 28 | scan types per record | 2 BCD digits | 1 only (sect. 6) |
| 29 | channel sets per scan type | 2 BCD digits | FF: block 2 bytes 4-5 |
| 30 | sample skew blocks | 2 BCD digits | stepped over |
| 31 | extended header blocks | 2 BCD digits | FF: block 2 bytes 6-7 |
| 32 | external header blocks | 2 BCD digits | FF: block 2 bytes 8-9 |

## 3. The other blocks

**General header block 2**, all unsigned binary: bytes 1-3 the
expanded file number; 4-5 the extended count of channel sets; 6-7
the extended count of extended header blocks; 8-9 the same for
external header blocks; 11-12 the revision; 13-14 the general trailer
blocks; 15-17 the extended record length in ms; 19 the block number,
2; and, from revision 2.1, 21-22 the line's sequence number
(`segd_sequence`, 0 when not set). The revision is byte 11, its major
number, and byte 12: a binary fraction in revisions 1 and 2.0, zero in
1.0 and 2.0, and the minor number from 2.1 on (02 01 is 2.1). It
becomes `segd_rev` as `major.minor`, byte 12 written as a whole
number.

**General header block N** (N of 3 or more), one for each source set:
bytes 4-6 the source line number's whole part (3-byte two's
complement) and 7-8 its fraction (in 1/65536); 9-11 and 12-13 the
source point number the same way; 14 the source point index
(unsigned); 15 phase control; 16 vibrator type; 17-18 the phase angle
in degrees (two's complement); 19 the block number N; 20 the source
set number. Revision 2 adds the expanded file number at bytes 1-3,
not read. These become `segd_source<k>_line`, `_point`, `_index`,
`_phase_control`, `_vibrator` and `_phase_angle`, k the source set
number; a block whose source set number is 0, which the standards
call not valid, gives no keys.

**Channel set descriptor**: byte 1 the scan type number and 2 the
channel set number (2 BCD digits each; FF in byte 2 sends it to bytes
27-28, binary); 3-4 the channel set's start time and 5-6 its end
time, binary, 2 ms a count; 7-8 the descale exponent MP, sign and
magnitude, byte 8's high bit the sign, its other seven bits the
magnitude's 2^4 to 2^-2 places and byte 7 its 2^-3 to 2^-10 places;
9-10 the number of channels (4 BCD digits); 11, high nibble, the
channel type (binary code: 1 seismic, 2 time break, 3 uphole, 4 water
break, 5 time counter, 6 external data, 7 other, 8 and 9 signature
unfiltered and filtered, 12 auxiliary data trailer, 0 unused); 12,
high nibble, the subscan exponent S/C (1 BCD digit) and low nibble the
gain control method; 13-14 the alias filter frequency in Hz (4 BCD
digits) and 15 low nibble with 16 its slope in dB per octave (3);
17-18 and 19-20 the low cut filter the same way; 21-22, 23-24 and
25-26 three notch frequencies (4 BCD digits, one decimal); 29, high
nibble, the extended header flag, and from revision 2 its low nibble
the trace header extensions of every trace of the set; 30 the
vertical stack; 31 the streamer cable number; 32 array forming (all
binary).

The sample interval of a channel set is the base scan interval (block
1 byte 23, in 1/16 ms) divided by 2 to the power S/C.

**Demultiplexed trace header**, 20 bytes: 1-2 the file number (4 BCD
digits; FFFF sends it to bytes 18-20, binary); 3 the scan type
number and 4 the channel set number (2 BCD digits each; FF in byte 4
sends it to bytes 16-17, binary, and byte 3 is then FF too); 5-6 the
trace number (4 BCD digits); 7-9 the first timing word, binary ms with
byte 9 a fraction in 1/256 ms; 10 the number of trace header
extensions (binary; at most 15 from revision 2); 11 the sample skew, a
binary fraction of the base scan interval in 1/256; 12 the trace edit
code (0 none, 1 a dead channel of a roll, 2 zeroed on purpose, and
from revision 2, 3 samples changed by the recorder); 13-15 the time
break window, coded as the timing word.

**Trace header extension 1**, 32 bytes: 1-3 the receiver line number
and 4-6 the receiver point number (3-byte two's complement each); 7
the receiver point index (one-byte two's complement); 8-10 the number
of samples in the trace (unsigned binary). From revision 2: 11-15 the
receiver line number with a fraction (three bytes whole, two bytes in
1/65536) when bytes 1-3 are FFFFFF, 16-20 the receiver point number
the same way when bytes 4-6 are, and 21 the sensor type (1
hydrophone, 2 vertical geophone, 3 to 5 horizontal geophones, 6 to 9
accelerometers, 0 not defined). In a revision 1 record bytes 11-32 are
undefined and are not read. No revision read here gives a layout to a
second or later extension: those are the manufacturer's, and their
bytes are stepped over, never read as anything.

## 4. Time

Block 1 gives the record's time zero to the second: the year (two
digits), the day of the year, the hour, minute and second, in
Greenwich time (revision 1) or UTC (revision 2). The standards give
the year in two digits only; gabbro reads 70 to 99 as 1970 to 1999 and
00 to 69 as 2000 to 2069 (SEG-D dates from 1975).

The first sample of a trace is the first timing word after time zero
plus the sample skew (byte 11 times the base scan interval over 256),
as the standards say for demultiplexed data.

**The first timing word is read as signed.** Revisions 1 and 2 code
it unsigned, 0 to 65535.9961 ms, and let a timing word overflow to
zero and go on, so it is known only modulo 65536 ms; revision 3 gives
it a sign bit. Read as 24-bit two's complement, -32768 to 32768 ms, it
agrees with both for any first scan within 32.768 s of time zero: FFFFFF
is 1/256 ms before time zero, not 65.536 s after it. A channel set
whose descriptor starts it 32768 ms or more after time zero has its
timing words read unsigned. The Lalor Lake records hold first timing
words of FFFFFC to FFFFFF on some traces, a few microseconds before
time zero.

## 5. Samples

These demultiplexed formats are read:

| code | samples | read as |
|---|---|---|
| 8058 | 32-bit IEEE 754 floating point | float32 |
| 8038 | 32-bit two's complement integer | int32 |
| 8036 | 24-bit two's complement integer | int32, sign extended |
| 8080 | 64-bit IEEE 754 floating point (revision 3) | float64 |
| 9058, 9038, 9036, 9080 | the same four, little-endian (revision 3.1) | as their 80xx |

Every other code is refused by name: the demultiplexed 8015, 8022,
8024, 8042, 8044 and 8048, the gain-ranged codings of revision 2's
section 6.1, which modern recorders do not write and this version does
not decode, and every multiplexed code (0015 to 0058; revision 2 drops
multiplexed data). The samples are written as they are on tape: the
descale exponent MP is not applied, and `segd_cs<k>_mp` keeps it, so
the input voltage in mV is the sample times 2 to the power MP.

## 6. To RSF

`gbconvert from=segd to=rsf rec.sgd rec.rsf hdr=hdr.rsf` writes:

- **Axis 1**, time: `n1` the samples in a trace, `d1` the channel set's
  sample interval in seconds, `o1` the first sample's time after time
  zero (sect. 4), `label1="Time"`, `unit1="s"`, and `epoch1` time zero,
  in UTC with nine fraction digits, by the `epoch<i>` convention of
  `rsf-v1.md`: sample j of a trace is at `epoch1 + o1 + j d1`.
- **Axis 2**, the traces in file order, `label2="Trace"`.
- **The samples** as sect. 5 says.
- **Keys** from the general header: `segd_rev`, `segd_format`,
  `segd_file`, `segd_manufacturer`, `segd_serial`, `segd_constants`,
  `segd_base_scan` (ms), `segd_polarity`, `segd_record_type`,
  `segd_record_length` (s, 0 when the record says it is not set),
  `segd_extended_blocks`, `segd_external_blocks`,
  `segd_trailer_blocks`, `segd_sequence` (from 2.1), `segd_label_rev`
  (with a label), the source sets' keys of sect. 3, and, for each
  channel set k converted, `segd_cs<k>_type`, `_channels`, `_start` and
  `_end` (ms), `_mp`, `_sc`, `_gain`, `_alias` and `_alias_slope`,
  `_lowcut` and `_lowcut_slope`, `_notch1` to `_notch3`, `_stack`,
  `_cable` and `_array`.
- **The header table** at `hdr=` (or `hdr=none`, stated, to drop it),
  int, one column per trace and these rows, named by `key<k>`:

| row | name | from |
|---|---|---|
| 1 | `file` | the trace header's file number |
| 2 | `scantype` | its scan type |
| 3 | `chanset` | its channel set |
| 4 | `trace` | its trace number |
| 5 | `tw256` | its first timing word, in 1/256 ms, signed (sect. 4) |
| 6 | `nthe` | its count of trace header extensions |
| 7 | `skew256` | its sample skew, in 1/256 of the base scan interval |
| 8 | `edit` | its trace edit code |
| 9 | `tbw256` | its time break window, in 1/256 ms |
| 10 | `rline` | extension 1: the receiver line number, whole part |
| 11 | `rlinef` | its fraction, in 1/65536 (0 in revision 1) |
| 12 | `rpoint` | extension 1: the receiver point number, whole part |
| 13 | `rpointf` | its fraction, in 1/65536 (0 in revision 1) |
| 14 | `rindex` | extension 1: the receiver point index |
| 15 | `ns` | extension 1: the samples in the trace |
| 16 | `sensor` | extension 1: the sensor type (0 in revision 1) |
| 17 | `chantype` | its channel set's channel type |

A receiver line number is `rline + rlinef/65536`, negative ones too,
since the whole part is signed and the fraction counts up from it.

The traces share one axis 1, so they must share the sample count and
the sample interval; `chanset=`, a comma list of channel set numbers,
picks the channel sets to convert (unset, every one). Their first
samples may differ: each recorder of a nodal survey times its own
trace, and in the Lalor Lake hours most traces start within 16
microseconds of time zero while a few start 0.6 to 3.1 ms after it.
`o1` is the first-sample time most traces share (the earliest of
those, on a tie), every trace is written on that one grid, and one
line on stderr says how many traces start elsewhere, how many of
those by more than half a sample, by how much at most, in seconds and
samples, and at which trace, with its receiver
line and point. The table's `tw256` and `skew256` give each trace's
own first sample, `epoch1 + (tw256 + skew256 b) / 256` ms with `b` the
base scan interval in ms, so a correction finer than the grid can be
made from them.

It refuses, each in one sentence that names what it found:

- a file that states a revision other than 1, 2.0, 2.1, 3.0 or 3.1,
  naming the revision and the ones read;
- a record with no general header block 2, which states no revision
  (the original SEG-D, before revision 1, is not read);
- a format code sect. 5 does not read, naming it and what it is, and
  one of revision 3 in a record of an earlier revision (90xx in 3.0);
- a record of more than one scan type;
- traces that differ in sample count or interval, naming the first
  two channel sets that differ and what each has, and `chanset=`;
- a `chanset=` entry that names no channel set of the record, naming
  the ones it holds;
- a trace with no trace header extension, whose sample count the
  record then does not state;
- a trace whose header names a scan type or channel set other than
  the descriptor its place in the record belongs to;
- a nibble above 9 in a BCD field the layout or the time rests on, by
  byte offset (from 0, the file's first byte) and field;
- a record cut short anywhere, by byte offset, the bytes it needs and
  the bytes left;
- bytes after the general trailer (a file of more than one record is
  not read).

## 7. Tests

`tests/io/test_segd.py` writes its records with a writer of its own
from this page and checks: time zero to `epoch1`, the first timing
word and skew to `o1`, a word of FFFFFF read as just before time zero
and as unsigned in a channel set that starts after 32768 ms, traces
that start apart written on one grid with their line, and the century
rule; the three formats to the
byte (24-bit negatives sign extended); the table's rows, the
fractional receiver numbers of revision 2 among them, and revision 1's
undefined bytes left unread; the source set and channel set keys; the
storage unit label stepped over; the extended and external headers
and the trailer stepped over, with their counts through FF and block
2; the file number and channel set through their binary extensions; a
manufacturer's second and third extensions stepped over; `chanset=`
picking a seismic channel set from beside an auxiliary one of another
length; revisions 1.0, 2.0, 2.1, 3.0 and 3.1 read and 3.2 refused;
each refusal of sect. 6; and for revision 3, sect. 8 case by case:
time zero to the microsecond, GPS to UTC at instants either side of
the leap seconds from 1970 to 2026, block 1 a second off block 3 said
in a line, relative time written with no `epoch1`, the signed timing
word, the skew of the channel set's interval, a timestamp header in
absolute and relative time, 8080 and the four little-endian codes to
the bit, every count through FF to its field of block 2, the extended
trace, channel set and file numbers, fourteen further general header
blocks, the label, a trailer of unstated length, and each refusal of
sect. 8.

## 8. Revision 3

**General header block 1** is laid out as sect. 2, with these
differences: byte 12's high nibble is 2 or more, since blocks 2 and 3
are required, and F sends the count to block 2 bytes 23-24; byte 16,
the second, may be 60 during a leap second; byte 23, the base scan
interval, is FF when block 2 bytes 25-27 give the dominant interval in
microseconds instead, and is only a key (`segd_base_scan`), each
channel set stating its own interval; and the counts that are FF in
bytes 29 to 32 go to their wider fields of block 2. Every 32-byte block
names its type in byte 32: block 2 must be 02 and block 3 03, and the
blocks after block 3 are stepped over, so a revision 3 record has no
`segd_source` keys.

**General header block 2**, unsigned binary: 1-3 the file number; 4-5
the channel sets; 6-8 the extended header blocks; 9-10 the sample skew
blocks; 11-12 the revision (03 00 or 03 01); 13-16 the general trailer
blocks, FFFFFFFF when not known, the trailer then running to the
record's end (block 3's record size, or the file's end); 17-20 the
record length in microseconds; 21-22 the record set number
(`segd_sequence`); 23-24 the general header blocks after block 1;
25-27 the dominant sampling interval in microseconds; 28-30 the
external header blocks.

**General header block 3**: 1-8 time zero, a SEG-D timestamp (signed
microseconds of GPS time since 6 January 1980, 00:00:00); 9-16 the
record's size in bytes, 17-24 its headers and traces, 25-28 its
headers alone; 29 extended recording mode, 1 refused; 30 relative time
mode. A size that is not 0 must be what the counts lay out, or the
record is refused naming both, since a count read wrong would read
every trace after it wrong.

**Time.** `epoch1` is block 3's time zero, to the microsecond, in UTC:
GPS time less the leap seconds UTC took before it. The standard's
table (sect. 3.1) counts 1970 and 1971 as having none, then gives the
leap seconds to June 2015; the IERS adds 31 December 2016, the last
one (Bulletin C 72, July 2026, announces none at the end of 2026).
GPS time less UTC is 0 on 6 January 1980, 14 s in 2008, 18 s since
2017 and -9 s in 1970. A record after a leap second the table does not
hold would read a second late; block 1's time, UTC to the second,
would then differ from block 3's, and any such difference is said in
one line on stderr, block 3's time read as the record's. A record in
relative time mode, or with a time zero of 0 (the standard's
recorder that does not know the time), has no `epoch1`: its times
count from its own start, `segd_relative_time=1` says so, and one line
on stderr names block 1's time, which is not taken for time zero.

**Channel set descriptor**, 96 bytes in three blocks of types 30, 31
and 32 (refused otherwise): byte 1 the scan type (2 BCD digits); 2-3
the channel set number; 4 the channel type, one byte (10 seismic, 11
electromagnetic, 20 time break, 21 and 22 clock and field time break,
30 uphole, 40 water break, 50 time counter, 60 external data, 70
other, 80 and 90 signatures, F0 calibration, and others), kept as the
byte (16 for seismic) in `chantype` and `segd_cs<k>_type`, whose list
`segd_rev` tells; 5-8 and 9-12 the start and end times, signed
microseconds (`_start`, `_end` in ms); 13-16 the samples in each
trace; 17-20 the descale multiplier, IEEE (`_descale`: a sample times
it is the input in mV, not applied); 21-23 the channels; 24-26 the
sampling interval in microseconds, `d1`; 27 array forming; 28 the
trace header extensions of every trace of the set (1 to 255); 29 the
extended header flag and the gain control method; 30 the vertical
stack; 31 the streamer cable; 33-36, 37-40, 41-44 and 45-48 the alias
filter, low cut filter and their slopes, and 49-60 three notches, IEEE
in Hz and dB per octave; 61 the filter phase; 62 the physical unit;
65-68 the filter delay in microseconds; 69-95 a description in ASCII
(`_descale`, `_filter_phase`, `_unit`, `_filter_delay`,
`_description`; `_mp` and `_sc` are revision 2's and absent).

**Demultiplexed trace header**, as sect. 3, except: the trace number
of FFFF is extension 1's bytes 22-24; the first timing word is signed,
as revision 3 states it; byte 10 must equal the descriptor's byte 28;
and the sample skew is a fraction of the channel set's sampling
interval, as the field's own definition says (sect. 8.17). Sects. 5.2
and 5.3 of the standard say the base scan interval; the two agree
whenever a set samples at the base interval, and only the channel set
interval is defined for every set of revision 3.

**Trace header extension 1**, type 40 (refused otherwise): bytes 1-21
as revision 2's; 22-24 the extended trace number; 25-28 the samples,
which must equal the descriptor's bytes 13-16. Its re-shoot, group and
depth indices and the moving flag are not read.

**A timestamp header** (type 42) among a trace's extensions gives in
bytes 1-8 the trace's own time zero: its first sample is that time
plus the timing word and skew, counted in `o1` from the record's time
zero, or from the record's start in relative time. The other
extensions are stepped over.

**Samples**: sect. 5's three codes, 8080, and from 3.1 the little-endian
9058, 9038, 9036 and 9080; only the samples are little-endian, every
header stays big. A trace may hold no samples (revision 3 allows it);
converted traces that hold none are refused, naming the channel set
and `chanset=`.

It refuses, beside sect. 6's: a block 2 or 3, a descriptor block or an
extension 1 of another type; fewer than two additional general header
blocks; extended recording mode; a trace whose extension count or
sample count differs from its descriptor's; a channel set of channels
with a sampling interval of 0 or no extension; a header, data or
record size of block 3 that the layout does not match; and a second of
61.

## References

SEG Subcommittee on Field Tape Standards, 1994, Digital field tape
format standards: SEG-D, revision 1: Geophysics, 59(4), 668-684,
doi:10.1190/1.1443626.

SEG Field Tape Standards Committee, 1996 (minor revisions 2001 and
2004), SEG-D, Rev 2.0: Society of Exploration Geophysicists.

SEG Field Tape Standards Committee, 2006, SEG-D, Rev 2.1: Society of
Exploration Geophysicists.

SEG Field Tape Standards, 2015, SEG-D, Rev 3.1: Society of
Exploration Geophysicists.

SEG Technical Standards Committee, 2015, SEG-D, Rev 3.1, release
letter (the changes of revisions 3.0 and 3.1); and 2024, SEG-D Rev
3.1, Appendix A: Manufacturers of seismic field recorders.

IERS, 2016, Bulletin C 52 (a leap second at the end of December
2016): International Earth Rotation and Reference Systems Service,
Paris Observatory.

IERS, 2026, Bulletin C 72 (no leap second at the end of December
2026): International Earth Rotation and Reference Systems Service,
Paris Observatory.
