# Response to the internal review of 2026-09-26

Updated 2026-11-30 12:17 MST

We thank the reviewer for the second pass. Every finding arrived as a
script that exits 1 while its defect is present, so each answer below
can be checked by running it. This document answers
`docs/design/reviews/2026-09-26-internal.md` (gabbro `5d49867`,
gabbro-passive `c07e705`) section by section. The record by the
review's own numbering, with the test that landed beside each fix, is
`docs/design/critic-review-2026-09-26.md` (the 'triage'); the
maintainer's 32 rulings are its sect. 9a and are summarized in sect. 8
here.

We state the result first. Of the review's 127 finding scripts, 126
exit 0 on the trees as they stand at 12:50 MDT today. The one that
does not, n07, is `pickdisp`'s tier 2 walk on the 10.5 km pair of the
$J_0$ synthetic, and it is open (sect. 6). Both `main` branches are
green in ci.

## 1. The state of both trees

- **gabbro `main` at `2785d74`.** ci run 191 is green on all nine
  jobs: the C core on ubuntu24 (python 3.13), rocky9, rhel8 and macOS
  (arm64, clang); asan with ubsan; the flow engine suites with their
  mutant inversions; the one-node SLURM job; the policy gates; and the
  new sign-off job.
- **gabbro-passive `main` at `50d1e20`.** ci run 29 is green on all
  four jobs, the cuda job on a card included.
- **gabbro-passive `claude/peaceful-archimedes-h875qv` at `aa33f03`.**
  It carries rulings 9, 10 (the venvs), 11 and 30, the device quotient
  of sect. 5, three example flows and the sign-off documents. It waits
  for a core tag at `2785d74`; the agent session's git proxy refuses
  tag pushes, so the maintainer creates it. Against that commit the branch
  passes `make WERROR=1`, `check`, `test`, `examples` (7 run) and
  `exampleflows` (3 run).
- **The review scripts.** We ran all 127 between 12:49 and 12:50
  MDT: the engine, tool and boundary scripts against gabbro `2785d74`,
  and the numerics scripts against that core with gabbro-passive
  `aa33f03` built against it. c03 and c04 exit 0 against passive `main` and against
  the branch.

## 2. The three things to fix first (review sect. 6)

All three are closed. First, the parser's leniency at the array index
and the files left behind: every tool the review named refuses a NaN,
a non-finite axis, an out-of-range window or an empty axis before it
indexes or divides (`95d838a`; `rotate` and `scale` on an empty axis
only today, `0f4d0c2`). libgb refuses a malformed shape at open, and
`gb_discard` removes a refused output at the `done:` label of all 58
tools that open one (`e442d8e`). Second, the action identity: one
canonical encoder, `keys.canonical`, folds every value an action's key
sees and refuses at plan time a value whose identity is its address;
a15b, a16b and a18 at the header cap catch all five broken variants of
e20 (`5102c7e`). Third, the passive numerics and the SEG-Y default:
4.1 to 4.7 landed before the wa_dnr re-derivation (`75782d2` in the
core, the gabbro-passive commits of sect. 3), and a cube that did not
come from SEG-Y is now written as IEEE, code 5, by ruling 8
(`561130a`).

## 3. Point by point

Commits are gabbro's unless marked (p) for gabbro-passive. A merge
commit stands for the branch whose record in the triage's sect. 6
names the item. "Ruling n" is row n of the triage's sect. 9a.

### Sect. 1, the engine

| # | answer | commits |
|---|---|---|
| 1.1 E1 to E7 | one canonical encoder folds plain values, dataclass fields, sorted sets and ndarrays by their bytes, follows code, and refuses an address identity at plan time with a sentence; a wrapper's own text is hashed before `__wrapped__` | `5102c7e` |
| 1.1 E8 | ruling 1: follow any file not under an installed package or gabbro itself; `gb why` names what it reached and did not follow | `204b7ee` |
| 1.1 E9 | the flow's own tree is compiled from source | `5102c7e` |
| 1.2 E10 to E12 | action parameters go through the same encoder | `5102c7e` |
| 1.3 E13 | the driver absorbs a worker's record of a trusted input it read afresh | `5102c7e` |
| 1.4 E14 | ruling 2: `--remove` reads every header's `in=` first, prints what would go, and deletes only with `--yes`; a binary a readable header names is never removed | `cb83aba` |
| 1.5 E15 | `gb orphans` reads `in=` with the library's parser | `5102c7e` |
| 1.6 E16 | a second task naming an existing output is refused at `Flow.add` | `5102c7e` |
| 1.7 E17 | `gb why` follows the producer by the graph | `5102c7e` |
| 1.8 E18 | the stale lock is taken over by rename | `5102c7e` |
| 1.9 E19 | ruling 3: the phase 4 rule names the cache directory as the one place `gb plan` writes, and `plan` keeps absorbing pending records | `f6d1e99` |
| 1.10 E20 | a18 one line under `GB_HDR_MAX`; a15b swaps the binary from a separate process; a16b edits a helper | `5102c7e` |
| 1.11 E25 | ruling 4: the job manifest carries the planned inputs, and the worker refuses a reloaded task whose inputs differ | `15d2ac0` |
| 1.12 E23, E27, E28 | the worker's temp record carries its pid; `lineage` splits at the last ` < `; an action's exception is one line naming the task | `5102c7e` |
| 1.12 E24, E26 | SUSPECTED; unchanged. E24 needs a scheduler case; E26 is documented behavior | none |

### Sect. 2, the core tools `add` to `interleave`

| # | answer | commits |
|---|---|---|
| 2.1 T1 to T4 | range checks written so NaN fails them, window arithmetic in `int64_t`, non-finite values refused up front | `95d838a` |
| 2.2 T5 | `gbcli_output_named` holds every secondary output to the same-file rule | `e442d8e` |
| 2.3 T9 | the writer composes its header whole and refuses past the cap before a byte is written | `e442d8e` |
| 2.4 T7 | `gb_discard` in every tool that opens an output; metadata copied before the output opens | `e442d8e` |
| 2.5 T8 | the reader refuses a negative `n` or an overflowing product at open, by name | `e442d8e` |
| 2.6 T6 | every message through `gb_fmt_double`, `attr` included | `95d838a`, `e442d8e` |
| 2.7 T10 | ruling 5: 33 descriptions say what the tool holds in memory; the streaming rewrites of `clip`, `gain`, `agc`, `eventmask` and `deburst` are queued in that order | `95d838a` |
| 2.8 T11 | the check or the sentence, one each; `deburst`'s sentence reworded to the code | `95d838a`, `e442d8e` |
| 2.9 T12, T13 | `cat` and `interleave` refuse a grown axis past `INT_MAX`; the python readers moved to the C rules | `e442d8e`, `9db88ff` |
| OpenMP | held; no change | none |

### Sect. 3, the core tools `mask` to `winselect`, codegen and the contract

| # | answer | commits |
|---|---|---|
| 3.1 U1, U2 | six tools refuse a non-finite axis; `offgather` and `pickpanel` refuse an empty input before dividing, and `rotate` and `scale` now do too | `95d838a`, `0f4d0c2` |
| 3.2 U3 | the boundary indices checked | `95d838a` |
| 3.3 U4 | the reader's product is held on the write handle before `gb_open_write` | `e442d8e` |
| 3.4 U5, U6 | `window` keeps an empty axis; `stack` refuses one | `e442d8e` |
| 3.5 U7 | a coordinate window on $d = 0$ is refused, in `cut` too | `e442d8e` |
| 3.6 U8 | `smooth` reflects by modular arithmetic | `95d838a` |
| 3.7 U9 | with 2.4 | `e442d8e` |
| 3.8 U10 | `dd`, `cp`, `noise`, `mask`, `put`, `scale` refuse a short and a long stream | `e442d8e` |
| 3.9 U11, U23 | an `esize` that disagrees with the format is refused at open by both readers | `e442d8e`, `9db88ff` |
| 3.10 U12 | the python tokenizer splits, then matches | `9db88ff` |
| 3.11 U13 | `pickdisp` and `raytomo` share the plot parser | `9db88ff` |
| 3.12 U15 to U21, U24 | codegen holds its inputs, the reserved verbs and the wrappers' types; the example gate matches whole lines; the python tools share one grammar and one stamp; a third positional is refused; ruling 6: a repeated key is refused | `9db88ff`, `e442d8e`, `cafaec3` |
| 3.13 U14 | with 2.6 | `95d838a` |
| 3.14 U22 | the check or the sentence, one each (`math x5` and `scale dscale` in the libgb branch) | `95d838a`, `e442d8e` |
| 3.15 U25 | SUSPECTED; a `mem=`-style ceiling is a feature; unchanged | none |

### Sect. 4, numerics and geophysics

| # | answer | commits |
|---|---|---|
| 4.1 N4, N12 | two receivers at one point under `rotate=y` are refused, host and device; ruling 27 keeps the refusal | (p) `1633f95` |
| 4.2 N7, N8 | the width floor is the smaller of `sigmin=` and the local cycle jump; an unseparated column is refused and said; a coincident pair is counted and named; ruling 17 scales tier 2's early exit to half the cycle; ruling 18 unpicks a column whose group arrival lies past the last lag. n07 still exits 1 (sect. 6) | `db12f35`, `242fc89`, `ccf219b` |
| 4.3 N13 | `norm=y` divides by the live count and writes `dispersion_live=`; ruling 22 does the same for `norm=n` | `802c4a9`, `a835907` |
| 4.4 N3 | the STA/LTA sweep starts at the first full STA with the LTA held (ruling 25); a window holding a NaN or Inf is rejected | (p) `bc1fbc4`, `2d4bd33` |
| 4.5 N6 | Konno-Ohmachi smooths every bin and the band is cut after | (p) `5e4d1e4` |
| 4.6 N5, N10 | impossible taper counts refused; `lnstd` centred on the windows' own log-mean, unsmoothed (ruling 24) | (p) `c87df21`, `e706ac8` |
| 4.7 N9 | `xcorr_nwin=` written; a capped `maxlag=` said | (p) `a54fd26`, `0e48563` |
| 4.8 N1, N2, N11 | `histogram` drops and counts NaN; `quantile` ranks the finite values and says how many it left out; ruling 7: `count=live` for `mean` and `rms`, and a `median` op | `95d838a`, `bf4ef5d` |
| 4.9 | six fixtures (F01, F02, F04, F05, F06, F23) join `tests/tools/test_reference.py` as the independent line of each affected test; all 23 fixture scripts exit 0 | `06081cb` |
| 4.10 | re-derived after 4.1 to 4.7; landed in part (sect. 6) | (p) `8c632ae` |
| 4.11 S1, S2, S3 | S1: gabbro-passive ci now runs the cuda job on a card; S2: `ellipticity` refuses `o1 != 0` under `side=`; S3: `fft3` writes a zero centred origin as `0` | (p) `50d1e20`, (p) `a4c66fe`, `80db8e5` |

The wa_dnr synthetic of `make_synthetic.py --nt 3000 --nwin 64 --nsta
8`, whose curve is $c(f) = 800 + 1200\thinspace e^{-f/2}$ m/s, moved as
follows between the builds the review saw and batch 2:

| quantity | before | after |
|---|---:|---:|
| picks, median relative error | +65.7 % | +12.6 % |
| picks, rms relative error | 104.0 % | 39.2 % |
| map bias, mean over 46 frequencies | 72.8 % | 29.8 % |
| map bias at 0.5, 1, 2, 4 Hz | +36, +41, +50, +95 % | -3, +7, +17, +46 % |
| map lateral spread, mean | 20.5 % | 11.9 % |

### Sect. 5, the I/O boundary

| # | answer | commits |
|---|---|---|
| 5.1 F1 | ruling 8: code 5 for a cube that did not come from SEG-Y, code 1 only when read or asked for; `segy-v1.md`'s table corrected | `561130a`, `9db88ff` |
| 5.2 F2 to F6, F10 | `hdr=` naming either cube is refused; `ns` and `dt` decode unsigned, and a `d1` SU cannot hold is refused rather than written as `dt=0`; `o1` travels exactly through `delrt` and `tscal`; `d1 <= 0` is refused; the settled byte order is said; the SU tie takes a second signal | `9db88ff` |
| 5.3 F7 to F9 | a missing zarr chunk is refused with the count absent; a group or a malformed attribute is refused by name; the plot scale is taken over the finite samples and the count left out printed | `9db88ff` |
| 5.4 F11 to F17 | python: F11, F13, F14, F15; C: F12, F14's message, F16, F17; and the readers' last disagreement, `ascii_float`'s element width, today | `9db88ff`, `e442d8e`, `b71bac4` |
| 5.5 F18, F19 | a stale link names the tool it carries; `--` ends the options | `e442d8e` |
| 5.6 d01, d04, d05, c03, c04 | fixed as found; ruling 9 pins a sha beside the tag in `meta/CORE_PIN` | `9db88ff`, (p) `c8d387d` |
| 5.7 p03 | joins the policy gates | `9db88ff` |
| 5.8 c01, c02, c05 | c01 and c02 as found; ruling 10: a fresh venv per job; every job a required check is a repository setting, the maintainer's | `9db88ff`, `317ebcf`, (p) `935c809` |
| 5.9 g01 to g05 | fixed as found, less g01's second half (sect. 4) | `9db88ff` |

The first review's batches 2 and 3, which the maintainer ordered
worked in the same session, are in the triage's sect. 8 and landed in
the same branches: 1.4 and 2.5 to 2.10 in `5102c7e`; 3.1 to 3.4, 3.9,
3.10 and the core half of 3.12 in `75782d2`; 3.5, 3.6, 3.11 and the
passive half of 3.12 in gabbro-passive batch 2; 3.7 renamed to
`norm=whiten` by ruling 11 (`3ec8daa`, (p) `5ba4ff3`); 3.8 by ruling 12
(`0a27fc9`); 4.2 to 4.10 in `95d838a`, `e442d8e` and `9db88ff`; and
sect. 5's DCO, AI-credit and `--help` documents by ruling 32
(`2ee9144`, `2117927`, (p) `9cb1a40`).

## 4. Where we differ from the review

This section lists the points where we changed a script rather than
the code, or kept a behavior the review asked us to change.

First, five scripts encoded one fix among several, or re-implemented
the gate they tested, and so could not pass after a correct fix. u18
and c01 now drive `scripts/test_examples.py` and the mutant steps of
`ci.yml` as written; e16 crashed on the refusal it asked for and now
reports it; n04 accepts a refusal by name under both `sym=` settings,
since we refuse coincident receivers rather than sign them (ruling
27); f11's verdict is restated as $0.7\thinspace n_2 / n_{\mathrm{live}}$, the
scale `norm=y` now writes. Each still fails on the unfixed tree. n02,
t11 and u22 were amended to the ruled behavior of `quantile`, an empty
output and `stretch`'s sentence.

Second, we withdraw the second half of g01. It said the m8r gate would
flag an `sf_` identifier of our own as a false positive; flagging one
is the gate's purpose. The gate as broadened did fail the tree on our
own names (`rsf_shape`, the SEG-Y mnemonics `sfs` and `sfe`), so it
now fails on identifier patterns with each of our names allowlisted
beside its reason.

Third, the review's 5.8 called the adversarial mutant step sound. It
was not: a run that died before any scenario, from a misspelled
engine, printed "ok: rejected, every scenario". The step now requires
the suite's own summary with every scenario failed.

Fourth, n07's tier 1 walk was partly the fixture's. The 10.5 km pair's
group arrival lies past the fixture's 8 s of lag above approximately
4.4 Hz, so the image there followed noise; with 16 s of lag the old
code picks within 0.004 percent. The width refusal of 4.2 covers that
band at the default `sigmin=`.

Fifth, 4.4's literal remedy, an LTA clipped to the samples present,
is a challenge for a spike near the start of a window: the ratio is
then bounded by $i / n_{\mathrm{sta}}$, so a spike at sample 5 cannot
cross the threshold. Our current preference is to hold the LTA at full
length until the trailing window fits (ruling 25). A case the held
window misses would be welcome as a script.

Sixth, we refused the `esize` disagreement at open (3.9) without
waiting on the first review's pending 4.9, since a raw copy must not
change the answer whichever side wins; ruling 13 later chose refusal
on both sides.

## 5. Our errors, conceded

We record five errors of our own made while answering the review,
each corrected.

First, our diagnosis of n07's tier 2 residue was wrong. We attributed
it to the fallback's early exit at 0.4 km/s RMS, and ruling 17 scaled
that exit (`242fc89`), but it cannot reach this case: the
reference-seeded tier 2 picker returns no picks on the 10.5 km pair at
any preset or step, with 8 s or 16 s of lag, so the curve comes from
the flat 2.0 km/s seed. The triage carries the correction, dated 11:25
MDT.

Second, after batch 2 the card failed H5, and our first guess (the
smoothing over every bin) was wrong. A diagnostic ((p) `d5ffbd1`)
placed the disagreement in the log std row alone, $5.4 \times 10^{-4}$
against a tolerance of $10^{-4}$, while every smoothed row agreed to
approximately $2 \times 10^{-6}$. Batch 2 made that row the spread of
the unsmoothed per-window ratios, so the card's float32 rounding
reached the output undamped. The card's taper products, transforms
and ratios are now double ((p) `50d1e20`), and ci run 29 is green on
the card.

Third, the device's `xcorr` stack kernel under `decon` and `whiten`
multiplied by a reciprocal of the denominator, which is infinite for a
float32 subnormal where the host's quotient is finite. We found it by
emulating in float32 the zero-power cell that ruling 30 adds to A7.
The kernel now divides, as the host does ((p) `93bcdd9`); the card
confirms it only once the branch lands on passive `main`.

Fourth, our record said the two readers agreed on all 56 hostile
cases (`9db88ff`), while the review's own `crosscheck_hostile` (61
cases) still found one: the python reader reported `esize=4` for
`ascii_float`, which has no width on disk and which the C reader
reports as 0. It now reports 0 (`b71bac4`), and `tests/io/crosscheck.py`
compares the element size of every hostile case.

Fifth, u02's `rotate` and `scale` half was recorded as left for the
libgb branch and was not taken up there, so it stayed open until today
(`0f4d0c2`).

We also note that three phase 8 documentation changes turned gabbro
`main` red in ci: tutorial 1's locale-dependent `ls`, macOS's `/var`
symlink under `gb repro`, and python 3.13's `pathlib` package in the
rebuild guide (run 188, fixed in `28f3896`). Each was reproduced
locally before the fix.

## 6. What remains open

- **n07, tier 2 on the 10.5 km pair.** The walk is +18.2 percent at
  2.06 Hz against a $\pi/4$ bias of +0.97 percent. Why the seeded
  picker returns nothing there is not yet diagnosed.
- **4.10, in part.** The map follows the curve below about 2 Hz and is
  biased high above it, by +36 to +51 percent at 3 to 5 Hz; the
  residue sits in the picks above 2 Hz.
- **4.9, in part.** Six of the 23 fixtures are in the suite; the other
  17 remain review scripts. Which class (b) tests still lack an
  independent line has not been re-audited.
- **The passive branch.** Rulings 9, 11 and 30, the device quotient
  and the passive venvs reach passive `main` with the next core tag;
  ruling 30's card check runs then.
- **Rulings 5 and 10.** The five streaming rewrites are queued; the
  required checks are a repository setting.
- **SUSPECTED E24, E26 and U25,** unchanged.
- **`scale axis=0` on an empty input** writes an empty output, while
  `axis=1` now refuses; we noticed it today and left it.

The review's sect. 7 is answered in part. ci has run a one-node SLURM
cluster since `9d23932` (2026-09-01, before the review), and run 191
ran it with ruling 4's manifest in place; the cuda code now runs on a card
in gabbro-passive ci; ci's macOS leg is arm64 with clang, and the
float-to-int conversions of 2.1 now saturate explicitly. A shared filesystem,
Wendian, the real WA DNR data and T12 at 12 GB remain unassessed.

## 7. Observations for the next pass

We note these observations, made while writing the phase 8 example
flows; none is yet diagnosed. `velan`'s semblance peak sits two to
three samples off $t_0$ on a tilted ridge; `hvsr_peak`'s H/V is two
to three percent above the analog response; `pickpanel`'s reference
departs from the synthetic's above 6 Hz; and `raytomo` is the
single-threaded share of the wa_dnr run. `check_no_m8r.py` exempts
`docs/`, though PLAN.md sect. 7.5.3 gate 10 asks it to check prose
there; that is the maintainer's. Lastly, u16 writes `tools/oddname`
into the tree it tests, so a parallel run of the scripts can fail u18;
we ran the two serially.

## 8. The rulings

The maintainer ruled on 2026-09-26 at 10:37 MDT. The full text is the
triage's sect. 9a.

| # | item | ruling | state |
|---|---|---|---|
| 1 | E8 | follow any file outside installed packages and gabbro | landed `204b7ee` |
| 2 | E14 | read every header first; delete only with `--yes` | landed `cb83aba` |
| 3 | E19 | the cache directory is the one exception | landed `f6d1e99` |
| 4 | E25 | the manifest carries the planned inputs | landed `15d2ac0` |
| 5 | T10, U22 | the sentence now; five rewrites queued | sentence landed `95d838a` |
| 6 | U21 | refuse a repeated key | landed `cafaec3` |
| 7 | N11 | `count=live` and a `median` op | landed `bf4ef5d` |
| 8 | F1 | code 5 unless from SEG-Y or asked | landed `561130a` |
| 9 | c04 | a sha beside the tag | (p) branch `c8d387d` |
| 10 | c05, runners | a venv per job; required checks | venvs landed `317ebcf`, (p) branch `935c809` |
| 11 | first 3.7 | rename to `norm=whiten` | ADR `3ec8daa`; (p) branch `5ba4ff3` |
| 12 | first 3.8 | the hard step is the anchor | landed `0a27fc9` |
| 13 | first 4.9 | refuse on both sides | landed |
| 14 | D6's floor | a user-set parameter, off by default | landed `27f0468` |
| 15 | quality window | keep fixed | no change |
| 16 | `sigmin=50` | keep | no change |
| 17 | tier 2 exit | half the local cycle jump | landed `242fc89` |
| 18 | group arrival | unpick past the last lag | landed `ccf219b` |
| 19 | `pad=n` default | keep | no change |
| 20 | `raytomo` `epsmode` | `lcurve` by default | landed `f9a55f2` |
| 21 | `hitsout=` flag | keep | no change |
| 22 | `norm=n` | the live count | landed `a835907` |
| 23 | `side=` | `offsets=`, `side=` an alias | landed `8986892` |
| 24 | `lnstd` | unsmoothed | no change |
| 25 | STA/LTA start | the held window | no change |
| 26 | $\pm n/2$ lag | leave it out | no change |
| 27 | coincident receivers | refuse | no change |
| 28 | `combine=` default | keep | no change |
| 29 | zero-power bin | as landed | no change |
| 30 | device subnormal | A7 gains the cell | (p) branch `fe86649`, `93bcdd9` |
| 31 | the core tag | made by the maintainer | done |
| 32 | DCO, AI credit, `--help` | sign-off on merges; no AI credit; black-box and `--help` only | landed `2ee9144`, `2117927`, (p) `9cb1a40` |
