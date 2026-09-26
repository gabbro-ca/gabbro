# Critical review of `gabbro-ca` (gabbro `eac8dbc`, gabbro-passive `487408f`)

Updated 2026-09-25 13:46 MDT

External reviewer. No Madagascar source, selfdoc, wiki, or installed
m8r binary was consulted at any point; where a comparison would have
been needed to settle a question, it is listed in sect. 7. Both repos
were cloned fresh, built with `make` (zero warnings), and every suite
the prompt names was run at least twice, in different orders, against
a binary whose mtime was checked against the sources. Three
sub-reviewers worked in private copies (flow engine and concurrency;
numerics and geophysics; C, I/O boundary, provenance and claims). Every
finding marked VERIFIED below was reproduced by the sub-reviewer, and
the ones marked "re-run" were reproduced a second time by me from a
clean directory. Reproduction scripts are in the session scratchpad
(`repro/`, `groupA..D/`, `part1..3b/`, `v/`).

The short version. The engine's verification of outputs is genuinely
strong and the adversarial suite is real, but the derivation of the
task key has four verified holes, one of them reachable by typing
`make` while `gb run` is running. The passive line's two-station picker
is biased high by a known far-field term that neither the code nor its
reference includes, returns a confident wrong curve on a pair with no
causal signal, and feeds an unweighted tomography whose default
regularisation the spec itself says is wrong by four orders of
magnitude. And the clean-room discipline is rigorous as applied to the
agent and unrecorded as applied to the one human who wrote every line.

---

## 1. Foundational findings (verified from the record)

### 1.1 The clean room binds the agent and not the author

The rule in `CLEANROOM.md` sect. 5 and `CONTRIBUTING.md` sect. 2 is
that anyone who has read Madagascar source in the last twelve months
does not touch `src/libgb/` or `python/gabbro/io/rsf*`. Every one of
the 507 commits is by one author, who wrote all of `libgb`. The same
author's record, in this repository, shows him writing Madagascar
programs against `rsf.h` in the same window: the `hvsr_DRHO` port of
2026-05-07 ("a C/Madagascar port", `docs/design/cwp-cteam-audit.md`
sect. `hvsr/`), and the WA DNR deliverable's eleven `src/*.c` programs
"licensed GPL-2.0-or-later as works derived from Madagascar's librsf"
(`docs/design/wa-dnr-reproduction.md:9-12`). No attestation of the
form `CONTRIBUTING.md:101-107` prescribes exists anywhere in the tree
(grep for both sentences returns only the template). PLAN.md Appendix
A says the strict two-team form is unnecessary because "we defeat it
by not having access". The author has had access, continuously.

This is not an accusation of copying; nothing in the review found any.
It is that the project's own legal argument rests on a record, and the
record is one-sided: hundreds of lines documenting what the agent may
not read, and nothing about what the maintainer has read. A counsel
review before 1.0 (PLAN.md sect. 10, twice) will ask this first.

Three concrete lapses sit beside it:

- **The `hvsr` port was written after opening, in full, three `M*.c`
  programs that include `rsf.h`.** `gabbro-passive/docs/specs/hvsr-v1.md:4-10`
  says so ("opened in full: README.md, doc/sfhvsr.md, Mhvsr.c,
  Mhvsr_gpu.c, Mhvsr_env.c"); `third_party/hvsr/MANIFEST.toml:43`
  records the CC-BY upstream as "not fetched; read through the
  maintainer's port". The audit's own amended rule
  (`cwp-cteam-audit.md:43-51`) says a headerless `M*.c` including
  `rsf.h` is flagged exactly like a declared derivative and "reading a
  declared m8r derivative is reading m8r". The row for `Mhvsr.c` says
  "A, crosses". Both cannot be right. The provenance header on every
  `tools/hvsr/*` file names a document that was never fetched and not
  the program that was read.
- **Five `cullenyoung/M*.c` files were read in full before the rule
  caught them**, and the maintainer, who is the interested party,
  ruled it "no incident" (`cwp-cteam-audit.md:656-668`). The rule was
  tightened; the record was not written as a breach.
- **Copyright ownership is open.** `HISTORY.md:31`: "Copyright holder
  stays The gabbro authors until counsel rules on ownership." Every
  source header says "Written by Aaron Girard, Center for Wave
  Phenomena, Colorado School of Mines"; the audit's own finding
  (`cwp-cteam-audit.md:681-685`) is that CWP work belongs to the
  Center; the CLA is "NOT YET IN FORCE" (`CLA/README.md`). An
  Apache-2.0 grant from an entity that may not own the work is the
  two-years-from-now embarrassment the prompt asks about.

### 1.2 ADR 0008's rescope trigger was rewritten each time it fired

ADR 0008 set the bespoke engine's reopen trigger at 1 kLOC. At the
phase 3 gate (965 lines) it became 2 kLOC. At phase 4 (2076 lines) it
became "a soft constraint". The package today:

| `wc -l python/gabbro/flow/*.py` | 3998 |
|---|---|

Twice the soft line, four times the original. The amendments justify
each move by "the false-negative record is unbroken". Sect. 2 below
breaks it. ADR 0008 keeps one hard trigger, "a false-negative rebuild
found in the wild after 1.0"; the argument it was written to protect
is live now, before 1.0, and the ADR should be reopened on its own
terms rather than amended a third time.

### 1.3 The phase 7 exit was signed against a clause the plan no longer carries

`docs/phase-7-review.md` quotes the exit as "on an open continuous
dataset" and marks it met because the data will be "public with a DOI
in October 2026". Three problems. The data is not open today
(`wa-dnr-reproduction.md:62-79`: redistribution "to be confirmed with
the principal investigator"). PLAN.md sect. 8 was already amended on
2026-09-17 to "a real continuous array dataset", so the review declares
"not needed" an amendment it had already applied, and quotes ADR 0015's
superseded wording as the clause. And the evidence for all three
clauses is in a packet "committed nowhere", so no reviewer can check
the full run: in particular the amplitude of the correlations differed
from the deliverable's "by a constant of order 1e-6 (ours smaller)... to
be pinned with the full run" (`wa-dnr-reproduction.md:158-160`), and
nothing in either repository records that it was pinned. The velocity
map the phase closed on was made from picks of which the ridge picker
kept none and the fallback kept 41 of 66 (`:171-173`), under a
tomography with no data weights (tomography D5) and a quality that
sect. 3 shows is about one for noise.

### 1.4 Green means less than the gate names suggest

- `make test` does not run the numpy reference suite (`Makefile:213-222`;
  `reference:` is a separate target). The prompt's list is the real
  gate; the Makefile's headline target is not.
- `python3 -m pytest tests/flow` exits 5, "no tests ran": the files are
  named `test_*.py` and contain no pytest tests. `pytest tests/io`
  collects 14 tests because `test_su.py`, `test_convert.py`, and
  `test_zarr.py` are script-style and silently uncollected. A
  pytest-driven CI would report success while running nothing.
- ADR 0018's `test_threads` (same bytes at 1 and 3 threads) cannot
  fail on this build: `OPENMP` is unset under clang without libomp
  (`Makefile:94`), so both counts run one thread. The contract is
  tested only on the gcc CI leg.
- `test_reference.py:3741-3782` (T7, the only comparison of
  `seislib_pick.py` to upstream) is `try/except ImportError` and
  prints a line; seislib is not importable here and the summary still
  reads "0 failed".
- The mutant engines do fail every scenario (re-run), and mutation of
  eight tool sites (sign, 1/n, lag index, output length) is caught by
  the reference suite. The suites can fail. What they cannot see is
  what their fixtures leave out: 64-sample white noise with no drift,
  pure delays where the physics is a Bessel function, no dead traces,
  no zero spectral bins, nothing moving during a run.

---

## 2. The rebuild model (VERIFIED, ordered by consequence)

All paths relative to the `gabbro` root. "Re-run" means I reproduced
it a second time in a clean directory.

**2.1 The task key is computed after the task runs.** (re-run)
`python/gabbro/flow/graph.py:684-699` (`_record` calls `_parts` after
`_execute`), same in `_run_pool` (`:792`) and the sbatch worker
`python/gabbro/flow/slurm.py:599-611`. `_reason()` computes the five
key parts to decide, discards them, runs the task, and `_record()`
recomputes them from the inputs and tool binary as they are *then*.
Output verification cannot catch it: the recorded digest is of the
bytes the old inputs produced. Scenario: `make` while `gb run` is
running; every in-flight task is recorded under the new binary's hash
and never reruns. Under sbatch the window is the whole job.
```
r1_toctou.py   raw.txt now: version-B   out.txt: made from version-A
               plan after edit: up to date   plan --verify=hash: up to date
r12_binary_swap.py   binary now: v2   out.txt: output of binary v1   plan: up to date
```
Fix: record the parts `_reason()` already computed; in the worker,
compute parts before executing.

**2.2 An action task has no code identity.** (re-run)
`graph.py:81-89` (`identity_hash` is `None` without a binary),
`:384-397`. `Task(action=callable)` is the route every engine test and
the CLI dispatcher use; PLAN.md sect. 6.3 promises "the callable's
source hash contributing to the task key". Editing the function that
writes the output never rebuilds it:
```
r5_action_edit.sh   flow.py action edited v1 -> v2:  0 of 1 would run;  out.txt: algorithm v1
```
The same class, one level down: the 2026-09-25 `load_flow` fix
compiles the flow file itself (`cli.py:64-99`) but every module the
flow imports still goes through `__pycache__`, whose validation is
mtime plus size. `r8_pyc.sh`: `helpers.py` rewritten at the same size
in the same second runs the stale bytecode.

**2.3 `f.fetch` trusts by default and `--verify=hash` does not override trust.** (re-run)
`graph.py:206-234` (`trust=True`), `:408-412` (`_verify_of` returns
`'trust'` regardless), `cache.py:222-228` (no `stat`, even). PLAN.md
sect. 6.4: "`--verify=hash` forces full re-hashing of everything" and
trust is an explicit `--trust-inputs`. A raw file re-downloaded or
replaced by a colleague is never seen by any verb:
```
r4_fetch_trust.sh   raw.rsf replaced (new bytes, size, mtime)
                    plan --verify=hash: ok  w   0 of 1 would run;   why: w is up to date
```
`test_map.py` asserts this and calls it "the sharp edge". The default
and the escape hatch are both wrong; `gb why` should at least say
"trusted, never rehashed".

**2.4 A header longer than 64 KB is classified as self-contained and its binary is never hashed.** (re-run)
`cache.py:70` (`HDR_MAX = 1 << 16`), `:116` (returns `None`, "no
binary to follow") versus `src/libgb/hdr.h:41` (`GB_HDR_MAX 1 << 20`).
This reopens by size the exact hole a01 to a05 closed. A split header
with 88 KB of history (a few hundred chain stages with wide parameter
lines) reads fine in `gbattr`, and the binary behind it can be
rewritten at the same size:
```
r3_bighdr.py   header 87835 B   rsf_binary(): None   plan --verify=hash: up to date   out.rsf@: old data
```

**2.5 DAG edges are matched by string, not path.**
`graph.py:181-185`, `:419-434`, `:731-733`; `_declare` normalises
with `normpath` for the self-input check only (`:310-316`).
`./work/a.txt`, `work/a.txt`, and the absolute path are three files.
The consumer becomes a task whose input "no task produces", the pool
runs it beside its producer, and after `gb run` exits successfully the
terminal output is stale until the next plan (`r6_paths.py`: fresh
`--jobs 2` run raises a bare `FileNotFoundError`; after a raw edit,
`b.txt` stale, run reported success).

**2.6 Two tasks with identical computation and different outputs share one key.**
`cache.py:177-184` (task table keyed by `task_key` alone),
`graph.py:475-482` (the a14 patch rejects the record instead of
keying on output). Result: perpetual rebuild, `plan` and `run`
disagree every invocation, and under sbatch the pending records
collide at `<key>.json` (`r2_dupkey.py`, `r10_resubmit.py`).
`f.map` over inputs with a duplicate is enough.

**2.7 Submit-and-exit resubmits a still-queued DAG on the next `gb run`, and `slurm_jobs.json` forgets the first set.**
`slurm.py:367-413` (plans against the cache only), `:292-295`
(overwrites the jobs file), `lock.py:29-31` (lock released at submit).
`r10_resubmit.py` with a stub sbatch: four submissions for two tasks;
`gb cancel` knows only the second pair. Two jobs then write one output.

**2.8 `gb why` says "an input changed" and nothing else.**
`keys.py:183-184`. PLAN.md sect. 6.4 specifies the input name and both
digests and calls this the feature that "alone justifies the bespoke
engine". Both digests are in hand at the call site.

**2.9 `gb lock`, `gb repro`, and `gb graph --html` do not exist.**
`cli.py:612-727`. PLAN.md sect. 6.6 and 6.7 ("a reproducibility claim
with teeth"), ADR 0010, and `docs/phase-8-handoff.md:49,122` all
describe `gb repro`. `graph` is a shipped plotting tool, so `gb graph`
can never be the flow verb under ADR 0010's reserved-name rule.

**2.10 Smaller.** `MaxArraySize` is the constant 1000 (`slurm.py:362`),
never probed. Log directories are by task name, not key
(`slurm.py:273,298`). `#SBATCH` directives are unquoted
(`slurm.py:304-325`); a space in the flow directory breaks `--chdir`
(SUSPECTED, no sbatch here). Reporting verbs write `cache.db` without
the run lock (`graph.py:501,522`, `cache.py:254-258`) in WAL mode,
which under the documented `sbatch`-wrapping-`srun` mode means two
hosts writing one WAL database over NFS (SUSPECTED; the design
contradicts ADR 0011's "exactly one writer, ever"). The suites' work
directories are fixed paths under `/tmp`.

---

## 3. Numerics and geophysics (VERIFIED)

**3.1 `pickdisp` tier 1 omits the far-field pi/4 phase; every two-station phase velocity is biased high by about 1/(8 r/lambda).** (re-run)
`python/gabbro/passive/pickdisp.py:186-195` models the causal branch as
a pure delay, `exp(i 2 pi f r / c)`. The causal half of a diffuse-field
correlation has far-field phase `-(kr - pi/4)` (Yao and others 2006;
Lin, Moschetti and Ritzwoller 2008; Boschi and others 2013); the same
spec pins `J0(kr)` for tier 2 and notes the "eighth of a cycle" offset
(two-station-v1.md, T6) without acting on it. The reference in
`tests/tools/test_reference.py:3466-3487` builds the fixture as a
delayed pulse and recomputes the image with the module's own function,
so reference and code share the omission.
```
r=1500 m  J0 volume   f=1.56 Hz  r/lam=1.56   c_pick=1639.6  err=+9.3%   predicted +8.0%
r=3000 m  J0 volume   f=1.56 Hz  r/lam=3.12   c_pick=1564.2  err=+4.3%   predicted +4.0%
r=6000 m  J0 volume   f=1.56 Hz  r/lam=6.25   c_pick=1530.6  err=+2.0%   predicted +2.0%
```
Largest at low frequency and short pairs, which is where `raytomo`
maps it. `dispersion` is immune (the term is common to all traces), so
a flow's reference curve and its two-station picks disagree
systematically and nothing in the chain can say why. Nothing in the
spec, the tool.toml, or stderr says the picks are uncorrected.

**3.2 Tier 1 returns a complete, smooth, wrong curve with quality near one from a pair with no causal signal.** (re-run)
`pickdisp.py:564-566` transforms only the positive lags and never
symmetrises; `:197-255` follows the ridge; `:230` sets quality to the
image value, which is the real part of a unit phasor and so has a
maximum of exactly one somewhere for any input, noise included.
```
causal-only  : 81/81 picks, 1499..1500 m/s, qout mean 1.00
acausal-only : 81/81 picks, 1333 1191 1050 887 863 810 ..., qout mean 0.985, "1 pairs picked, 0 dropped"
```
A one-way field with energy on the negative lags is invisible and
yields a plausible curve. `raytomo` applies no weights (tomography D5),
so it enters the map at full weight. Two-station D6 deferred the floor
on the premise that this number is a quality; it is not. The T4
"noise-only pair is dropped" check passes only under `jump=0.05`,
thirteen times tighter than the default.

**3.3 `raytomo` silently replaces a non-positive slowness by the reference, and its defaults regularise nothing.** (re-run)
`python/gabbro/passive/raytomo.py:479`: `s = np.where(s > 0, s, s0)`,
no message, `hitsout=` still counts the cell. Tomography D2 refuses a
station outside the grid precisely because "a map that looks correct
and is wrong in a way nothing downstream can detect"; this is the same
class one line later.
```
raytomo: "1 frequencies inverted on 8 by 4 cells, 0 skipped"
velocity row 0: [1500. 1179.6 ...]   unclamped slowness: [-15.97e-4 ...]  negative cells: 1
```
Defaults (`tools/raytomo/tool.toml:159-192`): `epsmode=fixed`,
`rdamp=0`, `ndamp=0`, so the shipped default is an unregularised
least-squares; under `epsmode=lcurve` the sweep is 0.1 to 1000, and
tomography D7 records in the maintainer's own words that on the
flagship example "the map only settles between 1e4 and 1e5, and the
default sweep never reaches it, so `epsmode=lcurve` returns a corner
inside a range that is all under-regularised. The anchors hide this."
The flow works around it with explicit `epsmin=100 epsmax=1e7`
(`gabbro-passive/examples/wa_dnr/wa_dnr.json:102-105`); a user
following the tool.toml gets the wrong corner with no message. The
Fresnel-zone caveat D1 ordered into the tool.toml on 2026-09-25 is
not there.

**3.4 `bandpass` and `filter` are circular.**
`tools/bandpass/main.c:60-86`: rfft of the trace's own length,
multiply, irfft, no padding. For the chain's own `flo=0.5 nlo=4` on a
4096-sample window with 5 counts of drift, the edge burst is 2.4 times
the filtered rms over 1.7 s at each end; a 0.3 Hz sinusoid gives 2.6
over 3.2 s. The tool.toml caveat is written for "a very sharp filter
on a trace that ends loud"; the failure is the default filter on
ordinary drift. `eventmask` deliberately leaves window ends alone
(qc-chain D8), so the burst reaches `xcorr`. The reference
(`test_reference.py:1559-1600`) is 64 samples of white noise applied
with the identical circular construction.

**3.5 `xcorr norm=decon|coherency` writes NaN at any bin whose reference power is exactly zero, and `domain=time` spreads it over the whole volume, exit 0.** (both sub-reviewers, independently)
`gabbro-passive/tools/xcorr/xcorr_cpu.c:153-167`, reference power
`main.c:493-534`, same in `xcorr_cuda.cu:198,209`. `0/(0 + eps*0)`.
The numpy reference (`tests/test_xcorr.py:143-147`) has the identical
0/0. Triggers: a dead master set, a spectrally masked band, the
passive suite's own E1 synthetic (zero DC and Nyquist bins) under the
wa_dnr flow's default estimator. `bandpass flo=0.5` does not trigger
it only because float32 leaves DC at about 1e-8. The sibling tool
handles the same case (`ellipticity/main.c:348-361`).

**3.6 `ellipticity` accepts a `norm=coherency` volume and reports H/V = 1 everywhere.**
`gabbro-passive/tools/ellipticity/main.c:241-256` reads `xcorr_decon`
and never `xcorr_norm`. `xcorr-v1.md` sect. 11 item 5 flagged exactly
this on 2026-09-23. Retrograde wave, true H/V 0.70: `norm=none` gives
0.700, `norm=coherency` gives 1.000, exit 0, no stderr.

**3.7 `norm=coherency` is per-window spectral whitening, not the coherency of Prieto, Lawrence and Beroza (2009).**
`xcorr_cpu.c:158-167` divides each window's cross-spectrum by that
window's unsmoothed amplitude product before stacking; Prieto
normalises the ensemble cross-spectrum by ensemble powers. The spec's
own sentence ("the spectral whitening of Bensen... applied per pair
and window, inside the stack") describes what is built; the name and
citation do not. Phase is unaffected; amplitude is 10 to 20 percent
low at moderate SNR (3000-window simulation: SNR 1 gives 0.406 against
the coherency 0.500), so the item-5 "like for like" comparison
compares two estimators. The exact smoothing width in Prieto's text
was taken from Weemstra and others (2014) and is SUSPECTED.

**3.8 `eventmask` under D8: the cosine ramp vanishes and `pct=` controls nothing in exactly the windows the tool exists for; the spec states the opposite of the code's state.**
`tools/eventmask/main.c:255-283`. After the clip, a window where fewer
than `pct+ramp` percent of samples exceed the stack RMS has
`P_lo = P_hi = 0`: a hard step at the RMS crossing, no ramp, and the
fraction zeroed is "everything above RMS". A compact event is the
ordinary case (window with a 3 percent event: zeroed 0.089, ramp
0.000; broad event: zeroed 0.200, ramp 0.100). `qc-chain-v1.md:564`
says "the code has not been changed" and Q1 (`:390`) asserts ends are
"exactly zero"; the C comment (`main.c:250-261`) and the test
(`test_reference.py:2523-2528`, ends `== 1.0`) both implement D8. The
verification plan contradicts the anchor in both directions.

**3.9 `detrend` leaves a ramp of slope x sigma x sqrt(2/pi) at each end under default smoothing, and the test's comment claims a line check that does not exist.**
`tools/detrend/main.c:56-70,126-132`; `test_reference.py:2713` ("a
line comes off exactly") with no such assertion in 2711-2755. Line of
slope 0.01, `knot=30 smooth=15`: residual 0.234 at both ends (predicted
0.239); `smooth=0`: exact. This feeds 3.4.

**3.10 `dispersion` ignores the time origin and accepts a two-sided lag gather.**
`tools/dispersion/main.c:285-320`; `offgather` writes lag with
`o1 < 0` and all-positive offsets, so `side=` is never asked. A
symmetric gather gives spurious maxima; 67 of 200 frequency bins pick
wrong, `pickpanel corr=0.2` follows them. The wa_dnr flow guards with
`window min1=0` (`flow.py:215`); the tool says nothing, and
`side=causal|acausal` refers to the offset sign, which a passive user
will read as the lag branch.

**3.11 `xcorr` is a circular correlation and nothing a user reads says so.**
Inputs are `fft1` spectra of raw windows; the flow (`flow.py:175`,
`('fft1', {})`) pads nothing and keeps `maxlag=60` s of lags from 30 s
windows. The remedy (`fft1 n1=<2n>` first) is stated nowhere. Also
for even `fft1_n` the lag axis drops the +-n/2 sample
(`main.c:466`).

**3.12 Lesser, all verified.** `resamp` decimates by linear
interpolation with no anti-alias filter and its description defers to
a lowpass "once the spectral family provides one" (it has; a 200 Hz
tone at 500 Hz resampled to 100 Hz becomes a full-amplitude DC line).
`stack` mean divides by the full trace count, dead traces included
(`tools/stack/main.c:173`). The transverse handedness of
`xcorr rotate=y` is pinned by no anchor (A3 and A4 pass with T
flipped), the very convention the WA DNR comparison found differing.
`hvsr combine=nakamura` (the default) is the vector sum, sqrt(2) above
`rms`; Nakamura defines no such combination and the doc claim "the
peak frequency is the same under all four" is false (two horizontals
peaking at different bins: nakamura 3.9 Hz, geomean 7.8 Hz).
`two-station-v1.md:137` has the zero-crossing parity inverted (the
code is right). `add` checks shape only, not `o1`/`d1`. `winselect`'s
`lta=` box is asymmetric by one window for even `lta`.

**References that are tautological** (a numpy transcription of the C's
own loop, so a shared misunderstanding passes): `taper`, `bandpass`,
`filter`, `detrend`, `agc`, `smooth`, `eventmask`, `deburst`,
`winselect` STA/LTA, `pickdisp` T1/T2, `dispersion_ref`,
`beamsteer_ref`, the `nmo`/`inmo`/`velan` interpolants, `slant`
forward, `psd_ref`, passive A1, E2, and the hvsr chain. **Genuinely
independent**: `fft1`/`fft3` (numpy), the naive DFT in
`test_pocketfft.c`, `correlate`/`convolve` (numpy), `envelope`, `deco`
(Toeplitz solve), `psd` Parseval and variance lines, the `dispersion`
and `beamsteer` synthetic-recovery lines, `pickdisp` T3 (scipy J0),
`raytomo` R1/R2/R6, `dix`, `slant` dot test, passive A2/A4/A6/A10, E1,
H1, H4. Tolerances are fine; fixtures are the gap.

---

## 4. The C, the I/O boundary, and the CLI (VERIFIED)

**4.1 `gb orphans --remove` deletes the binary of any renamed header.** (re-run)
`python/gabbro/datapath.py:107-130`: "stale" means the header path
inverted from the mirror path does not exist; no header's `in=` is
consulted. `gbcli_output` itself tells users to "write to another
name, then mv". `mv a.rsf b.rsf; gb orphans --remove` removes
`a.rsf@`; `gbattr b.rsf` then cannot open its binary. ADR 0013 promises
`--remove` deletes "orphan and detached binaries and nothing else".

**4.2 `dd`, `cp`, `noise`, `mask` treat a short pipe as success.** (re-run)
`tools/dd/main.c:218-223`, `cp/main.c:85-102`, `noise/main.c:178-181`,
`mask/main.c:114-117`: read until zero, never compared with
`gb_size()`. The open-time guard in `src/libgb/file.c:757-766` exists
so that "`dd` and `cp` would not propagate a binary shorter than its
own header", but a pipe is unmeasurable. `cat trunc.rsf | gb dd
type=int > out.rsf` exits 0 with a header declaring 40000 bytes over
2000; the flow engine and SLURM key on exit status. `gb clip` on the
same input says "the input ended early" and exits 1, so the right
pattern exists. `tools_smoke.sh:185-193` tests only the named-file
path.

**4.3 The SU reader silently misreads big-endian files on a little-endian host.** (re-run)
`python/gabbro/io/su.py:81-101`, "host order wins a tie". Big-endian
`ns=2048` reads little-endian as `ns=8`, and `(240+4*2048)*T` is
divisible by 272 for every `T`: every big-endian SU file with 2048
samples is read as 8-sample traces, no warning (`ns=1024` fails for
trace counts divisible by 16, `ns=512` for multiples of 31).

**4.4 The expression parser recurses without bound.** (re-run)
`src/cli/gbexpr.c:69-78,165-172`. `result="$(100000 '(' ...)"` in
`math` or `expr=` in `headermath`: segmentation fault (ASAN:
stack-overflow at `gbexpr.c:183`). `GB_EXPR_MAXOPS` bounds emitted ops
only.

**4.5 A string parameter containing a newline or the packed separator writes a header no reader can parse, or one that silently changes the shape, exit 0.**
`src/libgb/hdr.c:159-170` escapes only `"` and `\`; `rsf.py:346-347`
the same; the reader splits on `\n` first. `gb put ok.rsf
label1="$(printf 'a\nn1=1\nb')" pack=y` exits 0 and `gb in` reports
`n1=1` for an `n1=4` input. `getting-started.md:404-411` promises "an
error before any output exists, not a corrupt file after".

**4.6 Float-to-int conversion is undefined for out-of-range and NaN, and the two supported architectures produce different bytes.**
`tools/dd/main.c:96`, `src/cli/gbcli.c:372,402` (window, cut),
gabbro-passive `xcorr/main.c:469`, `hvsr/main.c:192-202`. arm64 vs
x86-64 under Rosetta: `dd type=int` on 1e10 gives 2147483647 vs
-2147483648; `window min1=1e308` refuses on arm64 and selects the
whole axis on x86; `xcorr maxlag=1e300` gives n1=5 vs n1=1 with
`o1=-2863311530`. Content-addressed keys and golden checks cannot be
trusted across laptop and cluster.

**4.7 `hvsr`'s STA/LTA gate keeps NaN and Inf windows; one Inf sample collapses a receiver.**
`gabbro-passive/tools/hvsr/hvsr_cpu.c:215-232,285-288`. One NaN
vertical sample: receiver all NaN, `kept=[8 8]`, exit 0. One Inf:
ratio 4e-38 across the band. `tool.toml:52-53` sells `sthr=` as the QC.

**4.8 A write failure leaves a well-formed truncated output, and when the binary cannot be created the header is written twice.**
`src/libgb/file.c:1250-1323` (`flushed = 1` only at `:1323`, so
`gb_close` flushes again). `chmod 555 <mirror>; gb spike n1=20
rodir/new.rsf`: rc 1, two `n1=` lines. `gb in` reports a truncated
packed file as intact (`tools/in/main.c:292`, "present by
construction") while `gb_open_read` refuses it.

**4.9 Header divergences between the C and python readers.**
`n1=5abc` and `n1=3000000000`: C reads 1 silently (`file.c:196-227`),
python raises a bare `ValueError` or reads the literal. `esize=2` with
`native_float`: C trusts `esize` and short-reads with exit 0
(`file.c:334-343`), python refuses. Numeric tokens above 2^53: C's
`%.0f` prints the exact binary expansion (`fmt.c:70-86`,
`d1=99999999999999991611392`), python the shortest repr; 99 of 309
values differ, and the C token is the "misleading digits" outcome ADR
0006 set out to avoid. Python decodes the header as latin-1 and splits
on NEL (`rsf.py:137-142` vs `:480`), so its own UTF-8 `label1="Ångström"`
reads back as `"Ã`. `put d1=abc` writes it; both readers then
substitute the default silently, the behaviour `m8r-differences.md:185-188`
criticises in the reference. `rsf.create(data_format='ascii_float')`
writes raw float32 under the ascii label (`rsf.py:388,440-444`).
SEG-Y `ns` is decoded signed (`segy.py:293-298,597-606`): 40000-sample
traces are refused and written as `ns=0`. A Madagascar history line is
dropped by the first gabbro tool and its tokens become bound keys
(`file.c:527,553-568`, `k1="2"`), against the spec's "re-emitted
verbatim".

**4.10 The CLI.** Booleans are judged by first character
(`gbcli.c:273-283`: `pack=yellow` packs, `pack=nope` splits). `help=`,
`version=`, `describe=`, `verbose=` are advertised as `[bool]` params
and `gbspike n1=5 help=y` runs and stamps `help:y` into provenance.
`--pack y > l.rsf` writes a file named `y` (`gbcli.c:130-135`). `pack=`
on a pipe is documented as "ignored" and is refused. Ints accept `+5`
and `" 5"`; floats accept `inf`/`nan`/`1e400` and write `d1=inf`, after
which `gbwindow` yields `o1=nan`. Header parsing is O(keys^2)
(`dict.c:66-73`; 60000 keys: 17 s through a pipe). `pad` has a
UBSAN-flagged int overflow (`pad/main.c:123,133`). gabbro-passive's
declared-shape product overflows int64 on pipe input
(`xcorr/main.c:330,623`, `hvsr/main.c:174`, `ellipticity/main.c:264`);
the plain build survives only because the wrapped value is negative.
Konno-Ohmachi smoothing is O(nfreq^2) on the host on both backends
(`hvsr_cpu.c:168-199`; 60 s per receiver at 131072 bins).

What ASAN and UBSAN did **not** find: any memory-safety report in
`libgb`, the 67 tools, or the passive tools across 60 hostile headers
and 45 tools times 8 malformed inputs, apart from 4.4 and 4.6.
`product()` refuses int64 overflow, and every whole-cube tool fails
cleanly on a 32 GB declared shape.

---

## 5. Claims versus code and the gates (VERIFIED)

- **The gates are string presence checks described as more.**
  `check_no_m8r.py:43-56` is twelve literal regexes and exempts
  `docs/` (`:77`) while `PLAN.md:823` says it extends there;
  `rsfget_int(...)` passes. `check_provenance.py:75-108` matches three
  regexes in the first 40 lines; a body saying "pasted verbatim from a
  gpl program" passes. `check_docs.py:64-78` is `str(x).strip()`, so
  `doc="."` is 100 percent coverage. `test_examples.py:84-89` checks
  the last command's exit status and an unanchored substring;
  `cmd="{gb}spike n1=abc; echo n1=3"` passes. `check_third_party.py`
  accepts `commit="unknown"` and an empty LICENSE, and the live seislib
  manifest already exercises this (`commit = "release 1.1.4 (pypi),
  the version read on this machine"`). PLAN 7.4 gates 1 (`reuse`) and
  3 (`pip-licenses`) exist nowhere. In gabbro-passive,
  `check_third_party.py --root .` fails (`license_file none carried`,
  NOTICE does not name the hvsr upstream) and its CI does not run it;
  its `CLEANROOM.md:62-63` still says no `third_party/` exists.
- **`PROVENANCE.md` does not record "every external source consulted, per module"** (`CLEANROOM.md:91-92`). Zero entries for `seislib` or `pickdisp` (a declared translation); 50 of 67 tools never named; the passive repo's log has no `hvsr` entry.
- **The "third independent implementation" in `make crosscheck` is not in the tree.** `tests/io/crosscheck.py:345-357,472-477` loads `rsf_io.py` from outside the repo only under `--rsf-io`; `Makefile:231-233` passes neither; nothing is printed when absent. `docs/phase-8-handoff.md:19-21` describes it as held "to a third, independent implementation". Direction 2 compares a mean only; `o` is never compared.
- **Binary and wheel distributions omit the licence texts the project says must travel.** `NOTICE:22-23` says pocketfft's BSD text must be reproduced in binary redistribution; `make install` installs no LICENSE, NOTICE, or `third_party/`. The wheel carries MIT `seislib_pick.py` with no MIT notice. `pyproject.toml:33` (`setuptools>=68`) and `:52` (PEP 639 `license = "Apache-2.0"`, needs >= 77) contradict; setuptools 75.1 fails the build.
- **DCO.** 478 of 507 commits carry `Signed-off-by`; the 29 without are 23 merges and 6 ordinary commits on main; CI checks it only on PRs (`ci.yml:524-527`); `CONTRIBUTING.md:13` says "every commit". Six commits carry an AI co-author trailer with no policy anywhere.
- **Three documents disagree on whether m8r `--help` may be read** (`CLEANROOM.md:17-18`, `PLAN.md:62`, `phase-2-handoff.md:131`) and the "bare table" of parameter names PLAN.md sect. 1.2 says is the permitted form does not exist, so the parameter vocabulary's origin is unrecorded.
- **Documented behaviour the code lacks.** ADR 0007 claims three platforms and `cibuildwheel`; `ci.yml` has no aarch64 leg and never builds a wheel. ADR 0006:64-65 "does not emit an m8r-style history line" contradicts its own amendment and every file written. ADR 0013:105-106 "no absolute path can produce `myhome`" is false for `/myhome/x.rsf`. README says 52 tools (67), 310 checks (thousands), "Phase 7 is next" (closed). `GB_VERSION` is `"0.0.0"` in every history line. PLAN.md sect. 6.7's sidecar sketch has fields the normative spec renamed. `segy-v1.md:336-339` claims IBM decoding "without rounding"; it is not exact in the float32 subnormal band.
- **CUDA float32 accumulation** likely drifts past the 1e-4 cpu/cuda gate at production window counts (numpy replica: 1e5 windows 2.3e-5, 5e5 windows 1.25e-4; the gate is tested at <= 4000). SUSPECTED, no card.

---

## 6. The three things to fix first

1. **Record the task key from the parts computed before execution, and give python code an identity.** Findings 2.1 and 2.2 are the release-blocking false negative PLAN.md sect. 6.4 names, reachable by `make` during a run and by editing a helper. Both fixes are small (keep the parts `_reason()` computed; hash `inspect.getsource` plus the module file, or refuse `action=` outside tests), and until they land the "unbroken false-negative record" that justified ADR 0008's three amendments is not true. Do 2.3 (`--verify=hash` beats trust) and 2.4 (`HDR_MAX = GB_HDR_MAX`) in the same afternoon; each is one line. Then reopen ADR 0008 on its own terms.

2. **Make the two-station picker honest and the tomography loud.** Add the pi/4 far-field term to tier 1's image (3.1), replace `qout` with something that is not one for noise or drop noise pairs by construction (3.2), stop clamping slowness silently and ship a default sweep that brackets the flagship example (3.3). The phase 7 velocity map was made by the fallback picker with no quality and an L-curve the spec says is wrong; every user's first map will be too, biased fast at long periods, and there is no diagnostic that will tell them.

3. **Write the human half of the clean-room record, and decide `hvsr` by policy.** One attestation from the maintainer in the form `CONTRIBUTING.md:101-107` already prescribes, dated, in the tree; a ruling, written down, on whether an `M*.c` program the maintainer wrote himself may be read (today the audit rule says no and the hvsr spec says it was); and the ownership question in `HISTORY.md:31` put to counsel before any public release. None of this is code, all of it is the thing PLAN.md sect. 1 says the project exists to be able to show, and it is cheaper now than after 1.0. Fix 4.1 (`orphans --remove`) the same day; it destroys data on the documented rename path.

---

## 7. What could not be assessed, and what it would take

- **Anything requiring the reference implementation's behaviour**: whether `esize` should win over `data_format`, whether hex floats or the 1 MiB header cap or history-line tokens binding as keys match the reference, whether any `tool.toml` text mirrors selfdoc. The clean-room constraint forbids the comparison; findings 4.9 need a maintainer with the black-box probe scripts to decide which side changes.
- **CUDA**: `xcorr_cuda.cu`, `hvsr_cuda.cu`, the A7/H5 agreement gates, multi-GPU partitioning, the roofline tables. No card, no `nvcc`. Findings 3.5 and 5's last bullet are by inspection and simulation.
- **SLURM**: `afterok` on a cancelled producer, `--requeue` after `NODE_FAIL` mid-write, `sacct` formats, `#SBATCH` quoting, `srun` step packing. No scheduler; the mocked suite proves bookkeeping against a stub and does not claim more.
- **Network filesystems**: SQLite WAL with two hosts (2.10), `fclose` errors on NFS or Lustre, coarse-mtime stat tiers on BeeGFS, which is where the WA DNR chain actually runs.
- **The phase 7 evidence**: the review packet (`gabbro_wa_timing/`), the full-run comparison against `ZZ9.rsf`, and the amplitude constant. Off-repo by design; a reviewer needs read access to it or a committed summary with hashes.
- **OpenMP determinism** of the threaded tools (ADR 0018): this build has no OpenMP.
- **Colorado School of Mines IP policy** and the `hvsr_DRHO` upstream's contents beyond its include and licence lines.
- **aarch64 Linux, big-endian hosts, the external `rsf_io.py` reader**, and the local-only corpus halves of `make crosscheck` and `make corpus`.

---

## 8. What is well built (one line each)

- Output verification by content, header plus binary, on every plan: ABA, corruption, truncation, and tampered pending records cannot survive.
- Hash-while-writing is guarded correctly: byte count must equal size, file must be self-contained, any failure discards, SIGPIPE attributed to the first failing stage.
- The run lock (`link(2)` on a written temp file, dead-pid takeover, SIGTERM release) and corrupt-`cache.db` recovery.
- Mutant engines run in CI against the shipped engine; the reference suite catches sign, 1/n, lag-index and length mutations in every tool tried.
- `fft1`, `fft3`, `psd`, `envelope`, `correlate`, `convolve`, `deco`, `agc`, `smooth`, `taper`: numpy- or scipy-exact and honestly documented.
- `beamsteer`, `dispersion`, `pickpanel`: conventions stated as equations, the D7 hazard written where the user meets it.
- `raytomo`'s operator, CGLS and Laplacian are correct to roundoff; `hvsr`'s DPSS matches scipy to 6e-8; `xcorr`'s lag sign, involution fill and water level are as claimed and bit-identical across runs.
- No ASAN or UBSAN report in `libgb` or the tools apart from 4.4 and 4.6; the size guard lives once in the library; every CLI value is type-checked before a tool runs.
- pocketfft is hash-identical to upstream BSD-3; seislib is MIT with matching upstream hashes; obspy is genuinely off the runtime path; the link-map gate is a real `nm`/`otool` check.
- The CWP_CTEAM audit is candid, SHA-pinned, and records its own mistakes; ADR 0004 was kept and marked wrong rather than deleted.
- History lines carry no timestamp or host, so byte-identical reruns are byte-identical.
