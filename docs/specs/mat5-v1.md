# MATLAB level 5 MAT-files, read only, from python: spec, v1

Updated 2026-12-30 09:31 MST

**Status: proposed 2026-12-30, not yet accepted.**
The level 5 MAT-file format is the one MathWorks publishes in "MAT-File
Format" (the MATLAB documentation set, document `matfile_format.pdf`;
the revision of September 2026 for R2026b, 34 pages). This page was
first written without that document in hand, from the format as the
writer knew it and from files. On 2026-12-30 it was read against the
whole document, and no layout here differs from the document's. By
the document's sections:

| the document | this page |
|---|---|
| MAT-File Header Format (p. 1-4) | sect. 2, the header |
| Data Element Format (p. 1-5 to 1-7): the tag, the table of data types, the padding, the small data element | sect. 2, a data element |
| Data Compression (p. 1-7, 1-8) | sect. 2, type 15 |
| Numeric Array and Character Array Data Element Formats (p. 1-9 to 1-14): the array flags, the table of classes, dimensions, name, real and imaginary parts, numbers stored in smaller types | sect. 3 |
| Cell Array (p. 1-17 to 1-19) and Structure (p. 1-20 to 1-22) | sect. 3 |
| Sparse Array (p. 1-14 to 1-17) and MATLAB Object (p. 1-22 to 1-24) | laid out there, not read here (sect. 1) |
| Level 4 MAT-File Format (p. 1-25 to 1-28) | not read here (sect. 1) |

Five things on this page are not in the document. They are held to
files, or are choices of this reader:

- classes 16 and 17 (sect. 3): the document's table of classes ends
  at 15. The two names are the writer's general knowledge and were
  seen in no file that MATLAB or scipy wrote; every class but 1, 2, 4 and 6 to 15 is left unread
  alike, so only the wording of a note rests on them;
- text stored as 8-bit or 32-bit whole numbers (sect. 3): the
  document names 16-bit numbers for text that is not in a Unicode
  coding, and the three Unicode types. The other two are read too, a
  character a number;
- an array element of no bytes (sect. 3), which the document does not
  describe: it is read as an empty array, not refused;
- that the element at the subsystem offset is passed (sect. 2): the
  document says only that the offset leads to subsystem data;
- that a version 7.3 MAT-file is HDF5 (sect. 1): the document covers
  levels 4 and 5 only. It was seen in a file, as
  `docs/specs/hdf5-v1.md` says.

No reader's source was consulted (`CLEANROOM.md`).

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
looked at. The document gives MATLAB's own test, which is not the one
used here: a zero among the first four bytes of the file means
level 4.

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
   logical. Bit 2 (0x04) says the variable is global in MATLAB, and
   is not kept. The second word is read only by sparse matrices.
2. **dimensions**: 32-bit whole numbers (type 5), two at least.
3. **name**: 8-bit characters (type 1); empty for a member of a cell
   or a struct.
4. what the class holds:

| class | name | after the name |
|---|---|---|
| 1 | cell | one array element (type 14) for each member, in column order |
| 2 | struct | the length of a field name (type 5, one number; MATLAB writes 32, which is 31 characters and a zero, and any length is read), the field names (type 1, each padded with zeros to that length), then one array element for each field of each element, in column order |
| 3 | object | not read |
| 4 | char | the characters: 16-bit units (type 4 or 17), 8-bit (types 1, 2), UTF-8 (16) or UTF-32 (18) |
| 5 | sparse | not read |
| 6 to 15 | double, single, int8, uint8, int16, uint16, int32, uint32, int64, uint64 | the real part, then the imaginary part when the flag says so |
| 16, 17 | function handle, opaque | not read |

**Numbers** are in column order (the first index runs fastest) and
are given MATLAB's shape. The real and imaginary parts are data
elements of any numeric type: MATLAB stores a matrix of doubles that
are all whole numbers as 8-, 16- or 32-bit numbers, so the values
are widened to the array's class. Their count must be the product of
the dimensions.

**Text** of one row is a `str`; of more rows a list, cut in column
order. In UTF-8 the characters are taken apart first, and text of
more than one row whose count of characters is not rows by columns
is refused, since it has no rows to cut. An array element of no
bytes at all is an empty array of doubles.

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
  `matfile_format.pdf`, the revision of September 2026 for R2026b
  (read 2026-12-30; see the status above).
- Deutsch, P., and Gailly, J.-L., 1996, ZLIB Compressed Data Format
  Specification version 3.3: RFC 1950.
