# Clean-Room Rewrite Plan: A Permissively Licensed, Independent Alternative to Madagascar (m8r)

Updated 2026-12-21 11:56 MST

**Status:** Draft v1. Written to be executed by an agentic coding assistant (Claude Code).
**Audience:** the implementing agent, and the human maintainer who reviews its PRs.
**Working project name:** `gabbro` (Python package `gabbro`, CLI namespace `gb`, C library `libgb`). This is a placeholder. It appears exactly once as a constant so it can be renamed with a single pass. See §2.4.

**Author is not a lawyer. Nothing here is legal advice.** §1 states the reasoning the project relies on. Before the first public release, a qualified attorney must review §1, §3, and the `PROVENANCE.md` produced in Phase 0. If the project has an institutional or corporate sponsor, get that review *before* Phase 1, not after. *Amended 2026-11-05 22:32 MST: that review is no longer a gate on publication or release; see sect. 8, phase 10.*

---

## 0. Executive summary

Madagascar is GPLv2. It cannot be relicensed: copyright is distributed across 70+ contributors and no CLA was ever collected. The only lawful route to a permissively licensed equivalent is an independent implementation that does not copy, translate, or adapt Madagascar's source code.

This is achievable because almost everything valuable in Madagascar is *not* protected by its copyright:

| Asset | Protected by m8r's GPL? | Can we use it? |
|---|---|---|
| The RSF file format | No. Formats and interfaces are functional specs. | **Yes** |
| Files produced by m8r programs | No. GPLv2 §0: output is covered only if it is itself a work based on the Program. | **Yes** |
| Program names, parameter names, CLI grammar | Not meaningfully. Names and short functional labels. | **Yes**, with care |
| Published algorithms (Fomel, Claerbout, Yilmaz, SEG papers) | No. Copyright does not cover ideas or methods. | **Yes** |
| m8r's C source (`librsf`, `sfwindow.c`, ...) | **Yes** | **No** |
| m8r's selfdoc prose, wiki text, book chapters | **Yes** (and GFDL for some) | **No** |
| `rsf.proj` / `rsf.suproj` SCons extensions | **Yes** | **No** |
| Vplot format + `libvplot` | **Yes** | **No** (drop it entirely) |
| m8r's test suite, SConstructs, reproducible papers | **Yes** | **No** |

The three deliverables that define the project:

1. **`libgb` + `gabbro.io`**: a clean-room RSF reader/writer with a stable C ABI and zero-copy NumPy bindings.
2. **`gb` tool framework**: a declarative parameter schema that generates, from one source of truth, the C argument parser, `--help`, a machine-readable `--describe` JSON, the Python wrapper, docs, and shell completions. Tools remain Unix filters that compose with pipes.
3. **`gabbro.flow`**: a Python-native DAG engine with content-addressed rebuild avoidance and pluggable executors, of which SLURM is a first-class one. This replaces SCons and `rsf.proj`.

Target license: **Apache-2.0** for code, **CC-BY-4.0** for docs, **CC0-1.0 or CC-BY-4.0** for data.

---

## 1. Legal foundation

### 1.1 Why we cannot simply relicense

Madagascar is distributed under GPLv2 (source file headers generally read "version 2 of the License, or (at your option) any later version"; the agent must verify this per-file if it ever matters, without vendoring the files). Relicensing requires the assent of every copyright holder. Madagascar has had well over 70 contributors across two decades, with no contributor license agreement. Some are unreachable. Some are deceased. Some contributed under institutional employment where the employer holds copyright. This is not a tractable path.

### 1.2 Why RSF is safe

Three independent arguments, any one of which suffices:

**(a) Formats are not copyrightable subject matter.** A file format is a method of operation and a system of arrangement. 17 U.S.C. §102(b) excludes "any idea, procedure, process, system, method of operation, concept, principle, or discovery." The RSF header grammar (`key=value` tokens, a `in=` pointer to a binary blob, `n1/d1/o1` axis descriptors) is precisely such a system.

**(b) GPLv2 does not reach program output.** GPLv2 §0: "The act of running the Program is not restricted, and the output from the Program is covered only if its contents constitute a work based on the Program." An `.rsf` file produced by `sfwindow` contains seismic samples, not m8r code. It is not a work based on the Program.

**(c) Independent reimplementation of an interface.** *Google LLC v. Oracle America* (US 2021) held that reimplementing the declaring code of an API, to preserve interoperability, was fair use. Reimplementing a *data format* is a weaker case for the plaintiff still. Independent readers for PNG, ZIP, HDF5, TIFF, SEG-Y, and DICOM all rest on this ground.

**What (a)-(c) do NOT license us to do:**

- Copy or translate `system/main/*.c`, `api/c/*.c`, or any m8r source into `gabbro`. Translation to another language is a derivative work.
- Copy m8r's selfdoc text, wiki prose, or book chapters into our documentation.
- Copy m8r's test fixtures, `SConstruct` files, or `book/` examples.
- Vendor `libvplot`, `rsf.proj`, or any m8r Python module.

**Grey zone, which we avoid by policy:** using m8r's `--help` output to learn a parameter name is arguably fact extraction, but the selfdoc *prose* is expressive. Policy: parameter names and semantics may be recorded as a bare table (name, type, default, one-line meaning written in our own words). No selfdoc text is copied into the repo, into a commit message, or into an agent's context.

*Amended 2026-09-26 10:52 MDT, the maintainer's ruling: as long as the GPL2-licensed code is never touched, black-box comparison and reading an installed binary's `--help` output are both permitted; names, types, and defaults may be recorded, meanings only in our own words, and no `--help` text enters the repository, a commit message, or a document. "Into an agent's context" above is superseded for `--help` alone. `CLEANROOM.md` sect. 2 is the rule.*

### 1.3 Seismic Un*x: usable, but audit before you touch it

SU is the best available donor codebase, but the licensing is not uniformly permissive and the popular summary ("SU is BSD") is an oversimplification.

**What is true:** From Release 40 (2007-04-10) forward, CSM ships a `LICENSE` file that is a standard 3-clause BSD text ("Copyright (c) 2008, Colorado School of Mines, All rights reserved... Redistribution and use in source and binary forms, with or without modification, are permitted provided that..."), with the three familiar conditions and the standard warranty disclaimer.

**What is also true, and matters:**

- The distributed tree still contains older `LEGAL_STATEMENT` files (e.g. `src/su/tutorial/LEGAL_STATEMENT`, copyright 2002) carrying the pre-R40 terms: *"The simple repackaging and selling of the SU package as is, as a commercial software product, is expressly forbidden without the prior written permission of CSM."* That is not a free software license and is not Apache-compatible. Its presence is almost certainly a housekeeping artifact, but "almost certainly" is not a legal position.
- Individual `.c` and `.h` files typically carry only `/* Copyright (c) Colorado School of Mines, 2011. */ /* All rights reserved. */` with no per-file grant. They inherit from the top-level `LICENSE`. Verify that the specific release you vendor from has the BSD `LICENSE` at its root.
- SU is, per CSM's own description, based in part on code from the Stanford Exploration Project. SEP's licensing history is inconsistent. Files with SEP lineage carry provenance risk that CSM's `LICENSE` cannot cure.
- SU carries an export-control note asserting it is not on the Commerce CCL. Retain it if you vendor.

**Policy (see §3.3):** vendoring from SU is allowed but is a last resort, gated on a per-file audit, and confined to `third_party/su/` with headers unmodified. Reimplementation from the published algorithm is always preferred, because SU's C is 1990s-vintage (global `SEGY tr`, `getpar` globals, no bounds checking) and porting it forward costs more than rewriting it.

### 1.4 The dependency trap that actually created the GPL lock-in

Madagascar's own paper (Fomel et al., *JORS* 2013) is explicit that GPL "allows us to integrate Madagascar with other GPL-licensed scientific software packages, such as FFTW." The format was never the constraint. **The dependencies were.**

Prohibited in `gabbro` (GPL / AGPL / copyleft-viral):

| Library | License | Replacement |
|---|---|---|
| **FFTW3** | GPLv2+ (or paid commercial) | **PocketFFT** (BSD-3), **KISS FFT** (BSD-3), **VkFFT** (MIT), **cuFFT** (NVIDIA EULA, linkable), **MKL DFTI** (ISSL) |
| **GSL** | GPLv3 | Eigen (MPL-2.0), LAPACK/OpenBLAS (BSD-3), Boost.Math (BSL-1.0), hand-rolled |
| **SuiteSparse** (parts) | mixed, some GPL | Audit per-module; CHOLMOD/UMFPACK are copyleft. Use Eigen's sparse solvers. |
| **PLplot** | LGPL | matplotlib, PyVista |
| **libvplot** (m8r) | GPL | drop entirely; see §5.7 |
| **readline** | GPLv3 | libedit / prompt_toolkit |
| **segyio** | LGPL-3.0 | write our own from the SEG standard (§5.6) |

Approved and preferred:

- **PocketFFT** (BSD-3) as the default CPU FFT. It is the engine behind `scipy.fft`, is header-only C++ / single-file C, is competitive with FFTW for the transform sizes we care about, and has no license entanglement.
- **OpenBLAS** / reference **LAPACK** (BSD-3).
- **Eigen** (MPL-2.0). MPL-2.0 is file-level copyleft, which means modifications to Eigen's own files must be shared, but Eigen headers used unmodified in a proprietary or Apache work are fine. This is acceptable. If the human maintainer wants zero copyleft anywhere, drop Eigen for LAPACK directly.
- **nanobind** (BSD-3) for Python bindings. `pybind11` (BSD-3) is the fallback if nanobind's C++17 requirement bites.
- **CMake** (BSD-3) + **scikit-build-core** (Apache-2.0).
- **NumPy** (BSD-3), **SciPy** (BSD-3), **matplotlib** (BSD-compatible PSF-style), **PyVista/VTK** (BSD-3).
- **xxHash** (BSD-2) for content hashing. **BLAKE3** (CC0/Apache-2.0) if cryptographic strength is wanted.
- **CuPy** (MIT) and **Numba** (BSD-2) for GPU/JIT prototyping.

**CI must enforce this.** See §7.4.

### 1.5 Trademark and naming

Do not use "Madagascar," "m8r," "ahay," "RSF" as a *product* name, or the lemur mascot. Do not describe the project as a "Madagascar rewrite" in any user-facing text, README, or package metadata. That framing invites the reading that the work is derivative, which is precisely the reading we need to defeat.

Approved framing: *"`gabbro` reads and writes the RSF data format for interoperability with existing tooling."*

Also avoid Madagascar-adjacent naming (no lemurs, no baobabs, no `sf` prefix). The theme is a signal, and the signal we want is independence.

---

## 2. Design principles and anti-goals

### 2.1 What we keep from m8r's philosophy

1. **Unix filters.** Small programs, one job each, composable with pipes. Text-and-binary streams as the universal interface.
2. **Self-describing hypercube data.** Regularly sampled n-D arrays with axis metadata carried alongside.
3. **Self-recording history.** A processed file knows how it was made.
4. **Reproducibility as a first-class artifact.** The recipe ships with the result.
5. **Everything scriptable from the CLI.**

### 2.2 What we change

1. **Python is the primary interface, not a wrapper.** The Python API is designed first; the CLI is generated from it (or from a shared schema). In m8r, Python was bolted on.
2. **Build/flow orchestration is purpose-built, not borrowed from a C build system.** See §6.
3. **Cluster execution is designed in, not scripted around.** SLURM is an executor, not a shell wrapper.
4. **Graphics is not our problem.** Vplot was a 1980s solution to a solved problem. Emit arrays; let matplotlib/PyVista/napari draw.
5. **Chunked, out-of-core, object-store-friendly storage is a first-class backend** alongside flat RSF binaries. See §4.4.
6. **Machine-readable tool introspection.** Every tool can describe its own interface as JSON. The flow engine consumes this.
7. **Testing is not "diff against a golden vplot."** Numerical tolerances, property-based tests, analytic reference solutions.

### 2.3 Anti-goals

- **Not a drop-in m8r replacement.** We will not attempt bit-identical output or 1:1 program coverage of 1000+ `sf*` binaries. We target the ~120 tools that carry 95% of real usage, plus a good story for writing new ones.
- **Not a GUI.**
- **Not a data management system.** No database, no catalog, no LDM.
- **Not Vplot compatible.**
- **Not a fork.** No m8r code, ever, at any point, in any branch.

### 2.4 Naming and brand, as configuration

**Provisional name: `gabbro`.** Provisional means provisional. Every identifier, every string, and every visual asset that depends on the name is derived from one file, so that a committee can overturn this in an afternoon rather than a quarter.

`meta/project.toml`:

```toml
[project]
name        = "gabbro"     # python package, PyPI, conda-forge
cli_prefix  = "gb"         # binaries: gbwindow, gbtransp, ...  (also `gb window`)
c_prefix    = "gb_"        # C symbols: gb_file_open()
c_library   = "libgb"

[brand]
# The only place the theme is stated. Changing these three lines rebrands the
# entire site, README, and docs. Nothing else references them.
tagline     = "The boundary between what you can see and what you can only infer."
subtitle    = "Reproducible multidimensional data analysis. RSF-compatible. Apache-2.0."
hero        = "docs/theme/hero.svg"     # swap this file, swap the theme
palette     = "docs/theme/palette.css"
```

Rules:

- **The name appears literally nowhere else in the tree.** Not in `pyproject.toml`, not in a header guard, not in a docstring, not in a test. Everything is templated or generated. `scripts/rename_project.py` is the only rename mechanism, and `scripts/check_hardcoded_name.py` is a CI gate that fails if the literal string appears outside `meta/project.toml`, `docs/adr/`, and `CHANGELOG.md`.
- **The brand theme is one SVG and one stylesheet.** If the committee prefers Riffle, or Moho, or something nobody has thought of, the change is: edit three lines, replace `hero.svg`, run the rename script, supersede `docs/adr/0001-name.md`. No code changes. No doc rewrites.
  *Amended 2026-10-09 13:31 MDT: neither rule above holds yet. The name appears in 561 of 693 tracked files, `pyproject.toml` among them, and `scripts/check_hardcoded_name.py` passes through an allowlist (the python package, the tests, the docs, the examples, the workflows, and the root policy files), not the three locations named; `CHANGELOG.md` does not exist; and `scripts/rename_project.py` is still the phase 0 stub, which prints what it would replace and edits nothing. A rename is not an afternoon until that script does the substitution (the outside review of 2026-10-08).*

- **`cli_prefix` is not required to be a prefix of `name`.** m8r's binaries are `sf*`; SU's are `su*`. Nobody is confused. The brand can be evocative while the prefix is two characters you are content to type two hundred times a day. If `gb` reads too much like gigabyte for the committee's taste, change it independently of the name.

**Why this name, recorded now so it can be argued with later.** Gabbro is the coarse-grained plutonic rock of oceanic crust layer 3: a frozen magma chamber, Vp near 7 km/s, sitting above the Mohorovičić discontinuity. It is geologic without being a metaphor. It makes no claim about the software that a future feature can contradict. It has no meaningful trademark or package-name collision. It is two syllables, spellable on hearing, and searchable. It is not an island off the coast of Africa, does not begin with M, and does not compress to a numeronym, which matters for §1.5.

**Rejected: `Mauritius` / `m7s`.** An Indian Ocean island, adjacent to Madagascar, starting with M, abbreviating by the same rule that yields `m8r`. Three independent signals, all pointing at "derivative work." §1.5 exists to defeat exactly that inference; the name would reinstate it on the front page. The community reading is equally bad: m8r users see a hostile fork, not an independent project, and we need some of those people. Recorded in `docs/adr/0001-name.md` with this reasoning, so it is not relitigated from scratch.

**No naming system.** One brand, boring descriptive suffixes: `gabbro`, `gabbro-wave`, `gabbro-image`, `gabbro-plot`. Not Basalt, Peridotite, and Dike. A stratigraphic family costs N trademark searches, N registrations, and N squatting opportunities for zero additional recognition, over-determines the repo split by mineralogy, and breaks entirely on rename. See `docs/adr/0002-package-naming.md`. The theme survives in the *artwork*, which is where it belongs, and where it is one file.

---

## 3. Clean-room protocol (binding rules for the agent)

These are not suggestions. Violating them can void the legal argument in §1.

### 3.1 Prohibited actions

The agent MUST NOT:

- `git clone`, `pip download`, `curl`, or otherwise fetch the Madagascar source tree (`github.com/ahay/src`, `sourceforge.net/projects/rsf`) into any working directory.
- Read, `cat`, `view`, `grep`, or open any file from a Madagascar source distribution.
- Read Madagascar's wiki, selfdoc HTML, or reference manual and then paste any portion of it into a file, docstring, commit message, or design doc.
- Copy code from any GPL, LGPL, or AGPL project into `gabbro/` or `src/`.
- Accept a contribution whose provenance cannot be stated.

### 3.2 Permitted sources of knowledge

- Published papers, textbooks, and standards. Cite them. (Claerbout, *Earth Soundings Analysis*; Yilmaz, *Seismic Data Analysis*; Fomel's journal articles; the SEG-Y rev 1/rev 2 standard; SEG's SU format description.)
- **The behavior of installed m8r binaries, as a black box.** Running `sfwindow` on data you own and recording the bytes it produces is fact-finding, not copying. Output is not covered by the GPL (§1.2b). This is the sanctioned way to derive the RSF spec. *(Amended 2026-09-26 10:52 MDT: so is reading an installed binary's `--help` output, per sect. 1.2's amended grey zone and `CLEANROOM.md` sect. 2.)*
- Real `.rsf` files.
- Seismic Un*x source, subject to §3.3.
- Any Apache-2.0 / BSD / MIT / ISC / Zlib / BSL / Unlicense / CC0 project.

A permissively licensed library (MIT, BSD, Apache-2.0, CC-BY-4.0 per ADR 0017) may be the basis of a derived tool when vendored under `third_party/<name>/` with a manifest and named in the tool's `Provenance:` line; the `Algorithm:` line still cites the literature.

### 3.3 SU vendoring gate

To vendor any file from SU, ALL must hold, recorded in `third_party/su/MANIFEST.toml`:

1. It comes from a release ≥ 40 whose root `LICENSE` is the BSD-3 text.
2. Its own header does not contradict that grant.
3. It is not referenced by, or adjacent to, a pre-R40 `LEGAL_STATEMENT`.
4. There is no visible SEP attribution in the file or its `Credits:` block.
5. A one-paragraph justification of why reimplementation was rejected.
6. The file is placed under `third_party/su/`, **byte-for-byte unmodified**, with any needed adaptation done in a separate `shim.c`.
7. `NOTICE` is updated with the CSM copyright and the SU citation.

If any of 1-4 fails: **reimplement from the algorithm**, do not vendor.

Expected outcome: we vendor almost nothing. SU's value to us is as a *specification* of what tools should exist and what they should do, and as a reference implementation to test numerical agreement against.

### 3.4 Provenance headers

Every source file, no exceptions:

<!-- REUSE-IgnoreStart -->
```c
/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 * Algorithm: Fomel, S., 2002, Applications of plane-wave destruction
 *            filters: Geophysics, 67, 1946-1960.
 */
```
<!-- REUSE-IgnoreEnd -->

`Provenance:` is one of exactly:
- `original work.`
- `derived from <upstream>, <license>, see third_party/<x>/MANIFEST.toml`
- `implements <standard/spec>, see docs/specs/<x>.md`

CI rejects any file lacking an SPDX line or a `Provenance:` line.

### 3.5 Contributor hygiene

- **DCO sign-off** (`Signed-off-by:`) on every commit. This is lighter than a CLA and sufficient.
- A `CONTRIBUTING.md` section: *"If you have read Madagascar source code in the last 12 months, do not contribute to `gabbro/io/rsf*` or `src/libgb/`. You may contribute elsewhere. Say so in your PR."* This is the practical, small-project version of a two-team clean room. It is not perfect. It is materially better than nothing and it demonstrates good faith.
- The agent maintains `PROVENANCE.md`: a running log of every external source consulted, per module.

---

## 4. The data layer

### 4.1 The RSF specification (to be authored, not copied)

**Phase 0 deliverable: `docs/specs/rsf-v1.md`.** The agent derives this empirically. Method:

1. Obtain or generate a corpus of `.rsf` files (from installed m8r binaries operating on public data, from collaborators, from the SEG open datasets).
2. Write `scripts/rsf_probe.py` that hexdumps headers, enumerates observed keys, infers types, and reports statistics.
3. Write the spec in our own words, as a formal grammar (ABNF) plus a semantics section.
4. Validate: our reader must round-trip 100% of the corpus, and `sfin`/`sfattr` must agree with `gbin`/`gbattr` on every file.

**What the spec is expected to contain** (stated here as a hypothesis for the agent to *verify*, not as received truth; correct it against the corpus):

- Header is ASCII, a whitespace-separated sequence of `key=value` tokens and free-form prose. Prose is ignored by parsers. Values may be quoted with `"` or `'`.
- History accumulates: each program appends its command line and its parameters. **Later assignments of a key override earlier ones.** The header is therefore both metadata and a provenance log.
- Axis metadata: `n1..n9` (samples), `d1..d9` (sampling interval), `o1..o9` (origin), `label1..9`, `unit1..9`. Axis 1 is the fastest-varying (contiguous) axis.
- `esize`: bytes per element.
- `data_format`: e.g. `native_float`, `native_int`, `native_complex`, `native_uchar`, `ascii_float`, `xdr_float`. `native_*` means host byte order; `xdr_*` means big-endian IEEE.
- `in=`: path to the binary binary, OR `in="stdin"` meaning the binary follows in the same stream after a separator sequence. **Verify the separator bytes empirically.** (Expected: form-feed, form-feed, EOT, i.e. `\x0c\x0c\x04`.)
- `data_format=ascii_*` binaries are whitespace-separated text.
- The `datapath` environment variable / `.datapath` file controls where a writer places the binary.

Write the ABNF from what you observe. If a detail above is wrong, fix the spec and note it. Do not go look at `file.c`.

### 4.2 `libgb` C API

C99, no C++ in the public header, no globals, no `exit()` from library code, thread-safe.

```c
/* gb/file.h */
typedef struct gb_file gb_file;

typedef enum { GB_NATIVE_FLOAT, GB_NATIVE_COMPLEX, GB_NATIVE_INT,
               GB_NATIVE_UCHAR, GB_ASCII_FLOAT, GB_XDR_FLOAT } gb_format;

typedef struct {
    int    n;        /* samples */
    double d;        /* interval */
    double o;        /* origin  */
    char  *label;    /* borrowed */
    char  *unit;     /* borrowed */
} gb_axis;

gb_file *gb_open_read (const char *path, gb_error *err);   /* path==NULL => stdin  */
gb_file *gb_open_write(const char *path, gb_error *err);   /* path==NULL => stdout */

int        gb_ndim  (const gb_file *);
gb_axis    gb_axis_get(const gb_file *, int i);            /* i is 1-based, m8r convention */
gb_format  gb_format_get(const gb_file *);
size_t     gb_esize (const gb_file *);
int64_t    gb_leftsize(const gb_file *, int i);            /* product of n_{i+1..ndim} */

/* history / arbitrary keys */
int  gb_get_int   (const gb_file *, const char *key, int *out);
int  gb_get_float (const gb_file *, const char *key, double *out);
int  gb_get_string(const gb_file *, const char *key, const char **out);
void gb_put_int   (gb_file *, const char *key, int);
/* ... */

/* bulk io */
ssize_t gb_read_floats (gb_file *, float *buf, size_t n, gb_error *err);
ssize_t gb_write_floats(gb_file *, const float *buf, size_t n, gb_error *err);
int     gb_seek(gb_file *, int64_t element_offset, int whence, gb_error *err);

void gb_close(gb_file *);
```

Error handling: an out-parameter `gb_error*` with a code and a message. **No `sf_error()`-style abort inside the library.** The CLI shim decides whether to die.

### 4.3 Python API

Zero-copy where possible. `mmap` the binary binary.

```python
import gabbro as gb

f = gb.open("shots.rsf")            # lazy; header parsed, binary mmapped
f.shape                             # (n3, n2, n1) numpy order, axis-1 last/contiguous
f.axes                              # tuple of Axis(n, d, o, label, unit)
f.axes[0].label                     # "Time"
arr = f[:, :, 100:400]              # numpy view, no copy
f.history                           # list[HistoryEntry] parsed from the header prose

with gb.create("out.rsf", axes=f.axes, dtype="float32") as g:
    g[:] = arr * 2.0
    g.put(scale=2.0)                # arbitrary header keys
```

Also an `xarray` accessor (`gabbro.xr`) because that is what people actually want, and an `gabbro.dask` adapter for out-of-core.

**Axis ordering is a footgun.** m8r says axis 1 is fastest. NumPy says the last axis is fastest (C order). We therefore expose `f.shape` in NumPy order (reversed relative to `n1,n2,n3`) and document this in three places, and provide `f.rsf_shape` for the m8r ordering. Get this wrong once and every downstream bug is a transpose.

### 4.4 A second storage backend

RSF's flat binary is excellent for pipes and terrible for: random chunk access, compression, cloud object stores, and concurrent writes from a SLURM array.

Define `gabbro.io.Store` as an ABC. Two implementations:

- `RsfStore`: the interchange format. Canonical. Everything can read/write it.
- `ChunkStore`: **Zarr v3** (MIT) or **HDF5** (BSD-3 via h5py). Chunked, compressed (Blosc, BSD-3), parallel-writable, S3-capable.

The array API and the tools are backend-agnostic. `gbconvert in.rsf out.zarr` moves between them. Tools accept either. Pipes force `RsfStore`.

Recommendation: Zarr v3. HDF5's parallel story requires MPI-IO and its C library is a maintenance burden.

---

## 5. The tool layer

### 5.1 Single source of truth: `tool.toml`

Each tool is a directory. Its interface is declared once:

```toml
# tools/window/tool.toml
name = "window"
summary = "Window a portion of a hypercube."
category = "basic"
references = ["docs/specs/rsf-v1.md"]

[io]
stdin  = "one rsf file"
stdout = "one rsf file"

[[param]]
name    = "n1"
type    = "int"
default = "n1 of input"
doc     = "Number of samples on axis 1 to keep."

[[param]]
name    = "f1"
type    = "int"
default = "0"
doc     = "Index of first sample on axis 1."

[[param]]
name    = "j1"
type    = "int"
default = "1"
doc     = "Decimation factor on axis 1."

[[param]]
name    = "squeeze"
type    = "bool"
default = "true"
doc     = "Drop length-1 axes from the output."
```

`scripts/codegen.py` reads every `tool.toml` and emits:

1. `tools/window/_params.h`: a generated C struct + parser, no hand-written `getpar` calls.
2. `--help` text.
3. `--describe` → JSON schema on stdout. **This is what the flow engine consumes.**
4. `gabbro/tools/window.py`: a typed Python wrapper (`gabbro.tools.window(inp, n1=..., f1=...)`).
5. `docs/tools/window.md`.
6. Bash/zsh completions.

*Amended 2026-10-09 13:31 MDT: item 1 is not built. `scripts/codegen.py` emits the registry each tool's parameters are described in (`src/cli/tools.c`), which the shared parser `gbcli_parse` checks every argument against, unknown and badly typed ones refused; each tool then reads its values by hand (`gbcli_int` and its kin), its defaults typed a second time in C. Per-tool `_params.h` parsers and a `constraint` field stay deferred until a consumer wants one (ADR 0025, item 3). Items 2 to 6 are built as stated.*

The `doc` strings are written by us. This is the mechanism that guarantees §3.1's prohibition on copying selfdoc prose is structurally enforced: there is nowhere to paste it.

A tool may hand its work to the python package through the seam (`gbcli_python_tool`) when the algorithm is a translation whose value is in staying close to its source or is sparse linear algebra; such a tool is numpy-only at runtime, writes named outputs, and carries every gate a C tool carries.

### 5.2 CLI grammar

Every tool accepts both:

- **m8r-style:** `gbwindow n1=400 j1=2 < in.rsf > out.rsf`
- **POSIX-style:** `gbwindow --n1 400 --j1 2 -i in.rsf -o out.rsf`

Universal flags on every tool: `--help`, `--version`, `--describe`, `--dry-run`, `--verbose`, `--threads N`, `--seed N`.

*Amended 2026-10-09 13:31 MDT: the universal options built are `input`, `output`, `out`, `help`, `version`, `describe`, `verbose`, `pack`, and `binary`. `--dry-run`, `--threads`, and `--seed` are not built: a tool refuses them as unknown; the thread count comes from `OMP_NUM_THREADS`, which the engine sets from `Resources.cpus` (ADR 0018), and a tool that draws random numbers takes its own `seed=` (`gbnoise`).*

**Selfdoc behavior, preserved:** a tool invoked with no arguments and with stdin attached to a tty prints its usage and exits 1. This is the single most useful affordance in both m8r and SU and it is free. Discovery lives in `gb list`, `gb doc <tool>`, and `gb find <regex>` (which searches names, summaries, and parameter names across every tool). The *mechanism* behind all of it is generated from `tool.toml`, not scraped from comments. See §7.5.

`--describe` output is stable, versioned, and machine-parseable:

```json
{"schema": "gabbro.tool/1", "name": "window", "version": "0.3.1",
 "build": "sha256:...", "params": [{"name":"n1","type":"int",...}]}
```

### 5.3 Multicall binary

One executable, `gb`, plus argv[0] dispatch. `gbwindow` is a symlink (or a 40-byte shim on Windows) to `gb`. This gives:

- `gb window n1=400` and `gbwindow n1=400` are identical.
- One binary to sign, ship, and cache. 120 tools do not mean 120 megabytes of duplicated libc.
- `gb list`, `gb doc window`, `gb describe window` for free.

### 5.4 Tool inventory: what to build, in order

**Tier 1 (Phase 2, ~25 tools).** Nothing works without these.

`in` `attr` `disfil` `dd` `cp` `cat` `window` `transp` `pad` `reverse` `put` `math` `add` `scale` `spike` `noise` `stack` `spray` `interleave` `cut` `mask` `headermath` `sort` `rotate` `smooth`

**Tier 2 (Phase 3-4, ~40 tools).** Signal processing.

`fft1` `fft3` `bandpass` `filter` `deconvolution` (`pef`, `deco`) `envelope` `hilbert` `agc` `gain` `taper` `resamp` `stretch` `radon` `slant` `dip` `pwd` (plane-wave destruction) `pwsmooth` `mutter` `nmo` `inmo` `velan` `vscan` `dix` `stolt` `kirchhoff`/`kirmig` `phaseshift` `gazdag` `wavelet` `ricker` `convolve` `correlate` `threshold` `soft`/`hard` `clip` `histogram` `quantile`

**Tier 3 (Phases 7 and 11).** Heavy kernels, GPU. Split by ADR 0015.

*Phase 7, the passive suite.* A passive program with a GPU backend lands wholly in `gabbro-passive`, its cpu path included, as one tool with two backends; a program with no GPU backend is a core registry tool. The tier lists above describe phases 2 to 5; the registry (`docs/tools/index.md`) is the inventory from phase 7 on.

*Phase 11, the wave and imaging kernels.* FD acoustic/elastic modeling (2D/3D), RTM, ETRI, one-way migration, LSRTM, FWI gradient, in `gabbro-wave`, `gabbro-image`, and `gabbro-inversion` (ADR 0016).

All of these are separate packages that depend on the core. Do not put them in the core repo.

**Explicitly out of scope forever:** anything Vplot, anything X11, anything that opens a window.

### 5.5 Numerical parity, not bit parity

For each Tier 1/2 tool, a test compares against an *independent* reference: an analytic solution, a SciPy/NumPy implementation, or (where neither exists) the output of the corresponding `sf*` or `su*` binary if the maintainer has it installed.

**Important:** running `sfwindow` to produce a comparison array in CI is legally fine (§1.2b) but operationally bad, because it makes m8r a build dependency. Policy: parity tests against m8r are **opt-in, local-only, marked `@pytest.mark.parity`, skipped in CI**, and their outputs are never committed as fixtures. CI uses analytic and SciPy references only.

Tolerance: `rtol=1e-6` for float32 pipelines, `1e-12` for float64. Any tool that cannot meet this against an analytic reference is either buggy or the reference is wrong. Both are findings.

### 5.6 SEG-Y and SU format I/O

Write from the standard. The SEG-Y rev 1 and rev 2 specifications are published by SEG and freely available. The SU format is SEG-Y traces with the 3200-byte EBCDIC and 400-byte binary reel headers stripped, native-endian.

Deliverable: `gabbro.io.segy` and `gabbro.io.su`, pure Python + a C fast path.

Do not depend on `segyio` (LGPL-3.0). Dynamic linking to an LGPL library is permissible but imposes relinking obligations on downstream commercial users, which is exactly the friction we are trying to remove. Do not depend on `obspy` (LGPL-3.0) either. Reading `segyio`'s source for reference is also off-limits under §3.1.

Header word names (`tracl`, `tracr`, `fldr`, `ep`, `cdp`, `offset`, `sx`, `sy`, `gx`, `gy`, `ns`, `dt`, ...) come from the SEG standard and the published SU manual. Names and byte offsets are facts.

### 5.7 Graphics

`gabbro` produces arrays. `gabbro-plot` is a thin, optional package:

```python
from gabbro.plot import grey, wiggle, graph
grey(f, clip=0.98, cmap="seismic")   # -> matplotlib Axes
```

Plus `gbgrey`, `gbwiggle`, `gbgraph` CLI tools that write PNG/PDF/SVG. Backed by matplotlib. 3D by PyVista.

Vplot is dead. Do not resurrect it. Do not write a `.vpl` reader. Anyone who needs to read legacy `.vpl` can run `vpconvert` from their m8r install.

---

## 6. The flow engine: `gabbro.flow`

This is the heart of the project and the part most likely to be gotten wrong. Budget accordingly.

### 6.1 Why not SCons

For the record, because this will be asked: **SCons is MIT-licensed and poses no legal obstacle.** The reason to leave is fit. `rsf.proj`, m8r's SCons extension layer, is GPL and must be rewritten regardless.

SCons's problems in this domain:

- Its dependency model is built for compiling C. Implicit-dependency scanning, `CPPPATH` scanning, and the `Builder`/`Scanner` abstraction are dead weight.
- The node graph is constructed eagerly and fully in memory. It gets slow well before it needs to, and its scaling is worse than linear in places.
- No first-class notion of per-task **resources** (CPUs, memory, walltime, GPUs). Cluster execution is bolted on by shelling out.
- MD5 signatures of multi-terabyte binaries are unusable. m8r works around this with timestamp decider hacks.
- `SConstruct` is Python-with-magic-globals, not importable, not testable, not typeable.
- Poor introspection. "Why is this rebuilding?" is hard to answer.

### 6.2 Phase 0 requires a spike, not a decision

**Target workload, stated once so nobody over-engineers:** a typical flow is **~50 DAG nodes** over datasets in the **tens to low hundreds of GB**. A single node may fan out via `f.map()` over a few thousand shot gathers. That is the design point. Synthetic 5,000-node graphs appear in the test suite only as headroom checks, because they are free to generate and they catch accidental O(n^2) planning. Do not build for 10^6 nodes. Nobody has that flow.

Before writing a DAG engine, the agent produces `docs/design/flow-engine-tradeoff.md`, comparing on a realistic 50-node seismic flow with real data volumes:

| Candidate | License | Verdict criteria |
|---|---|---|
| **bespoke** | ours | control, ~2-3k LOC, we own the bugs |
| **doit** | MIT | Python-native, small, task-based. Weak cluster story. |
| **Snakemake** | MIT | mature, has SLURM executors, but rule/wildcard DSL is not Python-native and pipe-heavy flows are awkward |
| **Parsl** | Apache-2.0 | excellent HPC executors (SLURM, Flux), Python-native. Rebuild-avoidance is weak. |
| **Dask** | BSD-3 | great for arrays, wrong for file-level task graphs |
| **redun** | Apache-2.0 | good content-addressing model, small community |
| **Luigi** | Apache-2.0 | dated |
| **Ninja** | Apache-2.0 | as a *backend*, not a frontend. Very fast. |

**Recommended outcome (the spike may overturn this):** a **bespoke DAG core (~2-3k LOC)** implementing the graph, the cache, and the `why` explanation, with **pluggable executors**, one of which wraps **Parsl** for HPC and one of which wraps a local process pool. Rationale: rebuild avoidance and provenance are the differentiators and must be ours; scheduling is a commodity and should be borrowed.

Do not build a scheduler. Build a cache and a graph.

### 6.3 The DSL

Python. Importable. Testable. No magic globals.

```python
# flows/denmark.py
from gabbro.flow import Flow, Plot, Result, fetch

def build(f: Flow) -> None:
    raw = f.fetch("wz.35.H", dataset="wz")

    wind = f.run(
        "wind.rsf",
        inputs=[raw],
        pipeline=[
            ("dd",     dict(form="native")),
            ("window", dict(n1=400, j1=2)),
            ("smooth", dict(rect1=3)),
        ],
    )

    mute = f.run("mute.rsf", inputs=[wind],
                 pipeline=[("mutter", dict(v0=0.31, half=False))])

    f.result("denmark", [wind, mute], layout="side-by-side")
```

Notes:

- A `pipeline` is a list of (tool, params). It compiles to one shell pipeline (`gbdd form=native | gbwindow n1=400 j1=2 | gbsmooth rect1=3`) and is **one DAG node**, because the intermediates are never materialized. This matters: it is the correct granularity, and SCons gets it right too.
- Params are validated against `gb describe <tool>` **before anything runs**. Typos fail at plan time, not at hour six of a cluster job.
- Escape hatch: `f.shell("...")` for arbitrary commands, and `f.python(fn, ...)` for a Python callable, with the callable's source hash contributing to the task key.

### 6.4 Rebuild avoidance (the actual hard problem)

**Task key:**

```
key = H( tool_identity || canonical_params || input_digests || env_subset || engine_version )
```

*Amended 2026-09-26: the key gains the output path as a sixth component (`engine_version` 2), so two tasks with one computation and two outputs no longer share a record (review 2026-09-25, 2.6; `docs/specs/gabbro-prov-1.md`). `canonical_params` and the tool slot of a python action are folded by one encoder, `keys.canonical`, which refuses a value it cannot fold at plan time (review 2026-09-26, 1.1 and 1.2).*

*Amended 2026-09-26 10:52 MDT: the tool slot of a python action follows every file its code reaches that is not the environment; the boundary was the action's own directory tree (review 2026-09-26, E8, ruled in `docs/design/critic-review-2026-09-26.md` sect. 9a item 1). A file under a `site-packages` or `dist-packages` directory, the standard library, and gabbro itself are the environment, named and not followed, and `gb why` lists the files of the environment an action reached. A followed file is hashed with its source text and named by its path relative to the action's directory inside that tree, by its module name outside it, so the same flow keys the same when the checkout moves; the record is the docstring of `Flow._action_identity`.*

*Amended 2026-12-04 17:47 MST, the maintainer's ruling of 2026-12-04 on #240: a tool of the core is keyed by its build hash, a digest of what it is built from (its own folder, all of `src/libgb` and `src/cli`, the vendored fft, every header under `tools/`, the build file, the compiler and the flags), written into `gb` by `src/toolhash/toolhash.c` at build time, not by the digest of the whole `gb` binary, so a change to one tool reruns only that tool's tasks. A tool that reports none keeps the binary's digest. `engine_version` 3. ADR 0076 (accepted 2026-12-04 23:18 MST) and `docs/design/per-tool-hash.md`.*

*Amended 2026-12-14 15:29 MST, the maintainer's ruling of 2026-12-14 on #424 (course 1): the tool slot of a python action folds, beside the text of each class and of each module taken whole, the values that text left as they are in the process taking the key (a class's attributes that are not code, a module's values that are neither code nor modules, by `keys.canonical`), so a session that edited such a statement and did not load the file again keys what it ran. A value the encoder cannot fold there is not refused: the task runs and is not recorded, as for code that is not its text (#338). `engine_version` 4. ADR 0008, the entry of 2026-12-14.*

- `tool_identity` = tool name + tool version + the tool's build hash, which its `--describe` reports (a hash of the tool binary, cached by inode/mtime/size, for a tool that reports none; amended 2026-12-04, below).
- `canonical_params` = params serialized in sorted-key JSON, with defaults *resolved and included*. Two flows that differ only by an explicit default must produce the same key.
- `env_subset` = an explicit allowlist (a site's solver switch, say; never `OMP_NUM_THREADS`, which the engine sets from `Resources.cpus` and which cannot change bytes, ADR 0018; never `GB_DATAPATH`, which moves a binary and cannot change one). Never the full environment; that guarantees permanent cache misses.
- `engine_version` bumps invalidate everything. Use sparingly.

**Input digests, at seismic scale.** Take a 200 GB input. MD5 at ~500 MB/s costs about seven minutes, every time you type `gb run`, per input. That is what makes SCons's signature model unusable here. xxHash3 at ~5 GB/s costs forty seconds, which is better and still absurd for a no-op rebuild check. Three-tier strategy:

1. **`stat` fingerprint** `(dev, inode, size, mtime_ns)` cached in a local SQLite `.gabbro/cache.db`. If it matches, reuse the previously computed content hash. This is what `ccache` and `bazel` do.
2. **Full content hash** with xxHash3 (multi-GB/s) computed lazily, only when the stat fingerprint misses.
3. **`--verify=hash`** forces full re-hashing of everything. `--verify=stat` (default) trusts tier 1. `--trust-inputs raw/*.rsf` marks immutable raw data as never-rehashed.

*Amended 2026-12-04 17:40 MST (issue #334, recording issue #221 and ADR 0008): a filesystem that keeps whole seconds (HFS+, BeeGFS) gives every write in one second that second's time, so a file rewritten in place at its own size in the second it was fingerprinted keeps `(dev, inode, size, mtime_ns)` with nothing put back. A whole-second time is therefore kept in a fingerprint only once the clock is two seconds past it (`settled()` and `SETTLE_NS` in `python/gabbro/flow/cache.py`), whether the fingerprint follows a read (`Cache.content_hash`) or the digest taken as an output was written (`Cache.remember`, ADR 0019). Until then the row keeps the digest without a time, which no stat matches, so tier 1 does not reuse it: the content hash is computed at each look until the time is two seconds old, and once more at the first look after that, although the file's fingerprint has not moved. A time with a fraction of a second is kept at once, so items 1 and 2 hold as written where times have one. Adversarial scenarios a38 to a40 hold the engine to this.*

*Amended 2026-12-06 01:35 MST (issue #336): before tier 2 reads a file of 512 MiB or more whose whole-second time is less than two seconds old, it waits until the clock is two seconds past that time, two seconds at most, then stats the file and reads it (`await_settled()` and `SETTLE_BYTES` in `python/gabbro/flow/cache.py`). The row keeps its time, so the content hash of such a file is computed once, at the first look, and not again at the next. A file under 512 MiB is read as the amendment above says, since reading it again costs less than the wait, and a fingerprint stored with the digest taken as an output was written (`Cache.remember`) is stored without a wait and without its time, as before. The time rule itself is unchanged.*

A trusted input's first fingerprint is its content by default, or its stat alone (path, size, mtime) under `f.fetch(..., trust='stat')` or `--trust-by stat`; after it, never rehashed by the stat tier. `--verify=hash` beats trust (item 3 above): a content-trusted input is rehashed and a stat-trusted one is re-stat'ed, still never read.

*Amended 2026-12-06 13:05 MST, the maintainer's ruling of 2026-12-06 about 12:45 MST on issue #237, form b of the two that were built: a raw input whose binary is gone makes no up-to-date task stale. The stat tier never looks at a trusted input's binary, and raw data written split has its binary under `GB_DATAPATH`, where a scratch purge takes it. While every task that reads such an input is up to date, `gb plan`, `gb run` and `gb status` pass as before, the same lines on stdout and the same exit status, with one line on stderr that names the inputs and says that the tasks reading them cannot be rebuilt until the raw data is fetched again or the binaries are put back. Once a task that reads one would run, by the plan at the tier asked for, the run is refused before anything starts: `gb plan` exits 1 and `gb run` starts nothing and removes nothing, in one sentence that names the task, why it would run, the input and the missing binary. An input that is not trusted makes its task run by being gone, so it is refused at once, and so is a trusted one under `--verify=hash`, which cannot rehash what is not there. The check is `Flow.check_lost` of `python/gabbro/flow/graph.py`, one stat per raw input where a plan was just made (`gb plan`, the SLURM submitters), and it moves no task key. Form a, a refusal at plan time whenever a raw binary is gone, was not taken: it refuses a finished flow whose raw data was purged. `docs/guide/rebuild-model.md` (the trust levels) is the reader's page.*

For RSF specifically: the header is always hashed in full (it is kilobytes); the binary binary uses the tiering above.

**Explainability is a feature.** `gb why out.rsf` must print:

```
out.rsf will rebuild because:
  input wind.rsf changed (content hash a3f1.. -> 91cd..)
  ... which rebuilt because:
    param j1 changed (2 -> 4)
```

This alone justifies the bespoke engine. No existing tool does this well.

**Outputs are recorded, not guessed.** After a task runs, the engine records `(key -> [output paths, output hashes, exit code, wall time, peak RSS, stdout/stderr tail])` in `.gabbro/cache.db`. A packed pipeline output's hash is taken from the bytes as the engine writes them, and every other output's by reading the file back (ADR 0019); the two are the same digest, and a stale or corrupted output never reads as current either way. A second run with the same key and intact outputs is a no-op.

**Optional content-addressed store.** `.gabbro/cas/<hash>` with hardlinks into the working tree. Gives cheap `gb restore`, branch switching, and remote cache sharing. Ship it behind `--cas` in Phase 4, not Phase 3.

### 6.5 Executors

```python
@dataclass
class Resources:
    cpus: int = 1
    mem: str = "4G"
    time: str = "01:00:00"
    gpus: int = 0
    partition: str | None = None
    constraint: str | None = None
    account: str | None = None
```

Attached per-task, with a flow-level default:

```python
f.run("rtm.rsf", inputs=[vel, shots], pipeline=[("rtm3d", {...})],
      resources=Resources(cpus=32, mem="256G", gpus=4, time="12:00:00",
                          partition="gpu"))
```

Executor interface:

```python
class Executor(Protocol):
    def submit(self, task: Task) -> Handle: ...
    def wait(self, handles: list[Handle]) -> Iterator[Result]: ...
    def cancel(self, handle: Handle) -> None: ...
```

Implementations:

- **`LocalExecutor`**: process pool, `--jobs N`, respects `Resources.cpus` for admission control.
- **`SlurmSubmitExecutor`**: walks the DAG, emits one `sbatch` per task with `--dependency=afterok:<jobids>`, submits everything, and **exits**. The driver does not need to stay alive. `gb status` polls `sacct`. This is the mode that survives a dropped SSH session.
- **`SrunExecutor`**: the driver runs inside an existing allocation (`salloc`/`sbatch` wrapping `gb run`) and dispatches steps via `srun --exclusive -n1 -c<cpus>`. Lower latency, better for many short tasks. Requires the driver to stay alive.
- **`SlurmArrayExecutor`**: for `f.map()` over N shot gathers, emits a single `sbatch --array=0-N%K` with the task index selecting the shot. **Critical for real seismic work**, where N is commonly 10^3 to 10^4 and one `sbatch` per shot will get you banned by your sysadmin.
- **`ParslExecutor`**: wraps Parsl for sites with Flux, PBS, LSF, or Cobalt, and for multi-site.

*Amended 2026-10-20 19:35 MDT: `LocalExecutor`, here and in phase 3's list below, was removed on 2026-10-20 (`a4d9285`, the outside review of 2026-10-15, N8), since nothing in the package ran it. The local pool is the cli's `DispatchExecutor` (`python/gabbro/flow/cli.py`), which takes `gb run --jobs N` and admits by the cpu and gpu budgets (ADR 0020, `docs/design/gpu-device-story.md`).*

SLURM specifics the agent must handle:

- Job arrays cap at `MaxArraySize` (often 1001). Chunk automatically: N=50000 becomes 50 arrays of 1000, with the driver batching.
- Dependency chains have a max length. Prefer arrays + `afterok` on the array as a whole.
- `--dependency=afterok` on a cancelled job leaves dependents in `DependencyNeverSatisfied`. Reap them.
- Requeue on `NODE_FAIL` and `PREEMPTED`; do not requeue on nonzero exit.
- Scrape `sacct -j <id> --format=JobID,State,ExitCode,MaxRSS,Elapsed` into the provenance record. Peak RSS from a prior run is how you set `mem` correctly on the next one. Ship `gb resources suggest`.
- Emit `stdout`/`stderr` to `.gabbro/logs/<taskkey>/`. Never to the flow directory.
- **stdin/stdout pipelines inside a batch job** are just a shell pipeline in the job script. Nothing special. But a pipeline node cannot be split across nodes, which is a documented constraint on `pipeline=[...]`.

### 6.6 Flow CLI

```
gb plan [--dot | --json | --ascii]     # what would run, and why
gb why  <target>                       # explain a single rebuild
gb run  [--jobs N] [--executor local|slurm|srun|parsl] [--dry-run] [--force]
gb status                              # poll running cluster jobs
gb cancel
gb clean [--all | --targets t1 t2]
gb lock                                # freeze tool versions + input hashes
gb repro <flow.py>                     # run from a lockfile, verify output hashes
gb graph --html                        # interactive DAG
gb resources suggest                   # from prior sacct data
```

*Amended 2026-09-26 08:16 MDT: `gb repro` is built and spelled
`gb repro [-f flow.py]`, with `--into`, `--keep`, `--json`, and
targets: it reruns the flow in a scratch tree of links and holds every
output to its recorded sidecar (ADR 0021). `gb lock` is not built: the
sidecar tree is the lock, recording tool ids and digests, parameters,
and input and output digests (ADR 0021). `gb graph --html` is struck:
`graph` is a shipped tool, and ADR 0010's reserved-name rule means a
verb can never take a tool's name. `gb plan --dot | dot -Tsvg` and
`gb plan --boxy` serve the interactive-DAG need today, and
`gb plan --html` is the spelling if one is ever built.*

*Amended 2026-12-06 13:05 MST, the maintainer's ruling of 2026-12-06 about 12:45 MST on issue #246 ("amend plan now"): `gb run` as built takes neither `--dry-run` nor `--force`, and the list above stands as the plan of its day. `gb plan` took the place of `--dry-run`: it prints what would run, and why, and starts nothing. Three things come in 0.2.0: targets (`gb run T ...` brings the named targets and what they read up to date and nothing else), `--force` (a finished task run again, defined as `gb clean --targets T` followed by `gb run T`), and `--verbose` (each task's command printed as it starts). Until then `gb run` brings the whole flow up to date and refuses each of the three as an unrecognized argument, at exit 2; `docs/help.md` states the limit, and `docs/m8r-differences.md` gives the lines that serve meanwhile (to make one output again, `gb clean --targets out.rsf` and then `gb run`). Nothing is built by this amendment. (Renumbered 2026-12-06 23:19 MST: this amendment named the releases 1.1 and 2.0; by the ruling of 2026-12-06, shortly after 23:00 MST, they are 0.2.0 and 1.0, `docs/versioning.md` sect. 8.)*

*Amended 2026-12-13 21:38 MST, the maintainer's ruling of 2026-12-13 on issue #246: the three are built, and `--dry-run` with them. `gb run T ...`, or `gb run --targets T ...` as `gb clean` and `gb cancel` take them, names the targets as `gb repro` names them and brings them and everything upstream of them up to date; the rest of the flow is not looked at. `--force` runs the targets named, or every task, again where they are up to date, as `gb clean --targets T` and then `gb run T` would: under the key the task had, so that one which comes out the same leaves the tasks that read it up to date, and with nothing removed before the task starts. `--dry-run` is `gb plan`'s listing with the command of each task that would run under its line; it runs nothing and takes no lock, and `gb plan` is as it was. `--verbose` prints each task's command as it starts, under the local and srun executors, and is refused under sbatch, where the tasks start in their jobs. `-B` is not taken: make's `-B` remakes every prerequisite of a target as well, which `--force` does not, and the flow verbs write their options in full (issue #239). A value is not taken on the `gb run` command line, by the maintainer's ruling of 2026-12-13 about 22:15 MST: a word holding `=` that names no task or output (`gb run rect1=9`) is refused at exit 2 in one sentence that names it and says to read the value in `flow.py` from a JSON file or an environment variable, as `docs/guide/rebuild-model.md` shows under "A value from a file or the environment". (Changed 2026-12-13 23:37 MST: this sentence, written before the ruling, called the choice undecided.)*

`gb plan --dot | dot -Tsvg` must work. It is the single most useful debugging tool you will ship.

### 6.7 Provenance output

For every target, alongside `out.rsf`, write `out.rsf.prov.json`:

```json
{"schema":"gabbro.prov/1","target":"out.rsf","key":"sha256:...",
 "tool":"window","tool_version":"0.3.1","tool_hash":"sha256:...",
 "params":{"n1":400,"j1":2,"f1":0,"squeeze":true},
 "inputs":[{"path":"wind.rsf","hash":"xxh3:..."}],
 "output_hash":"xxh3:...","started":"2026-07-09T14:22:01Z",
 "elapsed_s":41.2,"max_rss_mb":1820,"slurm_job":"18234_17",
 "host":"cn0341","gabbro_version":"0.4.0"}
```

*Amended 2026-09-26: this sketch predates the normative schema,
`docs/specs/gabbro-prov-1.md`, which a reader should follow: there
`tool_version` and `gabbro_version` are `tool_id` and
`engine_version`, digests are BLAKE2b-128 hex with no algorithm
prefix, `task` and `env` are added, and `host`, `slurm_job` and
`max_rss_mb` are optional (the first review of 2026-09-25, sect. 5).*

Additionally, append a single history line to the RSF header, in our own format, so a bare `.rsf` file remains self-describing when the sidecar is lost.

`gb repro` reads the `.prov.json` tree and reruns, then diffs output hashes. That is a reproducibility claim with teeth.

---

## 7. Engineering

### 7.1 Repository layout

```
gabbro/
  LICENSE                 Apache-2.0
  NOTICE                  attributions (CSM/SU if vendored, etc.)
  PROVENANCE.md           running log of consulted sources, per module
  CLEANROOM.md            §3 of this document, as policy
  CONTRIBUTING.md         DCO, the m8r-reader rule
  meta/project.toml       the single naming constant

  src/libgb/              C99 core: rsf io, params, error, memory
  src/libgb/include/gb/
  src/kernels/            C/C++ numerical kernels, no io, no argv
  src/kernels/cuda/       optional, guarded by GB_WITH_CUDA
  src/cli/                the multicall `gb` binary, argv dispatch

  tools/<name>/tool.toml  interface declaration
  tools/<name>/main.c     the implementation
  tools/<name>/test_*.py

  python/gabbro/
    io/                   rsf.py, segy.py, su.py, zarr_store.py
    tools/                GENERATED wrappers
    flow/                 graph.py, cache.py, keys.py, executors/
    plot/                 optional extra

  third_party/su/         vendored, unmodified, MANIFEST.toml
  scripts/codegen.py
  scripts/rsf_probe.py
  scripts/rename_project.py
  docs/specs/rsf-v1.md
  docs/design/*.md
  benchmarks/
```

### 7.2 Build

- CMake ≥ 3.24, `scikit-build-core` for the Python build.
- `pyproject.toml` is the entry point. `pip install .` builds C and Python.
- Wheels via `cibuildwheel`: manylinux_2_28 x86-64 and aarch64, macOS arm64. Windows is best-effort (the multicall symlinks need shims).
- CUDA is an optional extra: `pip install gabbro[cuda]` pulls prebuilt kernels; source builds gate on `GB_WITH_CUDA=ON`.
- Also ship a conda-forge recipe. That is where geophysicists live.

### 7.3 Testing

- `pytest` + `hypothesis`. Property tests on the RSF codec: for any axes/dtype/values, `read(write(x)) == x`.
- Round-trip the full `.rsf` corpus from §4.1 on every CI run.
- Tool tests compare against analytic or SciPy references, `rtol=1e-6` float32.
- `@pytest.mark.parity` tests against m8r/SU binaries: local-only, never in CI, never committed fixtures (§5.5).
- ASAN + UBSAN build in CI. Valgrind on the C test suite nightly.
- `pytest-benchmark` on the flow engine: the 50-node reference flow must plan in under 100 ms; a synthetic 5,000-node graph must plan in under 2 s. The second number exists to catch quadratic blowups, not because anyone has such a flow.
- A SLURM integration test against a containerized Slurm (`slurm-docker-cluster`) in CI. Untested cluster code is broken cluster code.

  *Amended 2026-09-26 10:44 MDT: the test runs on a one-node slurm-wlm cluster installed on the runner, not a containerized one (ADR 0028, from `docs/phase-4-review.md` sect. 3.6 and 8.6).*

  *Amended 2026-10-09 13:31 MDT: three items above are built otherwise. Hypothesis drives the property tests, but the suites are the project's own runners, which print a count and exit nonzero on a failure; pytest collects only the io and tools suites. There is no `@pytest.mark.parity`: parity against the reference binaries is a local script, never run in ci. There is no nightly valgrind run; ASAN and UBSAN run in ci.*

### 7.4 License enforcement in CI

Hard gates. Merge blocked on failure.

1. `reuse lint`: every file has SPDX.
2. `scripts/check_provenance.py`: every file has a `Provenance:` line matching the three allowed forms.
3. `pip-licenses --fail-on="GPL;AGPL;LGPL"` on the resolved dependency tree, including transitive.
4. A CMake check that no linked library resolves to `libfftw3`, `libgsl`, `libreadline`.
5. `scancode-toolkit` or `licensecheck` scan of `third_party/`, output committed as `third_party/SCAN.json`.
6. `scripts/check_no_m8r.py`: greps the tree for `sf_`, `sfwindow`, `librsf`, `vplot`, `rsf.proj`, and known m8r identifier patterns outside of `docs/` and `CLEANROOM.md`. Any hit is a review flag, not necessarily a failure, but a human must clear it.

### 7.5 Documentation: schema-first, not selfdoc

**Documentation is a release-blocking deliverable of every phase, not a Phase 8 activity.** Phase 8 is where we write *tutorials and narrative*. Reference material ships with the code that it describes, in the same PR, or the PR does not merge.

#### 7.5.1 Why selfdoc is the wrong mechanism, and what to keep from it

Madagascar and SU both use **selfdoc**: a prose block sits in a comment inside the `.c` file, delimited by markers, and a scraper (`updatedoc`, `sfdoc`, `sudoc`) extracts it to build the manual. Running the tool with no arguments prints it.

The *user experience* of selfdoc is excellent and we keep all of it. The *mechanism* is bad, for four reasons:

1. **It drifts.** The comment says `n1` defaults to the input's `n1`. The code says `sf_getint("n1",&n1) || (n1 = 0)`. Nothing checks. In a 1000-tool package, some fraction of the selfdoc is simply false, and there is no way to know which fraction.
2. **It is duplicated.** The parameter appears twice: once in the comment, once in the `getpar` call. Two places to edit, one place people forget.
3. **It is not machine-readable.** It is prose. A flow engine cannot parse it to validate `j1=2` before submitting a twelve-hour job. m8r's `SConstruct` cannot catch a typo'd parameter; it discovers it at runtime, in the pipeline, after the previous stage already burned an hour.
4. **The examples rot.** Selfdoc examples are never executed. Half of them stopped working three releases ago.

**Our inversion:** documentation is not extracted from code. **Code is generated from documentation.** `tools/<name>/tool.toml` (§5.1) is the single source of truth, and it emits the C parser, `--help`, `--describe` JSON, the Python wrapper, the docs page, and shell completions. The comment and the `getpar` call cannot disagree because there is only one of them. This is the same idea as OpenAPI, `clap`'s derive macros, or protobuf: declare the contract, generate the implementation.

*Amended 2026-12-06 13:02 MST, the maintainer's ruling of 2026-12-06 about 12:45 MST on issue #303 ("correct it now"): "cannot disagree because there is only one of them" does not hold for a parameter's default. The manual, `--describe`, the docs page and the completions are generated from `tool.toml`, but each tool reads its values by hand (sect. 5.1's amendment of 2026-10-09), so a default is written twice: the `default` of `tool.toml`, which the manual, `--describe` and the task key of the flow engine read, and the last argument of the getter in the tool's source (`gbcli_int(&a, "n", 3)`), or the keyword default of `run()` in a tool written in python, which is the one the tool computes with. No getter reads the first and no gate compares the two, so they are kept equal by hand, as `docs/api/cli.md`, `docs/guide/writing-a-tool.md` and `docs/tutorials/04-first-tool.md` say. On the tree of this amendment no tool's two defaults differ: the survey script of the issue paired 566 of them (368 in C getters, 198 in `run()` keywords), and the 64 it cannot pair, with the one it reports (a default in words, `block=` of `zerocross`), were read in the source. A gate in `make check` that pairs the two comes in 0.2.0, and one literal for both waits for 1.0. (Renumbered 2026-12-06 23:19 MST: this amendment named the releases 1.1 and 2.0; by the ruling of 2026-12-06, shortly after 23:00 MST, they are 0.2.0 and 1.0, `docs/versioning.md` sect. 8.)*

*Amended 2026-12-13 21:41 MST (issue #303): the gate of the amendment above is in place. `scripts/check_defaults.py` (`make checkdefaults`, a policy gate of ci) pairs the `default` of each `[[param]]` with the last argument of every getter that reads it in the tool's C source, the functions of `src/cli` the tool calls among them, and fails on a pair whose two literals differ; check 3 of `scripts/check_seam.py` pairs it with the default of the `run()` keyword of a tool written in python the same way. A default either side derives or states in words is still kept equal by hand. On the tree of this amendment the gate paired 404 declared defaults of the C tools and 241 of `run()`, and none differ; it skipped 217 and 111, which it counts and which are kept by hand.*

**What we keep from selfdoc, exactly:**

- `gbwindow` with no arguments and stdin a tty prints usage and exits 1. Every tool. No exceptions.
- `gbwindow --help` prints the full reference.
- `gb doc <tool>` prints the same thing, plus references and examples.
- `gb find <regex>` searches names, summaries, and parameter names across all tools. (This is `sufind`/`sfdoc`, which is genuinely the best discovery tool in either package.)
- `gb list [--category filter]` enumerates everything.

#### 7.5.2 What `tool.toml` must carry

Extending §5.1 with the fields that make the docs real:

```toml
name    = "window"
summary = "Window a portion of a hypercube."
category = "basic"

description = """
Extracts a rectangular sub-hypercube. Each axis i is controlled by a triple:
f<i> (index of the first sample kept), n<i> (how many), j<i> (decimation).
Axes not mentioned pass through untouched.
"""

references = [
  { cite = "Claerbout, J.F., 1992, Earth Soundings Analysis: Processing versus Inversion",
    doi = "" },
]

[[param]]
name = "j1"
type = "int"
default = "1"
constraint = "j1 >= 1"
doc = "Decimation factor on axis 1. Keep every j1-th sample."

[[example]]
title = "Take the first 400 samples of every other trace"
flow  = "gbspike n1=1000 n2=100 | gbwindow n1=400 j2=2 | gbattr"
expect = "n1=400 n2=50"
```

- `constraint` is compiled into the generated parser **and** rendered into the docs. One statement, enforced and displayed.
- `references` renders to a per-tool bibliography and aggregates into a site-wide one. Every algorithm cites its paper. This is also our §3.4 provenance trail, so it is doing double duty.
- `example` blocks are **executed in CI**. `scripts/test_examples.py` runs each `flow`, asserts `expect`, and fails the build. A documented example that does not run is a bug of the same severity as a segfault. This is the single largest improvement over selfdoc and it costs almost nothing.

#### 7.5.3 CI documentation gates (added to §7.4)

7. **Doc coverage.** `scripts/check_docs.py` fails if: any tool lacks `summary`, `description`, or at least one `example`; any `[[param]]` lacks `doc`; any tool in Tier 2 or 3 lacks a `references` entry; any public C symbol in `include/gb/` lacks a Doxygen block; any public Python symbol lacks a numpydoc docstring.
8. **Executable examples.** Every `[[example]]` in every `tool.toml` runs and matches `expect`.
9. **Link check.** No dead internal or external links in `docs/`.
9b. **No hardcoded name.** `scripts/check_hardcoded_name.py`: the project name literal appears only in `meta/project.toml`, `docs/adr/`, and `CHANGELOG.md`. Everything else templates it. This is what keeps the rename cheap (§2.4).
9c. **Brand is swappable.** `scripts/check_brand.py`: a blank `hero.svg` and a one-character tagline still build a valid site (§7.6.4).
10. **Prose provenance.** `scripts/check_no_m8r.py` extends to `docs/`, checking for phrasing lifted from m8r selfdoc or wiki. Documentation copying is a copyright violation exactly as source copying is, and it is the failure mode a careless agent is most likely to commit. See §3.1.

*Amended 2026-10-09 13:31 MDT: of these gates, 8 is built as stated and 9b is built through an allowlist (§2.4's amendment). Gate 7 checks every tool's `summary`, `description`, `usage`, inputs, examples, and every parameter's `doc`, but not `references`, Doxygen blocks, or numpydoc docstrings; 36 of the 67 tools cite no reference. Gates 9 (link check), 9c (brand), and 10 (prose provenance) are not built: `scripts/check_no_m8r.py` skips `docs/` (`docs/phase-8-review.md`).*

#### 7.5.4 The five layers of documentation

Each has an owner, a format, and a place.

| Layer | Format | Where | Generated? |
|---|---|---|---|
| **Tool reference** | `tool.toml` | `docs/tools/*.md` | Yes, fully |
| **Python API reference** | numpydoc docstrings | `docs/api/` | Yes, via `mkdocstrings` |
| **C API reference** | Doxygen blocks | `docs/capi/` | Yes, via `doxygen` + `moxygen` |
| **Specs** | hand-written | `docs/specs/rsf-v1.md`, `gabbro.prov/1`, `gabbro.tool/1` | No. These are normative. |
| **Narrative** | hand-written Markdown | `docs/guide/`, `docs/tutorials/` | No |

Plus **ADRs** (`docs/adr/NNNN-title.md`): one short record per significant decision, in the Nygard format (context, decision, consequences). The flow-engine choice, the Zarr-vs-HDF5 choice, the Eigen/MPL question, and the axis-ordering convention each get one. In two years somebody will ask why axis 1 is last in `f.shape`, and the answer should be a file, not a person.

#### 7.5.5 Narrative documentation (Phase 8 content)

- **Tutorials**, in this order: (1) read an RSF file in Python and plot it; (2) run your first flow locally; (3) run the same flow on SLURM without changing it; (4) write your first tool; (5) make a result reproducible.
- **Guide**: the data model, axis ordering (three times, in three places, because it is the number one bug), the rebuild model and `gb why`, resources and executors, provenance and `gb repro`.
- **Migration guide**, *"Coming from Madagascar"*: a mapping table of tool names (`sfwindow` → `gbwindow`), a `SConstruct` → `flow.py` side-by-side using **our own example**, and a section on what deliberately does not exist (Vplot, `sfpen`, 900 tools). It contains no m8r prose and no m8r code. It links to ahay.org rather than reproducing anything from it.
- **Reproducible examples** live in `examples/`, each a `flow.py` plus a `README.md`, each run in nightly CI on small data, each rendered on the website with its figures. This is m8r's best idea and we should steal the *idea* with enthusiasm and none of the bytes.
- **Every doc page carries a "last verified against version X" stamp**, emitted by the build.

---

### 7.6 The website

**Build it in Phase 9. Reserve the domain in Phase 0.** The domain costs twelve dollars and squatters read GitHub. Everything else waits until there is something to show, because a documentation site for vapor is worse than no site.

#### 7.6.1 Principle

The website is **not a separate artifact**. It is `mkdocs build` run against the repo. If a page is not in `docs/`, it is not on the site. There is no CMS, no wiki, no second place where a parameter default can be wrong. Madagascar's wiki drifted from Madagascar's code, and that is not a criticism of the people involved, it is what happens to every wiki.

Corollary: the site is versioned. `mike` deploys `latest`, `stable`, and every tagged release. A user on v0.4 reads v0.4's tool reference, not `main`'s.

#### 7.6.2 Stack

- **MkDocs + Material for MkDocs** (both MIT). Not Sphinx, not LaTeX-first, not Jekyll.
- `mkdocstrings` for the Python API, `moxygen` for the C API, `mike` for versioning.
- **Search:** Material's built-in lunr index is adequate at our scale. Algolia DocSearch is free for open source and better; apply once the site is live.
- **Tool index:** a single-page searchable, filterable table built client-side from the aggregated `--describe` JSON of every tool. This is a static JSON blob emitted by `scripts/codegen.py`. It is the page people will actually bookmark.
- **Executable examples:** `mkdocs-jupyter` renders notebooks statically. A "Try it" button backed by **JupyterLite** (pure browser, no server, no bill) is a Phase 9 stretch goal, gated on whether a WASM wheel is feasible. It probably is not, initially. Do not block the site on it.
- **Hosting:** GitHub Pages behind the custom domain, or Netlify/Cloudflare Pages if we want preview deploys per PR (worth it). Zero servers. Zero database. Zero maintenance burden on a project with no ops budget.
- **Analytics:** Plausible or nothing. Not Google Analytics.

#### 7.6.3 Information architecture

```
/                       what it is, in one screen, with a working code sample
/install                pip, conda, from source, the CUDA extra
/tutorials/             the five tutorials from 7.5.5
/guide/                 data model, flows, rebuild model, executors, provenance
/tools/                 the searchable index + one generated page per tool
/api/python/            generated
/api/c/                 generated
/specs/rsf-v1           normative, citable, versioned
/specs/gabbro-tool-1     the --describe schema
/specs/gabbro-prov-1     the provenance schema
/examples/              reproducible flows, with figures, each CI-verified
/migrating/             coming from Madagascar; coming from SU
/adr/                   architecture decision records
/contributing           DCO, the clean-room rules, how to add a tool
/license                Apache-2.0, NOTICE, third-party attributions
/governance
/changelog
```

The landing page must answer, above the fold, in this order: *what is this*, *why is it not Madagascar*, *show me code*, *how do I install it*. Nothing else. No mission statement.

#### 7.6.4 The hero, and how to throw it away

*Amended 2026-11-12 20:26 MST, the maintainer's ruling of 2026-11-11: the site takes the brand of the front door at gabbro.ca, so the hero is a synthetic gather drawn as wiggle traces (`scripts/make_hero.py`), the palette black, red and blue, the logo the maple leaf of traces, and the tagline "Unlocking the signals in large seismic datasets." The crust column and its tagline below are the first brand, kept as the record; `meta/project.toml` `[brand]` holds what is live.*

The landing page opens with a stratigraphic column: sediments, pillow basalts, sheeted dikes, then **gabbro highlighted**, then the Moho drawn as the line beneath it, then mantle peridotite. Alongside it, the tagline from `[brand]`:

> *The boundary between what you can see and what you can only infer.*

That is a seismic imaging project describing itself, and it earns the entire geologic theme on one page without registering a single extra domain or package name.

Two caveats the agent should know before drawing it, because a geophysicist will notice:

- The *seismic* Moho (where Vp jumps from ~7 to ~8 km/s) and the *petrologic* Moho (crustal cumulates giving way to mantle residue) coincide at fast-spreading ridges and diverge at slow-spreading ones, where a Moho transition zone of interlayered dunite and gabbro can be hundreds of meters thick. Draw the line, but do not label it as though it were sharp. If anything, the ambiguity is the point of the tagline.
- The Penrose column is an idealization from ophiolites. Say so in the alt text.

**Implementation constraints, so the committee can overturn this cheaply:**

- The hero is **one file**, `docs/theme/hero.svg`, referenced once from `meta/project.toml`. It is not inlined into a template, not split across components, not generated by a script.
- Colors come from `docs/theme/palette.css`, which defines a handful of custom properties. The Material theme consumes them. Nothing else does.
- The tagline and subtitle are strings in `[brand]`, injected into the landing template at build time. No page hardcodes them.
- Alt text and the `<title>`/`<desc>` of the SVG are the accessibility surface, and they are also where the Penrose caveat lives.
- **Test:** `scripts/check_brand.py` asserts that replacing `hero.svg` with a blank rectangle and changing `tagline` to `"x"` still produces a site that builds, passes the link check, and contains the string `"x"` exactly once above the fold. If a rebrand requires touching anything else, that is a bug.

The theme is decoration on a load-bearing wall, never part of the wall. Someone will want to change it. Let them.

#### 7.6.5 Non-negotiables

- **No content on the site that is not in the repo.** No wiki. Ever. If someone wants an editable wiki, they want a `docs/` PR.
- **No m8r prose, no m8r figures, no m8r screenshots.** Link to ahay.org, do not mirror it. This is §3.1 applied to the marketing surface, where an enthusiastic contributor is most likely to forget it.
- **The tool reference is generated on every build.** If it is ever hand-edited, that is a bug in the build.
- **The site builds in CI on every PR** and is deployed on tag. A broken docs build breaks the build.
- **Cite the DOI.** Get a Zenodo DOI at 1.0 and put the citation on the landing page. Geophysicists cite software. Make it trivially easy or they will cite Madagascar instead.

---

## 8. Roadmap

Each phase has a hard exit criterion. The agent does not begin phase N+1 until phase N's criterion is demonstrably met and a human has reviewed.

### Phase 0: Legal and design foundation

**Deliverables:** `LICENSE`, `NOTICE`, `CLEANROOM.md`, `PROVENANCE.md`, `CONTRIBUTING.md` (DCO), `meta/project.toml`, `docs/specs/rsf-v1.md` (empirically derived, ABNF grammar), `docs/design/flow-engine-tradeoff.md` (with a working spike of the top two candidates on the 50-node reference flow), `docs/design/su-license-audit.md`, `docs/design/dependency-policy.md`, `docs/adr/0001-name.md`, `docs/adr/0002-package-naming.md`, `meta/project.toml` + `scripts/rename_project.py` + the §7.4 gate 9b that keeps it honest, and the registered name (PyPI, conda-forge, GitHub org, domain, TESS search). CI skeleton with §7.4 gates already live.

**Exit:** the RSF spec round-trips a corpus of ≥ 50 real files using a throwaway 300-line Python prototype. The flow-engine decision is written down with benchmark numbers. A human (ideally with counsel) has signed off on §1 and §3.

**Do not write production code in Phase 0.**

### Phase 1: Core I/O

`libgb` (read, write, headers, stdin/stdout in-stream binaries, all `data_format` variants), `gabbro.io.rsf` with mmap and zero-copy NumPy views, `gbin` / `gbattr` / `gbdisfil` / `gbcp` / `gbdd`.

**Exit:** `gbin` output agrees with `sfin` on 100% of the corpus. Hypothesis round-trip suite green. ASAN clean. Wheel builds on three platforms.

### Phase 2: Tool framework + Tier 1

`tool.toml` → codegen. Multicall `gb` binary. `--describe`. All 25 Tier 1 tools. Shell completions.

**Exit:** `gbspike | gbwindow | gbsmooth | gbattr` produces the correct answer, verified against an analytic reference. `gb describe` schema is stable and versioned. Every Tier 1 tool has a test with an independent reference.

### Phase 3: Flow engine v1

DAG, task keys, tiered hashing, SQLite cache, `LocalExecutor`, `gb plan`, `gb why`, `gb run`, `gb clean`, `.prov.json`.

**Exit:** the 50-node reference flow plans in < 100 ms, a 5,000-node synthetic flow plans in < 2 s, and both correctly rebuild exactly the nodes that should rebuild across 20 perturbation scenarios (param change, input touch, input content change, tool rebuild, env change, output deleted, output corrupted). `gb why` explains each. Zero false-negative rebuilds (silently stale output) is a **release-blocking invariant**; test it adversarially.

### Phase 4: Cluster

`SlurmSubmitExecutor`, `SrunExecutor`, `SlurmArrayExecutor`, `Resources`, `f.map()`, `gb status`, `gb cancel`, `sacct` provenance scraping, `gb resources suggest`, requeue policy, array chunking. Optional `ParslExecutor`. `--cas`.

**Exit:** a 2,000-task `f.map()` runs end-to-end on a real cluster as ≤ 3 `sbatch` submissions. Killing the driver mid-run does not lose work. Resuming skips completed tasks. The containerized-Slurm CI test passes.

### Phase 5: Tier 2 tools + FFT

PocketFFT integration, `fft1`/`fft3`, filtering, deconvolution, NMO/velocity analysis, dip estimation, plane-wave destruction, Radon.

**Exit:** ≥ 40 Tier 2 tools, each with an independent reference test. No FFTW anywhere in the link map (CI-enforced).

*Amended 2026-10-09 13:31 MDT, recording the gate's ruling of 2026-09-07: the count was amended to the imaging deferral of 2026-09-06; 27 Tier 2 tools landed, with a registry of 52 (`docs/phase-5-review.md` sect. 8).*

### Phase 6: Formats and plotting

`gabbro.io.segy` (rev 1 + rev 2), `gabbro.io.su`, `ChunkStore` on Zarr v3, `gbconvert`. `gabbro-plot` with `gbgrey`/`gbwiggle`/`gbgraph`.

**Exit:** round-trip a public SEG-Y dataset (e.g. a Teapot Dome or Stratton line) to RSF, to Zarr, and back, with byte-identical trace binaries and no header loss. Plots reproduce a published figure qualitatively.

### Phase 7: The passive suite and its GPU kernels

The QC and preprocessing chain, CPU and GPU cross-correlation, correlation post-processing, dispersion transforms and pickers, HVSR, and straight-ray ambient-noise tomography. Ported from the maintainer's `CWP_CTEAM` tree after its per-file provenance audit, which is this phase's blocking prerequisite; scope, limits, and landing map in `docs/design/passive-suite.md`. The chain's entry point, a one-pass de-interleave of an interleaved multicomponent continuous SEG-Y into time x block x component, is specified in `docs/design/segy-deinterleave.md`.

CPU programs land as core registry tools through `tool.toml` and codegen. The GPU cross-correlation and HVSR kernels land in `gabbro-passive` (ADR 0014), the first sibling repo scaffolded.

**Exit:** the ambient-noise chain (QC, correlation, stacking, dispersion, picking, tomography) runs end to end under the flow engine on a real continuous array dataset and produces a velocity map, recorded in the review packet with hashes and commands and committed nowhere. CPU and GPU cross-correlation agree to a tolerance stated in the spec. The GPU correlator meets a roofline target stated against a measured roofline for the correlator as built; it does not inherit Phase 11's number, because correlation and FD stencils sit at opposite ends of the arithmetic-intensity scale.

### Phase 8: Narrative documentation and reproducible examples

*Reference* documentation is not a phase. It ships with every tool in every prior phase, enforced by the §7.5.3 gates. Phase 8 is narrative and examples.

The five tutorials (§7.5.5), the guide, the migration guide, ≥ 10 reproducible examples running nightly, ADRs backfilled for every decision made in Phases 0 through 7, a paper draft (JOSS or a *Geophysics* software note). The passive chain flow on an open dataset, nightly, is the first of the ten reproducible examples.

**Exit:** a new user with no seismic background goes from a source checkout built with `make` to a windowed, filtered, plotted shot gather in 20 minutes, tested on three real humans who are not us. Every `[[example]]` in every `tool.toml` passes in CI. The doc coverage gate is at 100%.

*Amended 2026-09-27 13:55 MDT, the maintainer's ruling: "It is ok to require the make." The clause read "from `pip install gabbro`", which by ADR 0009 installs the python package alone, without the C tools that window and filter or the CUDA backends; `docs/phase-8-review.md` sect. 2.1.*

*Amended 2026-10-30 23:40 MDT, the maintainer's ruling: of the three testers, one ran (T1, the outside review of 2026-10-15) and two are waived; the clause is read as met and phase 8 closed that day. `docs/phase-8-review.md` sect. 2.3.*

### Phase 9: The website

`mkdocs build` of the existing `docs/`, plus: the landing page, the generated searchable tool index built from the aggregated `--describe` JSON, `mike` version switching, per-PR preview deploys, the rendered example gallery with figures, Algolia DocSearch, a Zenodo DOI.

Everything on the site already exists as a file in the repo before this phase begins. Phase 9 is presentation, not authorship. If it turns into authorship, Phase 8 was not finished.

**Exit:** the site builds from a clean checkout in under 3 minutes; a broken docs build fails CI; the tool index search finds `window` from the query "crop"; `stable` and `latest` both deploy; no page on the site is absent from `git`.

*Amended 2026-10-09 21:43 MDT, the maintainer's rulings of 2026-10-09: phase 9 opens beside phase 8, whose remaining items (the three testers and the human review) are the maintainer's alone; a gap the testers find is fixed in `docs/` and the site rebuilds it, and phase 9 does not close before phase 8 does. The site is not public yet ("not quite ready for public", pending discussions with authors and counsel): it is built and checked on every push and pull request, a pull request's site is kept as its private preview artefact, and the deploy is built but switched off behind the repository variable `SITE_DEPLOY`. Algolia DocSearch needs a public site and the Zenodo DOI is sect. 7.6.5's "at 1.0", so both wait for the site to go public; hosting (sect. 11 item 11) is still open. The C API pages are rendered by `scripts/codegen.py` from the public headers instead of Doxygen and moxygen (`docs/design/dependency-policy.md`). The phase records, design notes, ADRs, the paper, and the passive specs with open rulings are kept off the site until cleared. `docs/phase-9-review.md` is the record.*

### Phase 10: 1.0

Semantic versioning commitment, stable C ABI, PyPI + conda-forge, governance doc, a security policy, a trademark policy, an SBOM (CycloneDX) per release.

gabbro 1.0 is a passive and continuous processing framework. It does not promise a modeling or imaging capability; that is Phase 11 (ADR 0015).

**Release gate, temporary files.** `CLAUDE.md` in this repo and in `gabbro-passive` is a private working aid for agent sessions, not project documentation. Delete both before the repository is made public and before any tagged release. Anything in them that has become a real project rule moves to `CONTRIBUTING.md` or `CLEANROOM.md` first. Added 2026-09-26 01:05 MDT.

**Exit:** it ships, and no `CLAUDE.md` is present in either repo.

*Amended 2026-11-05 22:32 MST, the maintainer's ruling, with the other maintainer's agreement (ADR 0005): counsel's review is not a gate on making the repositories public or on any release. The review of sect. 1, sect. 3 and `PROVENANCE.md` that the ruling of 2026-10-13 kept standing may still be sought, beside development rather than ahead of it; sect. 11 item 8 is answered so. The repositories open on the maintainer's word, after the `CLAUDE.md` deletion and a sweep of the git history.*

*Amended 2026-11-29 23:18 MST, the maintainer's ruling of 2026-11-29: the first public release is 0.1.0, on 2026-12-01, and not 1.0.0. The deliverables of this phase are done and ship with it. 1.0.0, with the promise of `docs/versioning.md`, follows on the five conditions of that page's sect. 8 (issue #99). Where this plan says 1.0, it means that later release.*

*Amended 2026-12-03 14:31 MST, the maintainer's ruling of 2026-12-03: the first public release is 1.0.0, and not 0.1.0, once the issues that can be fixed are fixed. The five conditions of the amendment above no longer gate it; `docs/versioning.md` sect. 8 says why, and issue #99 records where each stood on the day. Where this plan says 1.0, it means the first public release again.*

*Amended 2026-12-06 23:13 MST, the maintainer's ruling of 2026-12-06, shortly after 23:00 MST ("set release number to 0.1"): the first public release is 0.1.0, and not 1.0.0, which replaces the amendment of 2026-12-03 above. The deliverables of this phase ship with it. 1.0 is the release of the Seismica paper, with the Rust core and the redesign of the tools, and the promise of `docs/versioning.md` holds from it; sect. 8 of that page records the three rulings. Where this plan says 1.0, it means that later release, as in the amendment of 2026-11-29.*

### Phase 11: Wave modeling and imaging

Deferred past 1.0 by ADR 0015. Separate repos. `gabbro-wave` (2D/3D acoustic and elastic FD modeling, absorbing boundaries), `gabbro-image` (Kirchhoff, phase-shift, Stolt, RTM, ETRI). CUDA backends. MPI domain decomposition where warranted.

Neither repo is scaffolded until this phase opens; their PyPI names stay reserved meanwhile. The `CWP_CTEAM` wave and imaging kernels are **not** importable: 62 files there declare themselves derivatives of Madagascar modules, and every one is an FD or migration kernel. They are reimplemented from the literature like everything else, per §9 rule 1.

**Exit:** RTM on the SEG/EAGE Overthrust model meets the imaging criterion recorded in `docs/design/overthrust-model-pin.md`. GPU kernel achieves ≥ 60% of roofline on an A100/H100. CPU/GPU agree to `rtol=1e-4`.

*Amended 2026-10-30 23:40 MDT, the maintainer's rulings of that day: phase 11 opens beside phase 10 rather than after 1.0, with 1.0's promise unchanged, in the order acoustic 2D, its CUDA backend, elastic 2D, 3D, topography, then RTM and ETRI (ADR 0070). How the `CWP_CTEAM` kernels inform the work is ADR 0069, proposed the same day: a reader team that writes no code produces a reviewed functional specification, a writer team that reads no tree implements from it and the literature. "Not importable" above stands for the code; the capability is specified, not ported.*

*Amended 2026-12-21 11:56 MST, the maintainer's rulings of 2026-12-21: all migration and imaging go in `gabbro-image`, post-stack time migration, Kirchhoff depth migration and LSRTM included, and the core ships none, the small Kirchhoff for QC of ADR 0031 included, which is `gabbro-image`'s Kirchhoff time migration. ADR 0031's hold is lifted in full. Time migration comes first in `gabbro-image`, ahead of RTM 2-D, since a stack in time needs no wave engine, and LSRTM comes right after RTM 2-D. The exit above is unchanged (ADR 0082).*

---

## 9. Rules for the agent

1. **Read `CLEANROOM.md` before every session.** If a task would require reading m8r source, stop and ask the human.
2. **One PR per logical change.** No 4,000-line PRs. A tool plus its `tool.toml` plus its test is one PR.
3. **Tests before implementation** for anything numerical. Write the analytic reference first.
4. **Never commit a fixture you did not generate or whose license you cannot state.**
5. **Every new dependency requires an entry in `docs/design/dependency-policy.md`** with its SPDX identifier and a one-line justification. GPL/AGPL/LGPL are auto-rejected. MPL and EPL require human approval.
6. **When the spec in §4.1 is wrong, fix the spec.** Do not fix it by consulting m8r source. Fix it by probing more files.
7. **Prefer deleting a tool to shipping a wrong one.** Coverage is not the goal.
8. **`gb why` must never lie.** A silently stale output is the one bug that destroys the project's reason to exist.
9. **Stop and ask** when: a license question is ambiguous; a design decision in §11 is blocking; a phase exit criterion cannot be met; you find yourself wanting to look at m8r source.
10. **A tool is not done until its `tool.toml` has a `description`, a `references` entry, and an `[[example]]` that runs in CI.** "I will document it later" is how you get a wiki that lies.
11. Write commit messages that a lawyer could read in discovery and be bored by.

---

## 10. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Someone ports m8r code "just this once" | Medium | Fatal | §3, §7.4 gate 6, DCO, code review by a person who knows §1 |
| SU vendoring pulls in pre-R40 or SEP-lineage code | Medium | High | §3.3 gate, `scancode` scan, default to reimplementation |
| An LGPL/GPL transitive dependency sneaks in | High | High | `pip-licenses` CI gate on the full resolved tree, link-map check |
| Hashing hundreds of GB makes the flow engine unusable | High | High | §6.4 tiering, `--trust-inputs`, benchmark in Phase 3 exit |
| False-negative rebuild (stale output, silent) | Medium | Fatal to trust | Adversarial test suite in Phase 3 exit; never optimize this away |
| Scope creep into 1000 tools | High | Medium | §5.4 tiers; Tier 3 lives in separate repos |
| Nobody adopts it because it isn't m8r | High | Medium | RSF interop from day one; migration guide; ship the flow engine standalone, it is useful without the tools |
| PocketFFT is slower than FFTW for our sizes | Low | Medium | Benchmark in Phase 5; VkFFT and MKL are drop-in alternatives |
| Bespoke DAG engine becomes a second job | Medium | High | Cap it at 3k LOC. Delegate scheduling to Parsl. Kill it and adopt Snakemake if the Phase 3 exit criterion slips twice. (Amended 2026-10-09: ADR 0008 retired the line count as a trigger on 2026-09-25, at about 4k lines; any false negative found by anyone reopens the decision instead, and the review of 2026-10-08 found two.) |
| Name is overturned after publication and the rename is expensive | Medium | Medium | §2.4: one constant, one SVG, one stylesheet, CI gate 9b. Cost of a rename is one afternoon by construction. |
| A Madagascar-adjacent name (Mauritius, m7s, a lemur) reinstates the derivative inference | Medium, it keeps coming up | High | §2.4 rejection recorded in ADR 0001; §1.5; counsel review |
| Trademark or "you copied us" complaint | Low | Medium | §1.5 naming, `PROVENANCE.md`, DCO log, counsel review (sought beside development and not a gate on a release, by the amendment of 2026-11-05 under phase 9) |
| Documentation drifts from code, as it did in m8r | Certain, if allowed | High | `tool.toml` is the only source; docs are generated; examples execute in CI; §7.5.3 gates |
| Someone paraphrases m8r selfdoc into our docs | Medium | Fatal | §7.4 gate 10, doc review, and the fact that `tool.toml` gives you nowhere to paste it |
| The website becomes a second, drifting source of truth | Medium | Medium | §7.6.4: no content off-repo, no wiki, ever |

---

## 11. Decisions the human must make before Phase 1

The agent should not guess at these.

1. **License:** Apache-2.0 (recommended, patent grant) vs BSD-3-Clause (simpler, symmetric with SU) vs MIT. If any corporate sponsor may want to build proprietary derivatives, Apache-2.0 and a CLA.
2. **Project name.** Provisionally `gabbro` / prefix `gb` (§2.4). **Not `Mauritius`/`m7s`**, for the reasons in §2.4 and §1.5; if the committee overrides that, get counsel's view on the naming optics first, not after. Before committing: check PyPI, conda-forge, the GitHub org, USPTO TESS (class 9 and class 42), and the domain. Register all five on the same day. Then write `docs/adr/0001-name.md`. The name is cheap to change until it is published and impossible afterward, so the deadline for this decision is the first public commit, not the first release.
3. **Is MPL-2.0 acceptable** (Eigen)? If no, plan on LAPACK directly.
4. **Is a CLA wanted** in addition to DCO? DCO alone forecloses future relicensing, which is arguably a feature. *Answered 2026-11-06 13:59 MST by the maintainer: no. The DCO alone (ADR 0024, addendum).*
5. **Zarr v3 or HDF5** for `ChunkStore`.
6. **Do we support Windows?** It roughly doubles the CI and packaging burden and the multicall design needs shims.
7. **Governance:** BDFL, steering committee, or foundation. Decide before there are contributors, not after. *Answered 2026-11-09 17:51 MST by the maintainer: the two maintainers decide together, an ADR records each decision, and he decides a disagreement; reviewed when three outside contributors contribute regularly (ADR 0071, `GOVERNANCE.md`).*
8. **Who is counsel,** and when do they review?
9. **Is bit-compatible RSF output with m8r a requirement** for any downstream consumer? (If yes, that constrains float formatting in ASCII headers. If no, we have more freedom.)
10. **Minimum SLURM version and site list** for Phase 4 testing.
11. **Domain name and hosting.** Register the domain in Phase 0 alongside the name decision (§11.2); build the site in Phase 9. GitHub Pages (free, no preview deploys) vs Cloudflare/Netlify Pages (free tier, per-PR previews). Recommend the latter.
12. **Docs license:** CC-BY-4.0 (recommended, requires attribution) vs CC0 (public domain, maximally reusable). CC-BY on docs plus Apache-2.0 on code is the common pairing and is what SEG-adjacent projects expect.

---

## Appendix A: things that are true and that people will get wrong

- **The RSF format is not the licensing problem.** Formats are not copyrightable, and GPLv2 §0 excludes program output. Anyone who says "you can't use RSF because m8r is GPL" is confusing the format with the implementation.
- **FFTW is the licensing problem.** m8r's own maintainers said as much. Any permissive alternative must not link it.
- **SCons is MIT.** Leaving SCons is an engineering decision, not a legal one. `rsf.proj` is GPL, which *is* a legal one.
- **SU is BSD-3 from Release 40 forward, but the tree is not uniformly clean,** and its Stanford lineage is unaudited. Treat it as a specification, not a parts bin.
- **"Clean room" in the strict two-team sense is probably unnecessary here** and is certainly impractical for a small project. What is necessary: never copy code, document what you consulted, and be able to show a judge a `PROVENANCE.md` and a DCO log. The strict form exists to defeat a claim of copying by someone with access; we defeat it by not having access.
- **Running m8r binaries to generate reference data is legal.** Shipping their output as a committed fixture is legal too. Making m8r a build dependency is a bad idea for reasons that have nothing to do with law.
- **Translating GPL code into another language is still copying.** So is "reading it once and writing it from memory the next day." So is asking a language model to paraphrase it.
