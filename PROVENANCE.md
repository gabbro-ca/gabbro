# Provenance log

Updated 2026-10-20 11:06 MDT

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
             submission workflow) and add a DRAFT banner. Status
             is DRAFT pending counsel review. See CLA/README.md.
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

### the remaining tools, one line each

Each line quotes the tool's own provenance header and the
references its tool.toml cites, so the list states what the
tree records and no more; the full citations are in the
tool.toml.

- `tools/add/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/agc/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/bandpass/`: its header reads `Provenance: original work`; its tool.toml cites Butterworth (1930).
- `tools/beamsteer/`: its header reads `Provenance: original work`; its tool.toml cites Cole (1995); Cole et al. (1989); Lacoss et al. (1969); Neidell and Taner (1971); Girard (2019).
- `tools/cat/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/clip/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/convert/`: its header reads `Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md`; its tool.toml cites Barry et al. (1975); Norris and Faichney (2002); Hagelund and Levin (2017); Stockwell (1999); Miles et al. (2023).
- `tools/convolve/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/correlate/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/cut/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/deburst/`: its header reads `Provenance: original work`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Claerbout (2014).
- `tools/deco/`: its header reads `Provenance: original work`; its tool.toml cites Peacock and Treitel (1969); Robinson and Treitel (1980).
- `tools/detrend/`: its header reads `Provenance: original work`; its tool.toml cites de Boor (1978).
- `tools/dip/`: its header reads `Provenance: original work`; its tool.toml cites Fomel (2002); Claerbout (1992).
- `tools/dispersion/`: its header reads `Provenance: original work`; its tool.toml cites Park et al. (1998); Olafsdottir et al. (2018); Girard et al. (2023); Girard et al. (2024).
- `tools/dix/`: its header reads `Provenance: original work`; its tool.toml cites Dix (1955).
- `tools/envelope/`: its header reads `Provenance: original work`; its tool.toml cites Taner et al. (1979).
- `tools/eventmask/`: its header reads `Provenance: original work`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Claerbout (2014).
- `tools/fft1/`: its header reads `Provenance: original work`; its tool.toml cites Cooley and Tukey (1965); Swarztrauber (1982).
- `tools/fft3/`: its header reads `Provenance: original work`; its tool.toml cites Cooley and Tukey (1965); Swarztrauber (1982).
- `tools/filter/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/gain/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/graph/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/grey/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/headermath/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/histogram/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/inmo/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/interleave/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/mask/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/math/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/mutter/`: its header reads `Provenance: original work`; its tool.toml cites Yilmaz (2001).
- `tools/nmo/`: its header reads `Provenance: original work`; its tool.toml cites Dix (1955); Yilmaz (2001); Taner and Koehler (1969).
- `tools/noise/`: its header reads `Provenance: original work`; its tool.toml cites Marsaglia and Bray (1964); Steele, Lea and Flood (2014).
- `tools/offgather/`: its header reads `Provenance: original work`; its tool.toml cites Girard et al. (2024).
- `tools/pad/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/pickdisp/`: its header reads `Provenance: original work`; its tool.toml cites Magrini et al. (2022); Kastle et al. (2016); Aki (1957); Yao et al. (2006); Lin et al. (2008); Boschi et al. (2013); Bensen et al. (2007).
- `tools/pickpanel/`: its header reads `Provenance: original work`; its tool.toml cites Park et al. (1998); Olafsdottir et al. (2018).
- `tools/psd/`: its header reads `Provenance: original work`; its tool.toml cites Girard (2019); Girard and Shragge (2020); Draganov et al. (2013); Welch (1967).
- `tools/put/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/pwd/`: its header reads `Provenance: original work`; its tool.toml cites Fomel (2002); Claerbout (1992).
- `tools/pwsmooth/`: its header reads `Provenance: original work`; its tool.toml cites Fomel (2002); Liu, Fomel and Liu (2010).
- `tools/quantile/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/raytomo/`: its header reads `Provenance: original work`; its tool.toml cites Magrini et al. (2022); Boschi and Dziewonski (1999); Paige and Saunders (1982); Hansen (1992); Castellanos et al. (2002).
- `tools/resamp/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/reverse/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/rotate/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/scale/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/slant/`: its header reads `Provenance: original work`; its tool.toml cites Stoffa et al. (1981).
- `tools/smooth/`: its header reads `Provenance: original work` (it read `implements RSF v1` until 2026-10-12, a mislabel: triangle smoothing is an algorithm, not the container format); its tool.toml cites Claerbout (2014).
- `tools/sort/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/spike/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/spray/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/stack/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/stretch/`: its header reads `Provenance: original work`; its tool.toml cites Stolt (1978).
- `tools/taper/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/threshold/`: its header reads `Provenance: original work`; its tool.toml cites Donoho (1995).
- `tools/transp/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/velan/`: its header reads `Provenance: original work`; its tool.toml cites Neidell and Taner (1971); Taner and Koehler (1969).
- `tools/wavelet/`: its header reads `Provenance: original work`; its tool.toml cites Ricker (1953); Ryan (1994).
- `tools/wiggle/`: its header reads `Provenance: original work`; its tool.toml cites no reference.
- `tools/window/`: its header reads `Provenance: implements RSF v1, see docs/specs/rsf-v1.md`; its tool.toml cites no reference.
- `tools/winselect/`: its header reads `Provenance: original work`; its tool.toml cites Girard (2019); Girard and Shragge (2020).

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
- consulted: 2026-09-08 (the summary); corrected 2026-10-20 11:06 MDT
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
             document now says, in each of the four places it made
             the claim, that we know of none and consulted none.
             Nothing in `src/`, `python/` or `tools/` derives from the
             document (no VTK writer exists in the tree); ADR 0022
             cites it only for VTK's array order.
- copied?:   no.
