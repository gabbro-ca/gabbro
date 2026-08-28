# gabbro

A clean-room, permissively licensed rewrite of a self-describing
multidimensional array processing framework. RSF-compatible.

**Status:** Phases 0 through 2 are complete and gated: the C core,
the python RSF implementation, all 25 Tier 1 command-line tools, and
most of the flow engine. Phase 3 (flow engine v1) is next. See
`PLAN.md` for the full design and roadmap, and the
`docs/phase-*-review.md` files for what each gate measured.

The project name is provisional and lives in a single constant
(`meta/project.toml`). It is not the point. See `docs/adr/0001-name.md`.

## Quick start

A C99 compiler and make, nothing else:

```sh
make                            # builds build-make/gb and the gb* links
make test WERROR=1              # 282 end-to-end checks, no python needed
```

A first pipeline, checkable by hand:

```sh
export PATH="$PWD/build-make:$PATH"
gbspike n1=1000 n2=100 k1=500 mag=2 | gbwindow f1=300 n1=400 j2=2 | \
    gbsmooth rect1=3 | gbattr
```

`gb list` names every tool, `gb doc <tool>` prints its parameter
reference, `gb find <pattern>` searches all of them, and every tool
answers `--help`. The longer walk-through is
`docs/getting-started.md`; coming from Madagascar, read
`docs/m8r-differences.md`.

## Reading order

1. `docs/getting-started.md` to use the software.
2. `PLAN.md` for the complete design, legal reasoning, and roadmap.
3. `CLEANROOM.md` for the binding contribution rules. Read before writing
   any code that touches I/O, tool interfaces, or the flow engine.
4. `CONTRIBUTING.md` for the DCO sign-off and PR workflow.
5. `docs/adr/` for the decisions already made.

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
