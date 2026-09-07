# openSeaSeis license audit

**Status:** stub, deliberately. Complete before any file from
openSeaSeis or Seaseis is vendored. The audit's main driver
evaporated in phase 6: the SEG-Y rev 1/rev 2 reader and writer
(item 1 below) were reimplemented from the SEG standard documents
(`docs/specs/segy-v1.md`, `gabbro.io.segy`) with no Seaseis source
consulted, so nothing remains that would plausibly be vendored
from here. The gate stands for whoever reopens the question.

## The situation

Seaseis (author: Bjorn Olofsson, originally CGGVeritas) has a mixed
distribution history:

- **Mainline `seaseis`** on SourceForge (`sourceforge.net/projects/seaseis/`)
  ships under **GPLv3**. That is copyleft-viral and is a hard stop
  for vendoring under this project's permissive strategy.
- **openSeaSeis** / `oseis`, later releases and GitHub forks, are
  claimed to ship under **Apache-2.0**. This claim must be verified
  per release and per file before we act on it.

## What is valuable to us

Ranked by expected work saved:

1. **SEG-Y r1 and r2 reader/writer.** The `csSegyReader` and
   `csSegyWriter` family (or their openSeaSeis equivalents). Handles
   IBM-float conversion, endianness, extended textual headers.
   Vendoring this saves weeks of implementation and testing.
2. **Trace-header (CSEIS) abstraction.** A clean, well-documented
   header model. Useful as a reference even if not vendored.
3. **CWP/SU-lineage signal-processing kernels** (bandpass, NMO,
   filters). Value is low here; algorithms are published and the
   implementations are 1990s-vintage. Reimplement.

## What is NOT valuable

- Job-flow XML DSL. Different paradigm from PLAN sect. 6.
- X11 GUI, Java frontend. Out of scope per PLAN sect. 5.7.

## Policy

Vendoring from openSeaSeis is permitted but is a last resort. See
the gate in `CLEANROOM.md` sect. 4 (all seven conditions must hold),
adapted from SU:

1. The file comes from a release with a permissive root `LICENSE`
   (Apache-2.0 or BSD, verified in the specific tag).
2. The file's own header does not contradict that grant. Watch
   for stray `GPL` notices left over from the mainline branch.
3. The file is not referenced by, or adjacent to, any GPL-only
   directory in the release.
4. There is no undocumented Seismic-Un*x, SEP, or CWP lineage in
   the file or its `Credits:` block. Any such file needs the same
   audit as SU vendoring (see `su-license-audit.md`).
5. There is a one-paragraph justification of why reimplementation
   from the algorithm was rejected.
6. The file is placed under `third_party/seaseis/`,
   byte-for-byte unmodified, with any needed adaptation done in a
   separate `shim.c`.
7. `NOTICE` is updated with the author copyright.

If any of 1 to 4 fails: **reimplement from the SEG standard**, do
not vendor.

## To do (before Phase 5 / Phase 6)

- Identify the specific openSeaSeis release we will treat as the
  reference. Prefer the newest tag with a clear Apache-2.0 root
  `LICENSE`.
- Enumerate files with CGG, SU, SEP, or CWP attribution and mark
  them reimplement-only.
- Run `scancode-toolkit` or `licensecheck` against the reference
  release and commit the output under
  `third_party/seaseis/SCAN.json` (if we end up vendoring).
- Record author attributions in `NOTICE` per file vendored.

## References

- `PLAN.md` sect. 1 (legal foundation)
- `PLAN.md` sect. 3.3 (SU vendoring gate; the same gate applies here)
- `CLEANROOM.md` sect. 4
- `docs/design/su-license-audit.md`
