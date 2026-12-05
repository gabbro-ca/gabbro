# Looking at data

Updated 2026-12-03 18:35 MST

Every picture here is a file. No tool opens a window, and there is no
plot format of our own to convert afterwards: `gbgrey`, `gbwiggle` and
`gbgraph` each write one picture, as a png, pdf or svg, and
`gabbro.plot` draws the same three onto matplotlib axes when we want
several panels, one thing over another, or a colour bar. This page
goes through both, from the first picture in the shell to a figure
with a scale we chose. It needs a `python3` with numpy and matplotlib
on `PATH`, which the install block of `docs/getting-started.md`
(Build) gives with its `plot` extra.

To follow along, from the root of a built checkout:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/looking-at-data && cd ~/gb-guide/looking-at-data
```

## A picture from the shell

We need something to look at, so we make the gather of tutorial 1: a
reflection from a flat layer at 0.4 s under 2 km/s, a 20 Hz Ricker
wavelet on its hyperbola, 48 traces 25 m apart.

<!-- run -->
```sh
tx='sqrt(0.16+(x2/2)^2)'                # [s] traveltime at offset x2
arg="(pi*20*(x1-$tx))^2"                # ricker argument at 20 Hz
gbmath n1=500 d1=0.004 n2=48 d2=0.025 label2=Offset unit2=km \
       result="(1-2*$arg)*exp(-$arg)" pack=y > gather.rsf
gbgrey out=gather.png < gather.rsf
ls gather.png
```

<!-- expect -->
```text
gather.png
```

<!-- figure: gather.png -->

One line, after the data: `gbgrey` reads the cube and writes the
picture named by `out=`. Axis 1 runs down and axis 2 across, the
labels and units are the header's, and positive values are dark.

To see it, we open the file with whatever shows a png: `open
gather.png` on a Mac, `xdg-open gather.png` on Linux. On a cluster
with no display we copy the file to the laptop with `scp`, or look at
it in an editor that shows images over the connection.

The picture is the product, so it must be named. A pipe that ends in
`gbgrey` with nothing after it is refused:

<!-- run: refuses -->
```sh
gbgrey < gather.rsf
```

<!-- expect -->
```text
grey: a picture file is the product: name it with out=fig.png (.png, .pdf, or .svg)
```

## Wiggles, a curve, a spectrum

`gbwiggle` draws the same cube as traces, and `gbgraph` draws values
against the axis-1 coordinate, one curve per trace. A spectrum is a
curve like any other: `gbpsd` computes the power spectrum of each
trace, and we window it to the band we care about before drawing it.

<!-- run -->
```sh
gbwiggle skip=2 xcur=2 out=wiggle.png < gather.rsf
gbwindow n2=1 f2=20 < gather.rsf | gbgraph title="trace 21" out=trace.png
gbwindow n2=1 f2=20 < gather.rsf | gbpsd | gbwindow max1=80 | \
    gbgraph title="power spectrum of trace 21" out=spectrum.png
ls wiggle.png trace.png spectrum.png
```

<!-- expect -->
```text
spectrum.png
trace.png
wiggle.png
```

<!-- figure: wiggle.png -->

<!-- figure: spectrum.png -->

`skip=2` draws every second trace and `xcur=2` lets a clipped
amplitude swing two trace spacings. The spectrum peaks near 20 Hz, as
a 20 Hz Ricker wavelet should.

## What the tools take

The three tools take few parameters on purpose (`gb doc grey`, `gb
doc wiggle` and `gb doc graph` list them all). What we usually want
of a display, and how we say it here:

| we want | we type |
|---|---|
| the scale to saturate at a share of the amplitudes | `clip=0.98`: a quantile, above 0 and at most 1, not a percentage; the default is 0.99 |
| another colour map | `cmap=seismic`, or any other matplotlib name; the default, `gray_r`, draws positive values dark |
| a title | `title="..."` |
| a larger or a sharper picture | `width=` and `height=` in inches, `dpi=` for a png |
| a pdf or an svg | the extension of `out=` chooses: `out=fig.pdf` |
| fewer or wider wiggles | `skip=`, `xcur=`, and `fill=n` for no filled lobes |
| part of the data | window it first: `gbwindow min1=0.3 max1=0.9 < in.rsf \| gbgrey out=...` |
| other labels or units | they are the header's, so change the header first: `gbput label2=... unit2=...` |

<!-- run -->
```sh
gbgrey clip=0.9 cmap=seismic title="clip=0.9, cmap=seismic" \
       out=clip.png < gather.rsf
gbwindow min1=0.3 max1=0.9 max2=0.6 < gather.rsf | gbgrey out=zoom.png
gbput label2="Source to receiver" < gather.rsf | gbgrey out=label.png
ls clip.png zoom.png label.png
```

<!-- expect -->
```text
clip.png
label.png
zoom.png
```

A `clip=` given as a percentage is refused, with the reason:

<!-- run: refuses -->
```sh
gbgrey clip=95 out=clip95.png < gather.rsf
```

<!-- expect -->
```text
grey: clip= is a fraction of the amplitude distribution, above 0 and at most 1, not 95.0
```

What the tools do not do: a colour bar, limits of the colour scale in
the data's own units, several panels in one picture, one thing drawn
over another, and a cube with more than two axes. Each of those is a
few lines of python, below.

## Panels and overlays

`gabbro.plot` has the same three drawings as functions, `grey`,
`wiggle` and `graph`. Each takes an open file and a matplotlib `Axes`
to draw on, and returns that `Axes`; laying out the figure and saving
it are matplotlib's own. Two panels are two `Axes`, and an overlay is
anything else drawn on the same one. Here the right panel carries the
traveltime curve the gather was made from:

<!-- run -->
```python
import matplotlib.pyplot as plt
import numpy as np
import gabbro.plot as gp
from gabbro.io import rsf

f = rsf.open('gather.rsf')
fig, (left, right) = plt.subplots(1, 2, figsize=(10, 5), sharey=True)
gp.grey(f, ax=left, title='image')
gp.wiggle(f, ax=right, skip=2, title='wiggles, and the traveltime')
x = np.linspace(0, 1.175, 100)                  # [km] offset
right.plot(x, np.sqrt(0.16 + (x / 2) ** 2), color='red', linewidth=1)
right.set_ylabel('')
fig.savefig('panels.png', dpi=100)
print('wrote panels.png')
```

<!-- expect -->
```text
wrote panels.png
```

<!-- figure: panels.png -->

We pass the open file, not its bare array, so the axes are in seconds
and kilometres and carry the header's labels. A bare numpy array works
too, and is drawn against sample numbers.

## A colour bar, and limits we choose

`gbgrey` clips at a quantile and draws no colour bar, which suits a
seismic section and does not suit a model, where we want to read a
value off the picture. The function returns the `Axes`, the image is
its first image, and from there the limits and the bar are
matplotlib's. We make a velocity that grows with depth and wobbles
sideways, and draw it from 1.5 to 3 km/s:

<!-- run -->
```sh
gbmath n1=200 d1=0.01 n2=150 d2=0.02 label1=Depth unit1=km \
       label2=Distance unit2=km \
       result="1.5+0.6*x1+0.2*sin(2*x2)" pack=y > model.rsf
gbattr want=min < model.rsf
gbattr want=max < model.rsf
```

<!-- expect -->
```text
1.3000058
2.8939884
```

<!-- run -->
```python
import gabbro.plot as gp
from gabbro.io import rsf

f  = rsf.open('model.rsf')
ax = gp.grey(f, cmap='viridis', title='velocity model')
im = ax.images[0]
im.set_clim(1.5, 3.0)                           # [km/s] the limits of the scale
ax.figure.colorbar(im, ax=ax, label='Velocity (km/s)')
ax.figure.savefig('model.png', dpi=100)
print('scale', im.get_clim())
```

<!-- expect -->
```text
scale (1.5, 3.0)
```

<!-- figure: model.png -->

## More than two axes

The tools draw two axes. A cube with three is refused, and the
message says what to do:

<!-- run -->
```sh
gbmath n1=100 d1=0.004 n2=40 d2=0.025 n3=4 d3=1 label2=Offset unit2=km \
       label3=Shot unit3="" \
       result="(1+x3)*exp(-((x1-0.1-0.2*x2)*60)^2)" pack=y > cube.rsf
```

<!-- run: refuses -->
```sh
gbgrey out=cube.png < cube.rsf
```

<!-- expect -->
```text
grey: grey draws a 2-axis cube and this one has 3 live axes; window it down first
```

So we window one frame out at a time. Each picture a tool draws is
clipped at its own quantile, so amplitudes cannot be compared from one
picture to the next: in this cube shot 3 is four times as strong as
shot 0, and four pictures from `gbgrey` would look alike. For frames
on one scale we set the same limits on each from python:

<!-- run -->
```sh
for i in 0 1 2 3; do
    gbwindow n3=1 f3=$i pack=y < cube.rsf > shot$i.rsf
done
gbgrey title="shot 3" out=shot3.png < shot3.rsf
ls shot3.png
```

<!-- expect -->
```text
shot3.png
```

<!-- run -->
```python
import matplotlib.pyplot as plt
import numpy as np
import gabbro.plot as gp
from gabbro.io import rsf

shots = [rsf.open(f'shot{i}.rsf') for i in range(4)]
top   = max(float(np.abs(s.array).max()) for s in shots)
fig, axs = plt.subplots(1, 4, figsize=(12, 4), sharey=True)
for i, (s, ax) in enumerate(zip(shots, axs)):
    gp.grey(s, ax=ax, title=f'shot {i}')
    ax.images[0].set_clim(-top, top)            # one scale for every frame
    if i:
        ax.set_ylabel('')
fig.savefig('frames.png', dpi=100)
print('four frames on one scale of', round(top, 3))
```

<!-- expect -->
```text
four frames on one scale of 4.0
```

<!-- figure: frames.png -->

There is no viewer that pages through a cube and no animation: a set
of frames is a set of files, or one figure as above.

## In a flow

In a flow a picture is a target like any other. A picture tool is the
last stage of a pipeline and names the target itself with `out=`, as
tutorial 2 does (`docs/tutorials/02-first-flow.md`); a figure with
panels is a python function run as a task, and the examples are the
models to copy: `examples/velocity_analysis` draws a gather, its
semblance with curves over it, and the flattened gather, and
`examples/dip_smoothing` draws four panels with a colour bar.

One caution for a figure that `gb repro` must reproduce
(`docs/tutorials/05-reproducible-result.md`): write a png. A pdf or
an svg holds the time it was written, so two runs of the same task
differ in their bytes and `gb repro` reports the figure as differing.

## Where next

- `docs/tutorials/01-read-and-plot.md` reads a file into python and
  indexes it, which is where the axis order matters.
- `docs/guide/axis-ordering.md` has that convention from every side.
- `docs/api/python.md` lists `gabbro.plot` and `gabbro.io.rsf`.
