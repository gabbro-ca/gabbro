# The data vector of the joint inversion: spec, v1

Updated 2026-12-06 00:55 MST

Status: accepted 2026-11-17 16:29 MST, D1 to D7 ruled (sect. 8); written on the maintainer's instruction of
2026-11-17 to make the Kilauea project rerun end to end in gabbro
(`Kilauea_ambient/paper/science_2027/RERUN_MAP.md` sect. 4, item 1).
One tool, `datavec`: the agreement of the eikonal and the
path-tomography phase velocity cell by cell, and the assembly of
the table and the cells that `jointvs` reads (`joint-vs-v1.md`
sect. 4). It ports the maintainer's programs of
`aaronjgirard/Kilauea_ambient`, REV2 `c16_agree/c16_agree.py` and
REV3 `run5/code/run5_freeze.py` with `run5/par/run5_rules.json`,
read at `054f2ff`; the vector it reproduces is run5's
(`REV3/run5/data/c16_data_run5.txt`, md5 `494adbe5`), the input of
the model of record of 2026-10-12. The note
`report/C16_AGREE_2026-10-07.md` of that repository records the
method and the maintainer's decisions of 2026-10-07; this spec is the
contract.

## 1. One tool, and where it lands

The tool is general: it knows nothing of Kilauea, calderas or
section lines. Every choice the Kilauea runs made is a parameter
(sect. 5) or an input the flow that calls it supplies (sect. 2), so
another array's vector is another parameter set and other masks.

- **`datavec`**: eikonal maps, tomography maps, station positions,
  H/V site peaks, a DEM and the array-scale rows in; the jointvs table
  and cells out, with the agreement per station and band beside them.

A core registry tool that hands its work to the python package
through the seam (ADR 0046), as `jointvs` does: it is bookkeeping over
tables, not a kernel, and its value is in staying row for row with
the programs it ports. numpy only. It lands with `jointvs` in the
core and moves with it if `joint-vs-v1.md` D1 sends the inversion to
`gabbro-inversion`.

The two programs become one tool. c16 wrote the run3 vector, and
run5's freeze rewrote it by rules 1 to 7; every rule is a parameter
here, so run3's vector and run5's are two parameter sets of one run
(sect. 5), and no intermediate text table is needed.

## 2. Inputs

All maps share the eikonal grid: n1 = x, n2 = y, n3 = band, the
band's centre frequency in Hz on axis 3 (`eikonal` writes this
layout; `raytomo` is run on the same grid, as c12 was).

| input | what | Kilauea source |
|---|---|---|
| `eik=` | eikonal phase velocity, m/s; 0 where none | `gbeikonal` output (c11, passes e2 to 0.50 Hz and e1 from 0.524 Hz) |
| `eikgroup=` | eikonal group velocity, m/s | `groupout=` |
| `eikscat=` | phase slowness scatter over the sources, fraction | `scatterout=` |
| `eikhits=` | sources per cell | `hitsout=` |
| `tomo=` | path-tomography phase velocity, m/s; non-positive where the cell is not covered | `gbraytomo` (c12) |
| `checker=` | the checkerboard recovery of the cell on the same pairs, recovered over true | c12 gate a (`c12_cell_flags`) |
| `holes=` | int map n1 = x, n2 = y: 1 where a cell without a station may enter on the tomography alone; optional, none by default | the Kilauea flow writes c12's rectangle, 2600 m by 2400 m about the caldera source, with `spike` and `math` from par-file values (D3) |
| `recs=` | stations: n1 = 3 (x m, y m, elevation m) in the grid's frame | `DELIVERABLES/geom_km.rsf`, `elev.rsf` |
| `hv=` | per station: n1 = 2 (site peak Hz, nan where none; set: 1 inside the reference set, 0 outside) | c14 (`c14_hvsr_stations.txt`: `flag` site, not `decoupled`, `in_1099`) |
| `dem=` | surface elevation m, n1 = x, n2 = y in the grid's frame, any spacing | `DEM_merged` resampled to 25 m (`dem25.rsf`) |
| `array=` | rows in jointvs's form (n1 = 7, cell $-1$), appended as they are | c13 fjdisp fundamental (7 rows), c15 all-pair P refraction (1 row) |
| `mode1=` | grouped rows: n1 = 8 (f, value, sigma, type, mode, ix, iy, group), each row's error scaled by its group's size | c23 run4 table, the first-mode rows tagged `line A` or `B` |
| `lines=` | int n1 = 3 (group, ix, iy), n2 = the cells of each group | the section lines of `c22_tdbayes/out/section/lines.json` |

**The third column of `recs=`, and the key `vertical`** (added 2026-12-06 00:55 MST,
issue #371, ruled by the maintainer on 2026-12-05). `recs=` and
`ttfield stations=` (`earthquake-location-v1.md` sect. 2) are both
n1 = 3 by stations with x and y first, and the third column is the
opposite quantity in each: elevation in metres, positive up, here, and
depth in metres, positive down, there. A table made for one and given
to the other ran with every station's height negated. The header key
`vertical` says which one a table holds: a quoted string, as
`epoch<i>` of `rsf-v1.md` is, `vertical="elevation"` or
`vertical="depth"`. `datavec` reads `recs=` by it:

- `vertical="elevation"`: read, and nothing is said.
- `vertical="depth"`: refused in one sentence that says the table
  holds depth and `datavec` reads elevation. It does not negate the
  column: the datum of a depth is the cube's, not the grid's.
- any other value: refused, the value named.
- no key: read as elevation, as before the key, to the same bytes, and
  one line on stderr says the table does not say and was taken for
  elevation.

No tool of gabbro writes a station table today, so its maker sets the
key: `keys={'vertical': 'elevation'}` in `gabbro.io.rsf.create`, or
`gbput vertical=elevation` on a table that exists.

`hv=` and `recs=` are in the same station order; the programs matched
c11, c12 and c14 by position within 10 m and every station matched
(1812 of 1812, c16 log), so the shared order is the program's
outcome, not a change. The H/V rules that make `hv=` (response,
wind, coupling) are the c14 stage, a tool of their own
(`RERUN_MAP.md` sect. 4, item 7).

## 3. The rule

Per station cell $k$ and band $b$, with $c_e$, $s$, $n$ the eikonal
phase velocity, scatter and sources of the cell and $c_t$, $\sigma_b$
the tomography and its band error:

- the eikonal datum exists when $n \ge$ `nmin=` and $c_e > 0$; its error
  is $\sigma_e = \max(f_c,\ s/\sqrt{\max(n, 1)})$, $f_c$ = `floorc=`;
- the tomography is compared at the bands of `tomoerr=`, its error
  $\sigma_t = \max(f_c, \sigma_b)$;
- the cell and band agree when
  $|c_t/c_e - 1| \le k\sqrt{\sigma_e^2 + \sigma_t^2}$, $k$ = `agreek=`;
- where they agree, the carried error is
  $\sigma = \max(f_c,\ |c_t - c_e| / \bar c)$, $\bar c = (c_t + c_e)/2$.

**Rows of a station cell**, band by band in the order of `eik=`'s
axis 3, at the bands of `phase=` only:

1. no tomography at the band (not in `tomoerr=`, or $c_t$ absent): the
   eikonal row alone at $\sigma_e$;
2. agreement: the tomography row at $\sigma$, then, under
   `onephase=n`, the eikonal row at the same $\sigma$; at a band of
   `tomodrop=` the tomography row is withheld and the eikonal row
   enters at $\sigma$ whatever `onephase=` says;
3. disagreement: no phase row;
4. a group row at `flooru=` where the band is in `group=`,
   $n \ge$ `nmin=` and the group velocity is positive;

then one H/V row: the log-mean of the site peaks of the cell's
stations, value and frequency both that mean, error `floorh=` when
any of them is in the reference set, else `floorh2=`.

**Rows of a hole cell** (a cell of `holes=` with no station, admitted
when some band has $c_t$ and a checker recovery of at least
`chkmin=`): at each band of `phase=` and `tomoerr=` and not of
`tomodrop=`, with $c_t$ and that recovery, the tomography row at
$\sigma_t$.

**The array rows**: `array=` in its order, its P refraction rows
(type 4) at error `psig=` when it is given; then `mode1=`, each row
at error `m1sig=` $\times\sqrt{N_\ell}$, $N_\ell$ the cells of its group
in `lines=` (at Kilauea a group is a section line, and the scaling
keeps one line's rows from outweighing the cells' own). A row of a
cell not in its group is refused, as the program refused it.

**The cells.** One per occupied cell of the grid (a station falls in
cell $\lfloor (x - o_x)/d_x \rfloor$, $\lfloor (y - o_y)/d_y \rfloor$),
its surface the mean elevation of its stations; one per admitted hole
cell, its surface the mean of `dem=` over the cell (nan cells of the
DEM ignored) or, where the DEM has no value there, the mean elevation
of the `nnz=` nearest stations. The x and y of a cell are its centre.
Cells and rows run in the order of $(i_x, i_y)$, which is the order of
the program's cell names `cIII_JJJ`, with the array rows after them.

## 4. Outputs

- the table, float n1 = 7, as `jointvs` reads it (`joint-vs-v1.md`
  sect. 4): frequency, value, relative sigma, type (0 phase, 1 group,
  2 H/V, 3 S, 4 P refraction), mode, cell index in the cells or $-1$,
  depth m; double precision, as `jointvs`'s table is;
- `cellsout=`: float n1 = 5 (ix, iy, x m, y m, surface m), the cells
  `jointvs` takes as `cells=`;
- `agreeout=`: float n1 = 8 per station and band (c_e, s, n, c_t,
  checker, ratio, spread, admitted) on (field, band, station), the
  program's `c16_agreement_stations.txt`;
- `textout=`: the table in the program's text form (`f value
  sigma_rel type mode cell depth_m # source`, the cell named
  `cIII_JJJ` or `array`), so that a run can be compared with the
  program's files and read by eye;
- stderr: the counts the program logged (rows per kind, cells with
  stations, hole cells admitted, the DEM minus nearest-station
  elevation of the hole cells, the rows each rule removed).

The program's band summary (`c16_agreement_bands.txt`) and its figures
are a reading of `agreeout=`, not part of the tool.

## 5. Parameters, with the Kilauea values

| parameter | meaning | run3 (c16) | run5 |
|---|---|---|---|
| `phase=` | bands where the eikonal phase enters (c11's gates) | 0.250 to 0.897, ten bands | same |
| `group=` | bands where the eikonal group enters | 0.25 to 0.50, 0.648 to 1.145 | none (rule 1) |
| `tomoerr=` | band:error where the tomography is compared (c12's band errors) | 0.25:0.08, 0.30:0.17, 0.35:0.16, 0.40:0.16, 0.45:0.14, 0.50:0.31, 0.524:0.15, 0.648:0.12, 0.772:0.08, 0.897:0.07 | same |
| `tomodrop=` | bands whose tomography row is withheld (rule 3) | none | 0.45, 0.50, 1.145 |
| `onephase=` | one phase row per agreed cell and band (rule 4) | n | y |
| `floorc=`, `flooru=` | error floors of phase and group | 0.05, 0.08 | same |
| `floorh=`, `floorh2=` | H/V error inside and outside the reference set | 0.10, 0.20 | same |
| `agreek=` | the agreement factor $k$ | 1 | same |
| `nmin=` | sources per eikonal cell | 10 | same |
| `chkmin=` | checker recovery a hole cell's band needs | 0.5 | same |
| `nnz=` | nearest stations of a hole cell without a DEM value | 3 | same |
| `psig=` | error of a P refraction row (rule 5) | as given (0.05) | 0.10 |
| `m1sig=` | first-mode error per $\sqrt{N_\ell}$ (rule 6) | no `mode1=` | 0.15 |
| `bandtol=` | Hz within which two band frequencies are one band | 0.006 | same |

run5's rules name the eikonal rows kept at the withheld bands
(`eik_keep_bands`, 0.45 and 0.50) and drop the eikonal rows at a
withheld band not kept; `tomodrop=` keeps the eikonal row at every
withheld band, which is the same vector because 1.145 Hz is not a
band of `phase=`. Rule 2 (the eikonal pass per band) and rule 7 (H/V,
fjdisp, cells as run3) are not parameters: the pass is chosen when `eik=` is built, and
rule 7 is what the tool does when nothing else is asked.

The run5 vector this reproduces holds 15950 rows: 10676 tomography
and 2415 eikonal phase, 1039 H/V, 7 fjdisp, 1 P refraction, and 1092
and 720 first-mode rows on lines A and B (errors 0.9367 and 1.0392);
the cells are run3's 2126 (1711 with stations, 415 holes), of which
2118 carry rows.

## 6. Verification

Reference tests in `tests/tools/test_reference.py`, run by `make check`:

- **V1** the rule on a planted grid: four stations in three cells, two
  bands, one agreement, one disagreement, one band without tomography;
  every row, error and order as sect. 3 states.
- **V2** `onephase=` and `tomodrop=`: the rows each removes, and the
  eikonal row at the carried error under `tomodrop=`.
- **V3** the hole cells: the checker threshold, the DEM mean over the
  cell, the fall-back to the nearest stations where the DEM is nan.
- **V4** the H/V row: the log-mean, the two errors.
- **V5** `array=`, `psig=`, `mode1=` and `lines=`: the error per line,
  the refusal of a first-mode row off its line.
- **V6** the round trip: the table and cells read by `jointvs`
  without a refusal; `textout=` read back equal to the table.
- **V7** the refusals: maps of different shape, a station off the
  grid, a band of `phase=` missing from `eik=`, a non-positive error.
- **V8** the key `vertical` (issue #371): a `recs=` without it runs
  with the one line; with `"elevation"` it says nothing and gives the
  same table and cells; the swapped table, the stations as
  `ttfield stations=` reads them under `"depth"`, is refused in one
  sentence with no output; a value that is neither is refused.

Parity with the programs, `tests/tools/parity_data_vector.py`
(outside `make check`: the programs and their tables are not in this
repository), from the tables the programs read, rebuilt as the maps of
sect. 2 (c11's station table at its station cells, c12's at its
station and hole cells with their checker flags, c14's site peaks,
`dem25.rsf`, c13 and c15's rows, c23's run4 rows, `lines.json`):

| | what | pass |
|---|---|---|
| Q1 | run3's parameters against `REV2/c16_agree/c16_data.txt` (md5 `d5833be3`, 43609 rows) and `c16_cells.txt` (2126 cells) | every row equal in order, type, mode, cell and depth, and in value and sigma at the text's precision; every cell equal |
| Q2 | run5's parameters against `REV3/run5/data/c16_data_run5.txt` (md5 `494adbe5`, 15950 rows) and `c16_cells_run5.txt` | as Q1, and the counts of sect. 5 |
| Q3 | Q2's table through `jointvs` at fixed weights (30, 10) on the box of `joint-vs-v1.md` P3 | the same rms and Vs as P3 to $10^{-12}$ |
| Q4 | `agreeout=` against `c16_agreement_stations.txt` | ratio, spread and admission equal at the text's precision |

The md5 of a whole file is not the target: the programs' headers
carry the time of writing and the md5 of their inputs. The rows are.
A row whose value the program rounded (c11 and c12 write integers)
is compared at that rounding, since the parity inputs are the rounded
tables; a gabbro run from `eikonal` and `raytomo` maps carries full
precision, and its vector differs from run5's by that rounding and by
whatever the new measurements change.

## 7. Provenance

The programs are the maintainer's, read in full (audit rule 4 of
`docs/design/cwp-cteam-audit.md`); `PROVENANCE.md` gets the entry
when the tool lands. They are numpy and matplotlib only, call no
compiled program and carry no third-party code. The agreement rule,
the carried error and run5's rules are the maintainer's decisions of
2026-10-07 and 2026-10-12, recorded in the note and in the run5
registration (`REV3`, sect. 3.20); no paper is ported.

## 8. Decisions, ruled 2026-11-17 16:29 MST

- **D1, the name: `datavec`.**
- **D2, one tool.** The agreement and the freeze rules in one tool,
  run5's rules as parameters (sect. 1). The table edits of
  `REV3/r3_variants` stay a later question.
- **D3, the hole region: an input, not a rule.** The tool is general
  (sect. 1), so it takes `holes=` as any mask on the grid and has no
  notion of a caldera. The Kilauea flow writes c12's rectangle
  (2600 m by 2400 m centred on the source at $-411$, 1658 m) from
  par-file values with `spike` and `math`, which reproduces run5's
  2126 cells; the collapse mask of `DEM_merged` is a variant the flow
  can supply for a sensitivity test, not a default.
- **D4, keep run5's rule** at 0.45 and 0.50 Hz: the eikonal row at the
  error the withheld tomography decided, through `tomodrop=`.
- **D5, `raytomo` gains a forward mode.** A `model=` input that
  forwards a slowness map along the pairs' straight rays and writes
  synthetic curves in the form `raytomo` reads. The flow builds c12's
  checkers (10 per cent, 1.5 km) with `math`, forwards them with
  `raytomo model=`, inverts the synthetic curves with `raytomo`, and
  reads the recovery with `recovery`; that recovery is `checker=`.
  The forward mode is an amendment of `raytomo`'s spec, written with
  `RERUN_MAP.md` sect. 4 item 2 (`raytomo` on traveltimes).
- **D6, the H/V rules are a gabbro tool.** The maintainer's ruling of
  2026-11-17 that the published Kilauea work shows gabbro work only
  puts the c14 rules (response correction, the low-wind selection,
  the coupling flag, the reference set) in a tool of their own beside
  `hvsr`, which writes `hv=`; its spec follows this one.
- **D7, the first-mode rows come from a gabbro tool.** By the same
  ruling, the f-k mode separation that makes `mode1=` is a gabbro
  tool, specified from the method description and the literature
  (the prototype's `sffkpolydipfilter` stays unread under the clean
  room); until it exists `mode1=` takes c23's rows as given.
