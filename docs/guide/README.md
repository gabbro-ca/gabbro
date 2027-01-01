# Guide

Updated 2026-12-30 01:18 MST

The guide explains how the pieces work and why, one topic per page,
for a reader who has done the tutorials (`docs/tutorials/`) or does
not need them. It explains and links; the exact rules of each format
are in `docs/specs/`, and the reference for each tool is in
`docs/tools/`, generated from its `tool.toml`.

| page | what it covers |
|---|---|
| [looking-at-data.md](looking-at-data.md) | a picture from the shell with `gbgrey`, `gbwiggle` and `gbgraph`, what they take and what they leave out, and `gabbro.plot` for panels, overlays, a colour bar with limits we choose, and frames of a cube on one scale |
| [formats.md](formats.md) | which formats are read and written, and with what (RSF, SEG-Y, SU, zarr, SAC; miniSEED, SEG-D, HDF5 and level 5 MAT-files read only), and which are not (DAS, netCDF); SEG-Y with its header table by hand and in a flow; offsets on axis 2 after a SEG-Y read; SAC from python; a reader of our own and `rsf.create` |
| [data-model.md](data-model.md) | the header and the binary, element types, packed and split layouts and `GB_DATAPATH`, history lines, the provenance sidecar, `gabbro.io.rsf` |
| [axis-ordering.md](axis-ordering.md) | axis 1 fastest, seen from the header, from C, and from numpy, and the bugs each side invites |
| [python-cookbook.md](python-cookbook.md) | recipes for the python package: read a file, write one with its axes, a file from a numpy array, a python function as a flow task (what it receives, what reruns it, what it must not do), a C tool on an array in memory, a flow from a script or a notebook |
| [rebuild-model.md](rebuild-model.md) | when a task reruns and when it does not, what `gb why` says for each kind of change, what goes into a task's key, `--verify hash` and trusted inputs, python functions as tasks, and what the engine does not track |
| [resources-and-executors.md](resources-and-executors.md) | `Resources`, how many cpus a local run takes and `--jobs`, the thread count, one run at a time per flow, SLURM as submitted jobs or as steps of an allocation, a task on another host by ssh, `gb status`, `gb cancel`, `gb resources suggest`, and the limits |
| [provenance.md](provenance.md) | what a flow records beside each output and how to read it back (`gb lineage`, the history line when the sidecar is lost, `gb status` on a cluster), and `gb repro`: rerunning a flow apart from its outputs, what it refuses, its verdicts and exit, and what it cannot prove |
| [writing-a-tool.md](writing-a-tool.md) | after tutorial 4: a tool for our own use in two files and two commands, taking it out of the tree again, a tool kept outside the checkout with `codegen.py --root`, a second input or output, a python-backed tool, what a merge asks for on top, and where the clean-room rule is |
| [setup-details.md](setup-details.md) | where binaries go (choosing GB_DATAPATH, which writes use it, the rules that keep data findable, a missing binary), what make install places, tab completion, the test suites, the command line in full, what a refused command leaves behind, and details of flows |

Every page here marks the blocks it runs, and
`tests/docs/run_tutorials.py` runs them with the tutorials (`make
tutorials`, and ci), so an example that stops working fails the
build. The outputs shown are pasted from real runs; the SLURM outputs
come from a real one-node cluster, and ci runs those blocks against a
stubbed scheduler.
