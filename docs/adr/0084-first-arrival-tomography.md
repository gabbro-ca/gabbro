# ADR 0084: first-arrival tomography goes in `gabbro-active` as two tools, `gbfbtime` and `gbfbtomo`, by fast marching or shortest paths, with a model that says where it can be trusted

**Status:** accepted
**Date:** 2026-12-27, revised 2026-12-30, accepted 2027-01-01 (the
maintainer's ruling)
**Deciders:** aaronjgirard
**Related:** ADR 0062 (`raytomo`), ADR 0080 and ADR 0082 (what goes in
`gabbro-active`), issue #520 (refraction statics), issue #595 (the
path of a 2-D land line to a migrated stack),
gabbro-ca/gabbro-active#13 (statics from a velocity grid),
gabbro-ca/gabbro-active#17 (`fbtomo`, the first tool of this ADR),
`docs/specs/joint-vs-v1.md`

Updated 2026-12-30 21:47 MST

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

First arrivals constrain a section only where rays travel. Nodes below
the deepest ray, and a low-velocity zone under faster rock, take their
values from the start model and the smoothing, yet a plain output file
shows them with the same authority as nodes crossed by hundreds of rays.
The design constraint is therefore that every velocity the tools write
comes with a statement of where the data support it.

The first text of this ADR (2026-12-27) described one tool, `fbtomo`
(gabbro-ca/gabbro-active#17): shortest paths, a layered start from
`delaytime`, a mask from a seven-run spread, `agree=`, `jvsout=` and
`full=`. A second line of work in `gabbro-active` built the forward as
a tool of its own, by fast marching with the exact adjoint of its
march, and an inversion with an ensemble of perturbed starts and
picks, a checkerboard, coverage and a mask. Each had what the other
lacked. This revision describes the one capability made of both, on
the second line's code.

## Decision

1. **Two tools in `gabbro-active`, `gbfbtime` and `gbfbtomo`,** named
   after the core's `fbpick`. Only active surveys give first breaks
   from a known source time, so ADR 0080's rule places them there. They
   are written in C, as the sibling's hot loops are. The forward is a
   tool of its own because the tests, an example's synthetic picks,
   the checkerboard and statics from a velocity grid
   (gabbro-ca/gabbro-active#13) need it alone; its solver
   (`tools/fbtime/`) is the one the inversion calls.

2. **Input** is the `picktable` table (n1 = 4), or the forms that add
   each station's elevation (n1 = 6) and each pick's uncertainty
   (n1 = 7), or `delaytime`'s head-pick table (n1 = 3). The surface is
   a profile of position along the line and elevation, or a `geometry`
   station table with the line's keys; a station keeps its elevation
   on it. The model is $V_p$ on the nodes of a regular grid, depth on
   axis 1 below the grid's top, the highest surface point, whose
   elevation is the header key `top_elevation`; nodes above the
   surface are air.

3. **Forward: the user chooses the solver** (`solver=`), the same in
   both tools and in every forward the inversion runs.
   - `solver=march`, the default: fast marching (Sethian 1996) with
     the second-order upwind stencil (Sethian 1999) through the ground
     alone, started from straight rays within `r0=` node spacings (6)
     whose segments cross no air. A ray is traced down the time
     gradient, and its lengths on the nodes are its Fréchet row. The
     march's own updates, differentiated and walked back in their
     order of acceptance, give the exact gradient of a weighted sum of
     times by one backward pass per source.
   - `solver=paths`: shortest paths on the same nodes (Moser 1991),
     each node joined to every primitive offset of up to `star=`
     spacings (5), an edge's time its length times the mean slowness of
     24 midpoints, taken only where it stays in the ground. A ray is
     its path, and its row is the exact derivative of its time. In a
     homogeneous medium on square nodes a path is never early and at
     most $1/\cos(\tfrac12\arctan(1/r)) - 1$ late for star order $r$,
     0.49% at $r=5$. The paths have no adjoint and no Fresnel volumes,
     so `method=adjoint` and `fresnel=` are refused with them.
   - Measured on the two synthetic examples, the paths' accuracy did
     not pay for their cost: over the nodes both masks keep, their
     median error was 0.5 point below the march's on one example and
     0.1 below and 4.5 above on the two runs of the other, at 4.7 to
     12 times the march's wall time. On a 30 degree flank, at stations
     7 to 14 m up from a source at its foot, the paths are 0 to 0.475%
     above the path in the ground where the march is 11.7 to 13.9%.
     Fast marching stays the default for its cost and for its adjoint.

4. **Topography.** A station stays at its own elevation on the
   profile: where the profile lies above its column's first ground
   node, by up to a node, the band between them is ground at that
   node's slowness; a profile higher above the model's ground, or a
   station above the grid's first row, is refused.
   Moving the stations down to the grid's staircase instead was
   measured on the example's line at 3.17 ms early a pick. The output's
   first axis is depth below the highest surface point, and that
   elevation is written in the header.

5. **Inversion.** The unknowns are slowness on coarse nodes, every
   `ncell=` nodes of the forward grid, read bilinearly onto it. The
   objective is the picks' misfit over their uncertainties, with
   Huber's (1964) weights for outlying picks, plus $\lambda^2$ times the
   model's roughness and $\epsilon^2$ times its change from the start.
   - `method=rays`: each update traces every pick's ray and solves the
     linearized problem by CGLS (Paige and Saunders 1982), $\lambda$
     falling from strong to weak over the updates (Zelt and Barton
     1998), the run stopping where the misfit per pick reaches 1 or
     after `niter=`. `fresnel=` widens each row to its Fresnel volume
     at a frequency (Schuster and Quintus-Bosz 1993; Watanabe and
     others 1999) until an update no longer lowers the misfit, and the
     run goes on with thin rays.
   - `method=adjoint`: the same objective, its gradient from the
     adjoint of each source's march (Leung and Qian 2006; Taillandier
     and others 2009), stepped by L-BFGS (Nocedal 1980; Liu and Nocedal
     1989) with Armijo's (1966) line search.
   - The inversion of `fbtomo`, Gauss-Newton in $\ln s$ by LSQR, is not
     carried; its choice of the weight is (item 6).

6. **The weight and the start.** By default $\lambda$ follows the
   schedule of item 5. `choose=lcurve` takes one weight instead, the
   corner of the L-curve (Hansen 1992) over a ladder from smoothest to
   roughest, each rung started from the last, and `choose=chi` the
   smoothest rung with $\chi^2 \le 1$, as `fbtomo` did. The default start is
   $v_0 + g z'$ below the surface, fitted to the direct waves through
   the top layer the picks show and to every pick below it; `start=`
   reads a model, and `refractor=` with `v1=` builds the two-layer
   model of `delaytime`.

7. **Where the model can be trusted.** Beside the model the tool
   writes:
   - an ensemble (`nens=`) of inversions from perturbed starts and
     perturbed picks, seeded so that a run repeats exactly; the model
     is the mean of the members that fit (`chimax=`), the spread
     (`sdout=`) their deviation, and a member that does not fit is
     left out and named;
   - a checkerboard (`checker=`) on the same geometry, noise and
     settings, and its recovery per node;
   - the coverage (`covout=`) and, for the rays, the directions and the
     ways the rays cross each node;
   - a mask (`maskout=`): the mean, NaN where the coverage, the spread
     or the checkerboard says the picks do not constrain it, or, for the
     rays, where rays cross from one side only (`twoway=`);
   - `agree=` with `maxdiff=` (from `fbtomo`): another run's model, from
     another start, as one more rule of the mask, a node left out where
     the two differ by more than `maxdiff=` times their mean, its grid
     checked before the inversion.

   The ensemble perturbs the picks as well as the start (Korenaga and
   others 2000 also randomize the picks). On `fbtomo`'s example the spread
   of one start family passed nodes that were off by 30% or more, and
   on that example `agree=` removes few of them (43 of the 246 such
   nodes of one run, and 3 of the 152 that a seven-member ensemble's
   spread kept): the two starts are off alike at the refractor's top.
   The checkerboard measures that resolution where it runs.

8. **To `jointvs`.** Given the user's cells (`jvscells=`) and depths
   (`jvsdepth=`), `gbfbtomo` writes rows of type 4 (P refraction): the
   mean kept $V_p$ in a window about each depth below the profile, the
   spread as the sigma, with a floor, and no row where the window is
   mostly left out (`jvsout=`). The rows are appended to the
   dispersion table with `cat`.

9. **To full-waveform inversion (FWI).** `full=` writes the unmasked
   mean, depth by distance in m/s, the air filled from the ground below
   it, as float: the layout `acoustic2d` and `elastic2d` read.

10. **Before the tools are merged:** a spec with reference cases and
    tolerances written before the code (homogeneous medium, linear
    gradient, two layers, a hill, a pocket of air, the rows against
    finite differences), `gabbro-active`'s
    `docs/specs/first-arrival-tomography-v1.md`; and two synthetic
    examples under the flow engine whose `check.py` holds $V_p$ to the
    known model where the mask keeps it and the bad zones to the mask:
    a line through a complex near surface, and `fbtomo`'s line over a
    refractor with a hidden low-velocity zone.

## Alternatives

- **Shortest paths alone,** the first text of this ADR. The ray that
  gives the time is the row of $J$, which fast marching gives only
  through its traced rays; but the paths have no adjoint, cost 4.7 to
  12 times the march on the examples, and their accuracy did not pay for
  that cost there. So they are an option and not the default.
- **Fast marching alone.** Behind the air on steep ground near a
  source the march is late, 11.7 to 13.9% at stations up a 30 degree
  flank from a source at its foot, where the paths are 0 to 0.475%
  (item 3).
- **`fbtomo`'s inversion and ensemble.** Gauss-Newton in $\ln s$ by LSQR,
  and a mask from seven runs about one start. Kept from it: the layered
  start, the choice of the weight, `agree=`, `jvsout=`, `full=` and the
  profile from a `geometry` table; replaced: the inversion and the
  ensemble, by the ones with the larger test base and the checkerboard.
- **Extending `raytomo`.** Straight rays and station-pair input are both
  wrong for this problem, and ADR 0062 keeps them as that tool's
  contract.
- **The core.** Nothing in a passive record feeds these tools today.

## Limitations

- A low-velocity zone beneath faster material is not recovered from
  first arrivals alone, because the earliest path goes around it or
  over it. On `fbtomo`'s example the masks keep none of it at the
  example's noise seed, though at one of four other seeds the default
  start's keeps 38.2%; unmasked, the model holds it at 2114 and 2281 m/s
  from the two starts, where the truth is 1200.
- A thin, sharp, slow top layer comes out too fast while the picks fit
  and the members agree. On the example's line, between the shots,
  about 14% with 10 m cells (13.9 to 14.6% in the rays' runs, 14.8
  and 16.6% by the adjoint state) and 11% with 5 m cells, with the
  members' spread there 0.66 to 1.4%, so neither the spread nor the
  mask shows it.
- `method=adjoint` traces no rays, so its mask has no rule of direction
  and keeps ground crossed from one side only: on the example's full
  line 900 of the 1063 weathered nodes beyond the outermost shots, at
  942 m/s where the truth is 700. A line on stderr says so.
- On slopes of 30 degrees and more the march's times are late by up to
  2.7% on a flank and 14% at stations up the flank from a source at its
  foot; at the foot the paths are 0 to 0.475% (item 3).
- Where a station lies more than half a node above its column's first
  ground node, the times at offsets of 5 to 15 m are about 1 ms early
  on a 2.5 m grid against a 0.625 m one; at offsets up to 10 m such
  picks are 0.67% of the example's full line's. How much of that early
  belongs to the 0.625 m grid's own error has not been established.
- Surface sources and receivers sample mostly near-horizontal and
  turning paths, so lateral resolution is better than the sharpness of
  interfaces in depth. A sharp step is smeared over about a cell: at
  the example's weathered base, 900 to 2000 m/s within one 10 m cell,
  the masked mean is 23.1% rms off, 0.97 times the floor of any model
  on those cells, and the mask keeps those nodes, which the picks
  constrain at the cells' scale.
- The spread measures dependence on the start, the picks' noise and
  the weight. It is not a posterior uncertainty, and a bias shared by
  every member (pick error, anisotropy, structure out of the plane)
  does not appear in it.
- The survey is projected onto one line and sources lie at the surface.
  A crooked line or deep shot holes are outside this design.

## References

- Armijo, L., 1966, Pacific Journal of Mathematics 16(1), 1-3,
  doi:10.2140/pjm.1966.16.1.
- Hansen, P.C., 1992, SIAM Review 34(4), 561-580,
  doi:10.1137/1034115.
- Huber, P.J., 1964, Annals of Mathematical Statistics 35(1), 73-101,
  doi:10.1214/aoms/1177703732.
- Korenaga, J. et al., 2000, J. Geophys. Res. 105(B9), 21591-21614,
  doi:10.1029/2000JB900188.
- Leung, S. and Qian, J., 2006, Communications in Mathematical Sciences
  4(1), 249-266, doi:10.4310/CMS.2006.v4.n1.a10.
- Liu, D.C. and Nocedal, J., 1989, Mathematical Programming 45(1-3),
  503-528, doi:10.1007/BF01589116.
- Moser, T.J., 1991, Geophysics 56(1), 59-67, doi:10.1190/1.1442958.
- Nocedal, J., 1980, Mathematics of Computation 35(151), 773-782,
  doi:10.1090/S0025-5718-1980-0572855-7.
- Paige, C.C. and Saunders, M.A., 1982, ACM Trans. Math. Softw. 8(1),
  43-71, doi:10.1145/355984.355989.
- Schuster, G.T. and Quintus-Bosz, A., 1993, Geophysics 58(9),
  1314-1323, doi:10.1190/1.1443514.
- Sethian, J.A., 1996, Proceedings of the National Academy of Sciences
  93(4), 1591-1595, doi:10.1073/pnas.93.4.1591.
- Sethian, J.A., 1999, Level Set Methods and Fast Marching Methods,
  second edition: Cambridge University Press.
- Taillandier, C., Noble, M., Chauris, H. and Calandra, H., 2009,
  Geophysics 74(6), WCB1-WCB10, doi:10.1190/1.3250266.
- Watanabe, T., Matsuoka, T. and Ashida, Y., 1999, SEG Technical
  Program Expanded Abstracts 1999, 1402-1405, doi:10.1190/1.1820777.
- Zelt, C.A. and Barton, P.J., 1998, J. Geophys. Res. 103(B4),
  7187-7210, doi:10.1029/97JB03536.
