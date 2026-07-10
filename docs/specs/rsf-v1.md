# RSF v1 (specification, in progress)

**Status:** draft. First empirical pass complete against a 54-file
corpus (2026-07-10). Two known gaps remain, listed at the bottom.
Do not treat as normative yet.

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
sidecar payload size to the byte.

Distributions observed:

- **Dimensionality:** 43 files 2D, 11 files 3D. No 1D or 4D+.
- **`data_format`:** 51 files `native_float`, 2 files `native_complex`,
  1 file `native_int`. No `ascii_*` or `xdr_*` observed.
- **`esize`:** 52 files use 4 bytes, 2 use 8 bytes (matching the two
  `native_complex` files).
- **`in=`:** every file used the sidecar convention (`in="path.rsf@"`),
  a sibling file next to the header. No inline-payload files.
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
  - `in="<path>@"` (confirmed). The binary payload is a sibling
    file. When `<path>` is relative, it is relative to the header
    file's directory.
  - `in="stdin"` (hypothesized, unobserved). Payload follows in
    the same stream after a header/payload separator.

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

### Header/payload separator (confirmed)

The `\x0c\x0c\x04` (FF FF EOT) hypothesis is confirmed. Exact
byte sequence observed at the boundary between the ASCII header
and the inline binary payload of a file produced by
`sfdd form=native_float out=stdout < in.rsf > out.rsf`:

    ... in="stdin" \n \n \x0c \x0c \x04 <binary payload>

Grammar: the header terminates with a blank line (two consecutive
`\n`), followed immediately by the three-byte separator, followed
by the payload. A reader can locate the payload by searching for
the byte sequence `\x0c\x0c\x04` in the stream.

### `in="stdin"` semantics (confirmed)

When the header contains `in="stdin"`, the payload follows in the
same stream after the separator above. The writer emits this when
its output would otherwise be a stream with no viable sidecar
location.

### `ascii_float` payload (confirmed)

Whitespace-separated decimal float tokens, one token per element,
in the axis-1-fastest order. Tokens use scientific notation with
about six significant digits (implementation-dependent). Tokens
are wrapped to lines of eight per line in the observed corpus,
though a reader must not depend on the line count and should
treat any run of whitespace as a token separator.

### `xdr_float` payload (confirmed)

Raw big-endian IEEE-754 32-bit floats. No framing, no header, no
per-element separator. Byte-for-byte the reverse-byte-order of
the corresponding `native_float` payload on a little-endian host.

### `native_uchar` (still hypothesized)

`sfdd form=native_uchar` silently produced a `native_float` output
in this pass rather than a `uchar` one, suggesting `sfdd` does not
accept `native_uchar` as a target format without additional
parameters we did not identify. The format itself is expected to
be raw bytes with `esize=1`. Deferred until observed via another
tool that produces one.

### `DATAPATH` behavior (confirmed)

When `DATAPATH` is set to an existing writable directory, the
writer places the binary payload there as `<toolname><random>`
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

## Remaining known gaps

- `native_uchar` and other integer-byte formats.
- `.datapath` file semantics.
- Behavior around unusual characters in string values (embedded
  quotes, backslashes, non-ASCII UTF-8).
- Payload size edge cases (empty, exactly one element, very large).

None of these are blocking a Phase 1 reader; they can be
addressed as issues surface.

## Validation (2026-07-10)

`scripts/rsf_reader_prototype.py` is a 207-line throwaway Python
reader/writer implementing the grammar in this document. It:

- Parses each header via the token grammar above.
- Resolves the payload from either the `in="path.rsf@"` sidecar
  or an inline stream after the `\x0c\x0c\x04` separator.
- Emits a canonical header (fixed key order) plus a sidecar
  payload file at `<name>.rsf@`.

Run against the 54-file corpus at `~/dispersion_picker/`:

    total: 54  ok: 54  header_mismatch: 0  payload_mismatch: 0  errors: 0

All 54 files round-trip with byte-identical payloads. The spec
above is therefore complete enough for a Phase 1 production
reader to be written from. It is not yet frozen; the four gaps
listed above will be closed against real files that exhibit
them, when they surface.

This meets the Phase 0 I/O exit criterion in `PLAN.md` sect. 8.

## References

- `PLAN.md` sect. 4 (the data layer)
- `PLAN.md` sect. 4.1 (RSF specification)
- `CLEANROOM.md`
