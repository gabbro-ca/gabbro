# Dependency policy

Updated 2026-12-26 22:48 MST

Every new dependency requires an entry in this file with its SPDX
identifier and a one-line justification. GPL, AGPL, and LGPL are
auto-rejected. MPL and EPL require maintainer approval.

The point is not to be dogmatic; the point is that the single reason
this project can exist is that Madagascar's dependency graph, not its
format, is what forced GPL. See `PLAN.md` sect. 1.4.

## Prohibited

| Library         | License          | Reason                          | Replacement                              |
|-----------------|------------------|---------------------------------|------------------------------------------|
| FFTW3           | GPLv2+ / paid    | copyleft-viral, this is the trap| PocketFFT (BSD-3), KISS FFT, VkFFT       |
| GSL             | GPLv3            | copyleft-viral                  | Eigen (MPL-2.0), LAPACK/OpenBLAS (BSD-3) |
| SuiteSparse *   | mixed, some GPL  | CHOLMOD, UMFPACK are GPL        | Eigen sparse solvers                     |
| PLplot          | LGPL             | linking obligations             | matplotlib, PyVista                      |
| libvplot (m8r)  | GPL              | m8r module                      | drop entirely; see PLAN sect. 5.7        |
| readline        | GPLv3            | linking obligations             | libedit, prompt_toolkit                  |
| segyio          | LGPL-3.0         | linking obligations             | write our own from the SEG standard      |
| obspy           | LGPL-3.0         | linking obligations             | as above                                 |
| BayHunter       | GPL-3.0          | copyleft-viral                  | BayesBay (below)                         |
| `TDTbase`, `TDTWavetomo2D` (Hawkins) | GPL-3.0 | copyleft-viral        | BayesBay (below)                         |
| `RJ_MCMC` (Boyce) | GPL-3.0        | copyleft-viral                  | BayesBay (below)                         |
| `MCDisp` (Zhang) | GPL-3.0         | copyleft-viral                  | BayesBay (below)                         |
| SPECFEM2D/3D/3D_GLOBE | GPL-3.0    | copyleft-viral; may not be linked, vendored, bundled, or made a dependency. A user's own installation may be run as a separate program at arm's length, and gabbro may write files it reads. | no substitute; the bridge is arm's length by construction |
| MTUQ            | BSD-2-Clause, but it imports ObsPy (LGPL-3.0) | not a dependency, because ObsPy would come with it: no gabbro module imports MTUQ or ObsPy. A user's own MTUQ environment and moment-tensor driver may be run as a separate program at arm's length (`MTUQ_PYTHON`, `MTUQ_HOME`), with gabbro writing the SAC Green's functions and run par it reads and reading its posterior back (ADR 0075). | `gabbro.bridge.mtuq`; a native inversion later |

`*` audit SuiteSparse per-module before use.

The first three rows are enforced, not just listed:
`scripts/check_link_map.py` (`make checklink`, and ci on both build
systems) reads every object, archive, shared object, and executable
under a build directory with `nm` and `ldd` and fails on any symbol
or library of the fftw, gsl, or readline families. It carries a
self-test that compiles one stub per family and expects each caught.

## Approved and preferred

| Library                | License         | Role                              |
|------------------------|-----------------|-----------------------------------|
| PocketFFT              | BSD-3           | default CPU FFT, vendored (below) |
| OpenBLAS / LAPACK      | BSD-3           | dense linear algebra              |
| Eigen                  | MPL-2.0 *       | headers-only linear algebra       |
| nanobind (fallback: pybind11) | BSD-3    | Python bindings                   |
| CMake                  | BSD-3           | build                             |
| scikit-build-core      | Apache-2.0      | Python packaging                  |
| NumPy, SciPy           | BSD-3           | Python numerics                   |
| matplotlib             | PSF-style (BSD-compatible) | 2D plots                |
| PyVista, VTK           | BSD-3           | 3D                                |
| xxHash                 | BSD-2           | non-cryptographic content hashing |
| BLAKE3                 | CC0 / Apache-2.0| cryptographic hashing, if wanted  |
| CuPy                   | MIT             | GPU array prototyping             |
| Numba                  | BSD-2           | JIT prototyping                   |
| Zarr v3 (zarr-python 3)| MIT             | chunked storage backend: the ChunkStore of docs/specs/chunkstore-v1.md; an optional extra, imported only by io/zarr_store.py, landed phase 6 |
| Blosc                  | BSD-3           | compression codecs                |
| Parsl                  | Apache-2.0      | optional HPC executor             |
| pyproj (with PROJ)     | MIT             | projections of the station and source tables of `geometry` between EPSG systems; an **optional extra**, `gabbro[geo]`, imported only by `python/gabbro/geometry.py` and only when `epsg=` is given, so a table already in metres needs nothing beyond numpy. Approved 2026-12-18 17:16 MST on the maintainer's rules: PROJ is the projection library of record, MIT, and its wheels carry their own PROJ; the C core never links it. |
| BayesBay               | BSD-2-Clause    | trans-dimensional and hierarchical Bayesian inference by reversible-jump MCMC, with parallel tempering and simulated annealing. Approved 2026-09-25 for the inversion work ADR 0016 names, as an **optional extra** of a package that does not exist yet, so that the approval is on the record before any code. Upstream `github.com/fmagrini/bayes-bay` (Magrini, He and Sambridge; ANU InLab), runtime deps numpy, scipy, matplotlib, shapely, joblib, all BSD-3, Cython at build time. **Before it is declared a dependency**: upstream's licence file reads "Copyright 2023" and names no holder, so record the authors from the SRL paper and ask upstream to name it. |
| CUDA runtime, cuFFT    | NVIDIA CUDA toolkit EULA (proprietary; the runtime libraries are redistributable) | the siblings' optional cuda backends only (the device story, docs/design/gpu-device-story.md): never linked in the cpu build, never required of a user, pinned to the 12.x line (docs/design/cuda-toolchain-pin.md); cuFFT enters with the hvsr backend, the correlator needs only the runtime |

### The Rust core (`rust/`, ADR 0078)

The direct dependencies of the three crates, as `rust/Cargo.toml`
pins them. `cargo deny` (`rust/deny.toml`) checks the whole tree,
about 226 crates, for advisories, licenses, bans and sources on every
push that touches `rust/`. A crate offered under a choice of licenses
is taken under the permissive one.

| Crate                  | License                   | Role                              |
|------------------------|---------------------------|-----------------------------------|
| clap 4                 | MIT OR Apache-2.0         | the command line of every tool (`gabbro-cli`), and the step parser the python bindings share |
| rayon 1                | MIT OR Apache-2.0         | the kernels' threads              |
| multiversion 0.9       | MIT OR Apache-2.0         | a hot loop compiled for several CPU levels (AVX2 and FMA on x86-64) and picked at run time, so one wheel built for baseline x86-64 still uses them |
| itertools 0.14         | MIT OR Apache-2.0         | `izip!`, so a kernel walks several arrays of a trace together instead of indexing them; already in the tree through a dependency |
| realfft 3              | MIT                       | real FFTs over rustfft (MIT OR Apache-2.0), in place of PocketFFT |
| rustfft 6              | MIT OR Apache-2.0         | complex FFTs, for the tools that transform complex traces (`kernels::fft`); realfft already brings it |
| zarrs 0.23             | MIT OR Apache-2.0         | the Zarr v3 store, with the `filesystem` and `zstd` features |
| arrow-array, arrow-buffer, arrow-ipc, arrow-schema 60 | Apache-2.0 (arrow-array: Apache-2.0 AND MIT) | the Arrow IPC stream on pipes |
| serde_json 1           | MIT OR Apache-2.0         | a store's attributes and a stream's metadata, where the header goes as JSON |
| memmap2 0.9            | MIT OR Apache-2.0         | mapping an RSF input's samples    |
| bytemuck 1             | Zlib OR Apache-2.0 OR MIT | samples as bytes and back, without copies |
| num-complex 0.4, num-traits 0.2 | MIT OR Apache-2.0 | complex samples, and kernels generic over `f32` and `f64` |
| sysinfo 0.40           | MIT                       | the machine's memory, for the budget a tool may hold (ADR 0045) |
| same-file 1            | Unlicense OR MIT          | whether a standard stream and a path are the same file (device and inode, or volume and index) |
| filepath 0.2           | Apache-2.0 OR MIT         | which path is behind a standard stream that is a file |
| winapi-util 0.1        | Unlicense OR MIT          | whether a standard stream is a regular file, on Windows |
| pyo3 0.30              | MIT OR Apache-2.0         | the python bindings (`gabbro-py`), abi3 from python 3.11 |
| numpy (rust-numpy) 0.30 | BSD-2-Clause             | numpy arrays in the python bindings |

### The trans-dimensional survey, 2026-09-25

Recorded because the result is unusual and will otherwise be
rediscovered. Every public trans-dimensional code for surface-wave
dispersion that could be found is **GPL-3.0** and therefore
auto-rejected by the rule at the top of this document: BayHunter,
Hawkins' `TDTbase` and `TDTWavetomo2D`, Boyce's `RJ_MCMC`, and Zhang's
`MCDisp`. **BayesBay is BSD-2-Clause and is close to the only
permissive option in the field**, which is why it is approved above
rather than merely preferred. Its lead author is already a cited
anchor of the two-station line in `docs/specs/surface-wave-v1.md`.

`*` MPL-2.0 is file-level copyleft. Eigen headers used unmodified in
a permissively licensed project are fine. Modifications to Eigen's own
files must be published. If the maintainer wants zero copyleft
anywhere, drop Eigen and use LAPACK directly.

## Vendored

Source that lives in this tree under `third_party/<x>/`, byte for
byte as upstream ships it, beside a `MANIFEST.toml` that names the
upstream, the commit, the licence, and the sha256 of every file.
`scripts/check_third_party.py` (`make checkvendor`, and ci) refuses a
tree where a hash has changed, a file sits unlisted, the licence is
not one `CLEANROOM.md` sect. 2 permits, or `NOTICE` has stopped
naming the upstream. An adaptation never edits a vendored file: it
goes in a wrapper of our own whose header carries the
`derived from <upstream>, <license>, see third_party/<x>/MANIFEST.toml`
Provenance form of `CLEANROOM.md` sect. 3.

| Project              | License      | Where                   | Upstream                                  | Why source, not a library                                          |
|----------------------|--------------|-------------------------|-------------------------------------------|--------------------------------------------------------------------|
| PocketFFT (C branch) | BSD-3-Clause | `third_party/pocketfft/` | gitlab.mpcdf.mpg.de/mtr/pocketfft `81d171a` (2019-05-10) | the core must build with c99 and make alone; one .c, one .h, no simd, no threads |

PocketFFT is compiled with the project's warning set minus
`-Wconversion`, the one warning upstream does not clear; the
exception is scoped to that file in both build systems and recorded
in its manifest. The copy is held to a naive DFT at twenty-five
lengths in `src/libgb/tests/test_pocketfft.c`, which also pins the
sign convention (forward is a negative exponent). The risk-register
row "PocketFFT is slower than FFTW for our sizes" was measured in
phase 5 and retired: `docs/design/fft-benchmark.md`.

## Build tooling

Build tools are dependencies too, and the project is easier to carry
onto a cluster login node the fewer of them it needs.

Standing rule: **the C core must stay buildable and testable with
nothing but a C99 compiler and `make`.** The root `Makefile` is that
path and CI exercises it on every run, so it cannot rot. It has no
library dependencies because `libgb` has none.

| Tool              | License    | Required for                                    |
|-------------------|------------|-------------------------------------------------|
| C99 compiler      | n/a        | everything. the only hard requirement.           |
| make              | n/a        | the `Makefile` path. ships with every unix.      |
| CMake             | BSD-3      | installable/exported targets, and the Python wheel build via scikit-build-core |
| Ninja             | Apache-2.0 | nothing. optional CMake generator, faster on big trees. |
| Python 3.11+      | PSF        | the CI policy gates only, not the build.        |
| reuse 6.2.0       | GPL-3.0-or-later | the CI licence gate only (PLAN sect. 7.4 gate 1), run from a venv of its own step |
| MkDocs 1.6        | BSD-2-Clause | the website build (PLAN sect. 7.6.2), the `docs` extra; pinned below 2.0, whose plugin and theme systems are incompatible |
| Material for MkDocs 9 | MIT    | the website's theme, the `docs` extra (with mkdocs-material-extensions, MIT) |
| mkdocstrings, mkdocstrings-python, griffe, mkdocs-autorefs | ISC | the Python API pages, generated from the docstrings |
| pymdown-extensions | MIT       | the site's Markdown extensions (math, fenced code, snippets) |
| Python-Markdown, Jinja2 | BSD-3-Clause | MkDocs' own dependencies |
| mike 2            | BSD-3-Clause | the site's versions (`latest`, `stable`, each release) |
| build 1.6         | MIT        | the release workflow only: builds the sdist and the wheel through the setuptools backend |
| twine 7           | Apache-2.0 | the release workflow only: checks the metadata, and uploads to PyPI by trusted publishing (the job's OIDC identity, no stored token) |
| MathJax 3         | Apache-2.0 | typesets the site's math in the reader's browser, from a CDN; nothing in the repository carries it |
| pre-commit 4      | MIT        | the lint hooks, run by ci's `lint` job and, when installed, by the git pre-commit hook; each hook below is fetched by it at the release `.pre-commit-config.yaml` pins |
| pre-commit-hooks 6 | MIT       | the whitespace, line-ending, merge-marker, yaml and toml hooks |
| Rust 1.98 (rustc, cargo) | MIT OR Apache-2.0 | the Rust core (`rust/`, ADR 0078). users install wheels and need no toolchain |
| maturin 1         | MIT OR Apache-2.0 | builds the `gabbro_rs` wheel |
| cargo-deny 0.22   | MIT OR Apache-2.0 | ci's `cargo deny` job over the Rust dependency tree |
| ruff 0.17         | MIT        | python lint (`ruff check`, pyflakes rules only); its formatter is not used, since it would undo the column alignment of `CONTRIBUTING.md` sect. 6 |
| typos 1.51        | MIT OR Apache-2.0 | misspellings in the pages a reader sees |
| actionlint 1.7 (via actionlint-py) | MIT | mistakes in the workflow files |
| zizmor 1.31       | MIT        | security holes in the workflow files |
| coverage 7        | Apache-2.0 | `make coverage` and the coverage workflow only: which lines of the python the suites run |
| codecov-action 7  | MIT        | the coverage workflow only, once public: sends the counts to Codecov, a service that comments them on each pull request; report-only, no token stored |

CMake is not required to build or test the core. It earns its place
later, when there are wheels to produce for three platforms, and the
alternative is hand-rolling that. Ninja is never required.

Adding a build tool to the required set needs the same justification as
adding a library.

reuse is GPL-3.0-or-later and is a tool CI runs, as it runs a compiler:
nothing gabbro ships imports it, links it, or carries its code, so the
rule against GPL-family dependencies does not reach it (added
2026-10-09, when the reuse lint became a hard gate).

The lint tools (added 2026-11-09 22:03 MST) check the tree and ship nothing;
`pre-commit` fetches each hook into a cache of its own at the version
`.pre-commit-config.yaml` pins.

The release's tools (added 2026-11-09 21:30 MST, phase 10) run in
`.github/workflows/release.yml` alone, in a venv of their own, pinned
in `meta/ci-constraints.txt`; nothing gabbro ships imports either. The
bill of materials is written by `scripts/sbom.py`, standard library
only, so no generator joins this list for it.

The website's tools (added 2026-10-09 21:32 MDT, phase 9) are the
`docs` extra of `pyproject.toml`: needed to build the site, never to
build, test, or run anything gabbro ships. `PLAN.md` sect. 7.6.2 named
Doxygen and moxygen for the C API pages; Doxygen is GPL-2.0, and the
public headers carry plain comments rather than Doxygen blocks, so
`scripts/codegen.py` renders the headers into `docs/api/c.md` instead,
and neither tool is used.

## Candidate donor projects (audit before use)

Not runtime dependencies. These are potential sources of vendored
code that need a full per-file license audit before anything is
copied into `third_party/`, per `CLEANROOM.md` sect. 4.

| Project        | License claim   | Value for us                  | Status                                                       |
|----------------|-----------------|-------------------------------|--------------------------------------------------------------|
| Seismic Un*x   | BSD-3 from R40  | reference for SEG-Y, tools    | audit in progress; see `su-license-audit.md`                 |
| openSeaSeis    | mixed, verify   | SEG-Y r1/r2 reader, headers   | audit not started; see `seaseis-license-audit.md`            |
| ObsPy          | LGPL-3.0        | SEG-Y, MSEED readers          | LGPL rules it out for vendoring                              |
| segyio         | LGPL-3.0        | SEG-Y I/O                     | LGPL rules it out                                            |

Vendoring is a last resort. Reimplementation from the published
standard is preferred wherever possible.

## Process

1. Open a PR that adds the dependency.
2. Add a row to the appropriate table above.
3. Include the SPDX identifier and a one-line justification.
4. CI runs `pip-licenses` on the resolved dependency tree and fails on
   any GPL, AGPL, or LGPL transitive.
5. Vendored source goes under `third_party/<x>/` with a `MANIFEST.toml`
   in the form `third_party/pocketfft/MANIFEST.toml` sets, an entry in
   `NOTICE`, an entry in `PROVENANCE.md`, and a row in the table above.

## References

- `PLAN.md` sect. 1.4 (the dependency trap)
- `PLAN.md` sect. 7.4 (license enforcement in CI)
