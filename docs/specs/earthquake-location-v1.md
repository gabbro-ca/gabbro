# Earthquake location in a 3D model: spec, v1

Updated 2026-11-30 12:45 MST

**Changed 2026-11-30 12:45 MST, issue #84: the faces of the
travel-time grid.** The interpolant clips an index to the grid (sect.
3 item 2), so past a face both points of a central difference read one
value, the derivative along that axis is exactly zero, and an event
there never moved on that axis and was marked converged: 150 m from an
event with exact picks in the issue's case, from a start 90 m past the
x face or below the bottom. Iterates that began inside ended there
too: of 300 events within 150 m of a face, with noise of 10 ms on P
and 20 ms on S, 28 ended off the grid and 25 of them were marked
converged. Three rules now hold an event to the grid. A start whose x
or y is off the grid of `ttp=`, or whose depth is below its last node,
is refused in one line that names the event and the axis, and so is
such a depth of `zstarts=`; a start above the grid is above the ground
and is put on the ground limit as before (sect. 4 item 8). A step that
would cross a face is shortened along itself to the face, and an event
on a face keeps the part of its step along it (sect. 4 item 3). And
where a point of a difference would be off the grid, the difference is
one-sided, from the event's own point and the point `h=` from it on
the grid, as #81 made the vertical one at the ground surface (sect. 4
item 1). An event whose picks put it past a face is held on the face
with a full step that stays long, so it is not marked converged, and
the summary line counts it so. The maintainer's direction was to keep
the central differences and to mark no event converged where a point
of its differences is off the grid. That rule was built and measured
first, and the one-sided difference was taken on the numbers of D12:
on the 300 events, against the locations of the same picks in a cube
six nodes larger, the direction's rule left 2 events converged more
than 25 m from where the larger cube puts them, 102 m at most, and
marked not converged 67 of the 71 whose solution lies within `h=` of a
face; the one-sided difference leaves none past 19.3 m, as far as
events far from any face differ between the two cubes, and converges
all 71 within 4.0 m. An event that never comes within `h=` of a face
is located as before, bit for bit (D12). Two things the change showed.
`examples/earthquake_location` ended its cube at 1200 m, with one of
its start depths on that face; two of its thirty events were written
below it, and a start of a third ended there. Its cube now reaches
1600 m (D6, D12). And L7's command named a start depth of 2000 m in a
cube that ends at 1350 m; it now runs the other five (sect. 6).
`ddreloc` is not changed and has the fault (D12). L12 (sect. 6) is the
test.

**Changed 2026-11-30 12:44 MST, issue #91: column 10 is 1 only for a
solution on the ground limit.** The flag was set whenever an event
touched the limit, its start included, and was never cleared: of two
runs that reached the same point 800 m deep, the one that began at
depth 0 carried 1 and the one that began in the ground carried 0. Now
it is set when the run ends, from the solution written: 1 where its
depth is the ground limit of its column, 0 otherwise (sect. 2, sect. 4
item 7). No position, time or count changes. On the inputs of L9 and
of L7, checked by checksum against the build of main, the column alone
differs, 1 to 0: in the three rows of L9's start at the surface, and
in 14 of L7's 40 rows, events 290 to 942 m deep that kept a start
above the limit. L15 (sect. 6) is the test.

**Changed 2026-11-30 12:44 MST, issue #87: an event with fewer than
four picks is refused.** An event has four unknowns, its position and
its origin shift (sect. 4 item 2). With two or three picks `hypoloc`
returned a location all the same: the damping of sect. 4 item 3 keeps
the singular normal equations solvable, the step came out short, and
the event was marked converged with a residual of zero, 174 m and 45 m
from the event in the issue's case. Now an event of `hypo=` with fewer
than four picks is refused in one line that names the event and its
count, as an event without a pick was (sect. 2, D8). Every pick
carries weight when a run begins, so the count of picks is the count
that matters there. Nothing else changes: an event with four picks or
more is located as before. D8 flags what a count cannot catch. L14
(sect. 6) is the test.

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
(0), `residout=`. Output: float, n1 = 13 (x, y, depth, origin shift,
weighted rms, median absolute residual, picks with weight,
iterations, converged, held at the ground, start kept, shallowest and
deepest near-best depth), n2 = events.

`hypoloc` refuses, in one line each:

- an event of `hypo=` with fewer than four picks, one for each of its
  unknowns, named with its count (#87, D8);
- a start whose x or y is off the grid of `ttp=`, or whose depth is
  below its last node, named with its event and the axis, and such a
  depth of `zstarts=` (#84).

Column 10, held at the ground, is 1 when the solution written is on
the ground limit of its column, the depth of the surface plus
`below=`, and 0 otherwise: an event that the limit held on the way and
that left it carries 0 (#91).

**`ddreloc`**: the picks as `hypoloc`; `hypo=` (n1 at least 4: x, y,
depth, origin shift) must be given, with `ttp=` and `ground=`;
`tts=` or `vpvs=`; `maxsep=` (2000 m), `maxngh=` (10), `minlnk=`
(8), `niter=` (10), `cut=` (0.5 s), `iterc6=` (4), `iterc4=` (7),
`c6=` (6), `c4=` (4), `wcon=` (100), `damp=` (0.01), `mindt=`
(8), `densemax=` (6000), and `madfloor=`, `below=`, `maxstep=`,
`h=`, `air=` as `hypoloc`. Output: float, n1 = 6 (x, y, depth,
origin shift, relocated, rows of weight), n2 = events; the header
keys `ddreloc_rms=` and `ddreloc_pairs=`.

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
   axis $u$, with two exceptions. Where the upper point of the
   vertical difference would be above the ground surface, that is
   where the event's depth $z$ less $h$ is less than the depth $z_s$
   of the shallowest ground node of its column (the nearest, the
   surface of item 3's limit), the derivative with depth is one-sided,
   from the event's own point and the point `h=` below it:
   $(T(z + h) - T(z))/h$ (#81, D10). And where a point of a central
   difference would be off the grid of the fields, before the first
   node of its axis or past the last, the derivative along that axis
   is one-sided, from the event's own point and the point `h=` from it
   on the grid: $(T(u) - T(u - h))/h$ past the last node,
   $(T(u + h) - T(u))/h$ before the first (#84, D12). Where both rules
   would apply to the derivative with depth, the first does. Elsewhere
   the differences are central. S times are `tts=`'s, or `vpvs=` times
   P.
2. **The unknowns** are each event's position and origin shift; the
   residual of pick $k$ is $r_k = t_k - T_k(x) - \tau$, its weight
   $w_k = 1/\sigma_k$. Four unknowns need four picks: an event of
   `hypo=` with fewer is refused (#87, D8).
3. **The step.** Weighted Gauss-Newton on all events at once: the
   $4 \times 4$ normal equations of each event, the position columns
   in s/km, damped by $10^{-12}$ of their trace (and $10^{-30}$). A step
   longer than `maxstep=` is shortened to it; a step that would cross
   a face of the grid of the fields is shortened along itself to the
   face, and an event already on a face keeps the part of its step
   along the face (#84); a step that would cross the ground surface
   less `below=` is shortened along itself, and an event already on
   that limit keeps its horizontal and time step; a step that raises
   the event's weighted misfit is halved, at most five times. After
   the step, an event above the limit is put on it.
4. **The reweighting.** From iteration `rwfrom=`, the weights are
   $w_k\,B(w_k r_k - m_e;\ c\,\max(\mathrm{MAD}_e, \mu))$, $B$ Tukey's
   biweight, $m_e$ and $\mathrm{MAD}_e$ the median and the normalised
   median absolute deviation (1.4826) of the event's weighted
   residuals, $c$ = `biweight=`, $\mu$ = `madfloor=`.
5. **Convergence.** An event has converged when its full step, before
   any cap or halving, is shorter than `steptol=` after iteration
   `rwfrom=`; it then stops moving. The run ends at `maxiter=`. An
   event whose picks put it past a face of the grid is held on the
   face by item 3 with a full step that stays long: it does not
   converge, and is written on the face (#84).
6. **Several starts.** With `zstarts=`, items 3 to 5 run from each
   depth at the table's x and y, and from the table's own depths
   unless `catalog=n`, last. Each event keeps the start whose
   solution converged with the lowest median absolute residual of
   all its picks (an unconverged one only when none converged), the
   first such in the starts' order; the starts within `tol=` of that
   residual, converged ones only when the kept one converged, bound
   the systematic depth range.
7. **Held at the ground.** Column 10 is set when the run ends, from
   the solution written: 1 where the event's depth is the ground limit
   of its column, the depth of the column's shallowest ground node
   (the nearest column) plus `below=`, and 0 otherwise. An event that
   the limit held on the way and that left it carries 0 (#91).
8. **Where a start may lie.** A start is on the grid of the fields or
   above it. An x or y before the first or past the last node of
   `ttp=`, or a depth below its last node, is refused, in `hypo=` (the
   depth unless `catalog=n`) and in `zstarts=`; a coordinate within
   the rounding of the float table of a face is on it. A start above
   the ground, above the grid's first depth node included, is put on
   the ground limit, the limit of item 3 (#84).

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
   exceptions of sect. 4 item 1 (D10, D12); four rows of weight
   `wcon=` times the median row weight tying the sum of the changes of
   the events in the system to zero, a damping of `damp=` times the
   median row weight; solved through its normal equations, dense up to
   `densemax=` unknowns, by conjugate gradients to a relative residual
   of $10^{-12}$ above (D5). The tie is a weighted row, not an exact
   constraint (D6).
4. **The steps** are capped and kept below the ground as in sect. 4
   item 3, the origin shift scaled with the position. An event out of
   the system at the end keeps its absolute position and shift. That
   item's rule for the faces of the grid is `hypoloc`'s alone:
   `ddreloc` does not hold an event to the grid (#84, D12).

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
  relocated. **Changed 2026-11-30 12:45 MST** (#84): the first of the
  six starts was 2000 m deep, 650 m below the last node of the
  script's cube at 1350 m. With the build of main every event stayed
  there, 37 of the 40 marked converged, with a median misfit of
  0.082 s against 0.016 s from the other starts; no event kept that
  start and none counted it near-best, so the five starts on the grid
  give the output of the six but for the index of the start kept, one
  less (checked on the script's inputs, the picks' times read by
  `hypocore`). `hypoloc` now refuses that depth, and the script runs
  the five. The parity with the source was not run again: it needs the
  source tree.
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
- **L12, the faces of the grid** (#84, 2026-11-30): on L3's cube,
  whose x and y end at 2000 m and whose depth ends at 1900 m. A start
  90 m past the last x node, 60 m before the first y node or 90 m
  below the last depth node, and a depth of `zstarts=` below it, are
  each refused in one line that names the event and the axis. Five
  events with exact picks, on the x face, on the bottom, on a corner,
  and one node from the face and from the bottom, from starts 100 to
  150 m off on each axis inside the grid: every one within 0.5 m,
  converged, none off the grid. They are found to 0.00 m; before the
  change the first three ended 0.98, 4.82 and 15.77 m off, off the
  grid, marked converged. An event 100 m past the x face, its picks
  read from the fields of a cube four nodes wider: held at x = 2000 m
  and not marked converged, the summary line counting one converged of
  two; before the change it ended at x = 2093.7 m, marked converged.
- **L14, fewer picks than unknowns** (#87, 2026-11-30): an event with
  two picks, one with three and one with none, each refused in one
  line that names the event and its count; an event with four P picks
  at four stations is located.
- **L15, held at the ground** (#91, 2026-11-30): with `below=200`, an
  event 600 m deep from a start at the ground surface, which the limit
  holds first: found within 0.5 m, converged, column 10 = 0, where it
  was 1 before the change. An event 100 m deep, above the limit, ends
  at 200 m with column 10 = 1.

## 7. Out of scope, on purpose

The source's `sphere` start, its pykonal solver (GPL-3, never
crossing), the polynomial station corrections of its L14r model, the
bootstrap of the arrivals, the cross-correlation differential times
of the matched-filter detections, and every figure and table of the
Kilauea reports. Each can follow as an option of these tools.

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
  **Flagged**: whether `wcon=`'s default should be larger. **Changed
  2026-11-30 12:43 MST** (#84): those 34 m were one event. The
  example's cube ended at 1200 m, and `ddreloc` moved an event from
  1178 m to 2051 m deep, 851 m below the last node, where the fields
  hold no time. With the cube at 1600 m no event of the example leaves
  the grid and the centroid moves 0.0005 m, so the example no longer
  shows the tie moving the mean. The flag is left for a case that
  does.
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
  source let it through with a NaN misfit. **Changed 2026-11-30 12:44
  MST** (#87): so is an event with one, two or three picks, fewer than
  its four unknowns, in the same line, which names the event and its
  count. The source, and the tool until now, returned a location for
  it, marked converged with a residual of zero. **Flagged**, what a
  count cannot catch: four picks that do not fix four unknowns. P and
  S at two stations give two distances and leave a circle: on a 100 m
  cube with exact picks such an event is located 170 m from where it
  is, converged, the residual zero, before the change and after it.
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
- **D12, the edges of what `hypoloc` is given** (#84, #85, #87, #91).
  Four faults found by the audit of #79 lie where an event's problem
  ends: too few picks, the ground limit, the faces of the travel-time
  grid, columns with no ground. What was decided and measured for
  each, and what is left.

  **Too few picks** (#87, 2026-11-30 12:44 MST). The refusal is D8's,
  extended, and D8 flags what it leaves. Refusing was taken over
  writing the event as not converged: a location from fewer picks than
  unknowns has no meaning to carry, and an event without a pick was
  refused already.

  **Held at the ground** (#91, 2026-11-30 12:44 MST). Column 10 says
  where the solution written is, not what the run met on the way: a
  reader can check it from the row, the depth less the surface of the
  column being `below=`. "On the limit" is equality: an event put on
  the limit is given the limit's value, and one that converged below
  it by any amount carries 0.

  **The faces of the grid** (#84, 2026-11-30 12:45 MST). Two rules
  were built and measured on the audit's trial: a cube of 31 nodes of
  100 m, ten stations, 300 events within 150 m of the x face or of the
  bottom, starts up to 300 m off and inside the grid, noise of 10 ms
  on P and 20 ms on S. The measure is the location of the same picks
  in a cube six nodes larger on each axis, where no face is near:
  there 25 of the 300 solutions lie past where the face was, 71 within
  50 m inside it, and 204 further in, and the build of main and the
  change give the same 300 rows to the bit. In the small cube the
  build of main marks 297 converged, 25 of them off the grid, and 27
  of the converged are more than 5 m from the larger cube's solution,
  22 more than 25 m, 138.7 m at most. The direction's rule (central
  differences, and no event converged where a point of its differences
  is off the grid) marks 208 converged, none off the grid; 6 are more
  than 5 m from the larger cube's solution and 2 more than 25 m,
  102.0 m at most. Of the 71 events whose solution lies within 50 m of
  a face it marks 67 not converged, which are 1.6 m from the larger
  cube's solution in the median and 23.3 m at most, and the other 4
  converged 39.7 m from it in the median: held from converging in the
  band, where a central difference still reads the face for its outer
  point, the iteration wanders until a step ends outside the band. The
  one-sided difference of sect. 4 item 1 marks 281 converged, none off
  the grid; 2 are more than 5 m from the larger cube's solution and
  none more than 25 m, 19.3 m at most, which is what two events far
  from any face differ by between the two cubes (19.6 m with the build
  of main). All 71 converge, 0.11 m from the larger cube's solution in
  the median and 4.0 m at most. Of the 25 whose solution lies past the
  face, 6 converge on the face within 5.9 m of it and 19 are held
  there, not converged. With exact picks the build of main finds the
  92 events within 50 m of a face to 1.79 m at most, the direction's
  rule finds all 300 to 0.01 m and marks 93 not converged, and the
  one-sided difference finds all 300 to 0.00 m, converged. So the
  one-sided difference was taken: no event is marked converged away
  from its solution because of a face, and an event within `h=` of a
  face is located and said to be. A start above the grid's first depth
  node is not refused, where the direction refused every start off the
  grid: it is above the ground, the tool has always put such a start
  on the ground limit, and the fault of the issue does not arise
  there. That an event which never comes within `h=` of a face is
  located as before to the bit was checked by checksum of every value
  written, with the build of main at 83ce1a8 and with the change, on
  the inputs of L3, L4 and L9, of L7 with its five starts on the grid,
  and of `examples/earthquake_location` with its cube at 1600 m: no
  value differs but column 10 (#91). On the example as it was, with
  its cube ending at 1200 m, 25 rows of thirty differ. Three events
  had ended below the cube: the build of main wrote events 9 and 11 at
  1250 and 1261 m, marked converged, and one start of event 26 ended
  at 1742 m, which gave the 565 m of depth range that the example's
  page took for a systematic depth error. With the change event 9 is
  held on the face at 1200 m, not converged, where the cube at 1600 m
  puts it at 1233 m, and events 11 and 26 converge at 1165 and 1178 m,
  within 2 m of where that cube puts them. The other 22 rows differ
  because one of the example's three start depths, 1200 m, was the
  face itself, where the derivative with depth is now one-sided: every
  run from that start takes another path, 8 events move, by 1.1 m at
  most, and 6 keep another start. **Flagged**: `ddreloc` has neither
  rule. On that example, from the absolute locations of the build of
  main, it moves event 26 from 1178 m to 2051 m deep, 851 m below the
  last node, and writes it as relocated; with the cube at 1600 m no
  event of the example leaves the grid. It is left as it is here, for
  an issue of its own.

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
