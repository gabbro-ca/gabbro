# SEG-Y header convention (specification, in progress)

**Status:** draft. Design decision recorded 2026-09-05, ahead of the
Phase 6 `gabbro.io.segy` / `gabbro.io.su` / `gbconvert` work
(`PLAN.md` sect. 5.6). Byte layout and value descriptions follow the
published SEG-Y standard (Barry et al., 1975) as summarized in USGS
Open-File Report 03-402
(https://pubs.usgs.gov/of/2003/of03-402/html/segy.htm). Header
mnemonics are the published SEG / SU names; names and byte offsets
are facts (`PLAN.md` sect. 5.6). No segyio or obspy source was
consulted (`CLEANROOM.md`).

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
`key1..key4`, so the result is itself a header table. Expressions
go by the same names:

```sh
gbheadermath expr="hour*60+minute" hdr.rsf mins.rsf
```

The header number column below still matters as the fixed row
order every SEG-Y read produces (`year` is row 60: `f1=59 n1=4`
selects the same block by position), and as the byte-location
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
| 39 | 115-116 | `ns`     | number of samples in this trace |
| 40 | 117-118 | `dt`     | sample interval, microseconds, this trace |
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
| 65 | 167-168 | `timbas` | time basis code: 1 = local, 2 = GMT, 3 = other |
| 66 | 169-170 | `trwf`   | trace weighting factor, 2^-N volts for the least significant bit |
| 67 | 171-172 | `grnors` | geophone group number of roll switch position one |
| 68 | 173-174 | `grnofr` | geophone group number of trace one within original field record |
| 69 | 175-176 | `grnlof` | geophone group number of last trace within original field record |
| 70 | 177-178 | `gaps`   | gap size, total number of groups dropped |
| 71 | 179-180 | `otrav`  | overtravel associated with taper: 1 = down or behind, 2 = up or ahead |
|    | 181-240 |          | unassigned in this layout (rev 0); rev 1 and rev 2 assignments to be added when `gabbro.io.segy` lands |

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
| 6  | 3217-3218 | `hdt`    | sample interval, microseconds, this file (reel) |
| 7  | 3219-3220 | `dto`    | sample interval, microseconds, original field recording |
| 8  | 3221-3222 | `hns`    | number of samples per data trace, this file (reel) |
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
|    | 3261-3600 |          | unassigned in this layout (rev 0); rev 1 and rev 2 assignments to be added when `gabbro.io.segy` lands |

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

## Open items

- Rev 1 trace header assignments in bytes 181-240 (`cdpx`, `cdpy`,
  inline, crossline, shotpoint) and the rev 1/rev 2 binary header
  extensions (revision code, fixed-length flag, extended text
  headers) are deliberately absent above and must be added, from the
  SEG rev 1 and rev 2 documents, when `gabbro.io.segy` is written.
- Parameter names for the opt-in text header and binary header dumps
  are not fixed yet; they follow `gabbro.tool/1` once the reader
  exists.
- SU files are this trace layout with the 3,600-byte reel header
  absent and native endianness; the trace header table convention
  applies unchanged.

## Reference

Barry, R.M., Cavers, D.A., and Kneale, C.W., 1975, Recommended
standards for digital tape formats: Geophysics, v. 40, p. 344-352.

SEG Technical Standards (rev 1, rev 2, rev 2.1 documents):
https://seg.org/Publications/SEG-Technical-Standards/

USGS Open-File Report 03-402, Seismic Data Format (SEG-Y Format):
https://pubs.usgs.gov/of/2003/of03-402/html/segy.htm
