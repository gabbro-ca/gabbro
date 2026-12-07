# Getting started

Updated 2026-12-06 08:08 MST

How to build the tools, run a pipeline, look inside a file, and
reach the same machinery from python.
Coming from Madagascar, also read `m8r-differences.md`.
The migration guide, `migrating/from-madagascar.md`, maps the tool names and walks one of our flows.
After it, the tutorials (`tutorials/README.md`) and the guide (`guide/README.md`) go further, and the examples (`../examples/README.md`) are flows that each check their own answer, the first a shot gather windowed, filtered and plotted.

## Build

A C99 compiler and make are the only requirements:

```sh
make                            # everything is built in build-make/
make test                       # optional: the suite that needs nothing else
export PATH="$PWD/build-make:$PATH"
```

That is the build: `gb list` now names every tool. `make test` is the
C and shell suite. The python package, which the flows and
`import gabbro` use, needs python 3.11 or newer; install it in a
venv. This is the one install block; the examples page and the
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

`make check` is the gate the project is judged by, and a contributor's
step, not a user's: it runs `make test` and then every python suite ci
runs (the numpy reference suite, the wrappers, the examples, the
format crosscheck, and the flow engine's suites), each also a target
of its own. It needs the venv above and two extras more
(`python3 -m pip install -e ".[test,zarr,plot]"`), so it comes after
that block, and it takes several minutes (`../CONTRIBUTING.md`,
sect. 4). The python suites are plain runners
that print a summary and exit nonzero on a failure; pytest collects
nothing from them, by design.

There is one binary, `gb`; `gbwindow`, `gbspike`, and the rest are
links to it, so `gb window` and `gbwindow` are the same thing.
(CMake works too, `cmake -B build && cmake --build build`, which
puts `gb` and its links in `build/src/cli`, and ci builds both ways;
make is the shorter path.)

To use it from anywhere, install it and put one directory on PATH:

```sh
make install PREFIX=$HOME/.local    # or cmake --install build --prefix ...
```

An install over an older one takes away the link of a tool removed
or renamed since, and leaves alone a link to any other launcher.
`make uninstall PREFIX=$HOME/.local` (the same `PREFIX` and `DESTDIR`
as the install) takes out what the install placed and nothing else:
`gb` and every link to it, `lib/gabbro`, the completion file
`share/bash-completion/completions/gb`, this version's modulefile,
`include/gb`, `lib/libgb.a` and `share/doc/gabbro`. After a cmake
install, `xargs rm -f < build/install_manifest.txt` does the same.

Either one places `gb` and a link per tool (`gb list | wc -l` counts
them) in `$PREFIX/bin`, the python package in
`$PREFIX/lib/gabbro/python`, where the launcher looks for it on its
own, the bash completion, the libgb headers and archive
under `include/gb` and `lib` for a C consumer, and the licence texts
under `share/doc/gabbro`. The cmake install also places the shared
libgb in `lib` (`libgb.so` with its versioned names, or
`libgb.dylib` on macOS), which nothing in the install uses: a C
program of our own linked with `-lgb` against a cmake install takes
it before the archive and needs it found when it runs, where against
a make install it takes the archive. Nothing needs sourcing: PATH is
the whole environment, so `gb run` works from any directory. The
install also writes `$PREFIX/share/modulefiles/gabbro/<version>` for
sites that use environment modules (`module use
$PREFIX/share/modulefiles`, then `module load gabbro`); it prepends
`bin` to PATH and nothing else, so it works beside a Madagascar module
without touching it. For `import gabbro` in a script of our own, the
venv block under Build does it (pure python, numpy only before the
extras); `make install` alone does not.

One setting completes the setup: where binaries go.

```sh
export GB_DATAPATH=/scratch/$USER/gabbro    # a directory of our own,
                                            # gabbro's alone
# a laptop has no /scratch: export GB_DATAPATH=$HOME/gabbro-data instead
```

`/scratch/$USER/gabbro` (or the site's spelling of a per-user
scratch) is the preferred choice on a cluster. A laptop has no
`/scratch`, and a tool pointed there stops with `cannot create
directory '/scratch'`; any directory of our own does instead, and
`$HOME/gabbro-data` is the one these pages use. The tools make the
directory the first time they write to it. A root shared between
users, or Madagascar's `DATAPATH` root itself, puts other people's files and
other tools' files in `gb orphans`' scan, under permissions we may
not hold. Without `GB_DATAPATH`, a named output is refused until it
is set or a packed file is asked for.

New here? The rules that keep data findable, in one place:

- **`GB_DATAPATH` is a directory of our own, on scratch, holding
  gabbro binaries and nothing else.** Set it once in the shell
  startup. It is the only variable gabbro reads for placement;
  Madagascar's `DATAPATH` is ignored. Then `du -sh` on it is our
  footprint, `gb orphans` sees only gabbro's files, and removing it
  loses only bytes a flow can regenerate, with one exception: raw
  data written split has its binary there too, and no flow makes raw
  data again (the last rule below).
- **Work in home or a project directory, never inside
  `GB_DATAPATH` or any scratch.** Scripts, flow files, and
  headers stay on backed-up storage; only the large binaries go to
  scratch, and gabbro puts them there itself. Writing a header
  inside `GB_DATAPATH` prints a loud caution.
- **Every binary is written at a path that spells out where its header
  is**: `$GB_DATAPATH/myhome/<path under home>/name@`, or
  `$GB_DATAPATH/<absolute path>/name@` elsewhere (a top-level `myhome`,
  `myhome_` and so on there takes one underscore more). No random names.
  `gbin name.rsf` shows it; `gb orphans` lists the ones whose header
  is gone.
- **A file that must travel, or still be there after a scratch purge: `pack=y`.**
  One self-contained file. Raw data is such a file: a redirect with
  `GB_DATAPATH` set writes it split, its binary on scratch, and
  nothing regenerates it once a purge takes that binary. Write raw
  data with `pack=y`, or keep it where nothing is purged. After a
  purge, `gb orphans --headers DIR` lists every split header under
  `DIR` whose binary is gone. A flow whose raw data lost its binary
  still passes while the tasks that read it are up to date, since
  nothing needs the raw data then: `gb plan`, `gb run` and
  `gb status` say what they said before, and add one line on stderr
  that names the inputs and begins
  `note: the binary of 2 raw input(s) is gone`. It means that those
  tasks cannot be rebuilt. Once one of them would run (its
  parameters, its tool or its output changed),
  `gb plan` and `gb run` stop before anything runs, naming the task,
  the header and its binary, and the outputs already made stay as
  they are until the raw data is fetched again or the binary is put
  back.

## The file format

An `.rsf` file is a small text header describing a hypercube: axis
lengths `n1= n2= ...` (axis 1 varies fastest), sampling `d#=`,
origins `o#=`, labels, and a `data_format`. The samples themselves
are the binary, and the header's `in=` says where it is: inline
after the header (`in="stdin"`, a packed file), or a separate file
named `<name>@`. A reader follows `in=` and nothing else, so every
layout below reads back with gabbro and with Madagascar alike. Data
of our own in another format (SEG-Y, SU, SAC, or one gabbro does not
read) comes in by the routes of `guide/formats.md`.

Where a writer puts the binary is one rule, shared by every tool,
by `rsf.create` in python, and by the flow engine:

| output | `pack=` | `GB_DATAPATH` | result |
|---|---|---|---|
| a pipe | ignored | ignored | packed, always |
| a terminal | ignored | ignored | the header alone; the binary is held back and counted |
| a device or a named pipe given by name (`out=/dev/null`) | ignored | ignored | packed; a run that fails leaves it where it is |
| named file or redirect | `y` | ignored | packed |
| named file or redirect | unset or `n` | set | header there, binary in the mirror |
| named file or redirect | unset or `n` | unset | refused, naming `GB_DATAPATH` and `pack=y` |
| named file or redirect | any, with `binary=beside` | ignored | `<name>@` next to the header, with a warning |

A pipe has nothing to name a binary by, so it packs; that is what
makes the pipelines below work, and it is why a gabbro pipeline
never litters scratch with `sfwindow349tgiuj5g`-style leftovers. A
shell redirect (`> out.rsf`) has a file behind it and is treated as
the named output it is.

A terminal cannot keep a binary as data, and bytes that are not text
can leave it in another character set. So a tool whose output goes to
the screen, because the redirect was left off or a pipeline ends
without one, writes the header alone and holds the binary back. It
says so in one line on stderr that counts the bytes, and exits 0:

```text
spike: the output is a terminal, so the header alone is written and 400000 bytes of binary are held back: redirect it (> out.rsf) or name the output (out=out.rsf) to keep them
```

Nothing of the binary was kept, so the command is run again with the
redirect or with `out=`; a pipeline can also end with `gbin`, `gbattr`
or `gbdisfil`, which print text. An ascii output (`gbdd form=ascii`)
is text, and a terminal still receives all of it. `rsf.create` in
python does the same for a path that is a terminal, such as
`/dev/stdout` at a prompt: the header alone, the count in the
writer's `held`, and an `RsfLayoutWarning` that states it.
On the input side a tool given parameters and no input, with a
terminal for its standard input, says so in one line
(`window: no input is named and the standard input is a terminal:
name an rsf file or pipe one in, or type it here`) and then reads
the terminal, as a tool with a pipe reads the pipe.

Under `GB_DATAPATH` the binary's path mirrors the header's own
location (`myhome/<path under home>/name@`, or the absolute directory
elsewhere; home is the passwd entry and a symlinked spelling resolves
to where the header really is), so a binary names its header, two
headers with one name in two places never share, and the mapping
runs backwards exactly, which is what `gb orphans` relies on. Outside
the home, a top-level `myhome`, `myhome_` and so on takes one
underscore more, so it never meets the home's place. The
header records the absolute binary path in `in=`. A header written
inside `GB_DATAPATH` itself earns a loud caution on stderr: binaries
live there, work does not. A binary is created by its own name and
never through a symbolic link: one found at the binary's path, or in
place of a directory of the mirror, is refused by name and nothing
is written, so `GB_DATAPATH` should be a directory no other user can
write to. `docs/guide/data-model.md` (Where the
binary lives) walks the three layouts with real files and shows an
orphan being found; ADR 0013 is the reasoning.

### Where are my binaries, and what is orphaned

The rules above are what the layout exists for. When things are out
of whack, three tools answer three questions, and none of them needs
a flow file:

- `gbin x.rsf` says where one file's binary is (`in=`).
- `gb orphans` walks `GB_DATAPATH`, inverts every binary to the
  header it belongs to, and lists the ones whose header is gone or
  now points elsewhere, with sizes; `gb orphans --remove` first
  reads every header under the current directory for its `in=`,
  keeps any binary one of them names (a header moved to another
  directory still reads its binary), and lists what would go;
  `gb orphans --remove --yes` deletes that and nothing else.
- After a project is moved (`mv proj proj_moved`) its headers still
  read their binaries, and `gb orphans --remove` keeps those only
  if it reads the headers: it reads the ones under the current
  directory and no others. Run it from a directory that holds the
  moved project, or name the project with `--read DIR`, once per
  directory, as in `gb orphans --remove --read ~/proj_moved`. The
  listing names every directory it read, and where it lists a
  binary to go it says that a header moved outside them still
  needs its binary; when a project was moved to a place the
  listing does not name, add `--read` for it before `--yes`.
- `gb orphans --headers DIR` asks the reverse question, the one a
  scratch purge raises: it walks `DIR` for split headers and lists
  those whose binary is missing, ignores packed files, and exits 1
  if it finds any, 0 if it finds none. It needs no `GB_DATAPATH`
  and removes nothing; a header it lists is regenerated by its flow,
  or by hand if it was made at the prompt. Raw data it lists has
  nothing to be regenerated from, and is fetched again from where it
  came.
- `gb lineage x.rsf` says how a file was made, from its provenance
  sidecars.

`binary=beside` is the rare escape for a header and binary that
must be side by side; a packed file is the better answer whenever
the two travel together, and the tool says so on stderr.

## A first pipeline

```sh
# needs GB_DATAPATH, set above: a redirect is a named output
gbspike n1=1000 n2=100 k1=500 mag=2 > spikes.rsf
gbin spikes.rsf                 # describe: shape, sampling, size
gbwindow f1=300 n1=400 j2=2 < spikes.rsf | gbsmooth rect1=3 > smooth.rsf
gbattr smooth.rsf               # statistics over the values
gbwindow n2=1 f1=196 n1=8 < smooth.rsf | gbdisfil   # eight values around
                                                    # the event, as text
gbgrey out=smooth.png < smooth.rsf    # a picture of it
```

`gbattr` ends with `max = 0.6666667 at 200 1`: the spike of 2 at
sample 500, smoothed over three samples, is at sample 200 of the
window, and the eight values printed are 0, 2/9, 4/9, 6/9, 4/9, 2/9,
0, 0.

The last line draws the file. Every picture here is a file, written
as a png, pdf or svg by `gbgrey`, `gbwiggle` or `gbgraph`, and no tool
opens a window: we look at it with `open smooth.png` on a Mac or
`xdg-open smooth.png` on Linux. The three tools need the python of
the install block above, for numpy and matplotlib.
`guide/looking-at-data.md` has the rest: wiggles, curves and spectra,
panels, overlays and a colour bar.

Every value that pipeline reports has a closed form; the derivation
is in `tests/tools/test_reference.py` under `test_pipeline`.

Nothing here reads a clock. `gbnoise` with no `seed=` uses seed 0
every run, so two runs without a seed are identical; give each
realisation its own (`seed=1`, `seed=2`, ...). Coming from
Madagascar, where `sfnoise` seeds from the time of day, this is the
one habit to change.

## The grammar

Both of these say the same thing:

```sh
gbwindow n1=400 j1=2 < in.rsf > out.rsf         # m8r-style
gbwindow --n1 400 --j1 2 -i in.rsf -o out.rsf   # posix-style
```

Positionals are input then output (`gbwindow n1=400 in.rsf
out.rsf`), and a `-` in either slot means the standard stream, which
is how a tool in the middle of a pipe also takes a named file:
`gbcat axis=2 - other.rsf`. With the input named by `-i` or `input=`,
the one positional is the output (`gbwindow n1=400 -i in.rsf
out.rsf`); with two, the last is, as it always was. A positional
that no input reads, beside an output an option names (`gbscale
a.rsf out=o.rsf b.rsf`), does not stop the tool: the option's output
is written as before, and one line on stderr names the file that is
not read (`scale: 'b.rsf' is not read: the output is named by out=,
and scale reads one input`). Tools that take several inputs (`cat`,
`add`, `interleave`, `math`'s bound files) read stdin only where a
`-` names it, and every positional of theirs is an input, read after
the file `-i` names when there is one: their
output is the redirect or `-o`. The three tools that print a report
(`in`, `attr`, `disfil`) take inputs only as well: `in` reports on
every file named, `attr` and `disfil` on one, and a second is refused
(`attr: expected one input, got 2: a report is of one file, and
output= names where it is written`). The report is text on stdout, or
in the file `-o`, `output=` or `out=` names.

Unknown parameters are refused at parse time, not bound and
misread. One exception by design: `put` and `math` accept keys they
do not declare, because setting header keys and binding file
variables is their business. A parameter given twice is refused
too, in either spelling (`n1=2 ... n1=3`, `-i a.rsf input=b.rsf`),
naming both values: a repeat is a typo more often than an override.

Numbers are strict on the way in and complete on the way out. An
integer parameter takes digits only: `n1=1e2` and `n1=100.0` are
refused, an int is an int. A float parameter takes what we type
(`d1=1`, `d1=0.001`, `d1=1e-3` all work) and the header gets the
value spelled out in full, `d1=0.001`. Nothing gabbro writes or
shows ever uses exponent notation: a header holds `0.0000001`,
never `1e-07`, with every digit that names the value, and `gbin`,
`gbattr`, and `gbdisfil` show the same digits. Files written by
Madagascar with `1e-07` in them read fine.

### One binary, two kinds of name

`gb` is one binary wearing every name, and the names come in two
kinds. A tool answers to two spellings of the same program:
`gb window n1=400` and `gbwindow n1=400` are identical, the
prefixed form being a link `make install` lays down per tool so
that most tool names port with a one-letter change (`sfwindow`
becomes `gbwindow`); `m8r-differences.md` lists where parameters
and defaults differ. The verbs (`list`, `doc`, `find`, and the
flow engine's `plan`, `why`, `run`, `clean`, `status`, `cancel`,
`resources`, `lineage`, `orphans`, `repro`) belong to the launcher alone:
`gb list` works, `gblist` does not exist, and codegen refuses a
tool named after a verb so the dispatch is never ambiguous. The
rule of thumb: if it takes an `.rsf` in or out, both spellings
work; if it's about the toolbox or a flow, it's `gb <verb>` only.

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
source completions/gb.bash      # tab completion, in bash
```

`gbwindow --help` (or `-h`, or `help=y`) prints on stdout exactly what
`gb doc window` prints, at exit 0. A bare `gbwindow` typed at a
terminal is taken for the same question and answered with the short
usage (the summary, the usage lines, the description and the inputs)
on stderr, at exit 1. The launcher answers the same two ways: `gb
help` (or `gb --help`, `gb -h`) prints its usage, the verbs, on stdout
at exit 0, and a bare `gb` prints it on stderr at exit 1.

`gb find` reads all its words as one pattern, a case-insensitive
extended regular expression (`gb find 'agc|gain'` finds either), and
lists a tool whose name matches before one whose summary, parameters
or description do; a parameter that matched prints its row, and a
description the line that matched. When nothing matches it says so,
and where the programs gabbro does not have are listed.

In zsh the completion file needs bash's `complete` first, which two
lines give, the first only if the startup file does not already run
it: `autoload -U +X compinit && compinit`, then
`autoload -U +X bashcompinit && bashcompinit`, then the `source` line.
After `make install` the file is
`$PREFIX/share/bash-completion/completions/gb`; source that one from
the shell startup file.

The same manuals live in `docs/tools/` as markdown. All of it is
generated from each tool's `tool.toml`, so none of it can drift from
what the tool actually accepts, and every example in every manual
runs in ci and prints what it says it prints.

Each manual says what the tool expects of its inputs, under
`inputs:` in `--help` and as a table on the page: how many files,
in what format, and what they must share. `gbcat` reads one or more
files of any one format whose other axes agree; `gbmath` reads one
float file, or none when generating, plus any number of files bound
to names in the expression, each the input's shape. If a manual
does not answer "what does this tool want from me", that is a bug
in the manual; say so.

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

## From python

The python package needs no build; from the checkout's root, with a
python 3.11 or newer that has numpy, point at `python/` (or install
it with the block under Build, and it imports from anywhere):

```python
import sys
sys.path.insert(0, 'python')

from gabbro.io import rsf
f = rsf.RsfFile('smooth.rsf')
print(f.shape)                  # numpy order: slowest axis first
data = f.array                  # a numpy view of the binary

from gabbro import tools
tools.window(n1=400, j1=2)      # ('window', {'n1': 400, 'j1': 2})
```

`gabbro.io.rsf` reads and writes the format directly (`rsf.create`
to write). `gabbro.tools` holds one typed wrapper per tool, checked
against the same `tool.toml`; a typo is a `TypeError`. A tool or a
parameter named like a python keyword takes a trailing underscore:
`tools.in_()` for `gbin`, and `tools.convert(from_='segy', to='rsf')`
for `gbconvert from=segy to=rsf`. The wrappers
feed the flow engine (`gabbro.flow`), which plans and runs tool
graphs with content-addressed caching; `tests/flow/README.md` is its
tour. The engine runs the C tools and the python package does not
carry them: build them (Build, above), install them with `make
install`, and put them on `PATH`. `gb run` finds them itself. A flow
can also be made and run in a script of our own, with no flow file,
tool tasks and python actions alike:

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
sm = f.run('smooth.rsf', pipeline=[tools.spike(n1=1000, n2=100, k1=500, mag=2),
                                   tools.smooth(rect1=3)])
f.add(Task(name='peak', tool='py', inputs=[sm], output='peak.txt', action=peak))
done = f.run()                                  # 2 the first time, 0 the second
```

`Flow` needs its `workdir`. `f.run()` with no target brings the flow
up to date, and with no executor named it runs a flow of both kinds
as `gb run` does: the pipeline through the tools' binaries, and
`peak`, a python action, in-process. It runs one task at a time;
`f.run(jobs=4)` gives it a budget of four cpus, and
`f.run(executor=gabbro.flow.DispatchExecutor(f))` takes the budget
`gb run` takes. `ProcExecutor` runs tool tasks only. An action needs
a source the engine can read: a module, a script file or a notebook
cell, not the plain `python3` prompt. `guide/python-cookbook.md` has
the recipes: files, a python function as a task, a tool on an array
in memory, a notebook.

## A first flow

A flow is a python file, `flow.py` by default, defining `build(f)`
(ADR 0010); no magic globals, just a module we can import and
test. A `pipeline` is a list of tool stages that runs as one shell
pipe and one DAG node: the intermediates never touch disk
(PLAN sect. 6.3):

```python
from gabbro import tools as T

def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[T.spike(n1=1000, n2=100),
                           T.window(n1=400, j1=2)])
    f.run('sm.rsf', inputs=[wind],
          pipeline=[T.smooth(rect1=5)])
```

The targets are `wind.rsf` and `sm.rsf`, names nothing above used, on
purpose: `gb run` writes each target whether or not a file of that
name is already there, and `gb clean` then removes it, so a target
should never take the name of a file we made by hand.

Coming from a build file, each habit (the dry run, the clean, one
rule per shot, a rule with two targets, forcing a rebuild) is beside
what replaces it in the table of `m8r-differences.md`, "The flow
engine replaces SConstruct".

Tool names resolve to the binaries beside `gb` on their own; the
`gabbro.tools` wrappers typo-check keywords as we write them, and
bare `('window', {'n1': 400})` tuples work too, checked against the
tool's declared interface at plan time: a tuple's `j1x=2` dies with
*"window has no parameter 'j1x'; did you mean 'j1'"* before anything
runs, not at hour six (on the command line the tool itself refuses
it, as *"window: no option named 'j1x'. try --help"*). A plain task,
`f.add(Task(name=..., tool='window', ...))` with no `action`, is
resolved and checked the same way, with no `f.tool(...)` line. A file a tool reads through a parameter
(`winselect drop=idx.rsf`, `xcorr recs=recs.rsf`) is still listed in
`inputs=`, after the stream it filters, so the engine tracks it; it
stays off the command line's positionals because the parameter
names it. Every other input is handed to the first tool of the
pipeline by position, and a tool that reads one input takes a second
positional as its output and writes over it: list a file in
`inputs=` only when the first tool reads it or a parameter names it,
never to order two tasks. A file a task writes through a parameter
(`winselect keepout=idx.rsf`, `convert hdr=hdr.rsf`) needs no
declaring: a task that lists it in `inputs=` runs after the task
whose parameter names it, and reruns when the file changes. An input
that is missing and that no task makes (a misspelt name) stops
`gb plan` and `gb run` before anything runs, naming the task and the
file, and so does a header that no task makes whose binary is gone
(raw data written split, after a scratch purge) once a task that
reads it would run. Where a pipeline is the
wrong granularity (an intermediate worth caching or inspecting),
give it its own `f.run`, as `wind.rsf` above; the python-action form
(`f.add(Task(..., tool='py', action=fn))`)
remains for tasks no tool covers, and `guide/python-cookbook.md`
says what such a function receives, what it must write, and what
makes the engine run it again. A flow imports its own helper
modules from the directory of the flow file, which `gb` puts last on
python's path: after the standard library and everything installed,
so a file lying in a data directory (`numpy.py`, a `gabbro/` folder)
is never run in place of the real one, and a helper should not take
the name of an installed module.

The verbs live on `gb` and need only a stock `python3`:

```sh
gb plan            # what would run, and why
gb plan --tree     # the same, drawn as an ascii DAG (also --boxy, --dot)
gb run             # bring every target up to date, on the node's
                   # usable cpus less two (it says which); a task
                   # takes its Resources.cpus of that budget
gb run --jobs 4    # the same against a budget of 4 cpus
gb why wind.rsf    # the causal chain for one target
gb clean           # remove outputs and their sidecars
gb clean --orphans # remove gabbro-made files no current task claims
```

A gabbro-made file is one with a `.prov.json` sidecar; renaming a
target mid-project leaves the old output behind, `gb clean` names
such orphans, and `--orphans` removes them. A file without a
sidecar is somebody else's and `gb clean` never touches it, and so is a
subdirectory holding another flow (its own `flow.py` or work
directory).

One `gb run` at a time per flow. A second `gb run`, or a `gb clean`,
while one is live is refused and names the one that holds the flow
(`.gabbro/run.lock`: host, pid, start time, command). `gb plan` and
`gb status` are not held up. A lock left by a run that died on this
host is taken over on the next run, with a note; one from another
host cannot be checked from here, so when we know that run is dead,
remove the file by hand.

The local budget is the node's cores, bounded by a SLURM
allocation's cpus and by the cgroup's cpuset where one is smaller,
less two that the driver keeps for its planning and for hashing
outputs as they are written. A task declares what its tool uses
with `Resources`, which a flow file imports with
`from gabbro.flow import Resources`
(`Resources(cpus=8)` runs it on eight threads and takes eight of
the budget); `Resources(cpus=0)` declares that it takes all of the
budget, runs alone on the whole of it, and is for a tool that
scales across the node and for the tail of a run.

On a SLURM cluster the same flow file runs unchanged; declare what
tasks need with `Resources` (per task, or `f.resources` for the
flow) and pick an executor. Partition and account are facts about
the site, not about the flow, so leave them out of `Resources` and
let `sbatch` read its own variables:

```sh
# once per project shell
export SBATCH_PARTITION=<partition> SBATCH_ACCOUNT=<account>
```

A `Resources` value, when set, wins over them.

```sh
gb run --executor slurm           # submit and exit: f.map groups as sbatch
                                  # arrays, afterok between submissions
gb run --executor srun --jobs 8   # inside salloc: one srun step per task,
                                  # the driver stays and records; the
                                  # budget defaults to the allocation
gb status                         # per task: the cache, the queue, sacct;
                                  # scrapes peak rss into the sidecars
gb cancel --targets stack.rsf     # scancel a task and its dependents
gb resources suggest              # sbatch mem and time from the peaks
```

Under sbatch the driver may die at any point; the jobs drop
records the next `gb plan` or `gb run` absorbs, so resuming
submits only what is missing. `f.fetch('raw/s*.rsf')` brings raw
inputs in as trusted (hashed once, never rehashed until `--verify=hash`) and `f.map`
fans one pipeline over them, one task per element, which the
array executor submits as one `sbatch --array` per thousand.

The same drawings answer "where did this file come from" for a
file found on disk, no flow file needed: `gb lineage shot.rsf`
lists its ancestors from the sidecars, `--tree`, `--boxy`, and
`--dot` draw them, and `gbin --boxy shot.rsf` is the same thing
spelled from the tool side. A file without a sidecar contributes
its header's history lines, a file with neither is a leaf.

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

A second `gb run` runs nothing; change `j1` and `gb why sm.rsf`
answers `upstream wind will rebuild ... stage 2 (window): param j1
changed (2 -> 4)`. Running that edit is refused, correctly:
decimating 1000 samples by `j1=4` leaves 250, fewer than the
`n1=400` the stage asks to keep, and the error names the stage. The
refusal is the contract: a mistake costs a clear error, never a
corrupt output and never a stale one taken for current (`gb status`
marks `sm.rsf` stale until the flow is put right).
A flow output is packed by default, one file per target; set
`pack=False` on a task (`f.run(..., pack=False)`) or `f.pack = False`
for the flow to split it, and the binary goes to the `GB_DATAPATH`
mirror by the same rule as above. Never part of a task key: it moves
bytes, it does not change them.

Every output gets an `out.rsf.prov.json` sidecar (schema
`gabbro.prov/1`, see `docs/specs/gabbro-prov-1.md`) recording the
tool (per stage, for a pipeline), its parameters, input digests,
and timings. The header itself
carries a `# tool version params < inputs` history line per tool
(see `docs/specs/rsf-v1.md`), deterministic and clock-free, so a
bare `.rsf` that loses its sidecar still says how it was made. The
cache lives in `.gabbro/` in the directory `gb` is run from, where the
outputs go too: `-f` names a flow file elsewhere and does not change
directory, so run `gb` from the flow's own directory. `--verify hash`
rehashes everything instead of trusting stat fingerprints.

## When something refuses

The tools fail loudly and early on purpose: a truncated binary, a
window outside the input, a shape mismatch between inputs, a value
that is not what its parameter declares (`n1=10.5`, `n1=1e2`), an
output that
names an input, or a reshape that changes the element count is an
error before any output exists, not a corrupt file after. A refusal
that can only be found once the output is open (a pipe that ends
early, a header that would pass the 1 MiB cap, a side output that
cannot be created) removes the output again, so a nonzero exit never
leaves a plausible file behind. The one exception is a shell redirect
(`gbspike n1=10 > spikes.rsf`): the shell creates the file before the
tool starts, and the tool, holding only the open stream, cannot remove
it, so a refusal leaves an empty `spikes.rsf`. Naming the output
instead (`gbspike n1=10 spikes.rsf` or `out=spikes.rsf`) leaves
nothing; after a redirect, trust the exit status, not the file's
presence. A tool that writes a header refuses to append it to a file
that already holds data (`>> notes.txt`): a header cannot follow
other bytes and be read, so the file is left as it was. A file an
earlier command of the same redirect already wrote to is not the
tool's either: a failure cuts it back to what it held before the tool
wrote, and never removes it. If a tool says "run dd
first", it wants float data: `gbdd type=float < in.rsf | ...`.
