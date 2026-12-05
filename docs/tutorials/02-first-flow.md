# Tutorial 2: run your first flow locally

Updated 2026-12-03 20:07 MST

In this tutorial we turn the gather of tutorial 1 into a flow: a
python file that declares what to make and from what, which the
engine then brings up to date and keeps up to date. We plan it, run
it, see that a second run does nothing, change one parameter and ask
the engine why it wants to rebuild, and clean up. It takes about
twenty minutes and needs nothing beyond tutorial 1's setup.

A reader who has written build files for Madagascar will find each
of their habits (the dry run, the clean, one rule per shot, a rule
with two targets, forcing a rebuild) beside what replaces it in the
table of `docs/m8r-differences.md`, "The flow engine replaces
SConstruct".

The flow is the reason to use the engine rather than a shell script:
the engine records what every output was made from, so it reruns
exactly the tasks whose inputs, parameters, or tools changed, and it
can say which of those it was. Every block marked as run below is
executed in ci by `tests/docs/run_tutorials.py`, and every output
shown is pasted from a real run.

## Before we start

From the root of the built checkout, as in tutorial 1:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-tutorials/02 && cd ~/gb-tutorials/02
```

The flow verbs (`gb plan`, `gb run`, and the rest) need only a stock
`python3`; `gb` finds the python package beside itself (ADR 0010).
The figure task at the end needs matplotlib, as tutorial 1 did.

## Write the flow

A flow is a python file, `flow.py` by default, that defines one
function, `build(f)`. The engine calls it with a `Flow` object and we
declare tasks on it. We save this as `flow.py`:

<!-- file: flow.py -->
```python
from gabbro import tools as T

## a 20 Hz ricker wavelet on the hyperbola t(x) = sqrt(t0^2 + (x/v)^2)
tx     = 'sqrt(0.16+(x2/2)^2)'          # [s] t0 = 0.4 s, v = 2 km/s
arg    = f'(pi*20*(x1-{tx}))^2'         # ricker argument at 20 Hz
ricker = f'(1-2*{arg})*exp(-{arg})'


def build(f):
    gather = f.run('gather.rsf',
                   pipeline=[T.math(n1=500, d1=0.004, n2=48, d2=0.025,
                                    label2='Offset', unit2='km',
                                    result=ricker),
                             T.noise(seed=1, var=0.04)])
    filt   = f.run('filtered.rsf', inputs=[gather],
                   pipeline=[T.window(n1=250),
                             T.bandpass(flo=5, fhi=30)])
    f.run('figure.png', inputs=[filt],
          pipeline=[T.grey(out='figure.png', title='filtered')])
```

Three things in it deserve a word.

- `T.math(...)`, `T.noise(...)` and the rest are typed wrappers, one
  per tool, generated from each tool's `tool.toml`. Each returns a
  `(tool, params)` pair and refuses a parameter the tool does not
  have, so a typo fails as we write it, not at run time.
- `f.run(target, inputs=[...], pipeline=[...])` declares one task. The
  stages of a pipeline run as one shell pipe (`gbmath ... | gbnoise
  ...`), so the unnoised gather never touches disk. The call returns
  the task, and passing it as an input to the next `f.run` is what
  draws the edge between them.
- The figure task runs `gbgrey`, which writes a picture file rather
  than a stream, so its stage names the target itself with `out=`
  and the file name appears twice. That is how a picture tool fits a
  pipeline today.

The gather is the one from tutorial 1 with normally distributed noise
of variance 0.04 added (`gbnoise` is seeded, and its seed is 0 when
none is given, so every run of the flow makes the same noise). The
second task keeps the first second of it (`n1=250` samples at 4 ms)
and passes 5 to 30 Hz.

## Plan

`gb plan` reads the flow and says what a run would do, and why,
without running anything:

<!-- run -->
```sh
gb plan
gb plan --tree
```

<!-- expect -->
```text
run   gather    this task has not run before
run   filtered  upstream gather will rebuild
run   figure    upstream filtered will rebuild
3 of 3 task(s) would run
gather          run  this task has not run before
`-- filtered    run  upstream gather will rebuild
    `-- figure  run  upstream filtered will rebuild
3 of 3 task(s) would run
```

Every task has a reason. A task downstream of one that will rebuild
is marked at plan time without being examined further, because its
input does not yet exist in the form it will have.

## Run

`gb run` brings every target up to date:

<!-- run -->
```sh
gb run
ls
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
figure.png
figure.png.prov.json
filtered.rsf
filtered.rsf.prov.json
flow.py
gather.rsf
gather.rsf.prov.json
```
<!-- expect: 3 task(s) ran, 0 up to date -->
<!-- expect: figure.png.prov.json -->
<!-- expect: gather.rsf.prov.json -->

The first line depends on the machine: the local pool's budget is the
node's usable cpus less two, which the driver keeps for itself, and a
task takes its `Resources.cpus` of it (one, unless the flow says
otherwise). `docs/guide/resources-and-executors.md` has the rest.

Every output has a `.prov.json` sidecar beside it recording the key
it was made under, the tools and parameters of every stage, and the
digests of its inputs (`docs/guide/rebuild-model.md`). The outputs
are packed, one file each, which is the engine's default; the cache
that remembers all this is the `.gabbro/` directory beside the flow.

The header records the same history as prose, one line per tool,
written without a clock, so the file still says how it was made if
the sidecar is lost:

<!-- run -->
```sh
head -n 4 filtered.rsf
```

<!-- output -->
```text
# math 0.1.0 d1:0.004 d2:0.025 label2:Offset n1:500 n2:48 result:(1-2*(pi*20*(x1-sqrt(0.16+(x2/2)^2)))^2)*exp(-(pi*20*(x1-sqrt(0.16+(x2/2)^2)))^2) unit2:km
# noise 0.1.0 seed:1 var:0.04 < -
# window 0.1.0 n1:250 < gather.rsf
# bandpass 0.1.0 fhi:30 flo:5 < -
```
<!-- expect: # noise -->
<!-- expect: seed:1 var:0.04 < - -->
<!-- expect: n1:250 < gather.rsf -->
<!-- expect: fhi:30 flo:5 < - -->

<!-- figure: figure.png -->

`figure.png` is the filtered gather over its first second: the event
from 0.4 s at zero offset bending down to about 0.71 s at the far
trace, in the part of the noise the 5 to 30 Hz band lets through.

## Run again: nothing to do

A second plan finds everything current, and a second run runs
nothing:

<!-- run -->
```sh
gb plan
gb run
```

<!-- output -->
```text
ok    gather
ok    filtered
ok    figure
0 of 3 task(s) would run
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
0 task(s) ran, 3 up to date
```
<!-- expect: 0 of 3 task(s) would run -->
<!-- expect: 0 task(s) ran, 3 up to date -->

"Current" means more than "the file exists". For each task the engine
computes a key from the tool binaries, the parameters with their
defaults filled in, the digests of the inputs, and the output path
(with the allowlisted environment and the engine version, six parts;
`docs/guide/rebuild-model.md`), and the output must still hash to
what that key produced.

## Change a parameter, and ask why

We raise the bandpass's high corner from 30 to 40 Hz. In an editor,
that is `fhi=30` becoming `fhi=40` in `flow.py`; the same edit as a
command (portable between GNU and BSD `sed`):

<!-- run -->
```sh
sed -i.bak 's/fhi=30/fhi=40/' flow.py
gb plan
gb why figure.png
```

<!-- expect -->
```text
ok    gather
run   filtered  stage 2 (bandpass): param fhi changed (30 -> 40)
run   figure    upstream filtered will rebuild
2 of 3 task(s) would run
figure will rebuild because:
  upstream filtered will rebuild
  ... which rebuilds because:
    stage 2 (bandpass): param fhi changed (30 -> 40)
```

`gb why` takes a task name or an output path and walks the chain back
to the cause: the figure rebuilds because its input will, and that
input rebuilds because one parameter of its second stage changed. The
gather is untouched, so it stays.

<!-- run -->
```sh
gb run
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
2 task(s) ran, 1 up to date
```
<!-- expect: 2 task(s) ran, 1 up to date -->

A change further up reaches further down. We change the noise's seed,
so a different realisation of the noise is added:

<!-- run -->
```sh
sed -i.bak 's/seed=1/seed=2/' flow.py
gb why figure.png
gb why gather.rsf
```

<!-- expect -->
```text
figure will rebuild because:
  upstream filtered will rebuild
  ... which rebuilds because:
    upstream gather will rebuild
    ... which rebuilds because:
      stage 2 (noise): param seed changed (1 -> 2)
gather will rebuild because:
  stage 2 (noise): param seed changed (1 -> 2)
```

<!-- run -->
```sh
gb run
gb why figure.png
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
figure is up to date
```
<!-- expect: 3 task(s) ran, 0 up to date -->
<!-- expect: figure is up to date -->

## Clean

`gb clean` removes every output, its binary wherever it lives, and
its sidecar, and leaves the flow and the cache:

<!-- run -->
```sh
gb clean
ls
gb plan
```

<!-- expect -->
```text
removed 6 file(s)
flow.py
flow.py.bak
run   gather    output gather.rsf is missing
run   filtered  upstream gather will rebuild
run   figure    upstream filtered will rebuild
3 of 3 task(s) would run
```

The cache still holds the records, which is why the plan names the
missing output rather than saying the task never ran. `gb clean
--all` removes the `.gabbro/` directory as well; we keep it, and
`flow.py`, for tutorial 3.

## Where next

- `docs/tutorials/03-same-flow-on-slurm.md` runs this `flow.py`,
  unchanged, on a SLURM cluster.
- `docs/guide/rebuild-model.md` explains the task key, what `gb why`
  says for each kind of change, and what the engine does not track.
- `docs/getting-started.md` (A first flow) lists the other verbs:
  `gb plan --dot`, `gb clean --orphans`, `gb lineage`.
