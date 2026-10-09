# Clean-room contribution policy

Updated 2026-09-26 10:52 MDT

These rules are binding on every contributor and on any agentic tool
operating in this repository. Violating them can void the legal argument
that lets this project exist at all. See `PLAN.md` sect. 1 and sect. 3.

## 1. Prohibited actions

You MUST NOT:

- `git clone`, `pip download`, `curl`, or otherwise fetch the Madagascar
  source tree (any mirror of `github.com/ahay/src` or
  `sourceforge.net/projects/rsf`) into any working directory attached to
  this repo.
- Read, `cat`, `view`, `grep`, or open any file from a Madagascar source
  distribution while working on this repo.
- Read Madagascar's wiki, selfdoc HTML, or reference manual, or paste any
  portion of any of its text (an installed binary's `--help` output
  included, sect. 2) into a file, docstring, commit message, or design doc.
- Copy code from any GPL, LGPL, AGPL, or other copyleft project into
  `src/` or `python/`.
- Accept a contribution whose provenance you cannot state.

## 2. Permitted sources of knowledge

- Published papers, textbooks, and standards. Cite them.
- The behavior of installed Madagascar or SU binaries as a black box.
  Running a binary on data you own and observing its output is
  fact-finding, not copying. Program output is not covered by the
  program's copyright (GPLv2 sect. 0).
- The `--help` output of an installed Madagascar binary, read only,
  to learn a parameter's name, type, and default. Its text is never
  copied: a parameter's meaning is written in our own words. This
  and black-box comparison hold as long as the GPL-licensed code
  itself is never touched: no source, no selfdoc HTML, no wiki, no
  reference manual (ruled by the maintainer, 2026-09-26 10:52 MDT; `PLAN.md`
  sect. 3.2 and `CLAUDE.md` say the same).
- Real `.rsf` files.
- Seismic Un*x source, subject to sect. 4 below.
- Any Apache-2.0, BSD, MIT, ISC, Zlib, BSL, Unlicense, or CC0 project.
- Any CC-BY-4.0 work (ADR 0017), with three qualifications. No patent
  grant travels with it: the Apache-2.0 patent grant on a gabbro tool
  derived from a CC-BY work comes from the gabbro contributor alone,
  never from the upstream author. Attribution must travel in the source
  file's provenance header, not in a README. And no other CC license is
  admitted by this line: CC-BY-SA, CC-BY-NC, and CC-BY-ND stay out
  (CC0 is already listed above).

## 3. Provenance headers

Every source file, no exceptions:

<!-- REUSE-IgnoreStart -->
```
SPDX-License-Identifier: Apache-2.0
SPDX-FileCopyrightText: <year> The gabbro authors
Provenance: <one of the three forms below>
Algorithm:  <paper citation, if applicable>
```
<!-- REUSE-IgnoreEnd -->

Documentation files (Markdown under `docs/`, plus `PLAN.md`, `README.md`,
`CLEANROOM.md`, `CONTRIBUTING.md`, `HISTORY.md`, `PROVENANCE.md`) are
covered by CC-BY-4.0 (see `LICENSE-docs`) and do not need per-file SPDX
headers.

`Provenance:` is exactly one of:

- `original work.`
- `derived from <upstream>, <license>, see third_party/<x>/MANIFEST.toml`
- `implements <standard/spec>, see docs/specs/<x>.md`

CI rejects any source file lacking an SPDX line or a `Provenance:` line
(gate lands with the first source file, not in Phase 0).

## 4. Seismic Un*x vendoring gate

To vendor any file from SU, ALL must hold, and be recorded in
`third_party/su/MANIFEST.toml`:

1. It comes from a release at or after Release 40, whose root `LICENSE`
   is the standard 3-clause BSD text.
2. Its own header does not contradict that grant.
3. It is not referenced by, or adjacent to, a pre-R40 `LEGAL_STATEMENT`.
4. There is no visible Stanford Exploration Project (SEP) attribution in
   the file or its `Credits:` block.
5. There is a one-paragraph justification of why reimplementation from
   the algorithm was rejected.
6. The file is placed under `third_party/su/`, byte-for-byte unmodified,
   with any needed adaptation done in a separate `shim.c`.
7. `NOTICE` is updated with the CSM copyright and the SU citation.

If any of 1 to 4 fails: reimplement from the algorithm. Do not vendor.

## 5. Contributor hygiene

- **DCO sign-off** (`Signed-off-by:`) on every commit. See
  `CONTRIBUTING.md`.
- If you have read Madagascar source code in the last 12 months, do not
  contribute to `python/gabbro/io/rsf*` or `src/libgb/`. You may
  contribute elsewhere. Say so in your PR.
- The maintainer's own attestation, and the ruling that a Madagascar
  program he wrote himself is clean and may be read, are in
  `docs/design/maintainer-attestation.md` (2026-09-25).
- `PROVENANCE.md` records every external source consulted, per module.
  Update it in the same PR as the code that consulted it.

## 6. When in doubt, stop

If a task appears to require reading Madagascar source, stop and ask a
maintainer. If a license question is ambiguous, stop and ask. A slow
merge is cheaper than a legal remediation.
