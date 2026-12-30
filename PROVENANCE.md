# Provenance log

Updated 2026-11-15 21:48 MST
Updated 2026-11-16 20:31 MST
Updated 2026-11-16 20:55 MST
Updated 2026-11-16 21:04 MST
Updated 2026-11-16 21:06 MST
Updated 2026-11-16 21:40 MST
Updated 2026-11-28 17:22 MST
Updated 2026-12-02 21:44 MST
Updated 2026-12-03 14:56 MST
Updated 2026-12-04 21:56 MST
Updated 2026-12-05 00:32 MST
Updated 2026-12-06 21:18 MST
Updated 2026-12-13 21:40 MST
Updated 2026-12-13 21:49 MST
Updated 2026-12-14 00:20 MST
Updated 2026-12-14 15:37 MST
Updated 2026-12-16 23:41 MST
Updated 2026-12-17 12:11 MST
Updated 2026-12-20 10:38 MST
Updated 2026-12-20 11:07 MST
Updated 2026-12-27 22:08 MST

Running record of every external source consulted, per module. Updated
in the same PR as the code that consulted it. See `CLEANROOM.md`
section 2 for the list of permitted sources.

Format per entry:

```
### <module or file path>
- source:      <paper / spec / standard / repo (with license)>
- consulted:   <YYYY-MM-DD>
- by:          <contributor>
- what:        <what fact or method was extracted>
- copied?:     <no; or "yes, verbatim, under <license>, at path X">
```

---

## Phase 0

### PLAN.md
- source:    author's own design notes and legal reasoning
- consulted: 2026-07-09
- by:        aaronjgirard
- what:      full project plan; sections 1 (legal foundation) and 3
             (clean-room protocol) are the normative reference
- copied?:   no. this is original work.

### meta/project.toml, docs/adr/0001-name.md, docs/adr/0002-package-naming.md
- source:    PLAN.md sect. 2.4
- consulted: 2026-07-09
- what:      the naming decision (gabbro, gb prefix), the m7s/mauritius
             rejection reasoning, the one-brand naming policy
- copied?:   no. paraphrased from our own PLAN.md.

### docs/adr/0001-name.md registration status
- source:    USPTO Trademark Search (tmsearch.uspto.gov)
- consulted: 2026-07-09
- what:      three live registrations of "GABBRO" exist, all in
             unrelated classes (33 wine, 28 games/mountaineering,
             16 books). no live class-9 (software) or class-42
             (SaaS) mark. cleared for software use.
- copied?:   no, fact extraction (class numbers and goods listings
             are non-copyrightable facts).

### docs/adr/0003-github-org.md
- source:    GitHub public REST API, `gh api /users/gabbro`
- consulted: 2026-07-09
- what:      the `gabbro` slot is held by a dormant user account
             (id 4134672, last activity 2020, 1 public repo, no orgs).
             decided to use `gabbro-ca` as the org name while a
             support ticket for the dormant account is pending.
- copied?:   no.

### scripts/reserve_pypi_names.py
- source:    PLAN.md sect. 11.2, ADR 0002
- consulted: 2026-07-09
- what:      list of names to hold on pypi against squatting.
- copied?:   no. original work.

### scripts/rsf_probe.py, docs/specs/rsf-v1.md (first empirical pass)
- source:    a user-owned corpus of 54 real .rsf files at
             ~/dispersion_picker/, produced by installed m8r
             binaries operating on the user's own data. reading
             .rsf files is explicitly permitted (CLEANROOM.md
             sect. 2). no m8r source was read.
- consulted: 2026-07-10
- by:        aaronjgirard
- what:      observed key set, value quoting patterns, data_format
             and esize distributions, the binary `in="path.rsf@"`
             convention, and shape-vs-binary consistency across
             the entire corpus. six gaps remain (see rsf-v1.md).
- copied?:   no. spec is written in our own words from observation.
             no .rsf file content is committed to the repo.

### scripts/generate_corner_cases.sh, docs/specs/rsf-v1.md (second pass)
- source:    installed m8r binaries (sfdd, sfspray) run as a black
             box on ~/dispersion_picker/hvsr.rsf and its binary.
             the observed byte streams they produced. no m8r
             source, wiki, or docs consulted.
- consulted: 2026-07-10
- by:        aaronjgirard
- what:      confirmed the header/binary separator sequence as
             the three bytes 0x0c 0x0c 0x04, preceded by a blank
             line. observed ascii_float and xdr_float binary
             framing. characterized DATAPATH placement behavior
             and confirmed that higher axis counts (up to 5D)
             have the same grammar as lower ones. spec updated
             accordingly.
- copied?:   no. observations were made from binary output alone.
             generated .rsf files live in /tmp and are not
             committed.

### scripts/rsf_reader_prototype.py (throwaway validator)
- source:    docs/specs/rsf-v1.md (as written by us in the passes
             above). no m8r source consulted.
- consulted: 2026-07-10
- by:        aaronjgirard
- what:      throwaway 207-line python reader/writer used to
             validate the spec end-to-end by round-tripping the
             54-file corpus. all 54 files survived with byte-
             identical binaries. meets the Phase 0 I/O exit
             criterion in PLAN sect. 8.
- copied?:   no. this file is intentionally throwaway; the
             production reader (Phase 1) will be a fresh
             implementation in C (libgb) plus a numpy-friendly
             python binding.

### docs/design/seaseis-license-audit.md
- source:    author's own knowledge of the Seaseis / openSeaSeis
             history (Bjorn Olofsson, CGGVeritas / Interoceanic;
             GPLv3 mainline; permissive fork claim). no seaseis
             source or docs consulted while writing this stub.
- consulted: 2026-07-10
- by:        aaronjgirard
- what:      stub audit document establishing the vendoring
             policy for openSeaSeis, mirroring the SU audit.
             actual per-file audit deferred to Phase 5 / Phase 6.
- copied?:   no.

### CLA/ICLA.md, CLA/CCLA.md, CLA/README.md
- source:    the Apache Software Foundation Individual Contributor
             License Agreement v2.2 (https://www.apache.org/licenses/icla.pdf)
             and Corporate Contributor License Agreement v r190612
             (https://www.apache.org/licenses/cla-corporate.pdf).
- consulted: 2026-07-23
- by:        aaronjgirard
- what:      DRAFT project CLAs adapted from the Apache templates.
             The load-bearing legal paragraphs (definitions,
             copyright grant, patent grant, representations,
             warranty disclaimer, third-party works, notification)
             are preserved verbatim from the Apache text. The
             adaptations replace ASF-specific references with
             gabbro-project equivalents (party name, contact,
             submission workflow) and add a DRAFT banner. Not
             adopted (ruled 2026-11-06); kept as a record. See
             CLA/README.md.
- copied?:   yes, the license-grant sections are verbatim from the
             Apache CLA templates. Apache licenses the CLA texts
             for reuse in other projects.

### docs/adr/0005-maintainers.md
- source:    project decision by the initial maintainers.
- consulted: 2026-07-23
- by:        aaronjgirard, jshragge
- what:      names Aaron Girard and Jeffrey Shragge as the initial
             maintainers, satisfying the party-naming requirement
             in CLA/README.md and the "initial maintainers"
             reference in CONTRIBUTING.md sect. 1b.
- copied?:   no. original.

### LICENSE, LICENSE-docs
- source:    canonical texts. LICENSE is Apache License 2.0 verbatim
             from https://www.apache.org/licenses/LICENSE-2.0.txt.
             LICENSE-docs is Creative Commons Attribution 4.0
             International verbatim from
             https://creativecommons.org/licenses/by/4.0/legalcode.txt.
- consulted: 2026-07-23
- by:        aaronjgirard
- what:      the two license texts adopted for the project. Apache-2.0
             covers all source files; CC-BY-4.0 covers documentation
             (Markdown under docs/ and the root policy files). SPDX
             identifiers Apache-2.0 and CC-BY-4.0 apply respectively.
- copied?:   yes, both verbatim. Apache-2.0 permits reuse of the
             license text; CC-BY-4.0 is itself a permissive license
             whose canonical text is intended to be redistributed.

### scripts/probe_m8r_formatting.sh, docs/specs/rsf-v1.md (third pass), docs/adr/0006-rsf-output-compatibility.md
- source:    installed m8r binaries (sfspike, sfmath, sfdd, sfin) run
             as a black box in a scratch directory. the observed
             header text and binary bytes they produced. no m8r
             source, wiki, or docs consulted.
- consulted: 2026-08-17
- by:        aaronjgirard
- what:      characterized the m8r writer's numeric formatting as C
             `%g` at six significant digits over single-precision
             values; established that its header write is therefore
             lossy relative to float32; confirmed key emission order
             is deterministic but internal; confirmed a binary
             header carries no separator sequence; refined the
             ascii_float binary layout to eight tokens per line
             with a trailing space; verified the reader accepts a
             full-precision, tab-free, history-free header. this is
             the evidence base for ADR 0006.
- copied?:   no. observations were made from program output alone,
             which is not covered by the program's copyright
             (CLEANROOM.md sect. 2). generated .rsf files live in a
             scratch dir and are not committed.

### docs/adr/0007-platform-support.md
- source:    project decision by the maintainers.
- consulted: 2026-08-17
- by:        aaronjgirard
- what:      resolves PLAN.md sect. 11 item 6. names the three
             supported platforms (manylinux_2_28 x86-64,
             manylinux_2_28 aarch64, macOS arm64) and defers
             Windows indefinitely, superseding the "best-effort"
             line in PLAN.md sect. 7.2.
- copied?:   no. original.

### spikes/flow_bespoke/, docs/design/flow-engine-tradeoff.md, docs/adr/0004-flow-engine.md
- source:    PLAN.md sect. 6 and sect. 8. public documentation of
             Snakemake (rule/wildcard DSL, SLURM executor,
             timestamp-based rebuild) and Parsl (@python_app,
             HPC executors, checkpointing).  no snakemake or
             parsl source was read.
- consulted: 2026-07-10
- by:        aaronjgirard
- what:      built a 330-line throwaway DAG engine, ran a
             50-node seismic-shaped reference flow through it,
             measured plan times and rebuild-detection across
             7 perturbation scenarios. results argue for
             building the bespoke core and wrapping Parsl as
             one of several executor plugins.
- copied?:   no. spike code is original work; documentation
             comparisons cite behavior descriptions from the
             tools' own docs, not their source.

---

## Phase 1

### src/libgb/ (the C core), src/libgb/tests/
- source:    docs/specs/rsf-v1.md, written by us across three
             empirical passes, plus PLAN.md sect. 4.2 (the C API
             sketch) and docs/adr/0006-rsf-output-compatibility.md.
             no m8r source, wiki, selfdoc, or reference manual was
             consulted at any point, and none is present in this
             working tree.
- consulted: 2026-08-24
- by:        aaronjgirard
- what:      the header grammar (key=value tokens interleaved with
             ignorable prose, last assignment wins), the axis key
             convention n/d/o/label/unit for axes 1..9 with axis 1
             fastest-varying, the `esize` and `data_format` keys and
             their six values, the binary `in="path.rsf@"` and
             inline `in="stdin"` binary conventions, the three-byte
             separator, DATAPATH placement, and the ascii_float
             binary layout. ADR 0006 supplied the writer rules:
             shortest decimal that round-trips exactly, and no
             history line.
- copied?:   no. every line is original C written against our own
             spec document. the corpus used to validate it is real
             user data at ~/dispersion_picker/ and is not committed;
             the round-trip driver takes the corpus directory as a
             command-line argument and reports itself skipped when
             that directory is absent.

### Makefile, CMakeLists.txt, src/libgb/CMakeLists.txt, src/libgb/tests/CMakeLists.txt
- source:    PLAN.md sect. 7.1 (layout) and sect. 7.2 (build), plus
             the build-tooling rule added to
             docs/design/dependency-policy.md. no build files from
             any other project were consulted.
- consulted: 2026-08-25
- by:        aaronjgirard
- what:      two independent build paths over the same sources. the
             Makefile needs only a c99 compiler and make, so the core
             is buildable on a bare machine; the CMake files add
             installable and exported targets and are what
             scikit-build-core will drive for wheels later. neither
             build system commits the project to a workflow or
             reproducibility engine; that question is separate and
             still open (ADR 0004 is marked provisional).
- copied?:   no. original work.

### scripts/probe_m8r_tools.py, tools/in/, tools/attr/, tools/disfil/, tools/cp/, tools/dd/, src/cli/
- source:    the reference `sfin`, `sfattr`, and `sfdisfil` binaries
             run as a black box on files we generated or wrote by
             hand, plus PLAN.md sect. 5.2 (the two argument grammars)
             and sect. 5.3 (the multicall design). no Madagascar
             source, wiki, selfdoc, or reference manual was consulted,
             and none is present in this working tree.
- consulted: 2026-08-25
- by:        aaronjgirard
- what:      the layout of `sfin`'s report, recovered by measuring the
             starting column of every field: the axis fields sit at
             columns 4, 19, 34, and 48, an absent d or o prints as ?,
             an ascii binary reports esize=0 and omits the byte
             count, and the first line names the file or the stream.
             Also that its header numerics pass through single
             precision before %g, which is why our text report rounds
             where our json does not. From `sfattr`, that the reported
             variance divides by n-1 and that complex statistics are
             taken over amplitude. From `sfdisfil`, the index prefix
             and the 13-column value fields.
- copied?:   no. every layout fact was measured from program output,
             which is not covered by the program's copyright
             (CLEANROOM.md sect. 2). the tools are original C written
             against those measurements and against our own spec.
             `attr` and `disfil` deliberately do not reproduce the
             reference layout; only `in` does, because PLAN.md
             sect. 8 measures it against `sfin`.

### scripts/parity_in.py
- source:    PLAN.md sect. 8 (the Phase 1 exit criterion) and
             sect. 5.5 (parity tests are local-only).
- consulted: 2026-08-25
- by:        aaronjgirard
- what:      the harness that runs both tools over the corpus and
             compares them, at the level of bytes and of parsed
             fields. never runs in ci; commits no fixtures.
- copied?:   no. original work.

### scripts/check_provenance.py
- source:    CLEANROOM.md sect. 3 (the three permitted Provenance
             forms) and PLAN.md sect. 7.4 gate 2.
- consulted: 2026-08-24
- by:        aaronjgirard
- what:      the gate that enforces the header convention, now that
             there are source files to enforce it on.
- copied?:   no. original work.

---

## Phase 5

### third_party/pocketfft/
- source:    pocketfft, the c branch, by Martin Reinecke,
             Copyright (C) 2010-2019 Max-Planck-Society (the notice
             in its LICENSE.md, verbatim), 3-clause BSD.
             https://gitlab.mpcdf.mpg.de/mtr/pocketfft, branch master,
             commit 81d171a6d5562e3aaa2c73489b70f564c633ff81
             (2019-05-10); the github mirror mreineck/pocketfft
             resolves the same branch to the same commit. the cpp
             branch (header-only c++, simd, threads) was looked at
             and rejected: it would add a c++ toolchain to the
             required set.
- consulted: 2026-09-04
- by:        aaronjgirard
- what:      the four files vendored (pocketfft.c, pocketfft.h,
             LICENSE.md, README.md) and the api the header declares:
             a plan per length, forward and backward in place with a
             scale factor, complex interleaved and real
             half-complex. the half-complex packing and the sign of
             the forward exponent were established by test against
             the definition of the dft (src/libgb/tests/
             test_pocketfft.c), not taken from documentation.
- copied?:   yes, verbatim, under BSD-3-Clause, at
             third_party/pocketfft/, hashes in its MANIFEST.toml,
             attribution in NOTICE. nothing else from the upstream
             repository (its test program, its ci file) was taken.

### src/libgb/tests/test_pocketfft.c, benchmarks/fft_bench.c
- source:    the definition of the discrete fourier transform, and
             PLAN.md sect. 10 (the risk-register row on fft speed).
             no fft implementation was read while writing either.
- consulted: 2026-09-04
- by:        aaronjgirard
- what:      a naive dft as the oracle for the vendored copy at
             lengths that exercise every code path it has; a timing
             loop shaped the way fft1 will use the library.
- copied?:   no. original work.

### scripts/check_link_map.py, scripts/check_third_party.py
- source:    PLAN.md sect. 7.4 gates 4 and 5, CLEANROOM.md sect. 2
             through 4, docs/design/dependency-policy.md.
- consulted: 2026-09-04
- by:        aaronjgirard
- what:      the link-map gate (nm and ldd over every built binary,
             the fftw, gsl, and readline families) and the vendoring
             gate (manifest hashes, permitted licences, NOTICE), each
             with a self-test that proves it can fail.
- copied?:   no. original work.

### the continuous vendor file run (phase 6 addendum)
- source:    one SEG-Y line of continuous receiver-gather data
             (TGS, supplied by Aaron from his own share for
             testing) and the vendor's format note beside it, both
             used as black-box inputs in scratch directories,
             never committed and deleted after the run. The note
             was read only to check the file's own layout claims
             against its bytes.
- consulted: 2026-09-08
- by:        aaronjgirard
- what:      the equivalence run and the three findings of
             docs/phase-6-review.md sect. 7b: revision gating of
             the rev 2 fields, the carried reel block, and the
             float64 byte-order bug the vendor bytes exposed.
- copied?:   no. no data byte, no note text, and no vendor field
             semantics are committed; the fixtures that pin the
             findings are synthetic bytes.

### the phase 6 exit run (public data and its published figure)
- source:    two SEG-Y lines of USGS field activity 2010-012-FA
             (cmgds.marine.usgs.gov/data/2010_012_FA/, files
             2010_012_FA-l1f1.segy and -l10f1.segy, public domain
             US government works), used as black-box test input in
             a scratch directory, never committed; and the survey's
             published section image l1f1_stk.png (USGS Open-File
             Report 2010-1178), viewed for the qualitative plot
             comparison the phase exit asks for.
- consulted: 2026-09-07
- by:        aaronjgirard
- what:      the byte-identical segy-rsf-zarr-rsf-segy round trip
             of docs/phase-6-review.md sect. 3.1, and the figure
             comparison of sect. 3.2. reading the lines also
             exposed the 88-row table's refusal of bytes 233-240,
             which drove the 92-row reshaping recorded in the spec.
- copied?:   no. no data byte and no image is committed; the
             review packet records commands and hashes only.

### docs/design/su-license-audit.md (the phase 6 audit pass)
- source:    the CWP/SU tree at github.com/JohnWStockwellJr/SeisUnix,
             commit 4db4181f654e474507721412bd333708b62f81a1, fetched
             as the GitHub archive tarball (sha256 3b190f60a1d9...
             recorded in the audit) into a scratch directory that is
             not committed. Consulted under CLEANROOM.md sect. 2
             (SU source, subject to sect. 4).
- consulted: 2026-09-07
- by:        aaronjgirard
- what:      license and attribution text only: the root LICENSE,
             the seven LEGAL_STATEMENT files, the version
             statements, and grep scans for Stanford/SEP
             attribution and for an export-control notice. No
             algorithm code, no .c function body, and no header
             struct was read; the scan enumerates which files
             mention what, not what they do.
- copied?:   no. counts, classifications, and a file list
             (docs/design/su-sep-files.txt) only.

### docs/specs/segy-v1.md (reel header rows 28-44, conversion rules)
- source:    the SEG Y rev 1 standard (Norris and Faichney, eds.,
             2002; the Draft 6 text of 2001-08-30 was the copy
             read, its Table 2, Appendix E, and Appendix F match
             the May 2002 final for every byte cited) and the
             SEG-Y rev 2.0 standard (Hagelund, R., and Levin,
             S.A., eds., 2017, SEG-Y_r2.0: SEG-Y revision 2.0
             Data Exchange format, SEG Technical Standards
             Committee, January 2017), Table 2. Both published
             standards (CLEANROOM.md sect. 2), fetched from
             public mirrors of the SEG technical-standards page.
- consulted: 2026-09-07
- by:        aaronjgirard
- what:      the rev 1 assignments of reel bytes 3501-3506 and the
             unassigned ranges; the rev 1 data sample format code
             list and the Appendix E word formats (the IBM
             excess-64 hex-exponent single, its normalization and
             all-zero-word rules); the Appendix F EBCDIC table
             (the IBM 3270 set, matching python's cp037); the big
             endian mandate; the rev 2.0 assignments of reel bytes
             3261-3300 and 3507-3532, its format codes 6-16, and
             its 16909060 byte-order constant. Adopted as reel
             rows 28-44 and the conversion rules section.
- copied?:   no. rows and rules are written in our own words from
             the standards; field names past row 27 are gabbro's
             own coinage since the standard gives none.

### docs/specs/segy-v1.md (rev 1 trace header pass, rows 72-88)
- source:    the SEG Y rev 1 standard (Norris, M.W., and Faichney,
             A.K., eds., 2002, SEG Y rev 1 Data Exchange format:
             Society of Exploration Geophysicists, Technical
             Standards Committee, May 2002), a published standard
             (CLEANROOM.md sect. 2), sect. 7.1 Table 3. Also
             installed m8r binaries (sfsegyheader, sfsegywrite,
             sfsegyread) run as a black box on a generated spike
             file in a scratch directory, for one compatibility
             fact. No m8r source was read.
- consulted: 2026-09-06
- by:        aaronjgirard
- what:      the rev 1 byte assignments for trace header bytes
             181-232 (ensemble coordinates, in-line and cross-line,
             shotpoint number and scalar, measurement unit and
             transduction codes, device, time scalar, source type,
             direction, and measurement), adopted as rows 72-88;
             the mantissa/exponent integer encoding of the two
             six-byte fields; that bytes 233-240 stay unassigned.
             From the black-box run: sfsegyread tfile= and
             sfsegyheader both emit a 91-row table (sfin reports
             n1=91), the fact behind the spec's compatibility note.
- copied?:   no. rows are written in our own words from the
             standard; the observed m8r output is a row count only.
             generated files live in a scratch dir, not committed.

### docs/design/fft-benchmark.md
- source:    measurements on wendian node g001 (xeon gold 5118, gcc
             11.5, -O2): the vendored pocketfft, the site's fftw
             3.3.8 module used as a black box from a throwaway
             program in a scratch directory that is not committed
             (nothing in this tree links fftw, and the link-map gate
             holds that), and numpy 2.4.6's fft as a third point.
- consulted: 2026-09-04
- by:        aaronjgirard
- what:      microseconds per transform at eighteen lengths, complex
             and real, and the ratio to fftw. no fftw source or
             documentation beyond its public header was consulted.
- copied?:   no. numbers only.

## Phase 8 (2026-09-26): the sources of the tools not yet named here

The first review of 2026-09-25 (sect. 5) found this log naming 17 of
the 67 tools and neither the seislib translation nor pickdisp. The
two entries and the one-line list close that; each line is what the
tool's own tool.toml `references` cites, and a tool with none was
written, by its header, as original work or to the RSF spec.

### third_party/seislib/, python/gabbro/passive/seislib_pick.py
- source:    seislib 1.1.4 (https://github.com/fmagrini/seislib),
             MIT, Copyright (c) 2022 Fabrizio Magrini; the record is
             third_party/seislib/MANIFEST.toml
- consulted: 2026-09-16
- by:        aaronjgirard
- what:      the kernel-density two-station picker of seislib.an: its
             ellipse kernels, thresholds and restart rules, which the
             papers (Kastle et al. 2016, Magrini et al. 2022) do not
             describe; translated onto numpy, scipy and obspy dropped
- copied?:   no verbatim code; three routines translated under MIT,
             whose licence text is carried at
             third_party/seislib/LICENSE.txt and in the wheel

### tools/pickdisp/, python/gabbro/passive/pickdisp.py
- source:    Aki (1957), Kastle et al. (2016), Magrini et al. (2022),
             the full citations in tools/pickdisp/tool.toml;
             docs/specs/two-station-v1.md
- consulted: 2026-09-16
- by:        aaronjgirard
- what:      the two-station phase-velocity picking: the ridge
             follower of tier 1 is original, the tier 2 fallback is
             the seislib translation above
- copied?:   no, except the translation recorded above

### tools/offgather/, tools/detrend/ (the maintainers' programs their headers name)
- source:    the WA DNR Phase I deliverable at
             `wendian.mines.edu:/projects/cwp/WA_DNR/DELIVERABLES`
             (docs/design/wa-dnr-reproduction.md), whose `src/`
             holds `Mxcorr_offset_gather.c` and `MdetrendSpline.c`,
             two of its eleven programs: the maintainers' own,
             written at CSM in 2026 against the Madagascar API,
             unpublished, attributed in the tools' headers to
             Shragge and Girard (2026) and to Shragge (2026), and
             licensed by the package GPL-2.0-or-later as works
             derived from `librsf`. `Mxcorr_offset_gather.c` is also
             `utils/Mxcorr_offset_gather.c` (535 lines) of the
             CWP_CTEAM tree, the master-indexed to common-offset
             reorganization of `Mxcorr_multicomp_gpu` output
             (docs/design/cwp-cteam-audit.md, "Post-processing, all
             CSM 2026").
- consulted: 2026-09-16 (the package's markdown, `par.txt`, and the
             command histories in its RSF headers) and 2026-09-17
             (the two programs' headers, for their interfaces;
             docs/specs/chain-tools-v1.md, Sources)
- by:        aaronjgirard
- what:      what each program does and the parameters the
             deliverable ran it with: the spline detrend's 120 s
             knots, 60 s Gaussian prefilter and three passes; the
             offset gathers' 50 m bins to 6500 m, gaps of up to
             three bins interpolated, and a fold of at least one.
             docs/specs/chain-tools-v1.md turned these into the
             `detrend` and `offgather` specs, and the tools were
             written to the specs. The published methods are cited
             in the tools' references: de Boor (1978) for the
             spline, Girard et al. (2024) for offset gathers of
             correlations in practice.
- copied?:   no. the program bodies were not read for the specs or
             the tools (chain-tools-v1.md, Sources). The ground for
             taking the design is that it is the maintainers' own
             (ADR 0005 names both as maintainers), reaching gabbro
             as a description of what the programs do and with what
             parameters, never as their code; the maintainer's
             attestation (docs/design/maintainer-attestation.md,
             sect. 1 and 2) records the eleven WA DNR programs as
             programs of his own and rules such a program clean.
             Both tools are `original work.`

### every tool, one line each

Each line quotes the tool's own header, its `Provenance:` claim
and every `Algorithm:` line word for word, and names the
references its tool.toml cites by first author and year, so the
list states what the tree records and no more; the full
citations are in the tool.toml, which the manual prints. A tool
whose tool.toml cites no reference implements no published
method and is cited through gabbro itself. A source an
`Algorithm:` line marks as unpublished (a maintainer's program)
is no reference a user can cite, so it is recorded here and not
in the toml. `scripts/check_citations.py` holds the three to each
other (the 2026-10-15 review, N9). The tools with sections of
their own above (`in`, `attr`, `disfil`, `cp`, `dd`, `pickdisp`)
have their line here too.

- `tools/add/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/agc/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/attr/`: its header reads `Provenance: original work`; its tool.toml cites Bendat and Piersol (2010); Welford (1962).
- `tools/backproject/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient SRCTEST script backproject.py, a maintainer's program; the source grid search after Shapiro, Ritzwoller and Bensen (2006), Geophysical Research Letters 33:L18310, doi:10.1029/2006GL027010, and Ballmer, Wolfe, Okubo, Haney and Thurber (2013), Geophysical Journal International 194(1):512-523, doi:10.1093/gji/ggt112.`; its tool.toml cites Shapiro et al. (2006); Ballmer et al. (2013).
- `tools/bandpass/`: its header reads `Provenance: original work`; its tool.toml cites Butterworth (1930).
- `tools/beamsteer/`: its header reads `Provenance: original work` and `Algorithm: Cole (1995), PhD thesis, Stanford University (SEP-86); Cole, Claerbout, Nichols and Zhang (1989), "Ambient seismic field in three dimensions", SEG Expanded Abstracts 395-397, doi:10.1190/1.1889709; semblance after Neidell and Taner (1971), Geophysics 36:482-497; as used in Girard (2019), UWA PhD thesis, sect. 3.4.2, doi:10.26182/5d1ad35f77f01.`; its tool.toml cites Cole (1995); Cole et al. (1989); Lacoss et al. (1969); Neidell and Taner (1971); Girard (2019).
- `tools/cat/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/clip/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/convert/`: its header reads `Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md`; its tool.toml cites Barry et al. (1975); Norris and Faichney (2002); Hagelund and Levin (2017); Stockwell (1999); Miles et al. (2023); FDSN (2012); FDSN (2023); SEG (1994); SEG (1996); SEG (2006); SEG (2015); IERS (2016); IERS (2026); HDFGroup (2026).
- `tools/convolve/`: its header reads `Provenance: original work`; its tool.toml cites Robinson and Treitel (1980).
- `tools/correlate/`: its header reads `Provenance: original work`; its tool.toml cites Robinson and Treitel (1980).
- `tools/cp/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/cut/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/datavec/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV2 c16_agree/c16_agree.py and REV3 run5/code/run5_freeze.py, a maintainer's programs.`; its tool.toml cites no reference: the method is the maintainer's program, recorded here.
- `tools/dd/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/ddreloc/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py, a maintainer's program; the double difference after Waldhauser and Ellsworth (2000), Bulletin of the Seismological Society of America 90(6):1353-1368, doi:10.1785/0120000006; the biweight after Beaton and Tukey (1974), Technometrics 16(2):147-185, doi:10.1080/00401706.1974.10489171.`; its tool.toml cites Waldhauser and Ellsworth (2000); Beaton and Tukey (1974).
- `tools/deburst/`: its header reads `Provenance: original work` and `Algorithm: Girard (2019), UWA PhD thesis, ch. 3, doi:10.26182/5d1ad35f77f01; Girard and Shragge (2020), Geophysical Prospecting 68(1):293-312, doi:10.1111/1365-2478.12794; after Claerbout (2014), Geophysical Image Estimation by Example, LULU Press.`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Claerbout (2014).
- `tools/deco/`: its header reads `Provenance: original work`; its tool.toml cites Peacock and Treitel (1969); Robinson and Treitel (1980).
- `tools/detrend/`: its header reads `Provenance: original work` and `Algorithm: the natural cubic spline after de Boor (1978), A Practical Guide to Splines, Springer; the multi-pass residual scheme after Shragge (2026), MdetrendSpline, a maintainer's program.`; its tool.toml cites de Boor (1978).
- `tools/dip/`: its header reads `Provenance: original work`; its tool.toml cites Fomel (2002); Claerbout (1992).
- `tools/disfil/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/dispersion/`: its header reads `Provenance: original work` and `Algorithm: Park, Miller and Xia (1998), SEG Technical Program Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161; after Olafsdottir, Erlingsson and Bessason (2018), Canadian Geotechnical Journal 55:217-233, doi:10.1139/cgj-2016-0302; as used in Girard, Shragge and Olofsson (2023), Geophysics 88(1):B21-B32, doi:10.1190/geo2021-0732.1 and Girard and others (2024), Geophysical Journal International 239(1):17-36, doi:10.1093/gji/ggae249.`; its tool.toml cites Park et al. (1998); Olafsdottir et al. (2018); Girard et al. (2023); Girard et al. (2024).
- `tools/dix/`: its header reads `Provenance: original work`; its tool.toml cites Dix (1955).
- `tools/eikonal/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient NEW_CODES Meikonal_ant.c, a maintainer's program; eikonal tomography after Lin, Ritzwoller and Snieder (2009), Geophysical Journal International 177(3):1091-1110, doi:10.1111/j.1365-246X.2009.04105.x; the arrival times by frequency-time analysis after Dziewonski, Bloch and Landisman (1969), Bulletin of the Seismological Society of America 59(1):427-444, doi:10.1785/BSSA0590010427.`; its tool.toml cites Lin et al. (2009); Dziewonski et al. (1969).
- `tools/elevslice/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e script d1_common.py, a maintainer's program.`; its tool.toml cites no reference: the method is the maintainer's program, recorded here.
- `tools/envelope/`: its header reads `Provenance: original work`; its tool.toml cites Taner et al. (1979).
- `tools/eventmask/`: its header reads `Provenance: original work` and `Algorithm: Girard (2019), UWA PhD thesis, ch. 3, doi:10.26182/5d1ad35f77f01; Girard and Shragge (2020), Geophysical Prospecting 68(1):293-312, doi:10.1111/1365-2478.12794; after Claerbout (2014), Geophysical Image Estimation by Example, LULU Press.`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Claerbout (2014).
- `tools/fbpick/`: its header reads `Provenance: original work`; its tool.toml cites Maeda (1985); Sleeman and van Eck (1999).
- `tools/fft1/`: its header reads `Provenance: original work`; its tool.toml cites Cooley and Tukey (1965); Swarztrauber (1982).
- `tools/fft3/`: its header reads `Provenance: original work`; its tool.toml cites Cooley and Tukey (1965); Swarztrauber (1982).
- `tools/ftan/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient NEW_CODES Mftan_disp.c, a maintainer's program; frequency-time analysis after Dziewonski, Bloch and Landisman (1969), Bulletin of the Seismological Society of America 59(1):427-444, doi:10.1785/BSSA0590010427; the far-field phase after Lin, Moschetti and Ritzwoller (2008), Geophysical Journal International 173(1):281-298, doi:10.1111/j.1365-246X.2008.03720.x.`, and its ftan_core.h `Algorithm: after Girard (2026), Kilauea_ambient NEW_CODES ftan_core.h, a maintainer's program; frequency-time analysis after Dziewonski, Bloch and Landisman (1969), Bulletin of the Seismological Society of America 59(1):427-444, doi:10.1785/BSSA0590010427.`; its tool.toml cites Dziewonski et al. (1969); Lin et al. (2008); Bensen et al. (2007).
- `tools/filter/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/firstmotion/`: its header reads `Provenance: original work` and `Algorithm: the first motion of an explosion after Stein and Wysession (2003), An Introduction to Seismology, Earthquakes, and Earth Structure, Blackwell; the SEG sense of an upward motion after Thigpen, Dalby and Landrum (1975), Geophysics 40:694-699, doi:10.1190/1.1440562.`; its tool.toml cites Stein and Wysession (2003); Thigpen et al. (1975).
- `tools/gain/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/graph/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/grey/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/geometry/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/headermath/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/histogram/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/hypoloc/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py and the MTUQ script reloc_multistart.py, a maintainer's program; Gauss-Newton location after Geiger (1912), Bulletin of Saint Louis University 8:60-71; the biweight after Beaton and Tukey (1974), Technometrics 16(2):147-185, doi:10.1080/00401706.1974.10489171.`; its tool.toml cites Geiger (1912); Beaton and Tukey (1974).
- `tools/in/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/inmo/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/interleave/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/jointvs/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV2 c17_joint/invert_volume.py and c9_invert/invert_joint.py, a maintainer's programs; Gauss-Newton with the step halving and the Levenberg-Marquardt retry after Marquardt (1963), Journal of the Society for Industrial and Applied Mathematics 11(2):431-441, doi:10.1137/0111030; the preconditioned conjugate gradients after Hestenes and Stiefel (1952), Journal of Research of the National Bureau of Standards 49(6):409-436, doi:10.6028/jres.049.044; the posterior diagonal by the estimator of Hutchinson (1990), Communications in Statistics, Simulation and Computation 19(2):433-450, doi:10.1080/03610919008812866; the L-curve corner after Hansen (1992), SIAM Review 34(4):561-580, doi:10.1137/1034115; density after Gardner, Gardner and Gregory (1974), Geophysics 39(6):770-780, doi:10.1190/1.1440465.`; its tool.toml cites Marquardt (1963); Hestenes and Stiefel (1952); Hutchinson (1990); Hansen (1992); Gardner et al. (1974).
- `tools/mask/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/matchfilter/`: its header reads `Provenance: original work`; its tool.toml cites Wiener (1949); Yilmaz (2001).
- `tools/math/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/membrane/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e script memsim.py, a maintainer's program; membrane surface waves after Tanimoto (1990), Geophysical Journal International 102(1):89-100, doi:10.1111/j.1365-246X.1990.tb00532.x; the perfectly matched layer by coordinate stretching after Chew and Weedon (1994), Microwave and Optical Technology Letters 7(13):599-604, doi:10.1002/mop.4650071304; the ordering after George (1973), SIAM Journal on Numerical Analysis 10(2):345-363, doi:10.1137/0710032; the interpolation after Keys (1981), IEEE Transactions on Acoustics, Speech, and Signal Processing 29(6):1153-1160, doi:10.1109/TASSP.1981.1163711.`; its tool.toml cites Tanimoto (1990); Chew and Weedon (1994); George (1973); Keys (1981).
- `tools/mutter/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/nmo/`: its header reads `Provenance: original work`; its tool.toml cites Dix (1955); Yilmaz (2001); Taner and Koehler (1969).
- `tools/noise/`: its header reads `Provenance: original work` and `Algorithm: splitmix64 after Steele, Lea and Flood (2014), OOPSLA 2014, 453-472, doi:10.1145/2660193.2660195; the normal variates by the polar method of Marsaglia and Bray (1964), SIAM Review 6:260-264, doi:10.1137/1006063.`; its tool.toml cites Marsaglia and Bray (1964); Steele, Lea and Flood (2014).
- `tools/noisecorr/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e script d1_xcorr.py, a maintainer's program; the correlation of a diffuse field after Snieder (2004), Physical Review E 69:046610, doi:10.1103/PhysRevE.69.046610.`; its tool.toml cites Snieder (2004); Aki (1957).
- `tools/noisesrc/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e script memsim.py, a maintainer's program.`; its tool.toml cites no reference: the method is the maintainer's program, recorded here.
- `tools/offgather/`: its header reads `Provenance: original work` and `Algorithm: common-offset gathers from correlations as in Girard, Shragge, Danilouchkine, Udengaard and Gerritsen (2024), Geophysical Journal International 239(1):17-36, doi:10.1093/gji/ggae249; the binning, gap filling and fold floor after Shragge and Girard (2026), Mxcorr_offset_gather, the maintainers' own unpublished program (see PROVENANCE.md).`; its tool.toml cites Girard et al. (2024).
- `tools/pad/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/pairasym/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient SRCTEST script src_asym.py, a maintainer's program; the causal and acausal energy after Stehly, Campillo and Shapiro (2006), Journal of Geophysical Research 111:B10306, doi:10.1029/2005JB004237.`; its tool.toml cites Stehly et al. (2006); Bensen et al. (2007).
- `tools/pickclean/`: its header reads `Provenance: original work`; its tool.toml cites Foti et al. (2018).
- `tools/pickdisp/`: its header reads `Provenance: original work` and `Algorithm: Magrini, Lauro, Kastle and Boschi (2022), Geophysical Journal International 231(2):1011-1030, doi:10.1093/gji/ggac236; after Kastle, Soomro, Weemstra, Boschi and Meier (2016), Geophysical Journal International 207(3):1493-1512, doi:10.1093/gji/ggw341; the per-pair image after Girard (2026), unpublished design, and Aki (1957), Bull. Earthq. Res. Inst. 35:415-456; its far-field phase after Lin, Moschetti and Ritzwoller (2008), Geophysical Journal International 173(1):281-298, doi:10.1111/j.1365-246X.2008.03720.x.`; its tool.toml cites Magrini et al. (2022); Kastle et al. (2016); Aki (1957); Yao et al. (2006); Lin et al. (2008); Boschi et al. (2013); Bensen et al. (2007).
- `tools/pickheatmap/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient DELIVERABLES/src Mheatmap_dispersion.c, a maintainer's program; the zero-crossing candidates after Ekstrom, Abers and Webb (2009), Geophysical Research Letters 36(18):L18301, doi:10.1029/2009GL039131.`; its tool.toml cites Ekstrom et al. (2009).
- `tools/pickpanel/`: its header reads `Provenance: original work` and `Algorithm: Park, Miller and Xia (1998), SEG Technical Program Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161; after Olafsdottir, Erlingsson and Bessason (2018), Canadian Geotechnical Journal 55:217-233, doi:10.1139/cgj-2016-0302; as used in Girard, Shragge and Olofsson (2023), Geophysics 88(1):B21-B32, doi:10.1190/geo2021-0732.1 and Girard and others (2024), Geophysical Journal International 239(1):17-36, doi:10.1093/gji/ggae249.` and `Algorithm: method=ridge after Girard (2026), Kilauea_ambient REV1/c4_disp/c4_ridge.py, a maintainer's program; the path by dynamic programming after Viterbi (1967), IEEE Transactions on Information Theory 13(2):260-269, doi:10.1109/TIT.1967.1054010; image-analysis picking as in Yao, van der Hilst and de Hoop (2006), Geophysical Journal International 166(2):732-744, doi:10.1111/j.1365-246X.2006.03028.x, and as reviewed by Foti and others (2018), Bulletin of Earthquake Engineering 16:2367-2420, doi:10.1007/s10518-017-0206-7.`; its tool.toml cites Park et al. (1998); Olafsdottir et al. (2018); Girard et al. (2023); Girard et al. (2024); Viterbi (1967); Yao et al. (2006); Foti et al. (2018).
- `tools/pickphase/`: its header reads `Provenance: original work`; its tool.toml cites Maeda (1985); Sleeman and van Eck (1999).
- `tools/psd/`: its header reads `Provenance: original work` and `Algorithm: Girard (2019), UWA PhD thesis, ch. 3, doi:10.26182/5d1ad35f77f01; Girard and Shragge (2020), Geophysical Prospecting 68(1):293-312, doi:10.1111/1365-2478.12794; after Draganov, Campman, Thorbecke and Verdel (2013), JGR Solid Earth 118:4345-4360.`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Draganov et al. (2013); Welch (1967).
- `tools/put/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/pwd/`: its header reads `Provenance: original work` and `Algorithm: the three-point all-pass shift and the plane-wave destructor of Fomel (2002), Geophysics 67(6):1946-1960, written from the paper's equations.`; its tool.toml cites Fomel (2002); Claerbout (1992).
- `tools/pwsmooth/`: its header reads `Provenance: original work`; its tool.toml cites Fomel (2002); Liu, Fomel and Liu (2010).
- `tools/quantile/`: its header reads `Provenance: original work`; its tool.toml cites Hyndman and Fan (1996).
- `tools/rayleigh/`: its header reads `Provenance: original work` and `Algorithm: the motion-stress vector and the layer propagator after Thomson (1950), Journal of Applied Physics 21(2):89-93, doi:10.1063/1.1699629, Haskell (1953), Bulletin of the Seismological Society of America 43(1):17-34, doi:10.1785/BSSA0430010017, and Aki and Richards (2002), Quantitative Seismology, ch. 7; the propagation of the second compound (delta) matrix after Dunkin (1965), Bulletin of the Seismological Society of America 55(2):335-358, doi:10.1785/BSSA0550020335; the H/V peak of the ellipticity after Girard (2026), Kilauea_ambient REV2 c17_joint/invert_volume.py, a maintainer's program; solver=fe, the finite-element pencil after Lysmer (1970), Bulletin of the Seismological Society of America 60(1):89-104, doi:10.1785/BSSA0600010089, and Girard (2026), Kilauea_ambient REV3 r3_frame fe_rayleigh.py, a maintainer's program, its root by Brent's method after Brent (1973), Algorithms for Minimization without Derivatives, Prentice-Hall, ch. 4.`; its tool.toml cites Thomson (1950); Haskell (1953); Dunkin (1965); Aki and Richards (2002); Gardner et al. (1974); Lysmer (1970); Brent (1973).
- `tools/raytomo/`: its header reads `Provenance: original work` and `Algorithm: Magrini, Lauro, Kastle and Boschi (2022), Geophysical Journal International 231(2):1011-1030, doi:10.1093/gji/ggac236; after Boschi and Dziewonski (1999), Journal of Geophysical Research 104(B11): 25567-25594; the solver after Paige and Saunders (1982), ACM TOMS 8(1):43-71; the Laplacian regularization, the coverage rule, and the per-frequency L-curve after Shragge (2026), sraytomofd_freg and its report, a maintainer's program; the L-curve after Hansen (1992), SIAM Review 34(4):561-580, its corner after Castellanos, Gomez and Guerra (2002), Applied Numerical Mathematics 43:359-373.`; its tool.toml cites Magrini et al. (2022); Boschi and Dziewonski (1999); Paige and Saunders (1982); Hansen (1992); Castellanos et al. (2002).
- `tools/recovery/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e scripts d1_common.py and d1_metrics.py, a maintainer's program.`; its tool.toml cites no reference: the method is the maintainer's program, recorded here.
- `tools/refrhead/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV2 c15_refr/c15_headwave.py and c15_caldera.py, a maintainer's programs; the slant stack after Park, Miller and Xia (1998), SEG Technical Program Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161; the intercept-time depth of a refractor after Telford, Geldart and Sheriff (1990), Applied Geophysics, 2nd edition, sect. 4.3; the bootstrap after Efron and Tibshirani (1993), An Introduction to the Bootstrap; the band after Butterworth (1930), Experimental Wireless and the Wireless Engineer 7:536-541.`; its tool.toml cites Park et al. (1998); Telford et al. (1990); Efron and Tibshirani (1993); Butterworth (1930).
- `tools/resamp/`: its header reads `Provenance: original work`; its tool.toml cites Shannon (1949).
- `tools/reverse/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/rotate/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/scale/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/segment/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/slant/`: its header reads `Provenance: original work`; its tool.toml cites Stoffa et al. (1981).
- `tools/smooth/`: its header reads `Provenance: original work` (it read `implements RSF v1` until 2026-10-12, a mislabel: triangle smoothing is an algorithm, not the container format); its tool.toml cites Claerbout (2014).
- `tools/sort/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/spike/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/spray/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/srclocate/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient SRCTEST script src_locate.py, a maintainer's program; the source grid search after Shapiro, Ritzwoller and Bensen (2006), Geophysical Research Letters 33:L18310, doi:10.1029/2006GL027010.`; its tool.toml cites Shapiro et al. (2006); Stehly et al. (2006).
- `tools/stack/`: its header reads `Provenance: original work`; its tool.toml cites Mayne (1962).
- `tools/stalta/`: its header reads `Provenance: original work`; its tool.toml cites Allen (1978); Withers et al. (1998).
- `tools/stretch/`: its header reads `Provenance: original work`; its tool.toml cites Stolt (1978); Cohen (1993).
- `tools/taper/`: its header reads `Provenance: original work`; its tool.toml cites Harris (1978).
- `tools/threshold/`: its header reads `Provenance: original work`; its tool.toml cites Donoho (1995).
- `tools/timeshift/`: its header reads `Provenance: original work`; its tool.toml cites Bracewell (2000); Shannon (1949).
- `tools/transp/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/ttfield/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_reloc tt_lib.py and make_tt.py, a maintainer's program; fast marching after Sethian (1996), Proceedings of the National Academy of Sciences 93(4):1591-1595, doi:10.1073/pnas.93.4.1591, with the second-order stencil of Sethian (1999), Level Set Methods and Fast Marching Methods, Cambridge University Press, as scikit-fmm (BSD-3) computes it, observed as a black box.`; its tool.toml cites Sethian (1996); Sethian (1999); Rawlinson and Sambridge (2004).
- `tools/velan/`: its header reads `Provenance: original work`; its tool.toml cites Neidell and Taner (1971); Taner and Koehler (1969).
- `tools/velbody/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV3 r3_e2e script d1_models.py, a maintainer's program.`; its tool.toml cites no reference: the method is the maintainer's program, recorded here.
- `tools/vsgate/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV2 c17_joint/c17_gates.py and REV3 run5/code/run5_gates.py, a maintainer's programs; the Pearson correlation of the lateral anomaly, the median ratio and the share within a band.`; its tool.toml cites Pearson (1895).
- `tools/volgrid/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient REV2 c18_volumes/c18_volumes.py, a maintainer's program; the thin-plate spline after Duchon (1977), Constructive Theory of Functions of Several Variables, Springer, 85-100, doi:10.1007/BFb0086566, with smoothing after Wahba (1990), Spline Models for Observational Data, SIAM, doi:10.1137/1.9781611970128.`; its tool.toml cites Duchon (1977); Wahba (1990).
- `tools/wavelet/`: its header reads `Provenance: original work`; its tool.toml cites Ricker (1953); Ryan (1994).
- `tools/wiggle/`: its header reads `Provenance: original work`; its tool.toml cites no reference: it implements no published method.
- `tools/window/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference: it implements no published method.
- `tools/winselect/`: its header reads `Provenance: original work` and `Algorithm: Girard (2019), UWA PhD thesis, ch. 3, doi:10.26182/5d1ad35f77f01; Girard and Shragge (2020), Geophysical Prospecting 68(1):293-312, doi:10.1111/1365-2478.12794.`; its tool.toml cites Girard (2019); Girard and Shragge (2020).
- `tools/zerocross/`: its header reads `Provenance: original work` and `Algorithm: after Girard (2026), Kilauea_ambient DELIVERABLES/src Mbessel_disp.c, a maintainer's program; the zero crossings matched to the kernel's zeros after Ekstrom, Abers and Webb (2009), Geophysical Research Letters 36(18):L18301, doi:10.1029/2009GL039131; the kernels after Aki (1957), Bull. Earthq. Res. Inst. 35:415-456.`; its tool.toml cites Ekstrom et al. (2009); Aki (1957).

### examples/velocity_analysis/README.md (why the scan's highest sample sits off $t_0$)
- source:    Neidell and Taner (1971), Geophysics 36, 482-497, which
             tools/velan/tool.toml already cites, for the windowed
             semblance; Dunkin and Levin (1973), Geophysics 38,
             635-642, for the stretch of a pulse under moveout. Both
             cited for the effect they are known for, neither opened
             in this session.
- consulted: 2026-09-26, 15:10 MDT
- by:        aaronjgirard, through an agentic session
- what:      the explanation of the observation; every number in it is
             the session's own (velan on the flow's gathers with and
             without noise, a numpy semblance of the analytic Ricker
             hyperbolas, a flat spike pair through velan).
- copied?:   no; no Madagascar source, selfdoc, wiki or binary was
             consulted.

### docs/design/pyvista-assessment.md (the correction of 2026-10-20)
- source:    a web-research summary of PyVista, VTK and the RSF to VTK
             question (PyPI and release pages, the PyVista README,
             community threads), filed as a design document in
             cdb671f on 2026-09-08.
- consulted: 2026-09-08 (the summary); corrected 2026-10-20 11:06 MDT,
             2026-10-20 13:25 MDT and 2026-10-20 19:35 MDT
- by:        aaronjgirard, through a web-research tool; corrected
             through an agentic session
- what:      its sect. 9 said that no Madagascar program converts RSF
             to VTK, "confirmed via the source repo, the Guide to
             madagascar programs, and mailing lists", and named a file
             path inside the source tree. The outside review of
             2026-10-15 (finding M5) flagged the sentence against
             `CLEANROOM.md` sect. 1. Aaron Girard states (2026-10-20)
             that the document is only a web-research summary and
             that no Madagascar source repository was opened: the
             summary overstated its sources. The design does not need
             the claim, since an exporter written from
             `docs/specs/rsf-v1.md` and the VTK file format is
             original whether or not such a program exists, so the
             document now says, in each of the five places it made
             the claim, that we know of none and consulted none.
             Nothing in `src/`, `python/` or `tools/` derives from the
             document (no VTK writer exists in the tree); ADR 0022
             cites it only for VTK's array order. The second
             correction (2026-10-20 13:25 MDT, the response's sect. 6) removed
             what the summary took from Madagascar's documentation
             and community pages: sect. 9's account of the internals
             of Madagascar's python interface, the titles of two
             mailing-list threads and what they recommend, two
             quotations of Madagascar's description of the RSF
             format, and sect. 2's quotation of the format's
             self-description. The TL;DR and sect. 9 now name
             `docs/specs/rsf-v1.md` as the exporter's source. The
             third (2026-10-20 19:35 MDT) replaced sect. 3's unsourced default
             axis-1 label and unit (`label1=Time`, `unit1=s`) with
             `docs/specs/rsf-v1.md`, which gives no default, and the
             SEG-Y reader's labels (`docs/specs/segy-v1.md`).
- copied?:   no.

### tools/attr/ (the variance in one pass, 2026-10-20 13:31 MDT)
- source:    Welford (1962), *Technometrics* 4:419-420,
             doi:10.1080/00401706.1962.10490022, the running update of
             a mean and of the sum of squared deviations from it, from
             training knowledge of the paper; Chan, Golub and LeVeque
             (1983), *The American Statistician* 37(3):242-247, for why
             the textbook form loses precision.
- consulted: 2026-10-20
- by:        aaronjgirard, through an agentic session
- what:      the update $\bar x_k = \bar x_{k-1} + (x_k - \bar x_{k-1})/k$,
             $M_k = M_{k-1} + (x_k - \bar x_{k-1})(x_k - \bar x_k)$, and the
             variance $M_n / (n - 1)$, in place of the sum of squares
             less $n\bar{x}^2$, which reported zero for 4000 values of
             $10^7 + (0, 1, 2, 3)$ (the response to the outside review of
             2026-10-15, sect. 6). The mean, rms and norm are formed as
             before.
- copied?:   no. original work; the update is the paper's two lines
             written out.

## 2026-11-15: the Kilauea source-location tools

### tools/pairasym/, tools/srclocate/, tools/backproject/, python/gabbro/passive/corrpairs.py, pairasym.py, srclocate.py, backproject.py
- source:    the maintainer's scripts `src_asym.py`, `src_locate.py`
             and `backproject.py` of `SRCTEST/` in
             github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06), with `SRCTEST/RESULTS.md` and
             `SRCTEST/SConstruct`: python and numpy, no licence text,
             no Madagascar API, his own (audit rule 4; the
             repository's README names him); Stehly, Campillo and
             Shapiro (2006), Shapiro, Ritzwoller and Bensen (2006),
             Ballmer, Wolfe, Okubo, Haney and Thurber (2013) and
             Bensen et al. (2007), the full citations in the tools'
             tool.toml, the first two and the third checked on
             2026-11-15 against the papers' first pages and the USGS
             record; docs/specs/source-location-v1.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      the band window and the envelope; the causal and
             acausal envelope energy, the peak lag, the apparent
             velocity and the signal-to-noise ratio of each pair; the
             point source and velocity fitted by grid search to the
             one-sided pairs' peak lags, with the diffuse model beside
             it and the sign test against a point; the normalised
             envelopes stacked on the source grid; the scripts'
             constants as the defaults
- copied?:   no verbatim code. The arithmetic follows the scripts so
             that a run can be held to their numbers (the spec's
             sect. 1 and S7), with the departures its sect. 8 records:
             xcorr's lag convention pinned, the pairs in pickdisp's
             order, a lag outside the volume reading zero, and an
             unmeasurable ratio written as zero.

## 2026-11-15: the Kilauea pair picker

### tools/ftan/ (main.c, ftan_core.h)
- source:    the maintainer's programs `Mftan_disp.c` and `ftan_core.h`
             and his specification `METHODS.md`, all of `NEW_CODES/`
             in github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06): C with the Madagascar API for file input
             and output and nothing else, "AUTHOR: Aaron J. Girard
             (Colorado School of Mines), September 2026", no licence
             text, his own (audit rule 4; the Kilauea_ambient section
             of docs/design/cwp-cteam-audit.md), read in full;
             Dziewonski, Bloch and Landisman (1969), checked on
             2026-11-15 against the journal's record of the paper,
             with Lin, Moschetti and Ritzwoller (2008) and Bensen et
             al. (2007) as cited in pickdisp's tool.toml;
             docs/specs/ftan-eikonal-v1.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      the zero-lag mutes; the gaussian band made analytic; the
             window energies, the asymmetry and the side rule; the
             unit-energy weights and the receiver-side stack with its
             whole-sample shift and carrier rotation; the group time
             from the envelope peak and its parabola, the ratio, the
             phase time on the cycle nearest the reference, and the
             cycle margin; the pair loop with its wavelength gate and
             reference time; the program's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             ftan_core.h keeps the original's statements in its
             numerical routines, under gabbro's names, with the
             caller-owned buffers and per-receiver calls the threading
             needs; main.c is written new against libgb. The
             arithmetic follows the programs so that a run can be held
             to their numbers (the spec's sect. 1 and F6), with the
             departures its sect. 9 records:
             pickdisp's reference curve, zero where not measured,
             pickdisp's pair order, one master read at a time, no
             trace for zeros and for samples that are not finite, and
             gabbro's parameter names; and, on the maintainer's
             rulings of 2026-11-15 (the spec's D3, D6 and D7), every
             pair measured in both of its stations' gathers and the
             two picks combined, the ratio's noise on both sides of
             the window or after it alone (noise=), and ref= required.

## 2026-11-15: the Kilauea eikonal tool

### tools/eikonal/ (main.c), tools/ftan/ftan_core.h (the full-trace mode)
- source:    the maintainer's program `Meikonal_ant.c`, the full-trace
             routines of his `ftan_core.h` and sect. 7 and 11 of his
             `METHODS.md`, all of `NEW_CODES/` in
             github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06), his own as the ftan entry above records,
             read in full; Lin, Ritzwoller and Snieder (2009), checked
             on 2026-11-15 against the University of Colorado's
             record of the paper; docs/specs/ftan-eikonal-v1.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      every station a virtual source; the picks of each
             source's stations on the receiver-side stack, with the
             near field, the mode window and the source-aware models
             (a point, a plane wave, the cone); the continuity on the
             reduced time; the plane and line fits of the time
             surfaces; the sums per cell, the 2-psi fit by Cramer's
             rule, the sectors and the program's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             the fits keep the original's statements under gabbro's
             names; main.c is written new against libgb, with the
             sources run in sequence and the sums taken in station
             order. The departures are the spec's sect. 9, D9 to D15:
             srclocate's lag sign, the sums in station order,
             raytomo's grid, no azimuth without a fit, refusals for
             what the program ignored, and gabbro's names; and, on the
             maintainer's rulings of 2026-11-15 (the spec's D6, and D7
             with D15), the ratio's noise on both sides of the window
             or after it alone (noise=), and ref= required.

## 2026-11-15: pickdisp's horizontal kernel

### python/gabbro/passive/pickdisp.py, python/gabbro/passive/seislib_pick.py, tools/pickdisp/tool.toml
- source:    seislib's `get_zero_crossings` and `extract_dispcurve`
             (MIT) as they stand at `86a59d3` of
             github.com/fmagrini/seislib, read on 2026-11-15 (the
             repository carries no release tags, and release 1.1.4,
             the translation's base, was not read again), for the
             `horizontal_polarization` branch the translation had
             dropped, J0 - J2 for Love and radial Rayleigh waves after
             Kastle and others (2016), already cited by both files;
             the kernel section, the fold rule and the header of the
             maintainer's `Mbessel_disp.c` (Kilauea_ambient
             `DELIVERABLES/src/`, his by his statement of 2026-11-15)
             for the kernel names and the 1.5-wavelength advice;
             gabbro-passive `docs/specs/xcorr-v1.md` sect. 8 for the
             mixed components' J1 and its sign; Haney, Mikesell, van
             Wijk and Nakahara (2012), the citation checked against
             the USGS and Alaska Volcano Observatory records;
             docs/adr/0072-pickdisp-horizontal-kernel.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      `kernel=j0|dj1`, the J0 - J2 zeros for tier 2 and the
             crossings diagnostic, tier 1 unchanged, the block and
             kernel match, the near-field note and the header key;
             the kernel forms derived from plane waves averaged over
             azimuth and checked by quadrature in the tests, so none
             is taken on recollection
- copied?:   seislib's branch is translated as the rest of the file
             is (its `derived from` header covers it), with the zeros
             of J0 - J2 found by bisection to 2e-8 where seislib
             interpolates them linearly to 2e-3, a recorded
             departure. No code of `Mbessel_disp.c` is carried.

## 2026-11-15: the Kilauea heatmap picker

### tools/pickheatmap/ (main.c)
- source:    the maintainer's program `Mheatmap_dispersion.c` of
             `DELIVERABLES/src/` in
             github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06): C with the Madagascar API for file input
             and output and nothing else, no author or licence line,
             his own by his statement of 2026-11-15 (audit rule 4; the
             Kilauea_ambient section of docs/design/cwp-cteam-audit.md),
             read in full; for the layouts it reads, all of his
             `Mbessel_disp.c` but its FFT and filter routines, his by
             the same statement; for the
             delivered parameters, `DELIVERABLES/SConstruct` and
             `par.txt`; for a check by hand, his REV1 port
             `REV1/c1_picks/c1_common.py`; Ekstrom, Abers and Webb
             (2009), checked on 2026-11-15 against CiNii's record of
             the paper; docs/specs/crossing-heatmap-v1.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      the dots read branch by branch; the branch weights; the
             cosine kernels with their adaptive widths; the asymmetric
             prior; the windowed pick by maximum or by draw, with the
             program's hash and xorshift32 stream; the slope rule and
             the floor; the ridge dominance; the Q-score seed, the
             median, the gap filling, smoothing and clamping of the
             reference; the HVSR rows of ref=; the passes; the
             program's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             the routines keep the original's statements in binary32,
             in its order of operations, under gabbro's names; main.c
             is written new against libgb. The departures are the
             spec's sect. 8: zero for no pick, the mode following
             curves= or ref=, refusals and dropped dots where the
             program read on, the nearest same-branch dot found in
             frequency order (the same minimum), both pair tables,
             gabbro's names, and spacing=zeros, an option the program
             does not have, whose zeros are found by a scan and
             bisection on libm's Bessel functions as seislib_pick's
             python finds them. No code of `Mbessel_disp.c` is
             carried.

## 2026-11-15: the Kilauea ridge tracker

### tools/pickpanel/ (main.c, tool.toml: method=ridge)
- source:    the maintainer's `REV1/c4_disp/c4_ridge.py` in
             github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06): python, no licence text, no Madagascar API,
             his own (audit rule 4; the Kilauea_ambient section of
             docs/design/cwp-cteam-audit.md), read in full, with
             `report/FINDINGS.md` sect. 9.4 and the captions of Figure
             9.5 for what it ran on; Viterbi (1967), checked on
             2026-11-15 against the ISC record of the paper; Foti and
             others (2018), checked against the Politecnico di Torino
             record; Yao, van der Hilst and de Hoop (2006), as cited in
             pickdisp's tool.toml; docs/specs/panel-ridge-v1.md
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      the states of a bin (local maxima, edge, median factor,
             prominence, half-width); the seed; the Viterbi each way
             with bridged links, the step cap, the penalties and the
             bias; the ends on the median threshold; the bridged bins
             in ln c; the half-width output; the second ridge outside
             the first; the program's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             the routines follow the original's statements in C under
             gabbro's names, in double. The departures are the spec's
             sect. 7: a method of pickpanel, a velocity axis, the
             other method's parameters refused, f0= naming the seed's
             bin, and the gap flag and half-width as outputs.

## 2026-11-15: the Kilauea dots producer

### tools/zerocross/ (main.c)
- source:    the maintainer's program `Mbessel_disp.c` of
             `DELIVERABLES/src/` in
             github.com/aaronjgirard/Kilauea_ambient at `f868090`
             (2026-10-06): C with the Madagascar API for file input
             and output and nothing else, "Author: generated for
             Madagascar project", "kernel= / fold= generalisation:
             Aaron J. Girard, September 2026", "License: GNU GPL v2
             (Madagascar standard)", his by his statement of
             2026-11-15 (audit rule 4; the Kilauea_ambient section of
             docs/design/cwp-cteam-audit.md), and licensed again by
             him, as its author, under Apache-2.0 on 2026-11-17 ("Yes,
             relicense.", the same section of the audit), so the GPL
             line of that header does not bind this port (noted
             2026-12-03 14:56 MST, issue #185); read in full; for the
             delivered parameters, `DELIVERABLES/SConstruct` and
             `par.txt`; for a check by hand, his libgb build of the same
             program, `DELIVERABLES/src/bessel_disp.c` on his
             `gblib/gbpar.h`; Ekstrom, Abers and Webb (2009) and Aki
             (1957), as cited in pickheatmap's and pickdisp's tool.toml;
             docs/specs/crossing-heatmap-v1.md sect. 9
- consulted: 2026-11-15
- by:        aaronjgirard, through an agentic session
- what:      the fold, the zero-lag mute and the halved sample; the
             binary32 transform with its twiddle recurrence; the
             crossings of the real or imaginary part and their
             interpolation; the narrowband filter, the envelope by the
             analytic signal and the ratio with its windows; the
             kernel zeros by scan and bisection; the dots per branch;
             the diagonal-offset curves with their rules and mask; the
             group velocity of the envelope peak; the program's
             defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             the routines keep the original's statements in binary32
             and double as it has them, under gabbro's names; main.c is
             written new against libgb, one master read at a time. The
             program's GPL v2 line is the maintainer's to lift: this
             change does not merge until he states that he licenses
             the program again under Apache-2.0 (ADR 0067). The
             departures are the spec's D12 to D17: the masters read one
             at a time, the kernel from a named block, refusals and
             dropped co-located pairs, no `automode=`, gabbro's names
             and units, and the mask as float.
## 2026-11-16: the Kilauea synthetic noise tests

### tools/membrane/, tools/noisesrc/, tools/noisecorr/, tools/velbody/, tools/elevslice/, tools/recovery/, python/gabbro/passive/simgrid.py, membrane.py, noisesrc.py, noisecorr.py, velbody.py, elevslice.py, recovery.py
- source:    the maintainer's scripts `memsim.py`, `d1_xcorr.py`,
             `d1_models.py`, `d1_common.py`, `d1_metrics.py`,
             `d1_analytic_sim.py` and `d1_ideal_cube.py` of
             `REV3/r3_e2e/code/` in github.com/aaronjgirard/Kilauea_ambient
             at `054f2ff` (2026-11-02), with `REV3/r3_e2e/LOG.md` and
             `par/d1_par.json`: python with numpy and scipy, no
             licence text, no Madagascar API, his own (audit rule 4;
             the Kilauea_ambient section of
             docs/design/cwp-cteam-audit.md); Tanimoto (1990), Chew
             and Weedon (1994), George (1973), Keys (1981), Snieder
             (2004) and Aki (1957), the full citations in the tools'
             tool.toml, the first five checked on 2026-11-16 against
             Crossref's records of their DOIs (title, journal,
             volume, pages, year, authors), Aki (1957) as pickdisp's
             tool.toml already cites it;
             docs/specs/noise-synthetics-v1.md
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the membrane operator with its averaged dispersion
             correction, the stretched-coordinate absorbing layer, the
             grid, the harmonic fill of unmodelled cells, the nested
             dissection order, the cubic-convolution source and
             receiver, the station-to-target reciprocity; the annulus
             draw per seed; the cross-spectrum with the finite
             stack's cross terms, the coherency, the taper and the
             lag sum, and their lag convention; the true models as
             region edits of a base model; a column's value at an
             elevation; the anomaly of a zone against a ring and the
             ratios of Rule N and Rule B; the scripts' general
             constants as defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code:
             the numerical routines of membrane.py and noisecorr.py
             keep the scripts' statements under gabbro's names, in
             metres where the scripts worked in kilometres, so that a
             run is held to the scripts' numbers (the spec's sect. 8,
             within float32 on every tool); the command lines, the
             tables and the edits are written new. The departures are
             the spec's sect. 10: metres, the grid's default centre,
             the Kilauea constants out of the defaults, no finite
             stack unless asked, a ratio left out written as zero
             with its flag, and the elevation reading its own tool.
## 2026-11-16: the Rayleigh kernel of the Kilauea joint inversion

### tools/rayleigh/, python/gabbro/passive/surfwave.py, python/gabbro/passive/rayleigh.py, python/gabbro/passive/ferayleigh.py
- source:    Thomson (1950), Haskell (1953), Dunkin (1965) and Aki and
             Richards (2002, ch. 7), the full citations in the tool's
             tool.toml: the motion-stress vector of a P-SV wave in a
             layer, its first-order system, the layer propagator, and
             the second compound matrix of the propagator; Gardner,
             Gardner and Gregory (1974) for the density; the H/V peak
             rule (the ellipticity maximum, a parabola in log
             frequency, searched within the measured peak over and
             times fe_win) from the maintainer's program
             `REV2/c17_joint/invert_volume.py` (`ellip_peak`) in
             github.com/aaronjgirard/Kilauea_ambient at `054f2ff`,
             python and numpy with disba as its forward, no licence
             text, his own (audit rule 4), read in full;
             docs/specs/joint-vs-v1.md
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the real form of the system (the vertical displacement and
             the normal stress carried a quarter cycle out of phase),
             the Cayley-Hamilton form of the propagator from the
             hyperbolic functions of the two vertical wavenumbers, the
             decaying solutions of the half space, the propagation of
             their plane as six minors with a positive rescaling, the
             free-surface minor as the secular function, the surface
             displacement of its null vector as the ellipticity; the
             program's H/V peak rule and its constants
- copied?:   no. The kernel is written from the papers. disba
             (BSD-3-Clause, Luu), which the program calls and whose
             own routines are a port of Herrmann's Computer Programs in
             Seismology, was run as a black box on columns the session
             made, to compare outputs (tests K6 and P1 of the spec);
             no disba source was opened, and disba is not imported by
             anything under python/ (ADR 0001 of gabbro-inversion,
             decision 3).
- source:    for solver=fe (`ferayleigh.py`, added 2026-11-30): the
             maintainer's program `REV3/r3_frame/code/fe_rayleigh.py`
             (r3_frame_fe_rayleigh 1.0, the independent code of the
             program's F1 kernel check) in
             github.com/aaronjgirard/Kilauea_ambient, python with numpy
             and SciPy's sparse eigensolver and root finder, no licence
             text, his own (audit rule 4), read in full; the pencil of
             the Rayleigh mode in finite elements after Lysmer (1970);
             Brent's method after Brent (1973, ch. 4)
- consulted: 2026-11-30; Brent (1973) 2026-12-04
- by:        aaronjgirard, through an agentic session
- what:      the quadratic elements, the pencil, the bracket and Brent
             root of the fundamental, the variational group velocity
             and kernels, ported with its constants unchanged. On
             2026-12-04, by the ruling of 2026-12-03 that the tool
             imports no SciPy (ADR 0074; pull request #120), the sparse
             shift-invert eigensolver gave way to the pencil reduced
             through the Cholesky factor of the mass matrix and solved
             by numpy's dense eigvalsh and eigh, and the root finder to
             Brent's method written out from Brent (1973)
- copied?:   no. The program's routines are ported, as above; Brent's
             method is written from his book. SciPy's root finder
             (BSD-3-Clause) was run as a black box in the session's
             scratch on test functions, to compare roots and counts of
             evaluations; no SciPy source was opened, and nothing of
             the tool imports SciPy (test K9 of the spec).

## 2026-11-16: the Kilauea joint shear-velocity inversion

### tools/jointvs/, python/gabbro/passive/jointvs.py, tests/tools/parity_joint_vs.py
- source:    the maintainer's programs `REV2/c17_joint/invert_volume.py`
             (md5 06426198d4f066df7d195746c2ab0f87, the file every
             run5 job checked) and the `lcurve_corner` of
             `REV2/c9_invert/invert_joint.py` it calls, with `REV2/c17_joint/run3/c17_run3_par.json`,
             `REV3/run5/LOG.md` and `REV3/LOG.md` (the frozen vector of
             2026-10-12 00:13 MDT), all in
             github.com/aaronjgirard/Kilauea_ambient at `054f2ff`:
             python, numpy and scipy, no licence text, his own (audit
             rule 4), read in full; the case study
             gabbro-inversion/docs/case-studies/kilauea-2023-joint-inversion.md;
             Marquardt (1963), Hestenes and Stiefel (1952), Hutchinson
             (1990), Hansen (1992) and Gardner et al. (1974), the full
             citations in the tool's tool.toml; the stopping rule of
             SciPy's `scipy.sparse.linalg.cg` (BSD-3-Clause), as its
             documentation states it; docs/specs/joint-vs-v1.md
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the layers hung from each cell's surface, the data types
             and their forwards, the array rows as the cells' mean and
             a dense low-rank term, the objective with its lateral
             Laplacian, vertical second difference and Vp/Vs pull,
             Gauss-Newton with the projected, capped and halved step
             and the damped retries, the masks of failed forwards, the
             stopping rules, the ladder of the two weights with its
             scan order, warm start, discrepancy pick, refusals and
             companion, the block-Jacobi and Hutchinson posteriors
             (the generator and its draws), the sensitivity, the H/V
             gate; the program's defaults and run3's parameter file as
             the tool's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code: the
             numerics follow the program statement for statement so that
             a run can be held to its numbers (the spec's P2: 3.3e-12
             with the program's forward inside), with the sparse
             matrices of SciPy replaced by the cell blocks and index
             arrays of numpy, and the departures the spec's sect. 4
             records: the kernel of surfwave.py for disba, conjugate
             gradients only, the start column an input, no dense exact
             posterior, rsf outputs, a table with a depth column. The
             parity script runs the program and disba where they are
             installed, outside make check.

## 2026-11-16: the Kilauea refraction measurement

### tools/vsgate/, python/gabbro/passive/vsgate.py
- source:    the maintainer's programs `REV2/c17_joint/c17_gates.py` and
             `REV3/run5/code/run5_gates.py` (md5 676ccb52239ce20f70a3b0a4b422aa79,
             the copy that made the gates of the record), in
             github.com/aaronjgirard/Kilauea_ambient at `84dba76`: python and
             numpy, no licence text, his own (audit rule 4), read in full;
             Pearson (1895)
- consulted: 2026-11-29
- by:        aaronjgirard, through an agentic session
- what:      the comparison of two volumes cell by cell at fixed
             elevations on the cells both hold: the layer read at an
             elevation (the deepest top at or above it, the top layer
             above the surface), the lateral anomaly ln(v / median), its
             correlation, the median ratio, the share within a band, and
             the correlation over the cells at or above the sensitivity
             floor when more than ten
- copied?:   ported, as rule 4 allows for the maintainer's own code: the
             statistics follow the program statement for statement, on
             jointvs's cubes (layer, x, y) and its layer-top cube in place
             of the program's cell npz files

### tools/volgrid/, python/gabbro/passive/volgrid.py
- source:    the maintainer's program `REV2/c18_volumes/c18_volumes.py`
             (md5 20164d2e95caa6900339f4ae79e4881b, the copy that made the volumes of the model
             of record, `REV3/run5g/vol_g`), in github.com/aaronjgirard/Kilauea_ambient
             at `84dba76`: python, numpy and scipy, no licence text, his own
             (audit rule 4), read in full; Duchon (1977) and Wahba (1990);
             SciPy's `RBFInterpolator` (thin-plate kernel, smoothing on the
             diagonal, the degree-1 polynomial on coordinates shifted and
             scaled to [-1, 1], the whole system solved by LAPACK gesv),
             `ndimage.gaussian_filter` (truncate 4, modes nearest and
             reflect) and `map_coordinates` (order 1, mode nearest),
             BSD-3-Clause, their documentation and the call structure of
             `_rbfinterp_np._build_and_solve_system` read 2026-11-29; no SciPy
             code copied, and SciPy is not imported by the tool
- consulted: 2026-11-29
- by:        aaronjgirard, through an agentic session
- what:      the gridding of a field of the cells layer by layer (the
             spline of the log, the gaussian, the distance mask), the
             DEM smoothed and corrected to the cells' surfaces as the
             ground of the grid's columns, the median layer depths, the
             hanging of the columns on samples of elevation, the fill
             classes; the program's defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code; the
             SciPy routines the program called are rewritten in numpy to
             their documented definitions (the parity: the volumes of the
             record within one float32 rounding, sect. 6 of the spec)

### tools/refrhead/, python/gabbro/passive/refrhead.py
- source:    the maintainer's programs `REV2/c15_refr/c15_headwave.py`
             (`analyse`, `slant_beam`, `lmo_stack`, `lmo_max`,
             `refractor_depth`, `v_avg`, `within10` and the fixed-c
             gates of `main`), `REV2/c15_refr/c15_caldera.py`
             (`fk_window`, `one_side`) and the `cos_taper` it imports
             from `REV1/c3_vsg/vsg_fourways.py`, with
             `REV2/c15_refr/SUMMARY.md` (the graded gates adopted
             2026-10-07 10:45 MDT), all in
             github.com/aaronjgirard/Kilauea_ambient at `054f2ff`:
             python, numpy and scipy, no licence text, his own (audit
             rule 4), read in full; Park, Miller and Xia (1998),
             Telford, Geldart and Sheriff (1990, sect. 4.3), Efron and
             Tibshirani (1993) and Butterworth (1930), the full
             citations in the tool's tool.toml; the digital
             Butterworth band as the bilinear map of the analog
             prototype, from Butterworth's paper and the standard
             low-pass to band-pass transform; docs/specs/joint-vs-v1.md
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the f-k window on apparent velocity with its tapers, the
             lag side, the envelope scaled per bin, the linear-moveout
             stack and its grids, the slant stack and its half width,
             the intercept at U = c, the bootstrap draws in the
             program's order, the iterated intercept-time depth, the
             shift and split gates in their graded form; the program's
             constants as the defaults
- copied?:   ported, as rule 4 allows for the maintainer's own code: the
             fit follows the program statement for statement (the
             spec's P4: c, its half width and both intercepts
             identical on synthetic gathers), with SciPy's
             `sosfiltfilt` and `hilbert` replaced by the band's squared
             magnitude in frequency and the analytic signal by the
             trace's own transform, and the gathers, the direct
             Rayleigh line, the master-distance line and the figures
             left in the program (the spec's sect. 5).
## The Kilauea moment-tensor bridges (2026-11-16)

### python/gabbro/bridge/specfem3d.py, python/gabbro/bridge/mtuq.py, python/gabbro/bridge/__init__.py, docs/specs/specfem3d-bridge-v1.md, docs/adr/0075-specfem3d-and-mtuq-bridges.md
- source:    the maintainer's Kilauea moment-tensor scripts, his own
             code (python and numpy, no licence text, unpublished):
             `mt_sf3d_build.py`, `make_runs_sf3d.py`,
             `mt_sf3d_collect.py`, `mt_sf3d_client.py` and
             `summarize_sf3d.py` of `Kilauea/MTUQ/code/` (Dropbox), the
             same files' copies in Wendian
             `rev3/mtuq_agu26/code/` with the par `mt_sf3d_pml.json`
             and the batch scripts `mt_mesh.sbatch` and
             `mt_solve.sbatch`; his r3_mt drivers `m1_run.py`,
             `m1_refine.py` and `m1_batch.py` (gpu2
             `~/rev3/r3_mt/mac/`, read over ssh; they import MTUQ,
             BSD-2-Clause, whose code was not opened); the run par
             `runs/vp135/par/run_sf3dD_992_ep0np1_b.json`; the method
             in `Kilauea/MTUQ/REPORT.md` (the model C paragraph) and
             `WORKFLOW.md`; the model D deck of Wendian
             `rev3/mtuq_agu26/sf3d_pml/` as data: the key lines of
             its `Par_file` and `Mesh_Par_file` (key names and values
             only, by `grep -v '^#'`; no comment of SPECFEM's
             templates was read or copied), its `interfaces.dat`,
             `STATIONS`, `CMTSOLUTION`, `FORCESOLUTION` and tomography
             header, and the solver's ASCII seismograms and closing
             line, program output (CLEANROOM.md sect. 2); Ahmed
             Ahmed's `CWP_CTEAM/m8r_specfem2d/README.md` at `3678185`,
             read for the bridge's behaviour only (resolve the
             binaries and the launcher first, write the deck before
             spending CPU, check resolution and stability, state the
             output's conventions, import an existing run), none of
             its code opened; Komatitsch and Tromp (1999), Geophysical
             Journal International 139(3):806-822,
             doi:10.1046/j.1365-246x.1999.00967.x, for the GLL points
             and spacing, from training knowledge of the paper; Tape
             and Tape (2012), Geophysical Journal International
             190(1):476-498, doi:10.1111/j.1365-246X.2012.05491.x, for
             the lune coordinates.
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session (the
             maintainer's instruction of 2026-11-16)
- what:      the deck (the tomography file's layout, the frame, the
             floors and units, the flat and topographic interfaces,
             the key-by-key patching of the user's templates and its
             refusal of a missing key, the unit sources and their
             files, the layout of runs sharing one database), the run
             order of the three programs and the solver's success
             test, the import (the X, Y, Z channels, the rotation to Z,
             R, T at the azimuth from the station toward the source,
             the division by the unit moment and force), the SAC
             layout and index of `Client3D`, and the driver's stages,
             thread caps and outputs. New here: the RSF cube and its
             keys, the union time axis with each source's record
             (found by the parity run: the force runs start 0.05 s
             after the moment runs), the checks of
             `docs/specs/specfem3d-bridge-v1.md` sect. 4 and their
             limits, the installation's resolution, the driver
             contract, the posterior histogram.
- copied?:   no. The maintainer's logic is re-expressed in the
             bridge's own structure; no SPECFEM, MTUQ, ObsPy or
             SPECFEM2D-bridge code was read. The headers read
             `Provenance: original work.` and, for `specfem3d.py`,
             `Algorithm:  after Girard (2026), Kilauea MTUQ scripts mt_sf3d_build.py and mt_sf3d_collect.py, a maintainer's program; the resolution and Courant estimates after Komatitsch and Tromp (1999), Geophysical Journal International 139(3):806-822, doi:10.1046/j.1365-246x.1999.00967.x.`,
             for `mtuq.py`,
             `Algorithm:  after Girard (2026), Kilauea MTUQ scripts mt_sf3d_client.py and the r3_mt drivers m1_run.py, m1_refine.py and m1_batch.py, a maintainer's program; the lune coordinates after Tape and Tape (2012), Geophysical Journal International 190(1):476-498, doi:10.1111/j.1365-246X.2012.05491.x.`

### python/gabbro/bridge/geodesy.py
- source:    Vincenty (1975), Survey Review 23(176):88-93,
             doi:10.1179/sre.1975.23.176.88, the inverse problem on the
             ellipsoid, and its worked example (Flinders Peak to
             Buninyong) for the test; Karney (2011), Journal of
             Geodesy 85(8):475-485, doi:10.1007/s00190-011-0445-3,
             Kruger's series for the transverse Mercator projection;
             both from training knowledge of the papers. PROJ 9
             (pyproj 3.7.1, MIT) and ObsPy 1.4.2 (LGPL-3.0) run as
             black boxes on the Mac to check the results: UTM within
             $10^{-8}$ m of PROJ at four points of zone 5, distance
             and azimuths within $4 \times 10^{-6}$ m and
             $2 \times 10^{-9}$ deg of ObsPy's; one PROJ value is a
             test fixture.
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the iteration and series as the papers state them.
- copied?:   no; the header reads `Provenance: original work.` and
             `Algorithm:  Vincenty (1975), Survey Review 23(176):88-93, the inverse problem on the ellipsoid; Karney (2011), Journal of Geodesy 85(8):475-485, Kruger's series for the transverse Mercator projection to fourth order in n.`

### python/gabbro/io/sac.py, docs/specs/sac-v1.md
- source:    the published SAC binary file format (the data file
             format chapter of the SAC user manual, IRIS), from the
             session's knowledge of it; two Green's function files
             `mt_sf3d_collect.py` wrote (model D, gpu2), read as data;
             ObsPy 1.4.2 run as a black box on them and on a file this
             module wrote.
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      the header's word layout, the unset values, the
             evenly-sampled time series form; checked by reading the
             same samples, `b`, `delta` and component as ObsPy both
             ways.
- copied?:   no; the header reads
             `Provenance: implements the SAC binary file format, see docs/specs/sac-v1.md`.

### tests/bridge/
- source:    the suite's own closed forms; `data/templates/` written
             for the suite from the key names the bridge sets (no
             installation's template text); `data/tiny_run/` written
             by `data/make_tiny_run.py`; `parity.py` compares the
             import with the files `mt_sf3d_collect.py` made of the
             same runs, read as data.
- consulted: 2026-11-16
- by:        aaronjgirard, through an agentic session
- what:      nothing external beyond the entries above.
- copied?:   no.

## The SPECFEM2D bridge (2026-11-16)

### python/gabbro/bridge/specfem2d.py, tests/bridge/test_specfem2d.py, tests/bridge/example_specfem2d.py, third_party/m8r_specfem2d/, docs/specs/specfem2d-bridge-v1.md
- source:    Ahmed M. Ahmed's `m8r_specfem2d` (CWP_CTEAM `826b28a`,
             Apache-2.0, Copyright 2026 Ahmed Ahmed: the licence at
             `173af88`, pull request 6, commit `9774ab6`, and the
             NOTICE at `826b28a`, pull request 7), its author's own
             code, verdict A in `docs/design/cwp-cteam-audit.md`:
             `m8r/sem_deck.py`, `sem_io.py`, `rsf_model.py`,
             `mfd_inputs.py`, `Mspecfem2d.py`, `Msem2rsf.py`, `rsf_io.py`
             (for its interface only), `selftest.py`,
             `example/make_example.py`, `README.md`, and one grep of
             `example/SConstruct` for the example's parameters; the
             record is `third_party/m8r_specfem2d/MANIFEST.toml`. Not
             opened: `oracle/fs_flat/Par_file` and `SOURCE`
             (SPECFEM2D's text, verdict C). SPECFEM2D 8.1.0
             (`github.com/SPECFEM/specfem2d`, `abf3196`, GPL-3.0),
             cloned and built serially with gfortran in a folder
             outside this repository and run as a black box: the key
             names and values of its stock `DATA/Par_file` and
             `DATA/SOURCE` (by a grep of the key lines, to check that
             every key the bridge sets is there, and that `nrec` is
             held once per receiver set), those two files passed as
             the templates at run time, and the solver's binary
             seismograms and logs, program output (CLEANROOM.md
             sect. 2). Komatitsch and Tromp (1999), Thomsen (1986) and
             Bond (1943), as `docs/specs/specfem2d-bridge-v1.md` cites
             them, from training knowledge of the papers.
- consulted: 2026-11-16
- by:        Ahmed M. Ahmed, through an agentic session at his
             instruction
- what:      the deck builder (the box, the pad and its anisotropy
             taper, the C-PML slab, the mesher's curves, the material
             and region rows, the tomography file and its fill, the
             Courant step and the output sampling, `USER_T0`), the
             resolution and cost guard and its limits, the model,
             point and wavelet readers (the axis rule, the units, the
             plausibility check), the stiffness helpers, the output
             reader (the binary and ASCII seismograms, the solver's
             `t0`, `vz` flipped) and the gather layouts, and the
             selftest's checks; ported onto `gabbro.io.rsf` and the
             SPECFEM3D bridge's template patching. Changed: the
             user's templates replace the `oracle/` decks, so the keys
             the decks fixed are set (`NPROC`, `MODEL`, `NSOURCES`,
             `P_SV`, `SIMULATION_TYPE`, `initialfield`,
             `read_external_mesh`), `nrec` is not, the three
             electromagnetic keys are not added, and `run.sh` gives
             way to `run_deck`; `SPECFEM2D_BIN` names the
             installation.
- copied?:   yes, under Apache-2.0: the package's logic and its
             messages, re-expressed on gabbro's I/O; its LICENSE and
             NOTICE verbatim in `third_party/m8r_specfem2d/`, its
             NOTICE also in `NOTICE`. No SPECFEM2D text: the
             headers read
             `Provenance: derived from m8r_specfem2d (Ahmed M. Ahmed, CWP_CTEAM 826b28a), Apache-2.0, see third_party/m8r_specfem2d/MANIFEST.toml`.

### tests/bridge/data/sf2d_templates/, tests/bridge/data/sf2d_run/, tests/bridge/data/make_sf2d_run.py
- source:    `sf2d_templates/` written for the suite from the key
             names the bridge sets (no installation's template text);
             `sf2d_run/` written by `make_sf2d_run.py` from a run of
             SPECFEM2D 8.1.0 (above) on the suite's own geometry: the
             solver's binary seismograms (program output), `STATIONS`
             as the bridge wrote it, and the `Par_file` and `SOURCE`
             reduced to the key and value lines the import reads.
- consulted: 2026-11-16
- by:        Ahmed M. Ahmed, through an agentic session
- what:      nothing external beyond the entry above.
- copied?:   no.

## 2026-11-28: the data vector of the Kilauea joint inversion

### tools/datavec/, python/gabbro/passive/datavec.py, tests/tools/parity_data_vector.py
- source:    the maintainer's programs `REV2/c16_agree/c16_agree.py`
             and `REV3/run5/code/run5_freeze.py` with
             `REV3/run5/par/run5_rules.json`, and his note
             `report/C16_AGREE_2026-10-07.md`, all in
             github.com/aaronjgirard/Kilauea_ambient at `054f2ff`:
             python, numpy and matplotlib, no licence text, his own
             (audit rule 4), read in full; for the parity script the
             text tables the programs read and wrote (c11, c12, c13,
             c14, c15 and c23 tables, `lines.json`, `dem25.rsf`, the
             run3 and run5 vectors, cells and agreement table);
             docs/specs/data-vector-v1.md
- consulted: 2026-11-28
- by:        aaronjgirard, through an agentic session
- what:      the agreement rule and its errors, the carried error, the
             rows of a station cell and their order, the H/V log-mean
             and its two errors, the hole cells, their admission and
             their surface from the DEM or the nearest stations, the
             cells and their order, the array rows, run5's rules 1 to
             7 (the group rows, the withheld tomography bands, one
             phase row, the P refraction error, the grouped first-mode
             rows at their line's error and the refusal of a row off
             its line), the text form of the table and the agreement
             table; the program's PAR and run3's and run5's settings
             as the parameters of the spec's sect. 5
- copied?:   ported, as rule 4 allows for the maintainer's own code: the
             rule follows the programs statement for statement so that
             a run can be held to their files (the spec's Q1, Q2 and
             Q4: every row, cell and agreement equal at the text's
             precision), with the departures the spec records: one
             tool for the two programs, run5's rules as parameters,
             maps on the eikonal grid in place of the station tables,
             the hole region an input, rsf outputs. No compiled
             program and no third-party code is involved.

## The SPECFEM3D survey mode (2026-12-02)

### python/gabbro/bridge/specfem3d_survey.py, python/gabbro/bridge/specfem3d.py (the names and one refusal), tests/bridge/test_specfem3d_survey.py, tests/bridge/data/make_sf3d_survey.py, third_party/sem3d_bridge/, docs/specs/specfem3d-bridge-v1.md (sect. 11)
- source:    Ahmed M. Ahmed's `sem3d_bridge`, tarball
             `sem3d_bridge_2026-12-02.tgz` (sha256
             `79ebd2238aa667ce989b5f729b646c971143a830109c0eddd19ebed0aff0d6c8`,
             its `MANIFEST.md5` verified 17 of 17), Apache-2.0,
             Copyright 2026 Ahmed Ahmed (its `LICENSE` and `NOTICE`),
             its author's own code by his statement of 2026-12-02
             08:32 MST (quoted in `third_party/sem3d_bridge/MANIFEST.toml`).
             Read in full: `README.md`, `NOTICE`, `bridge/README.md`,
             `bridge/sfspecfem3d.py`, `bridge/sem3_deck.py`,
             `bridge/sem3_io.py`, `bridge/selftest.py`,
             `example/make_model.py`, `example/run.sh`,
             `example/from_arrays.py`, `build_specfem3d.sh`; the
             2026-11-29 version (sha256
             `6013c827aea187031f85c7cbaf7fab5ce107030db13b20972157b92527eddb33`)
             was read the same way on 2026-12-01 for the port's plan.
             Of `bridge/templates/Par_file` and `Mesh_Par_file`
             (SPECFEM3D's own files, GPL-3.0-or-later by the package's
             `NOTICE`) only the key lines, by a grep of the lines that
             are not comments, to learn the key names. Never opened:
             `bridge/rsf_io.py` (by `bridge/README.md` its author's
             earlier RSF reader, verbatim from another of his
             packages) and
             `bridge/sem3_bridge.py` (another wave code's command).
             The package was run as a black box in a scratch folder
             outside this repository, with `DATAPATH`, `PYTHONPATH`,
             `RSFROOT`, `RSFSRC`, `SPECFEM_BIN` and `SEM3_TEMPLATES`
             unset: its self-test (46 of 46), its example, and its RSF
             command on the five stored surveys, program output
             (CLEANROOM.md sect. 2). Komatitsch and Tromp (1999) as
             the spec cites it.
- consulted: 2026-12-01 and 2026-12-02
- by:        aaronjgirard, at whose word the port was made; the
             derived files name Ahmed M. Ahmed as their writer, as the
             maintainer ruled on 2026-12-02
- what:      the RSF command's model reading (the axis rule, the
             marine or land decision by the shear speed, one water
             layer, the sea floor from `bathy` or the staircase, the
             ground from `topo` and `zref`, the fill of water and air
             samples), the writer (the element and the margins, the
             C-PML's margins and its note, the MPI slices, the surface
             grid held constant into the margins, the solver's own
             bilinear sea floor and ground, the element rows, the
             Courant step and the even sub-steps, the source's factor
             and its integrated or resampled time function, the
             sea-floor station pairs, the tomography cover,
             `clean_until`, the keys set in the two parameter files,
             the material and region rows), the reader (one file per
             station and channel, binary or ASCII, the pair
             extrapolation, `vz` flipped, the two clocks), and the
             self-test's checks; ported onto `gabbro.io.rsf`,
             `specfem3d.py`'s template patching, numbers and
             tomography writer, and `specfem2d.py`'s readers and
             wavelet resampling. Changed: every refusal collected in
             one `Specfem3dError`; every input checked finite; the
             axis rule, the clock, the aspect ratio, the default peak
             frequency, constant water, `bathy` against the cube, and
             a point outside the model, as the maintainer ruled
             (the spec's sect. 11.9); the caller's templates in place
             of the package's.
- copied?:   yes, under Apache-2.0: the package's logic and its
             messages, re-expressed on gabbro's I/O; its LICENSE and
             NOTICE verbatim in `third_party/sem3d_bridge/`, named in
             `NOTICE`. No SPECFEM3D text: the headers read
             `Provenance: derived from sem3d_bridge (Ahmed M. Ahmed, sem3d_bridge_2026-12-02), Apache-2.0, see third_party/sem3d_bridge/MANIFEST.toml`.

### tests/bridge/data/sf3d_survey_templates/, tests/bridge/data/sf3d_survey/
- source:    `sf3d_survey_templates/` written for the suite from the
             key names the survey mode sets (no installation's and no
             package's template text); `sf3d_survey/` written by
             `make_sf3d_survey.py` from runs of the package's RSF
             command (above) on the suite's own inputs: the files it
             wrote, its `Par_file` and `Mesh_Par_file` reduced to the
             key lines it sets and its material and region rows (the
             rest of those two files is SPECFEM3D's text and is not
             kept), and numbers of its `deck.json`.
- consulted: 2026-12-02
- by:        aaronjgirard
- what:      nothing external beyond the entry above.
- copied?:   no.

### python/gabbro/bridge/specfem3d_survey.py (the DAS rows), tests/bridge/test_specfem3d_survey.py (test_das, the parity leg's DAS step), tests/bridge/data/make_sf3d_survey.py (run_das), third_party/sem3d_bridge/MANIFEST.toml, docs/specs/specfem3d-bridge-v1.md (sect. 11.11)
- source:    the same package as the survey mode's entry above,
             Ahmed M. Ahmed's `sem3d_bridge`, tarball
             `sem3d_bridge_2026-12-02.tgz` (sha256
             `79ebd2238aa667ce989b5f729b646c971143a830109c0eddd19ebed0aff0d6c8`,
             checked again on 2026-12-14), Apache-2.0, Copyright
             2026 Ahmed Ahmed. Read again in full for this port:
             `README.md`, `bridge/README.md` (sects. 3, 4 and 6),
             `bridge/sem3_deck.py` (its header, `_write_par` and
             `build`), `bridge/sem3_io.py` (its header, `read_station`,
             `_extrap`, `read_run`, `write_caewave`) and
             `bridge/selftest.py` (its DAS checks, D3 and D7). Never
             opened, as before: `bridge/rsf_io.py` and
             `bridge/sem3_bridge.py`. The package's array route
             (`sem3_deck.build`, `sem3_io.read_run`) was run as a
             black box in a scratch folder outside this repository,
             with `DATAPATH`, `PYTHONPATH`, `RSFROOT`, `RSFSRC`,
             `SPECFEM_BIN` and `SEM3_TEMPLATES` unset, on the suite's
             marine model and cable; program output only.
- consulted: 2026-12-14
- by:        aaronjgirard, at whose word (issue #247, ruled
             2026-12-14) the port was made; the derived files name
             Ahmed M. Ahmed as their writer, as for the first port
- what:      the DAS rows (x, y, depth below the sea floor, tangent,
             weight, channel), their pair of strain stations under
             the solver's sea floor at the node pair's offsets, the
             split of a row on an element face (2 rows on a face, 4
             on an edge, das_face of an element either side, the
             weight shared) and its reason, SAVE_SEISMOGRAMS_STRAIN
             set with rows, the strain files' names and format, the
             pair's extrapolation, the tangent with z turned up
             contracted with the six components, the weighted sum per
             channel, the strain rate by a centred difference on the
             velocity's clock, and the self-test's synthetic check of
             the reading (a field linear in x, y and depth). Changed:
             the rows enter through the RSF route (an RSF layout of
             this bridge's own, sect. 11.11), marine only, a land
             model's rows refused; a row outside the model or whose
             pair is under the model's bottom refused; a split side
             outside the mesh not used; both the strain and its rate
             written, on either clock; every refusal in the one
             `Specfem3dError`.
- copied?:   yes, under Apache-2.0, as the entry above: the package's
             logic and its messages, re-expressed on gabbro's I/O; no
             SPECFEM3D text. The headers keep the "derived from"
             Provenance line of the first port.

### docs/m8r-differences.md ("Parameters with another name"), docs/migrating/from-madagascar.md (the table of names and the jobs with no tool)
- source:    the `--help` output (the text each program prints when run
             with no arguments on a terminal) of the Madagascar 4.2
             binaries installed on the maintainer's Mac, read only, as
             CLEANROOM.md sect. 2 allows and as the maintainer ruled
             for this use on 2026-12-03. The binaries read: `sfadd`, `sfagc`, `sfattr`, `sfbandpass`,
             `sfcat`, `sfclip`, `sfconvolve`, `sfcp`,
             `sfcut`, `sfdd`, `sfdip`, `sfdisfil`, `sfdix`,
             `sfenvelope`, `sffft1`, `sffft3`,
             `sfheadermath`, `sfhistogram`, `sfin`,
             `sfinmo`, `sfinterleave`, `sfmask`, `sfmath`,
             `sfmutter`, `sfnmo`, `sfnoise`, `sfpad`,
             `sfput`, `sfpwd`, `sfpwsmooth`, `sfquantile`,
             `sfresamp`, `sfreverse`, `sfrotate`, `sfscale`,
             `sfslant`, `sfsmooth`, `sfsort`, `sfspike`,
             `sfspray`, `sfstack`, `sfstretch`,
             `sfthreshold`, `sftransp`, `sfvelan`,
             `sfwindow`, `sfgrey`, `sfwiggle`, `sfgraph`.
             No source, selfdoc HTML, wiki or reference manual was
             opened. Five names of the migration table were looked up
             and are not installed there: `sfcorrelate`, `sfdeco`,
             `sffilter`, `sfgain`, `sfwavelet`. The names of the
             programs in the table of jobs with no tool were looked up
             on the path only (`command -v`), not read.
- consulted: 2026-12-03
- by:        aaronjgirard
- what:      each program's parameter names and defaults, compared
             with the parameters of its gabbro tool; and, for the
             parameters that decide a counterpart (`sfbandpass` nplo,
             nphi, phase; `sfnmo` and `sfinmo` velocity, half, offset;
             `sfmutter` slope0, slopep, tp, half, hyper, abs;
             `sfheadermath` output, key, segy; `sfdd` format, line, ibm;
             `sfdisfil` col; `sfenvelope` hilb, phase; `sffft1` sym;
             `sfslant` adj, p0, dp, np; `sfsort` ascmode; `sfhistogram`
             o1, d1; `sfquantile` pclip), what each one does.
- copied?:   no. the pages name the parameters and say in our own words
             what each corresponds to here; no help text is quoted.

## 2026-12-02: the SPECFEM2D bridge after the review of m8r_specfem2d pull request 8

### python/gabbro/bridge/specfem2d.py, tests/bridge/test_specfem2d.py, docs/specs/specfem2d-bridge-v1.md, third_party/m8r_specfem2d/MANIFEST.toml
- source:    Aaron Girard's review of m8r_specfem2d pull request 8
             (CWP_CTEAM, his email to its author of 2026-12-02: the
             default rows, the negative pad without a C-PML, the
             fractional counts, the coordinates not checked for NaN,
             the misshaped field, the sub-step refusal's layer and the
             warning's cure), and the fixes its author made to the
             package for it, CWP_CTEAM pull request 11 (merged into
             its main on 2026-12-02): `m8r/sem_deck.py` and
             `Mspecfem2d.py` as its branch held them, read
             for the behaviour, Apache-2.0, its author's own code, as
             for the port of 2026-11-16 above. Then Aaron Girard's
             review of this change, gabbro pull request 209 (his
             comment of 2026-12-03 11:44 MST): the default rows that
             refused decks that built before, the negative pad
             refused beside pad_sem, the flat arrays refused, ten
             points of text, and a `since` note for
             `third_party/m8r_specfem2d/MANIFEST.toml`. No SPECFEM2D
             and no Madagascar file was opened.
- consulted: 2026-12-02; 2026-12-06 (the review of #209)
- by:        Ahmed M. Ahmed, through an agentic session at his
             instruction
- what:      the default rows from each layer's largest thickness,
             and the rows from its smallest kept, with a warning,
             where the former would be refused and the latter would
             not; pad_sem refused when negative, and pad when pad_sem
             is not given, with or without a C-PML; nt, rows and
             pml_elems refused when fractional, and
             pml_elems written as an integer; the origin and sampling
             of every axis whose coordinates are used checked finite
             where it is read, and an (array, axes) pair's shape
             checked before it is reshaped (a flat array by its size
             only, as before); the layer that binds DT
             named by the sub-step refusal; the warning's cure (rows,
             or hx) taken from the element's coarser side; a layer's
             thickness checked on the mesher's own curve samples. The
             tilt's frame said in words (bond_rotate, spec sect. 2);
             its sign is unchanged.
- copied?:   yes, under Apache-2.0, as for the port above: each fix's
             logic in this module's code and style, a few of its lines
             close to the package's own (the default rows from
             thick_max; the thickness on the curve samples, a vstack
             of the sea floor and the curves' differences; the
             per-layer Courant steps, the layer that binds DT and the
             dict that carries it to the report) and a few words of
             its messages ("a negative pad crops the model", "binds").
             Its LICENSE and NOTICE are already in
             `third_party/m8r_specfem2d/`. The `since` note of
             `MANIFEST.toml` is Aaron Girard's text from his review
             of #209, with the sentence on how this port took the
             rows rule in its author's own words.

## miniSEED, read only (2026-12-13)

### python/gabbro/io/mseed.py, python/gabbro/io/convert.py (the mseed pair), tools/convert/tool.toml, tests/io/test_mseed.py, docs/specs/mseed-v1.md
- source:    the FDSN SEED Reference Manual, version 2.4 (chapter 3,
             the binary types and BTIME; chapter 8, the fixed section
             of the data header and blockettes 100, 1000 and 1001;
             appendix B, Steim-1 and Steim-2), the FDSN miniSEED 3
             specification (the record layout and data encodings
             pages) and the FDSN Source Identifiers specification,
             fetched from fdsn.org and docs.fdsn.org; ObsPy 1.4.2
             (LGPL-3.0) run as a black box on the Mac, to write files
             in every encoding, byte order and record length and to
             read real files, never imported by committed code; real
             files read as data (HV strong-motion day files, a
             SmartSolo day file), none committed.
- consulted: 2026-12-13
- by:        aaronjgirard, through an agentic session
- what:      the record layouts, the rate rule, the time correction,
             the Steim frame and difference layouts; from the black
             box, the field-by-field swap of a little-endian Steim
             record (spec sect. 2); checked by reading ObsPy's files
             and the real files to the same samples and times. No
             ObsPy, libmseed or other reader's source was consulted.
- copied?:   no; the headers read
             `Provenance: implements miniSEED 2 and 3 data records, see docs/specs/mseed-v1.md`
             (the module and the suite) and name the spec beside the
             SEG-Y one (the converter and the tool).

## SEG-D, read only (2026-12-16)

### python/gabbro/io/segd.py, python/gabbro/io/convert.py (the segd pair), tools/convert/tool.toml, tests/io/test_segd.py, docs/specs/segd-v1.md
- source:    SEG-D revision 1 (SEG Subcommittee on Field Tape
             Standards, 1994, Geophysics 59(4), 668-684,
             doi:10.1190/1.1443626), from the Colorado School of Mines
             library; SEG-D revision 2.0 (SEG Field Tape Standards,
             December 1996, minor revisions 2001 and 2004) and 2.1
             (January 2006), from SEG's technical standards page; the
             revision 3.0 and 3.1 release letters and revision 3.1's
             appendix A beside them. Obtained by the maintainer on
             2026-12-16 (issue #504). One Lalor Lake record (Geological
             Survey of Canada, provided by Saeid Cheraghi and Gilles
             Bellefleur) read as data on waveform to check the layout,
             none of it committed.
- consulted: 2026-12-16
- by:        aaronjgirard, through an agentic session
- what:      the general header, scan type header, demultiplexed
             trace header and trace header extension layouts, the BCD
             and pointer codings, the sample codings of 8058, 8038 and
             8036, the storage unit label and the revision numbers;
             the tests write their records from the spec. No other
             reader's source was consulted.
- copied?:   no; the headers read
             `Provenance: implements SEG-D rev 1, rev 2.0 and rev 2.1, see docs/specs/segd-v1.md`
             (the module and the suite) and name the spec beside the
             SEG-Y and miniSEED ones (the converter and the tool).

## SEG-D revision 3, read only (2026-12-16)

### python/gabbro/io/segd.py, python/gabbro/io/convert.py (the segd pair), tools/convert/tool.toml, tests/io/test_segd.py, docs/specs/segd-v1.md (sect. 8)
- source:    SEG-D, Rev 3.1 (SEG Field Tape Standards, October 2015),
             from SEG's technical standards page, obtained by the
             maintainer on 2026-12-16 with the revision 3.0 release
             letter (versions of 2009 to 2014); for the leap seconds
             after the standard's table, IERS Bulletin C 52 (2016, the
             leap second of 31 December 2016) and Bulletin C 72 (July
             2026, none at the end of 2026), the latter as forwarded to
             the IANA tz list.
- consulted: 2026-12-16
- by:        aaronjgirard, through an agentic session
- what:      general header blocks 1 to 3 (sects. 8.1 to 8.3), the
             SEG-D timestamp and its conversion to UTC with the leap
             second table (sect. 3.1), extended recording mode (sect.
             3.3), the storage unit label (sect. 4.1), the header
             block types (Table 2), the 96-byte channel set descriptor
             (sect. 8.16), the demultiplexed trace header and trace
             header extension 1 (sects. 8.17 and 8.18), the timestamp
             header (sect. 8.20), the timing word (sect. 5.3), and the
             sample codings 8080 and 9036 to 9080; the tests write
             their records from the spec. No other reader's source was
             consulted, and no revision 3 record was in hand.
- copied?:   no; the headers read
             `Provenance: implements SEG-D rev 1, rev 2.0, rev 2.1, rev 3.0 and rev 3.1, see docs/specs/segd-v1.md`
             (the module and the suite) and `SEG-D rev 1 to rev 3.1,
             see docs/specs/segd-v1.md` (the converter and the tool).

## 2026-12-14: the all-pass read of the dips family

### tools/pwd/plane.h, tools/pwd/main.c, tools/dip/main.c, tools/pwsmooth/main.c, tests/tools/test_reference.py (pw_coef to pw_move)
- source:    Fomel, S., 2002, Applications of plane-wave destruction
             filters: Geophysics, 67, 1946-1960, as the session knew
             the paper's construction (it was not opened again): a
             fractional shift Z^f approximated by the all-pass ratio
             B(Z) / B(1/Z) of a three-point filter, its weights fixed
             by matching the shift's phase at zero frequency, and the
             plane-wave destructor in its implicit form, B(1/Z) on
             one trace less B(Z) on the other; issue #474 and its
             decision of 2026-12-13
- consulted: 2026-12-14
- by:        aaronjgirard, through an agentic session
- what:      the weights b_-1 = (1-f)(2-f)/12, b_0 = (2-f)(2+f)/6,
             b_1 = (1+f)(2+f)/12, derived in the session from the
             match of B(Z) - Z^f B(1/Z) through the fourth power of
             frequency and checked against exact shifts of cubics
             and sinusoids, with their derivatives; the split of a
             slope into its nearest whole sample and a fraction, for
             the destructor and the move alike (the destructor's
             split was below the slope until the review of
             2026-12-14 moved its seam off the whole slopes); the
             division by
             N(f) = sqrt(2 sum b_k^2), so white noise passes with one
             power at every slope (the decision); the quadratic end
             rule; the explicit move as a tridiagonal solve with
             three-point Lagrange end rows; dip's Gauss-Newton
             derivative of the residual
- copied?:   no code. No implementation of plane-wave destruction
             was read, Madagascar's or any other (CLEANROOM.md sect.
             1); the numpy rendition in the tests is a second writing
             of the same equations, its move one dense solve where
             the tool runs the Thomas algorithm.

## The Lalor Lake blast, a test cut (2026-12-17)

### tests/tools/data/lalor/ (lalor_blast.zarr, lalor_blast_picks.zarr, lalor_blast_ev.zarr), tests/tools/test_reference.py (test_firstmotion_lalor), docs/adr/0077-lalor-blast-test-cut.md
- source:    the Lalor Lake mine-site records of the Geological Survey
             of Canada (March 2013, 336 vertical 10 Hz geophones at
             2 ms), provided by Saeid Cheraghi and Gilles Bellefleur;
             the hour file 128.03.06.13 as read by the blast labels
             check of docs/specs/blast-labels-v1.md sect. 5, and that
             check's picks (issue #500's chain).
- consulted: 2026-12-17
- by:        aaronjgirard, through an agentic session
- what:      1.814 s (907 samples) of the record as recorded at
             every station about the blast of 6 March 2013 (event
             start 13:12:54.280 UTC), and its 325 P picks and its
             event, rebased to the cut.
- copied?:   yes, the samples verbatim as float32 in Zarr v3 stores
             (zstd, lossless), with the permission of Gilles
             Bellefleur of the Geological Survey of Canada,
             2026-12-17, on condition of credit to it
             (LICENSES/LicenseRef-GSC-Lalor-cut.txt, REUSE.toml,
             ADR 0077); the README beside them states the
             credit, the hashes and the proof that the cut gives what
             the whole hour gives.

## The audit's re-pin at `3678185`, a reader's header scan (2026-12-20)

### docs/design/cwp-cteam-audit.md (the section "The re-pin at `3678185`"), docs/design/wave-suite.md sect. 2.3
- source:    the maintainer's `CWP_CTEAM` tree at commit
             `367818564a2980653969b8759aebb554314a5eac` (2026-10-26),
             read from the object store of `~/CWP_CTEAM` with
             `git show 3678185:<path>`; the checkout stood at
             `b355e42` and was not changed. Compared with the earlier
             pin `6811150` by `git diff --name-status 6811150 3678185`
             (244 paths).
- consulted: 2026-12-20
- by:        aaronjgirard, through an agentic reader session under
             ADR 0069 (the step 0 reader of 2026-12-20, session
             `ffcdc6b8`). The session writes no code, in this
             repository or a sibling, now or later.
- what:      headers and filenames only, for the rows of the audit:
             licence and copyright lines, author lines, declared
             derivations, RSF includes, line counts, file modes and
             blob identities. No algorithm, parameter set or method
             was taken, and no specification was written.
- files:     (1) the leading comment block (at most 30 lines) and the
             keyword lines of the first 150 lines of 54 of the 59 added
             or changed text files outside `hsethi/`, `yikang/` and
             `yidan/` (the other five, `.gitignore`, `README.md`,
             `deploy/bash.generic_example`, `docs/INSTALL.md` and
             `docs/SETUP.md`, were not printed; the keyword lines of
             all 29 changed files were compared between the pins by
             a hash): `cwp_gpu/kernelwfld3dgpu.cu`,
             `cwp_gpu/SConstruct`; `coren/Mefdtrips3dgpu_fixed.cu`,
             `coren/Mewefd2dgpu_strain.cu`, `coren/SConstruct`;
             `claude/Mefdtrips3dgpu.cu`, `Mxcorr_allcomp_gpu.cu`,
             `kernelxcorr_allcomp.cu`, `xcorr_frame.h`,
             `test_xcorr_frame.c`; the ten added files and seven
             changed files of `ifdgfield/` (four of the added are
             symbolic links, whose targets were read, not followed);
             the five added and five changed files of `agirard/`;
             the two added and four changed files of `utils/`; and
             the infrastructure files (`.github/`, `CONTRIBUTING.md`,
             `deploy/`, `docs/`, `install_into_m8r.sh`).
             (2) the first comment lines and the keyword lines of the
             first 150 lines of every file of `yidan/` (32), every
             file of `yikang/` (100), and the 29 source files of
             `hsethi/mfd/C` and `hsethi/mfd/CUDA`; lines 1 to 12 of
             `yikang/fastRSF/Mfdmodel.f90`.
             (3) to name vendored software: the first 4 lines of
             `hsethi/mfd/mamec/LICENSE`, the first 6 of its
             `README.md`, the first 3 of `hsethi/mfd/lsode/opkda1.f`
             and `opkda2.f`, the first 5 of
             `hsethi/nvshmem_0.3.0/COPYRIGHT.txt`.
             (4) the first two lines and the include line of
             `fdutil.c` in `adesh/ETRI`, `claude`, `coren`,
             `cwp_gpu` and `jshragge`, and of `jshragge/omputil.c`.
             (5) file names only: `git grep -l` over the tree at both
             pins for two licence phrases and one derivation phrase;
             the paths of `3678185..b355e42`.
- past a header: the keyword grep prints single matching lines, and
             some lie below a header in files a rule flags. In full:
             `claude/Mefdtrips3dgpu.cu` lines 730 and 1335,
             `coren/Mefdtrips3dgpu_fixed.cu` lines 659 and 1146 and
             `coren/Mewefd2dgpu_strain.cu` line 728 (one comment line
             each; the first run of the grep had no 150-line limit);
             `ifdgfield/Mifdg.c` line 387 (the text of one refusal);
             `yidan/Mdeburstnew2.c` line 112, `Mdeburstnew4.c` line
             134, `Mfdeb.c` lines 73 and 74, `Mtfdeb.c` lines 83 and
             84 (one comment or one declaration line each);
             `hsethi/mfd/C/src/pml.c` lines 79, 93 and 143,
             `pml_new.c` lines 75, 89 and 139 and
             `hsethi/mfd/CUDA/src/mfd2d_kernels.cu` lines 97 and 111
             (the same one-line comment, a page of a reference); and
             the one line of the RSF library's start-up call in each
             program of `yidan/` and `hsethi/mfd`.
- Madagascar's notice: five of the files scanned carry the
             University of Texas at Austin notice, which the scan
             could learn only by printing their headers. What it
             printed of them: the one-line titles and the notice
             lines of `yidan/deburst.c`, `yidan/icai1.c` and
             `yidan/Mdeburst_test.c`; the first ten lines of the
             leading comment of `utils/Mattr_omp.c` (its description
             and four lines of a sample of output) and of
             `utils/Mtransp_tiled.c` (its description), with their
             notice lines. Nothing more of them was read, and the
             audit holds them shut to every role.
- copied?:   no code and no body text. The audit's rows quote licence,
             author and derivation lines of the headers, as its
             earlier rows do.

### docs/design/cwp-cteam-audit.md (the section "The re-pin at `b355e42`"), docs/design/wave-suite.md sect. 2.3
- source:    the maintainer's `CWP_CTEAM` tree at commit
             `b355e4251475cbd7b4e3c1da8ce10082e70059f1` (2026-12-03),
             the head of its `main` on 2026-12-20, read with
             `git show b355e42:<path>`. Compared with the pin before
             it by `git diff --name-status 3678185 b355e42` (41
             paths).
- consulted: 2026-12-20
- by:        aaronjgirard, through the same reader session as the
             entry above (session `ffcdc6b8`), on the maintainer's
             word of that day to re-pin at the tree's head.
- what:      headers and filenames only, for the rows of the audit,
             as in the entry above. The headers of `e3dtopo/` state
             its method at length; none of it is carried into the
             audit or the map, and no specification was written.
- files:     (1) the leading comment block (at most 24 lines) and the
             keyword lines of the first 150 lines of all 14 files of
             `e3dtopo/`.
             (2) the first comment lines and the keyword lines of the
             first 150 lines of the seven files added to `yidan/`
             (`Mdispersion_bp_azim.c`, `Mdispersion_bp_irr.c`,
             `Mobnfixmuten2.c`, `Mvsgdispcube.c`, `Mvsgdispselect.c`,
             `Mvsgrtheta.c`, `Mvsgsubset.c`).
             (3) the first 3 lines of `m8r_specfem2d/LICENSE` and the
             first line of its `NOTICE`.
             (4) not printed: the keyword lines of the 18 changed
             files, compared between the pins by a hash.
             (5) file names only: `git grep -l` at `b355e42` for the
             phrases of the entry above; `git ls-remote` for the
             remote's head.
- past a header: the one line of the RSF library's start-up call in
             four of the programs added to `yidan/`. In `e3dtopo/`,
             besides include lines:
             `Mtensor2d_sbp84_fsg_sbpsat_fast.cu` line 26 (one
             comment line on its build),
             `tensor2d_sbp84_fsg_sbpsat_fast_kernels.cu` line 59 (its
             author line) and `tensor3d_sbp84_fsg_sbpsat_kernels.cu`
             line 31 (part of the text of one refusal).
- copied?:   no code and no body text.

## A quoted number to the reference programs (2026-12-27)

### docs/specs/rsf-v1.md (the grammar: a value copied from a header is written as it was read), src/libgb/carry.h, src/cli/gbutil.c, python/gabbro/header.py
- source:    the reference `sfin`, `sfattr` and `sfwindow` binaries
             installed on the maintainer's Mac, run as a black box in
             a scratch folder on two hand-written headers that differ
             only in quotes (`n1="4" d1="0.004" o1="0"`, and the same
             numbers bare). no Madagascar source, selfdoc, wiki or
             reference manual was opened, and no `--help` was read.
- consulted: 2026-12-27, about 20:52 MST
- by:        aaronjgirard, through an agentic session
- what:      with the numbers quoted, `sfin` reports n1=0 d1=0 and 0
             elements, `sfattr` 0 samples, and `sfwindow` stops on an
             allocation of 0 bytes; with them bare, all three read the
             file. so a quoted number is text to those programs, and a
             value gabbro copies from a header is written as it was
             read (issue #708). that a free key a program asks for as
             a number is read the same way is inferred, not run.
- copied?:   no. observations were made from program output alone,
             which is not covered by the program's copyright
             (CLEANROOM.md sect. 2). the headers lived in a scratch
             folder and are not committed.

## HDF5, the first file layout, read only (2026-12-30)

### python/gabbro/io/hdf5.py, python/gabbro/io/convert.py (the hdf5 pair), tools/convert/tool.toml, tests/io/test_hdf5.py, tests/io/hdf5, docs/specs/hdf5-v1.md
- source:    the HDF5 File Format Specification Version 3.0 (The HDF
             Group), read at
             support.hdfgroup.org/documentation/hdf5/latest/_f_m_t3.html:
             sections II.A, III.A.1, III.B, III.C, III.D, IV.A.1.a,
             the header messages 0x0001, 0x0003, 0x0004, 0x0005,
             0x0008, 0x000B, 0x000C, 0x0010 and 0x0011 of IV.A.2, and
             appendix A. the HDF5 library 1.14.5 through h5py 3.15.1
             (both BSD-3-Clause) and its `h5repack`, run as black
             boxes on the Mac and on Wendian to write files of every
             layout read and to read files back, never imported by
             committed code. one hour of the Kylylahti ambient
             recordings (Fairdata,
             doi:10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe,
             CC BY 4.0), a MATLAB 7.3 MAT-file, read as data on
             Wendian, none of it committed.
- consulted: 2026-12-29 and 2026-12-30
- by:        aaronjgirard, through an agentic session
- what:      the layouts of the superblock, the symbol table entry
             and node, the local heap, the version 1 B-tree node and
             its two kinds of key, the version 1 object header and
             the messages above; from the black boxes, that the keys
             of a chunk tree are in the order of their indices with
             the first axis counting most, that the end of file
             address counts from the start of the file, the header
             block of a MATLAB 7.3 file, and the `h5repack` options
             that write a later file in the first layout (spec sects.
             2, 3, 6 and 7); checked by reading the library's files
             and the whole Kylylahti hour to the same samples as the
             library. the two fixtures of tests/io/hdf5 are the
             library's output from arrays of the suite's own
             (`make_fixtures.py`). no HDF5, h5py, MATLAB or other
             reader's source was consulted.
- copied?:   no; the headers read
             `Provenance: implements the HDF5 file format, the first layout, see docs/specs/hdf5-v1.md`
             (the module and the suite) and name the spec beside the
             SEG-Y, miniSEED and SEG-D ones (the converter and the
             tool).

## MATLAB level 5 MAT-files, read only, from python (2026-12-30)

### python/gabbro/io/mat5.py, tests/io/test_mat5.py, tests/io/mat5, docs/specs/mat5-v1.md
- source:    the level 5 MAT-file format that MathWorks publishes in
             "MAT-File Format" (`matfile_format.pdf` of the MATLAB
             documentation set; the revision of September 2026 for
             R2026b). the module and the spec were first written from
             the format as the session's writer knew it, the
             document's address answering with a sign-in page; the
             maintainer then downloaded the document, and on
             2026-12-30 the spec was read against all of it. scipy 1.17.1 (`scipy.io.savemat` and `loadmat`,
             BSD-3-Clause), run as a black box on the Mac to write
             files of every class read and to read files back, never
             imported by committed code. the two supporting files of
             the Kylylahti ambient recordings (Fairdata,
             doi:10.23729/48acb337-3be0-4e76-94f9-5e60779c26fe,
             CC BY 4.0), written by MATLAB, read as data, neither
             committed.
- consulted: 2026-12-30
- by:        aaronjgirard, through an agentic session
- what:      the header, the data element tag and its small form, the
             type and class numbers, the deflated element, and the
             subelements of an array, a cell array, a struct and a
             text array; checked by reading scipy's files and the two
             MATLAB-written files to the same values as scipy reads.
             the fixture of tests/io/mat5 is scipy's output from
             values of the suite's own (`make_fixtures.py`). no
             MATLAB, scipy, Octave or other reader's source was
             consulted. the reading against MathWorks' document found
             no layout that differs; the spec page lists, by the
             document's sections, what agrees, and the five things it
             holds that the document does not give.
- copied?:   no; the headers read
             `Provenance: implements the MATLAB level 5 MAT-file format, see docs/specs/mat5-v1.md`
             (the module and the suite).
