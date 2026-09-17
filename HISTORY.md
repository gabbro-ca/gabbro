# Project history

Repository: <https://github.com/gabbro-ca/gabbro> (currently private).
Working tree: `~/CODE/gabbro`.

Curated log of significant events in this project. Two kinds of
entries:

- **Events**: hand-authored notes about anything that happened outside
  git (domain purchases, PyPI uploads, meetings, decisions, releases).
  Add manually or via `scripts/history_add.sh "message"`.
- **Commits**: auto-appended by the git `post-commit` hook (see
  `scripts/git-hooks/`). Install once with `scripts/install_git_hooks.sh`.

The hook appends but does not stage or auto-commit `HISTORY.md`. After
each commit, `git status` will show `HISTORY.md` as modified; include
the change in your next commit.

Newest entries appear at the top of each section.

## Events

- 2026-09-07  Phase 5 gate passed after human review; docs/phase-5-review.md sect. 8 records the ruling on every sect. 5 deviation (the count amended to the imaging deferral, the folded names, item 7 armed, slant's adjoint, the dip family's grid slope). Phase 6 (formats and plotting) entered; docs/phase-6-handoff.md is the next agent's prompt.
- 2026-09-06  Worktree-per-session adopted (Aaron's call, after the add -A sweeps and the attribution rewrite): a session works and commits in its own git worktree on its own branch (~/CODE/gabbro-a on work-a, ~/CODE/gabbro-b on work-b, more as needed) and merges to main when a piece is done; ~/CODE/gabbro stays the integration checkout. No session edits another's worktree, and the shared-tree explicit-paths rule still binds anywhere trees are shared.
- 2026-09-05  The time-domain family lands, item 3 of phase 5: taper, agc, gain, clip, threshold, mutter, resamp, stretch, wavelet (ricker and ormsby), convolve, correlate, histogram, quantile, one commit each, every one held to numpy or a closed form and refusing before writing. The registry stands at 40 tools. Working note: three add -A commits had swept in the other session's in-progress window and segy edits; the range was rewritten so each commit carries only its own work (window rows= whole at 7b14857, the segy spec whole at 4454c34, end tree byte-identical), and commits in the shared tree name explicit paths from now on.
- 2026-09-04  docs/phase-5-progress.md opened: the running record of phase 5 across the two machines (items 1 and 2 done on wendian, the battery the mac owes, item 3 next). Ten commits pushed for the mac to verify and for ci.
- 2026-09-04  fft3 lands: the complex transform along a chosen axis (2 by default), zero frequency centred unless shift=n, numpy's sign and norms, no padding unless asked, the replaced axis recorded under fft3_ax<k>_ keys and restored as typed by inv=y; fft1 then fft3 is the f-k transform. Held to numpy.fft with fftshift along every axis of a 3-D cube, under all three norms, padded and not. Item 2 of the phase 5 handoff is complete.
- 2026-09-04  fft1 lands, the first complex producer: real to complex along axis 1 with the inverse, numpy's sign and three norms, no padding unless asked (n1=, opt=y), the replaced origin, interval, label, and unit recorded as fft1_ keys so the inverse gives back the axis as typed. Held to numpy.fft at 64 and 63 samples and to hand arithmetic in the smoke suite.
- 2026-09-04  The pre-commit hook had stamped the two vendored pocketfft files at 554ca5e; restored byte for byte, the hook's --staged path now skips third_party/, and the header tool follows renames at 90% similarity so a new file no longer inherits a month from an older one it merely resembles.
- 2026-09-04  PocketFFT vendored (the c branch, commit 81d171a, BSD-3) under third_party/pocketfft byte for byte with a MANIFEST.toml, compiled into libgb, held to a naive dft at 25 lengths. Two ci gates land with it, both self-testing: the link map (no fftw, gsl, or readline anywhere in a build, PLAN 7.4 gate 4) and the vendoring manifest (gate 5). Benchmarked on wendian against the site's fftw 3.3.8: not slower at any seismic trace length, faster at most; the risk-register row is retired (docs/design/fft-benchmark.md).
- 2026-09-04  Every source file carries the uniform header: purpose, written by Aaron Girard, Center for Wave Phenomena, Colorado School of Mines, month and year written and updated (from git, gated in ci, refreshed by the pre-commit hook), the Apache notice, the SPDX and Provenance lines. Copyright holder stays The gabbro authors until counsel rules on ownership.
- 2026-09-04  Every tool's manual now lives in its tool.toml (usage, description, inputs, executable examples); --help, gb doc, --describe, and docs/tools/ are generated from it, no prose in C. Two new ci gates: every example runs (scripts/test_examples.py) and every tool is documented (scripts/check_docs.py). The phase 5 rule: a tool without an executable example does not merge.
- 2026-09-03  Phase 4 gate passed after human review; docs/phase-4-review.md sect. 8 records the ruling on every sect. 5 deviation (--cas to phase 5, Parsl optional and unbuilt, status keeps amending sidecars, srun memory as is, multi-output deferred, docker-free ci, MaxRSS as advice; ADR 0008's line stays soft). Phase 5 (Tier 2 tools + FFT) entered; its handoff is the next document.
- 2026-09-03  Real-slurm battery on geop passes against ddb2ef2 (20/20, allocation 1384791). Every line of the phase 4 packet's sect. 7 has now run against current main; the packet awaits the human ruling in sect. 8.
- 2026-09-03  Workstation battery verified at ddb2ef2: WERROR clang build, asan, crosscheck, golden, properties, cmake+ctest (7/7), corpus (54), parity 54/54 on values (53 byte-identical, the one divergence the intended full-digit display). Four mac portability slips from the 2026-09-02 work fixed the same day.
- 2026-09-03  Ruled in review of pet-peeves 15 and 16: a second gb run on one flow is refused (a lock file naming the holder), an integer parameter takes digits only, and gabbro never writes exponent notation anywhere (reads it from anyone, converts what a user types, silently); ADR 0006 amended. Pet-peeve 18 opened for sbatch resubmission while queued. gb orphans and gb lineage join the flow battery and ci.
- 2026-08-25  Phase 1 gate passed after human review; docs/phase-1-review.md sect. 8 records the outcome. Phase 2 (tool framework + Tier 1) entered.
- 2026-08-25  Phase 1 review packet written (docs/phase-1-review.md): claim, verification commands, and the pushback a reviewer should apply. Awaiting human review before Phase 2.
- 2026-08-25  Phase 1 exit criteria all met: gbin/sfin 54/54, hypothesis properties green, asan clean, one universal wheel. The property suite found -0.0 and inf/nan round-trip bugs in the python writer and invalid json from gbin --json.
- 2026-08-25  gabbro.io.rsf lands as a pure-python second implementation over np.memmap (ADR 0009), with a cross-check that holds it against the C core: 622 checks over the corpus, none failing. Makes the three-platform wheel item a single universal wheel.
- 2026-08-25  Flow engine lands with all five task-key components. 28/28 perturbation scenarios, no gaps; planning 0.71 ms warm on 50 nodes against a 100 ms budget, 1.9 ms on 5000 against 2 s. why walks the chain to the causing parameter.
- 2026-08-25  Tools now declare their parameters once: --describe, unknown-option rejection, and value-taking are all derived from that table. Unblocks flow scenario 12. Makefile gained header dependency tracking after its absence linked mismatched struct layouts.
- 2026-08-25  Scenario 06 fixed: it was passing without exercising the stat tier's blind spot, due to float-second timestamp restore and verify-mode ordering. Third vacuous check found in this project.
- 2026-08-25  Phase 3 perturbation suite written before the engine: 25 scenarios (PLAN asks 20), engine-agnostic, stdlib-only, with two mutant engines proving the suite can fail. Spike scores 21 pass / 1 fail / 3 gaps / 0 critical.
- 2026-08-25  ADR 0008 supersedes ADR 0004: same decision (bespoke DAG core plus Parsl), entirely new reasoning after all three original arguments were measured false. Rescope ceiling cut from 3 kLOC to 1 kLOC; fallback is now doit.
- 2026-08-25  Parsl-under-doit spike settled: it works, in 91 lines, with real concurrency and correct ordering. The last strong argument for a bespoke flow engine is gone; the choice is now close to a wash on line count.
- 2026-08-25  doit spike run against the same reference flow. Two of ADR 0004's arguments (tiered hashing, absent explainability) do not survive measurement; the corrupted-output gap is real but a 15-line fix. Decision deferred to human review; the open question is Parsl under doit's runner.
- 2026-08-25  gbin now reports a broken file's header before failing on it, and catches truncated binaries. libgb gains gb_open_header for inspection without opening the binary.
- 2026-08-25  Parity claim corrected: the earlier 54/54 included two vacuous passes where both tools failed on a relative binary and emitted nothing. With stream-path recovery and a stricter parity script, gbin now matches sfin byte-for-byte on all 54 files for real.
- 2026-08-25  Phase 1 exit criterion met for reading: gbin output is byte-identical to sfin on all 54 corpus files. Five tools (in, attr, disfil, cp, dd) land behind a multicall launcher.
- 2026-08-25  Phase 1 core I/O lands: libgb (c99, no library dependencies) reads and writes all six data_format variants. 54/54 corpus round-trip with byte-identical binaries through the C core. Buildable with cc and make alone; cmake optional, ninja not required.
- 2026-08-17  PLAN sect. 11 item 9 decided: RSF output compatibility is binary byte identity plus value equivalence, not header byte identity. m8r writer measured as %g at six significant digits over float32, therefore lossy. ADR 0006.
- 2026-08-17  PLAN sect. 11 item 6 decided: three supported platforms (manylinux_2_28 x86-64 and aarch64, macOS arm64). Windows deferred indefinitely. ADR 0007.
- 2026-07-23  CLA drafts landed (DRAFT status): CLA/ICLA.md and CLA/CCLA.md adapted from Apache templates. ADR 0005 names initial maintainers (Aaron Girard, Jeffrey Shragge).
- 2026-07-23  LICENSE landed: Apache-2.0 for code, CC-BY-4.0 for docs. SPDX headers backfilled on scripts/ and spikes/. Phase 0 exits.
- 2026-07-10  Flow engine spike: 330-line bespoke DAG plans 50 nodes in 1 ms warm, 5000 in 2 ms; 7 rebuild scenarios pass. Decision recorded in ADR 0004.
- 2026-07-10  Phase 0 I/O exit criterion met: 54/54 corpus files round-trip cleanly through the 207-line prototype reader. openSeaSeis noted as a Phase-5 SEG-Y donor pending audit.
- 2026-07-10  RSF spec second empirical pass: separator 0x0c0c04 confirmed; ascii_float, xdr_float, DATAPATH, 4D/5D all closed.
- 2026-07-10  RSF spec first empirical pass: probed 54 .rsf files from ~/dispersion_picker/, 100% shape-vs-binary consistent.
- 2026-07-10  gabbro-fwi PyPI reservation deferred to Phase 7 (repeated 429; low priority).
- 2026-07-09  PyPI names reserved as placeholder v0.0.0: `gabbro`,
              `gabbro-plot`, `gabbro-wave`, `gabbro-image`
              (`gabbro-fwi` pending retry after 429 rate limit).
- 2026-07-09  Repo transferred: `aaronjgirard/gabbro` -> `gabbro-ca/gabbro`.
              Still private.
- 2026-07-09  GitHub organization `gabbro-ca` created. Support ticket
              filed for the dormant `gabbro` user account (last active
              2020); may enable a later rename.
- 2026-07-09  Domain `gabbro.ca` registered via Cloudflare Registrar.
- 2026-07-09  USPTO trademark search cleared for software: no live mark
              on `GABBRO` in class 9 (software) or class 42 (SaaS).
              Three unrelated live marks exist (wine, mountaineering,
              literary publishing). No federal filing planned; project
              relies on common-law rights.
- 2026-07-09  Directory renamed from working name `m7s_v0.0` to
              `gabbro`. Project name locked (provisional) per ADR 0001.
- 2026-07-09  Repository initialized.

## Commits

<!-- commits: newest first; the post-commit hook inserts below this line -->
- `d5b63c3` (2026-09-16) tests: T1 to T4, the two-station picker's anchors, before the tool
- `683ae0e` (2026-09-16) pickpanel: the panel picker gives up the pickdisp name
- `d4d684f` (2026-09-16) pickdisp: cast the panel count before multiplying, for the werror legs
- `da16048` (2026-09-16) tools: dispersion, pickdisp, and beamsteer, handoff item 4's published half
- `434247f` (2026-09-16) tests: S1 to S3, the dispersion, picker, and beam steering anchors, before the tools
- `af87974` (2026-09-16) spec: dispersion imaging, picking, and beam steering, before their code
- `0248f0a` (2026-09-16) qc chain: the maintainer's rulings on D2, D3 and D4 become options
- `91d80a0` (2026-09-16) spec: four corrections from building the qc chain the same day
- `7cec137` (2026-09-16) tools: the ambient qc chain, four core tools from Girard (2019) ch. 3
- `c4c20ce` (2026-09-16) tests: Q1 to Q5, the qc chain anchors, before the tools
- `7eb32d7` (2026-09-16) spec: the ambient QC chain, four core tools before their code
- `2678539` (2026-09-15) audit: retire the stale 'separate thesis' aside
- `df862cd` (2026-09-15) audit: Powell (2017) pinned as the phase 11 viscoelastic anchor
- `90e1431` (2026-09-14) audit: the sign rule gains its fixed-point exception, found by anchor a4
- `c53db0f` (2026-09-14) codegen: a sibling tree generates with --root, and examples follow
- `7bca7b1` (2026-09-14) docs: the handoff carries the correlator-home ruling
- `7757b22` (2026-09-14) fix: the test literals initialize device, the -Wextra wall demands it
- `70fdfcb` (2026-09-14) gates: check_provenance and check_no_m8r take a sibling root
- `30509c2` (2026-09-14) flow: the pool gains a gpu budget, and a lease never shares a card
- `1fcffa7` (2026-09-14) device: the [device] table, the generated param, and the one notice
- `d32b645` (2026-09-14) audit: ifdg waits, lalor lake opens, and the offers get a ledger of their own
- `389204c` (2026-09-14) spec: the device story, tool.toml kinds and the pool's gpu budget
- `f6b34fb` (2026-09-14) docs: rewrite the phase 7 handoff for the passive-first phase
- `83fd6c8` (2026-09-14) audit: ifdgfield rows close stream 10, and the phase 7 gate is met
- `3e5bad5` (2026-09-14) adr 0017: accepted, and cleanroom sect. 2 gains cc-by-4.0
- `9be32dd` (2026-09-14) hooks: the commit message carries its dco sign-off unasked
- `46c13ca` (2026-09-14) audit: scan the last three directories, and the new rule earns itself
- `1fbc605` (2026-09-14) audit: pin the tree, and correct the gradiometry finding
- `02cb110` (2026-09-14) audit: every CWP_CTEAM stream now has a literature route
- `9c3f72b` (2026-09-14) adr 0017: cc-by-4.0 joins the permitted sources, without a patent grant
- `8bac9c6` (2026-09-14) docs: pin the cuda toolchain to the 12.x line
- `0af09da` (2026-09-14) reserve_pypi_names: skip names pypi already holds
- `7ca5e43` (2026-09-13) plan: implement adr 0015, wave and imaging become phase 11
- `67e5265` (2026-09-13) adr 0016: the package family gains gabbro-passive and gabbro-inversion
- `ce26188` (2026-09-13) adr 0015: phase 7 leads with the passive and gpu work
- `9d03b96` (2026-09-13) docs: pin the seg/eage overthrust model, retire marmousi as the gate
- `983e542` (2026-09-13) ci: pin every c-core leg to a toolchain, and add rhel 8
- `9e4045d` (2026-09-13) ci: the last two jobs leave the github runners
- `e86d6d7` (2026-09-13) handoff: local gpu execution is a phase 7 requirement, cpu fallback speaks
- `8d20f08` (2026-09-13) adr 0014: three sibling repos, a core pin, core keeps the tooling
- `d7fb997` (2026-09-12) ci: a newer push cancels the previous run in flight
- `803d8f0` (2026-09-12) ci: sanitizers return to the github runner; wendian lacks the asan rpms
- `35e98df` (2026-09-12) ci: setup-python only on github-hosted runners; self-hosted use their own
- `9eaf1f4` (2026-09-12) ci: the linux jobs move to the wendian runner; setup-python skips the mac
- `5073606` (2026-09-12) ci: the macos leg moves to the self-hosted mac, on every push; the cron goes
- `540e548` (2026-09-11) adr 0007: amend with the staged path, notebook first, native windows later
- `00943c9` (2026-09-11) ci: skip docs-only pushes, run the macos leg nightly
- `8568105` (2026-09-11) docs: authorship offers follow provenance headers; record the ordering rule
- `4e7fa04` (2026-09-11) docs: record the cwp_cteam authorship attestation and the gee deburst provenance
- `1dc29c0` (2026-09-10) docs: the passive suite (interferometry, dispersion, hvsr, ant) is committed phase 7 scope
- `cdb671f` (2026-09-08) docs: the pyvista assessment, filed under design
- `7977a94` (2026-09-08) docs: the phase 6 gate is passed and recorded, and phase 7 has its prompt
- `216fd6e` (2026-09-08) in: a chunkstore answers the same question in the same shape
- `2703a3c` (2026-09-08) segy: a continuous vendor file rules three times, and finds a real bug
- `b787f74` (2026-09-08) docs: how to choose chunks, and the advisor that stays advice
- `25c3edf` (2026-09-07) docs: the phase 6 record, and the packet for its gate
- `84304d6` (2026-09-07) segy: every trace header byte gets a row, proven on a real public line
- `9cced9d` (2026-09-07) plot: grey, wiggle, and graph, where a picture file is the product
- `bb0e8b8` (2026-09-07) io: the chunkstore on zarr v3, and the store interface both backends answer to
- `8d5fabe` (2026-09-07) io: su, the reel-less trace format, native endian, shared table machinery
- `09db13c` (2026-09-07) audit: the SU gate's next-steps, done and recorded, nothing vendored
- `e8eef53` (2026-09-07) convert: one tool, the pair named, backed by the python converter
- `97f6ce8` (2026-09-07) io: segy from python, exact both ways, with the gate in ci from day one
- `6c1bca2` (2026-09-07) specs: the segy reel header tail and the conversion rules, from the standards
- `8484183` (2026-09-07) docs: the phase 5 gate is passed and recorded
- `adcbaae` (2026-09-07) docs: the phase 6 handoff, and the readme points at it
- `7d1f05a` (2026-09-07) docs: the manual states the two kinds of name explicitly
- `ccb959f` (2026-09-07) docs: the review packet's commands run from the build tree
- `97065c1` (2026-09-06) docs: the review packet records the verified runs
- `7552bfa` (2026-09-06) docs: the phase 5 review packet
- `e739092` (2026-09-06) docs: six pet-peeve rows for the phase 5 refusal audit
- `ff704e4` (2026-09-06) docs: make manual builds the pdf, pet-peeve 21 retired
- `fd3c872` (2026-09-06) Merge work-c: the pdf manual and the segy rev 1 rows
- `834393b` (2026-09-06) docs: segy-v1 gains the rev 1 trace header rows
- `475a75a` (2026-09-06) docs: the manual builds as one searchable pdf
- `7a73815` (2026-09-06) docs: the progress record carries item 6 and math's settled grammar
- `e527b6c` (2026-09-06) tools: pwsmooth, triangle smoothing along the local dip
- `b1871d8` (2026-09-06) tools: dip, the local slope field by plane-wave destruction
- `81bf7a2` (2026-09-06) tools: pwd, plane-wave destruction
- `3c8dc69` (2026-09-06) tools: the registry carries math's settled manual
- `95d2b92` (2026-09-06) tools: math's grammar stands on its own
- `5dc3c36` (2026-09-06) tools: math takes result= for the expression, freeing the destination
- `c7a0859` (2026-09-05) tools: nmo and inmo report a bad velocity before freeing it
- `a27b52f` (2026-09-05) docs: the deferred imaging gets its eventual shape
- `1ebbca8` (2026-09-05) docs: the imaging half of item 5 is deferred by ruling
- `8c08677` (2026-09-05) docs: the progress record carries item 5's velocity half
- `c916f92` (2026-09-05) tools: slant, the tau-p stack and its exact adjoint
- `b1f9ba2` (2026-09-05) tools: dix, interval velocity from rms and back
- `96410a0` (2026-09-05) tools: velan, semblance velocity analysis of a CMP gather
- `bac3628` (2026-09-05) tools: inmo, inverse normal moveout
- `3f35780` (2026-09-05) tools: nmo, normal moveout correction of a CMP gather
- `9ceb522` (2026-09-05) docs: the progress record carries item 4
- `dea9c31` (2026-09-05) tools: deco, predictive deconvolution along axis 1
- `fc9fa18` (2026-09-05) tools: envelope, the analytic signal's amplitude or its quadrature
- `c87adcb` (2026-09-05) tools: filter, the piecewise-linear amplitude response
- `be869d8` (2026-09-05) tools: bandpass, the zero-phase butterworth along axis 1
- `fb26b9a` (2026-09-05) tools: quantile, percentiles of the whole input
- `4454c34` (2026-09-05) docs: the segy header convention, written down ahead of phase 6
- `7b14857` (2026-09-05) tools: window keeps header rows by name
- `d228b2b` (2026-09-05) tools: histogram, every value counted into bins
- `2756601` (2026-09-05) tools: correlate, traces onto a lag axis
- `426fcf7` (2026-09-05) tools: convolve, each trace with a filter along axis 1
- `6cbe4d0` (2026-09-05) tools: wavelet, the ricker and ormsby generator
- `f6b103b` (2026-09-05) tools: stretch, axis 1 onto a stretched coordinate and back
- `78eaed7` (2026-09-05) tools: resamp, axis 1 onto a new grid by linear interpolation
- `643ad3f` (2026-09-05) tools: mutter, the linear mute over a time-offset gather
- `49ae8e1` (2026-09-05) tools: threshold, zero the small values hard or soft
- `f64049c` (2026-09-05) tools: clip, amplitudes to a symmetric or one-sided range
- `3d62e77` (2026-09-05) tools: gain, the programmed t-power gain along axis 1
- `a5b8924` (2026-09-05) tools: agc, automatic gain control by the rms in a sliding window
- `95e6328` (2026-09-05) tools: taper, the end taper along any set of axes
- `e5655bf` (2026-09-05) tests: the under buffer holds the grown root plus its suffixes
- `f40d091` (2026-09-05) docs: the benchmark and the progress record carry the mac verification
- `ec93b03` (2026-09-05) tests: the pocketfft sign check casts its enum length for clang
- `3099228` (2026-09-04) docs: the ledger and the progress record name the rebased commits
- `d76497c` (2026-09-04) docs: a progress record for phase 5, and what the mac owes
- `0057d04` (2026-09-04) tools: fft3, the complex transform along one axis, centred, and back
- `2e52637` (2026-09-04) tools: fft1, the real-to-complex transform along axis 1 and its inverse
- `9bd6079` (2026-09-04) third_party: restore pocketfft byte for byte; the hook had stamped it
- `3c62a60` (2026-09-04) hooks: the pre-commit banner names no project
- `195dee8` (2026-09-04) tests: give the path buffers the room gcc 11 can prove they need
- `554ca5e` (2026-09-04) phase 5: vendor pocketfft, and the gates that keep fftw out
- `3740fbe` (2026-09-04) docs: the ecosystem interop map covers dascore, obspy, seispy
- `bca7807` (2026-09-04) repo: every source file carries the uniform header
- `286248e` (2026-09-04) docs: how to add a tool, the tool schema, and what a manual must answer
- `1063a98` (2026-09-04) ci: every documented example runs, and every tool is documented
- `461c25d` (2026-09-04) tools: the manual lives in tool.toml, and no tool carries prose in C
- `283d8b3` (2026-09-04) docs: the readme's status catches up with the phase 4 gate
- `8094fe7` (2026-09-04) flow: the lock record is complete before the lock exists
- `3b0264c` (2026-09-03) docs: the phase 5 handoff, and the phase 4 record names it
- `915dfa6` (2026-09-03) docs: the phase 4 gate is passed; sect. 8 records the review
- `65d35e4` (2026-09-03) docs: the packet records the real-slurm run at ddb2ef2
- `4d59467` (2026-09-03) docs: the packet records the workstation verification at ddb2ef2
- `c839692` (2026-09-03) tests: the corpus round-trip writes packed copies
- `f8d57bb` (2026-09-03) scripts: every python script with a shebang is executable
- `13e1891` (2026-09-03) tests: the smoke script parses under bash 3.2
- `ca3ae02` (2026-09-03) build: the version probe carries no # for make 3.81 to trip on
- `2a1f980` (2026-09-03) tools: a derived origin carries no arithmetic noise
- `1d8ad0f` (2026-09-03) docs: getting-started states the number rule, and the readme's check count catches up
- `b9c186c` (2026-09-03) tools: gbattr's text summary stops at float32 digits, json keeps the double
- `e48a333` (2026-09-03) tools: the displays show every digit, and parity is scored on values
- `80edb84` (2026-09-03) cli: the history line stamps a value as the header carries it
- `ab44a14` (2026-09-03) tests: gb orphans and gb lineage join the flow battery and ci
- `7496338` (2026-09-03) flow: one gb run at a time per flow
- `5ac9bd1` (2026-09-03) io: never write an exponent, and an int parameter takes digits only
- `efd2379` (2026-09-02) cli: refuse what used to be quietly wrong, and start the pet-peeve ledger
- `2b9003b` (2026-09-02) docs: the install notes state the GB_DATAPATH and working-directory rules for new users
- `c0b449b` (2026-09-02) io: one rule for where a binary goes, and the verbs to find it again
- `286fbef` (2026-09-01) docs: the packet records the workstation verification
- `f762bf5` (2026-09-01) Merge remote-tracking branch 'origin/main'
- `3f659ce` (2026-09-01) docs: the phase 4 review packet, and the machine handovers retire
- `3d10867` (2026-09-01) flow: gb status, gb cancel, and resources suggest read the cache before the queue
- `4c3e4f2` (2026-09-01) flow: the driver inside an allocation dispatches srun steps
- `173cd07` (2026-09-01) docs: the handover records the workstation verification and the next cluster session
- `13157cd` (2026-09-01) ci: the one-node slurm states its SlurmUser
- `909d9ad` (2026-09-01) ci: the one-node slurm tracks jobs by pgid and dumps real diagnostics
- `da3c6bf` (2026-09-01) docs: temporary handover back to the workstation
- `9d23932` (2026-09-01) ci: the runner becomes a one-node slurm and runs the executors
- `d01324f` (2026-09-01) docs: the handover records the 2000-task criterion run
- `16fa7dc` (2026-09-01) flow: map fans out, fetch trusts, and arrays submit whole groups
- `9f67e94` (2026-09-01) docs: the machine notes, the boxy surface, and the soft kLOC line
- `e0c080c` (2026-09-01) docs: the handover records the multi-output design item
- `edf2eee` (2026-09-01) viz: a skip edge rides a margin lane into its child's bus
- `db3cb92` (2026-09-01) viz: boxy draws the edges between adjacent layers
- `fe66c20` (2026-09-01) cli: axis families fold from any starting digit
- `b410749` (2026-09-01) cli: usage blocks keep examples and prose, the table keeps the parameters
- `a5105c3` (2026-09-01) flow: the fingerprint survives u64 device and inode numbers
- `abe90fe` (2026-09-01) cli: doc and --help are one text, axis families fold to one row
- `8d62af1` (2026-09-01) Merge remote wording fix into the phase 4 executor work
- `903a2b2` (2026-09-01) flow: the slurm submitter survives a dead driver
- `4b5517d` (2026-09-01) flow: tasks state Resources and the pool admits by cpus
- `24b42f1` (2026-09-01) docs: temporary handover for the SLURM machine
- `0d3a8e3` (2026-09-01) docs: the user-facing surface catches up with phase 4
- `87f4d66` (2026-09-01) codegen: the completions offer the flow verbs
- `efdc2b7` (2026-09-01) flow: plain tasks key params as the command line renders them
- `d24a433` (2026-09-01) docs: the handoff battery names flowpipe and the pooled scenarios
- `892c2b9` (2026-09-01) tests: pipelines through the pool
- `d0d1a74` (2026-09-01) flow: one spelling per bool, the wrappers' y/n
- `0a7e5a6` (2026-09-01) flow: a chatty or unstartable stage cannot wedge the pipe
- `9e7bc52` (2026-09-01) flow: open-parameter tools bypass stage-param validation
- `ad350c1` (2026-09-01) cli: explicit copies in find_self, gcc cannot see the length guard
- `ade0dad` (2026-09-01) flow: the pipeline DSL, PLAN sect. 6.3
- `f6e0337` (2026-08-31) tests: a10 must fail against the never-rebuild mutant
- `86345fc` (2026-08-31) flow: orphan-aware gb clean, and the renamed-target false negative it found
- `04ebd6f` (2026-08-31) flow: the header heuristic tightens on structure
- `79e69ba` (2026-08-31) io: the history line, stamped by every writing tool
- `0d1fd7e` (2026-08-31) flow: the pool, gb run --jobs N
- `3668c49` (2026-08-31) flow: gb plan --tree, --boxy, and --dot, stdout only
- `a01158e` (2026-08-31) docs: restore the phase 3 prompt, the new map is phase-4-handoff
- `c018c17` (2026-08-31) docs: the phase 3 handoff
- `e8c8aa1` (2026-08-31) docs: phase 3 review, sect. 8: the gate is passed
- `1dfeb13` (2026-08-31) docs: amend ADR 0008, the rescope line rises to 2 kLOC
- `738721d` (2026-08-31) docs: the packet names the ci-green commit
- `99ff972` (2026-08-31) build: _XOPEN_SOURCE=700 instead of _POSIX_C_SOURCE=200809L
- `13e34ee` (2026-08-31) docs: the phase 3 review packet
- `6d7b2ca` (2026-08-31) flow: say so when a corrupt cache is moved aside
- `8a7b0bf` (2026-08-31) cli: gb plan / why / run / clean, per ADR 0010
- `58945c4` (2026-08-29) flow: .prov.json provenance sidecars, schema gabbro.prov/1
- `6be5caa` (2026-08-28) flow: adversarial false-negative suite, and the fixes it demanded
- `b897532` (2026-08-28) docs: a real front door, and the phase 3 prompt
- `1a30167` (2026-08-28) docs: the handoff speaks the review's ruling on output=
- `c9052b5` (2026-08-28) docs: the phase 2 gate is passed; sect. 8 records the review
- `e99125c` (2026-08-28) repo: two stray fixtures out
- `68e4e6f` (2026-08-28) math: output= is the expression, as the review ruled
- `9a30e5b` (2026-08-28) phase 2 review: --help carries the full reference, and the porting notes exist
- `34d68c5` (2026-08-26) docs: the phase 2 review packet
- `7bfbef8` (2026-08-26) scripts: codegen learns the package name from project.toml
- `4481c9a` (2026-08-26) phase 2: discovery verbs and the rest of what codegen owes
- `f61614c` (2026-08-25) tools: noise's provenance header in the permitted form
- `fe34044` (2026-08-25) tools: headermath, and with it every Tier 1 tool
- `8eac20e` (2026-08-25) tools: noise, deterministic by construction
- `26a26dc` (2026-08-25) tools: seven more, stack spray rotate sort cut mask interleave
- `5123653` (2026-08-25) tools: the arithmetic family, scale add math
- `43d2cc7` (2026-08-25) tools: cat's frame covers every input's axes
- `987326b` (2026-08-25) tools: initialize cat's handle table where gcc can see it
- `256f9e2` (2026-08-25) tools: the structural five, cat transp pad reverse put
- `80a845a` (2026-08-25) tools: room for the axis-key formatting gcc reasons about
- `0c7d3a9` (2026-08-25) phase 2: the exit pipeline measures green against closed forms
- `c4363e5` (2026-08-25) tools: smooth, and a numpy reference for every compute tool
- `62308a7` (2026-08-25) tools: window, the hypercube selector
- `f721b72` (2026-08-25) tools: spike, the generator the exit pipeline starts with
- `973b653` (2026-08-25) docs: a handoff for whoever continues phase 2
- `2aca40b` (2026-08-25) phase 2: tool.toml is the single source of truth
- `03d3346` (2026-08-25) docs: record the phase 1 review outcome; enter phase 2
- `9ba26ed` (2026-08-25) tests: check truncate's return, which glibc insists on
- `2ae7835` (2026-08-25) libgb: a binary the wrong size fails the open
- `08b25e3` (2026-08-25) ci: three linux failures from the workflow's first real run
- `219be11` (2026-08-25) flow: the engine drives a real tool
- `e8e6a0b` (2026-08-25) io: carry the parity criterion and the edge cases into ci
- `1c62a45` (2026-08-25) gates: hold every hand-written source list to every other copy
- `11036f1` (2026-08-25) smoke: make the no-python claim true
- `9116f55` (2026-08-25) in,parity: two checks that could not fail, and the sign of a zero
- `6e8d16b` (2026-08-25) docs: a review packet for the Phase 1 gate
- `92a66b3` (2026-08-25) phase 1: the wheel and the property suite, and the two bugs it found
- `8336afa` (2026-08-25) io: rsf from python, zero-copy, and the cross-check that pays for it
- `30c32ef` (2026-08-25) flow: the engine, with all five task-key components
- `bfeb3bd` (2026-08-25) tools: declare parameters once, and refuse the ones that do not exist
- `d08acb0` (2026-08-25) tests: scenario 06 was passing without testing anything
- `8291a87` (2026-08-25) tests: the Phase 3 perturbation suite, written before the engine
- `1c221dd` (2026-08-25) adr 0008: supersede 0004 with reasoning that survives measurement
- `9110755` (2026-08-25) spike: settle whether Parsl can run underneath doit. it can
- `118cb70` (2026-08-25) spike: evaluate doit as the flow engine, and correct the record
- `0fdc251` (2026-08-25) in: describe a broken file, then complain about it
- `d6196cb` (2026-08-25) resolve a relative in= against the stream's own file, not the cwd
- `b31843f` (2026-08-25) fix: a dash in the destination slot means stdout, not a file named "-"
- `fbe6371` (2026-08-25) phase 1: the five core tools and the multicall launcher
- `0cd0bdd` (2026-08-25) phase 1: libgb c core for rsf read and write
- `9faaee0` (2026-08-17) phase 1 prep: decide rsf output compatibility and platform support
- `7b5fe36` (2026-07-23) phase 0: draft CLA (ICLA + CCLA) and record initial maintainers
- `8d15fea` (2026-07-23) phase 0: land Apache-2.0 (code) and CC-BY-4.0 (docs), backfill SPDX headers
- `3322422` (2026-07-10) phase 0: flow-engine spike, tradeoff doc, ADR 0004
- `d93620a` (2026-07-10) phase 0: meet I/O exit criterion; note openSeaSeis as SEG-Y donor
- `76001df` (2026-07-10) phase 0: rsf spec second empirical pass closes six gaps
- `74b9ace` (2026-07-10) phase 0: rsf spec first empirical pass
- `fbf179d` (2026-07-09) phase 0: add HISTORY.md, post-commit hook, history_add helper
- `b058c93` (2026-07-09) phase 0: trim ADR 0001 trademark section, fix pyproject template
- `b507810` (2026-07-09) phase 0: point repo urls at gabbro-ca/gabbro
- `1723407` (2026-07-09) phase 0: record registrations and org name decision
- `400cd47` (2026-07-09) phase 0: initial project skeleton
