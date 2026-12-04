# Velocity analysis of CMP gathers of known velocity

Updated 2026-12-03 18:07 MST

We recover the rms velocity of three synthetic CMP gathers from their
semblance scans, correct each gather's moveout with the picked
velocities, and stack it. The gathers are made with known velocities,
so the picks can be held to the truth.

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

Each gather is made by `math` in one expression: four Ricker
reflections, each on its hyperbola $t = \sqrt{t_0^2 + x^2 / v^2}$,
with $v = v_0 + 0.4\thinspace t_0$ and $v_0$ of 1.5, 1.7, and 1.9 km/s for the
three gathers, then `noise` with a seed per gather. `f.map` runs one
`velan` scan over the three gathers. A python action picks each scan
into an rms velocity trace; `nmo` reads that trace through `vel=`, so
the pick is listed among the task's inputs, and `stack` sums the
corrected gather over offset. A second action draws the first gather,
its scan with the picked and true velocities, and the corrected
gather.

The picker finds the semblance peaks in time (local maxima of at
least 0.3, at least 0.2 s apart) and takes each pick as the
semblance-weighted centroid of the scan within 40 ms of the peak,
where the semblance is within 5% of the peak's. We first picked the
single highest sample instead, and measured that it sits two or three
samples off $t_0$ on a tilted ridge of the scan; at the farthest
offset that left up to 1.14 samples of residual moveout, where the
centroid leaves at most 0.27 over the five noise seeds we ran.

That offset is the method's, not an off-by-one in `velan`. Semblance
(Neidell and Taner 1971) is a ratio of energies over a window, so a
window centred a few samples off $t_0$ still finds the wavelet aligned
across offsets, at a slightly different velocity: the scan's maximum
is a ridge that tilts to lower velocities as time increases, not a
point. Moveout also stretches the far traces' wavelet (Dunkin and
Levin 1973), which lowers the semblance at $t_0$ and the true velocity
below the ridge's on either side. Without noise, on the first gather
at $t_0 = 0.6$ s, the scan holds 0.966 at $t_0$ and the true velocity
and 0.979 three samples before or after it; on a finer velocity grid
the ridge there reaches 0.994, 0.010 km/s above the true velocity
before $t_0$ and as much below it after. At 1.8 s the stretch is small
and the ridge nearly flat, 0.9994 at $t_0$ and 0.9996 three samples
off. The noise decides where on that ridge the highest sample falls:
two or three samples after $t_0$ for 7 of the 12 reflections and
before it for 5, at most one scan step off in velocity. A semblance
computed with numpy from the analytic Ricker hyperbolas, with no
interpolation, agrees with `velan`'s scan to 0.016 wherever its window
holds energy, and a flat pair of spikes scores one over exactly the
five samples centred on them at `rect=3`, so the window is centred as
the tool says.

`gb plan --tree` on a fresh copy:

```
cmp-a                        run  this task has not run before
|-- scan-0                   run  upstream cmp-a will rebuild
|   |-- pick-cmp-a           run  upstream scan-0 will rebuild
|   |   |-- cmp-a-nmo        run  upstream cmp-a and pick-cmp-a will rebuild
|   |   |   |-- cmp-a-stack  run  upstream cmp-a-nmo will rebuild
|   |   |   `-- draw         run  upstream cmp-a, scan-0, pick-cmp-a and cmp-a-nmo will rebuild
|   |   `-- draw             ...  shown above
|   `-- draw                 ...  shown above
|-- cmp-a-nmo                ...  shown above
`-- draw                     ...  shown above
cmp-b                        run  this task has not run before
|-- scan-1                   run  upstream cmp-b will rebuild
|   `-- pick-cmp-b           run  upstream scan-1 will rebuild
|       `-- cmp-b-nmo        run  upstream cmp-b and pick-cmp-b will rebuild
|           `-- cmp-b-stack  run  upstream cmp-b-nmo will rebuild
`-- cmp-b-nmo                ...  shown above
cmp-c                        run  this task has not run before
|-- scan-2                   run  upstream cmp-c will rebuild
|   `-- pick-cmp-c           run  upstream scan-2 will rebuild
|       `-- cmp-c-nmo        run  upstream cmp-c and pick-cmp-c will rebuild
|           `-- cmp-c-stack  run  upstream cmp-c-nmo will rebuild
`-- cmp-c-nmo                ...  shown above
16 of 16 task(s) would run
```

## What check.py asserts, and why

```
ok   cmp-a vrms at 0.6 s: picked 1.7425 km/s, true 1.7400: 0.19 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-a stack at 0.6 s: 0.958, at least 0.9 of 1.0
ok   cmp-a vrms at 1.0 s: picked 1.8997 km/s, true 1.9000: 0.01 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-a stack at 1.0 s: 0.798, at least 0.9 of 0.8
ok   cmp-a vrms at 1.4 s: picked 2.0599 km/s, true 2.0600: 0.00 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-a stack at 1.4 s: 0.669, at least 0.9 of 0.7
ok   cmp-a vrms at 1.8 s: picked 2.2252 km/s, true 2.2200: 0.09 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-a stack at 1.8 s: 0.595, at least 0.9 of 0.6
ok   cmp-b vrms at 0.6 s: picked 1.9400 km/s, true 1.9400: 0.00 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-b stack at 0.6 s: 0.967, at least 0.9 of 1.0
ok   cmp-b vrms at 1.0 s: picked 2.1000 km/s, true 2.1000: 0.00 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-b stack at 1.0 s: 0.754, at least 0.9 of 0.8
ok   cmp-b vrms at 1.4 s: picked 2.2688 km/s, true 2.2600: 0.18 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-b stack at 1.4 s: 0.691, at least 0.9 of 0.7
ok   cmp-b vrms at 1.8 s: picked 2.4366 km/s, true 2.4200: 0.22 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-b stack at 1.8 s: 0.576, at least 0.9 of 0.6
ok   cmp-c vrms at 0.6 s: picked 2.1400 km/s, true 2.1400: 0.00 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-c stack at 0.6 s: 0.985, at least 0.9 of 1.0
ok   cmp-c vrms at 1.0 s: picked 2.3040 km/s, true 2.3000: 0.11 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-c stack at 1.0 s: 0.756, at least 0.9 of 0.8
ok   cmp-c vrms at 1.4 s: picked 2.4690 km/s, true 2.4600: 0.15 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-c stack at 1.4 s: 0.656, at least 0.9 of 0.7
ok   cmp-c vrms at 1.8 s: picked 2.6270 km/s, true 2.6200: 0.08 samples of residual moveout at 1.20 km, at most 0.5
ok   cmp-c stack at 1.8 s: 0.568, at least 0.9 of 0.6
```

- **The picked velocity flattens every reflection.** For each gather
  and each reflection, `check.py` reads the picked trace at $t_0$ and
  computes the residual moveout at the farthest offset $x_m$,
  $\Delta t = |\sqrt{t_0^2 + x_m^2/v_p^2} - \sqrt{t_0^2 + x_m^2/v^2}|$,
  and requires at most half a sample. The claim is about moveout and
  not about kilometres per second because the data resolve velocity
  less and less with depth: an error of 0.02 km/s moves the far trace
  by 0.9 to 1.5 samples at 0.6 s and by 0.2 to 0.35 of a sample at
  1.8 s, across the three gathers. A fixed velocity tolerance would
  be too loose at the top and too tight at the bottom; half a sample
  of moveout means the same thing everywhere.
- **Moveout correction with those picks lines the reflections up.**
  The stack at each $t_0$ keeps at least 90% of the reflection's
  amplitude. Moveout maps each trace's peak to $t_0$ however much it
  stretches the wavelet, so aligned traces stack to nearly the full
  amplitude: with the true velocities, the stacks at 0.6 s and 1.8 s
  keep 95% to 99% of it. With the true velocity plus one scan step,
  0.02 km/s, the slowest gather's stack at 0.6 s keeps 88%, so the
  claim sees an error of that size where the moveout is large.

We ran the flow and `check.py` with five noise seeds (1, 11, 21, 31,
41); every claim held, the worst residual moveout being 0.27 samples
and the least stack 0.927 of its reflection. Changing the velocity
gradient in `CFG` after a run fails every pick claim.

## The figure

The flow writes [velan.png](velan.png): the first gather, its
semblance scan with the picked velocity (line) and the true ones
(circles), and the gather after moveout correction.

<!-- figure: velan.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.

## References

- Dunkin, J. W., and Levin, F. K., 1973, Effect of normal moveout on a
  seismic pulse: Geophysics, 38, 635-642.
- Neidell, N. S., and Taner, M. T., 1971, Semblance and other coherency
  measures for multichannel data: Geophysics, 36, 482-497.
