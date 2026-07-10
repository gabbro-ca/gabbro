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

Code license: **to be decided** (see `PLAN.md` sect. 11.1). Documentation
will be **CC-BY-4.0**.

Contributions are accepted under the DCO (see `CONTRIBUTING.md`). By
opening a PR you agree that your contribution will be released under
whatever permissive license the project settles on (Apache-2.0, BSD-3, or
MIT). If that is not acceptable, wait for the decision to land.
