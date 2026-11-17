# Frequency-time analysis and eikonal tomography: spec, v1

Updated 2026-11-15 21:47 MST

**Status: proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the pickers of the 2023 Kilauea work.
This revision specifies the measurement both tools share (sect. 3)
and the pair tool `ftan` (sect. 4); the `eikonal` tool follows in
its own change and adds sect. 5. The spec lands in the same draft
pull request as the tool it specifies, as `source-location-v1.md`
did, so the approval ADR 0068 asks for before code is given in the
maintainer's review of that request; sect. 9 lists what the review
rules on.

**The maintainer's rulings of 2026-11-15 on sect. 9**, applied the
same day: D3, every pair measured in both of its stations' gathers
and the two picks combined (sect. 4 items 4 and 5); D6, both noise
windows of the ratio, as `noise=both|after` (sect. 3 item 5); D7,
`ref=` required (sect. 2), so that the reference and not a fixed
velocity sets the cycle, the stack and the near-field gate.

## 1. Two tools, and where they land

This section states what is ported and why it lands where it does.
The maintainer's Kilauea work replaced zero-crossing picking with
two measurements made in time on the correlations themselves
(`Kilauea_ambient/NEW_CODES/`, read on 2026-11-15 at `f868090`):
`Mftan_disp.c`, the group and phase velocity of every pair by
frequency-time analysis (FTAN); `Meikonal_ant.c`, phase and group
maps from the gradients of each virtual source's arrival times; and
`ftan_core.h`, the measurement of one trace they share. `METHODS.md`
in the same directory specifies both "so that an independent
implementation (gabbro) can be written from the text alone", with
the tests an implementation must pass (its sect. 11). Its sect. 1
gives the reason for the change: beyond about a wavelength every
zero crossing fits every Bessel branch, so the branch comes from the
prior and not from the data, and the kernel assumes a diffuse field
where the Kilauea field is directional in every band. A time-domain
pick needs no branch for the group time, takes its phase cycle from
a reference or from continuity, and lets each pair be measured on
the side of the correlation that holds the energy; with no Bessel
kernel the same measurement serves every block of a nine-component
volume, a per-block phase offset aside.

- `ftan`: per pair and centre frequency, the group and phase
  velocity from the receiver-side stacks about each of its two
  stations, one in each station's gather, combined; with the
  signal-to-noise ratio, the cycle margin, the stack count,
  and the asymmetry and energy of the pair's two sides; the
  velocities in the layout `raytomo` reads.
- `eikonal` (next change): per virtual source the arrival-time
  surface, its gradient by local plane fits, and per cell the
  isotropic and 2-psi slowness from all sources.

Both land in the core registry as C tools. ADR 0014 and 0015 put
single-purpose CPU programs there, and these are: FFT-bound,
OpenMP-parallel like the streaming tools, with no device backend
(sect. 6). They are C because the source is C: the port keeps its
arithmetic, so the run on the Kilauea cube can be held against the
program's own numbers (sect. 7, F6). The python seam (ADR 0046)
would add nothing here.

## 2. Interface

This section states what the tool reads and writes.

**The correlation volume**: what `xcorr domain=time` writes, lag on
axis 1 ($o_1 < 0$, $d_1 > 0$), receivers on axis 2, masters on
axis 3, blocks on axis 4, every station a master ($n_3 = n_2$),
`block=` by the name in `xcorr_blocks=` (default `ZZ`) or by index:
`pickdisp`'s reading, unchanged. `recs=`: float, $n_1 = 2$ ($x$,
$y$ in metres), $n_2$ = stations. `ref=`, which must be given
(sect. 9 D7): `pickdisp`'s curve, float, $n_1 = 2$ (frequency in Hz, phase velocity in m/s),
$n_2 \ge 2$ points in increasing frequency, positive velocities.

**Parameters**: `fmin=`, `fmax=` (Hz) and `vmin=`, `vmax=` (m/s)
must be given, as in `pickdisp`; the rest default to the values of
`METHODS.md` sect. 10: `nf=30`, `bw=0.2`, `side=auto`, `amin=0.3`,
`smin=3`, `nwl=1`, `phi0=0.125`, `pad=` $4 n_1$ rounded
up to a power of two, `t0mute=2`, `mutev=0` (the fixed mute),
`muter0=300`, `mutesmax=0.5`, `stackr=800`, `stackwl=1`, `dmin=0`,
`dmax=` no limit; and `noise=both` (sect. 9 D6). Sect. 9 D8 maps
them to the program's names.

**Outputs**: float, frequency on axis 1 ($n_1$ = `nf`, $o_1$ =
`fmin`, $d_1 = (f_{max} - f_{min})/(n_f - 1)$, `Frequency`, `Hz`),
one column per pair on axis 2 in $(m, r)$ order with $r > m$, as
`pickdisp` writes them: the group velocity (the primary output),
`phaseout=`, `snrout=`, `margout=`, `nstkout=`, all zero where no
measurement was made, and `asymout=`, `energyout=`, written for
every pair and band. `pairout=`: $n_1 = 6$ (master, receiver,
master $x$, $y$, receiver $x$, $y$), `raytomo`'s `pairs=`.

## 3. The measurement of one trace, pinned

This section pins the arithmetic of `ftan_core.h` that both tools
use. Notation: master (virtual source) $m$, receiver $i$, distance
$r_i$ from $m$, lag interval $\Delta t$, zero lag at sample
$i_0 = \mathrm{round}(-o_1/\Delta t)$, $n_+ = n_1 - i_0$ lags from
zero, band centre $f_k$, transform length $N$.

1. **Sides and the zero-lag mute.** $x_+[t] = x[i_0 + t]\,w[t]$ and
   $x_-[t] = x[i_0 - t]\,w[t]$ (zero where $i_0 - t < 0$) for
   $t = 0 \ldots n_+ - 1$. With `mutev=` zero, $w$ is 0 for
   $t <$ `t0mute`, $\tfrac12\{1 - \cos[\pi(t - t_0 + \tfrac12)/t_0]\}$
   for $t_0 \le t < 2t_0$, and 1 beyond. With `mutev=` positive,
   $w = 1 - \exp(-t^2/2\sigma^2)$, $\sigma = \min(\sigma_{max},
   (r_i - r_0)/v_{mute})/\Delta t$ samples, and the fixed mute where
   $\sigma \le 0$.
2. **The analytic band.** $X = \mathcal{F}[x_\pm]$ over $N$ samples
   (forward transform with the negative exponent);
   $g(f) = \exp[-\tfrac12 (f - f_k)^2/(b f_k)^2]$, doubled for
   $0 < f < f_{Nyq}$, kept at $f = 0$ and $f_{Nyq}$, zero above;
   $a_\pm = \mathcal{F}^{-1}[X g]$ (with $1/N$), its first $n_+$
   samples. A cosine arrival
   $A\cos[2\pi f_k(\tau - t_p) + 2\pi\phi_0]$ then has phase
   $\Phi(\tau) = 2\pi f_k(\tau - t_p) + 2\pi\phi_0$.
3. **Window energies and the side.** The window is samples
   $[\lfloor r_i/v_{max}/\Delta t \rfloor, \min(\lfloor r_i/v_{min}
   /\Delta t \rfloor, n_+ - 1)]$; $E_\pm = \sum |a_\pm|^2$ over it
   (zero for an empty window); the asymmetry
   $\alpha = (E_+ - E_-)/(E_+ + E_- + 10^{-300})$. The side is
   $+$ (`pos`), $-$ (`neg`), the fold $a_s = \tfrac12(a_+ + a_-)$
   (`sym`), or under `auto` the fold when $|\alpha| <$ `amin` and
   otherwise the side of the sign of $\alpha$. `xcorr` puts energy
   that reaches the master later at positive lag (its sect. 3), so
   a source nearer the receiver makes $\alpha$ positive.
4. **Weights and the receiver-side stack** (`METHODS.md` sect.
   5.1). Each band signal has the weight
   $1/\sqrt{\sum_t |a|^2 + 10^{-300}}$ over its $n_+$ samples. The
   stack about receiver $i$ sums $i$ and every receiver $j$ within
   $R$ of $i$ whose distance to $m$ is at least $r_{nb}$, on $i$'s
   side, each advanced by $\delta_j = (r_j - r_i)/c_{stk}$: a
   whole-sample shift $n_j = \lfloor \delta_j/\Delta t + \tfrac12
   \rfloor$ (lags shifted past either end are dropped) and the
   rotation $\exp[i 2\pi f_k(\delta_j - n_j \Delta t)]$; the count
   of traces summed is the stack count. With $R = 0$ the stack is
   $i$ alone.
5. **The pick.** On a band signal $a$ of $n$ samples, with the
   window clamped to $[1, n - 2]$: $t_b$ the first sample of
   largest $|a|$ in the window; the ratio $|a(t_b)|$ over the rms
   of $\mathrm{Re}\,a$ at samples below the window's start less
   $\lfloor 2/\Delta t \rfloor$ and from its end plus that many
   (`noise=both`), or at the second alone (`noise=after`,
   `METHODS.md` sect. 5 item 2), zero when fewer than 10 such
   samples exist; rejected below
   `smin`; $t_g = (t_b + \epsilon)\Delta t$ with $\epsilon$ the
   vertex of the parabola through the three envelope samples about
   $t_b$, clipped to $\pm\tfrac12$ (zero when they are not concave);
   $\Phi(t_g)$ linear between $t_b$ and its neighbour on $\epsilon$'s
   side after their difference is brought into $[-\pi, \pi]$;
   $t_p^{(0)} = t_g - [\Phi(t_g) - 2\pi\phi_0]/(2\pi f_k)$ and
   $t_p = t_p^{(0)} + N/f_k$ with $N = \lfloor (t_{ref} -
   t_p^{(0)}) f_k + \tfrac12 \rfloor$; rejected when $t_p \le 0$;
   the cycle margin $|t_p - t_{ref}| f_k$, 0 to 0.5.
6. **No trace.** The master's own trace, a trace of zeros, and a
   trace holding a sample that is not finite are no trace: their
   window energies are zero, they enter no stack, and a pair whose
   receiver has none is not measured.

## 4. The pair tool, pinned

This section pins what `ftan` does with sect. 3, after
`Mftan_disp.c`.

1. **Pairs.** $(m, r)$ with $r > m$ and
   $d_{min} \le r_{mr} \le d_{max}$; two stations at one point are
   dropped and counted.
2. **Per master**, the slab of its receivers is read and the
   spectra of both sides of every receiver formed once.
3. **Per band** $f_k = f_{min} + k\Delta f$: $c_r$ = `ref=` at
   $f_k$ (linear between points, the end values beyond);
   $\lambda = c_r/f_k$; $R = \min(\texttt{stackr},
   \texttt{stackwl}\,\lambda)$, or 0 when `stackr=0`;
   $r_{nb} = \tfrac12 n_{wl}\lambda$; then the band signals,
   energies, weights and sides of every receiver, `pos` and `neg`
   exchanged for the receivers below the master (item 4).
4. **Per pair, in both gathers.** In $m$'s gather, where $r$ is a
   receiver above the master, the asymmetry and $E_+ + E_-$ are
   written; a pair with $r f_k / c_r < n_{wl}$ is not measured; the
   stack about $r$ is formed (sect. 3 item 4) and picked with
   $t_{ref} = r/c_r$. In $r$'s gather, where $m$ is a receiver below
   the master, the stack about $m$ is formed and picked in the same
   way. The pair's trace there is its trace in $m$'s gather reversed
   in time, so `pos` and `neg` read the opposite lags there and both
   gathers read one arrival; `auto` does so by itself, the asymmetry
   changing sign with the trace.
5. **The combination.** Where both gathers measured: $t_g$ the mean
   of the two group times; the phase times combined as phases,
   $\delta = t_p^{(r)} - t_p^{(m)}$ less its whole cycles
   $\lfloor \delta f_k + \tfrac12 \rfloor / f_k$ and
   $t_p = t_p^{(m)} + \delta/2$ moved by whole cycles to the value
   nearest $t_{ref}$, rejected when $t_p \le 0$; the ratio the mean
   of the two; the count their sum. Where one gather measured, its
   pick. Then the group velocity $r/t_g$, the phase velocity
   $r/t_p$, the ratio, the margin $|t_p - t_{ref}| f_k$ and the count
   are written.
6. **Reading and threads.** The volume is read once, a master's
   slab at a time; blocks before the chosen one are passed by a seek
   on a file and by reads on a pipe. Memory is one master's spectra
   and band signals, about $32\,n_2 (N + n_+)$ bytes, and the
   outputs, held to the end, 28 bytes a pair and band with 16 more
   for the first gather's times. The receivers run in parallel
   (OpenMP): at master $m$ those above it hold their pair's first
   pick and those below it finish theirs, so every output sample is
   written by one thread from one pair's arithmetic, and the bytes
   do not depend on the thread count.
7. **stderr** says the pairs, bands, the fraction measured, how many
   were measured in both gathers and how many of those had phase
   times a quarter cycle or more apart, and the mean stack count;
   the count of traces that were not finite; a progress line on a
   terminal, a line per master under `verbose=`.

## 5. The eikonal tool

Added with that tool.

## 6. Out of scope, on purpose

The near-field anchor (`METHODS.md` sect. 8, the reference curve
and the calibration of $\phi_0$ from pairs shorter than a
wavelength), which is a `pickdisp` and `pickpanel` question; the
diagnostics of sect. 9 there; the source-aware modes of
`Meikonal_ant.c` until the eikonal change; a GPU backend, which the
cost does not yet ask for (the Kilauea ZZ cube's 1812 stations ran
on CPU).

## 7. Verification, the plan this spec is

Numpy constructions and synthetics with known velocities
(`tests/tools/test_reference.py`, `test_ftan`):

- **F1, the synthetic pair** (`METHODS.md` sect. 11 item 1): a
  carrier of phase velocity 1000 m/s under a gaussian envelope at
  group velocity 500, 700 and 1000 m/s, 2 km from the source,
  $\phi_0 = 0$, a reference of 1100 m/s (0.18 cycle off at 1 Hz):
  $U$ and $c$ within 0.5 percent. Observed: within $4 \times
  10^{-4}$ percent and $2 \times 10^{-5}$ percent. Each pair is
  measured in both gathers, the trace in the second the first's
  reverse, one trace in each: the count is 2.
- **F2, the side rule** (item 2): the same traces on the negative
  lags give $\alpha = -1$ and the same velocities, to the bit; the
  symmetric trace gives $\alpha = 0$, the fold, and again the same
  velocities to the bit (the fold of two equal sides is the side).
  `side=pos` reads the positive-lag packets in both gathers, as
  `auto` does to the bit, and `side=neg` finds nothing in either
  (D3).
- **F3, the numpy evaluation**: six stations, every pair a
  one-sided packet plus a weaker mirror and noise, three bands;
  with a stack of 1500 m, whose two gathers differ, and without
  one, whose two gathers read one trace: the pairs and bands
  measured are numpy's, as is the count stderr gives of those
  measured in both gathers, and every output equals numpy's to
  `rtol=2e-5`. The same bytes at one and three threads.
- **F4, the stack** (item 6): $c = 1000$, $U = 700$ m/s, 273
  receivers on a 100 m grid 1 to 3 km from the source (21 by 13;
  `METHODS.md` does not give the layout), a 1 Hz band, a reference
  of 1100 m/s. Noise free, single traces give $c$ within 0.01 and
  $U$ within 0.25 percent (the parabola on 0.05 s samples), and the
  stack within 400 m gives on average $c$ 0.052 percent and $U$
  0.20 percent low against the methods' 0.05 and 0.4; receivers
  whose neighbourhood the grid does not cut lie within 0.1 and 0.4
  percent, the edges up to 1.4 percent (an asymmetric neighbourhood
  biases the stack's phase by its mean range offset times the
  reference's slowness error, as the methods say). With white noise
  three times the signal's peak per 0.05 s sample: single traces
  101 of 273, mean $c$ 1102 m/s (pulled to the reference); the
  stack 215, median $c$ 1005, median $U$ 715 m/s against 794 for
  single traces. The methods' run kept all 273 at $995 \pm 9$; they
  give no sampling interval for the noise, so the checks are their
  claims and not their counts.
- **F5, the gates**: `nwl=` drops a short pair and keeps its
  asymmetry; `block=` by name and by index, and a pipe that cannot
  seek past the first block, read the same velocities; a trace with
  a NaN is left out and counted, and its pair measured in the other
  gather alone; a burst 0.25 s from zero lag, before the window of a
  3 km pair, rejects the pick under `noise=both` and not under
  `noise=after`, each as numpy has it (D6); a missing `ref=`,
  $n_3 \ne n_2$, `fmax=` at Nyquist and an unknown `side=` or
  `noise=` refuse.
- **F6, real data**: the Kilauea `owills` ZZ cube, black-box on
  Wendian, against the program's outputs at `f868090` and against
  `METHODS.md` sect. 11 item 5 (phase velocities of pairs shorter
  than a wavelength within 3 percent of the near-field anchor once
  $\phi_0$ is calibrated). The program measured each pair in the
  larger index's gather alone, so with the stack on the tool's
  combination of both gathers differs from it by the other gather's
  neighbourhood (D3), by design; the comparison is exact with both
  run at `stackr=0`, and otherwise statistical. Not yet run; real
  data holds the veto.

## 8. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient NEW_CODES
                Mftan_disp.c, a maintainer's program; frequency-time
                analysis after Dziewonski, Bloch and Landisman (1969),
                Bulletin of the Seismological Society of America
                59(1):427-444, doi:10.1785/BSSA0590010427; the
                far-field phase after Lin, Moschetti and Ritzwoller
                (2008), Geophysical Journal International
                173(1):281-298, doi:10.1111/j.1365-246X.2008.03720.x.

`ftan_core.h` carries the first two parts with `ftan_core.h` named.
The programs are the maintainer's own (`docs/design/cwp-cteam-audit.md`,
the Kilauea_ambient section, verdict A under rule 4); they use the
Madagascar API for their files and nothing else, and the tool
replaces those calls with libgb's. `METHODS.md`, `Mftan_disp.c` and
`ftan_core.h` were read in full.

## 9. Decisions taken here, and what is flagged

- **D1, the reference.** `pickdisp`'s curve, interpolated at each
  centre frequency, where the program took one velocity per output
  frequency: one curve serves both tools and survives a change of
  the band axis.
- **D2, zero where not measured.** The program wrote $-1$;
  `raytomo` reads zero as no pick (tomography-v1), and every
  measured velocity, ratio and count is positive, so the group
  velocity is zero exactly where no measurement was made.
- **D3, the pair order.** Receiver above master, `pickdisp`'s order;
  the program took the larger index as the master. Without the stack
  the two read the same trace reversed in time, so the velocities
  agree and the asymmetry, `pos` and `neg` change sign; with the
  stack a pair is stacked in the other station's gather, so its
  numbers differ by that neighbourhood. Flagged: whether to measure
  in both gathers and combine them, which the program did not do.
  *Ruled 2026-11-15*: measure in both gathers. Each pair is measured
  in its master's gather and in its receiver's, and the two picks
  are combined (sect. 4 items 4 and 5). We weight the two equally,
  as the two sides of a correlation are weighted in its symmetric
  component (Bensen and others 2007), so the result does not depend
  on which station is the master; without the stack, where the two
  read one trace, it is that trace's pick to the bit when the volume
  holds each trace's reverse. The phase times are combined as
  phases, so two picks either side of a half cycle do not average to
  a time between cycles, and stderr counts the pairs whose two phase
  times lie a quarter cycle or more apart. `pos` and `neg` name the
  lags of the pair's trace in its master's gather.
- **D4, a master at a time.** The program read the whole volume
  ($n_2^2 n_1$ floats, 4 bytes each) and ran the masters in
  parallel; the tool reads one master's slab and runs its receivers
  in parallel, so the memory the volume takes follows one master.
  The outputs are held to the end, since a pair is finished in its
  second gather (D3): 44 bytes a pair and band.
- **D5, no trace.** The program weighted a trace of zeros by
  $1/\sqrt{10^{-300}}$ and counted it in the stack, and a NaN spread
  through every stack it entered; both are now no trace (sect. 3
  item 6).
- **D6, the noise of the ratio.** The tool takes it on both sides of
  the window, as the program computes it; `METHODS.md` sect. 5 item 2
  says after the window only. Flagged: which is meant. *Ruled
  2026-11-15*: both, as `noise=both|after` (sect. 3 item 5). `both`
  stays the default: it is the program's arithmetic, which F6
  compares against, and `METHODS.md` sect. 7.3 takes the noise on
  both sides in the source-aware modes.
- **D7, the stack without `ref=`.** The program's 1000 m/s moveout
  and radius, kept and said on stderr. Flagged: a parameter for that
  velocity, or a refusal of `stackr=` above zero without `ref=`.
  *Ruled 2026-11-15*: `ref=` is a required parameter. `ucr=` and the
  1000 m/s moveout and radius are gone; the reference sets the
  cycle, the stack's moveout and radius, and the near-field gate and
  its exclusion in every run.
- **D8, names and units.** gabbro's spellings: `nf=` (`nfrq=`),
  `smin=` (`snrmin=`), `pad=` (`nfft=`), `dmin=`, `dmax=`
  (`rmin=`, `rmax=`), `mutev=`, `muter0=`, `mutesmax=`, `stackr=`,
  `stackwl=` (the same with underscores), `margout=` (`nmarg=`),
  `nstkout=` (`nstk=`), the `*out=` side outputs, and `pairout=`
  for the program's `pairs=` and `geom_out=`; coordinates in metres,
  as `xcorr` takes them, with no `gunit=`.
