# The Python API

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

## Flows

::: gabbro.flow
    options:
      members: [Flow, Task, Resources, FlowError]

## Plotting

::: gabbro.plot
    options:
      members: [grey, wiggle, graph]
