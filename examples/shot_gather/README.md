# A shot gather, windowed, filtered, and plotted

Updated 2026-12-03 20:21 MST

We make a synthetic shot gather, keep a window of it, filter it with
a zero-phase bandpass, and draw it before and after the filter. It is
the first workflow a new user should be able to run: every step is a
tool, the data are made inside the flow, and the figure is written
by a flow task.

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

The gather is three reflections and a direct arrival. `spike` puts
the reflections at their zero-offset times $t_0$ and `inmo` moves them
onto their hyperbolas $t = \sqrt{t_0^2 + x^2 / v^2}$; `math` draws the
direct arrival on its line $t = x / v_d$; `add` joins them, `convolve`
applies a zero-phase Ricker wavelet from `wavelet`, and `noise` adds
seeded white noise. `f.map` then runs the same `window` over the
noise-free gather and the noisy one, and the same `bandpass` over both
windows, so the filter's effect on the noise can be measured exactly.
The filter runs with `pad=y`: the direct arrival is at $t = 0$ on the
nearest trace, and without padding the half of the zero-phase
response that reaches before zero comes out at the end of the trace,
which is the wrap the `bandpass` manual warns of.
A python action draws the noisy window and its filtered version with
`gabbro.plot.grey`, and `f.result` names what the example is for.

`gb plan --tree` on a fresh copy:

```
wavelet                   run  this task has not run before
`-- clean                 run  upstream events and wavelet will rebuild
    |-- noisy             run  upstream clean will rebuild
    |   `-- wind-1        run  upstream noisy will rebuild
    |       |-- filt-1    run  upstream wind-1 will rebuild
    |       |   `-- draw  run  upstream wind-1 and filt-1 will rebuild
    |       `-- draw      ...  shown above
    `-- wind-0            run  upstream clean will rebuild
        `-- filt-0        run  upstream wind-0 will rebuild
refl                      run  this task has not run before
`-- events                run  upstream refl and direct will rebuild
    `-- clean             ...  shown above
direct                    run  this task has not run before
`-- events                ...  shown above
11 of 11 task(s) would run
```

## What check.py asserts, and why

```
ok   window axes: (n1, d1, o1, n2, d2, o2) = (751, 0.002, 0.0, 48, 0.025, 0.0), want (751, 0.002, 0.0, 48, 0.025, 0.0)
ok   noise rms after / before: 0.3890, predicted 0.3897 from the response, tolerance 3%
     signal-to-noise ratio 1.22 before, 3.03 after (+7.9 dB)
ok   reflection at 0.3 s: peak at 0.300 s, want 0.3 s within one sample
ok   reflection at 0.6 s: peak at 0.600 s, want 0.6 s within one sample
ok   reflection at 0.9 s: peak at 0.900 s, want 0.9 s within one sample
ok   no wrap at the end of the near trace: largest of the last 0.05 s is 1.2e-07 of the trace's largest sample, at most 1e-03
ok   figure: png of (800, 500) pixels, want (800, 500)
```

- **The window keeps exactly what was asked.** `max1=1.5` on a 2 ms
  axis from zero is $1.5 / 0.002 + 1 = 751$ samples, and `n2=48` is
  48 traces with the input's spacing and origin. A window has no
  other job, so its axes are the whole claim.
- **The filter passes noise as its response says.** `bandpass`
  multiplies the spectrum of each trace, padded with zeros, by the
  Butterworth response, so white noise leaves with its power scaled
  by the mean of $|H(f)|^2$ over the band, which `check.py` takes
  over the $n_1$ bins of the trace, where
  $|H(f)|^2 = [1 + (f_{lo}/f)^{2n}]^{-1} [1 + (f/f_{hi})^{2n}]^{-1}$.
  The filter is linear, so the noise after it is exactly the filtered
  noisy window less the filtered noise-free one. `check.py` computes
  the predicted rms ratio from the documented response and holds the
  measured one to it within 3%. The filtered noise has about 5,500
  independent samples (36,048 samples times the 15% of the band that
  passes), so its rms is estimated to about 1%, and 3% is three
  standard deviations.
- **The filter moves no event.** On the nearest trace, at zero
  offset, each reflection arrives at exactly its $t_0$; after the
  zero-phase filter its peak is still there, within one sample. A
  causal filter would have delayed it.
- **The filter wraps nothing.** The last 0.05 s of the nearest
  trace hold no event, so after the filter they hold nothing either:
  the largest sample there is below a thousandth of the trace's
  largest. With `pad=n`, the tool's default, the same claim fails at
  half of the largest sample: the filtered direct arrival, wrapped
  from the start of the trace to its end.
- **The figure is a picture of the size asked for:** a PNG signature
  and a header of $8 \times 100$ by $5 \times 100$ pixels.

We also ran `check.py` against runs with six other noise seeds (1 to
6); every claim held. Changing `fhi`, `tmax`, a reflection time, or
the figure size in `CFG` after a run makes the matching claim fail,
which is how we know each one can.

## The figure

The flow writes [shot.png](shot.png): the windowed gather on the left
and the same window after the bandpass on the right.

<!-- figure: shot.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
