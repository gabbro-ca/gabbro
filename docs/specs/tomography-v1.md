# Straight-ray phase-velocity tomography: spec, v1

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
per the audit's ruling that it is not what gets ported). The tool
is `raytomo`, the last link of the ambient-noise chain: pickdisp's
curves and pair geometry in, a phase-velocity map per frequency
out.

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

- positional or stdin: the curves, float, `n1` = frequency (`o1`,
  `d1` in Hz), `n2` = pairs, phase velocity in m/s, zero where a
  pair has no pick at that frequency, exactly as `pickdisp` writes
  them.
- `pairs=`: `pickdisp`'s `pairout=`, float, `n1 = 6` (master,
  receiver, master x, y, receiver x, y in metres), `n2` = pairs.

Grid: `nx=`, `ny=` (required), `dx=`, `dy=` (metres; default the
stations' bounding box divided by `nx - 2` and `ny - 2`), `ox=`,
`oy=` (the left and bottom edges of cell 0; default one cell
below the box's minimum, so the defaults put every station inside
with a one-cell margin). A station of a kept pair outside the grid
refuses the run (D2).

Inversion: `vref=` (m/s, default the mean of the picked velocities
at each frequency, seislib's default), `rdamp=` (the roughness
weight, default 0), `ndamp=` (the norm weight toward the
reference, default 0), `niter=` (CGLS iterations, 200), `tol=`
(the relative residual at which CGLS stops, $10^{-8}$), `minrays=`
(a frequency with fewer picked pairs is written as zeros and said,
default 4), `vmin=`, `vmax=` (optional floor and ceiling on the
output velocity, off by default).

Outputs: the map, float, `n1` = x (`o1 = ox + dx/2`, the cell
centres, unit m), `n2` = y likewise, `n3` = frequency (the input's
axis 1, copied), phase velocity in m/s. `slowout=`: the same in
s/m. `hitsout=`: rays per cell, float, the same axes. `resout=`:
float, `n1` = frequency, the RMS traveltime residual after the
inversion, in seconds, with `n2 = 2` (before, after).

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
3. **The regularization**, seislib's: roughness as the sum of
   squared first differences between the two cells of every
   neighbouring pair, $\rho^2 \sum_{\langle ij \rangle}
   (\delta s_i - \delta s_j)^2$, i.e. the operator
   $D_x^\top D_x + D_y^\top D_y$; and the norm $\mu^2 \|\delta s\|^2$,
   with `rdamp=`$\rho$ and `ndamp=`$\mu$ in the units that make
   the terms commensurate with $\|G\delta s - d\|^2$ (seconds
   squared; $G$ in metres, $\delta s$ in s/m, so $\rho$ and $\mu$
   carry metres). The tree's Laplacian form is the alternative
   (D3).
4. **The solve**: CGLS on the augmented system
   $$\begin{bmatrix} G \\ \rho D_x \\ \rho D_y \\ \mu I \end{bmatrix}
   \delta s = \begin{bmatrix} d \\ 0 \\ 0 \\ 0 \end{bmatrix},$$
   which is the least-squares problem whose normal equations
   seislib solves with MINRES; CGLS is chosen because it never
   forms $G^\top G$ and stops at `niter=` or when the relative
   residual falls below `tol=`. $s = s_0 + \delta s$, $v = 1/s$,
   clipped to `vmin=`, `vmax=` when given. A cell no ray crosses
   stays at $s_0$ under $\rho = 0$ and is filled by its neighbours
   under $\rho > 0$; `hitsout=` says which is which.
5. **Per frequency independently**; a frequency with fewer than
   `minrays=` picked pairs is zeros in every output and said on
   stderr.

## 4. Verification, the plan this spec is

Numpy constructions from sect. 3, `rtol=1e-6` unless said:

- **R1, the ray operator**: random stations on a grid; every row
  of $G$ sums to the pair distance to $10^{-9}$ relative; an
  axis-aligned ray through whole cells gives exactly `dx` per
  cell; a diagonal through a square cell gives exactly
  $\sqrt{2}\,dx$; $G$ agrees with a dense-sampling estimate of the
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
  refuses; `resout=` before and after equal the numpy residuals;
  the output axes are the cell centres and the input frequency
  axis.
- **R6, seislib**: not compared directly. seislib works in
  latitude and longitude on a sphere with great-circle rays and
  area-weighted cells; a Cartesian regular grid is a different
  parameterization, and the shared content is the formulation of
  sect. 3 items 2 to 4, which R2 to R4 test on their own.
- **R7, real data**: the chain's velocity map on an open
  multi-station dataset, black-box in scratch, when one is in
  hand (the GSN pair is one pair; the Ocelot volumes are
  proprietary). Real data holds the veto.

## 5. Out of scope, on purpose

Ray bending (D1); adaptive parameterization (seislib's refinement
of well-hit cells); the L-curve; resolution and spike tests beyond
R3; the virtual-borehole extraction of the tree's tool; group
velocities; the depth inversion of the dispersion maps (a later
phase).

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

seislib (MIT) was read as the reference implementation and nothing
of it is carried: an inversion of this form has no implementation
detail the papers leave out, unlike the picker. No authorship offer
arises (both maintainers are gabbro's).

## 7. Papers

- Boschi, L. and Dziewonski, A. M. (1999). High- and low-resolution
  images of the Earth's mantle: implications of different
  approaches to tomographic modeling. JGR 104(B11), 25567-25594.
- Magrini, F., Lauro, S., Kästle, E. and Boschi, L. (2022).
  Surface-wave tomography using SeisLib. GJI 231(2), 1011-1030.
- Paige, C. C. and Saunders, M. A. (1982). LSQR: an algorithm for
  sparse linear equations and sparse least squares. ACM TOMS 8(1),
  43-71.

## 8. Decisions taken here, and what is flagged

- **D1, straight rays.** Pinned; ray bending is a later tool if a
  dataset shows the need.
- **D2, a station outside the grid refuses** rather than crediting
  the outside length to the reference slowness silently; the
  defaults put every station inside.
- **D3, first-difference roughness** (seislib's) rather than the
  Laplacian of the tree's tool. The two smooth similarly; the
  first-difference form penalizes every neighbouring pair once and
  has no edge convention to choose. One operator to swap if the
  maintainers prefer the Laplacian.
- **D4, one reference velocity per frequency**, the mean of the
  picks by default; a reference map is not an input in v1.
- **D5, no data weights.** seislib carries a standard deviation
  column it does not yet use; `pickdisp` writes no quality in v1
  (its D6). When it does, a weight column follows here.
- **Units are metres, seconds, and m/s**, as the rest of the line.
