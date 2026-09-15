# Phase 7 handoff

> **Status, 2026-09-13: partly superseded by ADR 0015.** This
> document was written at the close of phase 6, when phase 7 was
> the heavy-kernel phase. Phase 7 is now the passive suite and its
> GPU kernels; the wave, RTM, and ETRI work moved to phase 11,
> after 1.0.
>
> What still binds: sect. 1's standing rulings, sect. 3's
> verification battery, and sect. 4's rules, all unchanged.
> Sect. 2's repo-layout question is settled by ADR 0014, and its
> test-model question by `docs/design/overthrust-model-pin.md`.
> The CWP_CTEAM audit requirement is not merely still live, it is
> now the critical path.
>
> What has moved to phase 11: sect. 2's FD/RTM framing and exit,
> and steps 2, 3, 4, 6, and 7 of sect. 5's suggested order. Step
> 1 (the audit) and step 5 (the passive CPU tools) are phase 7,
> and the GPU correlators join them. A replacement handoff is
> written when phase 7 opens.
>
> One consequence sect. 1's imaging ruling does not anticipate:
> the `CWP_CTEAM` ETRI code declares itself a derivative of
> Madagascar's `efdtri3d`, so it cannot be imported and must be
> reimplemented from the literature.

The prompt for whoever runs phase 7, human or agent: paste or read
this first. Written 2026-09-08 at the close of phase 6
(`docs/phase-6-review.md` is that gate's packet; its sect. 8 is the
gate's record and its rulings bind this phase). Read `PLAN.md`
sect. 5.4 Tier 3, sect. 8's phase 7 entry, and `CLEANROOM.md`,
then the review's sect. 8, before touching anything. The number
rules of the phase 5 handoff's sect. 4 and everything phase 6
added still bind every line of code here.

## 1. Where things stand

Phases 0 through 6 are gated. What exists: `libgb` and the pure
python reader-writer pair held to each other by the crosscheck; 56
tools generated from `tool.toml` through `scripts/codegen.py`; the
flow engine with its local pool and the full SLURM ladder; the
formats layer (`gabbro.io.segy` rev 0/1/2, `gabbro.io.su`, the
Zarr v3 ChunkStore, one `convert` with the pair named, `gbin`
reading stores); and `gabbro.plot` with `gbgrey`, `gbwiggle`,
`gbgraph`. The python seam (`gbcli_python_tool`,
`gbcli_exec_python`, `gbcli_run_python` in `src/cli`) is how a
registry tool hands work to the python package.

Standing rulings that shape this phase:

- **Imaging's shape is set** (the reviewer's ruling of
  2026-09-06): basically RTM and ETRI in the separate wave
  packages, plus maybe a small core kirchhoff; stolt,
  phaseshift/gazdag, full kirmig, and radon proper are options on
  the list, not commitments.
- **Test data direction** (2026-09-08): the reviewer's own open
  datasets are the corpus going forward, with a focus on
  continuous and ambient/passive data; ask him for paths, use
  them black-box in scratch, commit nothing. Every real file so
  far has improved a spec; expect that and welcome it.
- **PyVista / 3D plotting** slots in around this phase as a
  `plot3d` optional extra when wanted; the reviewer has a line
  open to the PyVista author (his read: PyVista already has what
  is needed) and will supply material. The no-window rule applies
  to 3D too.
- **The passive suite is committed scope** (the maintainer's
  directive of 2026-09-10): the interferometry, dispersion,
  HVSR, and ANT programs in `~/CWP_CTEAM` come into this phase,
  with the chain as a phase 8 example.
  `docs/design/passive-suite.md` is the scope map, the ruling's
  limits, and the verification anchors. His ruling: the tree is
  unpublished and his own, so pulling from it is not an m8r
  concern. A spot check found UT Austin (m8r) headers on at
  least two files; his attestation of 2026-09-11 reads those as
  pasted boilerplate on from-scratch code from his UWA PhD, so
  the expected fix is corrected headers, confirmed file by file
  when the audit below runs.
- **Local GPU execution is a requirement, not an option** (the
  maintainer's directive of 2026-09-13): the kernels are
  gpu-bound, not scheduler-bound. A GPU tool runs on any machine
  with a card through the local pool (a linux workstation;
  windows via WSL2 CUDA passthrough) and never assumes SLURM.
  Design consequences: a device story at the `tool.toml` level
  (auto-detect with cpu fallback), a gpu-weighted resource in
  the pool's admission alongside the cpu-weighted one (PLAN
  sect. 6.5), and the cpu/gpu agreement gate runnable on any
  gpu workstation, not only the cluster. A GPU tool that falls
  back to cpu says so on stderr, once per run, with the reason
  (no device found, not a cuda build); a silent fallback is a
  bug. Macs have no CUDA path and run the cpu twin the
  agreement gate already mandates; metal kernels are a
  cherry-on-top option if ever wanted, never promised and
  never blocking.

## 2. The shape of the work

PLAN's phase 7 is the heavy kernels, in **separate repositories**
(`gabbro-wave`, `gabbro-image`; PyPI names already reserved,
ADR 0002 is the naming rule): 2D/3D acoustic and elastic FD
modeling with absorbing boundaries, then RTM (and ETRI per the
ruling above), CUDA backends, MPI domain decomposition where
warranted. **Exit (PLAN):** RTM on the SEG/EAGE Overthrust
model meets the imaging criterion of
`docs/design/overthrust-model-pin.md`; the GPU kernel reaches 60
percent of roofline on an A100/H100; CPU and GPU agree to rtol
1e-4.

Decisions to settle WITH the maintainer before scaffolding, not
after:

- **Repo creation and layout**: new repos under `gabbro-ca`, what
  they depend on (the core as a released wheel or a git pin), and
  whether the tool registry pattern is exported or re-instantiated
  per package.
- **The CWP_CTEAM question**: the maintainer intends to import
  much or all of `~/CWP_CTEAM` (his center's CUDA code) after a
  license and provenance audit. That audit is this phase's
  su-license-audit analog: do it first, record it in
  `docs/design/`, and nothing crosses until it is written down
  (`CLEANROOM.md` sect. 3 forms apply; his own authorship
  simplifies but does not waive the provenance record). The
  scope of what comes across, and the known audit landmines
  (m8r-headered files, other authors' directories, the HVSR
  upstream, vendored blobs), are in
  `docs/design/passive-suite.md`.
- **Where the test model comes from**: SETTLED 2026-09-13. The
  maintainer replaced Marmousi with the SEG/EAGE Overthrust
  model, and its source and hashes are pinned in
  `docs/design/overthrust-model-pin.md`. Public mirrors rot: the
  canonical AWS bucket the SEG wiki names now 403s on every key,
  exactly as the dead Teapot/Stratton buckets did in phase 6.
  The one open item is the exit criterion, which no longer reads
  against a model that has no canonical published image.

## 3. The verification battery

The phase 6 packet's sect. 2 list stands (with `make segy` and
`make plot` in it and the registry counts at 56); whatever gates
this phase adds land in ci with the first kernel commit, per the
build-the-gate-first rule. FD kernels verify against analytic
solutions (a homogeneous-medium Green's function, a reflection
coefficient against the closed form) before any image is trusted;
CPU/GPU agreement is a gate, not a demo. Two machines as always,
and the GPU half needs Wendian (or wherever the A100s are), so
coordinate with the maintainer's cluster access.

## 4. Rules this project enforces, learned the hard way

Everything in the phase 5 and 6 handoffs' sect. 4 still binds
(numbers through the formatter, no FFTW ever, algorithms from the
literature never from `sf*` source, refuse before writing, a tool
without an executable example does not merge, worktree per
session, merge from the integration checkout). Phase 6 adds its
own, to respect from day one:

- **Write the spec before the code, then let real data veto it.**
  The segy spec was corrected three times by two real files, each
  veto recorded in the spec with its date and reason. A kernel's
  spec is its verification plan: the analytic case, the tolerance,
  and the published figure it must reproduce, written first.
- **A revision or vendor field is interpreted only when declared,
  carried always.** The general form: never let optional metadata
  steer structure unless the file claims the convention; never
  drop bytes you did not understand.
- **A numpy scalar's `astype` with a byte order is a silent
  no-op.** Byte-order conversions go through arrays or
  `struct.pack`. Fixtures must include nonzero bytes in every
  field a test claims to cover; zeros cannot catch endian bugs.
- **Optional dependencies stay optional**: only the module that
  needs them imports them (zarr, matplotlib are the pattern), the
  suite skips out loud without them, and ci installs them so
  nothing skips there.

## 5. Suggested order of work

1. **The repo/layout decision and the CWP_CTEAM audit**, with the
   maintainer, before any kernel code exists.
2. **2D acoustic FD** in `gabbro-wave`, against the homogeneous
   Green's function, with the ci gate landing alongside.
3. **Absorbing boundaries**, held to a reflection-coefficient
   measurement, then **3D acoustic**, then **elastic**.
4. **RTM** in `gabbro-image` on Overthrust, the imaging exit of
   `docs/design/overthrust-model-pin.md`.
5. **The passive CPU tools** (after the audit; they need no GPU
   and no new repo): the QC chain, cross-correlation, dispersion
   transforms and pickers, HVSR, straight-ray tomography, each
   through `tool.toml` with the verification anchors of
   `docs/design/passive-suite.md` sect. 4. This line of work is
   independent of the FD kernels; interleave freely.
6. **CUDA backends** (after the audit; the roofline exit), CPU/GPU
   agreement gated in ci wherever a GPU runner exists, locally
   otherwise. The GPU correlators and HVSR port land here, in
   whatever repo the layout decision picked.
7. **ETRI** per the imaging ruling, shaped with the maintainer.
8. Carried follow-ups, whenever their triggers fire: the real-IBM
   spot-check (phase 6 review sect. 8.1) on the first format-1
   line at hand; the Wendian battery when the cluster returns;
   pet-peeve 18 when the slurm findings land; `--cas` on a flow
   that needs it; rev 2 additional trace headers and trailers on
   a real file; `plot3d` when the PyVista material arrives.

Known debt, do not fix unprompted: everything the phase 6 review's
sect. 6 lists.
