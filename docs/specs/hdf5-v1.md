# HDF5, the first file layout, read only: spec, v1

Updated 2026-12-30 01:18 MST

**Status: proposed 2026-12-30, not yet accepted.**
Written from the HDF5 File Format Specification Version 3.0 (The HDF
Group, read on 2026-12-29 and 2026-12-30 at
https://support.hdfgroup.org/documentation/hdf5/latest/_f_m_t3.html):
sections II.A (the superblock), III.A.1 (version 1 B-trees), III.B
(symbol table nodes), III.C (symbol table entries), III.D (local
heaps), IV.A.1.a (version 1 object headers), the header messages of
IV.A.2 named in sect. 4 below, and appendix A (the undefined address).
No reader's or library's source was consulted (`CLEANROOM.md`).

Three things beside that page were read as data, by running programs
as black boxes:

- files written by the HDF5 library 1.14.5 through h5py 3.15.1, to
  hold the reader to the library on layouts, types, filters and trees
  (two of them are the fixtures of `tests/io/hdf5`);
- `h5repack` 1.14.5, to find the rewrite of sect. 6;
- one hour of the Kylylahti ambient recordings (Fairdata,
  doi:10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe, CC BY 4.0), a
  MATLAB 7.3 MAT-file of 6.8 GB, on Wendian: sect. 7 gives what it
  showed. Every sample the reader took from it, all 994 by 900,000 of
  them, equals what the library reads. Nothing of it is in the
  repository.

## 1. What is read

HDF5 is a container: a file holds named arrays (datasets) in a tree
of groups, and the format has grown two generations of every
structure. `gabbro.io.hdf5` and `gbconvert from=hdf5` read the
first generation, which is what the HDF5 library writes unless it is
asked for its latest format, and what MATLAB writes as a version 7.3
MAT-file:

| part | read | not read |
|---|---|---|
| superblock | versions 0 and 1 | versions 2 and 3 |
| groups | symbol tables (a version 1 B-tree, symbol table nodes, a local heap) | links kept in the object header or in a fractal heap |
| object headers | version 1, with continuation blocks | version 2 |
| samples | whole numbers of 1, 2, 4 and 8 bytes, signed or not, and IEEE floating-point numbers of 2, 4 and 8 bytes, in either byte order | text, compound, enumerated, reference, variable-length, array, bit field, opaque, time and complex types |
| storage | compact (in the header), contiguous, and chunked under a version 1 B-tree | data layout version 4 (the later chunk indexes, virtual datasets), external files |
| filters | deflate (1) and shuffle (2) | fletcher32, szip, nbit, scaleoffset and every registered filter |
| attributes | numbers and fixed-length text, on datasets | variable-length text and every other type; attributes of groups |

A dataset whose type, storage or filter is in the right-hand column
is still listed, with the reason; reading it is refused with that
reason. An object that is neither a group nor a dataset, a symbolic
link, and an object with a version 2 header are left out, each with a
sentence in the file's notes. Nothing is written: there is no
`to=hdf5`.

**What is not yet read**, and could be from the same specification:
version 2 object headers, the fletcher32 filter, attributes of
groups. The later generation (superblock 2 and 3, fractal heaps,
version 2 B-trees, the chunk indexes of layout version 4) is a larger
piece of work that nothing here starts.

## 2. The file and the superblock

Every number in the file's structures is little-endian and unsigned.
Two sizes are set by the superblock and used throughout: O, the bytes
of an offset (an address in the file), and L, the bytes of a length.
2, 4 and 8 are read for each. An address with every bit set is the
undefined address: nothing is there.

The superblock begins with the 8 bytes `89 48 44 46 0d 0a 1a 0a`. It
is looked for at byte 0, then 512, 1024, 2048 and so on, doubling, to
the end of the file; whatever lies before it (a MATLAB header, sect.
7) is not HDF5's.

| bytes | field | read as |
|---|---|---|
| 8 | signature | as above |
| 1 | version of the superblock | 0 or 1 |
| 1, 1, 1, 1 | versions of the free space storage, the root group entry, a reserved byte, the shared header format | not read |
| 1 | size of offsets | O |
| 1 | size of lengths | L |
| 1 | reserved | |
| 2, 2 | group leaf node K, group internal node K | not read: a node states its own count |
| 4 | file consistency flags | not read |
| 2, 2 | version 1 only: indexed storage internal node K, reserved | not read |
| O | base address | compared with where the superblock is |
| O | address of the free space information | not read |
| O | end of file address | held to the file's size |
| O | driver information block address | not read |
| 2 O + 24 | the root group's symbol table entry (sect. 3) | its object header address |

**Addresses.** Every address in the file counts from the byte where
the superblock was found. The stated base address is that same byte in
a file the library wrote in place; where it differs, the superblock's
place is used, as the specification says of a file whose contents were
moved, and one note says so. The end of file address is the exception:
it counts from the start of the file (the specification calls it
absolute, and the Kylylahti file's equals its size with 512 bytes
ahead of the superblock).

**Refusals.**

- no signature at any of those bytes: `<file>: no HDF5 signature at
  byte 0, 512, 1024 or any doubling of it: the file is not an HDF5
  file (docs/specs/hdf5-v1.md sect. 2)`; a file that begins `MATLAB
  5.0 MAT-file` is named instead as a level 5 MAT-file, with the way
  out (`gabbro.io.mat5 reads it from python`, `docs/specs/mat5-v1.md`);
- superblock version 2 or 3: `its superblock is version 3, the layout
  HDF5 1.8 and later write when asked for the latest format; versions
  0 and 1 are read`, and sect. 6;
- a size of offsets or lengths that is not 2, 4 or 8;
- an end of file address past the file's size: `<file> is N bytes and
  its superblock says its data ends at byte M: the file is cut short,
  as a download that did not finish is`.

## 3. Groups and trees

**A symbol table entry** names one member of a group:

| bytes | field |
|---|---|
| O | offset of the member's name in the group's heap |
| O | address of the member's object header |
| 4 | cache type: 0 nothing, 1 a group (its B-tree and heap addresses follow), 2 a symbolic link |
| 4 | reserved |
| 16 | scratch space, by cache type |

The reader takes the name and the object header address, and passes a
symbolic link (cache type 2) with a note. What a member is comes from
its own object header, not from the cache type.

**A group** is an object header holding a symbol table message (sect.
4): the address of a B-tree and of a local heap. The heap begins
`HEAP`, a version byte, 3 reserved bytes, the size of its data
segment (L), the head of its free list (L) and the address of the
data segment (O); a name is the bytes at its offset in that segment up
to a zero byte.

**A version 1 B-tree node** begins `TREE`, then the node type (1
byte: 0 a group's, 1 a dataset's chunks), the level (1 byte, 0 for a
leaf), the entries used (2 bytes) and the addresses of the left and
right siblings (O each, not read). N entries are N child addresses
with N + 1 keys around them: key, child, key, child, and a last key.

- In a group's tree a key is L bytes (a heap offset, not read) and a
  child is the address of the next node down or, from a leaf, of a
  symbol table node: `SNOD`, a version byte, a reserved byte, the
  number of symbols (2 bytes), then that many symbol table entries.
- In a dataset's chunk tree a key is the bytes of the chunk as stored
  (4), its filter mask (4), and D + 1 offsets of 8 bytes each: the
  chunk's first index on each of the dataset's D axes, then a last
  one that is zero. A child is the address of the next node down or,
  from a leaf, of the chunk's bytes.

**The order of chunk keys.** The specification says the key before a
child is the least chunk under it and does not say how two chunks
compare. In every file read while this was written the keys of a node
are in the order of their indices with the first axis counting most
(checked on grids of chunks in one, two and three axes against the
library's reading, 600 random boxes). The reader uses that to read
only the branches a box can touch: a child is passed when the next
key is at or before the box's first chunk, or its own key is after the
last, and the first child of a node is never passed on its own key. A
node whose keys are out of that order ends the shortcut for the
dataset: its whole tree is walked instead. One chunk from the middle
of the Kylylahti hour is found through 3 of its tree's 2010 nodes, and
a minute of every trace through 38.

A tree that points at one node twice, and a node, heap or symbol
table node that does not begin with its four letters, are refused as
damage, with the byte.

## 4. Object headers and messages

**A version 1 object header** is 16 bytes (version 1, a reserved
byte, the number of messages in 2 bytes, a reference count in 4, the
size of the first block of messages in 4, 4 reserved), then messages.
Each message is its type (2 bytes), the size of its data (2), flags
(1), 3 reserved bytes, and the data, padded to a multiple of 8. A
continuation message gives the address (O) and length (L) of a
further block of messages; the count of messages covers every block.
Flag bit 1 says the message's data is elsewhere (shared): a dataset
whose shape, type or filters are shared is listed and not read.

The messages read, by type:

- **0x0001, dataspace.** Version 1: version, rank, flags, 5 reserved
  bytes, then the rank's sizes (L each). Version 2: version, rank,
  flags, a type byte (2 is null: no samples), then the sizes. A rank
  of 0 is one value.
- **0x0003, datatype.** A byte whose low half is the class and high
  half the version, 3 bytes of class bits, the size of a sample in
  bytes (4), then the class's properties.
  Class 0, whole numbers: bit 0 is the byte order (set: big-endian),
  bit 3 says signed; the properties are a bit offset (2 bytes) and a
  precision (2), which must be 0 and all the sample's bits.
  Class 1, floating-point: bit 0 is the byte order (bit 6 set is the
  VAX order, not read), bits 4 and 5 the mantissa's normalization, the
  second byte the sign's bit; the properties are a bit offset (2), a
  precision (2), the exponent's place and size (1 each), the
  mantissa's place and size (1 each) and the exponent bias (4). All
  of it must be the IEEE 754 layout of the size (2, 4 or 8 bytes).
  Class 3, fixed-length text, is read in attributes only.
- **0x0004 and 0x0005, fill value.** The value given to samples of a
  chunk that was never written: a size (4) and the value, at byte 0
  (type 0x0004), byte 4 (versions 1 and 2, when the defined byte is
  1) or byte 2 (version 3, when flag bit 5 is set). Without one such
  samples read as zero.
- **0x0008, data layout.** Version 3: version, class (0 compact, 1
  contiguous, 2 chunked), then for compact a size (2) and the samples;
  for contiguous an address (O) and a size (L); for chunked the rank
  plus one (1), the address of the chunk tree (O), the chunk's sizes
  (4 each) and the bytes of a sample (4). Versions 1 and 2: version,
  rank, class, 5 reserved bytes, the address (not for compact), the
  sizes (4 each), and for chunked the bytes of a sample last. An
  undefined address means nothing was written: every sample is the
  fill value.
- **0x000B, filter pipeline.** Version 1: version, the number of
  filters, 6 reserved bytes; version 2: version and the number. Each
  filter: its id (2), the length of its name (2; in version 2 only
  for ids of 256 and more), flags (2), the number of client values
  (2), the name (version 1: padded to a multiple of 8), the client
  values (4 each), and in version 1 four more bytes when their number
  is odd. A chunk went through the filters in order, each skipped
  where its bit of the chunk's filter mask is set; they are undone
  last first. Deflate is a zlib stream. Shuffle wrote every sample's
  first byte, then every second byte, and so on.
- **0x000C, attribute.** Versions 1 to 3: version, a flags byte
  (reserved in version 1), the sizes of the name, the datatype and
  the dataspace (2 each), in version 3 a character set byte, then
  the name, a datatype message, a dataspace message and the value;
  version 1 pads each of the first three to a multiple of 8. One
  number reads as a number, several as an array, text as `str`.
- **0x0010, continuation**, and **0x0011, symbol table** (the B-tree
  and heap addresses of a group, O each), as above.

A link info message (0x0002) marks a group of the later layout, and an
external file list (0x0007) a dataset whose samples are in other
files; both are named in the refusal. Every other message is passed.

**The samples.** A dataset's axes are in the order the file gives
them, the last one the fastest in storage. Compact samples are in the
header; contiguous ones are one run at an address, read through a
memory map; a chunked dataset is a grid of chunks of one size, each
stored full even where it overhangs the dataset's end. A chunk whose
bytes, once its filters are undone, are not the chunk's size, one that
does not inflate, and chunks whose stated sample size is not the
type's, are refused as damage.

## 5. To RSF

`gbconvert from=hdf5 to=rsf in.h5 out.rsf [dataset=name]` writes one
dataset.

- **Which.** `dataset=` names it by its path (`gather`,
  `group/name`). Unset, the file's one readable dataset is taken; a
  file with none or several is refused with every dataset's name,
  shape and type, or the reason it is not read.
- **Axes.** The dataset's last axis becomes axis 1, the one before it
  axis 2, and so on: RSF's axis 1 is the fastest, as HDF5's last is.
  MATLAB writes its arrays the other way round, so a MATLAB matrix of
  900000 by 994 is a dataset of 994 by 900000 and comes out as n1 =
  900000, n2 = 994, MATLAB's own order.
- **Sampling.** An HDF5 dataset states none. Every axis is written
  with d = 1, o = 0 and no label or unit, and one line on stderr says
  so each time: `convert: in.h5: dataset gather (float64) -> out.rsf
  (n1=900000 n2=994); the file states no sampling, so every axis is
  written with d=1 and o=0 and no label: set them with put`.
- **Type.** The samples keep their type where RSF has it: float32,
  float64, int32, int16 and uint8. Another type (int64, uint16,
  float16 and the rest) is refused, with the way through python:
  `dataset wide holds int64 samples, and an rsf file holds float32,
  float64, int32, int16 or uint8; read it in python with
  gabbro.io.hdf5 and write the type you choose`. No type is changed
  quietly.
- **Keys.** `hdf5_dataset` is the dataset's path, and
  `matlab_class` the text of a `MATLAB_class` attribute when the
  dataset has one.
- **Memory.** The dataset is written a piece at a time, each about
  64 MB, cut on chunk edges across the axis with the most chunks.
- A dataset of one value or of no samples has no cube to write, and
  more axes than RSF's nine are refused. `dataset=` with another
  `from=` is refused.

In python the same reader gives part of a dataset without the rest:

```python
from gabbro.io import hdf5

with hdf5.open('gather.mat') as f:
    d = f['gather']                     # shape (994, 900000), float64
    x = d.read([None, (0, 15000)])      # every trace, the first 60 s
```

## 6. A file of the later layout

A file whose superblock is version 2 or 3, or whose dataset has a
version 2 object header or a version 4 data layout, was written with
the library's latest format asked for. The library's own `h5repack`
writes it again in the first layout when it is told to store the
datasets anew, which any filter or layout option does:

```sh
h5repack -f GZIP=1 later.h5 first.h5    # every dataset in gzip chunks
h5repack -l CONTI later.h5 first.h5     # or every dataset whole
```

Both were run with `h5repack` 1.14.5 on a file written with
`libver='latest'`, and the result read here, sample for sample. A
plain `h5repack later.h5 first.h5` is not enough: it gave a
superblock of version 0 over datasets that kept their version 2
headers.

## 7. MATLAB 7.3 MAT-files

Read from the Kylylahti hour (written by MATLAB on Windows in 2017)
and nothing else, so this is one file's evidence:

- The file begins with 512 bytes that are not HDF5: 116 bytes of
  text (`MATLAB 7.3 MAT-file, Platform: PCWIN64, Created on: ...
  HDF5 schema 1.00 .`), 8 bytes of zero, the two bytes `00 02` and
  the letters `IM`. The superblock (version 0, offsets and lengths
  of 8 bytes) is at byte 512, and its base address says 512.
  `File.matlab` holds the text.
- A numeric matrix is one dataset in the root group under the
  variable's name, with the fixed-length text attribute
  `MATLAB_class` (`double`). Its axes are reversed from MATLAB's
  (sect. 5).
- The 900000 by 994 matrix of doubles is in 112,500 chunks of 994 by
  8, deflate level 3, no shuffle, 6.83 GB of the 7.16 GB the samples
  are.

Cell arrays, structs, text, logical and sparse variables are other
types and groups (a `#refs#` group among them, by the format's
references); none was in the file, and they are listed or left out by
the rules of sect. 1, not interpreted. A MAT-file of the older level 5
format is not HDF5 and is refused by name (sect. 2); `gabbro.io.mat5`
reads it (`docs/specs/mat5-v1.md`).

## 8. Tests

`tests/io/test_hdf5.py` (part of `make segy`, and so of `make
check`) reads two kinds of file. Its own writer, written from this
page, makes files of every layout, message version, sample type, byte
order, filter and tree depth above, with offsets and lengths of 2, 4
and 8 bytes, header blocks of 512, 1024 and 2048 bytes, chunks never
written, and each kind of damage and each object not read; every
refusal sentence of this page is held there. `tests/io/hdf5` holds
two files the HDF5 library wrote (`make_fixtures.py`, run by hand
where h5py is installed; `MANIFEST.json` has their digests), so that
the suite's writer and the reader cannot share one misreading of the
specification. Neither the package nor the suite imports h5py.

## References

- The HDF Group, 2026, HDF5 File Format Specification Version 3.0:
  https://support.hdfgroup.org/documentation/hdf5/latest/_f_m_t3.html
- Deutsch, P., and Gailly, J.-L., 1996, ZLIB Compressed Data Format
  Specification version 3.3: RFC 1950 (the stream a deflate chunk
  is; read with python's `zlib`).
