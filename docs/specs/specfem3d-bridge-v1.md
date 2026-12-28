# The SPECFEM3D and MTUQ bridges: spec, v1

Updated 2026-12-14 15:35 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed; amended 2026-12-02 09:49 MST with sect. 11, the survey mode (issue #194), its conventions ruled by the maintainer 2026-12-02 09:40 MST; amended 2026-12-14 15:35 MST with sect. 11.11, DAS rows on the survey mode, marine only (issue #247), ruled by the maintainer 2026-12-14.** Written in an agentic session on the
maintainer's instruction of 2026-11-16 ("we can absolutely just run
SPECFEM and bring the results in. Just have the python call it"), so
that the moment tensors of the Kilauea onset paper are computed
through gabbro. It lands in the draft pull request with the code it
specifies (`python/gabbro/bridge/`, `python/gabbro/io/sac.py`), and
ADR 0075 records the placement; sect. 9 lists what the
maintainer's review rules on.

## 1. What the bridges are

Two outside programs are run at arm's length, never linked, vendored,
bundled or imported (`docs/design/dependency-policy.md`):

- **SPECFEM3D Cartesian** (GPL-3.0), the spectral-element solver,
  from the user's own build, named by `SPECFEM_BIN`.
- **An MTUQ driver**: a program that imports MTUQ (BSD-2-Clause) and
  therefore ObsPy (LGPL-3.0, barred as a gabbro dependency), run with
  the interpreter of the user's own environment, named by
  `MTUQ_PYTHON`, from its folder, `MTUQ_HOME`.

gabbro writes the files each reads, runs them as separate processes,
and reads their output back as RSF. Both bridges are numpy only.

The SPECFEM3D bridge has two modes. The earthquake mode of sects. 2
to 6 computes Green's functions for a moment-tensor inversion. The
survey mode of sect. 11 (added 2026-12-02 09:49 MST) writes one
survey, a source with its wavelet and receivers, over a marine or a
land model, and reads the records back as RSF gathers. The two
modes use different frames (sect. 11.2).

The method is the maintainer's: his Kilauea scripts `mt_sf3d_build.py`
(the deck), `mt_sf3d_collect.py` (the import), `mt_sf3d_client.py`
(the MTUQ client of the imported Green's functions) and the r3_mt
drivers `m1_run.py`, `m1_refine.py`, `m1_batch.py` (the inversion);
`PROVENANCE.md` names each. Ahmed Ahmed's SPECFEM2D bridge in
`CWP_CTEAM/m8r_specfem2d/` was read for its behaviour only (its
README): the deck is written and inspectable before any CPU is spent,
the binaries and the launcher are resolved first with clear errors,
resolution and stability are checked, the outputs state their sign
and time conventions, and an existing run can be imported. No code of
it was copied.

## 2. The frame

- $x$ east and $y$ north, in metres, from an origin $(E_0, N_0)$ in a
  UTM zone: $x = E - E_0$, $y = N - N_0$, with $E, N$ from the
  geographic position by Kruger's series to fourth order in the third
  flattening (Karney, 2011), WGS84.
- $z$ is elevation in metres, up.
- Source depth is in kilometres below the free surface, as the solver
  takes it.
- The solver runs with its UTM projection suppressed, so the frame's
  metres are what it reads as coordinates; the zone is written to
  both parameter files for the record.

## 3. The deck

`write_deck(root, vp, vs, rho, top, mesh, frame, settings, stations,
par_template, mesh_par_template)`.

**Models.** `vp`, `vs` and `rho` are RSF cubes on one grid (sect. 4,
**Physics**), $n_1 = x$,
$n_2 = y$, $n_3 = z$ (elevation, rising), in m, m/s and $\text{kg/m}^3$. A
`unit=` key or an axis unit in km, km/s or $\text{g/cm}^3$ is refused, and
so is a model whose largest vp is under 100 or largest rho under 100
(km/s or $\text{g/cm}^3$ by the look of it). The grid is written as the
solver's tomography file, $x$ fastest, then $y$, then $z$ from the
bottom, one line per node: its position, with the decimals that hold
every node of its axis (**Numbers**, below), then vp, vs and rho to
one decimal (`%.1f`). `top` is the topography, an RSF
surface $n_1 = x$, $n_2 = y$, in m.

**Mesh** (`Mesh`): the block's south-west corner $(x_0, y_0)$, widths
$(l_x, l_y)$, elements across at the surface, the bottom elevation,
the flat inner interfaces (bottom first), the element rows per layer
(bottom first, one more than the inner interfaces), the doublings
(element rows from the bottom at which the mesh doubles; rows at or
below one are twice as wide), and the MPI slices. The topography is
the top interface, written on its own grid, $x$ fastest; each flat
interface is a 2 by 2 grid over the block.

**Templates.** The two parameter files are never written from
nothing: the user's `Par_file` and a `Mesh_Par_file` of their
installation are patched key by key (`patch_keys`), a trailing
comment kept; a key not found exactly once is refused, naming it, so
a template of another version fails loudly. The material and region
rows that follow `NMATERIALS` and `NREGIONS` are replaced in place
(`replace_block`): one tomography material, one region over the
whole block. Every key the bridge sets is in `par_file()` and
`mesh_par()`; `Settings.par` adds or overrides any other. The
templates are read and patched after the checks of sect. 4 and before
any file is written, as in the survey mode (sect. 11.4): a template
that cannot be read (a file not there, say) is refused in one
sentence naming it (`par_template (path): cannot be read (...)`), a
template missing a key is refused naming the key, each with nothing
written, and a folder that already held a deck keeps every byte.

**Changed 2026-12-13 23:44 MST (issue #466).** The templates were
patched as their files were written, after `tomography_model.xyz`
and the interface files (and, for `Par_file`, after
`Mesh_Par_file`): a `Mesh_Par_file` without `NEX_XI` or a `Par_file`
without `NSTEP` was refused with those files written, a folder that
looked half built, and over a deck of another model it replaced that
deck's `tomography_model.xyz` under its `deck.json`. Each is now
refused with the folder as it was. A deck that builds writes the
same files as before, byte for byte.

**Changed 2026-12-14 00:05 MST (after issue #466, decided on the
maintainer's rules 2026-12-13).** A template file that could not be
read ended in python's `FileNotFoundError` (or another error of the
reading), where the survey mode refuses it in one sentence. It is now
refused the survey mode's way, naming the template and its path,
both in one sentence when both cannot be read, before any file is
written. A deck whose templates read writes the same files as before.

**Numbers.** A number keeps the decimals its file has always carried
when they hold it, so a deck those decimals held is the same to the
byte. A number they cannot hold takes the fewest decimals that do, in
the same form, fixed point staying fixed point with no exponent. What
holding a number means depends on where it comes from:

- A number the caller gives (the time step, a grid spacing, the near
  corner and the widths of the block, the absorbing-layer thickness,
  the elevation of a flat interface, the half duration, a source
  depth, the force) is held when its text reads back as the same
  double.
- A number the bridge computes from given ones carries the rounding
  of that arithmetic, one or two units in its last place, and is held
  when its text reads back within that rounding: four spacings of
  doubles at the largest magnitude that entered the computation. For
  a node $o + d\thinspace i$ that is the largest coordinate of its
  axis, the origin among them; for a far corner $x_0 + l_x$ the
  largest of the corner, the width and their sum; for the depth
  $-z_{\rm bottom} / 1000$ and for a moment in dyne cm the result,
  since the rounding of a quotient or a product scales with it. A
  grid at decimal origins and spacings ($o = -4000.3$ and $d = 50$,
  or $o = 0$ and $d = 0.1$) is therefore written to one decimal, as
  it always was, and the corner $0.1 + 0.2$ is `0.3d0`.

The decimals each file has always carried:

- `Par_file`: `DT` six. A step of $3.125 \times 10^{-4}$ s is
  `DT = 0.0003125`. `f0_FOR_PML` and the values of `Settings.par` are
  written as python prints them, which reads back as given.
- `Mesh_Par_file`: the four corners of the block, `DEPTH_BLOCK_KM`
  and the three absorbing-layer thicknesses one, each followed by
  `d0` as before. The far corners and the depth are computed. A
  bottom at $-4050$ m is `DEPTH_BLOCK_KM = 4.05d0`.
- `CMTSOLUTION` and `FORCESOLUTION`: the half duration and the depth
  four (the depth on the `PDE` line three), a moment `%.6e` (computed,
  the unit moment times $10^7$), the force `%.3e`. A half duration of
  $2.5 \times 10^{-5}$ s is `0.000025`.
- The tomography file: the spacing of its header one. Each axis one,
  when one decimal holds every node of it, and otherwise the fewest
  that do, axis by axis; the node lines and the origin and the end
  of the header carry the decimals of their axis, so the header and
  the lines agree. A grid at 12.25 m in $z$ alone writes its nodes
  `%.1f %.1f %.2f` and its header origin in $z$ `-4000.00`.
- `interfaces.dat`: the corner and the spacing of each grid one, and
  the elevation of a flat interface in its file one, all given.
- `interface_top.dat`: each elevation of the topography two.
- The integer keys none: `NEX_XI`, `NEX_ETA`, `NPROC_XI`,
  `NPROC_ETA`, `NZ_DOUBLING_1`, `NZ_DOUBLING_2` and
  `UTM_PROJECTION_ZONE` of `Mesh_Par_file`, and `NPROC` and
  `UTM_PROJECTION_ZONE` of the two `Par_file`s. A count or a zone
  given as a whole float, and a zone given as bytes, is written as
  its integer (`nex_x = 16.0` is `NEX_XI = 16`, a zone of `b'5'` is
  `5`), and a zone given as text as given.

Two kinds of value stay at fixed decimals whatever they are, being
data or derived and not parameters the checks hold the deck to: vp,
vs and rho on a node line and their extremes in the header (`%.1f`),
and the frame positions of the
stations and the sources, which come from the projection (`%.3f`,
half a millimeter). The topography's elevations are data held to the
precision of the four-byte floats an RSF file holds: each keeps two
decimals when they hold it as a four-byte float, and otherwise takes
the fewest that do, elevation by elevation, so relief finer than a
centimeter is kept and an elevation of whole centimeters is written
as it always was.

Changed 2026-12-02 23:05 MST (issue #192): the elevations were
written with `%.2f`, so relief finer than a centimeter was lost: a
block 1 m wide whose topography rose 50 mm in steps of 6.25 mm was
meshed on 6 levels of whole centimeters, up to 5 mm off. A topography
whose elevations are not whole centimeters, such as a DEM read as
four-byte floats, now writes more decimals per elevation (three to
five for most elevations between 0 and 4000 m, more near zero); one
of whole centimeters is written to the byte as before.

Changed 2026-12-03 11:53 MST (issue #220): a count or a zone given as
a whole float passed the checks of sect. 4 and was written as python
prints the float, `NEX_XI = 16.0`, `NPROC_XI = 2.0`, `NPROC = 4.0`,
`NZ_DOUBLING_1 = 4.0` and `UTM_PROJECTION_ZONE = 5.0`, keys that have
always carried an integer, and a zone given as bytes, which the
checks read as its integer, as `UTM_PROJECTION_ZONE = b'5'`. The
issue found that a list-directed read of gfortran 16.2.0 into an
integer refuses `16.0` and reads `16`; no SPECFEM3D program was run
on either. Such a deck is now the deck of the integers, every file to
the byte but `deck.json`, which records the inputs as given; a deck
of integers, or of a zone given as text, is written as before.

The files of one example of the SPECFEM3D repository
(`EXAMPLES/applications/meshfem3D_examples/simple_model`, read
2026-12-01) carry such values in fixed point with none to five
decimals, with and without `d0` (`DT = 0.03`, `0.33333d0`, `0.005d0`,
`30.d0`), and with an exponent only in the moments and the force, so
no new form enters a deck. The manual's chapters on the mesher and on
the tomography file, read the same day, give the keys and the layouts
and no number format. A list-directed read of gfortran 16.2 returned
the same double for every text the bridge writes of 6018 numbers
tried on 2026-12-01, with and without `d0`, down to
$5 \times 10^{-324}$; no SPECFEM3D program was run on them.

Changed 2026-12-01 10:38 MST (issue #141): `DT` was written
with `%.6f`, so a step of $3.125 \times 10^{-4}$ s became `0.000313`
and one of $4 \times 10^{-7}$ s `0.000000`, while `NSTEP` and the
Courant number of sect. 4 used the step as given; the half duration,
depth, moment and force of a source were rounded the same way.

Changed 2026-12-01 10:40 MST (issue #142): the header of the tomography file and the
grid lines of `interfaces.dat` were written with `%.1f`, so a spacing
of 12.25 m became 12.2 and the header contradicted its own node
count; the node lines and the flat interfaces were rounded the same
way.

Changed 2026-12-01 10:41 MST (issue #143): `DEPTH_BLOCK_KM` was written with
`%.1fd0`, so a bottom at $-4050$ m was meshed at $-4000$ m while the
checks of sect. 4 and `deck.json` described the deeper block; the
corners of the block and the absorbing-layer thickness were rounded
to 0.1 m the same way.

Changed 2026-12-01 11:03 MST (issues #142 and #143, and the moment of #141): the
first fixes held computed numbers to the last place as well. A node
of a grid at $o = -4000.3$, $d = 50$ was written
`5949.6999999999998181` where one decimal was right to
$2.3 \times 10^{-13}$ m, so the node lines of such a grid were three
times as long and its deck no longer the one written before; the
corner $0.1 + 0.2$ was `0.30000000000000004d0`, and a moment of
$9.5 \times 10^{21}$ N m `9.500000000000001e+28`. Computed numbers
are now held to the rounding of their arithmetic, and the origin and
the end of the tomography header carry the decimals of their axis.

**Stations.** `STATIONS` lists `S0001`, `S0002`, ... in the order
given, network `Settings.network`, $y$ then $x$ in the frame, at the
surface. `station_map.csv` maps each code to the station's id
(`net.sta.loc`), latitude, longitude and frame position.

**Sources.** One run per unit source per position,
`runs/<position>_<source>/`, sharing the deck's databases by symbolic
links:

| source | file | value |
|:--|:--|:--|
| `Mrr`, `Mtt`, `Mpp`, `Mrt`, `Mrp`, `Mtp` | `CMTSOLUTION` | one element of `Settings.m0_unit` N m (written in dyne cm, $\times 10^7$), the others zero; $r$ up, $t$ south, $p$ east |
| `Fe`, `Fs`, `Fz` | `FORCESOLUTION` | `Settings.f_unit` N along east, south (the north direction $-1$) and up |

Every source is a smoothed step of half duration `Settings.hdur`
(`force_stf` 2 for the forces, the same Heaviside as the moments).

**`deck.json`** records the settings, the mesh, the frame, the input
paths, the tomography extremes, the checks, and this spec's path. It
is json (RFC 8259), which has no number that is not finite, so such a
float in a deck that builds (an infinite limit of sect. 4, `pml_m` and
`pml_f0` under Stacey, an `f_unit` that only warns, a `t_min_s` of the
checks from an infinite `ppw_warn`) is written as the json text that
names it, `"NaN"`, `"Infinity"` or `"-Infinity"`, and never as a bare
word. `write_source` reads that text back as the float where a number
is expected (the settings but `network`, `absorbing`, `event_time`
and `par`, the mesh, the frame, the checks and the tomography), and
still takes a bare `NaN` or `Infinity` of a `deck.json` written
before. A deck with no such value writes its `deck.json` the same to
the byte as before.

Changed 2026-12-04 17:49 MST (issue #328): python's `json` wrote such
a float as the bare word `NaN`, `Infinity` or `-Infinity`, which RFC
8259 json does not hold (its sect. 6), so a reader that holds to it
refused the `deck.json` of a deck that builds: `cfl_refuse = inf`,
`ppw_warn = -inf` (and the `t_min_s` it gives each layer), `pml_m`
and `pml_f0` NaN under Stacey, and an `f_unit` of NaN. The survey
mode's `deck.json` (sect. 11.4) did the same with its limits.

## 4. The checks (`check_deck`)

Every refusal is collected and raised together, before any file is
written.

- **Values**: a value of `Mesh`, `Frame` or `Settings` that the deck
  reads and that cannot work is refused in one sentence naming it and
  its value (`Settings.dt = nan: the solver time step [s] must be
  finite and above zero`). Each is tested for what it must be, since
  a NaN fails every comparison: `dt`, `t_rec`, `dt_sample` and `fmax`
  finite and above zero, and `t_rec` and `dt_sample` no more steps of
  `dt` than a double holds ($t_{\rm rec} / \Delta t$ and
  $\Delta t_{\rm sample} / \Delta t$ finite); `hdur` finite and not
  negative (zero is a step); `m0_unit` finite, and finite in the dyne
  cm of the stand-in `CMTSOLUTION`, which carries $10^7$ times it
  (below zero it works, divided back out on import); under a C-PML,
  `pml_m` and `pml_f0` finite and not negative; the corner
  $(x_0, y_0)$, `z_bottom` and each inner interface finite; $l_x$ and
  $l_y$ finite and above zero; `nex_x`, `nex_y`, `nproc_x`, `nproc_y`
  and the rows of each layer and of each doubling whole numbers of at
  least 1, and the two counts the deck makes of them and writes as
  integers, `NPROC` of the `Par_file`s (`nproc_x` times `nproc_y`)
  and the rows of the region row of `Mesh_Par_file` (the sum of the
  rows per layer), no larger than a double holds; the UTM zone a
  whole number from 1 to 60, and the frame origin finite; and the
  four limits, `ppw_warn`, `ppw_refuse`, `cfl_warn` and `cfl_refuse`,
  each a number and not NaN, since a NaN limit switches its check off
  without a word. An infinite limit can work and is taken
  (`cfl_refuse = inf` refuses no Courant number), and so can an
  integer too large for a double, which compares as one.
  The elevations of the topography, and the origin and the spacing of
  each axis of the model (each of vp, vs and rho) and of the
  topography, are tested the same way: one that is not finite is
  refused, naming the axis, or the count of such elevations and the
  place of the first. A number given as text is refused where the
  bridge computes with it; where it writes the value as given or
  converts it itself, text that reads as a number is taken, as it
  always was (the zone, read with `int()`, `pml_f0`, and the latitude
  and longitude of a station or a source position). Under Stacey
  `pml_m` and `pml_f0` are not read. A check that would read a
  refused value is not made, and every other check is: the cover
  along $x$ when $y_0$ or $l_y$ is refused, the placement along $x$
  when $y_0$, $l_y$ or the northing $n_0$ is (and the same along $y$),
  the order of the inner interfaces and the highest one under the
  topography when `z_bottom` is; the cover along an axis of the
  topography or the model that is refused; the highest inner
  interface under the topography, the model top, a source's depth and
  the checks of the top layer when an elevation is; the start and the
  top of the model when its $z$ axis is; and the checks per layer
  (below) when a value they do not read is: the Courant number when
  `fmax`, `ppw_warn` or `ppw_refuse` is refused, the resolution when
  `dt`, `cfl_warn` or `cfl_refuse` is, the refusal of either when its
  warning limit is and its warning when its refusal limit is, both in
  every layer but the bottom one when `z_bottom` is, and both in
  every layer but the top one when an elevation is; every layer reads
  the widths, `nex_x`, `nex_y`, the inner interfaces, the layers, the
  doublings and the model's $z$ axis.
- **Run values**: `f_unit` and `force_stf` are read by the force runs
  alone, and the moment runs divide by `m0_unit`. An `f_unit` that is
  not finite or is zero, a `force_stf` that is not a whole number, and
  a zero `m0_unit` do not refuse the deck: each warns, naming the
  value and the runs `write_source` refuses (the force runs, or the
  moment runs), and the deck and the other runs are written as before
  (sect. 6 reads any subset of the nine).
- **Geometry**: one more layer than inner interfaces; at most two
  doublings, inside the block's rows; $n_{ex}$ a multiple of the
  slices times $2^{\rm doublings}$; interfaces rising strictly and
  below the lowest topography; the topography and the model covering
  the block; a model top under the highest topography is a warning.
- **Physics**: vp, vs and rho on one grid, each axis the same
  $(o, d, n)$ and each array the same shape (an axis whose origin or
  spacing is refused under **Values** compared by its $n$ alone),
  refused otherwise in one sentence naming the three grids, and then
  neither the ratio below nor the checks per layer, which read vs at
  vp's nodes, are made; every value finite and positive (a fluid,
  $v_s = 0$, is not supported); $v_p / v_s > \sqrt{4/3}$ (a positive
  bulk modulus).
- **Placement**: every station and source inside the block and
  outside the absorbing layer (C-PML, inside the block); every source
  below the surface and above the bottom layer. A station whose
  latitude or longitude is not finite, and a source position whose
  latitude, longitude or depth is not finite, is refused as such.
  `check_deck` applies the rule to the stations and to the positions
  given to `write_deck`, and `write_source` to the position of its
  run (below).
- **Time**: `dt_sample` a multiple of `dt`. A step count
  $\mathrm{round}(t_{\rm rec} / \Delta t)$ above $2^{31} - 1 = 2147483647$,
  the largest four-byte signed integer, builds and warns, naming
  `NSTEP` and `NTSTEP_BETWEEN_OUTPUT_SEISMOS`, which both `Par_file`s
  carry it as, `t_rec` and `dt`: what xspecfem3D reads `NSTEP` into we
  haven't clarified yet. Nothing is refused for it, and a count of
  $2^{31} - 1$ or fewer warns of nothing.
- **Resolution and stability, per layer.** With $N = 5$ GLL points per
  element edge, the largest element dimension $h_{\max}$ (horizontal
  size, doubled below each doubling; vertical size from the layer's
  thickest point), the smallest $h_{\min}$, the slowest $v_s$ and the
  fastest $v_p$ of the model nodes in the layer's elevation band:

    $$n_\lambda = \frac{v_{s,\min}\thinspace(N-1)}{f_{\max}\thinspace h_{\max}}, \qquad C = \frac{v_{p,\max}\thinspace\Delta t}{g\thinspace h_{\min}}, \qquad g = \frac{1 - \sqrt{3/7}}{2},$$

    the GLL points per shortest shear wavelength at `fmax` and the
    Courant number over the smallest GLL spacing $g\thinspace h_{\min}$ (Komatitsch
    and Tromp, 1999, for the GLL points and the spacing). Below
    `ppw_warn` (5) warns, below `ppw_refuse` (3) refuses; above
    `cfl_warn` (0.45) warns, above `cfl_refuse` (0.6) refuses. The
    limits are this bridge's own conservative choices, not
    measurements of the solver; the Kilauea deck of the model D runs
    passes them (sect. 10: 6.6 points and a Courant number of 0.37 in
    its upper layer). `deck.json` prints every number, so a reader can
    judge them. They read the block and the model, so they are made
    only when no check of either refuses the deck (**Geometry**,
    **Physics**, and the units of sect. 3); a refusal of the **Time** or
    the **Placement** does not stop them, and **Values** says which of
    them a refused value leaves out.

`write_source` refuses, before it writes a run, a position whose
latitude, longitude or depth is not finite, a position the
**Placement** rule refuses (outside the block or inside its absorbing
layer, above the surface or within the bottom absorbing layer), and a
value of the deck's frame or settings that this run's source file
takes and that cannot work: `zone`, `e0`, `n0` and `hdur` for every
run; `m0_unit` finite and not zero, and finite in dyne cm, for a
moment run; `f_unit` finite and not zero and `force_stf` a whole
number for a force run. A value the run does not read is not tested,
so a zero `m0_unit` does not stop a force run. A `deck.json` written
before these checks, or edited by hand, can hold any of them, and
`check_deck` only warns of the run values. The position is placed as
`check_deck` places it, in the same sentences, with the block, the
frame and the settings of `deck.json` and the lowest topography its
checks record (`z_top_m` of the top layer, the same number). A value
of `deck.json` the placement reads and that cannot work is refused
naming it, as `check_deck` refuses it: the corner $(x_0, y_0)$, $l_x$
or $l_y$, `z_bottom`, `pml_m` under a C-PML, an `absorbing` that is
neither `pml` nor `stacey`, and a lowest topography recorded that is
not finite. A bound that reads such a value is left out and every
other bound is made, as in `check_deck`, and the depth is left out
when `deck.json` records no checks. Every reason is given at once.

**Changed 2026-12-03 00:42 MST (issue #191).** These values were
tested by comparisons, which are false for a NaN, or not at all. On
the code before:

- Ended in an error of python's own: a NaN or zero `dt`, a NaN or
  infinite `t_rec` or `dt_sample`, a zero `fmax`, `nex_x`, `nex_y`,
  `nproc_x` or `nproc_y`, and with no station a zero `lx` or `ly`
  (`ValueError`, `OverflowError`, `ZeroDivisionError`); a zone that
  is not a UTM zone (NaN, 0, 61), in the projection's `ValueError`,
  which with no station came after seven files of the deck were
  written; and a number given as text for `dt`, `t_rec`,
  `dt_sample`, `hdur`, `m0_unit`, `pml_m`, `fmax`, a corner, a width,
  `z_bottom`, an inner interface, a count, `e0`, `n0`, a source depth,
  or a zone `int()` cannot read (`'5.0'`) (`TypeError`, `ValueError`).
- Written into the deck as `nan` or `inf`: a NaN `z_bottom`
  (`Mesh_Par_file`); with no station, a NaN corner or width
  (`CMTSOLUTION`, `Mesh_Par_file`, `interfaces.dat`) and a NaN or
  infinite `pml_m` (`Mesh_Par_file`); a NaN inner interface
  (`interface_1.dat`); a NaN or infinite `hdur` or `m0_unit`
  (`CMTSOLUTION`); a NaN or infinite `pml_f0` (`Par_file`).
- Built, though the deck cannot work: a `dt_sample` of 0
  (`NTSTEP_BETWEEN_OUTPUT_SAMPLE = 0`); a negative `nex_x` or `nex_y`
  (`NEX_XI = -16`), `nproc_x` or `nproc_y`, `pml_m`, `hdur` or
  `pml_f0`; with no station, a negative width, and a NaN or infinite
  `e0` or `n0`, which places every source at `nan`; a `pml_f0` given
  as text that is no number, written as given; a layer or a doubling
  of 4.5 rows; a zone of 5.5; and a NaN `fmax`, with no resolution
  check.
- Refused by a sentence about something else: a negative `dt` as
  giving no time step; a negative `dt_sample` as not a multiple of
  `dt`; a NaN or fractional `nex_x` or `nproc_x` as not a multiple of
  the slices; a NaN, zero or negative width, a NaN corner, `pml_m`,
  `e0` or `n0` as every station outside the block; a NaN layer, or one
  of 0 rows or fewer, as a doubling outside the block's rows; an
  infinite corner, width, `z_bottom` or inner interface by the cover,
  order or height check it fails; an infinite or negative `fmax` as
  too few points per wavelength; a NaN station or source position as
  outside the block, and a NaN source depth as above the surface.
- The runs: `write_source` wrote a force run with a NaN, infinite or
  zero `f_unit` as its force and a `force_stf` of 2.5 as code 2, and
  ended in a `TypeError` or `ValueError` for a NaN, `None` or text
  `force_stf` and a `None` or text `f_unit`; it wrote a moment run
  with a zero `m0_unit`, by which the import divides; it wrote a
  source position that is not finite, and a NaN frame origin or half
  duration of `deck.json`, into `CMTSOLUTION` and `FORCESOLUTION` as
  `nan`, and a negative half duration as given; and it ended in the
  projection's `ValueError` for a zone that is not a UTM zone.

Each now has the sentence of its own value, and the checks that do
not read it are still made, the checks per layer among them: a NaN
`hdur` beside a Courant number above its limit gives both reasons,
where the Courant number was the one reason given before. The checks
per layer are also made beside a refusal of the time or the
placement, which stopped them before (a station outside the block
hid a Courant number above its limit); a refusal of the geometry or
the physics still stops them. A run value (`f_unit`, `force_stf`, a
zero `m0_unit`) warns and refuses only the runs that read it: a deck
for the moment runs alone still builds with no usable force, as it
did. No value that built a correct deck is refused, and text the
bridge has always taken (a zone of `'5'`, a `pml_f0` of `'0.5'`, the
coordinates of a station or a position as text) builds the same deck:
the deck files of every case of `tests/bridge/test_bridge.py`, and the
files of every survey of `tests/bridge/test_specfem3d_survey.py`, are
the same to the byte.

**Changed 2026-12-03 11:53 MST (issue #220).** Four kinds of value
were still compared and not tested, or not checked at all (a fifth,
a whole float in an integer key, is in sect. 3). On the code before:

- A NaN elevation of the topography was written into
  `interface_top.dat` as `nan`, and into `deck.json`, which then held
  NaN and was not json; a NaN spacing of an axis of the topography or
  the model was written into `interfaces.dat` or the tomography file
  as `nan`. Beside a NaN elevation, the top layer's element sizes
  came from its horizontal size alone, so its Courant number of 1.042
  at $\Delta t = 0.025$ s, which refuses, was taken as 0.521 and only
  warned, and a source at 1 km depth was refused as above the
  surface. Three model files whose $z$ spacing was NaN were refused
  as on different grids after the deck's folders were made.
- A NaN limit switched its check off without a word, and `deck.json`
  held it as NaN (ruled by the maintainer 2026-12-03 04:33 MST for
  the 2-D twin, issue #213, and applied here: a NaN limit is
  refused).
- A record or a sample interval of more steps of `dt` than a double
  holds ($t_{\rm rec} = 10^{300}$ s at $\Delta t = 10^{-10}$ s) ended
  in python's `OverflowError`, and a unit moment of $10^{302}$ N m
  wrote `Mrr: inf` into the stand-in `CMTSOLUTION` and into each
  moment run. `nproc_x` and `nproc_y` whose product overflows were
  written `NPROC = inf` into both `Par_file`s, and rows per layer
  whose sum overflows (`layers = [1e308, 1e308]`) ended in python's
  `OverflowError` after the tomography file and the interface files
  were written.
- `write_source` wrote the run of a position outside the block or
  above the surface (ruled by the maintainer 2026-12-03 07:29 MST on
  issue #220: it refuses a position the **Placement** rule refuses,
  as `write_deck` does), and the run of any position from a
  `deck.json` whose corner, width, bottom, C-PML thickness, kind of
  absorbing layer or recorded lowest topography cannot work.

Each is now refused in a sentence naming it before any file or
folder is made, and the checks that read it are left out; a count or
a zone given as a whole float, and a zone given as bytes, is written
as its integer (sect. 3). No value that built a correct deck is
refused: an infinite limit builds as before, and so does an integer
limit too large for a double; a limit given as text, or `None`, which
ended in python's `TypeError`, is refused as not a number. The deck
files of every case of `tests/bridge/test_bridge.py` before this
change, and the files of every survey of
`tests/bridge/test_specfem3d_survey.py`, are the same to the byte.

**Changed 2026-12-04 17:45 MST (issue #329, ruled by the maintainer
2026-12-03 23:16 MST).** A step count of any size a double holds was
written into `NSTEP` and `NTSTEP_BETWEEN_OUTPUT_SEISMOS` with no word:
$t_{\rm rec} = 2$ s at $\Delta t = 10^{-10}$ s built with
`NSTEP = 20000000000`, and $t_{\rm rec} = 10^{290}$ s one of 301
digits. Such a deck still builds with the same files, and its checks
now warn of the step count (**Time**); if the solver's integer is
later shown to be four bytes, the warning becomes a refusal by a
ruling of its own.

**Changed 2026-12-04 17:51 MST (issue #330).** The grids of vp, vs
and rho were compared only by `write_tomography`, which `write_deck`
calls after `check_deck` has passed and the deck's folders are made.
Three cubes on different finite grids (vs on a $z$ spacing of 410 m
beside 400 m, or rho on 15 $z$ nodes beside 14) passed `check_deck`,
were refused alone (a refusal of `check_deck` hid theirs), and left
the deck folder and five folders in it; vp and vs of different shapes
ended in numpy's `ValueError` at the ratio $v_p / v_s$. Each is now
refused by `check_deck` (**Physics**) with every other reason, before
any file or folder, and the checks that read vs or rho at vp's nodes
are left out. Cubes not on one grid could never be written as the one
tomography file, so no deck that built is refused; `write_tomography`
keeps its own refusal.

## 5. The run

`Install.resolve()` takes `SPECFEM_BIN` (the folder of `xmeshfem3D`,
`xgenerate_databases` and `xspecfem3D`) and `SPECFEM_LAUNCH` (the
words before a program, such as `mpirun -np 1`; none runs a serial
build directly), and refuses, before anything runs, a missing folder,
a missing program, or a launcher that is neither an executable path
nor on `PATH`. `run_mesher(root)` runs the first two in the deck
folder, logs to `OUTPUT_FILES/mesh.log` and `gendb.log`, and records
`mesh_done.json`; `run_solver(run)` runs the solver in a run folder
and writes `OUTPUT_FILES/done` when it exits 0 and its
`output_solver.txt` holds its closing line; a run with `done` is not
run again, and a failure is retried once after a pause (runs sharing
one database folder can collide as they start).

## 6. The import and the Green's functions

`import_position(runs, position, station_map, out)` reads the nine
runs of one position (or any subset, in the order given) and writes
one RSF cube:

| axis | label | samples |
|:--|:--|:--|
| $n_1$ | `time` [s] | the solver's interval; $t = 0$ is the source's origin time, the centre of its step; the axis spans the union of the sources' records (below) |
| $n_2$ | `component` | `Z` up; `R` radial, pointing from the source to the station; `T` transverse, `R` turned 90 deg clockwise seen from above |
| $n_3$ | `source` | `Mrr`, `Mtt`, `Mpp`, `Mrt`, `Mrp`, `Mtp`, `Fe`, `Fs`, `Fz` |
| $n_4$ | `station` | the station map's order |

The samples are displacement per unit moment, m/(N m), or per unit
force, m/N: the solver's displacement divided by `m0_unit` or
`f_unit`. The radial and transverse components are rotated from east
$e$ and north $n$ with $\phi$ the azimuth at the station toward the
source (Vincenty, 1975, WGS84):

$$ R = -e\sin\phi - n\cos\phi, \qquad T = -e\cos\phi + n\sin\phi. $$

**Each source's own record.** The solver starts a run at a time set
by its source: the Kilauea force runs (a Heaviside, `force_stf` 2)
begin at $-0.150$ s and the moment-tensor runs at $-0.200$ s, both
1600 samples at 0.025 s. The runs of one source share one time axis
(refused otherwise); different sources must share the interval and
sit on one sample grid. The cube's time axis covers all of them, and
outside its own record a trace holds its first or last sample. The
header keys `source_t0`, `source_dt`, `source_n` and `source_k0`
give each source's first time, interval, sample count and offset
into the cube, so the record is recovered exactly (the SAC export of
sect. 7 writes each source on its own record).

The header carries the position (`position`, `src_lat`, `src_lon`,
`src_depth_km`), the axis names (`components`, `sources`), the
stations (`stations`, `station_lat`, `station_lon`, `station_az`,
comma lists), the units, and this spec's path. `station_lat` and
`station_lon` are the station map's positions as given: six decimals
(0.1 m) when they hold one, and otherwise the fewest decimals that
do, as the source's position is written in full; `station_az` has
nine. Changed 2026-12-02 23:07 MST (issue #192): they were written
with `%.6f`, so a station surveyed to $10^{-8}$ deg (a millimeter)
was recorded up to 5.6 cm off in each coordinate and 7.9 cm in
position, and the header's azimuths, computed from
the full positions, were not those of its own positions. A position
of six decimals or fewer is written as before; the SAC export of
sect. 7 takes the full position into its four-byte `stla` and `stlo`.
A run with no
`done` marker is refused unless `require_done=False`; so is a station
with other than one seismogram per channel, or a seismogram on
another time axis.

**An existing run** is imported the same way, given its station map
and the network, unit moment and unit force its runs were written
with (`network=`, `m0_unit=`, `f_unit=`), since it has no
`deck.json`.

## 7. The MTUQ bridge

**Green's functions out** (`export_greens`): each cube is written as
`<dir>/<position>/<net.sta.loc>.<C>.<source>.sac`, one SAC file per
station, component and source (`docs/specs/sac-v1.md`), with `b` the
first time, `delta` the interval, the source and station positions
and the azimuth, and the index `<dir>/positions.json`, position name
to `lat`, `lon`, `depth_km`, `n_sta`. This is the layout the
maintainer's `Client3D` (`mt_sf3d_client.py`) reads. The source depth
is in `evdp` in km (stated 2026-12-01): the SAC manual gives `evdp`
in kilometers, "previously meters", and MTUQ's SAC reader
(`mtuq/io/readers/SAC.py`, read 2026-12-01) multiplies it by 1000 to
get meters, so a depth written in m would be read a thousand times
too deep. An index that does not read as a json object is refused in
one sentence that names it (`MtuqError`), before any file is written.

**The driver contract.** A stage is

    <MTUQ_PYTHON> <MTUQ_HOME>/<script> --par <run par> [--stage <stage>]

run in `MTUQ_HOME`, with `NUMBA_NUM_THREADS` and `OMP_NUM_THREADS` set
to the task's threads, MKL and OpenBLAS to one, under `nice`, and
without `PYTHONPATH` or `PYTHONHOME`: the driver runs in its own
environment, and a folder on gabbro's path can shadow its packages
(a flow folder holding a work folder named `mtuq` did, in the first
gpu2 run). `Driver.resolve` refuses an interpreter that cannot import
`mtuq.Origin`. The
stages are `scan` and `post` (the scan script) and `refine` (the
refine script). The run par is the template's keys with the bridge's
overrides (`write_par`), and a `_gabbro` key saying which were set;
a template that does not read as a json object is refused, naming it.
The refine stage must write, in the par's `out_dir`,
`refine_<run_name>.json` (at least `delta_95`, and `best_depth_km`,
`ess`, `best_full`, `dbic_at_zbest`, `fit_ok` when it has them) and
`refine_lune_<run_name>.npz` with arrays `gamma`, `delta` [deg] and
`logw` (the log importance weights of the posterior samples).

**The posterior back** (`import_posterior`): an RSF histogram on the
lune (Tape and Tape, 2012), $n_1$ = $\gamma$ from $-30$ to $30$ deg,
$n_2$ = $\delta$ from $-90$ to $90$ deg, cell centres on the axes, the
normalized weights summed per cell (the cells sum to one); the
header carries the 95 per cent interval of $\delta$, the best
solution, the depth, the effective sample size and the $\Delta\text{BIC}$ of
each family. Each value is written as a finite number: a json number
as given, and text that reads as a number (as the text of an array
is read, below) as that number; NaN and the infinities, which json
does not hold but python writes and reads in it (`NaN`, `Infinity`),
are no finite number. `delta_95` is required (below); the others are
written when the json has them: `null` is absent, and a value that
is not a finite number, a `best_full` or a `dbic_at_zbest` that is
not a json object, or a family whose name makes no header key
(letters, digits and underscores, a dot written `p`) is left out of
the header and said once through `log`, naming the file, the key and
the value, since the histogram does not need them. `fit_ok` is a
flag, read by its json form: a json boolean, the numbers 1 and 0,
and text that reads as one of them (`"true"` or `"false"` in any
case, or a number as above, blanks around it set aside) are written
as that flag, 1 or 0, and `null` or no `fit_ok` as 0; anything else
(a list, an object, NaN, other text or another number) is left out
of the header and said once through `log` in the same way. Nothing
of it is refused. Changed 2026-12-04 17:41 MST (issue #326, ruled by
the maintainer 2026-12-03 23:16 MST): `fit_ok` was written 1 when it
was true by python's truth, so the text `"false"` or `"0"`, a
nonempty list or object, NaN and any number but 0 were written 1
without a note. Changed 2026-12-03 11:34 MST
(issue #217): the summary was written as the json gave it: text
quoted and a boolean as 1 or 0, NaN and the infinities as `nan` and
`inf`, and a `null` left out, so a `delta_95` of text, a boolean,
NaN, an infinity or a `null` gave no interval of $\delta$ in the
header; an object or a list ended in a `TypeError` of the RSF
writer, and a family whose name makes no header key in the writer's
`RsfError`, which named neither the file nor `dbic_at_zbest`. A
`best_full` that was not a json object, `null` among them, ended in
an `AttributeError`, and so did a `dbic_at_zbest` that was not one,
except an empty one, `0` or `false`, which was read as absent
without a note.

A sample that cannot be placed or weighted is dropped and counted,
not refused: one whose $\gamma$, $\delta$ or log weight is NaN, or
complex with an imaginary part that is not zero, whose log weight is
$+\infty$, or that lies off the lune ($\gamma$ outside $-30$ to $30$
deg, $\delta$ outside $-90$ to $90$ deg; the edge is on it). An array
whose imaginary parts are all zero is read as its real parts. The
weights are normalized over the samples kept, so the cells
sum to one whatever was dropped. A log weight of $-\infty$ is a
weight of zero and is kept. The header key `nsamples` is the number
of samples kept and `ndropped` the number dropped, 0 when none, and
`import_posterior` says the count once on stderr (its `log`) when it
is not zero. Changed 2026-12-01 10:45 MST (issue #145): the weights were normalized
before the samples off the lune fell out of the histogram, so its
cells summed to less than one, and one NaN log weight, or log
weights all $-\infty$, made every cell NaN; `nsamples` counted every
sample each time. Changed 2026-12-03 10:54 MST (issue #217): a complex value was
read as its real part, under numpy's `ComplexWarning`, so a sample
whose imaginary part was not zero was placed on the lune.

Refine output that breaks the contract above is refused in one
sentence that names the file (`MtuqError`): either file missing, a
json that does not read as json or holds no `delta_95` pair of
finite numbers (the value and its index named), an npz
that does not read as one (empty or cut short among them) or lacks
one of the three arrays, an array that does not read from it, the
npz being damaged (each array is read to its end, where zipfile
checks its CRC, before numpy reads it), or not as numbers (named with
the file), arrays of different lengths, no samples at all, or no
sample kept
with a weight above zero (every log weight $-\infty$, or every sample
dropped). An array of text that reads as numbers is read as those
numbers. Changed 2026-12-01 10:43 MST
(issue #148): a json with no `delta_95`, arrays of different lengths
and an npz with no samples ended in a `KeyError` or a numpy
`ValueError` that named neither the file nor the contract. Changed
2026-12-02 23:03 MST (issue #192): a json that was not json ended in
a `JSONDecodeError` (a `UnicodeDecodeError` when it was binary), an
array of text that did not read as numbers in a numpy `ValueError`
(an array of python objects the same, a structured one in a
`TypeError`), and an npz that was not one in a numpy `ValueError`
whose message suggests loading the file with pickles allowed, or in
a `TypeError` when a `.npy` was written in its place (2026-12-02
23:14 MST); an empty npz ended in an `EOFError` and one cut short in
a zipfile `BadZipFile`. Changed 2026-12-02 23:55 MST (issue #192):
an npz whose array was damaged in the zip ended in a `BadZipFile`
(a bad CRC) or a `zlib.error` (a deflate stream that does not
decompress), and the index of `export_greens` and the template of
`write_par`, read as json the same way, ended in a `JSONDecodeError`
that named no file, or in a `TypeError` or an `AttributeError` when
they held json that was not an object. Changed 2026-12-03 00:56 MST
(issue #192): numpy reads an array only as far as its header says,
and zipfile checks an array's CRC only at its end, so the damaged
header of an array longer than zipfile's reads of 4096 bytes (1000
samples are 8128 bytes) ended in a
`tokenize.TokenError` or a `SyntaxError`, or, naming a narrower type,
was read in part and imported without a word; damage to what the
central directory says of an array's compression, flags or version
ended in a `NotImplementedError` or a `RuntimeError`. Each array is
now read to its end before numpy reads it, and whatever else stops
the npz or an array from reading is refused in the same sentences; a
file the system will not open is python's own error, as the json's
is.

## 8. Tests and the parity case

`tests/bridge/test_bridge.py` (`make bridge`) needs neither program:
SAC from struct-packed fixtures both ways and both byte orders;
geodesy against Vincenty's worked example and the projection's
symmetries; a deck from a small model and stand-in templates written
for the suite, file by file; the refusals of sect. 4, each by its reason;
each value of sect. 4 that cannot work (a number given as text among
them), and a station or a source position that is not finite,
refused alone by the sentence of its value with no file written, and
several at once in one error; a refused value beside a fault that
does not read it (falling interfaces or one above the topography
with a NaN `z_bottom`, a block too wide in $x$ with a NaN $y_0$ or
$l_y$, a station far north with a NaN $x_0$, a station and a source
far east with a NaN $n_0$, a Courant number too high in layer 2 with
a NaN `hdur`, `fmax` or `z_bottom`, a zone of 61 or an `nproc_x` of
0, and too few points per wavelength with a NaN `dt`), each reason
given and no other, with the controls that no layer gives a reason
beside an `nex_x` of 0 or a fault of the geometry, nor the bottom
layer beside a NaN `z_bottom`; the same Courant number beside a
station far north, a station whose longitude is NaN and a
`dt_sample` that is not a multiple of `dt`, both reasons given; each
run value warned of by a deck whose files are the base deck's (but
for the stand-in `CMTSOLUTION` of a zero `m0_unit`, which carries
it), its runs refused by `write_source` and the other kind written;
and in
`write_source`, from a `deck.json` that holds it, each value a run
reads (the zone, the frame origin and the half duration for both
kinds, `m0_unit` for a moment, `f_unit` and `force_stf` for a force),
refused with no run written while the other kind is written, and
five at once in one error. Of issue #220: an elevation, or the origin
or spacing of an axis of the topography or the model, that is not
finite (three RSF files among them), each limit given as NaN and two
given as text and as `None`, and a record, a sample interval, a unit
moment, an `NPROC` and a sum of rows that overflow a double, each
refused by the sentence of its value with no file written and the
checks that do not read it made; `write_source` refusing a position outside the
block, in its absorbing layer at a side or at the bottom, or above
the surface, for both kinds of run, with the controls that
`write_deck` refuses the same positions and that sources at depths 0
and 2.999 km are written, and naming each value of a `deck.json` that
its placement reads and that cannot work (a corner, a width,
`z_bottom`, `pml_m`, `absorbing`, the lowest topography recorded),
the bounds that do not read it made. Beside them, the controls that
values at the edge of what works build (a half duration of zero, a
unit moment and force below zero, a C-PML of zero, a source at depth
zero, a unit moment of $10^{301}$ N m, and an `NPROC` and a sum of
rows that a double holds), that the limits (infinite ones and an
integer one too large for a double among them), and `pml_m` and
`pml_f0` under Stacey, change no file,
and that the text the bridge has always taken (a zone of `'5'`, a
`pml_f0` of `'0.5'`, the coordinates of a station and a position)
builds the base deck; numbers
the decimals of their file cannot hold (a time step, the half
duration, depth, moment and force of a source, the spacings of a
model and a topography, a block corner and width, an inner
interface, a block bottom, an absorbing-layer thickness) read back
from the deck as given, every node line of the tomography file among
them; relief finer than a centimeter in the topography, on a block
1 m wide and on the suite's, read back as four-byte floats, and
elevations of whole centimeters written as two decimals give them;
numbers the bridge computes (the nodes of grids at decimal
origins and spacings, a far corner, a depth, a moment) written as
their decimals always were, the tomography files the same to the
byte as the one-decimal formats give; a count or a zone given as a
whole float, and a zone given as bytes, giving the deck of the
integers; step counts of $2^{31}$, $2 \times 10^{10}$ and $10^{300}$
built into both `Par_file`s with a warning naming `NSTEP`,
`NTSTEP_BETWEEN_OUTPUT_SEISMOS`, `t_rec` and `dt` (issue #329), with
the controls that $2^{31} - 1$ steps and the suite's 400 warn of
nothing; vp, vs and rho on different grids (vs on a $z$ spacing of
410 m, vs or rho on 15 $z$ nodes, vs an array of 15 $z$ nodes on the
axes of 14) refused by the sentence naming the three grids with no
folder made, beside a NaN `dt` with both reasons, and alone beside a
ratio $v_p / v_s$ and a Courant number that would refuse, with those
two as the controls on one grid, `check_deck` alone refusing them and
`write_tomography` keeping its own refusal (issue #330); the
`deck.json` of decks that build with an infinite limit
(a numpy `float32` one among them), with `pml_m` and `pml_f0` NaN
under Stacey and with an `f_unit` of NaN, read as RFC 8259 json, each
such value the text that names it, read back by `write_source` as the
float, with the controls that a base `deck.json` is written as
before, that a bare `NaN` of a `deck.json` written before is still
read and that a `network` of `"NaN"` stays text (issue #328); the
installation
refused three ways; the full run plumbing through stand-in programs;
the import of a stored tiny run (`tests/bridge/data/tiny_run`, closed
forms) sample for sample, and its header's station positions as the
station map gives them, of four decimals and of eight; the SAC layout
read back; a stand-in
driver through its three stages and its posterior imported; refine
output that breaks the contract of sect. 7 refused, case by case, a
damaged npz among it, of arrays of three samples and of 2000 (one bit
flipped in a header or in the central directory, a header naming a
narrower type, stored and deflated; the same arrays undamaged, and
beside a damaged fourth array, imported), and an index or a template
that does not read as a json object;
samples with a NaN, an infinite weight, a position off the lune or an
imaginary part that is not zero dropped and counted, the histogram
that of the samples kept; a `delta_95` that is not a pair of finite numbers refused, and
a value of the summary that is not a finite number, a `best_full` or
a `dbic_at_zbest` that is not a json object, or a family whose name
makes no header key, left out of the header and said. Two legs
run when their environment says so and announce their skip
otherwise: `SPECFEM_BIN` (a real run on a small homogeneous block, the
P onset against distance over $v_p$) and `GB_SF3D_PARITY`
(`tests/bridge/parity.py`). The survey mode has a suite of its own,
`tests/bridge/test_specfem3d_survey.py`, also run by `make bridge`
(sect. 11.8).

**The parity case.** The Kilauea model D runs of the onset
earthquake hv73444992 at its best position (`c992_ep0np1`, five
depths, nine sources each, 182 stations; Wendian
`rev3/mtuq_agu26/sf3d_pml/D`) imported by `import_position` against
the Green's functions `mt_sf3d_collect.py` made of the same runs:
every trace within $10^{-6}$ of its peak, every time axis equal
(sect. 10 holds the result).

## 9. For the maintainer's review

1. The placement (ADR 0075): the core, as python, beside `gabbro.io`.
2. The check limits of sect. 4 and their defaults.
3. Whether the driver contract of sect. 7 should be the r3_mt
   chain's, or a smaller driver of gabbro's own that imports MTUQ
   and runs in the user's environment, kept outside the gabbro
   package (it would import ObsPy).
4. Whether the bridges should also be registry tools (`gb sf3ddeck`,
   `gb sf3dimport`), or stay a python API for flows.
5. Ahmed Ahmed's SPECFEM2D bridge: the audit records his Apache-2.0
   grant of 2026-09-24 (`docs/design/cwp-cteam-audit.md`, the
   `m8r_specfem2d/` section) while the files themselves carry no
   licence text; it could become `gabbro.bridge.specfem2d` once the
   grant is in the files.

## 10. The parity result

Run 2026-11-16 20:36 to 20:42 MST, Wendian job 3798692 on g001, one
cpu: `tests/bridge/parity.py` on the model D runs of
`rev3/mtuq_agu26/sf3d_pml/D` (the paper's, solved 2026-11-09) against
the folders `mt_sf3d_collect.py` wrote in its `gf/`.

| position | traces | identical to the bit | worst $\lvert\text{difference}\rvert$ / peak | time axes differing |
|:--|--:|--:|--:|--:|
| `c992_ep0np1_z060` | 4914 | 2400 | $1.11 \times 10^{-7}$ | 0 |
| `c992_ep0np1_z100` | 4914 | 2554 | $1.18 \times 10^{-7}$ | 0 |
| `c992_ep0np1_z140` | 4914 | 2602 | $1.05 \times 10^{-7}$ | 0 |
| `c992_ep0np1_z180` | 4914 | 2596 | $9.86 \times 10^{-8}$ | 0 |
| `c992_ep0np1_z220` | 4914 | 2535 | $1.04 \times 10^{-7}$ | 0 |

Every trace agrees to within one unit in the last place of a
four-byte float. The traces that are not identical differ by that
one unit: the azimuth of the rotation comes from Vincenty's iteration
here and from ObsPy's geodesic there, which agree to $2 \times 10^{-9}$
deg (`python/gabbro/bridge/geodesy.py`'s provenance entry), and the
rotation itself matches ObsPy's to the bit on the same azimuth. The
parity run found the one thing the first import got wrong: the force
runs start 0.05 s after the moment runs, which sect. 6's per-source
records now carry.

**The deck, written again.** On 2026-11-16 (Wendian jobs 3799018 to
3799022) the Kilauea flow wrote the model D deck from the Kilauea
volumes through `write_deck`, with the installation's `Par_file` and
the paper's mesher template, and compared it with the paper's deck:
the tomography file (10,839,459 nodes), `STATIONS` and `Par_file` are
identical to the byte (the same md5), `Par_file.force` and
`Mesh_Par_file` identical key line for key line (the paper's mesher
file adds a one-line comment naming the script that wrote it), the
interfaces and the topography identical in number. Its checks:

| layer | elevation [m] | element [m] | $v_{s,\min}$ [m/s] | $v_{p,\max}$ [m/s] | $n_\lambda$ at 0.8 Hz | $C$ |
|:--|:--|:--|--:|--:|--:|--:|
| 1 | $-12000$ to $-2400$ | 800 | 1905 | 6700 | 11.9 | 0.152 |
| 2 | $-2400$ to the surface | 400 by 267 to 602 | 800 | 5484 | 6.6 | 0.372 |

and one warning, true of the paper's deck too: the topography reaches
3016.7 m at the block's north-west corner, above the model's top at
2500 m.

**The real-run leg** of the suite ran on a V100 (Wendian job 3799043,
g001, the installation of the paper's runs): a deck, the mesher, the
solver and the import on a small homogeneous block, the P onsets
within 0.3 s of distance over $v_p$; 129 checks, 0 failed.

**The MTUQ leg.** On 2026-11-16 the Kilauea flow ran the paper's
MTUQ chain on gpu2 through `gabbro.bridge.mtuq` with the imported
Green's functions of model D (the scan, post and refine stages of
`sf3dD_992_ep0np1_b`): the 95 per cent interval of $\delta$ is
$+28.13^\circ$ to $+45.51^\circ$ at a best depth of 1.0 km, the
paper's interval to $2.4 \times 10^{-10}$ deg, with the same
$\gamma$, $\delta$ and $M_w$ at the best fit.

**A fresh solver run.** The same day the flow ran the mesher and one
solver run (`c992_ep0np1_z100_Mrr`, Wendian jobs 3799023 and 3799024
on a V100) from its own deck and compared the 546 seismograms with the
paper's run of 2026-11-09: the time axes are identical, and the
largest difference is $6.7 \times 10^{-3}$ of a trace's peak (median
$1.0 \times 10^{-4}$, 99th percentile $3.7 \times 10^{-3}$; root mean
square median $7.0 \times 10^{-6}$ of the peak), the size expected of
two GPU runs whose floating-point sums run in a different order.

## 11. The survey mode

Added 2026-12-02 09:49 MST (issue #194). The maintainer ruled every
convention of the port's plan on 2026-12-02 at 09:40 MST; the choices
the port made beyond that plan are in sect. 11.10.

### 11.1 What it is

The survey mode writes the input files of SPECFEM3D Cartesian for one
survey (one source, its wavelet, and receivers) over a model given as
RSF cubes, runs the solver through the machinery of sect. 5, and reads
the records back as RSF gathers on the wavelet's own sampling. A
**marine** model is one water layer over an isotropic elastic solid:
a volume source in the water (an air gun), hydrophones in the water,
and stations on the sea floor. A **land** model is an isotropic
elastic solid under a free surface, flat or with topography: a force
or an explosion in the solid, and geophones at or below the ground.

The method is Ahmed M. Ahmed's `sem3d_bridge`, the version he sent on
2026-12-02 (tarball sha256
`79ebd2238aa667ce989b5f729b646c971143a830109c0eddd19ebed0aff0d6c8`),
Apache-2.0, Copyright 2026 Ahmed Ahmed: its RSF command, its writer
of the input files (`sem3_deck.py`) and its reader of the records
(`sem3_io.py`), ported onto gabbro's RSF I/O and this bridge's
template patching. Its `LICENSE` and `NOTICE` travel in
`third_party/sem3d_bridge/`. The code is
`python/gabbro/bridge/specfem3d_survey.py`, a file of its own because
its provenance line is not that of `specfem3d.py` and
`CLEANROOM.md` sect. 3 gives a file one; its public names are reached
from `gabbro.bridge.specfem3d`:

    from gabbro.bridge import specfem3d as sf

    sett = sf.SurveySettings(hsem=20.0, margin=40.0)
    rep  = sf.write_survey('survey', 'vp.rsf', 'vs.rsf', 'rho.rsf', 'sou.rsf',
                           'wav.rsf', sett, par_template=...,
                           mesh_par_template=..., rec='rec.rsf',
                           nodes='nodes.rsf', bathy='bathy.rsf')
    inst = sf.Install.resolve()                    # SPECFEM_BIN, SPECFEM_LAUNCH
    sf.run_mesher('survey', inst)                  # xmeshfem3D, xgenerate_databases
    sf.run_solver('survey', inst)                  # xspecfem3D
    sf.import_survey('survey', p='p.rsf', nodep='nodep.rsf',
                     vx='vx.rsf', vy='vy.rsf', vz='vz.rsf')

Not ported: the package's own RSF reader and writer (`gabbro.io.rsf`
replaces it), its command for another wave code's input files and
that code's record layouts and comparison, the homogeneous solid of
its array route, its build script, and its `run.sh` (`run_mesher` and
`run_solver` run the programs). Its DAS cables, first left out, are
ported since 2026-12-14 (issue #247), marine only, and enter through
the RSF route (sect. 11.11). Its two
templates are SPECFEM3D's own files under GPL-3.0-or-later and are not
carried: the caller's are patched, as in sect. 3.

### 11.2 Two modes, two frames

The two modes do not share a frame, and a model of one is not a model
of the other. The earthquake mode (sects. 2 to 6) has $z$ elevation,
rising, in a UTM frame, because it follows real topography in
geographic coordinates. The survey mode has $z$ depth, positive down,
0 at the sea surface (marine) or at the datum (land), and $x$, $y$ in
metres in the model's own frame, because a survey model is a depth
cube from a processing flow; this is the package's convention and the
2-D bridge's. A land model's topography is the ground's elevation
above the datum $z = 0$, positive up, as the package has it. Both
modes write the solver's own frame, $z$ up: the survey mode writes
$z_{\rm sem} = -z$.

The solver's $x$ and $y$ are the model's less its origin, the $o$ of
its $x$ and $y$ axes, because the solver's default build computes in
four-byte reals and a large origin would spend their precision.
`deck.json` records the origin, and the import adds it back.

### 11.3 The inputs

| input | convention |
|:--|:--|
| `vp`, `vs`, `rho` | 3-D RSF cubes on one grid ($n$, $o$, $d$ equal), m, m/s and $\text{kg/m}^3$. The axes are found from their labels, `z` or `depth`, `x`, `y`, in any order. An unlabelled cube is taken as $n_1 = x$, $n_2 = y$, $n_3 = z$, with a warning when `axes` is not given, one `warning, axes:` line per cube on stderr (its `log`), naming the file, the order taken and the two ways to say otherwise: label its axes, or pass `axes`; `axes='zxy'` (any order of the three letters, axis 1 first) reads an unlabelled cube in another order, and labels that contradict `axes` are refused. At least two samples in $x$ and in $y$; every spacing finite and above zero. |
| units | SI. An axis or field unit in km, km/s, g/cc, $\text{g/cm}^3$, ft, ft/s or kft is refused, and so is a model whose largest vp or largest rho is under 100 (km/s or g/cc by the look of it). |
| marine or land | The model decides. $v_s = 0$ on top of every column is marine, $v_s > 0$ everywhere is land. Water on some columns only (a shoreline), a column of water to the bottom, and water below the sea floor are refused. The water must be constant in vp and rho (relative $10^{-6}$). Without `topo`, the depth axis starts at 0. |
| `bathy` | Marine, optional: $n_1 = x$, $n_2 = y$ on the model's $x$, $y$ grid, the sea floor's depth [m]. It must lie within one depth step, either side, of the first $v_s > 0$ sample of each column. Without it the sea floor is that sample's depth (`floor='sample'`, the default) or half a step above it (`floor='mid'`): a staircase at the depth step. |
| `topo` | Land, optional: $n_1 = x$, $n_2 = y$ on the model's grid, the ground's elevation above the datum [m], positive up. The cube's $z$ stays depth below the datum, so its axis starts at or above the highest ground (a negative $o$); a start below it is a note, the top sample continued upward. Its deepest sample must lie below the lowest ground, and $v_s > 0$ at and below the ground. Samples above the ground are not used: each column is continued upward from its first sample at or below the ground. |
| `sou` | $n_1 = 3$ ($x$, $y$, $z$), one point. Marine: in the water. Land: in the solid; `SurveySettings.source` is `'force'` (the default, along `fdir`, $z$ down, default vertical) or `'explosion'` (below the ground). |
| `wav` | $n_1 = n_t$, $d_1 = \Delta t$, $o_1 = 0$, $n_t \ge 2$. Marine: the volume rate $q(t)$ $[\text{m}^3/\text{s}]$. Land: the force [N] or the explosion's moment [N m]. $\Delta t$ and $n_t$ of the records are these. |
| `rec` | $n_1 = 3$, $n_2$ = receivers. Marine: hydrophones in the water. Land: geophones at or below the ground. |
| `nodes` | Marine only: $n_1 = 2$ ($x$, $y$), $n_2$ = stations on the sea floor. |
| `das` | Marine only: $n_1 = 8$, $n_2$ = DAS rows, each ($x$, $y$, depth below the sea floor, $t_x$, $t_y$, $t_z$, weight, channel), sect. 11.11. A land model with `das` is refused. |

With `topo`, the $z$ of `sou` and `rec` is the depth below the ground
above the point (`SurveySettings.zref='surface'`, the default: $z = 0$
is a geophone on the ground), or the model's own $z$
(`zref='datum'`). Without `topo` the two are the same and `zref` is
refused. Every value of every input must be finite. Each path may
also be an `(array, axes)` pair, the array in numpy order and the axes
`(o, d, n[, label, unit])`, axis 1 first, as the 2-D bridge takes
them.

Changed 2026-12-13 21:32 MST (issue #375, ruled by the maintainer
2026-12-13): an unlabelled cube read without `axes` was taken as
$n_1 = x$, $n_2 = y$, $n_3 = z$ with a note in the log only, so a cube
stored depth fastest, the order the package takes (sect. 11.9), was
read with its axes exchanged and passed every later check when its
exchanged shape was plausible. The rule is kept, and the note is now
the warning above; with labels, or with `axes` given, there is no
warning. It is in the log only, not among `deck.json`'s warnings, and
the files of every survey of `tests/bridge/test_specfem3d_survey.py`
are the same to the byte.

### 11.4 The input files

`write_survey(root, vp, vs, rho, sou, wav, settings, par_template,
mesh_par_template, rec=, nodes=, bathy=, topo=, axes=)` checks
everything (`check_survey`, sect. 11.5) and then writes, in `root`:
`DATA/Par_file`, `STATIONS`, `FORCESOLUTION` (or `CMTSOLUTION` for an
explosion), `stf.txt`, `DATA/meshfem3D_files/Mesh_Par_file`,
`interfaces.dat`, `seafloor.dat` (marine), `top.dat`, `pmltop.dat`
(C-PML), `DATA/tomo_files/tomography_model.xyz`,
`OUTPUT_FILES/DATABASES_MPI/` and `deck.json`. Every text is built in
memory first, so a refusal, a template's missing key among them,
leaves no file.

**The box.** The element edge $h$ in $x$ and $y$ is
`SurveySettings.hsem`, or by default the five-point rule on whole
model cells: $h = k\thinspace d_x$ with
$k = \lfloor 4\lambda_{\min} / (5 d_x) \rfloor$,
$\lambda_{\min} = v_{\min} / (2.5 f_{\rm peak})$ ($v_{\min}$ the
smaller of the water's vp and the solid's smallest vs), lowered until
$h$ divides both sides of the model. `margin` metres (whole elements,
rounded up) are added at the four sides and `zmargin` (default
`margin`) under the model; an MPI slice must hold whole elements, so
elements are added on the far side until it does. These margins push
the Stacey faces away from the model. With `cpml` $= N > 0$ the
margins are a C-PML of $N$ elements at the four sides and the bottom
instead, $N h$ thick, and `margin` and `zmargin` are not used (a note
says so when they were given).

**The mesh.** The internal mesher on a regular mesh. A marine model
has two layers of element rows, the solid under the water, between
the sea floor and the sea surface: the sea floor is the mesher's
interface on the model's $x$, $y$ grid ($z_{\rm sem} = -B$), held
constant into the margins, and the sea surface is flat at 0. A land
model has one layer under the ground, flat at 0 or the elevation grid
held constant into the margins. With a C-PML a flat interface at the
model's bottom, $-z_{\rm bot}$, is added under them, with $N$ flat
rows below it. The mesher's elements are eight-node, so the solver's
sea floor and ground are bilinear per element between the element
corners: `deck.json` records how far that surface is from the one
given, at the model's nodes, and every station and the source are
placed from the solver's surface, not from the one given. Rows by
default: the water $\lceil B_{\max} / \min(h, 4\lambda_w / 5)\rceil$
with $\lambda_w = v_w / (2.5 f_{\rm peak})$; the solid
$\lceil (z_l - B_{\min}) / h\rceil$, $z_l$ the bottom of the
stretched rows ($z_{\rm bot}$ with a C-PML, $z_{\rm bot}$ plus
`zmargin` without); `SurveySettings.rows` gives them, water first.

**The materials.** `MODEL = default`, with the water as material 1
(acoustic: rho, vp, $v_s = 0$) and the solid as the tomography
material $-1$ read from `tomography_model.xyz`. The tomography file
is the cubes with every water sample replaced by its column's first
solid sample (land under topography: every sample above the ground
by the column's first sample at or below it), so the mesh never sees
$v_s = 0$; its grid is continued by its edge values to cover the box,
the margins and the deeper bottom included, and it is written by
`write_tomography` (sect. 3), $z$ rising.

**The time step.** The Courant rule on the smallest GLL spacing of
the whole mesh,
$\Delta t_C = C\thinspace g\thinspace\min(h, h_z^{\rm lo}) / v_{p,\max}$
with $C$ `SurveySettings.courant` (0.4), $g = (1 - \sqrt{3/7})/2$ and
$h_z^{\rm lo}$ the smallest element height of any layer; then
$m = \lceil \Delta t / \Delta t_C \rceil$, raised to the next even
number and to at least 2, `DT` $= \Delta t / m$,
`NSTEP` $= (n_t + 1)\thinspace m$, and a seismogram sample every
$m / 2$ steps. The solver's records are then samples at
$k\thinspace\Delta t / 2$, and both clocks of sect. 11.7 are read from
them without interpolation.

**The source.** The external source time function `stf.txt` holds
one value per solver step, the first at $t = 0$
(`USE_EXTERNAL_SOURCE_FILE`), so the solver's time 0 is the wavelet's
first sample. Marine: a force source in the fluid with factor
$\kappa = \rho_w v_w^2$ and source time function
$s(t) = \int_0^t q$, the trapezoid rule on $q$ resampled to `DT` by
FFT interpolation; the pressure it radiates in open water is then
$\rho_w \dot q(t - r/v_w) / (4\pi r)$, the package's result measured
against the exact solution to 0.01 to 0.03 per cent. Land, a force:
factor 1, the direction `fdir` normalised and written with its $z$
turned up, the wavelet resampled. Land, an explosion: a
`CMTSOLUTION` with $M_{rr} = M_{tt} = M_{pp} = 10^7$ dyne cm (1 N m),
the wavelet resampled as $M(t)$.

**The stations.** `STATIONS` lists `H000000`, `H000001`, ...
(hydrophones), for each sea-floor station `NW00000` and `NX00000` (its
water pair, 0.3 m and 0.6 m above the solver's sea floor) and `NS00000`
and `NT00000` (its solid pair, as far below), and `G000000`, ...
(geophones), network `SurveySettings.network` (`GB`), each line
`name net y x 0.0 z_sem` (`USE_SOURCES_RECEIVERS_Z`). A station
exactly on the fluid-solid face would be located in whichever element
the solver finds first, so a sea-floor quantity is read from a pair
and extrapolated onto the face (sect. 11.7);
`SurveySettings.node_offsets` sets the pair. A DAS row is a pair
`DA00000` and `DB00000` of strain stations, the same offsets under the
row's own depth below the solver's sea floor (sect. 11.11).

**The templates.** As in sect. 3, the caller's `Par_file` and
`Mesh_Par_file` are patched key by key and a key not found exactly
once is refused, naming it. `Par_file`: `SIMULATION_TYPE`,
`SUPPRESS_UTM_PROJECTION`, `NPROC`, `NSTEP`, `DT`, `LTS_MODE`,
`USE_LDDRK`, `NGNOD`, `MODEL`, `TOMOGRAPHY_PATH`,
`APPROXIMATE_OCEAN_LOAD`, `TOPOGRAPHY`, `ANISOTROPY`, `GRAVITY`,
`ATTENUATION`, `PML_CONDITIONS`, `STACEY_ABSORBING_CONDITIONS`,
`STACEY_INSTEAD_OF_FREE_SURFACE`, `BOTTOM_FREE_SURFACE`,
`MOVIE_SURFACE`, `MOVIE_VOLUME`, `CREATE_SHAKEMAP`,
`SAVE_MESH_FILES`, `LOCAL_PATH`, `NTSTEP_BETWEEN_OUTPUT_INFO`,
`USE_SOURCES_RECEIVERS_Z`, `USE_FORCE_POINT_SOURCE`,
`USE_RICKER_TIME_FUNCTION`, `USE_EXTERNAL_SOURCE_FILE`,
`PRINT_SOURCE_TIME_FUNCTION`, `NTSTEP_BETWEEN_OUTPUT_SEISMOS`,
`NTSTEP_BETWEEN_OUTPUT_SAMPLE`, the five `SAVE_SEISMOGRAMS_*` keys
(velocity, pressure on a marine model, and strain with DAS rows),
`USE_BINARY_FOR_SEISMOGRAMS`,
`SU_FORMAT`, `ASDF_FORMAT`, `HDF5_FORMAT`, `WRITE_SEISMOGRAMS_BY_MAIN`,
`SAVE_ALL_SEISMOS_IN_ONE_FILE`, `USE_TRICK_FOR_BETTER_PRESSURE`,
`COUPLE_WITH_INJECTION_TECHNIQUE` and `GPU_MODE`, and with a C-PML
also `PML_INSTEAD_OF_FREE_SURFACE`, `f0_FOR_PML` and
`UNDO_ATTENUATION_AND_OR_PML`. `Mesh_Par_file`: the four corners,
`DEPTH_BLOCK_KM`, `SUPPRESS_UTM_PROJECTION`, `INTERFACES_FILE`,
`NEX_XI`, `NEX_ETA`, `NPROC_XI`, `NPROC_ETA`, `USE_REGULAR_MESH`,
`NDOUBLINGS`, `ADD_PML_AS_EXTRA_MESH_LAYERS` and `LOCAL_PATH`, with a
C-PML the three `THICKNESS_OF_*_PML`, and the material and region
rows after `NMATERIALS` and `NREGIONS` (`replace_block`).
`SurveySettings.par` adds or overrides any `Par_file` key.

**Numbers.** As sect. 3 has it: each number keeps the decimals the
package wrote it with when they hold it, and takes the fewest that do
when they do not, a given number read back as the same double and a
computed one held to the rounding of its arithmetic (`_num`). The
package's decimals: nine for coordinates, `%.9g` for `f0` and the
water's rho and vp, `%.12e` for the force factor and a force's
direction, `%.12f` for `DEPTH_BLOCK_KM`, `%.17e` for `DT`. Data stay
at fixed decimals whatever they are: the sea floor, the ground, the
C-PML's top and every position placed on the solver's own sea floor or
ground (`%.9f`, a nanometre), the source time function (`%.9e`), and
vp, vs and rho in the tomography file (`%.1f`, sect. 3).

**`deck.json`** records `mode` (`survey`), the origin, the box, the
mesh, the sea floor or the ground and its misfit, the water, the
solid, the source, the time axis and both clocks, the pair offsets,
the resolution report, `clean_until`, every station, the warnings,
the settings, every input path, and this spec's path. A float that is
not finite, an infinite limit of sect. 11.5 among them (which it
records twice, in the settings and in the resolution report), is
written as the json text that names it, as in sect. 3, and
`import_survey` reads it back as the float where a number is
expected (every part that holds numbers, and the settings but their
text and `par`). Changed 2026-12-04 17:49 MST (issue #328):
it was written as the bare word, which is not json.

### 11.5 The checks (`check_survey`)

Every refusal is one sentence, and every refusal is collected and
raised together in one `Specfem3dError` before any file is written,
as in sect. 4: the inputs' own refusals first (each input read and
checked, the others still read), then the model's, the settings', the
geometry's, the resolution's and the points'. A check that cannot be
made because an earlier one failed (the resolution of a box whose
element does not divide the model) is not made. A check limit that
is refused (below) is read by its own check alone: that check is left
out and every other check of `check_survey` is made, so the limit is
refused with every other reason, as `check_deck` refuses one of its
four (sect. 4).

Refusals, beyond those of sect. 11.3: a `SurveySettings` value that
cannot work, naming it (`hsem`, `fpeak` or `courant` not finite or
not above zero; `margin` or `zmargin` not finite or negative; `cpml`
not a whole number, negative, or from 1 to 2, since a C-PML thinner
than three elements does not absorb; `nproc` not two whole numbers of
at least 1; `node_offsets` not finite or not $0 < a_1 < a_2$; `rows`
of the wrong length or not whole numbers of at least 1; `fdir` not
three finite numbers, not all zero; `source`, `floor` or `zref` not
one of their words; `ppw_warn`, `ppw_refuse`, `aspect_warn`,
`aspect_refuse`, `msub_warn` or `msub_refuse` NaN or not a number,
since a NaN limit switches its check off without a word, while an
infinite limit can work and is taken); `fdir` given with
`source='explosion'`, which has no direction; a marine key on a land
model or the reverse
(`nodes`, `bathy`, `floor` on land; `source`, `fdir`, `zref`, `topo`
on a marine model), no receivers, more than one source, an element
that does not divide the model, a marine C-PML with `gpu=True` (the
solver has no acoustic C-PML on a GPU), a sea floor not above the
model's bottom, a source or a receiver outside the model's $x$, $y$
extent or not in its medium (a marine source not strictly between
the sea surface and the solver's sea floor, a hydrophone not in the
water, a land point above the ground or below the model, an
explosion on the ground), a sea-floor pair not inside one element row,
and a spectral peak of 0 Hz. Called alone, `check_survey` also
refuses a `dt` (the wavelet's sample interval, which `write_survey`
takes from $d_1$ and refuses there) that is not finite or not above
zero, and does not compute the spectral peak from it.
Changed 2026-12-02 23:49 MST (issue #191): such a `dt` ended in an
error of python's own (NaN or text that is no number in a
`ValueError`, infinite in an `OverflowError`, `None` in a
`TypeError`, 0 with no `fpeak` in a `ZeroDivisionError`), was refused
as a spectral peak at 0 Hz when `fpeak` was not given, or passed, at 0
and below with `fpeak` given, to a plan whose time step is 0 or below.

**Resolution and cost, per layer**, as the 2-D bridge's sect. 4: with
$h$ the element edge, $h_z^{\rm lo}$ and $h_z^{\rm hi}$ a layer's
smallest and largest element height (its rows spread over its
thinnest and thickest point), $v_{\min}$ the water's vp or the
solid's smallest vs,
$n_\lambda = 4\thinspace\lambda_{\min} / \max(h, h_z^{\rm hi})$ at
$\lambda_{\min} = v_{\min} / (2.5 f_{\rm peak})$, the aspect ratio
the worse of $\max(h, h_z) / \min(h, h_z)$ at the two heights, and
the solver steps per wavelet sample $m$. Below `ppw_warn` (5) warns,
below `ppw_refuse` (2.5) refuses, naming the layer; so does an aspect
ratio past `aspect_warn` (8) and `aspect_refuse` (40), and $m$ past
`msub_warn` (40) and `msub_refuse` (200).
`SurveySettings(resolution=False)` reports these refusals as warnings
and writes the same files byte for byte.

Changed 2026-12-03 11:53 MST (issue #220): the six limits were only
compared. A NaN limit switched its check off without a word, so the
marine survey of the suite's inputs at `hsem` = 20 m and `fpeak` =
60 Hz, refused by default for 2.00 GLL points per minimum wavelength,
was written at `ppw_refuse` = NaN with a warning only, and its
`deck.json` held NaN, which is not json; a limit given as text or
`None` ended in python's `TypeError`. As the maintainer ruled on
2026-12-03 04:33 MST for the 2-D twin (issue #213), and as sect. 4
has it, a NaN limit is refused, since it can never work. An infinite
limit, or an integer one too large for a double, builds as before,
and the files of every survey of `tests/bridge/test_specfem3d_survey.py`
are the same to the byte.

Changed 2026-12-03 21:46 MST (issue #220, ruled by the maintainer
2026-12-03 21:26 MST): the ruling on #213 applies to the survey mode,
so a NaN in any of the six limits is refused in one sentence naming
it, before any file is written, as the earthquake mode refuses one of
its four.
A refused limit was raised with the settings' other refusals, before
the geometry, so a survey whose `ppw_warn` was NaN and whose
hydrophone was outside the model, or which was under-resolved past
`ppw_refuse`, was refused naming the limit alone. It is now refused
with every other reason: only the check that reads the limit is left
out, as in sect. 4, and a limit given as `None` or as text, which
that check could not compare, is left out the same way. An infinite
limit builds as before, and a survey that builds is the same to the
byte.

**Notes**, in the log and in `deck.json`'s warnings, not refusals: a
wavelet not decayed at its last sample (over 2 per cent of its peak:
its FFT resampling rings over the last steps); an explosion on an
element face or corner (the solver's moment-tensor source is several
times less accurate there, measured by the package's author at 1.7
to 3.6 per cent against 0.2 to 0.9 per cent a few metres away); with
the Stacey faces, `clean_until` inside the record, the earliest time
a side or bottom face's reflection can reach a receiver (straight
rays at the fastest speed, a lower bound); a C-PML thinner than half
the fastest P wavelength at $f_{\rm peak}$; a model that starts
below the highest ground; a step count
`NSTEP` $= (n_t + 1)\thinspace m$ above $2^{31} - 1 = 2147483647$, the
largest four-byte signed integer, naming `NSTEP` and
`NTSTEP_BETWEEN_OUTPUT_SEISMOS`, which the `Par_file` carries it as,
the wavelet's $n_t$ and $\Delta t$, and $m$, as sect. 4 warns of an
earthquake deck's (**Time**).
Changed 2026-12-04 17:45 MST (issue #329, ruled by the maintainer
2026-12-03 23:16 MST): such a step count was planned with no word; it
still is, and the survey's files are the same.

### 11.6 The run

The input folder is its own run folder. `Install.resolve()`,
`run_mesher(root, inst)` and `run_solver(root, inst)` of sect. 5 run
the three programs in it; the launcher carries its own count (for
`nproc=(2, 2)`, `SPECFEM_LAUNCH='mpirun -np 4'`), and `deck.json`
records `nproc`. `write_source` of sect. 6 on a survey folder is
refused in one sentence.

### 11.7 The import (`import_survey`)

`import_survey(root, p=, nodep=, vx=, vy=, vz=, reccoord=,
nodecoord=, clock='dt')` reads the run's seismograms and writes one
RSF gather per quantity asked for:

| file | what | model |
|:--|:--|:--|
| `p` | the hydrophones' pressure [Pa] | marine |
| `nodep` | the sea-floor stations' pressure [Pa], from the water pair | marine |
| `vx`, `vy`, `vz` | the sea-floor stations' velocity [m/s], from the solid pair (marine), or the geophones' (land) | both |
| `reccoord`, `nodecoord` | $n_1 = 3$ ($x$, $y$, $z$), the receivers or the sea-floor stations in the gathers' order | both, marine |
| `strain`, `strainrate` | the DAS channels' axial strain and its rate [1/s], $n_2$ `channel` (sect. 11.11) | marine |

Each gather is $n_1$ `t` [s], $n_2$ receiver, $n_3$ shot (1), as the
2-D bridge's `trs` layout. A quantity the run cannot give (`p` on a
land model, `nodep` without sea-floor stations) is refused in a
sentence.

- `vz` is positive down, the solver's sign flipped, to match the
  depth axis.
- A sea-floor quantity is the linear extrapolation of its pair onto
  the solver's sea floor, $f = (a_2 f_1 - a_1 f_2) / (a_2 - a_1)$,
  $f_1$ and $f_2$ at $a_1$ and $a_2$ from the face.
- `clock='dt'` (the default, the 2-D bridge's): every record at
  $t = k\thinspace\Delta t$, $k < n_t$, the solver's sample $2k$.
  `clock='staggered'` (the package's): pressure at
  $(k + 1/2)\thinspace\Delta t$, the solver's sample $2k + 1$, and
  velocity at $(k + 1)\thinspace\Delta t$, sample $2k + 2$, the clocks
  of the finite-difference code the package was written to compare
  with. One run holds both.
- The coordinates are in the model's frame, its origin added back;
  $z$ is the model's own $z$, the depth below the sea surface or the
  datum (on a sea-floor station, the solver's sea floor there).
- The header carries `comp`, `vz` (on `vz`), `depth`, `clock`,
  `sem_DT`, `sem_sample` and this spec's path.

The seismograms are read as the run writes them
(`USE_BINARY_FOR_SEISMOGRAMS`): one file per station and channel,
`<net>.<station>.<band>X<c>.semv` for velocity and `...P.semp` for
pressure, four-byte samples, else two ASCII columns (time, value). A
station with other than one file for a channel is refused, naming the
station, and so is a file of the wrong length. `survey_records(root,
clock=)` returns the same records as arrays.

### 11.8 Tests and parity

`tests/bridge/test_specfem3d_survey.py` (`make bridge`) needs no
solver. It holds the package's own self-test checks of its RSF route,
on gabbro's I/O; the refusals of sects. 11.3 and 11.5, each a
one-thing-wrong copy of a good survey, with the controls that values
at the edge of what works build; `check_survey` called alone with a
`dt` that cannot work, refused by its one sentence with `fpeak` given
and not, the wavelet's own interval, as a number and as text, the
control; `check_survey` alone at a Courant number of $10^{-8}$,
planning more than $2^{31} - 1$ steps with a note naming `NSTEP`,
$n_t$, $\Delta t$ and $m$, the suite's plan the control; the
`deck.json` of a survey with infinite limits read as RFC 8259 json and
read back as the floats, and one with none written as before; a value that is not finite in each
input, refused naming the file and the place; several refusals raised
together and no file written, each check limit given as NaN, `None`
or text among them, beside a hydrophone outside the model and beside
the refusal of another limit's check, every reason named; the
installation and a run through
stand-in programs; the DAS rows, as sect. 11.11 lists them; the
import from synthetic seismograms of a field linear in $x$, $y$ and depth, both clocks, the pairs extrapolated
exactly, `vz` flipped, each with its control; and the input files of
five stored surveys compared file by file with those the package
wrote for the same inputs (below).

**The stored surveys** (`tests/bridge/data/sf3d_survey/`, written by
`tests/bridge/data/make_sf3d_survey.py`, which also builds the
inputs): a marine model with `bathy`, the same without it (the
staircase), a marine model under a C-PML, a flat land model with a
force, and a land model under topography with an explosion and a
C-PML. For each, the files the package wrote, run once here from the
tarball named in sect. 11.1, except its `Par_file` and
`Mesh_Par_file`, which are SPECFEM3D's text with edits: of those only
the key lines the package sets, and the material and region rows, are
stored. The comparison is file by file: every number read back as a
double, equal to its last place, except where sect. 11.9 names a
difference; `stf.txt` to $10^{-8}$ of its peak, since an FFT made it.

Two legs run when their environment says so and announce their skip
otherwise: `GB_SEM3D_PARITY`, the folder of the package, runs its RSF
command as a separate process on the stored surveys' inputs (written
by `gabbro.io.rsf`) and compares as above; `SPECFEM_BIN` with
`SPECFEM_PAR_TEMPLATE` and `SPECFEM_MESH_PAR_TEMPLATE` runs a marine
and a land survey through the solver.

**Run here**, 2026-12-02 10:21 MST (macOS arm64, Python 3.14, numpy
2.5.5, no solver): the suite gives 205 checks, 0 failed, and 275, 0
failed, with `GB_SEM3D_PARITY` naming the package's folder. Written
with the network `CW`, the input files of the five stored surveys are
the package's to the byte in `STATIONS`, `FORCESOLUTION`,
`CMTSOLUTION`, `stf.txt`, `seafloor.dat`, `top.dat`, `pmltop.dat`,
and `interfaces.dat` but for its comment lines, with two exceptions:
the flat land survey's force direction $(1, 2, 2)/3$, which the
package's `%.12e` cannot hold and the bridge writes in full (at most
$3.3 \times 10^{-14}$ from the package's), and the tomography file,
equal in every number and written in `write_tomography`'s text. Every
key the package sets in the two parameter files has the same text in
the bridge's. $m$, `NSTEP`, `DT` and `clean_until` are equal; the
aspect ratio differs only on the topography survey, 1.086 against the
package's 1.101, by the definition of sect. 11.9. Four mutations of
the module (`vz` unflipped, the `dt` clock read on the staggered
samples, the source time function scaled by 1.01, the package's
aspect ratio) each fail the suite. The package's own self-test gives
46 of 46 here with `DATAPATH` unset.

**The real-run leg**, 2026-12-02 14:16 MST, Wendian job 4197975 on
g002: SPECFEM3D Cartesian built at devel `7e77ed7` for the purpose
(CPU, MPI, one process), its templates the `Par_file` and
`Mesh_Par_file` of its `sep_bathymetry` example. The marine survey
found the source, every hydrophone and the two water stations of each
sea-floor node in the fluid and its two solid stations in the solid, `DT`
under the solver's own suggested step, the gathers equal to the
records and `vz` with its sign turned missing them; the land survey
found the source and every geophone in the solid. 211 checks, 0
failed; the earthquake mode's suite on the same installation, 234
checks, 0 failed. The installation of the paper's runs (devel
`7a1c764`, 2024) has no `ADD_PML_AS_EXTRA_MESH_LAYERS` in its mesher
template, and the survey mode refuses it as a template of another
version (sect. 3, Templates); the earthquake mode runs on it.

### 11.9 What differs from the package, on purpose

- The text of a number the package's decimals cannot hold (sect.
  11.4); vp, vs and rho in the tomography file to one decimal, and
  its grid written by `write_tomography`.
- The network code, `GB` by default where the package writes `CW`.
- The comment lines of `interfaces.dat` name this bridge; the
  `Mesh_Par_file`'s lines after its region rows are kept, where the
  package drops them; no `run.sh`; `deck.json` has this bridge's
  layout.
- The aspect ratio is the 2-D bridge's (the worse of the two
  heights), where the package divides the largest dimension of one
  element by the smallest of another.
- The default peak frequency is the 2-D bridge's, the spectrum padded
  to $8 n_t$, where the package takes an unpadded spectrum.
- A point outside the model's $x$, $y$ extent is refused, where the
  package lets one in up to $0.01 h$ outside it.
- Water that is not constant is refused, where the package takes its
  medians and warns past 0.5 per cent; a `bathy` more than a depth
  step from the cube's sea floor is refused, where the package does
  not compare them.
- `floor` given with `bathy`, and `fdir` given with an explosion, are
  refused, where the package ignores each.
- Labels that contradict `axes` are refused, where the package lets
  `axes` win; an unlabelled cube is $n_1 = x$, where the package
  takes $n_1 = z$ (`axes='zxy'` reads it so), and read without `axes`
  it is warned about, naming the order taken (changed 2026-12-13
  21:32 MST, issue #375, ruled by the maintainer 2026-12-13; sect.
  11.3).
- One `Specfem3dError` with every refusal, where the package stops
  at the first.
- The records' clock is $k\thinspace\Delta t$ by default; the
  package's is `clock='staggered'`.
- The constant $g = (1 - \sqrt{3/7})/2$ is computed
  (0.17267316464601146), where the package writes it to 16 digits
  (0.1726731646460114); no survey of the suite changes its $m$.
- DAS rows (sect. 11.11) enter through the RSF route, which the
  package's does not take: only its array route does. A row outside
  the model's $x$, $y$ extent, and a row whose pair reaches below the
  model's bottom, are refused; a side of a face split that would lie
  outside the mesh is not used, where the package lets a split row
  lie up to $0.01 h$ outside its box.

### 11.10 Choices made in the port, for the maintainer's review

1. The C-PML keys of `Par_file` and the three `THICKNESS_OF_*_PML`
   are set only under a C-PML, as the package does, so a Stacey
   survey asks no C-PML key of the template.
2. `reccoord` and `nodecoord` carry the model's own $z$ (depth below
   the datum), not the depth below the ground, on a land model under
   topography.
3. Positions placed on the solver's sea floor or ground are data at
   `%.9f` (sect. 11.4); positions given by the caller go through
   `_num`.
4. A marine source must lie strictly below the sea surface, as the
   package has it; a hydrophone may lie on it.
5. `SurveySettings.margin` defaults to 0, `gpu` to False and
   `courant` to 0.4, the package's defaults; the earthquake mode's
   `Settings` keeps its own.

Ruled by the maintainer, 2026-12-02 14:10 MST, one by one: the five
above stand, and so do the port's other choices (`floor` with `bathy`
refused; the default element and water rows at a fixed 5 points per
wavelength, not `ppw_warn`; refusals collected in stages; the
tolerances of water to a relative $10^{-6}$, `bathy` to one depth
step and a surface's grid to $10^{-6}$ of a spacing; `import_survey`'s
float32 gathers, float64 coordinates and the axis label `node`;
`deck.json`'s `mode: survey` and `write_source`'s refusal of a survey
folder), but one: `fdir` given with an explosion, which the package
accepts and does not use, is refused (sect. 11.5), as `floor` with
`bathy` is.

### 11.11 DAS rows (amendment)

Added 2026-12-14 15:35 MST (issue #247). The maintainer ruled on
2026-12-14, taking the issue's suggested ruling, marine first: the
package's DAS rows are ported onto the survey mode, they enter through
the RSF route, the face split is kept, and both the strain and the
strain rate are written. The source is the package's array route,
`sem3_deck.build` and `sem3_io.read_run`, and its `bridge/README.md`
sects. 3 and 4; its RSF route takes no DAS, so the RSF layout below
is this bridge's own.

**Marine only, for now.** A row is a point of a cable on or under the
sea floor. A land fibre at the surface or a buried one (a borehole),
placed by its depth below the ground or by $z$, is gabbro's own work
on top of the port and comes in a later pull request; until then a
land model with `das` is refused in one sentence, and so is
`SurveySettings.das_face`.

**The layout.** `das=` is one RSF file, $n_1 = 8$, $n_2$ = rows, one
row per line of quadrature along the cable:

| $n_1$ | column | convention |
|:--|:--|:--|
| 1, 2 | $x$, $y$ [m] | the model's frame, as `rec` and `nodes`, inside the model's $x$, $y$ extent |
| 3 | depth [m] | below the solver's sea floor at ($x$, $y$), 0 or more: 0 is a cable on the sea floor |
| 4, 5, 6 | $t_x$, $t_y$, $t_z$ | the fibre's tangent, $z$ down as the survey's depth; used as given, a unit vector in practice |
| 7 | weight | the row's share of its channel (a quadrature weight), any finite number |
| 8 | channel | a whole number from 0; the rows of one channel are its gauge |

The axis's own labels, origin and spacing are not read; a unit on
axis 1 that is not SI is refused. Every value must be finite. A row
above the sea floor (a negative depth), a channel that is not a whole
number from 0, a row outside the model's $x$, $y$ extent, and a row
whose pair reaches below the model's bottom are refused, each naming
the row. The channels are 0 to the largest given; one with no row is
noted (its records are zero), and so is a tangent whose length is not
1 within $10^{-6}$ (the row then reads that multiple of the axial
strain).

**The stations.** Each row is a pair of strain stations, `DA00000`
and `DB00000`, ..., at the depths $b + d + a_1$ and $b + d + a_2$,
with $b$ the solver's sea floor at the row (sect. 11.4), $d$ the
row's depth below it and $a_1$, $a_2$ the pair offsets
(`SurveySettings.node_offsets`, 0.3 and 0.6 m), the same rule as the
sea-floor stations' solid pair; the pair must lie inside one element
row. With any row given, `SAVE_SEISMOGRAMS_STRAIN` is `.true.`;
without one it stays `.false.` and a survey's files are the same to
the byte.

**The face split.** A row whose $x$ or $y$ lies on an element face,
$(x - x_{\min}) / h$ within $10^{-4}$ of a whole number, is split into
rows $f h$ off the face on either side: 2 rows on a face, 4 on an edge
(both coordinates), the weight shared equally, with $f$
`SurveySettings.das_face` (default 0.01; 0 does not split; finite,
from 0 to under 0.5). A side that would lie outside the mesh is not
used, so a row on the mesh's own outer face moves $f h$ inside it,
whole. The split is noted, with the number of rows split, and
`deck.json` records the rows after it. The reason is the package's
(its README, sect. 4): a strain station on an element face reads one
element's one-sided strain, and the two stations of a pair can fall
in two elements, so the pair's extrapolation carries the jump between
them (one row on a 10 m corner read 166 per cent off, a channel 42
per cent). The split averages the noise and does not remove it: on
the package's 10 m mesh a channel within half a metre of an element
edge still read 9.6 per cent off after it, about 4 per cent below
25 Hz. Compare DAS in the source's band, or choose `hsem` so that the
cable stays clear of the faces. Horizontal faces between element
rows are not split, as in the package.

**The strain.** The run writes the six strain components of each
station, `<net>.<station>.S<ij>.semd` with $ij$ in `XX`, `YY`, `ZZ`,
`XY`, `XZ`, `YZ`, in the solver's frame ($z$ up), two ASCII columns
(time, value) whatever `USE_BINARY_FOR_SEISMOGRAMS` says, by the
package's reading of the solver at the pin; four-byte samples are
read too, as in sect. 11.7. Each component is extrapolated from the
pair onto the row,
$\varepsilon_{ij} = (a_2 \varepsilon_{ij}^{(1)} - a_1 \varepsilon_{ij}^{(2)}) / (a_2 - a_1)$,
and contracted with the tangent turned into the solver's frame,
$\mathbf{t} = (t_x, t_y, -t_z)$:

$$\varepsilon_\parallel = \mathbf{t}^{T} \boldsymbol{\varepsilon}\thinspace\mathbf{t}
= t_x^2 \varepsilon_{XX} + t_y^2 \varepsilon_{YY} + t_z^2 \varepsilon_{ZZ} +
2 \left(t_x t_y \varepsilon_{XY} + t_x t_z \varepsilon_{XZ} + t_y t_z \varepsilon_{YZ}\right).$$

A channel is the weighted sum of its rows,
$e_c = \sum_{r \in c} w_r\thinspace\varepsilon_{\parallel, r}$, and its rate a
centred difference over the solver's samples either side,
$\dot e_c(k) = (e_c(k + 1) - e_c(k - 1)) / \Delta t$, the samples
$\Delta t / 2$ apart; the first and the last solver sample read 0.
Both are on the velocity's clock of sect. 11.7: `clock='dt'`, solver
sample $2k$ at $k\thinspace\Delta t$, and `clock='staggered'`, sample $2k + 2$
at $(k + 1)\thinspace\Delta t$, the package's clock for DAS.

**The import.** `import_survey(root, strain=, strainrate=)` writes
each as a gather, $n_1$ `t` [s], $n_2$ `channel` (every channel from
0), $n_3$ shot (1), its header `das` naming the quantity; asked on a
survey without DAS rows, or on land, it is refused in a sentence.
`survey_records` returns them as `strain` and `strainrate`
$[n_{\rm chan}, n_t]$. `deck.json` records `das` (the rows after the
split, $x$ and $y$ in the solver's frame, and what each column is)
and the counts `das_rows`, `das_rows_split` and `das_channels`.

**Tests**, in `tests/bridge/test_specfem3d_survey.py`, no solver: the
stations of the suite's marine survey with the self-test's cable (the
pairs under the solver's sea floor read back from `seafloor.dat`),
`SAVE_SEISMOGRAMS_STRAIN` set with rows and not without them, the
other files unchanged; the face split in 2 and in 4, the weights
shared, a row inside an element left alone, a row on the mesh's own
face moved inside, `das_face = 0` the control; the reading and the
contraction on synthetic ASCII strain records linear in $x$, $y$ and
depth, on both clocks, against the closed form (the strain to
$10^{-6}$, the rate to $2 \times 10^{-4}$ for the centred
difference), the tangent's $z$ left down and a sample late each the
control; the two gathers; a survey of DAS rows alone; and every
refusal above, with no file written. With `GB_SEM3D_PARITY` the
parity leg also runs the package's array route on the same model and
cable as a separate process: its `DA` and `DB` lines of `STATIONS`
and its split rows are the bridge's to the byte, and its reading of
the same records gives the same strain rate.

**Run here**, 2026-12-14 (macOS arm64, Python 3.12, no solver): 308
checks, 0 failed, and 380, 0 failed, with `GB_SEM3D_PARITY` naming the
package's folder. Six mutations of the module (the tangent's $z$ not
turned up, the weight not shared in the split, the rate over
$\Delta t / 2$, the strain key left off, the pair's offsets swapped,
the strain read a sample late) each fail the suite.

**What only a real run can check.** These need the solver (a devel
`7e77ed7` build, as the real-run leg of sect. 11.8) and are not yet
run: that the solver writes the strain files under these names and
in this format; that its strain components are the tensor's (not
engineering shear) in its $z$-up frame, so the contraction's factor 2
and the sign of $t_z$ hold; that a strain sample $k$ is at the time
of a velocity sample $k$; that every `DA` and `DB` station is located
in the solid, in the element the split chose; and the accuracy of a
channel near an element face.

## References

- Karney, C. F. F., 2011, Transverse Mercator with an accuracy of a
  few nanometers: Journal of Geodesy, 85(8), 475-485,
  doi:10.1007/s00190-011-0445-3.
- Komatitsch, D., and Tromp, J., 1999, Introduction to the spectral
  element method for three-dimensional seismic wave propagation:
  Geophysical Journal International, 139(3), 806-822,
  doi:10.1046/j.1365-246x.1999.00967.x.
- Tape, W., and Tape, C., 2012, A geometric setting for moment tensors:
  Geophysical Journal International, 190(1), 476-498,
  doi:10.1111/j.1365-246X.2012.05491.x.
- Vincenty, T., 1975, Direct and inverse solutions of geodesics on the
  ellipsoid with application of nested equations: Survey Review,
  23(176), 88-93, doi:10.1179/sre.1975.23.176.88.
