# Zero-crossing dots and the heatmap picker: spec, v1

Updated 2026-11-15 13:53 MST

**Status: proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the pickers of the 2023 Kilauea work.
It specifies the heatmap picker `pickheatmap` (sect. 3 and 4), which
lands in its own draft pull request with this spec, as
`ftan-eikonal-v1.md` did, so that the approval ADR 0068 asks for
before code is given in the maintainer's review of that request.
The producer of the dots it reads follows in the next change and
adds its section here. ADR 0073 (proposed) is the decision that lets
the maintainer's own pickers in, where surface-wave D3 and ADR 0055
had left this one out as unpublished. Sect. 8 lists what the review
rules on.

## 1. What is ported, and where it lands

This section states what is ported and why it lands where it does.
The delivered Kilauea chain picked phase velocities in two programs
of the maintainer's (`Kilauea_ambient/DELIVERABLES/src/`, read on
2026-11-15 at `f868090`). `Mbessel_disp.c` finds, per pair, every
zero crossing of the real part of the cross-spectrum and matches
each to every zero of the kernel, so that each crossing gives one
candidate velocity per branch, $c = 2\pi f r / z_{b+1}$; it writes
these candidates, the 'dots', and the 'diagonal-offset' curves that
pair the $i$-th crossing with the $(i + k)$-th zero, after Ekstrom,
Abers and Webb (2009). `Mheatmap_dispersion.c` turns the dots of
each pair into a map of frequency by velocity and picks one curve
from it, guided by a reference curve. The maintainer's statement of
2026-11-15 ("Mbessel_disp.c and Mheatmap_dispersion.c are mine")
clears both under rule 4 of the audit
(`docs/design/cwp-cteam-audit.md`, the Kilauea_ambient section).

- `pickheatmap` (this change): the heatmap and its pick, with both
  of the program's reference modes, its random draws, and its
  per-pick quality.
- the dots producer (next change): `Mbessel_disp.c`'s crossings,
  dots and curves. Its header carries a GPL v2 line, so that change
  waits on the maintainer's relicensing statement (audit, the
  Kilauea_ambient section).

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
percentile) blended with weight `p95wt=` times $1 - (f -
f_{min})/(f_{max} - f_{min})$, clipped to $[0, 1]$, on the fourth. A
curve whose largest value is below 50 is read as km/s, and stderr
says so (D9).

**Outputs**: the picks, phase velocity in m/s, frequency on axis 1
($n_f$ from `fmin=` to `fmax=`), pairs on axis 2, zero where there
is no pick (D2), the layout `raytomo` reads; `qout=`, the quality
of each pick in the same layout; `refout=`, the reference of the
last pass; `pairout=`, the six-row pair table. Every output opens
before the work, so a bad name costs nothing.

## 3. The heatmap and its pick, pinned

This section pins one pair's map and pick; all of it is binary32,
in the program's order of operations (D1). Let the pick frequencies
be $f_i = f_{min} + i\,\Delta f$, $i < n_f$, and the map's
velocities $c_j = c_{min} + j\,\Delta c$, $j < n_c$.

1. **The dots.** Every dot with $f > 0$ and $v_{min} \le c \le
   v_{max}$, taken branch by branch and crossing by crossing; a dot
   that is not finite is dropped and counted (D5). A pair with fewer
   than four dots, or at zero separation, has no pick.
2. **The weights.** Each dot weighs $1/N_b$, $N_b$ the dots of its
   branch.
3. **The kernel.** A dot at $(f_0, c_0)$ on branch $b$ adds $w
   \cos(\pi u/2) \cos(\pi v/2)$ where $u^2 + v^2 < 1$, with $u = (f_i
   - f_0)/\sigma_f$ and $v = (c_j - c_0)/\sigma_c$. $\sigma_f$ is
   `fwidth=` times the distance in frequency to the nearest other
   dot of the branch more than $10^{-6}$ Hz away (0.05 Hz when there
   is none). $\sigma_c$ is `cheight=` times the mean distance in
   velocity to the neighbouring branches' velocities $c_a$ (branch
   $b - 1$) and $c_u$ (branch $b + 1$), either alone when the other
   is missing, and $5\,\Delta c$ when both are. A neighbour exists
   when $b > 0$ (for $c_a$) or $b < n_b - 1$ (for $c_u$) and lies
   inside $c_a \le v_{max}$, $c_u \ge v_{min}$. Under
   `spacing=program` (the default) $c_a = f_0 r / b$ and $c_u = f_0
   r/(b + 2)$, the program's estimate; under `spacing=zeros`, $c_a =
   2\pi f_0 r / z_b$ and $c_u = 2\pi f_0 r / z_{b+2}$ (D6).
4. **The prior.** When `priorup=` and `priordn=` are both positive,
   $w$ is multiplied by $\exp(-\tfrac12 [(c_0 - R)/(s R + 1)]^2)$,
   $R$ the reference at $f_0$ (linear between the pick frequencies,
   the end values beyond), $s$ `priorup=` when $c_0 \ge R$ and
   `priordn=` below.
5. **The pick**, frequency by frequency upward. The prediction is
   $R_i$ until the first pick and then $\omega R_i + (1 - \omega)
   c_{last}$, $\omega$ `refwt=`. The window is `hwdn=` below and
   `hwup=` above it, never below `reflo=`; only values above a tenth
   of the map's maximum count. `pick=max` takes the window's largest
   value and refines it by the parabola through its neighbours;
   `pick=draw` draws a cell with probability in proportion to its
   value and a velocity uniformly inside it, by the program's stream
   (item 7). A pick more than `slopetol=` above $c_{last}$ is
   skipped; one inside $[v_{min}, v_{max}]$ is kept and becomes
   $c_{last}$.
6. **The quality** (`qout=`). On the map without the prior, $q = 1
   - h_2/h_1$, clipped to $[0, 1]$, where $h_1$ is the largest value
   within $0.4\,c^2/(2 f r)$ of the pick, the spacing of a comb of
   equal ridges, and $h_2$ the largest outside it. Zero means another
   ridge of the comb is as strong, and the prior chose.
7. **The stream.** Per pair $p$, pass $t$, realization `ireal=` and
   `seed=`, the state is $m(p \oplus m(t \oplus m(\mathrm{ireal}
   \oplus m(\mathrm{seed}))))$ with the program's 32-bit hash $m$,
   then xorshift32 with uniform deviates from the top 24 bits. A run
   therefore repeats exactly, and the bytes do not depend on the
   thread count.

## 4. The reference, pinned

This section pins the curve the prior and the window follow.

1. **`curves=`, the Q-score seed.** Of each pair's diagonal-offset
   curves, the one with the largest $Q = 0.4 L + 0.3 B + 0.3 S$:
   $L$ the fraction of its points present, $B$ its band over
   `fmax=` minus `fmin=`, clipped to $[0, 1]$, and $S = 1/(1 +
   \overline{|dc/df|})$; it is interpolated linearly onto the pick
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
crossing of $J_0(2\pi f r / c(f))$ for $c(f) = 700 + 600\,e^{-1.5 f}$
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
  without `recs=`; an unknown `pick=`. A refusal leaves nothing.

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
  as $f r / b$ and $f r / (b + 2)$. Its dots lie at $2\pi f r /
  z_{b+1}$, so the estimate comes to about $c/2$ from the second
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
