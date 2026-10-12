# Response to the outside review of 2026-10-10

Updated 2026-10-12 01:04 MDT

The review of 2026-10-10 (prepared for the maintainer as
`gabbro-review-2026-10-10/gabbro-review-report.pdf`, off-repo, with its
source, logs and figures beside it) read both repositories from fresh
clones at gabbro `8900b6a` and gabbro-passive `19a6027`, ran them on a
Mac and on Wendian's V100 nodes, and delivered 144 findings: 32 must-fix
and 112 nice-to-have, in seven areas (U usability, L the C library and
front end, T the registry, tests and ci, P the python package, G the
sibling, D documentation, C citations and licensing). This document
records what was done with each, on branch `review-2026-10-10` of both
repositories, and what remains the maintainer's to rule.

The work was done in seven worktrees, one per area, from
`origin/main` (gabbro `f9a08ba`, which the review's own section 1.1
notes moved under it; gabbro-passive `19a6027`), and merged in five
(core) and two (sibling) merge commits, each signed off. Nothing is
pushed and nothing is merged to `main` until the maintainer says so.

## 1. The result in one paragraph

Of the 144 findings, 131 are fixed and verified, 4 are fixed in part
(P18, G11, G12, L21's wording is in and its python side followed), and
9 are left open on purpose: 6 that need a ruling the review itself
said belongs to the maintainer (L5, L8, L22, C24, the GitHub-side half
of T1, and P14's console script), 1 that cannot be verified without a
real Slurm site (P19), and 2 that were left as noted in the report (D20
on GitHub's own rendering, which needs a push to look at, and G9's
performance on a large shape, which the shared allocation did not
allow). Every must-fix is closed except the two halves that are not
code: the GitHub setting of T1/G4 (which GitHub refuses to expose while
a repository is private) and the counsel question of C24, which the
review listed as nice-to-have.

## 2. The state of both trees

- **gabbro `review-2026-10-10`.** Built with `make -j14` and tested
  under `make test WERROR=1` (5236 C checks, 0 failed); `make check`
  run in a venv with `.[test,zarr,plot]` (sect. 7 records the result);
  every policy gate green locally: hardcoded name, m8r identifiers,
  provenance (362 files), uniform headers (430 files), build lists,
  version, third party, codegen `--check`, `check_docs` (67 tools, now
  requiring references where `Algorithm:` is claimed), `reuse lint`.
- **gabbro-passive `review-2026-10-10`.** Built against the core at
  `pin-2026-10-09` (`8284341`) with `WERROR=1`; `make test` (xcorr 194,
  ellipticity 57, hvsr 74, ci contract 60 checks, 0 failed), `make
  examples` (7 run, 0 failed), `make fixtures`, `make exampleflows`
  (3 run, 0 failed, reproduced bit for bit); headers and docs checks
  green. The cuda backends were built under `-Werror` on Wendian's
  login node and `make agreement` ran on g001 with two V100s: xcorr
  anchors 292 checks, 0 failed (the new two-card, two-batch cells and
  the bit-for-bit repeat included); hvsr 82 checks, 0 failed, H5 on
  the card.
- **The pin.** The sibling still pins `pin-2026-10-09`. The core's
  registry gained a fifth `gb_param` member (`choices`, T6) and the
  generator gained `--root` behaviour the sibling's docs want (G18,
  D11), so the sibling needs a new pin tag once the core's branch is on
  `main`, and a regeneration against it.

## 3. Point by point

Status is fixed, partly, or open; the commit is on the named
repository's `review-2026-10-10` branch. A row that names a decision
points at sect. 5.

### 3.1 Usability and install (U)

| id | status | commit | what landed |
|---|---|---|---|
| U1 | fixed | `150dd98`, `0b8db3f`, `fa6804a` | "python 3.10 or newer" and `pip install --upgrade pip` in README, examples/README.md and getting started |
| U2 | fixed | `f810f5f` | `gb help`, `--help`, `-h` print the usage |
| U3 | fixed | sibling `7dc9139` | the cuda build's need for a C++ compiler stated in the sibling's README and Makefile |
| U4 | fixed | `150dd98` | "replace, do not append, any existing PYTHONPATH" |
| U5 | fixed | sibling `c9030f1` | the H/V manual in headed paragraphs, Slepian tapers and Konno-Ohmachi smoothing each defined, the insider phrase gone |

### 3.2 The C library and the front end (L)

| id | status | commit | what landed |
|---|---|---|---|
| L1 | fixed | `55df77b` | an output that is the file on stdin (or any input) is refused by device and inode before truncation, at the cli and in `gb_open_write`; `gb_discard` never unlinks a file the handle did not create; 5 smoke checks and 2 unit blocks |
| L2 | fixed | `11aa2d7` | `strerror(errno)` on every I/O refusal |
| L3 | fixed | `11aa2d7` | `GB_ERR_MSG_MAX` 256 to 4096 |
| L4, L24 | fixed | `11aa2d7` | `ERANGE` refused after `strtod` and `strtof`; a header `d`/`o` past a double refused at open |
| L5 | open | | atomic writes in the C writer: one ruling for both writers, sect. 5 |
| L6 | fixed | `f810f5f` | an unterminated quote is a parse error naming the key |
| L7 | fixed | `11aa2d7` | an empty input is named as empty, with the redirect cause |
| L8 | open | | returning an error from the two getters changes a signature across every tool, sect. 5 |
| L9 | fixed | `5c674d0` | `gbcli_parse` split into four functions; the layout call stays in the parser (moving it touches every tool) |
| L10 | fixed | `f810f5f` | the usage printers take a `FILE *`; the `dup2` is gone |
| L11 to L13 | fixed | `11aa2d7` | the comment, the four unchecked `gb_fmt_double` returns, `fclose` checked and reported |
| L14 | fixed | `cfaba2a` | a non-regular output packs; empty mirror directories pruned on a refused open and on discard |
| L15 to L17 | fixed | `f810f5f` | JSON escapes every byte below 0x20; identifiers past 31 characters refused; the dead function removed |
| L18, L19 | fixed | `11aa2d7`, `f810f5f` | `gb_seek` guards its arithmetic; `reindex` falls back to the linear scan |
| L20, T18 | fixed | `f810f5f` | the watchdog is killed and waited quietly |
| L21, D22 | fixed | `11aa2d7`, `d3f8899` | the caution reads "note: '<path>' is under GB_DATAPATH, where binaries live and work does not; keep headers and scripts in a backed-up directory", in C and in python |
| L22 | open | | the header block's Apache paragraph: a project-wide decision, sect. 5 |
| L23 | fixed | `f810f5f` | the spec states the gap rule (`n2` without `n1` reads as `n1=1`) and that a header with no axis is refused |

### 3.3 The registry, the tests and ci (T)

| id | status | commit | what landed |
|---|---|---|---|
| T1, G4 | fixed (workflow half) | `ea24031`, sibling `51f637f` | pull-request jobs run on `ubuntu-latest` when the repository is public and on the self-hosted labels while it is private, by one `runs-on` expression; pushes and the nightly keep the self-hosted matrix; the gpu agreement job stays self-hosted. The GitHub setting is sect. 5 |
| T2, P5 | fixed | `2b11dd4` | the Slurm suite resolves its temporary root; `make check` is green on macOS |
| T3 | fixed | `f810f5f` | the two python-side smoke checks gate on `import numpy` and skip out loud |
| T4, T5 | fixed | `6e7c5aa` | unknown `tool.toml` keys refused against a per-table allowlist; a TOML error names the file |
| T6 | fixed | `6424d59`, `a0e8864` | 28 enum parameters in 20 tools carry `choices`; the generator validates and emits them; the cli refuses a value outside the list at parse time; `--describe` and the completion carry them |
| T7, T8 | fixed | `a2c8093`, `d3f8899` | `make CFLAGS=...` adds to the project's flags; the test and corpus recipes clear `GB_DATAPATH` |
| T9, T10 | fixed | `1605bd8`, `ea24031` | `mkdtemp` and `$RUNNER_TEMP` replace the fixed `/tmp` paths; the benchmark asserts its budgets only under `--assert-budgets` or `GB_BENCH_ASSERT=1` |
| T11 | fixed | `a2c8093`, `3cb1f32`, `e013dfa`, `d3f8899` | `tests/reviews/run_closed.py` runs the 110 closed review scripts of 2026-09-26 unchanged under `make reviews`, in `make check`; the 20 left out are listed in its header with the reason |
| T12 to T14 | fixed | `f810f5f`, `11aa2d7` | `nmo vel=-1500` says a constant velocity is `v=`; `spike` refuses `d<=0`; a non-header input is named as one |
| T15, D13, D14 | fixed | `6f8aea4` | unit words on bandpass, noise and smooth, and on 25 more float parameters found by the sweep; `scale axis=` reworded |
| T16 | fixed | `ea24031` | `permissions: contents: read` on all four workflows; actions pinned by commit hash; `ci_venv.sh` records the resolved package versions (pinning them is sect. 5) |
| T17 | fixed | `ea24031` | `cancel-in-progress` only for pull requests |
| T19 | fixed | `f810f5f` | the plural |
| T20 | fixed | `f3c5a4b` | a ci paragraph in CONTRIBUTING naming the four platforms and the local commands |

### 3.4 The python package (P)

| id | status | commit | what landed |
|---|---|---|---|
| P1 | fixed | `d20fa96` | the cache decodes a header as the reader does (utf-8, then latin-1); adversarial a34 holds it |
| P2 | fixed | `d20fa96`, `d3f8899` | one header grammar, `python/gabbro/header.py`, used by the reader, the cache, the datapath, lineage and repro; a35 holds the first-token rule; ADR 0026 amended |
| P3, D17 | fixed | `83f763f` | `sbatch: not found on PATH; is this a submit host?` in one line, exit 1 |
| P4 | fixed | `0e6f9de`, `597ffb6`, `e013dfa`, `150dd98` | an example may declare `needs = ["zarr"]` and skips out loud; the properties suite skips without hypothesis; `make check` runs to the end under `.[plot]` alone; the pages say `.[test,zarr,plot]` |
| P6 | fixed | `1f29b2f` | a flow file that fails to compile reports `path:line: msg`; `--traceback` keeps the trace |
| P7 | fixed | `f810f5f` | `gb -f flow.py plan` says options follow the verb |
| P8 to P11 | fixed | `ed48592` | refusals list the accepted formats; key names validated; more than nine axes refused on write and warned on read; the writer writes to a temporary name and renames in `close()` |
| P12, P13 | fixed | `db4366c`, `ed48592`, `83f763f` | two dead functions removed; class docstrings on `RsfFile`, `RsfWriter`, `Flow`, `Cache`, `SlurmError` |
| P14 | fixed (version) | `db4366c` | one version in `gabbro.__version__`, read dynamically by pyproject and held by `check_version`; the console script is sect. 5 |
| P15, P16 | fixed | `164ae53` | `--help` for the python-backed tools run as modules; `fmin` and the reference velocities must be positive |
| P17 | fixed | `15d3af8` | `out=` on the masked power |
| P18 | partly | `15d3af8` | the positive overlap checks synchronise on a condition and a file; the no-overlap checks keep their holds, since only a hold can show absence |
| P19 | open | `122228e` | the `#SBATCH` quoting is unverified on a real site and the code says so; one run on a submit host settles it |
| P20, D18 | fixed | `1f29b2f` | the pool line precedes the error; `--json` has help text |

### 3.5 The sibling (G)

| id | status | commit | what landed |
|---|---|---|---|
| G1, C1 | fixed | sibling `c9030f1`; core `6e7c5aa` | the three `references` lists sit above the first table and reach `gbpassive doc`, `--describe` and the manuals, the CC-BY attribution included; the core's generator refuses a `references` key inside a table, and `check_docs` requires references wherever `Algorithm:` is claimed |
| G2 | fixed | sibling `9bd495f` | `allow-direct-references`; `pip install -e .` succeeds; the package is described as a stub whose binaries come from `make` |
| G3 | fixed | sibling `9e47113` | a device with no masters in a batch is skipped; `GB_XCORR_CUDA_CAP` lets the agreement test run the two-batch, two-card cells, which it now does |
| G5, C6 | fixed | sibling `4ab6d05`; core `f3c5a4b` | the dated exception paragraphs in both CONTRIBUTING files with the counts (core 39 of 951 unsigned and 10 AI trailers; sibling 7 of 118 and 5; all the maintainer's, all before the ruling of 2026-09-26) |
| G6 | fixed | sibling `32787e3` | `hvsr_finish` returns an error on an allocation failure and both backends propagate it; a forced-failure flag proves it |
| G7, D3 | fixed | sibling `7dc9139` | a Building section with the five commands; `make` without `CORE=` says "set CORE=<core checkout>" |
| G8 | fixed | sibling `9e47113` | the rms curve is reduced in a fixed order; two runs on one card are byte-identical, and the test holds it |
| G9 | fixed | sibling `9e47113` | the window batch is the shape alone; the one device-dependent fallback is recorded in the header as `xcorr_cuda_wbatch` and compared on a rerun; sect. 5 notes the mem= consequence |
| G10 | fixed | sibling `7dc9139` | `make test` runs `core-pin` and warns when the core is off the pin |
| G11, G12 | partly | sibling `32787e3`, `b8b6cb2` | the need is computed and refused against `mem=` before any allocation, with the sentence the manuals now carry; per-receiver reading would be a strided read that breaks the pipe form, and is not done |
| G13 to G15 | fixed | sibling `32787e3`, `9e47113` | the 2D copy is gone (per-window gather); `ndev` set after the calloc; the probe returns the runtime's error text |
| G16 | fixed | sibling `9bd495f`, `b8b6cb2` | pip pins the core at the commit; the ci contract checks the sha |
| G17, D2 | fixed | sibling `91efa22`, `9bd495f`, `7dc9139` | every scaffold-era phrase replaced |
| G18, D11 | fixed (generator) | core `d3578a6` | under `--root` the index opens with the sibling's `tools/README.md` preamble and the footer names the core's `test_examples.py` at the pin; the sibling's pages gain both when its pin moves |
| G19, G20 | fixed | sibling `51f637f` | the licence gate runs and the count is right; `reuse[charset-normalizer]` |
| G21 | fixed | sibling `9e47113`, `b8b6cb2` | the reference pass checks seekability and refuses a pipe by name; the manual says so |
| G22, G23 | fixed | sibling `7dc9139`, `9e47113` | `core-pin` names a missing checkout; `static_assert` on the complex sizes |

### 3.6 Documentation (D)

| id | status | commit | what landed |
|---|---|---|---|
| D1 | fixed | `6e7c5aa` | one pass of the generator is idempotent in a git checkout, with a self-test in a fresh clone; the tutorial runner keeps `.git` in its copy, so tutorial 4 runs as a reader runs it |
| D4 | fixed | `0b8db3f` | `docs/README.md` sorts every tracked Markdown file into users, contributors and project record, counted with `git ls-files`; README links it; `make checksite` green |
| D5 | fixed | `150dd98` | the example pages name their figure in a sentence and link it; the PNGs are not committed (sect. 5 says why) |
| D6 to D10 | fixed | `c70f663`, `fa6804a`, `0b8db3f` | one install block in getting started with the rest pointing at it; a comment on `GB_DATAPATH` at the first pipeline; six engine words defined before use; the differences page points at ADR 0025 |
| D12, D15, D26 | fixed | sibling `7dc9139`, `c9030f1` | the triage pointers moved to `docs/design/wa-dnr-flow-decisions.md`; the correlator's manual in headed paragraphs; both build directories named |
| D16, D19 | fixed | `c70f663`, `fa6804a`, `0b8db3f` | "as tutorial 2 left it"; "we" throughout, with word-level edits only |
| D20 | fixed (site) | `150dd98` | the two table cells use code spans; the site renders `$...$` through arithmatex and MathJax; GitHub's rendering is checked after the push |
| D21 | fixed | `b1bc0fc`, `d3f8899` | the personal paths are gone from HISTORY |
| D23 to D25, D27 | fixed | `c70f663`, `150dd98`, `fa6804a`, `0b8db3f` | the spec names the sibling's manifest; the housekeeping paragraph is in CONTRIBUTING sect. 4a; getting started summarises the layout and links the guide; README's status is three sentences |

### 3.7 Citations and licensing (C)

| id | status | commit | what landed |
|---|---|---|---|
| C2 | fixed | sibling `8a7ee8f`, `c9030f1` | Girard and Shragge (2020), Direct migration of ambient seismic data, Geophysical Prospecting 68(1):270-292, doi:10.1111/1365-2478.12792, in all eight places, checked on Crossref |
| C3 | fixed | `ab20abf` | `CITATION.cff` (validated), a Citing section in README, a citation url in pyproject; the preferred citation waits for the paper's DOI |
| C4 | fixed | `ab20abf`, `f3c5a4b` | the dual grant on `tool.toml` prose stated in CONTRIBUTING, CLEANROOM and REUSE.toml; the three scope statements name the set REUSE.toml enforces |
| C5 | fixed | `f3c5a4b` | "once it is in force; until then the DCO alone" |
| C7 to C10 | fixed | sibling `91efa22`; core `28def30`, `ab20abf`, `df2e800` | PocketFFT in the sibling's NOTICE; "2010-2019 Max-Planck-Society" verbatim; the MIT notice in `seislib_pick.py`'s header; the H/V headers carry a `Modified:` line and one spelling |
| C11 | fixed (statement) | `f3c5a4b` | `references` is the canonical citation, `Algorithm:` is for ported or derived work, in CLEANROOM sect. 3 and CONTRIBUTING sect. 3; sect. 5 |
| C12, C15 to C20 | fixed | `6f8aea4`, `28def30`, `d3f8899` | raytomo's L-curve sources; Stockwell 1999 for SU; the Zarr v3 specification with editors and version; Claerbout 2014, Yilmaz 2001, Marsaglia and Bray 1964 with Steele, Lea and Flood 2014 (the generator and the normal method confirmed in `noise`'s code); Liu, Fomel and Liu 2010 (Geophysical Prospecting 58, not Geophysics 75 as the report had it); Cole and others 1989 with Lacoss, Kelly and Toksoz 1969; Dix 1955; every DOI checked on Crossref |
| C13, C14 | fixed | sibling `c9030f1` | full-form entries; Issa, Lumley and Pevzner 2017 completed; Shapiro and Campillo 2004 added (GRL 31, L07614, not 32 as the report had it) |
| C21 to C23 | fixed (wording) | `f3c5a4b` | the `--help` ground restated as facts, with a PROVENANCE line required; "Madagascar source code" defined and the 12-month rule extended; the SU gate's state stated; sect. 5 |
| C24 | open | | O'Connell as a copyright holder in the sibling's REUSE.toml: counsel's question, sect. 5 |
| C25 | fixed | sibling `91efa22` | an AUTHORS file equal to the core's, named by REUSE.toml, NOTICE and README |

## 4. Where we differ from the review

Three bibliographic details in the report were wrong and are corrected
in the tree: Liu, Fomel and Liu 2010 is Geophysical Prospecting 58(3),
not Geophysics 75(2); Shapiro and Campillo 2004 is GRL volume 31, not
32; and the beamsteer SEP entry the report asked to complete is the same
work as the authors' 1989 SEG abstract, which has a DOI, so the abstract
replaces it (the SEP report number can go back in beside it if the
maintainer knows it). One count in the report has moved with the tree:
the core had 941 commits at `8900b6a` and 951 at `f9a08ba`; the
exception paragraph states 951.

Two of the review's proposed fixes were taken in a different form. T1
asks for pull-request jobs on `ubuntu-latest`; while the repositories
are private that would bill minutes the project has so far not spent, so
the expression switches on `github.event.repository.private` and needs
no action on the day the repositories go public. P4 asks for `needs =
["zarr"]` and that is what landed; the examples page keeps a complete
install block (the phase 8 testers follow it verbatim) and says getting
started maintains it, rather than a bare pointer.

## 5. What remains the maintainer's

1. **L5 and P11, atomic writes.** The python writer now writes to a
   temporary name and renames in `close()`; the C writer does not, by
   the C reviewer's judgement that the flow cache, `gb_binary_bytes`,
   `gb orphans` and the redirect case all see on-disk names and the
   change deserves one ruling for both writers. Rule, and the C side
   follows or the python side reverts.
2. **L8.** `gbcli_output` returns NULL for stdout legitimately; a
   refusal returned instead of `exit(1)` needs a new signature across
   every `tools/*/main.c`.
3. **L22.** Whether to drop the eleven-line Apache paragraph from the
   source headers and keep SPDX, provenance, authorship and purpose;
   `scripts/gbheader.py` would drop `NOTICE` from `body_lines()`,
   `fields()` would keep parsing the old form through the transition,
   and `make headers` would restamp every file in one commit.
4. **T1 / G4, the GitHub side.** "Require approval for all outside
   collaborators" under Actions settings, which GitHub refuses to
   expose while a repository is private (the API answers 422); flip it
   the day each repository goes public. `ci_venv.sh` records the four
   python package versions rather than pinning them, since the runners'
   pythons differ; pinning is a call.
5. **C11, C21, C22, C23.** The wording in CLEANROOM.md (legally
   load-bearing) and the mirrored sect. 2 of CONTRIBUTING: review the
   four paragraphs; C11 could instead be the `Algorithm:` line on the
   22 tools.
6. **C24.** Attribution rather than a holder line for O'Connell in the
   sibling's REUSE.toml; a question for counsel, unchanged.
7. **P14.** A console script (`gabbro-flow` or similar) is a feature,
   not added.
8. **G9.** With the shape-only batch, a cuda run whose `mem=` leaves
   under about 1 GiB for the two pinned window buffers now refuses
   where it previously ran with a shorter batch; and `xcorr_cuda_wbatch`
   propagates through ellipticity's `copy_keys`. Confirm both.
9. **D5.** The example pages link the gallery figure rather than show
   it inline on the site; an inline marker in `scripts/site_hooks.py`
   would restore that. The PNGs are not committed because `gb clean
   --all` in the "Running one" block would delete a tracked file once a
   run gives it a sidecar, and matplotlib's PNG metadata churns across
   versions.
10. **The pin.** Tag the core once this branch is on `main`, move the
    sibling's `meta/CORE_PIN` and pyproject to it, and regenerate its
    `src/cli/tools.c` and docs against the new generator.

## 6. Open after this pass, for the next one

- `gb status` and `gb cancel` without `sacct`, `squeue` or `scancel`
  still end in a traceback; P3's guard sits at the `sbatch` site only,
  because `live_jobs` already treats a missing `sacct` as "nothing
  live" and a guard on `queue_state` broke that contract in the Slurm
  suite.
- `tests/reviews/2026-09-26/tools1/t10` and `tools2/u22` could not be
  verified on macOS (`RLIMIT_AS`, bash 3.2's `PIPESTATUS`); run them on
  a Linux leg and add them to `run_closed.py` if green.
- The two review records of 2026-09-26 name `cache.rsf_binary` as the
  parser to share; it is now `gabbro.header`. The records stay as
  written.
- A `--root` generation dates the sibling's generated headers from the
  core's files (pre-existing).
- Under `.[plot]` alone, `make check` skips two examples and two suites
  out loud and runs to the end; that is the intended behaviour, and
  the pages say which extras the full gate wants.

## 7. The gate on the integration branch

`make -k check` in a venv with `.[test,zarr,plot]` on the Mac (Apple
silicon, python 3.12.7, numpy 2.4.6), after every merge and the
cross-branch commit `d3f8899`: C tests 5236 checks, tools_smoke 800,
reference 699, fixtures 20, wrappers 29, device 79, examples 137 run,
crosscheck 343, golden 9 of 9, properties held, plot 39, segy 109, su
35, convert 68, zarr 54, reviews 107 run (3 skipped for GNU timeout),
scenarios 28 of 28, adversarial 38 of 38 with the mutant failing all
38, real_tool 30, flow_cli 208, pipeline 47, resources 60, slurm 171,
map 24, recovery 109, repro 169, bench PASS, flow examples 10 run and
reproduced, and tutorials 385 checks: every suite 0 failed. The one
failure the first run showed, a guide block that expected `cannot
open 'wrong.rsf'` without the reason L2 now appends, was corrected on
the page and the tutorials runner rerun green.
