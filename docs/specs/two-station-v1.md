# Two-station phase-velocity picking from correlation volumes: spec, v1

Updated 2026-12-13 21:35 MST

**Changed 2026-12-13 21:35 MST, issue #69, ruled by the maintainer on
2026-12-03: TP and PT are read under `xcorr_transverse=`.** A block of
one T index changes sign with the handedness of T. `pickdisp` refuses
RT, TR, ZT and TZ (ADR 0072) but reads TP and PT, which it did
without looking at which way the volume turns T. It now reads the
key `xcorr` writes under `rotate=y` (docs/specs/surface-wave-v1.md
D6) for those two: `clockwise` reads them as before with nothing
said, `counterclockwise` reads them negated, the exact conversion, in
one line on stderr, and a volume without the key or with another
value is read as clockwise, as before, in one line that names the
file. Every other block gives the bytes and the stderr it gave. D5
note 2 has the dependency and K6 the test.

**Changed 2026-12-06 01:25 MST, issue #358: a `ref=` of one axis in Hz is
read as the curve on its frequency axis.** `pickpanel` writes its
curve on one axis, a velocity per frequency bin, and since issue #271
that file was refused as `ref=` and had to be made into pairs first,
by `refout=` or by hand. `pickdisp` now reads a `ref=` of one axis
whose `unit1` is `Hz` as that curve, and `ftan` and `eikonal` read it
the same way (docs/specs/ftan-eikonal-v1.md sect. 2): bin $k$ is the
point at frequency $o_1 + k\thinspace d_1$, held in the file's type
as `refout=` writes it, with the bin's sample as its velocity, and a
bin of zero, which is what `pickpanel` writes outside the curve, is
left out and counted on stderr. Every output is that of the same
curve given as pairs, to the bit. One axis with another unit or none
stays refused, since nothing in the file tells it from pairs written
in a row (#271), in a line that now says what to add, and every
`ref=` of $n_1 = 2$ on two axes is read as before (sect. 2). D9 has
the choices and T4 the test.

**Changed 2026-12-05 23:26 MST, issue #270, ruled by the maintainer on
2026-12-05: the only block of a volume is read when `block=` is not
given.** `xcorr` of one component names its one block `self`, and the
default ZZ refused that volume, the simplest chain there is. With no
`block=`, `pickdisp` now reads the only block of a volume of one
block and one name, whatever the name, and holds it to the kernel of
its name as it holds a block given by index: `self` stays the user's
to match, and a lone RR or TT reads with `kernel=dj1`. Several blocks
with no ZZ are refused as before, in a line that now ends with the
values to give. Both refusals of issue #368 stay, and a `block=` that
is given behaves as before (sect. 2; ADR 0072, the amendment of
2026-12-05). K6 holds it.

**Changed 2026-12-05 17:57 MST, issue #269, ruled by the maintainer on
2026-12-05: `pickpanel refout=` writes the reference.** Sect. 2
named `pickpanel` as the way to make `ref=` and gave three commands
that turn its one-axis curve into pairs, which held only while every
bin had a pick: a bin outside the curve is a zero there, and `ref=`
refuses a velocity of zero. `pickpanel` now writes the pairs itself
with `refout=`, a bin outside the curve left out
(docs/specs/surface-wave-v1.md sect. 3), and sect. 2 and D9 name that
route. `pickdisp` reads `ref=` as before, so nothing it reads moves.

**Changed 2026-12-04 00:11 MST, issue #368: a block by index takes the kernel of
its name, and a list that no longer matches its blocks is refused.**
A rotated volume names its blocks in `xcorr_blocks=`, and item 5 of
ADR 0072 held a block given by name to its kernel. Two ways around
it read a block with a kernel its name rules out, or another block,
at exit 0: `block=0`, which the list names RR, was read with
`kernel=j0`; and a volume windowed on axis 4 kept every name over
one block, so the default ZZ, or any name, resolved to its index in
the old list and read another block. The maintainer ruled on
2026-12-03 to refuse both before 1.0.0 (ADR 0072, the amendment of
2026-12-04). A numeric `block=` that the list names now meets
the rule of its name, and a volume whose list holds another count
of names than it has blocks is refused in one line that names the
file and both counts (sect. 2). A volume with no list, `self`, or
an unrotated block reads by index as before, with the same bytes.
K5 and K6 are the tests.

**Changed 2026-12-03 23:19 MST, issue #271: a `ref=` of one axis is
refused.** The reader of `ref=` took one axis of an even count as
(frequency, velocity) pairs in order, the rule D14 of the
source-location spec made for station lists. `pickpanel` writes its
curve on one axis, a velocity per frequency bin, and this spec named
it as one way to make the reference, so a curve whose velocities rise
was read as points such as 920 m/s at 920 Hz, at exit 0. The
maintainer's ruling of 2026-12-03: `ref=` must have $n_1 = 2$, as in
`ftan` and `eikonal`, and one axis is refused in one line, in their
words, with the file and its count (sect. 2). Every `ref=` of
$n_1 = 2$ is read as before. D9 has the case and T4 the test.

**Changed 2026-09-27 11:04 MDT, rulings 33 and 34: `repick=`, a walked
pick re-picked on the reference's branch.** The maintainer ruled
re-picking over refusing: "I am afraid that default dumping of picks
and not coming back to them results in worse results from
potentially not enough data input." Under `repick=y` a tier 1
candidate more than half a cycle from `ref=` is picked afresh around
the reference (sect. 3 item 5), and a tier 2 curve more than a cycle
from it is moved whole to the zero-crossing branch nearest it (sect.
3b); stderr counts both, and nothing is dropped. On wa_dnr's 192
windows, whose reference is picked from its own panel, the map at 3,
4 and 5 Hz goes from +11.3, +16.1 and +17.3 percent to +2.4, +1.8 and
+0.1, the picks within 3 percent of $c(f)$ from 372 to 624 and those
more than 10 percent off from 371 to 100; `n07`'s 10.5 km pair under
tier 2 goes from +18.2 percent at worst to +0.7 on the same 38
columns; the ideal $J_0$ volume does not change. It trusts the
reference to half a cycle, which the tool cannot check: with a
reference 10 percent off (T2's) and six unpicked columns in each of
40 noisy images, a rule that re-picked after any gap put 767 of 1117
picks more than 3 percent off in all 40, where the ridge alone put 9
in 8. So `repick=` is off by default, and the default was flagged for
the maintainer (sect. 8); ruled 2026-09-27 12:16 MDT, D8.

**Changed 2026-09-26 11:12 MDT, a gate on the group arrival.** Ruling 18
of the 2026-09-26 triage: "unpick a column whose arrival
$r\thinspace \mathrm{d}(f/c_{\mathrm{ref}})/\mathrm{d}f$ lies past the last lag,
counted and said". Past the last lag the fold holds no arrival, and
what the image finds there is not the mode: on `n07`'s 10.5 km pair,
whose arrival passes the fixture's 8 s above 4.38 Hz, tier 1 under
`sigmin=10` kept 89 columns, 43 of them past it and the worst 11.3
percent high, and tier 2 kept two columns past it, 8.0 percent off.
Per pair, a column whose group delay from the reference exceeds the
fold's last lag is now unpicked by both tiers and the count said
(sect. 3 item 9): there, the 43 columns above 4.38 Hz, tier 1
keeping 46 within 0.75 percent. This settles the first of the two
findings the 08:27 note left flagged. On T4's 10.5 km fixture, the
same 8 s volume at the default `sigmin=`, the gate now unpicks the
columns above 4.38 Hz before the width can refuse them, and the
width refuses two just below; that check's assertions hold as
written (sect. 4).

**Changed 2026-09-26 11:11 MDT, tier 2's early exit scaled to the cycle.**
Ruling 17 of the 2026-09-26 triage: "scale it to half the local cycle
jump". The bootstrap (sect. 3b) stopped at the first
reference-seeded curve of at least 15 picks within 0.4 km/s RMS of
`ref=`, which is wider than a cycle on a long pair: at 10.5 km the
jump of sect. 3 item 4 runs from 167.5 m/s at 1.5 Hz to 25.4 at
7 Hz. It now stops at one whose RMS distance from `ref=`, each pick
measured in half the local cycle jump at its own frequency, is at
most one,

$$
\sqrt{\frac{1}{n} \sum_k \left(\frac{v_k - c_\mathrm{ref}(f_k)}
{\tfrac12 \Delta v(f_k, c_\mathrm{ref}(f_k))}\right)^2} \le 1,
$$

frequency by frequency rather than one value over the picks,
because the jump changes by a factor of 6.6 across that band and
one value would be a cycle wide at one end or a small fraction of
one at the other. The same constant, doubled, decided whether the
flat sweeps are skipped after the reference seed; that test is now
the same measure at two, one cycle. Only this tolerance changed:
tier 2 is the maintainer's pinned Wendian design, and its presets,
step schedule, seeds, score $n_{\mathrm{picks}}\thinspace e^{-\mathrm{RMS}/0.5}$
and refinement are as they were. **`n07` still fails on tier 2**,
and the 08:27 note's reading of why does not hold for it: on its
10.5 km pair the reference-seeded picker returns no pick at any
preset or step, with 8 s of lag or 16, so neither early exit is
reached. The curve comes from the flat seed at 2.0 km/s, chosen by
the score, whose RMS is in km/s, then refined toward its own picks,
and it misses by +18.2 percent at 2.06 Hz as before. The anchor is
a scripted picker (sect. 4, T6).

**Changed 2026-09-26 11:10 MDT, D6's floor ruled: `qfloor=`, the user's,
off by default.** Ruling 14 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a) went against
its recommendation, which was to drop a pair whose mean tier 1
quality is under 0.5. The maintainer: "I don't want to drop that
automatically. It needs a user-set parameter rather than a hard
0.5." `qfloor=` (sect. 2) drops a tier 1 pair whose mean quality
over its picks (sect. 3 item 8) is under it, names the pair and that
mean on stderr, counts the pairs so dropped in a line of their own
and in the tally, and does not hand the pair to the fallback, whose
flat sweeps can pick a curve out of noise (sect. 3b). Unset, it
drops nothing; a value outside $[-1, 1]$, the range of $q$, refuses.
The triage's measurements, noise-only pairs 0.03 to 0.43 and signal
pairs 0.93 and above, are in the parameter's documentation as
guidance, not as a default. T4 gains the checks (sect. 4); D6
records the ruling (sect. 8).

**Changed 2026-09-26 08:27 MDT, the 2026-09-26 review's 4.2 (N7,
N8): the width's floor never above a cycle, and a column the
reference cannot resolve is refused.** The proximity width was
$\mathrm{clip}(\tfrac12 \Delta v, \texttt{sigmin}, \texttt{sigma})$,
so on a long pair at high frequency, where a cycle $\Delta v$ is
narrower than `sigmin=` (25 m/s at 10.5 km and 7 Hz against 50), several
aliases sat inside one width and tier 1 followed a wrong one, 11
percent high with a quality of one (`n07`). The floor is now
$\min(\texttt{sigmin}, \Delta v)$, and a column whose second
candidate also lies within the width of the prediction is refused,
counted, and said per pair (Kästle and others 2016 on the cycle
ambiguity): at the default `sigmin=` that is every column where a
cycle is narrower than 50 m/s, since the reference is trusted to no
better. On `n07` the 10.5 km pair keeps 44 columns, each within 0.2
percent of $c(f)$. Two findings stay flagged: that pair's group
arrival lies past the fixture's 8 s of lag above about 4.4 Hz,
which is what its image followed there, and no gate compares the
arrival with the lag axis; and tier 2 still mispicks it by 18
percent at 2 Hz, where a cycle (134 m/s) is inside the fallback's
early-exit tolerance of 0.4 km/s RMS. A pair of coincident
stations was skipped without a word; it is now dropped, counted,
and named (N8).

**Changed 2026-09-26 08:09 MDT, the first review's 3.2: the branches
folded, and a quality that is not one for noise.** Tier 1 read the
causal half alone, so a field on the negative lags only was dropped
or mispicked, and its quality was the image value at the pick,
which is one at any pick: a column of the image is a unit cosine in
$1/c$ for any input, noise included (noise-only pairs read 0.997).
Tier 1 now transforms the fold of the two branches (Bensen and
others 2007; sect. 3 item 2), and its quality is the image averaged
over the frequencies around the pick (sect. 3 item 8): about 0.99 on
the T1 ridge, 0.15 to 0.43 on noise-only pairs, whose expected level
is $1/9$. D6's floor stays deferred; the noise floor it would be set
against is now known.

**Changed 2026-09-26 07:56 MDT, the first review's 3.1: tier 1's
image carries the far-field $\pi/4$.** The causal branch of a
diffuse-field correlation has the far-field phase $-(kr - \pi/4)$
(Yao and others 2006; Lin, Moschetti and Ritzwoller 2008; Boschi
and others 2013), and the image of sect. 3 item 3 modelled it as a
pure delay, so every tier 1 pick sat $1/(8 r/\lambda)$ above $c(f)$:
9 percent at $r/\lambda = 1.4$, 3 at 4, 0.2 at 54 (`n07` of the
2026-09-26 review). The image now carries the term, and T1 and T2
(sect. 4) read the diffuse-field $J_0$ volume in place of the
delayed pulse, which had no $\pi/4$ and so agreed with the
omission. On that volume the picks sit within 0.3 m/s of $c(f)$ at
$r = 3$ km over 2 to 7 Hz; the residual is the next term of the
Hankel expansion, a phase of $1/(8x)$ with $x = 2\pi f r / c$, so a
velocity miss of $c/(8x^2)$, and grows toward a wavelength, where
`minlam=` is the gate (D7).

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
  index; with no `block=` it is `ZZ` where the list names it, the
  only block of a volume of one block whatever its name, and block 0
  where the header has no list, and several blocks with no `ZZ` are
  refused with the values to give; a block given by index, or read
  as the only block, meets the kernel of its name in the list, and a
  list with another count of names than the volume has blocks, as a
  window of axis 4 leaves, is refused: ADR 0072 item 5 and its
  amendments of 2026-12-04 and 2026-12-05). v1 requires
  `n3 = n2` (every station a master) and refuses otherwise.
- `recs=`: float, `n1 = 2` (x, y in metres), `n2` = receivers, as
  `xcorr` and `beamsteer` take it.
- `ref=`: float, `n1 = 2` (frequency in Hz, phase velocity in m/s),
  `n2` = points, frequency strictly increasing; or one axis whose
  `unit1` is `Hz`, a velocity per frequency bin, read as the points
  $(o_1 + k\thinspace d_1, v_k)$ of the bins that are not zero (D9,
  issue #358). Required in v1 (D2); `pickpanel` on a `dispersion`
  panel of the virtual-shot gather writes both: `refout=` the pairs,
  a bin outside the curve left out, and its main output the curve on
  one axis, zero in such a bin. One axis with another unit or none
  is refused, with what to add (D9).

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
500 and 50; the floor never above the local cycle jump, changed
2026-09-26), `jump=` (0.65), `amin=` (0.25), `mute=` (the zero-lag
mute's cosine roll-on as a fraction of the mute length, 0.2),
`minpicks=` (4), `pairout=`, `zcout=`, `qout=`, `tierout=`,
`qfloor=` (the floor on a tier 1 pair's mean quality, off unless
given; added 2026-09-26, D6), `repick=` (y or n, n; added 2026-09-27,
rulings 33 and 34: re-pick a walked pick on the reference's branch,
sect. 3 item 5 and sect. 3b).

Outputs: the curves, float, `n1` = frequency (`o1 = fmin`,
`d1 = df`), `n2` = pairs that passed the distance gate and the
picker, in (master, receiver) order with receiver above master;
zero where no pick exists. `pairout=`: float, `n1 = 6` (master
index, receiver index, master x, y, receiver x, y), `n2` = pairs.
`zcout=`: float, `n1 = 4` (frequency, velocity, branch, pair
column), `n2` = crossings over every kept pair.
`qout=` (added 2026-09-25, D6): float, the curves' own axes, the
quality of every pick and zero where there is no pick; tier 1
writes the image averaged around the pick, sect. 3 item 8, in
$[-1, 1]$ (changed 2026-09-26; it was the image value at the pick,
which is one for noise), and tier 2 the kernel-density amplitude,
which is a different quantity.
`tierout=` (added 2026-09-25, D6): float, `n1` = pairs, 1 where
the ridge produced the curve and 2 where the fallback did. The two
qualities are not comparable, so a consumer that weights or
thresholds must read `tierout=` alongside `qout=`; `tier=auto`
calls the fallback exactly on the pairs the ridge could not
follow.

## 3. Definitions, pinned

Per pair with distance $r$ and the pair's trace $u(\tau)$:

1. **Zero-lag mute**: $u = 0$ for $|\tau| < r/v_{f\max}$, then a
   cosine roll-on of `mute=` times that length on each side.
2. **The folded causal half**
   $u_c(\tau) = \tfrac12(u(\tau) + u(-\tau))$ for $\tau \ge 0$, the causal and the time-reversed
   acausal branch averaged (Bensen and others 2007; changed
   2026-09-26, the first review's 3.2, from the causal half alone),
   zero otherwise, zero-padded to `pad=`; its spectrum $S_c(f)$
   carries the phase $-2\pi f r / c(f) + \pi/4$ of the arrival (the
   transform's $e^{-i\omega t}$ sign, the far-field term of item 3),
   whichever branch the field's energy is on. **The symmetric trace**
   $u_s(\tau) = \tfrac12(u(\tau) + u(-\tau))$, velocity-filtered to
   $[r/v_{f\max},\thinspace r/v_{f\min}]$ with seislib's 5 percent cosine
   ends, mirrored to negative lag; its real spectrum
   $\mathrm{Re}\thinspace S_s(f)$ is the Bessel-shaped cross-spectrum of a
   diffuse field (Aki 1957; Kästle and others 2016).
3. **The image**

    $$I(f, c) = \mathrm{Re}\negthinspace\left[\frac{S_c(f)}{|S_c(f)|}\thinspace e^{+i (2\pi f r / c - \pi/4)}\right] \in [-1, 1],$$

    on `nv=` velocities from `vmin=` to `vmax=` and the frequency
    grid `fmin=` to `fmax=` step `df=` (the nearest transform bin at
    or above each grid point). The $-\pi/4$ (changed 2026-09-26, the
    first review's 3.1) undoes the far-field phase of the causal
    branch, $S_c \propto e^{-i(kr - \pi/4)}$ for $kr \gg 1$, so a mode
    at $c(f)$ is a ridge of value one at $c(f)$ and not
    $1/(8 r/\lambda)$ above it; cycle-skipped aliases are ridges
    beside it, one cycle apart in $1/c$.
4. **The cycle jump** at $(f, v)$:
   $\Delta v = \big|v - 1/(1/(r f) + 1/v)\big|$, the velocity
   difference of one cycle in $r f / c$.
5. **Ridge following**, one column per grid frequency, ascending:
   the predicted velocity is the reference curve's value at the
   first column and afterwards the last pick plus the reference
   curve's change since the last picked frequency; the proximity
   width is
   $\sigma = \mathrm{clip}(\tfrac12 \Delta v,\thinspace \min(\texttt{sigmin}, \Delta v),\thinspace \texttt{sigma})$, its floor
   never above one cycle (changed 2026-09-26, the 2026-09-26
   review's 4.2; the floor was `sigmin=` alone); every local
   maximum of the column above `amin=` times the column's maximum
   is refined by
   parabolic interpolation and scored by its value times
   $e^{-\frac12((v - v_{\mathrm{pred}})/\sigma)^2}$; when the second
   best of them also lies within $\sigma$ of $v_\mathrm{pred}$ the
   reference cannot choose the cycle and the column is refused,
   the count said per pair on stderr (added 2026-09-26); otherwise
   the best is the pick unless it sits more than `jump=`
   $\times\thinspace\sigma$ from the last pick, in which case the column is
   skipped. Under `repick=y` (added 2026-09-27, rulings 33 and 34) a
   best more than half a cycle, $\tfrac12 \Delta v(f, c_{\mathrm{ref}})$,
   from the reference is set aside and the column chosen again with
   $v_\mathrm{pred} = c_{\mathrm{ref}}(f)$, as at the first column,
   the pick held to `jump=` $\times\thinspace\sigma$ from the reference
   rather than from the last pick; the count of such columns is said
   per pair. Fewer than `minpicks=` picks fails the pair. A pair of
   stations at one point ($r = 0$) is dropped, counted, and named
   (added 2026-09-26, N8). The picks are smoothed by the
   seven-point quadratic Savitzky-Golay filter
   $(-2, 3, 6, 7, 6, 3, -2)/21$, ends held.
6. **Onto the grid**: picked columns keep their pick; unpicked
   columns between the first and last pick are linearly
   interpolated; outside the picked span the curve is zero (D3).
7. **Zero crossings** (diagnostic, Kästle's enumeration as seislib
   does it): the sign changes of $\mathrm{Re}\thinspace S_s$ between `fmin=`
   and `fmax=`, linearly interpolated in frequency; a crossing
   with a positive left value (the curve falling through zero, as
   $J_0$ does at its first zero) matches the odd-numbered zeros of
   $J_0$ and one with a negative left value the even-numbered
   zeros (first zero numbered one; corrected 2026-09-26 to the
   code, the first review's 3.12, this sentence had them the other
   way), and each match gives
   $c = 2\pi f r / j_n$ within the search band, with branch index
   $n - k$ for the $k$-th crossing of its kind. $J_0$'s zeros come
   from McMahon's expansion refined by four Newton steps on a series
   evaluation of $J_0$ (numpy only; within $10^{-8}$ of scipy's).
   **Added 2026-11-15, ADR 0072:** under `kernel=dj1`
   the crossings are matched to the zeros of $J_0 - J_2$ instead,
   found by bisection to $2 \times 10^{-8}$; $J_0 - J_2$ starts
   positive and falls through its first zero as $J_0$ does, so the
   rule above holds unchanged.
8. **Tier 1's quality** (added 2026-09-26, the first review's 3.2),
   at every column $j$ the curve holds, with velocity $v_j$:

    $$q_j = \frac{1}{N_j} \sum_{|f_k - f_j| \le 4/T} \mathrm{Re}\negthinspace\left[\frac{S_c(f_k)}{|S_c(f_k)|}\thinspace e^{+i (2\pi f_k r / v_k - \pi/4)}\right], \qquad v_k = v_j + c_\mathrm{ref}(f_k) - c_\mathrm{ref}(f_j),$$

    over the $N_j$ transform bins $f_k$ within $4/T$ of $f_j$, $T$ the
    folded trace's length, so the window spans nine independent
    frequencies, along the reference's shape through the pick. It
    lies in $[-1, 1]$ and is near one on a ridge. The image at the
    pick's own frequency is one by construction, for noise too, so
    no statistic of one column separates the two; away from it
    noise's phase is random, the image there has mean zero and
    variance one half, and $q$ for noise sits near $1/9$ with a
    spread of about $1/\sqrt{18} = 0.24$ (measured 0.15 to 0.43 over
    the columns of six noise-only pairs, the columns being
    correlated; 0.99 on T1's ridge, 0.93 on it with noise of 30
    percent of its peak). A floor on $q$ is D6's and stays deferred.
    *Changed 2026-09-26 11:10 MDT, ruling 14: the floor is
    `qfloor=`, set by the user and off by default; a tier 1 pair whose
    mean* $q$ *over its picks is under it is dropped and named (D6).*
9. **The group-arrival gate** (added 2026-09-26, ruling 18 of the
   2026-09-26 triage), per pair and before either tier: a column
   whose group arrival from the reference curve,

    $$\tau_g(f) = r\thinspace \frac{\mathrm{d}}{\mathrm{d}f}\negthinspace\left(\frac{f}{c_\mathrm{ref}(f)}\right) = r\thinspace \frac{c_\mathrm{ref}(f) - f\thinspace c_\mathrm{ref}'(f)}{c_\mathrm{ref}(f)^2},$$

    with $c_\mathrm{ref}$ linear between the points of `ref=` and held
    beyond them (so $c_\mathrm{ref}' = 0$ there), exceeds the last lag
    the fold holds, $(n_s - 1)\thinspace d_1$ with
    $n_s = \min(i_0 + 1,\thinspace n_1 - i_0)$ and $i_0$ the zero lag's index (the input's last lag
    on the symmetric axis `xcorr` writes), is unpicked. Tier 1's image
    column there is zeroed, so the ridge never picks it, and both
    tiers' curves are cut there as `minlam=` cuts (D7); a tier left
    with fewer than `minpicks=` columns is not tried. The count per
    pair is said on stderr.

## 3b. Tier 2, pinned

Two layers, with two provenances:

- **Changed 2026-09-25, two-station D6**: `extract_dispcurve`
  returns a three-column curve, the third being the pick's
  kernel-density amplitude. It is already `picks` column 2 inside
  the routine and upstream discards it at the smoothing step; the
  translation interpolates and smooths it exactly as it does the
  velocity. Anchor T7 compares columns 0 and 1 against seislib to
  1e-9 as before, and asserts the third column is finite and
  positive, since it has no upstream counterpart.
- **The picker** is `python/gabbro/passive/seislib_pick.py`, a
  translation of three routines of seislib.an 1.1.4
  (`velocity_filter`, `get_zero_crossings`, `extract_dispcurve`)
  onto numpy, `derived from seislib (MIT)` with the licence carried
  in `third_party/seislib/`. What changed in translation, and
  nothing else: scipy's `interp1d` with extrapolation, `find_peaks`,
  `linregress`, `jn_zeros`, and `j0` are replaced by numpy
  equivalents (the Bessel zeros within $10^{-8}$ of scipy's);
  obspy's `cosine_taper` is replaced by a plain Tukey taper of our
  own (obspy is LGPL and barred); the plotting and the manual
  picking are dropped. The horizontal-polarization branch, dropped
  with D5, is carried since 2026-11-15 (ADR 0072) as
  `kernel=dj1`, with the zeros of $J_0 - J_2$ found to
  $2 \times 10^{-8}$ where seislib interpolates them linearly on a
  grid of five points a zero (good there to $2 \times 10^{-3}$). The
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
  of at least 15 picks within 0.4 km/s RMS of the reference
  (*changed 2026-09-26 11:11 MDT, ruling 17: within half the local cycle
  jump, RMS, each pick at its own frequency; the note of that time
  at the head of this spec*), else
  sweeps flat references, each constant over $\max(0.1, f_{\min})$
  to $\min(f_{\max}, 5)$ Hz, from `vmin=` to
  $\max(\min(v_{\max}, 1.5\thinspace v_{\mathrm{ref},0}),\ v_{\min} + 0.3)$ in 0.3 km/s steps, at most
  29 of them, where $v_{\mathrm{ref},0}$ is the reference's first value,
  at its lowest frequency, and keeps the best score
  $n_{\mathrm{picks}}\thinspace e^{-\mathrm{RMS}/0.5}$; then
  `maxiter=` refinements, each the first preset and step that yields
  four picks, with the reference replaced by the binned median of
  the picks (0.05 Hz bins, Savitzky-Golay), blended as 0.35 of that
  median and 0.65 of the old reference (half and half after the
  bootstrap) (*changed 2026-09-27 10:08 MDT, ruling 39: the flat sweep's
  span, top and count and the blend's weights are stated as the
  code has them; the text had read the top as the reference at*
  $f_{\min}$, *left the span and the count unsaid, and the blend
  the other way round*). The result is put on the grid as
  tier 1's is (D3). Under `repick=y` (added 2026-09-27, rulings 33
  and 34) a result more than a cycle from the reference, its
  `cycle_rms` above 2 (ruling 17's measure), is moved whole by the
  whole number $k$ of zero-crossing branches, $\pi$ each in
  $x = 2\pi f r / c$, that brings it nearest the reference in RMS,
  $c' = 2\pi f r / (x + k\pi)$, its shape kept, and the move said
  per pair. The tree's `Mpickdisp.c` did the same sweeps in
  C; this is a fresh writing of the maintainer's own design.

The input to tier 2 is the symmetric, velocity-filtered trace's
spectrum (sect. 3 item 2), the diffuse-field cross-spectrum the
Bessel picture assumes; tier 1 reads the same fold unfiltered
(changed 2026-09-26; it read the causal half alone). A pair that
neither tier picks is dropped and said. Its curve is cut at the
group-arrival gate of sect. 3 item 9 as tier 1's is (added
2026-09-26 11:12 MDT, ruling 18); the picker's input is unchanged.
The fallback is looser
than the ridge: its flat-velocity sweeps with the last presets
(pick threshold zero) can return a curve from a noise-only pair,
as seislib's picker itself can; `tier=1` is the strict setting,
and a `qout=`-style quality for the fallback's picks is a follow-up
(D6).

## 4. Verification, the plan this spec is

Numpy constructions from sect. 3, `rtol=1e-6` where the tool does
arithmetic the reference repeats, exact where it moves values:

- **T1, a non-dispersive pair** (fixture changed 2026-09-26, the
  first review's 3.1): the diffuse-field correlation whose
  symmetric spectrum is $w(f)\thinspace J_0(2\pi f r / c_0)$ (Aki 1957),
  whose causal branch carries the far-field $\pi/4$ a delayed pulse
  lacks, through the tool with a flat reference at $c_0$: the curve
  equals $c_0$ within one velocity sample of the image across the
  band, which holds because the residual of the far-field form,
  $c/(8x^2)$, is under 0.1 m/s there and the band edge adds 0.3,
  while the $\pi/4$ left out would miss by nine samples; `pairout=`
  holds the pair's indices and coordinates exactly; the image the
  tool built (recomputed in numpy) has a ridge near one at $c_0$.
- **T2, a dispersive pair**: the same with $c(f)$ linear in $f$ and
  the reference offset by 10 percent: the curve tracks $c(f)$
  within two velocity samples; a reference offset by a full cycle
  at the top of the band is a documented failure of tier 1 and
  is asserted as such (the pair is dropped or the curve is the
  alias), so nobody mistakes v1 for v2.
- **T3, the zero crossings**: on a synthetic
  $\mathrm{Re}\thinspace S_s = J_0(2\pi f r / c_0)$ built from a numpy
  series, the crossings lie at the Bessel zeros within one
  transform bin, the branch-0 velocities equal $c_0$ within one
  percent, and the zeros of $J_0$ agree with scipy's when scipy is
  importable (skipped out loud otherwise).
- **T4, the gates**: `dmin=`/`dmax=` drop pairs exactly; under
  `tier=1` a pair whose ridge cannot be followed (noise only) is
  dropped and the tool says so on stderr (under `tier=auto` the
  fallback's flat-velocity sweeps can pick a curve out of noise, as
  seislib's picker can; that is the method's own looseness, noted
  in sect. 3b and not hidden); `n3 != n2`, a missing `ref=`, and a
  block name the header lacks refuse. Added 2026-09-26 (the first
  review's 3.2): at the default `jump=` the noise-only pair's mean
  quality is below 0.5 while T1's is above 0.9; and T1's volume with
  its positive lags zeroed (a field on the acausal branch alone)
  picks $c_0$ within one velocity sample after the fold. Whether the
  noise-only pair is also dropped at the default `jump=` turns on a
  floor, which is D6's and deferred. Added 2026-09-26 (the
  2026-09-26 review's 4.2): a pair 10.5 km long on the $J_0$ volume
  with the exact reference keeps only columns within one percent of
  $c(f)$ and refuses, and says, those above 5 Hz, where a cycle is
  narrower than `sigmin=`; and two coincident stations of three are
  one pair dropped and named, the tally reading "2 pairs picked (0
  by the fallback), 1 dropped". Added 2026-09-26 11:10 MDT (ruling 14):
  without `qfloor=` the noise-only pair is picked; under `qfloor=0.5`
  it is dropped and named with its mean quality, T1's pair is kept
  unchanged, and `qfloor=1.5` refuses. Added 2026-09-26 11:12 MDT (ruling
  18): on the same 10.5 km volume, under `tier=1 sigmin=10` and under
  `tier=2`, no column above 4.38 Hz, where the arrival passes the 8 s
  of lag, is kept, and stderr says the 43 unpicked; the columns tier
  1 keeps lie within one percent of $c(f)$. Added 2026-09-27 11:04 MDT
  (rulings 33 and 34): under `tier=2 repick=y` the same pair keeps 38
  columns within one percent of $c(f)$ and stderr says the curve
  moved four branches slower; on an image whose ridge drifts 0.3 of
  a cycle a column for four columns under `jump=1`, the ridge alone
  ends a cycle slow and `repick=y` keeps every column and ends within
  one percent of $c_0$; a curve five branches fast moves back onto
  the reference exactly, and one within a cycle is left as picked;
  without `repick=` every output is as before, byte for byte on
  wa_dnr's 192 windows. Added 2026-12-03 23:19 MST (#271): a `ref=`
  of one axis, twenty velocities rising, twenty falling and nineteen,
  is refused in one line that names the file and its count, and
  $n_1 = 2$ with a trailing axis of one is still read as a curve.
  Amended 2026-12-06 01:25 MST (#358): those three files carry no unit,
  and the line says what to add; on T1's volume, with a reference
  bowed about $c_0$ so that the quality of the picks moves with it,
  a `ref=` of one axis in Hz with bins of zero, float and double, gives
  every output the bytes of the same curve written as pairs by numpy,
  and stderr counts the bins left out; the same velocities one bin up
  the axis give other bytes; pairs of $n_1 = 2$ carrying `unit1=Hz`
  are read as pairs; one axis with no unit, or with `unit1=s`, and a
  curve with one bin on it, are each refused in one line.
- **T6, the fallback**: a diffuse-field pair whose symmetric
  correlation has the spectrum $w(f)\thinspace J_0(2\pi f r / c(f))$ with
  noise (the Bessel picture the picker assumes; a one-sided
  delayed pulse is not one, its cosine zeros lie an eighth of a
  cycle off the Bessel zeros) through `tier=2` with a reference 5 percent
  off: the curve is within 2 percent of $c(f)$ wherever picked and
  covers at least a third of the band (the picker's early exit
  keeps the first curve that matches the reference's shape, which
  need not be the longest), zero outside the picked span, and
  stderr counts the
  fallback; a cycle-off reference through `tier=auto` yields a
  curve or a said drop. Added 2026-09-26 11:11 MDT (ruling 17): with the
  picker scripted to return, for a 10.5 km pair, first a curve one
  cycle off `ref=` at every pick (0.101 km/s RMS, inside the old
  0.4) and then the exact curve, the bootstrap returns the exact one;
  a first curve 0.3 of a cycle off is taken at once.
- **T7, fidelity to seislib**: on a dispersive Bessel cross-spectrum
  with noise, `seislib_pick.extract_dispcurve` and seislib's own
  return the same curve to $10^{-9}$ km/s and the same zero
  crossings as sets, when seislib is importable (under a one-line
  numpy-2 shim for its `np.in1d`); skipped out loud otherwise. The
  velocity filter is not compared, since the taper is ours by
  design.
- **K1 to K6, the horizontal kernel** (ADR 0072, added
  2026-11-15): the azimuthal averages of plane waves, by quadrature,
  are $J_0$, $\tfrac12(J_0 - J_2)$ for in-line motion and
  $\tfrac12(J_0 + J_2)$ across it (K1); the zeros of $J_0 - J_2$
  agree with a bisection on that quadrature to $10^{-7}$ and with
  scipy's zeros of $J_1'$ to $5 \times 10^{-8}$ (K2); a
  $J_0 - J_2$ cross-spectrum's crossings put one branch on $c_0$
  within one percent against $J_0 - J_2$'s zeros and none against
  $J_0$'s (K3); on a diffuse-field RR pair `kernel=dj1` tracks
  $c(f)$ within one image sample through tier 1 and within two
  percent through tier 2, and the header records the kernel (K4);
  a named block that does not match its kernel, `kernel=j1`, ZR
  and RT are refused, ZR and RT by index too (K5); RR by index
  under `kernel=j0` is refused, RR by name, by index and by index
  on a volume with no list give the same bytes under `kernel=dj1`,
  and a list of two names over one block, as `window n4=1` leaves
  it, is refused for the default block and for `block=RR` (K6,
  issue #368, added 2026-12-04); a volume whose only block is
  `self` reads with no `block=` in the bytes of `block=self` and
  `block=0`, `block=ZZ` is refused there as before, two blocks named
  NN and EE are refused with no `block=` in a line that ends with
  the values to give, and a lone RR block with no `block=` is
  refused under `kernel=j0` and read under `kernel=dj1` (K6,
  issue #270, added 2026-12-05); a $J_0$ pair put as the blocks ZZ
  and TP of a rotated volume reads TP without `xcorr_transverse=` in
  ZZ's bytes with one line, under `clockwise` in the same bytes with
  nothing said, under `counterclockwise` in the bytes of the block
  negated under `clockwise`, which are not ZZ's, with its line, and
  under another value in ZZ's bytes with the line naming it (K6,
  issue #69, added 2026-12-13 21:35 MST).
- **T5, real data**: the GSN II.COCO and II.KAPI pair of the
  maintainer's notebook, black-box in scratch, the picked curve
  against the notebook's, when the volume is produced through
  gabbro's own IO (the obspy wall is the ANT spec's, item 5). The
  BHP Ocelot volumes the notebooks were built on are proprietary
  and are not used, not even in scratch (the audit, 2026-09-16).

## 5. Out of scope, on purpose

The spline extrapolation onto the grid (D3), the
Gaussian distance-scaled zero-lag taper of the tree (D4), the
mixed-component $J_1$ branches of ZR and RZ (D5 and ADR 0072; the
$J_0 - J_2$ branches of RR and TT are in, `kernel=dj1`),
per-master reference cubes and VSG-panel steering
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
                35:415-456; its far-field phase after Lin, Moschetti
                and Ritzwoller (2008), Geophysical Journal
                International 173(1):281-298,
                doi:10.1111/j.1365-246X.2008.03720.x.

That is tier 1's and the tool's header. Tier 2's picker carries

    Provenance: derived from seislib (Fabrizio Magrini), MIT, see
                third_party/seislib/MANIFEST.toml

with the same Algorithm line, the MIT text in `third_party/seislib/`,
and NOTICE naming seislib. No authorship offer arises on either
route (the audit's ruling); the tier-1 design and the tier-2
sweeps are the maintainer's own.

## 7. Papers

- Abramowitz, M. and Stegun, I. A. (1964). Handbook of Mathematical
  Functions. National Bureau of Standards, sect. 9.2 (the Hankel
  asymptotic expansion).
- Aki, K. (1957). Space and time spectra of stationary stochastic
  waves, with special reference to microtremors. Bull. Earthq. Res.
  Inst. 35, 415-456.
- Bensen, G. D., Ritzwoller, M. H., Barmin, M. P., Levshin, A. L.,
  Lin, F., Moschetti, M. P., Shapiro, N. M. and Yang, Y. (2007).
  Processing seismic ambient noise data to obtain reliable
  broad-band surface wave dispersion measurements. GJI 169(3),
  1239-1260. doi:10.1111/j.1365-246X.2007.03374.x.
- Boschi, L., Weemstra, C., Verbeke, J., Ekström, G., Zunino, A. and
  Giardini, D. (2013). On measuring surface wave phase velocity from
  station-station cross-correlation of ambient signal. GJI 192(1),
  346-358. doi:10.1093/gji/ggs023.
- Kästle, E., Soomro, R., Weemstra, C., Boschi, L. and Meier, T.
  (2016). Two-receiver measurements of phase velocity:
  cross-validation of ambient-noise and earthquake-based
  observations. GJI 207(3), 1493-1512. doi:10.1093/gji/ggw341.
- Lin, F.-C., Moschetti, M. P. and Ritzwoller, M. H. (2008). Surface
  wave tomography of the western United States from ambient seismic
  noise: Rayleigh and Love wave phase velocity maps. GJI 173(1),
  281-298. doi:10.1111/j.1365-246X.2008.03720.x.
- Magrini, F., Lauro, S., Kästle, E. and Boschi, L. (2022).
  Surface-wave tomography using SeisLib. GJI 231(2), 1011-1030.
  doi:10.1093/gji/ggac236.
- Yao, H., van der Hilst, R. D. and de Hoop, M. V. (2006).
  Surface-wave array tomography in SE Tibet from ambient seismic
  noise and two-station analysis: I. Phase velocity maps. GJI
  166(2), 732-744. doi:10.1111/j.1365-246X.2006.03028.x.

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
  `pickpanel`, or the user supplies one. **RULED 2026-09-24, the
  maintainer: stays pinned, with one documentation addition.**

  The house pattern for the third time, after `nv=`
  (surface-wave D2) and `side=` (surface-wave D1): refuse to
  guess where no default is right. It matters most here. The
  two-station phase measurement is ambiguous by whole cycles and
  `ref=` chooses the branch, so a wrong reference does not fail
  visibly. It returns a smooth, plausible curve on the wrong
  cycle, which inverts to a smooth, plausible, wrong model.
  Silent and systematic is the worst failure class available,
  and an OBN default shipped to someone working a volcano flank
  or a geophone line would be exactly that trap. The ergonomic
  cost is near zero because the flow builds the reference from
  two tools it already runs.

  **The addition, done 2026-09-24**: the description explained
  how `ref=` is used, through the Gaussian guide of width half
  the local cycle jump, but not what it costs to get wrong.
  `tools/pickdisp/tool.toml` now says that plainly, so the
  consequence reaches the generated doc and not only this spec.
- **D3, the curve is on the image grid**, linear between picked
  columns, zero outside the picked span; the tree's cubic spline
  with slope extrapolation is v2. **RULED 2026-09-24, the
  maintainer: stays pinned, with the quantisation noted as the
  piece to revisit.**

  Three choices, kept for three different reasons. *Linear
  between picked columns* is the honest interpolant: a cubic
  spline invents curvature the data did not supply, and
  curvature in a dispersion curve is what an inversion reads as
  structure. *Zero outside the picked span* is an unmistakable
  "no measurement here" sentinel, where the tree's slope
  extrapolation is indistinguishable downstream from a measured
  value, which is how a confident velocity appears at a
  frequency nothing constrained; deferring it to v2 defers a
  hazard rather than a feature. The sentinel is consistent end
  to end, confirmed 2026-09-24 against
  `tools/raytomo/tool.toml`, which reads its input as "phase
  velocity in m/s, zero where a pair has no pick". Anyone
  changing this must change `raytomo` in the same breath.

  **The piece to revisit: grid quantisation.** Picks are
  reported on the `nv=` velocity grid with no sub-cell
  interpolation of the ridge peak, so the reported precision has
  a floor of one cell, and by surface-wave D2's arithmetic that
  floor is not uniform: 6 percent of the velocity at the slow
  end of a 200 to 3980 m/s axis, 0.3 percent at the fast end. It
  is worst where the measurement matters most. Sub-cell
  interpolation is cheap and standard and would remove it.
  **Reassess when** the pick scatter across a frequency band is
  measured and found to approach the cell size: at that point
  the grid, not the data, is the limit.
- **D4, the zero-lag mute is a hard window with a cosine roll-on**;
  the tree also applies a Gaussian taper whose width scales with
  distance in a way tuned to one survey. **RULED 2026-09-24, the
  maintainer: stays pinned, with a floor flagged as the reassess
  item.**

  Pinned for D2's reason. `r/vfmax=` is a physical criterion,
  everything arriving faster than the fastest plausible surface
  wave, and it travels to any survey; a Gaussian with constants
  tuned to one survey does not, and tuned constants are the same
  trap as a borrowed reference curve. The cosine roll-on meets
  the real concern behind the tree's Gaussian, that a hard edge
  rings through the band-pass.

  **The gap, and it is the one the Kilauea array is stuck on.**
  A mute proportional to $r$ shrinks to nothing at short
  distance: at $r = 300$ m with `vfmax=3500` the muted half-width
  is 0.086 s. The zero-lag artifact does not shrink with
  distance. Its width is set by the measurement bandwidth,
  roughly $1/(2\pi b f_k)$, which is about 2 s at a 0.4 Hz centre
  with $b = 0.2$. So short pairs are under-muted by more than an
  order of magnitude, which is exactly the complaint in the
  Kilauea methods note that the spike "captures the envelope peak
  of every pair shorter than a few kilometres". Two causes with
  two scalings, $\propto r$ for the too-fast arrivals and
  $\propto 1/\text{bandwidth}$ for the band-limited spike, are
  being served by one distance-proportional rule.

  **Reassess with a floor**, `max(r/vfmax, w)` for a $w$ set by
  the bandwidth of the consumer's band set, when short-offset
  pairs are seen to misbehave. Not specified now because $w$
  depends on a band set this spec does not own and has not been
  measured; recorded so the reasoning is not re-derived from
  scratch when it bites.
- **D5, vertical-component branches only** ($J_0$); the
  horizontal-polarization form waits for a use. **RULED
  2026-09-24, the maintainer: stays pinned, with the two notes
  below.** **2026-11-15: superseded by ADR 0072**: RR and
  TT read with $J_0 - J_2$ (`kernel=dj1`) in both tiers, the forms
  derived from plane waves by quadrature and held to seislib's
  `horizontal_polarization`; note 2 does not reach RR or TT, whose
  products of two horizontals do not change with the handedness of
  T or the station order; ZR and RZ wait for the sense of the
  motion, which sets the sign of their $J_1$.

  Pinned on anchors, not on effort. The generalization is not one
  formula with a component index: each component pair has its own
  Bessel form and they split by wave type, Rayleigh from ZZ
  against Love from TT and the radial pairs, out of the Aki SPAC
  relations and the Kastle and Magrini line already cited in
  sect. 8. Each needs its own anchor pinned. Writing them from a
  general recollection of SPAC is what sect. 9 rule 1 forbids,
  and a wrong sign or a missing $J_2$ term yields a plausible
  curve rather than an obvious failure. Nothing is foreclosed by
  waiting: `xcorr` already writes all nine blocks with rotation,
  so the horizontal forms are a pure consumer addition with no
  upstream change to regret.

  **Note 1, the trigger is approaching.** The maintainer's
  Kilauea tree carries a multicomponent plan and its methods note
  already enumerates the nine components, so "waits for a use" is
  unlikely to hold. The gating item when it fires is the
  citation, not the code; identify the anchors before anyone is
  in a hurry.

  **Note 2, a dependency that is otherwise invisible.** Love from
  TT requires the handedness of T, and the WA DNR comparison
  found exactly that mismatch: the reference takes T clockwise
  from R where gabbro takes it counterclockwise. For ZZ the
  difference does not show. The moment TT is used it is a sign
  error in the measurement. **This item therefore depends on
  `surface-wave-v1.md` D6**, the proposal that a tool whose output
  carries a directional convention record it in the header, being
  settled first.
  *Settled 2026-12-13 21:35 MST (issue #69): D6 is adopted and
  built.* `xcorr` records T's handedness as
  `xcorr_transverse=clockwise` under `rotate=y`, which since
  2026-11-17 is the reference's convention as well. TT carries T twice
  and RR not at all, so neither changes with it and the kernels of ADR
  0072 read them as before; of the blocks that carry T once,
  `pickdisp` refuses RT, TR, ZT and TZ and reads TP and PT under the
  key, by the rule of D6.
- **D6, no quality on the fallback's picks yet.** seislib's picks
  carry the kernel-density amplitude; the tool discards it. A
  quality output and a floor would let `tier=auto` refuse a
  noise-only pair. Follow-up. **RULED 2026-09-24, the
  maintainer: split it, and do the cheap half.**

  **Emit the quality** (decided). Discarding a number the
  fallback already computes is the defect; nothing else can be
  calibrated until the distribution of those values can be seen.
  **Built 2026-09-25**: `qout=` and `tierout=`, sect. 3 item 8.
  *Amended 2026-09-26 11:13 MDT: when this line was written
  (f3e6c9d) sect. 3 had seven items and "sect. 3 item 8" named none.
  The two outputs are defined in sect. 2 (`qout=`, `tierout=`); sect.
  3 item 8 is tier 1's quality, added 2026-09-26 08:09 MDT by the
  first review's 3.2. Found by the ADR backfill of 2026-09-26
  (`docs/adr/backfill-2026-09-26.md`).*

  What each tier reports, and why they are separate outputs.
  **Tier 1** writes the image averaged around the pick, sect. 3
  item 8 (**changed 2026-09-26**, the first review's 3.2: it wrote
  the image value at the pick, `dc[b]` of the ridge follower, which
  is one at any pick, noise included, so it was not a quality). It
  lies in $[-1, 1]$, near one on a ridge and near $1/9$ for noise.
  **Tier 2** writes the
  kernel-density amplitude, which is `pick_velocity`'s `maxamp`,
  the very number its own threshold test uses. It was already
  column 2 of the picker's `picks` array; upstream drops it in the
  smoothing, and the translation now interpolates it along the same
  path as the velocity and returns a third column. **The two are
  not the same quantity and must not be compared**, which is what
  `tierout=` is for.

  The scope correction below was right: this was a new output, not
  a pass-through. `pickdisp` had no quality for either tier.

  **Defer the floor** (decided). A threshold is policy and there
  is no basis for one yet. Choosing a number now would be
  inventing a constant tuned to nothing, which D2 and D4 both
  refused.

  **The floor, ruled 2026-09-26 11:10 MDT (ruling 14 of the 2026-09-26
  triage), against the recommendation.** Once tier 1's quality
  separated noise from signal (sect. 3 item 8), the triage
  recommended dropping a pair whose mean tier 1 quality is under 0.5,
  noise-only pairs having measured 0.03 to 0.43 and signal pairs 0.93
  and above. The maintainer: "I don't want to drop that
  automatically. It needs a user-set parameter rather than a hard
  0.5." Built the same day as `qfloor=`, off unless given: a threshold
  stays policy, now the user's, and the measured ranges travel in its
  documentation as guidance. It applies to tier 1 alone, since tier
  2's kernel-density amplitude is not comparable with $q$, and a pair
  it drops is not handed to the fallback.

  **Correction of 2026-09-24, on the scope.** This item was
  argued on the premise that tier 1 already emits a quality and
  only tier 2 discards one. That is wrong: `qout=` belongs to
  `pickpanel`, a different tool. **`pickdisp` has no quality
  output for either tier**; its outputs are `pairout=` and
  `zcout=` only. So the cheap half is not a pass-through, it is
  a new output on the tool, and it carries: a `qout=` in
  `tools/pickdisp/tool.toml` with codegen and generated docs; the
  image amplitude at each pick returned from `ridge_follow`,
  which already indexes the image for `amin=` so this part is
  small; the kernel-density amplitude brought out of the tier 2
  path in `seislib_pick.py`, whose depth is not yet established;
  a per-pair tier marker so the two kinds are separable even
  before any number is trusted; a verification anchor; and an
  update to sect. 3 rather than to this item alone. One PR, not
  a two-line change.

  **Why it matters downstream, and the coupling to record.**
  `tier=auto` calls the fallback exactly on the pairs tier 1
  could not follow, the marginal ones, and the output mixes
  rescued and noise-only pairs indistinguishably. `raytomo`
  reads zero as "no pick" correctly (D3) but applies no data
  weights at all (`tomography-v1.md` D5), so a noise-only
  fallback pick reaches the velocity map with the same weight as
  a clean tier 1 measurement. Quality discarded, no floor, no
  downstream weight: tomography D5 should be ruled knowing that
  half the picks currently carry no quality at all. **Ruled
  2026-09-25: tomography D5 stays pinned and is recorded there as
  blocked on this item**, so emitting the quality here is what
  unblocks weighting there.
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
  `minlam=` parameter, pairs with $r < \mathrm{minlam}\thinspace c_\mathrm{ref}(f) / f$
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
- **D8, two defaults flagged 2026-09-27 11:04 MDT for the
  maintainer.** First, `repick=`'s, built off (the head note).
  Second, `minlam=`'s: tier 1's far-field phase fails in the near
  field. On wa_dnr's synthetic its median pick error is $-36$,
  $-20$, $-10$ and $-7.5$ percent for pairs under 0.2, 0.2 to 0.3,
  0.3 to 0.383 and 0.383 to 0.5 wavelengths, and within a few
  percent beyond; on the ideal $J_0$ volume $-9$, $-7$, $-3$ and
  $-2$. The two volumes disagree below 0.383, since the near-field
  phase of the fold depends on the band and the dispersion, so a
  model of it would not carry to real data. A floor at the first
  zero of $J_0$, $r = z_1 \lambda / 2\pi = 0.383\thinspace\lambda$, is where
  tier 2 finds no zero crossing either. Under `repick=y` it takes
  wa_dnr's map at 0.5 Hz from $-6.8$ to $+2.0$ percent at 192
  windows and from $-8.2$ to $-1.5$ at 64, and removes 53 picks, none
  within 3 percent of $c(f)$; on the ideal volume it removes 48 and
  the map's RMS error goes from 2.3 to 1.1 percent. It would reverse
  D7's "off by default"; the pairs from 0.383 of a wavelength to one,
  which D7's small arrays need, stay. **Ruled 2026-09-27 12:16 MDT**,
  "repick+ is set only in the wa_dnr config", read as the re-pick and
  the floor together: both are set in the wa_dnr flow's configuration
  only, `repick=y` and `minlam=0.383`, and neither default changes;
  D7's "off by default" stands (ADR 0066).
- **D9, a `ref=` of one axis** (#271, 2026-12-03 23:19 MST; ruled by
  the maintainer 2026-12-03). The issue's script picks a panel whose
  ridge rises from 920 to 1010 m/s over 1 to 5.75 Hz with
  `pickpanel`, which writes twenty velocities on one axis of
  frequency. Before, `pickdisp` read them as ten points, 920 m/s at
  920 Hz, 930 m/s at 930 Hz and so on, at exit 0 and without a word;
  nineteen velocities, an odd count, were refused, and twenty falling
  were refused for a frequency that does not increase. `ftan` refused
  all three in one line. Now `pickdisp` refuses all three in `ftan`'s
  words: "ref= is a curve: n1 = 2 (frequency in Hz, phase velocity
  in m/s), n2 >= 2 points; ref=curve.rsf has one axis of 20 values".
  The curve becomes pairs by `math result=x1`, `cat axis=2` and
  `transp` (sect. 2). **Amended 2026-12-05 17:57 MST** (#269; ruled by the
  maintainer on 2026-12-05): `pickpanel refout=` writes the pairs
  itself, a bin outside the curve left out, where the three commands
  broke on a bin with no pick (sect. 2).
  **Flagged for a later version**: a one-axis
  `ref=` holds a curve on its frequency axis, so it could be read as
  that curve, the frequency of bin $i$ being $o_1 + i\thinspace d_1$, which is
  what someone passing `pickpanel`'s output means. That reading would
  have to come to `ftan` and `eikonal` at the same time, so that the
  three tools take the same files; it is issue #358.
  **Amended 2026-12-06 01:25 MST** (#358, milestone 1.1): that reading is
  made, in `pickdisp`, `ftan` and `eikonal` alike. The issue left
  three points to the change; each is taken so that nothing that ran
  before is refused or moves, and nothing is guessed.
  *Which files.* One axis, trailing axes of one sample not counted,
  whose `unit1` is `Hz` to the letter, as `dispersion` writes it
  for a gather whose time axis is in `s`, and `pickpanel` after it.
  One axis with another unit or none cannot be told from pairs
  written in a row, the reading #271 came from, and stays refused,
  the curve of a gather that carried no time unit among them, in one
  line that says what to add:
  "ref= is a curve: n1 = 2 (frequency in Hz, phase velocity in
  m/s), n2 >= 2 points, or one axis of a velocity per frequency bin,
  unit1=Hz; ref=curve.rsf has one axis of 20 values and no unit1, so
  give it unit1=Hz with put if o1 and d1 place its bins in Hz"
  (a unit that is not `Hz` is named in place of "no unit1", as
  "unit1=s" for the axis `math` and `spike` make by default). A file
  of $n_1 = 2$ on two axes is pairs as before, whatever its `unit1`;
  one axis of two values in Hz, which was refused as a single pair,
  is a curve of two bins.
  *The frequencies.* Bin $k$ is at $o_1 + k\thinspace d_1$, computed
  in double with the product rounded before the sum, then held in
  the file's type, float for a float file: the number `refout=`
  writes and `math result=x1` gives, so the curve and its pairs are
  the same numbers and the outputs the same bytes.
  *Bins with no pick.* `pickpanel` writes zero outside the curve. A
  bin of zero is left out, as `refout=` leaves it out, and stderr
  counts them: "ref=curve.rsf: 13 of its 28 frequency bins are zero,
  outside the curve, and left out". A curve with fewer than two bins
  left is refused in one line, and what remains meets the checks each
  tool makes of pairs, in the same words: a $d_1$ that is not
  positive is a frequency that does not increase, and a negative
  velocity is refused as it is in pairs.
  **Amended 2026-12-06 07:33 MST** (#358): in `pickdisp` a point of
  pairs or a bin of a curve whose frequency or velocity is not finite
  is left out as a bin of zero is, with a count of its own on stderr
  ("ref=ref.rsf: 1 of its 3 points are not finite and left out"),
  where a NaN passed the check of the velocities and could give picks
  on another branch at exit 0; `ftan` and `eikonal` refused such a
  reference then.
  **Amended 2026-12-06 13:04 MST** (#358; ruled by the maintainer on 2026-12-06
  at about 12:45 MST, "all the same, skip and count"): `ftan` and
  `eikonal` leave such a point or bin out as `pickdisp` does, with
  the same line on stderr, where they refused the reference in
  "ref= needs increasing frequencies and positive velocities". In the
  three tools what is left is held as before: fewer than two points,
  a frequency that does not rise or a velocity that is not positive
  is refused in that sentence, and every output is that of the same
  reference written without the point.
