# Formats: what is read and written, and bringing in data of our own

Updated 2027-01-01 13:50 MST

This page says which file formats gabbro reads and writes, with which
tool or python module, and which it does not read. It then walks the
ways in: SEG-Y with its trace headers, by hand and inside a flow;
miniSEED; SAC from python; and, for every other format, a reader of
our own and `rsf.create`. It needs a built checkout
([getting started](../getting-started.md), Build) and a python 3 with
numpy. The page makes every file it uses, and each is a few
kilobytes.

## What is read and what is not

| format | read | written | with | the full description |
|---|---|---|---|---|
| RSF (a Madagascar `.rsf` file reads as it is) | yes | yes | every tool, and `gabbro.io.rsf` from python | [the data model](data-model.md), [the RSF specification](../specs/rsf-v1.md) |
| SEG-Y | yes | yes | `gbconvert`, and `gabbro.io.segy` | [`gbconvert`](../tools/convert.md), [the SEG-Y specification](../specs/segy-v1.md) |
| SU | yes | yes | `gbconvert`, and `gabbro.io.su` | the same two pages |
| zarr, version 3 | yes | yes | `gbconvert`, and `gabbro.io.zarr_store`; both need the `zarr` python package | [the chunked store](../specs/chunkstore-v1.md) |
| SAC | yes | yes | python only, `gabbro.io.sac`; there is no tool | [SAC, from python](#sac-from-python) below |
| miniSEED, versions 2 and 3 | yes | no | `gbconvert`, and `gabbro.io.mseed` | [miniSEED](#miniseed-with-gbconvert) below, and `docs/specs/mseed-v1.md` in the repository |
| SEG-D, revisions 1, 2.0, 2.1, 3.0 and 3.1, demultiplexed (formats 8058, 8038, 8036; in revision 3 also 8080 and the little-endian 90xx) | yes | no | `gbconvert`, and `gabbro.io.segd` | [`gbconvert`](../tools/convert.md), and `docs/specs/segd-v1.md` in the repository |
| HDF5 of the first file layout (what the HDF5 library writes unless asked for its latest format, and MATLAB 7.3 MAT-files): datasets of whole numbers and IEEE floats, whole or in chunks, deflate and shuffle | yes | no | `gbconvert`, and `gabbro.io.hdf5` | [`gbconvert`](../tools/convert.md), and `docs/specs/hdf5-v1.md` in the repository |
| MATLAB level 5 MAT-files (what `save` writes by default): numbers, logicals, text, cell arrays and structs | yes | no | python only, `gabbro.io.mat5`; there is no tool | `docs/specs/mat5-v1.md` in the repository |
| full SEED volumes, with their control headers | no | no | | |
| HDF5 of the later layout, netCDF, and what is built on HDF5 as more than arrays (ASDF, PH5) | no | no | | |
| the DAS interrogator formats | no | no | | |
| SEG-2 | no | no | | |
| station metadata (StationXML, dataless SEED) | no | no | | |

The first nine rows are all there is. The other rows are the formats
most often asked about, and a format this table does not name is not
read either. For all of them the way in is a reader of our own, shown
[below](#a-format-gabbro-does-not-read).

The tools themselves read RSF and nothing else. SEG-Y, SU, zarr,
miniSEED, SEG-D and HDF5 become RSF through `gbconvert`, which has both ends of a
conversion named (`from=`, `to=`) and never guesses from a file name. `gbin` is
the one other tool that takes a zarr store, to describe it.

To follow along, from the root of a built checkout:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/formats && cd ~/gb-guide/formats
```

`gbconvert` writes four formats, and says so when asked for a fifth:

<!-- run: refuses -->
```sh
gbconvert from=rsf to=mseed day.rsf day.mseed
```

<!-- expect -->
```text
convert: to=mseed is not one of rsf, segy, su, or zarr
```

## SEG-Y with `gbconvert`

We have no SEG-Y file yet, so we write one: a small gather from
`gbmath`, six traces of 100 samples with offsets from 0.1 to 0.6 km on
axis 2, and one call that turns it into SEG-Y.

<!-- run -->
```sh
tx='sqrt(0.04+(x2/2)^2)'                # [s] traveltime at offset x2
arg="(pi*25*(x1-$tx))^2"                # ricker argument at 25 Hz
gbmath n1=100 d1=0.004 n2=6 d2=0.1 o2=0.1 label2=Offset unit2=km \
       result="(1-2*$arg)*exp(-$arg)" pack=y > gather.rsf
gbconvert from=rsf to=segy gather.rsf bare.sgy
wc -c bare.sgy
```

<!-- expect -->
```text
7440 bare.sgy
```

The file is the 3600 bytes of the two reel headers and, for each
trace, a 240-byte header and 100 four-byte samples:
$3600 + 6 \times (240 + 400) = 7440$. With nothing else said, the
writer writes big-endian, revision 1, IEEE floats, and builds the
least a trace header needs: the trace number, the sample count and
the sample interval.

### Reading: the data and the header table

<!-- run -->
```sh
gbconvert from=segy to=rsf bare.sgy line.rsf hdr=hdr.rsf pack=y
gbin line.rsf hdr.rsf
```

<!-- expect -->
```text
convert: bare.sgy: no byte-order constant in the reel header; read as big-endian, settled by the format code (endian= overrides)
line.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=100         d1=0.004       o1=0          label1="Time" unit1="s"
    n2=6           d2=1           o2=0          label2="Trace"
	600 elements 2400 bytes
hdr.rsf:
    in="stdin"
    esize=4 type=int form=native
    n1=92          d1=1           o1=0          label1="Header"
    n2=6           d2=1           o2=0          label2="Trace"
	552 elements 2208 bytes
```

One read gives two files.

- **The data**, `line.rsf`: samples on axis 1, the traces in file
  order on axis 2. Its sampling comes from the reel header. Axis 2
  is the trace number and nothing more: the offsets our gather had
  on it are gone, because a SEG-Y file has no place for an axis, only
  for trace headers. We come back to that below.
- **The trace headers**, `hdr.rsf`, where `hdr=` put them: an int
  file with one column of 92 header words per trace, so the words are
  on axis 1 and the traces on axis 2, in the order of the data. Each
  row has a name (`tracl`, `offset`, `sx`, `cdp`, ...), and the SEG-Y
  specification lists all 92 with their bytes.

`hdr=` is not optional. A read that names no table is refused, and
`hdr=none` is how we say that the headers are to be dropped. The named
fields of the binary reel header go onto the data file as `segy_`
keys, and the text header is dropped unless `text=` names a file for
it. The first line of the output is the reader saying how it settled
the byte order, which a file of revision 0 or 1 does not state;
`endian=` overrides it. `pack=y` writes each output as one
self-contained file; without it the binaries go under `GB_DATAPATH`
([getting started](../getting-started.md)).

### Looking at headers

`gbwindow rows=` picks rows of the table by name, and `gbdisfil`
prints them, here four values to a line so that each line is a trace:

<!-- run -->
```sh
gbwindow rows=tracl,offset,ns,dt hdr.rsf | gbdisfil number=4
```

<!-- expect -->
```text
   0:             1            0          100         4000
   4:             2            0          100         4000
   8:             3            0          100         4000
  12:             4            0          100         4000
  16:             5            0          100         4000
  20:             6            0          100         4000
```

The columns are the trace number, the offset, the sample count and
the sample interval in microseconds. The offsets are zero: nobody set
them. `gbattr` and `gbgraph` take the same pipe, for the range of a
header or a plot of it.

### Changing a header word, and writing SEG-Y with a table

The table is an ordinary RSF file, so python reads and writes it like
any other. Numpy puts the traces on its first axis and the rows on
its second, and the row names are the header keys `key1` to `key92`.
We set the offset of each trace to 100 m times its trace number:

<!-- run -->
```python
from gabbro.io import rsf

h    = rsf.open('hdr.rsf')
keys = {k: v for k, v in h.header.items() if k.startswith('key')}
row  = {name: int(k[3:]) - 1 for k, name in keys.items()}
tab  = h.array.copy()                                   # [trace, row]
tab[:, row['offset']] = 100 * tab[:, row['tracl']]      # [m]
with rsf.create('hdr-off.rsf', h.axes, dtype='int32', keys=keys,
                pack=True) as w:
    w.array[:] = tab
print(tab[:, row['offset']])
```

<!-- expect -->
```text
[100 200 300 400 500 600]
```

Writing SEG-Y with `hdr=` puts every row of the table back on its
bytes, and the writer finds the bytes of a row by the name of the
row. The names must therefore be passed on, which is what `keys=keys`
does above: `rsf.create` writes only the keys it is given, and a table
written without `keys=` has no names. The writer takes the rows of
such a table in the fixed order of the specification, `tracl` first,
and says so in one line on stderr; that is right only as long as the
rows are still in that order. A table that carries all its names may
have its rows in any order. One that carries some names and not
others is refused, in a sentence that names the rows without one. The
table must be whole, all 92 rows: one that `gbwindow` cut down is
refused.

<!-- run -->
```sh
gbconvert from=rsf to=segy line.rsf line.sgy hdr=hdr-off.rsf
```

`line.sgy` now stands for a file somebody handed us, with a geometry
in its headers.

### Computing with a header

`gbheadermath` evaluates an expression over the rows, by name, and
writes one value per trace. We read `line.sgy` and ask for the offset
in kilometres:

<!-- run -->
```sh
gbconvert from=segy to=rsf line.sgy line.rsf hdr=hdr.rsf pack=y
gbheadermath expr="offset/1000" hdr.rsf | gbdisfil
```

<!-- expect -->
```text
   0:           0.1          0.2          0.3          0.4          0.5
   5:           0.6
```

### IBM and IEEE floats

A SEG-Y file holds its samples as IBM floats (format code 1) or as
IEEE floats (code 5), among other codes. The reader takes both, and
most of the integer codes, and records the code it met as
`segy_format=` on the data. Reading IBM floats is exact. Writing them
is not, since for some values an IBM word holds fewer digits than a
four-byte IEEE float, so the writer writes IEEE unless the data was
read as IBM or `format=1` asks:

<!-- run -->
```sh
gbconvert from=rsf to=segy line.rsf ibm.sgy hdr=hdr.rsf format=1
gbconvert from=segy to=rsf ibm.sgy ibm.rsf hdr=none pack=y
gbadd scale=1,-1 line.rsf ibm.rsf | gbattr want=max
python3 -c "
from gabbro.io import rsf
for name in ('line.rsf', 'ibm.rsf'):
    print(name, 'segy_format', rsf.open(name).header['segy_format'])"
gbconvert from=rsf to=segy ibm.rsf again.sgy hdr=hdr.rsf
cmp ibm.sgy again.sgy && echo 'again.sgy is ibm.sgy, byte for byte'
```

<!-- output -->
```text
convert: ibm.sgy: no byte-order constant in the reel header; read as big-endian, settled by the format code (endian= overrides)
0.000000029802322
line.rsf segy_format 5
ibm.rsf segy_format 1
again.sgy is ibm.sgy, byte for byte
```
<!-- expect: line.rsf segy_format 5 -->
<!-- expect: ibm.rsf segy_format 1 -->
<!-- expect: again.sgy is ibm.sgy, byte for byte -->

The largest difference between the IEEE and the IBM samples is
$3 \times 10^{-8}$ here, on amplitudes up to 1. `ibm.rsf` remembers
that it was read as code 1, so writing it again needs no `format=`
and gives the first file back byte for byte.

SU goes the same way with `from=su` and `to=su`: the same traces and
the same 92-row table, no reel header, floats only. A zarr store goes
with `from=zarr` and `to=zarr`. [`gbconvert`](../tools/convert.md)
has an example of each.

## After a SEG-Y read: what is not there yet

Two things a reader coming from Madagascar will look for after this
read are not there.

### Offsets come from axis 2 or from a file, not from a header

`gbmutter`, `gbnmo`, `gbinmo`, `gbvelan` and `gbslant` take the offset
of a trace from axis 2 of the data, `o2` and `d2`, or from `x=`, a file
of one offset per trace. None of them reads the header table itself.
After a SEG-Y read axis 2 is the
trace number, as `gbin` showed above (`d2=1 o2=0 label2="Trace"`),
and the tools run on it as it is: the first `gbnmo` below takes the
six traces to be at offsets 0, 1, and so on to 5. Each of the five
says so first, in one line on stderr, whenever axis 2 is labeled
`Trace` and has no unit, which is how the reader leaves it. The line
changes nothing else: the tool exits 0 and writes what it would have
written.

The way that works today is to put the offsets on axis 2 ourselves,
with `gbput`, from what the table says: `gbheadermath` printed 0.1,
0.2, and so on, so the first offset is 0.1 km and the step is 0.1 km.
We correct the moveout at 2 km/s both ways and take the mean of the
traces; an event that came out flat keeps its amplitude, near 1:

<!-- run -->
```sh
gbnmo v=2 < line.rsf | gbstack axis=2 | gbattr want=max
gbput o2=0.1 d2=0.1 label2=Offset unit2=km < line.rsf > shot.rsf pack=y
gbnmo v=2 < shot.rsf | gbstack axis=2 | gbattr want=max
```

<!-- output -->
```text
nmo: axis 2 of the input is a trace number (label2="Trace", no unit2), and its o2 and d2 are taken for the offsets as they are; put the offsets on it first: gbput o2= d2= label2=Offset unit2=
0.1563528
0.9546316
```
<!-- expect: nmo: axis 2 of the input is a trace number (label2="Trace", no unit2) -->
<!-- expect: gbput o2= d2= label2=Offset unit2= -->
<!-- expect: 0.15 -->
<!-- expect: 0.95 -->

The first number is the wrong answer, and the line before it is what
says so. The second `gbnmo` has nothing to say: `gbput` gave the axis
its offsets and, with `label2=` and `unit2=`, their name. This
route covers a regular spread, one origin and one step.

The other route takes the offsets from the table as they are, regular
or not. `gbheadermath` writes one value per trace, and that file is
what `x=` takes, in all five tools and in `gbdispersion`: one offset
per trace, float or double, in place of `o2` and `d2`. A file whose
count is not `n2` is refused, naming both counts (`gbdispersion` on a
volume of gathers also takes a row of offsets per gather), and with
`x=` the line about the trace number is not said:

<!-- run -->
```sh
gbheadermath expr="offset/1000" hdr.rsf > off.rsf pack=y
gbnmo v=2 x=off.rsf < line.rsf | gbstack axis=2 | gbattr want=max
```

<!-- output -->
```text
0.9546316
```
<!-- expect: 0.95 -->

### Sorting and windowing traces by a header

There is no tool that sorts traces by a header value, keeps the
traces whose header is in a range, or bins them by one. `gbsort` sorts
sample values, and `gbwindow` selects traces by position. In python it is
one index, applied to the data and to the table alike. We keep the
offsets up to 400 m, the farthest first:

<!-- run -->
```python
import numpy as np
from gabbro.io import rsf

d, h = rsf.open('line.rsf'), rsf.open('hdr.rsf')
row  = {v: int(k[3:]) - 1 for k, v in h.header.items()
        if k.startswith('key')}
off  = h.array[:, row['offset']]                # [m] one per trace
idx  = np.argsort(-off)                         # the farthest first
idx  = idx[off[idx] <= 400]                     # and none past 400 m
for src, name in ((d, 'far.rsf'), (h, 'far-hdr.rsf')):
    axes = [src.axes[0], rsf.Axis(n=len(idx), label='Trace')]
    keys = {k: v for k, v in src.header.items()
            if k.startswith(('key', 'segy_'))}
    with rsf.create(name, axes, dtype=src.dtype, keys=keys,
                    pack=True) as w:
        w.array[:] = src.array[idx]
```

<!-- run -->
```sh
gbheadermath expr=offset far-hdr.rsf | gbdisfil
```

<!-- expect -->
```text
   0:           400          300          200          100
```

### Station and source coordinates from a table

*Added 2026-12-18 17:16 MST.* A survey's positions often come as a table
beside the records, not in their headers. `gbgeometry` reads a CSV
table of stations (and with `src=` one of sources), each row a name
and x, y and z, fits a line through the stations, and writes each
point's distance along and across it, the distance from every source
to every station (`distout=`), and, given the header table of the
read (`hdr=`) and the rows that name each trace's source and station
(`skey=`, `rkey=`), the table with `sx`, `sy`, `gx`, `gy`, `selev`,
`gelev` and `offset` filled (`hdrout=`):

```sh
gbgeometry src=shots.csv distout=dist.rsf \
    hdr=hdr.rsf skey=ep rkey=tracf hdrout=hdr_geom.rsf nodes.csv nodes.rsf
```

### Coordinates in another reference system

Without `epsg=`, `gbgeometry` takes the tables' x and y as metres in a
projected frame (a UTM zone, a national grid) as they stand, and needs
nothing beyond numpy. With `epsg=` it reads them in that EPSG system,
4326 for longitude and latitude among them, and projects them into
`to=`, which must be a projected system in metres, since every
distance it writes is in metres; `to=` defaults to `epsg=` itself.
The projection is pyproj's, an optional extra of the package:

```sh
python3 -m pip install "gabbro[geo]"
gbgeometry epsg=4326 to=32635 nodes_lonlat.csv nodes.rsf
```

The EPSG code of a projected system is in the survey's report or the
spreadsheet's metadata; epsg.io finds one by name or by place, and the
UTM zone of a longitude $\lambda$ (degrees east) is
$\lfloor (\lambda + 180) / 6 \rfloor + 1$, EPSG 326 followed by the
zone in two digits north of the equator and 327 south of it.

Where `epsg=` and `to=` are on different datums (Old Hawaiian and
WGS 84, NAD27 and NAD83), going from one to the other is a
transformation, and PROJ often knows several for a pair, each of a
stated accuracy and some only through a grid of corrections that is
installed apart from pyproj. `gbgeometry` takes one transformation
for every position, stations and sources alike: the most accurate
PROJ knows for the extent of the two tables. It writes its name and
its accuracy in metres (`"unknown"` where PROJ states none) as
`transformation` and `transformation_accuracy` in every output's
header, and says them in one line on stderr. A projection on one
datum, 4326 into a WGS 84 UTM zone, is a transformation of accuracy
0.

When that transformation needs a grid PROJ does not have, the run is
refused and the line names the grid. The same command would
otherwise give positions metres apart on two machines, one with the
grid and one without: 9.5 m apart for two stations on Kilauea in Old
Hawaiian, taken through a transformation accurate to 2 m on one and
to 38 m on the other.
Fetch the grid once, or let PROJ fetch what it needs as it goes, and
run again:

```sh
pyproj sync --file us_noaa_hawaii.tif
PROJ_NETWORK=ON gbgeometry epsg=4135 to=32605 nodes.csv nodes.rsf
```

## The same read inside a flow

In a flow the read is a task, and so is everything that uses its two
files. We give the flow a directory of its own and save this there as
`flow.py`:

<!-- run -->
```sh
mkdir -p flow && cp line.sgy flow/ && cd flow
```

<!-- file: flow.py -->
```python
from gabbro import tools as T
from gabbro.flow import Task, resolve


def build(f):
    f.tool(resolve('convert'))
    f.tool(resolve('headermath'))
    line = f.add(Task(name='line', tool='convert', inputs=['line.sgy'],
                      output='line.rsf',
                      params={'from': 'segy', 'to': 'rsf',
                              'hdr': 'hdr.rsf'}))
    f.add(Task(name='offset', tool='headermath',
               inputs=[line.output, 'hdr.rsf'], output='offset.rsf',
               params={'expr': 'offset/1000', 'input': 'hdr.rsf'}))
    f.run('nmo.rsf', inputs=[line],
          pipeline=[T.put(o2=0.1, d2=0.1, label2='Offset', unit2='km'),
                    T.nmo(v=2)])
```

<!-- run -->
```sh
gb plan
gb run
```

<!-- output -->
```text
run   line    this task has not run before
run   offset  upstream line will rebuild
run   nmo     upstream line will rebuild
3 of 3 task(s) would run
local pool: 12 cpus (14 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
```
<!-- expect: 3 of 3 task(s) would run -->
<!-- expect: 3 task(s) ran, 0 up to date -->

<!-- run -->
```sh
gbdisfil offset.rsf
ls
cd ..                                   # back to the page's directory
```

<!-- expect -->
```text
   0:           0.1          0.2          0.3          0.4          0.5
   5:           0.6
flow.py
hdr.rsf
line.rsf
line.rsf.prov.json
line.sgy
nmo.rsf
nmo.rsf.prov.json
offset.rsf
offset.rsf.prov.json
```

- **The read** is a plain task, a `Task` with its tool registered by
  `f.tool(resolve(...))`, and not a pipeline stage: `gbconvert` reads
  and writes named files, never a pipe. Its output is the data. The
  table is a second file, which the task writes because `hdr=` names
  it. The engine keeps no record for it (there is no
  `hdr.rsf.prov.json`), `gb clean` leaves it, and `gb repro` names it
  as a side output it does not compare.
- **The data** goes on as any file does: the `nmo` task lists the
  read among its inputs and runs a pipeline on it.
- **The table** is read by a plain task too. `offset` lists the data,
  so that it runs after the read, and the table, so that a change to
  the table reruns it; `input=`, which every tool has, makes
  `gbheadermath` read the table and not the data. A pipeline stage
  does not take `input=`, which is why `offset` is not a pipeline:
  `gb plan` answers
  `headermath: input= is a universal option the engine sets in a pipeline; list the file in inputs= instead`.

One warning, a known defect (issue 232): never list a second file in
the `inputs=` of a pipeline whose first tool reads one input, unless a
parameter of a stage names that file, because the first stage is
handed every input that no parameter names, takes the second one for
its output, and overwrites it.

## miniSEED with `gbconvert`

A miniSEED file is a sequence of records, each a header and a few
hundred to a few thousand samples of one channel. `gbconvert
from=mseed` reads records of version 2 and version 3, with their
samples as 16- or 32-bit integers, 4- or 8-byte floats, or Steim-1 or
Steim-2 compressed, in either byte order. We write a small file
ourselves, two channels of two records each, so that we can see what
is in one: a 48-byte header, blockette 1000, which states the
encoding and the record length, and the samples from byte 64.

<!-- run -->
```python
import struct
import numpy as np


def record(seq, cha, second, x):
    '''a 512-byte miniSEED 2 record of int32 samples at 100 sps.'''
    head  = struct.pack('>6s2s5s2s3s2sHHBBBBHHhhBBBBiHH', b'%06d' % seq,
                        b'D ', b'N01  ', b'00', cha, b'XX', 2026, 337,
                        18, 0, second, 0, 0, x.size, 100, 1, 0, 0, 0, 1,
                        0, 64, 48)
    b1000 = struct.pack('>HHBBBB', 1000, 0, 3, 1, 9, 0)
    rec   = head + b1000 + bytes(8) + x.astype('>i4').tobytes()
    return rec.ljust(512, b'\0')


t = np.arange(200) / 100                                # [s] 100 sps
x = np.round(1000 * np.sin(2 * np.pi * 2 * t)).astype(np.int32)
with open('day.mseed', 'wb') as f:
    for k, cha in enumerate((b'HHZ', b'HHN')):
        f.write(record(2 * k + 1, cha, 0, x[:100]))
        f.write(record(2 * k + 2, cha, 1, x[100:]))
with open('gap.mseed', 'wb') as f:
    f.write(record(1, b'HHZ', 0, x[:100]))
    f.write(record(2, b'HHZ', 2, x[100:]))
```

Day 337 of 2026 is 3 December. A read takes no table and no option:

<!-- run -->
```sh
gbconvert from=mseed to=rsf day.mseed day.rsf pack=y
gbin day.rsf
```

<!-- expect -->
```text
day.rsf:
    in="stdin"
    esize=4 type=int form=native
    n1=200         d1=0.01        o1=0          label1="Time" unit1="s"
    n2=2           d2=1           o2=0          label2="Channel"
    epoch1="2026-12-03T18:00:00.000000000Z"
    mseed_ids="XX.N01.00.HHN,XX.N01.00.HHZ"
	400 elements 1600 bytes
```

- **Time** is axis 1: `d1` is the sample interval and `o1` is 0,
  because the time of the first sample is `epoch1`, in UTC, by the
  convention of [the last section](#a-format-gabbro-does-not-read).
- **The channels** are axis 2, one trace each, in the order of their
  ids (`NET.STA.LOC.CHA`), which `mseed_ids` lists. Channels share the
  axis only when they have one sample interval, one first sample and
  one length; a file whose channels differ is refused by name, and
  `channel=` picks the ones to convert, `channel=XX.N01.00.HHZ` or
  `channel=*.HHZ`.
- **The samples** keep their type: integers stay integers, so most
  tools want a `gbdd type=float` first.

The records of a channel are joined only where each starts within
half a sample of the end of the one before. `gap.mseed` has a second
of nothing between its two records, and is refused:

<!-- run: refuses -->
```sh
gbconvert from=mseed to=rsf gap.mseed gap.rsf
```

<!-- expect -->
```text
convert: gap.mseed: XX.N01.00.HHZ is not one continuous series: a gap of 1 s (100 samples) before the record that starts at 2026-12-03T18:00:02.000000000Z; records are joined only where each starts within half a sample of the end of the one before (fill= writes a value into the samples of a gap), and gabbro.io.mseed.read returns the pieces
```

`fill=` joins across a gap instead: the samples of the gap, counted
from the end of the record before to the nearest sample, take the
value it names, so the channel comes out as one regular trace. The
header lists the gaps in `mseed_gaps`, each as its first sample on
axis 1, the count, and the channel (`100+100@XX.N01.00.HHZ` is
samples 100 to 199), and `mseed_fill` gives the value, so the filled
samples can be told apart. A value integers do not hold, such as
`nan`, makes the samples float64. An overlap is refused with or
without `fill=`.

<!-- run -->
```sh
gbconvert from=mseed to=rsf gap.mseed filled.rsf fill=0 pack=y
gbin filled.rsf
```

<!-- expect -->
```text
convert: gap.mseed: 1 gap of XX.N01.00.HHZ, 100 samples, filled with 0 as fill= asks; mseed_gaps lists them
    n1=300         d1=0.01        o1=0          label1="Time" unit1="s"
    mseed_fill=0
    mseed_gaps="100+100@XX.N01.00.HHZ"
```

An overlap is refused the same way. From python, `gabbro.io.mseed`
returns each continuous piece as its own series, and what to do
with a gap is then ours to say (`mseed.read('gap.mseed', fill=0)`
joins it as `fill=` does, with the gaps in `tr.gaps`):

<!-- run -->
```python
from gabbro.io import mseed

for tr in mseed.read('gap.mseed'):
    print(tr.id, tr.start, tr.d, tr.data.size)
```

<!-- expect -->
```text
XX.N01.00.HHZ 2026-12-03T18:00:00.000000000 0.01 100
XX.N01.00.HHZ 2026-12-03T18:00:02.000000000 0.01 100
```

Nothing writes miniSEED, and a full SEED volume, with its control
headers, is refused. The full description, with every refusal, is
`docs/specs/mseed-v1.md` in the repository.

## SAC, from python

`gabbro.io.sac` reads and writes the evenly sampled SAC time series,
one trace per file, in either byte order, with header version 6 or 7.
It refuses spectral, unevenly sampled and XY files. There is no
command-line tool for it, and `gbconvert` does not know the name.
`sac.read` returns the samples and the header values that are set, by
their SAC names; `sac.write` takes the samples, the sample interval
and any of those names. We write a small file, read it back, and put
it in an RSF file:

<!-- run -->
```python
import numpy as np
import gabbro.io.sac as sac
from gabbro.io import rsf

## a small file to read: 2 Hz, 50 samples at 100 samples per second
t = 0.01 * np.arange(50)                                # [s]
sac.write('N01.sac', np.sin(2 * np.pi * 2 * t), delta=0.01, b=0.0,
          kstnm='N01', kcmpnm='HHZ')

tr   = sac.read('N01.sac')
axes = [rsf.Axis(n=tr.data.size, d=tr.header['delta'], o=tr.header['b'],
                 label='Time', unit='s')]
keys = {'station': tr.header['kstnm'], 'channel': tr.header['kcmpnm']}
with rsf.create('N01.rsf', axes=axes, keys=keys, pack=True,
                history='# read from N01.sac by gabbro.io.sac') as w:
    w.array[:] = tr.data
print(tr.data.dtype, tr.data.shape)
print(sorted(tr.header))
print(tr.header['delta'])
```

<!-- expect -->
```text
float32 (50,)
['b', 'delta', 'depmax', 'depmen', 'depmin', 'e', 'iftype', 'iztype', 'kcmpnm', 'kstnm', 'leven', 'npts', 'nvhdr']
0.01
```

<!-- run -->
```sh
gbin N01.rsf
```

<!-- expect -->
```text
N01.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=50          d1=0.01        o1=0          label1="Time" unit1="s"
	50 elements 200 bytes
```

A SAC file of header version 6 holds its sample interval as a
four-byte float, and `sac.read` returns it as the shortest decimal
that names that float, so the 0.01 s we wrote reads back as 0.01 and
goes into the axis with no rounding of ours. `npts`,
`e` and the three `dep` values are computed by the writer from the
samples. One file is one trace: several stations become one cube when
their arrays are put together as (stations, samples), the array of
the next section. `help(gabbro.io.sac)` lists the header names, and
the full description is `docs/specs/sac-v1.md` in the repository.

## A format gabbro does not read

For a DAS file, netCDF or anything else in the lower rows of the
table, we read the file with a reader of our own choosing and
hand the array to `rsf.create`. Below, a numpy array stands for what
that reader returned: three stations of 200 samples.

<!-- run -->
```python
import numpy as np
from gabbro.io import rsf

rng  = np.random.default_rng(1)
data = rng.standard_normal((3, 200)).astype('float32')
dt   = 0.01                         # [s] sample interval
t0   = '2026-12-03T18:00:00Z'       # the first sample, UTC

axes = [rsf.Axis(n=200, d=dt, o=0.0, label='Time', unit='s'),
        rsf.Axis(n=3, d=1.0, o=0.0, label='Station')]
with rsf.create('rec.rsf', axes=axes, keys={'epoch1': t0}, pack=True,
                history='# read by our own reader') as w:
    w.array[:] = data
f = rsf.open('rec.rsf')
print(f.rsf_shape, f.shape, f.epochs[0])
```

<!-- expect -->
```text
(200, 3) (3, 200) 2026-12-03T18:00:00.000000000
```

<!-- run -->
```sh
gbin rec.rsf
```

<!-- expect -->
```text
rec.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=200         d1=0.01        o1=0          label1="Time" unit1="s"
    n2=3           d2=1           o2=0          label2="Station"
	600 elements 2400 bytes
```

What a seismic file needs in its header is all in that call:

- **The axes, in header order**, the fastest first: time is axis 1
  and is the *last* axis of the numpy array
  ([axis ordering](axis-ordering.md)).
- **For each axis** the sampling interval `d`, the origin `o` (the
  coordinate of the first sample), a label and a unit. The tools take
  times and offsets from these.
- **The absolute time of the record**, when there is one, as the key
  `epoch1`: the UTC time at which axis 1 reads zero, written
  `YYYY-MM-DDTHH:MM:SSZ`. `o1` stays in seconds from it, and the
  unit of the axis must be `s`. The python reader returns it as
  `f.epochs`, and the tools carry the key along.
- **Anything else worth keeping** (a station name, a channel) as keys
  of our own, one per value, and one `# ` line of history saying where
  the file came from.

A program that writes the RSF file itself, without our python package,
finds its rules in [the RSF specification](../specs/rsf-v1.md), in the
section on interchange conventions: two more element types
(`native_double`, `native_short`), the `epoch` key, a coordinate file
for an axis that is not regular, and how to write its own metadata and
history. That section names DASCore as a program that reads and
writes RSF from it; we have not tested that route for this page.

When the samples are already a flat binary file, there is nothing to
read: a header written by hand, with `in=` naming the binary, makes it
an RSF file. A file of big-endian floats takes
`data_format="xdr_float"`, and a text file of numbers
`data_format="ascii_float"`.

<!-- run -->
```sh
python3 -c "
import numpy as np
np.arange(12, dtype='float32').tofile('model.bin')"
cat > model.rsf <<'EOF'
n1=4 d1=10 o1=0 label1="Depth" unit1="m"
n2=3 d2=25 o2=0 label2="Distance" unit2="m"
data_format="native_float" esize=4 in="model.bin"
EOF
gbin model.rsf
gbdisfil model.rsf
```

<!-- expect -->
```text
model.rsf:
    in="model.bin"
    esize=4 type=float form=native
    n1=4           d1=10          o1=0          label1="Depth" unit1="m"
    n2=3           d2=25          o2=0          label2="Distance" unit2="m"
	12 elements 48 bytes
   0:             0            1            2            3            4
   5:             5            6            7            8            9
  10:            10           11
```

## Continuous and passive data

Continuous records come in by the routes above, as one cube with time
on axis 1 and the stations on axis 2, like `rec.rsf`. The tools that
window, select, transform, pick and invert them are among ours
(`gb list`). The correlator `gbxcorr`, with `gbhvsr`, `gbellipticity`
and `gbarraybeam`, is in a separate package, `gabbro-passive`,
which has its own build and its own manuals (`gbpassive doc xcorr`);
[the install page](../install.md) says where it is and how to build
it beside this one. `gbxcorr` does not
read time series: its inputs are windowed spectra as `gbfft1` writes
them, one complex file per component, with frequency on axis 1, the
receivers on axis 2 and the windows on axis 3. It never windows,
tapers or whitens a trace, so those steps come before it.
