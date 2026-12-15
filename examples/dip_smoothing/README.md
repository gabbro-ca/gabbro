# Dip estimation, and smoothing along the dip

Updated 2026-12-14 01:15 MST

We estimate the slope of dipping events from a noisy panel with
`dip`, smooth the panel along that slope with `pwsmooth`, and compare
it with `smooth` across traces, which ignores the slope: along the dip
the events remain and the noise goes, across traces the events are
filtered away in time by a response we can predict exactly.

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

## The flow

`math` makes four 25 Hz Ricker events on parallel lines
$t = \tau + p\thinspace x$ with $p = 0.12$ s/km, on 60 traces 25 m apart
sampled at 4 ms, so the slope is $p\thinspace\Delta x / \Delta t = 0.75$
samples per trace; `noise` adds seeded noise of rms 0.2. `dip`
estimates the slope field from the noisy panel alone, with
`rect1=20 rect2=10 niter=20`. `f.map` then
runs `pwsmooth rect=5` along the estimated dip over the noise-free
panel and the noisy one, each element listing the dip file among its
inputs since `pwsmooth` reads it through `dip=`, and another `f.map`
runs `smooth rect2=5` across traces over the same two. A python
action draws the noisy panel, the dip, and the two smoothings of the
noisy panel.

`gb plan --tree` on a fresh copy:

```
clean                 run  this task has not run before
|-- noisy             run  upstream clean will rebuild
|   |-- dip           run  upstream noisy will rebuild
|   |   |-- along-0   run  upstream clean and dip will rebuild
|   |   |-- along-1   run  upstream noisy and dip will rebuild
|   |   |   `-- draw  run  upstream noisy, dip, along-1 and across-1 will rebuild
|   |   `-- draw      ...  shown above
|   |-- along-1       ...  shown above
|   |-- across-1      run  upstream noisy will rebuild
|   |   `-- draw      ...  shown above
|   `-- draw          ...  shown above
|-- along-0           ...  shown above
`-- across-0          run  upstream clean will rebuild
8 of 8 task(s) would run
```

## What check.py asserts, and why

```
ok   dip estimate: median 0.7324 samples per trace over 2910 samples, true 0.7500, tolerance 0.05
ok   along the dip, signal kept: 0.9967 of the rms, at least 0.95
ok   along the dip, error left: 0.381 of the input error, at most 0.5; across traces leaves 0.565
ok   across traces, a time filter: largest difference from the predicted filter 3.8e-08 of the peak, at most 1e-05; it keeps 0.6162 of the rms
```

- **dip finds the slope.** Where the events are (the noise-free panel
  at least a tenth of its peak), the median estimate must be the true
  0.75 samples per trace within 0.05. The median, because the
  estimate is noisy sample by sample: between the tenth and ninetieth
  percentiles it spans about 0.63 to 0.79. Changed 2026-12-14 00:17 MST
  (issue #474, decided on the maintainer's rules 2026-12-13): `dip`
  reads with the all-pass destructor, which draws a noisy estimate to
  no slope, and runs `rect1=20 rect2=10 niter=20` here where it ran
  `rect1=10 rect2=5 niter=5`. The earlier read held this claim only
  at the shipped 0.75 samples per trace, beside the $1/\sqrt{2}$ its
  bias drew every estimate toward (0.4866 for a true 0.25, 0.7889 for
  1); the new read at the old settings, five passes over boxes of 10
  by 5, left the slope wandering in the noise between the events and
  fell short at 0.5, 0.75 and 1 sample per trace (0.4459, 0.6824 and
  0.9011).
- **Along the dip, the events stay.** `pwsmooth` over the noise-free
  panel keeps at least 95% of its rms where the window is whole: a
  plane wave at the given dip passes through, and the estimated dip
  is close enough to the true one that little is lost.
- **Along the dip, the noise goes.** Over the noisy panel the error
  against the noise-free one falls to at most half of what it was,
  0.381 measured. A triangle of half-width $r$ leaves white noise at
  $\sqrt{(2r^2 + 1)/(3r^3)} = 0.37$ of its rms for $r = 5$; along the
  estimated dip we measured 0.369 of the noise left where the window
  is whole and 0.452 in the four traces at each side, where it clips.
  The move along the dip is all-pass, so it keeps the noise's every
  frequency as the triangle's sum of independent samples predicts,
  where the earlier three-point read damped it a little (0.370 left,
  and 0.386 before `pwsmooth` dropped the reads past a trace's ends,
  issue #476).
- **Across traces, the events are filtered in time, exactly as
  predicted.** For events on parallel lines, trace $j + l$ is trace
  $j$ delayed by $l\thinspace p\thinspace\Delta x$, so a triangle across traces is a
  filter in time with the triangle's response at $f\thinspace p\thinspace\Delta x$:
  $\left[\sin(\pi f r p \Delta x) / (r \sin(\pi f p \Delta x))\right]^2$.
  `check.py` applies that filter to the noise-free panel itself and
  requires `smooth`'s output to match it within $10^{-5}$ of the
  peak, where the window is whole; it keeps 62% of the rms.

We also ran `check.py` against runs with six other noise seeds (1, 2,
3, 4, 6, 7), and with each of the seven at the slopes 0.25, 0.5 and 1
sample per trace (`p` of 0.04, 0.08 and 0.16 s/km): every claim held
in all 28 runs, the dip medians from 0.035 below the truth to 0.018
above it, below it in 22 of the 28. Changed 2026-12-14 01:15 MST (issue #474,
decided on the maintainer's rules 2026-12-14): the read splits a
slope at its nearest whole sample and `dip` leaves out the residuals
that read past a trace's ends; the numbers on this page are measured
again. Changing the slope in `CFG` after a run
fails the dip and the across-trace claims.

## The figure

The flow writes [dip.png](dip.png): the noisy panel, the estimated
dip, the panel smoothed along the dip, and the panel smoothed across
traces.

<!-- figure: dip.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
