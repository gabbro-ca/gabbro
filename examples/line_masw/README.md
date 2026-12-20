# A 2D line of shots and nodes, from SEG-Y to a Vs section and FWI-ready data

Updated 2026-12-18 22:39 MST

We take a synthetic 2D line, 15 shots recorded by 60 nodes, from its
SEG-Y file to a shear-velocity section by roll-along MASW, and on to
the inputs of a full-waveform inversion (FWI): a start model on the
inversion's grid, a source wavelet, and the shots prepared for the
misfit. The shots are made from a known model, so every stage can be
held to the truth: the picked phase velocities, the Vs section, and
what the preparation does to the shots.

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py` reads its known answers from there too.

## The line and its shots

The nodes are 2 m apart from $x = 0$ to 118 m, the shots 8 m apart
from $x = 1$ to 113 m, between nodes. A soft layer of Vs 160 m/s
thickens linearly from 2 m at $x = 0$ to 5 m at the line's end, over
a layer of 300 m/s down to 12 m and a half space of 500 m/s; Vp/Vs is
2 throughout and the density Gardner's.

`rayleigh` computes the fundamental mode's phase velocity
$c(f, x)$ of the model's column every 4 m, at 49 frequencies from 2
to 50 Hz. A python action makes the shots from it, one mode and
nothing else: each trace's spectrum is

$$U(f) = \frac{S(f)}{\sqrt{r}} \exp\left(-2\pi i f \left|\int_{x_s}^{x_r} \frac{dx}{c(f, x)}\right|\right),$$

$S$ a Ricker of 15 Hz peaked at 0.08 s, tapered to zero below 2 Hz
and above 50 Hz, $r$ the offset (at least 1 m), the slowness
interpolated linearly between the columns and integrated along the
line. That is the local-mode approximation: right for a model that
changes slowly over a wavelength, as this one does. White noise of 5%
of the median trace rms is added with a fixed seed. The shots go to
SEG-Y (`convert`, IEEE floats) and the flow reads them from there.

## The flow

1. **SEG-Y in.** `convert` reads the file into one trace per column;
   `put` gives the cube the line's geometry, nodes along axis 2 and
   shots along axis 3, in metres.
2. **Spreads and panels.** On each side of each shot, the 24 nodes from
   the first at least 3 m away, outward: `window` cuts them, `reverse`
   turns the low side outward, `put` sets the offsets, and `dispersion`
   makes the phase-shift panel (Park, Miller and Xia 1998), all in one
   pipe, so the spreads never reach the disk. 18 spreads fit on the
   line, two per cell.
3. **Cells.** The spreads are binned by their centres into nine cells
   8 m apart; each cell's panels are averaged (`cat`, `stack`).
4. **Picks.** `pickpanel method=ridge` tracks the fundamental mode
   through each cell's panel between 6 and 35 Hz. A python action
   bins the ridge into the table `jointvs` reads, the median pick in
   every 2 Hz, each a Rayleigh phase velocity with a relative sigma
   of 2%.
5. **Vs section.** `jointvs` inverts every cell at once, ten layers of
   1 to 3 m over a half space at 15.5 m, the lateral and vertical
   weights fixed at 1, the cells spread over four cpus (the same result
   at any count). Vp/Vs is held near the model's 2 by its bounds
   (1.99 to 2.01) and a strong pull to it: the example gives the
   inversion the ratio, not the Vp structure, which would hand it the
   model's interfaces.
6. **Start model.** A python action reads each cell's layers at the
   grid's depths (0.5 m) and interpolates ln Vs linearly between the
   cells; `smooth` smooths it, `math` makes Vp from the ratio and the
   density by Gardner's rule.
7. **FWI shots and source.** `window` cuts the shots to 0.8 s. The
   line-source correction convolves each trace with $1/\sqrt{t}$
   integrated over each sample (Forbriger and others 2014), the kernel
   made by `math` and applied by `convolve`. `bandpass` takes both the
   shots and the source, a `wavelet` Ricker at the propagator's
   0.2 ms, to 5 to 25 Hz: an analog response, so the same filter at
   both intervals. Each shot is muted ahead of the line
   $t = 0.02 + |x - x_s|/600$ s with a 30 ms taper (`window`,
   `mutter`, then `cat`), and each trace scaled to a peak of one
   (`scale`).
8. **Figures.** `grey`, `wiggle` and `graph` draw a shot as recorded
   and as prepared, a spread, the section on the grid and the
   wavelet; a python action draws a cell's panel with its picks.

The FWI itself, a wave-equation inversion that wants a GPU, is not a
gabbro tool; the example stops at its inputs. It also leaves out what
a field line would add: noise-correlation gathers of the same nodes,
first breaks and a Vp section from them, and the cleaning of picks
that stray.

### Steps that change when their pull requests are merged

The example uses the tools as they are on main. These steps have a
better tool in review, and change when it is merged:

- the band (#546): `bandpass design=band passes=2`, the analog
  Butterworth band-pass run forward and backward, as many inversion
  codes filter, where main's band is a low cut and a high cut in
  series;
- the mute (#547): one `mutter tmute=` call with a file of mute times
  per trace (from first-break picks, say) and a cosine taper, in place
  of the fifteen calls with one line each;
- the scaling (#548): `scale norm=l2`, each trace divided by its
  euclidean norm, as a normalized cross-correlation misfit compares
  traces;
- a line of more than 64 shots joined in one `cat` (#549);
- the start model on the grid by `volgrid` (#536) in place of the
  python action, once it grids cells on one line;
- the first breaks and a Vp section by delay times (#520), giving
  `jointvs` a Vp to hold in place of a ratio, and the cleaning of the
  picks (#537).

`gb plan --tree` on a fresh copy:

```
model                                                                  run  this task has not run before
`-- truth                                                              run  upstream model will rebuild
    |-- synthetic                                                      run  upstream truth will rebuild
    |   `-- segy                                                       run  upstream synthetic will rebuild
    |       `-- read                                                   run  upstream segy will rebuild
    |           `-- shots                                              run  upstream read will rebuild
    |               |-- panel-00                                       run  upstream shots will rebuild
    |               |   `-- cell-0                                     run  upstream panel-00 and panel-06 will rebuild
    |               |       `-- panels                                 run  upstream cell-0, cell-1, cell-2, cell-3, cell-4, cell-5, cell-6, cell-7 and cell-8 will rebuild
    |               |           |-- picks                              run  upstream panels will rebuild
    |               |           |   |-- table                          run  upstream picks will rebuild
    |               |           |   |   `-- jointvs                    run  upstream table, start and cells will rebuild
    |               |           |   |       `-- grid                   run  upstream jointvs will rebuild
    |               |           |   |           |-- start-vs           run  upstream grid will rebuild
    |               |           |   |           |   `-- start-vp       run  upstream start-vs will rebuild
    |               |           |   |           |       `-- start-rho  run  upstream start-vp will rebuild
    |               |           |   |           `-- fig-section        run  upstream grid will rebuild
    |               |           |   `-- fig-panel                      run  upstream panels, picks and truth will rebuild
    |               |           `-- fig-panel                          ...  shown above
    |               |-- panel-01                                       run  upstream shots will rebuild
    |               |   `-- cell-1                                     run  upstream panel-01 and panel-08 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-02                                       run  upstream shots will rebuild
    |               |   `-- cell-2                                     run  upstream panel-02 and panel-10 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-03                                       run  upstream shots will rebuild
    |               |   `-- cell-3                                     run  upstream panel-03 and panel-12 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-04                                       run  upstream shots will rebuild
    |               |   `-- cell-4                                     run  upstream panel-04 and panel-13 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-05                                       run  upstream shots will rebuild
    |               |   `-- cell-5                                     run  upstream panel-05 and panel-14 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-06                                       run  upstream shots will rebuild
    |               |   `-- cell-0                                     ...  shown above
    |               |-- panel-07                                       run  upstream shots will rebuild
    |               |   `-- cell-6                                     run  upstream panel-07 and panel-15 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-08                                       run  upstream shots will rebuild
    |               |   `-- cell-1                                     ...  shown above
    |               |-- panel-09                                       run  upstream shots will rebuild
    |               |   `-- cell-7                                     run  upstream panel-09 and panel-16 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-10                                       run  upstream shots will rebuild
    |               |   `-- cell-2                                     ...  shown above
    |               |-- panel-11                                       run  upstream shots will rebuild
    |               |   `-- cell-8                                     run  upstream panel-11 and panel-17 will rebuild
    |               |       `-- panels                                 ...  shown above
    |               |-- panel-12                                       run  upstream shots will rebuild
    |               |   `-- cell-3                                     ...  shown above
    |               |-- panel-13                                       run  upstream shots will rebuild
    |               |   `-- cell-4                                     ...  shown above
    |               |-- panel-14                                       run  upstream shots will rebuild
    |               |   `-- cell-5                                     ...  shown above
    |               |-- panel-15                                       run  upstream shots will rebuild
    |               |   `-- cell-6                                     ...  shown above
    |               |-- panel-16                                       run  upstream shots will rebuild
    |               |   `-- cell-7                                     ...  shown above
    |               |-- panel-17                                       run  upstream shots will rebuild
    |               |   `-- cell-8                                     ...  shown above
    |               |-- fwi-shots                                      run  upstream shots will rebuild
    |               |   `-- line-source                                run  upstream fwi-shots and kernel will rebuild
    |               |       `-- band                                   run  upstream line-source will rebuild
    |               |           |-- mute-00                            run  upstream band will rebuild
    |               |           |   `-- prepared                       run  upstream mute-00, mute-01, mute-02, mute-03, mute-04, mute-05, mute-06, mute-07, mute-08, mute-09, mute-10, mute-11, mute-12, mute-13 and mute-14 will rebuild
    |               |           |       `-- shown-prepared             run  upstream prepared will rebuild
    |               |           |           `-- fig-prepared           run  upstream shown-prepared will rebuild
    |               |           |-- mute-01                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-02                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-03                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-04                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-05                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-06                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-07                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-08                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-09                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-10                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-11                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-12                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           |-- mute-13                            run  upstream band will rebuild
    |               |           |   `-- prepared                       ...  shown above
    |               |           `-- mute-14                            run  upstream band will rebuild
    |               |               `-- prepared                       ...  shown above
    |               |-- shown-record                                   run  upstream shots will rebuild
    |               |   `-- fig-record                                 run  upstream shown-record will rebuild
    |               `-- shown-spread                                   run  upstream shots will rebuild
    |                   `-- fig-spread                                 run  upstream shown-spread will rebuild
    `-- fig-panel                                                      ...  shown above
start                                                                  run  this task has not run before
`-- jointvs                                                            ...  shown above
cells                                                                  run  this task has not run before
`-- jointvs                                                            ...  shown above
kernel                                                                 run  this task has not run before
`-- line-source                                                        ...  shown above
ricker                                                                 run  this task has not run before
|-- ricker-band                                                        run  upstream ricker will rebuild
|   `-- wavelets                                                       run  upstream ricker and ricker-band will rebuild
|       `-- fig-wavelet                                                run  upstream wavelets will rebuild
`-- wavelets                                                           ...  shown above
75 of 75 task(s) would run
```

## What check.py asserts, and why

```
ok   SEG-Y read: 460800 samples, identical to those written: True
ok   cell 0 picks: 94 from 12.2 to 34.9 Hz, error max 0.46% (at most 1.0), median 0.12% (at most 0.3)
ok   cell 1 picks: 94 from 12.2 to 34.9 Hz, error max 0.34% (at most 1.0), median 0.12% (at most 0.3)
ok   cell 2 picks: 94 from 12.2 to 34.9 Hz, error max 0.33% (at most 1.0), median 0.13% (at most 0.3)
ok   cell 3 picks: 95 from 12.0 to 34.9 Hz, error max 0.34% (at most 1.0), median 0.12% (at most 0.3)
ok   cell 4 picks: 95 from 12.0 to 34.9 Hz, error max 0.37% (at most 1.0), median 0.12% (at most 0.3)
ok   cell 5 picks: 95 from 12.0 to 34.9 Hz, error max 0.36% (at most 1.0), median 0.15% (at most 0.3)
ok   cell 6 picks: 96 from 11.7 to 34.9 Hz, error max 0.40% (at most 1.0), median 0.12% (at most 0.3)
ok   cell 7 picks: 96 from 11.7 to 34.9 Hz, error max 0.33% (at most 1.0), median 0.16% (at most 0.3)
ok   cell 8 picks: 97 from 11.5 to 34.9 Hz, error max 0.37% (at most 1.0), median 0.14% (at most 0.3)
ok   the section fits the table: 108 rows, |ln data - ln prediction| at most 0.42% (at most 1.0)
ok   cell 0 at 25 m, Vs over the top 5 m: 197.1 m/s, true 205.3: -4.00% (at most 6.0)
ok   cell 0 at 25 m, Vs over the top 10 m: 241.3 m/s, true 243.8: -1.03% (at most 2.0)
ok   cell 1 at 33 m, Vs over the top 5 m: 193.6 m/s, true 200.4: -3.42% (at most 6.0)
ok   cell 1 at 33 m, Vs over the top 10 m: 238.4 m/s, true 240.3: -0.78% (at most 2.0)
ok   cell 2 at 41 m, Vs over the top 5 m: 190.1 m/s, true 195.8: -2.93% (at most 6.0)
ok   cell 2 at 41 m, Vs over the top 10 m: 235.5 m/s, true 236.9: -0.62% (at most 2.0)
ok   cell 3 at 49 m, Vs over the top 5 m: 187.4 m/s, true 191.3: -2.07% (at most 6.0)
ok   cell 3 at 49 m, Vs over the top 10 m: 232.6 m/s, true 233.6: -0.42% (at most 2.0)
ok   cell 4 at 57 m, Vs over the top 5 m: 184.1 m/s, true 187.1: -1.62% (at most 6.0)
ok   cell 4 at 57 m, Vs over the top 10 m: 229.6 m/s, true 230.5: -0.39% (at most 2.0)
ok   cell 5 at 65 m, Vs over the top 5 m: 181.9 m/s, true 183.0: -0.62% (at most 6.0)
ok   cell 5 at 65 m, Vs over the top 10 m: 227.1 m/s, true 227.3: -0.11% (at most 2.0)
ok   cell 6 at 73 m, Vs over the top 5 m: 178.3 m/s, true 179.1: -0.48% (at most 6.0)
ok   cell 6 at 73 m, Vs over the top 10 m: 223.6 m/s, true 224.3: -0.31% (at most 2.0)
ok   cell 7 at 81 m, Vs over the top 5 m: 176.4 m/s, true 175.4: +0.55% (at most 6.0)
ok   cell 7 at 81 m, Vs over the top 10 m: 221.0 m/s, true 221.4: -0.16% (at most 2.0)
ok   cell 8 at 89 m, Vs over the top 5 m: 173.5 m/s, true 171.8: +0.96% (at most 6.0)
ok   cell 8 at 89 m, Vs over the top 10 m: 217.8 m/s, true 218.5: -0.29% (at most 2.0)
ok   the soft layer thickens along the line: Vs over the top 10 m falls from 241.3 to 217.8 m/s cell by cell: True
ok   the start model keeps the section: its smoothing moves the 10 m average by at most 0.92% at the cells (at most 2.0)
ok   Vp and density of the start model: Vp/Vs 2.0 to 0.0e+00, Gardner density to 4.7e-08 (at most 1e-06)
ok   the mute: 0 nonzero samples ahead of the line t0 + |x - xs|/v0 in 15 shots
ok   a peak of one per trace: 900 traces, peaks from 1.0000000 to 1.0000000
ok   the band: 0.071% of the energy below 2.5 Hz or above 50 Hz (at most 0.5)
ok   the line-source kernel: its running sum times dt is 2 sqrt(t + dt/2), the integral of 1/sqrt(t), to 1.8e-08 (at most 1e-06)
all claims hold
```

- **The SEG-Y read gives back the shots written.** IEEE floats go to
  SEG-Y and back exactly, so every sample must be equal; the claim
  sees a read that loses or reorders traces.
- **Each pick is the phase velocity the cell's spreads see.** The
  phase-shift transform finds the slowness whose linear moveout best
  matches the phases across the spread, with no common phase of its
  own, so what it measures is the slope of a line fitted to the true
  delay $\tau(x)$ over the spread's offsets: the true slowness
  averaged along the spread. `check.py` computes that slope from the
  same true $c(f, x)$ the shots were made with, averages the cell's
  spreads, and holds every pick within 1% of it and the median within
  0.3%, over at least 15 to 30 Hz in every cell. The picks are within
  0.46% (median 0.16% or less). The column at the cell's centre is no
  answer here: it differs from what the spreads see by up to 2.05% (at
  23 Hz in the first cell), the spreads spanning 46 m of a model that
  changes along them. The velocity axis is 1 m/s fine; at 2 m/s the
  picks were within 0.75%, the half step being 0.7% of the slowest
  velocities.
- **The section fits the table.** The prediction of every row is
  within 1% of the pick (0.42% at worst), so the misfit is no larger
  than the picks' own error.
- **The section holds the true Vs where the data reach.** The claim
  is on the time-averaged Vs, depth over the vertical S time, over the
  top 5 m (within 6%) and 10 m (within 2%) at each cell's centre. The
  value of a single layer is not what surface waves resolve: the
  section spreads each interface's contrast over two or three layers,
  up to 16% off the model in the layers about the soft layer's base,
  while the time to a depth is what the phase velocities hold. The top
  5 m is the looser claim because the picks stop at 35 Hz, below the
  spatial alias of the slowest mode on 2 m nodes,
  $c/(2\Delta x) = 37$ Hz: the shortest wavelength in the first cell,
  4.7 m, does not resolve its 2.6 m soft layer, and the section
  spreads the layer down (4.0% low there, under 1% where the layer is
  3.6 m or thicker). The lowest picks, near 12 Hz and 290 m/s, have
  wavelengths of 24 m and sense to about 10 m, so the claims stop
  there: from 12.5 m, about the top of the half space at 12 m, the
  section is 8% to 24% under the model and nothing is claimed.
- **The soft layer thickens along the line.** The 10 m average falls
  from every cell to the next, as the model's does (243.8 to
  218.5 m/s); the section's falls from 241.3 to 217.8.
- **The start model keeps the section.** Its smoothing moves the 10 m
  average by less than 2% at the cells (0.92%); Vp is exactly twice
  Vs and the density Gardner's to float rounding.
- **The FWI's shots.** No sample ahead of the mute line is left
  nonzero; every trace's peak is one; less than 0.5% of the energy is
  below half the low corner or above twice the high one (0.071%); and
  the line-source kernel is $1/\sqrt{t}$ integrated over each sample,
  its running sum times $\Delta t$ being $2\sqrt{t + \Delta t/2}$.

We ran the flow and `check.py` with five noise seeds (1, 2, 3, 4,
11); every claim held, the worst pick 0.51% off, the worst 5 m
average 4.05% and the worst 10 m average 1.03%. A soft layer of 4 m
at the line's end in `CFG`, in place of 5 m, fails 18 claims after a
run of the 5 m model, and a mute line 20 ms later fails the mute
claim.

## The figures

The flow writes six figures beside this page: `fig-record.png`, a shot
as recorded; `fig-prepared.png`, the same shot prepared for the FWI;
`fig-spread.png`, the first spread in wiggles; `fig-section.png`, the
Vs section on the FWI's grid before smoothing, the soft layer
thickening to the right; `fig-wavelet.png`, the Ricker and its band;
and `fig-panel.png`, the middle cell's panel with its picks and the
true phase velocity of the cell's centre.

<!-- figure: fig-panel.png -->

The figures are not kept in the repository: `gb run` draws them beside
this page, and the project site shows the ones drawn from the commit
the site was built from.

## References

- Forbriger, T., Groos, L., and Schäfer, M., 2014, Line-source
  simulation for shallow-seismic data. Part 1: theoretical background:
  Geophysical Journal International, 198, 1387-1404,
  doi:10.1093/gji/ggu199.
- Gardner, G. H. F., Gardner, L. W., and Gregory, A. R., 1974,
  Formation velocity and density: the diagnostic basics for
  stratigraphic traps: Geophysics, 39, 770-780, doi:10.1190/1.1440465.
- Park, C. B., Miller, R. D., and Xia, J., 1998, Imaging dispersion
  curves of surface waves on multi-channel record: SEG Technical
  Program Expanded Abstracts, 1377-1380, doi:10.1190/1.1820161.
