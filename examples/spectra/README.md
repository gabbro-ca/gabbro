# The spectrum of three tones in white noise

Updated 2026-11-30 12:17 MST

We take a trace of three tones in white noise to its spectrum with
`fft1` and back with `fft1 inv=y`, and to its power spectral density
with `psd`, and we read every tone's frequency and amplitude, the
noise level, and Parseval's identity off the outputs.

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

`math` makes $s(t) = \sum_i a_i \sin(2 \pi f_i t)$ with tones of
amplitude 1, 0.5, and 0.3 at 10, 25, and 60 Hz, on 1000 samples 4 ms
apart, and `noise` adds seeded white noise of variance
$\sigma^2 = 0.0025$ in the same pipeline. The trace is 4 s long, so
the transform's bins are $1 / (n\thinspace\Delta t) = 0.25$ Hz apart and every
tone sits exactly on one. One task each runs `fft1`, `fft1 inv=y` on
its output, and `psd taper=none`; a python action draws the density
on a log scale with `gabbro.plot.graph`.

`gb plan --tree` on a fresh copy:

```
signal        run  this task has not run before
|-- spectrum  run  upstream signal will rebuild
|   `-- back  run  upstream spectrum will rebuild
`-- psd       run  upstream signal will rebuild
    `-- draw  run  upstream psd will rebuild
5 of 5 task(s) would run
```

## What check.py asserts, and why

```
ok   spectrum axis: (n1, d1, o1) = (501, 0.25, 0.0), want (501, 0.25, 0.0)
ok   fft1 then fft1 inv=y: largest error 9.81e-09 of the peak, at most 1e-05; axis (1000, 0.004, 0.0), want (1000, 0.004, 0.0)
ok   the loudest bins: [10.0, 25.0, 60.0] Hz, want [10.0, 25.0, 60.0]
ok   tone at 10.0 Hz: amplitude 0.9997 from |X|, 0.9997 from the psd, want 1.0 within 5%
ok   tone at 25.0 Hz: amplitude 0.5009 from |X|, 0.5009 from the psd, want 0.5 within 5%
ok   tone at 60.0 Hz: amplitude 0.3028 from |X|, 0.3028 from the psd, want 0.3 within 5%
ok   noise floor: 2.024e-05 per Hz over 466 bins, want 2 var dt = 2.000e-05 within 15%
ok   Parseval: sum(psd) df = 0.673425, mean square 0.673425, within 1e-05
```

- **The transform's axis and its inverse.** A real trace of $n$
  samples has $n/2 + 1$ non-negative frequencies, $1/(n\thinspace\Delta t)$
  apart from zero, and `inv=y` gives the trace and its time axis back;
  the round trip differs by float rounding only, so the tolerance is
  $10^{-5}$ of the peak.
- **Each tone at its own frequency, with its own amplitude.** An
  on-bin sine of amplitude $a$ has $|X_k| = a\thinspace n/2$ in the
  unnormalized forward transform, and in the one-sided density
  $P_k$, $\sqrt{2 P_k\thinspace\Delta f} = a$. The three loudest bins, taken
  at least six bins apart, must be the three tones, and both readings
  of each amplitude must be within 5%. The noise moves a tone's
  amplitude by about $\sigma \sqrt{2/n} / a$, 0.75% for the weakest,
  so 5% is several standard deviations.
- **The noise floor is the white-noise level.** White noise of
  variance $\sigma^2$ has the one-sided density $2 \sigma^2 \Delta t$.
  The mean of the 466 bins at least six bins from any tone, less the
  two end bins, must be within 15% of it: each periodogram bin is an
  exponential variable, so their mean has a relative standard
  deviation of $1/\sqrt{466} \approx 4.6\%$, and 15% is about three.
- **Parseval.** With no taper, `psd` scales so that
  $\sum_k P_k\thinspace\Delta f$ equals the trace's mean square. That is an
  identity, held to $10^{-5}$.

We also ran `check.py` against runs with six other noise seeds (1, 2,
4, 5, 6, 7); every claim held. Moving a tone, its amplitude, or the
noise variance in `CFG` after a run makes the matching claim fail.

## The figure

The flow writes [psd.png](psd.png): the density on a log scale, the
three tones standing over a flat floor.

<!-- figure: psd.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
