# ADR 0046: A registry tool may hand its work to the python package through the seam, numpy-only, with every gate a C tool carries

**Status:** accepted, amended by ADR 0074 (2026-11-17) and by the amendments of 2026-12-01 and 2026-12-19 below
**Date:** 2026-09-17
**Deciders:** aaronjgirard
**Related:** `docs/phase-7-plan-review.md` sect. 2 item 2 and sect. 4,
`PLAN.md` sect. 5.1, `docs/phase-7-handoff.md` sect. 1,
`docs/specs/two-station-v1.md` sect. 1, `docs/specs/tomography-v1.md`
sect. 1, ADR 0009, ADR 0043

Updated 2026-12-19 16:25 MST

Backfilled on 2026-09-26 from `docs/phase-7-plan-review.md` sect. 2
item 2 and the sect. 5.1 amendment the maintainer accepted on
2026-09-17.

## Context

`PLAN.md` sect. 5 assumed a C tool behind every `tool.toml`. Phase 6
had already built a seam through which a registry tool's C shim hands
the work to the python package (`gbcli_python_tool`, used by
`convert` and `grey`), but the plan never named the rule for when the
seam is the right choice. Phase 7 put two core tools through it,
`pickdisp` and `raytomo`.

## Decision

The plan review's reasons for the two tools: "`pickdisp` tier 2 is a
translation of a MIT library (seislib, `third_party/seislib`) whose
value is in staying close to the original, and `raytomo` is sparse
linear algebra where C buys nothing." The maintainer accepted the
amendment on 2026-09-17, and `PLAN.md` sect. 5.1 now carries it: "A
tool may hand its work to the python package through the seam
(`gbcli_python_tool`) when the algorithm is a translation whose value
is in staying close to its source or is sparse linear algebra; such a
tool is numpy-only at runtime, writes named outputs, and carries every
gate a C tool carries."

## Consequences

- The seam is a first-class tool kind: `tool.toml`, codegen,
  executable examples, anchors and the docs gate apply unchanged
  ("Both carry the same gates as every tool").
- A seam tool needs a python interpreter with numpy at runtime, and
  writes named outputs rather than streaming.
- The rule names two reasons to use the seam; the phase 6 seam tools
  `convert` and `grey` predate it.

## Amendment, 2026-12-01 14:22 MST: a python-backed tool is a function first

Ruled by the maintainer 2026-12-01, after the outside review of that
day (Joseph Capriotti: "Python calls a C which calls a python"). The
wider question of a library of every tool is issue #186 and is not
ruled here.

**What was so.** A flow is python. To run a python-backed tool it
started the tool's binary, and the binary, a shim whose `main` is one
call of `gbcli_python_tool`, started python again. Under `gb run`
that is four layers: the C launcher, the python engine, the C shim,
python. The module's one way in was `main(argv)` with `key=value`
strings, so python code reached its numerics only through a second
process.

**What it cost.** `velbody` on a 3 by 3 grid, macOS arm64, the
smallest of 25 runs:

| path | time |
|---|---|
| the tool from the shell: the shim, then python | 94 ms |
| python started straight on the module, no shim | 97 ms |
| a bare interpreter | 18 ms |
| an interpreter and `import numpy` | 66 ms |
| the same work through `main(argv)` in an interpreter already running | 7 ms |

The shim costs nothing that can be measured. The second interpreter
costs about 90 of the 97 ms. Taking the shim out of the middle saves
no time; what saves it is python calling the work as a function.

**The rule.**

1. A python-backed tool is a function first. Its module has `run()`:
   the tool's inputs first, each a path or a store
   (`gabbro.io.store.Store`, which is what `gabbro.open` returns),
   then the parameters of the tool's page as keyword-only arguments,
   by the page's names, typed, with the page's defaults. It returns
   the output as a store held in memory
   (`gabbro.io.store.MemoryStore`); a tool with named side outputs
   returns a mapping from output name to store with `out` first, and
   since a parameter that names a side output is then not an
   argument, the module lists those names in `OUTPUTS`. `run()`
   prints nothing and never exits: a refusal is `gabbro.ToolError`,
   carrying the sentence the command line prints after the tool's
   name, and what the command line prints on stderr beside its
   result is reported on the logger `gabbro.tool.<name>`.
2. `main(argv)` and the C shim are the shell's way in and nothing
   more. `main` parses, turns the strings into the typed arguments,
   calls `run()`, writes the result with `gabbro.io.store.write`, and
   prints a `ToolError` as the one line and the exit 1 the tool always
   gave. The command line writes the bytes it wrote before.
3. Python never starts python through a shim. Code under
   `python/gabbro` calls the function, or starts the module itself.
   The flow engine does the second (`proc.seam_start`): the module in
   a process of its own, by the lines the launcher uses (`PY_BOOT`),
   with the environment the shim would have set.
4. A python-backed tool starts no program. What it needs of the
   package it imports; it runs no `gb` tool, no shell and no other
   interpreter. (The bridges of ADR 0075, which drive SPECFEM and
   MTUQ, are not python-backed tools.)

**What stays.**

- The shim, for the shell: `--help`, `--describe`, the check of the
  call against the registry, and one `gb<name>` for every tool
  whatever it is written in.
- A process for each task of the engine. `run()` is not called
  inside the engine's process: the driver is threads, and a tool's
  memory and its failures stay its own. With no shim in the way the
  engine refuses a parameter name the tool does not declare, as the
  shim did; how a number or a choice is spelled is checked by the
  module itself when the call comes from a flow.
- The task key. A python-backed tool's identity is its binary and
  the source of the package it serves (review 2026-10-08), as before,
  so this change of how a tool is started rebuilds nothing by itself.
  An edit to the package rebuilds what its tools wrote, as it always
  has.
- `in`, whose binary does its own work and reaches python (`io.info`)
  only for a chunk store.

**How it is held.** `scripts/check_seam.py`, a policy gate of ci
(`make checkseam`), fails when the engine's table and the launcher
calls disagree; when a python-backed module has no `run()` and is not
on the gate's list of modules not yet converted (sixteen on
2026-12-01; the list only shrinks, and a name never on it cannot be
added, so a new python-backed tool is a function from its first
commit); when a `run()` does not take its page's parameters; when
anything a python-backed tool imports starts a program; or when the
engine's `PY_BOOT` is not the launcher's. `tests/tools/test_functions.py`
holds each converted `run()` to its command line byte for byte, and
`tests/flow/test_real_tool.py` runs a flow against a shim that exits
99.

**Converted with this amendment:** `velbody`, `elevslice`,
`noisesrc`. The other sixteen modules follow in batches. Until a
module is converted its tool works as before, and the engine already
starts it without its shim.

**Converted 2026-12-02 15:38 MST:** `membrane`, `noisecorr`, `recovery`; eleven modules are left to convert.

**Ruled 2026-12-02 09:56 MST by the maintainer (issue #197):** what a tool reports
beside its result goes on the logger `gabbro.tool.<name>`, and
`run()` stamps a history line on the store it returns, both as
written above. `convert` and `plot.cli` (`graph`, `grey`, `wiggle`)
are exempt from rule 1: their work is not one store (`convert`
writes formats other than rsf, the plot tools draw through
`gabbro.plot`, whose functions a python caller already has), so they
keep `main(argv)` alone, and the gate lists them as `EXEMPT`. Rules
2 to 4 hold for them as for every python-backed tool. Fourteen
modules are left to convert.

**Ruled 2026-12-02 16:05 MST by the maintainer:** a result over half the memory budget (`gabbro.io.store.mem_budget`, the C tools' budget without `mem=`) is held in a temporary file, not in memory (`gabbro.io.store.result_array`), so the command line's memory use is what it was; `membrane` and `noisecorr` allocate their results through it.

**Converted 2026-12-03 03:54 MST:** `pickdisp`, whose `run()` returns `out`, `qout`, `tierout`, `pairout` and `zcout` by name; ten modules are left to convert.

**Converted 2026-12-03 03:56 MST:** `raytomo`, which returns `out`, `slowout`, `hitsout`, `resout`, `epsout` and `lcurveout` by name; nine modules are left to convert.

**Converted 2026-12-03 03:57 MST (issue #197, the location stream):** `hypoloc`, `ddreloc` and `datavec`. `hypoloc` and `datavec` have side outputs (`residout`; `cellsout`, `agreeout`, `textout`), named in their `OUTPUTS` and returned under those names after `out`. `datavec` returns `textout` as a store of the text's bytes (`native_uchar`, one axis labelled `text`, its length in bytes), stamped as its other outputs are, and `datavec.text_from()` turns it back into the text; the text is kept whole because the source label of each of its rows is not in the table. The maintainer ruled this on 2026-12-03, so rule 1 holds for a text output too: the mapping holds stores only. The arithmetic `hypoloc` and `ddreloc` share, `hypocore`, opens its inputs by path, so each `run()` hands it the path of an input given as a path or an opened rsf file and writes any other store to a temporary folder of the call's own first.

**Converted 2026-12-03 04:00 MST:** `pairasym`, `srclocate`, `backproject` and `refrhead`, with `corrpairs`, the helper the first three share. A tool with side outputs (`srclocate`, `backproject`, `refrhead`) returns them by name with `out` first and lists them in `OUTPUTS`; what its command line printed after writing its result, its function reports as a closing note, which the command line still prints once the result is written.

**Converted 2026-12-03 18:00 MST (issue #197, the last batch):** `rayleigh`, which returns its curves as one store with the keys `rayleigh_kind` and `rayleigh_unit`; one module, `jointvs`, is left to convert.

**Converted 2026-12-03 18:10 MST (issue #197, the last batch):** `jointvs`, which returns `out` and its side outputs `kappaout`, `sdout`, `sdkout`, `sdbjout`, `sensout`, `senskout`, `topout`, `predout`, `compout` (with `companion`), `ladderout` (with a ladder) and `funcout` (with `funcs`) by name, each named in `OUTPUTS`. A side output is computed the first time it is read, so the functionals and the Hutchinson posterior cost a python caller nothing until then, and `main(argv)` writes the model before them, as the program always did. `ckpt=`, a directory of every rung's model written as the rungs end, stays an argument. Its pool of workers is forked, as `membrane`'s and `raytomo`'s are. No module is left to convert, and `scripts/check_seam.py`'s `NOT_YET` is empty.

**Rule 4 reads pools, 2026-12-03 20:23 MST (issue #197):** a python-backed tool starts no other interpreter through a pool either. A `ProcessPoolExecutor` without `mp_context=` set to a fork context, or a `multiprocessing` `Pool` or `Process` that does not come from `get_context('fork')`, starts its workers by the platform's start method: spawn on macOS and forkserver on Linux from python 3.14, each a new interpreter that imports the caller's main module again, so an unguarded script that calls `run()` fails. `scripts/check_seam.py` now fails on either, and on any `get_context` or `set_start_method` of `'spawn'` or `'forkserver'`; it read only `subprocess` and the `os` start names before, which is how jointvs's pool passed it until the last batch forked it. `membrane`, `raytomo` and `jointvs` fork their workers and pass.

**Rule 4 reads imported names, 2026-12-03 21:24 MST (issue #197):** the rule judges `get_context`, `set_start_method`, `Pool`, `Process` and `ProcessPoolExecutor` under whatever name a module imports them as (`from multiprocessing import Pool as Workers`), and the `Pool` of `multiprocessing.pool` as the module's, unless it is given `context=` a fork context. Before, it judged a call only by its literal name, so an aliased import passed it. Two reviews of the branch found the gap; no module of the package imports one under another name.

**Rule 4 reads the other forms the reviews found, 2026-12-03 21:27 MST (issue #197):** a `Manager` counts as a `Pool` does and a subclass of `Process` as a `Process`; a `SyncManager` or `BaseManager` needs `ctx=` a fork context, and a `ProcessPoolExecutor`'s context counts given by position as by `mp_context=`; a context bound by an annotated assignment or to an attribute (`self.ctx`) counts as one bound to a name, and a name bound to a fork context in one place and to another context in another is the other; `set_start_method` passes only with the literal `'fork'`. The thread pools of `multiprocessing.dummy` no longer count. The rule reads syntax, not scope, so a context made in another module, through `getattr` or through a context class, is still not placed. No module of the package uses any of these forms.

**Rule 1 holds the defaults, 2026-12-13 21:41 MST (issue #303):** "with the page's defaults" is held as the names are. Check 3 of `scripts/check_seam.py` compares the default of each `run()` keyword with its page's wherever both are literals, by the comparison of `scripts/check_defaults.py`, the gate that holds the C tools' getters to their pages the same way, and fails on a pair that differs. A default in words or none on the page, `None` in `run()` (which `run()` settles itself) or an expression is skipped and kept equal by hand, and the gate says how many it skipped. On the tree of this addendum 241 pairs agreed, none differed, and 111 were skipped.

## Amendment, 2026-12-19 16:25 MST: a sibling's python-backed tool

Decided on the maintainer's rules (reproducibility first, then
interoperability), for the move of `delaytime` to
`gabbro-active` (ADR 0080; issue #520).

**What was so.** The launcher ran `<project>.<tail>`, so a sibling's
shim could only name a module of the core's package, and the engine
started a python-backed tool as its module and keyed it on the
package's source only through its own table, `PYTHON_SEAM`. A
sibling's python tool would have run through its shim, keyed on its
binary alone: an edit to its module would not have rebuilt what it
wrote.

**The rule.**

1. A python-backed tool's module is `<package>.<tail>`, where the
   package is the core's unless a sibling's launcher names its own in
   `gbcli_python_package` before any dispatch (`gabbro_active` for
   `gabbro-active`). Its launcher puts that package first on
   `PYTHONPATH`, found in a checkout of the sibling above its binary,
   and `GB_PYTHONPATH` after it, which names the core's package as it
   does for the core's tools; an installed sibling and core need
   neither.
2. `--describe` of a python-backed tool names its module and whether
   the module is handed the tool's name, as
   `"python": {"module": ..., "named": ...}`
   (`docs/specs/gabbro-tool-1.md`).
3. The engine starts the module `--describe` names, and keys the task
   on the core's package as before and, for a module of another
   package, on that package's source too, found as the launcher finds
   it. A binary that does not say is started and keyed by the table,
   as before, so no task key of a core tool changes.

`tests/flow/test_real_tool.py` holds it: a stand-in sibling's tool
that bears a name of the core's table is run as its own module, not
its shim and not the table's, writes the bytes the core's tool
writes, and is rebuilt by an edit to its module.

**A sibling's tree is held too, 2026-12-28 18:56 MST (issue #669):**
`scripts/check_seam.py --root <sibling>` read the core's
`flow/graph.py` and ended in a traceback on a sibling's checkout, so
nothing held a sibling's python-backed tools to rule 4. On a tree
with no table it now reads the sibling's own: the package its
launcher names in `gbcli_python_package`, and the tools whose
`tools/*/main.c` call `gbcli_python_tool`. It holds each module to
rules 1 and 4 as it holds the core's (`main` and `run()`, `run()` by
the names and defaults of its page, nothing started), with no list of
modules still to convert and none exempt, and to the function-suite
check through the sibling's own tests: some file under `tests/` takes
each `run`. A tree that is neither the core's nor a sibling's is
refused in one sentence. A sibling's ci runs it at a core pin that
carries this.
