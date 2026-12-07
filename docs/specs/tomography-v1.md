# Straight-ray phase-velocity tomography: spec, v1

Updated 2026-12-03 14:29 MST

**Changed 2026-12-03 14:29 MST, issue #195: double curves give double
output.** `raytomo` read double curves and wrote its outputs as
float32, so float64 work was narrowed at its write. It now writes
the map, `slowout=`, `resout=`, `epsout=` and `lcurveout=` as
`native_double` when the curves are double, computed in double
throughout as before; `hitsout=` counts rays and stays float. Float
curves give float, the same to the byte. `pairs=` is a table of the
geometry and does not decide the type (sect. 2). R8 is the test.

**Changed 2026-09-26 11:05 MDT, ruling 20 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a): `epsmode=lcurve`
is the default.** The ruling: "make lcurve the default now that the
sweep reaches the corner". The default sweep has reached the
flagship's corner since the note of 08:19 below, so `epsmode=` now
defaults to `lcurve` (sect. 2) where it was `fixed`, and a run that
names no weight takes each frequency's corner instead of `rdamp=0`,
which left the roughness off. Under `lcurve`, `rdamp=` is not read,
so a flow that sets `rdamp=` without `epsmode=` loses its weight;
none in either repository does. The core's `examples/` and tutorials
do not run `raytomo`, `docs/phase-7-evidence.md` names
`epsmode=fixed`, and gabbro-passive's `examples/wa_dnr/wa_dnr.json`
and `ci.json` name `epsmode=lcurve`, so none of them moves; the
tool's own example and smoke check name no `epsmode=` and print the
same map, since one consistent ray leaves nothing to smooth. The
reference tests that hold a fixed weight (R2 to R6 and the clamped
cell of 3.3) now name `epsmode=fixed`, and R5 checks that no
`epsmode=` gives the corner the explicit `lcurve` gives (sect. 4).
The note of 08:19 below says the default stays `fixed`; that held
until this ruling. D6 records it; D6 and D7 are otherwise unchanged,
the corner still per frequency and the weight still in metres.

**Changed 2026-09-26 08:19 MDT, the first review's 3.3.** A cell whose slowness
came out at or below zero was set to the reference with no word,
and `hitsout=` still counted its rays as if it were measured: the
class of error D2 refuses one line earlier. Now stderr says how many
cells at which frequency, and `hitsout=` holds $-(1 + \text{rays})$
there (sect. 3 item 4). The default L-curve sweep is now $10^2$ to
$10^7$ (it was 0.1 to 1000, which D7 found never reaches the
flagship's corner); `epsmode=` stays `fixed` by default, which is
the maintainer's. The Fresnel-zone caveat D1 ordered into
`tools/raytomo/tool.toml` is there.

**Rulings of 2026-09-25 09:04 MDT: D1 to D6 all ruled, all stay
pinned, none needs code today.** The value is in three couplings
that were invisible before: D1 to D3 on what the smoothing is
really doing, D5 to `two-station-v1.md` D6 on pick quality, and D6
to D7 on the weight's units. Each is recorded at its item.

**Status: spec, written 2026-09-16, before any code**, per the
spec-before-code rule, with real data holding the veto. Sources:
the audit's ANT ruling of 2026-09-14 (seislib, MIT, as the reference
implementation; `seislib.tomography` was read on this machine, its
`solve`, coefficient, roughness, and norm operators), Magrini and
others (2022) for the formulation, the maintainer's BHP/Ocelot
notebooks for how the inversion is used in practice (the core's
audit, "The BHP/Ocelot picking work on Wendian"), and the header
of `Msraytomofd.c` (J. Shragge, March 2026, a gabbro maintainer's
program in the tree; header read for its interface, body unread,
per the audit's ruling that it is not what gets ported), then, on
the maintainer's pointer the same day, the header of
`Msraytomofd_freg.c` and J. Shragge's technical report on it (April
2026, the Ocelot workflow): Laplacian roughness with Neumann edges,
the bad-pick mask, the background from the picks, and per-frequency
regularization chosen on an L-curve by a triangle corner, which
this spec adopts as the default form. The tool is `raytomo`, the
last link of the ambient-noise chain: pickdisp's curves and pair
geometry in, a phase-velocity map per frequency out.

## 1. One tool, and where it lands

`raytomo` inverts two-station phase velocities for a map of phase
velocity on a regular Cartesian grid, one independent inversion per
frequency, along straight rays between the stations of each pair.
It lands in the core as a python-seam tool (numpy only, like
`pickdisp`), CPU, no GPU twin: each inversion is a sparse
least-squares problem of a few thousand cells.

Straight rays are the pinned approximation (sect. 8, D1): at
ambient-noise scales with phase-velocity contrasts of tens of
percent, ray bending is second order and every reference the chain
cites uses straight or great-circle rays.

## 2. Interface

Inputs:

- positional or stdin: the curves, float or double, `n1` = frequency (`o1`,
  `d1` in Hz), `n2` = pairs, phase velocity in m/s, zero where a
  pair has no pick at that frequency, exactly as `pickdisp` writes
  them.
- `pairs=`: `pickdisp`'s `pairout=`, float or double, a table that does
  not decide the output's type, `n1 = 6` (master,
  receiver, master x, y, receiver x, y in metres), `n2` = pairs.

Grid: `nx=`, `ny=` (required), `dx=`, `dy=` (metres; default the
stations' bounding box divided by `nx - 2` and `ny - 2`), `ox=`,
`oy=` (the left and bottom edges of cell 0; default one cell
below the box's minimum, so the defaults put every station inside
with a one-cell margin). That margin takes three cells on an axis,
so an `nx=` or `ny=` of 1 or 2 with neither its `d` nor its `o`
given is refused in one line asking for them. A station of a kept
pair outside the grid refuses the run (D2). (Added 2026-12-02 14:43
MST, issue #156: with 1 or 2 cells the defaults left a station
outside, so `nx=1` met the refusal of D2 and `nx=2` put the station
at the box's maximum on the grid's far edge.)

Inversion: `vref=` (`mean` of the picked velocities at each
frequency, the default and seislib's; `median`, the report's
`velmode`; or a velocity in m/s), `reg=` (`laplacian`, default, or
`diff`), `rdamp=` (the roughness weight, default 0), `epsmode=`
(`fixed`: `rdamp=` as given; `coverage`: `rdamp=` over the square
root of the picked fraction, the report's rule, so sparse
frequencies are smoothed more; `lcurve`: chosen per frequency,
below, and `rdamp=` not read; the default is `lcurve`, changed
2026-09-26 by ruling 20 from `fixed`), `corner=` (`triangle` or
`curvature`), `epsmin=`,
`epsmax=`, `neps=` ($10^2$, $10^7$, 25: the log-spaced sweep; 0.1
and 1000 before 2026-09-26), `ndamp=`
(the norm weight toward the reference, default 0), `niter=` (CGLS
iterations, 200), `tol=` (the relative residual at which CGLS
stops, $10^{-8}$), `minrays=` (a frequency with fewer picked pairs
is written as zeros and said, default 4), `vmin=`, `vmax=`
(optional floor and ceiling on the output velocity, off by
default).

Outputs: the map, float, double when the curves are double (issue
#195), `n1` = x (`o1 = ox + dx/2`, the cell
centres, unit m), `n2` = y likewise, `n3` = frequency (the input's
axis 1, copied), phase velocity in m/s. `slowout=`: the same in
s/m. `hitsout=`: rays per cell, float whatever the curves, the same axes, and
$-(1 + \text{rays})$ in a cell clamped under sect. 3 item 4. `resout=`:
the map's type, `n1` = frequency, the RMS traveltime residual after the
inversion, in seconds, with `n2 = 2` (before, after). `epsout=`:
the roughness weight used per frequency. `lcurveout=`: under
`epsmode=lcurve`, `n1 = 2` ($\log_{10}$ misfit, $\log_{10}$
roughness), `n2` = `neps=`, `n3` = frequency, the report's
`lcurve_out`.

## 3. Definitions, pinned

Per frequency, with the kept pairs $k$ (velocity $c_k > 0$),
distance $r_k$ between the two stations, and traveltime
$t_k = r_k / c_k$:

1. **The ray operator** $G$, rows the rays and columns the cells:
   $G_{kj}$ is the length of the straight segment from station to
   station inside cell $j$. Computed exactly by the crossing
   method: the ray's parameter values at every vertical and
   horizontal grid line it crosses, sorted, and each piece's
   length credited to the cell holding its midpoint. Row sums
   equal $r_k$ to rounding.
2. **The residual** $d_k = t_k - r_k s_0$ with $s_0 = 1/v_{\mathrm{ref}}$,
   seislib's delay formulation: the unknown is the slowness
   perturbation $\delta s$ about a uniform reference.
3. **The regularization**: roughness $\rho^2 \Vert L\thinspace\delta s\Vert^2$
   with $L$ the 5-point discrete Laplacian under Neumann (zero-flux)
   edges, the report's form (`reg=laplacian`, default): each
   cell's neighbours minus as many copies of itself as it has
   neighbours, self-adjoint, so the normal-equation term is $L^2$;
   or seislib's first differences,
   $\rho^2 \sum_{\langle ij \rangle} (\delta s_i - \delta s_j)^2$ (`reg=diff`); and the norm
   $\mu^2 \Vert\delta s\Vert^2$; `rdamp=`$\rho$ and `ndamp=`$\mu$ in the
   units that make the terms commensurate with
   $\Vert G\delta s - d\Vert^2$ (seconds squared; $G$ in metres,
   $\delta s$ in s/m, so $\rho$ and $\mu$ carry metres). Only the
   pairs with a pick enter $G$ and $d$: the report's bad-pick mask.
4. **The solve**: CGLS on the augmented system

    $$\left[\matrix{G \cr \rho D_x \cr \rho D_y \cr \mu I}\right] \delta s = \left[\matrix{d \cr 0 \cr 0 \cr 0}\right],$$

    which is the least-squares problem whose normal equations
    seislib solves with MINRES; CGLS is chosen because it never
    forms $G^\top G$ and stops at `niter=` or when the relative
    residual falls below `tol=`. $s = s_0 + \delta s$, $v = 1/s$,
    clipped to `vmin=`, `vmax=` when given. A cell where
    $s \le 0$ has no velocity: it is set to $s_0$, stderr says how
    many such cells at which frequency, and `hitsout=` holds
    $-(1 + \text{rays})$ there (added 2026-09-26, the first review's
    3.3; it was set to $s_0$ silently). A cell no ray crosses
    stays at $s_0$ under $\rho = 0$ and is filled by its neighbours
    under $\rho > 0$; `hitsout=` says which is which.
5. **The weight per frequency** (the report's contribution):
   `epsmode=fixed` uses $\rho$ as given; `coverage` uses
   $\rho / \sqrt{n_{\mathrm{picked}} / n_{\mathrm{pairs}}}$;
   `lcurve` inverts once per weight of a log-spaced sweep from
   `epsmin=` to `epsmax=` in `neps=` steps, records the misfit
   $\Vert G\delta s - d\Vert$ and the roughness $\Vert L\delta s\Vert$ (or the
   first-difference norm) as one point each in $\log_{10}$, and
   takes the corner: `triangle`, the point farthest from the chord
   between the sweep's ends (Castellanos and others 2002), the
   report's recommendation for the gradual arcs of ray tomography;
   or `curvature`, the maximum of the parametric curve's curvature
   by central differences, its ends excluded. The final inversion
   runs at the corner's weight; `epsout=` and `lcurveout=` record
   it and the sweep.
6. **Per frequency independently**; a frequency with fewer than
   `minrays=` picked pairs is zeros in every output and said on
   stderr.

## 4. Verification, the plan this spec is

Numpy constructions from sect. 3, `rtol=1e-6` unless said:

- **R1, the ray operator**: random stations on a grid; every row
  of $G$ sums to the pair distance to $10^{-9}$ relative; an
  axis-aligned ray through whole cells gives exactly `dx` per
  cell; a diagonal through a square cell gives exactly
  $\sqrt{2}\thinspace dx$; $G$ agrees with a dense-sampling estimate of the
  same rays (one million points per ray) to $10^{-4}$ of the
  distance; `hitsout=` equals the count of nonzero entries per
  column.
- **R2, exact recovery**: a smooth slowness model on a small grid,
  traveltimes computed from the same $G$, rays dense enough that
  every cell is crossed by many independent rays, $\rho = \mu = 0$:
  the recovered slowness equals the model to `rtol=1e-6` in every
  cell (the least-squares solution of a consistent full-rank
  system is the model).
- **R3, the checkerboard**: $\pm 10$ percent cells of $k_x \times k_y$
  on a reference velocity, dense rays from stations along the
  grid's edges, `rdamp=` moderate: the correlation between the
  recovered and true perturbations over cells hit by at least
  three rays exceeds 0.9, and the recovered amplitude is within a
  factor of two of the true where hit.
- **R4, two layers**: a half-space split at $x = x_0$, `vmin=`
  and `vmax=` off: the recovered velocity is within 2 percent of
  each side's value in cells more than two cells from the split
  and hit by at least three rays.
- **R5, the tool's gates**: a frequency below `minrays=` is zeros
  and said; `vmin=`/`vmax=` clip; a station outside the grid
  refuses; an `nx=` or `ny=` of 1 or 2 with neither its `d` nor its
  `o` given refuses in one line asking for them, and runs with
  either given (added 2026-12-02 14:43 MST, issue #156);
  `resout=` before and after equal the numpy residuals;
  the output axes are the cell centres and the input frequency
  axis. Added 2026-09-26 (the first review's 3.3): two cells where
  one ray fixes the first and a faster one then needs a negative
  slowness in the second, under the default `rdamp=0`: stderr says
  "1 cell at 2.5 Hz", `hitsout=` reads $(2, -2)$, and the cell holds
  $v_\mathrm{ref}$; and on six stations over 2 km with 15 rays on 24
  by 24 cells, the default sweep's corner lies above $10^3$, past
  the old sweep's end (it read 68 there). Added 2026-09-26 11:05
  MDT (ruling 20): on that fixture a run naming no `epsmode=`
  writes to `epsout=` the same corner as `epsmode=lcurve`, where the
  old default wrote 0.
- **R6, the report's additions**: R3 and R4 hold under both
  `reg=` forms; the Laplacian operator is self-adjoint to
  $10^{-12}$ and annihilates a constant; on R3's checkerboard with
  noise added to the traveltimes, `epsmode=lcurve` returns a
  weight strictly inside the sweep, `lcurveout=` has misfit
  non-decreasing and roughness non-increasing along the sweep, and
  the corner's map correlates with the pattern above 0.8;
  `epsmode=coverage` uses `rdamp=` over the square root of the
  picked fraction, checked against `epsout=`; `vref=median` equals
  the median of the picks.
- **R6, seislib**: not compared directly. seislib works in
  latitude and longitude on a sphere with great-circle rays and
  area-weighted cells; a Cartesian regular grid is a different
  parameterization, and the shared content is the formulation of
  sect. 3 items 2 to 4, which R2 to R4 test on their own.
- **R7, real data**: the chain's velocity map on an open
  multi-station dataset, black-box in scratch, when one is in
  hand (the GSN pair is one pair; the Ocelot volumes are
  proprietary). Real data holds the veto.
- **R8, double through** (#195): R2's curves written as
  `native_double`, nine in ten of them or more values float32 cannot
  hold. Every output but `hitsout=` is `native_double`, `hitsout=` is
  float, the map recovers the model in float64 to a relative
  $10^{-12}$ in every cell, and `slowout=` is its reciprocal exactly.
  R2's float curves with the geometry as a double `pairs=` give R2's
  float map to the bit [control].

## 5. Out of scope, on purpose

Ray bending (D1); adaptive parameterization (seislib's refinement
of well-hit cells); the L-curve; resolution and spike tests beyond
R3; the virtual-borehole extraction of the tree's tool; group
velocities; the depth inversion of the dispersion maps (a later
phase).

*Amended 2026-09-26 11:13 MDT: the L-curve is not out of scope. Sect. 3
item 5 specifies it and `raytomo` has built it since the tool landed
(6319f1d, 2026-09-16, `epsmode=lcurve`, anchor R6), and ruling 20 of
the 2026-09-26 triage made it the default (the note at the head of
this spec). The rest of the list stands. Found by the ADR backfill
of 2026-09-26 (`docs/adr/backfill-2026-09-26.md`).*

## 6. Provenance

    Provenance: original work.
    Algorithm:  Magrini, Lauro, Kastle and Boschi (2022),
                Geophysical Journal International 231(2):1011-1030,
                doi:10.1093/gji/ggac236 (the linear ray-theoretic
                inversion with roughness and norm damping); after
                Boschi and Dziewonski (1999), Journal of Geophysical
                Research 104(B11):25567-25594; the solver after
                Paige and Saunders (1982), ACM TOMS 8(1):43-71
                (CGLS/LSQR); the interface after Shragge (2026),
                sraytomofd, a maintainer's program.

with, after the interface line,

                the Laplacian regularization, the coverage rule,
                and the per-frequency L-curve after Shragge (2026),
                sraytomofd_freg and its report; the L-curve after
                Hansen (1992), SIAM Review 34(4):561-580, its corner
                after Castellanos, Gomez and Guerra (2002), Applied
                Numerical Mathematics 43:359-373.

seislib (MIT) was read as the reference implementation and nothing
of it is carried: an inversion of this form has no implementation
detail the papers leave out, unlike the picker. Shragge's programs
were read by header and report only; the design is a gabbro
maintainer's and needs no offer.

## 7. Papers

- Boschi, L. and Dziewonski, A. M. (1999). High- and low-resolution
  images of the Earth's mantle: implications of different
  approaches to tomographic modeling. JGR 104(B11), 25567-25594.
- Magrini, F., Lauro, S., Kästle, E. and Boschi, L. (2022).
  Surface-wave tomography using SeisLib. GJI 231(2), 1011-1030.
- Paige, C. C. and Saunders, M. A. (1982). LSQR: an algorithm for
  sparse linear equations and sparse least squares. ACM TOMS 8(1),
  43-71.
- Hansen, P. C. (1992). Analysis of discrete ill-posed problems by
  means of the L-curve. SIAM Review 34(4), 561-580.
- Castellanos, J. L., Gómez, S. and Guerra, V. (2002). The triangle
  method for finding the corner of the L-curve. Applied Numerical
  Mathematics 43, 359-373.
- Shragge, J. (2026). Msraytomofd_freg.c: 2-D straight-ray
  surface-wave phase velocity tomography with Laplacian smoothing
  and per-frequency L-curve regularisation. Technical report,
  Center for Wave Phenomena, April 2026.

## 8. Decisions taken here, and what is flagged

- **D1, straight rays.** Pinned; ray bending is a later tool if a
  dataset shows the need. **RULED 2026-09-25: stays pinned, item
  rewritten, because its stated successor was wrong.**

  *Two approximations are bundled here and only one was written
  down.* Straight, meaning no bending, which fails past roughly 10
  to 20 percent velocity contrast. And **infinitesimally thin**,
  meaning no finite-frequency width, which for ambient noise at
  the low end usually bites first: at 0.5 Hz and 1000 m/s over a
  5 km path the Fresnel zone is about
  $\sqrt{\lambda r/2} \approx 2.2$ km wide, comparable to the structure being imaged. A user
  reading a map has no way to tell which regime produced it, so
  this belongs in `tools/raytomo/tool.toml` as well as here.
  **Done 2026-09-26**: the description states it, with these
  numbers, and a smoke check holds it there.

  *The successor is not ray bending.* Read 2026-09-25: the
  maintainer's own `Meikonal_ant.c` is **eikonal tomography**, not
  a bent-ray solver. Every station is a virtual source, the phase
  times are made continuous outward from it, and the local
  gradient of the traveltime surface gives the slowness, with
  azimuthal anisotropy from the stack. Its own summary: "No ray
  matrix, no regularisation weight, no branch integer." That
  **dissolves D1, D3 and `two-station-v1.md` D2 rather than
  refining them**, and it has its own literature anchor in the
  phase-front-tracking line, so a gabbro implementation would owe
  that file nothing. Name eikonal, not bending, as what comes
  next.
- **D2, a station outside the grid refuses** rather than crediting
  the outside length to the reference slowness silently; the
  defaults put every station inside. **RULED 2026-09-25: stays
  pinned, unchanged.** Refusing is right: the alternative produces
  a map that looks correct and is wrong in a way nothing
  downstream can detect. The refusal only fires when a grid has
  been overridden, which is exactly when the user wants telling.
- **D3, Laplacian roughness by default**, the maintainers' practice
  in the report, with seislib's first differences as `reg=diff`.
  Ruled by the maintainer's pointer to the freg versions on
  2026-09-16; the draft had the first differences by default.
  **RULED AGAIN 2026-09-25: stays pinned, with D1's note
  attached.** The roughness is doing double duty: it is
  regularisation, and it is also standing in for the smoothing
  that finite-frequency sensitivity would impose physically (D1).
  Those are not the same thing, and conflating them is why the
  weight ends up tuned until the map looks right rather than
  chosen for a stated reason, which is what D7 is about.
- **D4, one reference velocity per frequency**, the mean of the
  picks by default, the median or a value by choice; a reference
  map is not an input in v1. **RULED 2026-09-25: stays pinned.**
  Per frequency is right, since the point is that the reference
  tracks dispersion. A reference *map* is the real upgrade, since
  it linearises about a laterally varying model rather than a
  constant, but that needs an iteration scheme this tool does not
  have. **Reassess when the tool iterates.**
- **D6, the L-curve is per frequency and per run**; nothing is
  shared across frequencies, as in the report. Smoothing along the
  frequency axis is a later addition if the maps ask for it.
  **RULED 2026-09-25: stays pinned, and it is entangled with D7.**
  Per frequency is right *while the weight is dimensional*,
  because the corner then sits in a different place at each
  frequency for reasons that are units rather than physics, which
  is what D7 measured. **So D6 is safe only while D7 is
  unresolved.** If D7's dimensionless scaling lands, sharing along
  the frequency axis becomes worth revisiting. The two items look
  independent and are not.

  **Default ruled 2026-09-26 11:05 MDT (ruling 20 of the 2026-09-26
  triage):** "make lcurve the default now that the sweep reaches the
  corner". `epsmode=lcurve` is the default, per frequency and per
  run as pinned here; `fixed` and `coverage` stay as options.
- **D5, no data weights.** seislib carries a standard deviation
  column it does not yet use; `pickdisp` writes no quality in v1
  (its D6). When it does, a weight column follows here. **RULED
  2026-09-25: stays pinned, and blocked on `two-station-v1.md`
  D6.** The chain matters more than the item: `tier=auto` calls
  the fallback picker on exactly the marginal pairs, that picker
  emits no quality today, and this tool applies no weights, **so a
  noise-only pick reaches the velocity map weighted like a clean
  measurement.** Quality discarded, no floor, no downstream
  weight. Two-station D6 was ruled 2026-09-24 to emit the quality
  and defer the floor; this item cannot move until that lands, and
  when it does the weight column follows here.
  *Amended 2026-09-26 11:13 MDT: the sentences above that `pickdisp`
  writes no quality are stale. Two-station D6's quality landed on
  2026-09-25 (f3e6c9d: `qout=`, and `tierout=` to tell the tiers
  apart, tier 2 writing the picker's kernel-density amplitude); the
  first review's 3.2 replaced tier 1's, which was one for noise, on
  2026-09-26 (6c0e1c8); and D6's floor is the user's `qfloor=` since
  ruling 14 of the 2026-09-26 triage. What this item waited on has
  landed. `raytomo` still applies no weights, and whether the weight
  column follows now is the maintainer's; this item's ruling is
  unchanged. Found by the ADR backfill of 2026-09-26
  (`docs/adr/backfill-2026-09-26.md`).*
- **Units are metres, seconds, and m/s**, as the rest of the line.
- **D7, the weight carries units (2026-09-17, from the chain flow).**
  $\rho$ multiplies a slowness difference per cell (s/m) against
  traveltimes in seconds, so its useful range scales with the ray
  lengths: on the synthetic array of `gabbro-passive/examples/wa_dnr`
  (14 rays of 0.5 to 2.5 km over 24 by 24 cells) the map only
  settles between $\rho = 10^4$ and $10^5$, and the default sweep
  (0.1 to 1000) never reaches it, so `epsmode=lcurve` returns a
  corner inside a range that is all under-regularised. The anchors
  (dense coverage, `rdamp=20`) hide this. Proposal for v2: make
  $\rho$ dimensionless by scaling the roughness term with the mean
  length of the rays used at that frequency, so `rdamp=1` balances
  the two terms and the sweep's defaults hold at any scale; until
  then the flow sets `epsmin=`, `epsmax=` explicitly, and the
  anchors are re-tuned when the change lands. The maintainer's call.
  **Changed 2026-09-26** (the first review's 3.3, ordered): the
  default sweep is $10^2$ to $10^7$, bracketing the flagship's
  corner, so `epsmode=lcurve` with no `epsmin=`, `epsmax=` no
  longer returns a corner in a range that is all
  under-regularised. The scaling itself, and `epsmode=`'s default,
  stay the maintainer's.
  **Ruled 2026-12-01 14:26 MST by the maintainer (issue #68): the
  dimensionless scaling is declined for this version.** The weight
  keeps its units, the default sweep of $10^2$ to $10^7$ stands, and
  a flow whose rays are of another scale sets `epsmin=` and
  `epsmax=`. The scaling stays recorded here as the proposal for a
  v2 of this spec, and the anchors are not re-tuned. D6 stays as
  ruled, per frequency, since the weight stays dimensional.
