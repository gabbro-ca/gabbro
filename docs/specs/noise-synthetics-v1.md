# Synthetic noise wavefields and recovery tests: spec, v1

Updated 2026-12-03 03:48 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written by the agent on the maintainer's
instruction of 2026-11-16 to bring the end-to-end synthetic noise
tests of the 2023 Kilauea work (the "D1" tests) into gabbro, so that
every tool the Kilauea papers use is a gabbro tool. The spec lands in
the same draft pull request as the six tools it specifies; sect. 10
lists what the maintainer's review rules on.

## 1. Six tools, and where they land

The D1 tests (`Kilauea_ambient/REV3/r3_e2e/`, read on 2026-11-16 at
`054f2ff`) carry known models through the whole chain the real data
went through: the surface wave of each frequency is simulated as a
membrane wave on the model's local phase-velocity map, a field of
uncorrelated sources (a diffuse annulus and, optionally, a localized
source) is correlated at the station geometry, and the correlations
are measured and inverted as the real ones were. What comes back is
held to the known model. This spec makes the pieces that are not
already gabbro tools into six:

- `noisesrc`: the sources, an annulus per seed and a local source.
- `membrane`: the Green's functions of the 2D membrane wave equation
  on local phase-velocity maps, from every station to every source.
- `noisecorr`: the correlation volume of the field those sources
  make, written as `xcorr domain=time` writes one.
- `velbody`: the true models, as edits of a base model inside a disk.
- `elevslice`: a column model hung from its surface, read at
  elevations.
- `recovery`: the anomaly of a field in disks against a ring, and the
  share of a reference anomaly it holds.

The measurement in between is not re-implemented: `ftan`, `eikonal`,
`raytomo` and `pairasym` read the volume `noisecorr` writes, and the
inversion is the joint-inversion tool's. All six land in the core as
python-seam tools (ADR 0046), CPU, no GPU twin; sect. 10 D1 to D3
rule on the placement and on scipy.

## 2. Interface

**A field** (`membrane`'s input, `velbody`, `elevslice`, `recovery`):
float, $x$ on axis 1 and $y$ on axis 2 at the cell centres in metres,
a third axis on axis 3: frequency in Hz for a phase-velocity volume
(what `eikonal` writes), layers from the top for a column model, or
elevation in metres. A cell holds a value when it is finite and above
zero; a cell of zero is unmodelled, and no tool invents a value for
it except `membrane`, which must (sect. 3 item 1).

**The station table** `recs=`: float, $n_1 = 2$ ($x$, $y$ in metres),
$n_2$ = stations, as `ftan`, `eikonal` and `srclocate` read it.

**The source table** (`noisesrc`'s output, `membrane`'s and
`noisecorr`'s `srcs=`): float, $n_1 = 3$ ($x$, $y$ in metres, group),
$n_2$ = sources; the group is the seed of an annulus source and 0 for
the local source.

**The Green's functions** (`membrane`'s output, `noisecorr`'s
input): complex, stations on axis 1, sources on axis 2, the input
volume's frequencies on axis 3.

**The correlation volume** (`noisecorr`'s output): float, lag on axis
1 (seconds, $o_1 < 0$), receivers on axis 2, masters on axis 3, one
block on axis 4, `xcorr_blocks="ZZ"`: what `pickdisp`, `ftan`,
`eikonal`, `pairasym` and `backproject` read.

**The recovery table** (`recovery`'s output): float, $n_1 = 5$ (the
recovered anomaly, the reference anomaly, their ratio, 1 where the
ratio was taken, the zone's cells), zones on axis 2, the input's axis
3 on axis 3.

## 3. `membrane`, pinned

1. **The medium.** Per frequency $f$ of axis 3 the slowness map
   $s = 1/c$ of the modelled cells; the unmodelled cells by harmonic
   interpolation, the five-point Laplacian zero, with the map's edge
   held at the background $s_b$, the median slowness of the modelled
   cells. The slowness at a grid node is bilinear from the cell
   centres, and $s_b$ beyond the map.
2. **The grid.** Square, centred on $(x_c, y_c)$; interior half-width
   $W_0$ (`half=`); step
   $h = \min(h_{\max},\ c_{\min}/(f\thinspace\mathrm{ppw}))$; an absorbing
   layer of thickness $L = \max(\mathrm{pmlwl}\thinspace c_b/f,\ \mathrm{pmlmin}\thinspace h)$;
   $n = \lceil 2(W_0 + L)/h \rceil + 1$ nodes a side. By default the
   centre is the middle of the stations' and sources' box and $W_0$
   reaches the farthest of them plus `margin=`.
3. **The equation.** In the $e^{-i\omega t}$ convention,
   $\nabla\cdot\nabla u + k_h^2 u = -\delta$ with
   $k_h^2 = 4\thinspace(1 - J_0(k h))/h^2$ and $k = \omega s$: the five-point
   stencil with its dispersion corrected on average over direction, so
   the free-space solution is $\tfrac{i}{4} H_0^{(1)}(k r)$.
4. **The absorbing layer.** Coordinate stretching
   $\partial_x \to \partial_x / e_x$,
   $e_x = 1 + i\thinspace\sigma_0 (d/L)^2/\omega$,
   $\sigma_0 = 1.5\thinspace c_b \ln(1/R)/L$, $d$ the depth into the layer and
   $R$ = `rpml=`; the operator is
   $\partial_x (e_y/e_x)\thinspace\partial_x + \partial_y (e_x/e_y)\thinspace\partial_y + e_x e_y k_h^2$,
   complex symmetric, zero beyond the last nodes.
5. **The solve.** One sparse LU per frequency (SuperLU through scipy,
   natural column order on the matrix permuted by a geometric nested
   dissection with leaves of `leaf=` nodes, no pivoting, symmetric
   mode), then one solve per station: the point source spread onto the
   4 by 4 nodes about it by Keys' cubic convolution ($a = -1/2$) over
   $h^2$, and the field read at every source the same way. By
   reciprocity that is $G(\text{station}, \text{source})$, in the
   station-to-source direction the correlation needs.
6. **Order and processes.** Frequencies highest first, `nproc=` at a
   time in forked processes; the residual of the first chunk's solve
   is reported.

## 4. `noisesrc`, pinned

Per seed $s$ in `seeds=`, in the order given: numpy's
`default_rng(seedpos + s)`, then $r = \sqrt{U(r_1^2, r_2^2)}$ (`r1=`, `r2=`)
for `nsrc=` sources, then $\theta = U(0, 2\pi)$ for as many, and the
sources $(x_0 + r\cos\theta,\ y_0 + r\sin\theta,\ s)$. The local
source $(x_{loc}, y_{loc}, 0)$ last, when asked for.

## 5. `noisecorr`, pinned

1. **The sources summed**: the $n$ of group `seed=` at power $1/n$
   each, and the local source, when the table holds one, at
   $p(f)$: `pow1=` at and below `f1=`, `pow2=` at and above `f2=`,
   linear between. The local source is always in the sum when present,
   at zero power if so asked, so that the draw of item 2 is the same
   at every power.
2. **The cross-spectrum** at frequency index $k$, $G$ the stations by
   sources at that frequency and $D$ the powers:

    $$S = \overline{G}\thinspace D^{1/2}\thinspace(I + E)\thinspace D^{1/2}\thinspace G^{T},$$

    $E$ hermitian with zero diagonal, its upper triangle complex normal
    of variance $1/K$ drawn by `default_rng((seedph + seed, k))`,
    $K$ = `nstack=`; $E = 0$ when $K = 0$.
3. **The coherency** $C_{mr} = S_{mr}/\sqrt{S_{mm} S_{rr} + 10^{-12}}$.
4. **The lags** $\tau_j = -\tau_{\max} + j\thinspace\Delta\tau$,
   $j = 0 \ldots 2\tau_{\max}/\Delta\tau$, and

    $$c_{mr}(\tau) = 2\thinspace\Delta f\thinspace\mathrm{Re}\sum_k w_k\thinspace C_{mr}(f_k)\thinspace e^{2\pi i f_k \tau},$$

    $w$ a cosine ramp $\tfrac12(1 - \cos(\pi (i + \tfrac12)/n_t))$ over
    the first and last $n_t$ = `ntaper=` frequencies.
5. **The sign.** A source at $\mathbf{s}$ puts the pair's energy at
   $\tau = (|\mathbf{s} - \mathbf{x}_m| - |\mathbf{s} - \mathbf{x}_r|)/c$:
   energy that reaches the master later is at positive lag, `xcorr`'s
   convention and `srclocate`'s `sign=1`.

## 6. `velbody`, pinned

$r$ the distance of a cell centre from $(x_0, y_0)$. `op=null`: per
slice, every held cell with $r \le$ `rad=` takes
$\exp(\overline{\ln v})$ over the held cells with
`r1=` $< r \le$ `r2=`. `op=scale`: every held cell with $r \le$
`rad=` whose coordinate $a$ satisfies `amin=` $\le a \le$ `amax=`
is multiplied by `fac=`; $a$ is axis 3's coordinate, or the same
sample of `coord=`. `op=column`: every held cell of slice $k$ takes
`col=`$[k]$. The D1 models are, in these terms (the B0 base, Vs and
Vp/Vs as separate fields):

| D1 model | calls |
|---|---|
| M_null | `op=null` about $S_0$, `rad=1300 r1=1300 r2=2500`, on Vs and on Vp/Vs |
| M_col | M_null, then `op=scale` about $X_c$, `rad=600 fac=0.85 amin=-1000 amax=0 coord=` the layers' mid-elevations |
| M_shallow | M_null, then `op=scale` about $S_0$, `rad=1290 fac=0.70 amin=0 amax=800 coord=` the layers' mid-depths, the half space's infinite |
| M_wide | M_null, then `op=scale` about $S_0$, `rad=1290 fac=0.93 amin=-1000 amax=0`, mid-elevations |
| M_deep | M_null, then the M_col body at `amin=-3000 amax=-1000` |
| M_topo | `op=column` with the start column on Vs and 1.8 on Vp/Vs |

## 7. `elevslice` and `recovery`, pinned

**`elevslice`.** For a column with surface $z_s$ and thicknesses
$t_1 \ldots t_n$ (the last a half space), layer $l$ spans the depths
$[\sum_{i<l} t_i,\ \sum_{i \le l} t_i)$, the last to infinity; at
elevation $z$ the cell takes the value of the layer holding
$z_s - z$, and zero when $z_s < z$.

**`recovery`.** For a field $v$, zone $C$ (the held cells with
$|\mathbf{x} - \mathbf{x}_z| \le r_z$) and ring $R$ (the held cells
with $r_1 \le |\mathbf{x} - \mathbf{x}_r| \le r_2$), at each slice

$$a_C(v) = \overline{\ln v}_C - \overline{\ln v}_R .$$

The table holds $a_C(\mathrm{rec}) - a_C(\mathrm{rec0})$,
$a_C(\mathrm{ref}) - a_C(\mathrm{ref0})$, and their ratio where the
second is at least `amin=` in size. A field whose axis 3 differs from
the input's is read in $\ln v$ by linear interpolation at the input's
coordinates. The D1 rules in these terms: Rule N's
$\pi_C = a_C(\text{inverted null}) / a_C(\text{observed})$ is
`ref=` the observed model; Rule B's
$r_C = [a_C(\text{inv } T) - a_C(\text{inv } T_0)] / [a_C(T) - a_C(T_0)]$
is `rec0=` the inverted null, `ref=` the true body model and `ref0=`
the true null; both with `amin=0.03`. The medians over seeds and the
go and kill thresholds are the registration's, and stay in the flow
that applies them.

## 8. Verification, the plan this spec is

In `tests/tools/test_reference.py`, numpy constructions:

- **M1, the free field** (`membrane`, needs scipy): a uniform
  1000 m/s map at 0.4 and 0.5 Hz, two stations, four azimuths each,
  2 to 7 km: the apparent phase velocity within 0.5 per cent of $c$
  and the amplitude within 5 per cent of
  $\tfrac{i}{4}H_0^{(1)}(kr)$, D1's simulator gate (i).
- **M2, reciprocity**: four points as both stations and sources in a
  map with a slow block: $G$ symmetric to $10^{-4}$ of its largest.
- **N1, a diffuse field** (`noisecorr`): 720 sources on a ring 60 km
  about four stations, far-field Hankel functions: every pair's lags
  correlate above 0.99 with $J_0(kd)$ summed to lags the same way.
- **N2, the formula**: random Green's functions, a stack of $K = 50$,
  a local source on a power ramp: the volume equals an einsum of
  sect. 5 to `rtol=1e-5`.
- **N3, a planted source**: the annulus silenced, one source among
  nine stations: every pair's peak is at sect. 5 item 5's lag within
  a lag step, and a grid search on the peaks puts the source within
  100 m.
- `noisesrc` against numpy's draw; `velbody`, `elevslice` and
  `recovery` against loops over cells; and each tool's refusals.

**Parity with the D1 scripts**, one-off, on the Mac on 2026-11-16,
the scripts imported from `Kilauea_ambient/REV3/r3_e2e/code` and the
tools run through `gb` (the script is the maintainer's, beside his
Kilauea flow, `synthetic_noise_tests/parity/parity_d1.py`):

| tool | case | largest difference |
|---|---|---|
| `noisesrc` | the 5000 sources of seeds 1 to 5 | $8.2\times10^{-4}$ m, float32 at 15 km |
| `membrane` | M_null at 0.15 and 0.30 Hz, 61 stations by 201 sources | $2.0\times10^{-7}$ and $3.6\times10^{-7}$ of the largest $\lvert G \rvert$ |
| `noisecorr` | 12 stations, 8 frequencies, $K = 45227$, a local source | $10^{-16}$ of the largest lag value |
| `velbody` | M_null, M_col, M_shallow, M_topo from B0 | $9.5\times10^{-8}$ relative, float32 |
| `elevslice` and `recovery` | Rule N (M_null seed 1) and Rule B (M_col seed 1) against `d1_metrics.json` | $6\times10^{-8}$ in $a_C$ and $\pi$, $2.4\times10^{-7}$ in $r$ |

## 9. Out of scope, on purpose

The in-line side-energy calibration of the local source's power
(`d1_inline.py`, `d1_xcorr.py inline`): `pairasym` measures the side
energies, and the matching is the flow's. The Rayleigh dispersion
forward from Vs to phase velocity (disba in D1): it belongs to the
joint inversion, and a flow calls it from there. The 3D SPECFEM3D
version (`d1_sf3d_*`), which stopped at its gate. Synthetic continuous
records for `xcorr` to correlate: the correlations are made directly,
as D1 made them; a records mode would test `xcorr`'s preprocessing
too and is a later question. A GPU `noisecorr`, whose cost is the
sources' cross terms, $n_{src}^2$ per station pair block.

## 10. Decisions taken here, and what is flagged

- **D1, the placement.** ADR 0070 puts modelling in `gabbro-wave`.
  `membrane` is a frequency-domain simulator whose purpose is the
  passive chain's verification, and its consumers are all core tools,
  so it lands in the core beside them. Flagged: the maintainer may
  rule it belongs in `gabbro-wave` with the phase 11 engines.
- **D2, scipy.** ADR 0046 makes a seam tool numpy-only. `membrane`
  needs a sparse direct solver, which numpy does not have, and J0;
  SciPy is on the approved list (`docs/design/dependency-policy.md`).
  Accepted in ADR 0074: scipy as an optional extra, `gabbro[sim]`,
  imported only by `membrane`, which refuses without it, as the zarr
  extra is imported only by the chunk store. The other five tools are
  numpy only.
- **D3, no GPU twin.** The LU is CPU; `noisecorr`'s product with the
  cross terms is the one GPU candidate, a `gabbro-passive` question
  once a production run needs it.
- **D4, units.** Metres and m/s throughout, where the D1 scripts used
  kilometres: the solution is unchanged by the scale, and the parity
  holds to float32.
- **D5, defaults.** The D1 values that are general become defaults
  (12 points per wavelength, a 200 m coarsest step, a one-wavelength
  layer of at least 12 steps at $R = 10^{-6}$, leaves of 64, the
  generator offsets 1000 and 2000, a two-frequency taper). The Kilauea
  ones do not: the annulus, $K = 45227$, the power law and the lags
  are said in the flow. `nstack=` defaults to 0, exactly uncorrelated
  sources.
- **D6, the grid's centre.** D1 centred the grid on $S_0$ with a
  15.5 km interior; the default here is the middle of the stations'
  and sources' box, and `xc=`, `yc=` and `half=` reproduce D1's.
- **D7, a ratio left out** is written as 0 with a 0 in the flag
  column, where D1 left it out of the decision and reported it.
- **D8, the elevation reading** is its own tool, not an option of
  `recovery`, because the inverted models need not share the true
  model's cells or layers (D1's did not: 2117 against 2108 cells).

## 11. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e
                scripts memsim.py, d1_xcorr.py, d1_models.py,
                d1_common.py and d1_metrics.py, a maintainer's
                program; with the papers of sect. 12 per tool.

The scripts are the maintainer's own (audit rule 4; the
Kilauea_ambient section of `docs/design/cwp-cteam-audit.md`), python
with numpy and scipy, no Madagascar API, no licence text, written in
his analysis sessions of 2026-10-10 to 2026-10-12; they were read in
full with `REV3/r3_e2e/LOG.md`.

## 12. Papers

- Aki, K. (1957). Space and time spectra of stationary stochastic
  waves, with special reference to microtremors. Bull. Earthq. Res.
  Inst. 35, 415-456.
- Chew, W. C. and Weedon, W. H. (1994). A 3D perfectly matched medium
  from modified Maxwell's equations with stretched coordinates.
  Microwave and Optical Technology Letters 7(13), 599-604.
- George, A. (1973). Nested dissection of a regular finite element
  mesh. SIAM Journal on Numerical Analysis 10(2), 345-363.
- Keys, R. (1981). Cubic convolution interpolation for digital image
  processing. IEEE Transactions on Acoustics, Speech, and Signal
  Processing 29(6), 1153-1160.
- Snieder, R. (2004). Extracting the Green's function from the
  correlation of coda waves: a derivation based on stationary phase.
  Physical Review E 69, 046610.
- Tanimoto, T. (1990). Modelling curved surface wave paths: membrane
  surface wave synthetics. GJI 102(1), 89-100.
