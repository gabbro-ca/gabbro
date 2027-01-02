# Reproducible examples

Updated 2026-12-30 01:44 MST

Each directory here is a flow that makes its own small synthetic
data (all but two, `quarry_blast` and `kylylahti_array`, which read
real records kept outside the repository), runs in a few seconds, and
carries a `check.py` that holds its
outputs to a known answer: a recovered velocity, a peak frequency, a
dip, a byte-identical round trip. A gate runs every one of them and
requires each to pass its own check and to reproduce bit for bit
under `gb repro`.

## The examples

| example | what it shows | tools | engine features |
|---|---|---|---|
| [shot_gather](shot_gather/README.md) | a synthetic shot gather, windowed, filtered, and plotted; the filter passes noise as its response predicts and moves no event | spike, inmo, math, add, wavelet, convolve, noise, window, bandpass | pipelines, `f.map`, a python action drawing a png, `f.result` |
| [velocity_analysis](velocity_analysis/README.md) | the rms velocities of three CMP gathers recovered from their semblance scans, and the gathers flattened and stacked with them | math, noise, velan, nmo, stack | `f.map`, python actions (a picker and a figure), a file read through a parameter (`vel=`) |
| [spectra](spectra/README.md) | three tones in white noise: their frequencies, amplitudes, the noise floor, and Parseval, from `fft1` and `psd` | math, noise, fft1, psd | pipelines, a python action drawing a png |
| [slant_stack](slant_stack/README.md) | linear events focused in the tau-p domain, and the dot-product test of the adjoint | math, slant, noise | pipelines, a python action drawing a png |
| [fk_3d](fk_3d/README.md) | a 3-D plane wave on the line `k = -p f` in frequency and two wavenumbers, and back | math, fft1, fft3 | one pipeline of three transforms, intermediates never on disk |
| [fk_filter](fk_filter/README.md) | the slow event of a gather kept and the fast one removed by a mask on the f-k plane, and a mask of ones changing nothing | math, fft1, fft3, dd, add | two inputs to one pipeline (`add mode=mul` of a spectrum and a mask), intermediates never on disk |
| [gain_agc](gain_agc/README.md) | programmed gain undoing a known decay exactly, and agc flattening it without being told | math, gain, agc | pipelines, a python action drawing a png |
| [deconvolution](deconvolution/README.md) | spiking deconvolution giving back the reflectivity under a ringing minimum-phase wavelet | spike, noise, math, convolve, deco | pipelines |
| [smooth_vs_filter](smooth_vs_filter/README.md) | the frequency responses of triangle smoothing, a Butterworth, and a trapezoid, each equal to theory | math, smooth, bandpass, filter | pipelines, a python action drawing a png |
| [dip_smoothing](dip_smoothing/README.md) | the slope of dipping events estimated from noisy data, and smoothing along it against across traces | math, noise, dip, pwsmooth, smooth | `f.map` over tuples of inputs, a python action drawing a png |
| [segy_roundtrip](segy_roundtrip/README.md) | SEG-Y round trips: IEEE exact, IBM within `2^-21`, SEG-Y to RSF to SEG-Y byte for byte | convert | plain tasks with `f.tool`, a python action writing an rsf file |
| [earthquake_location](earthquake_location/README.md) | thirty planted earthquakes under a hill located in a 3D model: absolute locations from several starts, and the double difference sharpening the cluster | math, ttfield, hypoloc, ddreloc | plain tasks naming their fields through parameters, python actions writing rsf files and a png |
| [blast_labels](blast_labels/README.md) | an explosion and a strike-slip under an 80-station array, from a SEG-Y field file to a label for each, a blast or not, by the first motions of its P picks, and a place | convert, put, bandpass, stalta, pickphase, firstmotion, math, ttfield, hypoloc, window, wiggle | side outputs read by later tasks (`trigout=`, `eventsout=`, `polout=`), python actions writing rsf files and drawing pngs |
| [das_node_picks](das_node_picks/README.md) | P and S picks on a fibre down a hole and back up and on 3C nodes, each with the SNR around it and a class (good, nominal, bad) that says how far it can be trusted; detection taking the S for a weak P; the same flow on real records from a directory | bandpass, math, stalta, pickphase | side outputs read by later tasks, python actions writing trigger tables, csv tables and a png, `f.fetch` of real records when an environment variable is set |
| [line_masw](line_masw/README.md) | a synthetic 2D line of shots and nodes from SEG-Y to a Vs section by roll-along MASW, held to the model's phase velocities and its time-averaged Vs, and on to an FWI start model and shots prepared for the misfit | rayleigh, convert, put, window, reverse, dispersion, cat, stack, pickpanel, jointvs, smooth, math, convolve, bandpass, mutter, scale, wavelet, grey, wiggle, graph | pipelines (a spread cut and transformed in one pipe), side outputs read by later tasks (`topout=`, `predout=`), python actions writing rsf files and drawing a png |
| [quarry_blast](quarry_blast/README.md) | a real record: a catalogued quarry blast on 144 nodes, its loud windows, spectra, and first arrival against the catalogue; needs `GB_EXAMPLE_DATA` | taper, bandpass, envelope, segment, transp, winselect, psd, smooth, scale, window | `f.fetch` of a raw input outside the flow, side outputs, python actions drawing pngs |
| [kylylahti_array](kylylahti_array/README.md) | a real array: two minutes of openly licensed ambient noise on 994 stations over a mine, on the map and in frequency, a vehicle followed along a road, the beam of the whole array, and one line correlated with its first station; needs `GB_EXAMPLE_DATA` | stack, segment, transp, psd, bandpass, envelope, smooth, scale, beamsteer, window, spray, correlate | `f.fetch` of a raw input outside the flow and of tables beside it, named results, a second input read through a parameter (`recs=`), python actions writing an rsf file and drawing pngs |

Many of the flows have a python function as a task, the "python
action" of the last column, which draws a figure or picks a curve;
`docs/guide/python-cookbook.md` says how such a task is written and
what makes the engine run it again.

Each example's README states what it shows, the command to run it,
its graph as `gb plan --tree` prints it, what `check.py` asserts and
why that is the right claim, and its figure where it makes one. The
figures are written by the flows and are not kept in the repository:
each page names its figure and says what it shows, and the project
site shows the one drawn from the commit the site was built from.

## Running one

From a source checkout, after `make`:

```sh
python3 -m venv .venv                   # a python of its own (3.11 or newer),
. .venv/bin/activate                    # used from here on
python3 -m pip install --upgrade pip    # an old pip fails the editable install
python3 -m pip install -e ".[plot]"     # the package, numpy and matplotlib
export PATH=$PWD/build-make:$PATH       # gb and the tools
export PYTHONPATH=$PWD/python           # the package, for check.py: replace,
                                        # do not append, any existing PYTHONPATH
cd examples/shot_gather
gb plan --tree                          # what would run, and why
gb run                                  # make every output
python3 check.py                        # hold the outputs to the claim
gb repro                                # rerun apart, compare bit for bit
gb clean --all                          # remove the outputs and the cache
```

The first four lines are the install block of
`docs/getting-started.md` (Build), repeated here so this page can be
followed on its own; that page is where the block is maintained.
`gb` finds the package on its own; `check.py` is plain python, so it
needs the package installed or on `PYTHONPATH`. The `venv` keeps the
install out of the system's python, which some distributions refuse to
change. The flows' python actions and every `check.py` read outputs with
numpy, and seven of the flows draw with matplotlib. Every number an
example depends on lives in the `CFG` dictionary at the top of its
`flow.py`, and its `check.py` reads its known answers from there, so
an example is changed, or reused, in one place.

## The gate

```sh
scripts/test_examples.py --build build-make --flows examples [--only NAME]
```

For each directory here the gate requires `flow.py`, `README.md`,
and `check.py`, copies the directory to a fresh one (less anything a
run in place left behind), puts the built tools first on `PATH`, and
gives the steps a private `GB_DATAPATH` and this tree's `python/` on
`GB_PYTHONPATH` and `PYTHONPATH`. It then runs, in order:

1. `gb plan`
2. `gb run`
3. `python3 check.py`, which must exit 0
4. `gb plan --json --verify hash`, which must show nothing to run,
   every output rehashed
5. `gb repro`, which must exit 0, every target reproduced bit for bit

The first step to fail fails the example, reported with its streams,
and its copy is kept for inspection. `--self-test` proves the gate
can fail: it builds throwaway examples in a temporary directory, one
missing its `check.py`, one whose check fails, one whose run fails,
one whose check edits an output behind an unchanged size, inode and
mtime, and one with a nondeterministic python action, and requires
each to fail at the step that should catch it and a sound one to
pass.

It is wired into `make exampleflows` (part of `make check`, which
needs the python package's `test`, `zarr`, and `plot` extras), the
c-core job of `ci.yml`, which runs on every push, and `nightly.yml`,
which runs it on each toolchain every night. Without numpy or
matplotlib the gate skips out loud; the two workflows pass
`--require-deps`, which makes that a failure, so a runner that lost
its packages cannot pass by skipping. `make exampleflows` on an
Apple-silicon Mac with 14 cores, after `make`, printed:

```
ok: self-test: 6 wrong commands refused, one right one accepted.
ok: flow self-test: 5 broken examples failed at the step that catches each, one sound one passed.
ok: a missing dependency skips the flows out loud, and fails them under --require-deps.
ok: an unset NEEDS_ENV variable skips its example out loud, and fails it under --require-data.
ok   blast_labels           6.1 s  (plan 0.4, run 2.2, check 0.3, idle 0.7, repro 2.5)
ok   deconvolution          0.8 s  (plan 0.2, run 0.2, check 0.1, idle 0.1, repro 0.2)
ok   dip_smoothing          2.8 s  (plan 0.2, run 0.9, check 0.4, idle 0.5, repro 0.9)
ok   earthquake_location    5.0 s  (plan 0.5, run 1.4, check 0.4, idle 0.6, repro 2.1)
ok   fk_3d                  1.4 s  (plan 0.3, run 0.2, check 0.6, idle 0.1, repro 0.2)
ok   gain_agc               2.6 s  (plan 0.1, run 0.8, check 0.4, idle 0.5, repro 0.8)
SKIP quarry_blast         (GB_EXAMPLE_DATA not set; the example reads a record that is not in the repository, see its README)
ok   segy_roundtrip         3.0 s  (plan 0.7, run 0.8, check 0.3, idle 0.4, repro 0.7)
ok   shot_gather            2.8 s  (plan 0.2, run 0.8, check 0.4, idle 0.5, repro 0.9)
ok   slant_stack            3.0 s  (plan 0.2, run 0.8, check 0.4, idle 0.5, repro 1.1)
ok   smooth_vs_filter       2.8 s  (plan 0.2, run 0.7, check 0.7, idle 0.5, repro 0.7)
ok   spectra                2.8 s  (plan 0.1, run 0.9, check 0.4, idle 0.5, repro 0.9)
ok   velocity_analysis      3.3 s  (plan 0.2, run 1.1, check 0.4, idle 0.5, repro 1.1)
flow examples: 12 run, 0 failed, 1 skipped, 36.7 s
```

## Adding an example

A new example is a directory here with three files:

- `flow.py`, whose `build(f)` makes its own small synthetic data
  (`spike`, `math`, `noise`, `wavelet`, or a python action writing an
  rsf file) and keeps every parameter in one dictionary at the top;
- `check.py`, which asserts the example's scientific claim on its
  outputs with explicit numeric tolerances, says why each tolerance
  is what it is, and exits nonzero when a claim fails (a check that
  only tests that files exist does not count);
- `README.md`, in the shape of the others, stating only what was run
  and pasting what it printed.

An example on a real record is the exception: its `flow.py` fetches
the record from a directory an environment variable names, and names
that variable in a module-level `NEEDS_ENV`, so the gate skips it out
loud where the variable is unset (`--require-data` fails it instead).
The record stays out of the repository: until it is published
(`quarry_blast`), or because the published files are large and the
example's page says how to cut it from them (`kylylahti_array`).

Run the gate on it with `--only NAME` before anything else. An
example that needs a cluster, or more than a few seconds, is a case
study and belongs elsewhere.
