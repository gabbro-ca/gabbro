# Getting started

Updated 2026-12-13 21:38 MST

A quick start: we build the tools, run a pipeline and draw it, learn
the grammar and how to find a tool, and run a first flow. It needs a
C99 compiler and make, and for the pictures a python 3.11 or newer.
Coming from Madagascar, the
[migration guide](migrating/from-madagascar.md) maps the tool names
and walks one of our flows, and
[where the tools differ](m8r-differences.md) lists the parameters and
defaults that changed. [Where next](#where-next), at the end, says
where to go after this page.

## Build

From the root of a clone ([Install](install.md) has the `git clone`
line):

```sh
make                            # everything is built in build-make/
make test                       # optional: the suite that needs nothing else
export PATH="$PWD/build-make:$PATH"
```

That is the build: `gb list` now names every tool. The pictures and
`import gabbro` in a script of our own need the python package, with
python 3.11 or newer, in a venv; the flow verbs need only a stock
`python3`. This is the one install block; the examples page and the
tutorials point here:

```sh
python3 -m venv .venv                   # a python of its own (3.11 or newer),
. .venv/bin/activate                    # used from here on
python3 -m pip install --upgrade pip    # an old pip fails the editable install
python3 -m pip install -e ".[plot]"     # the package, numpy and matplotlib
```

Where the system's `python3` is older than 3.11, as it is on Rocky 9
(3.9), the last line fails; make the venv with a newer one by name,
`python3.11 -m venv .venv`, or after loading the site's python
module.

To use the tools from any shell, `make install PREFIX=$HOME/.local`
puts `gb` and its links in `$HOME/.local/bin`;
[the setup in detail](guide/setup-details.md#installing-for-every-shell)
says what else it places.

One setting completes the setup: where binaries go.

```sh
export GB_DATAPATH=/scratch/$USER/gabbro    # a directory of our own,
                                            # gabbro's alone
# a laptop has no /scratch: export GB_DATAPATH=$HOME/gabbro-data instead
```

We set it once, in the shell's startup file. A pipe, and a file
written with `pack=y`, is one self-contained file; a named output or
a redirect puts its header where we name it and its binary under
`GB_DATAPATH`, which the tools create the first time they write.
Madagascar's `DATAPATH` is not read.
[Where binaries go](guide/setup-details.md#where-binaries-go) has the
rules, and what to do when a binary goes missing.

## A first pipeline

We work in a directory of our own, not in the checkout:

```sh
mkdir -p ~/gb-first && cd ~/gb-first
gbspike n1=1000 n2=100 k1=500 mag=2 > spikes.rsf
gbin spikes.rsf                 # describe: shape, sampling, size
gbwindow f1=300 n1=400 j2=2 < spikes.rsf | gbsmooth rect1=3 > smooth.rsf
gbattr smooth.rsf               # statistics over the values
gbwindow n2=1 f1=196 n1=8 < smooth.rsf | gbdisfil   # eight values around
                                                    # the event, as text
```

The last two print:

```text
      rms = 0.048432212
     mean = 0.005
   2-norm = 6.849349
 variance = 0.002320795
  std dev = 0.04817463
      max = 0.6666667 at 200 1
      min = 0 at 1 1
  nonzero = 250
    total = 20000
   0:             0   0.22222222   0.44444445    0.6666667   0.44444445
   5:    0.22222222            0            0
```

The spike of 2 at sample 500, smoothed over three samples, is at
sample 200 of the window, which starts at sample 300, and the eight
values around it are 0, 2/9, 4/9, 6/9, 4/9, 2/9, 0, 0.

The files are RSF, which Madagascar reads too; data of our own in
another format (SEG-Y, SU, SAC) comes in by the routes of
[formats](guide/formats.md). After a redirect, we trust the exit
status rather than the file: the shell creates the file before the
tool starts, so a refused command leaves it empty
([when a tool refuses](guide/setup-details.md#when-a-tool-refuses)).

A picture is one more line:

```sh
gbgrey out=smooth.png < smooth.rsf    # a picture of it
```

It is a flat event at 2.0 s across the 50 traces. Every picture is a
file, written as a png, pdf or svg by `gbgrey`, `gbwiggle` or
`gbgraph`, and no tool opens a window: we look at it with
`open smooth.png` on a Mac or `xdg-open smooth.png` on Linux. The
three tools need the python of the install block above, for numpy and
matplotlib. [Looking at data](guide/looking-at-data.md) has the rest:
wiggles, curves and spectra, panels, overlays and a colour bar.

## The grammar

Both of these say the same thing:

```sh
gbwindow n1=400 j1=2 < spikes.rsf > out.rsf         # m8r-style
gbwindow --n1 400 --j1 2 -i spikes.rsf -o out.rsf   # posix-style
```

Positionals are input then output (`gbwindow n1=400 spikes.rsf
out.rsf`), and a `-` in either slot means the standard stream, which
is how a tool in the middle of a pipe also takes a named file:
`gbcat axis=2 - other.rsf`. The tools that take several inputs
(`cat`, `add`, `interleave`, and the files `math` binds) read the
standard input only where a `-` names it, and every positional of
theirs is an input. A parameter the tool does not have, a parameter
given twice, and an integer written as `1e2` are refused before
anything is written.
[The command line in full](guide/setup-details.md#the-command-line-in-full)
has the fine points.

### One binary, two kinds of name

A tool answers to two spellings: `gb window n1=400` and
`gbwindow n1=400` are the same program, and most tool names port
from Madagascar by one letter (`sfwindow` becomes `gbwindow`);
[where the tools differ](m8r-differences.md) lists the parameters and
defaults that changed. The verbs (`list`, `doc`, `find`, and the flow
engine's `plan`, `why`, `run`, `clean`, `status`, `cancel`,
`resources`, `lineage`, `orphans`, `repro`) belong to `gb` alone:
`gb list` works, and `gblist` does not exist. If it takes an `.rsf`
in or out, both spellings work; if it is about the toolbox or a flow,
it is `gb <verb>`.

## Finding things

```sh
gb list                         # every tool and its summary
gb doc window                   # the manual, on stdout: usage, inputs,
                                # parameters, examples
gb find triangle                # search names, summaries, parameters,
                                # descriptions
gbwindow --help                 # the same manual, from the tool itself:
                                # gbwindow --help | less pages it
gbwindow --describe             # the same reference as json
```

The same manuals are the [tool pages](tools/index.md). Each says what
the tool expects of its inputs, under `inputs:`: how many files, in
what format, and what they must share. Every example in a manual
runs, and prints what the manual says it prints. If a manual does not
answer "what does this tool want from me", that is a bug in the
manual; [help](help.md) says where to report it. Tab completion is in
[the setup in detail](guide/setup-details.md#tab-completion).

## From python

With the venv of [Build](#build) active, the package imports from any
directory. In `~/gb-first`:

```python
from gabbro.io import rsf
f = rsf.open('smooth.rsf')
print(f.shape)                  # (50, 400): numpy order, slowest axis first
data = f.array                  # a numpy view of the binary

from gabbro import tools
tools.window(n1=400, j1=2)      # ('window', {'n1': 400, 'j1': 2})
```

`gabbro.io.rsf` reads and writes the format (`rsf.create` to write).
`gabbro.tools` holds one typed wrapper per tool; a typo is a
`TypeError`, and a tool or a parameter named like a python keyword
takes a trailing underscore (`tools.in_()` for `gbin`,
`tools.convert(from_='segy', to='rsf')`). The wrappers feed the flow
engine, which plans and runs graphs of tools with content-addressed
caching, and which a script of our own can also drive, with no flow
file, tool tasks and python actions alike:

```python
import gabbro.flow
from gabbro import tools
from gabbro.flow import Task
from gabbro.io import rsf


def peak(inputs, output, params):               # a python action
    with open(output, 'w') as fh:
        fh.write(f'{rsf.open(inputs[0]).array.max():.3f}\n')


f = gabbro.flow.Flow(workdir='.gabbro')         # where the cache is kept
f.resolver = gabbro.flow.resolve                # find the tools on PATH
sm = f.run('sm.rsf', pipeline=[tools.spike(n1=1000, n2=100, k1=500, mag=2),
                               tools.smooth(rect1=3)])
f.add(Task(name='peak', tool='py', inputs=[sm], output='peak.txt', action=peak))
done = f.run()                                  # 2 the first time, 0 the second
```

`Flow` needs its `workdir`. `f.run()` with no target brings the flow
up to date, and with no executor named it runs both kinds of task as
`gb run` does, one at a time; `f.run(jobs=4)` gives it a budget of
four cpus. An action needs a source the engine can read: a module, a
script file or a notebook cell, not the plain `python3` prompt.
[The python cookbook](guide/python-cookbook.md) has the recipes:
files, a python function as a task, a tool on an array in memory, a
notebook.

## Six words the engine uses

- **task**: one output and the command that makes it: a tool, a
  pipeline, or a python function.
- **pipeline**: a list of tool stages run as one shell pipe and one
  task; the intermediates never touch disk.
- **DAG**: the graph of tasks, each pointing at the tasks whose
  outputs it reads (directed, acyclic); `gb plan --tree` draws it.
- **content-addressed**: a task's key is a digest of its inputs'
  contents, its parameters, and its tool, so whether it reruns is
  decided by what changed, never by file times.
- **executor**: where tasks run: the local pool, `sbatch` jobs, or
  `srun` steps inside an allocation; the flow file does not change.
- **sidecar**: the `out.rsf.prov.json` beside every output, recording
  how it was made.

## A first flow

A flow is a python file, `flow.py` by default, defining `build(f)`: a
module we can import and test, with no magic globals. We give it a
directory of its own and write the first pipeline as a flow of two
tasks:

```sh
mkdir -p ~/gb-first/flow && cd ~/gb-first/flow
```

```python
from gabbro import tools as T

def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[T.spike(n1=1000, n2=100, k1=500, mag=2),
                           T.window(f1=300, n1=400, j2=2)])
    f.run('sm.rsf', inputs=[wind], pipeline=[T.smooth(rect1=3)])
```

Each `f.run` is one task, and passing `wind` as an input draws the
edge between the two. We plan it, run it, and run it again:

```sh
gb plan --tree     # what would run, and why
gb run             # bring every target up to date
gb run             # again: nothing to do
```

```text
wind    run  this task has not run before
`-- sm  run  upstream wind will rebuild
2 of 2 task(s) would run
local pool: 12 cpus (14 usable here, less 2 for the driver); --jobs N overrides
2 task(s) ran, 0 up to date
local pool: 12 cpus (14 usable here, less 2 for the driver); --jobs N overrides
0 task(s) ran, 2 up to date
```

The pool is the cpus this machine may use less two, which the driver
keeps; ours had 14. On a shared login node we say `gb run --jobs 2`.
Now we change `rect1=3` to `rect1=5` in `flow.py` and ask why
`sm.rsf` would be made again:

```sh
gb why sm.rsf
gb run
```

```text
sm will rebuild because:
  stage 1 (smooth): param rect1 changed (3 -> 5)
local pool: 12 cpus (14 usable here, less 2 for the driver); --jobs N overrides
1 task(s) ran, 1 up to date
```

Only `sm` ran. [The rebuild model](guide/rebuild-model.md) explains
the task key and what `gb why` says for each kind of change.

Four rules to know before writing our own:

- The wrappers check a keyword as we write it, and a bare
  `('window', {'n1': 400})` tuple is checked when the flow is
  planned: a tuple's `j1x=2` stops `gb plan` with *"window has no
  parameter 'j1x'; did you mean 'j1'"* before anything runs.
- `gb run` writes each target over any file of that name, and
  `gb clean` removes it, so a target never takes the name of a file
  we made by hand. A file without a `.prov.json` sidecar is never
  touched by `gb clean`.
- A file goes in `inputs=` only when the first tool of the pipeline
  reads it, or when a parameter names it (`winselect drop=idx.rsf`,
  after the stream it filters), never to order two tasks: an input no
  parameter names is handed to the first tool by position, and a tool
  that reads one input writes its output over a second. A file a
  task writes through a parameter (`winselect keepout=idx.rsf`)
  needs no declaring: a task that lists it in `inputs=` runs after
  the task that writes it. An input that is missing and that no task
  makes stops `gb plan` and `gb run` before anything runs.
- A flow output is packed, one file per target, in the directory `gb`
  runs from, which is where the cache `.gabbro/` is kept too.
  `f.pack = False` in `build(f)`, or `pack=False` on one `f.run`,
  sends the binaries to `GB_DATAPATH` instead.

The verbs, which need only a stock `python3`:

```sh
gb plan            # what would run, and why (--tree, --boxy, --dot draw it)
gb run --jobs 4    # bring it up to date on a budget of 4 cpus
gb run sm.rsf      # sm.rsf and what it is made from, nothing else
gb run --dry-run   # what would run, each with its command
gb why sm.rsf      # the causal chain for one target
gb status          # per task: done, stale, or in the queue
gb clean           # remove outputs and their sidecars
gb clean --orphans # remove gabbro-made files no current task claims
gb lineage sm.rsf  # how a file was made, from its sidecars
```

Coming from a build file, each habit (the dry run, the clean, one
rule per shot, a rule with two targets, forcing a rebuild) is beside
what replaces it in the table of
[where the tools differ](m8r-differences.md), "The flow engine
replaces SConstruct".
A task no tool covers is a python function:
[the python cookbook](guide/python-cookbook.md) says what it
receives, what it must write, and what makes the engine run it again.

On a SLURM cluster the same flow runs unchanged with
`gb run --executor slurm`. Partition and account are facts about the
site, not the flow, so `sbatch` reads them from its own variables,
set once per project shell (a `Resources` value, when set, wins over
them):

```sh
export SBATCH_PARTITION=<partition> SBATCH_ACCOUNT=<account>
```

[Tutorial 3](tutorials/03-same-flow-on-slurm.md) takes a flow through
a real queue, and
[resources and executors](guide/resources-and-executors.md) covers
the rest: the local budget, the run lock, arrays, `srun` steps, and
the reporting verbs.

## Where next

- [The tutorials](tutorials/README.md), five pages followed in order.
- [The examples](../examples/README.md), twelve flows that each check
  their own answer.
- [The guide](guide/README.md), one topic per page, from
  [looking at data](guide/looking-at-data.md) and
  [formats](guide/formats.md) to
  [the python cookbook](guide/python-cookbook.md) and
  [the setup in detail](guide/setup-details.md).
- Coming from Madagascar, [the migration guide](migrating/from-madagascar.md)
  and [where the tools differ](m8r-differences.md).
- [Help](help.md): where to ask and report, how to cite, and the known
  limits.
