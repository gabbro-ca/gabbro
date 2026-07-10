# Dependency policy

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

`*` audit SuiteSparse per-module before use.

## Approved and preferred

| Library                | License         | Role                              |
|------------------------|-----------------|-----------------------------------|
| PocketFFT              | BSD-3           | default CPU FFT                   |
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
| Zarr v3                | MIT             | chunked storage backend           |
| Blosc                  | BSD-3           | compression codecs                |
| Parsl                  | Apache-2.0      | optional HPC executor             |

`*` MPL-2.0 is file-level copyleft. Eigen headers used unmodified in
a permissively licensed project are fine. Modifications to Eigen's own
files must be published. If the maintainer wants zero copyleft
anywhere, drop Eigen and use LAPACK directly.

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

## References

- `PLAN.md` sect. 1.4 (the dependency trap)
- `PLAN.md` sect. 7.4 (license enforcement in CI)
