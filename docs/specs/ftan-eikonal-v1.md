# Frequency-time analysis and eikonal tomography: spec, v1

Updated 2026-12-27 22:42 MST

**Changed 2026-12-13 21:35 MST, issue #69, ruled by the maintainer on
2026-12-03: a block of one T index is read under
`xcorr_transverse=`.** RT, TR, ZT, TZ, TP and PT change sign with the
handedness of T, and with it the phase both tools measure, by half a
cycle; neither tool looked at which way the volume turns T. Both now
read the key `xcorr` writes under `rotate=y` (sect. 2,
docs/specs/surface-wave-v1.md D6): `clockwise`, xcorr's convention,
reads the block as before with nothing said; `counterclockwise`
reads it negated, the exact conversion, in one line on stderr; a
volume without the key, or with another value, is read as clockwise,
as before, in one line that names the file. Every other block, and
every volume with the key at `clockwise`, gives the bytes and the
stderr it gave. F1 and E1 have the tests.

**Changed 2026-12-06 13:04 MST, part of issue #358, ruled by the maintainer on
2026-12-06: a point of `ref=` that is not finite is left out and
counted.** `ftan` and `eikonal` refused a `ref=` with a point, or a
bin of a curve, whose frequency or velocity is NaN or infinite, in
"ref= needs increasing frequencies and positive velocities", while
`pickdisp` leaves such a point out and counts it. The ruling makes
the three alike: both tools now leave the point or bin out and say
one line on stderr, "ref=ref.rsf: 1 of its 3 points are not finite
and left out" ("frequency bins" for a curve, after the count of its
bins of zero), and every output is that of the same reference written
without the point, to the bit. What is left is held as before: fewer
than two points, a frequency that does not rise or a velocity that is
not positive is refused in the sentence above (sect. 2;
docs/specs/two-station-v1.md D9). F5 and E1 hold it.

**Changed 2026-12-06 01:25 MST, issue #358: a `ref=` of one axis in Hz is
read as the curve on its frequency axis.** `ftan` and `eikonal` took
`ref=` as (frequency, velocity) pairs only and refused the curve
`pickpanel` writes on one axis, a velocity per frequency bin. Both
now read a `ref=` of one axis whose `unit1` is `Hz` as that curve, as
`pickdisp` does: bin $k$ is the point at $o_1 + k\thinspace d_1$ in
the file's type, float or double, a bin of zero is left out and
counted on stderr, and every output is that of the same curve given
as pairs, to the bit; a double curve makes `eikonal`'s outputs double
as double pairs do. One axis with another unit or none is refused in
one line that names the file and says what to add, where the line
named neither before; pairs are read as before (sect. 2;
docs/specs/two-station-v1.md D9 has the choices). F5 and E1 hold it.

**Changed 2026-12-05 23:26 MST, issue #270, ruled by the maintainer on
2026-12-05: the only block of a volume is read when `block=` is not
given.** `xcorr` of one component names its one block `self`, and the
default ZZ refused that volume, the simplest chain there is. With no
`block=`, `ftan` and `eikonal` now read the only block of a volume of
one block and one name, whatever the name. Several blocks with no ZZ
are refused as before, in a line that now ends with the values to
give. The refusal of issue #368 stays, and a `block=` that is given
behaves as before (sect. 2; ADR 0072, the amendment of 2026-12-05).
F1 and E1 hold it, and an example in `ftan`'s manual.

**Changed 2026-12-04 00:11 MST, issue #368: a list that no longer matches its
blocks is refused.**
A rotated volume names its blocks in `xcorr_blocks=`, and item 5 of
ADR 0072 held a block given by name to its kernel. Two ways around
it read a block with a kernel its name rules out, or another block,
at exit 0: `block=0`, which the list names RR, was read with
`kernel=j0`; and a volume windowed on axis 4 kept every name over
one block, so the default ZZ, or any name, resolved to its index in
the old list and read another block. The maintainer ruled on
2026-12-03 to refuse both before 1.0.0 (ADR 0072, the amendment of
2026-12-04). `ftan` and `eikonal` read the block by name
or by index as `pickdisp` does and have no kernel, so for them the
change is the second: a volume whose list holds another count of
names than it has blocks is refused in one line that names the
file and both counts (sect. 2). F1 and E1 hold it.

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the pickers of the 2023 Kilauea work.
It specifies the measurement both tools share (sect. 3), the pair
tool `ftan` (sect. 4) and the map tool `eikonal` (sect. 5), each
landing in its own draft pull request with this spec, as
`source-location-v1.md` did, so the approval ADR 0068 asks for
before code is given in the maintainer's review of those requests;
sect. 9 lists what the review rules on.

**The maintainer's rulings of 2026-11-15 on sect. 9**, applied the
same day: D3, every pair measured in both of its stations' gathers
and the two picks combined (sect. 4 items 4 and 5); D6, both noise
windows of the ratio, as `noise=both|after` (sect. 3 item 5), in
both tools; D7 and with it D15, `ref=` required in both tools
(sect. 2), so that the reference and not a fixed velocity sets the
cycle, the stack, the near-field gate and the source-aware model.

## 1. Two tools, and where they go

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
`block=` by the name in `xcorr_blocks=` or by index, and with no
`block=` `ZZ` where the list names it, the only block of a volume of
one block whatever its name (`xcorr` names the block of one component
`self`), or block 0 where the header has no list, several blocks with
no `ZZ` being refused in a line that ends with the values to give
(issue #270):
`pickdisp`'s reading, unchanged, which refuses a list with another
count of names than the volume has blocks, as a window of axis 4
leaves (issue #368). A block of one T index (RT, TR, ZT, TZ, TP,
PT) changes sign with the handedness of T, so it is read with T
clockwise from R, as `xcorr` writes it and says in
`xcorr_transverse=clockwise`: a volume whose key says
`counterclockwise` has the block negated as it is read, and one with
another value or none is read as it is, as clockwise; each but
`clockwise` says so in one line on stderr (added 2026-12-13 21:35
MST, issue #69, docs/specs/surface-wave-v1.md D6). `recs=`: float
(or double: `ftan` below,
`eikonal` sect. 5), $n_1 = 2$ ($x$, $y$ in metres), $n_2$ = stations.
`ref=`, which must be given (sect. 9 D7): `pickdisp`'s curve, float
(or double: `ftan` below, `eikonal` sect. 5), $n_1 = 2$ (frequency in Hz, phase velocity in m/s),
$n_2 \ge 2$ points in increasing frequency, positive velocities
(the two clauses added 2026-12-03 15:30 MST, issue #195, and
amended for `eikonal` 2026-12-04 17:58 MST, which read both as float);
or one axis whose `unit1` is `Hz`, a velocity per frequency bin as
`pickpanel` writes its curve, read as the points
$(o_1 + k\thinspace d_1, v_k)$ of the bins that are not zero, in
the file's type, and held to the same two checks, with one axis of
another unit or none refused (added 2026-12-06 01:25 MST, issue #358;
docs/specs/two-station-v1.md D9). A point of pairs or a bin of a curve
whose frequency or velocity is not finite is left out and counted in
one line on stderr, as `pickdisp` leaves it, and the points left,
two at least, are held to the two checks (added 2026-12-06 13:04 MST,
part of issue #358; both tools refused such a reference before).

**Parameters**: `fmin=`, `fmax=` (Hz) and `vmin=`, `vmax=` (m/s)
must be given, as in `pickdisp`; the rest default to the values of
`METHODS.md` sect. 10: `nf=30`, `bw=0.2`, `side=auto`, `amin=0.3`,
`smin=3`, `nwl=1`, `phi0=0.125`, `pad=` $4 n_1$ rounded
up to a power of two, `t0mute=2`, `mutev=0` (the fixed mute),
`muter0=300`, `mutesmax=0.5`, `stackr=800`, `stackwl=1`, `dmin=0`,
`dmax=` no limit; and `noise=both` (sect. 9 D6). Sect. 9 D8 maps
them to the program's names.

**Outputs**: the volume's type, frequency on axis 1 ($n_1$ = `nf`, $o_1$ =
`fmin`, $d_1 = (f_{max} - f_{min})/(n_f - 1)$, `Frequency`, `Hz`),
one column per pair on axis 2 in $(m, r)$ order with $r > m$, as
`pickdisp` writes them: the group velocity (the primary output),
`phaseout=`, `snrout=`, `margout=`, `nstkout=`, all zero where no
measurement was made, and `asymout=`, `energyout=`, written for
every pair and band. `pairout=`: $n_1 = 6$ (master, receiver,
master $x$, $y$, receiver $x$, $y$), `raytomo`'s `pairs=`.
`ftan` reads the volume, `recs=` and `ref=` as float or double
(`native_double`) and computes in double either way: a float volume
gives float outputs (`pairout=` aside, below), the same bytes as
before, and a double one gives the group velocity, `phaseout=`,
`snrout=`, `asymout=`, `energyout=` and `margout=` as double, the
first gather's ratio held whole (sect. 4 item 5); `nstkout=`, a
count, is float whatever the volume is (added 2026-12-03 14:26 MST,
issue #195, where `ftan` took float only). `pairout=` copies the
coordinates of `recs=`: it is double when the volume or `recs=` is,
the indices exact and the coordinates as `recs=` holds them, and
float, the same bytes as before, when both are float (amended
2026-12-03 15:20 MST, issue #195: it was float whatever the input,
which narrowed a double `recs=` before `raytomo` read it).

## 3. The measurement of one trace, pinned

This section pins the arithmetic of `ftan_core.h` that both tools
use. Notation: master (virtual source) $m$, receiver $i$, distance
$r_i$ from $m$, lag interval $\Delta t$, zero lag at sample
$i_0 = \mathrm{round}(-o_1/\Delta t)$, $n_+ = n_1 - i_0$ lags from
zero, band centre $f_k$, transform length $N$.

1. **Sides and the zero-lag mute.** $x_+[t] = x[i_0 + t]\thinspace w[t]$ and
   $x_-[t] = x[i_0 - t]\thinspace w[t]$ (zero where $i_0 - t < 0$) for
   $t = 0 \ldots n_+ - 1$. With `mutev=` zero, $w$ is 0 for
   $t <$ `t0mute`, $\tfrac12\lbrace 1 - \cos[\pi(t - t_0 + \tfrac12)/t_0]\rbrace$
   for $t_0 \le t < 2t_0$, and 1 beyond. With `mutev=` positive,
   $w = 1 - \exp(-t^2/2\sigma^2)$, $\sigma = \min(\sigma_{max}, (r_i - r_0)/v_{mute})/\Delta t$
   samples, and the fixed mute where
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
   $[\lfloor r_i/v_{max}/\Delta t \rfloor, \min(\lfloor r_i/v_{min} /\Delta t \rfloor, n_+ - 1)]$;
   $E_\pm = \sum |a_\pm|^2$ over it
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
   whole-sample shift $n_j = \lfloor \delta_j/\Delta t + \tfrac12 \rfloor$
   (lags shifted past either end are dropped) and the
   rotation $\exp[i 2\pi f_k(\delta_j - n_j \Delta t)]$; the count
   of traces summed is the stack count. With $R = 0$ the stack is
   $i$ alone.
5. **The pick.** On a band signal $a$ of $n$ samples, with the
   window clamped to $[1, n - 2]$: $t_b$ the first sample of
   largest $|a|$ in the window; the ratio $|a(t_b)|$ over the rms
   of $\mathrm{Re}\thinspace a$ at samples below the window's start less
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
   $t_p = t_p^{(0)} + N/f_k$ with
   $N = \lfloor (t_{ref} - t_p^{(0)}) f_k + \tfrac12 \rfloor$; rejected when $t_p \le 0$;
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
   $\lambda = c_r/f_k$; $R = \min(\texttt{stackr}, \texttt{stackwl}\thinspace\lambda)$,
   or 0 when `stackr=0`;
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
   and band signals, about $32\thinspace n_2 (N + n_+)$ bytes, and the
   outputs, held to the end, 28 bytes a pair and band with 16 more
   for the first gather's times (52 and 16 for a double volume,
   added 2026-12-03 14:26 MST, issue #195). The receivers run in parallel
   (OpenMP): at master $m$ those above it hold their pair's first
   pick and those below it finish theirs, so every output sample is
   written by one thread from one pair's arithmetic, and the bytes
   do not depend on the thread count.
7. **stderr** says the pairs, bands, the fraction measured, how many
   were measured in both gathers and how many of those had phase
   times a quarter cycle or more apart, and the mean stack count;
   the count of traces that were not finite; a progress line on a
   terminal, a line per master under `verbose=`.

## 5. The eikonal tool, pinned

This section pins what `eikonal` does with sect. 3, after
`Meikonal_ant.c` and `METHODS.md` sect. 7.

**Interface.** The volume, `recs=`, `ref=` (which must be given),
`block=` and the measurement's parameters as `ftan` takes them
(sect. 2), `noise=` among them, and
`nx=`, `ny=` (must be given), `dx=`, `dy=`, `ox=`, `oy=` with
`raytomo`'s defaults (the stations' box over $n_x - 2$ and $n_y - 2$
cells, one cell of margin; an `nx=` or `ny=` of 1 or 2 with neither
its `d` nor its `o` given is refused in one line asking for them,
since the margin takes three cells; added 2026-12-02 14:43 MST,
issue #156, where the defaults had left stations outside the grid
at exit 0), `radius=800`, `nfit=6`, `tres=0.25`,
`nmin=10`, `cov=0.5`, `vwin=0`, `srcmode=virtual` with `xsrc=`,
`ysrc=`, `az=`, `sign=1`, `cone=0`, `msub=1`, `moff=0`, `master=`.
Output: $x$ on axis 1 and $y$ on axis 2 at the cell centres,
frequency on axis 3, `raytomo`'s layout: the phase velocity, and
`groupout=`, `scatterout=`, `groupscatterout=`, `hitsout=`,
`anisout=`, `fastout=`, `groupanisout=`, `groupfastout=`; with
`master=`, `timesout=`: $n_1$ = stations, $n_2$ = frequency,
$n_3 = 4$ (group time, phase time, phase time after the continuity,
the velocity of the station's phase fit), zero where none.
`eikonal` reads the volume, `recs=` and `ref=` as float or double
(`native_double`) and computes in double either way. When all three
are float the outputs are float, the same bytes as before; when any
of them is double, the phase velocity, every side map and
`timesout=` are double, and `hitsout=`, a count, is float (added
2026-12-04 17:58 MST, issue #195, where `eikonal` took float only).

1. **Sources.** Every station $m$ with $m \bmod \texttt{msub} = \texttt{moff}$,
   or the one `master=`, in index order.
2. **Per band**, $c_r$ = `ref=` at $f_k$; $\lambda = c_r/f_k$;
   $R = \min(\texttt{stackr}, \texttt{stackwl}\thinspace\lambda)$; the model time $t^{mod}_i = r_i/c_r$
   in virtual mode, $\sigma (d_m - d_i)/c_r$ in the source-aware
   modes, $d$ the distance from (`xsrc`, `ysrc`) (`point`) or the
   coordinate along `az=` (`plane`), $\sigma$ = `sign`, 1 for
   `xcorr`'s lag convention.
3. **The picks.** At every station $i \neq m$ farther than 1 m, with
   a trace, inside `cone=` when it is set (the half-angle about the
   line from $m$ through (`xsrc`, `ysrc`), either way along it): in
   virtual mode, skipped when $r_i f_k / c_r < n_{wl}$; the stack of
   sect. 3 item 4 with $r_{nb} = n_{wl}\lambda/2$; the pick of
   sect. 3 item 5 in the window $[r/v_{max}, r/v_{min}]$ with
   $t_{ref} = r/c_r$; with `vwin=` $w$, the window is
   $[r/(c_r(1+w)), r/(c_r(1-w))]$, widened about its centre to one
   period when narrower, and $t_p \le 0$ is rejected. In the
   source-aware modes the whole two-sided trace is used (muted about
   zero lag, one band signal, the weight of its energy, no side
   rule); a station with $|t_i^{mod}| f_k < 1/2$ is skipped;
   $r_{nb} = 0$; the window is $t_i^{mod} \pm (|t_i^{mod}|/2 + 2/f_k)$,
   clipped to $\pm(r_i/v_{min} + 1/f_k)$;
   $t_{ref} = t_i^{mod}$; the times are signed lags.
4. **The reference slowness** $s_{ref} = 1/c_r$.
5. **Continuity.** In order of distance from $m$ (ties by index),
   each station with a phase time and at least two nearer stations
   with one within `radius=` moves its time by whole cycles to the
   value nearest the mean of their reduced times
   $t_p - t^{mod}$ plus its own $t^{mod}$, with
   $t^{mod} = r\thinspace s_{ref}$ in virtual mode and as in item 2
   otherwise.
6. **Gradients.** For the phase and then the group times, at every
   station with a time: the plane $t = a + g_x x + g_y y$ by least
   squares through it and its neighbours within `radius=` with a
   time, the source excluded, at least `nfit` of them; rejected when
   the points lie on a line (the determinant of their centred
   covariance at most $10^{-6}$ times the product of its diagonal),
   when the rms residual exceeds `tres` (twice it for group times),
   or when $s = |g|$ lies outside $[1/v_{max}, 1/v_{min}]$. With
   `cone=`, the slope of $t$ against the distance along the cone's
   axis instead, rejected when the points spread less than 100 m
   along it. $\psi = \operatorname{atan2}(g_y, g_x)$.
7. **Sums.** The station's cell (`floor` of its offset from
   `ox`, `oy` over `dx`, `dy`; none outside the grid) adds $1$,
   $\cos 2\psi$, $\sin 2\psi$, $s$, $s\cos 2\psi$, $s\sin 2\psi$,
   $\cos^2 2\psi$, $\sin^2 2\psi$, $\cos 2\psi \sin 2\psi$, $s^2$,
   in station order; the phase fits also mark which of eight 45
   degree sectors of $\psi$ over the full circle they fall in. The
   sum of $1$ is $m$, the station fits; the cell also counts $n$,
   the sources with a fit in it, each once however many of its
   stations are there. $n$ is the cell's `hitsout=` (issue #677).
8. **Per cell and band** with $n \ge$ `nmin` sources: $s_0$ the mean
   slowness over the $m$ fits and the scatter
   $\sqrt{\langle s^2\rangle - s_0^2}/s_0$;
   when at least $\lceil 8\thinspace\mathrm{cov}\rceil$ sectors are marked
   (the phase's marks serve both maps) and the $3 \times 3$ normal
   system of $s = s_0 + \alpha\cos 2\psi + \beta\sin 2\psi$ has a
   determinant above $10^{-12} m^3$, its solution by Cramer's rule
   replaces $s_0$, and gives the anisotropy
   $\sqrt{\alpha^2 + \beta^2}/s_0$ and the fast azimuth
   $\operatorname{atan2}(\beta, \alpha)/2 + 90$ degrees. The
   velocity is $1/s_0$; a cell whose $s_0 \le 0$ stays zero.
9. **Order and threads.** The sources run in sequence, a master's
   slab at a time; within one, the spectra, bands, stacks, picks and
   fits run in parallel over stations, each writing its own
   station's result, and the sums are taken afterwards in station
   order, so the bytes do not depend on the thread count.

## 6. Out of scope, on purpose

The near-field anchor (`METHODS.md` sect. 8, the reference curve
and the calibration of $\phi_0$ from pairs shorter than a
wavelength), which is a `pickdisp` and `pickpanel` question; the
diagnostics of sect. 9 there; the passes of sect. 7.2 (s1, s2, hi)
and their table, which are runs of the tool and not the tool; the
Helmholtz amplitude term, which the program leaves out too; a GPU
backend, which the cost does not yet ask for (the Kilauea ZZ cube's
1812 stations ran on CPU).

## 7. Verification, the plan this spec is

Numpy constructions and synthetics with known velocities
(`tests/tools/test_reference.py`, `test_ftan`):

- **F1, the synthetic pair** (`METHODS.md` sect. 11 item 1): a
  carrier of phase velocity 1000 m/s under a gaussian envelope at
  group velocity 500, 700 and 1000 m/s, 2 km from the source,
  $\phi_0 = 0$, a reference of 1100 m/s (0.18 cycle off at 1 Hz):
  $U$ and $c$ within 0.5 percent. Observed: within $4 \times 10^{-4}$
  percent and $2 \times 10^{-5}$ percent. Each pair is
  measured in both gathers, the trace in the second the first's
  reverse, one trace in each: the count is 2.
  Added 2026-12-13 21:35 MST (issue #69): F1's volume put as the
  blocks ZZ and TZ of a rotated volume: TZ without `xcorr_transverse=`
  gives the
  bytes of ZZ, the group velocity and `phaseout=`, with the one line;
  under `clockwise` the same bytes and nothing said; under
  `counterclockwise` the bytes of the block negated under `clockwise`,
  which are not ZZ's, with its line; under another value ZZ's bytes
  with the line naming it; ZZ itself says nothing.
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
  `noise=` refuse. Added 2026-12-06 01:25 MST (issue #358): on F1's packets,
  with a reference falling through 1090 m/s at 1 Hz whose bin there
  is zero, a `ref=` of one axis in Hz with bins of zero, float and double, gives
  every output the bytes of the same curve written as pairs by numpy,
  and stderr counts the bins left out; the same velocities one bin up
  the axis give other bytes; pairs of $n_1 = 2$ carrying `unit1=Hz`
  are read as pairs; one axis with no unit, or with `unit1=s`, and a
  curve with one bin on it, are each refused in one line. Added
  2026-12-06 13:04 MST (part of issue #358): on the same packets and
  two bands, 0.9 and 1.1 Hz, between the three points of a reference,
  a NaN or an infinite value in the frequency or the velocity of the
  first point, the one inside or the last, float and double, gives
  every output the bytes of the same reference written without the
  point by numpy, which are not those of the three points, and
  stderr counts it; a NaN in a bin of the curve above is counted on
  a line of its own after the bins of zero; a velocity of zero or
  below, a frequency that falls and a reference with one point left
  are refused in the sentence.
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

`test_eikonal` holds sect. 5:

- **E1, the numpy evaluation**: 49 stations, a noisy symmetric
  arrival at $r/1000$, two bands; with a 300 m stack and without
  one: the cells mapped are numpy's and all nine maps equal numpy's
  to `rtol=1e-4`; the same bytes at one and three threads. Added
  2026-12-06 01:25 MST (issue #358): on the same volume with the stack,
  E1's reference on a frequency axis float32 cannot hold,
  a `ref=` of one axis in Hz with bins of zero, float and double, gives
  every output the bytes of the same curve written as pairs by numpy,
  and stderr counts the bins left out; the same velocities one bin up
  the axis give other bytes; pairs of $n_1 = 2$ carrying `unit1=Hz`
  are read as pairs; one axis with no unit, or with `unit1=s`, and a
  curve with one bin on it, are each refused in one line; the double
  curve's maps are double. Added 2026-12-06 13:04 MST (part of issue
  #358): with three points of a reference about E1's two bands, and
  with a NaN in a bin of the curve, the checks F5 makes of a point
  that is not finite, float and double.
  Added 2026-12-13 21:35 MST (issue #69): F1's checks of a block of
  one T index, made on E1's volume with `master=0`, the map and
  `timesout=`
  compared: the map, the gradient of the times, need not move with
  half a cycle at every station, and the times do.
- **E2, a homogeneous medium** (item 3): 100 stations 200 m apart,
  symmetric arrivals at $r/c$, 4 Hz, `radius=300`. A plane fitted
  over a curved front averages its normals, so the map reads fast by
  about $R^2/8r^2$ near each source: every cell lies between 1000
  and 1030 m/s, phase and group, as the methods' cube A read 1017 to
  1027 outside its disk; the anisotropy's median is below 1 percent
  and its largest value below 2.5.
- **E3, continuity** (item 4): a reference 20 percent fast puts 55
  of 74 stations a whole cycle off at 4 Hz; from a source inside the
  array with `radius=400`, the continuity brings every one within
  0.05 cycle of $r/c$. From a corner of the same jittered grid some
  stations have fewer than two nearer neighbours and keep their
  cycle, and the error then runs along the edge (9 of 71 stations
  from station 44 at `radius=300`).
- **E4, one real source** (item 7, cube B in small): a source 5 km
  north, every arrival at $(d_m - d_r)/c$, noise half the amplitude:
  `srcmode=point` maps every cell within 2 percent (observed 1.2);
  `sign=-1` keeps half the picks and scatters by up to 47 percent;
  the virtual model scatters by up to 7 percent. With the same
  source noise-free and a burst 5.6 s before zero lag on one
  station's trace, more than 2 s before its window, `noise=both`
  rejects that station's pick and `noise=after` keeps it, the other
  picks unchanged (D6).
- **E5, the refusals**: a missing grid, a missing `ref=`, `vwin=`
  outside virtual mode, `cone=` under `srcmode=plane`,
  `srcmode=point` without `xsrc=`, and `timesout=` without
  `master=`; and an `nx=` or `ny=` of 1 or 2 with neither its `d`
  nor its `o` given, in one line asking for them, a run with either
  given going as before (added 2026-12-02 14:43 MST, issue #156);
  and a `master=` that is given below 0, refused as one past the
  last station is, in one line naming the stations' range, with and
  without `timesout=`; and item 8's sector count at `cov=0.1251`,
  which needs two sectors where `cov=0.125` needs one (added
  2026-12-27 22:42 MST, issues #678 and #679).
- **E6, the methods' cubes at full size** (item 7), run once and not
  in the suite (it takes minutes on two cores): 400 random stations
  in a 6 km box, a 900 m/s disk of 1 km radius in 1000 m/s, a 2 Hz
  pulse of 0.5 s width, noise of half its amplitude, five bands 1.2
  to 2.8 Hz, `radius=800`, `stackr=800`. The numbers are in sect.
  7.1.
- **E7, real data**: the Kilauea ZZ cube, against the program's maps
  and `METHODS.md` sect. 11 item 5. Not yet run; real data holds the
  veto.

### 7.1 The methods' cubes at full size

This subsection records E6, run once on 2026-11-15 on two cores
(about 110 s a run) by `tests/tools/eikonal_cubes.py`, with the
synthetics of `METHODS.md` sect. 11 item 7 built from its text: 400 stations uniform in a 6 km box
(seed 2026), a 900 m/s disk of 1 km radius at its centre in a
1000 m/s medium, straight-ray times through it, a 2 Hz carrier under
a gaussian envelope of 0.5 s standard deviation, white noise of half
its amplitude, 0.05 s sampling, five bands from 1.2 to 2.8 Hz,
`radius=800`, `stackr=800`, `vmin=700`, `vmax=2500`, and a 12 by 12
grid of 500 m cells. The values are medians over the 12 cells whose
centres lie inside the disk and the 103 more than 500 m outside it,
the ranges over the five bands:

| cube, model | disk (m/s) | outside (m/s) | a reference 10 percent fast moves the map by | the methods |
|---|---|---|---|---|
| A, virtual | 948 to 958 | 1014 to 1022 | 0.3 to 1.9 percent | disk 935, outside 1017 to 1027, at most 1 percent |
| B, point | 917 to 920 at 1.6 to 2.4 Hz; 940 at 1.2 and 2.8 Hz | 993 to 1003; 979 at 1.2 Hz | 0.6 to 1.0 percent at 1.6 to 2.4 Hz; 3.2 and 5.8 at the edges | disk 918 to 929, outside 987 to 1015, 1 percent |
| B, virtual | 969 to 1028 | 990 to 1023 | 5.1 to 8.3 percent | disk 976 to 1077, 7 to 8 percent |

We note three agreements. First, the virtual model maps cube A
about 2 percent fast outside the disk, as the methods' run did.
Second, the point model maps cube B as well as the virtual model
maps cube A, and a 10 percent shift of the reference moves it by
about 1 percent in the inner bands. Third, the virtual model on
cube B does not find the disk and follows the reference by 5 to 8
percent. The disk of cube A reads slower in the methods' run (935)
than here; the medians here take 500 m cells whose edges reach past
the disk, which the 800 m fit also smooths, and the methods do not
say how their disk value was taken. The edge bands depart most; this
pulse puts them 2.5 standard deviations from its spectral peak, and
the methods' "0.5 s width" may name another measure of the pulse.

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
`eikonal`'s header reads

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient NEW_CODES
                Meikonal_ant.c, a maintainer's program; eikonal
                tomography after Lin, Ritzwoller and Snieder (2009),
                Geophysical Journal International 177(3):1091-1110,
                doi:10.1111/j.1365-246X.2009.04105.x; the arrival
                times by frequency-time analysis after Dziewonski, Bloch
                and Landisman (1969), Bulletin of the Seismological
                Society of America 59(1):427-444,
                doi:10.1785/BSSA0590010427.

and it includes `tools/ftan/ftan_core.h`, whose full-trace mode
serves its source-aware modes.
The programs are the maintainer's own (`docs/design/cwp-cteam-audit.md`,
the Kilauea_ambient section, verdict A under rule 4); they use the
Madagascar API for their files and nothing else, and the tool
replaces those calls with libgb's. `METHODS.md`, `Mftan_disp.c`,
`Meikonal_ant.c` and `ftan_core.h` were read in full.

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
  as `xcorr` takes them, with no `gunit=`. In `eikonal`: `groupout=`,
  `scatterout=`, `groupscatterout=`, `hitsout=`, `anisout=`,
  `fastout=`, `groupanisout=`, `groupfastout=` for `grp=`,
  `out_std=`, `grp_std=`, `hits=`, `aamp=`, `adir=`, `gaamp=`,
  `gadir=`; `master=` and `timesout=` for the debugging `src=` and
  `tsurf=`, zero where the program wrote $-1$ or $-10^{30}$.
- **D9, the lag sign of the source-aware modes.** `sign=` with
  `srclocate`'s meaning (source-location-v1 sect. 3 item 5): 1 is
  `xcorr`'s convention. The program's `lagsign=` was "the sign of
  the lag of a later arrival at the receiver", default 1, set on the
  Kilauea cube by running both; under `xcorr`'s convention a later
  arrival at the receiver has a negative lag, so `sign=1` is the
  program's `lagsign=-1`.
- **D10, sums in station order.** The program ran its sources in
  parallel into per-thread sums and added them at the end, so its
  bytes moved with the schedule; the tool runs the sources in
  sequence and their stations in parallel (sect. 5 item 9).
- **D11, the grid.** `raytomo`'s parameters and defaults, so the two
  maps can be compared cell for cell; the program required `nx=`,
  `ny=`, `ox=`, `oy=` and took 100 m cells. A station outside the
  grid adds to no cell, as there, and stderr counts them.
- **D12, no fit, no azimuth.** Where the 2-psi fit is not made the
  anisotropy and the fast azimuth are zero; the program wrote an
  azimuth of 90 degrees there, its formula at $\alpha = \beta = 0$.
- **D13, refusals for what the program ignored**: `vwin=` outside
  virtual mode (and, before D7's ruling, without `ref=`), `cone=`
  under `srcmode=plane`, `timesout=` without `master=`, `nfit=`
  below 3.
- **D14, the sectors.** Eight of 45 degrees over the full circle of
  $\psi$, as the program's code and `METHODS.md` sect. 7 have them
  (its header comment says 22.5); the group fit uses the phase's
  marks, as there. Flagged: $\psi$ and $\psi + 180$ degrees are one
  direction of the 2-psi term, so the coverage counts opposite
  propagation twice; whether it should be taken on $2\psi$.
- **D15, without `ref=`** the near field, the stack's radius and
  moveout, and the source-aware model use 1000 m/s, as in the
  program; stderr says so. Flagged with D7. *Ruled 2026-11-15*, with
  D7: `ref=` must be given to `eikonal` too. `ucr=`, the 1000 m/s
  model and the reference slowness from the median of the group
  picks, with its rule that a source with fewer than three picks
  adds nothing to a band, are gone; $s_{ref} = 1/c_r$ always.
