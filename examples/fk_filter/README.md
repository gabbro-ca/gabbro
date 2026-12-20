# An f-k filter built from gabbro tools

Updated 2026-12-18 17:06 MST

We keep the slow event of a gather and remove the fast one by a mask
on the frequency and wavenumber plane, with gabbro tools alone:
`fft1` and `fft3` take the gather to f-k, `math` writes the mask,
`add mode=mul` applies it to the complex spectrum, and the two
inverse transforms bring the gather back (issue #535). The same chain
under a mask of ones changes nothing.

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

`math` makes a gather of 256 samples at 2 ms on 96 traces 5 m apart
holding two 25 Hz Ricker events on the lines $t = t_0 + x / v$, one at
$v = 800$ m/s and one at $v = 3200$ m/s, and the slow one alone for
the check. One pipeline runs `fft1` (each trace to its complex half
spectrum) and `fft3 axis=2` (along the traces, zero wavenumber in the
middle). The mask is real, on the spectrum's grid: `dd type=float` of
the spectrum gives a real file with its axes (and says on stderr that
it kept the real part, which is all the mask needs), and `math`
writes

$$
m(f, k) = \tfrac{1}{2}\left[1 + \tanh\left(\frac{|k| - f / v_b}{k_w}\right)\right],
$$

one where $|k|$ is above $f / v_b$ (slower than $v_b = 1600$ m/s) and
zero below, with a taper of width $k_w = 0.002$ 1/m. `add mode=mul`
multiplies the complex spectrum by it (a real input joins a complex
one as its real part), and `fft3 axis=2 inv=y` and `fft1 inv=y`
bring the gather back.

`gb plan --tree` on a fresh copy:

```
gather            run  this task has not run before
`-- fk            run  upstream gather will rebuild
    |-- ones      run  upstream fk will rebuild
    |   `-- same  run  upstream fk and ones will rebuild
    |-- mask      run  upstream fk will rebuild
    |   `-- kept  run  upstream fk and mask will rebuild
    |-- kept      ...  shown above
    `-- same      ...  shown above
slow              run  this task has not run before
7 of 7 task(s) would run
```

## What check.py asserts

- Under a mask of ones the chain gives the gather back within $10^{-5}$
  of its peak: the transforms and the product change nothing.
- Under the mask of the slow side the 800 m/s event is kept, within 10
  percent of its norm, and less than 10 percent of the 3200 m/s event
  is left, both on the traces 16 from each end, since the transform
  along the traces wraps the ends of the line onto each other.

The boundary may be any function of frequency that `math` can write
in `x1` (frequency) and `x2` (wavenumber), so a dispersion curve
fitted as a polynomial in $f$ serves as $v_b(f)$ for separating the
fundamental mode of surface waves from the faster higher modes.
