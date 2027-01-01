# ChunkStore v1: the hypercube on Zarr v3

Updated 2027-01-01 12:30 MST

**Status:** normative. Written 2026-09-07, ahead of the
`gabbro.io.zarr_store` implementation it governs (the
build-the-gate-first rule of the phase 6 handoff). The chunked
backend of `PLAN.md` sect. 4.4: RSF stays the canonical
interchange format, and a ChunkStore is one RSF file's worth of
content in a form that chunks, compresses, and lives happily on an
object store.

## The mapping

A ChunkStore is **one Zarr v3 array** (zarr-python 3, MIT; the
dependency-policy table row), holding exactly what one RSF file
holds:

- **The samples** are the array itself. The array's shape is in
  storage order, the last axis fastest, which is the numpy order of
  the python API: axis 1 of the RSF convention is the *last* zarr
  axis. Element types map one to one where RSF has a type
  (`native_float` = float32, `native_int` = int32, `native_uchar` =
  uint8, `native_complex` = complex64, and since 2026-11-05
  `native_double` = float64, `native_short` = int16) and the store
  may also hold what RSF cannot (int64, uint32, uint64), which is
  where the SEG-Y formats the RSF conversion refuses go.
- **The metadata** is one attribute named after the project, a
  mapping with:
  - `store`: the integer 2, this document's version (see the
    note on version 1 below).
  - `axes`: a list, axis 1 first (RSF order), one entry per axis:
    `{"d": 0.004, "o": 0, "label": "Time", "unit": "s"}`.
    `n` is not repeated; the shape carries it (reversed). The
    numbers `d` and `o` are **JSON numbers**, written so they read
    back as the same double (shortest round trip; exponent form is
    fine in JSON). NaN and the infinities, which JSON has no number
    for, are the strings `"NaN"`, `"Infinity"` and `"-Infinity"`, as
    zarr writes a fill value. `label` and `unit` are strings or
    absent.
  - `keys`: a mapping of the free header keys, each value a JSON
    number or a string: a number a tool set is a number
    (`{"fft1_n": 500}`), and text is a string (`{"segy_lino": "41"}`).
    A key read from an RSF header is a JSON number when the header
    carries it bare and in the writer's own spelling of the number:
    an integer as its digits (`z=42`), a float positionally with a
    decimal point (`dt=0.004`, `gain=2.0`). Any other value is a
    string of its characters: a quoted one (`line="41"`), and a bare
    one that is a number in another spelling or no number at all
    (`0.50`, `1e5`, `007`, `-0`, `inf`, `y`). The Rust port (branch
    `rust`) and the pure-python writer (`gabbro.io.zarr_store`, on
    `main`) make a store the same way. An integer is a JSON number
    through the whole int64 range (one past it is kept as its text,
    a string of its digits), and this project's readers (the Rust
    core and Python) read it back exactly. A reader that holds JSON
    numbers as doubles rounds one past $2^{53}$, so a count that
    large is exact only to readers that keep integers. A non-finite
    float a tool set is written as for `d` and `o`, and reads back
    as that string. Added 2026-12-26 22:56 MST on branch `rust`,
    amended 2026-12-26 23:39 MST: until then every key read from an
    RSF header was a string in every store. The two sentences on how
    far an integer is exact were added 2026-12-27 21:09 MST, and the
    clause on one past int64 21:40 MST. Changed 2026-12-28 19:21 MST
    on `main` (issue #724): the pure-python writer made version 1
    stores until then, so a bare `z=42` came back from a store as
    `z="42"`.
  - `history`: a list of the provenance lines, each a `# tool
    version params < inputs` stamp, oldest first.
  - `finished`: `false` while a writer runs, `true` once it has
    closed (the round-trip section below).
  - `stored_chunks`: the count of chunks the writer stored, set
    when it closes.
- **Chunking and compression** are the store's own business, set at
  write time (`chunk=` on the converter, in RSF axis order;
  unstated means the library's automatic chunking) and invisible to
  the content: two stores with different chunking are the same
  data.

A Zarr array without the project attribute is readable (its shape
is a fact); every axis then defaults to `d=1`, `o=0`, no label, as
an RSF header with bare `n` keys would.

Version 1 (2026-09-07 to 2026-12-05 in the Rust port, and to
2026-12-28 in the pure-python writer on `main`) wrote `d` and `o` as
positional decimal strings (ADR 0006) and every key as a string. A
reader still takes a version 1 store: an axis number may be a
decimal string (`"inf"` and `"nan"` among them), and those keys
read as text.

## Round trip

RSF to ChunkStore to RSF preserves everything the RSF file states:
values bit for bit (same element type), axes exactly (the numbers
are shortest-round-trip), the free keys as the next paragraph
says, and the
`# ` history lines, to which each conversion appends its own stamp.
The RSF binary's byte layout (packed versus `GB_DATAPATH` mirror)
is placement, not content, and is not preserved; `pack=` and the
datapath rules govern the destination as for every writer.

A free key that is a string in the store comes back with every
character, in quotes, from every writer: the store does not record
whether the header carried the value bare, so `ver=1.10` comes back
`ver="1.10"`, and a version 1 store holds every key as a string, so
each comes back quoted. A free key that is a JSON number comes back
as the token the header had, from the Rust port and from
`gabbro.io.convert` alike: an integer as its digits, and a float
positionally with a decimal point, with `.0` when it holds a whole
number, so `gain=2.0` comes back `gain=2.0` and stays a float on
every later trip. Decided 2026-12-28 19:21 MST (issue #724), where
the text of 2026-12-26 23:39 MST on branch `rust` said it had not
been decided yet whether the writers on `main` take the `.0`
spelling for a free key's float: `gabbro.io.convert` takes it for a
float it reads from a store. A float a C tool or
`gabbro.io.rsf.create` sets in an RSF header is still written as its
digits alone when it holds a whole number (`2`, ADR 0006), and a
store holds that token as an integer.

A chunk that was never written reads as the array's fill value, as
Zarr has it. zarr-python leaves out a chunk whose samples are all
the fill value (zero, for a store this writer makes), and it reads
back as those same bytes, so a store with chunks absent is a store
and converts bit for bit. Changed 2026-12-23 14:20 MST: the reader
refused a store with a chunk absent (the 2026-09-26 review, F7),
and so refused one this writer had made whenever a chunk was all
zeros.

A chunk lost after the store was finished (a partial copy, or an
object store's loss) reads as the fill value too, so when it closes
the writer sets `stored_chunks` to the chunks it holds, and a reader
that finds fewer says so on stderr and reads the store:

    <path>: <k> of the <n> chunks its writer stored are not there, and
    read as zeros: lost in a partial copy or by an object store, or
    left out by another writer that filled them with zeros
    (zarr-python does); check a copy against its source
    (docs/specs/chunkstore-v1.md, Round trip)

It is a warning, not a refusal: zarr-python deletes a chunk that
another writer fills with the fill value (`a[:6] = 0` muting
traces), and the store is then whole, so the count cannot tell that
from a loss. A store without `stored_chunks` (one another program
wrote) reads as Zarr has it, and a copy of it is checked against its
source. Changed 2026-12-24 11:54 MST: the short count was a refusal, which
refused a store zarr-python had edited.

A run that dies part way leaves chunks it had not written yet, and
those read as the fill value too, so a writer sets `finished` to
`false` when it creates the store and to `true` when it closes. A
write that raises leaves it `false`. A reader refuses a store whose
`finished` is `false`:

    <path>: the run writing it didn't finish (its <project> attribute
    says finished: false), so samples it had not written yet would
    read as zeros; run it again (docs/specs/chunkstore-v1.md, Round
    trip)

A store without `finished` reads as finished. Changed 2026-12-24 10:46 MST
(the ultrareview of 2026-12-24): the writer marked the last history
line ` (unfinished)` instead, so a finished store whose last line
ended that way was refused, and a store that lost chunks after it was
finished read as zeros. The Rust writer on the rust branch writes
and reads the same two keys (branch rust-zarr-finished).

An axis of zero samples is a store of no samples, as it is an RSF
file of none (`rsf-v1.md`): a table of no rows, as `pickphase
none=empty` writes one, converts both ways with its axes, keys and
history, and a `chunk=` on that axis is one sample, since Zarr
takes no chunk of zero. A negative `n` is refused. Added 2026-12-19
12:40 MST: the writer refused an axis of zero samples, which RSF
holds and the reader here read.

## Choosing chunks

Chunking is a function of the questions the data will answer, not
of the data: pick chunk extents so each typical read touches its
data with small amplification (squarish across axes whose queries
conflict, since a chunk is the smallest unit a read can fetch);
scale them so a compressed chunk lands in roughly 1 to 64 MB
(per-chunk request overhead sets the floor, read amplification and
worker memory the ceiling); snap the extent of a fan-out axis to
the parallel task size, because a chunk is also the atomicity unit
two writers must never share; and keep a growing axis's extent
finite so a continuous archive can append chunk by chunk. Unstated
(`chunk=` absent), the library's automatic chunking chooses by
size alone and knows nothing of access patterns, which is fine for
small files and wrong for archives; rechunking later is a full
read and rewrite, so the decision is worth making at write time. A
chunking advisor (a `gb resources suggest` analog that reads a
flow's declared access pattern and proposes a `chunk=`) is
buildable future work; it would print advice to a human, never
apply a default to data.

Added 2026-12-26 23:36 MST: the Rust `gb` reads a compressed array
a row of chunks at a time, which is the chunk's extent along the
slowest axis (the last in RSF order, the first of the Zarr shape)
by the whole of every other axis, since a compressed chunk is
decoded whole whatever part of it is wanted. Keep that row under
the memory of the machine that reads it, with a short chunk along
the slowest axis: a store is refused as it opens when the row,
with the chunks being decoded beside it (one a thread, each held
compressed and decoded), is past the tool's memory budget. Or
store the array with no compressor, which is read part of a chunk
at a time.

## Refusals

- Writing onto an existing store replaces it whole (stale chunks
  from a previous shape cannot survive); writing onto a path that
  exists and is **not** a Zarr array is refused.
- A store whose element type RSF cannot hold is refused toward RSF
  with the same message as the SEG-Y formats table, naming the
  type; it converts to SEG-Y where a format code exists for it.
- A `chunk=` list that does not match the axis count, or a chunk
  of zero, is refused before anything is written.
- A store whose `finished` is `false` is refused: the run writing
  it died (the round-trip section above). A store holding fewer
  chunks than its `stored_chunks` is read, with a line on stderr
  naming how many are not there.
- A Zarr group, or an array the library cannot open, is refused by
  name; so is a project attribute whose `keys` hold anything but
  numbers and strings (or an integer past a signed 64-bit one),
  whose `history` is not a list of lines, or whose `axes`
  entries do not parse. A foreign store is a refusal, never a
  traceback.

## Reference

Miles, A., Striebel, J., and Maitin-Shepard, J., eds., 2023, Zarr
core specification, version 3.0: Zarr core development team,
https://zarr-specs.readthedocs.io/en/latest/v3/core/ (ZEP0001,
accepted 2023-05-15, https://zarr.dev/zeps/accepted/ZEP0001.html).
The array metadata and codecs this store rides on; implemented
through zarr-python 3, never reimplemented here. The specification
page carries its current revision (3.1 at the time of writing, with
two further editors), which is backward compatible with 3.0.
