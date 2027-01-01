# Install

Updated 2026-12-28 18:52 MST

`pip install gabbro` alone gives the Python package: the RSF readers
and writers and the plots, not the tools. The tools, `gb` and a
`gb<name>` link for each, build from a source checkout with `make`
and install with `make install`, and a flow, which runs them, finds
them on `PATH`. The two are installed apart, so take both from one
release, or both from one checkout: a flow says so on stderr when the
tools' version is not the package's.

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
git clone --branch v0.1.0 https://github.com/gabbro-ca/gabbro.git
cd gabbro
make                              # everything is built in build-make/
export PATH="$PWD/build-make:$PATH"
gb list | head                    # the tools, one per line
```

`--branch` checks out the latest release, the version
`pip install gabbro` gives. git calls the checkout a "detached
HEAD", since a tag is not a branch; nothing is wrong. [Between releases](#between-releases)
builds the newest changes instead.

The blocks of these pages carry a comment after many commands. The
website's copy button leaves the comments out; a line pasted with its
comment into zsh, the default shell of a Mac, fails unless `setopt
interactivecomments` was given first.

There is one binary, `gb`; `gbwindow` and the rest are links to it.
CMake works too, with the line the tests are built with:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo
cmake --build build
export PATH="$PWD/build/src/cli:$PATH"  # where this build puts gb and its links
```

With no build type given, a Makefile or Ninja build takes
`RelWithDebInfo` and says so; that is the optimisation `make` builds
with (`-O2 -g`).

A packager's CMake build has a few more switches; the defaults suit a
build from a checkout.

| option | default | what it does |
|---|---|---|
| `GB_WERROR` | `OFF` | a warning stops the build; ci builds with `ON` |
| `GB_INSTALL_STATIC` | `OFF` | the install places `lib/libgb.a` beside the shared libgb |
| `GB_INSTALL_PYTHON` | `ON` | the install places the python package in `lib/gabbro/python`, where `gb` finds it; `OFF` when the package is installed apart (pip, conda), which `gb` then runs |
| `GB_BUILD_CC` | `$CC_FOR_BUILD`, else `cc` | a cross build only: the build machine's compiler for `gb_toolhash`, which writes the tools' build hashes while the build runs |

Changed 2026-12-13 23:34 MST (issue #472, decided on the maintainer's
rules 2026-12-13): `GB_WERROR` is off by default, so a compiler newer
than ci's that warns somewhere new does not stop a packager's build;
ci passes `-DGB_WERROR=ON`, as it passes `WERROR=1` to `make`. A cross
build (`CMAKE_CROSSCOMPILING`, with no emulator) needs nothing more:
its table of build hashes is the one a native build of the same
configuration writes.

The tools that work in parallel (`bandpass`, `fft1`, `psd` and
others) use OpenMP when the compiler has it, and one thread when it
does not. Apple's clang has it only with Homebrew's libomp, which
`make` and CMake then find on their own:

```sh
brew install libomp               # a Mac only
make clean && make                # clean first if this tree was built before
```

Each build says in one line which it is, `openmp: on` or `openmp: off`.
On a Mac the build looks for libomp where `brew --prefix libomp` says,
then in `/opt/homebrew/opt/libomp` and `/usr/local/opt/libomp`;
`make LIBOMP=<dir>` or `cmake -DOpenMP_ROOT=<dir>` names another place.
The bytes written are the same at any thread count, and
`OMP_NUM_THREADS` sets the count. `make OPENMP=n` builds without
OpenMP anywhere, as does `-DCMAKE_DISABLE_FIND_PACKAGE_OpenMP=ON` for
CMake. A build tree is one or the other, so `make clean` comes before
a change; and a `gb` built with libomp needs it to run: after
`brew uninstall libomp`, build again from clean.

## The Python package

Python 3.11 or newer, in a virtual environment of its own. This is
the block of [Getting started](getting-started.md#build); `.[plot]`
is enough to run and draw:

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

Those tools and verbs import the package from the checkout or install
prefix above their binary, or from the directory `GB_PYTHONPATH`
names. Neither can have a `:` in its path: `PYTHONPATH` is split at
`:`, so python could not import the package from there, and the tools
and the flow engine refuse such a directory in one line that names
it. Move the checkout, or the copy `GB_PYTHONPATH` names, to a
path without `:`.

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

## Between releases

The main branch moves ahead of the latest release, and a build of it
says so: its version is the next release's with `.dev0` on the end,
the form pip orders before that release, so `gb --version` never
prints a release's number for a build that is not one. From a clone
of the release:

```sh
git checkout main && git pull     # the newest changes
make
gb --version                      # the next release's number, with .dev0
```

and the Python package from the same checkout, with the
`pip install -e` of [The Python package](#the-python-package), so the
tools and the package are one build. A package from PyPI beside tools
of main is what the flow's warning names. A dev version carries none
of the promises of [Versioning](versioning.md): every commit since
the release is in `HISTORY.md`, and a result made with one cites the
commit it was built from (Tutorial 5, What makes the result
citable). `git checkout` with a release tag goes back.

*Changed 2026-12-15 21:52 MST (the maintainer, 2026-12-15): the clone is of the
latest release, and main carries a dev version; until now the clone
was of main, which printed the last release's number.*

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
whole environment. An install over an older one takes away the links
of tools removed since, and `make uninstall PREFIX=$HOME/.local`
takes out what the install placed and nothing else;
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
