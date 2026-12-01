# The 3-D Fourier transform of a plane wave

Updated 2026-11-30 12:17 MST

We transform a 3-D plane wave to frequency and two wavenumbers with
`fft1` and `fft3`, find its energy on the line the slownesses predict,
with the sign convention the tools document, and transform it back.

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

`math` makes a cube of 128 samples by 32 by 24 traces holding one
20 Hz Ricker wavelet on the plane $t = t_0 + p_x x + p_y y$, with
$p_x = 0.1$ s/km and $p_y = -0.15$ s/km. One pipeline task runs `fft1`
(real to its complex half spectrum along time), then `fft3 axis=2`,
then `fft3 axis=3`, the intermediates never on disk; a second runs
the three inverses in reverse order.

`gb plan --tree` on a fresh copy:

```
cube          run  this task has not run before
`-- fk        run  upstream cube will rebuild
    `-- back  run  upstream fk will rebuild
3 of 3 task(s) would run
```

## What check.py asserts, and why

```
ok   f-k axes: (n, d, o) = [(65, 1.953125, 0.0), (32, 1.25, -20.0), (24, 1.66666666666667, -20.0)], want [(65, 1.953125, 0.0), (32, 1.25, -20.0), (24, 1.6666666666666665, -19.999999999999996)]
ok   peak on k = -p f: 16 frequencies from 8.0 to 40.0 Hz, the peak at most 0.50 bins from (-px f, -py f), want at most 1
ok   inverse transforms: largest error 5.96e-08 of the peak, at most 1e-05
```

- **The axes are the documented ones.** Frequency from zero in steps
  of $1/(n_t \Delta t)$; each wavenumber axis from
  $-\lfloor n/2 \rfloor / (n\thinspace\Delta x)$ in steps of
  $1/(n\thinspace\Delta x)$, zero in the middle. The header stores a derived
  axis value to 15 significant digits, so the comparison is to a
  relative $10^{-9}$.
- **The plane wave lies on $k = -p f$.** Both tools use the negative
  exponent, $X_k = \sum_j x_j e^{-2 \pi i k j / n}$, so a wave delayed
  by $p_x x$ along $x$ has, at frequency $f$, the spatial phase
  $e^{-2 \pi i f p_x x}$, whose transform peaks at $k_x = -p_x f$; the
  same holds along $y$. At every one of the 16 frequencies between 8
  and 40 Hz (9.8 to 39.1 Hz on the grid) the largest $|X|$ must lie
  within one bin of $(-p_x f, -p_y f)$ on both axes. The opposite
  sign would put it at $(+p_x f, +p_y f)$, already 1.56 and 1.76 bins
  away at 9.8 Hz and farther above it, which is how a sign error
  fails the claim.
- **The inverses give the cube back,** to float rounding: $10^{-5}$
  of the peak.

Flipping the sign of $p_x$ in `CFG` after a run makes the second claim
fail.
