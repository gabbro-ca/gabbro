# The passive suite: interferometry, dispersion, HVSR, and ANT

Updated 2026-09-26 10:44 MDT

Written 2026-09-10, on the maintainer's directive that the coming
phases address the passive-seismic processing he wrote in
`~/CWP_CTEAM`: ambient-noise interferometry, dispersion extraction
and picking, HVSR, and ambient-noise tomography (ANT). This
document is the scope map. The provenance audit that the phase 7
handoff already requires (sect. 2, "The CWP_CTEAM question") is a
separate deliverable; nothing in this document waives it.

## TL;DR

- The passive suite is **committed scope**, not an option on a
  list. It lands as a phase 7 work stream (alongside the wave and
  imaging kernels, sharing the CUDA-backend and repo-layout
  decisions) with its tutorial chain as a phase 8 reproducible
  example.
- The maintainer's ruling of 2026-09-10: the `CWP_CTEAM` tree is
  his center's unpublished code, largely his own authorship, and
  gabbro may pull from it without the m8r-taint concern that bars
  Madagascar's own source.
- A spot check found two files carrying University of Texas at
  Austin copyright headers (Madagascar's copyright line, GPL),
  `agirard/Mbeamsteer_cpu.c` (2008) and `agirard/Mdeburst_omp.c`
  (2004). The maintainer's attestation of 2026-09-11 reads those
  as pasted header boilerplate on code he wrote from scratch
  (sect. 1), so the expected outcome is corrected headers, not
  barred files; the per-file walkthrough at audit time confirms
  each one. The audit stays first either way.
- Recommended landing: single-purpose CPU programs become core
  registry tools through `tool.toml` and codegen, the pattern the
  56 existing tools set; the GPU kernels ride phase 7's CUDA
  work in whatever repo layout that phase settles.

## 1. The ruling and its limits

The maintainer's directive (2026-09-10, recorded here so it binds
like the other standing rulings): the codes in `~/CWP_CTEAM` are
not published, so gabbro can pull from them without worrying
about m8r. Read as: his own unpublished authorship is his to
relicense under Apache-2.0, and reading it does not breach the
clean room the way reading Madagascar source would.

The maintainer's attestation of 2026-09-11, which sets the
audit's expectations without replacing it (his words: "we will
need to go through each one when it is time"): he wrote these
programs from scratch during his PhD at the University of
Western Australia, while learning C, CUDA, and python; the UT
Austin copyright headers (dated 2004 and 2008, predating that
work) were copied in as boilerplate with the standard header
block, not inherited from copied source. So the default reading
per file is case B: the notice is wrong, the code is his, the
audit corrects the header and records the attestation. He
expects the same holds for the `jshragge/`, `yidan/`, and
`MadeleineP/` directories. One algorithm-level note, **pinned
2026-09-14 from the thesis rather than guessed**: the deburst
method is L1 IRLS debursting after Claerbout, J.F. (2014),
*Geophysical Image Estimation by Example*, LULU Press, as applied
to ambient data in Girard (2019) ch. 3 and Girard and Shragge
(2020). Note the title: it is not the earlier GEE, which this
document previously named. A published textbook is a permitted
source (CLEANROOM.md sect. 2), so that derivation is clean with a
citation, and the full provenance line is in
`docs/design/cwp-cteam-audit.md` under the chapter map.

Four limits, all discovered in the first hour of looking, all
resolved by the audit the handoff already requires:

1. **Some files carry m8r headers.** The UT Austin copyright
   header is Madagascar's. Found so far:
   `agirard/Mbeamsteer_cpu.c`, `agirard/Mdeburst_omp.c` (and
   likely their siblings `Mdeburst_parallel.c`, `Mdeburst2.c`,
   etc.). Per the attestation above, the expected resolution is
   a corrected header, but the walkthrough decides file by
   file: a notice does not create ownership, and provenance is
   what actually happened. Any file the walkthrough shows did
   start life as a copy of m8r source stays out, and its
   capability (beam steering, IRLS burst removal) comes in as a
   clean-room reimplementation from the literature, per the
   standing rule. The audit greps the whole tree for such
   headers either way.
2. **Not every directory is the maintainer's.** The tree has
   per-author directories (`jshragge/`, `yidan/`, `hsethi/`,
   `MadeleineP/`, `coren/`, and others). Unpublished does not
   mean unowned; anything pulled from another author's directory
   needs that author's consent on record, and the case B
   attestation for those files is each author's to give, not
   the maintainer's to give for them. Phase 7's interest is
   almost entirely in `agirard/`, `utils/`, `claude/`, and
   `hvsr/`, which keeps this small.
3. **`hvsr/` has an upstream.** It is a C/CUDA port of the IDL
   workflow released by O'Connell (2026, Zenodo,
   doi:10.5281/zenodo.19929263), companion to O'Connell and
   Girard (2026), *Seismica* 5(2),
   doi:10.26443/seismica.v5i2.3013, published 2026-09-10. The port is the
   maintainer's, the algorithm's provenance is the Zenodo
   release: check its license, record the derivation in the
   provenance header, keep the attribution.
4. **Vendored third-party blobs never cross.** `hsethi/nvshmem_0.3.0`
   and anything like it is upstream software, not center code.

Everything that does cross gets a CLEANROOM.md sect. 3 header:
`original work.` for the maintainer's own programs (he is a
gabbro author, so his relicensed code is original work of the
authors), `derived from <upstream>, <license>` with a
`third_party` manifest for the O'Connell-derived HVSR core.

One more record the audit keeps: authorship offers for the
Seismica software report (drafted in `~/gabbro_pub`, outside
this repo). The maintainer's rule of 2026-09-11, **amended
2026-09-14, see `docs/design/cwp-cteam-audit.md` under
Authorship**: an authorship offer follows every provenance header
that names an external upstream author, and an `Algorithm:`
citation only where that author's unpublished code was available
to us; offers are opt-in, and a declined offer
becomes an acknowledgment. Author ordering: direct committers
first, by lines added; ported-from authors after, ordered among
themselves by the line count of the gabbro tools whose
provenance names them. Relicensing consent (limit 2 above) and
the authorship offer are separate questions asked in the same
conversation, so the audit records both per upstream author:
consent given, offer made, offer's answer. This covers the
`hvsr/` O'Connell derivation and any port credited to another
center author.

The walkthrough's format, settled 2026-09-13 alongside the
repo-layout decision (ADR 0014): fully live, the maintainer
attesting file by file in the session. The order of operations
protects the clean room: the header grep over the whole tree runs
first, and a file it flags stays unread by the agent until the
maintainer's attestation for that file is on record; only then is
the file opened and its row of the audit table written.

## 2. Inventory

By workflow stage, which is also the ANT chain in order. Names
are the m8r program names in the tree; gabbro names drop the
`sf` convention and follow the registry's.

**QC and preprocessing** (continuous data hygiene before
correlation):

- burst-noise removal (the `deburst` family; IRLS, algorithm
  from Claerbout's GEE via Girard and Shragge 2020, headers
  resolved per sect. 1)
- window statistics and masking: `Mmeanmask`, `Mmedianmask`,
  `Mpercmask`, `Mrmsmute3`
- window selection and compaction: `Mselectdata` (1/2/3),
  `Mstripzeros`, `Mpsdsqueeze` (PSD all-zero-window removal)

**Interferometry core** (the compute-heavy center):

- CPU cross-correlation: `Mxcorr_dev`, `Mxcorr_rms_3d`,
  `Mxcorr_rms_dev`. **Corrected 2026-09-14:** `MexCorr` and
  `MexCorr3D` were listed here and do not belong. Both declare
  "Correlate PS and wavefields with lags" and correlate P and S
  wavefields over lags in $x$, $z$, and $t$ around selected
  points, which is an extended imaging condition for elastic
  imaging, not ambient-noise interferometry. They are phase 11
  work. See `docs/design/cwp-cteam-audit.md`, the xcorr line.
- GPU cross-correlation (`claude/`, `agirard/`): the
  `Mxcorr3_gpu` line (v3 through v8 plus `_opt` and `_auto`),
  `MxcorrRT_gpu` (v2 through v7), `Mxcorr_multicomp_gpu`,
  `Mxcorr_allcomp_gpu`, `Mxcorr_allcomp_rms_gpu`,
  `Mxcorr_all4obncomp_gpu`, `Mxcorr_ellipticity`. The audit
  picks the surviving variant per family; the version ladders
  are development history, not eight tools.
- correlation post-processing: `Mxcorr_exclude` (station
  exclusion), `Mxcorr_offset_gather` (master-indexed to
  offset-gather reorganization), `Mxcorr_spatial_interp`

**Dispersion extraction and picking**:

- panel transforms: `Mdispersion`, `Mdispersion_bp`,
  `MdispersionCL` (f-x panels to phase-velocity panels)
- pickers: `Mpickdisp` (Rayleigh from xcorr volumes),
  `Mpairwise_dispersion` (Q-score / HVSR-informed Viterbi),
  `Mheatmap_dispersion` (cosine-kernel heatmap), `Mzcdisp`
  (zero-crossing), `Mbessel_disp` and `Mbesselpick`
  (Bessel-function phase velocity, the SPAC route)

**Array methods**: beam steering (`Mbeamsteer_cpu`,
`Mbeamsteer_uwa`; headers resolved per sect. 1).

**HVSR** (`hvsr/`): multitaper H/V spectral ratio with per-window
STA/LTA rejection and log-mean stacking; OpenMP CPU and CUDA
GPU implementations plus a percentile-envelope helper; has its
own user manual and workflow report in `hvsr/doc/`.

**Tomography**: `Msraytomofd`, 2-D straight-ray traveltime
tomography with Laplacian-smoothed CGLS. This is the inversion
step that turns dispersion picks into velocity maps, i.e. the
"T" in ANT.

## 3. Where it lands

Recommendation, to settle with the maintainer at the same sitting
as the phase 7 repo-layout decision:

- **CPU single-purpose programs become core registry tools**:
  the QC chain, CPU xcorr, the correlation post-processing, the
  dispersion transforms and pickers, HVSR CPU, and the
  straight-ray tomography. They are exactly the shape of the 56
  existing tools (stdin to stdout, one job each, no new
  dependencies) and belong in `tool.toml` with codegen, specs,
  and executable examples like everything else.

  *Amended 2026-09-26 10:44 MDT: HVSR did not land in the core. Its cpu path
  went to `gabbro-passive` with its cuda one (hvsr spec D1, ruled
  2026-09-16; ADR 0038), found by the ADR backfill of 2026-09-26.*
- **GPU kernels ride phase 7's CUDA decisions.** The xcorr and
  HVSR CUDA code shares the backend, build, and cluster story
  of the wave kernels. If the wave/image split holds, the
  natural home is a third sibling (`gabbro-passive`; reserve
  the PyPI name per ADR 0002 before scaffolding), but a shared
  CUDA home inside `gabbro-wave` is defensible; decide once,
  with the repo-layout question.
- **The m8r API layer is rewritten in the port regardless.**
  These programs call `rsf.h`; the port replaces that with
  `libgb` (or the python seam) line for line, so what crosses
  is the algorithm and its provenance header, never a
  compilable copy.

Ordering inside phase 7: the audit first (unchanged from the
handoff), then the CPU tools can start immediately (they need no
GPU and no new repo), and the GPU ports slot in when the CUDA
backend work starts for the wave kernels. Nothing here blocks
the FD-kernel line of work and nothing in it is blocked by the
imaging test model.

## 4. Verification

The spec-before-code rule applies per tool. The anchors:

- **xcorr**: against a numpy/scipy reference correlation on
  fixtures, exact-tolerance; CPU/GPU agreement gated the same
  way the wave kernels gate it (state the tolerance in the
  spec; the GPU path is float32).
- **dispersion transforms**: an analytic single-mode synthetic
  with a known phase-velocity curve, recovered to spec'd
  tolerance; the Bessel route against the closed form.
- **tomography**: a checkerboard test, plus recovery of a known
  two-layer synthetic.
- **HVSR**: CPU/GPU agreement, and reproduction of a figure
  from the O'Connell and Girard (2026) workflow (the report in
  `hvsr/doc/` names the figures; the maintainer is a coauthor
  and can supply the data).
- **The chain**: continuous data from one of the maintainer's
  open datasets (the standing test-data ruling: continuous and
  ambient/passive focus, black-box in scratch, commit nothing)
  runs QC, correlation, stacking, dispersion, picking, and
  tomography end to end under the flow engine, producing a
  velocity map. That chain, written as a flow, is the phase 8
  reproducible example for passive processing.

## 5. What this changes in the plan

- PLAN.md's phase 7 entry now names the passive suite and its
  chain exit; this document is the referenced scope map.
- The phase 7 handoff's standing rulings now carry the
  2026-09-10 directive, and its CWP_CTEAM decision bullet
  points here.
- Phase 8 gains one named example (the ANT chain) inside its
  existing "ten or more reproducible examples" budget; no
  wording change needed there.
