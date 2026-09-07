# Phase 5 review packet

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until phase
N's criterion is demonstrably met **and a human has reviewed**. This
is what there is to review, how to check each claim yourself rather
than take my word for it, and what I think you should push back on.

Written 2026-09-07. The phase 5 work is the commits from `554ca5e`
(PocketFFT vendored, on Wendian) through the tip carrying this
packet, across both machines and, after 2026-09-06, the
worktree-per-session convention the ledger records. The history
inside the range was rewritten once (attribution of the add -A
sweeps; ledger commit `26a6ab6` holds the old-to-new map, per the
`3099228` precedent) and the rewritten range was verified
byte-identical before the force push. ci has been green on both
runners at every push through the pdf-manual tip (`ff704e4`, run
34080072971) and this packet's own (`7552bfa`, run 34080338660),
all watched from this machine; the reds inside the range each
have a fix commit naming the run that caught them.

## 1. The claim

Phase 5 asked for forty Tier 2 tools with independent references
and no FFTW in the link map, ci-enforced, in seven items. What
stands:

| Exit condition | Claim | Check it with |
|---|---|---|
| no FFTW, GSL, or readline in any built binary, ci-enforced | `make checklink` (self-testing) runs in every ci job; PocketFFT vendored byte-for-byte with a hash manifest, `make checkvendor` | sect. 3.1 |
| every tool holds to an independent reference | 356 reference checks against numpy, closed forms, a direct Toeplitz solve, and a dot-product test; no committed fixture from another implementation | sect. 3.3 |
| forty Tier 2 tools | **27 new tools, 52 in the registry**: the imaging half (stolt, phaseshift/gazdag, kirchhoff/kirmig) and radon proper were deferred by your own ruling of 2026-09-06, and four names were folded (sect. 5); the count is the first thing to rule on | sect. 5, item 1 |

## 2. Five minutes, if that is all you have

Read the three progress entries of 2026-09-05 and 2026-09-06 in
`docs/phase-5-progress.md`, then run:

```sh
make test WERROR=1 && make reference examples checkdocs
./build-make/gb list | wc -l       # 52
./build-make/gb doc nmo            # one manual, end to end
make manual                        # the pdf, pet-peeve 21
```

Nothing puts `gb` on the PATH by itself: run it from the build
tree as above, or `make install PREFIX=$HOME/.local` once (the
launcher, the `gb<tool>` links, the python package, and the bash
completion land under that prefix).

and skim `tests/tools/test_reference.py` for the tools you care
about; every reference is a numpy rendition or a closed form beside
the tool it checks.

## 3. The evidence, condition by condition

### 3.1 PocketFFT and the two gates (item 1)

`third_party/pocketfft/` is upstream's C branch at `81d171a`, byte
for byte, `MANIFEST.toml` beside it, `-Wno-conversion` scoped to
that one compile line. `scripts/check_link_map.py` and
`scripts/check_third_party.py` are both self-testing (each check is
mutation-tested by its own `--self-test`). The risk-register row on
FFT speed is retired by measurement on both hosts:
`docs/design/fft-benchmark.md` (Wendian vs its scalar FFTW, and the
M4 Pro at about 20 Gflop/s).

### 3.2 The tools (items 2 through 6)

- **fft1, fft3** (item 2): numpy's sign and norms, no padding
  unless asked, the replaced axis recorded and restored as typed.
- **The time-domain family** (item 3, 13 tools): taper, agc, gain,
  clip, threshold, mutter, resamp, stretch, wavelet, convolve,
  correlate, histogram, quantile.
- **The spectral family** (item 4, 4 tools): bandpass, filter,
  envelope, deco; all zero-phase spectrum work states the circular
  caveat in its manual.
- **Velocity** (item 5's built half, 5 tools): nmo, inmo, velan,
  dix, slant.
- **The dip family** (item 6, 3 tools): pwd, dip, pwsmooth, all in
  grid slope, one shared ramp fixture for every closed form.

Conventions the families settled are listed in the progress
entries; the ones a reviewer should test on purpose: refusals of
no-op calls, of defaulted physics, of past-Nyquist frequencies, of
axis disagreement, and of impossible physics
(`docs/design/pet-peeves.md` rows 22 to 27, added for this review).

### 3.3 The references

`tests/tools/test_reference.py`, 356 checks: numpy renditions for
everything with a numpy analog; closed forms where physics gives
one (the 3-4-5 triangle for moveout, the ramp for the dip family,
the two-layer Dix case by hand); `numpy.linalg.solve` against the
C Levinson recursion; a dot-product test on slant's forward and
adjoint. Three reference tests taught real physics while being
written and say so in their comments: nmo flattens times, not
waveforms; a steep rms gradient genuinely has no inverse moveout;
the three-point dip stencil's phase error grows as k cubed. Two
manual examples per tool run in ci (95 total), and the smoke suite
holds 478 hand-checkable lines.

### 3.4 The grammar ruling

`math` takes `result=` for its expression (`expr=` the traditional
synonym) and its destination takes all five forms, by your ruling
of 2026-09-06; every call site in the tree moved with it and the
tool's surfaces state the grammar with no reference to any other.

## 4. The numbers

52 tools in the registry; 27 new this phase. 478 smoke checks, 356
reference checks, 95 examples, 13 wrapper checks, 9 golden files,
7 C suites; ci green on ubuntu and macos including asan+ubsan and
the one-node slurm cluster at every tool-bearing push. Four
compiler-specific catches this phase (gcc format-truncation, clang
enum-float, gcc use-after-free twice over nmo/inmo), each fixed
with a commit naming the run that went red.

## 5. Deliberate deviations, in the order you should care

1. **The count.** The plan says forty Tier 2 tools; 27 landed and
   the registry stands at 52. The gap is your own imaging deferral
   (stolt, phaseshift/gazdag, kirchhoff/kirmig, radon proper,
   shaped as RTM and ETRI in the wave packages later, a small core
   kirchhoff maybe). The gate should either amend the exit count to
   match the deferral or reopen it.
2. **Folded names.** vscan lives inside velan, ricker inside
   wavelet, hilbert inside envelope, pef inside deco; each fold is
   one tool with an enum or flag instead of two names, recorded in
   `docs/m8r-differences.md`.
3. **Item 7 is armed, not built.** `--cas` waits for a flow that
   needs it (the phase 4 gate's own wording); pet-peeve 18 waits on
   your slurm session, whose findings shape the fix.
4. **slant is the stack and its exact adjoint**, deliberately not
   an approximate inverse; the rho filter belongs to the frequency
   tools and the manual says so.
5. **The dip family speaks grid slope** (samples per trace), not
   physical slope; the three tools agree with each other and the
   manual of each says which unit it reads.

## 6. Known debt, not blocking

Everything the phase 4 handoff carried, plus: resamp's manual
points decimators at bandpass rather than filtering internally;
pwd/dip alias quietly beyond about a sample per trace of local
shift (stated in the manuals, inherent to the three-point
construction); the m8r-differences counterpart claims for the
phase 5 tools were written from the porting angle without fresh
black-box runs, and rows 26 to 27 of the pet-peeves table carry
reference-column claims the reviewer may want to spot-check
against installed binaries, which this agent could not run.

## 7. How to run the whole battery

The handoff's sect. 3 list stands, with `make manual` added and
the registry-count checks now expecting 52. From either machine:
local battery as in the handoff; from the mac additionally
`gh run watch` on the tip. Every push through `7552bfa` is
verified green as of this writing.

## 8. The review

Aaron Girard reviewed and approved the gate on 2026-09-07. The
dispositions on sect. 5, in its order:

1. **The count**: the exit condition is read against the imaging
   deferral of 2026-09-06, which was the reviewer's own ruling
   (imaging arrives later as RTM and ETRI in the phase 7 wave
   packages, maybe a small core kirchhoff; stolt, phaseshift/
   gazdag, full kirmig, and radon proper stay options). 27 new
   tools and a registry of 52 satisfy the condition as amended.
2. **Folded names**: accepted as recorded in
   `docs/m8r-differences.md`.
3. **Item 7 stays armed**: `--cas` on its trigger; pet-peeve 18
   lands when the reviewer's own slurm findings do, inside
   phase 6.
4. **slant's exact adjoint**: accepted; the rho filter stays with
   the frequency tools.
5. **Grid slope for the dip family**: accepted.

Phase 6 (formats and plotting) is entered;
`docs/phase-6-handoff.md` is its prompt, and the next agent takes
it from there.
