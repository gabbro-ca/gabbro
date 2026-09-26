# Numerics and geophysics, second critical review: sub-reviewer C

Updated 2026-09-26 02:40 MDT

Trees: gabbro core at `<gabbro root>` (branch `review-numerics`,
`5d49867`, built in `build-make/`) and gabbro-passive at
`<gabbro-passive root>` (`c07e705`, built in `build/` against that
core). Python 3.11, numpy 2.4.6, scipy 1.17.1. No CUDA card, no nvcc.
No Madagascar source, selfdoc, wiki or binary was read or fetched.

Scripts: ` beside this file, one per finding (`n*.py`) and one per
independent fixture (`f*.py`), each taking `--build` and `--passive`
(defaults under the two worktrees), exit 0 on agreement or correct
behaviour and 1 otherwise, one line of evidence either way. Run them all
with `for s in *.py; do python3 $s; done`. Every `n*.py` exits 1 on
the trees as reviewed; every `f*.py` exits 0.

Findings 3.1 to 3.12 of the 2026-09-25 review and its tautology list are
not re-reported. Where a fixture here confirms one of them (3.1, 3.6, 3.8,
3.9, 3.12) it is said in passing.

## 1. Findings

### N1. `histogram` segfaults on an input holding a NaN. VERIFIED

`tools/histogram/main.c:140-146`: `v < lo || v > hi` is false for NaN, so
`k = (int)((v - lo) / width)` converts NaN to int (undefined; `INT_MIN` on
x86-64) and `cnt[k]++` writes far outside the array. Script
n01_histogram_nan.py`:

    FAIL histogram on a NaN input: exit codes [-11, -11] (negative is a signal; -11 is SIGSEGV)

Consequence: crash (SIGSEGV) on any trace with a NaN, with or without
`min=`/`max=`; a NaN in `data[0]` also makes the auto range NaN. Fix:
count NaN samples, drop them from the tally and say so on stderr, or
refuse the input.

### N2. `quantile` returns a garbled order statistic when the input holds a NaN. VERIFIED

`tools/quantile/main.c:35-40,141`: the comparator returns 0 for any pair
involving NaN, which breaks the strict weak ordering `qsort` requires, so
the sorted array is in no order at all. Script n02_quantile_nan.py`:

    FAIL quantile pct=0,50,100 on [1 nan 3 2 nan 0] returned [nan 2.5 0. ] (numpy: nan nan nan; the finite values 0..3 would give 0 1.5 3)

Consequence: silently wrong (pct=100 reads 0, the minimum). `winselect`
and `deburst` carry their own percentile code and are not affected; a
flow that uses `quantile` to set a clip or a `thresh=` from a trace with
a NaN gets a wrong level with exit 0. Reference: numpy's rule is to
propagate NaN. Fix: partition NaN out first (or refuse), then sort.

### N3. `hvsr`'s STA/LTA gate never sees the first `lta - sta` seconds of a window. VERIFIED

`tools/hvsr/hvsr_cpu.c:215-232`: the loop runs `i` from `lta_n` to `n`
with both averages ending at `i`, so the STA covers `[i - sta_n, i)` and
the earliest STA window starts at sample `lta_n - sta_n`. Under the
defaults (`sta=1 lta=10`) the first 9 s of every window, 30 percent of a
30 s window, cannot trigger. Script n03_hvsr_stalta_blind.py`
(sta 10 samples, lta 100, spike of 60 sigma, `sthr=3`):

    FAIL hvsr kept windows of 8 with a 60-sigma spike at sample: {5: 8, 50: 8, 89: 8, 95: 7, 200: 7, 395: 7}

Consequence: a burst in the first `lta - sta` seconds of a window enters
the log-mean stack at full weight; the H3 anchor puts its spike at sample
200 of 400 and cannot see this (its own comment in `tests/test_hvsr.py`
`h3_rejection` notes that the LTA "must be shorter than the window for a
mid-window spike"). Reference: Allen (1978), Withers and others (1998):
the STA is evaluated wherever it can be formed, the LTA trailing it or
clipped. Fix: start the sweep at `i = sta_n` with the LTA clipped to the
samples present, or pad the LTA with the window's own mean.

### N4. `xcorr rotate=y sym=y` fills the swapped rows of the RZ, TZ, ZR and ZT blocks with the wrong sign when two distinct stations share a coordinate. VERIFIED

`tools/xcorr/xcorr.h:107-118` and `tools/xcorr/main.c:193-199`: the
involution `C_ij(m, r) = (-1)^h conj(C_ji(r, m))` assumes the station
swap turns the pair azimuth by 180 degrees (`xcorr-v1.md` sect. 4). For
two stations at one point `atan2(0, 0) = 0` in both orders, R and T are
the same axes both ways, and the true relation is the plain conjugate
for every block; the fill still applies `(-1)^h`. Script
n04_xcorr_sym_coincident.py`:

    FAIL xcorr rotate=y, stations 0 and 1 coincident: blocks where sym=y differs from sym=n: ['RZ', 'TZ', 'ZR', 'ZT'] with max relative difference 2.00 (distinct stations: every block agrees)

Consequence: the (m, r) and (r, m) rows of the four mixed
vertical-horizontal blocks carry opposite signs under `sym=y` and the
same sign under `sym=n`; `ellipticity` reads exactly those blocks, so a
colocated sensor pair (a 3C node beside a broadband, or a duplicated
coordinate in `recs=`) gives H/V of the wrong sign for that pair with exit
0. The A4 anchor's geometry has no coincident pair. Fix: treat a pair with
zero distance as the spec's self-pair case (sign +1 for every block) in
`xcorr_swap_sign`, or refuse duplicated coordinates (N12).

### N5. `hvsr` accepts `ntaper` above `2 nw - 1`, and `nw` at or above `n1/2`, without a word. VERIFIED

`tools/hvsr/main.c:141-144,188-191` check only `ntaper >= 1`, `nw >= 1`
and `ntaper <= n1`; `hvsr_cpu.c:117` builds whatever is asked. Script
n05_hvsr_dpss_leak.py`:

    FAIL hvsr nw=1 ntaper=5: rc 0, stderr '', taper concentrations [0.9878, 0.7991, 0.3103, 0.0363, 0.0019] (2NW-1 = 1 usable); nw=200 on n1=256 (W > 1/2): rc 0, stderr ''

Consequence: with `nw=1 ntaper=5` three of the five tapers have band
concentration below 0.31, so the geometric mean over tapers of |H|/|V|
averages three leakage estimates with two spectral ones, a biased ratio
with exit 0; `nw >= n1/2` is a half-bandwidth beyond Nyquist. The default
`nw=3 ntaper=5` is exactly `2NW - 1` and is fine. Reference: Thomson
(1982); Percival and Walden (1993) sect. 7.1, `K <= 2NW - 1`. Fix: refuse
`ntaper > 2 nw - 1` and `2 nw >= n1`, or warn and print the eigenvalues
`hvsr_dpss` already computes and discards.

### N6. `hvsr`'s Konno-Ohmachi smoothing is truncated at the output band, so the edge bins are biased. VERIFIED

`tools/hvsr/hvsr_cpu.c:168-200`: the window sums run over the `nfreq`
band bins only (`for (jc = 0; jc < nfreq; jc++)`), normalised over what
is present, so a bin near `fmin=` or `fmax=` is smoothed with a
one-sided kernel; `hvsr-v1.md` sect. 1 item 5 says "normalised over the
output band" and calls it the method. Script n06_hvsr_ko_edge.py`
(H = G(f) V with G linear in f, `kob=40`, band 5 to 45 Hz against the
same smoothing over 1 to 49 Hz then cut):

    FAIL hvsr kob=40 H/V at the band ends, smoothed inside 5..45 Hz against smoothed over 1..49 Hz then cut: relative difference 0.33 and 2.34 percent at the ends, 0.16 percent max in the interior (true G at the ends 1.305, 3.695)

Consequence: a biased H/V at the band edges (2.3 percent here on a
gentle slope; more on a peaked ratio at the edge), and a band chosen to
bracket a peak moves the peak's neighbours. Reference: Konno and Ohmachi
(1998) apply the window over the full spectrum. Fix: smooth over all
`n1/2 + 1` bins and cut to the band afterwards.

### N7. `pickdisp` tier 1 walks whole cycles on a long pair, with quality one; tier 2 mispicks the same pair. VERIFIED on a synthetic

`python/gabbro/passive/pickdisp.py:220-221`: the proximity width is
`clip(cycle_jump / 2, sigmin, sigma)` with `sigmin=50` m/s, and the
column-to-column gate is `jump * sigma`. At `r = 10.5` km and 7 Hz the
cycle jump is 25 m/s, so several aliases sit inside one width and the
walk can drift a cycle per column. Script n07_pickdisp_cycle_walk.py`
(diffuse-field volume with spectrum `w(f) J0(2 pi f r / c(f))`, the exact
c(f) as `ref=`; the causal branch carries the far-field phase
`-(k r - pi/4)`, so the expected tier 1 miss is `+1/(8 r/lambda)`, finding
3.1, known):

    tier 1 pair (0,3) r=10500 m: 89 cols, worst miss +11.6 percent at 7.06 Hz where the pi/4 bias predicts +0.23 percent, mean quality 1.00 <- cycle walk
    tier 2 pair (0,3) r=10500 m: 40 cols, worst miss +18.2 percent at 2.06 Hz where the pi/4 bias predicts +0.97 percent, mean quality 2.34 <- cycle walk
    (the five shorter pairs, 1.5 to 9 km, miss by the pi/4 prediction alone: +1.7, +0.5, +0.8, +0.7, +0.4 percent at 7 Hz under tier 1)

Consequence: a smooth, confident, wrong curve (six cycles off at 7 Hz)
enters `raytomo` at full weight (tomography D5). Reference: Kaestle and
others (2016) on cycle ambiguity; Lin, Moschetti and Ritzwoller (2008) for
the pi/4. Fix: tie `sigmin` to the local cycle jump (a fraction of it,
never above it), and refuse a column whose best alias is not separated
from the next by the width.

### N8. `pickdisp` skips a pair of coincident stations silently and does not count it as dropped. VERIFIED

`python/gabbro/passive/pickdisp.py:555`: `if r < dmin or r > dmax or r <= 0:
continue`, with no message and no tally. Script
n08_pickdisp_zero_distance.py`:

    FAIL pickdisp on 3 stations with stations 0 and 1 coincident: 2 pairs kept of 3, stderr says 'pickdisp: 2 pairs picked (0 by the fallback), 0 dropped'

Consequence: silent; the "picked plus dropped" tally does not equal the
pair count and nothing says why. Fix: count it, say it (a duplicated
coordinate is a data error worth naming), and refuse `r <= 0` outright.

### N9. `xcorr` records no window count in its header, and caps `maxlag=` past the window with no message. VERIFIED

`tools/xcorr/main.c:585-598` write `xcorr_blocks`, `rotate`, `dtheta`,
`decon`, `eps`, `sym` and (coherency only) `norm`; the stack is a sum over
`N_W` windows under `norm=none` and `norm=coherency` (spec sect. 3, "the
stack stays a sum"), so the amplitude of a volume cannot be interpreted
or compared across runs from the file alone. `main.c:466-471` cap
`maxlag=` to `(fft1_n - 1) / 2` lags silently. Script
n09_xcorr_header_count_maxlag.py`:

    FAIL xcorr header keys ['xcorr_blocks', 'xcorr_rotate', 'xcorr_dtheta', 'xcorr_decon', 'xcorr_eps', 'xcorr_sym']: window count recorded False; maxlag=100 s on an 8-sample window gave n1=7 lags with stderr '' (cap said: False)

Consequence: silent; a downstream consumer (the wa_dnr amplitude
constant of `phase-7-evidence.md` sect. 4, 3.1e-5 with a factor-two
spread) has no `N_W` to divide by, and `offgather` averages volumes whose
counts nothing records. Fix: write `xcorr_nwin=`; say the cap on stderr.

### N10. `hvsr`'s `lnstd` is an rms about the smoothed, combined mean, not a standard deviation about the mean of what it measures. VERIFIED

`tools/hvsr/hvsr_cpu.c:352-370`: `mn = log(cmb[ic])` is the log of the
Konno-Ohmachi-smoothed combination of the two log-means, and the sum runs
over `log(combine(hov_w))`, the unsmoothed per-window combined ratios; the
spec (`hvsr-v1.md` sect. 1 item 7) says "the standard deviation over kept
windows of the log of the per-window combined ratio about the log of the
receiver-level combined ratio", which is what is built, but the two
centres differ by the smoothing residual and by the combine's Jensen gap.
Script n10_hvsr_lnstd_centre.py` (independent noise on all three
components, the tool's own tapers):

    FAIL hvsr lnstd against the std of log(per-window combined) about its own mean: kob=0 mean ratio 1.008 max rel diff 0.056; kob=40 mean ratio 1.063 max rel diff 0.879

Consequence: the uncertainty is inflated by 6 percent on average and up
to 88 percent at bins where the spectrum has fine structure the smoothing
removes, so the error bars of the H6 figure are not a spread of windows.
Fix: centre on the log-mean of the per-window combined ratio (compute it
alongside `h1v`, `h2v`), and smooth the std afterwards if wanted.

### N11. `stack op=rms` divides by the full trace count, dead traces included, and there is no median or fold-aware mode. VERIFIED (extends 3.12)

`tools/stack/main.c:173-174`. Script n11_stack_dead_traces_rms.py`:

    FAIL stack of [1 2 3], [0 0 0], [3 2 1]: mean [1.33 1.33 1.33] (live-trace mean 2 2 2), rms [1.826 1.633 1.826] (live-trace rms 2.236 2 2.236), median refused (stack: no op named 'median')

Consequence: biased low wherever traces are dead (the wa_dnr flow's
`offgather` bins are mostly empty on a sparse array, see sect. 3, and
the flow's own `fold_stack` step exists because of it). Reference: Yilmaz
(2001) ch. 4, the fold. Fix: a `count=live` option (or a fold input) for
mean and rms, and a median.

### N12. `xcorr rotate=y` gives two distinct stations at one coordinate the azimuth of east, silently. VERIFIED

`tools/xcorr/xcorr.h:107-111`: `atan2(0, 0) = 0` plus `dtheta`; the spec
pins this for the self-pair only. Script
n12_xcorr_rotate_coincident_azimuth.py`:

    FAIL xcorr rotate=y with stations 0 and 1 at one point: RR(0,1) equals the raw EE(0,1) to 5.2e-08 (azimuth defaulted to east), stderr ''

Consequence: the pair's R and T are E and N, an undefined rotation
applied as a definite one; with N4 the swapped rows are then wrongly
signed too. Fix: refuse duplicated coordinates between distinct
receivers, or say so and treat the pair as a self-pair for the sign rule.

### N13. `dispersion` divides the whitened sum by the full trace count, empty traces included, so its coherence scale is wrong on a gather with dead traces. VERIFIED

`tools/dispersion/main.c:342`: `sqrt(sr^2 + si^2) / n2` with `n2` every
trace, while a zero trace contributes nothing to the sum (its whitened
spectrum is set to zero at `main.c:305-306`). The tool's own description
and `pickpanel`'s `qmin=` reasoning ("under norm=y this panel IS a
coherence in [0, 1] and the noise floor of an n2-trace sum is
1/sqrt(n2)") both assume the scale. Script n13_dispersion_dead_traces.py`:

    FAIL dispersion panel maximum with 0, 12 and 20 of 24 traces dead: 1.0000, 0.5000, 0.1667 (a coherence of the live traces would read 1, 1, 1; the tool reads (n2-k)/n2)

Consequence: an `offgather` stack with unfilled offset bins (the flow's
input to `dispersion`; 15 of 131 bins filled on the synthetic of sect. 3)
gives a panel whose maximum cannot exceed 0.115, `pickpanel qmin=` ends
the curve against a floor that is a fraction of a wrong maximum, and the
documented noise-floor test is off by the same factor. Reference: Park,
Miller and Xia (1998), the sum over the traces present. Fix: count the
traces whose spectrum is nonzero at that bin (or overall) and divide by
that; write the live count to the header.

### S1. The cuda backends, by inspection only. SUSPECTED

No card here; the two `.cu` files were read line by line against the
cpu backends. What is the same arithmetic: the rotation (`xcorr_cuda.cu`
stack_kernel, R and T from the same pair angle, computed in double on the
host and stored as float2), the decon and coherency denominators with the
same water level (`:198,208` against `xcorr_cpu.c:153-167`), the
involution fill (main.c, shared), the odd-length lag axis (main.c,
shared), the rms partial (`rms_kernel`, reduced in double). The
divergences that can be seen without running:

- accumulation precision: `xcorr_cuda.cu:151-152,211,219` sum a batch of
  16 windows in float32 registers and add the partial to a float32
  accumulator, so the stack is a float32 sum of `N_W / 16` partials; the
  cpu is double throughout. For a stack of unit-magnitude phasors the
  expected relative rounding against the maximum is about
  `6e-8 sqrt(N_W / 16)`, 5e-7 at 1200 windows and 5e-6 at 1e5, under the
  A7 gate of 1e-4. The gate can be crossed element-wise where the stack
  cancels (an element near the 1e-6 floor) or where `norm=decon` puts a
  spike in one window (spec sect. 11 item 6); those elements are what the
  gate excludes or what a real run would show, so the 1e5-window test on
  Wendian the triage asks for is still the only measurement.
- zero power: identical behaviour, `1/(0 + eps 0)` is inf in float and
  NaN after `0 * inf`, as on the cpu (3.5, known).
- N4 and N12 hold on the device too: the pair angle and the fill are the
  host's.
- `hvsr_cuda.cu:109-110` floors |V| at `1e-30f` and adds `1e-30f` inside
  `logf`, the cpu adds `1e-300` inside a double log; at a dead vertical
  bin both give a ratio of about 1e30, and the STA/LTA gate (which
  rejects a window whose LTA is zero) is what protects them, on both
  backends and with N3's blind spot on both.
- `hvsr_cuda.cu:161,191`: the taper products and transforms are float32
  and single-precision cuFFT; the per-window ratios are float32 before
  widening. Fine for the gate at these sizes; a 2048-sample window is
  the largest tested.

### S2. `ellipticity` does not read the frequency axis origin. SUSPECTED

`tools/ellipticity/main.c` reads `n1` and `fft1_n` but never `o1`
(f19_ellipticity_contract.py` shows `o1 = 0.3` passing silently).
A volume windowed in frequency (`window f1=`) before `ellipticity` has a
nonzero `o1`, and `side=` then transforms the wrong bins to lag with exit
0. Fix: refuse `o1 != 0` under `side=`, or read it.

### S3. `fft3 shift=y` on an axis of length 1 writes `o = -0`. SUSPECTED, cosmetic

`tools/fft3/main.c:243`: `-(double)half * dval` with `half = 0` is
negative zero and the header prints `o2=-0`. Seen in the F13 fixture's
run (`o=-0.0`); harmless to every reader that parses it as a float.

## 2. The reference suite, function by function

Classification of every reference function in
`tests/tools/test_reference.py` (line numbers of the definitions) and of
the passive anchors: (a) independent (closed form, another library, a
different algorithm), (b) a transcription of the C loop (same
discretisation, edge rule and padding, so a shared misunderstanding
passes), (c) partly independent, with the independent lines named. The
first review's tautology list is confirmed where it says (b) below, with
one dispute: `slant` forward is (b) but `test_slant` as a whole is (c)
because the dot test is independent; likewise `psd_ref`, `dispersion_ref`,
`beamsteer_ref` and the moveout trio sit inside tests that also carry an
independent line. Two references the first review called independent are
here only partly so: `analytic` (envelope) and `test_dix`.

| function (line) | tool | class | reason |
|---|---|---|---|
| `test_spike` (93) | spike | a | numpy builds the cube from the parameter meaning |
| `test_window` (116) | window | a | numpy slice, exact |
| `triangle_1d`, `test_smooth` (152, 174) | smooth | b | the reflection index map is the tool's, stated in the comment; F05 adds the analytic triangle and mass conservation |
| `test_attr` (209) | attr | a | numpy statistics |
| `test_cat` .. `test_headermath` (244 to 732) | structure, math, noise | a | numpy library ops; noise is statistical |
| `test_fft1`, `test_fft3` (774, 882) | fft1, fft3 | a | numpy.fft |
| `taper_window`, `test_taper` (986, 998) | taper | b | the same `sin^2(pi (i+1)/(2(L+1)))` and the same end product; the formula is also the tool's stated contract (F01) |
| `box_sums`, `agc_ref` (1035, 1047) | agc | b | the same clipped prefix-sum box (F04) |
| `gain_ref` (1092) | gain | c | `exp` and `pow` are the formula (independent); the `t <= 0 -> 0` rule is transcribed |
| `test_clip`, `test_threshold` (1137, 1167) | clip, threshold | a | numpy one-liners |
| `mutter_ref` (1200) | mutter | b | the same `clip(s/tlen, 0, 1)` construction (the documented line, F23) |
| `test_resamp` (1250) | resamp | a | numpy.interp on the header's grid |
| `test_stretch` (1295) | stretch | a | numpy.interp on the header's grid plus a round trip |
| `test_wavelet` (1359) | wavelet | a | published formulas (Ricker; Ryan 1994) |
| `test_convolve`, `test_correlate` (1398, 1437) | convolve, correlate | a | numpy 'full', sliced by the lag rule |
| `test_histogram`, `test_quantile` (1489, 1526) | histogram, quantile | a | numpy; neither fixture holds a NaN (N1, N2) |
| `bandpass_ref` (1559) | bandpass | b | the same rfft, response, irfft on the trace's own length (3.4); F02 reads the response from bin tones |
| `test_filter` (1608) | filter | b | same construction with np.interp |
| `analytic`, `test_envelope` (1646, 1659) | envelope | c | the weights are the textbook definition (Marple 1999) and numpy.fft is independent, but the circular length is the tool's; F15 adds DC and Nyquist closed forms |
| `deco_ref` (1689) | deco | a | direct Toeplitz solve with numpy.linalg; F16 adds whitening |
| `nmo_ref`, `test_nmo` (1756, 1768) | nmo | c | the interpolant is transcribed (b); the ramp-event closed form (1801-1843) is independent; F08 adds the analytic Ricker |
| `inmo_ref`, `test_inmo` (1846, 1857) | inmo | c | interpolant transcribed; the nmo-then-inmo round trip is independent |
| `velan_ref`, `test_velan` (1923, 1946) | velan | c | scan transcribed; the peak-at-built-velocity line is independent; F08 adds the analytic semblance value |
| `test_dix` (1999) | dix | c | the cumulative rms is the same recurrence the C runs (Dix's identity, so the shared form is the definition); the round trip is independent |
| `slant_fwd`, `slant_adj`, `test_slant` (2038, 2053, 2069) | slant | c | fwd and adj transcribed; the dot test is independent; F09 adds the line-to-point closed form |
| `pwd_ref`, `test_pwd` (2125, 2142) | pwd | c | stencil transcribed; the ramp residual closed form is independent (F17) |
| `dip_ref`, `test_dip` (2197, 2231) | dip | c | the iteration transcribed; the sheared-field slope is independent |
| `pwsmooth_ref`, `test_pwsmooth` (2284, 2328) | pwsmooth | c | walk transcribed; the p=0 reduction and ramp invariance are independent |
| `test_pipeline` (2398) | chain | a | closed forms of the smoothed spike |
| `analytic_env`, `hann_ends`, `eventmask_ref` (2438 to 2480) | eventmask | b | the whole chain transcribed, D8 included (3.8); F06 adds a hand-built two-level event |
| `test_winselect` (2547) | winselect | c | the percentile rule and survivors are numpy (a); the STA/LTA box is transcribed (b, 3.12); F07 |
| `spline_trend_ref`, `test_detrend` (2673, 2711) | detrend | c | the spline solve is numpy.linalg (independent); the knot placement, Gaussian window and its truncation are transcribed; the gauss type is transcribed; F03 uses a known polynomial |
| `test_offgather` (2758) | offgather | b | the binning, fold and gap rules are written out as the C does them (they are also the spec's rules) |
| `deburst_time_ref`, freq part, `test_deburst` (2849, 2864) | deburst | b | the same iteration and the same running median; F06 adds hand-built tones |
| `psd_ref`, `test_psd` (3004, 3016) | psd | c | `psd_ref` transcribes the scale; the tone bin, Parseval and white-noise lines are independent (F10 repeats them under both tapers) |
| `test_threads` (3097) | streaming tools | a | byte equality across thread counts |
| `sw_band_spectrum`, `dispersion_ref`, `test_dispersion` (3146, 3155, 3239) | dispersion | c | the transform transcribed; the argmax recovery of c(f) and the unit peak are independent; F11 builds the wave in the time domain; the fixture has no dead trace (N13) |
| `test_dispersion_side` (3171) | dispersion | a | synthetic recovery per branch |
| `beamsteer_ref`, `test_beamsteer` (3358, 3382) | beamsteer | c | semblance transcribed; the peak at p and the reversed wave are independent; F12 builds the wave in the time domain |
| `pd_volume`, `pd_volume_j0`, `pd_ref`, `test_pickdisp` T1, T2 (3463 to 3600) | pickdisp | b | the image is recomputed with the module's own `pair_image` and the fixture is a pure delay (3.1); N7 supplies the J0 volume with the far-field phase |
| T3 (3601 to 3624) | pickdisp | a | scipy `jn_zeros` and the Bessel-zero placement |
| T4, D7 gates (3625 to 3665) | pickdisp | a | behavioural |
| T6 (3666 to 3705) | pickdisp | c | the J0 volume is independent physics; the assertion is loose (two percent over a third of the band) |
| T7 (3710 to 3752) | seislib_pick | a when seislib imports, else skipped (1.4, known) | |
| `rt_dense` .. `test_raytomo` R1 to R6 (3800 to 4041) | raytomo | a | dense sampling, exact recovery, checkerboard, self-adjointness; F22 adds the boundary geometry and the `hitsout` contract |
| passive `reference`, `reference_time` (`tests/test_xcorr.py`) A1 | xcorr | b | the spec formula in numpy, the same water level; F18 adds the direct circular correlation |
| A2, A3, A4, A9 | xcorr | a | lag sign on a plane wave, radial motion, involution by brute force, bit equality of batches |
| A6 `reference_rms` | xcorr | b | the running norm transcribed |
| A10 | xcorr | c | the unit-phasor closed form is independent; the rest transcribed |
| `ko_smooth`, `stalta_max`, `chain` (`tests/test_hvsr.py`) H2 random, H4 | hvsr | b | transcribed, band truncation included (N6), the same STA sweep (N3), the same lnstd centre (N10) |
| H1, H2 closed forms, H3 | hvsr | a | eigen-equation, orthonormality, scipy dpss; proportional components; a rejected window equals the run without it |
| `reference`, `lag_window` (`tests/test_ellipticity.py`) E2 | ellipticity | b | the formula and the window transcribed |
| E1 | ellipticity | a | time-domain ellipses, the sense asserted from the geometry |

Counts: 22 references are (b) by function, 15 are (c), and the rest (a).
Independent fixtures written here: 23 (`f01` to `f23`), plus the J0
volume of `n07`; of those, 22 agree with the tool and two disagree
(`n07`, the cycle walk, and `n13`, the dead-trace scale; both are filed
above). F03 confirms 3.9's end ramp (ends +0.113 and +0.352 against an
interior rms of 0.011 and 0.021), F07 confirms 3.12's asymmetric even
box, and F19 confirms 3.6.

Conventions each fixture assumes, and why an independent reader agrees:

- F01 taper: the window is the tool's stated contract, evaluated at every
  sample from the index alone, endpoints included; the tool differs from
  Harris (1978)'s Tukey (endpoint zero) and says so.
- F02 bandpass, filter: a bin-centred tone is periodic in the window, so
  circular and linear filtering coincide and the output bin amplitude is
  the analytic response (Butterworth 1930).
- F03 detrend: the truth is the polynomial, not a second spline.
- F04 agc: the description's window, the rms over the samples present.
- F05 smooth: an interior impulse's response is the triangle; a
  mirrored edge conserves the sum.
- F06 deburst, eventmask: bin tones with stepped amplitude have an
  envelope equal to the amplitude away from the steps (Hilbert leakage of
  the steps is the tolerance); the percentiles are counted by hand.
- F07 winselect: the ratio computed from the window rms values.
- F08 nmo, inmo, velan: the analytic Ricker on the exact hyperbola, which
  is what sinc interpolation of the band-limited event returns; the
  tolerance 0.02 is the linear-interpolation error of a 20 Hz Ricker at
  2 ms, measured.
- F09 slant: the stack of a line is a point of amplitude n2, no dx
  weight, as the description says; the dot test (Claerbout 1992).
- F10 psd: Welch (1967), Parseval.
- F11 dispersion: a delay that grows with |x| is what Park, Miller and
  Xia (1998) image; the reversed wave must not be.
- F12 beamsteer: the arrival time `t0 + p . (x_j - x_0)` defines p along
  propagation (Rost and Thomas 2002), and a wrong sign peaks at -p.
- F13 to F16, F21: numpy.fft, numpy.convolve, numpy.correlate,
  numpy.interp, and Marple (1999) for the discrete analytic signal.
- F17 pwd, dip, pwsmooth: a plane with the event later on the higher
  trace has positive slope (Fomel 2002).
- F18 xcorr: the spec's own lag sentence evaluated as a circular
  correlation in the time domain.
- F19, F20, F22, F23: the documented contracts, geometry from the plane.
- N7 pickdisp: Aki (1957) for `J0(kr)`; the far-field phase `-(kr - pi/4)`
  of the causal branch; the expected bias `1/(8 r/lambda)`. The far-field
  pi/4 term is not included in tier 1's model (3.1).

## 3. The wa_dnr example on the synthetic

Setup: a directory of symlinks holding the core launcher (copied, so its
real path is that directory and `GB_BIN` points there) with every core
`gb*` link and `gbxcorr`, `gbhvsr`, `gbellipticity`, `gbpassive`; `PATH`
and `GB_PYTHONPATH` set; `WA_DNR_GPUS=0`; `gb run --jobs 4` on a copy of
`examples/wa_dnr/`. Work directories under
`review/numerics/work/wa/flow` and `work/wa/flow6000`.

| synthetic | tasks | wall (`--jobs 4`) | rerun |
|---|---:|---:|---|
| `make_synthetic.py --nt 3000 --nwin 8 --nsta 6` (60 s windows) | 119 | 32.7 s (user 40.7 s) | 0 of 119 would run |
| defaults (`--nt 6000 --nwin 8 --nsta 6`, 120 s windows) | 119 | 101 s (user 110 s) | not rerun |

Both run end to end with exit 0 and `gb plan` reports `ok picks`, `ok
map`. Every stage produced its output (dec, det, tr, sel, bal, spec, c9,
off9, stk9, sym9, 63 dispersion panels, 9 SEG-Y files, ref_curve, ref,
curves, pairs, map, hits, eps, res).

The velocity map, smallest synthetic (true curve of `make_synthetic.py`:
`c(f) = 800 + 1200 exp(-f/2)` m/s; map 24 by 24 cells of 83 by 108 m;
`epsmode=lcurve` over 100 to 1e7):

| f (Hz) | pairs picked | pick median | map median over hit cells | map min .. max | weight chosen | rms residual before .. after (s) | true c |
|---:|---:|---:|---:|---|---:|---|---:|
| 0.5 | 13 | 1466 | 1390 | 1165 .. 1527 | 7880 | 0.480 .. 0.438 | 1734 |
| 1.0 | 13 | 1608 | 1418 | 1337 .. 1467 | 38566 | 0.591 .. 0.568 | 1528 |
| 1.5 | 13 | 1597 | 1414 | 1329 .. 1467 | 38566 | 0.611 .. 0.587 | 1367 |
| 2.0 | 8 | 1863 | 1826 | 1510 .. 2364 | 2395 | 0.152 .. 0.108 | 1241 |
| 3.0 | 7 | 2032 | 1940 | 1694 .. 2358 | 2395 | 0.120 .. 0.090 | 1068 |
| 4.0 | 7 | 2042 | 1815 | 1467 .. 2398 | 2395 | 0.185 .. 0.139 | 962 |
| 5.0 | 5 | 2079 | 1796 | 1593 .. 2004 | 5298 | 0.144 .. 0.103 | 898 |

Default synthetic: 11 pairs picked at 0.5 to 4 Hz with a median of 428
to 432 m/s at every frequency (map median 456 to 469), against a true
1734 to 962; 3 pairs at 4.5 Hz, 1 at 5 Hz, the map zero there.

So the chain runs, and the map is not the synthetic's curve at either
size. Where it goes wrong, by stage:

1. The offset gather: 6 stations give 15 pairs in 131 bins of 50 m, so
   `sym9.rsf` holds 15 nonzero offset traces of 131 (the rest are zeros
   from `offgather`, fold zero).
2. The broadband ZZ dispersion panel: coherence maxima of 0.046 to 0.065
   per column, at the floor; by N13 the largest value a fully coherent
   gather could show here is 15/131 = 0.115, and the argmax wanders
   (1880, 392, 596, 392, 332 m/s at 0.5 to 2.5 Hz on the small run;
   1460, 368, 596, 272 at 1 to 4 Hz on the default run).
3. `pickpanel corr=0.2 qmin=0.2` on that panel: a 32-point reference at
   1.03 to 2.07 Hz of 1268 to 2768 m/s scattered around 1500 on the small
   run, and on the default run a 557-point reference that sits near 430
   m/s, both noise. `curve_to_ref` then hands `pickdisp` that curve.
4. `pickdisp tier=auto`: every kept pair was picked by tier 1 against
   that reference (13 of 15 on the small run, 2 dropped), all with
   quality 1.00 (3.2, known), and the picks scatter by a factor of two
   between pairs at one frequency (925 to 2252 m/s at 1 Hz).
5. `raytomo` fits them: the residual falls by 5 to 30 percent, the
   weights land at the corner, and the map is the picks' median.

With the true curve substituted for `ref=` (`gbpickdisp ... ref=ref_true.rsf
tier=1` on the small run's `c9.rsf`), 10 pairs are kept and the picks
still scatter (1521 to 2252 m/s at 1 Hz against 1528; 1404 to 2346 at
4 Hz against 962), so at 8 windows of 24 random plane waves the
correlations themselves are not converged; this synthetic size is a dry
run of the plumbing, not of the numerics, which the example's README
says. What Part 2 will want before re-deriving the map on it: a larger
`--nwin`, N13 fixed so the panel reads as a coherence, and a check of
the reference curve against the panel before it seeds the picker.

## 4. Well built

- `taper`: the documented window at every sample, endpoints and overlap
  included (F01).
- `bandpass`, `filter`: the response is exactly the analytic one on bin
  tones, 1.5e-8 (F02); the circularity is 3.4.
- `agc`: matches a hand computation on a step; zero windows give zero;
  a window wider than the axis is refused (F04).
- `smooth`: analytic triangle, mass conserved, a constant kept, at rect
  wider than the axis (F05).
- `deburst domain=freq`: exact magnitude clip with the phase kept to
  1e-14; `domain=time` behaves as the spec's correction 1 says (F06).
- `eventmask`: the hand-built two-level event masks as the definition
  says (F06); 3.8 stands.
- `winselect`: the STA/LTA ratio matches by hand (F07).
- `nmo`, `inmo`, `velan`: within the linear-interpolation error of the
  analytic moved wavelet; velan's semblance at v0 equals the analytic
  value to 2e-4 (F08).
- `slant`: line-to-point exact, dot test at odd sizes to 7e-8 (F09).
- `psd`: Parseval, tone power and white-noise level exact under both
  tapers (F10).
- `dispersion`: a time-domain plane wave picks c0 exactly with coherence
  one, the reversed wave is not imaged, negative offsets equal their
  magnitudes, coincident offsets are refused (F11).
- `beamsteer`: the slowness sign convention is the physics; semblance one
  at p; a dead window gives zeros (F12).
- `fft1`, `fft3`: n = 1, 2 and odd, every norm, the round trip returns the
  axis as typed and leaves no key (F13).
- `convolve`, `correlate`: lengths 1 and 2, a lag axis crossing zero,
  the origin rule (F14).
- `envelope`: DC and Nyquist closed forms (F15).
- `deco`: whitens a minimum-phase wavelet; zero and constant traces and
  `eps=0` run (F16).
- `pwd`, `dip`, `pwsmooth`: the sign and value of a plane's slope (F17).
- `xcorr`: the lag axis at odd and even lengths is symmetric with an
  exact zero, equals the direct circular correlation, time equals the
  inverse of freq, bad `masters=` lists are refused, `norm=none` writes
  no NaN at zero power (F18).
- `ellipticity`: every documented refusal fires before output (F19).
- `hvsr`: a flat ratio is preserved exactly under Konno-Ohmachi at every
  bandwidth; the combine modes read their closed forms (F20).
- `resamp`, `stretch`: the declared grid, refusals of extrapolation, the
  inverse axis as typed (F21).
- `raytomo`: the ray operator on boundaries, the diagonal, zero rays,
  `hitsout` over picked pairs only, a zero-distance pair refused (F22).
- `gain`, `mutter`, `dix`: closed forms and refusals (F23).
- `quantile` and `histogram` on all-equal input: correct (the constant
  case refused with advice).
- The flow engine: 119 tasks, a rerun is a no-op, `WA_DNR_GPUS=0` falls
  back without a card.

## 5. Could not assess

- The cuda backends (no card, no nvcc): S1 is by inspection only; the
  A7 and H5 gates and the 1e5-window drift test remain for Wendian.
- Wendian: the roofline script (`benchmarks/xcorr_roofline.py`) was read
  and its arithmetic (flop from fma, fadd and fmul counts, bytes from
  dram traffic) is sound, but nothing here can run `ncu`.
- The real WA DNR data and the phase 7 packet: not on this machine; the
  amplitude constant of 3.1e-5 and the 0.54 median NCC cannot be
  re-examined. N9 (no window count in the header) is the one thing this
  review can say about that comparison from the code alone.
- seislib: not importable here, so T7 skips as the first review noted;
  `seislib_pick.py` was read, and its `velocity_filter` mirrors the
  negative lags without reversing the window (it is the upstream's
  translation and is not used by `pickdisp`, whose own `velocity_filter`
  mirrors correctly).
- The Kilauea data (H6) and the O'Connell and Girard figure.
