# Two-station phase-velocity picking from correlation volumes: spec, v1

**Status: spec, written 2026-09-16, before any code**, per the
spec-before-code rule, with real data holding the veto. **Later
the same day: tier 1 landed; then, after the Wendian audit, tier 2
landed as a translation of seislib under the `derived from` form
(sect. 3b, T6 and T7), so D1 is closed.** Sources:
the audit's ANT ruling of 2026-09-14 ("from Magrini's papers, with
seislib as a reference implementation": seislib 1.1.4 is MIT, read
on this machine), the maintainer's `Mpickdisp.c` in the tree
(his own original work, attested 2026-09-16 as written with a
Claude tool from seislib; opened after that attestation for its
interface and its tier-1 design; it links GSL and FFTW, both
banned here, so nothing of it is copied), and the papers of
sect. 7. The tool is `pickdisp`, the name the tree uses; the panel
picker that briefly held it is `pickpanel`.

## 1. One tool, and what it does

`pickdisp` reads a time-domain correlation volume as `xcorr
domain=time` writes it (lag, receiver, master, block), the station
coordinates, and a reference dispersion curve, and writes one
Rayleigh phase-velocity curve per station pair on a fixed
frequency grid, plus the pairs' geometry. It lands in the core as
a python-seam tool (`gbcli_python_tool`, the `convert` and `grey`
precedent): numpy only, no scipy, no obspy, no seislib at run
time. It is a CPU tool with no GPU twin planned.

Two tiers, from the tree's design:

- **Tier 1, the per-pair image and its ridge** (the maintainer's
  addition to the seislib method; sect. 3): fast, the primary
  path, what v1 implements.
- **Tier 2, the zero-crossing kernel-density bootstrap** of
  seislib's `extract_dispcurve` with the maintainer's filter presets
  and step schedules, the fallback for pairs whose ridge is not
  followable (sect. 3b). The zero crossings and their Bessel
  branches (Kästle and others 2016) are written as a diagnostic
  either way. `tier=auto|1|2` chooses.

## 2. Interface

Inputs:

- positional or stdin: the volume, float, `n1` = lag (`o1 < 0`,
  the zero lag at index $-o_1/d_1$), `n2` = receivers, `n3` =
  masters, `n4` = blocks (one for a single component; `block=`
  names the block by the header's `xcorr_blocks=` list or by
  index, default `ZZ` when named blocks exist, else 0). v1 requires
  `n3 = n2` (every station a master) and refuses otherwise.
- `recs=`: float, `n1 = 2` (x, y in metres), `n2` = receivers, as
  `xcorr` and `beamsteer` take it.
- `ref=`: float, `n1 = 2` (frequency in Hz, phase velocity in m/s),
  `n2` = points, frequency strictly increasing. Required in v1
  (D2); `pickpanel` on a `dispersion` panel of the virtual-shot
  gather is one way to make it.

Parameters: `dmin=`, `dmax=` (metres, default 0 and unbounded),
`minlam=` (the shortest distance kept at each frequency, in
wavelengths $c_\mathrm{ref}(f)/f$ of the reference curve, fractions
allowed, default 0, off), `minlam2=` (the same for tier 2, default
`minlam=`; D7),
`fmin=`, `fmax=` (Hz, required), `df=` (the output grid step,
default the padded transform's bin), `vmin=`, `vmax=` (m/s,
required, the search band), `vfmin=`, `vfmax=` (the velocity
filter's passband, default the search band), `pad=` (transform
length, default `n1`), `nv=` (velocity samples of the image, 300),
`sigma=` and `sigmin=` (the proximity width's cap and floor, m/s,
500 and 50), `jump=` (0.65), `amin=` (0.25), `mute=` (the zero-lag
mute's cosine roll-on as a fraction of the mute length, 0.2),
`minpicks=` (4), `pairout=`, `zcout=`.

Outputs: the curves, float, `n1` = frequency (`o1 = fmin`,
`d1 = df`), `n2` = pairs that passed the distance gate and the
picker, in (master, receiver) order with receiver above master;
zero where no pick exists. `pairout=`: float, `n1 = 6` (master
index, receiver index, master x, y, receiver x, y), `n2` = pairs.
`zcout=`: float, `n1 = 4` (frequency, velocity, branch, pair
column), `n2` = crossings over every kept pair.

## 3. Definitions, pinned

Per pair with distance $r$ and the pair's trace $u(\tau)$:

1. **Zero-lag mute**: $u = 0$ for $|\tau| < r/v_{f\max}$, then a
   cosine roll-on of `mute=` times that length on each side.
2. **The causal half** $u_c(\tau) = u(\tau)$ for $\tau \ge 0$, zero
   otherwise, zero-padded to `pad=`; its spectrum $S_c(f)$ carries
   the phase $-2\pi f r / c(f)$ of the arrival (the transform's
   $e^{-i\omega t}$ sign). **The symmetric trace**
   $u_s(\tau) = \tfrac12(u(\tau) + u(-\tau))$, velocity-filtered to
   $[r/v_{f\max},\, r/v_{f\min}]$ with seislib's 5 percent cosine
   ends, mirrored to negative lag; its real spectrum
   $\mathrm{Re}\,S_s(f)$ is the Bessel-shaped cross-spectrum of a
   diffuse field (Aki 1957; Kästle and others 2016).
3. **The image**
   $$I(f, c) = \mathrm{Re}\!\left[\frac{S_c(f)}{|S_c(f)|}\,
   e^{+i 2\pi f r / c}\right] \in [-1, 1],$$
   on `nv=` velocities from `vmin=` to `vmax=` and the frequency
   grid `fmin=` to `fmax=` step `df=` (the nearest transform bin at
   or above each grid point). A mode at $c(f)$ is a ridge of value
   one; cycle-skipped aliases are ridges beside it, one cycle apart
   in $1/c$.
4. **The cycle jump** at $(f, v)$:
   $\Delta v = \big|v - 1/(1/(r f) + 1/v)\big|$, the velocity
   difference of one cycle in $r f / c$.
5. **Ridge following**, one column per grid frequency, ascending:
   the predicted velocity is the reference curve's value at the
   first column and afterwards the last pick plus the reference
   curve's change since the last picked frequency; the proximity
   width is $\sigma = \mathrm{clip}(\tfrac12 \Delta v,\,
   \texttt{sigmin},\, \texttt{sigma})$; every local maximum of the
   column above `amin=` times the column's maximum is refined by
   parabolic interpolation and scored by its value times
   $e^{-\frac12((v - v_{\mathrm{pred}})/\sigma)^2}$; the best is
   the pick unless it sits more than `jump=` $\times\,\sigma$ from
   the last pick, in which case the column is skipped. Fewer than
   `minpicks=` picks fails the pair. The picks are smoothed by the
   seven-point quadratic Savitzky-Golay filter
   $(-2, 3, 6, 7, 6, 3, -2)/21$, ends held.
6. **Onto the grid**: picked columns keep their pick; unpicked
   columns between the first and last pick are linearly
   interpolated; outside the picked span the curve is zero (D3).
7. **Zero crossings** (diagnostic, Kästle's enumeration as seislib
   does it): the sign changes of $\mathrm{Re}\,S_s$ between `fmin=`
   and `fmax=`, linearly interpolated in frequency; a crossing
   with a negative left value matches the odd-numbered zeros of
   $J_0$ and one with a positive left value the even-numbered
   zeros (first zero numbered one), and each match gives
   $c = 2\pi f r / j_n$ within the search band, with branch index
   $n - k$ for the $k$-th crossing of its kind. $J_0$'s zeros come
   from McMahon's expansion refined by four Newton steps on a series
   evaluation of $J_0$ (numpy only; within $10^{-8}$ of scipy's).

## 3b. Tier 2, pinned

Two layers, with two provenances:

- **The picker** is `python/gabbro/passive/seislib_pick.py`, a
  translation of three routines of seislib.an 1.1.4
  (`velocity_filter`, `get_zero_crossings`, `extract_dispcurve`)
  onto numpy, `derived from seislib (MIT)` with the licence carried
  in `third_party/seislib/`. What changed in translation, and
  nothing else: scipy's `interp1d` with extrapolation, `find_peaks`,
  `linregress`, `jn_zeros`, and `j0` are replaced by numpy
  equivalents (the Bessel zeros within $10^{-8}$ of scipy's);
  obspy's `cosine_taper` is replaced by a plain Tukey taper of our
  own (obspy is LGPL and barred); the plotting, the manual picking,
  and the horizontal-polarization branches are dropped (D5). The
  picker keeps seislib's units, kilometres and km/s, because
  several of its thresholds are kilometre numbers; the tool
  converts on the way in and out.
- **The sweeps** are the maintainer's, from the BHP/Ocelot
  notebooks of 2026 (the core's audit, "The BHP/Ocelot picking
  work on Wendian"), `original work`: five filter presets from
  tight to loose, $(f_w, f_h, p_t)$ = (3.4, 0.9, 0.02), (4.2, 1.2,
  0.01), (5.5, 1.5, 0.01), (6.5, 2.0, 0), (8.0, 3.0, 0); the x-step
  schedule `[auto, 0.9 f_w, ..., xstep]`, geometric in `nstep=`
  steps; a bootstrap that seeds with `ref=` (starting at the
  preset the pair distance suggests: the second below 3 km, the
  third below 5 km, the fourth beyond) and exits early on a result
  of at least 15 picks within 0.4 km/s RMS of the reference, else
  sweeps flat references from `vmin=` to $\min(v_{\max}, 1.5\,
  v_{\mathrm{ref}}(f_{\min}))$ in 0.3 km/s steps and keeps the best
  score $n_{\mathrm{picks}}\, e^{-\mathrm{RMS}/0.5}$; then
  `maxiter=` refinements, each the first preset and step that yields
  four picks, with the reference replaced by the binned median of
  the picks (0.05 Hz bins, Savitzky-Golay) blended 0.35 toward the
  old (0.5 after the bootstrap). The result is put on the grid as
  tier 1's is (D3). The tree's `Mpickdisp.c` did the same sweeps in
  C; this is a fresh writing of the maintainer's own design.

The input to tier 2 is the symmetric, velocity-filtered trace's
spectrum (sect. 3 item 2), the diffuse-field cross-spectrum the
Bessel picture assumes; tier 1 reads the causal half. A pair that
neither tier picks is dropped and said. The fallback is looser
than the ridge: its flat-velocity sweeps with the last presets
(pick threshold zero) can return a curve from a noise-only pair,
as seislib's picker itself can; `tier=1` is the strict setting,
and a `qout=`-style quality for the fallback's picks is a follow-up
(D6).

## 4. Verification, the plan this spec is

Numpy constructions from sect. 3, `rtol=1e-6` where the tool does
arithmetic the reference repeats, exact where it moves values:

- **T1, a non-dispersive pair**: a band-limited pulse delayed by
  $r/c_0$ on the causal side, mirrored acausally, through the tool
  with a flat reference at $c_0$: the curve equals $c_0$ within one
  velocity sample of the image across the band; `pairout=` holds
  the pair's indices and coordinates exactly; the image the tool
  built (recomputed in numpy) has a ridge of one at $c_0$.
- **T2, a dispersive pair**: the same with $c(f)$ linear in $f$ and
  the reference offset by 10 percent: the curve tracks $c(f)$
  within two velocity samples; a reference offset by a full cycle
  at the top of the band is a documented failure of tier 1 and
  is asserted as such (the pair is dropped or the curve is the
  alias), so nobody mistakes v1 for v2.
- **T3, the zero crossings**: on a synthetic
  $\mathrm{Re}\,S_s = J_0(2\pi f r / c_0)$ built from a numpy
  series, the crossings sit at the Bessel zeros within one
  transform bin, the branch-0 velocities equal $c_0$ within one
  percent, and the zeros of $J_0$ agree with scipy's when scipy is
  importable (skipped out loud otherwise).
- **T4, the gates**: `dmin=`/`dmax=` drop pairs exactly; under
  `tier=1` a pair whose ridge cannot be followed (noise only) is
  dropped and the tool says so on stderr (under `tier=auto` the
  fallback's flat-velocity sweeps can pick a curve out of noise, as
  seislib's picker can; that is the method's own looseness, noted
  in sect. 3b and not hidden); `n3 != n2`, a missing `ref=`, and a
  block name the header lacks refuse.
- **T6, the fallback**: a diffuse-field pair whose symmetric
  correlation has the spectrum $w(f)\,J_0(2\pi f r / c(f))$ with
  noise (the Bessel picture the picker assumes; T1's one-sided
  pulse is not one, its cosine zeros sit an eighth of a cycle off
  the Bessel zeros) through `tier=2` with a reference 5 percent
  off: the curve is within 2 percent of $c(f)$ wherever picked and
  covers at least a third of the band (the picker's early exit
  keeps the first curve that matches the reference's shape, which
  need not be the longest), zero outside the picked span, and
  stderr counts the
  fallback; a cycle-off reference through `tier=auto` yields a
  curve or a said drop.
- **T7, fidelity to seislib**: on a dispersive Bessel cross-spectrum
  with noise, `seislib_pick.extract_dispcurve` and seislib's own
  return the same curve to $10^{-9}$ km/s and the same zero
  crossings as sets, when seislib is importable (under a one-line
  numpy-2 shim for its `np.in1d`); skipped out loud otherwise. The
  velocity filter is not compared, since the taper is ours by
  design.
- **T5, real data**: the GSN II.COCO and II.KAPI pair of the
  maintainer's notebook, black-box in scratch, the picked curve
  against the notebook's, when the volume is produced through
  gabbro's own IO (the obspy wall is the ANT spec's, item 5). The
  BHP Ocelot volumes the notebooks were built on are proprietary
  and are not used, not even in scratch (the audit, 2026-09-16).

## 5. Out of scope, on purpose

The spline extrapolation onto the grid (D3), the
Gaussian distance-scaled zero-lag taper of the tree (D4), the
horizontal-polarization $J_0 - J_2$ branches for Love and radial
Rayleigh (D5), per-master reference cubes and VSG-panel steering
(the tree's `refcube` and `panel=`), and the straight-ray
tomography that consumes the curves (item 5).

## 6. Provenance

    Provenance: original work.
    Algorithm:  Magrini, Lauro, Kastle and Boschi (2022),
                Geophysical Journal International 231(2):1011-1030,
                doi:10.1093/gji/ggac236;
                after Kastle, Soomro, Weemstra, Boschi and Meier
                (2016), Geophysical Journal International 207(3):
                1493-1512, doi:10.1093/gji/ggw341;
                the per-pair image after Girard (2026), unpublished
                design, and Aki (1957), Bull. Earthq. Res. Inst.
                35:415-456.

That is tier 1's and the tool's header. Tier 2's picker carries

    Provenance: derived from seislib (Fabrizio Magrini), MIT, see
                third_party/seislib/MANIFEST.toml

with the same Algorithm line, the MIT text in `third_party/seislib/`,
and NOTICE naming seislib. No authorship offer arises on either
route (the audit's ruling); the tier-1 design and the tier-2
sweeps are the maintainer's own.

## 7. Papers

- Aki, K. (1957). Space and time spectra of stationary stochastic
  waves, with special reference to microtremors. Bull. Earthq. Res.
  Inst. 35, 415-456.
- Kästle, E., Soomro, R., Weemstra, C., Boschi, L. and Meier, T.
  (2016). Two-receiver measurements of phase velocity:
  cross-validation of ambient-noise and earthquake-based
  observations. GJI 207(3), 1493-1512. doi:10.1093/gji/ggw341.
- Magrini, F., Lauro, S., Kästle, E. and Boschi, L. (2022).
  Surface-wave tomography using SeisLib. GJI 231(2), 1011-1030.
  doi:10.1093/gji/ggac236.

## 8. Decisions taken here, and what is flagged

- **D1, closed 2026-09-16.** Tier 2 landed the same day, after the
  Wendian audit fixed its provenance: the sweeps are the
  maintainer's own notebook design (`original work`); the picker
  underneath, whose ellipse kernels, thresholds, and restart rules
  the papers do not describe, is a translation of seislib under
  `derived from seislib (MIT), see third_party/seislib/MANIFEST.toml`
  with the licence carried and NOTICE naming it, never a claimed
  reimplementation from the papers. The tree's C took that route
  without the paperwork.
- **D2, `ref=` is required.** The tree's built-in default curve is
  an ocean-bottom node curve and does not travel; the flow makes
  one from the virtual-shot gather with `dispersion` and
  `pickpanel`, or the user supplies one.
- **D3, the curve is on the image grid**, linear between picked
  columns, zero outside the picked span; the tree's cubic spline
  with slope extrapolation is v2.
- **D4, the zero-lag mute is a hard window with a cosine roll-on**;
  the tree also applies a Gaussian taper whose width scales with
  distance in a way tuned to one survey.
- **D5, vertical-component branches only** ($J_0$); the
  horizontal-polarization form waits for a use.
- **D6, no quality on the fallback's picks yet.** seislib's picks
  carry the kernel-density amplitude; the tool discards it. A
  quality output and a floor would let `tier=auto` refuse a
  noise-only pair. Follow-up.
- **Units are metres, seconds, and Hz throughout** at the
  interface, as the rest of the passive line; the tree and the
  translated picker work in kilometres inside.
- **D7, the minimum distance should be in wavelengths (2026-09-17,
  from the chain flow).** `dmin=` is metres for every frequency,
  and on the synthetic array a pair 560 m apart at 0.7 Hz (a
  quarter wavelength) picks 360 m/s where the field's curve says
  1650, and the tomography then builds its map on that. The
  literature's rule is a distance of at least two or three
  wavelengths (Bensen and others 2007 use three). Proposal: a
  `minlam=` parameter, pairs with $r < \mathrm{minlam}\, c_\mathrm{ref}(f) / f$
  unpicked at that frequency, the reference curve giving
  $c_\mathrm{ref}$; until then the flow sets `dmin=` by hand.
  **Ruled 2026-09-17 and built:** the maintainer accepted it with
  two changes. Small arrays at low frequency need pairs below a
  wavelength, so `minlam=` takes fractions and is off by default;
  and the Bessel picture of tier 2 holds below a wavelength where
  tier 1's far-field phase does not, so tier 2 has its own gate,
  `minlam2=`. A column nearer than the gate is unpicked; a pair
  with fewer than `minpicks=` columns left is not tried by that
  tier; `dmin=` stays as an absolute floor. Also
  recorded: `tier=auto` on 14 pairs takes minutes on a laptop
  because every ridge failure runs the fallback's full sweep; on
  144 stations that is hours, so the full run will want `tier=1`
  first and the fallback only on the pairs it lost.
