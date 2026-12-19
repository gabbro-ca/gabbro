# Python: a cookbook

Updated 2026-12-13 21:34 MST

This page is a set of short recipes for the python package, each a
block that runs and the output it printed: reading and writing RSF
files with `gabbro.io.rsf`, a python function as a task of a flow, a
C tool on an array held in memory, and a flow run from a script or a
notebook. It needs a built checkout and `GB_DATAPATH` set
([getting started](../getting-started.md), Build), and a python 3
with numpy and matplotlib.
[Tutorial 1](../tutorials/01-read-and-plot.md) is the slower
introduction to the first recipe.

To follow along, from the root of the checkout:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/python-cookbook && cd ~/gb-guide/python-cookbook
gbspike n1=100 n2=8 d2=0.05 k1=51 label2=Offset unit2=km |
    gbput shot=7 pack=y > gather.rsf
```

That is the gather the first recipes work on: eight traces of 100
samples at 4 ms, zero but for a flat event at sample 51 (0.2 s), with
one key of our own in the header, `shot=7`.

## Read a file

<!-- run -->
```python
import numpy as np
from gabbro.io import rsf

f = rsf.open('gather.rsf')
print(f)
print('n1', repr(f.header['n1']), 'shot', repr(f.header['shot']))
for line in f.history:
    print(line)
t, x = f.axes                           # header order: axis 1 first
print(t)
print(x)
print('shape', f.shape, f.dtype)        # numpy order: slowest axis first

data = f.array                          # a read-only map of the file
time = t.o + t.d * np.arange(t.n)       # [s] the coordinate of axis 1
print('trace 3:', data[2, 48:53], 'at', time[48:53], 's')
```

<!-- expect -->
```text
<RsfFile gather.rsf shape=(8, 100) native_float>
n1 '100' shot '7'
# spike 0.2.0.dev0 n1:100 n2:8 d2:0.05 k1:51 label2:Offset unit2:km
# put 0.2.0.dev0 shot:7 < -
Axis(n=100, d=0.004, o=0.0, label='Time', unit='s')
Axis(n=8, d=0.05, o=0.0, label='Offset', unit='km')
shape (8, 100) float32
trace 3: [0. 0. 1. 0. 0.] at [0.192 0.196 0.2   0.204 0.208] s
```

`rsf.open` reads the header at once and maps the samples when we
first ask for `f.array`, so opening a large file costs nothing and a
slice reads only what it covers (we took a window of ten traces out
of a 229 MiB file, and the process stayed at the 37 MiB it held
before). `f.header` holds every key as the text the header has;
`f.axes` holds the axes as numbers and names; `f.history` holds the
lines the tools left, oldest first. `gabbro.open` is the same
function under a shorter name.

The axis order in one sentence: the header counts axes from the
fastest, numpy from the slowest, so `f.axes` starts at axis 1 while
`f.shape` ends with it, and a sample is `data[i2, i1]`.
[Axis ordering](axis-ordering.md) has the rest, and the bugs.

## Change the samples and write a new file

`rsf.create` takes the axes in header order, so the axes of the file
we read go straight in, labels and units with them. It hands back a
writer whose `array` we fill:

<!-- run -->
```python
from gabbro.io import rsf

f    = rsf.open('gather.rsf')
data = 2.0 * f.array                    # a new array: f.array is read-only

## packed: one self-contained file
with rsf.create('twice.rsf', axes=f.axes, pack=True) as w:
    w.array[:] = data

## split: the header here, the binary under GB_DATAPATH
with rsf.create('twice-split.rsf', axes=f.axes) as w:
    w.array[:] = data

## the history and our own key carried over, and a line added
with rsf.create('twice-kept.rsf', axes=f.axes, pack=True,
                keys={'shot': int(f.header['shot'])},
                history=f.history + ['# doubled in python']) as w:
    w.array[:] = data

for name in ('twice.rsf', 'twice-kept.rsf'):
    g = rsf.open(name)
    print(name, len(g.history), 'history lines, shot', g.header.get('shot'))
```

<!-- expect -->
```text
twice.rsf 0 history lines, shot None
twice-kept.rsf 3 history lines, shot 7
```

The axes are all that `rsf.create` carries by itself. The history
lines and the keys of our own are not copied from the file we read:
we pass them, as the third call does, or the new file has neither.
The file is complete when the `with` block ends, and a block that
raises removes what it had begun. We check the result with the tools:

<!-- run -->
```sh
gbin twice.rsf
gbattr want=max gather.rsf
gbattr want=max twice.rsf
gbattr want=max twice-split.rsf
grep '^in=' twice-split.rsf | sed "s|$GB_DATAPATH.*/|\$GB_DATAPATH/.../|"
```

<!-- expect -->
```text
twice.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=100         d1=0.004       o1=0          label1="Time" unit1="s"
    n2=8           d2=0.05        o2=0          label2="Offset" unit2="km"
	800 elements 3200 bytes
1
2
2
in="$GB_DATAPATH/.../twice-split.rsf@"
```

The packed and the split file hold the same samples and differ in
where the binary is, which `in=` says: inside the file, or in a
mirror of this directory under `GB_DATAPATH` (the `sed` cuts the
mirror's path short). [The data model](data-model.md) explains the
two layouts.

## A file from a numpy array

An array that came from somewhere else, a reader of our own say,
needs its axes stated: one `rsf.Axis` per axis, axis 1 first, each
with its length, sampling, origin, label and unit. The array itself
is in numpy order, `[trace, sample]`:

<!-- run -->
```python
import numpy as np
from gabbro.io import rsf

## the array stands in for what a reader of our own returned:
## 5 traces of 300 samples, one spike on trace 4 at sample 101
nt, nx       = 300, 5                   # samples per trace, traces
data         = np.zeros((nx, nt))
data[3, 100] = 1.0

axes = [rsf.Axis(n=nt, d=0.002, o=0.0, label='Time', unit='s'),
        rsf.Axis(n=nx, d=25.0, o=100.0, label='Offset', unit='m')]
with rsf.create('mine.rsf', axes=axes, pack=True,
                history='# from a reader of our own') as w:
    w.array[:] = data
print(data.dtype, 'in memory,', w.dtype, 'in the file')
```

<!-- expect -->
```text
float64 in memory, float32 in the file
```

<!-- run -->
```sh
gbin mine.rsf
gbattr mine.rsf | grep max
```

<!-- expect -->
```text
mine.rsf:
    in="stdin"
    esize=4 type=float form=native
    n1=300         d1=0.002       o1=0          label1="Time" unit1="s"
    n2=5           d2=25          o2=100        label2="Offset" unit2="m"
	1500 elements 6000 bytes
      max = 1 at 101 4
```

The tool finds the spike at sample 101 of trace 4, counting from 1,
where we put it at `[3, 100]`, counting from 0. The writer's type is
`float32` unless we pass `dtype=`, and the assignment converts; that
is the type every tool takes, and most take `float64` as well and
write it back (one that does not answers a `float64` file with
"float data only; run dd first"). An array handed over the wrong way
round, `[sample, trace]`, is refused when the two lengths differ and
written transposed when they are equal, which
[axis ordering](axis-ordering.md) shows.

## A python function as a task in a flow

A flow's tasks are tool pipelines (`f.run`) and, where no tool does
the job, python functions. The examples draw every one of their
figures this way. We make a flow with two such tasks, in a directory
of its own:

<!-- run -->
```sh
mkdir -p gain && cd gain
```

<!-- file: flow.py -->
```python
from gabbro import tools as T
from gabbro.flow import Task


def ramp(axis, power):
    '''t**power at the samples of one axis.'''
    import numpy as np

    return (axis.o + axis.d * np.arange(axis.n)) ** power


def tgain(inputs, output, params):
    '''every trace of inputs[0] times t**power, written to output.'''
    from gabbro.io import rsf

    print('tgain:', inputs, '->', output, params)
    f    = rsf.open(inputs[0])
    line = f"# tgain power:{params['power']}"
    with rsf.create(output, axes=f.axes, pack=True,
                    history=f.history + [line]) as w:
        w.array[:] = f.array * ramp(f.axes[0], params['power'])


def draw(inputs, output, params):
    '''the gathers of inputs side by side, written to output as a png.'''
    import gabbro.plot as gp
    from gabbro.io import rsf
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'])
    axs = fig.subplots(1, len(inputs), sharey=True)
    for ax, path in zip(axs, inputs):
        gp.wiggle(rsf.open(path), ax=ax, title=path)
    fig.savefig(output, format='png', dpi=params['dpi'])


def build(f):
    raw  = f.run('raw.rsf', pipeline=[
        T.spike(n1=100, n2=8, d2=0.05, nsp=2, k1='26,51'),
        T.smooth(rect1=5)])
    gain = f.add(Task(name='tgain', tool='py', inputs=[raw.output],
                      output='gained.rsf', action=tgain,
                      params={'power': 2}))
    f.add(Task(name='draw', tool='py', inputs=[raw.output, gain.output],
               output='gather.png', action=draw,
               params={'size': [7, 4], 'dpi': 100}))
```

<!-- run -->
```sh
gb run --jobs 1
sed -n 1,3p gained.rsf
gbattr gained.rsf | grep max
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
tgain: ['raw.rsf'] -> gained.rsf {'power': 2}
3 task(s) ran, 0 up to date
# spike 0.2.0.dev0 d2:0.05 k1:26,51 n1:100 n2:8 nsp:2
# smooth 0.2.0.dev0 rect1:5 < -
# tgain power:2
      max = 0.008 at 51 1
```

<!-- figure: gather.png -->

The first task makes a gather with two flat events, at 0.1 s and
0.2 s; `tgain` multiplies each trace by $t^2$, which leaves the later
event four times the earlier; `draw` puts the two gathers side by
side in `gather.png`. The parts of `f.add(Task(...))`:

- `name` is what the plan and `gb why` call the task.
- `tool='py'` is a label, not a program: a task with an `action` is
  run by calling it. Keep the label `py`. A label that is the name of
  a tool (we tried `tool='smooth'`) is refused when the flow is
  planned, in one sentence naming the task, the label and the tool.
- `inputs` is the list of files the function reads, as paths: we
  pass `raw.output`, the path of the task `f.run` returned, where
  `f.run(inputs=[raw])` takes the task itself. A task object here is
  taken for a file name, and the plan reports that input missing.
- `output` is the one file the function writes.
- `action` is the function, and `params` a dict of values for it.

**What the function receives.** The line `tgain` printed shows it:
the input paths as a list of strings in the order we gave them, the
output path, and the `params` dict. The paths are relative to the
directory `gb` runs in, the engine has already made the directory of
the output, and what the function returns is ignored. It runs inside
the `gb` process, on a worker thread unless the pool is one cpu wide
(`--jobs 1`), and what it prints reaches the terminal.

**What it must write.** The file at `output`, all of it, and nothing
else. A function that raises stops the run with one line, such as
`error: task half: ValueError: the second half failed`, and the
engine removes what was left at `output`. A function that returns
without writing `output` stops the run with a python traceback that
ends in `FileNotFoundError` and the output's name.

**What makes the engine run it again.** Four kinds of change, and
`gb why` names each. An edit to the function's own source, a comment
included:

<!-- run -->
```sh
sed -i.bak 's/output, params)$/&  # what we were given/' flow.py
gb why tgain | sed -n 1,3p
gb run --jobs 1 | tail -n 1
```

<!-- expect -->
```text
tgain will rebuild because:
  the action's code changed: flow.py (tgain)
reached and not followed, the environment (installed packages, the standard library, gabbro):
1 task(s) ran, 2 up to date
```

`gb why` calls the function's code the tool and does not name the
file. Its third line heads a list, cut here and below, of the
installed files the function reaches (numpy's and gabbro's own),
which the engine names and does not follow. Only `tgain` ran, and
since it wrote the same bytes the figure was left alone. A change to
`params`:

<!-- run -->
```sh
sed -i.bak "s/'power': 2/'power': 3/" flow.py
gb why tgain | sed -n 1,2p
gb run --jobs 1 | tail -n 1
```

<!-- expect -->
```text
tgain will rebuild because:
  param power changed (2 -> 3)
2 task(s) ran, 1 up to date
```

A change to an input, here through a parameter of the task that
makes it:

<!-- run -->
```sh
sed -i.bak 's/rect1=5/rect1=7/' flow.py
gb why tgain | sed -n 1,4p
gb run --jobs 1 | tail -n 1
```

<!-- expect -->
```text
tgain will rebuild because:
  upstream raw will rebuild
  ... which rebuilds because:
    stage 2 (smooth): param rect1 changed (5 -> 7)
3 task(s) ran, 0 up to date
```

And an edit to a helper the function calls, in this file or in a
module beside it. Here it is the docstring of `ramp`:

<!-- run -->
```sh
sed -i.bak 's/at the samples of one axis/at every sample of one axis/' flow.py
gb why tgain | sed -n 1,2p
gb run --jobs 1 | tail -n 1
```

<!-- expect -->
```text
tgain will rebuild because:
  the action's code changed: flow.py (ramp)
1 task(s) ran, 2 up to date
```

As for any task, an output that is missing or was changed by hand
also runs it again. What does not: an edit to the flow file outside
the function and what it calls (an edit to `draw` runs `draw` again
and leaves `tgain` alone), and a new time on a file whose content is
the same.

<!-- run -->
```sh
printf '## a note to ourselves\n' >> flow.py
touch flow.py raw.rsf
gb plan
```

<!-- expect -->
```text
ok    raw
ok    tgain
ok    draw
0 of 3 task(s) would run
```

The full rule, with modules, constants and closures, is in
[the rebuild model](rebuild-model.md#tasks-backed-by-python-callables).

**What it must not do.** We tried each of these:

- Read a file that is not in `inputs`. The engine does not see that
  file change, and the plan says `ok` over a stale output.
- Write a second file and count on the engine to look after it. It
  gets no sidecar and `gb clean` leaves it. When `params` names it
  and another task lists it in `inputs=`, the engine orders that task
  after the function and, if the file is deleted, runs the function
  again to remake it; otherwise nothing remakes it.
- Change directory. The engine then looks for the output in the
  wrong place, and the run ends in a traceback.

Because the function shares the process with the other tasks, `draw`
makes a `Figure` of its own and hands `gabbro.plot` an `Axes` of it,
as the examples do, and leaves `matplotlib.pyplot` and its current
figure alone.

**Writing an rsf file or a figure.** `tgain` and `draw` are the two
patterns: `rsf.create(output, ...)` with the input's axes, and
`fig.savefig(output, format='png')`. A png comes out the same bytes on
every run, which `gb repro` checks. A pdf carries the time it was
made, and `gb repro` reports it as different; with
`fig.savefig(output, metadata={'CreationDate': None})` it reproduced.

## A C tool on an array in memory

The C tools read and write files, and the package has no call that
takes an array: `tools.smooth(data, rect1=5)` is a `TypeError`,
because `gabbro.tools` holds one wrapper per tool that checks the
parameters and returns the pair a flow uses,
`('smooth', {'rect1': 5})`. The shortest way that works today is two
temporary files and `subprocess`, which this function wraps:

<!-- run -->
```python
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from gabbro import tools
from gabbro.flow import find_tool
from gabbro.io import rsf


def run_tool(stage, data, axes):
    '''
    One C tool on an array in memory, by way of two temporary files.

    Args:
        stage (tuple):         what a gabbro.tools wrapper returns
        data  (numpy.ndarray): the samples, in numpy order
        axes  (list):          the axes, in header order

    Returns:
        (numpy.ndarray, tuple): the result and its axes
    '''
    name, params = stage
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / 'in.rsf', Path(tmp) / 'out.rsf'
        with rsf.create(src, axes=axes, pack=True) as w:
            w.array[:] = data
        args = [f'{k}={v}' for k, v in params.items()]
        proc = subprocess.run([find_tool(name), *args, 'pack=y',
                               str(src), str(dst)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip())
        sys.stderr.write(proc.stderr)   # what the tool noted, if anything
        out = rsf.open(dst)
        return np.array(out.array), out.axes


axes = [rsf.Axis(n=100, d=0.004, label='Time', unit='s'),
        rsf.Axis(n=8, d=0.05, label='Offset', unit='km')]
data = np.zeros((8, 100), dtype='float32')
data[:, 50] = 1.0

smooth, _ = run_tool(tools.smooth(rect1=5), data, axes)
print(smooth.shape, smooth[0, 48:53])
part, part_axes = run_tool(tools.window(n1=40, f1=30), data, axes)
print(part.shape, part_axes[0])
try:
    run_tool(tools.window(n1=400), data, axes)
except RuntimeError as exc:
    print('refused:', exc)
try:
    tools.smooth(data, rect1=5)
except TypeError as exc:
    print('TypeError:', exc)
```

<!-- output -->
```text
(8, 100) [0.12 0.16 0.2  0.16 0.12]
(8, 40) Axis(n=40, d=0.004, o=0.12, label='Time', unit='s')
refused: window: n1=400 wants more than the axis holds
TypeError: smooth() takes 0 positional arguments but 1 positional argument (and 1 keyword-only argument) were given
```
<!-- expect: (8, 100) [0.12 0.16 0.2  0.16 0.12] -->
<!-- expect: (8, 40) Axis(n=40, d=0.004, o=0.12, label='Time', unit='s') -->
<!-- expect: refused: window: n1=400 wants more than the axis holds -->
<!-- expect: TypeError: smooth() takes 0 positional arguments -->

Three details carry the function. `pack=y` keeps the result in the
temporary directory; without it a named output is split, and its
binary would remain under `GB_DATAPATH` after the directory is gone.
`np.array(...)` copies the result out of the map before the file
under it is removed. And the tool's refusal comes back as the
sentence it printed. The function serves a tool with one input and
one output, such as [gbsmooth](../tools/smooth.md); a tool that reads
two files needs a second temporary file, in the order its manual
gives.

**Tools that are functions.** Nineteen of the tools that are written
in python can be called directly: `run()` in `gabbro.passive.<tool>`
takes every input as a path or a store, the tool's parameters as
keywords, and returns a `MemoryStore`, an array with its axes, or,
for a tool with side outputs, the outputs by name. They are
`backproject`, `datavec`, `ddreloc`, `elevslice`, `hypoloc`,
`jointvs`, `membrane`, `noisecorr`, `noisesrc`, `pairasym`,
`pickdisp`, `raytomo`, `rayleigh`, `recovery`, `refrhead`,
`srclocate`, `velbody`, `volgrid` and `vsgate`; none of the general
processing tools (`window`, `smooth`, `bandpass` and the rest) is
among them. One example, a slow cell put in a uniform velocity field
with the function of [gbvelbody](../tools/velbody.md):

<!-- run -->
```python
import numpy as np
import gabbro
from gabbro.io import rsf
from gabbro.io.store import MemoryStore
from gabbro.passive import velbody

axes  = [rsf.Axis(n=3, d=100.0, o=-100.0, label='x', unit='m'),
         rsf.Axis(n=3, d=100.0, o=-100.0, label='y', unit='m'),
         rsf.Axis(n=1)]
field = MemoryStore(np.full((1, 3, 3), 1000.0, dtype='float32'), axes)

out = velbody.run(field, op='scale', fac=0.85, x0=0.0, y0=0.0, rad=50.0)
print(out)
print(out.array[0])
try:
    velbody.run(field, op='null', x0=0.0, y0=0.0, rad=50.0)
except gabbro.ToolError as exc:
    print('refused:', exc)
```

<!-- expect -->
```text
<MemoryStore shape=(1, 3, 3) float32>
[[1000. 1000. 1000.]
 [1000.  850. 1000.]
 [1000. 1000. 1000.]]
refused: r2= must be given
```

`gabbro.io.store.write(path, out, pack=True)` puts such a result in a
file. [The python API](../api/python.md) lists the nineteen
functions. They are provisional: [the versioning page](../versioning.md)
does not yet count them among the names a release promises to keep,
so what they return may change before a later release covers them.
The three picture tools are functions as well, `grey`, `wiggle` and
`graph` of `gabbro.plot`, which take a file we opened or a bare
array.

## A flow from a script or a notebook

[Getting started](../getting-started.md#from-python) has the lines
that make a flow of tool tasks and run it with no flow file. A
notebook cell needs two things more, the result read back and drawn.
We work in a directory of the notebook's own:

<!-- run -->
```sh
mkdir -p ../notebook && cd ../notebook
```

<!-- run -->
```python
import gabbro.flow
import gabbro.plot as gp
from gabbro import tools
from gabbro.io import rsf

f = gabbro.flow.Flow(workdir='.gabbro')
f.resolver = gabbro.flow.resolve
raw = f.run('raw.rsf', pipeline=[tools.spike(n1=100, n2=8, d2=0.05, k1=51)])
f.run('smooth.rsf', inputs=[raw], pipeline=[tools.smooth(rect1=5)])
print(f.why('smooth'))
print('ran', f.run(executor=gabbro.flow.ProcExecutor(f)), 'task(s)')

out = rsf.open('smooth.rsf')            # the result is a file: we read it
print(out.shape, 'peak', round(float(out.array.max()), 3))
ax = gp.wiggle(out, title='smooth.rsf')
ax.figure.savefig('smooth.png', dpi=100)
```

<!-- expect -->
```text
smooth will rebuild because:
  upstream raw will rebuild
  ... which rebuilds because:
    this task has not run before
ran 2 task(s)
(8, 100) peak 0.2
```

<!-- figure: smooth.png -->

In a notebook the figure appears under the cell, and the last line is
for a script. `f.why(name)` returns the text of `gb why`, and
`f.plan()` the rows of `gb plan` as `(task, need, reason)`. The cache
is in `.gabbro` in the directory the notebook runs in, so a cell run
again, or after the kernel restarts, runs only what changed. Keep the
`Flow(...)` line in the cell that declares the tasks: declared a
second time on the same flow, a task is refused
(`a task named 'raw' already exists`).

The executor decides what runs. `ProcExecutor` runs tool tasks only;
given a python action it stops with
`is a python action, and ProcExecutor runs tools only`. A bare
`f.run()` runs both kinds through `gabbro.flow.DispatchExecutor`, the
local pool of `gb run`: a tool task as its command line and a python
action in-process, when each action has a source the engine can
read: a module, a script file or a notebook cell, and not the plain
`python3` prompt. A flow already written in a flow file is run by
`gb run`, from a cell as `!gb run --jobs 1` or from a script:

<!-- run -->
```python
import subprocess

from gabbro.io import rsf

proc = subprocess.run(['gb', 'run', '--jobs', '1'], cwd='../gain',
                      capture_output=True, text=True, check=True)
print(proc.stdout, end='')
print(rsf.open('../gain/gained.rsf').history[-1])
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
0 task(s) ran, 3 up to date
# tgain power:3
```

In a notebook the python step often needs no task at all: we run the
tools as a flow, read the result, and compute on the array in the
cell.

## Short answers

**Can a second file a function writes be the input of a later task?**
Yes, as a plain file: the later task lists it in `inputs` together
with the first task's `output`, which is what puts the two in order.
The engine digests it, and `gb why` names it when it changes
(`input min.txt changed (9d20de81f7f5 -> 3abbf1f9bd96)`). The engine
does not know which task writes it, so a copy deleted by hand is not
remade: the plan says
`input min.txt is missing and no task produces it`.

**Can a task run a program that is not a gabbro tool?** Yes, from a
function that calls `subprocess.run([...], check=True)`; a failure
then stops the run with the task's name. The task is keyed on the
function, not on the program: we edited a shell script a function
ran, and the plan said `ok`. With the script's path added to the
task's `inputs`, the same edit gave
`input order.sh changed (a0c066e8ecda -> 13cbdc7c08c0)` and a rerun.

## Where next

- [Axis ordering](axis-ordering.md): the convention from the header,
  C and python, and the bugs it causes.
- [The rebuild model](rebuild-model.md): what is in a task's key,
  what `gb why` says, and what the engine does not track.
- [Tutorial 2](../tutorials/02-first-flow.md): a first flow, from the
  start.
- [The python API](../api/python.md): every public name with its
  docstring.
