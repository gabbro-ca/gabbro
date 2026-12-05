# Clean-room contribution policy

Updated 2026-12-03 14:56 MST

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
  to learn a parameter's name, type, and default. The ground is
  narrower than for black-box runs: `--help` prints text compiled
  into the binary, which is the program's own expression, so what
  may be taken from it is the facts it states, and a parameter's
  name, type, and default are facts, not expression. Its text is
  never copied: a parameter's meaning is written in our own words.
  Every `--help` read is recorded in `PROVENANCE.md` (the binary, the
  date, who read it, and the parameters learned), as sect. 5 asks of
  every external source; a read the log does not name did not
  happen under this rule. This and black-box comparison hold as
  long as the GPL-licensed code itself is never touched: no source,
  no selfdoc HTML, no wiki, no reference manual (ruled by the
  maintainer, 2026-09-26 10:52 MDT; `PLAN.md` sect. 3.2 says the
  same; the ground and the log line, 2026-10-12 00:05 MDT after the
  outside review).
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
- The maintainer's `CWP_CTEAM` tree, under the two-role protocol of
  ADR 0069: read by a reader session that writes no code, implemented
  by a writer session that reads no tree, with a reviewed functional
  specification between them. (Added 2026-12-03 14:56 MST, with the
  acceptance of ADR 0069. Another author's original work in that tree
  crosses only with that author's consent on record, ADR 0035.)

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

Documentation files are covered by CC-BY-4.0 (see `LICENSE-docs`) and
do not need per-file SPDX headers; `REUSE.toml` states the licence
for them, and names the set: everything under `docs/` (the Markdown
and the site theme beside it), every Markdown file at the repository
root (`PLAN.md`, `README.md`, `CLEANROOM.md`, `CONTRIBUTING.md`,
`HISTORY.md`, `PROVENANCE.md`), `CLA/README.md`, and the READMEs
beside the examples and the tests. The manuals under `docs/tools/`
are generated from the prose fields of `tools/<name>/tool.toml`,
whose header says Apache-2.0; that prose is contributed under both
licences (`CONTRIBUTING.md` sect. 1a and 3), which is what lets the
generated copy carry the documentation licence.

`Algorithm:` is for ported or derived work: a file whose code follows
a specific published method, or a maintainer's own program, closely
enough that a reader should check it against the source named. It
is not the citation a user is asked for: that is `references` in the
tool's `tool.toml`, which `gb doc`, `--help`, and the manual print
(`CONTRIBUTING.md` sect. 3). A tool with `references` and no
`Algorithm:` line is in order.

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

This gate has never been exercised: as of 2026-10-12 no SU file has
been vendored, `third_party/su/` does not exist, and the SU and SEG-Y
readers were written from the published formats
(`docs/design/su-license-audit.md`). What ci enforces today
(`scripts/check_third_party.py`) is the manifest form: every file
under `third_party/` is byte for byte what its `MANIFEST.toml` says,
nothing sits there unlisted, the licence is a permitted one, its
text is present, and `NOTICE` names the upstream. The script checks
none of conditions 1 to 7 above; they are verified by hand and
recorded in the manifest when a file lands. The first SU file to be
vendored adds the seven conditions to the manifest schema and to the
script's self-test in the same PR.

## 5. Contributor hygiene

- **DCO sign-off** (`Signed-off-by:`) on every commit. See
  `CONTRIBUTING.md`.
- "Madagascar source code" means any file of a Madagascar source
  distribution or repository (`github.com/ahay/src`, its mirrors, and
  any release tarball), in any version: the C, C++, and Python
  sources, the `SConstruct` files, the self-documentation, and the
  `book/` examples. If you have read Madagascar source code in the
  last 12 months, do not contribute to `python/gabbro/io/rsf*` or
  `src/libgb/`, nor to any tool whose Madagascar counterpart (the
  program of the same purpose, whatever its name) you have read in
  that time. You may contribute elsewhere. Say so in your PR
  (`CONTRIBUTING.md` sect. 2 has the declaration).
- The maintainer's own attestation, and the ruling that a Madagascar
  program he wrote himself is clean and may be read, are in
  `docs/design/maintainer-attestation.md` (2026-09-25).
- `PROVENANCE.md` records every external source consulted, per module.
  Update it in the same PR as the code that consulted it.
- A reader session records every file it opened in `PROVENANCE.md`; a
  session that has opened the tree contributes no code to the
  repository. (Added 2026-12-03 14:56 MST, with the acceptance of ADR
  0069.)

## 6. When in doubt, stop

If a task appears to require reading Madagascar source, stop and ask a
maintainer. If a license question is ambiguous, stop and ask. A slow
merge is cheaper than a legal remediation.
