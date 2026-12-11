# Tutorial 4: write your first tool

Updated 2026-12-06 13:02 MST

In this tutorial we add a tool to the toolbox: `runsum`, a running sum
along axis 1 that starts again on every trace. We write its
`tool.toml`, the one file every piece of its documentation and
interface is generated from, then its C source, run the generator,
build, run the examples the manual promises, pass the documentation
gate, and hold the tool to an independent numpy reference. Axis
ordering appears here a second time, from the C side: the loop order
that matches axis 1 varying fastest. It takes about forty-five minutes.

The rules for a contribution are in `CONTRIBUTING.md` (sect. 3, how
to add a tool) and `CLEANROOM.md`, and both bind; this tutorial walks
through them once with a real tool. Every block marked as run below is
executed in ci by `tests/docs/run_tutorials.py`, in a throwaway copy
of the checkout so the real tree never gains the tool, and every
output shown is pasted from a real run.

<!-- session: tree-copy -->

## Before we start

We work at the root of a built checkout, on a branch of our own
(`git switch -c my-first-tool`), with the tools and the package set
up as in the other tutorials. The project's scripts, the generator
among them, need python 3.11 or newer, as the package does: the venv
of `docs/getting-started.md` has it, and an older `python3` stops
them with `ModuleNotFoundError: No module named 'tomllib'`.

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
gb list | wc -l
```

<!-- output -->
```text
90
```

That is the number of tools before ours. Yours is larger if tools
have been added since this page was written, and each count below is
then larger by as much.

The scripts this tutorial runs (`scripts/stamp_headers.py`,
`scripts/codegen.py`, `scripts/test_examples.py`,
`scripts/check_docs.py`) need python 3.11 or newer, as the package
does: they read toml with the standard library's `tomllib`. A
`python3` older than that (3.9 is the system's on macOS and on Rocky
9) stops each with one sentence that names both versions.

## Provenance first

Every file in the tree states where it came from, and a contribution
whose provenance we cannot state is not accepted (`CLEANROOM.md`
sect. 1 and 3). For `runsum` the statement is short: the algorithm is
a cumulative sum, and the time integral it approximates with
`scale=d1` is the rectangle rule of any numerical analysis text, so
the code is our own work written from that, and its header will say
`Provenance: original work.` A tool that implements a published method
says so with an `Algorithm:` line under it and cites the paper in its
`references`. We do not read another package's source to write a
tool, and we do not paste another package's documentation into its
description.

## Write the tool.toml

The `tool.toml` is where the tool's interface is declared: its
parameters, its usage lines, the prose of its manual, its examples.
The generator writes the registry from this file, the C source has
its arguments checked against that registry, and the source holds no
prose of its own. One thing is written twice. A parameter's `default`
here is the one the manual and `--describe` print; the default the
tool computes with is the last argument of the getter in the C source
(`gbcli_float(&a, "scale", 1.0)` below), and no getter reads this
file's. The two are written separately, so we keep them equal. We
save this as `tools/runsum/tool.toml`:

<!-- file: tools/runsum/tool.toml -->
```toml
name    = "runsum"
summary = "Running sum along axis 1, restarted on every trace."

usage = [
    "{gb}runsum in.rsf out.rsf",
    "{gb}runsum scale=0.004 < in.rsf > out.rsf",
]

description = """
Each output sample is scale= times the sum of the input samples
of its own trace up to and including it: a spike becomes a step,
and with scale=d1 the sum is the causal time integral by the
rectangle rule. The sum restarts at the first sample of every
trace; every axis above 1 is a trace index. Traces stream through
one at a time, so the input may be larger than memory. Float data
only; run dd first for anything else.
"""

[[input]]
name   = "in.rsf"
count  = "one"
format = "float"
doc    = "the traces along axis 1; stdin when no file is named"

[[example]]
title   = "A spike becomes a step"
cmd     = "{gb}spike n1=5 k1=2 | {gb}runsum | {gb}disfil"
expect  = "0:             0            1            1            1            1"

[[example]]
title   = "The sum restarts on every trace"
cmd     = "{gb}spike n1=3 n2=2 | {gb}runsum scale=0.5 | {gb}disfil"
expect  = "0:           0.5            1          1.5          0.5            1"

[[param]]
name    = "scale"
type    = "float"
default = "1"
doc     = "multiply every running sum by this; d1 makes it a time integral"
```

Each part has one job. `usage` writes the command prefix as `{gb}`,
which the generator expands, so the file never hardcodes it.
`description` is what `--help`, `gb doc`, and the page in `docs/tools/`
print. `[[input]]` says what the tool expects of its file, stated once
and printed everywhere. Each `[[example]]` is a command that makes its
own input and a whole line its output must contain; ci runs every one,
so the manual cannot show a command that no longer works. Each
`[[param]]` declares a name, a type, a default, and a doc of more than
one word. The file has no licence header yet; the stamp adds it below.

## Write the C source

The tool is one function, `gb_tool_runsum`, in `tools/runsum/main.c`.
It parses its arguments against the registry, answers `--describe`,
`--version`, and `--help`, validates everything it can before it opens
the output, streams the traces, and removes the output again if
anything fails after it was opened, so a nonzero exit never leaves a
plausible file behind. The first line is a comment saying what the
file is for; the stamp reads it. We save this as
`tools/runsum/main.c`:

<!-- file: tools/runsum/main.c -->
```c
/* the runsum tool: a running sum along axis 1, trace by trace. */
#include <stdio.h>
#include <stdlib.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

int gb_tool_runsum(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *in    = NULL;
    gb_file  *out   = NULL;
    float    *trace = NULL;
    double    scale, acc;
    int       n1, i1;
    int64_t   ntr, i2;
    ssize_t   got;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("runsum"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("runsum", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("runsum"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("runsum %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("runsum"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }
    scale = gbcli_float(&a, "scale", 1.0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("runsum", &e); goto done; }
    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        gb_refuse_type("runsum", in, NULL, "float data only");
        rc = 1;
        goto done;
    }

    /* axis 1 is contiguous: a trace is n1 adjacent samples, and every
     * higher axis only counts traces, so the cube is ntr traces. */
    n1  = gb_axis_get(in, 1).n;
    ntr = gb_leftsize(in, 1);
    trace = malloc((size_t)n1 * sizeof *trace);
    if (trace == NULL) {
        fprintf(stderr, "runsum: out of memory\n");
        rc = 1;
        goto done;
    }

    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("runsum", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("runsum"), &a, 1, &e) != 0 ||
        gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("runsum", &e);
        goto done;
    }

    for (i2 = 0; i2 < ntr; i2++) {              /* slow: one trace each */
        got = gb_read_floats(in, trace, (size_t)n1, &e);
        if (got < 0) { rc = gbcli_fail("runsum", &e); goto done; }
        if (got < n1) {
            fprintf(stderr, "runsum: the input ended early\n");
            rc = 1;
            goto done;
        }
        acc = 0.0;
        for (i1 = 0; i1 < n1; i1++) {           /* fast: along axis 1 */
            acc      += trace[i1];
            trace[i1] = (float)(scale * acc);
        }
        if (gb_write_floats(out, trace, (size_t)n1, &e) < 0) {
            rc = gbcli_fail("runsum", &e);
            goto done;
        }
    }

done:
    free(trace);
    gb_close(in, &e);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("runsum", &e);
    gbcli_free(&a);
    return rc;
}
```

`gbcli_stamp` writes the tool's history line into the output header,
and `gb_copy_meta` carries the input's axes, element format, and free
keys across; the tool changes values, not shape, so it has nothing
else to say about the header.

## Axis ordering from the C side

The loop nest is where the convention of tutorial 1 becomes code.
The binary holds the $n_1$ samples of the first trace, then the $n_1$
samples of the second, and so on, so for a cube of three axes the
sample at indices $(i_1, i_2, i_3)$, counted from zero, is at
element

$$k = i_1 + n_1\thinspace(i_2 + n_2\thinspace i_3).$$

Stepping $i_1$ by one steps one element; stepping $i_2$ steps $n_1$.
So the loop over axis 1 is the inner one, the one that walks adjacent
memory, and every axis above it only numbers traces: `gb_leftsize(in,
1)` is $n_2 n_3 \cdots$, the count of traces, and one call of
`gb_read_floats` for $n_1$ values reads exactly one whole trace. The
same fact is why numpy's `data[i3, i2, i1]` puts `i1` last. A tool
that nests the loops the other way round, `for (i1...) for (i2...)`
over a flat buffer indexed `i2 + n2*i1`, reads the file with the axes
swapped; it runs, and every value it writes is wrong.

## Stamp the headers

Every source file carries the project's uniform header: what the file
is for, the attribution, the copyright, and the three lines ci
checks (`SPDX-License-Identifier`, `SPDX-FileCopyrightText`,
`Provenance:`). We do not type it; the stamp writes it, taking the
purpose from the first comment line (or, for a `tool.toml`, from its
`summary`):

<!-- run -->
```sh
python3 scripts/stamp_headers.py tools/runsum/tool.toml tools/runsum/main.c
head -n 12 tools/runsum/main.c
```

<!-- REUSE-IgnoreStart -->
<!-- output -->
```text
stamped 2 of 2 files
/* the runsum tool: a running sum along axis 1, trace by trace.
 *
 * Written by A Contributor, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
/* the runsum tool: a running sum along axis 1, trace by trace. */
```
<!-- expect: stamped 2 of 2 files -->
<!-- expect:  * SPDX-License-Identifier: Apache-2.0 -->
<!-- expect:  * Provenance: original work. -->
<!-- REUSE-IgnoreEnd -->

The stamp keeps our first line below the header as the file's banner.
A python file's purpose is read from the first sentence of its
docstring instead, and a comment line above the docstring stays as
written, unless it is that same sentence, which then goes.
The attribution names us, the author of a new file, from git's
`user.name` (or `--author`), in the form the maintainer's ruling of
2026-09-04 gives every file (`scripts/gbheader.py`); a file that
already has a header keeps its author. The months are not ours to
choose: they come from git history, which is why `make headers` (the
whole tree) and the pre-commit hook keep them true. The line that is
ours to write is the last:
`Provenance: original work.`, which the stamp writes for a new file
and keeps as we leave it afterwards. For a tool derived from a paper
we would add `Algorithm:` with the citation under it.

## Generate

`scripts/codegen.py` turns every `tool.toml` into the registry the C
code parses against (`src/cli/tools.c`, `tools_decl.h`), the build
lists for make and cmake, the python wrapper, the bash completion,
and the manual page:

<!-- run -->
```sh
python3 scripts/codegen.py
python3 scripts/codegen.py --check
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
wrote docs/tools/runsum.md
ok: generated files are current (91 tools, 9 universal params).
```
<!-- expect: wrote docs/tools/runsum.md -->
<!-- expect: ok: generated files are current -->

The generated files are committed with the tool, so the build stays
a C compiler and make and nothing else; python is needed only to
change an interface. `--check` is what ci runs, and it fails if a
committed generated file differs from what the `tool.toml` files say.

## Build

We build as always, with a bounded job count (a bare `-j` can exhaust
memory). The new declarations reach every tool, so the whole tree
recompiles, a few seconds:

<!-- run -->
```sh
make -s -j4
gb list | grep runsum
gb doc runsum | sed -n '1,19p'
```

<!-- expect -->
```text
gbrunsum      Running sum along axis 1, restarted on every trace.
gbrunsum: Running sum along axis 1, restarted on every trace.

usage: gbrunsum in.rsf out.rsf
       gbrunsum scale=0.004 < in.rsf > out.rsf

Each output sample is scale= times the sum of the input samples
of its own trace up to and including it: a spike becomes a step,
and with scale=d1 the sum is the causal time integral by the
rectangle rule. The sum restarts at the first sample of every
trace; every axis above 1 is a trace index. Traces stream through
one at a time, so the input may be larger than memory. Float data
only; run dd first for anything else.

inputs:
  in.rsf  one, float: the traces along axis 1; stdin when no file is named

parameters:
  scale=1  [float] multiply every running sum by this; d1 makes it a time integral
```

The manual is the `tool.toml`, rendered; we wrote none of it twice.
`gbrunsum` is a link to the one `gb` binary, like every other tool.

## Run the examples and the documentation gate

`scripts/test_examples.py` runs each `[[example]]` in a fresh
directory with the built tools first on `PATH` and requires its
`expect` as a whole line of its output; `scripts/check_docs.py` is the
coverage gate every tool must pass:

<!-- run -->
```sh
python3 scripts/test_examples.py --build build-make --tool runsum
python3 scripts/check_docs.py
```

<!-- output -->
```text
examples: 2 run, 0 failed
ok: 91 tools documented: summary, description, usage, inputs, examples, every parameter.
```
<!-- expect: examples: 2 run, 0 failed -->
<!-- expect: tools documented: summary, description, usage, inputs, examples, every parameter. -->

A refusal is part of the interface too. Integer data is refused before
any output exists, with the hint the description promises:

<!-- run: refuses -->
```sh
gbspike n1=3 | gbdd type=int | gbrunsum
```

<!-- expect -->
```text
runsum: float data only; run dd first
```

We wrote only the first half of that line. `gb_refuse_type`
(`src/cli/gbutil.h`) prints the tool's name, the types it takes as we
gave them, and then the advice that fits the type the file holds, as
every tool in the tree does. For a complex file the advice is not
"run dd first", because `gbdd type=float` would keep only the real
part of each sample:

<!-- run: refuses -->
```sh
gbspike n1=4 | gbfft1 | gbrunsum
```

<!-- expect -->
```text
runsum: float data only; complex data is not taken, and gbdd type=float would keep only the real part
```

## The test suite counts the tools

`make test` holds the registry to itself: the C test finds every tool
the registry lists, and nothing else, and the smoke test counts the
lines of `gb list` against the tool list codegen wrote. Both counts
come from the registry, so a new tool moves them with no edit, and
the suite passes with ours in it:

<!-- run -->
```sh
make -s test WERROR=1 2>&1 | tail -n 1
```

<!-- expect -->
```text
all tests passed
```

`WERROR=1` turns warnings into errors, as ci does on the make path.

## Hold it to numpy

`CONTRIBUTING.md` asks for an independent reference for every
computing tool: the same answer computed another way, never the
tool's own output saved as a fixture. For `runsum` the other way is
`numpy.cumsum`, and choosing its axis is axis ordering the third
time, from python: numpy's axis `-1` is the header's axis 1. We work
in a directory of our own so the checkout stays clean:

<!-- run -->
```sh
mkdir -p ~/gb-tutorials/04 && cd ~/gb-tutorials/04
```

<!-- run -->
```python
import subprocess
import numpy as np
from gabbro.io import rsf

rng = np.random.default_rng(1)
arr = rng.standard_normal((2, 4, 6)).astype('float32')      # (n3, n2, n1)
with rsf.create('cube.rsf', axes=[6, 4, 2], pack=True) as w:  # n1, n2, n3
    w.array[:] = arr
subprocess.run(['gbrunsum', 'scale=0.5', 'pack=y', 'cube.rsf', 'sum.rsf'],
               check=True)

got = rsf.open('sum.rsf').array
for axis in (-1, 0):
    ref = 0.5 * np.cumsum(arr.astype('float64'), axis=axis)
    print(f'axis={axis:2d}', np.allclose(got, ref, rtol=1e-6, atol=1e-6))
```

<!-- expect -->
```text
axis=-1 True
axis= 0 False
```

`rsf.create` takes the axes in header order, fastest first, and hands
back an array in numpy order, so `axes=[6, 4, 2]` is an array of shape
`(2, 4, 6)`. The sum along axis `-1` is the tool's answer; along axis
`0` it is a different computation that happens to have the same shape.
In the tree, this check becomes a function in
`tests/tools/test_reference.py`, called from its `main()`, which is
where `make reference` and ci find it. While it is being written,
`python3 tests/tools/test_reference.py --build build-make --only runsum`
runs that function alone, and every `test_runsum_*` beside it.

## Use it from a flow

The generator wrote a wrapper for the tool, so a flow can call it
with its parameters checked, the moment it is built:

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    f.run('step.rsf', pipeline=[T.spike(n1=5, k1=2), T.runsum()])
```

<!-- run -->
```sh
gb run --jobs 1
gbdisfil step.rsf
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
   0:             0            1            1            1            1
```

## What we committed, and what comes next

The tool is two files we wrote, `tools/runsum/tool.toml` and
`tools/runsum/main.c`, and the files `codegen.py` regenerated. With
the reference test added to
`tests/tools/test_reference.py` and a few hand-checkable lines in
`src/cli/tests/tools_smoke.sh`, and the tool's own line in
`PROVENANCE.md`, which `make checkcite` asks for and names when it is
missing, that is the commit series `CONTRIBUTING.md` sect. 3
describes, and its PR checklist (sign-off, headers, the declaration
about prior exposure) applies from there.

One thing to know before running the project's gate in this
checkout: while `runsum` is in the tree, `make tutorials`, and so
`make check`, fails at this tutorial's own generator block, which
expects to add the tool and finds it there.
`docs/guide/writing-a-tool.md` shows how to take a tool out of the
tree again.

- `docs/guide/writing-a-tool.md` goes on from here: a tool for our
  own use without the gates, one kept outside the checkout, a second
  input or output, and a tool whose work is done in python.
- `docs/api/cli.md` lists the calls a tool is written with
  (`gbcli_parse`, `gbcli_int`, `gbcli_open_output`, `gb_copy_meta`
  and the rest), each as its header declares it.

- `docs/guide/axis-ordering.md` has the convention from all three
  sides again, with the bugs each side invites.
- `docs/specs/gabbro-tool-1.md` is the schema `--describe` emits from
  the `tool.toml`, which the flow engine validates parameters against.
