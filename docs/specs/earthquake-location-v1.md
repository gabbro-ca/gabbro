# Earthquake location in a 3D model: spec, v1

Updated 2026-11-30 22:40 MST

**Changed 2026-11-30 22:40 MST: the rows of the double difference given.**
`ddreloc` takes `pairs=`, the rows as a table of pick indices, in
place of finding them (sect. 5 item 6), and `pairsout=`, where it
writes the rows it used. The matched-filter detections of the Kilauea
relocation are tied to their template events and to each other by
cross-correlation times, rows that no distance rule finds; their
caller builds those rows and adds them to the catalogue's, which
`pairsout=` writes. Without the options nothing changes.

**Changed 2026-11-30 22:33 MST: the bootstrap of the arrivals.** Sect. 7 left
it out of scope; the Kilauea relocation of record quotes its errors
(Aaron 2026-11-30: the relocation is adopted through gabbro, its
dependents with it). `hypoloc` and `ddreloc` take `boot=`, a seed:
each event's picks are drawn with replacement under it (sect. 4 item
7) and every pick is weighed by its count, a row of the double
difference by the root of its two counts (sect. 5 item 5).
`ddreloc` takes `pairhypo=`, the positions the pairs are found from,
so that the replicates keep the pairs of the full-data run. Without
the two options both tools are as before, bit for bit. D12 records
where the source's bootstrap differs and why this one does not follow
it.

**Changed 2026-11-29 22:43 MST, issue #81: the vertical derivative
next to the ground surface.** With the defaults (`h=50`, `below=25`)
an event that started at the ground surface, or was pushed to the
ground limit in the first iterations, never left the limit. On the
limit the upper point of the central vertical difference is 25 m up
in the air, where sect. 3 item 6 makes the time grow upward at the
ground's slowness: at the start of the issue's first case, on a 100 m
grid, the derivative with elevation came out +4.7 to +7.7 ms per
100 m at the twelve stations where the exact one is -0.5 to -2.4, the
step pointed up, and it was cut at the limit; the one-sided
difference gives -4.8 to -0.9. The maintainer's ruling: use the
published. The constants stay the defaults (D7) and the derivative
changes: where the upper point of the vertical difference would be
above the ground surface, `hypoloc` now takes the derivative from the
event's point and the point `h=` below it (sect. 4 item 1). `ddreloc`
keeps the central difference everywhere (sect. 5 item 3). An event
that never comes within `h=` of the surface is located as before, bit
for bit. D10 records how that was checked, how the form was chosen
and what it does not mend.

**Changed 2026-11-29 22:43 MST, issue #83: on cells that are not cubic
the start looks past the neighbour along a finer axis.** The start
froze a node next to the level at the distance built from the
crossings between it and its six neighbours alone. With unequal
spacings the crossing along a finer axis lies more than one of its
spacings away and went unseen, the distance came from the coarser
axes alone, too long by up to the largest spacing, and a frozen node
is never updated. On the constant model of L1, cutting the depth
spacing from 50 m to 10 m raised the largest error over L1's region
from 4.54 ms to 8.34 ms and the mean from +1.10 to +3.53 ms. Now a
finer axis is walked to the first change of sign and the crossing
placed linearly in the cell that brackets it (sect. 3 item 5). Those
cells give 1.57 ms, mean +0.49; cells of (50, 10, 50) m give 4.44 ms
where they gave 8.34; L1's gradient gives 2.48 and 2.74 ms on the two
where it gave 10.31 and 10.66; and (20, 100, 100) m give 9.39 ms where
they gave 19.58, against 11.08 ms on cubic cells of 100 m. An axis of
the largest spacing still looks one node, so on cubic cells nothing
is walked and the field is the same to the bit: checked on the inputs
of L1 to L6 and L10, of the tool's example and smoke check, and of
`examples/earthquake_location`. Walking each axis no further than the
largest spacing, the reach the coarsest axis has, was tried first and
not taken: it gave 2.44 ms on the (10, 50, 50) m cells but 12.67 ms
on (20, 100, 100) m, past the cubic 11.08, since it is the cubic
rule sampled more densely. What is still missed is a crossing past
the neighbour on the coarsest axis, as on cubic cells: (100, 20, 100)
m give 11.48 ms against that 11.08, and on two levels with the
default box (20, 100, 100) m give 6.07 ms against 4.23. L11 (sect. 6)
is the test.

**Changed 2026-11-29 22:34 MST, issue #80: ground above the
near-field box no longer starts a false level.** With two levels,
$t_c$ came from the box's sides and bottom alone and every coarse node
outside the box held $\phi = 1$. Where the isochron reached ground
above the box's top, a node inside the level had a node above it
without a time, the change of sign between the two was taken for the
level, and all the ground above started from $t_c$: a station 150 m
deep in 3000 m/s read 0.1649 s at the node 150 m above it, where
$R/v$ is 0.0500 s, and a surface station 150 m from a wall 300 m high
was up to 64.3 ms late on the plateau. Now the first coarse layer
above the box's top holds the box's time continued up to it, and
$t_c$ comes no later than the earliest of those times (sect. 3 item
4). The buried station reads 0.0496 s at that node and every node of
its cube is within 4.0 ms; the plateau is within 8.6 ms with the
default box, and within 5.8 ms with `boxup=40` as before. The level
is then smaller than the box allows at its sides, so the box holds
less of the near field; a box that reaches the air above the ground
the level meets (`boxup=`) keeps all of it. Where no ground node of
that layer lies over ground inside the box, which is every case with
nothing but air above the box, the rule is the old one and the field
is the same to the bit: checked on the inputs of L1 to L6, of the
tool's example and smoke check, and of `examples/earthquake_location`.
It is also the same where such nodes exist but the old level reached
neither them nor a node under them (five of the sixteen stations of
`examples/earthquake_location` with `fine=10`). The plainer change,
to count the box's top face with its sides and bottom, was tried and
not taken: it moves the level wherever the top face holds ground, a
false level or not (of those sixteen stations, five whose field
already equalled that of a box holding the hill, `boxup=60`, moved by
up to 20.7 ms), and it left the node above the buried station 9.8 ms
late, since the node above the level still had no time. L10 (sect. 6)
is the test.

**Status: proposed.** Written by the agent on the maintainer's
instruction of 2026-11-16 (his rulings of 15:49 MST: build the
body-wave location code, 3D eikonal travel times, multi-start
absolute and double-difference location, in gabbro). The spec lands
in the same draft pull request as the three tools it specifies, so
the approval ADR 0068 asks for before any code is given in the
maintainer's review of that request; sect. 8 lists what it rules on.

## 1. Three tools, and where they land

The 2023 Kilauea work located the earthquakes of the 7 June swarm in
O'Connell's 3D P model and a phase-only S model with the
maintainer's REV3 `r3_reloc` programs (`tt_lib.py`, `make_tt.py`,
`loc_lib.py`, read in full on 2026-11-16) and the multi-start rule of
his MTUQ script `reloc_multistart.py`. This spec makes them three
tools:

- `ttfield` (C): the first-arrival time from each station to every
  node of a velocity cube with topography, by fast marching through
  the ground with the air masked.
- `hypoloc` (python seam): absolute locations of every event at once
  by weighted Gauss-Newton in those fields, from one start or several.
- `ddreloc` (python seam): double-difference relocation from the
  absolute locations, on the differences of the catalogue's picks.

All three land in the core, CPU only (ADR 0014, 0015). `ttfield` is
C because the march is a loop over tens of millions of nodes per
station. `hypoloc` and `ddreloc` take the seam (ADR 0046): they are a
translation whose value is in staying close to its source, numpy
only; the source's scipy calls (a sparse product and a sparse LU) are
replaced (D5).

## 2. Interface

**The frame.** Every position is in the velocity cube's frame: x and
y in metres on its axes 2 and 3, depth in metres, positive down, on
its axis 1. The tables are float32, so coordinates are kept local:
a UTM northing of $2.1 \times 10^6$ m holds only to 0.25 m (D1).

**`ttfield`**: the input is the velocity in m/s, n1 = depth, n2 = x,
n3 = y, every spacing positive. `stations=` must be given: float,
n1 = 3 (x, y, depth), n2 = stations. `air=` (0), `order=` (2),
`r0=` (10), `fine=` (0, off), `boxh=` (50), `boxup=` (10),
`boxdown=` (60), `r0f=` (3), `frac=` (0.8), `step=` (1), `mem=`.
Output: float, axes 1 to 3 of the cube sampled every `step=` nodes,
the station on axis 4, seconds.

**`hypoloc`**: the input is the picks, named: float, n1 = 5 (event,
station, phase 0 P or 1 S, travel time in s after the event's
catalogue origin time, uncertainty in s). `ttp=`, `ground=` (the
cube, for its surface) and `hypo=` (n1 at least 3: x, y, depth of
each event's start) must be given; `tts=` or `vpvs=`; `zstarts=`
(none), `catalog=` (y), `tol=` (0.002 s), `maxiter=` (20),
`steptol=` (5 m), `rwfrom=` (3), `biweight=` (4.685), `madfloor=`
(0.1), `below=` (25 m), `maxstep=` (500 m), `h=` (50 m), `air=`
(0), `residout=`, `boot=` (none, sect. 4 item 7). Output: float, n1 = 13 (x, y, depth, origin shift,
weighted rms, median absolute residual, picks with weight,
iterations, converged, held at the ground, start kept, shallowest and
deepest near-best depth), n2 = events.

**`ddreloc`**: the picks as `hypoloc`; `hypo=` (n1 at least 4: x, y,
depth, origin shift) must be given, with `ttp=` and `ground=`;
`tts=` or `vpvs=`; `maxsep=` (2000 m), `maxngh=` (10), `minlnk=`
(8), `niter=` (10), `cut=` (0.5 s), `iterc6=` (4), `iterc4=` (7),
`c6=` (6), `c4=` (4), `wcon=` (100), `damp=` (0.01), `mindt=`
(8), `densemax=` (6000), and `madfloor=`, `below=`, `maxstep=`,
`h=`, `air=` as `hypoloc`; `boot=` (none) and `pairhypo=` (none:
`hypo=`; n1 at least 3, as many events as `hypo=`), sect. 5 item 5;
`pairs=` (none) and `pairsout=` (none), sect. 5 item 6.
Output: float, n1 = 6 (x, y, depth, origin shift, relocated, rows of
weight), n2 = events; the header keys `ddreloc_rms=` and
`ddreloc_pairs=`, and `hypoloc_boot=` and `ddreloc_boot=` with the
seed of a replicate.

## 3. The travel times, pinned (`ttfield`)

1. **Ground and air.** A node is air when its velocity $v$ is not
   finite or $v \le$ `air=`. The march runs on the ground alone,
   speed $v$; the air is masked.
2. **The slowness for the start.** $s = 1/v$ on the ground; every air
   node of a column takes the slowness of the column's shallowest
   ground node; a column with no ground takes the median slowness of
   the ground. Read trilinearly, each index clipped to
   $[0, n - 1.000001]$.
3. **One level.** For a station at $p$, the radius $r_0$ is `r0=`
   times the largest spacing $d$, or the depth of the shallowest
   ground node of the station's column (the nearest) less the
   station's depth plus $d_1$, whichever is larger. Every ground node
   at $r < r_0 + 2d$ gets the straight-ray time
   $t_\mathrm{in} = \lvert x - p\rvert \cdot \frac{1}{24}\sum_{q=0}^{23} s(p + u_q (x - p))$,
   $u_q = (q + \tfrac12)/24$; the level is
   $t_c = \min t_\mathrm{in}$ over the ground nodes with
   $r_0 \le r < r_0 + d$, and $\phi = t_\mathrm{in} - t_c$ there,
   $\phi = 1$ elsewhere. The march gives the time $T$ from the zero
   level of $\phi$; the field is $T + t_c$, and $t_\mathrm{in}$ where
   $t_\mathrm{in} < t_c$.

   **Noted 2026-11-29 22:46 MST, issue #82: this start is a limit, and it
   stays.** The straight ray takes no account of what lies between
   the station and a node within $r_0$. It crosses air, since item 2
   gives the air the ground's slowness, and it averages a sharp
   change of velocity where the wave would refract. D11 has the
   numbers (a node behind a wall 17.5 ms earlier than any path in the
   ground; 30.1 ms between two fields on one path under a slow layer)
   and what to do where relief or such a change lies within $r_0$ of
   a station: a smaller `r0=`, or the two levels of item 4.
4. **Two levels** (`fine=` $h_f > 0$). A box about the station,
   $x_i = p_x + (-b h_f + i\,h_f)$ for $i \le 2b$ with $b$ = `boxh=`,
   the same in y, and depths from $p_z$ less `boxup=` fine spacings
   down by $h_f$ to $p_z$ plus `boxdown=` of them, samples item 2's
   slowness and the ground indicator trilinearly, ground where the
   indicator is at least one half, and is solved by item 3 with $r_0$
   from `r0f=` and the box's own column. The coarse level is
   $\phi = \tilde t - t_c$ at the coarse ground nodes inside the box
   less $h_f$ on every side, $\tilde t$ the box's time read
   trilinearly (an unreached node of the box read as its latest time).
   Where ground lies above the box, one coarse layer joins them, the
   deepest at or above the box's top less $h_f$: each of its ground
   nodes inside the box's sides less $h_f$ and directly over one of
   those nodes takes $\tilde t_a$, the box's time read at the node,
   or read at the top face under it plus its height above that face
   at its own slowness, and $\phi = \tilde t_a - t_c$.
   $t_c$ is `frac=` times the earliest box time on its sides and
   bottom, or the earliest $\tilde t_a$ if that is earlier, so that
   no node inside the level has ground above it without a time (#80).
   The field is the coarse march plus $t_c$, and $\phi + t_c$ where
   $\phi < 0$.
5. **The march.** Fast marching (Sethian 1996) with `order=2`'s
   second-order upwind stencil (Sethian 1999), the axes visited
   depth, y, x. The start freezes every node next to a sign change of
   $\phi$ at the distance $1/\sqrt{\sum_k \delta_k^{-2}}$, with
   $\delta_k$ the nearest crossing on axis $k$, divided by the node's
   speed, and a node where $\phi = 0$ at zero. A crossing is counted
   between the node and a neighbour of the other sign,
   $\delta_k = h_k \phi_i/(\phi_i - \phi_n)$. On an axis whose
   spacing is less than the largest of the three, a node that is
   being frozen is also walked from, each way, to the first node $m$
   steps along whose sign is the other, the crossing placed linearly
   in the cell that brackets it,
   $\delta_k = h_k (m - 1) + h_k \phi_{m-1}/(\phi_{m-1} - \phi_m)$;
   a walk ends without a crossing at the grid's edge or at air, and
   on cubic cells no axis is walked (#83). An axis without a crossing
   is left out of the sum. Both sides of the level are marched in one
   heap with unsigned times. Along an axis, the earlier frozen
   neighbour $n$
   gives the first-order term; the node two steps beyond it gives the
   second-order one when it is frozen and no later than $n$ (its time
   negated when it lies across the level from $n$ or from the node);
   a second-order value found on one side is kept when the other
   side's neighbour is earlier (D2). When a node freezes, its six
   neighbours are updated, and so are the nodes two steps from it
   that are on the front. An update whose discriminant is not
   positive falls back to first order (D3).
6. **The air filled.** Every air node above a column's shallowest
   ground node takes that node's time plus the height between them at
   its slowness. Any other node without a time takes the field's
   largest time, and stderr counts them (D4).

## 4. The absolute locations, pinned (`hypoloc`)

1. **The interpolant.** Times are read trilinearly from the fields
   as in sect. 3 item 2; the gradient by central differences of `h=`
   metres on the interpolant, $(T(u + h) - T(u - h))/(2h)$ along each
   axis $u$, with one exception. Where the upper point of the vertical
   difference would be above the ground surface, that is where the
   event's depth $z$ less $h$ is less than the depth $z_s$ of the
   shallowest ground node of its column (the nearest, the surface of
   item 3's limit), the derivative with depth is one-sided, from the
   event's own point and the point `h=` below it:
   $(T(z + h) - T(z))/h$ (#81, D10). The horizontal differences are
   central everywhere. S times are `tts=`'s, or `vpvs=` times P.
2. **The unknowns** are each event's position and origin shift; the
   residual of pick $k$ is $r_k = t_k - T_k(x) - \tau$, its weight
   $w_k = 1/\sigma_k$.
3. **The step.** Weighted Gauss-Newton on all events at once: the
   $4 \times 4$ normal equations of each event, the position columns
   in s/km, damped by $10^{-12}$ of their trace (and $10^{-30}$). A step
   longer than `maxstep=` is shortened to it; a step that would cross
   the ground surface less `below=` is shortened along itself, and an
   event already on that limit keeps its horizontal and time step; a
   step that raises the event's weighted misfit is halved, at most
   five times. After the step, an event above the limit is put on it.
4. **The reweighting.** From iteration `rwfrom=`, the weights are
   $w_k\,B(w_k r_k - m_e;\ c\,\max(\mathrm{MAD}_e, \mu))$, $B$ Tukey's
   biweight, $m_e$ and $\mathrm{MAD}_e$ the median and the normalised
   median absolute deviation (1.4826) of the event's weighted
   residuals, $c$ = `biweight=`, $\mu$ = `madfloor=`.
5. **Convergence.** An event has converged when its full step, before
   any cap or halving, is shorter than `steptol=` after iteration
   `rwfrom=`; it then stops moving. The run ends at `maxiter=`.
6. **Several starts.** With `zstarts=`, items 3 to 5 run from each
   depth at the table's x and y, and from the table's own depths
   unless `catalog=n`, last. Each event keeps the start whose
   solution converged with the lowest median absolute residual of
   all its picks (an unconverged one only when none converged), the
   first such in the starts' order; the starts within `tol=` of that
   residual, converged ones only when the kept one converged, bound
   the systematic depth range.
7. **A bootstrap replicate.** With `boot=` $s$, each event's $n_e$
   picks, in the order of the table, are drawn $n_e$ times with
   replacement by numpy's default generator seeded with $s$, the
   events in order, and pick $k$ is counted $m_k$ times (0 when not
   drawn), as $m_k$ copies of the pick: its weight becomes
   $\sqrt{m_k}/\sigma_k$, and the median and the deviation of item 4
   (of $r_k/\sigma_k$) and the residual of item 6 are taken over the
   drawn picks, each $m_k$ times. Run on the picks written out $m_k$
   times each, items 1 to 6 give the same solution (L12).

## 5. The double difference, pinned (`ddreloc`)

1. **The pairs.** In the order of the events, each event takes its
   neighbours by distance up to `maxngh=` within `maxsep=`, skipping
   those that share fewer than `minlnk=` station-phase picks; each
   shared pick is a row, the difference of the two picks, weighed
   $1/\sqrt{\sigma_a^2 + \sigma_b^2}$.
2. **The iterations.** Before `iterc6=`, rows with a residual over
   `cut=` are left out; then the biweight of the weighted residual
   about its median with a cutoff of `c6=` (until `iterc4=`) or
   `c4=` normalised median absolute deviations, floored at
   `madfloor=`. An event with fewer than `mindt=` rows of weight
   leaves the system for that iteration.
3. **The system.** The rows' derivatives in s/km, by central
   differences of `h=` on the interpolant everywhere, without the
   exception of sect. 4 item 1 (D10); four rows of weight `wcon=` times
   the median row weight tying the sum of the changes of the events in
   the system to zero, a damping of `damp=` times the median row
   weight; solved through its normal equations, dense up to
   `densemax=` unknowns, by conjugate gradients to a relative residual
   of $10^{-12}$ above (D5). The tie is a weighted row, not an exact
   constraint (D6).
4. **The steps** are capped and kept below the ground as in sect. 4
   item 3, the origin shift scaled with the position. An event out of
   the system at the end keeps its absolute position and shift.
5. **A bootstrap replicate.** With `boot=` the counts $m$ are those
   of sect. 4 item 7 under the same seed (the same picks give the
   same counts in both tools); the row of picks $a$ and $b$ weighs
   $\sqrt{m_a m_b}/\sqrt{\sigma_a^2 + \sigma_b^2}$, its $m_a m_b$
   copies, and counts $m_a m_b$ times in item 2's median and
   deviation, of its residual over $\sqrt{\sigma_a^2 + \sigma_b^2}$;
   0 leaves it out. With `pairhypo=` item 1 runs on
   those positions in place of `hypo=`'s; `hypo=` stays the start.
   The bootstrap of a relocation is then one `hypoloc` and one
   `ddreloc` per seed, the latter with `pairhypo=` the full-data
   `hypoloc` table; the spread of the replicates is the caller's.
6. **Given rows.** With `pairs=` (float, n1 = 2: pick $a$, pick $b$,
   indices into the picks table) the rows are those, in that order,
   and item 1 is not run (`maxsep=`, `maxngh=`, `minlnk=`,
   `pairhypo=` unused; `pairhypo=` with it is refused). A row's two
   picks must be of two events and of one station and phase; a pair
   is the two events of its rows, counted in `ddreloc_pairs=`. With
   `pairsout=` the rows used, found or given, are written in that
   layout, so the rows of one run can be given to another with rows
   added.

## 6. Verification, the plan this spec is

`tests/tools/test_reference.py`, numpy constructions written from
this spec, and `tests/tools/parity_location.py` for the source:

- **L1, exact times**: a station on a flat ground under masked air,
  a constant 3000 m/s and $v = 2000 + 0.6 h$ m/s, against $R/v$ and
  $\cosh^{-1}(1 + g^2 R^2/(2 v_s v_r))/g$ at 200 points 0.8 to 1.6 km
  away and 0.4 to 1.5 km deep on a 50 m grid, one level and two:
  every time within 5 ms and 2 per cent. (The source's gate held 5 ms
  and 0.3 per cent at 1.5 to 10 km on its grid; the error of the
  march from a station on a masked free surface is largest near it.)
  The air above the station holds the ground's time plus the height
  at its slowness.
- **L2, storage**: `step=4` is every fourth node of the full field.
- **L3, exact recovery**: picks read from the fields at nodes, so a
  node is an exact solution; three events found within 0.5 m and
  0.1 ms from starts 150 m off on each axis, every pick weighed.
- **L4, several starts**: the same with two start depths added; the
  near-best depth range holds the depth within 1 m.
- **L13, given rows** (`test_locpairs`): on the five events of L5
  with 5 ms of noise, the 160 rows `pairsout=` writes, given back
  with `pairs=`, give the same relocation to the bit; the rows
  without the fifth event leave it at its start (6 pairs); a row of
  one event, of two stations or beyond the table, a table of n1 = 3,
  and `pairs=` with `pairhypo=` are refused.
- **L12, the bootstrap** (`test_locboot`): the three events of L3
  with 10 ms of noise and every seventh pick 150 ms late, three starts:
  `hypoloc boot=7` gives, within 1 mm and 1 us and with the same
  start, the solution of the same run on the drawn picks written out
  as often as drawn (counts made in the test from item 7's text), and
  not the full-data one; `ddreloc boot=7` on the exact picks of L5
  gives the planted events within 1 m; with `pairhypo=` moving one
  event 5 km off, that event has no pair and keeps its start (6 pairs
  against 10); a `pairhypo=` of another length and a negative seed
  are refused.
- **L5, the double difference**: five events from starts 40 m off
  with zero mean: every one within 1 m.
- **L6, refusals**: a station over air, a station whose start reaches
  no ground, a missing `stations=`; S picks without `tts=` or
  `vpvs=`; a station beyond the fields; no pair sharing `minlnk=`.
- **L7, parity with the source** (`parity_location.py`, by hand: it
  needs the source tree and scikit-fmm). On a 48 by 44 by 40 cube of
  25 m with a hill, a ridge and noise, three stations off node, one
  level and two: every one of the 253440 stored nodes equal after
  rounding to float32, 2026-11-16. Forty events, 24 stations, 1624
  picks with noise and 4 per cent outliers, six starts: the absolute
  positions within $6.1 \times 10^{-5}$ m (float32 output) and the
  shifts within $1.8 \times 10^{-9}$ s, the same start and convergence
  for all forty, the depth range within $3 \times 10^{-5}$ m; the
  double difference within $6.5 \times 10^{-5}$ m, the same forty
  relocated.
- **L8, real data.** The fields: eight of the 207 stations (rows 0,
  1, 50, 100, 120, 150, 200, 206) on the 25 m Kilauea cube on gpu2,
  2026-11-16, two levels, stored every fourth node, against the
  production fields of `make_tt_c.py` and `make_tt_d.py` (scikit-fmm
  through `tt_lib`), 901120 stored nodes each. P in Vp 135
  (`c135_p`): every node within 0.24 ms, 18 to 95 per cent of them
  equal, 59 updates fell back. S in the phase-only Vs (`p5c_s`, the Vs
  built by the Kilauea flow's own rule): every node within 3.0 ms, at
  most 37 nodes of a station over 1 ms, 4118 updates fell back (D3).
  The positions differ from the production run's by the frame (local
  here, UTM there), which moves the last bits of the near-field box.
  Eight fields of $220 \times 512 \times 512$ nodes took 253 s on 8
  threads, about 250 s a field, as scikit-fmm's 185 s. The
  relocation of the swarm by the Kilauea flow at full size, against
  the production catalogue: not yet run.
- **L9, the ground limit** (#81): the three events of L3 from the x
  and y of its starts, at the ground surface (depth 0) and on the
  limit 25 m under it, with the defaults: every one within 0.5 m and
  0.1 ms, converged (0.03 m and 0.001 ms at most, 2026-11-29; with
  the central difference all three stayed on the limit, 425 to 876 m
  off).
- **L10, ground above the box** (#80, 2026-11-29): a station 150 m
  deep in a cube of 3000 m/s that is all ground, 41 nodes of 50 m a
  side, two levels with the default box, whose top lies 50 m under
  the cube's: every node within 5 ms of $R/v$. It is 3.98 ms at most,
  and 0.0496 s at the node 150 m above the station; before the change
  114.93 ms and 0.1649 s.
- **L11, cells that are not cubic** (#83, 2026-11-29): the constant
  model of L1 with its depth spacing, then its x spacing, at 10 m and
  the other two at 50 m, on one level and on two with the default
  box: the times at L1's 200 points within 5 ms and 2 per cent of
  $R/v$. They are 1.30 and 1.76 ms at most with the depth refined,
  3.76 and 2.08 ms with x; before the change 8.07, 7.87, 8.13 and
  7.02 ms.

## 7. Out of scope, on purpose

The source's `sphere` start, its pykonal solver (GPL-3, never
crossing), the polynomial station corrections of its L14r model, the
cross-correlation differential times of the matched-filter
detections, and every figure and table of the Kilauea reports. Each
can follow as an option of these tools. (The bootstrap of the
arrivals followed on 2026-11-30, sect. 4 item 7.)

## 8. Decisions taken here, and what is flagged

- **D1, the frame.** Depth down on axis 1 and in the tables, where
  the source held elevation up; the tools negate at their edge, so
  the arithmetic is the source's. Coordinates in a local frame,
  because the tables are float32.
- **D2, scikit-fmm's stencil, kept.** Run as a black box, scikit-fmm
  keeps a second-order value found on one side of an axis when the
  other side's neighbour turns out earlier, pairing a first neighbour
  from one side with a second neighbour from the other. That is not
  the textbook stencil; it is what made the Kilauea fields, and the
  tool reproduces it to the bit. **Flagged**: keep it, or take the
  textbook stencil and let the fields differ from the published ones
  by a few milliseconds.
- **D3, a negative discriminant.** scikit-fmm's update there was not
  learned from the black box; the tool falls back to first order, and
  then to the earliest one-axis time, and stderr counts them. Where
  that happens the fields differ from the source's by milliseconds
  (L7 meets none that changes a stored node; a 25 m cube at `r0=6`
  had five, 1.2 ms at most; the Kilauea S fields of L8, 3 ms at most).
  **Flagged**: worth learning, if the fields are to be the published
  ones to the bit.
- **D4, a node without a time.** The source left air below the ground
  and unreached ground at NaN; the tool gives them the field's
  largest time, so no NaN reaches a location.
- **D5, no scipy.** The double difference's normal equations are
  formed with numpy (the source used a sparse product: the same
  equations, rounded in another order) and, above `densemax=`,
  solved by conjugate gradients where the source factorised them
  (sparse LU with a Woodbury update for the four rows).
- **D6, the tie of the mean is soft**, as in the source: on the
  example of `examples/earthquake_location` the centroid moves 34 m.
  **Flagged**: whether `wcon=`'s default should be larger.
- **D7, the source's constants are defaults**, the scale-dependent
  ones included (`below=`, `maxstep=`, `maxsep=`, `h=`, `steptol=`,
  `r0=` in node spacings): they are the published workflow's.
  **Flagged**: `docs/specs/source-location-v1.md` D6 gave no default
  to scale-dependent values; these keep theirs.
  **Changed 2026-11-29 22:31 MST** (#81): ruled, they stay. `h=50` over
  `below=25` put the upper point of the vertical difference in the
  air for every event on the limit; the ruling is to use the
  published constants and to take the derivative from points in the
  ground there (D10), not to move a default.
- **D8, an event without a pick** is refused by `hypoloc`; the
  source let it through with a NaN misfit.
- **D9, the names** `ttfield`, `hypoloc`, `ddreloc`: `eikonal` is
  the surface-wave tool of #35, and `dd` is taken.
- **D10, the vertical derivative next to the surface** (#81,
  2026-11-29 22:43 MST). The source takes every derivative by a
  central difference of `h=`, and so did both tools. Within `h=` of
  the surface `hypoloc` now parts from the source on purpose, so L7's
  parity of the absolute locations is for events that stay deeper; its
  figures are of 2026-11-16, before the change. `ddreloc` keeps the
  central difference everywhere, (d) below. Three forms that read only
  points in the ground were measured on fields of `ttfield` at 100, 50
  and 25 m: the one-sided difference from the event's point,
  $(T(z + h) - T(z))/h$ in depth; the second-order one-sided
  difference, $(-3T(z) + 4T(z + h) - T(z + 2h))/(2h)$; and the central
  difference with its upper point pulled down to the surface. Against
  the closed form of a half space, 25 to 49 m under a flat surface at
  24 station and point pairs, the central difference is off by up to
  8.7 ms per 100 m and has the wrong sign at all 24 down to 35 m; the
  three are off by up to 1.9, 3.5 and 1.9, and the second-order one
  has the wrong sign at 2 of the 24 on the 25 m grid. Of 200 events
  150 to 1500 m deep, each started at the surface up to 150 m off in x
  and in y, the first and the third find every one within 1 m on each
  grid, with exact picks and with two picks of each event wrong by
  half a second, where the central difference leaves 164 to 189
  unconverged; the second-order one leaves up to 4. Under a plane
  dipping 10 and 25 degrees and under a hill and a ridge 250 m high
  with slopes to 40 degrees, on 50 and 25 m grids with exact picks,
  the first leaves 0, 0, 1, 0, 15 and 9 of 200 unconverged, the second
  2, 1, 6, 7, 32 and 25, the third 1, 1, 2, 4, 22 and 22. The first is
  taken: the simplest, the right sign everywhere, and the fewest
  events left behind. That an event which never comes within `h=` of
  the surface is located as before to the bit was checked by checksum
  on the outputs of L3, L4 and the example flow before and after, and
  on a run of the example with five of its thirty starts put on the
  surface, where those five rows alone differ. No test holds it: a
  tool's output is not promised to the bit across compilers and
  platforms (`docs/versioning.md` sect. 4).
  **Flagged**, what the change does not mend. (a) An event whose
  solution lies within `h=` of the surface is found less well than a
  deeper one, and there the third form does better on the finer
  grids: of 200 events 26 to 50 m deep with exact picks, 70 and 103
  are within 1 m on the 50 and 25 m grids, against 112 and 184.
  (b) Where `h=` is half the node spacing and the event is on a plane
  of nodes near the surface, the central difference straddles two
  cells whose vertical slopes differ by a factor of two to three, the
  iteration closes by about half at each step, and `steptol=` stops
  it early: an event 100 m deep on a 100 m grid is found to 1.2 m
  from a start 200 m deep, before and after the change, and to 1.9 m
  from the surface after it, where L3 asks 0.5 m. (c) Under steep
  ground the horizontal differences are central as before, and they
  and the time at the event itself can read air nodes of the columns
  beside it: of the 15 events the first form leaves unconverged under
  the hill on the 50 m grid, 8 have a horizontal difference point
  above the ground of its own column and 8 an air node in the cell of
  the event (none of the 9 on the 25 m grid). Of the 15 and the 9,
  12 and 8 are left unconverged with `h=10` too, whose vertical
  difference never leaves the ground. (d) `ddreloc` keeps the central
  difference everywhere: no fault of its own next to the surface was
  shown, and its behaviour for a start within `h=` of the surface was
  not examined beyond one trial. In that trial, the five events of L5
  with one start moved to the surface (the starts' mean depth 490 m,
  the truth's 620 m), the one-sided rule ended 159 to 216 m off and
  the central difference 51 to 67 m off.
- **D11, the straight-ray start is a limit, and stays** (#82). The
  maintainer's ruling: "state it as a limit, with suggestions. The
  start is not changed." Sect. 3 item 3 gives every ground node
  within $r_0 + 2d$ the straight-ray time over the slowness of item
  2, whose air holds the ground's value, so near a station the field
  takes no account of the air, or of a sharp change of velocity,
  between the station and the node. Measured 2026-11-29 on cubes of
  50 m nodes. (1) Relief: a station on a floor 150 m from the foot of
  a wall 300 m high, in 3000 m/s, reads 0.1202 s at the lip of the
  wall, the time of the 360.6 m line across the air, where no path in
  the ground takes less than 0.1377 s and the path round the foot of
  the wall takes 0.1514 s; 288 of the 7380 nodes of the plateau are
  more than 2 ms earlier than any path in the ground. (2) A sharp
  change of velocity: with 500 m/s on the two shallowest node rows
  over 3000 m/s, the field of a surface station reads 1.2912 s at a
  point 1500 m deep and 3 km away, and the field of that point reads
  1.2611 s at the station, 30.1 ms apart on one path. The manual
  (`tools/ttfield/tool.toml`) says so and suggests, where relief or
  such a change lies within $r_0$ of a station: a smaller `r0=`
  (`r0=2` brings (2) to 2.7 ms; `r0=3` leaves no node of the plateau
  early in (1), and the lip at 0.1667 s, late by the coarse march's
  own error at a wall), or the two levels of `fine=` (in (1) the lip
  reads 0.1511 s with the default box and 0.1505 s with `boxup=40`,
  and the plateau is within 8.6 and 5.8 ms of the path round the
  foot; (2) becomes 1.7 ms). The box has its own straight-ray start,
  `r0f=` fine spacings. The default of `r0=` stays D7's.

- **D12, a drawn pick is that many copies, in the robust weights
  too** (2026-11-30 22:33 MST). The source (`loc_lib.locate_abs` with
  `mult`) sets a pick not drawn to NaN before the per-event median
  of the reweighting; numpy's median of a group with a NaN is NaN, the
  deviation becomes infinite and the biweight gives every pick of
  that event weight 1. Almost every event of a replicate has a pick
  not drawn, so the source's replicates are least squares without the
  reweighting of the full-data run, a different estimator from the
  one whose spread they are meant to measure; where it does reweight
  (the double difference, whose median is global) it reads the
  residual scaled by the root of the count, once. Here a pick drawn
  $m$ times is $m$ copies throughout: the weight of the source, and
  the median and deviation of each copy's residual over its
  uncertainty, counted $m$ times (sect. 4 item 7, sect. 5 item 5), the
  full-data estimator on the replicate; L12 checks it against the
  copies written out. The counts, the weights and the start choice
  are the source's. Without `boot=` nothing changes.

## 9. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc
                tt_lib.py, make_tt.py and loc_lib.py and the MTUQ
                script reloc_multistart.py, a maintainer's program;
                with the papers below

each tool's files naming the parts they carry. The programs are the
maintainer's own (`docs/design/cwp-cteam-audit.md`, the r3_reloc
section), python, no Madagascar API, no licence text; they were read
in full.

## 10. Papers

- Beaton, A. E. and Tukey, J. W. (1974). The fitting of power series,
  meaning polynomials, illustrated on band-spectroscopic data.
  Technometrics 16(2), 147-185.
- Geiger, L. (1912). Probability method for the determination of
  earthquake epicenters from the arrival time only. Bulletin of Saint
  Louis University 8, 60-71.
- Rawlinson, N. and Sambridge, M. (2004). Wave front evolution in
  strongly heterogeneous layered media using the fast marching
  method. GJI 156, 631-647.
- Sethian, J. A. (1996). A fast marching level set method for
  monotonically advancing fronts. PNAS 93(4), 1591-1595.
- Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods,
  second edition. Cambridge University Press.
- Waldhauser, F. and Ellsworth, W. L. (2000). A double-difference
  earthquake location algorithm: method and application to the
  northern Hayward fault, California. BSSA 90(6), 1353-1368.
