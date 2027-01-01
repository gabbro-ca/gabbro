# The joint shear-velocity inversion and its forward models: spec, v1

Updated 2027-01-01 06:28 MST

Status: accepted 2026-11-17, every default and flagged item as proposed; D3 amended 2026-11-19 (sect. 9, the `halffloor=`
option); D7 added and ruled 2026-11-27 (the `fegrow=` option); D6 ruled 2026-11-28 and amended 2026-11-29 (the `polish=` and `init=` options); the functionals (`funcs=`) added 2026-11-29; Vp held fixed (`vpfix=`, `kfloor=`) added 2026-11-30; a fourth tool, `vsgate` (the gates), added 2026-11-29; the tool `volgrid` (the volumes) added 2026-11-29; `rayleigh solver=fe` and `kernelout=` added 2026-11-30, on numpy alone 2026-12-04; D4 amended 2026-11-29 (the `startrule=` and `alphav=` options), its point 1 ruled 2026-12-03 and its point 2 ruled 2026-12-04 (the Kilauea start column fits the array rows of 2026-10-07); written on the maintainer's instruction of 2026-11-16 to put
every tool of the Kilauea papers into gabbro. Three tools: `rayleigh`
(the Rayleigh kernel and the H/V forward model), `refrhead` (the
refraction measured on the gathers of a persistent source) and
`jointvs` (the joint inversion of phase velocities, array dispersion,
H/V peaks and refractions for a Vs volume). They port the maintainer's
programs of `aaronjgirard/Kilauea_ambient` REV2 (`c17_joint/invert_volume.py`,
`c9_invert/invert_joint.py`, `c15_refr/c15_headwave.py` and
`c15_caldera.py`), read at `054f2ff`; the run they reproduce is REV3
run5, the model of record of 2026-10-12. The case study
`gabbro-inversion/docs/case-studies/kilauea-2023-joint-inversion.md`
describes the method and its history; this spec is the contract.

## 1. Three tools, and where they land

- **`rayleigh`**: the phase and group velocity of a Rayleigh mode, the
  ellipticity of the fundamental mode, and the frequency of its peak,
  for layered columns. The kernel (`python/gabbro/passive/surfwave.py`)
  is shared with `jointvs`.
- **`refrhead`**: the velocity, intercept and depth of a refraction on
  one in-line virtual-source gather.
- **`jointvs`**: every cell at once, ln Vs and ln(Vp/Vs) per layer.

All three are core registry tools that hand their work to the python
package through the seam (ADR 0046): `rayleigh` and `jointvs` are
the dense and sparse linear algebra the rule names, and all three are
translations of the maintainer's programs whose value is in staying
close to them. numpy only at runtime.

**Placement (D1, to rule).** ADR 0016 names `gabbro-inversion` as the
intended home of the inversion work, "including the straight-ray
tomography that phase 7's ANT chain ends on, should that outgrow a
core registry tool", and that repository's README plans "a
deterministic tool built on that case study". Three facts put the
tools in the core for now, as `raytomo` is: the sibling has no build
yet (its Makefile says the first tool brings it, on the passive
sibling's pattern); the seam execs `gabbro.<module>` only
(`gbcli_exec_python` in `src/cli/gbutil.c` prefixes `GB_NAME`), so a
seam tool in a sibling needs a core change and a pin bump first; and
`refrhead` is a measurement, which ADR 0015 puts in the core whatever
is decided for the inversion. The move is mechanical when the sibling
has its build: the three modules, the three `tool.toml` files and the
tests carry no core-only dependency.

## 2. The kernel

In a homogeneous layer the motion-stress vector $y = (U, W, T, N)$ of a
P-SV wave, $u_x = U e^{i(kx - \omega t)}$, $u_z = iW e^{i(kx - \omega t)}$,
$\sigma_{xz} = T e^{i(kx-\omega t)}$, $\sigma_{zz} = iN e^{i(kx-\omega t)}$,
obeys the real system $dy/dz = A y$ (Aki and Richards 2002, ch. 7) with

$$A = \begin{pmatrix} 0 & k & 1/\mu & 0 \cr -k\lambda/(\lambda+2\mu) & 0 & 0 & 1/(\lambda+2\mu) \cr k^2\zeta - \rho\omega^2 & 0 & 0 & k\lambda/(\lambda+2\mu) \cr 0 & -\rho\omega^2 & -k & 0 \end{pmatrix}, \qquad \zeta = \frac{4\mu(\lambda+\mu)}{\lambda+2\mu},$$

its stresses scaled by $\mu_0 k$ ($\mu_0$ the half space's rigidity) so
that every entry is of the size of $k$. The eigenvalues are
$\pm\nu_\alpha$, $\pm\nu_\beta$ with $\nu^2 = k^2 - \omega^2/v^2$, so by
Cayley and Hamilton the propagator of a layer of thickness $s$ upward
is

$$e^{-As} = c_0 I - s_1 A + A^2 (c_2 I - s_3 A),$$

$c_0, c_2$ from $\cosh(\nu s)$ and $s_1, s_3$ from $\sinh(\nu s)/\nu$ at
the two wavenumbers (circular functions where $\nu^2 < 0$), entire in
$\nu^2$ and so regular where $c$ crosses a layer's velocity (Thomson
1950; Haskell 1953).

The two solutions that decay into the half space,
$(k, \nu_\alpha, -2\mu k\nu_\alpha, \rho\omega^2 - 2\mu k^2)$ for P and
$(\nu_\beta, k, -\mu(k^2+\nu_\beta^2), -2\mu k\nu_\beta)$ for S (scaled),
span a plane carried to the surface as its six $2\times2$ minors, the
second compound of the propagator acting on them (Dunkin 1965). A
layer is crossed in steps short enough that $\nu_\alpha s \le 2$ for the
fastest-growing point of the batch, each step rescaled by its largest
magnitude, a positive number. The surface minor of the two stress rows
is the secular function: real, continuous in $c$, zero on a mode. The
plane's precision is lost only in the components that decay, which is
why the compound is propagated and not the two vectors (Haskell's
products lose the S solution against the P one within a few
wavelengths).

- **Modes.** The roots are counted upward from $0.85$ times the least
  Vs of the column (`clo=`) on relative steps of $0.005$ (`dc=`) and
  refined by false position with a bisection every fourth step to a
  relative width of $10^{-12}$. Mode $m$ is the $(m+1)$-th root below
  the half space's Vs. Two roots closer than `dc` can be missed.
- **No leaky modes.** Above the half space's Vs the wave radiates into
  it and there is no root; the kernel gives none (`nan`, zero in a
  tool's output, counted on stderr).
- **Buried slow layers.** A layer slower than every layer above it
  traps modes with almost no motion at the surface. They are roots,
  and they are counted.
- **Ellipticity.** At a root, the surface displacement of the null
  vector of the shear-stress row is $(U, W) = (m_{02}, m_{12})$, of the
  normal-stress row $(m_{03}, m_{13})$; they agree at a root, and the
  first is used unless it vanishes against the second. $U/W$ is signed
  (the vertical motion leads by a quarter cycle); $|U/W|$ is the H/V
  ratio of the mode.
- **Group velocity.** $d\omega/dk$ by the centred difference of
  $k = \omega/c$ over $f(1 \mp 10^{-4})$, each side's root found next
  to $c$.
- **The H/V peak.** The frequency of the largest $|U/W|$ of the
  fundamental mode on `ne` log-spaced frequencies, refined by a
  parabola in $\log f$ through the log magnitudes of the three samples
  about the largest, the grid's first step as the parabola's step (the
  program's rule); the sample itself at an end of the grid.
- **What the H/V is not.** The ellipticity is of one wave. A measured
  H/V also holds higher Rayleigh modes, Love waves and body waves, and
  a diffuse-field H/V (Sanchez-Sesma et al. 2011) computed with all of
  them stands for it here. *The height:* where $W$ passes through zero
  $|U/W|$ is unbounded, and the other waves fill that gap in the full
  H/V; in 24 of 40 random soils of four layers, Vs rising with depth,
  the ellipticity's peak was more than five times as high. So the
  height is not to be compared with a measured one. *The frequency:*
  by the contrast, the largest Vs of the column over the top layer's,
  the peak's frequency against the full H/V's was

  | contrast | a layer over a half space | the 40 random soils |
  |---|---|---|
  | 2 or less | 16 to 49 per cent low | 27 low (one soil) |
  | 2.5 to 5.5 | up to 36 high | typically 24 high, up to 72 |
  | 6 or more | within 3 | typically 1, up to 13 |

  so it stands for the full H/V's peak for a contrast of about 6 or
  more. Where $W$ vanishes at two frequencies, as in 8 of the 40, both
  peaks are unbounded and the grid decides which sample is larger. None
  of this was tested on a measured H/V.
- **Batches.** Every function takes many columns at once (one row of
  layer parameters per point), so the finite-difference columns of a
  cell are solved together: column 0 by the scan, every other by the
  root next to column 0's at the same frequency, bracketed within
  2 per cent and widened twice, and by the scan where that fails.

## 3. `rayleigh`

Input: n1 = 3 (thickness m, Vp m/s, Vs m/s; Gardner density) or 4
(and density kg/m^3), n2 = layers, the half space last; every further
axis numbers columns. `kind=phase|group|ellipticity|hvpeak`, `mode=`,
`fmin=`, `fmax=`, `nf=` (evenly spaced), `ne=` (hvpeak's grid). Output:
frequency on axis 1 (one sample under hvpeak), the input's columns
above. The model is float or double, read in double either way, and
the output is double for a double model, float32 otherwise (added
2026-12-13, issue #195). Refused: a layer with Vp at or below $2/\sqrt3$ Vs, density or
Vs not positive, a finite layer without thickness (the column named).

**An independent solver and the kernels** (added 2026-11-30, for the
Part II check of the forward model's kernels: Aaron 2026-11-30, R8).
`solver=fe` computes the fundamental mode's phase or group velocity by
finite elements (`ferayleigh.py`, the maintainer's
`REV3/r3_frame/code/fe_rayleigh.py` ported with its constants:
quadratic elements, 60 per local S wavelength, the rigid base six
half-space wavelengths below the half-space top, the root by Brent's
method (Brent, 1973) on the lowest eigenvalue of the pencil
$(k^2K_2 + kK_1 + K_0)u = \omega^2Mu$ after Lysmer (1970), the pencil
reduced through the Cholesky factor of $M$ and solved densely); the
group velocity is variational. `kernelout=` writes $\partial\ln v / \partial\ln p$
of each layer's Vp, Vs and density with the other two
held (float64, n1 = 3, n2 = layers, then the frequency and the
columns): under `solver=fe` the variational kernels (the group
kernels from the phase kernels and a central difference of
$10^{-3}$ in $\ln\omega$), under the default solver forward differences
of `fdstep=` (0.02, the joint inversion's `fdvs=`) in the log of each
parameter through this kernel. Both are of the fundamental's phase or
group velocity only; another kind or mode is refused. They are the two
sides of the program's F1 kernel check: the derivative the inversion
takes against an independent one.

**Changed 2026-12-04 21:55 MST, pull request #120 rebuilt on main:
numpy alone, and the options in `run()`.** The program solves the
pencil sparse, with SciPy's shift-invert eigensolver and its Brent
root finder. By the ruling of 2026-12-03 (ADR 0074: of the tools only
`membrane` imports SciPy) `ferayleigh.py` factors $M = LL^T$ once per
frequency, takes the lowest eigenvalue of the dense
$L^{-1}(k^2K_2 + kK_1 + K_0)L^{-T}$ from numpy, and writes Brent's
method out; the constants and the tolerances of K7 are unchanged. On
the columns of K7 the wavenumbers and velocities move from the sparse
solver's by less than $10^{-12}$, the phase kernels by less than
$10^{-11}$ and the group kernels by less than $10^{-9}$ of their
largest, as much as two runs of the sparse solver differ (its random
start); two runs now give the same bytes. Each eigenvalue solve costs
of order $n^3$ in the $n$ unknowns of the mesh. `run()` returns the curves as `out`
and the kernels as `kernelout`, made the first time they are read, so
a call without `kernelout=` costs what it did; the curves of the
default solver carry the keys they did, and only `solver=fe` adds
`rayleigh_solver`.

## 4. `jointvs`

**The table.** float, n1 = 7: frequency Hz, value (m/s, Hz for an H/V
peak), relative sigma, type (0 Rayleigh phase, 1 Rayleigh group, 2 H/V
peak, 3 S refraction, 4 P refraction), mode, cell (its index in
`cells=`, $-1$ for an array row), refractor depth m. It is the
program's text table with the type and the cell coded; double
precision keeps every frequency the text has (P2 found a single
frequency rounded to single precision change the program's own
prediction of a row, through disba's grid). **The cells**: n1 = 5
(ix, iy, x m, y m, surface elevation m). **The start**: Vs m/s per
layer.

**The parametrization, objective and solver** are the program's
(case study sect. 3): the layers `th=` and `ndeep=` of `thdeep=`, hung
from each cell's surface and the last finite layer stretched to
`zbottom=` under `hang=abs`; Gardner's density; the objective

$$\Phi(m) = \Vert r(m)\Vert^2 + \beta_{\rm lat}\Vert L_{\rm lat} m\Vert^2 + \beta_{\rm ver}\Vert L_{\rm ver} m\Vert^2 + \sum \alpha_\kappa (\ln\kappa - \ln\kappa_0)^2,$$

$r_i = (\ln d_i - \ln g_i(m))/\sigma_i$; the forward of each type as
sect. 2 and the refraction datum the thickness-weighted mean Vs or Vp
over the layer holding the depth and `refrpm=` layers either side (the
last of them weighted as at most `thdeep=`); an array row the mean
over the cells of each cell's prediction, its Jacobian the dense
low-rank term $U$; Gauss-Newton with the step projected off active
bounds, capped, halved and retried with Levenberg-Marquardt damping;
the normal equations by conjugate gradients with the inverse cell
blocks (of $J^TJ$, the smoothing, the pull and $U_c^TU_c$, floored) as
the preconditioner, stopped at $\Vert r\Vert < 10^{-6}\Vert b\Vert$ as SciPy's `cg`
stops; the ladder (`alt` or `grid`, from the smoothest rung down, warm
started), the discrepancy pick and its refusals; the companion; the
block-Jacobi and Hutchinson posteriors (Rademacher probes from
`default_rng(11)`, the program's draws); the sensitivity, the column
norm of the weighted Jacobian with the array rows. The matrices are
never formed: the cell blocks of $J$, the graph Laplacian as index
arrays and one $2(n_l-2) \times 2n_l$ vertical operator are all there is.

**Departures from the program**, each a choice of this spec:

- the forward is the kernel of sect. 2, not disba. P1 measures the
  difference. Where a prediction would be a leaky mode the program's
  disba returns a number and the kernel none: in run5's model 77 of
  the 2048 cells (3.8 per cent) predict a phase velocity at or above
  their half space's Vs somewhere, so a full run of `jointvs` puts those
  rows out of play where run5 fitted them (D3). `halffloor=above` or
  `max` keeps the half space no slower than the layer above it or than
  the column's fastest layer, in the forward and in the model.
- the H/V peak is searched within $f_{\rm obs}/$`fewin=` to
  $f_{\rm obs}\thinspace$`fewin=`, as the program does, and the program takes an
  end of that window as the peak when the largest $|U/W|$ sits there.
  `fegrow=` grows such a window by another `fewin=` on that side, at the
  grid's step and decided on column 0 so that every finite-difference
  column shares the grid, up to `fegrow=` times; a peak still at an end
  is no prediction (D7). The default 0 is the program's rule.
- conjugate gradients only: the program's SuperLU path (`solver=splu`)
  needs SciPy and run5 did not use it.
- the start column is an input, or for a single column (no `cells=`)
  `startrule=powerlaw` makes it as the program's `fit_column` (the
  array column of `invert_joint.py`) starts: ln Vs linear in ln depth
  through the fundamental phase velocities, each $c$ at $f$ put at
  $V_s = c/0.92$ and depth $c/(3f)$, taken at the layers' mid-depths and
  500 m below the half space's top. `alphav=` weights
  $(\ln V_s - \ln V_{s,\rm start})^2$ per layer, the program's damping
  toward that start (`col_alpha`); with both, the single-column ladder
  reproduces `fit_column` (P6, D4). Its Dix option is not ported.
  `alphav=` pulls toward the start column whatever `init=` starts from,
  and under `vpfix=` it pulls ln Vs, there the only unknown; without it
  the pull's Vs half is zero, so a run without the two options is the
  run it was before them.
- the dense exact posterior and resolution diagonal of small systems
  are not computed: the program computed them and wrote neither.
- the outputs are cubes on (layer, x, y) and a prediction table in the
  input's row order, in place of the npz and text files; the H/V gate
  and the counts go to stderr. Each rung's model goes to `ckpt=`.
- a side output is computed only when its parameter names a file
  (`run()` makes it when it is first read): the Hutchinson posterior
  for `sdout=` or `sdkout=`, the block-Jacobi posterior for `sdbjout=`
  (and for `sdout=` and `sdkout=` at `nprobe=0`), the sensitivity for
  `sensout=` or `senskout=`. `funcs=` alone asks for the functionals,
  whose lines on stderr answer it, and `companion=y` for the companion.
  *Note 2026-12-03 20:20 MST:* until then the command line also made
  the block-Jacobi posterior and the sensitivity when no output named
  them, and printed the posterior's line on singular cell blocks before
  the inversion's; that line now comes only with an output that needs
  it, after the inversion's line. The bytes of every named output are
  unchanged.
- the invert_joint form of a refraction row (`refraction_vs` with the
  depth in the frequency column) is not read: the table has a depth
  column.
- the cells go to worker processes in chunks in cell order, so a run
  writes the same bytes at any count (J4).

**The continuation** (D6, amended 2026-11-29). `polish=N` carries the
ladder's pick on at its own weights for up to $N$ more Gauss-Newton
iterations with `tolcost=` off, so that it stops only when no step
lowers the objective or the largest step falls below `tolstep=`: the
pick iterated to convergence, in the same run. `init=` starts the
fixed-weight inversion (`betalat=`, `betaver=`) from a model in place
of the start column: a rung of `ckpt=` (n1 = $2n_l$ unknowns, ln Vs
then ln Vp/Vs, n2 = the cells in the order this table and `cells=`
give them; another count is refused), or a run's Vs cube (layer, x,
y; m/s) with its Vp/Vs cube `initk=`, read at each cell. The start
column is still given (`start=`) and still sets the layers. A cube is
float32, so a model given back by its cubes starts from its rounding.
The header names the polish (`jointvs_polish_iter`, `jointvs_pick_rms`)
or the model (`jointvs_init`), and carries the objective at the
result as Gauss-Newton last formed it (`jointvs_cost`) and the rms of
each data type (`jointvs_rms_<type>`). The Kilauea record (Wendian job
4078996, then 4095942) is the pick 3/30 continued from its checkpoint
by the program's own Gauss-Newton through
`kilauea-vs-2023/flows/vs_inversion/restart_eval.py`: 21 iterations,
stopped when no step lowered the objective, 8617.0 as Gauss-Newton
forms it (8626.0 with every row without a prediction counted at
`misssig=`); `init=` is that continuation as a tool option.

**Functionals of the model and their exact posterior** (added 2026-11-29).
`funcs=` (n1 = 4: functional, cell, elevation m, side) defines linear
functionals of ln Vs: at each of a functional's elevations the mean
ln Vs, in the layer holding the elevation, of its plus cells less that
of its minus cells (a cell whose surface lies below the elevation left
out of both), and the functional the mean over its elevations; void
where an elevation has no cell on a side. `funcout=` writes for each
its value $w^Tm$ at the result, its posterior standard deviation
$\sqrt{w^TA^{-1}w}$ with $A$ the normal operator at the result and
weights (the same $J^TJ$, smoothing, pull and $U^TU$ as the
iterations), one preconditioned conjugate-gradient solve each to
`cgtol=`, the ratio, the iterations, the residual and the number of
elevations. With `niter=0` and `init=` the model is evaluated, not
moved. This is the contrast test of the program's run5 registration
(sect. 3.9, the D3 decision) with its regions left to the caller: the
Kilauea flow writes the funcs table from its regions and applies the
decision rule.

**Vp held fixed** (added 2026-11-30, for the Part II test of the Part I Vp:
Aaron 2026-11-30, R8). `vpfix=` (a Vp cube, layer, x, y; m/s, read at
each cell as `init=`'s cubes) holds Vp fixed in every cell and layer:
the unknowns are $y = \ln V_S$ alone and $\ln\kappa = \ln V_P - y$, so
the forward, the residuals, the masks and the array rows are those of
the full model $[y, \ln V_P - y]$. What changes in the Gauss-Newton:
the Jacobian is the derivative along that direction, the $V_S$ column
less the $V_P/V_S$ column of the same layer (by the chain rule from
the program's two finite-difference columns; the program's fixed-Vp
stream took one forward difference along the direction, equal to
first order, J11); the lateral and vertical smoothing act on the $V_S$
field alone, with no $V_P/V_S$ pull; the bounds are per cell and layer,
$\ln V_P - \ln\kappa_{\max} \le y \le \ln V_P - \ln$`kfloor=`
within $\ln$`vmin=` to $\ln$`vmax=` (`kfloor=` defaults to `kmin=`;
`kmin=` $\le$ `kfloor=` $<$ `kmax=`); the start column is clipped into
them. It runs at fixed weights (`betalat=`, `betaver=`), with `init=`
or from the start column, and without probes or functionals (no
$V_P/V_S$ unknown: the sd and sensitivity of the $V_P/V_S$ half are
NaN, so `sdkout=` and `senskout=` hold zero in every cell and layer,
the value a cube holds where no cell carries data). `kappaout=` is then
$V_P/V_S$ = the given Vp over the result. The header names
`jointvs_vpfix` and `jointvs_kfloor`. *Note 2026-12-03 20:16 MST:*
`senskout=` under `vpfix=` ended in a python traceback after `out=`,
`kappaout=` and `sdkout=` were written, because its sensitivity had no
$V_P/V_S$ half; it is now padded as the posterior is, and holds zero
(J11).

**The gates: `vsgate`** (added 2026-11-29). The stability gates of the
program (`c17_gates.py`, `run5_gates.py`) compare two volumes cell by
cell at fixed elevations: a run against another made from other data
(the shifted reference, the even and odd sources), other settings (the
Vp/Vs weight, the companion, the rungs of the ladder) or another path
(the start column). `vsgate` takes two fields on (layer, x, y) as
`jointvs` writes them and the input's layer tops (`top=`, from
`topout=`; `reftop=` for the other); at each elevation of `at=` a cell
takes the value of the layer whose top is the deepest at or above it,
the top layer where the surface lies below it (the program's
clipping). Over the cells both hold: the count, the Pearson
correlation of the lateral anomaly $\ln(v/\mathrm{median}_z v)$, the
median ratio, the share within `tol=` of 1, and with `sens=` the
cells at or above `floor=` (the input's `jointvs_sens_floor` by
default) and their correlation, written only for more than ten cells,
as the program writes it. One run per field: Vp/Vs is the same call
on the `kappaout=` cubes.

**The volumes: `volgrid`** (added 2026-11-29). The program's volumes
(`c18_volumes.py`) carry a field of the cells onto a regular grid for
the maps, sections and block medians: each finite layer by a
thin-plate spline with smoothing (Duchon 1977; Wahba 1990), of the log
for a positive field, then a gaussian, then a mask beyond a distance
from the nearest cell; the grid's columns hang from the ground with
the layers' depths, and each sample of elevation takes the layer that
holds it. `volgrid` reads the field from `jointvs`'s cube (layer, x,
y) and the cells' surfaces and layer depths from its `topout=` cube
(the median depths of the finite layers above the last; the last
reaches the bottom), and the ground from a DEM: smoothed by a gaussian
of `demsig=`, and with `hang=cells` corrected by the spline (at
`rawrbf=`, no gaussian, masked) of the cells' surface less the DEM, so
the columns hang where the inversion hung its cells. Two lenient reads
of the DEM are kept, and each is counted on stderr (added 2026-12-06 00:28 MST,
issue #374, ruled by the maintainer on 2026-12-05). A sample that is
the DEM's `nodata` (a header key, default -9999, and anything at or
below it) or not finite takes the median of the other samples, and one
line says how many of the DEM's samples were filled and with what
value. A node of the grid beyond the DEM's extent takes the elevation
of the DEM's nearest edge, the bilinear read being clamped there, and
one line gives the DEM's extent and how many of the grid's nodes it
does not cover, and with `hang=cells` how many of the cells; a node
within 1e-6 of a sample step of the edge is on it. A DEM that covers
the grid and holds no nodata says neither line. One DEM is refused,
the one that holds no finite sample under the grid: none of the
samples the nodes read by bilinear weight, the clamp included, is
finite before the fill, so every node would hang from the median of
samples that lie elsewhere, or from nothing. A DEM in another frame is
therefore read at its edge with every node counted, unless that edge
is nodata. The SciPy routines
of the program (the thin-plate `RBFInterpolator`, `gaussian_filter`,
`map_coordinates` of order 1) are written in numpy to their documented
definitions. A node exactly at `maskr=` from its nearest cell is
inside, within 1e-6 m (the positions come from axes rounded in their
last bits).

*Added 2026-12-18 16:52 MST, issue #536, decided on the maintainer's rules.* Cells
on one line, as those of a 2D profile are (one row of cells, or any
straight line: the second singular value of the centred cell positions
at most $10^{-9}$ of the first), leave the thin-plate spline's linear
term across the line undetermined, and its system singular. The spline
is then the same kernel $r^2 \ln r$ on the distance $s$ along the line
with the linear part $c_0 + c_1 s$ (the thin-plate spline restricted to
the line), and a node reads it at its foot on the line, $s$ of its
projection; nothing is invented across the line, and `maskr=` still
measures from the cells themselves. `ny=1` (or `nx=1`) is taken, so the
output is the (x, elevation) section of the line, and a DEM of one axis
is a profile in x with the same ground at every y. Cells that span the
plane are gridded as before, bit for bit.

## 5. `refrhead`

One gather (lag s on axis 1, both sides; offset m on axis 2), the
fold per bin, and the program's fit (`c15_headwave.analyse`): the f-k
window on apparent velocity (`c15_caldera.fk_window`, with its cosine
tapers), one lag side, the band, the envelope of each bin scaled to
unit peak in its own range, the linear-moveout stack $S(U, t_0)$ on
the program's grid, the phase-only slant stack for $c$ and its half
width, the intercept $t_{0,c}$ of the stack at $U = c$, the bootstrap
errors (200 and 50 draws from `RandomState(seed)` in the program's
order), the depth under a column by the intercept-time formula
iterated to 1 m (`refractor_depth`), the shift gate and, with two half
gathers, the split gate (the $\text{fixed-}c$ gates of the program).

**Departures.** The band is the squared magnitude of the order-4
Butterworth band applied in frequency, not SciPy's `sosfiltfilt`: the
same response away from the trace's ends (H1), different transients
at them. The envelope is the analytic signal by the trace's own
transform, as SciPy's `hilbert`. Not ported: the gathers themselves
(`c15_caldera.build_gathers`; `offgather` makes binned gathers and the
in-line selection about a source is D5), the direct Rayleigh line and
its crossover, the free-fit gates (the program's measurement handed on
is the $\text{fixed-}c$ pair), the master-distance line across groups, and
the figures.

## 6. Verification

Reference tests in `tests/tools/test_reference.py`, run by `make check`:

- **K1** a Poisson half space: $c = 0.919402\thinspace V_s$ at every frequency
  (to $10^{-10}$ against the root of the Rayleigh function), group
  equal to phase, $|U/W| = 0.68125$. **K2** a layer over a half space
  tends to each one's Rayleigh velocity. **K3** mode 1 lies above
  mode 0 and starts at a cutoff. **K4** the H/V peak of a soft layer on
  a stiff half space within 15 per cent of $V_s/4h$. **K5** the tool:
  each column as the kernel computes it alone, the units, the axes, the
  refusals. **K6** disba (BSD-3-Clause, never imported by the tools) as
  a black box on random columns of increasing Vs: phase velocity of
  modes 0 and 1 within $10^{-5}$, ellipticity within $10^{-4}$; skipped
  where disba is not importable. **K7** finite elements: the Poisson
  half space's Rayleigh velocity within $10^{-5}$ (group equal); a
  four-layer column's phase within $10^{-5}$ and group within $10^{-4}$
  of the kernel's; the variational phase kernels within $10^{-3}$
  (relative L1) of the kernel's central differences of $10^{-3}$; the
  scaling identity $\sum_l(K_{V_P} + K_{V_S}) = 1 - \partial\ln c/ \partial\ln\omega$
  within $10^{-4}$. **K8** `kernelout=` through the
  tool: the axes, the variational kernels under `solver=fe` and the
  forward differences of `fdstep=` otherwise; the refusals (another
  kind or mode, an unknown solver, `fdstep=` out of range). **K9**
  numpy alone (added 2026-12-04): `solver=fe` and `kernelout=` of both
  solvers in a python where SciPy cannot be imported (`None` for it in
  `sys.modules`, a subprocess) write what K8 wrote, and no SciPy
  module is loaded; a [control] that an import of its sparse module
  fails there.
- **J1** the normal operator against the dense matrix, its diagonal
  and blocks; the conjugate gradients; the block-Jacobi posterior
  against the dense block inverse; Hutchinson with 4000 probes within
  10 per cent of the exact diagonal. **J2** the discrepancy pick and the
  flat scan. **J3** a planted column (three layers over a half space;
  twelve noise-free phase velocities, an H/V peak, a P refraction)
  recovered within 2 per cent in the upper three layers by the tool.
  **J4** four cells of the same planted column: the same bytes on one
  and two workers, and the planted column in each. **J5** the refusals.
  **J8** the power-law start against an exact power law, within
  `vmin=` and `vmax=`; `alphav=` in the operators; a column held by
  `alphav=1e6` stays at its start, and `run()` makes the column the
  command line makes; without `alphav=` the operators are those before
  it, with or without a start column; under `vpfix=` the pull is kept;
  the refusals of `startrule=`.
  **J9** the continuation: a ladder of one iteration a rung leaves its
  pick short (rms 1.45 on the four planted cells); `polish=` carries it
  to the minimum at the pick's weights, lowering the objective;
  `init=` from the pick's `ckpt=` rung reaches the polished model
  within 0.1 per cent; a converged model given back by its cubes
  (`init=`, `initk=`) stays within 0.01 per cent, its objective within
  the float32 rounding; the refusals (`init=` without fixed weights, a
  cube without `initk=`, `polish=` with fixed weights or negative, a
  rung of another cell count).
  **J10** the functionals: $\sqrt{w^TA^{-1}w}$ by the conjugate
  gradients against the dense inverse of a six-cell operator (to
  $10^{-8}$), a void functional void; through the tool on four cells
  whose Vs differ by up to 10 per cent, `niter=0` leaves the model as
  given and the values are the contrasts of the cubes (to $10^{-6}$),
  with positive sigmas, the elevations counted and a functional above
  every surface void; the refusals (`niter=0` without `init=`, a side
  other than $\pm 1$).
  **J11** Vp held fixed: on a four-layer column the tied column equals
  the forward difference along the fixed-Vp direction within $10^{-3}$
  of its scale; through the tool with the Vp of J9's converged model,
  Vs times $V_P/V_S$ is that Vp in every cell and layer to the float32
  rounding and the rms is within 5 per cent of that model's; with
  `kfloor=` above every $V_P/V_S$ of the free fit, every $V_P/V_S$ is at
  or above it and the tie holds; the refusals (`vpfix=` without fixed
  weights or with probes, `kfloor=` at or above `kmax=`, a cube of
  another layer count).
- **G1** `vsgate` against an explicit loop over the cells (12 cells of
  four 300 m layers under surfaces from 900 to 1100 m, a second volume
  with 10 per cent noise and one empty cell, four elevations of which
  1000 m lies above some surfaces): every statistic to $10^{-12}$, the
  empty cell left out. **G2** a volume against itself: correlation 1,
  ratio 1, every cell within the band. **G3** the refusals (no `ref=`,
  a `ref=` of other axes, `sens=` without a floor).
- **V1** the thin-plate spline passes through the data without
  smoothing and holds a plane exactly with or without it. **V2** the
  gaussian of an impulse is the normalised kernel truncated at four
  sigma, a constant kept under both edge rules. **V3** SciPy as a black
  box where it imports (never imported by the tool): the spline against
  `RBFInterpolator` to $10^{-9}$, the gaussians against
  `gaussian_filter` and the bilinear read against `map_coordinates` to
  $10^{-13}$. **V4** the tool on nine cells of a plane in ln Vs: the
  plane on the grid without smoothing, empty above the ground and
  beyond `maskr=`, each elevation in the layer that holds it, the fill
  classes. **V5** the refusal without `top=`. **V6** (issue #374) a DEM
  that does not cover the grid: in another frame it runs with every
  node at its corner and the 49 nodes counted, over half the grid the
  21 nodes beyond it hold its edge and are counted, with the cells
  under `hang=cells`; a DEM that covers the grid says the summary
  alone. **V7** (issue #374) a DEM with nodata under the grid runs on
  the median with the 35 samples counted; a DEM whose finite samples
  lie beside the grid, one with none, and one in another frame whose
  corner toward the grid is nodata are refused with no output; one
  finite sample under the grid is enough. Parity with the program
  on the model of record (`REV3/run5g/vol_g`, 135 by 135 by 213): the
  same 2,045,111 samples hold a value in Vs, Vp/Vs, the Vs sensitivity
  and the raw Vs; every value within $1.2 \times 10^{-7}$ relative (one
  float32 rounding); the hanging ground within 0.25 mm; the fill
  classes identical.
- **H1** the band's gain at its centre and edges. **H2** the envelope
  of a cosine. **H3** the f-k window. **H4** the depth formula, the
  time average, and no depth under a fast overburden. **H5** a head
  wave under a slow surface wave and noise, through the tool: $c$
  within a tenth of the slant stack's half width, the line within
  0.03 s of the arrival, the gates, the depth, the stack. **H6** the
  split gate on two halves.

Parity with the programs, `tests/tools/parity_joint_vs.py` (outside
`make check`: the programs are not in this repository), on the 16 cells
of run5's vector with ix 58 to 61 and iy 109 to 112 (every cell with an
H/V peak, four with first-mode rows; 158 rows with the array's eight),
at run5's picked weights (30, 10) and run3's parameter file:

| | what | result |
|---|---|---|
| P1 | the kernel at the program's solution, row by row | phase rows within 7.5e-7; H/V peaks within 1.5e-4 |
| P2 | disba inside `jointvs`: the solver, the smoothing, the posterior | Vs within 3.3e-12, block-Jacobi 9.4e-12, Hutchinson 8.9e-10, sensitivity 1.8e-10; the ladder of 1, 10, 100 picks as the program does on every scan, Vs within 4.8e-12 |
| P3 | `jointvs` end to end | rms 0.343241 against 0.343624; Vs within 1.3e-3 (median 1.6e-4), Vp/Vs within 9.0e-4; block-Jacobi sd within 2.5e-3; Hutchinson sd within 11 and sensitivity within 8 per cent |
| P4 | `refrhead` against `analyse` on three synthetic gathers (P at 4430 and 3600 m/s, S at 2500 m/s, under a slow wave and noise) | $c$, its half width, $t_{0,c}$, $U$ and $t_0$ identical; the bootstrap errors of the same size, every one below a step of its grid (10 m/s, 0.025 s) |
| P5 | `jointvs` end to end on the ladder of 1, 10, 100 (warm started, from the smoothest rung) | the same pick on every scan (10, 10); rms 0.349 against the program's 0.397, Vs within 7.4 per cent (median 0.4) |

P5 is the ladder's path, not the kernel's precision: on the first rung
(100, 100) the program stopped after six iterations by the rule of
0.2 per cent and `jointvs` after seven, and the warm start carried the
difference down the ladder, to a lower misfit at the same weights.
With the program's forward inside (P2) the ladder is reproduced to
$10^{-12}$, so a stopping rule that a forward difference of $10^{-4}$
can move is the program's own sensitivity, which the path gate of the
case study exists to measure (D6).

P3's difference is the forward: at one model the kernel and disba
differ by up to 1.5e-4 in an H/V peak (a parabola through an
ellipticity disba computes to about $10^{-5}$), and the Gauss-Newton
path carries that; the sensitivity and the Hutchinson estimate, which
are finite differences and random probes of the same Jacobian, move
most where the data say least. P2's companion differs by 8.5e-4: it starts at the pick
and takes Levenberg-Marquardt retries on a weakly smoothed rung, where
$10^{-12}$ is enough to change an accepted step.

Parity of the start column, `tests/tools/parity_start_column.py`
(outside `make check`), against the start of run1 and run5,
`REV2/c17_joint/run1/c17_run1_start.npz`, made 2026-10-07 04:26 MDT by
`fit_column` on the array rows of the c16 rule of that morning: the
sets c11 (the eikonal array medians, 21 rows), c13 (fjdisp, 7) and c14
(the GTI H/V median, 1), the c15 P refraction left out
(`start_skip_types`), Vp/Vs held at 1.8. The vector was rewritten the
next day with the sets c13 and c15 only (`c16_data.txt`, 2026-10-08
13:36 MDT), so the start of record comes from array rows that the
frozen vector no longer holds; on its seven fjdisp rows `fit_column`
picks 100 and another column. `--rows frozen` makes the column with
the same settings on those rows instead (the c15 refraction left out
as above): `jointvs` picks 100 there too. That column is the second
of the comparison D4 point 2 was ruled on, not a parity check; the script
then reports how far it lies from the start of record and fails only
when the tool does. The script writes packed files (the table, the
column and the ladder, kept with `--work`).

| | what | result |
|---|---|---|
| P6 | `jointvs startrule=powerlaw alphav=0.3 alphak=1e6` on those 29 rows, the program's ladder of ten weights (`warm=n flat=corner tolcost=0`, its fixed ellipticity grid) | the same pick (30); Vs within 0.33 per cent (median 0.026); rms 0.700 against the program's 0.711 |

Not run here: the full run5 on Wendian (`jointvs` against
`c17_run5.npz`, its 2048 cells and the ladder), which the Kilauea flow
`vs_inversion` sets up.

## 7. Provenance

The programs are the maintainer's, read in full (audit rule 4 of
`docs/design/cwp-cteam-audit.md`); `PROVENANCE.md` has the entry. The
kernel was written from the papers of sect. 8 and holds disba to
nothing but its outputs: no disba source was read, and none is in the
tree (ADR 0001 of `gabbro-inversion`, decision 3: "a clean-room
Rayleigh dispersion and ellipticity kernel from the published
methods, tested against disba as a black box").

## 8. Papers

- Aki, K., and Richards, P. G., 2002, Quantitative Seismology, 2nd
  edition: University Science Books.
- Brent, R. P., 1973, Algorithms for Minimization without Derivatives:
  Prentice-Hall.
- Dunkin, J. W., 1965, Computation of modal solutions in layered,
  elastic media at high frequencies: BSSA, 55, 335-358.
- Gardner, G. H. F., Gardner, L. W., and Gregory, A. R., 1974,
  Formation velocity and density: Geophysics, 39, 770-780.
- Hansen, P. C., 1992, Analysis of discrete ill-posed problems by means
  of the L-curve: SIAM Review, 34, 561-580.
- Haskell, N. A., 1953, The dispersion of surface waves on multilayered
  media: BSSA, 43, 17-34.
- Hestenes, M. R., and Stiefel, E., 1952, Methods of conjugate
  gradients for solving linear systems: J. Res. NBS, 49, 409-436.
- Hutchinson, M. F., 1990, A stochastic estimator of the trace of the
  influence matrix for Laplacian smoothing splines: Communications in
  Statistics, Simulation and Computation, 19, 433-450.
- Lysmer, J., 1970, Lumped mass method for Rayleigh waves: BSSA, 60,
  89-104.
- Marquardt, D. W., 1963, An algorithm for least-squares estimation of
  nonlinear parameters: J. SIAM, 11, 431-441.
- Park, C. B., Miller, R. D., and Xia, J., 1998, Imaging dispersion
  curves of surface waves on multi-channel record: SEG Expanded
  Abstracts, 1377-1380.
- Sanchez-Sesma, F. J., Rodriguez, M., Iturraran-Viveros, U., Luzon,
  F., Campillo, M., Margerin, L., Garcia-Jerez, A., Suarez, M.,
  Santoyo, M. A., and Rodriguez-Castellanos, A., 2011, A theory for
  microtremor H/V spectral ratio: application for a layered medium:
  Geophys. J. Int., 186, 221-225.
- Telford, W. M., Geldart, L. P., and Sheriff, R. E., 1990, Applied
  Geophysics, 2nd edition: Cambridge University Press.
- Thomson, W. T., 1950, Transmission of elastic waves through a
  stratified solid medium: J. Appl. Phys., 21, 89-93.

## 9. Decisions to rule

- **D1, placement.** The core now, as `raytomo` is, and
  `gabbro-inversion` when it has a build and the seam can reach it
  (sect. 1). Or the sibling first, with the core change to
  `gbcli_exec_python` and a pin bump.
- **D2, disba as an engine.** The kernel is slower than disba per
  column (about 0.08 s for 24 frequencies against 1 to 2 ms), and
  faster per finite-difference Jacobian, whose 45 columns it solves
  together (about 0.1 s). A run of the size of run5 is a Wendian job
  either way. An `engine=disba` option would need disba declared a
  dependency, which ADR 0001 of `gabbro-inversion` leaves to its own
  ADR; this spec adds none.
- **D3, leaky predictions.** The kernel gives no value where the
  program's disba gave a leaky one (77 cells of run5). Keep the
  physical rule, or have the inversion pull such a cell's half space
  up (a bound tied to the column's fastest layer, say).
  *Amended 2026-11-19 by the maintainer:* both, by `halffloor=`. The
  default `none` keeps the physical rule and the masked rows. The full
  run (Wendian job 3824694, the ladder at the run3 parameters) put up to 261 rows out of play, stalled the 30/30 and
  10/10 rungs after one iteration, and picked 100/10 at rms 0.936
  where run5 picked 30/10 at 0.869. On its rung models a floor at the
  layer above leaves 0, 0, 0 and 18 failed rows (300/300, 30/30, 10/10,
  100/10; 58 to 128 unfloored), a floor at the column's fastest layer
  none: the Kilauea rerun takes `halffloor=max`. The floor projects
  each trial model and floors the columns inside the forward, so a
  floored half space moves with the layer that holds it up.
- **D4, the start column.** An input here; `fit_column` could follow
  as a single-column mode, or the single-column ladder already in
  `jointvs` (no `cells=`) can make one.
  *Amendment proposed 2026-11-29 00:57 MST:* the second, with
  the two pieces the ladder lacked. `startrule=powerlaw` makes the
  program's start (the power law through the $\lambda/3$ points) and
  `alphav=` its pull toward that start; the defaults (`file`, 0) leave
  every run so far unchanged. On the array rows the start of record
  was fitted to, the single-column ladder reproduces it within 0.33 per
  cent (P6). The maintainer asked on 2026-11-28 to state the start in
  the papers with a note for now and to build the tool; the Kilauea flow
  makes the column with this and passes it as `start=` of the volume.
  Two points to rule: (1) the two options as named; (2) whether the
  flow keeps the rows of 2026-10-07 (the start of record) or fits the
  frozen vector's array rows (a new start, and a new model).
  *Ruled 2026-12-03 by the maintainer, point 1:* `startrule=powerlaw`
  and `alphav=` go in as named; the amendment is no longer a proposal
  on that point. *Ruled 2026-12-04 by the maintainer, point 2 (recorded
  2026-12-04 22:52 MST):* the Kilauea start column fits the array rows of
  2026-10-07, P6's rows, so the flow starts where the model of record
  started and P2, P3 and P5 still hold; the frozen vector's array rows
  are not used for it. The ruling followed a comparison of the two
  columns, each made by `startrule=powerlaw` with P6's settings: on the
  frozen vector's seven rows, whose $\lambda/3$ points all lie below
  1194 m, the column differs from the start of record by more than 5
  per cent in 18 of 22 layers and fits the rows of 2026-10-07 at an rms
  of 4.28, where the column made on them gives 0.70.
- **D5, the gathers of `refrhead`.** `offgather` bins every pair; the
  in-line selection about a persistent source (azimuth tolerance,
  master distance from the source, even and odd halves) is the
  program's `select_pairs` and `build_gathers`, a tool of its own.
- **D6, the stopping rule on the ladder.** P5 shows a warm-started
  ladder moved by a stop one iteration later. A fixed iteration count
  per rung is what the case study's fault 4 removed; a rung run to
  `tolcost=` and then one more uncapped iteration, or the path gate
  run on every full inversion, would make the pick's misfit a
  property of the weights rather than of the path.
  *Ruled 2026-11-28 by the maintainer:* the record is the picked rung
  iterated until the improvement stops. *Amended 2026-11-29:* the
  continuation becomes `polish=` (in the run of the ladder) and `init=`
  (from a rung or a run), sect. 4, J9. The Kilauea record was made by
  the continuation of `restart_eval.py` in kilauea-vs-2023, which calls
  the module's functions directly; `init=` from the checkpoint
  `rung_3_30.rsf` of job 4078996 at 3/30 with `niter=40 tolcost=0` is
  the same Gauss-Newton on the same inputs, and its parity with the
  record is the check that the tool makes the record by itself.
- **D7, an H/V peak at an end of the search window.** The program's
  rule takes the end as the peak, so the prediction is
  $f_{\rm obs}/$`fewin=` or $f_{\rm obs}\thinspace$`fewin=` whatever the model, a
  residual of $\ln(\texttt{fewin})/\sigma$ with no derivative. In the
  floored rerun of run5 (Wendian job 3873964) 203 of the 991 H/V rows
  sat at the window's lower end, 52 per cent of the sum of squares
  (rms 0.971; 0.676 without them); in the program's run5, 145 rows and
  49 per cent (0.869; 0.626). Take the end, treat it as no prediction,
  or grow the window.
  *Ruled 2026-11-27 by the maintainer:* grow it, by `fegrow=`. On the
  rerun's model the grown window finds the peaks of those rows at a
  median 0.34 of the measured one; `fegrow=` 1, 2 and 3 leave 36, 10
  and 2 rows without a peak and raise the H/V rms from 2.85 to 4.0, 4.6
  and 5.0, the misfit the end had hidden. The Kilauea rerun takes
  `fegrow=2`.
