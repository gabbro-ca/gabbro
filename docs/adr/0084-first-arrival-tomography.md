# ADR 0084: first-arrival traveltime tomography (`fbtomo`) goes in `gabbro-active`, with shortest-path rays and a section blanked where the picks do not support it

**Status:** proposed (waiting for the maintainer's ruling)
**Date:** 2026-12-27
**Deciders:** aaronjgirard
**Related:** ADR 0062 (`raytomo`), ADR 0080 and ADR 0082 (what goes in
`gabbro-active`), issue #520 (refraction statics),
gabbro-ca/gabbro-active#13 (statics from a velocity grid),
`docs/specs/joint-vs-v1.md`

Updated 2026-12-27 15:32 MST

## Context

`fbpick` picks first breaks, `picktable` gathers them into one table of
source position, receiver position, offset and time, and `delaytime`
fits one refractor under a layer of constant velocity $V_1$. A line
whose near-surface velocity varies with depth and along the line needs a
$V_p$ section from the same picks.

Neither tomography tool in the core computes a traveltime from a shot.
`raytomo` integrates slowness along straight rays between station pairs
(ADR 0062), and `eikonal` differentiates observed station-pair
traveltimes. First arrivals in the near surface turn in the velocity
gradient and travel along refractors, so straight rays put the velocity
at the wrong depth, and the forward solver has to bend with the model.

First arrivals constrain a section only where rays travel. Cells below
the deepest ray, and a low-velocity zone under faster rock, take their
values from the start model and the smoothing, yet a plain output file
shows them with the same authority as cells crossed by hundreds of rays.
The design constraint is therefore that the default output carries a
velocity only where the data support one.

## Decision

1. **One tool, `fbtomo`, in `gabbro-active`.** Only active surveys give
   first breaks from a known source time, so ADR 0080's rule places it
   there. It is written in C, as the sibling's hot loops are.

2. **Input** is the `picktable` table. The surface is a table of
   position along the line and elevation, or a `geometry` station table;
   without one the line is flat. The model is a 2-D grid of constant
   slowness cells under that surface.

3. **Forward: shortest paths on the grid** (Moser 1991). Nodes lie on
   the cell corners, and each node connects to every primitive offset of
   up to `star=` cells (default 5). An edge costs the sum over cells of
   length times slowness, and an edge along a cell boundary takes the
   smaller of the two slownesses, so head waves travel at the faster
   velocity. Sources and receivers are added at their exact positions.
   The solver runs from whichever of sources and receivers has fewer
   distinct positions, by reciprocity. The limited set of directions can
   only lengthen a path: in a homogeneous medium on square cells (the
   default, `dz=` equal to `dx=`) the time is too long by at most $1/\cos(\tfrac12\arctan(1/r)) - 1$ for star order $r$, which
   is 0.49% at $r=5$ and 0.19% at $r=8$.

4. **Topography.** Cells above the surface are air and no path crosses
   them. The output's first axis is depth below the highest surface
   point, and that elevation is written in the header.

5. **Inversion: regularized least squares** in $m = \ln s$, $s$ the
   slowness, by Gauss-Newton. Each step solves

   $$\min_{\delta m} \Vert W(J\,\delta m - r)\Vert^2 + \lambda^2 \Vert D(m + \delta m - m_0)\Vert^2 + \mu^2 \Vert m + \delta m - m_0\Vert^2$$

   with LSQR (Paige and Saunders 1982), where $J$ holds the ray length
   in each cell times its slowness, $r$ the time residuals, $W$ the pick
   weights $1/\sigma$ with Huber (1964) reweighting for outlying picks,
   $D$ the first differences (horizontal weighted more than vertical),
   $m_0$ the start model and $\mu$ a small damping. The smoothing acts
   on the departure from $m_0$, so a cell the data do not reach stays
   near its start value and shows up in the spread of item 7.

6. **The weight $\lambda$** is found on a ladder from smoothest to
   roughest, each rung started from the last. The default takes the
   corner of the L-curve (Hansen 1992), as `raytomo` does; `choose=chi`
   takes the smoothest model with $\chi^2 \le 1$ for the stated
   `sigma=`.

   **Start model.** The default is $v(z) = v_0 + kz$ below the surface,
   fitted to the picks with $t(x) = (2/k)\,\mathrm{asinh}(kx/2v_0)$.
   `start=` reads a model from a file, and `refractor=` with `v1=`
   builds the two-layer model of `delaytime`. A comparison with
   `delaytime` uses the gradient start, so that the two results are
   independent.

7. **Support and uncertainty.** A cell is supported when both of these
   hold:

   - at least `minhit=` picks have a ray through it in the chosen model
     (default 3);
   - its velocity, over seven inversions, has a relative standard
     deviation of at most `maxspread=` (default 0.1): the chosen one;
     four at the chosen $\lambda$ from the start model multiplied by
     0.75, by 1.33, by a factor rising from 0.7 to 1.3 with depth and by
     one falling from 1.3 to 0.7; and two from the start model itself at
     $\lambda/3$ and $3\lambda$.

   The main output holds $V_p$ in supported cells and 0, the family's
   "no data", elsewhere. Hit count, spread, predicted times and the
   L-curve are side outputs. The unmasked model is written only when
   `full=` names a file, and its header says that it is a start model
   rather than a result.

   The ensemble varies one start model, so it cannot show what a
   different kind of start would give. `agree=` takes the `full=`
   section of a second run and blanks each supported cell where the two
   differ by more than `maxdiff=` (default 0.2). On the synthetic
   example this was needed: cells the ensemble passed were off by 30%
   or more near the refractor, and a gradient start read the refractor
   24% slow while a layered start read it 9% fast.

8. **To `jointvs`.** Given the user's `cells=` table and a list of
   depths, `fbtomo` writes rows of type 4 (P refraction): the mean
   supported $V_p$ in a window of depth about each, with the ensemble
   spread as the relative sigma (with a floor), and no row where the
   window is mostly unsupported. The rows are appended to the dispersion
   table with `cat`.

9. **To full-waveform inversion (FWI).** The `full=` output is depth by
   distance in m/s, filled above zero (air cells take the surface value
   below them), which is the layout `acoustic2d` and `elastic2d` read.

10. **Before the tool is merged**: a spec with analytic reference cases
    and tolerances written before the code (homogeneous medium, linear
    gradient, two layers), and a synthetic example with topography, a
    refractor and a low-velocity zone whose `check.py` holds $V_p$ to
    the known model in supported cells.

## Alternatives

- **A fast-marching eikonal solver.** It has no direction-limited error,
  but the upwind scheme, the source singularity and ray tracing through
  the time field are three places for the forward and the Jacobian to
  disagree. With shortest paths the ray that gives the time is the row of
  $J$. The price is the bounded positive bias of item 3.
- **Extending `raytomo`.** Straight rays and station-pair input are both
  wrong for this problem, and ADR 0062 keeps them as that tool's
  contract.
- **The core.** Nothing in a passive record feeds this tool today.

## Limitations

- A low-velocity zone beneath faster material is not recovered from first
  arrivals alone, because the earliest path goes around it or over it.
  The mask reduces the chance of reporting the start model as a result
  there but cannot find the zone, so the example shows this case.
- The spread measures dependence on the start model and on $\lambda$. It
  is not a posterior uncertainty, and a bias shared by every member (pick
  error, anisotropy, structure out of the plane) does not appear in it.
  The advantage is its cost, a small multiple of one inversion. Korenaga
  et al. (2000) also randomize the picks, which we leave for later.
- The survey is projected onto one line and sources lie at the surface.
  A crooked line or deep shot holes are outside this design.
- Surface sources and receivers sample mostly near-horizontal and
  turning paths, so lateral resolution is better than the sharpness of
  interfaces in depth.

## References

- Hansen, P.C., 1992, SIAM Review 34(4), 561-580,
  doi:10.1137/1034115.
- Huber, P.J., 1964, Annals of Mathematical Statistics 35(1), 73-101,
  doi:10.1214/aoms/1177703732.
- Korenaga, J. et al., 2000, J. Geophys. Res. 105(B9), 21591-21614,
  doi:10.1029/2000JB900188.
- Moser, T.J., 1991, Geophysics 56(1), 59-67, doi:10.1190/1.1442958.
- Paige, C.C. and Saunders, M.A., 1982, ACM Trans. Math. Softw. 8(1),
  43-71.
