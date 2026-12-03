# The Python API

Updated 2026-12-03 03:56 MST

Generated from the docstrings at build time. Reading and writing
files needs only NumPy; the plotting functions need matplotlib.

## RSF files

::: gabbro.io.rsf
    options:
      members: [open, create, RsfFile, RsfWriter, Axis, RsfError]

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

A python-backed tool is a function first (ADR 0046, the amendment of
2026-12-01): `run()` takes the tool's inputs as paths or stores and
its page's parameters as typed keyword arguments, returns the result
as a `MemoryStore`, and refuses with `gabbro.ToolError`. Eight are
converted so far; the others follow.

A tool with named side outputs (`pickdisp`, `raytomo`) returns a
mapping from output name to `MemoryStore`, `out` first, every output
whether or not the command line would have written it.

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

::: gabbro.passive.pickdisp
    options:
      members: [run]

::: gabbro.passive.raytomo
    options:
      members: [run]

## Flows

::: gabbro.flow
    options:
      members: [Flow, Task, Resources, FlowError]

## Plotting

::: gabbro.plot
    options:
      members: [grey, wiggle, graph]
