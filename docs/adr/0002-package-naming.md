# ADR 0002: Package family naming

**Status:** accepted
**Date:** 2026-07-09
**Deciders:** aaronjgirard

## Context

The project will grow into multiple packages: the core (`gabbro`), a
plotting extra, a wave-equation modeling package, an imaging package,
and potentially more. Each is a candidate for its own name, its own
repo, and its own PyPI slot.

The temptation is to give each one a distinct geologic name: `basalt`,
`peridotite`, `dike`, `moho`. That would be a stratigraphic family
matching the theme of ADR 0001. It would also be expensive and fragile.

## Decision

**One brand, boring descriptive suffixes.**

- Core: `gabbro`
- Plotting: `gabbro-plot`
- Wave modeling: `gabbro-wave`
- Imaging / migration: `gabbro-image`
- Full-waveform inversion: `gabbro-fwi`

Not `Basalt`, not `Peridotite`, not `Dike`.

## Why

- **N-package family costs N trademark searches, N registrations, and
  N squatting opportunities** for zero additional recognition.
- **The scheme over-determines the repo split.** A future decision to
  merge plotting and imaging becomes "which mineral wins?" rather than
  a technical question.
- **It breaks entirely on rename.** If ADR 0001 is ever superseded,
  a family of unrelated geologic names doesn't rename with it. Suffixed
  names do (`scripts/rename_project.py` handles them uniformly).
- **The theme survives in the artwork**, not the identifiers. That is
  where a theme belongs and where it is one file.

## Consequences

- The suffixes are descriptive English words, not brand assets. They
  do not need trademark protection of their own.
- Each subpackage still lives in its own repo (per PLAN sect. 5.4 for
  Tier 3), but its name is derived from the core name at build time.
- If a subpackage grows into its own project with independent
  identity, it can fork off with a new name at that point. Nothing
  here forecloses that.

## References

- `PLAN.md` sect. 2.4 (naming as configuration)
- `PLAN.md` sect. 5.4 (Tier 3 lives in separate repos)
- ADR 0001 (project name)
