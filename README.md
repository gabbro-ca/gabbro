# gabbro

Updated 2026-12-03 21:50 MST

A framework for processing large multidimensional arrays, seismic
data first. Small command-line tools read and write RSF files and
chain in shell pipes; a Python flow engine runs the same tools as a
graph, on a laptop or a SLURM cluster, rebuilds only what changed,
and records how every output was made.

It reads and writes the RSF files of Madagascar, so existing data
carry over, but it shares no code with Madagascar: it is an
independent, clean-room implementation under the Apache 2.0 licence.
Flows are plain Python rather than SCons, and whether an output is
rebuilt is decided by the content of everything it was made from, not
by file times.

**Status:** 0.1.0, the first public release: the C core and 88
tools, the Python package, the flow engine with its local and SLURM
executors, the formats and plotting, and the passive-seismic sibling.
`docs/versioning.md` says what a version number promises: nothing
yet, before 1.0.0, and what it will from there.

## Quick start

A C99 compiler and make, nothing else:

```sh
make                            # builds build-make/gb and the gb* links
make test                       # optional: the smoke suite and the C suites, no python needed
make install PREFIX=$HOME/.local   # optional: PATH is then the whole environment
export GB_DATAPATH=/scratch/$USER/gabbro   # a scratch dir, gabbro's alone; split outputs put binaries here
# a laptop has no /scratch: export GB_DATAPATH=$HOME/gabbro-data instead
```

Pipes and flow outputs are packed, one file each; `GB_DATAPATH` is
where a named output or a redirect puts its binary, and it is a
directory of our own that holds nothing else, while we work in home
or a project directory. `docs/guide/setup-details.md` has the rules,
and what to do when a binary goes missing.

A first pipeline, checkable by hand:

```sh
export PATH="$PWD/build-make:$PATH"
gbspike n1=1000 n2=100 k1=500 mag=2 | gbwindow f1=300 n1=400 j2=2 | \
    gbsmooth rect1=3 | gbattr
```

The passive-seismic tools with a GPU backend (`gbxcorr`, `gbhvsr`,
`gbellipticity`, `gbarraybeam`) are in a package of their own,
`gabbro-passive`; `docs/install.md` says where it is and how to build
it beside this one.

A picture is one more stage: end the pipe in `gbgrey out=first.png`
in place of `gbattr`, with a `python3` that has numpy and matplotlib
on `PATH`, and open the file. `docs/guide/looking-at-data.md` has the
rest.

`gb list` names every tool; `gb doc <tool>` prints its manual
(usage, what it reads, parameters, worked examples), `gb find
<pattern>` searches all of them, and every tool answers `--help`.

The same pipeline as a reproducible flow, in a `flow.py` in a
directory of our own:

```python
def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[('spike',  dict(n1=1000, n2=100, k1=500, mag=2)),
                           ('window', dict(f1=300, n1=400, j2=2))])
    f.run('sm.rsf', inputs=[wind], pipeline=[('smooth', dict(rect1=3))])
```

```sh
gb plan --tree     # the task graph (a DAG), with why each node would run
gb run             # bring it up to date on the node's cores less two
                   # (--jobs N bounds the budget)
gb why sm.rsf      # the causal chain when something rebuilds
```

On a SLURM cluster, `gb run --executor slurm` submits the same flow
and `gb status` follows it. The flow verbs need only a stock
`python3`; the Python package (`import gabbro`, the examples' checks,
the figures) needs Python 3.11 or newer, and its one install block is
in `docs/getting-started.md` (Build).

The quick start is `docs/getting-started.md`; coming from Madagascar,
read `docs/migrating/from-madagascar.md` and
`docs/m8r-differences.md`.

## Reading order

`docs/README.md` sorts every Markdown file in the tree into what a
user reads, what a contributor reads, and the project's own record,
which is safe to skip. Then, in order:

1. `docs/getting-started.md` to use the software.
2. `docs/tutorials/README.md`, five tutorials meant to be followed in
   order, and `examples/README.md`, eleven flows that each hold their
   outputs to a known answer; `examples/shot_gather` makes a gather,
   windows it, filters it, and plots it.
3. `docs/guide/README.md` for looking at data, formats and bringing
   in data of our own, the data model, axis ordering, a python
   cookbook, the rebuild model, resources and executors, provenance,
   writing a tool, and the setup in detail; coming from Madagascar,
   `docs/migrating/from-madagascar.md`.
4. `CLEANROOM.md` for the binding contribution rules. Read before writing
   any code that touches I/O, tool interfaces, or the flow engine.
5. `CONTRIBUTING.md` for the DCO sign-off and PR workflow.

Questions, bug reports, how to cite, and what gabbro does not do are
in `docs/help.md`.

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
  Markdown file at the repository root, to `CLA/README.md`, and to
  the READMEs beside the examples and the
  tests; `REUSE.toml` is the statement ci enforces. The manuals under
  `docs/tools/` are generated from the prose in `tools/*/tool.toml`,
  which is contributed under both licenses (`CONTRIBUTING.md`
  sect. 1a).
- **Copyright:** the gabbro authors, named in `AUTHORS`.
- **Every file, machine-readably:** its own header or `REUSE.toml`
  states its license and holder, with the texts in `LICENSES/`;
  `reuse lint` passes, and ci holds it there.

Contributions are accepted under the DCO (see `CONTRIBUTING.md`); there
is no CLA.

## Citing

`CITATION.cff` at the repository root carries the citation metadata
(GitHub's "Cite this repository" button reads it, and `cffconvert`
turns it into BibTeX or any other format). Until the paper is
published, cite the software by its version and the repository URL;
there is no DOI yet, and `CITATION.cff` gains a `preferred-citation`
entry when there is one.

Each tool's manual page (`docs/tools/`, or `gb doc <tool>`) lists
under References the published methods the tool implements; cite
those as well when a result rests on that method. A tool whose page
has no References section implements no published method and is
cited through gabbro itself. `PROVENANCE.md` carries the same
sources per tool, and ci holds the two to each other.
