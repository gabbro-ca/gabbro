# Programmed gain and automatic gain control

Updated 2026-12-03 18:07 MST

We correct a trace that decays with time in two ways: `gain` undoes a
decay it is told exactly, and `agc` flattens a decay it is not told,
nearly. The trace is a sine whose envelope falls as
$e^{-\alpha t} / t$, spreading and absorption together.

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

`math` makes $e^{-\alpha t}\thinspace t^{-1} \sin(2 \pi f t)$ with
$\alpha = 1.5$ /s and $f = 25$ Hz, on 500 samples 4 ms apart from
0.3 s. `gain tpow=1 epow=1.5` multiplies by $t\thinspace e^{\alpha t}$.
`agc rect1=13` divides each sample by the rms of the 25 samples
around it, and runs twice, on the decaying trace and on the gained
one. A python action draws the decaying trace, the gained one, and
the decaying one under `agc`, one above the other.

`gb plan --tree` on a fresh copy:

```
decay             run  this task has not run before
|-- gain          run  upstream decay will rebuild
|   |-- gain-agc  run  upstream gain will rebuild
|   `-- draw      run  upstream decay, gain and agc will rebuild
|-- agc           run  upstream decay will rebuild
|   `-- draw      ...  shown above
`-- draw          ...  shown above
5 of 5 task(s) would run
```

## What check.py asserts, and why

```
ok   gain tpow=1 epow=alpha: largest difference from the sine 5.1e-08, at most 1e-05
ok   agc of the gained sine: largest difference from sqrt(2) level sin 9.5e-08, at most 1e-05, where the window is whole
ok   agc of the decaying trace: envelope from 0.9676 to 1.0031 of sqrt(2) level, within 5%; the input envelope fell by a factor 112
```

- **gain undoes a decay it is told.** $t\thinspace e^{\alpha t}$ times
  $e^{-\alpha t} t^{-1} \sin(2 \pi f t)$ is the sine, so the output
  must equal $\sin(2 \pi f t)$ to float rounding, $10^{-5}$.
- **agc of a constant amplitude is exact.** A 25 Hz sine sampled at
  4 ms has ten samples a period, so $\sin^2$ has five, and the 25
  samples of the window hold exactly five of its periods: their mean
  is exactly $1/2$ and the rms exactly $1/\sqrt{2}$. Wherever the
  window is whole, agc of the gained trace must be
  $\sqrt{2}\thinspace\ell \sin(2 \pi f t)$, with $\ell$ the level, to
  $10^{-5}$.
- **agc flattens a decay it is not told, to within 5%.** Where the
  window is whole, the output divided by the sine (at samples where
  $|\sin| \ge 0.5$) is the envelope agc leaves, and it must lie within
  5% of $\sqrt{2}\thinspace\ell$, while the input's envelope falls by a factor
  of 112 over the same samples. It cannot be exact: across the 0.1 s
  window the envelope changes, so the rms over the window is a little
  above the envelope at its centre, by
  $\sqrt{\sinh(2 \beta h) / (2 \beta h)}$ for a local decay rate
  $\beta = \alpha + 1/t$ and a half-window $h$ (under 2% from 0.3 s
  on), and $\sin^2$ no longer averages to exactly $1/2$ under a
  changing envelope. Measured, the envelope runs from 0.968 to 1.003.

The trace starts at 0.3 s on purpose. We first started it at 0.1 s,
and there the decay rate $\alpha + 1/t$ is so high in the first full
windows that agc left the envelope 9.5% low, failing a 5% claim; we
moved the start rather than loosen the claim, because the claim is
about a decay that is slow across one window. Running the flow with
`gain` told the wrong rate (`epow` 0.1 too high) fails the first two
claims.

## The figure

The flow writes [gain.png](gain.png): the decaying trace, the trace
after `gain`, and the decaying trace after `agc`.

<!-- figure: gain.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.
