# Seismic Un*x license audit

**Status:** stub. Complete before any file from SU is vendored.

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

- Identify the specific SU release we will treat as the reference.
- Enumerate files with SEP attribution and mark them as reimplement-only.
- Record the export-control notice from CSM in `NOTICE` if any file is
  vendored.
- Run `scancode-toolkit` or `licensecheck` against the reference release
  and commit the output under `third_party/su/SCAN.json`.

## References

- `PLAN.md` sect. 1.3 (SU: usable, but audit before you touch it)
- `PLAN.md` sect. 3.3 (SU vendoring gate)
- `CLEANROOM.md` sect. 4
