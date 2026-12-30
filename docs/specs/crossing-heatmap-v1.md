# Zero-crossing dots and the heatmap picker: spec, v1

Updated 2026-12-29 23:42 MST

**Changed 2026-12-14 00:14 MST (issue #471, decided on the maintainer's rules
2026-12-13): `zerocross` takes a double volume, read as float.** A
`native_double` correlation volume was refused ("float data only").
It is now narrowed to float as it is read, by the cast `dd type=float`
narrows with, and one line on stderr says so: the arithmetic is the
program's binary32 (D1, D11) and the dots, the curves and the group
velocities are written as complex float, a pair of float32, which is
the only complex RSF holds, so a double computation would be thrown
away at the write. Every output of a double volume is the bytes of
`dd type=float` and `zerocross`, from a file or a pipe, any block; a
float volume gives the same bytes as before. `recs=` is read as
before. Z11 has the test.

**Changed 2026-12-05 23:26 MST, issue #270, ruled by the maintainer on
2026-12-05: the only block of a volume is read when `block=` is not
given.** `xcorr` of one component names its one block `self`, and the
default ZZ refused that volume, the simplest chain there is. With no
`block=`, `zerocross` now reads the only block of a volume of one
block and one name, whatever the name, and takes the kernel of its
name as it does for a block given by index (D14): a lone RR reads
with `dj1` unless `kernel=` says otherwise, which is refused, and
`self` reads with `j0` or the `kernel=` given. Several blocks with no
ZZ are refused as before, in a line that now ends with the values to
give. Both refusals of issue #368 stay, and a `block=` that is given
behaves as before (ADR 0072, the amendment of 2026-12-05). Z10 holds
it.

**Changed 2026-12-04 00:11 MST, issue #368: `zerocross` takes the kernel of a
block given by index from its name, and refuses a list that no longer
matches its blocks.**
A rotated volume names its blocks in `xcorr_blocks=`, and item 5 of
ADR 0072 held a block given by name to its kernel. Two ways around
it read a block with a kernel its name rules out, or another block,
at exit 0: `block=0`, which the list names RR, was read with
`kernel=j0`; and a volume windowed on axis 4 kept every name over
one block, so the default ZZ, or any name, resolved to its index in
the old list and read another block. The maintainer ruled on
2026-12-03 to refuse both before 1.0.0 (ADR 0072, the amendment of
2026-12-04). A numeric `block=` that the list names now
takes the kernel of its name as the name does (D14): RR by index
reads with `dj1` unless `kernel=` says otherwise, which is
refused, and RT, TR, ZT and TZ by index are refused. A volume whose
list holds another count of names than it has blocks is refused in
one line that names the file and both counts. Z10 is the test.

**Changed 2026-12-04 00:07 MST, issue #369: `ref=` refuses three
layouts it used to read as rows.** It picked rows by their count
alone, so the picks that `pickdisp`, `ftan` and this tool write (pairs
on axis 2) had pairs 3 and 4 blended as an HVSR envelope's median and
95th percentile, and a reference built for `pickdisp` (n1 = 2, the
frequency and velocity of each point) became a curve on two samples of
a bare index axis, both at exit 0. A `ref=` of two or more rows on an
axis 2 labelled `Pair`, one with $n_1 = 2$ whose axis 1 is not in Hz,
and one of exactly two rows are now refused (sect. 2, D18).

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the pickers of the 2023 Kilauea work.
It specifies the heatmap picker `pickheatmap` (sect. 3 and 4) and
the producer of the dots it reads, `zerocross` (sect. 9), each
landing in its own draft pull request with this spec, as
`ftan-eikonal-v1.md` did, so that the approval ADR 0068 asks for
before code is given in the maintainer's review of those requests.
ADR 0073 is the decision that lets the maintainer's own
pickers in, where surface-wave D3 and ADR 0055 had left this one out
as unpublished. Sect. 8 lists what the review rules on.

## 1. What is ported, and where it lands

This section states what is ported and why it lands where it does.
The delivered Kilauea chain picked phase velocities in two programs
of the maintainer's (`Kilauea_ambient/DELIVERABLES/src/`, read on
2026-11-15 at `f868090`). `Mbessel_disp.c` finds, per pair, every
zero crossing of the real part of the cross-spectrum and matches
each to every zero of the kernel, so that each crossing gives one
candidate velocity per branch, $c = 2\pi f r / z_{b+1}$; it writes
these candidates, the 'dots', and the 'diagonal-offset' curves that
pair the $(i + k)$-th crossing with the $i$-th zero, after Ekstrom,
Abers and Webb (2009); this is sect. 9.2 item 5's convention, which
this sentence had the other way round (corrected 2026-12-27 22:44 MST, issue #682). `Mheatmap_dispersion.c` turns the dots of
each pair into a map of frequency by velocity and picks one curve
from it, guided by a reference curve. The maintainer's statement of
2026-11-15 ("Mbessel_disp.c and Mheatmap_dispersion.c are mine")
clears both under rule 4 of the audit
(`docs/design/cwp-cteam-audit.md`, the Kilauea_ambient section).

- `pickheatmap`: the heatmap and its pick, with both of the
  program's reference modes, its random draws, and its per-pick
  quality.
- `zerocross` (the next change): `Mbessel_disp.c`'s crossings, dots,
  curves and group velocities. Its header carries a GPL v2 line, so
  that change waited for the maintainer's relicensing statement,
  given 2026-11-17 (audit, the Kilauea_ambient section).

`pickheatmap` lands in the core registry as a C tool, for the
reason `ftan` does: a single-purpose CPU program, OpenMP over
pairs, C because the source is C, so that the run on the Kilauea
dots can be held against the program's own picks (sect. 6, H15).
It reads the program's layouts unchanged, so the dots already made
on Wendian feed it directly.

We stress what the maintainer's own record says of this chain.
`report/FINDINGS.md` (sect. 5.3, Figure 6) and
`PLAN_multicomp_topo.md` sect. 12.1 found the delivered picks to be
the prior: the data and a null with the separations scrambled gave
the same mean curve, and the quality below was zero for every pick
of both; sect. 9.1 found the delivered picks to be random draws on
nearly empty maps. `METHODS.md` sect. 1
moved the Kilauea work to `ftan` and `eikonal` for that reason. The
tool is ported so that the chain can be rerun and examined in
gabbro, not as a recommendation; D6 is the one change this spec
found that bears on the failure.

## 2. Interface

This section states what the tool reads and writes.

**The dots** (input, stdin when no file is named): complex, the
frequency in Hz as the real part and the phase velocity in m/s as
the imaginary part; crossings on axis 1, branches on axis 2
(branch $b$, counted from zero, is the kernel's zero $z_{b+1}$),
pairs on axis 3; zero where there is no dot. This is what the
maintainer's `Mbessel_disp.c` writes as `dots=`, and its header key
`kernel=` (`j0`, `dj1` or `j1`) is read by `spacing=zeros` (D6).

**The pair table** (`pairs=`, required): float, $n_2$ the dots'
pairs, in one of two layouts. Six rows are gabbro's table, as
`ftan` writes `pairout=` and `raytomo` reads `pairs=`: master,
receiver, master $x$, $y$, receiver $x$, $y$, in metres; the
separation $r$ is computed from the coordinates. Three rows are the
program's `pairs=`: the indices $i_2$ and $i_3$ and $r$ in km, taken
to metres in binary32 as the program did; `recs=` then gives the
station coordinates for `pairout=`.

**The reference**: exactly one of `curves=` (the program's
`hvsr=n`), the diagonal-offset curves as `Mbessel_disp.c` writes
`out=` (complex, $n_1$ the dots' branches, $n_2$ offsets, $n_3$
pairs), from which the reference is seeded (sect. 4); or `ref=`
(`hvsr=y`), a float curve with frequency on axis 1. Of `ref=`, a
single row is the curve; with three rows the third; with four or
more the third and fourth (an HVSR envelope's median and 95th
percentile) blended with weight `p95wt=` times
$1 - (f - f_{min})/(f_{max} - f_{min})$, clipped to $[0, 1]$, on the fourth. A
curve whose largest value is below 50 is read as km/s, and stderr
says so (D9). A bin of zero, as `pickpanel` writes outside its
curve, is outside the curve: it is left out, the curve is followed
between the bins left and held at its ends, and stderr counts the
bins left out, as `ftan`, `eikonal` and `pickdisp` read the same
file (issue #680); a curve zero at every frequency is refused.
Refused before any output opens (D18): two or more
rows on an axis 2 labelled `Pair`, the picks of `pickdisp`, `ftan`
and this tool; $n_1 = 2$ with axis 1 not in Hz, the points of a
`pickdisp` or `ftan` reference; and exactly two rows.

**Outputs**: the picks, phase velocity in m/s, frequency on axis 1
($n_f$ from `fmin=` to `fmax=`), pairs on axis 2, zero where there
is no pick (D2), the layout `raytomo` reads; `qout=`, the quality
of each pick in the same layout; `refout=`, the reference of the
last pass; `pairout=`, the six-row pair table. Every output opens
before the work, so a bad name costs nothing.

## 3. The heatmap and its pick, pinned

This section pins one pair's map and pick; all of it is binary32,
in the program's order of operations (D1). Let the pick frequencies
be $f_i = f_{min} + i\thinspace\Delta f$, $i < n_f$, and the map's
velocities $c_j = c_{min} + j\thinspace\Delta c$, $j < n_c$.

1. **The dots.** Every dot with $f > 0$ and $v_{min} \le c \le v_{max}$,
   taken branch by branch and crossing by crossing; a dot
   that is not finite is dropped and counted (D5). A pair with fewer
   than four dots, or at zero separation, has no pick.
2. **The weights.** Each dot weighs $1/N_b$, $N_b$ the dots of its
   branch.
3. **The kernel.** A dot at $(f_0, c_0)$ on branch $b$ adds
   $w \cos(\pi u/2) \cos(\pi v/2)$ where $u^2 + v^2 < 1$, with
   $u = (f_i - f_0)/\sigma_f$ and $v = (c_j - c_0)/\sigma_c$. $\sigma_f$ is
   `fwidth=` times the distance in frequency to the nearest other
   dot of the branch more than $10^{-6}$ Hz away (0.05 Hz when there
   is none). $\sigma_c$ is `cheight=` times the mean distance in
   velocity to the neighbouring branches' velocities $c_a$ (branch
   $b - 1$) and $c_u$ (branch $b + 1$), either alone when the other
   is missing, and $5\thinspace\Delta c$ when both are. A neighbour exists
   when $b > 0$ (for $c_a$) or $b < n_b - 1$ (for $c_u$) and lies
   inside $c_a \le v_{max}$, $c_u \ge v_{min}$. Under
   `spacing=program` (the default) $c_a = f_0 r / b$ and
   $c_u = f_0 r/(b + 2)$, the program's estimate; under `spacing=zeros`,
   $c_a = 2\pi f_0 r / z_b$ and $c_u = 2\pi f_0 r / z_{b+2}$ (D6).
4. **The prior.** When `priorup=` and `priordn=` are both positive,
   $w$ is multiplied by $\exp(-\tfrac12 [(c_0 - R)/(s R + 1)]^2)$,
   $R$ the reference at $f_0$ (linear between the pick frequencies,
   the end values beyond), $s$ `priorup=` when $c_0 \ge R$ and
   `priordn=` below.
5. **The pick**, frequency by frequency upward. The prediction is
   $R_i$ until the first pick and then $\omega R_i + (1 - \omega) c_{last}$,
   $\omega$ `refwt=`. The window is `hwdn=` below and
   `hwup=` above it, never below `reflo=`; only values above a tenth
   of the map's maximum count. `pick=max` takes the window's largest
   value and refines it by the parabola through its neighbours,
   which moves it at most half a cell, as `ftan`'s does;
   `pick=draw` draws a cell with probability in proportion to its
   value and a velocity uniformly inside it, by the program's stream
   (item 7). The window's lowest cell is the first at or above
   `reflo=`, a refined pick below `reflo=` is held at it, and a draw
   in a cell that reaches below `reflo=` is uniform over the part at
   or above it, so no pick of either kind is below `reflo=`; the
   window admitted the cell below, and neither the parabola nor the
   draw was held to it (2026-12-27 22:47 MST, issue #676). A pick more than `slopetol=` above $c_{last}$ is
   skipped; one inside $[v_{min}, v_{max}]$ is kept and becomes
   $c_{last}$.
6. **The quality** (`qout=`). On the map without the prior,
   $q = 1 - h_2/h_1$, clipped to $[0, 1]$, where $h_1$ is the largest value
   within $0.4\thinspace c^2/(2 f r)$ of the pick, the spacing of a comb of
   equal ridges, and $h_2$ the largest outside it. Zero means another
   ridge of the comb is as strong, and the prior chose.
7. **The stream.** Per pair $p$, pass $t$, realization `ireal=` and
   `seed=`, the state is $m(p \oplus m(t \oplus m(\mathrm{ireal} \oplus m(\mathrm{seed}))))$
   with the program's 32-bit hash $m$,
   then xorshift32 with uniform deviates from the top 24 bits. A run
   therefore repeats exactly, and the bytes do not depend on the
   thread count.

## 4. The reference, pinned

This section pins the curve the prior and the window follow.

1. **`curves=`, the Q-score seed.** Of each pair's diagonal-offset
   curves, the one with the largest $Q = 0.4 L + 0.3 B + 0.3 S$:
   $L$ the fraction of its points present, $B$ its band over
   `fmax=` minus `fmin=`, clipped to $[0, 1]$, and
   $S = 1/(1 + \overline{|dc/df|})$; it is interpolated linearly onto the pick
   frequencies inside its own band. The reference is the median over
   pairs at each frequency with three or more values, gaps filled
   linearly and the ends held (1500 m/s where nothing is known),
   smoothed by three passes of a five-point mean shortened at the
   ends, and clamped to `reflo=` to `refhi=`.
2. **`ref=`**, as read (sect. 2); not smoothed and not clamped,
   as in the program.
3. **Passes.** With `niter=` above 1, between two passes the
   reference becomes the 75th percentile of the picks at each
   frequency with three or more, smoothed and clamped as in item 1,
   in both modes (D4).

## 5. Out of scope, on purpose

The program's `ireal=` ensembles and the null of `PICKDEV/` are
runs of the tool, not the tool; the HVSR envelope behind the
program's `hvsr=y`, which `hvsr` in gabbro-passive makes; the
`gvel=` group velocities of `Mbessel_disp.c`, which `ftan` measures
better; a GPU backend, which the cost does not ask for.

## 6. Verification, the plan this spec is

A binary32 evaluation of sect. 3 and 4 in numpy, written from this
spec (`tests/tools/test_reference.py`, `test_pickheatmap`), on a
noise-free comb: twelve pairs 2.1 to 4.3 km long, every zero
crossing of $J_0(2\pi f r / c(f))$ for $c(f) = 700 + 600\thinspace e^{-1.5 f}$
m/s from 0.3 to 2.5 Hz matched to every one of 30 zeros, and the
curves of offsets $-6$ to 6. The parameters are the delivered method
A (`DELIVERABLES/par.txt`) with `reflo=` lowered to 600 m/s, under
the comb's slowest 716 m/s.

- **H1, pick=max**: the picks are the reference's to 0.01 m/s, the
  same pairs and frequencies picked; the quality to $10^{-4}$.
- **H2, pick=draw**: 95 percent of the picks or more are the
  reference's to the bit, all within 1.5 cells.
- **H3, the seed**: `refout=` is the reference's median Q-score
  curve to $10^{-6}$.
- **H4**: the same bytes at one and three threads.
- **H5**: another `ireal=` draws other picks; the same seed repeats.
- **H6, H7**: `ref=` holding the seed reference picks exactly as
  `curves=` does; the same in km/s within 0.5 m/s, said on stderr.
- **H8**: the three-row table picks as the six-row one, to 0.05 m/s
  (the separation reaches binary32 by another road), and `pairout=`
  from it is the six-row table, $i_3$ the master.
- **H9**: `spacing=zeros` is the reference's to 0.01 m/s.
- **H10, D6 on the comb**: under `spacing=program` the data's picks
  come no nearer the truth than a null whose pair table is rotated
  by five, and under `spacing=zeros` they do (the numbers are in
  D6).
- **H11, the quality**: below 0.05 on the comb, above 0.15 on a
  single branch, the true one (the program's own test on the Kilauea
  b4 dots gave 0 and 0.275).
- **H12**: `niter=2` moves the reference to the 75th percentile of
  the first pass's picks, smoothed and clamped.
- **H13**: a dot that is not finite is dropped and said, a pair at
  zero separation left unpicked, and the other pairs unchanged.
- **H14**: the refusals: no `pairs=`; both or neither of `curves=`
  and `ref=`; dots that are not complex; a pair table of other than
  three or six rows; `curves=` of other branches than the dots;
  `nf=` below 2; `vmin=` not positive; `pairout=` from three rows
  without `recs=`; an unknown `pick=`; and, from D18, a `ref=` of the
  picks of `pickdisp` and of this tool, one built for `pickdisp`, and
  one of two rows, while one, three and four rows pick as before. A
  refusal leaves nothing.
- **H15** (issue #676, added 2026-12-27 22:47 MST): ten dots at 450 m/s with
  `cheight=4`, and at 600 m/s with `cheight=1.2`, under `reflo=650`:
  no pick of `pick=max` or `pick=draw` is below 650, where with
  `reflo=100` they are. H1's numpy pick clips its parabola and holds
  the floor as the tool does.

By hand, the maintainer's REV1 port `c1_common.py`, which reproduced
the delivered `pw_tobs_A` entry by entry (`report/FINDINGS.md` sect.
9.1), was run on the comb above for this spec: `pick=draw` agreed
with it at all 504 entries to the bit, and `pick=max` within 0.003
m/s, the parabola's rounding.

- **H15, not run here**: the delivered ZZ dots, pairs and curves of
  `owills/ANT_HVSR` under the method-A parameters and `pick=draw`,
  against `pw_tobs_A.rsf`, its $-1$ read as zero. This needs
  Wendian.

## 7. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
                Mheatmap_dispersion.c, a maintainer's program; the
                zero-crossing candidates after Ekstrom, Abers and Webb
                (2009), Geophysical Research Letters 36(18):L18301,
                doi:10.1029/2009GL039131.

The program is the maintainer's own (the audit's Kilauea_ambient
section, verdict A under rule 4, on his statement); it has no
author or licence line, uses the Madagascar API for its files and
nothing else, and the tool replaces those calls with libgb's.
`Mheatmap_dispersion.c` was read in full, with all of
`Mbessel_disp.c` but its FFT and filter routines for the layout of
what it reads, `DELIVERABLES/SConstruct` and
`par.txt` for the delivered parameters, and REV1's `c1_common.py`
for the check above. The zeros of `spacing=zeros` are found by a
scan and bisection on libm's `j0`, `j1` and `jn`, as
`seislib_pick.j02_zeros` finds them in python.

## 8. Decisions taken here, and what is flagged

- **D1, binary32.** The program's arithmetic is kept in single
  precision, in its order of operations, so that its picks are
  reproduced to rounding and `pick=draw` draws the cells it drew.
  The nearest same-branch dot is found outward in frequency order
  rather than by the program's search over every dot of the branch;
  the minimum is the same.
- **D2, zero where there is no pick.** The program wrote $-1$;
  `raytomo` reads zero as no pick, and every pick is positive
  (`vmin=` must be).
- **D3, the reference mode follows the input.** `curves=` or `ref=`
  in place of the program's `hvsr=`, whose name fits method B and
  not method E. The defaults that depend on the mode are the
  program's: `priorup=`, `priordn=`, `hwup=`, `hwdn=` and
  `slopetol=` are 0.15, 0.5, 300, 2000 and 25 with `curves=`, and
  2, 1, 800, 300 and 0 with `ref=`.
- **D4, passes in both modes.** The program's documentation says
  `niter=` serves `hvsr=n` only; its code iterates in both, and so
  does the tool.
- **D5, refusals and what is dropped.** A dot that is not finite
  entered the program's map and spread through it; it is dropped and
  counted. `nf=` and `nc=` below 2, `vmin=` not positive, curves of
  the wrong shape, and a pair table that does not match the dots are
  refused, where the program read on.
- **D6, the branch spacing.** Flagged. `cheight=` scales the
  distance to the neighbouring branches, which the program estimates
  as $f r / b$ and $f r / (b + 2)$. Its dots lie at $2\pi f r / z_{b+1}$,
  so the estimate comes to about $c/2$ from the second
  branch on, against a true spacing of about $c/(b + 0.75)$: 2.3
  times too wide at $b = 4$ and 8 times at $b = 16$. At the delivered
  `cheight=0.3` each kernel then reaches over its neighbours from
  about $b = 6$, where long pairs and high frequencies lie, and the
  comb is smeared toward low velocity, where it is densest. On the
  comb of sect. 6, under `spacing=program` 4 percent of the picks
  fall within 5 percent of the truth (7 percent for the null), and
  the median picks from 0.9 to 2.4 Hz sit at 596 to 609 m/s, on the
  `reflo=` floor of 600, against a truth of 856 to 716. Under
  `spacing=zeros` 42 percent fall within 5 percent (19 for the
  null), the median picks are 849, 739 and 733 m/s at 0.9, 1.4 and
  1.9 Hz against 856, 773 and 735, and the null's fall to the
  floor. We tentatively conclude that the estimate contributes to
  the delivered picks following the prior; a single noise-free comb
  cannot say how much, and the quality stays near zero under both
  (0.008 and 0.022), the comb being a comb. The default reproduces
  the program; whether `spacing=zeros` becomes the default, and
  whether H15 is rerun with it on Wendian, is the maintainer's call.
- **D7, method E as delivered.** Flagged. `DELIVERABLES/SConstruct`
  passes `pri_up=` and `pri_dn=` to method E, and the program reads
  `prior_up=` and `prior_dn=`, so E ran with the `hvsr=y` defaults
  of 2 and 1 rather than the 1.20 and 0.80 of `par.txt`. To rerun E
  as delivered, pass `priorup=2 priordn=1`; to run it as intended,
  `priorup=1.2 priordn=0.8`.
- **D8, names.** gabbro's spellings, no underscores: `nf=`
  (`nfrq=`), `fwidth=` (`filt_width=`), `cheight=` (`filt_height=`),
  `vmin=` and `vmax=` (`vmin_abs=`, `vmax_abs=`), `priorup=` and
  `priordn=` (`prior_up=`, `prior_dn=`), `hwup=` and `hwdn=`,
  `slopetol=`, `refwt=`, `reflo=`, `refhi=`, `pick=max|draw`
  (`pick_mode=0|1`), `qout=` (`wt_out=`), `pairout=` (`geom_out=`);
  `p95wt=`, `niter=`, `ireal=` and `seed=` unchanged.
- **D9, a reference in km/s.** The program read a `ref=` peaking
  below 50 as km/s; the tool does too, and says so on stderr.
  Flagged: a refusal, or a `refunit=`, instead of a guess.
- **D10, the pair tables.** Both layouts are read, so the dots made
  on Wendian need no conversion. With three rows the master is
  $i_3$, the index on the correlation's master axis; the program's
  `geom_out=` listed $i_2$ first, which a straight ray does not
  notice.
- **D11, the program's arithmetic in `zerocross`.** Its binary32
  transform with twiddles by recurrence, its filter and its envelope
  are kept, so that its dots are reproduced to the bit (sect. 9.4).
  The recurrence loses accuracy as the transform grows, about the
  length times the binary32 epsilon in the twiddles; libgb's
  transform would be more accurate and would move crossings by about
  that much. Flagged with D13.
- **D12, the pair order and the trace.** The program's: master $i_3$
  and the receivers $i_2$ below it, the trace read from $i_3$'s slab,
  so that the dots line up with the delivered ones; `ftan` takes the
  other order. The masters are read one slab at a time, where the
  program read the volume whole ($n_2^2 n_1$ floats).
- **D13, the ratio.** Flagged. The program's narrowband filter
  multiplies by $\cos\phi k$ only, filters, and multiplies by
  $2\cos \phi k$: an in-phase demodulation, which keeps $|\cos\theta|$ of a
  wave of phase $\theta$ against the reference at zero lag and drops
  the quadrature part. A tone burst at the centre frequency keeps its
  full envelope at $\theta = 0$ and none at $90$ degrees. At a zero
  crossing of the real part the in-phase content summed over the
  trace is zero by definition (up to the halved zero-lag sample), so
  the gate runs on what is left of it. On the comb of sect. 9.4 (128 crossings, two per cent noise),
  the program's ratio against the same ratio with an in-phase and
  quadrature demodulation has a median of 0.57, a tenth percentile of
  0.16 and a ninetieth of 3.02, and 44 percent of the crossings fall
  below half. The noise is the filtered trace's first samples, those
  before $r/5000$ s less five and at least two: two for every pair
  shorter than $40\thinspace 000\thinspace\Delta t$ metres (4 km at the Kilauea 0.1 s),
  at the zero lag, where the folded trace holds the spike that
  `t0mute=` mutes and where the filter, about $1/(0.15 f)$ s long,
  spreads what lies near it. The tool keeps both to reproduce the
  dots; a quadrature demodulation and a noise window clear of zero
  lag are the maintainer's call.
- **D14, the kernel from a named block.** ZZ is read with `j0`, RR and
  TT with `dj1`, ZR and RZ with `j1` (the delivered build's map), and
  another `kernel=` for a named block is refused; RT, TR, ZT and TZ
  are refused, as `pickdisp` refuses them (ADR 0072). A block given
  by index that the list names is held to the same map, and a list
  with another count of names than the volume has blocks is refused
  (issue #368, ADR 0072 as amended 2026-12-04). ZR and RZ come
  in here, where `pickdisp` defers them: every crossing is matched to
  every zero, so the sign of $J_1$ never enters (ADR 0072 decision 6,
  ADR 0073).
- **D15, refusals and drops.** Pairs at zero separation are dropped
  and counted (the program kept them, with zero velocities); `fmax=`
  at or above the Nyquist frequency is refused (the program clipped
  it); `ncross=` and `nbranch=` above 256 are refused (it capped them
  silently). A fold that does not match the kernel is said on stderr,
  as the program said it.
- **D16, not ported.** The program's `automode=y`, a simulated
  annealing over offsets drawn with the C library's `rand()`, whose
  sequence differs between C libraries, so its curves would differ
  between Linux and macOS; the delivered chain did not use it. Its
  `verbose=` was reserved and did nothing.
- **D17, names and units.** `recs=` in metres (the program's `geom=`
  in km), `dmin=` and `dmax=` in metres (`rmin=`, `rmax=` in km),
  `ncross=` (`nzeros=`), `nbranch=` (`nbranches=`), `smin=`
  (`snr_min=`), `pad=` (`nfft=`), `slopemax=` (`slope_max=`), and the
  outputs `curvesout=` (its `out=`), `maskout=`, `pairout=` (its
  three-row `pairs=` becomes the six-row table) and `gvelout=`; the
  dots are the primary output. The mask is written as float.
  `slopemax=0`, the default, admits no rising step, as the program's
  code does; its documentation called zero "disabled".
- **D18, the layouts `ref=` refuses** (2026-12-04, issue #369). The
  rows of `ref=` are told apart by their count alone, as the program
  did, and no gabbro tool writes the HVSR envelope of three or more
  rows they serve (`hvsr_env` is deferred, gabbro-passive
  `hvsr-v1.md` D3); so the header decides what is not an envelope.
  The picks of `pickdisp`, `ftan` and this tool, and `qout=`, label
  axis 2 `Pair`: rows that are pairs are never an envelope's
  statistics, so two or more of them are refused, and one is still
  read as the curve it is. A reference built for `pickdisp` or `ftan`
  is $n_1 = 2$ (frequency, velocity) on an axis no tool labels in Hz,
  and every curve on frequency that a gabbro tool writes carries
  `unit1=Hz`; so $n_1 = 2$ is refused unless axis 1 is in Hz, and a
  hand-made curve on two frequencies passes once `put unit1=Hz` says
  what it is. Exactly two rows were read as the first and named in
  no layout; no tool writes them, and taking the first would drop the
  second unseen, so they are refused rather than documented. A curve
  of one row, and an envelope of three or more rows whose axis 2 is
  not `Pair`, are read as before, to the byte. A stack of `pickpanel`
  curves (axis 2 the panels' axis, under its own label) is not caught
  by this.

## 9. The dots producer, `zerocross`, pinned

This section pins `zerocross`, the port of `Mbessel_disp.c`.

### 9.1 Interface

The input is a correlation volume as `xcorr domain=time` writes it:
lag on axis 1 (the zero lag at $-o_1/d_1$ when $o_1 < 0$, else the
first sample; a zero lag past the axis is refused, as `ftan` refuses
it, where it was taken as the last sample: 2026-12-27 22:44 MST, issue #683), receivers on axis 2, masters on axis 3 with $n_3 = n_2$,
blocks on axis 4, `block=` by name or index as `ftan` takes
it. `recs=` is the stations in metres. Every pair with `dmin=`
$\le r \le$ `dmax=` is taken in the program's order (D12). The output is
the dots of sect. 2, with `kernel=` in the header for `pickheatmap
spacing=zeros`; `curvesout=`, `maskout=`, `pairout=` and `gvelout=`
are the program's other outputs in gabbro's layouts (D17). Every
output opens before the work.

*Added 2026-12-29 23:18 MST, on the maintainer's instruction of 2026-12-29 ("fix the
five noticed issues").* The crossings are computed in binary32, so
a pair's separation $r$, a double from a double `recs=`, is held as a
float there; one past the largest float, or a hypot past the largest
double, which `dmax=` at its default does not leave out, was inf there,
and every velocity of its crossings inf. Such a pair within `dmin=` to
`dmax=` is refused, before any output opens, in one line, the stations
named in the order of the pair ($i_2 < i_3$):

    zerocross: stations 0 and 2 of recs= are farther apart than the largest float, about 3.4e38 m, in which the crossings are computed: recs= holds x and y in metres, and dmax= leaves out longer pairs (recs= in the manual)

A pair that `dmax=` leaves out is not refused.

*Added 2026-12-29 23:42 MST, on the maintainer's instruction of 2026-12-29 ("fix the
five noticed issues").* A pair just under the largest float still
wrote inf velocities: a dot's velocity is $\omega r / z_g$ and the
group velocity $r / (k\,\Delta t)$, both in binary32, and $\omega r$
or $r/\Delta t$ passed the largest float first (a pair $10^{38}$ m
apart under `smin=0` gave every dot inf). The bound is now on the
double $r$ in the first pass over the pairs: $r$, $2\pi\,$`fmax=`$\,r$
and $r/d_1$ must each be at most half the largest float, a margin so
that the float rounding of $\omega$, $r$ and $\Delta t$ cannot pass it.
`fmax=` below Nyquist and $d_1$ in binary32's normal range are refused
before that pass. The line above becomes:

    zerocross: stations 0 and 2 of recs= are too far apart for velocities in float: their distance r must keep r, 2 pi fmax= r and r over d1 below half the largest float, about 1.7e38, or a velocity of the pair is inf; recs= holds x and y in metres, and dmax= leaves out longer pairs (recs= in the manual)

### 9.2 One pair, pinned

1. **The trace.** From the zero lag, the causal samples
   $y_k = \tfrac12 (x_{t_0 + k} + s\thinspace x_{t_0 - k})$ with $s = 1$
   (`fold=even`), $-1$ (`odd`), or $y_k = x_{t_0 + k}$ (`none`),
   zero padded to `pad=`, a power of 2 (default four times $n_1$'s).
   `t0mute=` $m$ zeroes $y_0 \ldots y_{m-1}$ and multiplies $y_k$,
   $m \le k < 2m$, by $\tfrac12 [1 - \cos(\pi (k - m + \tfrac12)/m)]$.
   The ratio sees this trace; the transform sees it with $y_0$ halved
   under `t0half=y`, which removes the $y_0/2$ offset from the real
   part of a folded trace's one-sided transform. A trace holding a
   sample that is not finite is left out: it gives no dot, its pair
   keeps its place with zeros, and stderr counts such traces in
   `ftan`'s words (sect. 3 item 1, issue #681).
2. **The crossings.** Every sign change of the real part (the
   imaginary part under `kernel=j1`) of the forward transform between
   the bins of `fmin=` and `fmax=` (one more at the top), linear
   between the two bins, kept inside `fmin=` to `fmax=`.
3. **The ratio** at a crossing $f_c$: the trace filtered about $f_c$
   with half-width $0.15 f_c$ (sect. 9.3), its envelope by the
   analytic signal on the next power of 2, the envelope's peak between
   $r/5000$ and $\min(r/200, 0.95\thinspace t_{max})$ s over the rms of the
   filtered samples before $r/5000$ s less five samples, at least two
   (D13). A window that starts past the end of the trace holds no
   peak, so the ratio is 0 and the rms is of the samples there are;
   the program read past its buffers there (2026-12-27 22:44 MST, issue #655). A crossing below `smin=` is dropped; `smin=0` computes no
   ratio. The peak's time $t_p$ gives `gvelout=` its $U = r/t_p$.
4. **The dots.** A crossing kept at $f$ gives $c = 2\pi f r / z_g$ on
   every branch $g$, $z_g$ the kernel's $g$-th positive zero
   (`j0` $J_0$, `dj1` $J_0 - J_2$, `j1` $J_1$; sign changes on a grid
   of 0.05 from 0.5, 80 bisections). A dot below `vmin=` (when
   positive) is not kept; each branch keeps its first `ncross=`.
5. **The curves.** For each offset $k$ from `kmin=` to `kmax=`, branch
   $b$ takes its crossing $b + k$; walking the branches upward, a
   point is kept when its frequency exceeds the last kept one's, its
   velocity is at least `vmin=` (when positive), the first is at least
   `v0min=` (when positive), and its slope $\Delta c/\Delta f$ from the
   last kept one does not exceed `slopemax=`. The kept points are
   packed from the first; `maskout=` marks the dropped ones.

### 9.3 The filter

The program's: the trace multiplied by $\cos\phi k$, $\phi = 2\pi f_c\thinspace\Delta t$;
an order-3 Butterworth low-pass at $2\pi\thinspace 0.15 f_c \Delta t$
rad per sample (a first-order and a second-order section by
the pre-warped bilinear transform) run forward and then backward;
multiplied by $2\cos\phi k$ (D13).

### 9.4 Verification

A numpy volume (`test_zerocross`): four stations on a 3 by 4 km
rectangle, every pair's spectrum $A(f)\thinspace K(2\pi f r / c(f))$ with
$A$ a gaussian about 1 Hz, $c(f)$ the comb's curve of sect. 6 and
$K$ the kernel ($J_1$ on an odd trace), 0.05 s on $\pm 20$ s.

- **Z1**: the crossings are the zeros of $J_0(2\pi f r/c(f))$ in 0.1
  to 2 Hz, every one and no other, to 2 mHz (observed: within
  $8 \times 10^{-5}$ Hz).
- **Z2**: every dot is $2\pi f r / z$ on its branch to $10^{-5}$.
- **Z3**: for every pair, one offset from $-6$ to 6 is the curve to
  0.5 percent.
- **Z4**: `pairout=` is the program's order, master $i_3$.
- **Z5, Z6**: `kernel=dj1` and `kernel=j1` (on the odd fold's
  imaginary part) find the zeros of $J_0 - J_2$ and $J_1$ through the
  curve.
- **Z7**: `smin=2` drops crossings of a volume with 30 percent noise
  and says so; the same bytes at one and three threads; `gvelout=`
  inside 200 to 5000 m/s.
- **Z8**: the chain: `pickheatmap spacing=zeros` about the true curve
  picks it back from the dots, 80 percent of its picks within 5
  percent.
- **Z9**: the fold warning, and the refusals: no `recs=`; block RT;
  `kernel=dj1` for a block named ZZ; `fmax=` past Nyquist; `ncross=`
  above 256; `fmin=` above `fmax=`; a zero lag past axis 1 (added
  2026-12-27 22:44 MST, issue #683). Beside it, a pair 100 km apart on a 10 s
  causal trace, whose ratio window starts past the trace, keeps no
  crossing and writes no group velocity (issue #655).
- **Z10** (issue #368, added 2026-12-04): `block=1` where the list
  names RT is refused, and `block=1` where it names RR is refused
  under `kernel=j0`; RR by name, by index, and by index with
  `kernel=dj1` on a volume with no list give Z5's bytes; a list of
  two names over one block, as `window n4=1` leaves it, is refused
  for the default block and for `block=RR`. Added 2026-12-05,
  issue #270: a volume whose only block is `self` reads with no
  `block=` in the bytes of `block=self` and `block=0`, and
  `block=ZZ` is refused there as before; two blocks named NN and EE
  are refused with no `block=` in a line that ends with the values
  to give; a lone RR block with no `block=` gives Z5's bytes, and
  `kernel=j0` is refused for it.

By hand, the program itself: the maintainer's repository carries
`DELIVERABLES/src/bessel_disp.c`, the same program moved onto libgb
by his `gblib/gbpar.h` with its numerics untouched. Built against
gabbro's libgb (with one fix for the check: its boolean parameters
are passed as `bool *` to a parser that writes an `int`), it was run
beside `zerocross` on the volume above with 2 to 30 percent noise,
`kernel=j0`, `dj1` and `j1`, folds even, odd and none, `t0half=` and
`t0mute=` 0 to 2, `smin=2`, offsets $-3$ to 3: the dots, curves, mask
and group velocities agreed to the bit in all five runs.

- **Z10, not run here**: the Kilauea ZZ cube with the delivered band
  parameters against `owills/ANT_HVSR/*_bd_*`, which needs Wendian.

### 9.5 Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
                Mbessel_disp.c, a maintainer's program; the zero
                crossings matched to the kernel's zeros after Ekstrom,
                Abers and Webb (2009), Geophysical Research Letters
                36(18):L18301, doi:10.1029/2009GL039131; the kernels
                after Aki (1957), Bull. Earthq. Res. Inst. 35:415-456.

`Mbessel_disp.c` was read in full. Its header says "Author: generated
for Madagascar project", credits the `kernel=` and `fold=`
generalisation to the maintainer, and carries "License: GNU GPL v2
(Madagascar standard)". The maintainer stated on 2026-11-15 that it
is his; as its author he may license it again under Apache-2.0 (ADR
0067), and on 2026-11-17 he said so in so many words: "Yes,
relicense" (audit, the Kilauea_ambient section). It uses the Madagascar API for its files and
nothing else (its transform, filter, envelope and zeros are its own),
and the tool replaces those calls with libgb's.
