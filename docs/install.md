# Install

Updated 2026-12-03 21:50 MST

`pip install gabbro` alone gives the Python package: the RSF readers
and writers and the plots, not the tools. The tools, `gb` and a
`gb<name>` link for each, build from a source checkout with `make`
and install with `make install`, and a flow, which runs them, finds
them on `PATH`. The two are installed apart, so take both from one
release: a flow says so on stderr when the tools' version is not the
package's.

## What it needs

| for | needs |
|---|---|
| the tools and `gb` | a C99 compiler and `make` |
| the flow verbs (`gb plan`, `gb run`, ...) | any `python3` |
| the Python package | Python 3.11 or newer, and NumPy |
| figures | matplotlib (the `plot` extra) |
| the chunked store | zarr 3 (the `zarr` extra) |

## Build

```sh
git clone https://github.com/gabbro-ca/gabbro.git
cd gabbro
make                              # everything is built in build-make/
export PATH="$PWD/build-make:$PATH"
gb list | head                    # the tools, one per line
```

The blocks of these pages carry a comment after many commands. The
website's copy button leaves the comments out; a line pasted with its
comment into zsh, the default shell of a Mac, fails unless `setopt
interactivecomments` was given first.

There is one binary, `gb`; `gbwindow` and the rest are links to it.
CMake works too, with the line the tests are built with:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build
export PATH="$PWD/build/src/cli:$PATH"   # where this build puts gb and its links
```

With no build type given, a Makefile or Ninja build takes
`RelWithDebInfo` and says so; that is the optimisation `make` builds
with (`-O2 -g`).

## The Python package

Python 3.11 or newer, in a virtual environment of its own. This is
the block of [Getting started](getting-started.md#build); `.[plot]`
is enough to run and draw:

```sh
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e ".[plot]"
```

## From PyPI

The Python package without the tools, to read, write and plot RSF
data:

```sh
python3 -m pip install gabbro              # numpy only
python3 -m pip install "gabbro[plot]"      # with matplotlib
python3 -m pip install "gabbro[zarr]"      # the chunked store
```

The wheel is pure Python, one file for every platform. It carries no
command-line tools; build those from source as above.

## conda-forge

The package goes to conda-forge after its first PyPI release. Until
the feedstock is live, use `pip` inside a conda environment.

## Release downloads

Each [GitHub release](https://github.com/gabbro-ca/gabbro/releases)
carries the wheel, the source distribution, a bill of materials and
the sums of all three.

## Where the binaries go

Set this once, to a directory of our own on scratch that holds
nothing else:

```sh
export GB_DATAPATH=/scratch/$USER/gabbro
# a laptop has no /scratch: export GB_DATAPATH=$HOME/gabbro-data instead
```

The tools make the directory the first time they write to it.
[Where binaries go](guide/setup-details.md#where-binaries-go) says
which files use it, and what to do when a binary goes missing.

## Install it for every shell

```sh
make install PREFIX=$HOME/.local
```

This places `gb` and its links in `$PREFIX/bin`, with the Python
package where `gb` finds it on its own, the bash completion, and the
C headers and library for a program of our own. `PATH` is then the
whole environment;
[the setup in detail](guide/setup-details.md#installing-for-every-shell)
lists the rest, the modulefile among it.

## The passive-seismic tools

Four tools are in a package of their own,
[gabbro-passive](https://github.com/gabbro-ca/gabbro-passive),
because each has a GPU backend beside its cpu one: `gbxcorr`, the
ambient-noise correlator; `gbhvsr`, the H/V spectral ratio;
`gbellipticity`; and `gbarraybeam`. The rest of the passive chain
(dispersion, picking, tomography) is in the core, and several of its
manuals take what `gbxcorr` writes as their input, so an
ambient-noise flow needs both packages.

The sibling builds against a checkout of the core at the commit its
`meta/CORE_PIN` names, which is usually older than the core we work
with. A second checkout of the core at that tag, beside ours, keeps
the two apart:

```sh
git clone https://github.com/gabbro-ca/gabbro-passive.git
cd gabbro-passive
read -r tag sha < meta/CORE_PIN                  # the pin's tag and its sha
git clone https://github.com/gabbro-ca/gabbro.git ../gabbro-pin
git -C ../gabbro-pin checkout "$tag"             # the core at the pin
make CORE=../gabbro-pin WERROR=1                 # the four tools, in build/
export PATH="$PATH:$PWD/build"                   # after the core's tools
```

A flow then finds them on `PATH` as it finds the core's. `gb list`
and `gb doc` know only the core's tools; the sibling's own launcher
lists and documents its four (`gbpassive list`, `gbpassive doc
xcorr`), and its README has the GPU build. Without the sibling, a
flow that names one of them stops with `no binary found for tool
'xcorr'`, and the rest of that message points at the core's own
install, which does not help: the build above is what is missing.
