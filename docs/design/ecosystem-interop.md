# Ecosystem interop: DASCore, obspy, seispy

Updated 2026-11-06 10:07 MST

Assessment of how gabbro sits relative to the Python seismology
ecosystem. Written 2026-09-04 ahead of Phase 5 (converters, Store ABC,
SEG-Y). Companion to `dependency-policy.md`.

## DASCore (dascore.org, MIT)

Verdict: favorable, likely a help going forward. Core object is the
`Patch`: an N-D numpy array plus a coordinate dict and validated attrs,
inspired by xarray's `DataArray`. Container type is the `Spool`.
MIT and numpy-native. By the maintainer's ruling of 2026-11-05 it is
**not** a gabbro dependency, not even an optional extra: the two
interoperate at the file and spec level, and neither imports the other.

### What works today

- DASCore ships an RSF writer: class `RSFV1` in `dascore.io.rsf.core`,
  write-only, tested by the DASCore project against Madagascar 3.1-git.
  Since gabbro RSF v1 (`docs/specs/rsf-v1.md`) is a respec of the same
  on-disk format, `patch.io.write(..., "rsf")` output should open with
  `gabbro.open()` unmodified. Tested 2026-11-05 on DASCore `dev` at
  `5a9c1839`: it does not. The single-file output has no `\x0c\x0c\x04`
  separator before the binary, so `gabbro.open()` refuses it at the
  1 MiB header cap and m8r 4.2 `sfattr` fails; with the separator added
  both read it, and the samples equal the patch's cast to float32. The
  writer fixes are under way on the DASCore side (2026-11-05).
  *2026-11-06 10:07 MST: fixed by DASDAE/dascore#1459, merged to `dev` as `a8c78b5a`.
  On `dev` at `9ccc7b2e` the single-file output carries the separator
  and `epoch<i>` to the nanosecond, and `gabbro.open()` reads it
  exactly; it is the committed fixture `tests/io/dascore/packed.rsf`.
  The two-file output names its binary by absolute path, so it is
  checked from scratch (`make_fixtures.py --split`), not committed.*
- The reverse direction is nearly mechanical. `RsfFile.array` is a
  read-only `np.memmap` (DASCore wants patch data read-only, so it can
  back a `Patch` zero-copy), and `Axis(n, d, o, label, unit)` maps 1:1
  onto an evenly-sampled DASCore coordinate:

  ```python
  import numpy as np, dascore as dc, gabbro

  f      = gabbro.open('shots.rsf')
  coords = {ax.label.lower(): ax.o + np.arange(ax.n) * ax.d
            for ax in reversed(f.axes)}
  patch  = dc.Patch(data=f.array, coords=coords,
                    dims=tuple(coords), attrs=dict(f.header))
  ```

  Note the `reversed()`: `f.shape` is numpy order, reversed from the
  header's `n1, n2, ...` order (see the warning in
  `python/gabbro/io/rsf.py`).
- Writing back is `rsf.create(path, axes, dtype, keys=..., pack=True)`;
  `pack=True` sidesteps the `GB_DATAPATH` requirement (ADR 0013) and
  yields one self-contained file.

### Extension point

DASCore discovers formats through entry-point `FiberIO` plugins
(`get_format` / `scan` / `read` / `write`). gabbro registers none: an
entry point in gabbro's `pyproject.toml` would import DASCore and make
it a dependency in all but name, and a plugin named RSF would collide
with DASCore's own `RSF__V1` (2026-11-05). A reader of gabbro's RSF
conventions, and possibly of the ChunkStore (`docs/specs/chunkstore-v1.md`),
belongs in DASCore next to `RSFV1`, written from gabbro's specs;
Aaron is writing it now, with fixes to `RSFV1` (2026-11-05). gabbro's
side of the contract is its specs and a conformance corpus.

### Friction points

1. RSF axes are strictly `o + i*d`: no irregular coordinate arrays. A
   Patch with gapped time or uneven channel spacing cannot round-trip
   losslessly. Workarounds (sidecar coordinate file, JSON-in-a-string
   header key) are not gabbro conventions today.
2. No datetime type. DASCore time coords are `np.datetime64`; RSF holds
   float seconds, with the epoch needing a custom key (`time_start=` or
   similar). A convention must be fixed before a bridge is written.
3. Dtype gap: gabbro supports f4/i4/c8/u1 only. DASCore patches are
   often float64 after processing; some instruments produce int16. Both
   need casts on write.
4. Metadata is flat `key=value` strings; DASCore's `PatchAttrs`
   (pydantic, Pint units, history list) needs flattening.
5. History: `RsfFile.history` now returns the `# ` stamp lines,
   oldest first, so gabbro's own history survives a Python round-trip.
   DASCore's `attrs.history` has no mapping onto them yet.
6. Any bridge must stay on DASCore's numpy-level API and avoid its
   optional obspy conversion path (see below).

## obspy (LGPL-3.0)

- Overlap: SEG-Y I/O and generic signal processing (filter, taper,
  resample) duplicate planned Phase 5 gabbro work.
- Gaps: trace-oriented `Stream`/`Trace` model (1-D time series per
  trace), no N-D regularly sampled cube, weak out-of-core story. Not a
  substitute for the RSF cube model.
- Collisions: LGPL-3.0, prohibited as a dependency (see
  `dependency-policy.md` and `PLAN.md` sect. 5.6). The same discipline
  as `CLEANROOM.md` applies: gabbro SEG-Y is written from the SEG
  standard, never from obspy or segyio source. DASCore's obspy path is
  off-limits by extension.
- Unique value gabbro should not duplicate: FDSN clients, instrument
  response removal, taup travel times. Users who need these use obspy
  directly; interop is file-level, never import-level.

## seispy (github.com/xumi1993/seispy, GPL-3.0)

Receiver-function package by Mijian Xu, built on obspy: deconvolution,
H-k stacking, CCP stacking (profile and 3-D), crustal anisotropy,
moveout correction and depth conversion.

- Overlap with gabbro: essentially none at the data-model or
  infrastructure level. It is specialized earthquake seismology, not
  processing infrastructure.
- Gap it fills: receiver functions, which neither gabbro nor DASCore
  addresses. No plan to duplicate.
- Collisions: GPL-3.0, stricter than LGPL, prohibited as a dependency a
  fortiori, and its source is off-limits under the same cleanroom
  discipline. Interop, if ever wanted, would be file-level (SAC via a
  future converter).

## Summary table

| Library | License | Depend? | Read source?        | Interop mode            |
|---------|---------|---------|---------------------|-------------------------|
| DASCore | MIT     | no      | yes, not `io/segy/` | file-level, by spec     |
| obspy   | LGPL-3.0| no      | no                  | file-level only         |
| seispy  | GPL-3.0 | no      | no                  | file-level only, if ever|

DASCore's `dascore/io/segy/` describes itself as based on obspy's
SEG-Y implementation, so it is never read for gabbro work. SEG-Y is
done gabbro's way: `python/gabbro/io/segy.py`, written from the SEG
standard (`docs/specs/segy-v1.md`).
