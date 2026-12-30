# MATLAB level 5 MAT-files, read only, from python: spec, v1

Updated 2026-12-30 01:40 MST

**Status: proposed 2026-12-30, not yet accepted, and not yet read
against the format's document.**
The level 5 MAT-file format is the one MathWorks publishes in "MAT-File
Format" (the MATLAB documentation set, document `matfile_format.pdf`).
This page was written without that document in hand: on 2026-12-30
its address answered with a sign-in page, and a copy had not been
obtained. The layouts below are the published format as the writer
knew it, and each is held to files (sect. 4 and the list here), not
to the document's text. Before this page is accepted it is to be read
against the document, section by section, and this paragraph replaced
by the sections read. No reader's source was consulted
(`CLEANROOM.md`).

Two things were read as data, by running a program as a black box:

- scipy 1.17.1 (`scipy.io.savemat` and `loadmat`, BSD-3-Clause), to
  write files of every class read here and to read files back; one
  file it saved is the fixture of `tests/io/mat5`;
- the two supporting files of the Kylylahti ambient recordings
  (Fairdata, doi:10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe, CC BY
  4.0), written by MATLAB on Windows in 2021: a file of four matrices
  of doubles and a 994-by-1 cell array of text, and a file of one
  1-by-76 cell array of text, every variable deflated. Every value
  the reader takes from them equals what scipy reads.

## 1. What is read

`gabbro.io.mat5` reads a level 5 MAT-file from python: what MATLAB's
`save` writes by default (versions 5, 6 and 7 of the format; the
last deflates each variable). There is no tool and no `gbconvert`
pair: a MAT-file holds named variables of many kinds, not one cube,
so the way to RSF is `rsf.create` on the array wanted. Nothing is
written.

| kind of variable | read as |
|---|---|
| numbers: double, single, and whole numbers of 1, 2, 4 and 8 bytes, signed or not | an array of that type with MATLAB's shape |
| complex numbers | a complex array (complex64 for single, else complex128) |
| logical | an array of true and false |
| text (char) | a `str` for one row or none, a list of `str` for more |
| cell array | an object array of its members, each read by these rules |
| struct | a dict of its fields for one element, an object array of dicts for more |
| sparse matrices, objects, function handles, and the opaque class MATLAB keeps its newer types in (string, table, datetime and the rest) | not read |

A variable of a class not read is left out and named, with the
reason, in the file's notes and in the refusal of a request for it:
`<file>: variable sp is not read: it is of class sparse; numbers,
logicals, text, cell arrays and structs are read (docs/specs/mat5-v1.md
sect. 1)`. A member of a cell or a field of a struct of such a class
reads as `None`, with a note. Both byte orders are read.

A version 7.3 MAT-file is HDF5, not this format: `gabbro.io.hdf5`
and `gbconvert from=hdf5` read it (`docs/specs/hdf5-v1.md`). A
level 4 file (MATLAB 4 and before) has no header and is not read.

## 2. The file

**The header** is 128 bytes: 116 of text (`MATLAB 5.0 MAT-file,
Platform: ..., Created on: ...`; other writers put their own words
after the first few), 8 that give the offset of the subsystem data
(MATLAB's own, for its objects; zeros or blanks when there is none),
a version of 2 bytes (0x0100), and the two letters M and I. The
letters give the byte order of every number in the file: `IM` on
disk is little-endian, `MI` big-endian. The text is not trusted: a
file is level 5 by its last four bytes of header, and a file whose
text begins `MATLAB 7.3 MAT-file` is refused as HDF5 before they are
looked at.

**A data element** follows the header, one a variable, to the end of
the file. It begins with a tag of 8 bytes: the type (4 bytes) and
the number of bytes of data (4), then the data, padded to a multiple
of 8 bytes. When the first 4 bytes, read as one number, have
anything in their upper half, the element is in the small form
instead: the upper half is the number of bytes (1 to 4), the lower
half the type, and the data are the tag's second 4 bytes.

| type | data |
|---|---|
| 1, 2 | 8-bit whole numbers, signed and unsigned |
| 3, 4 | 16-bit |
| 5, 6 | 32-bit |
| 7 | 32-bit IEEE floating-point |
| 9 | 64-bit IEEE floating-point |
| 12, 13 | 64-bit whole numbers |
| 14 | an array (sect. 3) |
| 15 | a deflated data element: a zlib stream that inflates to one whole element, tag included; not padded |
| 16, 17, 18 | text in UTF-8, UTF-16 and UTF-32 |

A variable is an element of type 14, or of type 15 holding one. An
element of another type at the top is passed, with a note. The
element at the subsystem offset is passed in silence.

**Refusals.**

- bytes 127 and 128 are not the two letters: `<file>: bytes 127 and
  128 are not the letters M and I that close the header of a level 5
  MAT-file: the file is not one (a level 4 file has no header and is
  not read; docs/specs/mat5-v1.md sect. 2)`;
- a 7.3 file: `the file is a version 7.3 MAT-file, which is HDF5 and
  not the level 5 format; gabbro.io.hdf5 and convert from=hdf5 read
  it`;
- a version other than 0x0100;
- an element that states more bytes than follow, bytes after the last
  element that are not one, and a deflated element that does not
  inflate: the file is cut short or damaged.

## 3. An array

The data of an element of type 14 are subelements, each a data
element itself, in this order:

1. **flags**: two 32-bit words (type 6, 8 bytes). The low byte of the
   first is the class; of its second byte, bit 3 (0x08) says an
   imaginary part follows and bit 1 (0x02) that the numbers are
   logical. The second word is read only by sparse matrices.
2. **dimensions**: 32-bit whole numbers (type 5), two at least.
3. **name**: 8-bit characters (type 1); empty for a member of a cell
   or a struct.
4. what the class holds:

| class | name | after the name |
|---|---|---|
| 1 | cell | one array element (type 14) for each member, in column order |
| 2 | struct | the length of a field name (type 5, one number), the field names (type 1, each padded with zeros to that length), then one array element for each field of each element, in column order |
| 3 | object | not read |
| 4 | char | the characters: 16-bit units (type 4 or 17), 8-bit (types 1, 2), UTF-8 (16) or UTF-32 (18) |
| 5 | sparse | not read |
| 6 to 15 | double, single, int8, uint8, int16, uint16, int32, uint32, int64, uint64 | the real part, then the imaginary part when the flag says so |
| 16, 17 | function handle, opaque | not read |

**Numbers** are in column order (the first index runs fastest) and
are given MATLAB's shape. The real and imaginary parts are data
elements of any numeric type: MATLAB stores a matrix of doubles that
are all small whole numbers as 8- or 16-bit numbers, so the values
are widened to the array's class. Their count must be the product of
the dimensions.

**Text** of one row is a `str`; of more rows a list, cut in column
order. In UTF-8 the characters are taken apart first, and text of
more than one row whose count of characters is not rows by columns
is refused, since it has no rows to cut. An array element of no
bytes at all, which MATLAB writes for an empty member, is an empty
array of doubles.

Counts that do not agree (values with dimensions, real with
imaginary, characters with rows by columns), a member that is not an
array, and negative dimensions are refused as damage, by the
variable's name.

## 4. Tests

`tests/io/test_mat5.py` (part of `make segy`, and so of `make
check`) reads two kinds of file. Its own writer, written from this
page, makes files of every class and type above in both byte orders,
deflated and not, with and without the small element form, with
numbers stored in smaller types, each kind of variable not read, and
each kind of damage; every refusal sentence of this page is held
there. `tests/io/mat5/saved.mat` is a file scipy saved
(`make_fixtures.py`, run by hand where scipy is installed;
`MANIFEST.json` has its digest), so that the suite's writer and the
reader cannot share one misreading. Neither the module nor the suite
imports scipy.

## References

- MathWorks, MAT-File Format: the MATLAB documentation set,
  `matfile_format.pdf` (not in hand when this page was written; see
  the status above).
- Deutsch, P., and Gailly, J.-L., 1996, ZLIB Compressed Data Format
  Specification version 3.3: RFC 1950.
