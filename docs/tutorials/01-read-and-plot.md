# Tutorial 1: read an RSF file in python and plot it

Updated 2026-12-03 19:31 MST

In this tutorial we make a small shot gather with the command-line
tools, read it into python with `gabbro.io.rsf`, find our way around
its axes, and draw it with `gabbro.plot` into a PNG file. It takes
about fifteen minutes. The one idea to take away is the axis order: the
header counts axes from the fastest-varying one, numpy counts them
from the slowest, and every index we write in python follows from
that.

Every block below marked as run is executed in ci by
`tests/docs/run_tutorials.py`, and every output shown is pasted from
a real run.

## Before we start

We need a built checkout (`docs/getting-started.md`, Build) and a
python 3 with numpy and matplotlib. From the root of the checkout, we
put the tools on `PATH`, make the python package importable without
installing it, and move to a directory of our own:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-tutorials/01 && cd ~/gb-tutorials/01
```

Installing the package does the same job as `PYTHONPATH` for every
shell at once; the install block, with the `plot` extra that this
tutorial's figure needs, is in `docs/getting-started.md` (Build).

## Make a gather

We need a file to read, so we compute one. A reflection from a flat
layer at two-way time $t_0 = 0.4$ s under a medium of velocity
$v = 2$ km/s arrives at offset $x$ at

$$t(x) = \sqrt{t_0^2 + (x/v)^2},$$

and we put a 20 Hz Ricker wavelet on that curve,
$(1 - 2a)\thinspace e^{-a}$ with $a = \left(\pi f (t - t(x))\right)^2$ and
$f = 20$ Hz. `gbmath` evaluates an expression over the coordinates
`x1` (time) and `x2` (offset); we ask for 500 samples at 4 ms and 48
traces at 25 m:

<!-- run -->
```sh
tx='sqrt(0.16+(x2/2)^2)'                # [s] traveltime at offset x2
arg="(pi*20*(x1-$tx))^2"                # ricker argument at 20 Hz
gbmath n1=500 d1=0.004 n2=48 d2=0.025 label2=Offset unit2=km \
       result="(1-2*$arg)*exp(-$arg)" pack=y > gather.rsf
gbin gather.rsf
```

<!-- expect -->
```text
gather.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=500         d1=0.004       o1=0          label1="Time" unit1="s"
    n2=48          d2=0.025       o2=0          label2="Offset" unit2="km"
	24000 elements 96000 bytes
```

`gbin` describes the header. Axis 1 is time, 500 samples at 0.004 s;
axis 2 is offset, 48 traces at 0.025 km. `pack=y` put the samples
inside the same file, after the header (`in="stdin"`), so the gather
is one self-contained file and needs no `GB_DATAPATH`;
`docs/guide/data-model.md` explains the other layout.

`gbattr` gives one fact we will check from python in a moment, the
position of the largest value:

<!-- run -->
```sh
gbattr want=max gather.rsf
gbattr gather.rsf | grep max
```

<!-- expect -->
```text
1
      max = 1 at 101 1
```

The tools count positions from 1 and list them in axis order, so the
peak is sample 101 of axis 1 (time $0.4$ s) on trace 1 of axis 2
(zero offset), which is where we put it.

## Read it

We read the file with `gabbro.io.rsf`. Opening it reads the header
now and maps the samples only when we ask for them:

<!-- run -->
```python
from gabbro.io import rsf

f = rsf.open('gather.rsf')
print(f)
print('rsf_shape', f.rsf_shape)         # the header's order, axis 1 first
print('shape    ', f.shape)             # numpy's order, slowest axis first
for a in f.axes:                        # axis 1 first, as the header has it
    print(a)
```

<!-- expect -->
```text
<RsfFile gather.rsf shape=(48, 500) native_float>
rsf_shape (500, 48)
shape     (48, 500)
Axis(n=500, d=0.004, o=0.0, label='Time', unit='s')
Axis(n=48, d=0.025, o=0.0, label='Offset', unit='km')
```

The same two numbers appear in two orders. `rsf_shape` and `axes`
follow the header, axis 1 first; `shape` follows numpy, and is
reversed.

## Axis ordering: n1 is the fastest axis

This section is the reason the tutorial exists, so we state the
convention once and then use it. **Axis 1 varies fastest.** On disk,
the 500 samples of the first trace come first, then the 500 of the
second, and so on: stepping one element through the file steps once
along axis 1, and stepping 500 elements steps once along axis 2.

Numpy's default layout varies its *last* index fastest. So the reader
reverses the axes rather than moving any bytes: the file's
`(n1, n2) = (500, 48)` is numpy's `(48, 500)`, and `f.array` is a
memory map of the file itself, no copy made. The consequence for
every index we write:

- `data[i2, i1]`: the first index is the trace, the last is the time
  sample.
- `data[0]` is the whole first trace, all 500 samples.
- `data[:, 100]` is one time sample, the 101st, across all 48 traces.
- `f.axes[0]` describes axis 1, which is numpy's axis `-1`.

We check that against the peak `gbattr` found:

<!-- run -->
```python
import numpy as np
from gabbro.io import rsf

f      = rsf.open('gather.rsf')
data   = f.array                        # a read-only map of the file
t, x   = f.axes                         # axis 1 is time, axis 2 is offset

trace  = data[0]                        # the first trace, every sample
tslice = data[:, 100]                   # sample 101 of every trace
i2, i1 = np.unravel_index(np.argmax(data), data.shape)

print(type(data).__name__, data.shape, data.flags['C_CONTIGUOUS'])
print('trace', trace.shape, 'time slice', tslice.shape)
print('peak at index', (int(i2), int(i1)))
print('offset', x.o + i2 * x.d, 'km, time', t.o + i1 * t.d, 's')
```

<!-- expect -->
```text
memmap (48, 500) True
trace (500,) time slice (48,)
peak at index (0, 100)
offset 0.0 km, time 0.4 s
```

The tool said sample 101 of axis 1 on trace 1 of axis 2; python says
index `(0, 100)`, trace first and counted from zero. Both name the
same sample. The common mistakes (`data[:, 0]` read as a trace, a
transpose "to fix" the order, a loop in C in the wrong nesting) are
collected in `docs/guide/axis-ordering.md`.

## Plot it

`gabbro.plot` draws a 2-D cube onto a matplotlib `Axes` and returns
it; composing figures and saving them is matplotlib's own. We pass the
open file rather than the bare array, so the axis labels and units
come from the header:

<!-- run -->
```python
import matplotlib.pyplot as plt
import gabbro.plot as gp
from gabbro.io import rsf

f = rsf.open('gather.rsf')
fig, (left, right) = plt.subplots(1, 2, figsize=(10, 5))
gp.grey(f, ax=left, title='grey')
gp.wiggle(f, ax=right, skip=2, title='wiggle, every second trace')
fig.savefig('gather.png', dpi=100)
print('wrote gather.png')
```

<!-- expect -->
```text
wrote gather.png
```

<!-- figure: gather.png -->

`gather.png` shows time running down and offset across, in both
panels: the event starts at 0.4 s on the zero-offset trace and bends
down to about 0.71 s at the far trace, 1.175 km out, as
$t(1.175) = \sqrt{0.16 + 0.345} \approx 0.711$ s says it should. The
plots put axis 1 down the page for the same reason the index put it
last: it is the fast axis, the one along a trace.

The same drawing is a tool as well, for a picture without writing any
python:

<!-- run -->
```sh
gbgrey gather.rsf gather-tool.png title=gather
ls gather-tool.png
```

<!-- expect -->
```text
gather-tool.png
```

<!-- figure: gather-tool.png -->

## Where next

- `docs/tutorials/02-first-flow.md` makes the same gather, filters
  it, and draws it as a flow that rebuilds only what changed.
- `docs/guide/looking-at-data.md` has the rest of the pictures:
  wiggles, curves and spectra from the shell, panels and overlays, a
  colour bar, and frames of a cube on one scale.
- `docs/guide/python-cookbook.md` has recipes for the python
  package: writing a file with its axes, a python function as a task
  of a flow, a C tool on an array in memory, a notebook.
- `docs/guide/formats.md` brings in data of our own: SEG-Y with its
  trace headers, SAC, and a reader of our own for the rest.
- `docs/guide/axis-ordering.md` has the convention from all three
  sides (the header, C, python) and the bugs it causes.
- `docs/guide/data-model.md` explains the header, the two layouts,
  and the history lines a header carries.
