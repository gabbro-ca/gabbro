# The Python API

Updated 2026-12-18 22:34 MST

Generated from the docstrings at build time. Reading and writing
files needs only NumPy; the plotting functions need matplotlib.
Worked recipes for these names are in
[the python cookbook](../guide/python-cookbook.md).

## RSF files

::: gabbro.io.rsf
    options:
      members: [open, create, RsfFile, RsfWriter, Axis, RsfError, stdin_folder, spool_stdin]

## SEG-Y and SU files

::: gabbro.io.segy
    options:
      members: [open, write, SegyFile, SegyError]

::: gabbro.io.su
    options:
      members: [open, write, SuFile]

## The chunked store

::: gabbro.io.zarr_store
    options:
      members: [open, create, ChunkStore, ChunkWriter]

## Stores

::: gabbro.io.store
    options:
      members: [Store, MemoryStore, as_store, write]

## Tools as functions

**Provisional.** The `run()` functions of this section are not yet
part of what a release promises to keep
([versioning](../versioning.md), sect. 7). Their arguments follow each
tool's page, but what they return, one store or the outputs by name,
may still change until a later release covers them; each tool's
command line is covered now. *Ruled 2026-12-05 by the maintainer
(recorded 2026-12-05 17:41 MST), issue #307.*

A python-backed tool is a function first (ADR 0046, the amendment of
2026-12-01): `run()` takes the tool's inputs as paths or stores and
its page's parameters as typed keyword arguments, returns the result
as a `MemoryStore` (a tool with side outputs, a mapping of output
name to store, `out` first), and refuses with `gabbro.ToolError`.
Nineteen are converted: every python-backed tool but `convert` and
the plot tools, which are exempt (ADR 0046). A text output is a store
too: `datavec` returns its `textout` as a store of the text's
bytes, and `gabbro.passive.datavec.text_from()` gives the text.

::: gabbro
    options:
      members: [ToolError]

::: gabbro.passive.velbody
    options:
      members: [run]

::: gabbro.passive.elevslice
    options:
      members: [run]

::: gabbro.passive.noisesrc
    options:
      members: [run]

::: gabbro.passive.membrane
    options:
      members: [run]

::: gabbro.passive.noisecorr
    options:
      members: [run]

::: gabbro.passive.recovery
    options:
      members: [run]

::: gabbro.passive.hypoloc
    options:
      members: [run]

::: gabbro.passive.ddreloc
    options:
      members: [run]

::: gabbro.passive.datavec
    options:
      members: [run, text_from]

::: gabbro.passive.pairasym
    options:
      members: [run]

::: gabbro.passive.srclocate
    options:
      members: [run]

::: gabbro.passive.backproject
    options:
      members: [run]

::: gabbro.passive.refrhead
    options:
      members: [run]

::: gabbro.passive.pickdisp
    options:
      members: [run]

::: gabbro.passive.raytomo
    options:
      members: [run]

::: gabbro.passive.vsgate
    options:
      members: [run]

::: gabbro.passive.volgrid
    options:
      members: [run]

::: gabbro.passive.rayleigh
    options:
      members: [run]

::: gabbro.passive.jointvs
    options:
      members: [run]

## Flows

::: gabbro.flow
    options:
      members: [Flow, Task, Resources, Host, FlowError, ALL_CPUS, Cache,
                ToolInfo, ENGINE_VERSION, ProcError, ProcExecutor,
                DispatchExecutor, describe, find_tool, local_budget, node_cpus,
                resolve]

## Plotting

::: gabbro.plot
    options:
      members: [grey, wiggle, graph]
