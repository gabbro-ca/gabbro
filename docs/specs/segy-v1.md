# SEG-Y header convention (specification, in progress)

Updated 2026-12-18 17:24 MST

**Status:** draft. Design decision recorded 2026-09-05, ahead of the
Phase 6 `gabbro.io.segy` / `gabbro.io.su` / `gbconvert` work
(`PLAN.md` sect. 5.6). Byte layout and value descriptions follow the
published SEG-Y standard (Barry et al., 1975) as summarized in USGS
Open-File Report 03-402
(https://pubs.usgs.gov/of/2003/of03-402/html/segy.htm). Header
mnemonics are the published SEG / SU names; names and byte offsets
are facts (`PLAN.md` sect. 5.6). No segyio or obspy source was
consulted (`CLEANROOM.md`). Trace header rows 72-88 added 2026-09-06
from the SEG rev 1 document itself (Norris and Faichney, 2002, Table
3; see References). Reel header rows 28-44 and the conversion rules
added 2026-09-07 from the rev 1 and rev 2.0 documents (Tables 2,
Appendix E), ahead of the `gabbro.io.segy` implementation they
govern. Trace rows 85-92 reshaped the same day from the rev 2.0
document (Table 3: the three-way energy direction and the 233-240
name tag), after the first real public file carried content in
bytes 233-240 that the 88-row table would have refused; every byte
of the 240 now has a row.

## The convention

A SEG-Y file is a 3,600-byte reel identification header followed by
trace blocks. The reel header is a 3,200-byte text block (EBCDIC in
the standard, ASCII in some vendor variants) followed by a 400-byte
binary block. Each trace block is a 240-byte binary trace header
followed by the samples.

On conversion to RSF, gabbro handles the three header kinds as
follows:

1. **The 3,200-byte text header is not written by default.** When
   the user asks for it (a parameter naming a destination file), it
   is written as plain ASCII, decoded from EBCDIC when the input is
   EBCDIC. It is never a required sidecar: a converted dataset is
   complete without it.

2. **The 400-byte binary reel header** supplies what the RSF header
   of the data cube needs (`n1` from samples per trace, `d1` from
   the sample interval, the format code for decoding). The full
   block is dumped, by name, only when the user asks.

3. **The 240-byte trace headers become a header-table RSF file**,
   int, following the existing header-table convention
   (`docs/tools/headermath.md`): axis 1 holds one header row per
   trace, and row k is named through the header key `keyk=`. Row
   numbers and names are fixed by the table below: header number 1
   is `tracl`, number 12 is `offset`, and so on, so
   `gbheadermath expr="offset/2"` works on any table this reader
   produces.

### Finding a header row

Every row is named by its `keyk=`, so rows are picked by name and
never counted out. To pull `year`, `day`, `hour`, `minute`:

```sh
gbwindow rows=year,day,hour,minute hdr.rsf ymdh.rsf
```

The kept rows come out in the order asked and are renamed
`key1..key4`, so the result is itself a header table. A window of
axis 1 by position (`f1=`, `j1=`, `n1=`) renames the same way: the
names of the rows kept become `key1..keym` in their new order, and
the names of the rows left out go. Where the default squeeze moves
a single kept row behind the other axes, axis 1 no longer holds
rows and no `key<k>` name is written. Only names of the form
`key<k>` are rewritten; any other key, `keyword=` included, is
carried as it was. (Added 2026-12-02 14:37 MST, issue #155: a
window by `f1=`, `j1=`, `n1=` kept every name, so `rows=year`
after `f1=2` returned the row that was `hour`; `rows=` dropped every
key starting with "key" and wrote `key1` behind a squeezed row.)
`gbtransp` with a plane that moves axis 1 (`plane=12`, `plane=13`,
...) and `gbstack axis=1` leave axis 1 holding no rows of the table,
so they drop the `key<k>` names and carry every other key; a
`gbtransp` that leaves axis 1 in place and a `gbstack` along another
axis keep them. (Added 2026-12-02 15:02 MST, issue #155: both kept
`key1..keyN`, which then named rows axis 1 no longer held.)
The tools that move the rows of axis 1 move their names with them:
`gbreverse` flipping axis 1, `gbrotate rot1=`, `gbpad beg1=` (a
padded row is unnamed) and `gbinterleave axis=1`, where the names
alternate as the rows do, each row keeping the name its input gave
it. Rows are picked by name, so a name must not repeat: where
`gbinterleave axis=1` would give two rows one name (tables that
share names), it drops the `key<k>` names and says so in one line on
stderr, and a later `rows=` of that name is refused.
`gbspray axis=1` moves the rows to axis 2, each repeated, so it
drops the `key<k>` names and says so in one line on stderr; along
any other axis it keeps them. Changed 2026-12-13 23:54 MST (issue #483,
decided on the maintainer's rules 2026-12-13): all five kept every
name where it was, so `rows=year` after `gbreverse which=1` returned
the row that was `minute`. Changed 2026-12-14 00:10 MST (issue #483,
decided on the maintainer's rules 2026-12-14): `gbinterleave axis=1`
of tables that share names had named two rows alike, and `rows=`
took the first.
Expressions go by the same names:

```sh
gbheadermath expr="hour*60+minute" hdr.rsf mins.rsf
```

The header number column below still matters as the fixed row
order every SEG-Y read produces (`year` is row 60: `f1=59 n1=4`
selects the same block by position), as the order in which the
writer takes a table that carries no names, and as the byte-location
lookup when debugging a foreign file.

## The trace header, 240 bytes

Header number is the row number in the header table (`key12="offset"`
means row 12). Byte numbers are 1-based within the trace block, per
the standard.

| #  | bytes   | name     | description |
|----|---------|----------|-------------|
| 1  | 1-4     | `tracl`  | trace sequence number within line |
| 2  | 5-8     | `tracr`  | trace sequence number within file (reel) |
| 3  | 9-12    | `fldr`   | original field record number |
| 4  | 13-16   | `tracf`  | trace number within original field record |
| 5  | 17-20   | `ep`     | energy source point number |
| 6  | 21-24   | `cdp`    | CDP ensemble number |
| 7  | 25-28   | `cdpt`   | trace number within the CDP ensemble |
| 8  | 29-30   | `trid`   | trace identification code: 1 = seismic data |
| 9  | 31-32   | `nvs`    | number of vertically summed traces yielding this trace |
| 10 | 33-34   | `nhs`    | number of horizontally stacked traces yielding this trace |
| 11 | 35-36   | `duse`   | data use: 1 = production, 2 = test |
| 12 | 37-40   | `offset` | distance from source point to receiver group |
| 13 | 41-44   | `gelev`  | receiver group elevation (above sea level positive) |
| 14 | 45-48   | `selev`  | surface elevation at source |
| 15 | 49-52   | `sdepth` | source depth below surface (positive) |
| 16 | 53-56   | `gdel`   | datum elevation at receiver group |
| 17 | 57-60   | `sdel`   | datum elevation at source |
| 18 | 61-64   | `swdep`  | water depth at source |
| 19 | 65-68   | `gwdep`  | water depth at group |
| 20 | 69-70   | `scalel` | scalar applied to elevations and depths, bytes 41-68 (positive multiplies, negative divides) |
| 21 | 71-72   | `scalco` | scalar applied to coordinates, bytes 73-88 (positive multiplies, negative divides) |
| 22 | 73-76   | `sx`     | source coordinate x (UTM easting or longitude) |
| 23 | 77-80   | `sy`     | source coordinate y (UTM northing or latitude) |
| 24 | 81-84   | `gx`     | group coordinate x |
| 25 | 85-88   | `gy`     | group coordinate y |
| 26 | 89-90   | `counit` | coordinate units: 1 = length, 2 = seconds of arc |
| 27 | 91-92   | `wevel`  | weathering velocity |
| 28 | 93-94   | `swevel` | subweathering velocity |
| 29 | 95-96   | `sut`    | uphole time at source |
| 30 | 97-98   | `gut`    | uphole time at group |
| 31 | 99-100  | `sstat`  | source static correction |
| 32 | 101-102 | `gstat`  | group static correction |
| 33 | 103-104 | `tstat`  | total static applied |
| 34 | 105-106 | `laga`   | lag time A, ms, end of header to time break |
| 35 | 107-108 | `lagb`   | lag time B, ms, time break to initiation |
| 36 | 109-110 | `delrt`  | delay recording time, ms, source initiation to start of recording |
| 37 | 111-112 | `muts`   | mute time, start |
| 38 | 113-114 | `mute`   | mute time, end |
| 39 | 115-116 | `ns`     | number of samples in this trace; unsigned (rev 2 sect. 7, and SU's published header declares `unsigned short ns`) |
| 40 | 117-118 | `dt`     | sample interval, microseconds, this trace; unsigned (rev 2 sect. 7, SU's `unsigned short dt`) |
| 41 | 119-120 | `gain`   | gain type of field instruments: 1 = fixed, 2 = binary, 3 = floating point |
| 42 | 121-122 | `igc`    | instrument gain constant |
| 43 | 123-124 | `igi`    | instrument early or initial gain, dB |
| 44 | 125-126 | `corr`   | correlated: 1 = no, 2 = yes |
| 45 | 127-128 | `sfs`    | sweep frequency at start |
| 46 | 129-130 | `sfe`    | sweep frequency at end |
| 47 | 131-132 | `slen`   | sweep length, ms |
| 48 | 133-134 | `styp`   | sweep type: 1 = linear, 2 = parabolic, 3 = exponential, 4 = other |
| 49 | 135-136 | `stas`   | sweep trace taper length at start, ms |
| 50 | 137-138 | `stae`   | sweep trace taper length at end, ms |
| 51 | 139-140 | `tatyp`  | taper type: 1 = linear, 2 = cosine, 3 = other |
| 52 | 141-142 | `afilf`  | alias filter frequency |
| 53 | 143-144 | `afils`  | alias filter slope |
| 54 | 145-146 | `nofilf` | notch filter frequency |
| 55 | 147-148 | `nofils` | notch filter slope |
| 56 | 149-150 | `lcf`    | low cut frequency |
| 57 | 151-152 | `hcf`    | high cut frequency |
| 58 | 153-154 | `lcs`    | low cut slope |
| 59 | 155-156 | `hcs`    | high cut slope |
| 60 | 157-158 | `year`   | year data recorded |
| 61 | 159-160 | `day`    | day of year |
| 62 | 161-162 | `hour`   | hour of day, 24 hour clock |
| 63 | 163-164 | `minute` | minute of hour |
| 64 | 165-166 | `sec`    | second of minute |
| 65 | 167-168 | `timbas` | time basis code: 1 = local, 2 = GMT, 3 = other, 4 = UTC, 5 = GPS (rev 2.1, Table 3); 0 defers to the reel's `htimbas` under rev 2 |
| 66 | 169-170 | `trwf`   | trace weighting factor, 2^-N volts for the least significant bit |
| 67 | 171-172 | `grnors` | geophone group number of roll switch position one |
| 68 | 173-174 | `grnofr` | geophone group number of trace one within original field record |
| 69 | 175-176 | `grnlof` | geophone group number of last trace within original field record |
| 70 | 177-178 | `gaps`   | gap size, total number of groups dropped |
| 71 | 179-180 | `otrav`  | overtravel associated with taper: 1 = down or behind, 2 = up or ahead |
| 72 | 181-184 | `cdpx`   | X coordinate of ensemble (CDP) position; `scalco` (bytes 71-72) applies |
| 73 | 185-188 | `cdpy`   | Y coordinate of ensemble (CDP) position; `scalco` applies |
| 74 | 189-192 | `iline`  | in-line number, 3-D poststack |
| 75 | 193-196 | `xline`  | cross-line number, 3-D poststack |
| 76 | 197-200 | `spnum`  | shotpoint number |
| 77 | 201-202 | `spscal` | scalar for the shotpoint number: positive multiplies, negative divides, zero means unscaled |
| 78 | 203-204 | `tvunit` | trace value measurement unit code: -1 = other, 0 = unknown, 1 = Pa, 2 = V, 3 = mV, 4 = A, 5 = m, 6 = m/s, 7 = m/s^2, 8 = N, 9 = W |
| 79 | 205-208 | `tcmant` | transduction constant, mantissa |
| 80 | 209-210 | `tcexp`  | transduction constant, power-of-ten exponent: the constant is tcmant * 10^tcexp |
| 81 | 211-212 | `tcunit` | transduction units code, same code list as `tvunit` |
| 82 | 213-214 | `device` | device/trace identifier |
| 83 | 215-216 | `tscal`  | scalar for the times in bytes 95-114: positive multiplies, negative divides, zero means 1 |
| 84 | 217-218 | `stype`  | source type/orientation code: 0 = unknown, 1-3 = vibratory, 4-6 = impulsive, 7-9 = distributed impulsive, each vertical / cross-line / in-line, negative = other |
| 85 | 219-220 | `sedirv` | source energy direction, vertical inclination, tenths of degrees (the rev 2 reading of the field; see the note below) |
| 86 | 221-222 | `sedirc` | source energy direction, cross-line inclination, tenths of degrees |
| 87 | 223-224 | `sediri` | source energy direction, in-line inclination, tenths of degrees |
| 88 | 225-228 | `smmant` | source measurement, mantissa |
| 89 | 229-230 | `smexp`  | source measurement, power-of-ten exponent: the measurement is smmant * 10^smexp |
| 90 | 231-232 | `smunit` | source measurement unit code: -1 = other, 0 = unknown, 1 = J, 2 = kW, 3 = Pa, 4 = bar, 5 = N, 6 = kg |
| 91 | 233-236 | `thn1`   | rev 2: the first half of the eight-character trace header name tag ("SEG00000", ASCII or EBCDIC) or zeros; carried verbatim either way |
| 92 | 237-240 | `thn2`   | rev 2: the second half of the tag; carried verbatim |

### Rows 72-92, the rev 1 and rev 2 tail

Bytes 181-240 were unassigned in rev 0 and are the historical area
of vendor conflict; rev 1 (Norris and Faichney, 2002, sect. 7.1,
Table 3) assigned bytes 181-232, rev 2.0 (Hagelund and Levin,
2017, Table 3) clarified 219-224 and assigned 233-240, and this
table adopts those assignments as rows 72-92. Rows follow the
standards' own integer encoding, one row per defined
two's-complement integer: the six-byte source measurement is
defined as a four-byte mantissa and a two-byte power-of-ten
exponent (`smmant`/`smexp`, as `tcmant`/`tcexp` before it), and
the source energy direction takes rev 2's reading, three two-byte
inclinations (rev 1 described the same six bytes as one number;
the three rows carry any such bytes verbatim, so nothing is lost
whichever writer produced them). Rows 91 and 92 carry the rev 2
name tag, or whatever a vendor stored in those historically
contested bytes, verbatim: every byte of the 240 has a row, so no
trace header content can be dropped by construction.

A passing note for Madagascar users: `sfsegyread tfile=` emits a
91-row table where this one has 92. Rows 1-71 line up one for one;
past row 71 the two tables differ in row count and in some names,
so a header table crossing between the systems must have its tail
carried by name, never by row number. Rows are picked by name in
gabbro (`gbwindow rows=...`, `gbheadermath` expressions), so
name-based pipelines port cleanly.

## The binary reel header, 400 bytes

Byte numbers are absolute file offsets, per the standard (the text
header occupies bytes 1-3200).

| #  | bytes     | name     | description |
|----|-----------|----------|-------------|
| 1  | 3201-3204 | `jobid`  | job identification number |
| 2  | 3205-3208 | `lino`   | line number |
| 3  | 3209-3212 | `reno`   | reel number |
| 4  | 3213-3214 | `ntrpr`  | number of data traces per record |
| 5  | 3215-3216 | `nart`   | number of auxiliary traces per record |
| 6  | 3217-3218 | `hdt`    | sample interval, microseconds, this file (reel); unsigned, as `dt` |
| 7  | 3219-3220 | `dto`    | sample interval, microseconds, original field recording |
| 8  | 3221-3222 | `hns`    | number of samples per data trace, this file (reel); unsigned, as `ns` |
| 9  | 3223-3224 | `nso`    | number of samples per data trace, original field recording |
| 10 | 3225-3226 | `format` | data sample format code: 1 = float 4 bytes, 2 = fixed 4 bytes, 3 = fixed 2 bytes, 4 = fixed with gain code |
| 11 | 3227-3228 | `fold`   | CDP fold |
| 12 | 3229-3230 | `tsort`  | trace sorting code: 1 = as recorded, 2 = CDP ensemble, 3 = single fold continuous profile, 4 = horizontally stacked |
| 13 | 3231-3232 | `vscode` | vertical sum code: 1 = no sum, 2 = two sum, ..., N = N sum |
| 14 | 3233-3234 | `hsfs`   | sweep frequency at start |
| 15 | 3235-3236 | `hsfe`   | sweep frequency at end |
| 16 | 3237-3238 | `hslen`  | sweep length, ms |
| 17 | 3239-3240 | `hstyp`  | sweep type code: 1 = linear, 2 = parabolic, 3 = exponential, 4 = other |
| 18 | 3241-3242 | `schn`   | trace number of sweep channel |
| 19 | 3243-3244 | `hstas`  | sweep trace taper length at start, ms |
| 20 | 3245-3246 | `hstae`  | sweep trace taper length at end, ms |
| 21 | 3247-3248 | `htatyp` | taper type: 1 = linear, 2 = cosine, 3 = other |
| 22 | 3249-3250 | `hcorr`  | correlated data traces: 1 = no, 2 = yes |
| 23 | 3251-3252 | `bgrcv`  | binary gain recovered: 1 = yes, 2 = no |
| 24 | 3253-3254 | `rcvm`   | amplitude recovery method: 1 = none, 2 = spherical divergence, 3 = AGC, 4 = other |
| 25 | 3255-3256 | `mfeet`  | measurement system: 1 = meters, 2 = feet |
| 26 | 3257-3258 | `polyt`  | impulse signal polarity: 1 = upward is negative, 2 = upward is positive |
| 27 | 3259-3260 | `vpol`   | vibratory polarity code, seismic signal lag vs pilot in 45 degree sectors |
| 28 | 3261-3264 | `xntrpr` | rev 2: extended number of data traces per record; nonzero overrides `ntrpr` |
| 29 | 3265-3268 | `xnart`  | rev 2: extended number of auxiliary traces per record; nonzero overrides `nart` |
| 30 | 3269-3272 | `xhns`   | rev 2: extended number of samples per trace; nonzero overrides `hns` |
| 31 | 3273-3280 | `xhdt`   | rev 2: extended sample interval, IEEE double; nonzero overrides `hdt`, same units |
| 32 | 3281-3288 | `xdto`   | rev 2: extended original-recording sample interval, IEEE double; nonzero overrides `dto` |
| 33 | 3289-3292 | `xnso`   | rev 2: extended original-recording samples per trace; nonzero overrides `nso` |
| 34 | 3293-3296 | `xfold`  | rev 2: extended CDP fold; nonzero overrides `fold` |
| 35 | 3297-3300 | `endian` | rev 2: the integer constant 16909060 (hex 01020304); reading it byte-reversed (67305985) means every header and sample field of the file is byte-reversed |
|    | 3301-3500 |          | unassigned (rev 2); rev 1 leaves 3261-3500 unassigned |
| 36 | 3501      | `rmajor` | major format revision number, one unsigned byte: 0 = rev 0, 1 = rev 1, 2 = rev 2; mandatory for rev 1 on |
| 37 | 3502      | `rminor` | minor format revision number, one unsigned byte (rev 1.0 writes bytes 3501-3502 as hex 0100) |
| 38 | 3503-3504 | `fixlen` | fixed-length trace flag: 1 = every trace has the sample count and interval of the reel header; 0 = trace length may vary, read `ns` per trace |
| 39 | 3505-3506 | `ntext`  | number of 3,200-byte extended textual header records after the binary header: 0 = none, -1 = variable, ended by an EndText stanza |
| 40 | 3507-3510 | `maxtrh` | rev 2: maximum number of additional 240-byte trace headers per trace; 0 = none |
| 41 | 3511-3512 | `htimbas`| rev 2: time basis code: 1 = local, 2 = GMT, 3 = other, 4 = UTC, 5 = GPS |
| 42 | 3513-3520 | `ntraces`| rev 2: number of traces in the file, 8-byte unsigned; 0 = unstated |
| 43 | 3521-3528 | `traceoff` | rev 2: byte offset of the first trace from the start of the file, 8-byte unsigned; 0 = unstated; nonzero overrides the offset `ntext` implies |
| 44 | 3529-3532 | `ntrailer` | rev 2: number of 3,200-byte data trailer stanza records after the last trace; -1 = undefined |
|    | 3533-3600 |          | unassigned (rev 2); rev 1 leaves 3507-3600 unassigned |

Rows 28-44 are the rev 1 (Norris and Faichney, 2002, Table 2) and
rev 2.0 (Hagelund and Levin, 2017, Table 2) assignments of the
bytes rev 0 left unassigned; the `rev 2:` prefix marks fields rev 1
does not define. Names past row 27 are gabbro's own (the standard
gives these fields no mnemonics; the two revision bytes are one
16-bit field in rev 1 and two one-byte fields in rev 2, the same
bytes either way). Every named field of the block is carried on
conversion; see the conversion rules below.

**A rev 2 field is interpreted only when the file declares rev 2**
(`rmajor` of 2 or more): real rev 0 files demonstrably store their
own values in these bytes (a continuous-recording vendor file was
found carrying private bookkeeping exactly where rev 2 put `xhns`,
and epoch times in the rowless ranges), so under rev 0 and rev 1
the rev 2 fields' bytes are carried verbatim but never override
`hns`, `hdt`, or the trace layout, and `maxtrh`/`ntrailer` refuse
nothing. The exception is the `endian` constant, which is honoured
under any revision because only its two exact magic values mean
anything. The one field always honoured regardless of the declared
revision is the revision itself.

## Conversion rules

These are the normative decisions `gabbro.io.segy` and the
converter tool implement. Every rule is tested in both directions
(`tests/io/test_segy.py`); the exit condition is a byte-identical
round trip, so a rule that loses information says so here or the
reader refuses.

### Byte order

SEG-Y is big-endian; rev 1 conformance requires it, and every
header and sample field gabbro writes is big-endian. A file gabbro
writes as rev 2 (from `segy_rmajor=2`, or promoted by a trace longer
than 65535 samples or a `d1` that needs `xhdt`) carries the constant
16909060 in `endian`, so it states its order and reads back
without the converter's line about a missing constant; a carried
value is replaced, since it described the file read. In a rev 0 or
rev 1 file those bytes are unassigned and are written as carried
(rev 2.1, bytes 3297-3300: zero there means big-endian, the order of
every revision before 2). On read, the
rev 2 `endian` constant is honoured when present (16909060 read
straight; 67305985 means the file is byte-reversed and is read so);
when the field is absent or zero, a little-endian file is detected
by an implausible big-endian reading (a `format` outside 1-16 whose
byte-swap is inside), and the converter prints one stderr line
naming the order it settled on and that the format code settled it,
since every rev 0 and rev 1 file lacks the constant and the answer
is then a reading, not a statement in the file. `endian=` on the
converter forces the choice. Pair-swapped files (33620995 in the
constant) are refused.

### Sample formats

The reel header's `format` code maps to the RSF `data_format` as
follows. The original code is recorded on the RSF cube as
`segy_format=` so a round trip writes the format it read.

| code | SEG-Y meaning | RSF | rule |
|------|---------------|-----|------|
| 1  | 4-byte IBM float      | `native_float` | exact for normalized IBM words; IEEE to IBM rounds; see below |
| 2  | 4-byte two's complement | `native_int` | exact both ways |
| 3  | 2-byte two's complement | `native_int` | widened; write-back refuses a value outside int16 |
| 4  | 4-byte fixed point with gain | refused | obsolete since rev 1; no lossless meaning |
| 5  | 4-byte IEEE float     | `native_float` | exact both ways; the default for a fresh float write |
| 6  | 8-byte IEEE float     | `native_double` | exact both ways (since 2026-11-05; refused for RSF before) |
| 7  | 3-byte two's complement | `native_int` | widened; write-back refuses a value outside int24 |
| 8  | 1-byte two's complement | `native_int` | widened; write-back refuses a value outside int8 |
| 9  | 8-byte two's complement | refused for RSF | does not fit int32; convert to Zarr instead |
| 10 | 4-byte unsigned       | refused for RSF | does not fit int32; convert to Zarr instead |
| 11 | 2-byte unsigned       | `native_int` | widened; write-back refuses a value outside uint16 |
| 12 | 8-byte unsigned       | refused for RSF | does not fit int32; convert to Zarr instead |
| 15 | 3-byte unsigned       | `native_int` | widened; write-back refuses a value outside uint24 |
| 16 | 1-byte unsigned       | `native_uchar` | exact both ways |

A fresh SEG-Y write (a cube with no `segy_format=` key, one that did
not come from SEG-Y) defaults to code 5 for float data, exact both
ways, and code 2 for int data; `format=` overrides. Code 1 is written
only for a cube read as code 1 (its `segy_format=1`) or when
`format=1` asks for it, because IEEE to IBM rounds a float32 that no
IBM word holds (the IBM section below); a cube read as code 1 and
written back unchanged rounds nothing. (Ruled 2026-09-26 on the
review's F1; the default was code 1 before.)
The writer stamps rev 1 (`rmajor=1`, `rminor=0`) unless the cube
carries `segy_rmajor=`/`segy_rminor=` keys from a read.

### IBM floating point

Code 1 is the IBM System/360 single: a sign bit, a 7-bit excess-64
base-16 exponent, and a 24-bit fraction, value
sign * fraction * 16^(exponent-64), the fraction left-justified
(normalized) so its leading hex digit is nonzero, and a zero
fraction written only as an all-zero word (rev 1, Appendix E).

- **Reading is exact.** A normalized IBM single carries 21 to 24
  significant bits, so every one in IEEE single's normal range
  (magnitudes from 2^-126 up to 2^128) converts to `native_float`
  without rounding. Below 2^-126 the IEEE subnormal band keeps
  fewer bits, so a word there converts only when its value fits
  them. A word IEEE single cannot hold exactly (in that band, below
  it, or at or above 2^128, possible only for exponents no seismic
  amplitude reaches) is a refusal naming the word. (Amended
  2026-09-26: the subnormal band read with silent rounding before;
  the first review of 2026-09-25, sect. 5.)
- **Writing normalizes.** The writer emits the unique normalized
  IBM form, rounding to nearest (ties to even) when hex alignment
  needs more than 24 fraction bits, which cannot happen for a value
  that came from a normalized IBM word. IEEE zero of either sign is
  written as the all-zero word.
- **The round trip is byte-identical** for every word the standard
  allows: normalized values re-normalize to themselves and clean
  zeros stay clean. A word the standard forbids (a dirty zero, an
  unnormalized fraction) reads as its arithmetic value and writes
  back normalized, so its bytes are corrected, not preserved; the
  reader reports how many such words it saw.
- IEEE NaN and infinity have no IBM form and are refused on write.

### The three header kinds, on conversion

- **Trace headers** always convert, both ways, through the header
  table above: reading SEG-Y demands a destination for the table
  (or an explicit statement that it be dropped), and writing SEG-Y
  demands the table (or builds the minimal one: trace numbers,
  `ns`, `dt`, and `delrt` with the `tscal` that carries `o1`
  exactly, the coarsest of 0, -10, -100, -1000, -10000 under which
  the millisecond count is whole; an origin none of them carries is
  a refusal, never a rounding). Rows are written back
  to their bytes by name: the writer places row k of the table it
  is given on the bytes of the row that its `keyk=` names, so a
  table whose named rows are in another order than the fixed one is
  written correctly. A table row whose name is not in the table
  above is a refusal, and so is a name that two rows carry. A table
  that carries no `key<k>` name at all (one written from python
  without `keys=`, for example) is taken in the fixed order of the
  table above, row k as header number k, and the writer says so in
  one line on stderr. A table in which some rows are named and
  others are not is refused, in one sentence that names the rows
  without a name. (Added 2026-12-05 23:20 MST, issue #288: the writer
  took the rows by position and only compared the names it found
  with the fixed order, so a named table in another order was
  refused, and a table with no names, or with some of them
  missing, was written by position without a word.) The `ns` and
  `dt` rows of a table given
  to the writer are derived as the reel's `hns` and `hdt` are, and
  the data wins: a row that states nothing (zero) or the value
  written is kept byte for byte, and a row that states another
  value is set to the sample count of the data and to the interval
  the reel is given (`hdt`, or `xhdt` under rev 2), or to zero when
  that does not fit the row's two bytes. With no interval given,
  the `dt` rows are the only statement of one and are kept. A file
  read and written back unchanged keeps its bytes, since the reader
  admits only `ns` rows of zero or of the file's count; a `dt` row
  that disagreed with the reel's interval is the one thing set.
  (Added 2026-12-01 14:26 MST, issue #160: the rows were written as given, so a
  cube windowed or resampled and written with the table of the full
  file gave a file the reader refuses for varying trace lengths.)
- **The binary reel header** always converts, in two layers.
  Every nonzero named field is carried on the RSF cube as a
  `segy_<name>=` key (`segy_lino=41`, `segy_mfeet=1`), plus
  `segy_rmajor=` and `segy_rminor=` always, zero or not, so a rev 0
  file comes back rev 0 (a fresh cube with no revision keys writes
  rev 1). And when the rowless ranges (3301-3500, 3533-3600) hold
  content, the whole 400-byte block additionally rides the cube as
  `segy_binhdr=`, the raw bytes in hex: vendors demonstrably store
  epoch times and private bookkeeping there, and carrying the block
  makes reel loss impossible by construction, the same rule the
  trace table follows. The writer starts from `segy_binhdr=` when
  present (zeros otherwise), then places every named field on its
  bytes, so an edited key wins over the carried block; `format`,
  `hns`, `hdt`, `ntext`, `ntraces`, and `traceoff` are derived on
  write (from the data, the axes, and what is actually written) and
  win over stale keys. The full block is additionally dumped, by
  name, to a text file when the user asks. There is no strict mode:
  with every trace byte in a row and the reel block carried
  verbatim, there is nothing left a read could drop.
- **The textual header and the extended textual records** are
  prose, dropped by default (the standing rule above: a converted
  dataset is complete without them). When the user names a
  destination they are dumped as ASCII text, decoded from EBCDIC
  (the IBM 3270 set of rev 1 Appendix F, python codec `cp037`) when
  the header is EBCDIC; the encoding seen is recorded as
  `segy_text=` (`ebcdic` or `ascii`). On write, a supplied text
  file is encoded back the same way, so dump-then-supply
  round-trips the bytes; with no text file the writer emits a fresh
  40-card header naming the tool and the cube, and `ntext=0`.

### Sample counts above 65535

Rev 0 and rev 1 state the samples of a trace in 16 bits, the reel
header's `hns` and each trace header's `ns`, so a writer clips the
count of a longer trace at 65535; rev 2 adds the 32-bit `xhns`
(row 30), and gabbro's writer uses it, with `hns` and the `ns` rows
at 0. The reader takes the samples of each trace from, in order:
`ns=` when it is given, `xhns` under rev 2, `hns`, and the first
trace's `ns` row. A count of 65535 may be clipped, so:

- an `ns` row of 65535 agrees with any length above 65535, as one of
  0 does, since 16 bits cannot say more;
- a count (`hns` or an `ns` row) equal to the low 16 bits of a length
  above 65535, the length modulo 65536, agrees with it too: some
  writers wrap a longer count where rev 0 and rev 1 writers clip it
  (70,000 samples stated as 4,464). The read says so in one line
  on stderr, naming where the wrapped count was and the length read;
- `ns=` (the converter's parameter) gives the length a file cannot
  state. A stated count of 65535 or 0 agrees with it; any other count
  that differs is the file's own statement, and the read is refused,
  naming both. With `ns=` the file must be whole records of that
  length, or it is refused;
- a count of 65535 that does not lay the file out in whole records is
  refused with a line that says the count is the most 16 bits hold,
  that rev 0 and rev 1 writers clip a longer trace's count there, and
  to give `ns=`;
- in a file read as 65535 with no `ns=`, every `ns` row must say the
  same, all 65535 or all 0: a file of longer traces whose size happens
  to be whole records of 65535 puts sample bytes where the reader
  looks for the next header, and they can read 0, which on its own
  would be admitted.

The length is never guessed from the size: the size of an hour of
336 traces of 1,800,000 samples is also whole records of 147 other
pairs of trace count and length above 65535, three of them whole
seconds at 2 ms. It is the record's length over its interval, from
the survey's notes or the original field files (a SEG-D file states
it in its own headers). An `ns=` that is wrong but still divides the
file into whole records (two traces read as one, say) cannot be
told from the file and reads wrong, so it is the user's to get
right.

A file read with `ns=` and written back is rev 2: `xhns` holds the
length and `hns` and the `ns` rows are 0, the way the writer states a
count that does not fit 16 bits, so it reads back with nothing given;
the 65535 of the original is not kept, so that round trip is not
byte-identical.

(Added 2026-12-18 17:24 MST: a rev 2 file stating its length in `xhns`
whose 16-bit counts held the length's low bits, not 65535, was
refused as traces of varying length, and a rev 1 file of the same
counts refused the `ns=` that gave the length. A wrapped count now
agrees with the length, and the refusal of a file that is not whole
records of its stated count names `ns=` as the way to give a longer
length.)

(Added 2026-12-15 22:23 MST, issue #502: a file of traces longer than 65535 samples,
its counts clipped, was refused as "truncated, or its traces vary in
length", with no way to give the length; a rev 2 file stating the
length in `xhns` was refused for the 65535 its traces still carried;
and one whose size happened to be whole records of 65535 could be
read wrong with no word, when the bytes taken for a header's count
read 0.)

### Reading part of a file

A read takes the whole file unless the converter is given a part of
it, by trace number or by time; then only the trace blocks of that
part are read, headers and samples, and nothing else of the file.
Every trace block of a file the reader takes is of one length (it
refuses traces that vary in length, below), so trace $i$, counted
from 0, starts at byte

$$3600 + 3200\thinspace n_x + i\thinspace(240 + n_s\thinspace b),$$

with $n_x$ the extended textual records, $n_s$ the samples of a
trace and $b$ the bytes of a sample (or at the rev 2 `traceoff` in
place of the first two terms), and no header has to be walked to
find it.

- **By number:** `f2=` and `n2=`, as `gbwindow` names them: the first
  trace, from 0 and from the end when negative, and the count, to the
  last trace when unset. Axis 2 of the cube and of the header table
  start at `f2` (`o2 = f2`), so a trace keeps the number it has in the
  file. An `f2=` that names no trace, an `n2=` below 1, and a range
  that runs past the last trace are refused with the file's trace
  count.
- **By time:** `start=` and `end=`, instants of UTC written as
  `epoch<i>` is (rsf-v1.md, absolute time). The traces whose recorded
  times put samples in the window are found by bisection on their
  start times, read, and joined into one trace of the samples at or
  after `start=` and before `end=`, on the grid of the first trace
  read; `epoch1` is its first sample's time, `o1` is 0, and axis 2 is
  that one trace. The header table holds the traces read, its axis 2
  from the first of them.

The checks on a part read are of the traces read: their `ns` rows,
as the whole read checks every trace's (sample counts above 65535,
above), so a trace outside the part that states another length no
longer refuses the read.

#### Time windows

A trace's recorded time is its year, day of year, hour, minute and
second (bytes 157 to 166), whole seconds; rev 2's nanoseconds to add
are in the additional trace headers, which are refused. The time
basis code (bytes 167 to 168, or under rev 2 the reel's 3511 to 3512
when the trace's is 0) says what clock: 4 is UTC and is read as it
is, 2 (GMT) is read as UTC, and 5 (GPS) is read less the leap seconds
UTC took since 6 January 1980, from the table the SEG-D reader holds
(segd-v1.md), 18 s since 2017. The time is taken as the time of the
trace's first sample. A time window is refused, naming the trace:

- for a time basis of 1 (local, which names no zone), 3 (other,
  explained only in a textual stanza), 0 with none in the reel, or a
  code no revision defines;
- for a year of two digits or fewer (rev 0 allowed them; the century
  is not guessed), and a day, hour, minute or second outside its
  range;
- for a delay recording time (`delrt`) that is not 0: the standard
  does not say whether the recorded time is of the first sample or of
  time zero, so neither is guessed;
- where the window starts before the file's first sample or ends
  after its last, or holds no sample of the grid;
- where a trace read starts more than half a sample from the end of
  the one before, a gap or an overlap, said in seconds and samples
  with the traces named: filling a gap would invent samples; and
  where a trace drifts more than half a sample from the grid of the
  first trace read;
- where a neighbour of the traces read overlaps them, since the file
  then holds a second series at those times, as a file of channels
  interleaved does, and where the start times the bisection read go
  back in time;
- where the traces read state two trace identification codes
  (`trid`, the component), or a `dt` row other than the interval the
  window is read at.

The reader cannot tell more of "one channel" than that: receiver
positions (`gx`, `gy`, `gelev`) that differ among the traces read are
said in one line and the traces are joined, since a node may write
its GPS fix of each trace, and the header table keeps each trace's.

(Added 2026-12-17 10:46 MST, found by the WA DNR check of
blast-labels-v1.md sect. 5, PR #499: the nodes' files are one channel
each of one-minute traces over weeks, 0.9 to 4.5 GB, and a read took
the whole file, so cutting 90 s of 144 nodes meant converting about
600 GB to keep three traces of each, and the check cut them outside
gabbro. Read by time, the 90 s of one node's 4.35 GB file took 0.08
to 0.12 s on waveform, and three nodes' came out equal, sample for
sample and in `epoch1`, to that cutter's record.)

### Refusals

Before any output exists, the reader refuses, by name:

- a `format` code this table refuses, or code 0, or one not in the
  table;
- varying trace lengths (`fixlen=0` and a trace whose `ns` differs
  from the reel header's): RSF is a hypercube; window the file by
  byte range upstream or fix its headers first;
- rev 2 additional trace headers (`maxtrh` nonzero) and data
  trailers (`ntrailer` nonzero), in a file that declares rev 2:
  not yet implemented, stated as such rather than skipped (under
  rev 0 and rev 1 those bytes are vendor content, carried, and
  refuse nothing);
- a truncated file: a last trace shorter than its header promises;
- a count of 65535 that does not lay the file out in whole records,
  an `ns=` that does not, an `ns=` against a stated count other than
  65535 or 0, and, in a file read as 65535, `ns` rows that do not all
  say the same (sample counts above 65535, above);
- a part that is not in the file, and a time window the recorded
  times cannot place (reading part of a file and time windows,
  above).

The writer refuses value overflow on narrow formats (the table
above), NaN and infinity under code 1, a header table whose trace
count disagrees with the cube, a table row named outside the
trace header table, a `d1` that is zero or negative (the file it
would make reads back as "no sample interval"), and an `hdr=` that
names the input or the output cube (the table is its own file).

### SU files

An SU file is the trace layout above with the 3,600-byte reel
header absent, native endianness, and 4-byte native floats as the
only sample format (the published SU format description, Stockwell,
1999, in the Reference list below). The
conversion rules specialize as follows:

- The sample count comes from the `ns` row of the first trace
  header; every trace must agree (varying lengths refuse, as
  above). The byte order is settled by which reading of `ns`
  divides the file into whole trace records; when both do (fifteen
  sample counts collide at every trace count, 2048 among them, and
  576 at some count), the second trace decides: the order under
  which its `ns` equals the first trace's and its `tracl` does not
  go backwards is taken, and a tie that survives that (a one-trace
  file, or one where both or neither reading passes) is refused
  until `endian=` forces the choice. The order read is
  recorded on the RSF cube as `su_endian=`, and the writer honours
  it (host order for a fresh cube), so the round trip is
  byte-identical.
- The trace header table convention applies unchanged: rows are
  the table above, including rows 72-92, whose bytes SU tools may
  use for their own local values; an int32 row carries any such
  bytes losslessly, and the write-back is byte-exact either way.
- The sample interval is the uniform `dt` row (microseconds,
  unsigned, so 40000 is 40 ms); `delrt` and `tscal` give `o1` as
  above. A file whose `dt` rows are zero or disagree needs `d1=`.
  On write, `dt` is an unsigned two-byte row and SU has no wider
  field, so a `d1` whose microsecond count is not a whole number
  from 1 to 65535 is refused by name, never written as 0.
- Writing SU takes float data only (`native_float`); run `dd`
  first for anything else. There is no reel header to carry, so
  `segy_` keys are ignored and no text dump applies.

Reading produces a 2-D cube: axis 1 the trace samples (`n1 = ns`,
`d1` the sample interval in seconds, `d1 = hdt * 1e-6` for time
data, `o1 = delrt * 1e-3` when every trace agrees on `delrt`, else
`o1 = 0` and the delays stay in the header table; `label1="Time"`,
`unit1="s"`), axis 2 the traces in file order (`n2` = trace count,
`d2=1`, `o2=0`, `label2="Trace"`). Reshaping into gathers is
downstream work on the header table, not the converter's. Writing
accepts any cube and writes its traces in axis order,
`ns = n1`, `hdt = round(d1 * 1e6)`; a `d1` whose microsecond count
does not fit `hdt`'s two bytes moves to `xhdt` (a rev 2 field, so
this promotes the file to rev 2 and the writer says so).

## Revisions

The SEG publishes the format revisions (rev 0 of 1975, rev 1 of
2002, rev 2 of 2017, rev 2.1 of 2023) at
https://seg.org/Publications/SEG-Technical-Standards/. The reader
must eventually identify and read every revision, keying on the
revision code in the binary reel header (a rev 1 addition; its
absence or zero means rev 0). Rev 1 is the most commonly used
revision in circulation and is the primary read and write target;
rev 0 files are read as the layout above; rev 2 and 2.1 are read
targets after rev 1. The writer defaults to rev 1.

A writer on a little-endian machine that stored the rev 1 revision
field as one 16-bit number left the two bytes in the wrong order:
rev 1.0 as the bytes 0, 1 and rev 2.0 as the bytes 0, 2. The reader
takes those two pairs as revision 1.0 and 2.0; no revision 0.1 or
0.2 was published, so no true revision is read differently, and the
bytes 0, 0 stay rev 0. The `segy_rmajor=` and `segy_rminor=` keys
carry the bytes as read, so the file is written back with the same
two bytes. (Added 2026-12-01 14:23 MST, issue #162: the pair was
tested as a major above 2 with a minor of at most 2, which neither
swapped pair meets, so both read as revision 0.1 and 0.2.)

## Open items

- Parameter names for the opt-in text header and binary header dumps
  are not fixed yet; they follow `gabbro.tool/1` once the reader
  exists.
- Rev 2 additional trace headers and data trailer stanzas are
  refused, not read (see the refusals above); support is an open
  item awaiting a real file that carries them.
- SU conversion is specified in the SU files section of the
  conversion rules above; the open question of whether any SU tool
  population uses bytes 181-240 in a way worth naming (beyond the
  int32 rows that already carry them losslessly) waits on real
  files.

## Reference

Barry, R.M., Cavers, D.A., and Kneale, C.W., 1975, Recommended
standards for digital tape formats: Geophysics, v. 40, p. 344-352.

Norris, M.W., and Faichney, A.K., eds., 2002, SEG Y rev 1 Data
Exchange format: Society of Exploration Geophysicists, Technical
Standards Committee, May 2002. Sect. 7.1, Table 3 is the trace
header, Table 2 the binary reel header, Appendix E the data word
formats (the IBM float definition), and Appendix F the EBCDIC and
ASCII codes; the document is published on the SEG technical
standards page below.

Hagelund, R., and Levin, S.A., eds., 2017, SEG-Y_r2.0: SEG-Y
revision 2.0 Data Exchange format: Society of Exploration
Geophysicists, Technical Standards Committee, January 2017. Table
2 carries the rev 2 binary reel header extensions read here; the
additional trace headers and data trailers it defines are refused,
not read (see Open items).

Stockwell, J. W., Jr., 1999, The CWP/SU: Seismic Un*x package:
Computers & Geosciences, v. 25, no. 4, p. 415-419,
doi:10.1016/S0098-3004(98)00145-9. The published description of the
SU trace format the SU files section above implements: the SEG-Y
trace layout with no reel header, native byte order, and 4-byte
floats; no SU source was consulted
(`docs/design/su-license-audit.md`).

SEG Technical Standards (rev 1, rev 2, rev 2.1 documents):
https://seg.org/Publications/SEG-Technical-Standards/

USGS Open-File Report 03-402, Seismic Data Format (SEG-Y Format):
https://pubs.usgs.gov/of/2003/of03-402/html/segy.htm
