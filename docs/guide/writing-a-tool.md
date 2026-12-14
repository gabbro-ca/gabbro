# Writing a tool of our own

Updated 2026-12-13 21:41 MST

[Tutorial 4](../tutorials/04-first-tool.md) adds a tool the way a
contribution is added, with every gate the project runs. This page
covers what it leaves out: the shortest path to a tool for our own
use, how to take a tool out of the tree again, how to keep it in a
directory of our own, a second input or output, a tool whose work is
done in python, what a merge asks for on top, and where the
clean-room rule is for a reader who uses Madagascar. It needs a built
checkout and a C compiler, and it assumes tutorial 4 has been read
once: the listing there is the template, and only what differs is
explained here. The calls a tool is written with are in
[the tool layer](../api/cli.md).

Every block marked as run is executed by
`tests/docs/run_tutorials.py` in a throwaway copy of the checkout, and
every output shown is pasted from a real run.

<!-- session: tree-copy -->

## The shortest path

A tool for our own use is two files and two commands: a `tool.toml`,
a `main.c`, `scripts/codegen.py`, and `make`. The `python3` that runs
the scripts is 3.11 or newer, as the package asks; with an older one
`codegen.py` stops at `ModuleNotFoundError: No module named
'tomllib'`. We start at the root of a built checkout:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export CHECKOUT="$PWD"                  # the built checkout, for later
```

Our tool is `onset`: for each trace, the time at which it first
reaches a fraction of its largest magnitude. It differs from tutorial
4's `runsum` in two ways that most tools of our own will share: it
checks a parameter, and its output has another shape than its input,
one number per trace.

The `tool.toml` is needed even for a tool nobody else will see.
`codegen.py` refuses one that has no `usage`, no `description`, no
`[[input]]` block or no `[[example]]` block, and names what is
missing; the `[[param]]` blocks are the only part that may be left
out. It also refuses a `description` of more than 4095 characters,
the longest string literal C99 guarantees and so the longest the
generated `src/cli/tools.c` can carry on every compiler, and names
the tool and its length. We save this as `tools/onset/tool.toml`:

<!-- file: tools/onset/tool.toml -->
```toml
name    = "onset"
summary = "Where each trace first reaches a fraction of its peak."

usage = [
    "{gb}onset [frac=0.5] in.rsf out.rsf",
    "{gb}onset frac=0.1 < in.rsf > out.rsf",
]

description = """
One number per trace: the axis-1 coordinate of the first sample
whose magnitude is at least frac= times the largest magnitude of
its trace. Axis 1 stays in the header with one sample on it, and
every axis above it is unchanged. A trace of zeros gives its first
coordinate, and a trace with no number in it gives nan. Traces
stream through one at a time. Float data only; run dd first for
anything else.
"""

[[input]]
name   = "in.rsf"
count  = "one"
format = "float"
doc    = "the traces along axis 1; stdin when no file is named"

[[example]]
title   = "A spike at the third sample, four milliseconds apart"
cmd     = "{gb}spike n1=5 d1=0.004 k1=3 | {gb}onset | {gb}disfil"
expect  = "0:         0.008"

[[param]]
name    = "frac"
type    = "float"
default = "0.5"
doc     = "the fraction of the trace's largest magnitude to reach, above 0 and at most 1"
```

and this as `tools/onset/main.c`:

<!-- file: tools/onset/main.c -->
```c
/* the onset tool: where each trace first reaches a fraction of its peak. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_onset(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in    = NULL;
    gb_file  *out   = NULL;
    float    *trace = NULL;
    gb_axis   ax;
    double    frac, peak;
    float     pick;
    int       n1, i1;
    int64_t   ntr, i2;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("onset"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("onset", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("onset"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("onset %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("onset"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    /* everything that can be refused is refused before the output opens */
    frac = gbcli_float(&a, "frac", 0.5);
    if (!(frac > 0.0 && frac <= 1.0)) {
        fprintf(stderr, "onset: frac=%g must be above 0 and at most 1\n", frac);
        rc = 1;
        goto done;
    }

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("onset", &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        gb_refuse_type("onset", in, NULL, "float data only");
        rc = 1;
        goto done;
    }

    ax  = gb_axis_get(in, 1);                   /* n, d, o, label, unit */
    n1  = ax.n;
    ntr = gb_leftsize(in, 1);
    if (n1 < 1) {
        fprintf(stderr, "onset: axis 1 holds no samples\n");
        rc = 1;
        goto done;
    }
    trace = malloc((size_t)n1 * sizeof *trace);
    if (trace == NULL) {
        fprintf(stderr, "onset: out of memory\n");
        rc = 1;
        goto done;
    }

    /* the output is the input's header with one sample on axis 1: the
     * copy first, then the one axis that differs. */
    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("onset", &e); goto done; }
    ax.n = 1;
    if (gbcli_stamp(out, gb_tool_find("onset"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0 ||
        gb_axis_set(out, 1, ax, &e) != 0) {
        rc = gbcli_fail("onset", &e);
        goto done;
    }

    for (i2 = 0; i2 < ntr; i2++) {              /* slow: one trace each */
        got = gb_read_floats(in, trace, (size_t)n1, &e);
        if (got < 0) { rc = gbcli_fail("onset", &e); goto done; }
        if (got < n1) {
            fprintf(stderr, "onset: the input ended early\n");
            rc = 1;
            goto done;
        }
        peak = 0.0;
        for (i1 = 0; i1 < n1; i1++) {           /* fast: along axis 1 */
            if (fabs(trace[i1]) > peak) peak = fabs(trace[i1]);
        }
        for (i1 = 0; i1 < n1; i1++) {
            if (fabs(trace[i1]) >= frac * peak) break;
        }
        pick = (i1 < n1) ? (float)(ax.o + i1 * ax.d) : (float)NAN;
        if (gb_write_floats(out, &pick, 1, &e) < 0) {
            rc = gbcli_fail("onset", &e);
            goto done;
        }
    }

done:
    free(trace);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("onset", &e);
    gbcli_free(&a);
    return rc;
}
```

Three things here are not in `runsum`:

- **The parameter is checked before anything opens.**
  `gbcli_float(&a, "frac", 0.5)` returns the value given, or its last
  argument when `frac=` is absent. That argument is the default the
  tool computes with; the `default` in `tool.toml` is the one the
  manual prints. The two are written separately, and
  `make checkdefaults` holds the `default` to the argument: it fails
  when they differ. A value that is not a number never reaches this
  line:
  `gbcli_parse` has refused it already.
- **The axis is read whole.** `gb_axis_get(in, 1)` gives the count,
  the sampling, the origin, the label and the unit, so the pick is the
  coordinate $o_1 + i_1 d_1$ and not an index.
- **The output's shape is set after the copy.** `gb_copy_meta` carries
  every axis, the element format and the free keys across;
  `gb_axis_set` then replaces axis 1 with the same axis holding one
  sample. A tool that changes a shape copies first and then states
  what differs.

We generate and build, and try it on a spike at the third of five
samples, four milliseconds apart:

<!-- run -->
```sh
python3 scripts/codegen.py
make -s -j4
gbspike n1=5 d1=0.004 k1=3 | gbonset | gbdisfil
```

<!-- output -->
```text
wrote src/cli/tools.c
wrote src/cli/tools_decl.h
wrote src/cli/tools.mk
wrote src/cli/tools.cmake
wrote docs/tools/index.md
wrote python/gabbro/tools/__init__.py
wrote completions/gb.bash
wrote docs/tools/tools.json
wrote docs/tools/onset.md
   0:         0.008
```
<!-- expect: wrote docs/tools/onset.md -->
<!-- expect: 0:         0.008 -->

The header of the output shows the new shape, one sample on axis 1
and the trace axis as it was:

<!-- run -->
```sh
gbspike n1=5 d1=0.004 k1=3 n2=3 | gbonset | gbin
```

<!-- expect -->
```text
in:
    in="stdin"
    esize=4 type=float form=native
    n1=1           d1=0.004       o1=0          label1="Time" unit1="s"
    n2=3           d2=0.1         o2=0          label2="Distance" unit2="km"
	3 elements 12 bytes
```

That is a working tool, with its `--help`, its page in `docs/tools/`,
its `--describe` and its wrapper for a flow (`T.onset(frac=0.25)`),
all generated. The refusals of the parser came with it:

<!-- run: refuses -->
```sh
gbspike n1=5 | gbonset frac=half
```

<!-- expect -->
```text
onset: frac=half is not a number
```

The refusal of a type the tool does not take is ours, and it is the
line every tool prints: `gb_refuse_type` (`src/cli/gbutil.h`) ends it
by the type the file holds, so int data is told to run dd first and
complex data, of which `gbdd type=float` would keep only the real
part, is not:

<!-- run: refuses -->
```sh
gbspike n1=4 | gbfft1 | gbonset
```

<!-- expect -->
```text
onset: float data only; complex data is not taken, and gbdd type=float would keep only the real part
```

What we did not do, and a tool for our own use does not need: the
header stamp (`scripts/stamp_headers.py`), `codegen.py --check`, the
documentation check, `make test`, a reference test, the smoke lines.
All of them are what a merge asks for, listed further down. One of
them is worth keeping because it is one line, the run of the examples
the manual prints:

<!-- run -->
```sh
python3 scripts/test_examples.py --build build-make --tool onset
```

<!-- expect -->
```text
examples: 1 run, 0 failed
```

## Taking a tool out of the tree again

The two commands changed more than the two files we wrote:

<!-- run -->
```sh
git status --short src python completions docs/tools tools
```

<!-- expect -->
```text
 M completions/gb.bash
 M docs/tools/index.md
 M docs/tools/tools.json
 M python/gabbro/tools/__init__.py
 M src/cli/tools.c
 M src/cli/tools.cmake
 M src/cli/tools.mk
 M src/cli/tools_decl.h
?? docs/tools/onset.md
?? tools/onset/
```

The eight modified files are the lists every tool is in, so a tool of
our own in the tree is a standing local change to files that each new
tool upstream rewrites as well. It also fails the project's own check
of its pages: `make tutorials`, and `make check` with it, run this
page and tutorial 4 in a copy of the working tree, and with `onset`
(or `runsum`) already there the copy's `codegen.py` has nothing to
write and the block that shows `wrote docs/tools/onset.md` fails.

So a tool leaves the tree when we are done trying it. We move its
folder to a directory of our own, where the next section builds it,
let `codegen.py` write the lists without it, and build:

<!-- run -->
```sh
mkdir -p ~/gb-guide/writing-a-tool/mytools/tools
mv tools/onset ~/gb-guide/writing-a-tool/mytools/tools/
python3 scripts/codegen.py
rm build-make/gbonset
make -s -j4
```

<!-- output -->
```text
removed docs/tools/onset.md
wrote src/cli/tools.c
wrote src/cli/tools_decl.h
wrote src/cli/tools.mk
wrote src/cli/tools.cmake
wrote docs/tools/index.md
wrote python/gabbro/tools/__init__.py
wrote completions/gb.bash
wrote docs/tools/tools.json
```
<!-- expect: removed docs/tools/onset.md -->

`codegen.py` removes the page of a tool whose folder is gone. The
link `build-make/gbonset` is ours to remove: `make` made it and does
not take it away, and left behind it answers `gb: no tool named
'onset': gbonset is a stale link, or a tool tree's launcher, whose
name must not begin with gb`. With `rm -r tools/onset` in place of
the first two lines, the same commands delete a tool for good.

`codegen.py` dates the header of a file it rewrites with the current
month, so its copies can differ from the committed ones in that line.
On a branch with no other tool of ours in those lists, git gives the
committed files back as they were, and nothing git reports names the
tool any more:

<!-- run -->
```sh
git checkout -- src python completions docs/tools
git status --short src python completions docs/tools tools |
    grep -c onset || true
```

<!-- expect -->
```text
0
```

## A tool kept outside the checkout

The folder we moved is now a tree of our own, with the layout of the
checkout: `mytools/tools/onset/tool.toml` and `main.c`. `codegen.py`
generates for such a tree with `--root`, and three flags beside it
say whose the tree is:

<!-- run -->
```sh
cd ~/gb-guide/writing-a-tool
python3 "$CHECKOUT/scripts/codegen.py" --root mytools \
    --institution 'Example Geophysics, Anytown' \
    --holder 'Example Geophysics' --license MIT
```

<!-- expect -->
```text
wrote src/cli/tools.c
wrote src/cli/tools_decl.h
wrote src/cli/tools.mk
wrote src/cli/tools.cmake
wrote docs/tools/index.md
wrote docs/tools/onset.md
```

The files are written under `mytools/`, and the checkout is not
touched. The registry `mytools/src/cli/tools.c` holds our tools only,
with the same universal options as every tool. Each generated file
opens with a header that says who wrote it and where, who holds its
copyright, and under which license:

<!-- run -->
```sh
sed -n '3,9p' mytools/src/cli/tools.c
```

<!-- output -->
```text
 * Written by A Contributor, Example Geophysics,
 * Anytown, December 2026.
 *
 * Copyright 2026 Example Geophysics
 *
 * SPDX-License-Identifier: MIT
 * SPDX-FileCopyrightText: 2026 Example Geophysics
```
<!-- expect: Written by A Contributor, Example Geophysics, -->
<!-- expect: SPDX-License-Identifier: MIT -->

The author is git's `user.name`; with none set the run stops and asks
for `--author NAME`, and a file already written keeps the author it
names. `--institution`, `--holder` and `--license` (an SPDX
expression) state the rest, and `--institution ''` gives a header
that names no institution: `Written by A Contributor, December 2026.`
The three are given on every run, with `--check` as well. Left out,
each is the project's own (Center for Wave Phenomena, Colorado School
of Mines; The gabbro authors; Apache-2.0), which is what the
project's sibling repositories carry, so a tree generated with values
of its own and then checked without them is reported as stale.
`scripts/stamp_headers.py --root` takes the same three flags for the
files we write by hand in such a tree.

One of these files is not ours alone. The registry holds the tables
of our tools, and around them the universal options and the two
lookups that `codegen.py` writes into every registry, which are
gabbro's whichever tree they are written for. Its header states our
holder and our license, so a second notice closes it, which says
which part is gabbro's and that this part remains under Apache-2.0:

<!-- run -->
```sh
sed -n '13,19p' mytools/src/cli/tools.c
```

<!-- output -->
```text
 *
 * the universal options and the code around the tools' tables (the
 * layout of the registry, gb_tool_find and gb_param_find) are from
 * gabbro, written into every registry by its scripts/codegen.py,
 * and are under gabbro's license whatever the lines above state:
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
```
<!-- expect: gb_tool_find and gb_param_find) are from -->
<!-- expect: SPDX-License-Identifier: Apache-2.0 -->

The notice is written in the registry only, and only when the holder
or the license is not the project's: where both are the project's,
the header already states them for the whole file. Its last two lines
are SPDX lines like the two of the header, so a program that reads
the file finds both licenses and both holders, and a tree that is
checked with `reuse lint` keeps `LICENSES/Apache-2.0.txt` beside the
text of its own license.

A tool whose name a tool of the checkout already has is refused
(`sibling tool 'onset' collides with the core registry tool of the
same name`), which is why `onset` left the tree first.

No make target builds such a tree; three compiler calls do. We
compile the registry and the tool against the checkout's headers, and
link them with the checkout's library and with every object of its
`src/cli` but its own registry, `tools.o`:

<!-- run -->
```sh
inc="-I$CHECKOUT/src/libgb/include -I$CHECKOUT/src/libgb -I$CHECKOUT/src/cli"
def='-DGB_NAME="gabbro" -DGB_CLI_PREFIX="gb"'
core=$(ls "$CHECKOUT"/build-make/src/cli/*.o | grep -v '/tools\.o$')
mkdir -p mytools/build mytools/bin
cc -std=c99 -O2 $inc $def -c mytools/src/cli/tools.c    -o mytools/build/tools.o
cc -std=c99 -O2 $inc $def -c mytools/tools/onset/main.c -o mytools/build/onset.o
cc $core mytools/build/tools.o mytools/build/onset.o \
   "$CHECKOUT/build-make/libgb.a" -lm -o mytools/bin/mytools
ln -sf mytools mytools/bin/gbonset
```

The two definitions are the `name` and the `cli_prefix` of the
checkout's `meta/project.toml`, which its Makefile passes to every
tool in the same way. `mytools/bin/mytools` is a launcher of our own,
and `gbonset` a link to it, as `gbwindow` is a link to `gb`. Its name
must not begin with `gb`: a launcher named `gbmine` reads its own name
as a tool called `mine`, and answers whatever it is asked with `gb: no
tool named 'mine': gbmine is a stale link, or a tool tree's launcher,
whose name must not begin with gb`. With its directory on `PATH`, our
tool runs beside the others:

<!-- run -->
```sh
export PATH="$PWD/mytools/bin:$PATH"
mytools list
gbspike n1=5 d1=0.004 k1=3 | gbonset frac=1 | gbdisfil
python3 "$CHECKOUT/scripts/test_examples.py" --root mytools --build mytools/bin
```

<!-- expect -->
```text
gbonset  Where each trace first reaches a fraction of its peak.
   0:         0.008
examples: 1 run, 0 failed
```

What such a tree has, and what it does not:

- `gb list`, `gb doc` and `gb find` know the checkout's tools only.
  Ours answer through their own launcher: `mytools list`,
  `mytools doc onset`, `gbonset --help`.
- The manual page is written, as `mytools/docs/tools/onset.md`.
- No python wrapper and no shell completion are generated, so a flow
  has no `T.onset`.
- The launcher holds the checkout's objects as they were when we
  linked it. After the checkout is rebuilt, we run the three compiler
  calls again.

A flow can still use the tool, as a stage written as a bare tuple:
the engine finds `gbonset` on `PATH` and checks the stage against its
`--describe` when the flow is planned.

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    f.run('pick.rsf', pipeline=[T.spike(n1=5, d1=0.004, k1=3),
                                ('onset', {'frac': 0.25})])
```

<!-- run -->
```sh
gb run --jobs 1
gbdisfil pick.rsf
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
   0:         0.008
```

## A second input, a second output

Every tool has one main output, and `tool.toml` has no block for a
second one: `codegen.py` refuses `[[output]]` as an unknown key. A
side file, read or written, is named by a string parameter.

**A second output** is in `tools/eventmask` (manual:
[eventmask](../tools/eventmask.md)), whose `maskout=` writes the mask
it applied. Its `tool.toml` declares the parameter, and says with
`file = "out"` that it names a file the tool writes:

```toml
[[param]]
name = "maskout"
type = "string"
file = "out"
file = "out"
doc  = "where to write the masks: float, n1 = samples, n2 = windows"
```

In `tools/eventmask/main.c` the name is settled where the parameters
are read, before the main output opens, so that a refusal leaves
nothing behind:

```c
    if (gbcli_output_named(&a, "maskout", &mpath, &e) != 0) {
        rc = gbcli_fail("eventmask", &e);
        goto done;
    }
```

`mpath` is null when `maskout=` was not given. Later, after the main
output is opened and stamped, the side file is a second handle with
its own history line and its own axes, and it is discarded with the
main output when anything fails:

```c
        mout = gb_open_write(mpath, &e);
        if (mout == NULL) { rc = gbcli_fail("eventmask", &e); goto done; }
        if (gbcli_stamp(mout, gb_tool_find("eventmask"), &a, 1, &e) != 0 ||
            gb_axis_set(mout, 1, ax1, &e) != 0 ||
            gb_axis_set(mout, 2, axw, &e) != 0) {
```

```c
    if (rc != 0) { gb_discard(out); gb_discard(mout); }
    gb_close(mout, &e);
```

The side file follows `pack=` and `GB_DATAPATH` as the main output
does, and a name that is also an input or the main output is refused,
by `gbcli_parse` from the `file` key and again by
`gbcli_output_named`:

<!-- run -->
```sh
gbspike n1=8 k1=4 pack=y > in.rsf
gbeventmask len=0 pct=25 ramp=0 maskout=m.rsf in.rsf out.rsf
gbdisfil m.rsf
```

<!-- expect -->
```text
   0:             1            1            1            0            1
   5:             1            1            1
```

<!-- run: refuses -->
```sh
gbeventmask len=0 pct=25 ramp=0 maskout=in.rsf in.rsf out2.rsf
```

<!-- expect -->
```text
eventmask: maskout='in.rsf' is also an input or the output; a tool cannot read and overwrite one file, or write one file twice. write to another name, then mv
```

**A second input named by a parameter** is in `tools/pwd` (manual:
[pwd](../tools/pwd.md)), whose `dip=` names a file of slopes. Its
`tool.toml` declares it twice, as an input for the manual and as the
string parameter the parser accepts, which says with `file = "in"`
that it names a file the tool reads:

```toml
[[input]]
name   = "dip=dip.rsf"
count  = "one or none"
format = "float"
doc    = "grid slope in samples per trace, the input's exact shape and axes; or give one p="

[[param]]
name = "dip"
type = "string"
file = "in"
file = "in"
default = "none"
doc  = "a dip file: grid slope per sample, the input's exact shape and axes"
```

and `tools/pwd/main.c` opens it as any input is opened, with the
parameter's value as the path, then checks its format and shape
against the first input before reading it:

```c
        df = gb_open_read(gbcli_str(&a, "dip", NULL), &e);
        if (df == NULL) { rc = gbcli_fail("pwd", &e); goto done; }
```

With `file = "in"` no call can name the dip file as its output and
empty it while `pwd` reads it: the command line refuses the call as
it does one whose output is its positional input. A python-backed
tool gets the same from the table `scripts/codegen.py` writes for it
(`python/gabbro/fileparams.py`), once its `main` hands
`cliargs.parse_args` its name with `tool=`.

With `file = "in"` no call can name the dip file as its output and
empty it while `pwd` reads it: the command line refuses the call as
it does one whose output is its positional input. A python-backed
tool gets the same from the table `scripts/codegen.py` writes for it
(`python/gabbro/fileparams.py`), once its `main` hands
`cliargs.parse_args` its name with `tool=`.

**A second input on the command line** is in `tools/correlate`
(manual: [correlate](../tools/correlate.md)), called as `gbcorrelate
a.rsf b.rsf out.rsf`. Its `tool.toml` has two `[[input]]` blocks, and
its `main.c` takes the files by position: `gbcli_input(&a, 1)` is the
second input, `gbcli_open_output(&a, 2, &e)` looks for the output at
the third position, and the 2 in its `gbcli_stamp` names both inputs
in the history line.

In a flow, a file a tool reads through a parameter is still listed in
the task's `inputs=`
([getting started](../getting-started.md), "A first flow").

## A tool whose work is done in python

A tool can hand its work to the python package. `CONTRIBUTING.md`
sect. 3 names the pattern, `velbody`
(manual: [velbody](../tools/velbody.md)). Such a tool is five things,
and we point at each without writing one:

1. `tools/velbody/tool.toml`, as for any tool.
2. `tools/velbody/main.c`, whose body is one call:
   `return gbcli_python_tool("velbody", "passive.velbody", 0, argc, argv);`
   The second argument is the module under `python/gabbro`.
3. The module, `python/gabbro/passive/velbody.py`: a function `run()`
   that takes the inputs and the page's parameters as keyword
   arguments and returns the result, and `main(argv)`, the command
   line over it, written with the helpers of `gabbro.cliargs`.
4. One line in the table `PYTHON_SEAM` of
   `python/gabbro/flow/graph.py`: `'velbody': 'passive.velbody',`.
5. A block in `tests/tools/test_functions.py` that holds `run()` to
   the command line.

`make checkseam` holds the first four to one another, and the
docstring at the top of `scripts/check_seam.py` states the rule it
checks.

`velbody` reads and writes named files only, and that changes how a
flow calls it. As a stage of a `pipeline=` it is refused (`velbody:
the field is written to a named file: out=v.rsf or a second
positional`). A tool that takes named files only is a task of its
own:

<!-- run -->
```sh
mkdir -p ~/gb-guide/writing-a-tool/python-tool
cd ~/gb-guide/writing-a-tool/python-tool
```

<!-- file: flow.py -->
```python
from gabbro import tools as T
from gabbro.flow import Task, resolve


def build(f):
    v = f.run('v.rsf', pipeline=[T.math(n1=4, n2=4, n3=2, d1=1, d2=1, d3=1,
                                        result='1')])
    f.tool(resolve('velbody'))
    f.add(Task(name='w', tool='velbody', inputs=[v.output], output='w.rsf',
               params={'op': 'scale', 'x0': 1, 'y0': 1, 'rad': 1, 'fac': 2}))
```

<!-- run -->
```sh
gb run --jobs 1
gbattr want=max w.rsf
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
2 task(s) ran, 0 up to date
2
```

## What a merge asks for on top

Nothing above is enough for a pull request. The rules are in
[CONTRIBUTING.md](../../CONTRIBUTING.md), sect. 3 ("How to add a
tool") and sect. 4 ("PR checklist"), and they are not repeated here.
This is the size of the step, one line each:

- **The header.** Every source file carries the project's uniform
  header; `scripts/stamp_headers.py` writes it (sect. 4, and tutorial
  4, "Stamp the headers").
- **The provenance line.** The header's `Provenance:` line is ours to
  write, in one of the three forms of `CLEANROOM.md` sect. 3. The tool
  also needs its own line in `PROVENANCE.md`, which neither section
  names: `make checkcite` fails without it, and the line of
  `tools/clip/` there is the form for original work.
- **The generated files.** They are committed with the tool, and
  `scripts/codegen.py --check` holds them (sect. 3).
- **The reference test.** A function in
  `tests/tools/test_reference.py` that computes the same answer
  another way, analytic or numpy (sect. 3, and tutorial 4, "Hold it to
  numpy"). The suite runs whole: `--build` is its only option.
- **The smoke lines.** A few lines that can be checked by hand, in
  `src/cli/tests/tools_smoke.sh` (sect. 3).
- **The documentation check.** `scripts/check_docs.py` (sect. 3).
- **The gates, run before pushing.** `make test WERROR=1`,
  `make check`, the policy scripts and `reuse lint` (sect. 4).
  `make check` also runs `make checkcite` and `make checkseam`, which
  that list does not name. Where sect. 4 prints
  `make -j"$(nproc)"`, a Mac has no `nproc`; `make -j4` builds the
  same.
- **The sign-off.** Every commit is made with `git commit -s`
  (sect. 1, "Developer Certificate of Origin").
- **The declaration.** The checklist of sect. 4 has the line "The
  prior-Madagascar declaration above is in the PR body." The
  declaration is in sect. 2, which the next section points to.
- **A python-backed tool** adds the table line and the function test
  of the section above (sect. 3, last paragraph).

## If we use Madagascar, or have written programs for it

Whether we may contribute a tool, and what we must not do while
writing one, is a legal matter, and this page adds nothing to it and
does not restate it. The rule is in two files at the root of the
repository. Both are short, and both are to be read before a tool is
offered:

- [CLEANROOM.md](../../CLEANROOM.md), which is binding on every
  contributor: sect. 1, "Prohibited actions"; sect. 2, "Permitted
  sources of knowledge"; sect. 5, "Contributor hygiene"; and sect. 6,
  "When in doubt, stop".
- [CONTRIBUTING.md](../../CONTRIBUTING.md) sect. 2, "Prior Madagascar
  exposure", which says what a contributor who has read Madagascar
  source code in the last twelve months may contribute to, and gives
  the declaration every pull request carries.

A question the two files do not answer goes to a maintainer before
any code is written, as sect. 6 of the first asks.
