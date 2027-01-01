# RSF v1 (specification, in progress)

Updated 2026-12-28 19:11 MST

**Changed 2026-12-27 22:08 MST, issue #708: a tool that copies a
header writes each free key as it was read, bare or quoted.** `put
z=42` wrote `z=42`, and `cp`, `window` and every other tool that
copied the header then wrote `z="42"`, as the python writer did for a
key carried from `RsfFile.header`; a quoted number is text to the
reference programs (the grammar, below). A file whose free keys are
all quoted gives the same bytes as before.

**Changed 2026-12-06 00:09 MST, issue #373: a `d<i>` or `o<i>` that is
not a number still reads as its default, and each reader now says
so.** A decimal comma (`d1=0,004`) or a unit glued on (`d1=4e-3s`)
read as `d1=1` at exit 0 without a word, and every tool after it
computed with a sampling 250 times too coarse for a 4 ms trace. The
value read, the exit status and what `gbin` shows are as they were,
and nothing is refused: the reader adds one line on stderr that names
the file, the key, the raw token and the default used (the two readers
on hostile headers, below). A header whose `d<i>` and `o<i>` are
numbers gives the same bytes and the same silence as before.

**Changed 2026-12-04 00:12 MST, issue #367: `transp` moves
`epoch<i>`, `coord<i>` and the axis `coord_<name>_axis` names with
their axes, as the interchange section asks, and so do `spray` and
`window`'s squeeze.** The three copied every free key unchanged, so
after a swap, an inserted axis or a squeeze the keys stayed on the old
axis number: an epoch then read as the absolute time of the other axis
without a word when that axis was also in seconds (lag by time), and
was dropped with a warning otherwise. A file without these keys gives
the same bytes as before.

**Status:** draft. Two empirical passes complete against a 54-file
corpus and a generated corner-case corpus (2026-07-10), plus a
third pass on writer conventions (2026-08-17). Known gaps are
listed at the bottom. Do not treat as normative yet.

## Method

Per `PLAN.md` sect. 4.1, this spec is derived empirically:

1. Assemble a corpus of `.rsf` files from installed Madagascar
   binaries operating on public or user-owned data.
2. Run `scripts/rsf_probe.py` to hex-dump headers, enumerate
   observed keys, infer types, and report statistics.
3. Write the spec in our own words, in an ABNF grammar plus a
   semantics section.
4. Validate: our reader must round-trip 100% of the corpus, and
   `sfin`/`sfattr` must agree with `gbin`/`gbattr` on every file.

**None of this involves reading Madagascar source.** See
`CLEANROOM.md` sect. 1.

## Corpus, first pass

54 real `.rsf` files from a user seismic-processing project
(dispersion-picker workflow). All files scanned successfully with
`scripts/rsf_probe.py`. Every declared shape matched the on-disk
binary size to the byte.

Distributions observed:

- **Dimensionality:** 43 files 2D, 11 files 3D. No 1D or 4D+.
- **`data_format`:** 51 files `native_float`, 2 files `native_complex`,
  1 file `native_int`. No `ascii_*` or `xdr_*` observed.
- **`esize`:** 52 files use 4 bytes, 2 use 8 bytes (matching the two
  `native_complex` files).
- **`in=`:** every file used the binary convention (`in="path.rsf@"`),
  a sibling file next to the header. No inline-binary files.
- **Separator bytes (`\x0c\x0c\x04` hypothesis):** untested in this
  corpus. See gaps below.

Common keys observed, in decreasing frequency:

    in  data_format  esize  n1 n2 n3  d1 d2 d3  o1 o2 o3
    label1 label2 label3  unit1 unit2 unit3

History-line tokens observed (later assignments override earlier):

    input  out  x1 x2 x3  f1 f3  j1  min2  (and user-vocabulary keys)

## Confirmed grammar (subject to correction in later passes)

Header is UTF-8 (ASCII in practice), a whitespace-separated sequence
of `key=value` tokens interleaved with free-form prose that parsers
ignore.

- **Key:** matches `[A-Za-z_][A-Za-z0-9_]*`.
- **Value:** either a bare token containing no whitespace, or a
  double-quoted or single-quoted string. String-typed keys (labels,
  units, `data_format`, `in`) are consistently quoted; numeric keys
  (`n*`, `d*`, `o*`, `esize`) are consistently unquoted.
- **Multiple assignments of the same key:** later assignment wins.
  This is how history accumulates: each program appends its command
  line and its parameters, redefining the axis and format keys.
- **Axis metadata:** `n<i>` (sample count), `d<i>` (interval),
  `o<i>` (origin), `label<i>` (string), `unit<i>` (string), for
  `i` in `1..9`. Axis 1 is fastest-varying (contiguous on disk).
- **`esize`:** bytes per element.
- **`data_format`:** identifies host byte order and element type.
  Confirmed values: `native_float` (esize=4), `native_int` (esize=4),
  `native_complex` (esize=8, real+imag float32). Hypothesized but
  unobserved so far: `ascii_float`, `xdr_float`, `native_uchar`.
- **`in=`:** two conventions, one confirmed, one hypothesized:
  - `in="<path>@"` (confirmed). The binary binary is a sibling
    file. When `<path>` is relative, it is relative to the header
    file's directory.
  - `in="stdin"` (hypothesized, unobserved). Binary follows in
    the same stream after a header/binary separator.

A quoted number is text to the reference programs. Their `sfin`,
`sfattr` and `sfwindow` were run as a black box on 2026-12-27 at about
20:52 MST, on two hand-written headers that differ only in quotes (no
source read, no `--help`):

- with `n1="4" d1="0.004" o1="0"`, `sfin` reports `n1=0 d1=0` and 0
  elements, `sfattr` reports 0 samples, and `sfwindow` stops on an
  allocation of 0 bytes;
- with `n1=4 d1=0.004 o1=0`, all three read the file.

The run quoted axis keys to reach the reader of numbers; that a free
key a program asks for as a number is read the same way is inferred.
So gabbro's writers write a value copied from an input header as it
was read: the same value, bare when it was read bare and is still one
bare token (not empty, no whitespace, no quote to open it), quoted
otherwise, in double quotes (a value read in single quotes keeps its
text, and a quoted value's escapes are written as the quoter writes
them: `"a\\b"` comes out `"a\b"`, the same value to gabbro's readers,
as before this change). A value a tool sets itself is written as
before, a number bare and a string quoted: so is an axis number a tool
renumbers as its axis moves (`coord_<name>_axis`, written bare), while
one whose axis does not move is copied as read (`coord_lat_axis=02`
stays `02`), and so is a key a tool writes under a name of its own
from the input's text (`record_epoch1`, `mseed_ids`, quoted). A trip
through a chunk store is not a copy: the store holds a bare number in
the writer's spelling as a JSON number, which comes back bare, and any
other value as a string, which comes back quoted (`chunkstore-v1.md`;
amended 2026-12-28 18:58 MST, issue #724, when every key was a
string and came back quoted). Each
reader keeps whether a value was bare: the C reader
records it on the handle, and the python reader gives such a value as
`gabbro.header.Bare`, a `str` of the same text, which the writer
writes bare. Added 2026-12-27 22:08 MST (issue #708): every tool that
copied a header wrote each free key quoted, so `z=42` from `put` came
out of `cp` as `z="42"`, which those programs read as text.

## Semantics

- Later `key=value` assignments override earlier ones. Reading the
  header top-to-bottom and keeping the last binding of each key
  yields the file's effective metadata.
- The header is therefore also a provenance log: reading it
  top-to-bottom lets a reader reconstruct the sequence of tools
  that produced the file, including their arguments.
- Prose lines (lines with no parseable `key=value` token) are
  ignored by readers but carry human-readable context, sometimes
  including column names or documentation.

## Second pass (2026-07-10, corner-case corpus)

`scripts/generate_corner_cases.sh` produced additional `.rsf` files
by driving `sfdd` and `sfspray` as a black box. Findings below.

### Header/binary separator (confirmed)

The `\x0c\x0c\x04` (FF FF EOT) hypothesis is confirmed. Exact
byte sequence observed at the boundary between the ASCII header
and the inline binary binary of a file produced by
`sfdd form=native_float out=stdout < in.rsf > out.rsf`:

    ... in="stdin" \n \n \x0c \x0c \x04 <binary binary>

Grammar: the header terminates with a blank line (two consecutive
`\n`), followed immediately by the three-byte separator, followed
by the binary. A reader can locate the binary by searching for
the byte sequence `\x0c\x0c\x04` in the stream.

### `in="stdin"` semantics (confirmed)

When the header contains `in="stdin"`, the binary follows in the
same stream after the separator above. The writer emits this when
its output would otherwise be a stream with no viable binary
location.

### `ascii_float` binary (confirmed)

Whitespace-separated decimal float tokens, one token per element,
in the axis-1-fastest order. Tokens use scientific notation with
about six significant digits (implementation-dependent). Tokens
are wrapped to lines of eight per line in the observed corpus,
though a reader must not depend on the line count and should
treat any run of whitespace as a token separator.

### `xdr_float` binary (confirmed)

Raw big-endian IEEE-754 32-bit floats. No framing, no header, no
per-element separator. Byte-for-byte the reverse-byte-order of
the corresponding `native_float` binary on a little-endian host.

### `native_uchar` (still hypothesized)

`sfdd form=native_uchar` silently produced a `native_float` output
in this pass rather than a `uchar` one, suggesting `sfdd` does not
accept `native_uchar` as a target format without additional
parameters we did not identify. The format itself is expected to
be raw bytes with `esize=1`. Deferred until observed via another
tool that produces one.

### `DATAPATH` behavior (confirmed)

When `DATAPATH` is set to an existing writable directory, the
writer places the binary binary there as `<toolname><random>`
and records the absolute path in `in=`. When `DATAPATH` is unset,
the writer falls back to `./` and records a relative path
(`in="./sfdd<random>"`). When `DATAPATH` points at a
non-existent or unwritable location, the write fails.

The `.datapath` file mechanism was not exercised in this pass.

### Higher axis counts (confirmed)

`sfspray axis=k n=m` cleanly adds axis `k` with `n<k>=m`,
`d<k>=1`, `o<k>=0` (defaults). Chained spraying yields 3D, 4D,
and 5D files with identical grammar to 2D files. `n4..n9` behave
the same as `n1..n3`.

## Third pass (2026-08-17, writer conventions)

`scripts/probe_m8r_formatting.sh` drove `sfspike`, `sfmath`, `sfdd`
and `sfin` as a black box to characterize how the m8r writer
formats numeric values. This pass exists to settle `PLAN.md`
sect. 11 item 9; the decision it feeds is ADR 0006.

Everything below describes **the m8r writer**, for reference. It
is not a constraint on the gabbro writer; see ADR 0006 for where
we deliberately diverge.

### Numeric token formatting (confirmed)

Header numeric values are formatted with C `%g` at default
precision, that is six significant digits. Observed input to
emitted token:

    1                     ->  1
    0.5                   ->  0.5
    0.0001                ->  0.0001
    0.00001               ->  1e-05
    3.14159265358979      ->  3.14159
    0.0041234567891234    ->  0.00412346
    1234567               ->  1.23457e+06
    1e20                  ->  1e+20
    -0                    ->  -0

Axis origins use the same formatter as axis intervals.

### Header floats are single precision (confirmed)

Two observations pin this down:

- `1e-45` is emitted as `1.4013e-45`, the nearest float32
  denormal, so the value passed through a 32-bit float.
- `1e40` exceeds the float32 range, and rather than emitting
  `inf` the writer **rejects the parameter entirely** and falls
  back to the tool's own default. A reader should therefore not
  expect to see `inf` or `nan` tokens from this writer.

Six significant digits is fewer than the nine required to
round-trip a float32 exactly, so m8r's own header write is lossy.

### Key emission order (confirmed)

Deterministic across identical runs, but it is the writer's
internal order: neither sorted, nor the order the keys were given
on the command line, nor axis-grouped. A reader must not depend
on key order. Two runs of the same command differ only in the
history line's timestamp and in the `in=` filename.

### Header framing (confirmed)

A header whose binary lives in a binary file ends with an
ordinary newline and **no** separator sequence. The
`\x0c\x0c\x04` separator appears only when the binary is inline
in the same stream, as documented in the second pass above.

The header opens with a history line carrying tool version, tool
name, working directory, `user@host`, and a wall-clock timestamp,
followed by a blank line. Subsequent `key=value` tokens are one
per line, each preceded by a tab. Neither the tab nor the history
line is required by the reader: a tab-free, history-free header
is parsed correctly (verified with `sfin`).

### `ascii_float` binary layout (confirmed)

Refines the second-pass observation. Tokens are `%g` at the same
six significant digits, eight per line, each followed by a single
space, including the last token on a line, which is therefore
followed by a space and then a newline. The file ends with a
newline. As stated in the second pass, a reader must treat any
run of whitespace as a separator and must not depend on the
line length.

## Resolving a relative `in=` (gabbro convention, 2026-08-25)

A relative `in=` is resolved against the header's own directory. That
is unambiguous when the header was opened by name. When the header
arrives on a redirected stream there is no name, and the reference
implementation resolves against the process working directory, which
fails whenever the caller is standing somewhere else:

    $ sfin < sub/d.rsf
    Cannot read data file d.rsf@: No such file or directory

gabbro recovers the path behind the stream instead, when the stream is
a regular file: `fcntl(F_GETPATH)` on macOS, `/proc/self/fd/N` on
Linux, both platforms covered by ADR 0007. The order is:

1. the directory of the header path, when opened by name;
2. the directory of the file behind the stream, when it is a regular
   file and its path can be recovered;
3. the working directory.

Each step is a fallback, so a failure at any level costs nothing that
was not already lost, and step 3 is exactly the old behaviour. A pipe
has no path to recover and so still resolves against the working
directory.

This is strictly more permissive than the reference implementation: it
reads files that the reference rejects, and reads no file differently.

The python reader resolves a relative `in=` against the header's own
directory, or against the directory its caller gives (`base=` of
`rsf.open`). A python-backed tool reads stdin by writing it to a
temporary file (`rsf.spool_stdin`) and gives the reader the directory
of the file behind stdin, recovered the same two ways
(`rsf.stdin_folder`), so a file redirected in reads as it reads when
named. A relative `coord<i>` or `coord_<name>` path resolves against
the same directory. The python reader takes no step 3: a binary that
is not in that directory is not found, as for a named file, and a
relative `in=` on a pipe, which has no directory, is refused in one
line. A packed stream and an absolute `in=` read as before. Added
2026-12-02 21:39 MST (issue #129): the python-backed tools looked for
the binary of a redirected header in the temporary directory they had
written it to, so `pairasym ... < c.rsf` failed where
`pairasym ... c.rsf` read the file.

## Escapes in quoted values (gabbro convention, 2026-08-24; observed 2026-11-09)

The corpus contains no string value carrying a quote or a backslash.
The reference reader was probed black-box on 2026-11-09 (its `in`
and `get` programs run on hand-written headers, no source read):

- one `\"` inside a double-quoted value: refused, "unterminated
  string";
- two `\"`: read, with the backslashes kept, so the value differs;
- `\\`: read as two backslashes; `"\gamma"` and `"a\"` read as
  written;
- `'it"s'`, and a newline inside a value: refused;
- a single quote inside a double-quoted value: read as written.

So the reference reader honours no escape: a backslash is an ordinary
character, and a double quote opens or closes a string wherever it
stands. gabbro's rule follows from that.

- **Writing.** A gabbro tool refuses a parameter value that holds a
  double quote, or a backslash before another backslash or at the
  value's end (`gb_hdr_value_plain`), as it refuses a newline. Every
  other value is written exactly as it is, in double quotes, and so
  reads the same in both readers. The quoter escapes a `"`, and a
  backslash before a backslash, a `"` or the closing quote; for the
  values a tool takes, it escapes nothing. A writer refuses a key
  that is not one under the grammar above (`gb_hdr_key_ok`, and the
  python writer's own test), before anything is written: a letter or
  an underscore, then letters, digits and underscores, under 256
  characters. With a newline, a blank, a quote or an equals sign in
  it, the line written would bind something else, another axis's
  `n` among them.
- **Reading.** Inside a quoted value, `\"` (or `\'` inside a
  single-quoted value) denotes the quote character, and `\\` one
  backslash; any other backslash is literal and both characters are
  kept. Files written before 2026-11-09, which escaped every quote
  and backslash, read as they did.
- **Carrying.** A value read from a file (an older gabbro file, or
  another program's JSON string) is carried to the output escaped as
  above. Such a file reads in gabbro and not in the reference reader;
  `gb put` replaces the value with a plain one.
- The python writer, which once wrote a newline inside a value raw
  and then misread its own file, refuses a newline or the separator
  in a value, as the C writer does.

## The gabbro history line (gabbro convention, 2026-08-31)

Our tools stamp one prose line per invocation into every header they
write, so a bare `.rsf` that loses its `.prov.json` binary still
says how it was made (`PLAN.md` sect. 6.7):

    # spike 0.4.0 n1:1000 n2:100
    # window 0.4.0 n1:400 j1:2 < spike.rsf

- A history line opens with `# ` and carries the tool name, the tool
  version, the parameters, and the input paths after a `<`. A piped
  input is named `-`. The output is never named; the file knows its
  own name. A parameter value is rendered as the header carries it,
  not as it was typed: a float given as `1e-3` is stamped `0.001`
  (ADR 0006 as amended), an int is digits either way, a string is
  verbatim.
- Every `=` in a rendered token becomes `:`, and every embedded
  newline or tab a space, so no token in the line can parse as a
  `key=value` binding under the grammar above. Every double quote is
  written as a single quote: the reference reader tokenises a `# `
  line for quotes as it does a line of keys, and refuses the whole
  header over an odd count of double quotes there (observed
  2026-11-09, as above); a single quote it takes. The line is prose
  to every reader, ours and the reference implementation's alike.
- Nothing in the line comes from a clock, the working directory, or
  the user: rerunning the same command writes the same bytes. This
  is load-bearing for the flow engine's content addressing and for
  the golden and parity checks; timestamps live in the binary.
- A writing tool re-emits the history lines of its (first) input,
  verbatim and in order, ahead of its own line, so lineage reads top
  to bottom. All history precedes every key. Verbatim means verbatim:
  an inherited line is never re-rendered, whatever it says, except
  that a double quote in a `# ` line is written as a single quote, as
  in a stamp.

The reference implementation writes its own history differently (a
prose command line with a timestamp, whose `key=value` tokens do
parse and are overridden by later bindings); this section describes
gabbro's files only, and readers need no knowledge of either form.

### Another program's history line (gabbro convention, 2026-09-26)

A line that opens with prose and carries a `key=value` token somewhere
after it is another program's command line: a history line. A gabbro
reader keeps it verbatim, in order with the `# ` lines, and binds none
of its tokens; a gabbro writer re-emits it verbatim ahead of its own
stamp, as it does its own lines. The effective bindings of such a file
are the lines that open with a binding (a blank or a tab before it or
not), which is where the reference writer puts them. A line with no
token at all is prose and is ignored, as above. Both readers follow
this rule: a line binds only when its first non-blank character opens
a `key=` token and it is not a `# ` line.

## The two readers on hostile headers (gabbro convention, 2026-09-26)

Two implementations read this format, `src/libgb/` in C and
`python/gabbro/io/rsf.py`, and `tests/io/crosscheck.py` holds them to
each other on a corpus of hostile headers (the 2026-09-26 review,
sect. 5.4). Both follow every rule below; where a rule is a refusal,
both refuse, at open and by name, on a pipe as on a named file, so no
tool sees a header that describes no shape it could act on.

- A line ends at `\n` and at nothing else. A carriage return, a form
  feed, a vertical tab or the C1 NEL inside a quoted value stays
  inside it.
- Within a line that binds, a key is a run of `[A-Za-z0-9_]` less any
  leading digits, starting where no key character precedes it. A key
  of 256 characters or more is prose. Blanks (space, tab) may sit on
  either side of the `=`. A bare value runs to the next C-locale
  whitespace.
- An `n<i>` value is a count: an optional minus sign and decimal
  digits, within a signed 32-bit integer. Anything else (`n1=5abc`,
  `n1=+3`, `n1=3.0`, `n1=3000000000`) is refused, and so is a negative
  count (`n1=-20`); no axis reads as its default because its token
  failed to parse.
  Added 2026-12-06 04:05 MST (part of issue #373): the range is of the
  count, not of the token, so leading zeros change nothing and
  `n1=0000000000003` is three samples in both readers; the python
  reader held the token to ten digits and refused that one as not
  fitting 32 bits.
- The dimension count is the highest `i` with an `n<i>` bound. An
  axis inside that count whose `n<i>` is absent (`n2=5` with no
  `n1=`) reads as one sample, `n<i>=1`, with `d<i>=1` and `o<i>=0`
  unless those are bound: a gap is a length-one axis, not a refusal,
  and a header that binds none of `n1` to `n9` is refused as not an
  RSF header.
- A `d<i>` or `o<i>` value that does not parse as a number (`d1=abc`)
  reads as its default, `d<i>=1` or `o<i>=0`, in both readers, while
  `gbin` shows the raw token. Unlike a count, a sampling value moves
  no byte, so it is read as permissively as a foreign header's other
  keys rather than refused; a tool that rewrites the header writes
  the default (the outside review of 2026-10-15, N5).
  **Changed 2026-12-06 00:09 MST (issue #373; ruled by the maintainer
  2026-12-05 22:43 MST): the read stays, and each reader says so.**
  A sampling value moves no byte, but it moves every physical quantity
  a tool computes from the axis, and two slips a hand makes read this
  way: a decimal comma (`d1=0,004`) and a unit glued to the number
  (`d1=4e-3s`). For each such key inside the dimension count a reader
  gives one line on stderr that names the file, the key, the raw
  token and the default used. A C tool prints it under its own name,
  `window: note: 'h.rsf' has d1=0,004, which is not a number, so it
  reads as the default, d1=1; a number is written like 0.004 or 4e-3,
  with no comma and no unit`, naming the file behind a redirected
  standard input and `stdin` for a pipe; the python reader gives a
  warning in the same words, `h.rsf: d1=0,004 is not a number, so it
  reads as the default, d1=1; ...`. The value read and the exit status
  are unchanged and nothing is refused. Since a tool that rewrites the
  header writes the default, a pipeline says it once, at the stage
  that read the key. The C library prints nothing: it keeps the lines
  on the handle (`gb_open_note`), and the command-line layer prints
  them for every tool.
  Added 2026-12-06 04:05 MST (part of issue #373): which tokens are a
  number, beyond the decimal and exponent forms shown here and `inf`
  and `nan`, we haven't clarified yet, and the two readers differ on
  six: a hexadecimal token (`d1=0x10`) and `nan(1)`, which the C
  reader reads and the python reader does not; an underscore between
  digits (`d1=1_0`), a digit that is not ASCII and a no-break space
  beside the number, which the python reader reads and the C reader
  does not; and a magnitude past a double (`d1=1e400`), which the C
  reader refuses at open and the python reader reads as `inf`.
  `tests/io/crosscheck.py` now holds the two readers to the same `d`
  and `o` on every axis of every hostile header, and reports these
  six, without failing, until a ruling says which reader moves.
- A shape whose product `n1 * ... * n9` overflows a signed 64-bit
  integer is refused. For a format of fixed width, so is a shape whose
  byte count, that product times the element size, overflows it;
  `ascii_float` has no width on disk and is exempt.
- An integer `esize` that disagrees with the width `data_format`
  names (`esize=8` with `native_float`, `esize=0`) is refused; a
  value that is not an integer is ignored. `ascii_float` has no width
  on disk and its `esize` is held to nothing. Whether one of the two
  should instead win was the first review's pending ruling 4.9.
  **Ruled 2026-12-01 14:26 MST by the maintainer (issue #71): refusing
  stays.** It is the side a raw copy needs (the 2026-09-26 review,
  3.9).
  Added 2026-12-06 05:20 MST (part of issue #373): an integer here is an
  optional minus sign and decimal digits, of any length, and leading
  zeros change nothing: `esize=99999999999` is an integer that
  disagrees and both readers refuse it, and `esize=04` is four. The C
  reader took an integer outside 32 bits for a value that is not an
  integer and read the file, and the python reader ended one of more
  than 4300 digits in a bare `ValueError`; a long one is now named by
  its first twenty characters and its count of digits.
- A NUL byte anywhere in the header text is refused: the header is
  text, and a NUL would end the value before it.
- The header text is capped at 1 MiB (`GB_HDR_MAX`, 1048576 bytes). A
  packed header must fit there together with its three separator
  bytes; a header that runs past the cap is refused as exceeding it,
  never read as a shorter header.
- A binary of measurable size holds exactly the bytes the header
  declares, neither fewer nor more. An `ascii_float` body cannot be
  measured at open; the read that meets its end before the header's
  element count fails, so a copy never propagates a short body.
- The binary `in=` names is a file. A name that holds a directory is
  refused whatever the format and the directory's size, and one that
  holds a device is refused where the header declares bytes of a
  fixed width, by every reader in the same words: `h.rsf: in= names a
  directory, not a file (<path>)`, with `a device` for a device. A
  header of no samples whose `in=` names a device, and an
  `ascii_float` header there, read as before. Added 2026-12-06 05:28 MST
  (part of issue #373): both readers already ended in one line, but
  it gave the directory's own size as the binary's (`binary holds 64
  bytes, header declares 24`) and said of `/dev/zero` that it holds 0
  bytes; a directory of exactly the size declared, and any directory
  under `ascii_float`, failed at the first read in the C tools, passed
  `gbin` without a word, and ended the python reader in a bare
  `IsADirectoryError`.
  Added 2026-12-06 05:34 MST (part of issue #373): a named pipe is as a
  device here, `in= names a named pipe, not a file`, and no reader
  opens it to find that out. The C tools opened it, which waits for a
  writer, so `gbattr`, `gbwindow` and `gbcp` waited without a word on
  a pipe nothing wrote to, and refused it for its size (0 bytes) once
  something did; `gbin` and the python reader, which only measure,
  refused it at once in those words. Whether an `ascii_float` binary,
  or any binary, may come through a named pipe `in=` names we haven't
  clarified yet: the C tools read an `ascii_float` one from it today,
  and that is unchanged.
- A shape with an axis of zero samples declares zero bytes, and both
  readers read such a file as one of no samples, split with an empty
  binary or packed; the python reader gives an empty array of the
  shape and type. Added 2026-12-02 10:14 MST (issue #159): the python
  reader raised from its map of an empty binary. Both writers write
  such a file, a table of no rows among them (`pickphase none=empty`);
  a negative `n<i>` is refused. Added 2026-12-19 08:33 MST: the python
  writer refused an axis of zero samples, which the C writer wrote.
- The header is decoded as UTF-8, with latin-1 as the fallback for
  bytes that are not UTF-8; both writers emit UTF-8. `gbin --json`
  escapes a byte that is not part of a UTF-8 sequence as `\u00xx`.
- The python writer refuses `data_format="ascii_float"` by name; only
  the C tools write it.
- The python writer writes in place, under the target's own names
  from the first byte, as the C writer does. Where a reader of the
  same process still reads the target (an open `rsf.open` reader of
  it, or an array mapped from it), the reader keeps the bytes it
  opened: the writer maps such a reader's binary if it has not yet,
  unlinks the old file and makes the new one under the same name. A
  file nothing in the process reads is emptied in place, as before.
  Added 2026-12-02 10:00 MST (issue #157): the writer emptied the
  file under its reader, so rewriting a file from its own reader
  wrote zeros.
- A write that fails removes what the writer made and nothing else,
  in both writers: a header or a binary that was there before the
  write is emptied and keeps its name, and a link to a file stays a
  link, the file it names emptied (`remove_output` in
  `src/libgb/file.c`, `_take_back` in the python writer). Added
  2026-12-06 05:24 MST (part of issue #266): the python writer unlinked
  a file that was there before it, and removed a link and left the
  file it names holding a healthy header. Where the caller of a failed
  `with rsf.create(...)` block still holds its array, those bytes stay
  with the array and an empty file takes the name. A link to nothing
  given as the output is a name that was there as well: both writers
  keep the link and empty the file the write made through it. Added
  2026-12-06 06:40 MST for the python writer and 2026-12-06 06:49 MST
  for the C writer (part of issue #266): each removed the link and
  left that file, python with a healthy header over zeros, which a
  reader takes for data, C with whatever it had written.
- The python writer writes an integer value of any integral type,
  python's or numpy's, as its digits: `numpy.int64(12345678901234567)`
  is written `12345678901234567`. Added 2026-12-02 10:12 MST (issue
  #158): a numpy integer went through a double, and one past $2^{53}$
  lost its last digits.

## Interchange conventions (gabbro convention, 2026-11-05)

Written for interchange with DASCore (MIT), which reads and writes
this format from this document alone and imports nothing of gabbro's,
as gabbro imports nothing of DASCore's (the maintainer's ruling of
2026-11-05). Implemented as of 2026-11-05: both data formats in both
readers, the python writer and the tools that convert (`dd`, `convert`);
`epoch<i>`, `coord<i>` and `coord_<name>` in the python reader
(`RsfFile.epochs`, `coords`, `extra_coords`), tested in
`tests/io/test_interchange.py` with files DASCore wrote
(`tests/io/dascore/`). Since 2026-12-04 (issue #367) `transp`,
`spray` and `window` (its squeeze) move them with their axes, through
`gb_copy_meta_moved` (`src/cli/gbutil.h`). Not yet: the C reader's view
of the three keys, `reverse` dropping or reversing `coord<i>`, and
`segment` moving `epoch1` (issue #337).

### Two more data formats

| `data_format`    | `esize` | element                         |
|------------------|---------|---------------------------------|
| `native_double`  | 8       | host-order IEEE 754 binary64    |
| `native_short`   | 2       | host-order two's-complement int16 |

Both readers take both formats and the python writer writes them.
The names are the ones the reference implementation uses, observed
as a black box on m8r 4.2: `sfin` reports `native_double` as
`type=double`, and `sfdd type=short` writes `native_short`, which
`sfattr` reads. The reference tools' support for doubles is partial
(`sfattr` reports zeros for them and `sfdd` refuses float to
double), so a file meant for the reference tools is written as
`native_float`.

### Absolute time: `epoch<i>`

`epoch<i>` is a quoted string, an ISO 8601 UTC instant of the form
`YYYY-MM-DDTHH:MM:SS[.fffffffff]Z` with zero to nine fraction digits,
bound to axis $i$:

    epoch2="2017-09-18T00:00:00.000000000Z"

A reader takes it bare too, and a tool that copies it keeps the form
it was given (the grammar, above; issue #708). It is the absolute
time of the axis's zero. `o<i>` and `d<i>` stay
relative seconds and `unit<i>` is `"s"`, so the absolute time of
sample $j$ of axis $i$ is

$$t_j = E_i + o_i + j\thinspace d_i,$$

with $E_i$ the instant `epoch<i>` names. UTC is counted as POSIX time
and `numpy.datetime64` count it, without leap seconds.

- Keeping $o_i$ relative is what lets a tool that knows nothing of
  epochs stay correct: a window or a shift updates `o<i>` and carries
  `epoch<i>` forward as one of its input's free keys.
- A tool that moves axes (`transp`, `segment`) must move `epoch<i>`
  with the axis keys. `segment` turns the record's time into the
  window starts on axis 2, so the input's `epoch1` becomes `epoch2`
  and axis 1, the time within a window, carries none. A reader
  honours `epoch<i>` only when `unit<i>` is `"s"` and ignores it,
  with a warning, otherwise, which catches an epoch left behind on
  an axis that is no longer time and one that a transform to
  frequency made meaningless. It cannot catch one left on another
  axis in seconds. Amended 2026-12-04 00:12 MST (issue #367):
  `transp` kept every free key where it was, so after `plane=12` on
  a lag by time file the lag axis read as absolute time; it now
  moves `epoch<i>`, `coord<i>` and the value of `coord_<name>_axis`
  with their axes, as `spray` does for the axes it shifts up and
  `window` for the axes its squeeze moves.
- `o<i>` is never an epoch: the reference writer formats header
  floats at six significant digits (the third pass above), which
  would round a present-day epoch to tens of seconds.
- A reader also takes the key `starttime=`, float seconds since
  1970-01-01 UTC, as DASCore's RSF writer emitted it in 2026, as the
  epoch of the axis labelled `time`, when no `epoch<i>` is bound.
  Writers emit `epoch<i>`; a writer may also keep `starttime=` while it
  has older readers to serve, and a reader that finds both reads
  `epoch<i>` (the maintainer's ruling of 2026-11-05, so that DASCore
  keeps writing it).

### Irregular coordinates: `coord<i>`

`coord<i>="<path>"` names a one-axis RSF file, `native_double`, with
`n1` equal to `n<i>`, holding the coordinate of each sample of axis
$i$ in `unit<i>` (relative seconds when `epoch<i>` is bound). A
relative path resolves against the header's own directory, as `in=`
does. The coordinate file may itself be packed.

- `n<i>`, `d<i>` and `o<i>` stay bound, as an index axis when no
  better regular description exists, so every tool still runs on the
  samples.
- A reader that finds the coordinate file's `n1` different from
  `n<i>` ignores `coord<i>` with a warning: some tool changed the axis
  without knowing the key. A tool that windows, reorders or moves
  axis $i$ must drop or move `coord<i>`; until every tool does, the
  length check is the only guard, and a tool that reorders an axis
  without changing its length (`reverse`) is not caught by it.
- A coordinate that is not an axis (a latitude along a distance axis)
  is `coord_<name>="<path>"` with `coord_<name>_axis=<i>`, under the
  same rules.
  Added 2026-12-06 06:35 MST (part of issue #373): a `coord_<name>_axis`
  that is absent, is not an integer or names no axis of the file leaves
  `coord_<name>` ignored, with a warning. An integer here is what it
  is for `esize`, an optional minus sign and decimal digits of any
  length, and leading zeros change nothing: the python reader ended
  one of more than 4300 digits in a bare `ValueError`, and now warns
  of it by its first twenty characters and its count of digits.
- A gap between recordings is not an irregular coordinate: two
  recordings are two files.

### What a station table's third column holds: `vertical`

Added 2026-12-06 13:06 MST (issue #371, ruled by the maintainer on
2026-12-05 and confirmed as built on 2026-12-06 about 12:45 MST).
`vertical` is a quoted string, as `epoch<i>` is, in the header of a
table of stations, n1 = 3 by stations with x and y first:

    vertical="elevation"

says that the third column is elevation in metres, positive up, and
`vertical="depth"` that it is depth in metres, positive down.

- No tool of gabbro writes a station table today, so its maker sets
  the key: `gbput vertical=depth` on a table that exists, or
  `keys={'vertical': 'depth'}` in `gabbro.io.rsf.create`.
- Two tools read it, each for the table it takes: `ttfield` for
  `stations=`, which it reads as depth, and `datavec` for `recs=`,
  which it reads as elevation. No other tool and neither reader of
  the format looks at the key.
- A table that names the other quantity is refused in one sentence
  that says what the table holds and what the tool reads. The column
  is not negated: the two are not measured from the same datum.
- A value that is neither `"elevation"` nor `"depth"` is refused, the
  value named.
- A table without the key is read as before the key, to the same
  bytes, as depth by `ttfield` and as elevation by `datavec`, with one
  line on stderr that says the table does not say and what it was
  taken for.

`earthquake-location-v1.md` sect. 2 and `data-vector-v1.md` sect. 2
hold each tool to this.

### Metadata and history from another program

For a writer outside gabbro, so that its files read the same way
everywhere:

- One key per scalar attribute; a datetime as an ISO 8601 UTC string
  as for `epoch<i>`; a unit as its string form; anything nested or a
  list as one quoted JSON string, which the escapes above carry. Its
  quotes make the file one the reference reader refuses (above); a
  writer that wants both readers flattens the value into one key per
  scalar instead.
- An attribute whose name collides with a structural key (`n<i>`,
  `d<i>`, `o<i>`, `label<i>`, `unit<i>`, `epoch<i>`, `coord<i>`,
  `esize`, `data_format`, `in`) is written with the program's name
  and an underscore before it (`dascore_in`).
- Every value reads back as a string; a reader that wants types
  applies its own schema.
- History as `# ` lines, one per operation, under the gabbro history
  line rules above (`=` rendered `:`, nothing from a clock), opening
  with the program's name and version: `# dascore 0.1.24
  pass_filter(corners:'4')`. gabbro tools then carry them forward
  verbatim.

## Remaining known gaps

- `native_uchar` and other integer-byte formats.
- `.datapath` file semantics.
- Non-ASCII in string values: the readers agree on UTF-8 (the
  section above); `gbin --json` still passes a latin-1 byte through
  unescaped, so its output is not JSON for such a label (the
  2026-09-26 review, F17; pending on the C side).
- A short `ascii_float` binary reads to its end in the C tools and
  is refused by the python reader (F16; pending on the C side).
- Binary size edge cases beyond the exact guard above (exactly one
  element, very large).

None of these are blocking a Phase 1 reader; they can be
addressed as issues surface.

## Validation (2026-07-10)

`scripts/rsf_reader_prototype.py` is a 207-line throwaway Python
reader/writer implementing the grammar in this document. It:

- Parses each header via the token grammar above.
- Resolves the binary from either the `in="path.rsf@"` binary
  or an inline stream after the `\x0c\x0c\x04` separator.
- Emits a canonical header (fixed key order) plus a binary
  binary file at `<name>.rsf@`.

Run against the 54-file corpus at `~/dispersion_picker/`:

    total: 54  ok: 54  header_mismatch: 0  binary_mismatch: 0  errors: 0

All 54 files round-trip with byte-identical binaries. The spec
above is therefore complete enough for a Phase 1 production
reader to be written from. It is not yet frozen; the four gaps
listed above will be closed against real files that exhibit
them, when they surface.

This meets the Phase 0 I/O exit criterion in `PLAN.md` sect. 8.

## References

- `PLAN.md` sect. 4 (the data layer)
- `PLAN.md` sect. 4.1 (RSF specification)
- `CLEANROOM.md`
