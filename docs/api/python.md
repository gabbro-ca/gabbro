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

## SAC files

::: gabbro.io.sac
    options:
      members: [read, write, SacTrace, SacError]

## The chunked store

::: gabbro.io.zarr_store
    options:
      members: [open, create, ChunkStore, ChunkWriter]

## Bridges to SPECFEM3D and MTUQ

::: gabbro.bridge.specfem3d
    options:
      members: [Install, Frame, Mesh, Settings, write_deck, check_deck, write_source, run_mesher, run_solver, import_position, Specfem3dError]

::: gabbro.bridge.mtuq
    options:
      members: [export_greens, Driver, import_posterior, MtuqError]

::: gabbro.bridge.geodesy
    options:
      members: [inverse, utm]

## Flows

::: gabbro.flow
    options:
      members: [Flow, Task, Resources, FlowError]

## Plotting

::: gabbro.plot
    options:
      members: [grey, wiggle, graph]
