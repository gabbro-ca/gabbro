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

## The file format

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
tour.

## A first flow

A flow is a python file, `flow.py` by default, defining `build(f)`
(ADR 0010); no magic globals, just a module you can import and
test. A `pipeline` is a list of tool stages that runs as one shell
pipe and one DAG node: the intermediates never touch disk
(PLAN sect. 6.3):

```python
from gabbro import tools as T

def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[T.spike(n1=1000, n2=100),
                           T.window(n1=400, j1=2)])
    f.run('smooth.rsf', inputs=[wind],
          pipeline=[T.smooth(rect1=5)])
```

Tool names resolve to the binaries beside `gb` on their own; the
`gabbro.tools` wrappers typo-check keywords as you write them, and
bare `('window', {'n1': 400})` tuples work too, checked against the
tool's declared interface at plan time: `j1x=2` dies with *"window
has no parameter 'j1x'; did you mean 'j1'"* before anything runs,
not at hour six. Where a pipeline is the wrong granularity (an
intermediate worth caching or inspecting), give it its own `f.run`,
as `wind.rsf` above; the python-action form
(`f.add(Task(..., action=fn))` with `f.tool(describe(path))`)
remains for tasks no tool covers.

The verbs live on `gb` and need only a stock `python3`:

```sh
gb plan            # what would run, and why
gb plan --tree     # the same, drawn as an ascii DAG (also --boxy, --dot)
gb run             # bring every target up to date
gb run --jobs 4    # the same, up to 4 ready tasks at once
gb why wind.rsf    # the causal chain for one target
gb clean           # remove outputs and their sidecars
gb clean --orphans # remove gabbro-made files no current task claims
```

A gabbro-made file is one with a `.prov.json` sidecar; renaming a
target mid-project leaves the old output behind, `gb clean` names
such orphans, and `--orphans` removes them. A file without a
sidecar is somebody else's and is never touched.

On a SLURM cluster the same flow file runs unchanged; declare what
tasks need with `Resources` (per task, or `f.resources` for the
flow) and pick an executor:

```sh
gb run --executor slurm           # submit and exit: f.map groups as sbatch
                                  # arrays, afterok between submissions
gb run --executor srun --jobs 8   # inside salloc: one srun step per task,
                                  # the driver stays and records
gb status                         # per task: the cache, the queue, sacct;
                                  # scrapes peak rss into the sidecars
gb cancel --targets stack.rsf     # scancel a task and its dependents
gb resources suggest              # sbatch mem and time from the peaks
```

Under sbatch the driver may die at any point; the jobs drop
records the next `gb plan` or `gb run` absorbs, so resuming
submits only what is missing. `f.fetch('raw/s*.rsf')` brings raw
inputs in as trusted (hashed once, never rehashed) and `f.map`
fans one pipeline over them, one task per element, which the
array executor submits as one `sbatch --array` per thousand.

`--tree` carries the rebuild cause on every line, and `--dot` emits
a graphviz digraph on stdout (`gb plan --dot | dot -Tsvg`).
`--boxy` is a layered box rendering, one row of boxes per DAG
depth, that draws the edges when there is room: a stub under each
parent, a horizontal bus into each multi-parent child (crossings
marked `+`), and an edge that skips layers riding a lane down the
right margin into its child's bus. A layer wider than the terminal
wraps instead of overflowing and keeps a plain arrow; widen the
terminal and the full art comes back, and `--tree` is always the
exact wiring. All three only print; `gb plan` never writes a file.

A second `gb run` runs nothing; change `j1` and `gb why smooth.rsf`
answers `upstream wind will rebuild ... stage 2 (window): param j1
changed (2 -> 4)`. Running that edit is refused, correctly:
decimating 1000 samples by `j1=4` leaves 250, fewer than the
`n1=400` the stage asks to keep, and the error names the stage. The
refusal is the contract: a mistake costs a clear error, never a
stale or corrupt output.
Every output gets an `out.rsf.prov.json` sidecar (schema
`gabbro.prov/1`, see `docs/specs/gabbro-prov-1.md`) recording the
tool (per stage, for a pipeline), its parameters, input digests,
and timings. The header itself
carries a `# tool version params < inputs` history line per tool
(see `docs/specs/rsf-v1.md`), deterministic and clock-free, so a
bare `.rsf` that loses its sidecar still says how it was made. The cache lives in
`.gabbro/` beside the flow file; `--verify hash` rehashes everything
instead of trusting stat fingerprints.

## When something refuses

The tools fail loudly and early on purpose: a truncated payload, a
window outside the input, a shape mismatch between inputs, or a
reshape that changes the element count is an error before any
output exists, not a corrupt file after. If a tool says "run dd
first", it wants float data: `gbdd type=float < in.rsf | ...`.
