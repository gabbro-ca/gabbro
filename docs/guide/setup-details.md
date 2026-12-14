# Where binaries go, and other details of the setup

Updated 2026-12-13 23:42 MST

This page holds what [getting started](../getting-started.md) leaves
out: where the tools put the binaries of the files they write and
what to do when one goes missing, what `make install` places, tab
completion, the test suites, the command line in full, what a
refused command leaves behind, and details of flows. Each section
stands alone. To follow along, from the root of a built checkout,
with `GB_DATAPATH` set as getting started asks:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/setup && cd ~/gb-guide/setup
```

## Where binaries go

`GB_DATAPATH` is the one variable gabbro reads to place a binary, and
we set it once, in the shell's startup file:

```sh
export GB_DATAPATH=/scratch/$USER/gabbro    # a directory of our own,
                                            # gabbro's alone
# a laptop has no /scratch: export GB_DATAPATH=$HOME/gabbro-data instead
```

On a cluster, `/scratch/$USER/gabbro` (or the site's spelling of a
per-user scratch) is the choice. A laptop has no `/scratch`, and a
tool pointed there stops with `cannot create directory '/scratch'`;
any directory of our own does instead, and `$HOME/gabbro-data` is the
one these pages use. The tools make the directory, and its parents,
the first time they write to it. Madagascar's `DATAPATH` is not read,
and its root is no place for ours: a root shared with other tools or
other users puts their files in the scan of `gb orphans` (below),
under permissions we may not hold.

The variable must be set, and must be an absolute path; a trailing
slash is accepted:

<!-- run -->
```sh
env -u GB_DATAPATH gbspike n1=4 out=x.rsf || echo "refused, exit $?"
GB_DATAPATH=scratchdir gbspike n1=4 out=x.rsf || echo "refused, exit $?"
```

<!-- expect -->
```text
spike: no GB_DATAPATH for the binary: set GB_DATAPATH to a scratch directory, or pack=y for one self-contained file (binary=beside puts it beside 'x.rsf')
refused, exit 1
spike: GB_DATAPATH must be an absolute path, not 'scratchdir'
refused, exit 1
```

### Which writes use it

Where a writer puts the binary is one rule, shared by every tool, by
`rsf.create` in python, and by the flow engine:

| output | `pack=` | `GB_DATAPATH` | result |
|---|---|---|---|
| a pipe | ignored | ignored | packed, always |
| a terminal | ignored | ignored | the header alone; the binary is held back and counted |
| a device or a named pipe given by name (`out=/dev/null`) | ignored | ignored | packed; a run that fails leaves it where it is |
| named file or redirect | `y` | ignored | packed |
| named file or redirect | unset or `n` | set | header there, binary in the mirror |
| named file or redirect | unset or `n` | unset | refused, naming `GB_DATAPATH` and `pack=y` |
| named file or redirect | any, with `binary=beside` | ignored | `<name>@` next to the header, with a warning |

A pipe has nothing to name a binary by, so it packs, and a pipeline
leaves nothing behind in scratch. A shell redirect (`> out.rsf`) has
a file behind it and is treated as the named output it is.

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
writer's `held`, and an `RsfLayoutWarning` that states it. On the
input side a tool given parameters and no input, with a terminal for
its standard input, says so in one line (`window: no input is named
and the standard input is a terminal: name an rsf file or pipe one
in, or type it here`) and then reads the terminal, as a tool with a
pipe reads the pipe.

A flow output is packed by default, one file per target in the
flow's directory. `pack=False` on a task (`f.run(..., pack=False)`)
or `f.pack = False` for the whole flow splits it by the rule above,
which keeps large binaries off a home directory's quota on a cluster.
It is never part of a task key: it moves bytes, it does not change
them.

`binary=beside` is the rare escape for a header and a binary that
must lie side by side; a packed file is the better answer whenever
the two travel together, and the tool says so on stderr. The
[data model](data-model.md) ("Where the binary lives") walks the
three layouts with real files, and gives the exact path a binary gets
under `GB_DATAPATH`.

### The rules that keep data findable

- **`GB_DATAPATH` is a directory of our own, on scratch, holding
  gabbro's binaries and nothing else.** Then `du -sh` on it is our
  footprint, `gb orphans` sees only gabbro's files, and removing it
  loses only bytes a flow can regenerate, with one exception: raw
  data written split has its binary there too, and no flow makes raw
  data again (the last rule below).
- **We work in home or a project directory, never inside
  `GB_DATAPATH` or any scratch.** Scripts, flow files and headers stay
  on backed-up storage; only the large binaries go to scratch, and
  gabbro puts them there itself. A header written inside
  `GB_DATAPATH` earns a note on stderr: `spike: note: 'inside.rsf' is
  under GB_DATAPATH, where binaries live and work does not; keep
  headers and scripts in a backed-up directory`.
- **Every binary is written at a path that spells out where its header
  is**: the header's own directory, mirrored under `GB_DATAPATH`, and
  its name with `@` appended. No random names: `gbin name.rsf` shows
  the path, and `gb orphans` runs the mapping backwards.
- **A file that must travel, or still be there after a scratch purge,
  is written with `pack=y`**: one self-contained file. Raw data is
  such a file: a redirect with `GB_DATAPATH` set writes it split, its
  binary on scratch, and nothing regenerates it once a purge takes
  that binary. We write raw data with `pack=y`, or keep it where
  nothing is purged.

A flow whose raw data lost its binary still passes while the tasks
that read it are up to date, since nothing needs the raw data then:
`gb plan`, `gb run` and `gb status` say what they said before, and
add one line on stderr that names the inputs and begins
`note: the binary of 2 raw input(s) is gone`. It means that those
tasks cannot be rebuilt. Once one of them would run (its parameters,
its tool or its output changed), `gb plan` and `gb run` stop before
anything runs, naming the task, the header and its binary, and the
outputs already made stay as they are until the raw data is fetched
again or the binary is put back.

`GB_DATAPATH` should be a directory no other user can write to. A
binary is created by its own name and never through a symbolic link:
one found at the binary's path, or in place of a directory of the
mirror, is refused by name (`cannot create binary '...': it is a
symbolic link, and a binary is never written through one`), and
nothing is written.

### Where are my binaries, and what is orphaned

When things are out of whack, three commands answer three questions,
and none of them needs a flow file:

- `gbin x.rsf` says where one file's binary is (`in=`).
- `gb orphans` walks `GB_DATAPATH`, inverts every binary to the
  header it belongs to, and lists the ones whose header is gone or
  now points elsewhere, with sizes. `gb orphans --remove` first reads
  every header under the current directory for its `in=`, keeps any
  binary one of them names (a header moved to another directory still
  reads its binary), and lists what would go; `gb orphans --remove
  --yes` deletes that and nothing else. A binary it cannot delete (in
  a directory we cannot write) is named on stderr and counted in the
  last line, the rest are still deleted, and it exits 1, with `--json`
  or without; it exits 0 when every one is deleted. One already gone
  when its turn comes (a second `gb orphans` or a `gb clean` since the
  scan) is counted as deleted.
- After a project is moved (`mv proj proj_moved`) its headers still
  read their binaries, and `gb orphans --remove` keeps those only if
  it reads the headers: it reads the ones under the current directory
  and no others. We run it from a directory that holds the moved
  project, or name the project with `--read DIR`, once per directory,
  as in `gb orphans --remove --read ~/proj_moved`. The listing names
  every directory it read, and where it lists a binary to go it says
  that a header moved outside them still needs its binary.
- `gb orphans --headers DIR` asks the reverse question, the one a
  scratch purge raises: it walks `DIR` for split headers and lists
  those whose binary is missing, ignores packed files, and exits 1 if
  it finds any, 0 if it finds none. It needs no `GB_DATAPATH` and
  removes nothing; a header it lists is regenerated by its flow, or by
  hand if it was made at the prompt. Raw data it lists has nothing to
  be regenerated from, and is fetched again from where it came.
- `gb lineage x.rsf` says how a file was made, from its provenance
  sidecars ([provenance](provenance.md)).

## Installing for every shell

```sh
make install PREFIX=$HOME/.local
```

This places, under the prefix:

- in `bin`, `gb` and a link per tool;
- in `lib/gabbro/python`, the python package, where `gb` looks for it
  on its own;
- in `share/bash-completion/completions/gb`, the bash completion;
- in `include/gb` and `lib`, the libgb headers and archive, for a C
  program of our own;
- in `share/doc/gabbro`, the licence texts, with the licence and
  notice of each vendored or ported work under `third_party`;
- in `share/modulefiles/gabbro/<version>`, a modulefile.

Nothing needs sourcing: `PATH` is the whole environment, and `gb run`
works from any directory with any `python3`. At a site that uses
environment modules, `module use $PREFIX/share/modulefiles` and then
`module load gabbro` do the same; the module prepends `bin` to `PATH`
and nothing else, so it works beside a Madagascar module without
touching it. `make install` does not make `import gabbro` work in a
script of our own: the venv block of
[getting started](../getting-started.md#build) does that.

An install over an older one takes away the link of a tool removed
or renamed since, and leaves alone a link to any other launcher.
`make uninstall PREFIX=$HOME/.local` (the same `PREFIX` and `DESTDIR`
as the install) takes out what the install placed and nothing else:
`gb` and every link to it, `lib/gabbro`, the completion file
`share/bash-completion/completions/gb`, this version's modulefile,
`include/gb`, `lib/libgb.a` and `share/doc/gabbro`.

The CMake build installs with `cmake --install build --prefix
$HOME/.local`, which places the same files but the archive
`lib/libgb.a`, placed only when the configure is given
`-DGB_INSTALL_STATIC=ON` (or `-DGB_SHARED=OFF`); the cmake install also
places the shared libgb in `lib` (`libgb.so` with its versioned names,
or `libgb.dylib` on macOS), which nothing in the install uses: a C program of our own
linked with `-lgb` against a cmake install takes it, before the
archive where both are there, and needs it found when it runs, where against a make install
it takes the archive. `-DGB_INSTALL_PYTHON=OFF` leaves out
`lib/gabbro`, for a packager that installs the python package on its
own; `gb` then runs a `python3` that imports that one. After a cmake install,
`xargs rm -f < build/install_manifest.txt` takes it out again.

## Tab completion

In bash, from the checkout's root:

```sh
source completions/gb.bash
```

After `make install` the file is
`$PREFIX/share/bash-completion/completions/gb`, and we source that one
from the shell's startup file. In zsh it needs bash's `complete`
first, which two lines give, the first only if the startup file does
not already run it:

```sh
autoload -U +X compinit && compinit
autoload -U +X bashcompinit && bashcompinit
source completions/gb.bash
```

## The test suites

`make test` is the C and shell suite, and needs nothing but the
build. `make check` is a contributor's step, not a user's: it runs
`make test` and then every python suite (the numpy reference suite,
the wrappers, the examples, the format crosscheck, and the flow
engine's suites), each also a target of its own. It needs the venv of
getting started with two extras more,
`python3 -m pip install -e ".[test,zarr,plot]"`, and it takes far
longer than `make test`. The python suites are plain runners that
print a summary and exit nonzero on a failure; pytest collects nothing
from them. [CONTRIBUTING.md](../../CONTRIBUTING.md) (section 4) has
the rest.

## The command line in full

Getting started gives the two spellings, the positionals and the `-`.
The fine points:

- With the input named by `-i` or `input=`, the one positional is the
  output (`gbwindow n1=400 -i in.rsf out.rsf`); with two, the last is.
  A positional that no input reads, beside an output an option names
  (`gbscale a.rsf out=o.rsf b.rsf`), does not stop the tool: the
  option's output is written as before, and one line on stderr names
  the file that is not read (`scale: 'b.rsf' is not read: the output
  is named by out=, and scale reads one input`).
- The tools that take several inputs read the file `-i` names first,
  when there is one, then their positionals; their output is the
  redirect or `-o`. The three tools that print a report (`in`, `attr`,
  `disfil`) take inputs only as well: `in` reports on every file
  named, `attr` and `disfil` on one, and a second is refused (`attr:
  expected one input, got 2: a report is of one file, and output=
  names where it is written`). The report is text on stdout, or in
  the file `-o`, `output=` or `out=` names.
- `gbwindow --help` (or `-h`, or `help=y`) prints on stdout exactly
  what `gb doc window` prints, at exit 0. A bare `gbwindow` typed at a
  terminal is taken for the same question and answered with the short
  usage (the summary, the usage lines, the description and the
  inputs) on stderr, at exit 1. The launcher answers the same two
  ways: `gb help` (or `gb --help`, `gb -h`) prints its usage, the
  verbs, on stdout at exit 0, and a bare `gb` prints it on stderr at
  exit 1.
- `gb find` reads all its words as one pattern, a case-insensitive
  extended regular expression (`gb find 'agc|gain'` finds either), and
  lists a tool whose name matches before one whose summary,
  parameters or description do; a parameter that matched prints its
  row, and a description the line that matched. When nothing matches
  it says so, and where the programs gabbro does not have are listed.
- Unknown parameters are refused at parse time, not bound and
  misread. `put` and `math` accept keys they do not declare, because
  setting header keys and binding file variables is their business.
- A parameter given twice is refused, in either spelling (`n1=2 ...
  n1=3`, `-i a.rsf input=b.rsf`), naming both values: a repeat is a
  typo more often than an override.
- Numbers are strict on the way in and complete on the way out. An
  integer parameter takes digits only: `n1=1e2` and `n1=100.0` are
  refused. A float parameter takes what we type (`d1=1`, `d1=0.001`,
  `d1=1e-3` all work) and the header gets the value spelled out in
  full. Nothing gabbro writes or shows uses exponent notation: a
  header holds `0.0000001`, never `1e-07`, with every digit that names
  the value, and `gbin`, `gbattr` and `gbdisfil` show the same digits.
  Files written by Madagascar with `1e-07` in them read fine.

<!-- run -->
```sh
gbspike n1=1000 n2=10 pack=y > spikes.rsf
gbwindow j1x=2 spikes.rsf out.rsf || echo "refused, exit $?"
gbwindow n1=2 n1=3 spikes.rsf out.rsf || echo "refused, exit $?"
gbwindow n1=1e2 spikes.rsf out.rsf || echo "refused, exit $?"
gbput d1=1e-7 < spikes.rsf | gbin | grep -o 'd1=[0-9.]*'
```

<!-- expect -->
```text
window: no option named 'j1x'. try --help
refused, exit 1
window: n1= is given twice, as 2 and as 3; say it once
refused, exit 1
window: n1=1e2 is not an integer: an int parameter takes digits only
refused, exit 1
d1=0.0000001
```

[Where the tools differ](../m8r-differences.md) lists the other ways
the tools are stricter than their Madagascar counterparts.

## When a tool refuses

The tools fail loudly and early: a truncated binary, a window outside
the input, a shape mismatch between inputs, a value that is not what
its parameter declares (`n1=10.5`, `n1=1e2`), an output that names an
input, or a reshape that changes the element count is an error before
any output exists, not a corrupt file after. A refusal that can only
be found once the output is open (a pipe that ends early, a header
that would pass the 1 MiB cap, a side output that cannot be created)
removes the output again, so a nonzero exit never leaves a plausible
file behind.

The one exception is a shell redirect: the shell creates the file
before the tool starts, and the tool, holding only the open stream,
cannot remove it, so a refusal leaves an empty file. Naming the
output instead (a second positional, or `out=`) leaves nothing:

<!-- run -->
```sh
gbspike n1=10 pack=y > ten.rsf
gbwindow f1=20 < ten.rsf > redirected.rsf || echo "refused, exit $?"
test -s redirected.rsf || echo "redirected.rsf is empty"
gbwindow f1=20 < ten.rsf out=named.rsf || echo "refused, exit $?"
test -e named.rsf || echo "no named.rsf"
```

<!-- expect -->
```text
window: f1=20 outside the axis of 10
refused, exit 1
redirected.rsf is empty
window: f1=20 outside the axis of 10
refused, exit 1
no named.rsf
```

After a redirect, we trust the exit status, not the file's presence.
A tool that writes a header refuses to append it to a file that
already holds data (`>>`): a header cannot follow other bytes and be
read, so the file is left as it was. A file an earlier command of the
same redirect already wrote to is not the tool's either: a failure
cuts it back to what it held before the tool wrote, and never removes
it.

<!-- run -->
```sh
echo hello > notes.txt
gbspike n1=10 pack=y >> notes.txt || echo "refused, exit $?"
cat notes.txt
```
<!-- expect: which already holds data; a header cannot follow it: write to a new name -->
<!-- expect: refused, exit 1 -->
<!-- expect: hello -->

The tool names the file and says it `already holds data; a header
cannot follow it: write to a new name`, and `notes.txt` still holds
`hello`. If a tool says "run dd first", it wants float data, or
double where it names it: `gbdd type=float < in.rsf | ...`.

<!-- run -->
```sh
gbdd type=int < ten.rsf | gbsmooth rect1=3 > /dev/null ||
    echo "refused, exit $?"
```

<!-- expect -->
```text
smooth: float or double data only; run dd first
refused, exit 1
```

In a flow, a refusal names the task and the stage, and the target is
not written. Decimating 1000 samples by `j1=4` leaves 250, fewer than
the `n1=400` this stage asks to keep:

<!-- run -->
```sh
mkdir -p refused && cd refused
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    f.run('wind.rsf', pipeline=[T.spike(n1=1000, n2=100),
                                T.window(n1=400, j1=4)])
```

<!-- run -->
```sh
gb run --jobs 1 || echo "refused, exit $?"
test -e wind.rsf || echo "no wind.rsf"
cd ..
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
error: task wind: stage 2 (window) exited 1: window: n1=400 wants more than the axis holds
refused, exit 1
no wind.rsf
```

A mistake costs a clear error, never a corrupt output and never a
stale one taken for current: `gb status` marks the task stale until
the flow is put right.

## Details of flows

The cache, `.gabbro/`, is kept in the directory `gb` runs from, and
the outputs go there too. `-f` names a flow file elsewhere and does
not change directory, so we run `gb` from the flow's own directory.

A plain task, `f.add(Task(name=..., tool='window', ...))` with no
`action`, is resolved and checked as an `f.run` stage is. A file a
task writes through a parameter (`winselect keepout=idx.rsf`,
`convert hdr=hdr.rsf`) needs no declaring: a task that lists it in
`inputs=` runs after the task whose parameter names it, and reruns
when the file changes. An input that is missing and that no task
makes (a misspelt name) stops `gb plan` and `gb run` before anything
runs, naming the task and the file, and so does a header that no task
makes whose binary is gone (raw data written split, after a scratch
purge) once a task that reads it would run.

`gb plan --tree` carries the rebuild cause on every line, and is
always the exact wiring. `--dot` writes a graphviz digraph on stdout
(`gb plan --dot | dot -Tsvg`). `--boxy` draws layered boxes, one row
per depth of the graph, with the edges where there is room; a layer
wider than the terminal wraps and keeps a plain arrow. All three only
print: `gb plan` never writes a file. `gb lineage` and `gbin --tree`
(or `--boxy`, `--dot`) draw a file's ancestry the same way, from its
sidecars, with no flow file ([provenance](provenance.md)).

A flow imports its own helper modules from the directory of the flow
file, which `gb` puts last on python's path: after the standard
library and everything installed, so a file lying in a data directory
(`numpy.py`, a `gabbro/` folder) is never run in place of the real
one, and a helper should not take the name of an installed module.
