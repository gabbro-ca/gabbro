# gabbro

A clean-room, permissively licensed rewrite of a self-describing
multidimensional array processing framework. RSF-compatible.

**Status:** Phase 0 (legal and design foundation). No production code yet.
See `PLAN.md` for the full design and roadmap.

The project name is provisional and lives in a single constant
(`meta/project.toml`). It is not the point. See `docs/adr/0001-name.md`.

## Reading order

1. `PLAN.md` for the complete design, legal reasoning, and roadmap.
2. `CLEANROOM.md` for the binding contribution rules. Read before writing
   any code that touches I/O, tool interfaces, or the flow engine.
3. `CONTRIBUTING.md` for the DCO sign-off and PR workflow.
4. `docs/adr/` for the decisions already made.

## Non-goals

- Not a fork of, drop-in replacement for, or bit-compatible successor to
  any existing GPL package.
- Not a GUI, not a data management system, not a plotting library.

## License

- **Code:** Apache License 2.0. See `LICENSE`. Every source file carries
  `SPDX-License-Identifier: Apache-2.0`.
- **Documentation:** Creative Commons Attribution 4.0 International
  (CC-BY-4.0). See `LICENSE-docs`. Applies to Markdown under `docs/`
  and to the policy files at the repository root (`PLAN.md`,
  `README.md`, `CLEANROOM.md`, `CONTRIBUTING.md`, `HISTORY.md`,
  `PROVENANCE.md`).

Contributions are accepted under the DCO (see `CONTRIBUTING.md`). A CLA
derived from the Apache ICLA/CCLA will follow (see task in `PLAN.md`
sect. 11.7).
