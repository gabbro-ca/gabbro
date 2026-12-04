# Spiking deconvolution of a known wavelet

Updated 2026-12-03 18:07 MST

We convolve a white reflectivity with a ringing, minimum-phase
wavelet and recover the reflectivity with `deco`'s spiking
deconvolution, which designs its filter from the trace alone.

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

The reflectivity $r$ is 2000 samples of seeded unit-variance white
noise, from `spike mag=0` and `noise` in one pipeline. The wavelet is
the impulse response of a damped resonance,
$h_k = \rho^k \sin(\omega (k+1)) / \sin \omega$, with $\rho = 0.9$ and
$\omega = 2 \pi \cdot 30\thinspace\mathrm{Hz} \cdot \Delta t$, made by `math`
over 120 samples; it starts with $h_0 = 1$, rings at 30 Hz, and is
minimum phase, being the inverse of the two-tap filter
$(1, -2 \rho \cos \omega, \rho^2)$. `convolve` makes the trace
$d = r * h$, and `deco nf=10 gap=1` designs a ten-tap prediction
filter from the trace's autocorrelation and outputs the prediction
error.

`gb plan --tree` on a fresh copy:

```
refl          run  this task has not run before
`-- trace     run  upstream refl and wavelet will rebuild
    `-- deco  run  upstream trace will rebuild
wavelet       run  this task has not run before
`-- trace     ...  shown above
4 of 4 task(s) would run
```

## What check.py asserts, and why

```
     the trace correlates 0.412 with the reflectivity; h0 / |h| = 0.404
ok   deconvolved against reflectivity: correlation 0.9969, at least 0.99
ok   deconvolved rms: 0.9969 of the reflectivity's, within 2%
```

The trace obeys $d_k = r_k + 2 \rho \cos \omega\thinspace d_{k-1} - \rho^2 d_{k-2}$,
so the best prediction of $d_k$ from the past is the last two terms
and its error is exactly $r_k$: spiking deconvolution of this trace
should give back the reflectivity itself, not a scaled or shifted
copy of it.

- **The output is the reflectivity.** Its correlation with $r$ must
  be at least 0.99; the trace itself scores 0.412, close to the
  $h_0 / \lVert h \rVert = 0.404$ a white $r$ predicts.
- **At the reflectivity's own scale.** Because $h_0 = 1$, the
  prediction error has the rms of $r$, and the output's must be
  within 2% of it. The filter is estimated from 2000 samples and
  prewhitened by 0.1%, which is what the 1% and 2% allow for.

We also ran `check.py` against runs with six other reflectivity seeds
(1 to 6); every claim held. Replacing the deconvolved trace with the
input trace fails both claims.
