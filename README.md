# gabbro

Updated 2026-10-09 21:43 MDT

A clean-room, permissively licensed rewrite of a self-describing
multidimensional array processing framework. RSF-compatible.

**Status:** Phases 0 through 7 are complete: the C core, the
python RSF implementation, 67 command-line tools, 59 of them held
to an independent reference and the eight that read, copy, convert,
or draw (`in`, `cp`, `dd`, `disfil`, `convert`, `grey`, `wiggle`,
`graph`) to round trips, goldens, and smoke checks (PocketFFT
vendored for the spectral ones, no FFTW anywhere, ci-enforced), the
flow engine (`gb plan / why /
run / clean`, content-addressed rebuilds, provenance sidecars,
`gb run --jobs N`, the pipeline DSL, `f.map` and `f.fetch`), the
cluster (the sbatch, array, and srun executors, `gb status /
cancel / resources suggest`), the binary layout rule with
`gb orphans` and `gb lineage`, and a searchable pdf manual
(`make manual`), and the phase 6 formats and plotting: SEG-Y rev
0/1/2 and SU readers and writers built to the published standards,
the Zarr v3 chunked store (`gbin` reads it too), one `gbconvert`
with every pair named, and `gbgrey`/`gbwiggle`/`gbgraph`, with
byte-identical round trips proven on public USGS lines and a real
continuous vendor file. `docs/phase-6-review.md` is phase 6's gate
packet. Phase 7 (the sibling repositories, ADR 0014, and the
passive-seismic tools) closed on 2026-09-25; `docs/phase-7-review.md`
is its gate packet. **Phase 8 (narrative documentation and
reproducible examples) is in review**: its deliverables are in the
tree, and `docs/phase-8-review.md` says which exit clauses are met
and what closing it takes. **Phase 9 (the website) is built and not
public**: `make site` builds it into `build-site/site`, ci checks it
on every push, and `docs/phase-9-review.md` says where its exit
stands. See `PLAN.md`
for the full design and roadmap, and the
`docs/phase-*-review.md` files for what each gate measured.

The project name is provisional and lives in a single constant
(`meta/project.toml`). It is not the point. See `docs/adr/0001-name.md`.

## Quick start

A C99 compiler and make, nothing else:

```sh
make                            # builds build-make/gb and the gb* links
make test WERROR=1              # the smoke suite and the C suites, no python needed
make install PREFIX=$HOME/.local   # optional: PATH is then the whole environment
export GB_DATAPATH=/scratch/$USER/gabbro   # your own scratch dir; split outputs put binaries here
```

Two rules for new users: `GB_DATAPATH` is a directory of your own on
scratch, gabbro's alone; and you work in home or a project directory,
never in scratch, because gabbro moves the large binaries there for
you and keeps their paths spelling out where the headers are. The
"Where are my binaries" section of `docs/getting-started.md` says
why, and names `gbin`, `gb orphans`, and `gb lineage` for when things
go wrong.

A first pipeline, checkable by hand:

```sh
export PATH="$PWD/build-make:$PATH"
gbspike n1=1000 n2=100 k1=500 mag=2 | gbwindow f1=300 n1=400 j2=2 | \
    gbsmooth rect1=3 | gbattr
```

`gb list` names every tool, `gb doc <tool>` prints its manual
(usage, what it reads, parameters, worked examples), `gb find
<pattern>` searches all of them, and every tool answers `--help`.

The same pipeline as a reproducible flow, in a `flow.py`:

```python
def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[('spike',  dict(n1=1000, n2=100, k1=500, mag=2)),
                           ('window', dict(f1=300, n1=400, j2=2))])
    f.run('sm.rsf', inputs=[wind], pipeline=[('smooth', dict(rect1=3))])
```

```sh
gb plan --tree     # the DAG, with why each node would run
gb run             # bring it up to date on the node's cores less two
                   # (--jobs N bounds the budget)
gb why sm.rsf      # the causal chain when something rebuilds
gb run --executor slurm && gb status   # the same on a cluster
```

The longer walk-through is `docs/getting-started.md`; coming from
Madagascar, read `docs/m8r-differences.md`.

## Reading order

1. `docs/getting-started.md` to use the software.
2. `docs/tutorials/README.md`, five tutorials meant to be followed in
   order, and `examples/README.md`, ten flows that each hold their
   outputs to a known answer; `examples/shot_gather` makes a gather,
   windows it, filters it, and plots it.
3. `docs/guide/README.md` for the data model, axis ordering, the
   rebuild model, resources and executors, and provenance; coming
   from Madagascar, `docs/migrating/from-madagascar.md`.
4. `PLAN.md` for the complete design, legal reasoning, and roadmap.
5. `CLEANROOM.md` for the binding contribution rules. Read before writing
   any code that touches I/O, tool interfaces, or the flow engine.
6. `CONTRIBUTING.md` for the DCO sign-off and PR workflow.
7. `docs/adr/` for the decisions already made.

## Non-goals

- Not a fork of, drop-in replacement for, or bit-compatible successor to
  any existing GPL package.
- Not a GUI, not a data management system, not a plotting library.

## License

- **Code:** Apache License 2.0. See `LICENSE`. Every source file carries
  <!-- REUSE-IgnoreStart -->`SPDX-License-Identifier: Apache-2.0`<!-- REUSE-IgnoreEnd -->.
- **Documentation:** Creative Commons Attribution 4.0 International
  (CC-BY-4.0). See `LICENSE-docs`. Applies to everything under
  `docs/` (the Markdown and the site theme beside it), to every
  Markdown file at the repository root (`PLAN.md`, `README.md`,
  `CLEANROOM.md`, `CONTRIBUTING.md`, `HISTORY.md`, `PROVENANCE.md`),
  to `CLA/README.md`, and to the READMEs beside the examples and the
  tests; `REUSE.toml` is the statement ci enforces. The manuals under
  `docs/tools/` are generated from the prose in `tools/*/tool.toml`,
  which is contributed under both licences (`CONTRIBUTING.md`
  sect. 1a).
- **Copyright:** the gabbro authors, named in `AUTHORS` (ADR 0067).
- **Every file, machine-readably:** its own header or `REUSE.toml`
  states its licence and holder, with the texts in `LICENSES/`;
  `reuse lint` passes, and ci holds it there.

Contributions are accepted under the DCO (see `CONTRIBUTING.md`). A CLA
derived from the Apache ICLA/CCLA is drafted in `CLA/`, pending counsel
review; `CLA/README.md` states its status.

## Citing

`CITATION.cff` at the repository root carries the citation metadata
(GitHub's "Cite this repository" button reads it, and `cffconvert`
turns it into BibTeX or any other format). Until the paper is
published, cite the software by its version and the repository URL;
there is no DOI yet, and `CITATION.cff` gains a `preferred-citation`
entry when there is one.
