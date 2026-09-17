# Phase 7 against the plan: what moved, and whether the track is good

**Status: review draft, 2026-09-17**, written at the maintainer's
standing request ("after phase 7, check the plan and address any
things we have modified from the plan and make sure we are not only
on track but on a good track, even if it means a changed one").
Phase 7 is not closed; sect. 6 says what closes it. **Ruled
2026-09-17:** the amendments of sect. 4 accepted as written and
applied to PLAN.md, D-hash accepted (stat-only, built), tomography
D7 and two-station D7 accepted (sect. 5).

Read with: PLAN.md sects. 3, 5.4, 6.4, 8, and 10; ADR 0014, 0015,
0016, 0017; `docs/phase-7-handoff.md`; `docs/design/passive-suite.md`;
`docs/design/cwp-cteam-audit.md`; `docs/design/wa-dnr-reproduction.md`.

## 1. Where phase 7 stands against its exit

ADR 0015's exit has three clauses.

| clause | state | evidence |
|---|---|---|
| the ambient-noise chain runs end to end under the flow engine on an open continuous dataset and produces a velocity map | **met on real data in scratch, not on open data** | every stage is a tool (QC chain, `xcorr`, `offgather`, `dispersion`, `pickpanel`, `pickdisp`, `raytomo`); the flow (`gabbro-passive/examples/wa_dnr`, 119 tasks, no-op on rerun) ran on the WA DNR subset on Wendian through to a velocity map on 2026-09-17 (`wa-dnr-reproduction.md` sect. 6); the cubes are not open (item 4 below) |
| CPU and GPU cross-correlation agree to a tolerance stated in the spec | **met** | `xcorr-v1.md` A1 to A7, `make agreement` on the runner and on Wendian |
| the GPU correlator meets a roofline target stated per kernel class, measured for the correlator as built | **met** | 70 percent of the measured memory roofline at three shapes, cleared on a V100 and an RTX 4000 (`docs/roofline/`, 2026-09-15) |

Registry: 67 core tools (56 at the phase opening). Sibling
`gabbro-passive`: `xcorr`, `hvsr`, `ellipticity`, cpu and cuda
backends, the core pinned, ci green on both repos at the time of
writing.

## 2. What we changed from the plan, and why

In the order the maintainer should care.

1. **HVSR lives wholly in `gabbro-passive`, cpu backend included.**
   PLAN sect. 5.4 and `passive-suite.md` sect. 3 put "HVSR CPU" in
   the core. Ruled 2026-09-16 (hvsr spec D1, surface-wave D5): a tool
   with a GPU backend is one tool with two backends, and its cpu path
   is the agreement reference, never a separate core tool. The
   correlator got the same ruling on 2026-09-14. The rule is now
   general and the plan's sentence is wrong twice. **Amend sect. 5.4:**
   "A passive program with a GPU backend lands wholly in
   `gabbro-passive`, its cpu path included, as one tool with two
   backends; a program with no GPU backend is a core registry tool."

2. **Two core tools run through the python seam, not in C.**
   `pickdisp` and `raytomo` are registry tools whose C shim hands
   the work to `gabbro.passive.<module>` (numpy only). PLAN sect. 5
   assumes a C tool behind every `tool.toml`; the seam is phase 6's
   and the plan never named the rule for when it is the right
   choice. What decided it here: `pickdisp` tier 2 is a translation
   of a MIT library (seislib, `third_party/seislib`) whose value is
   in staying close to the original, and `raytomo` is sparse linear
   algebra where C buys nothing. Both carry the same gates as every
   tool (examples, anchors, docs, count). **Amend sect. 5.1:** the
   seam is a first-class tool kind; its rule is numpy-only at
   runtime, named outputs (no streaming), and the same gates.

3. **Provenance widened by two permitted sources.** ADR 0017
   admits CC-BY-4.0 (the HVSR core, O'Connell 2026); the seislib
   translation is a `derived from` with a MIT manifest. PLAN
   sect. 3.2 lists the permitted sources of knowledge and does not
   name "a permissively licensed library, vendored by manifest, as
   the basis of a derived tool". The mechanism (`third_party/`,
   `check_third_party.py`, the `Provenance:` line) was already
   there; the plan text is behind it. **Amend sect. 3.2** with the
   sentence, and keep the rule that the audit's `Algorithm:` lines
   are used verbatim.

4. **The real dataset is the maintainer's own project, in scratch,
   not an open one.** The exit says "open continuous dataset". The
   WA DNR cubes are the strongest possible test of the passive line
   and D1 granted the scratch run; they are not redistributable
   today (WA DNR D2 open). The II.COCO and II.KAPI GSN pair is open
   and anchored `pickdisp`, but it is two stations: no map. So the
   exit as written cannot be met on open data until either WA DNR
   agrees to a subset or another open array is found. **Amend the
   phase 7 exit** to two sentences: "the chain runs end to end under
   the flow engine on a real continuous array dataset and produces
   a velocity map (recorded in the review packet with hashes and
   commands, data committed nowhere)" for phase 7, and "the same
   flow on an open dataset, nightly" as phase 8's first reproducible
   example, which is where PLAN sect. 8 already puts the nightly
   examples. The synthetic generator in the example directory keeps
   the flow runnable anywhere meanwhile.

5. **The flow engine changed twice inside a tool phase.** The
   gpu-weighted admission (planned, handoff sect. 1) and the
   named-input rule (unplanned, 2026-09-17: an input a parameter
   names stays off the positional list, found the moment a real
   chain was written). Both are small and gated. The lesson is the
   plan's own: the chain as a flow is the test the engine had not
   had, and it should come earlier in a phase, not last.

6. **Hashing at scale is the risk register's "High / High" line,
   and it showed up.** A trusted `fetch` of the three raw cubes
   reads all 373 GB once to fingerprint them (the engine follows an
   RSF header to its binary, correctly, so a binary edited behind a
   header can never read as current). At the cluster's 400 MB/s that
   is a quarter of an hour of planning before the first task, once
   per workdir. PLAN sect. 6.4's tiering and `--trust-inputs` were
   meant for exactly this, and `trust` today means "never rehashed
   after the first time", not "never read". **Decision for the
   maintainer (D-hash):** add a stat-only first fingerprint for
   trusted inputs (size, inode, mtime, the user having declared the
   data immutable), or accept the one-time read. Recommendation:
   add it, behind `fetch(..., trust='stat')`, and leave the default
   as it is; a wrong trust is the user's statement, as the docstring
   already says. **Ruled 2026-09-17: accepted.** `fetch(...,
   trust='stat')` and `gb plan --trust-by stat` digest path, size,
   and mtime and never read the file; content stays the default.

7. **The roofline site is a V100, not an A100/H100.** The plan
   wrote the A100 numbers for phase 11's stencils; ADR 0015 made
   the correlator's target its own, and the two cards measured are
   the ones the maintainer has. No amendment needed; the sentence
   "or wherever the A100s are" in the handoff can go.

8. **Tools that the plan did not list.** `eventmask`, `winselect`,
   `deburst`, `psd`, `dispersion`, `pickpanel`, `beamsteer`,
   `pickdisp`, `raytomo`, `detrend`, `offgather`: eleven tools in
   one phase, all single-purpose, all spec'd, all with executable
   examples and numpy anchors. This is the growth PLAN sect. 10
   worries about ("scope creep into 1000 tools") and it is the
   healthy kind: each came from a chain that needed it, and the
   chain was run. The tier list in sect. 5.4 does not name them;
   the registry and `docs/tools/index.md` are the source of truth,
   so the plan's tier list is descriptive of phases 2 to 5 only.
   **Amend sect. 5.4** with one line saying so.

9. **Small spec corrections made against real behaviour**, each
   recorded in its spec: deburst's time-domain iteration stalls
   (default `niter=1`); `eventmask`'s taper masks event-dominated
   window ends (D8, kept); `offgather`'s bin count reaches the bin
   `maxoff` rounds to; `pickdisp` tier 2's fallback can pick noise
   (D6, a quality floor still open). None changes the plan.

## 3. Are we on a good track

Yes, with the three course corrections below. The evidence for
"good" rather than merely "on": every tool of the chain came from a
spec, carries an independent numpy anchor, and was exercised by the
chain flow rather than in isolation; the audit held (nothing from
the tree crossed except the one admitted CC-BY core, and the
flagged files stayed shut); the GPU work has a measured target with
its measurement in the repo; and the sibling repo's ci runs the
core's gates unchanged. The project's centre of mass (passive,
continuous, the maintainer's own arrays) is exactly where ADR 0015
said it was, and the WA DNR reproduction is the proof: every stage
of a delivered contract product maps to a gabbro tool, and the
three that were missing took a day.

The corrections:

- **Write the chain flow before the last tool, not after.** The
  flow found an engine bug and a SEG-Y header trap in its first
  hour. Phase 11 should start its flow the day its first kernel
  lands.
- **Settle the exit's dataset wording now** (item 4), so the phase
  is closed against a criterion it can meet, and phase 8 inherits
  the open-data obligation explicitly.
- **Decide the trusted-input tier** (item 6) before the full WA DNR
  run, which fetches the same three cubes.

Nothing argues for re-deriving the plan. Its structure (legal
foundation, data layer, tools from `tool.toml`, the engine, sibling
repos for kernels) has survived seven phases and a re-scope without
a load-bearing change. What needs re-deriving is the phase 7 exit
sentence and three descriptive paragraphs, listed in sect. 4.

## 4. Proposed amendments to PLAN.md, verbatim

For the maintainer to accept, edit, or refuse; applied to PLAN.md
only after that.

- **Sect. 3.2, append:** "A permissively licensed library (MIT,
  BSD, Apache-2.0, CC-BY-4.0 per ADR 0017) may be the basis of a
  derived tool when vendored under `third_party/<name>/` with a
  manifest and named in the tool's `Provenance:` line; the
  `Algorithm:` line still cites the literature."
- **Sect. 5.1, append:** "A tool may hand its work to the python
  package through the seam (`gbcli_python_tool`) when the algorithm
  is a translation whose value is in staying close to its source or
  is sparse linear algebra; such a tool is numpy-only at runtime,
  writes named outputs, and carries every gate a C tool carries."
- **Sect. 5.4, Tier 3, replace the phase 7 paragraph:** "Phase 7,
  the passive suite. A passive program with a GPU backend lands
  wholly in `gabbro-passive`, its cpu path included, as one tool
  with two backends; a program with no GPU backend is a core
  registry tool. The tier lists above describe phases 2 to 5; the
  registry (`docs/tools/index.md`) is the inventory from phase 7 on."
- **Sect. 6.4, append:** "A trusted input's first fingerprint is
  its content by default, or its stat alone under `trust='stat'`;
  after it, never rehashed." (D-hash, accepted)
- **Sect. 8, phase 7 exit, replace the first clause:** "the
  ambient-noise chain (QC, correlation, stacking, dispersion,
  picking, tomography) runs end to end under the flow engine on a
  real continuous array dataset and produces a velocity map,
  recorded in the review packet with hashes and commands and
  committed nowhere;" and **phase 8, append:** "the passive chain
  flow on an open dataset, nightly, is the first of the ten
  reproducible examples."

## 5. Open rulings, consolidated

Every decision the phase 7 specs left to the maintainer, in one
place, each linked to its spec's D item. None blocks the work in
sect. 6; several change a default.

- QC chain (`qc-chain-v1.md`): D6 no windowing tool in v1; D7 the
  window axis convention of `eventmask`; D8 the taper masking
  event-dominated window ends.
- Surface wave (`surface-wave-v1.md`): D1 offsets by magnitude; D2
  the velocity axis uniform in velocity; D3 the picker as guided
  maximum; D4 the slowness convention.
- Two-station (`two-station-v1.md`): D2 `ref=` required; D3 the
  curve on the image grid; D4 the zero-lag mute; D5 vertical
  branches only; D6 no quality floor on tier 2's fallback picks.
- Tomography (`tomography-v1.md`): D1 straight rays; D2 a station
  outside the grid refuses; D3 Laplacian roughness by default; D4
  one reference velocity per frequency; D5 no data weights; D6 the
  L-curve per frequency and per run.
- Chain tools (`chain-tools-v1.md`): none open beyond the WA DNR
  items.
- WA DNR (`wa-dnr-reproduction.md`): D2 whether to ask WA DNR for
  an open subset; D3 settled by the run. New from the flow
  (`examples/wa_dnr/README.md`): the selection decided on Z and
  applied to N and E; `scale axis=1` as the temporal-balance
  stand-in until `tbal`'s definition is confirmed; the SEG-Y export
  with its time origin at zero and the interval in the rev 2 field
  (the deliverable wrote an unsigned two-byte value in rev 1).
- HVSR (`gabbro-passive/docs/specs/hvsr-v1.md`): H6 the O'Connell
  and Girard figure reproduction; D3 `hvsr_env` deferred.
- Ruled 2026-09-17: tomography D7 (the roughness weight made
  dimensionless by the mean ray length) and two-station D7 (a
  minimum distance in wavelengths, fractional values allowed, off
  by default, with a separate looser threshold for tier 2, since
  the Bessel picture holds below a wavelength where the ridge's
  far-field phase does not).
- This document: D-hash (item 6) and the amendments of sect. 4,
  both accepted 2026-09-17.

## 6. What closes phase 7

1. Done 2026-09-17: the WA DNR subset run on Wendian (12 stations,
   24 hourly windows including a teleseism window) through the
   whole flow, the ZZ gathers compared with the deliverable's (lag
   sign, roles, time origin, and every axis agree; the amplitude a
   constant apart), recorded in `wa-dnr-reproduction.md` sect. 6.
2. Done 2026-09-17: the flow extended to the velocity map
   (`pickpanel`, `pickdisp`, `raytomo`), run on the same subset.
3. The full run under the slurm executor (144 stations, 1200
   windows), the correlator at its window-streaming shape on the
   real cubes, the products compared as in 1, the packet written
   with hashes and commands.
4. Done 2026-09-17: the maintainer's rulings on sect. 4 and the
   exit wording. Then the phase 7 review packet in the form of
   `docs/phase-6-review.md`, with the full run's timing against a
   fresh run of the deliverable's own build on the same node.
