# Tutorials

Updated 2026-12-03 18:11 MST

Five tutorials, meant to be followed in order, each a sequence of
commands we run and outputs we should see. They assume a built
checkout (`docs/getting-started.md`) and nothing else; each says what
it needs beyond that.

| tutorial | what we do | time |
|---|---|---|
| [01-read-and-plot.md](01-read-and-plot.md) | make a shot gather with the tools, read it in python with `gabbro.io.rsf`, index it, plot it with `gabbro.plot` | 15 min |
| [02-first-flow.md](02-first-flow.md) | write `flow.py`, then `gb plan`, `gb run`, a run with nothing to do, a changed parameter and `gb why`, `gb clean` | 20 min |
| [03-same-flow-on-slurm.md](03-same-flow-on-slurm.md) | run tutorial 2's flow unchanged under `--executor slurm`, an `f.map` array with a throttle, `gb status`, `gb cancel`, a resume, `srun` steps inside an allocation | 45 min |
| [04-first-tool.md](04-first-tool.md) | add a tool: `tool.toml`, the C source and its loop order, the headers, codegen, the build, the examples, the docs gate, a numpy reference | 45 min |
| [05-reproducible-result.md](05-reproducible-result.md) | read a sidecar field by field, walk a file's ancestry with `gb lineage`, prove the result with `gb repro`, break it five ways, and say what makes it citable | 45 min |

The times are of a first reading with every block run, as estimated
when the pages were followed as written on 2026-12-03; the commands
themselves take seconds.

## How the tutorials are kept true

Every block a tutorial marks with `<!-- run -->` is executed by
`tests/docs/run_tutorials.py` (`make tutorials`, and ci), in order,
as one terminal session per tutorial, and every block marked
`<!-- expect -->` must appear in the output of the block before it.
The shown outputs are pasted from real runs. Where an output depends
on the machine (a cpu count) or on a scheduler's queue (job ids,
timings), the tutorial marks it `<!-- output -->` instead, and the
runner holds only the lines that do not vary. Tutorial 3's outputs
come from a real one-node SLURM cluster, and ci runs it against a
stubbed scheduler; the tutorial says so at its top. Tutorial 4 runs
in a throwaway copy of the checkout, so the tool it adds never
reaches the tree. The runner's docstring lists every marker.
