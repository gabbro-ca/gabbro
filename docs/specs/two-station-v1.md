# Two-station phase-velocity picking from correlation volumes: spec, v1

**Status: spec, written 2026-09-16, before any code**, per the
spec-before-code rule, with real data holding the veto. Sources:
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
  seislib's `extract_dispcurve` with filter presets and step
  schedules, the fallback for pairs whose ridge is not followable:
  **v2** (sect. 8, D1). v1 writes the zero crossings and their
  Bessel branches (Kästle and others 2016) as a diagnostic, so the
  fallback's input is already in hand.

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
- **T4, the gates**: `dmin=`/`dmax=` drop pairs exactly; a pair
  whose ridge cannot be followed (noise only) is dropped and the
  tool says so on stderr; `n3 != n2`, a missing `ref=`, and a
  block name the header lacks refuse.
- **T5, real data**: the GSN II.COCO and II.KAPI pair of the
  maintainer's notebook, black-box in scratch, the picked curve
  against the notebook's, when the volume is produced through
  gabbro's own IO (the obspy wall is the ANT spec's, item 5). The
  BHP Ocelot volumes the notebooks were built on are proprietary
  and are not used, not even in scratch (the audit, 2026-09-16).

## 5. Out of scope, on purpose

Tier 2 (D1), the spline extrapolation onto the grid (D3), the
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

seislib (MIT) was read as the reference implementation, recorded
here as the audit asks; no line of it is carried. No authorship
offer arises for the seislib route (the audit's ruling); the
tier-1 design is the maintainer's own.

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

- **D1, tier 2 is v2.** The kernel-density bootstrap is several
  hundred lines of seislib with the tree's preset and schedule
  sweeps on top; v1 ships tier 1 with the zero crossings written
  out, and says on stderr which pairs it dropped. *Provenance
  clause, added 2026-09-16 after the Wendian audit* (the core's
  `cwp-cteam-audit.md`, "The BHP/Ocelot picking work"): the
  sweeps are the maintainer's own notebook design and are
  `original work`; the picker underneath them is seislib's, whose
  ellipse kernels, thresholds, and restart rules the papers do not
  describe, so v2 translates it under
  `derived from seislib (MIT), see third_party/seislib/MANIFEST.toml`
  with the licence file carried and NOTICE naming it, rather than
  claiming a reimplementation from the papers. The tree's C took
  that route without the paperwork.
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
- **Units are metres, seconds, and Hz throughout**, as the rest of
  the passive line; the tree works in kilometres.
