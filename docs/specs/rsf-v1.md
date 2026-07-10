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

## Known gaps to close

The spec is incomplete until each of these has been observed and
described:

1. **Header/payload separator sequence.** Generate one file that
   inlines its payload after the header (write the output of an
   `sf*` pipe to a plain file with `in=stdin` semantics). Confirm
   or refute the `\x0c\x0c\x04` hypothesis. Record the exact bytes.
2. **`ascii_float` payload format.** Force with
   `sfdd form=ascii_float < in.rsf > out.rsf`. Describe how numeric
   tokens are separated.
3. **`xdr_float` payload format.** Force with `sfdd form=xdr_float`.
   Confirm big-endian IEEE-754 and record whether any framing is
   added.
4. **`native_uchar`** or byte-typed payload. Force by writing a
   mask or index file.
5. **`datapath` behavior.** Set the `DATAPATH` environment variable
   or place a `.datapath` file and observe where sidecar files
   land relative to the header.
6. **Higher axis counts.** Generate a 4D or 5D file (e.g. through
   spraying) and confirm `n4..n9` behave the same as `n1..n3`.

Each of these is a black-box observation of installed Madagascar
binaries acting on data the user owns. See `CLEANROOM.md` sect. 2.

## References

- `PLAN.md` sect. 4 (the data layer)
- `PLAN.md` sect. 4.1 (RSF specification)
- `CLEANROOM.md`
