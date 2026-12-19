---
template: home.html
title: Home
hide:
  - navigation
  - toc
---

[Install](install.md) ·
[Getting started](getting-started.md) ·
[Coming from Madagascar](migrating/from-madagascar.md) ·
[Tutorials](tutorials/README.md) ·
[Tools](tools/index.md) ·
[Examples](../examples/README.md) ·
[Help](help.md)

## What it is

A framework for processing large multidimensional arrays, seismic
data first. Small command-line tools read and write RSF files and
chain in shell pipes; a Python flow engine runs the same tools as a
graph, on a laptop or a SLURM cluster, rebuilds only what changed,
and records how every output was made.

## Principles

gabbro is built to five rules; when two pull apart, the earlier one
wins.

1. **Reproducible.** The same inputs give the same bytes, and every
   output records how it was made.
2. **Correct, then fast.** The tools are checked against reference
   answers, in closed form where one exists. The work is vectorised
   and runs in parallel where that pays, never at the price of a
   wrong number.
3. **Interoperable.** gabbro reads the formats seismic data arrive in
   and writes the ones other tools read: SEG-Y, SU, RSF and Zarr both
   ways, SAC through Python, and miniSEED in. In Python its data are
   plain numpy arrays, and its files name their axes and units.
4. **Few dependencies.** The core needs a C99 compiler and make, and
   the Python package needs numpy. Anything more is optional.
5. **Documented for a smart reader.** Each page states its rule once,
   plainly, with the reason and a command that shows it.

## Show me code

A pipeline, checkable by hand:

```sh
gbspike n1=1000 n2=100 k1=500 mag=2 | gbwindow f1=300 n1=400 j2=2 | \
    gbsmooth rect1=3 | gbattr
```

The same pipeline as a flow, in a `flow.py`:

```python
def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[('spike',  dict(n1=1000, n2=100, k1=500, mag=2)),
                           ('window', dict(f1=300, n1=400, j2=2))])
    f.run('sm.rsf', inputs=[wind], pipeline=[('smooth', dict(rect1=3))])
```

```sh
gb plan --tree     # what would run, and why
gb run             # bring every output up to date
gb why sm.rsf      # the causal chain when something rebuilds
```

## Install

From the source, with a C99 compiler and make:

```sh
git clone --branch v0.1.0 https://github.com/gabbro-ca/gabbro.git
cd gabbro
make
export PATH="$PWD/build-make:$PATH"
```

That is the latest release. [Install](install.md) has the details and
the newest changes, and
[Getting started](getting-started.md) takes it from there.
