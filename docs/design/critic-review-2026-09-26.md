# The internal review of 2026-09-26: triage, what landed, and the rulings needed

Updated 2026-11-30 12:17 MST

The review is `docs/design/reviews/2026-09-26-internal.md` (five
sub-reviewers in separate worktrees; gabbro at `5d49867`,
gabbro-passive at `c07e705`; every suite green before a finding was
sought; no Madagascar source, selfdoc or binary consulted). Its
scripts are `tests/reviews/2026-09-26/<area>/`, one per finding,
each exiting 1 while its defect is present. This file is the record
in the tree, in the scheme of `critic-review-2026-09-25.md`: every
finding by the review's own number, its status, and where the fix or
the ruling is recorded. The first review's own batches 2 and 3 are
worked here too (sect. 8), because the maintainer's order for this
session is: the plain defects of this review, then batch 3, then
batch 2, then the map re-derived.

Verification here means the script reproduced the finding on the
tree before the fix and passes after it, and a suite test that fails
without the fix landed beside it.

## Status vocabulary

| status | meaning |
|---|---|
| LANDED | fixed on `main`, with the test named |
| RULED | the maintainer ruled; the ruling is recorded where named |
| PENDING | needs a ruling the agent cannot make; listed in sect. 9 |
| BATCH 2 | passive numerics, worked after batch 3 in this session |
| BATCH 3 | C, I/O boundary, CLI, docs, gates, engine hygiene; worked first |
| NOTE | recorded; no action proposed, with the reason |

## 1. The engine and the six fixes (review sect. 1)

| # | finding | status | record |
|---|---|---|---|
| 1.1 | the action identity walk: containers of functions keyed by address (E1), sets by hash seed (E2), instances and bound methods (E3), module attributes (E4), ndarray, dataclass, set constants (E5), decorators under `wraps` (E6), `__defaults__` (E7) | BATCH 3 | one canonical encoder in `graph.py`: fold what is plain, follow what is code, refuse the rest at plan time with a sentence |
| 1.1 | a helper outside the flow file's tree (E8) | PENDING | the tree boundary is a design choice; recommendation in sect. 9 |
| 1.1 | a helper module's stale `__pycache__` (E9) | BATCH 3 | the flow's own tree loads with bytecode writing off and a source-mtime check; the triage's 2.2 residual, now reproduced |
| 1.2 | action params through `json.dumps(default=str)` (E10, E11, E12) | BATCH 3 | the same encoder, in `keys.py` |
| 1.3 | a trusted input replaced resubmits forever under sbatch (E13) | BATCH 3 | the driver refreshes its trusted fingerprint from a record whose parts differ only there |
| 1.4 | `gb orphans --remove` deletes a moved header's binary (E14) | PENDING | ADR 0013's amendment documents it; the policy is the maintainer's; recommendation in sect. 9 |
| 1.5 | `datapath._in_value` narrower than the library (E15) | BATCH 3 | share `cache.rsf_binary`'s parser |
| 1.6 | two tasks, one output, accepted (E16) | BATCH 3 | refuse at `Flow.add` |
| 1.7 | `gb why` crashes on a task name with a space (E17) | BATCH 3 | carry the producer beside the reason |
| 1.8 | the lock's takeover race (E18) | BATCH 3 | rename the stale lock to a unique name before linking |
| 1.9 | `gb plan` writes `cache.db` and consumes pending records (E19) | PENDING | the rule or the code; recommendation in sect. 9 |
| 1.10 | a15, a16, a18 pass against a broken variant (E20) | BATCH 3 | a18 at the cap, a15b from a separate process, a16b editing a helper; `tests/reviews/2026-09-26/engine/e20` stays as the inversion |
| 1.11 | the worker re-globs `f.fetch` (E25) | PENDING | pinning the planned inputs in the job is a design change; recommendation in sect. 9 |
| 1.12 | a python action's exception is a bare traceback (E28) | BATCH 3 | `cli._run` catches it and names the task |
| 1.12 | same-key workers share a temp name (E23); the cancelled-producer path (E24); the throttle is per chunk (E26); `lineage` splits at the first ` < ` (E27) | NOTE, SUSPECTED | E23 and E27 are cheap and land with 1.3 and 1.7; E24 needs a scheduler; E26 is documented behaviour |

## 2. The core tools, `add` to `interleave`, and OpenMP (review sect. 2)

| # | finding | status | record |
|---|---|---|---|
| 2.1 | seven tools segfault on NaN or `INT_MAX` (T1 to T4) | BATCH 3 | range checks false for NaN, `int64_t` window arithmetic, non-finite refused up front |
| 2.2 | a secondary output truncates the input (T5) | BATCH 3 | `gbcli_output_named` runs the same-file check at all seven sites |
| 2.3 | the writer never checks `GB_HDR_MAX` (T9) | BATCH 3 | size the header before emitting; refuse past the cap naming the history length |
| 2.4 | partial outputs on an early end, empty headers on a negative `n` (T7) | BATCH 3 | `gb_discard(f)` in libgb; metadata copied before the output opens |
| 2.5 | `in` prints a negative count with exit 0 on a pipe (T8) | BATCH 3 | `gb_open_read` and `gb_open_header` refuse a negative `n` or an overflowing product by name |
| 2.6 | `attr want=max` prints `%g`; `%g` on stderr in 22 tools (T6) | BATCH 3 | `gb_fmt_double` everywhere the phase 5 rule names |
| 2.7 | sixteen whole-cube tools say nothing about memory (T10) | PENDING | streaming rewrites are features; the sentence in each description lands in BATCH 3; recommendation in sect. 9 |
| 2.8 | tool.toml sentences the code does not keep (T11) | BATCH 3 | the checks, one each; `deburst`'s sentence reworded to the code |
| 2.9 | `cat` and `interleave` grow an axis in `int` (T12); the python tools read what C refuses (T13) | BATCH 3 | refuse `nsum > INT_MAX`; T13 is 5.4's python fixes |
| OpenMP | byte identical at every thread count | NOTE | held; nothing to do |

## 3. The core tools, `mask` to `winselect`, codegen and the contract (review sect. 3)

| # | finding | status | record |
|---|---|---|---|
| 3.1 | five tools segfault on a non-finite axis value; four divide by an empty axis (U1, U2) | BATCH 3 | with 2.1 |
| 3.2 | five tools index memory from a parameter at its boundary (U3) | BATCH 3 | with 2.1 |
| 3.3 | `spike`, `math`, `pad` write an overflowing shape (U4) | BATCH 3 | the reader's product on the write handle before `gb_open_write` |
| 3.4 | `window` squeeze drops an empty axis; `stack` over an empty axis (U5, U6) | BATCH 3 | keep `n == 0` in the squeeze; refuse `na == 0` |
| 3.5 | `window min=`/`max=` ignored on `d = 0` (U7) | BATCH 3 | refuse a coordinate window on a degenerate axis, `cut` too |
| 3.6 | `smooth rect` wider than the axis hangs (U8) | BATCH 3 | reflect by modular arithmetic |
| 3.7 | nothing unlinks a refused output (U9) | BATCH 3 | with 2.4 |
| 3.8 | `put` and `scale` read until zero; four tools write more than they declare (U10) | BATCH 3 | the `clip` pattern, short and long |
| 3.9 | raw copies change `esize` (U11, U23) | BATCH 3 | refuse the disagreement at open; does not wait on the 4.9 ruling, since a copy must not change the answer whichever wins |
| 3.10 | the python header tokenizer is quadratic (U12, F15) | BATCH 3 | tokenize by `split()`, then match |
| 3.11 | `pickdisp` and `raytomo` do not parse `--key value` (U13) | BATCH 3 | share `plot/cli.py`'s parser |
| 3.12 | codegen: `lineage` and `orphans` not reserved (U15); names and defaults unchecked (U16); `\|` in docs (U17); the example gate passes wrong commands (U18); wrappers untyped and without the universal options (U19); python `pack:` in the stamp (U20); a third positional and a repeated key (U21); `check_docs.py`'s claim (U24) | BATCH 3 | U18 is the gate the maintainer ordered fixed first for phase 8 (`scripts/test_examples.py`); U21's repeated key is PENDING (last wins or refuse) |
| 3.13 | `%g` in 28 messages of 11 tools (U14) | BATCH 3 | with 2.6 |
| 3.14 | five descriptions the code does not keep (U22) | BATCH 3 | the checks or the sentences, one each |
| 3.15 | unbounded requests hang or fill the disk (U25) | NOTE, SUSPECTED | a `mem=`-style ceiling is a feature |

## 4. Numerics and geophysics (review sect. 4; the passive items are BATCH 2)

| # | finding | status | record |
|---|---|---|---|
| 4.1 | `xcorr rotate=y sym=y` signs a colocated pair wrongly; an undefined azimuth rotated (N4, N12) | LANDED (passive branch) | refuse duplicated coordinates between distinct receivers (the safer of the two fixes); the same on the device |
| 4.2 | `pickdisp` cycle walk at quality one (N7); a coincident pair skipped silently (N8) | LANDED / PENDING | `sigmin` a fraction of the local cycle jump; refuse an unseparated column; count and name the pair; landed in 75782d2 for tier 1, tier 2's walk is sect. 9 |
| 4.3 | `dispersion` divides by dead traces (N13) | LANDED | divide by the live count; write it |
| 4.4 | `hvsr`'s STA/LTA blind to the first `lta - sta` seconds (N3) | LANDED (passive branch) | start the sweep at `sta_n` with the LTA clipped |
| 4.5 | Konno-Ohmachi truncated at the band edge (N6) | LANDED (passive branch) | smooth every bin, cut afterwards |
| 4.6 | `hvsr` taper counts unchecked (N5); `lnstd` centred on the smoothed mean (N10) | LANDED (passive branch) | refuse `ntaper > 2nw - 1` and `2nw >= n1`; centre on the per-window log-mean |
| 4.7 | `xcorr` writes no window count; caps `maxlag` silently (N9) | LANDED (passive branch) | `xcorr_nwin=`; say the cap |
| 4.8 | `histogram` and `quantile` on a NaN (N1, N2); `stack op=rms` divides by dead traces (N11) | BATCH 3 / PENDING | N1 with 2.1; N2 partitions NaN out and says so; N11's fold-aware mode is a feature, in sect. 9 |
| 4.9 | 22 references transcribe the C loop; 23 independent fixtures | LANDED | the fixtures join `tests/tools/test_reference.py` as the independent line of each affected test |
| 4.10 | the wa_dnr synthetic map is not the synthetic's curve | LANDED in part | re-derived after 4.1 to 4.7 land (sect. 8) |
| 4.11 | cuda by inspection (S1); `ellipticity` ignores `o1` (S2); `fft3` writes `o=-0` (S3) | NOTE / BATCH 2 / BATCH 3 | S1 needs a card; S2 refuses `o1 != 0` under `side=`; S3 is one `+ 0.0` |

## 5. The I/O boundary (review sect. 5)

| # | finding | status | record |
|---|---|---|---|
| 5.1 | the default SEG-Y write is IBM and lossy (F1) | PENDING | a default change; recommendation in sect. 9; the spec table is corrected in BATCH 3 whichever way |
| 5.2 | `hdr=` clobbers the cube (F2); `dt=0` written and `dt=40000` refused (F3); `o1` rounded to milliseconds (F4); `d1 <= 0` written (F5); the byte order never said (F6); the SU tie list (F10) | BATCH 3 | F3's unsigned decode goes with the triaged `ns` sign (4.9); F10 gets the second signal 4.3 asked for |
| 5.3 | a missing zarr chunk reads as zeros (F7); a group or a non-string attribute tracebacks (F8); one NaN collapses the plot scale (F9) | BATCH 3 | |
| 5.4 | the readers: the one-sided guard (F11), NUL (F12), `splitlines` (F13), the cap (F14), the quadratic regex (F15), a short ascii body (F16), `--json` not JSON (F17) | BATCH 3 | python changes for F11, F13, F14, F15; both refuse for F12; C for F14's message, F16, F17 |
| 5.5 | a stale link becomes the launcher (F18); no `--` terminator (F19) | BATCH 3 | |
| 5.6 | `cmake --install` lays down no links (d01); the CLA sentence (d04); ADR 0006's marker (d05); ADR 0014's claim and the passive gates (c03, c04) | BATCH 3 | c03 lands in the passive ci; c04's sha print too; the tag-versus-sha pin is PENDING |
| 5.7 | three version sources (p03) | BATCH 3 | `p03` joins the policy gates |
| 5.8 | the mutant steps accept any failure (c01); docs-only pushes skip `codegen --check` (c02); bare `pip install` (c05); pinned runners | BATCH 3 / NOTE | c01 and c02 land; c05 and the runners are infrastructure, sect. 9 |
| 5.9 | the gates: `check_no_m8r` (g01), `check_provenance` (g02), `check_third_party` (g03), `check_docs` (g04), `stamp_headers` (g05) | BATCH 3 | |

## 6. What landed

Filled in as each batch lands, newest first, with the test named.

**2026-09-26 15:57 MDT, merge d931cd0 (branch `stream-tools`), ruling 5.**
`clip` (915d5ec) and `gain` (033ff07) stream a chunk of 65536 samples
at a time; `agc` (f257c9e) a block of traces, or with a window past
axis 1 a sliding slab of the last `rectk` slabs and their prefix sums;
`eventmask` (00909c6) a window at a time, a seekable file read twice
per window a block of traces each time, a pipe one window held;
`deburst` (e687dc5) a block of traces. None needs a statistic over the
whole input, so nothing is approximated, and each tool.toml says what
it now holds. Against the tools before, compared by exit status,
stdout, stderr and every output at 1, 3 and 7 threads over 28 inputs
and six modes: identical in 1512 to 2412 cases per tool, bar
`eventmask`'s unwritable `maskout=`, now refused before any output;
a short pipe now carries the blocks that arrived before the refusal,
as `bandpass` and `scale` do, and a named output is still discarded.
Under a 4 GB cap an 8 GB declared pipe ran out of memory in all five
and now runs in 3 to 75 MB; `eventmask` on a pipe whose one window is
the whole input still holds it. Tests: six memory checks in
`tools_smoke` (758 checks), each failing on the old tool. After the
merge, on `main` with OpenMP: `make check`, cmake with ctest, u18,
t01 to t11, u09, u10, u22 and the OpenMP determinism script pass.

**2026-09-26 15:48 MDT, the follow-ups after the response
(`docs/design/reviews/2026-09-26-internal-response.md` sect. 6).**
LANDED, each with its test:

- `gb_discard` removed whatever path a refused output was named, so a
  tool refusing after it opened `out=/dev/null`, run as root, deleted
  the device node; this session's container lost its `/dev/null` so.
  Only a regular file or a link is removed now (4ac3c0a, merge
  8e8a316; `test_file`, two checks with a named pipe, failing first).
- 4.9: `offgather`, the one core reference the review left without an
  independent line, has one worked by hand from chain-tools-v1 sect. 4
  (35b4436); the review's 20 core fixtures run in `make check` and on
  every C core leg (6dbb016), and gabbro-passive runs f18 to f20 from
  the core at its pin (its cc6bbad, on its designated branch), the
  independent line its transcribed A1, A6, E2, H2 and H4 lacked.
- u15, u16 and `codegen_scratch.py` reset the tree they were given
  with `git checkout -- .` and `git clean`, which discarded
  uncommitted work; they run in a disposable worktree now (2a7a305).
- `scale axis=0` on an empty input is left as it is: it passes the
  empty cube through as `add`, `math`, `cp`, `dd`, `put` and `noise`
  do, and `axis=1` refuses as `gain` and `fft1` do.
- The four observations of the phase 8 example flows are the methods'
  behaviour, each shown by an independent check and said in its
  README: `velan`'s highest sample off $t_0$ (e582797, semblance under
  moveout stretch), `hvsr_peak` above the analog curve (gabbro-passive
  f0a8d07, the multitaper expectation, a median 1.9 percent above it),
  and wa_dnr's reference above 6 Hz (gabbro-passive ededd72, a panel
  under its noise floor). `raytomo`'s share of the run is a
  measurement and a ruling (sect. 9b).
- n07 and the map above 2 Hz are diagnosed, with no commit: both are
  the pinned design of the pickers, so both are rulings (sect. 9b).

**2026-09-26 12:32 MDT, branch `fix-review-leftovers`, two review scripts
still failing on `main`.** U2's `rotate` and `scale` half (u02), left
by the libgb branch: `rotate` took each shift modulo its axis before
its guard on an empty input ran, and `scale axis=1` divided by an
empty block after opening its output, so both died with SIGFPE and
`scale` left a 0-byte file; `rotate` now guards first and `scale`
refuses an empty axis in the block before the output opens (0f4d0c2).
The readers' last disagreement (`crosscheck_hostile`, "ascii_float
with ascii body"): the python reader reported the header's `esize=4`
for `ascii_float`, which has no width on disk and which the C reader
reports as 0; it now reports 0 too (b71bac4). Tests: three smoke
checks (752 in all) and the reader crosscheck comparing every hostile
case's element size, each shown failing on the old sources; u02 and
`crosscheck_hostile` (61 cases) exit 0.

**2026-09-26, gabbro-passive batch 2 (branch `fix-passive`, pushed as
`claude/peaceful-archimedes-h875qv` at 8c632ae; passive `main` waits
on the core tag, below).** The first review's 3.5, 3.6 with S2,
3.11, the passive half of 3.12, 1.1, and this review's 4.1, 4.4 to
4.7 and the passive 4.10 items: LANDED on the branch, each shown
failing first. `xcorr` adds nothing for a zero-power bin under
`decon` and `coherency` (3.5, 032eefd; 9072 non-finite samples in
the E1 synthetic before), refuses two receivers at one point under
`rotate=y` (4.1, 1633f95), writes `xcorr_nwin=` and says a capped
`maxlag=` (4.7, a54fd26 and 0e48563), states its circular
correlation and the lags it writes (3.11, 85b157a), and pins the
transverse handedness $T = Z \times R$ with an anchor (3.12,
f4e4161). `ellipticity` refuses a coherency volume and a nonzero
`o1` under `side=` (3.6 and S2, 8c99b54 and a4c66fe). `hvsr` starts
its STA/LTA sweep at the first full STA and rejects a window holding
a NaN or Inf (4.4, bc1fbc4 and 2d4bd33), smooths over the whole
spectrum and cuts to the band after (4.5, 5e4d1e4, 16k bins from 22
s to 0.9 s), refuses impossible taper counts and centres `lnstd` on
the windows' own log-mean (4.6, c87df21 and e706ac8), and
documents `combine=nakamura` as the vector sum (33c8db0). Shape
products go through the core's checked count and float-to-int
conversions saturate (0eede96, d462c21; `maxlag=1e300` segfaulted).
The hvsr headers name the programs read, the CC-BY text is carried
in `third_party/hvsr/` and NOTICE attributes it (1.1, f7350b0 to
0374f49). The `.cu` edits are by inspection only (no card, no nvcc),
syntax-checked by clang in CUDA mode. The launcher's banner no
longer spells the project name (2e209e7), and the core's name gate
allows the temporary `CLAUDE.md` (2a7b2cd), so the passive ci's
name gate passes.

The core was tagged `pin-2026-09-26` at 199eb2d and the passive
`meta/CORE_PIN` moved to it (2f086fd). The tag exists locally only:
the session's git proxy refuses a tag push (HTTP 403) where it
accepts a branch, so it must be created on the remote by hand before
passive `main` takes the branch, or the ci's cross-repo checkout will
find no ref. The ci's two jobs were run by hand as written, in a
fresh clone with the core cloned at the tag into `build-core/`:
all six policy gates, `make check`, `make WERROR=1` (no warnings),
`make test` (xcorr anchors 173, ellipticity 56, hvsr 67, 0 failed;
A7 and H5 skipped, no cuda) and `make examples` (7 run, 0 failed)
pass. The cuda job was not run.

*Added 2026-09-26 11:14 MDT: after the maintainer created the tag, passive `main`
was fast-forwarded to 8c632ae and its ci ran the cross-repo checkout at
the tag: the policy gates, the build and anchors, and the examples
passed, and the cuda job failed H5 on the card. A diagnostic
(d5ffbd1) showed the disagreement in the log std row alone (1.3e-4
small, 3.7e-4 wide, 5.4e-4 wide unsmoothed, against 1e-4; every
smoothed row within about 2e-6): batch 2 made that row the spread of
the unsmoothed per-window ratios, and the card's float32 transforms
carried their rounding into it. The card's taper products,
transforms and ratios are now double precision (50d1e20); ci is
green on all four jobs, the card's included.*

**The wa_dnr map re-derived (4.10).** The 64-window, 8-station
synthetic of `make_synthetic.py --nt 3000 --nwin 64 --nsta 8`, whose
curve is $c(f) = 800 + 1200\thinspace e^{-f/2}$ m/s everywhere, ran through
all 119 tasks with the pre-batch-2 builds (core f3f1fa7, passive
c07e705) and again at the tag with the branch. The core's new `add`
refusal stopped the fold (`sym9`: the reversal's lag axis starts at
+29.96 s where the stack's starts at -29.96 s), so the flow now flips
with `reverse opt=n` on the stack's own grid (8c632ae); in both runs
`sym9` equals $\frac{1}{2}(s(t) + s(-t))$ exactly. Of 117 outputs, 8
are byte-identical, 107 moved and 2 changed shape (one more pair
kept, 27 against 26). Against the true curve:

| quantity | before | after |
|---|---:|---:|
| picks, median relative error | +65.7 % | +12.6 % |
| picks, rms relative error | 104.0 % | 39.2 % |
| picks within 5 % of $c(f)$, 0.5 to 1.5 Hz | 5 % | 33 % |
| picks within 5 %, 3.5 to 5 Hz | 3 % | 15 % |
| map bias, mean over 46 frequencies | 72.8 % | 29.8 % |
| map bias at 0.5, 1, 2, 4 Hz | +36, +41, +50, +95 % | -3, +7, +17, +46 % |
| map lateral spread, mean | 20.5 % | 11.9 % |

The reference curve did not move (median -2.6 %). The QC stages moved
by 1 to 4 percent of their maxima (the detrend ends), the dispersion
panels by a factor of about 4.7 (the live count of 4.3), and the
picks and map as above: the map now follows the curve below about 2
Hz and is still biased high above it, by +36 to +51 percent at 3 to
5 Hz. 4.10 is therefore LANDED in part; the residue sits in the
picks above 2 Hz, where the rulings on tier 2's tolerance and on the
group-arrival gate (sect. 9) are the next candidates.

**2026-09-26, merge 75782d2 (branch `fix-numerics`), batch 2 in the
core.** The first review's 3.1 to 3.4, 3.9, 3.10 and the core half
of 3.12, and this review's 4.2, 4.3 and 4.9: LANDED, each shown
failing first. `pickdisp` tier 1's image carries the far-field
$\pi/4$ (3.1, 1db6b41): on the $J_0$ volume T1 and T2 missed by
45.6 and 56.7 m/s, the predicted bias, and now by 0.2 and 0.3 m/s,
with `two-station-v1.md` amended. The branches are folded and the
quality is a phase coherence over the bins within $4/T$ of the pick,
not one for noise (3.2, 6c0e1c8): a noise-only pair read 0.997
against a signal pair's 1.000 and now reads 0.03 against 0.99, and
an acausal-only field that was dropped is picked; dropping a noise
pair at the default `jump=` needs the D6 floor (sect. 9). `raytomo`
says and marks a clamped cell (`hitsout=` writes ${-(1 + \mathrm{rays})}$),
its default sweep runs $10^2$ to $10^7$ and reaches the L-curve
corner (7499, where it stopped at the grid end, 68), and its
description carries D1's Fresnel caveat (3.3, 0600dfb). `pickdisp`'s
width floor is the smaller of `sigmin=` and the local cycle jump,
and a column whose second candidate lies inside the width is
refused and said (4.2's N7, db12f35): the 10.5 km pair kept 89
columns, the worst 11.3 percent off, and keeps 44 within 0.2
percent; a coincident pair is counted and named (N8). `dispersion
norm=y` divides by the traces live at each frequency and writes
`dispersion_live=` (4.3, 802c4a9; a panel's maximum read 0.50 and
0.17 and reads 1). `bandpass` and `filter` take `pad=` for the
linear convolution, the default circular and said (3.4, aba2011; the
start-up burst was 2.5 and 7.2 times the rms, and is
$2 \times 10^{-7}$ and $5 \times 10^{-4}$ of it padded). `detrend` extends
each end along its least-squares line before smoothing (3.9,
5af971c; a line's ends were left at $\pm 0.117$, now under
$10^{-4}$). `dispersion` refuses a time axis before zero and
documents `side=` as the offset sign (3.10, a332d09). `resamp` says
when it downsamples unfiltered (a31ba23), `add` refuses inputs whose
origin or interval differ (c86e544), `winselect`'s `lta=` box is
stated exactly (d97bc89), and `two-station-v1.md`'s zero-crossing
parity reads as the code does (88aaecd). Six independent fixtures
(F01, F02, F04, F05, F06, F23) join `tests/tools/test_reference.py`
as the independent line of each affected test (4.9, 06081cb);
`offgather` has none in the review and stays without. After the
merge, on `main`: `make -j4 WERROR=1` with no warnings (and a strict
clang build of the branch head), tools_smoke 740 checks, reference 674 (T7 skipped,
seislib absent), examples 136. The review scripts f01 to f17, f21
to f23, n01, n02, n08 and n13 exit 0; n07 still exits 1 on tier 2
(below) and n11 is a ruling.

Corrections to the review, found while landing batch 2:

- **n07's tier 1 walk was partly the fixture's.** The 10.5 km pair's
  group arrival lies past the fixture's 8 s of lag above about 4.4
  Hz, so its image followed noise there; with 16 s of lag the old
  code picks within 0.004 percent. The width refusal of 4.2 covers
  that band at the default `sigmin=`. **Its tier 2 walk is real:**
  with the lag axis doubled, tier 2 still misses the long pair by
  18.7 percent at 2.03 Hz, since a cycle there (134 m/s) is inside
  the fallback's early-exit tolerance of 0.4 km/s RMS. Tier 2 is
  the maintainer's pinned design, so the fix is a ruling (sect. 9).

*Corrected 2026-09-26 11:25 MDT:* the tier 2 diagnosis above does not hold. On
the 10.5 km pair the reference-seeded tier 2 picker returns no picks at
any preset or step, with 8 s or 16 s of lag, so its early exit is never
reached; the curve comes from the flat 2.0 km/s seed, chosen by a score
whose RMS is in km/s, then refined toward its own picks. Ruling 17
(landed, 242fc89) is right on its own terms and cannot reach this
case; ruling 18's gate (ccf219b) cut that pair from 40 to 38 columns.
Why the seeded picker finds nothing there is open.
- **n04 assumed one fix.** It read the output of a run that the
  landed fix (refusing coincident receivers, the safer of the two
  this triage named) now refuses; it accepts a refusal by name
  under both `sym=` settings and still fails on the unfixed tree
  (202d20d).
- **f11 encoded the old normalization.** Its verdict is restated as
  $0.7\thinspace n_2/n_{\mathrm{live}}$, the scale `norm=y` now writes.

**2026-09-26, merge 80db8e5 (branch `fix-core-residue`).** Review
4.11's S3 and the first review's sect. 5 IBM and PLAN 6.7 items:
LANDED. `fft3 shift=y` writes a zero centred origin as `0`, never
`-0` (a smoke check, failing first); `ibm_to_ieee` refuses a word
float32 cannot hold exactly, where it had rounded 22 of 36 words
probed in the subnormal band silently, and `segy-v1.md` states the
band (`test_ibm_edges`, failing first); PLAN.md sect. 6.7's sketch
carries a dated note sending a reader to `gabbro-prov-1.md`.

**2026-09-26, merge 9db88ff (branch `fix-io`), the I/O boundary.**
Review 3.10 to 3.12 (U12, U13, U15 to U20, U24), 5.1's spec and
stderr sentence, 5.2 (F2 to F6, F10), 5.3 (F7 to F9), 5.4's python
side (F11, F13, F14, F15), 5.6 (d01, d04, d05, c03 and c04's print),
5.7 (p03), 5.8 (c01, c02), 5.9 (g01 to g05), and the first review's
4.3, 4.9's python items, sect. 5's gates (PLAN 7.4 gates 1 and 3
added, `reuse lint` and `check_licenses.py`, each loud when its tool
is absent), the `seislib` and `pickdisp` provenance entries, the
third-reader message, the licence texts in both installs and the
wheel, the setuptools pin, and the stale claims (ADR 0006, 0007,
0013, 0014; README; CONTRIBUTING): LANDED. The implementer was cut
off by a rate limit after item 5; packaging and the documentation
claims were finished by the coordinator, and `PROVENANCE.md`'s new
per-tool lines were regenerated to quote each tool's own header and
tool.toml references instead of asserting that nothing was
consulted. Meeting the libgb branch, the python reader moved to the
C rules on counts (`n1=+3`), integer `esize` (`0`, `-4`) and history
lines (a line binds only when it opens with `key=`); crosscheck
agrees on all 56 hostile cases (316 checks) and `rsf-v1.md` carries
one merged list of reader rules. After the merge, on `main`, every
suite and gate passes.

Corrections to the review, found while landing it:

- **5.8 called the adversarial mutant step sound.** It was not: a run
  that died before any scenario (a misspelled engine) printed "ok:
  rejected, every scenario". The step now requires the suite's own
  summary with every scenario failed; c01 runs all three mutant
  steps from `ci.yml` as written, with a misspelled engine (must be
  red) and the real mutant (must be green).
- **5.9's g01, second half, is withdrawn.** It said the m8r gate would
  flag an `sf_` identifier of our own as a false positive; flagging
  one is the gate's purpose. The gate as broadened on the branch did
  fail the tree on the project's own names (`rsf_shape`, the SEG-Y
  mnemonics `sfs` and `sfe`); it now fails on identifier patterns
  with each of our own names allowlisted beside its reason, and
  prints the words Madagascar, m8r and ahay as review notes that do
  not fail (PLAN.md sect. 7.4 gate 6).
- **u18 and c01 re-implemented the old gates** instead of running the
  new ones, so neither could pass after a fix. Both now exercise the
  gate itself. u18 mutates the tool's first numeric parameter in all
  53 examples through `scripts/test_examples.py`: none still passes,
  nine are exempt by construction, each with its reason, and `mask`'s
  example now shows its inclusive bound.
- **e16's script crashed on the refusal it asked for**; it now
  reports it.

**2026-09-26, the engine merge (branch `fix-engine`).** Review 1.1
(E1 to E7), 1.2 (E10 to E12), 1.3 (E13), 1.5 (E15), 1.6 (E16), 1.7
(E17), 1.8 (E18), 1.10 (E20), 1.12 (E23, E27, E28), and E9, plus the
first review's 1.4, 2.5, 2.6, 2.7 and 2.10: LANDED. One canonical
encoder, `keys.canonical`, folds every value an action's key sees
(defaults, instance state, module attributes, ndarray by its bytes,
dataclass fields, sorted sets, mixed-key dicts) and refuses at plan
time a value whose identity is its address; the walk hashes a
wrapper's own text before `__wrapped__`; the flow's own tree is
compiled from source; the driver absorbs a worker's record of a
trusted input it read afresh; `gb orphans` reads `in=` with the key's
parser; a second task naming an existing output is refused; `gb why`
follows the producer by the graph; the lock is taken over by rename;
an action's exception is one line; DAG edges match by normalised
path; the output path joins the key (engine version 2; PLAN.md sect.
6.4 and `gabbro-prov-1.md` amended); `--executor slurm` plans against
the queue and appends to `slurm_jobs.json`; `MaxArraySize` is probed,
`#SBATCH` values quoted, sidecars amended by rename; `make check` runs
the whole gate and a skipped check says so. Tests: adversarial a19 to
a32 (18 to 32 scenarios, every one failing against the previous
engine and against `mutant-never`), `test_slurm` (122 to 142),
`test_cli` (138 to 157), `test_recovery` (62 to 81); a18 now sits one
line under `GB_HDR_MAX`, and a15b and a16b hold the halves the review
showed untested: `e20_broken_variants_pass_a15_a18.sh` now catches
all five broken variants. The review scripts e01 to e07, e09 to e13,
e15 to e18, e21, e22, e28 exit 0 (e16's script was corrected to
report the refusal it asked for); e08, e14, e19, e25 stay 1, the four
rulings of sect. 9. After the merge, on `main`: every flow suite, the
C suite, reference (one skip, T7), examples and the gates pass.

**2026-09-26, merge e442d8e (branch `fix-libgb`), libgb, the CLI and
the structural tools.** Review 2.2 (T5), 2.3 (T9), 2.4 (T7), 2.5
(T8), 2.6 (T6), 3.3 to 3.5 (U4, U5, U6, U7), 3.7 (U9), 3.8 (U10),
3.9 (U11, U23), 3.12's U21 first half, 5.4's C side (F12, F14's
message, F16, F17), 5.5 (F18, F19), T12, and the first review's 4.2,
4.4, 4.5, 4.6 (dd, window, cut), 4.8, 4.9's C items and 4.10's C
items: LANDED. The reader refuses at open, by name, a negative or
malformed `n`, an overflowing shape, an `esize` that disagrees with
the format, a NUL byte, and a header past 1 MiB; the ascii reader
refuses a short body; `gbcli_output_named` holds every secondary
output to the same-file rule; the writer composes its header whole
and refuses past the cap before a byte is written, and writes it
once; `gb_discard` removes a refused output at the `done:` label of
all 58 tools that open one; `dd`, `cp`, `noise`, `mask`, `put`,
`scale` refuse a short and a long stream; shapes are held to the
reader's product before the output opens; booleans, the flag
parameters, `--`, a third positional, the expression depth, a
newline or separator in a value, coordinate windows on `d = 0`,
float-to-int saturation, the dictionary's cost, `--json` escaping,
foreign history lines kept verbatim and unbound, `put d1=abc`, and
tokens above 2^53 laid out positionally. Tests: `test_file`
(511 to 616), `test_cli` (to 192), `test_fmt`, `test_dict`,
`test_hdr`, 177 smoke checks, `crosscheck.py` (232 to 259), each
shown failing without its fix; the review scripts t05 to t09, u04 to
u07, u09 to u11, f12, f16 to f19 exit 0. The merge's two conflicts
(the secondary-output lines of `detrend` and `pickpanel`, beside the
numerical branch's finite checks) keep both changes. After the
merge, on `main`: the C suite (tools_smoke 732 checks), cmake plus
ctest, crosscheck, golden, reference, wrappers, device, examples,
the formats and plot suites, every flow suite, properties, and every
policy gate pass. Left: U21's repeated key (sect. 9), F14's python
cap (the I/O branch).

**2026-09-26, merge 95d838a (branch `fix-ctools`), the numerical C tools.**
Review 2.1 (T1 to T4), 3.1 (U1, U2), 3.2 (U3), 3.6 (U8), 3.13 (U14),
2.8 and 3.14 (T11, U22, the owned tools), 4.8's N1 and N2, first
review 4.6 in these tools, and the memory sentence of 2.7 and 3.14:
LANDED. `nmo`, `inmo`, `velan`, `resamp`, `stretch`, `slant` refuse a
non-finite axis; `offgather` and `pickpanel` refuse an empty input
before dividing; `agc`, `dip`, `eventmask` do their window arithmetic
in `int64_t` and refuse a window wider than the axis at every value;
`deburst`, `eventmask`, `winselect`, `gain`, `dip`, `threshold`,
`mutter`, `pwd`, `pwsmooth`, `psd`, `beamsteer` refuse the non-finite
or negative parameters the review named; `histogram` drops and counts
NaN samples; `quantile` leaves NaN and Inf out of the sort, says how
many, and ranks the finite values (the rule is stated in its
tool.toml); `smooth` mirrors by modular arithmetic; every message in
the 33 owned tools goes through `gb_fmt_double`; `offgather` prints
the snapped `doff` it stored; float-to-int conversions saturate
explicitly in eight tools; 33 descriptions say what the tool holds in
memory. Tests: 59 new checks in `src/cli/tests/tools_smoke.sh` (511 to
570, each shown failing on the old sources) and two reference cases
in `tests/tools/test_reference.py`; the review scripts t01 to t04,
u01, u03, u08, u14, n01, n02 exit 0. Three review scripts were
amended to the ruled behaviour (n02's quantile rule, t11's empty
output, u22's stretch sentence). Left for the libgb branch: `attr`
`%g` (t06), `disfil` (t11), `rotate` and `scale` on an empty axis
(u02), `math x5` and `scale dscale`/`rscale` (u22), `gbutil.c:210`.

## 7. Batch plan for this session

1. **Batch 3 first** (the maintainer's order): this review's plain
   defects in sect. 1 to 5 above, then the first review's sect. 4
   and 5 (4.2 to 4.10, the gate and claims list), 2.5, 2.6, 2.7,
   2.10, and the 1.4 items (`make check`, the pytest sentence, the
   clang skip message, T7's "skipped").
2. **Batch 2**, the passive numerics: the first review's 3.1, 3.2,
   3.3, 3.5, 3.6, then 3.4, 3.7 to 3.12, then this review's 4.1 to
   4.7 and S2; the phase 7 map re-derived on the wa_dnr synthetic
   after it, with what moved recorded in sect. 6.
3. The core tagged, `CORE_PIN` moved, the passive ci's cross-repo
   checkout checked.

## 8. The first review's batches 2 and 3, worked here

Status by the first review's numbering; the record is in
`critic-review-2026-09-25.md` until it lands, then here.

| # | status | record |
|---|---|---|
| 1.4 | BATCH 3 | |
| 2.5, 2.6, 2.7, 2.10 | BATCH 3 | |
| 3.1, 3.2, 3.3, 3.5, 3.6 | BATCH 2 | in that order |
| 3.4, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12 | BATCH 2 | 3.7 and 3.8 need a ruling each (the name of `norm=coherency`; D8), sect. 9 |
| 4.2 to 4.8, 4.10 | BATCH 3 | |
| 4.9 | BATCH 3, one ruling | `esize` versus `data_format` stays PENDING; the rest are bugs |
| 5 (gates, claims, provenance entries, licence texts, the `--rsf-io` message) | BATCH 3 | the DCO and AI-trailer policy and the m8r `--help` documents stay PENDING |

## 9. Rulings needed

One line each, with the recommendation; nothing here was acted on.

- **E8, the identity walk's tree boundary.** A helper outside the flow file's directory tree is not followed. Recommendation: follow any file that is not under an installed package or gabbro itself (a `site-packages` test), and say in `gb why` when a reached file was skipped.
- **E14, a header moved to another directory.** ADR 0013's amendment leaves its binary an orphan. Recommendation: `--remove` indexes every header's `in=` under the current working tree first and prints what would go, and deletes only with `--yes`; a binary any readable header names is never removed.
- **E19, `gb plan` writes files.** The phase 4 rule says never; `plan` absorbs pending records and inserts fingerprint rows. Recommendation: amend the rule to name the cache directory as the one exception, and keep absorbing (a read-only plan would report queued work as missing).
- **E25, the worker re-globs `f.fetch`.** Recommendation: the job manifest carries the planned input paths and the worker refuses when the reloaded task's inputs differ.
- **T10 and U22's memory sentences.** Sixteen whole-cube tools are per-trace or per-element. Recommendation: the sentence lands now; the streaming rewrites of `clip`, `gain`, `agc`, `eventmask` and `deburst` are phase 8 or later work, in that order.
- **U21, a parameter given twice.** Recommendation: refuse in `gbcli_parse`; a repeat is a typo more often than an override.
- **N11, a fold-aware `stack`.** Recommendation: a `count=live` option for `mean` and `rms` and a `median` op, as one feature.
- **F1, the default SEG-Y sample format.** Recommendation: code 5 (IEEE, exact) for a cube that did not come from SEG-Y; code 1 only when read or asked for; the `segy-v1.md` table corrected either way.
- **c04, the core pin.** Recommendation: pin a sha beside the tag in `meta/CORE_PIN` and print the resolved sha in every passive job.
- **c05 and the pinned runners.** Infrastructure: a venv per job, and every job a required check.
- **First review 3.7,** the name of `norm=coherency`: rename to what is built (per-window whitening) or re-derive Prieto's ensemble estimator. Recommendation: rename, and add the ensemble estimator as `norm=prieto` when wanted.
- **First review 3.8,** `eventmask` under D8: settle the spec's sentence first. Recommendation: the code's behaviour (a hard step at the RMS crossing) is the anchor; the spec's "exactly zero" ends sentence goes.
- **First review 4.9,** `esize` versus `data_format`: which side changes. Recommendation: refuse the disagreement on both sides (this review's 3.9 makes a copy refuse it regardless).
- **D6's floor, a noise pair at the default `jump=`.** Recommendation: drop a pair whose mean tier 1 quality is under 0.5 (noise pairs measured 0.03 to 0.43, signal pairs at least 0.93).
- **`pickdisp`'s quality window.** Fixed at $\pm 4$ independent frequencies. Recommendation: keep it fixed.
- **`sigmin=50` now refuses every column where a cycle is under 50 m/s.** Recommendation: keep the default; a flow with an accurate reference lowers it.
- **Tier 2's early exit at 0.4 km/s RMS** is wider than a cycle on a long pair (n07's residue, 18.7 percent at 2 Hz on 10.5 km). Recommendation: scale it to half the local cycle jump.
- **No gate compares the group arrival with the lag axis.** Recommendation: unpick a column whose arrival $r\thinspace \mathrm{d}(f/c_{\mathrm{ref}})/\mathrm{d}f$ lies past the last lag, counted and said.
- **`bandpass` and `filter` default to `pad=n`.** Recommendation: keep the default; flows set `pad=y` after `detrend`.
- **`raytomo` defaults to `epsmode=fixed`, `rdamp=0`.** Recommendation: make `lcurve` the default now that the sweep reaches the corner.
- **`hitsout=`'s $-(1 + \mathrm{rays})$ flag for a clamped cell.** Recommendation: keep it.
- **`dispersion norm=n` still divides by $n_2$.** Recommendation: the live count there too.
- **`dispersion side=`'s name.** Recommendation: `offsets=`, with `side=` kept as an alias.
- **`hvsr`'s `lnstd` is now unsmoothed** (n10's criterion). Recommendation: keep it so.
- **`hvsr`'s STA/LTA start-up.** The LTA is held at full length until the trailing window fits (landed); the review's literal "clipped to the samples present" cannot reject a spike at sample 5, since the ratio is bounded by $i/n_{\mathrm{sta}}$. Recommendation: keep the held window.
- **`xcorr`'s $\pm n/2$ lag for an even `fft1_n`** is stated as not written. Recommendation: leave it out, so no flow's shapes change.
- **Coincident receivers under `rotate=y`** are refused (landed), rather than given the self-pair sign n04 first expected. Recommendation: keep the refusal.
- **`hvsr combine=`'s default, `nakamura`,** now documented as the vector sum whose peak can differ. Recommendation: keep it.
- **A zero-power bin adds nothing to the stack**, which stays a sum. Recommendation: as landed.
- **The device's float32 subnormal denominator** can give an infinite reciprocal where the host does not. Recommendation: check on a card with the zero-power cell of the xcorr anchors (A7).
- **The core tag `pin-2026-09-26`** could not be pushed from the session (the git proxy answers 403 to a tag push). Recommendation: create it on the remote at 199eb2d with the message of the local tag, then fast-forward gabbro-passive `main` to `claude/peaceful-archimedes-h875qv`.
- **First review 5,** the DCO on merges and the AI co-author trailer policy, and the three documents on m8r `--help`: the maintainers'.

### 9a. Rulings of 2026-09-26 10:37 MDT

The maintainer ruled on the list above in its order; the rulings
are recorded here as given, with what follows from each.

| # | item | ruling | status |
|---|---|---|---|
| 1 | E8, the identity walk's tree boundary | follow any file that is not under an installed package or gabbro itself (a site-packages test), and say in gb why when a reached file was skipped | RULED; LANDED (204b7ee) |
| 2 | E14, a header moved to another directory | `--remove` indexes every header's `in=` under the current working tree first and prints what would go, and deletes only with `--yes`; a binary any readable header names is never removed | RULED; LANDED (cb83aba) |
| 3 | E19, `gb plan` writes files | amend the rule to name the cache directory as the one exception, and keep absorbing (the maintainer's clarification: the recommendation taken) | RULED; LANDED (f6d1e99) |
| 4 | E25, the worker re-globs `f.fetch` | the job manifest carries the planned input paths and the worker refuses when the reloaded task's inputs differ | RULED; LANDED (15d2ac0) |
| 5 | T10 and U22's memory sentences | the sentence lands now; the streaming rewrites of `clip`, `gain`, `agc`, `eventmask` and `deburst` are phase 8 or later work, in that order | RULED; the sentence LANDED (95d838a), the rewrites LANDED (merge d931cd0) |
| 6 | U21, a parameter given twice | refuse in `gbcli_parse`; a repeat is a typo more often than an override | RULED; LANDED (cafaec3) |
| 7 | N11, a fold-aware `stack` | a `count=live` option for `mean` and `rms` and a `median` op, as one feature | RULED; LANDED (bf4ef5d) |
| 8 | F1, the default SEG-Y sample format | code 5 (IEEE, exact) for a cube that did not come from SEG-Y; code 1 only when read or asked for; the `segy-v1.md` table corrected either way | RULED; LANDED (561130a) |
| 9 | c04, the core pin | pin a sha beside the tag in `meta/CORE_PIN` and print the resolved sha in every passive job | RULED; LANDED (gabbro-passive c8d387d, `meta/CORE_PIN` the tag and its sha, held by `make core-pin`; now `pin-2026-09-26c` at 48e0317) |
| 10 | c05 and the pinned runners | a venv per job, and every job a required check | RULED; the venvs LANDED (317ebcf in the core, 935c809 in gabbro-passive); the required checks are a repository setting, the maintainer's |
| 11 | first review 3.7, the name of `norm=coherency` | rename, and add the ensemble estimator as `norm=prieto` when wanted | RULED; LANDED (gabbro-passive 5ba4ff3, `norm=whiten` with the old name refused; ADR 0049 amended in 3ec8daa) |
| 12 | first review 3.8, `eventmask` under D8 | the code's behaviour (a hard step at the RMS crossing) is the anchor; the spec's "exactly zero" ends sentence goes | RULED; LANDED (0a27fc9) |
| 13 | first review 4.9, `esize` versus `data_format` | refuse the disagreement on both sides | RULED; LANDED (both readers refuse it by name, checked 2026-09-26) |
| 14 | D6's floor, a noise pair at the default `jump=` | not dropped automatically: a user-set parameter rather than a hard 0.5 | RULED; LANDED (27f0468) |
| 15 | `pickdisp`'s quality window | keep it fixed | RULED; no change |
| 16 | `sigmin=50` | keep the default; a flow with an accurate reference lowers it | RULED; no change |
| 17 | tier 2's early exit at 0.4 km/s RMS | scale it to half the local cycle jump | RULED; LANDED (242fc89) |
| 18 | no gate compares the group arrival with the lag axis | unpick a column whose arrival $r\thinspace \mathrm{d}(f/c_{\mathrm{ref}})/\mathrm{d}f$ lies past the last lag, counted and said | RULED; LANDED (ccf219b) |
| 19 | `bandpass` and `filter` default to `pad=n` | keep the default; flows set `pad=y` after `detrend` | RULED; no change |
| 20 | `raytomo`'s default `epsmode` | make `lcurve` the default now that the sweep reaches the corner | RULED; LANDED (f9a55f2) |
| 21 | `hitsout=`'s flag for a clamped cell | keep it | RULED; no change |
| 22 | `dispersion norm=n` divides by $n_2$ | the live count there too | RULED; LANDED (a835907) |
| 23 | `dispersion side=`'s name | `offsets=`, with `side=` kept as an alias | RULED; LANDED (8986892) |
| 24 | `hvsr`'s unsmoothed `lnstd` | keep it so | RULED; no change |
| 25 | `hvsr`'s STA/LTA start-up | keep the held window | RULED; no change |
| 26 | `xcorr`'s $\pm n/2$ lag | leave it out, so no flow's shapes change | RULED; no change |
| 27 | coincident receivers under `rotate=y` | keep the refusal | RULED; no change |
| 28 | `hvsr combine=`'s default | keep it | RULED; no change |
| 29 | a zero-power bin adds nothing | as landed | RULED; no change |
| 30 | the device's float32 subnormal denominator | check on a card with the zero-power cell of the xcorr anchors (A7) | RULED; LANDED (gabbro-passive fe86649, A7's zero-power cell, and 93bcdd9, the card divides by the denominator; passive ci run 30's cuda job passed A7 and H5 on the card) |
| 31 | the core tag `pin-2026-09-26` | made on the remote by the maintainer | LANDED; passive `main` fast-forwarded to 8c632ae |
| 32 | first review 5: the DCO on merges, the AI co-author trailer policy, the three documents on m8r `--help` | merges need a sign-off, and ci checks pushes too; never add Claude as a user, author, or co-author; as long as the GPL2 code is not touched, black-box comparison and reading `--help` are permitted, and every document says the same | RULED; LANDED: the documents in both repositories, the sign-off and AI-credit check in the core (2117927) and in gabbro-passive (9cb1a40, since bda033d the core's script run at the pin) |

### 9b. Rulings requested after the response, 2026-09-26 15:48 MDT

Each was measured on a scratch tree; sect. 9c records the rulings.

| # | item | recommendation | evidence |
|---|---|---|---|
| 33 | n07: tier 2 on the 10.5 km pair returns a curve 2.5 cycles fast | refuse a tier 2 curve more than one cycle from `ref=` (ruling 17's measure above 2), counted and said | the seeded picker's start guard stops it (a 157 m/s jump at 1.60 Hz under a tenth of the 800 to 2500 m/s band) and the flat 2.0 km/s seed wins alone; with the refusal n07 passes, tier 2 drops only that pair, and the wa_dnr maps do not move |
| 34 | the wa_dnr map above 2 Hz, +36 to +46 percent at 3 to 4 Hz | tier 1 takes no pick more than one local cycle jump from `ref=`; the column is unpicked and counted | tier 1's ridge chain slips fast (75 percent of its 3 to 5 Hz picks sit 1 to 5 cycles fast, none slow); with the rule the 192-window map is -0.7, +1.5, +1.5, +5.6, +1.1, +0.6 percent at 0.5 to 5 Hz, spread 1.6 percent (from +11.3 to +17.3 percent at 3 to 5 Hz); an ideal $J_0$ volume maps within 1.2 percent either way |
| 35 | `raytomo` is 40 percent of the wa_dnr wall time, alone on one thread | run its independent frequencies in a process pool sized by the task's cpus | 736 CGLS solves; a pool gives byte-identical maps, hits, eps and residuals at 1, 3 and 7 workers and 16.6 s to 5.9 s at 3, about 32 MB a worker |
| 36 | `raytomo`'s CGLS runs every solve to `niter=200` without reaching `tol=1e-8` | a default question: record the achieved residual per frequency, then revisit `niter=` | every one of the 736 solves hit the cap |
| 37 | wa_dnr picks its reference above its own `pick.fmax`, where the panel is under its noise floor | window the ZZ panel to `pick.fmax` (5 Hz) before `pickpanel` | `pick.qmin` 0.2 of the panel maximum is 0.196, under $1/\sqrt{23} = 0.209$; the curve from 0.53 to 5 Hz does not change |
| 38 | `offgather stackout=`'s sentence reads two ways once gaps are filled | say "summed over the receivers with a nonzero fold", as the code does | the hand-worked line checks the stack at `maxgap=0`, where both readings agree |
| 39 | `two-station-v1.md` sect. 3b against `pickdisp` | the spec states what the code does, bar what the maintainer rules otherwise | the flat sweep's top is `ref_v[0]` in the code and $1.5\thinspace v_{\mathrm{ref}}(f_{\min})$ in the spec; the 5 Hz cap on the flat references' span is not in the spec; "blended 0.35 toward the old" reads opposite to the code's 0.35 new and 0.65 old |

### 9c. Rulings of 2026-09-27, recorded 10:18 MDT

| # | ruling | status |
|---|---|---|
| 33 | not as recommended: a pick refused by default, and never picked again, may leave too little data; then, 2026-09-27: re-pick rather than drop, and find and fix the 0.5 Hz shift | RULED; LANDED (d41359b) as `repick=`, off by default: a tier 2 curve more than a cycle from `ref=` moves whole to the zero-crossing branch nearest it; `n07`'s 10.5 km pair goes from +18.2 to +0.7 percent at worst under `repick=y`, and `n07` stays open at the default. Re-picking trusts `ref=` to half a cycle: with a reference 10 percent off and six unpicked columns in 40 noisy images, a variant that re-picked after any gap put 767 of 1117 picks more than 3 percent off, the ridge alone 9. The default was flagged (two-station D8) and ruled 2026-09-27 12:16 MDT: off, set to `y` in the wa_dnr configuration; `n07` now asks for it, its reference being exact, and passes |
| 34 | as 33 | RULED; LANDED (d41359b): under `repick=y` a tier 1 candidate more than half a cycle from `ref=` is picked afresh around it; the 192-window map at 3, 4 and 5 Hz goes from +11.3, +16.1 and +17.3 percent to +2.4, +1.8 and +0.1, picks within 3 percent from 372 to 624. The 0.5 Hz shift (to $-6.8$ percent) is not the re-pick's: it lets two pairs 0.09 and 0.19 wavelengths long into tier 1, whose far-field phase is biased low there ($-36$ percent median under 0.2 wavelengths). A floor at 0.383 wavelengths, the first zero of $J_0$, takes it to +2.0 and drops no pick within 3 percent; as `minlam=`'s default it would reverse D7, so it was flagged (two-station D8); ruled 2026-09-27 12:16 MDT: `minlam=0.383` in the wa_dnr configuration only, D7's default standing |
| 35 | as recommended | RULED; LANDED (865bd9e): `solve_all` runs the frequencies in a `ProcessPoolExecutor` of the task's cpus (`OMP_NUM_THREADS`, else the affinity mask); on the 192-window picks (46 frequencies, 24 by 24) 20.6 s before, 17.6 s at 1 worker, 6.2 s at 3, 4.7 s at 7, and all six outputs byte-identical; `test_raytomo_pool` holds 1 and 3 workers to the same bytes |
| 36 | as recommended; `niter=` revisited once the recorded residuals are read | RULED; LANDED (865bd9e): the map's header carries `raytomo_iters=` and `raytomo_relres=` per frequency, and stderr says how many solves stopped at `niter=`; on the same picks the final solve of all 46 frequencies did, with a relative residual of median 0.056, upper quartile 0.21, largest 13.5; the `niter=` default stays 200 |
| 37 | as recommended | RULED; LANDED (gabbro-passive 555a738): the reference from 0.5 to 5 Hz is the same to the bit; `pickdisp` had read the reference above 5 Hz in places, so 2 of the 28 pairs change (one gains 4 picks, shared picks move at most 0.5 percent) and the map's medians move at most 0.6 m/s; `check.py`'s lines are unchanged |
| 38 | as recommended | RULED; LANDED (f83f9dd): the description and `chain-tools-v1.md` sect. 4 item 6 say it; `test_offgather_hand` checks the stack at `maxgap=0` and `1` |
| 39 | the spec states what the code does | RULED; LANDED (681fdf5): sect. 3b gives the flat references' span, the sweep's top $\max(\min(v_{\max}, 1.5\thinspace v_{\mathrm{ref},0}), v_{\min} + 0.3)$, and the blend as 0.35 of the new median plus 0.65 of the old |
