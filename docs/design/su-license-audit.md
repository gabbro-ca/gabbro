# Seismic Un*x license audit

**Status:** complete for the phase 6 gate, 2026-09-07. The
next-steps below are done and recorded; nothing is vendored, and the
`gabbro.io.su` module is implemented from `docs/specs/segy-v1.md`
and the SEG documents alone, with no SU source consulted for it.
The scancode step is deliberately deferred to the day a file is
actually vendored (see The scan, below).

## The reference release

- Tree: `github.com/JohnWStockwellJr/SeisUnix`, the CWP/SU
  repository of record on GitHub, commit
  `4db4181f654e474507721412bd333708b62f81a1` (master at audit
  time).
- Tarball sha256:
  `3b190f60a1d99bf0828e63f826b221bcc6f0880ae78122be62507ea82a93305c`
  (the GitHub archive of that commit).
- The tree states its release twice and disagrees with itself:
  `src/cwp_su_version` says Release 44R24 (2022-03-25), `README.md`
  says "RELEASE 4426". Either way it is far past Release 40, the
  BSD boundary of `PLAN.md` sect. 1.3.
- The root `LICENSE` and `src/LEGAL_STATEMENT` are the standard
  CSM 3-clause BSD text (copyright 2008), verified by reading them.

## What the scan found

The scan is grep-based (attribution and license text only; no
algorithm code was read), run 2026-09-07 on the tree above:

- **`LEGAL_STATEMENT` inventory**, seven files:
  - `src/LEGAL_STATEMENT`, `src/Maketars/LEGAL_STATEMENT`,
    `src/PotashCorp_SU/LEGAL_STATEMENT`,
    `src/SLT_SU/LEGAL_STATEMENT`: the BSD-3 text (2008).
  - `src/su/tutorial/LEGAL_STATEMENT`: the pre-R40 terms, copyright
    2002, including "The simple repackaging and selling of the SU
    package as is, as a commercial software product, is expressly
    forbidden". Exactly the housekeeping artifact `PLAN.md` sect.
    1.3 warned about. The tutorial directory is do-not-vendor.
  - `src/dsu/LEGAL_STATEMENT`: a 1994-1996 CSM permission notice,
    older than and different from the BSD text; not restrictive on
    its face, but not the root grant either. Do-not-vendor.
  - `src/BHP_SU_V7.0/LEGAL_STATEMENT`: copyright 2001 BHP
    Software, its own terms. Do-not-vendor without its own audit.
- **SEP lineage:** 385 files under `src/` name the Stanford
  Exploration Project, SEP, or Stanford in their text (the union
  of a "Stanford" scan, 263 files, and a word-boundary "SEP" scan,
  365). The list is committed as `docs/design/su-sep-files.txt`
  and every file on it is **reimplement-only** (gate condition 4).
  The package's own acknowledgements say SU is "partially based on
  Stanford Exploration Project (SEP) software", so the list is a
  floor, not a ceiling: absence from it is necessary, never
  sufficient, and the per-file gate still applies.
- **The export-control note** `PLAN.md` sect. 1.3 mentions was not
  found anywhere in this tree. If a file is ever vendored, search
  the CWP distribution of record for it and retain any such note
  in `NOTICE`.
- **`scancode-toolkit` was not run**: nothing is being vendored,
  so there is no `third_party/su/` to hold a `SCAN.json`, and the
  vendor-integrity gate (`scripts/check_third_party.py`) would
  rightly refuse an unmanifested file there. The scancode run and
  its committed `SCAN.json` land with the first vendored file, if
  that day comes.

## The situation

Seismic Un*x (SU) from Colorado School of Mines is the best available
donor codebase, but the popular summary "SU is BSD" oversimplifies the
license situation. See `PLAN.md` sect. 1.3 for the full reasoning.

Summary:

- From Release 40 (2007-04-10) forward, the CSM root `LICENSE` is a
  standard 3-clause BSD text.
- The tree still contains older `LEGAL_STATEMENT` files (e.g.
  `src/su/tutorial/LEGAL_STATEMENT`) carrying pre-R40 terms that are
  not permissive.
- Individual `.c` and `.h` files typically carry only a copyright
  line and inherit from the root `LICENSE`. That inheritance must be
  verified per-file, per-release.
- Some files trace back to the Stanford Exploration Project (SEP),
  whose licensing history is inconsistent. SEP-lineage files carry
  provenance risk that CSM's `LICENSE` cannot cure.

## Policy

Vendoring from SU is permitted but is a last resort. See the gate in
`CLEANROOM.md` sect. 4 (all seven conditions must hold).

**Reimplementation from the published algorithm is always preferred.**
SU's C is 1990s-vintage (global `SEGY tr`, `getpar` globals, no bounds
checking). Porting it forward often costs more than rewriting from the
algorithm, and reimplementation carries no provenance risk.

## To do

All four next-steps of the original stub are resolved above: the
reference release is pinned, the SEP-attributed files are
enumerated and marked reimplement-only, the export-control notice
was searched for and its absence recorded, and the scancode run is
deferred, with its trigger stated, to the first vendored file.

## References

- `PLAN.md` sect. 1.3 (SU: usable, but audit before you touch it)
- `PLAN.md` sect. 3.3 (SU vendoring gate)
- `CLEANROOM.md` sect. 4
