# The SPECFEM3D and MTUQ bridges: spec, v1

Updated 2026-12-01 11:03 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written in an agentic session on the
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

**Models.** `vp`, `vs` and `rho` are RSF cubes on one grid, $n_1 = x$,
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
`mesh_par()`; `Settings.par` adds or overrides any other.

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

Three kinds of value stay at fixed decimals whatever they are, being
data or derived and not parameters the checks hold the deck to: vp,
vs and rho on a node line and their extremes in the header (`%.1f`),
the topography elevations (`%.2f`), and the frame positions of the
stations and the sources, which come from the projection (`%.3f`,
half a millimetre).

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
paths, the tomography extremes, the checks, and this spec's path.

## 4. The checks (`check_deck`)

Every refusal is collected and raised together, before any file is
written.

- **Geometry**: one more layer than inner interfaces; at most two
  doublings, inside the block's rows; $n_{ex}$ a multiple of the
  slices times $2^{\rm doublings}$; interfaces rising strictly and
  below the lowest topography; the topography and the model covering
  the block; a model top under the highest topography is a warning.
- **Physics**: every value finite and positive (a fluid, $v_s = 0$, is
  not supported); $v_p / v_s > \sqrt{4/3}$ (a positive bulk modulus).
- **Placement**: every station and source inside the block and
  outside the absorbing layer (C-PML, inside the block); every source
  below the surface and above the bottom layer.
- **Time**: `dt_sample` a multiple of `dt`.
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
  judge them.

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
comma lists), the units, and this spec's path. A run with no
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
too deep.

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
overrides (`write_par`), and a `_gabbro` key saying which were set.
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
each family.

A sample that cannot be placed or weighted is dropped and counted,
not refused: one whose $\gamma$, $\delta$ or log weight is NaN, whose
log weight is $+\infty$, or that lies off the lune ($\gamma$ outside
$-30$ to $30$ deg, $\delta$ outside $-90$ to $90$ deg; the edge is on
it). The weights are normalized over the samples kept, so the cells
sum to one whatever was dropped. A log weight of $-\infty$ is a
weight of zero and is kept. The header key `nsamples` is the number
of samples kept and `ndropped` the number dropped, 0 when none, and
`import_posterior` says the count once on stderr (its `log`) when it
is not zero. Changed 2026-12-01 10:45 MST (issue #145): the weights were normalized
before the samples off the lune fell out of the histogram, so its
cells summed to less than one, and one NaN log weight, or log
weights all $-\infty$, made every cell NaN; `nsamples` counted every
sample each time.

Refine output that breaks the contract above is refused in one
sentence that names the file (`MtuqError`): either file missing, a
json with no `delta_95` pair, an npz without one of the three arrays,
arrays of different lengths, no samples at all, or no sample kept
with a weight above zero (every log weight $-\infty$, or every sample
dropped). Changed 2026-12-01 10:43 MST
(issue #148): a json with no `delta_95`, arrays of different lengths
and an npz with no samples ended in a `KeyError` or a numpy
`ValueError` that named neither the file nor the contract.

## 8. Tests and the parity case

`tests/bridge/test_bridge.py` (`make bridge`) needs neither program:
SAC from struct-packed fixtures both ways and both byte orders;
geodesy against Vincenty's worked example and the projection's
symmetries; a deck from a small model and stand-in templates written
for the suite, file by file; the refusals of sect. 4, each by its reason; numbers
the decimals of their file cannot hold (a time step, the half
duration, depth, moment and force of a source, the spacings of a
model and a topography, a block corner and width, an inner
interface, a block bottom, an absorbing-layer thickness) read back
from the deck as given, every node line of the tomography file among
them; numbers the bridge computes (the nodes of grids at decimal
origins and spacings, a far corner, a depth, a moment) written as
their decimals always were, the tomography files the same to the
byte as the one-decimal formats give; the installation
refused three ways; the full run plumbing through stand-in programs;
the import of a stored tiny run (`tests/bridge/data/tiny_run`, closed
forms) sample for sample; the SAC layout read back; a stand-in
driver through its three stages and its posterior imported; refine
output that breaks the contract of sect. 7 refused, case by case;
samples with a NaN, an infinite weight or a position off the lune
dropped and counted, the histogram that of the samples kept. Two legs
run when their environment says so and announce their skip
otherwise: `SPECFEM_BIN` (a real run on a small homogeneous block, the
P onset against distance over $v_p$) and `GB_SF3D_PARITY`
(`tests/bridge/parity.py`).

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
