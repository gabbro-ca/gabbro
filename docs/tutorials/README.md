# Tutorials

Updated 2026-12-14 00:05 MST

Five tutorials, meant to be followed in order, each a sequence of
commands we run and outputs we should see. They assume a built
checkout (`docs/getting-started.md`) and nothing else; each says what
it needs beyond that.

| tutorial | what we do | time |
|---|---|---|
| [01-read-and-plot.md](01-read-and-plot.md) | make a shot gather with the tools, read it in python with `gabbro.io.rsf`, index it, plot it with `gabbro.plot` | 15 min |
| [02-first-flow.md](02-first-flow.md) | write `flow.py`, then `gb plan`, `gb run`, a run with nothing to do, a changed parameter and `gb why`, `gb clean` | 20 min |
| [03-same-flow-on-slurm.md](03-same-flow-on-slurm.md) | run tutorial 2's flow unchanged under `--executor slurm`, an `f.map` array with a throttle, `gb status`, `gb cancel`, a resume, `srun` steps inside an allocation | 45 min |
| [04-first-tool.md](04-first-tool.md) | add a tool: `tool.toml`, the C source and its loop order, the headers, codegen, the build, the examples, the documentation check, a numpy reference | 45 min |
| [05-reproducible-result.md](05-reproducible-result.md) | read a sidecar, walk a file's ancestry with `gb lineage`, prove the result with `gb repro`, break it two ways, and say what makes it citable | 30 min |

The times are of a first reading with every block run, as estimated
when the pages were followed as written on 2026-12-03; the commands
themselves take seconds.

Every command in the tutorials is run by the project's tests (`make
tutorials`), and every output shown is pasted from a real run. Where
an output depends on the machine (a cpu count) or on a scheduler's
queue (job ids, timings), the tutorial says so. Tutorial 3's outputs
come from a real one-node SLURM cluster, and the tests run it against
a stubbed scheduler; they run tutorial 4 in a throwaway copy of the
checkout, so the tool it adds never reaches the tree, and take that
tool out of the copy first, so a checkout where tutorial 4 was
followed runs it as a clean one does. *Changed 2026-12-14 00:05 MST (issue #313,
decided on the maintainer's rules 2026-12-13): a tool folder is taken
out of the copy only when every file in it is one the tutorial's
file blocks write, committed or not; a folder that holds another
file, an upstream tool a page edits, is kept, and the run says so in
one line.*
