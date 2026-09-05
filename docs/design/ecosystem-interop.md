# Ecosystem interop: DASCore, obspy, seispy

Assessment of how gabbro sits relative to the Python seismology
ecosystem. Written 2026-09-04 ahead of Phase 5 (converters, Store ABC,
SEG-Y). Companion to `dependency-policy.md`.

## DASCore (dascore.org, BSD-3)

Verdict: favorable, likely a help going forward. Core object is the
`Patch`: an N-D numpy array plus a coordinate dict and validated attrs,
inspired by xarray's `DataArray`. Container type is the `Spool`.
BSD-3, numpy-native, safe to depend on under the dependency policy.

### What works today

- DASCore ships an RSF writer: class `RSFV1` in `dascore.io.rsf.core`,
  write-only, tested by the DASCore project against Madagascar 3.1-git.
  Since gabbro RSF v1 (`docs/specs/rsf-v1.md`) is a respec of the same
  on-disk format, `patch.io.write(..., "rsf")` output should open with
  `gabbro.open()` unmodified. Untested as of this writing; a smoke test
  is the first Phase 5 action item here.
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
(`get_format` / `scan` / `read` / `write`). A thin gabbro-backed reader
plugin would slot in without touching DASCore core; gabbro's Python
package depends only on `numpy>=1.24` with no compiled extension, so it
is a lightweight dependency from DASCore's side. Strategically this
gives gabbro DASCore's entire ingest surface (SEG-Y, ProdML, vendor
DAS HDF5 formats) before gabbro's own SEG-Y module exists, and gabbro's
`.prov.json` provenance sidecar (`docs/specs/gabbro-prov-1.md`) offers
DASCore workflows something they lack.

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
5. Python `parse_header` drops header prose, so history lines do not
   survive a Python round-trip (the C core preserves them; `f.history`
   is promised in `PLAN.md` sect. 4 and unimplemented).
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

| Library | License | Depend? | Read source? | Interop mode            |
|---------|---------|---------|--------------|-------------------------|
| DASCore | BSD-3   | yes     | yes          | import-level, FiberIO   |
| obspy   | LGPL-3.0| no      | no           | file-level only         |
| seispy  | GPL-3.0 | no      | no           | file-level only, if ever|
