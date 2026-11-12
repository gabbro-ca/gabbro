# Install

Updated 2026-11-11 21:25 MST

The tools are built from a source checkout. Packages for `pip` and
`conda` come with the first release; until then, this page is the
whole story.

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
CMake works too (`cmake -B build && cmake --build build`).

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
whole environment.
