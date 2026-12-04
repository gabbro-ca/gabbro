# Where binaries go, and other details of the setup

Updated 2026-12-03 21:50 MST

This page holds what [getting started](../getting-started.md) leaves
out: where the tools put the binaries of the files they write and
what to do when one goes missing, what `make install` places, tab
completion, the test suites, the command line in full, what a
refused command leaves behind, and three details of flows. Each section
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
export GB_DATAPATH=/scratch/$USER/gabbro    # a directory of our own, gabbro's alone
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
| a pipe or a terminal | ignored | ignored | packed, always |
| named file or redirect | `y` | ignored | packed |
| named file or redirect | unset or `n` | set | header there, binary in the mirror |
| named file or redirect | unset or `n` | unset | refused, naming `GB_DATAPATH` and `pack=y` |
| named file or redirect | any, with `binary=beside` | ignored | `<name>@` next to the header, with a warning |

A pipe has nothing to name a binary by, so it packs, and a pipeline
leaves nothing behind in scratch. A shell redirect (`> out.rsf`) has
a file behind it and is treated as the named output it is.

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
  loses only bytes a flow can regenerate.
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
  is written with `pack=y`**: one self-contained file.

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
  --yes` deletes that and nothing else.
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
- in `share/doc/gabbro`, the licence texts;
- in `share/modulefiles/gabbro/<version>`, a modulefile.

Nothing needs sourcing: `PATH` is the whole environment, and `gb run`
works from any directory with any `python3`. At a site that uses
environment modules, `module use $PREFIX/share/modulefiles` and then
`module load gabbro` do the same; the module prepends `bin` to `PATH`
and nothing else, so it works beside a Madagascar module without
touching it. `make install` does not make `import gabbro` work in a
script of our own: the venv block of
[getting started](../getting-started.md#build) does that.

The CMake build installs with `cmake --install build --prefix
$HOME/.local`, which places the same files and a shared libgb beside
the archive. Its modulefile names the prefix the build was configured
with, not the one given to `--install`.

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
`hello`. If a tool says "run dd first", it wants float data:
`gbdd type=float < in.rsf | ...`.

<!-- run -->
```sh
gbdd type=int < ten.rsf | gbsmooth rect1=3 > /dev/null || echo "refused, exit $?"
```

<!-- expect -->
```text
smooth: float data only; run dd first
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

## Three details of flows

The cache, `.gabbro/`, is kept in the directory `gb` runs from, and
the outputs go there too. `-f` names a flow file elsewhere and does
not change directory, so we run `gb` from the flow's own directory.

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
