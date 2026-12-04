# Smoothing and filtering compared

Updated 2026-12-03 18:07 MST

We measure the frequency responses of three low-pass filters,
triangle smoothing (`smooth`), a Butterworth low-pass (`bandpass`),
and a trapezoid (`filter`), and find each equal to its theoretical
response, tone by tone.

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

`math` makes a panel of 49 traces, trace $j$ holding
$\cos(2 \pi f_j t)$ with $f_j$ from 0 to 120 Hz in steps of 2.5 Hz,
the trace's own axis-2 coordinate; the traces are 2 s long, so every
tone sits on the 0.5 Hz grid of their transform. Three tasks filter
the same panel: `smooth rect1=4`, `bandpass fhi=30 nhi=4`, and
`filter f=20,40 a=1,0`. A python action draws each filter's measured
gain over its theoretical response; the functions that compute both
live in `flow.py`, where `check.py` imports them.

`gb plan --tree` on a fresh copy:

```
tones         run  this task has not run before
|-- smooth    run  upstream tones will rebuild
|   `-- draw  run  upstream tones, smooth, bandpass and filter will rebuild
|-- bandpass  run  upstream tones will rebuild
|   `-- draw  ...  shown above
|-- filter    run  upstream tones will rebuild
|   `-- draw  ...  shown above
`-- draw      ...  shown above
5 of 5 task(s) would run
```

## What check.py asserts, and why

```
ok   smooth response: largest difference from theory 1.8e-08 over 49 tones, at most 1e-04; gain 0.0737 at 90.0 Hz
ok   bandpass response: largest difference from theory 1.1e-08 over 49 tones, at most 1e-04; gain 0.0123 at 90.0 Hz
ok   filter response: largest difference from theory 9.6e-09 over 49 tones, at most 1e-04; gain 0.0000 at 90.0 Hz
```

Each filter is linear and zero phase, so a cosine comes out as the
same cosine times the filter's response at its frequency. For every
trace, `check.py` measures that gain as the least-squares scale from
input to output and holds it to theory within $10^{-4}$:

- **Triangle smoothing** with `rect1` $= r$ averages with weights
  $(r - |l|)/r^2$, whose response is the squared Dirichlet kernel
  $\left[\sin(\pi f r \Delta t) / (r \sin(\pi f \Delta t))\right]^2$:
  zero at $f = 1/(r \Delta t) = 62.5$ Hz, and a side lobe near 90 Hz
  that passes 7% of the band a low-pass is meant to stop. `smooth`
  mirrors at the trace's ends, so its gain is measured where the
  window is whole.
- **The Butterworth low-pass** is
  $1 / \sqrt{1 + (f / f_{hi})^{2n}}$, falling monotonically and
  passing 1.2% at 90 Hz.
- **The trapezoid** is its breakpoints joined by straight lines:
  1 up to 20 Hz, 0 from 40 Hz.

`bandpass` and `filter` scale each trace's discrete spectrum, which
is circular, and every tone is on the grid, so their gains are
measured over the whole trace. The measured differences are about
$10^{-8}$, float rounding; the tolerance is far above that and far
below any real departure. Changing `rect`, `fhi`, or a trapezoid
breakpoint in `CFG` after a run fails the matching claim.

## The figure

The flow writes [responses.png](responses.png): each filter's
measured gains (dots) over its theoretical response (line).

<!-- figure: responses.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
