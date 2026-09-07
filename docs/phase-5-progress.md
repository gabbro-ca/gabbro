# Phase 5 progress

The running record of where phase 5 stands, for whoever picks it
up next on whichever machine. `docs/phase-5-handoff.md` is the
brief and does not change; this file says which of its items are
done, what landed with each, what the other machine still owes,
and what is next. Newest entry first. Update it in the same
commit series as the work it records.

## 2026-09-07, mac (worktree a): the phase closes at its gate

The refusal audit is in (`docs/design/pet-peeves.md` rows 22 to
27), the review packet stands at `docs/phase-5-review.md` with
every ci run it names verified green, the manual carries the
two-kinds-of-name rule, and the phase 6 handoff is written
(`docs/phase-6-handoff.md`: formats and plotting; the segy-v1 spec
and both license audits are its pre-work, already in tree). What
remains of phase 5 is Aaron's hand alone: the sect. 8 rulings,
above all on the count against the imaging deferral. Pet-peeve 18
waits on his slurm findings and can land inside phase 6; --cas
stays armed. This file's phase 5 duty ends here; phase 6's record
starts fresh when its first item lands.

## 2026-09-06, mac (worktree a): item 6 done, and math's grammar settled

The dip family is in, one commit each: pwd (the destructor, a
three-point Lagrange shift exact through quadratics with the
stencil clamped at the axis ends), dip (Gauss-Newton on pwd's
residual, box-smoothed over rect1=/rect2=, stepped by at most a
sample per trace, clipped to pmax=), and pwsmooth (the triangle
along the dip, stepping by the leaving trace's slope, pwd's own
pairing). All three speak grid slope, time samples per trace. The
registry stands at 52 tools. The family's closed forms all live
on one fixture, the ramp t - 0.5 x: pwd annihilates it at its own
slope and leaves exactly s minus the true dip at a wrong one, dip
reads 0.5 in a single exact pass, and pwsmooth passes it through
untouched; the dip reference also states honestly that the
three-point stencil's phase error grows as k cubed, and tests at
a wavenumber where the estimate is accurate rather than hiding
bias in a loose tolerance.

Also this session, by Aaron's ruling: math takes result= for its
expression (expr= the traditional synonym), and its destination
takes all five forms like every other tool, -o/--output included.
Every call site in the tree moved with it.

Two working notes. gcc 13's -Wuse-after-free caught a real bug in
nmo and inmo's vel= refusal path (message printed after the free);
clang never flags it, the fourth compiler-specific catch this
week, and the two-toolchain ci keeps earning its keep. And never
run codegen while an unfinished tool.toml sits in the tree: a
half-drafted pwd leaked into a regeneration and left one commit
short a generated file, caught and repaired before ci said it.

Next: item 7 (--cas and pet-peeve 18) when a flow wants them, or
whatever Aaron points at; the imaging half stays deferred per the
entry below.

## 2026-09-06, mac (worktree a): item 5's velocity half is in

Five tools, one commit each, worked and merged from the gabbro-a
worktree under the new convention: nmo (linear interpolation on
the hyperbola, v= or a vel= trace on the exact time axis, str=
the stretch mute), inmo (the same grammar inverted on the trace's
own grid, refusing a velocity whose moveout is non-monotone),
velan (Neidell-Taner semblance on an explicit v0=/dv=/nv= axis),
dix (forward and inv=y built as exact discrete inverses, refusing
a negative squared interval velocity by name of the sample), and
slant (the tau-p stack and its exact adjoint under the fft1
bookkeeping contract). The registry stands at 49 tools.

The references found real physics twice while being written: nmo
flattens times, not waveforms (the first closed-form draft
expected flat traces and learned about stretch), and a plausible
rms gradient of 4000 per second genuinely crosses its own
hyperbolas at far offset, which is inmo's refusal working. slant
is held to a dot-product test besides its numpy renditions; the
3-4-5 triangle is the family's exact smoke fixture.

The imaging half of item 5 is deferred by Aaron's ruling of
2026-09-06, and he has since given it its eventual shape: when
imaging is wanted it will basically be RTM and ETRI (his words),
living where PLAN sect. 7.7 already puts wave-equation imaging
(the separate gabbro-wave / gabbro-image packages, not the core),
plus maybe a small kirchhoff in the core for the simplicity of
other tasks (a quick QC migration to lean on). stolt,
phaseshift/gazdag, full kirmig, and radon proper stay on PLAN's
list as options, not commitments, and nobody should pick any of
them up as "next" without a fresh word from him. The line
continues at item 6, the dip family (dip, pwd, pwsmooth), then
item 7.

## 2026-09-06, mac: item 4 done, the spectral family is in

Four tools on fft1's foundations, one commit each: bandpass (the
zero-phase Butterworth), filter (the piecewise-linear amplitude
response, the classic trapezoid), envelope (the analytic signal's
amplitude, hilbert=y its quadrature, by the exact fft weights),
and deco (predictive deconvolution by Wiener-Levinson, the
handoff's pef/deco item; the filter is designed and applied in one
run, not written out). The registry stands at 44 tools. All three
frequency-domain tools share the honest caveat that spectrum
multiplication is circular in time; resamp's owed antialias
lowpass now exists (bandpass fhi= before decimating). References:
numpy rfft/irfft under the same responses, a numpy construction of
the analytic weights at even and odd lengths, and a direct
numpy.linalg Toeplitz solve against the C recursion. The smoke
lines lean on two exact fixtures: a cosine placed on a bin (its
envelope is one, its quadrature the sine, the corner response
1/sqrt(2)) and the wavelet (1, 0.5), whitened by hand.

Also this session, before item 4 landed: the add -A attribution
rewrite (Aaron approved; gabbro-2a drove it) rebuilt
f64049c..8bb4441 with the sweeps unpicked, the ledger commit
26a6ab6 records the hash map, and this session's bandpass rode
over as a cherry-pick. The two-session collision class that caused
it is settled going forward: worktree-per-session is the proposed
convention, pending Aaron's word.

Next: item 5, velocity and imaging (nmo, inmo, velan/vscan, dix,
radon/slant, stolt, phaseshift/gazdag, kirchhoff/kirmig), each
against a closed form.

## 2026-09-05, mac: item 3 done, the time-domain family is in

Thirteen tools, one commit each, in the handoff's order: taper,
agc, gain, clip, threshold, mutter, resamp, stretch, wavelet (the
ricker/wavelet item, ricker and ormsby in one generator), convolve,
correlate, histogram, quantile. The registry stands at 40 tools.
Every tool carries a numpy or closed-form reference in
tests/tools/test_reference.py (279 checks), hand-checkable smoke
lines (413), two executable examples (71 run in ci), and an
m8r-differences entry for its grammar decisions. The full local
battery is green: make test WERROR=1 and asan, cmake and ctest,
golden, checklink and checkvendor, reference, examples, wrappers,
checkdocs, checkheaders, the flow suites with both mutant
inversions, and every policy gate.

Conventions the family settled, which item 4 inherits:

- **Refuse a call that changes nothing** (gain with every default,
  taper with no len=, clip with no bound) and a parameter grammar
  that mixes two spellings of the same thing (clip= with
  lower=/upper=, slope= with v0=, freq= with f=).
- **stretch follows fft1's bookkeeping contract**: the forward
  records the axis and rule as stretch_ keys, inv=y restores as
  typed and leaves no key behind, contradictions are refused.
- **convolve and correlate read lags from the file**, not from a
  parameter: a filter's o1 is its first tap's lag, a correlation's
  axis carries oa - ob, and intervals must match exactly.
- **histogram is the first native_int producer** among the compute
  tools; disfil and in already display it.
- Interpolating tools (resamp, stretch) never extrapolate, and
  resamp's manual says plainly that no antialias filter runs yet;
  the spectral family owes the lowpass.

Two working notes. gcc's stricter format checks and clang's
enum-float warning both bit this week; new test code should cast
enums in floating math and size path buffers to the worst case.
And three add -A commits (clip, correlate, mutter) swept in the
other session's in-progress window and segy-spec edits; nothing
broke and all of it is now deliberately committed (7b14857,
4454c34), but commits in this shared tree name explicit paths from
now on.

Next: item 4, the spectral family on fft1 (bandpass, filter,
envelope/hilbert, pef/deco), then item 5.

## 2026-09-05, mac: the owed verification is done, item 3 is next

The full owed battery ran on the mac (Apple M4 Pro, apple clang
21, make 3.81, python 3.12): `make test WERROR=1`, `make asan`,
cmake and ctest (8 of 8), `make checklink checkvendor` and both
self-tests on the Mach-O path (`nm -u`, `otool -L`), `make
reference examples wrappers golden checkdocs checkheaders`, and
`make benchfft`. All green after one portability fix, and the push
was watched from here (`gh run watch`).

- **One clang trip** in `src/libgb/tests/test_pocketfft.c`: clang
  21's `-Wenum-float-conversion` refuses `enum { N = 8 }` in
  floating arithmetic under `-Werror`; a `(double)` cast at the two
  uses fixes it. gcc 11 has no such warning, which is why Wendian
  never saw it.
- **The watch items all held**: `-Wno-conversion` appears on the
  pocketfft compile line and nowhere else under `make asan`, the
  smoke suite's `grep -a` runs under BSD grep, and the checkers'
  `tomllib` is there in python 3.12.
- **Apple silicon numbers recorded** in
  `docs/design/fft-benchmark.md` under a heading for the host:
  about 20 Gflop/s, four times Wendian's Xeon, the same flat shape
  across composite lengths, the prime 1009 still paying its factor
  of five. No FFTW comparison was run; the tree must not link it.

Item 3 of the handoff's sect. 5, the time-domain family, can start
on either machine.

## 2026-09-04, Wendian: items 1 and 2 done, mac verification owed

Ten commits on `main`, `554ca5e` through `d1c5b08`, all local
gates green on Wendian (gcc 11.5, make and cmake under `-Werror`,
seven C suites, 338 smoke checks, 178 numpy reference checks, 43
executable examples, wrappers, golden, the flow suites that read
the registry, every policy gate). Not verified anywhere else yet.

### What landed

- **Item 1, PocketFFT and the gates** (`554ca5e`, restored at
  `9bd6079`). The C branch of upstream at commit `81d171a` lives
  under `third_party/pocketfft/` byte for byte with a
  `MANIFEST.toml` of hashes; compiled into libgb with
  `-Wno-conversion` scoped to that one file; held to a naive DFT in
  `src/libgb/tests/test_pocketfft.c`. Two self-testing gates:
  `scripts/check_link_map.py` (`make checklink`; nm and ldd over
  every built binary, refuses fftw, gsl, readline) and
  `scripts/check_third_party.py` (`make checkvendor`; hashes,
  licence, NOTICE). `benchmarks/fft_bench.c` (`make benchfft`) and
  `docs/design/fft-benchmark.md`: PocketFFT beat the site's scalar
  FFTW 3.3.8 at every complex length; the risk-register row is
  retired.
- **Item 2, `fft1` and `fft3`** (`2e52637`, `0057d04`). The
  conventions they set, which the spectral family of item 4 must
  keep: forward is the negative exponent; `norm=` is numpy's
  `backward`, `ortho`, `forward` (never `sym=`); nothing is padded
  unless `n1=`/`n=` or `opt=y` asks, and padding never cuts; the
  forward records the axis it replaced (origin, interval, label,
  unit, and for `fft3` the centring) as `fft1_*` or `fft3_ax<k>_*`
  header keys, and the inverse restores them as typed and drops
  them through `gb_copy_meta_skip` in `src/cli/gbutil.c`; a
  derived origin is computed from the unsnapped interval and then
  snapped; the inverse keeps the transformed length. `fft1` then
  `fft3` is the f-k transform. References are `numpy.fft` in
  `tests/tools/test_reference.py`; `docs/m8r-differences.md` has
  the two entries.
- **Two gate fixes** (`195dee8`, `3c62a60`): gcc 11's
  `-Wformat-truncation` in `test_file.c`, and the pre-commit
  banner naming the project.
- **Two header-tool fixes** (`9bd6079`): the pre-commit hook's
  `--staged` path had stamped the vendored files (it now skips
  `third_party/`), and `gbheader.py` follows renames at 90 percent
  similarity so a small new file no longer inherits the written
  month of an older file it merely resembles.

### What the mac owes before item 3 starts

Run the battery of the handoff's sect. 3, and in particular the
parts Wendian cannot run (no sanitizer runtime, no valgrind, no
clang, no `gh`):

```sh
git pull
make test WERROR=1                # clang, make 3.81, bash 3.2
make asan
cmake -B build && cmake --build build && ctest --test-dir build
make checklink checkvendor        # the two new gates, on this toolchain
python3 -B scripts/check_link_map.py --self-test
python3 -B scripts/check_third_party.py --self-test
make reference examples wrappers golden checkdocs checkheaders
make benchfft                     # apple silicon numbers, for the record
git push && gh run watch          # ci on ubuntu and macos runners
```

Things a clang or BSD toolchain could trip on, none of them seen
yet because none has run:

- `scripts/check_link_map.py` on macOS reads `nm -u` (symbols
  carry a leading underscore, which it strips) and `otool -L`;
  the executable magic it recognises is Mach-O. Its self-test
  compiles four stubs with `$CC` or `cc`.
- The Makefile's `$(FFT_OBJ): override CFLAGS += -Wno-conversion`
  is a target-specific `override`; make 3.81 supports it, but
  check that `make asan` shows `-Wno-conversion` on the pocketfft
  compile line and nowhere else.
- The new smoke lines use `grep -a` on packed headers and
  `tr '\n' ' '`; BSD grep has `-a`.
- `fft_bench.c` uses `clock_gettime(CLOCK_MONOTONIC)`, which
  macOS has had since 10.12.
- The two checkers need Python 3.11 for `tomllib`.

If `make benchfft` gives Apple numbers worth recording, add a
short table to `docs/design/fft-benchmark.md` under a heading for
the host; do not rerun the FFTW comparison, the tree must not link
it.

### Next

Item 3 of the handoff's sect. 5, the time-domain family, one
commit each, each with a numpy reference and a smoke line: `taper`,
`agc`, `gain`, `clip`, `threshold`, `mutter`, `resamp`, `stretch`,
`ricker`/`wavelet`, `convolve`, `correlate`, `histogram`,
`quantile`. Then item 4, the spectral family on `fft1`. Two
framework facts a tool author hits: the tool count is hardcoded in
`src/cli/tests/test_cli.c` and in `tools_smoke.sh` ("list names
every tool") and is bumped per tool; a tool name with a digit
needed `check_build_lists.py`'s registry regex widened, which is
done.
