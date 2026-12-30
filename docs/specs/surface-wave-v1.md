# Dispersion imaging, picking, and beam steering: spec, v1

Updated 2026-12-29 23:25 MST

**Changed 2026-12-13 23:41 MST (issue #471, decided on the maintainer's rules
2026-12-13): `pickpanel` takes double.** Its panel may be float or
double (sect. 3). A double panel is held and picked in double: the
guided maximum compares double values, the ridge reads them as they
are, and the curve, `qout=`, `refout=` and `hwout=` are written as
double, so two velocities whose values differ only past float32's
precision are told apart. `gapout=`, a flag, is float either way. A
float panel is held as float and gives the same bytes as before;
`docs/specs/panel-ridge-v1.md` D6 has the note for the ridge.

**Change of 2026-12-13 21:35 MST, issue #69, ruled by the maintainer on
2026-12-03: the slowness's direction is in the header.** `beamsteer`
said only in its description that $\vec p$ points along propagation
(D4), so a reader of the panel had to assume it. It now writes
`beamsteer_slowness=propagation` into the header of every panel
(sect. 4), one header key more and nothing else changed in it. The
correlator's companion, the handedness of T, is `xcorr_transverse=`,
which `xcorr` has written under `rotate=y` since 2026-11-17, and
`ftan`, `eikonal` and `pickdisp` now read it for a block of one T
index. D6 has the keys, the tools that carry them and the rule for a
file without the key; S3, `docs/specs/ftan-eikonal-v1.md` and
`docs/specs/two-station-v1.md` D5 have the tests.

**Change of 2026-12-06 01:36 MST, issue #70, ruled by the maintainer on
2026-12-03: `nfac=`, a floor in units of the panel's noise floor.**
`pickpanel` ended a curve only where the pick fell below `qmin=` times
the panel's global maximum, a floor that scales down with a weak
panel (D7). `qmin=` keeps its meaning, and `nfac=` beside it ends the
curve where the pick falls below `nfac=` times $1/\sqrt{m}$, the
noise floor of a coherence panel of $m$ live traces (sect. 3); the
larger of the two floors decides. Its default is 0, no floor, so a
call without it writes what it wrote. The floor belongs to a
coherence: `nfac=` is refused on a panel made with `norm=n` or with
`fnorm=y`, and on one whose header gives no $m$. So that `pickpanel`
can tell, `dispersion` now writes `dispersion_norm=` and
`dispersion_fnorm=` beside `dispersion_live=` (sect. 2), two header
keys more on every panel and nothing else changed in it. S2 has the
test.

**Change of 2026-12-05 23:54 MST, issue #372, ruled by the maintainer on
2026-12-05: an axis 2 with no unit is read as offsets, and said.**
Without `x=`, `dispersion` took the offsets from `o2` and `d2` and
looked at nothing else, so one master of a `noisecorr` volume, whose
axis 2 counts receivers (`label2="Receiver"`, `d2=1`, no unit), was
imaged at offsets of 0, 1, 2 with nothing said, every velocity too
small by the station spacing. Such an axis is still read as the
offsets, and the run and its output are what they were; one line on
stderr now names the axis as it is and says to give the offsets with
`x=` (sect. 2). An axis 2 that carries a unit says nothing, as before.
S1 has the test.

**Change of 2026-12-05 17:57 MST, issue #269, ruled by the maintainer on
2026-12-05: `refout=`, the curve as `ref=` reads it.** `pickpanel`
wrote its curve on the panel's frequency axis, one velocity per bin,
and `pickdisp`, `ftan` and `eikonal` read a reference as (frequency,
velocity) pairs, $n_1 = 2$, so the curve picked here reached `ref=`
only through a conversion of the user's own, which broke where a bin
had no pick. `refout=` now writes the same curve as those pairs (sect.
3): a bin outside the curve is left out, and each frequency is its
bin's on axis 1. Pairs carry one curve, so `refout=` takes one panel
and refuses an input of more. The main output is the same to the byte
with `refout=` and without, but for the history line that names it,
and a run without it writes what it wrote before; S2 has the test.

**Change of 2026-12-04 17:54 MST, issue #195: `dispersion` takes
double.** Its gather and `x=` may be float or double (sect. 2). A
double gather is held, its offsets and panel kept, and `fnorm=`
divided, in double, and the output is double; a float gather keeps
its float panel, as before, and writes the same bytes. `x=` is a
table of offsets: a double one is held as double, and its type
does not set the output's.

**Change of 2026-12-04 17:50 MST, issue #195: `beamsteer` takes
double.** Its input and `recs=` may be float or double (sect. 4).
A double input is held, and its panels summed, in double, and the
output is double; a float input sums float panels under `stack=y`,
as before, and writes the same bytes. `recs=` is a table of
coordinates, so its type does not set the output's.

**Change of 2026-09-26 11:20 MDT, the ruling on `side=`'s name:
`offsets=`, with `side=` kept as an alias.** The values are the
offset's sign, not a lag branch, so the parameter is named for
what it picks. `side=` binds as `offsets=` (the tool schema's
`alias`), so a flow that says `side=` keeps working, and a call
that says both is refused as one parameter given twice.

**Change of 2026-09-26 11:13 MDT, the ruling on `norm=n`: the
live count there too.** Under `norm=n` the sum was still divided
by $n_2$, dead traces included, so the panel of a gather with
empty offset bins read low by the dead fraction. It is now divided
by the same $m(\omega)$ as under `norm=y` (sect. 2), so the dead
traces no longer scale a mode down.

**Change of 2026-09-26 08:46 MDT, the first review's 3.10: time
starts at the source.** `dispersion` read `o1` nowhere, so a
two-sided lag gather
(`offgather` writes lags from $-\tau_{\max}$) was transformed whole,
its acausal lags taken for arrivals; the WA DNR flow guarded with
`window min1=0`, the tool with nothing. A gather whose axis 1 starts
before zero is now refused, the message naming `window min1=0`, and
the description says that `side=` picks offsets by sign, not a lag
branch. Renaming `side=` is the maintainer's.

**Change of 2026-09-26 08:30 MDT, the 2026-09-26 review's 4.3
(N13): the coherence is over the traces present.** `dispersion`
divided the whitened sum by $n_2$ with dead traces included, so a
gather with
empty offset bins could not reach one: 0.5 with 12 of 24 traces
dead, 0.167 with 20, and 0.115 on the WA DNR synthetic's 15 filled
bins of 131. Under `norm=y` it now divides by the traces whose
spectrum is nonzero at that frequency (sect. 2), writes the fewest
at any frequency as `dispersion_live=`, and the noise floor
`pickpanel`'s `qmin=` is checked against is $1/\sqrt{m}$ for that
count $m$, not $1/\sqrt{n_2}$. `norm=n` is unchanged.

**Change of 2026-09-24 22:17 MDT, D1 ruled: the default serves
the passive case.** `dispersion` no longer folds a two-sided
gather silently. Where the offsets carry both signs, `side=` is
required (`fold`, `causal`, or `acausal`); a one-sided gather is
unchanged and needs nothing. **Built 2026-09-25**: the parameter,
the refusal, the branch selection, a CI example, and T-anchors in
`tests/tools/test_reference.py`. `fold` is the v1 code path
unchanged, so a gather that worked before works identically.

**Status: spec, written 2026-09-16, before any code**, per the
spec-before-code rule: this is the verification plan for the three
core tools of the phase 7 handoff's item 4 that have a published
anchor today, and real data holds the veto. Sources: the core's
`docs/design/cwp-cteam-audit.md` ("Dispersion, ledger item 10", the
chapter map of Girard (2019), the beamsteering row), the handoff
sect. 6 item 4, and the papers named in sect. 8. HVSR, the fourth
piece of item 4, has its own landing question (sect. 7) and gets
its own spec once that is ruled.

Every reading of the published texts that admits more than one
mechanical form is pinned here and listed in sect. 9 for the
maintainer.

## 1. Three tools, and where they land

| tool | what it does | anchor |
|---|---|---|
| `dispersion` | a shot or virtual-shot gather to a frequency by phase-velocity panel, the phase-shift transform | Park, Miller and Xia (1998); Ólafsdóttir and others (2018), the MASWaves implementation the 2023 paper used; Girard and others (2023, 2024) |
| `pickpanel` | a dispersion curve from the panel: the guided maximum per frequency (renamed from `pickdisp` on 2026-09-16; that name is the two-station picker's, sect. 10) | the same, and the thesis's practice |
| `beamsteer` | the plane-wave dip spectrum of a window: semblance over a slowness grid | Cole (1995), as the thesis's QC 4 (sect. 3.4.2) describes it |

All three are CPU registry tools in the core (ADR 0015), one pass
over an input that fits in memory, no GPU twin planned: the
correlator holds the phase's GPU budget and these are its
consumers. The tree's `Mdispersion`, `Mdispersion_bp`,
`MdispersionCL`, and the pickers `Mpickdisp`, `Mpairwise_dispersion`,
`Mheatmap_dispersion`, `Mzcdisp` collapse into the first two; the
Q-score Viterbi and cosine-kernel heatmap pickers are unpublished
methods and are not reimplemented (sect. 9, D3). The Bessel/SPAC
route (`Mbessel_disp`, `Mbesselpick`) is a different method with a
closed-form anchor and is deferred to its own spec. The two-station
phase-velocity measurement of the ANT line (Kästle and others 2016,
Magrini and others 2022) is handoff item 5, not this one.

## 2. `dispersion`, the phase-shift transform

Input: a gather, float or double, `n1` = time ($\Delta t = d_1$), `n2` =
traces at offsets $x_j$. Time runs from the source: a gather whose
axis 1 starts before zero ($o_1 < 0$, a two-sided lag gather) is
refused, naming `window min1=0` (added 2026-09-26, the first
review's 3.10); `offsets=` (D1; `side=` is its alias) picks
offsets by sign, not a correlation's lag branch. Offsets come from axis 2 (`o2`, `d2`) or,
when `x=` names a float or double file of `n1` = `n2` values, from that file,
so an irregular virtual-shot gather from the correlator's
`offset_gather` line needs no resampling. Without `x=`, an axis 2 that
carries no unit is not known to hold offsets: a correlation volume's
`Receiver` and `Master` axes and the `Trace` axis of a SEG-Y read
count traces, with `d2=1` and no unit. It is read as the offsets all
the same, never refused, and one line on stderr names the file and the
axis as it is (`label2`, `o2`, `d2`) and says to give one offset per
trace with `x=`; exit status and output are those of a run without the
line. An axis 2 that carries a unit is taken for offsets in that unit
whatever its label, and `x=` given, nothing is said (added 2026-12-05,
issue #372, ruled by the maintainer the same day). Offsets are taken as
$|x_j|$: a wave that left the (virtual) source arrives at $|x|/c$
whichever side it is on, and the acausal side of a virtual-shot
gather, once the flow has windowed the lags it wants, is the same
moveout (sect. 9, D1). A gather with fewer than two traces, or two
traces at the same offset, is refused.

The transform (Park, Miller and Xia 1998):

$$U_j(\omega) = \sum_t u_j(t)\thinspace e^{-i\omega t}\thinspace\Delta t, \qquad
A(\omega, c) = \frac{1}{m(\omega)}\left|\sum_{j:\thinspace|U_j(\omega)| > 0}
\frac{U_j(\omega)}{|U_j(\omega)|}\thinspace e^{+i\omega |x_j| / c}\right|,$$

with $m(\omega)$ the count of traces whose spectrum is nonzero at
$\omega$ (changed 2026-09-26, the 2026-09-26 review's 4.3; it was
$n_2$, dead traces included), so a mode travelling at $c$ has its
per-trace phase ramps undone and sums to one over the traces
present, and everything else sums to less. The fewest $m(\omega)$
over the band is written to the output header as
`dispersion_live=`, and beside it `dispersion_norm=` and
`dispersion_fnorm=`, each `y` or `n` as `norm=` and `fnorm=` were
used (added 2026-12-06 01:36 MST, issue #70), so that a reader of the panel knows
whether it is a coherence. With the
forward transform's $e^{-i\omega t}$ sign, a delay of $|x|/c$
carries $e^{-i\omega |x|/c}$ and the compensating factor is
$e^{+i\omega|x|/c}$; pinned here so the sign is never rediscovered.
`norm=y` (default) divides each trace's spectrum by its magnitude,
Park's whitening, which makes the panel a coherence in $[0, 1]$;
`norm=n` keeps the amplitudes and the panel is then in the data's
units, and its sum is divided by the same $m(\omega)$ (changed
2026-09-26 by the maintainer's ruling; it was $n_2$). A bin where
$|U_j| = 0$ contributes nothing under either.
`fnorm=y` (default n) divides each frequency row by its maximum,
the display convention of MASWaves, for a panel to look at rather
than to pick from (the picker wants the unnormalised one).

Grid: `fmin=`, `fmax=` (default 0 and Nyquist; bins outside are
dropped, so `n1` of the output is the count of FFT bins in the
band), `vmin=`, `vmax=`, `nv=` (required, the phase-velocity axis,
uniform in velocity, `o2 = vmin`, `d2 = (vmax - vmin)/(nv - 1)`,
label `Velocity`, unit copied from the offset unit per second,
`km/s` when the offsets are in `km` and axis 1 in `s`). Output:
the gather's type, not `x=`'s (float or double; a double gather's
panel is kept and `fnorm=` divided in double, added 2026-12-04,
issue #195), `n1` = frequency bins in the band (`o1`, `d1` from the FFT,
label `Frequency`, unit `Hz`), `n2` = phase velocity. The FFT
length is `n1` of the input; `pad=` zero-pads to a longer length
for a finer frequency axis. The tool never gains, mutes, or
band-passes its input; the flow does that first.

## 3. `pickpanel`, the guided maximum

Input: the panel of sect. 2 (frequency by velocity). Per frequency
bin the pick is the velocity of the panel's maximum, restricted to
a corridor: starting at `f0=` (default the bin of the panel's
global maximum), the pick at each neighbouring bin, walked outward
in both directions, must lie within `corr=` (default 0.2, a
fraction of the previous pick) of the previous pick, and the first
bin in each direction at which the maximum within the corridor
falls below `qmin=` (default 0, a fraction of the panel's global
maximum) ends the curve on that side. Outside the curve the pick
is written as zero. `vmin=`/`vmax=` narrow the search band further
than the panel.

`nfac=` (default 0; added 2026-12-06 01:36 MST, issue #70, D7) is a second floor
beside `qmin=`, in units of the panel's own noise floor. A panel made
with `norm=y` and without `fnorm=` is a coherence in $[0, 1]$, and
the sum of $m$ whitened traces with unrelated phases has a magnitude
near $1/\sqrt{m}$ after the division by $m$, so that is where noise
lies whatever the panel's maximum is. With `nfac=` above zero the
curve also ends at the first bin whose corridor maximum is below
$\mathrm{nfac}/\sqrt{m}$, $m$ being `dispersion_live=` of the panel's
header, the fewest live traces at any frequency, which gives the
highest floor of the band. The cut is the larger of the two floors,

$$q_\mathrm{cut} = \max\left(\mathrm{qmin}\cdot\max P,\thinspace \frac{\mathrm{nfac}}{\sqrt{m}}\right),$$

and the seed must clear it, as it must clear `qmin=`. `nfac=0` sets no
floor and reads no key, so a call without it is unchanged. What each
normalization does:

- `norm=y`, `fnorm=n` (`dispersion_norm=y`, `dispersion_fnorm=n`): the
  floor is $1/\sqrt{m}$, and `nfac=` applies.
- `norm=n` (`dispersion_norm=n`): the panel is in the data's units.
  Its noise level is the root mean square amplitude of the traces
  over $\sqrt{m}$, which the panel does not carry, so $1/\sqrt{m}$
  has no meaning there and `nfac=` is refused in one line, which names
  `qmin=`.
- `fnorm=y` (`dispersion_fnorm=y`): every frequency row is divided by
  its own maximum, so the floor of each row is $1/\sqrt{m}$ over a
  maximum the panel no longer holds, and `nfac=` is refused in one
  line.
- No `dispersion_live=`, or one below 1: there is no $m$, and `nfac=`
  is refused in one line that names the key and `put`.
- `dispersion_live=` and no `dispersion_norm=` (a panel written before
  the key existed): the panel is read as `norm=y`, and one line on
  stderr says so. A `dispersion_fnorm=` that is absent is read as `n`.

`nfac=` belongs to `method=guided` and is refused under
`method=ridge`, which ends on `bfac=` and `bmin=`.

Output: float, `n1` = the panel's frequency axis,
one velocity per bin; `qout=` writes the panel value at the pick,
the curve's quality, same axis. `refout=` writes the same curve,
under either method, as the (frequency, velocity) pairs `ref=` of
`pickdisp`, `ftan` and `eikonal` reads: float, $n_1 = 2$, $n_2$ the
bins on the curve, a bin outside it left out, and the frequency of bin
$k$ that of the panel's axis 1, $o_1 + k\thinspace d_1$. Pairs carry
one curve, so with `refout=` the input is one panel, and one of more
panels is refused in one line (issue #269). The main output of one
panel is itself read as `ref=` by the three, a curve on its frequency
axis in Hz with the zeros left out, to the bytes the pairs give
(added 2026-12-06 01:25 MST, issue #358; docs/specs/two-station-v1.md
D9). This is the
guided-maximum picker of every MASW practice, MASWaves included,
made automatic by the corridor; it is not a Viterbi path and claims
no optimality (sect. 9, D3).

*Added 2026-12-29 23:25 MST, on the maintainer's instruction of 2026-12-29 ("fix the
five noticed issues").* A panel sample that is not finite (nan, inf
or -inf) is passed over. It is never a bin's maximum or the panel's:
each maximum, within `vmin=` to `vmax=` or within a corridor, is that
of the finite samples there. A corridor with no finite sample ends
the curve on that side, as a maximum below the floor does. A seed bin
with none gives the panel no curve, zero at every bin of the output
and of `qout=`, which is never a value that is not finite. Under
either method stderr counts such samples and names the first in file
order, in one line, as `docs/specs/panel-ridge-v1.md` sect. 3 item 7
has it:

    pickpanel: 1 panel sample is not finite and was left out (bin 2, velocity index 40, of panel 0)

## 4. `beamsteer`, the plane-wave dip spectrum

Input: the windowed volume of the QC chain, `n1` = time, `n2` =
receivers, `n3` = windows, float or double, plus `recs=` laid out
as the correlator takes it (`n1 = 2`, x then y in metres, `n2` =
receivers), float or double. A plane
wave with horizontal slowness $\vec p = (p_x, p_y)$, in the
direction it travels, reaches receiver $j$ at
$t_0 + \vec p\cdot(\vec x_j - \vec x_0)$, with $\vec x_0$ the
reference: `ref=` a receiver index, default the array's centroid
(the thesis's "reference trace situated in the middle of the
recording array"). The beam at $\vec p$ undoes that delay in the
frequency domain, exactly for fractional delays,

$$B(\omega, \vec p) = \frac{1}{n_2}\sum_j U_j(\omega)\thinspace
e^{+i\omega\thinspace\vec p\cdot(\vec x_j - \vec x_0)},$$

and the panel is the semblance over the window (Neidell and Taner
1971, the "stacking semblance" of Cole 1995),

$$S(\vec p) = \frac{\sum_\omega |B(\omega,\vec p)|^2}
{\frac{1}{n_2}\sum_j\sum_\omega |U_j(\omega)|^2},$$

the beam's energy over the mean trace energy, in $[0, 1]$, equal
to one for a noise-free plane wave at its own slowness. The sums
run over the bins in `fmin=`, `fmax=` (default all). Grid: `pmax=`
(s per m, required) and `np=` (odd, default 51) give a square
Cartesian slowness grid $p_x, p_y \in [-p_{\max}, p_{\max}]$;
output `n1` = $p_x$, `n2` = $p_y$ (label `Slowness`, unit `s/m`),
`n3` = windows, or `stack=y` sums the semblance over the windows
into one panel (the thesis's cumulative PWDS of an hour). The
output takes the input's type, not `recs=`'s: a double input's
panels are summed in double, a float input's in float (added
2026-12-04, issue #195). The
polar picture, apparent velocity $1/|\vec p|$ and backazimuth
(the direction the wave comes from, $\vec p$ reversed), is the
plot's, not this tool's; the pinned convention is that $\vec p$
points along propagation (sect. 9, D4), and the header says so as
`beamsteer_slowness=propagation` (added 2026-12-13 21:35 MST, issue
#69, D6). The window's own circular transform is used; the flow
tapers first when wrap matters, as the QC chain's tools already say.

## 5. Verification, the plan this spec is

Tolerances per PLAN sect. 5.5: `rtol=1e-6` against numpy
constructions written from sect. 2 to 4 (float32 data, float64
accumulation), exact where values are moved. Anchors, each in
`tests/tools/test_reference.py` with smoke lines and executable
examples, in ci with the first commit:

- **S1, `dispersion` on a single mode**: a synthetic gather of 24
  traces at 10 m spacing carrying one Rayleigh-like mode with a
  known linear dispersion $c(f)$ built in the frequency domain
  (phase $e^{-i\omega x/c(f)}$ on a band-limited spectrum), plus
  no noise. The panel equals the numpy construction at
  `rtol=1e-6`; its argmax per frequency recovers $c(f)$ within one
  velocity bin across the band; a second, non-dispersive gather at
  a grid velocity peaks at exactly that velocity with value one to
  `rtol=1e-6` under `norm=y` (a grid bin beside the true velocity
  peaks below one, so the dispersive gather cannot assert it);
  `x=` with the same offsets equals
  the axis-2 route exactly; `norm=n` scales with the data;
  negative offsets give the same panel as their magnitudes. Added
  2026-09-26 (the 2026-09-26 review's 4.3): a time-domain Ricker
  plane wave at 300 m/s on 24 traces with 12 or 20 of them dead
  peaks at one at 300 m/s, and `dispersion_live=` reads 12 or 4.
  Added 2026-12-05 (issue #372), `test_dispersion_axis2`: one master
  of a `noisecorr` volume of three stations 300 m apart, cut by
  `window`, runs at exit 0 with the one line naming
  `label2="Receiver"` and `x=`, and its panel is the numpy
  construction at offsets 0, 1 and 2; with `x=` the same master says
  nothing and its velocity axis is in m/s; an axis 2 with a unit says
  nothing, and one with neither label nor unit is named as it is.
- **S2, `pickpanel`**: on S1's panel the curve equals $c(f)$ within
  one bin; with a second, weaker mode added the corridor keeps the
  first; `qmin=` ends the curve where the panel dies; the zero
  outside the curve and `qout=` are checked. `nfac=` (issue #70,
  `test_pickpanel_nfac`, added 2026-12-06 01:36 MST): on D7's own example, a panel of
  131 live traces whose global maximum is 0.25 and whose ridge passes
  through two bins at 0.08, `qmin=0.3` alone keeps those bins (its
  cut is 0.075, the noise floor 0.0874) and `nfac=1`, alone or beside
  it, ends the curve before them; `nfac=0.9` keeps them; the larger
  floor decides in both directions; a seed under the floor gives no
  curve; `nfac=0` and a panel with no keys give the picks they gave; a
  panel with the count and no `dispersion_norm=` is picked with the
  one line; each refusal of sect. 3 is one line and leaves no file;
  and `dispersion` writes the two keys under each normalization, its
  default panel picked with `nfac=2` and its `norm=n` and `fnorm=y`
  panels refused. `refout=` (issue #269,
  `test_pickpanel_refout`): under both methods the pairs are the main
  output read back by numpy, its zeros dropped and each frequency
  $o_1 + k\thinspace d_1$, to the bit; the main output and `qout=` are
  the same with it and without, but for the history line; a curve
  with no bin on it writes $n_2 = 0$; two panels are refused with it
  and picked without it; and the pairs, as `ref=` of `pickdisp` and
  `ftan`, give the bytes the same pairs written by numpy give, and
  so does the main output given as `ref=` (issue #358).
- **S3, `beamsteer` on a plane wave**: 16 receivers on a 4 by 4
  grid at 50 m, a band-limited plane wave at known $\vec p$
  synthesised by the same frequency-domain delay, zero-padded so
  the circular shift is exact. The panel equals the numpy
  construction at `rtol=1e-6`; the maximum sits at the grid point
  nearest $\vec p$ with semblance one to `rtol=1e-6`; a second
  window with the wave reversed peaks at $-\vec p$; `stack=y`
  equals the sum; `ref=` changes nothing in the panel (a common
  delay drops out of the semblance); the header carries
  `beamsteer_slowness=propagation` (added 2026-12-13 21:35 MST, issue #69).
- **S4, the figures**: the thesis's Figure 3.7 beamsteering panels
  and a dispersion panel of Girard and others (2023) reproduced on
  the maintainer's open data, black-box in scratch, committed
  nowhere. Waits on the dataset, with Q6 and A8.

## 6. Out of scope, on purpose

- The Bessel/SPAC route and the two-station measurement: their
  own specs (ANT is item 5).
- Higher-mode separation and the Q-score, Viterbi, and heatmap
  pickers: unpublished or someone else's; D3.
- I-FDG: deferred by the ruling of 2026-09-14.
- Polar plots, apparent-velocity axes, decibel scaling: the plot
  extra's.

## 7. HVSR: the landing question, flagged before its spec

The port is `hvsr_DRHO`, the maintainer's own repository and the
audit's one `derived from` (O'Connell 2026, CC-BY-4.0, ADR 0017):
DPSS multitaper spectra, the geometric mean of per-taper H/V,
STA/LTA window rejection, log-mean stacking, Konno-Ohmachi
smoothing, four `combine=` modes, four output components. The
audit's finding 4 requires one core with two backends. The
correlator's ruling of 2026-09-14 put a two-backend tool wholly in
`gabbro-passive`, cpu backend included, because two repositories
would recreate the copy-paste twins with a version skew added;
the handoff's sect. 2 still lists "HVSR CPU" as a core tool.
**Flagged (D5): HVSR lands wholly in `gabbro-passive` on the
correlator's precedent, with `gabbro-passive`'s
`third_party/hvsr/MANIFEST.toml` (the sibling repository, not this
one) and the attribution in the source header there.** Its spec is
written against that landing once ruled; its anchors are already
fixed by `passive-suite.md` sect. 4 (cpu/gpu agreement, an O'Connell
and Girard figure).

## 8. Provenance

`dispersion` and `pickpanel`:

    Provenance: original work.
    Algorithm:  Park, Miller and Xia (1998), SEG Technical Program
                Expanded Abstracts, 1377-1380,
                doi:10.1190/1.1820161;
                after Olafsdottir, Erlingsson and Bessason (2018),
                Canadian Geotechnical Journal 55:217-233,
                doi:10.1139/cgj-2016-0302;
                as used in Girard, Shragge and Olofsson (2023),
                Geophysics 88(1):B21-B32, doi:10.1190/geo2021-0732.1
                and Girard and others (2024), Geophysical Journal
                International 239(1):17-36, doi:10.1093/gji/ggae249.

`beamsteer`:

    Provenance: original work.
    Algorithm:  Cole (1995), PhD thesis, Stanford University
                (SEP-86); Cole, Claerbout, Nichols and Zhang,
                "The ambient seismic field in three dimensions",
                Stanford Exploration Project report;
                semblance after Neidell and Taner (1971),
                Geophysics 36:482-497;
                as used in Girard (2019), UWA PhD thesis, sect.
                3.4.2, doi:10.26182/5d1ad35f77f01.

Authorship offers: none new. Park, Miller, Xia, Ólafsdóttir,
Neidell, Taner, and Cole are cited at arm's length; the
maintainers are the authors of the usage papers.

## 9. Decisions taken here, and what is flagged

- **D1, offsets by magnitude** in `dispersion`. **RULED
  2026-09-24, the maintainer: the default serves the passive
  case.** v1 multiplied by $\exp(+i\omega |x| / c)$ unconditionally,
  so both branches of a virtual-shot gather imaged the same
  moveout and a flow that wanted one branch windowed it first.

  That is right for a split-spread active-source gather and
  quietly wrong for a directional noise field, where the two
  branches differ in amplitude and sometimes in apparent moveout
  because the source distribution is asymmetric, not the
  structure. Folding then averages two branches that disagree and
  says nothing about having done so. ADR 0015 puts passive and
  continuous data at the centre of what gabbro is, so the default
  must not be the one aimed at the other user.

  **The tool therefore refuses to guess.** If the offsets are
  one-sided there is no question and nothing changes. If they
  carry both signs, `side=` is required: `fold` (the v1
  magnitude behaviour), `causal` (positive offsets), `acausal`
  (negative offsets). Offsets come from `o2`/`d2` or from `x=`,
  so which case holds is known before any transform runs.

  Two precedents make this the house pattern rather than a new
  one. D2 below already requires `nv=` rather than defaulting it,
  on the same reasoning that no single default is right for both
  kinds of survey. And `side=causal`/`side=acausal` is already
  the project's vocabulary, from `xcorr-v1.md` sect. 8's
  ellipticity consumer, so nothing new is being named.

  The cost, recorded honestly: a split-spread gather that needed
  no parameter now needs `side=fold`. That is one parameter
  landing on the rarer case, and the refusal message names the
  fix.

  **Built 2026-09-25.** `side=` is in the registry, the refusal
  names the fix, and `tests/tools/test_reference.py` carries
  `test_dispersion_side`: the refusal, a one-sided gather still
  taken unasked, an unknown value refused, and the three values on
  a synthetic whose branches move out at 400 and 600 m/s. Each
  side recovers its own velocity to within a bin with a panel
  maximum above 0.95; the fold returns 605 m/s, a velocity neither
  branch has, on a worse panel than either. That synthetic is the
  ruling's argument made checkable.
- **D2, the phase-velocity axis is uniform in velocity**, not in
  slowness; `nv=` is required rather than defaulted, since no
  default is right for both a 10 m geophone line and a 3 km
  node grid. **RULED 2026-09-24, the maintainer: stays pinned,
  with the caveat written down so it can be reassessed later.**

  The caveat, recorded because the sampling argument genuinely
  cuts the other way. The transform's phase is linear in
  slowness and an array resolves slowness uniformly, so equal
  information per column means equal steps in $p$, which a
  velocity-uniform axis does not give. On the WA DNR axis, 316
  samples from 200 to 3980 m/s, the step is 6 percent of the
  velocity at the slow end and 0.3 percent at the fast end:
  twenty times coarser where surface waves live than where
  nothing is.

  It stays pinned because uniform velocity is the cited anchor
  (Park, Miller and Xia; the MASWaves implementation), because
  picking, plotting and every downstream consumer expect a
  velocity axis, and above all because the imbalance is not a
  property of the tool but of choosing `vmax=` far above the
  modes of interest. `vmin=200 vmax=1000 nv=316` gives 2.5 m/s
  steps, 1.25 percent at the slow end, and the complaint
  evaporates. The cost of the pin is wasted columns, never a
  wrong answer.

  **Written where a user will see it, 2026-09-24**: the
  guidance is in `tools/dispersion/tool.toml`'s description and
  therefore in the generated `docs/tools/dispersion.md`, not
  only here. The fold caveat of D1 is there too, describing the
  behaviour as it stands today.

  **Cross-reference to D4:** `beamsteer` samples uniformly in
  slowness while this tool samples uniformly in velocity. That
  is deliberate and the reasoning is at D4; the two are not to
  be harmonised.

  **Reassess if** a flow needs a wide velocity range at genuine
  resolution across all of it, or if the slow end is ever shown
  to be undersampled on real data rather than on this argument.
  A slowness-uniform option is the remedy then, and it can be
  added without disturbing the default.
- **D3, the picker is the guided maximum**, not a path search. The
  tree's Q-score/Viterbi and heatmap pickers are unpublished
  methods (the audit: "the six pickers need their own audit or
  their own literature anchors") and are not reimplemented; if
  the maintainer publishes one, it becomes a second picker.
  **RULED 2026-09-24, the maintainer: stays pinned, with both
  notes below.**

  **Note 1, why there is only one picker.** This is a provenance
  constraint, not a finding that the guided maximum is the best
  available method. No pickers were compared. A path search
  would do better precisely where a maximum is weakest, at mode
  jumps, at crossing modes, and at low-SNR frequencies where the
  maximum wanders; the panel comparison of 2026-09-24 against
  the reference, which degrades badly above 7 Hz, is exactly the
  sort of input on which that difference would show. The guided
  maximum is here because it is the one method with an anchor,
  and a reader of this spec should not infer a quality judgment
  that was never made. Said in `tools/pickpanel/tool.toml` too,
  so it reaches a user choosing a picker.

  **Note 2, the route that does not wait on a paper.** As
  written this item implies the only way to a second picker is
  the maintainer publishing his. It is not. A path-search picker
  built from published methods, owing nothing to the tree, is a
  legitimate route under sect. 9 rule 1 like every other tool
  here; what it needs is an anchor identified and pinned the way
  the anchors in sect. 8 were, which has not been done. Either
  route is open.

  **Note 3, 2026-11-15.** Audit rule 4, ruled the day after this
  item, admits the maintainer's own programs, and on 2026-11-15 he
  asked for the pickers of the Kilauea work. ADR 0073
  brings in his heatmap picker as `pickheatmap` and his
  continuity-tracked ridge as `pickpanel method=ridge`; on its
  acceptance this item points there, and Note 1 stands.
- **D4, the slowness convention**: $\vec p$ points along
  propagation, the grid is Cartesian, and backazimuth is the
  plot's conversion. Cole's disc plots put apparent slowness on
  the radius and azimuth around; that is the same data drawn in
  polar form. **RULED 2026-09-24, the maintainer: stays pinned,
  with the cross-reference below.**

  The 180 degree hazard, which is the silent bug in array
  processing because a flipped plot looks entirely reasonable,
  is already closed in `tools/beamsteer/tool.toml` by the
  defining equation rather than by an adjective: a wave reaching
  receiver $j$ at $t_0 + \vec p \cdot (\vec x_j - \vec x_0)$ peaks
  at $\vec p$, and its backazimuth is $\vec p$ reversed.

  **Cross-reference to D2, so that nobody tidies this.**
  `beamsteer` samples uniformly in *slowness* and `dispersion`
  uniformly in *velocity*. Opposite choices in neighbouring
  tools in one spec, and both are right: `beamsteer` resolves a
  two-dimensional slowness vector, where a Cartesian slowness
  grid is the natural sampling and a polar one is degenerate at
  the origin, while `dispersion` produces a one-dimensional axis
  that is picked and plotted in velocity. Harmonising them would
  make one of the two worse.
- **D6, record the convention in the output header. Suggested
  2026-09-24; ruled 2026-12-03: adopted, for 0.2.0.** Conventions
  that live only in a description are conventions a downstream
  consumer can misread in silence, and this project has already
  paid for one: the WA DNR comparison found the reference naming
  the receiver first and taking T clockwise from R where gabbro
  takes it counterclockwise, which showed up as an
  azimuth-dependent correlation and cost real time to localise.
  The proposal is that a tool whose output depends on a
  directional convention writes that convention into the header
  as a key, the way `xcorr` writes `xcorr_norm=`, so a consumer
  reads it rather than assumes it. `beamsteer`'s slowness
  direction is the case at hand; the rotation convention of the
  correlator and anything else with a handedness are the obvious
  companions, which is why this is its own item rather than part
  of D4. What it needs before it is decided: the key names, which
  tools carry them, and what a consumer does when the key is
  absent from an older file.

  **Something waits on this, so it is not only tidiness.**
  `two-station-v1.md` D5, the horizontal-polarization branches,
  cannot be implemented safely until it is settled: Love from TT
  requires the handedness of T, which is the very convention the
  WA DNR comparison found differing between gabbro and the
  reference, and for ZZ that difference does not show.

  **Ruled 2026-12-03 14:56 MST, the maintainer (issue #69): adopted, for
  0.2.0.** A tool whose output depends on a directional convention
  writes it into the header as a key. The key names, the tools that
  carry them and what a consumer does with an older file that lacks
  the key are fixed in the pull request that adds them. A new key is
  a minor by `docs/versioning.md` sect. 3, so nothing changes in
  0.1.0 and nothing written against 0.1.0 breaks. (Renumbered
  2026-12-06 23:19 MST: the ruling named the releases 1.0.0 and 1.1;
  by the ruling of 2026-12-06 they are 0.1.0 and 0.2.0,
  `docs/versioning.md` sect. 8.)

  **Changed 2026-12-13 21:35 MST (issue #69, ruled by the maintainer
  2026-12-03): the keys, as built.** The three things the ruling left
  to the change, and the readers:

  - *The keys.* `beamsteer_slowness=propagation`: the slowness grid's
    $\vec p$ points the way the wave travels, so its backazimuth is
    $\vec p$ reversed (D4). `xcorr_transverse=clockwise`: R points
    from master to receiver and T is R turned $90°$ clockwise seen from
    above, $\hat T = \hat R \times \hat Z$ with $\hat Z$ up
    (gabbro-passive `docs/specs/xcorr-v1.md` sect. 3). Each is
    `<tool>_<quantity>=<convention>`, as `xcorr_norm=whiten` is, a
    quoted string that names the convention rather than a flag.
  - *The tools that carry them.* `beamsteer` writes its key on every
    panel. `xcorr` has written its key under `rotate=y` since
    2026-11-17, when T was turned clockwise, so the correlator needed
    no change. `arraybeam`, gabbro-passive's beam from the
    cross-spectral matrix, takes the same convention by ADR 0068 and
    writes `arraybeam_slowness=propagation` on its panel and its
    peaks, and `arraybeam_baz=clockwise` on its peaks, the
    backazimuth counted clockwise from north. (Changed 2026-12-19 08:25 MST:
    the keys came with gabbro-passive #23 of 2026-12-18; this said
    `arraybeam` did not yet write a key.)
  - *The readers.* No tool reads a `beamsteer` panel; the polar
    picture is the plot's. Of the correlation volume's readers, the
    ones whose output turns with T are those that read a phase on a
    block of one T index (RT, TR, ZT, TZ, TP, PT), which changes sign
    with T: `ftan` and `eikonal` on any of the six
    (`docs/specs/ftan-eikonal-v1.md`), and `pickdisp` on TP and PT, the
    other four being refused there (`docs/specs/two-station-v1.md`
    D5). TT carries T twice and does not change with it; ZZ, RR, ZR
    and RZ carry no T; `zerocross` matches every crossing to every
    zero, so no sign enters it; `backproject` and `pairasym` read
    envelopes, which no sign moves.
  - *A file without the key.* It was written before the key, or by a
    program that does not know it, and is read as today's convention,
    with one line on stderr that names the file and says what it was
    taken for. For a volume that is T clockwise, and the line of
    `ftan`, `eikonal` and `pickdisp` adds that a volume `xcorr` rotated
    before 2026-11-17 has T counterclockwise, which
    `xcorr_transverse=counterclockwise` put in its header then says.
    For a panel it is $\vec p$ along propagation, the only convention
    `beamsteer` has had, the rule a reader of panels is to follow. A
    volume that says counterclockwise has its block negated as it is
    read, the exact conversion, in one line; a value that names
    neither is read as clockwise, the value named in one line. Nothing
    is refused, and a file whose key names today's convention reads as
    it did, with nothing said.

- **D7, `qmin=` is a fraction of the panel maximum, not a
  coherence. Raised 2026-09-25; ruled 2026-12-03: `qmin=` stays, and
  a second parameter is added beside it in 1.1.** `pickpanel` ends a
  curve where the corridor maximum falls below `qmin=` times the
  panel's *global* maximum. That is self-scaling, which sounds
  safe and is not: on a uniformly weak panel the floor scales down
  with the weakness it is supposed to catch. Under `norm=y` the
  panel is already a coherence in $[0, 1]$ and the noise floor of
  an $n_2$-trace normalised sum is $1/\sqrt{n_2}$, so the numbers
  are known. On the WA DNR ZZ panel ($n_2 = 131$, floor 0.087,
  global max 0.886) `qmin=0.3` gives an effective floor of 0.266
  and behaves well; on a panel whose global max were 0.25 the same
  `qmin=` would give 0.075, **below the noise floor**, and the
  picker would follow noise while appearing to be guarded.

  The proposal is an absolute floor expressed in units of the
  panel's own noise floor, $1/\sqrt{n_2}$, which the tool can
  compute without being told. What it needs before it is decided:
  whether to replace `qmin=` or add a second parameter beside it,
  what multiple of the noise floor is a sensible default, and what
  a panel with `norm=n` does, where the values are not a coherence
  and no floor of this kind exists. Companion to D3 note 1: a
  guided maximum wanders on a weak panel, and this is the
  parameter that is supposed to stop it. **Note of 2026-09-26**:
  the panel now divides by the traces live at each frequency (sect.
  2), so the floor is $1/\sqrt{m}$ for the live count $m$, which
  `dispersion_live=` gives; the WA DNR numbers above were read on
  the old scale and want measuring again. The decision itself is
  unchanged and not yet made.

  **Ruled 2026-12-03 14:56 MST, the maintainer (issue #70): `qmin=` keeps
  its meaning, and a second parameter beside it gives the floor in
  units of the panel's own noise floor, in 1.1.** Replacing `qmin=`
  after 1.0.0 would change what a parameter means, a major by
  `docs/versioning.md` sect. 3; a new parameter whose default keeps
  today's behaviour is a minor. Its name, its default multiple of
  the noise floor and what a panel with `norm=n` does are fixed in
  the pull request that adds it.

  **Added 2026-12-06 01:36 MST (issue #70): the parameter is `nfac=`.** The three
  things the ruling left to the change, as it makes them. The name is
  `nfac=`, a multiple as `bfac=` and `cfac=` of `method=ridge` are
  multiples, of the noise floor. The default is 0, no floor, so
  nothing written against 1.0.0 changes; no multiple is recommended
  here, since the WA DNR numbers above want measuring again first. A
  panel with `norm=n` has no floor of this kind, and neither has one
  with `fnorm=y`, so `nfac=` is refused on both, and to let `pickpanel`
  tell them `dispersion` writes `dispersion_norm=` and
  `dispersion_fnorm=` into the panel's header. Sect. 3 has the rule
  for each case, the panel written before those keys included.

- **D5, HVSR lands in `gabbro-passive`** (sect. 7), on the
  correlator's precedent. Needs a ruling before its spec.
  *Amended 2026-09-26 11:13 MDT: ruled 2026-09-16, as
  `docs/phase-7-plan-review.md` sect. 2 item 1 records ("Ruled
  2026-09-16 (hvsr spec D1, surface-wave D5)"), and generalised on
  2026-09-17 into `PLAN.md` sect. 5.4; ADR 0038 records it. HVSR
  landed in `gabbro-passive`, its cpu path included. Found by the ADR
  backfill of 2026-09-26 (`docs/adr/backfill-2026-09-26.md`).*
- **Semblance, not beam power**, is the panel (sect. 4), because
  the thesis says "data coherency" and Cole says "stacking
  semblance"; `power=y` could expose $\sum_\omega|B|^2$ unnormalised
  if a use appears.
