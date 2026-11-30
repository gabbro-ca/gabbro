# SAC binary time series: spec, v1

Updated 2026-11-30 12:17 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed**, with the bridges of
`docs/specs/specfem3d-bridge-v1.md`, which need it to hand Green's
functions to an MTUQ client without ObsPy. Written from the published
description of the SAC binary file format (the data file format
chapter of the SAC user manual, IRIS), as the session's author knew
it, and checked on 2026-11-16 against the files `mt_sf3d_collect.py`
wrote, read as data: `gabbro.io.sac` reads two of them (a moment and a
force Green's function of model D) to the same samples, `b`, `delta`
and component name as ObsPy 1.4.2 reading them as a black box, and
ObsPy reads a file `gabbro.io.sac` wrote to the same samples, `b` and
`delta`. No SAC, ObsPy or other reader's source was consulted.

## 1. Scope

`gabbro.io.sac` reads and writes the evenly sampled time series and
nothing else: header type `iftype` = 1 (ITIME), `leven` = 1, one
channel per file, four-byte floats. Spectral, unevenly sampled and
XY files are refused on read and never written.

## 2. Layout

A file is a 632-byte header followed by `npts` samples. Every word is
four bytes in one byte order, the writer's; the reader settles the
order by the header version `nvhdr` (integer word 6), which must read
6 or 7.

| bytes | words | content |
|:--|:--|:--|
| 0 to 279 | 70 floats | `delta` 0, `depmin` 1, `depmax` 2, `scale` 3, `b` 5, `e` 6, `o` 7, `a` 8, `stla` 31, `stlo` 32, `stel` 33, `stdp` 34, `evla` 35, `evlo` 36, `evel` 37, `evdp` 38, `mag` 39, `dist` 50, `az` 51, `baz` 52, `gcarc` 53, `depmen` 56, `cmpaz` 57, `cmpinc` 58 |
| 280 to 439 | 40 integers | `nzyear` 0, `nzjday` 1, `nzhour` 2, `nzmin` 3, `nzsec` 4, `nzmsec` 5, `nvhdr` 6, `npts` 9, `iftype` 15, `idep` 16, `iztype` 17, `leven` 35, `lpspol` 36, `lovrok` 37, `lcalda` 38 |
| 440 to 631 | 192 bytes of text | `kstnm` 0 (8 bytes), `kevnm` 8 (16), `khole` 24, `ko` 32, `ka` 40, ten `kt0` to `kt9` 48 to 127, `kf` 128, three `kuser` 136 to 159, `kcmpnm` 160, `knetwk` 168, `kdatrd` 176, `kinst` 184 (8 bytes each) |
| 632 on | `npts` floats | the samples |

Word numbers count from 0 within their block; text offsets are bytes
within the text block. The words and fields not named are carried as
unset by the writer and ignored by the reader.

## 3. Values

- An unset float is $-12345.0$, an unset integer $-12345$, an unset
  text field `-12345` padded with spaces. The reader omits unset
  values from the header it returns.
- Text is ASCII, padded with spaces to its width; a value wider than
  its field is refused by the writer.
- `b` is the time of the first sample and `e` of the last, in
  seconds; the writer computes `e = b + (npts - 1) delta`, `npts`, and
  `depmin`, `depmax` and `depmen`, and sets `nvhdr` 6, `iftype` 1,
  `leven` 1 and `iztype` 9.
- The reader refuses a file whose size is not $632 + 4\thinspace n_{\rm pts}$.

## 4. Tests

`tests/bridge/test_bridge.py`: files built by `struct.pack` alone are
read in both byte orders; written files read back sample for sample in
both orders, with the text fields and the computed values; a
truncated file, a file with no version, a zero interval and an
over-long text value are refused.
