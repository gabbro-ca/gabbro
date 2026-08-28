# Getting started

How to build the tools, run a pipeline, look inside a file, and
reach the same machinery from python. Ten minutes end to end.
Coming from Madagascar, also read `m8r-differences.md`.

## Build

A C99 compiler and make are the only requirements:

```sh
make                            # everything lands in build-make/
make test WERROR=1              # the suite that needs nothing else
export PATH="$PWD/build-make:$PATH"
```

There is one binary, `gb`; `gbwindow`, `gbspike`, and the rest are
links to it, so `gb window` and `gbwindow` are the same thing.
(CMake works too, `cmake -B build && cmake --build build`, and ci
builds both ways; make is the shorter path.)

## The file format in two paragraphs

An `.rsf` file is a small text header describing a hypercube: axis
lengths `n1= n2= ...` (axis 1 varies fastest), sampling `d#=`,
origins `o#=`, labels, and a `data_format`. The samples themselves
live wherever the header's `in=` points: a sidecar file next to the
header, or inline after the header when a tool writes to a pipe.

Set `DATAPATH=/some/scratch/` to steer sidecar payloads to fast or
big storage; unset, the payload sits beside its header. Every tool
reads stdin and writes stdout by default, which is what makes the
pipelines below work.

## A first pipeline

```sh
gbspike n1=1000 n2=100 k1=500 mag=2 > spikes.rsf
gbin spikes.rsf                 # describe: shape, sampling, size
gbwindow f1=300 n1=400 j2=2 < spikes.rsf | gbsmooth rect1=3 > smooth.rsf
gbattr smooth.rsf               # statistics over the values
gbdisfil count=10 smooth.rsf    # the first ten values, as text
```

Every value that pipeline reports has a closed form; the derivation
is in `tests/tools/test_reference.py` under `test_pipeline`.

## The grammar

Both of these say the same thing:

```sh
gbwindow n1=400 j1=2 < in.rsf > out.rsf         # m8r-style
gbwindow --n1 400 --j1 2 -i in.rsf -o out.rsf   # posix-style
```

Positionals are input then output (`gbwindow n1=400 in.rsf
out.rsf`), and a `-` in either slot means the standard stream, which
is how a tool sits mid-pipe when it also needs a named file:
`gbcat axis=2 - other.rsf`. Tools that take several inputs (`cat`,
`add`, `interleave`, `math`'s bound files) read stdin only where a
`-` names it.

Unknown parameters are refused at parse time, not bound and
misread. One exception by design: `put` and `math` accept keys they
do not declare, because setting header keys and binding file
variables is their business.

## Finding things

```sh
gb list                         # every tool and its summary
gb doc window                   # the full parameter reference
gb find triangle                # search names, summaries, parameters
gbwindow --help                 # usage, examples, then the reference
gbwindow --describe             # the same reference as json
source completions/gb.bash      # tab completion (zsh: bashcompinit)
```

The same references live in `docs/tools/` as markdown. All of it is
generated from each tool's `tool.toml`, so none of it can drift from
what the tool actually accepts.

## From python

The python package needs no build; point at `python/` (or
`pip install -e .`):

```python
import sys
sys.path.insert(0, 'python')

from gabbro.io import rsf
f = rsf.RsfFile('smooth.rsf')
print(f.shape)                  # numpy order: slowest axis first
data = f.array                  # a numpy view of the payload

from gabbro import tools
tools.window(n1=400, j1=2)      # ('window', {'n1': 400, 'j1': 2})
```

`gabbro.io.rsf` reads and writes the format directly (`rsf.create`
to write). `gabbro.tools` holds one typed wrapper per tool, checked
against the same `tool.toml`; a typo is a `TypeError`. The wrappers
feed the flow engine (`gabbro.flow`), which plans and runs tool
graphs with content-addressed caching; `tests/flow/README.md` is its
tour, and its command-line face arrives with phase 3.

## When something refuses

The tools fail loudly and early on purpose: a truncated payload, a
window outside the input, a shape mismatch between inputs, or a
reshape that changes the element count is an error before any
output exists, not a corrupt file after. If a tool says "run dd
first", it wants float data: `gbdd type=float < in.rsf | ...`.
