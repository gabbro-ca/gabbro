# RSF v1 (specification, to be authored)

**Status:** stub. This document is the Phase 0 exit criterion for
the I/O layer. It must be complete, empirically derived, and validated
against a corpus of at least 50 real `.rsf` files before Phase 1
begins.

## Method

Per `PLAN.md` sect. 4.1, this spec is derived by:

1. Obtaining or generating a corpus of `.rsf` files (from installed
   Madagascar binaries operating on public data, from collaborators,
   from SEG open datasets).
2. Running `scripts/rsf_probe.py` (to be written in Phase 0). It
   hex-dumps headers, enumerates observed keys, infers types, and
   reports statistics.
3. Writing this spec in our own words, as a formal grammar (ABNF)
   plus a semantics section.
4. Validating: our reader must round-trip 100% of the corpus, and
   `sfin`/`sfattr` must agree with `gbin`/`gbattr` on every file.

**None of this involves reading Madagascar source.** See
`CLEANROOM.md` sect. 1.

## Expected content (hypotheses to verify, not received truth)

Any of the below is subject to correction from the corpus.

- Header is ASCII, a whitespace-separated sequence of `key=value`
  tokens plus free-form prose that parsers ignore. Values may be
  quoted with `"` or `'`.
- History accumulates: each program appends its command line and its
  parameters. Later assignments of a key override earlier ones. The
  header is therefore both metadata and a provenance log.
- Axis metadata: `n1..n9` (samples), `d1..d9` (interval), `o1..o9`
  (origin), `label1..9`, `unit1..9`. Axis 1 is fastest-varying
  (contiguous).
- `esize`: bytes per element.
- `data_format`: `native_float`, `native_int`, `native_complex`,
  `native_uchar`, `ascii_float`, `xdr_float`. `native_*` means host
  byte order; `xdr_*` means big-endian IEEE.
- `in=`: path to the binary payload, OR `in="stdin"` meaning the
  payload follows in the same stream after a separator sequence.
  Expected separator: `\x0c\x0c\x04` (verify empirically).
- `data_format=ascii_*` payloads are whitespace-separated text.
- `datapath` environment variable or `.datapath` file controls where
  a writer places the binary.

Write the ABNF from what you observe. If any of the above is wrong,
correct the spec and note it here. Do not go look at `file.c` to
resolve a disagreement.

## To do (Phase 0 tasks)

- [ ] Assemble the corpus. Record its provenance in `PROVENANCE.md`.
- [ ] Write `scripts/rsf_probe.py`.
- [ ] Draft the ABNF grammar in this file.
- [ ] Write the semantics section.
- [ ] Write a 300-line throwaway Python reader and demonstrate 100%
      round-trip on the corpus.
- [ ] Cross-check `gbin`/`gbattr` prototype output against `sfin`/`sfattr`.

## References

- `PLAN.md` sect. 4 (the data layer)
- `PLAN.md` sect. 4.1 (RSF specification)
- `CLEANROOM.md`
