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

## Why it is not Madagascar

It reads and writes the same RSF files, so existing data carry over,
but it shares no code with Madagascar. It is an independent
implementation, written from published papers and from the file
format as observed on real files, under the Apache 2.0 licence and
with no dependency that would put it under a copyleft one. Flows are
plain Python rather than SCons, and whether an output is rebuilt is
decided by the content of everything it was made from, not by file
times.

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
git clone https://github.com/gabbro-ca/gabbro.git
cd gabbro
make
export PATH="$PWD/build-make:$PATH"
```

[Install](install.md) has the details, and
[Getting started](getting-started.md) takes it from there.
