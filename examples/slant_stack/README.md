# The slant stack of known linear events

Updated 2026-12-03 21:25 MST

We slant stack a gather of three linear events into the tau-p domain
and find each event focused at its own intercept and slope, and we
run the dot-product test that shows `slant inv=y` is the exact
adjoint of `slant`.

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

`math` makes the gather in one expression: three 25 Hz Ricker events
on the lines $t = \tau + p\thinspace x$, with $(\tau, p)$ of (0.2 s, 0.2 s/km),
(0.5 s, 0.5 s/km), and (0.8 s, -0.2 s/km), on 48 traces 25 m apart.
`slant` sums along every line of a 61-slope scan from -0.6 to 0.6
s/km. For the dot-product test, `noise rep=y` replaces the gather and
the panel with seeded random values of their own shapes, $x$ and $y$;
`slant` takes $x$ to $L x$ and `slant inv=y` takes $y$ to $L' y$. A
python action draws the gather beside its panel.

`gb plan --tree` on a fresh copy:

```
gather           run  this task has not run before
|-- taup         run  upstream gather will rebuild
|   |-- y        run  upstream taup will rebuild
|   |   `-- lty  run  upstream y will rebuild
|   `-- draw     run  upstream gather and taup will rebuild
|-- x            run  upstream gather will rebuild
|   `-- lx       run  upstream x will rebuild
`-- draw         ...  shown above
7 of 7 task(s) would run
```

## What check.py asserts, and why

```
ok   event tau=0.2 s, p=0.2 s/km: focus at tau=0.200 s, p=0.200 s/km, 45.84 high; want within one sample and one slope step, at least 43.20
ok   event tau=0.5 s, p=0.5 s/km: focus at tau=0.500 s, p=0.500 s/km, 36.54 high; want within one sample and one slope step, at least 34.56
ok   event tau=0.8 s, p=-0.2 s/km: focus at tau=0.800 s, p=-0.200 s/km, 27.45 high; want within one sample and one slope step, at least 25.92
ok   dot-product test: <L x, y> = -56.586242, <x, L' y> = -56.586255, relative difference 2.3e-07, at most 1e-05
```

- **Every line focuses to its own point.** Near each event's
  $(\tau, p)$, the panel's extreme of the event's sign must lie within
  one sample and one slope step of it, and hold at least 90% of
  $n_x |a|$: along its own line every trace adds in phase. The 10%
  allows for the linear interpolation between time samples, which at
  worst reads a 25 Hz Ricker wavelet half a sample (2 ms) from its
  peak, where it is 93% of it.
- **The adjoint is exact.** For any $x$ and $y$,
  $\langle L x, y \rangle = \langle x, L' y \rangle$ holds exactly for
  a linear operator $L$ and its adjoint $L'$, so a random pair is the
  standard test. The only difference allowed is float rounding of the
  stored samples, $10^{-5}$ relative.

Moving an event's slope in `CFG` after a run makes its claim fail.

## The figure

The flow writes [taup.png](taup.png): the gather on the left, its
tau-p panel on the right.

<!-- figure: taup.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
