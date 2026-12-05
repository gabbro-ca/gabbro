# Install

Updated 2026-12-03 22:42 MST

`pip install gabbro` alone gives the Python package: the RSF readers
and writers and the plots, not the tools. The tools, `gb` and a
`gb<name>` link for each, build from a source checkout with `make`
and install with `make install`, and a flow, which runs them, finds
them on `PATH`. The two are installed apart, so take both from one
release: a flow says so on stderr when the tools' version is not the
package's. A conda-forge package follows the first PyPI release.

## What it needs

| for | needs |
|---|---|
| the tools and `gb` | a C99 compiler and `make` |
| flows and the Python package | Python 3.11 or newer, and NumPy |
| figures | matplotlib (the `plot` extra) |
| the chunked store | zarr 3 (the `zarr` extra) |

## Build

```sh
make                              # everything lands in build-make/
export PATH="$PWD/build-make:$PATH"
gb list | head                    # the tools, one per line
```

There is one binary, `gb`; `gbwindow` and the rest are links to it.
CMake works too, with the line the tests are built with:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build
```

With no build type given, a Makefile or Ninja build takes
`RelWithDebInfo` and says so; that is the optimisation `make` builds
with (`-O2 -g`).

The tools that work in parallel (`bandpass`, `fft1`, `psd` and
others) use OpenMP when the compiler has it, and one thread when it
does not. Apple's clang does not, so a Mac builds on one thread unless
it is asked for more, with Homebrew's libomp:

```sh
brew install libomp               # a Mac only
make clean && make OPENMP=y       # and OPENMP=y on every later make of this tree
cmake -S . -B build -DOpenMP_ROOT="$(brew --prefix libomp)"   # the same, with CMake
```

Each build says in one line which it is, `openmp: on` or `openmp: off`,
and on a Mac that has libomp how to ask for it. The bytes written are
the same at any thread count, and `OMP_NUM_THREADS` sets the count.
`make OPENMP=n` builds without it anywhere. It is not the default on a
Mac: with 14 threads on a busy machine, the reference suite's check of
`bandpass`'s peak memory failed in 2 runs of 20.

## The Python package

Python 3.11 or newer, in a virtual environment of its own. This is
the block [Getting started](getting-started.md) maintains; `.[plot]`
is enough to run and draw, `.[test,zarr,plot]` is what `make check`
needs:

```sh
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e ".[plot]"
```

The python-backed tools (`gbgrey`, `gbrayleigh` and the others whose
manual says so) and the flow verbs run the `python3` first on `PATH`,
or the interpreter `GB_PYTHON` names: `export GB_PYTHON=$PWD/.venv/bin/python3`
reaches this environment from any shell. A python3 older than 3.11, or
one without a package the tool needs, is refused in one line that names
the tool, what is missing and this page, never with a traceback.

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

Set this once, to a directory of your own on scratch that holds
nothing else:

```sh
export GB_DATAPATH=/scratch/$USER/gabbro
```

[Getting started](getting-started.md) says why, and what to do when
a binary goes missing.

## Install it for every shell

```sh
make install PREFIX=$HOME/.local
```

This places `gb` and its links in `$PREFIX/bin`, with the Python
package where `gb` finds it on its own, the bash completion, and the
C headers and library for a program of your own. `PATH` is then the
whole environment. An install over an older one takes away the links
of tools removed since, and `make uninstall PREFIX=$HOME/.local`
takes out what the install placed and nothing else
([getting started](getting-started.md) lists it).
