# Phase 7 handoff: the passive and GPU phase

The prompt for whoever runs phase 7, human or agent: paste or read
this first. Written 2026-09-14, the day the phase opened. It
replaces the handoff written at the close of phase 6, which was
shaped around the FD/RTM work that ADR 0015 moved to phase 11; git
history holds that version, and everything it carried forward
still binds where restated here.

Read before touching anything: PLAN.md sect. 5.4 Tier 3 and
sect. 8's phase 7 entry, ADR 0014 (repos), ADR 0015 (the phase
split and this phase's exit), ADR 0016 (package family), ADR 0017
(CC-BY-4.0), `CLEANROOM.md`, `docs/design/passive-suite.md` (the
scope map), `docs/design/cwp-cteam-audit.md` (the audit, complete
for this phase), and `docs/phase-6-review.md` sect. 8, whose
rulings bind. The number rules of the phase 5 handoff's sect. 4
and everything phase 6 added still bind every line of code here.

## 1. Where things stand

Phases 0 through 6 are gated. What exists: `libgb` and the pure
python reader-writer pair held to each other by the crosscheck; 56
tools generated from `tool.toml` through `scripts/codegen.py`; the
flow engine with its local pool and the full SLURM ladder; the
formats layer (segy rev 0/1/2, su, the Zarr v3 ChunkStore); and
`gabbro.plot`. The python seam (`gbcli_python_tool`,
`gbcli_exec_python`, `gbcli_run_python` in `src/cli`) is how a
registry tool hands work to the python package.

**The CWP_CTEAM audit is complete for everything phase 7 names**
(2026-09-14). The controlling facts, so nobody re-derives them:

- **Every stream took the literature route.** No code crosses
  from `~/CWP_CTEAM` except the HVSR core; everything else is
  reimplemented from published papers and theses and cites them.
  The exact `Algorithm:` lines are pinned in the audit (QC chain,
  xcorr, ANT, beamsteer, PSD); use them verbatim.
- **`hvsr/` is the one `derived from`**: O'Connell (2026), Zenodo,
  CC-BY-4.0, admitted by ADR 0017 with its three qualifications.
  Port needs `third_party/hvsr/MANIFEST.toml` and the attribution
  in the source header, and collapses the CPU/GPU copy-paste
  twins into one core with two backends.
- **Flagged files stay unread.** The audit's sect. 1 rule flags
  declared m8r derivatives and headerless `M*.c` including
  `rsf.h`. The flagged files (`jihyun/`, `cameron/`, the three in
  `ifdgfield/`, `agirard/Mdeburst_omp.c`, `Mbeamsteer_cpu.c`, and
  all of `adesh/`, `MadeleineP/`, most of `cwp_gpu/`) are
  bypassed by the literature route and never need to be opened.
  Do not open them.
- **Copyright notices in that tree are not evidence** of dates,
  ownership, or order (standing ruling 2026-09-14). Attestation
  only.
- The authorship offers (O'Connell, Young, Pandey, Pels, Davis,
  Oren, Powell, and possibly the Garvey TLE authors) are the
  maintainer's to send; they block no code.

Standing rulings that shape this phase, carried forward:

- **Test data** (2026-09-08): the maintainer's own open datasets,
  continuous and ambient/passive focus; black-box in scratch,
  commit nothing. Every real file so far has improved a spec;
  expect that and welcome it. The ANT prototype's II.COCO and
  II.KAPI GSN example is already open and working; Lalor Lake is
  probably closed (ask, expect no).
- **Local GPU execution is a requirement, not an option**
  (2026-09-13): the kernels are gpu-bound, not scheduler-bound. A
  GPU tool runs on any machine with a card through the local pool
  and never assumes SLURM. Design consequences: a device story at
  the `tool.toml` level (auto-detect with cpu fallback), a
  gpu-weighted resource in the pool's admission alongside the
  cpu-weighted one (PLAN sect. 6.5), and the cpu/gpu agreement
  gate runnable on any gpu workstation. A GPU tool that falls
  back to cpu says so on stderr, once per run, with the reason; a
  silent fallback is a bug. Macs run the cpu twin; metal is a
  cherry-on-top option, never promised and never blocking.
- **CUDA toolchain is pinned to the 12.x line**
  (`docs/design/cuda-toolchain-pin.md`); the runner has 12.9 and
  `nvcc` on its pinned `.path` since 2026-09-14.
- **PyVista / 3D plotting** slots in as a `plot3d` optional extra
  when the maintainer supplies material. The no-window rule
  applies to 3D too.

## 2. The shape of the work

Two landing zones, per ADR 0014 and `passive-suite.md` sect. 3:

- **CPU single-purpose programs are core registry tools** through
  `tool.toml` and codegen, like the 56 before them: the QC chain
  (deburst, masks, window selection, PSD), correlation
  post-processing, dispersion transforms and pickers, HVSR CPU,
  beam steering, and straight-ray tomography. **One exception,
  ruled 2026-09-14: the ambient correlator lives wholly in
  `gabbro-passive`, cpu backend included** (one tool, two
  backends, per its spec `docs/specs/xcorr-v1.md` there); its
  cpu path is the agreement reference, never a separate core
  tool.
- **GPU kernels land in `gabbro-passive`**, the first sibling
  repo, scaffolded now (PyPI name already reserved and held).
  Core pinned at a tagged commit; ci checks out the core at the
  pin and runs the core's gates and codegen against the sibling
  tree; no script copies. The org runners serve it as-is.

The centerpiece is **one correlator, not a ladder.** The audit's
target design (the maintainer's directive of 2026-09-14, "The
xcorr line, continued"): component count $n \in \lbrace 1,3,4\rbrace$
inferred from the number of inputs, $n^2$ outputs, optional
per-pair rotation for $n \ge 3$, multi-GPU unconditional,
Hermitian symmetry exploited only where it is exact (same-file
inputs, `decon` off, diagonal blocks; the audit's sign-rule
section is the reference), and the RMS convergence diagnostic and
ellipticity consumer as options riding the same core. Making
multi-GPU and symmetry work together is the one thing the
reimplementation adds over the tree; the two candidate
partitionings are in the audit and the spec picks one.

FFT note: the tree's programs lean on FFTW, which is banned.
Everything here builds on gabbro's own FFT (PocketFFT path); the
NUFFT the nonuniform dispersion work needs is self-contained
Gaussian gridding over a standard FFT (Greengard and Lee 2004).
The ANT work must not touch obspy (LGPL); it is written against
gabbro's own IO from the start.

## 3. Exit (ADR 0015)

The ambient-noise chain (QC, correlation, stacking, dispersion,
picking, tomography) runs end to end under the flow engine on an
open continuous dataset and produces a velocity map; CPU and GPU
cross-correlation agree to a tolerance stated in the spec; and
the GPU correlator meets a roofline target stated per kernel
class, measured against the correlator as built, not phase 11's
FD number.

## 4. The verification battery

The phase 6 packet's sect. 2 list stands (registry counts at 67
since the chain tools landed on 2026-09-17, 60 after the QC chain
on 2026-09-16, 56 before it; `make segy` and `make plot` in it); whatever gates this phase
adds land in ci with the first kernel commit, per the
build-the-gate-first rule. The per-tool anchors are
`passive-suite.md` sect. 4: numpy/scipy reference correlation at
exact tolerance; an analytic single-mode synthetic for the
dispersion transforms; the Bessel route against the closed form;
a checkerboard and a two-layer recovery for tomography; cpu/gpu
agreement plus an O'Connell and Girard figure reproduction for
HVSR. Two machines as always. Agreement gates run on the local
RTX 4000 (8 GB, compute 7.5, adequate for windowed correlation);
roofline numbers need Wendian or wherever the A100s are, so
coordinate with the maintainer's cluster access.

## 5. Rules this project enforces, learned the hard way

Everything in the phase 5 and 6 handoffs' sect. 4 still binds
(numbers through the formatter, no FFTW ever, algorithms from the
literature never from `sf*` source, refuse before writing, a tool
without an executable example does not merge, worktree per
session, merge from the integration checkout, spec before code
with real data holding the veto, optional dependencies stay
optional, byte-order conversions never through numpy scalar
`astype`). This phase adds:

- **The audit is the provenance record; do not re-litigate it.**
  Ported capability cites the pinned `Algorithm:` lines. A file
  the audit flagged stays unread even if reading it would be
  convenient.
- **A GPU tool is a CPU tool with a fast path.** The cpu twin is
  not a demo; it is the reference the agreement gate holds the
  kernel to, and the fallback every machine without a card runs.
- **Symmetry shortcuts only where the math says they are exact.**
  The involution pairs $(i,j,A,B)$ with $(j,i,B,A)$; RT and TR
  at the same index differ in real data and that difference is
  signal. Deconvolution breaks the symmetry outright. The audit's
  correction section is the reference; do not "fix" asymmetry.

## 6. Suggested order of work

1. **Scaffold `gabbro-passive`** (ADR 0014 shape: core pin,
   gates from the core checkout, runner labels), and write the
   two cross-cutting specs first: the `tool.toml` device story
   and the pool's gpu-weighted admission. Both are core changes;
   both land before the first kernel.
2. **The correlator**, GPU first per the maintainer's directive
   of 2026-09-13: spec (the six requirements, the partitioning
   choice, the tolerance), then the CPU reference, then the CUDA
   kernel, with the agreement gate in ci from the first commit.
3. **The QC chain CPU tools** in the core, from Girard (2019)
   ch. 3: masks, window selection, deburst (time and frequency),
   PSD. Independent of the GPU line; interleave freely.
4. **Dispersion transforms and pickers**, then **HVSR** (one
   core, two backends, the manifest and attribution per ADR
   0017), then **beam steering** (Cole 1995).
5. **ANT**: two-station picking from Magrini's papers against
   gabbro IO (no obspy), and the straight-ray tomography tool.
6. **The chain as a flow** on an open dataset (the GSN pair is
   the working candidate), ending in the velocity map. That flow
   is phase 8's reproducible example, so write it as one. Written
   2026-09-17 as `gabbro-passive/examples/wa_dnr/` against the WA
   DNR cubes (`docs/design/wa-dnr-reproduction.md`); the plan
   review `docs/phase-7-plan-review.md` says what it changed and
   what still closes the phase.
7. Carried follow-ups, whenever their triggers fire: the real-IBM
   spot-check on the first format-1 line at hand; the Wendian
   battery when the cluster returns; pet-peeve 18 when the slurm
   findings land; `--cas` on a flow that needs it; rev 2
   additional trace headers on a real file; `plot3d` when the
   PyVista material arrives.

Open items that are the maintainer's, not blockers: the
authorship offers (`docs/design/authorship-offers.md` is the
running list, keep its status column current); the Garvey TLE
citation when it appears; Pandey thesis number and Kastle (2016)
volume/pages pinned when those headers are written. Ruled
2026-09-14: **I-FDG is deferred to a later phase** while in
active development, and Davis and others (2026) leaves phase 7's
anchor set with it; do not spec against it. **Lalor Lake is
reported open** under the Targeted Geoscience Initiative via
GEOSCAN (multi-terabyte, request-based transfer); confirm the
record holds the continuous ambient volume and its license terms
before any gate leans on it, per the audit's ledger item 7.

Known debt, do not fix unprompted: everything the phase 6
review's sect. 6 lists.
