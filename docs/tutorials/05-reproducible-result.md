# Tutorial 5: make a result reproducible

Updated 2026-12-05 21:15 MST

In this tutorial we make a result, read the record the engine keeps
beside it, trace it back to the data it came from, and then prove it:
`gb repro` reruns the flow apart from the original and holds every
output to its record. We watch it pass, break it on purpose in five
ways and read what it says each time, and end with what it cannot
prove and with what a reader needs to reproduce the result from a
paper. It takes about forty-five minutes and needs nothing beyond
tutorial 1's setup, with matplotlib for the figure as in tutorial 2.

The flow is tutorial 2's, changed in two ways a real result needs:
the gather becomes recorded data that the flow reads rather than
makes, and a python action measures one number from the filtered
gather. We use it rather than one of the eleven flows under `examples/`
because we wrote it line by line in tutorial 2 and its three tasks
keep every report below short enough to read whole. Every block
marked as run below is executed in ci by
`tests/docs/run_tutorials.py`, and every output shown is pasted from
a real run.

## Before we start

From the root of the built checkout, as in the other tutorials:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
export CHECKOUT="$PWD"                  # for the version, at the end
mkdir -p ~/gb-tutorials/05 && cd ~/gb-tutorials/05
```

## The data and the flow

A result worth reproducing usually starts from data the flow did not
make: a field recording, a file from a colleague. We stand one in by
making tutorial 2's noisy gather once, with the tools, and from here
on we treat `gather.rsf` as recorded data:

<!-- run -->
```sh
tx='sqrt(0.16+(x2/2)^2)'                # [s] traveltime at offset x2
arg="(pi*20*(x1-$tx))^2"                # ricker argument at 20 Hz
gbmath n1=500 d1=0.004 n2=48 d2=0.025 label2=Offset unit2=km \
       result="(1-2*$arg)*exp(-$arg)" |
    gbnoise seed=1 var=0.04 pack=y > gather.rsf
```

The flow reads it, filters it and draws it as tutorial 2 did, and
picks the time of the largest sample on the zero-offset trace. We save
this as `flow.py`:

<!-- file: flow.py -->
```python
from pathlib import Path
from gabbro import tools as T
from gabbro.flow import Task


def pick(inputs, output, params):
    ## the time of the largest sample on the zero-offset trace
    from gabbro.io import rsf
    f  = rsf.open(inputs[0])
    t  = f.axes[0]
    i1 = int(abs(f.array[0]).argmax())
    Path(output).write_text(f'peak {t.o + i1 * t.d:.3f} s\n')


def build(f):
    filt = f.run('filtered.rsf', inputs=['gather.rsf'],
                 pipeline=[T.window(n1=250), T.bandpass(flo=5, fhi=30)])
    f.run('figure.png', inputs=[filt],
          pipeline=[T.grey(out='figure.png', title='filtered')])
    f.add(Task(name='peak', tool='py', inputs=[filt.output],
               output='peak.txt', action=pick))
```

`inputs=['gather.rsf']` names a file no task makes, which is what
makes it a raw input: the engine digests it and records the digest,
but no sidecar describes it. The `peak` task runs a python function
rather than a tool, keyed by its code (`docs/guide/rebuild-model.md`,
tasks backed by python callables).

## Run it

We run the flow once, as in tutorial 2:

<!-- run -->
```sh
gb run
ls
cat peak.txt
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
peak.txt
peak.txt.prov.json
peak 0.400 s
```
<!-- expect: 3 task(s) ran, 0 up to date -->
<!-- expect: filtered.rsf.prov.json -->
<!-- expect: peak.txt.prov.json -->
<!-- expect: peak 0.400 s -->

<!-- figure: figure.png -->

The largest sample of the zero-offset trace is at 0.4 s, where
tutorial 1 put the event. That number, the figure, and the filtered
gather are the result we will prove.

## Read the sidecar

Every output has a sidecar, `<output>.prov.json`, and we read the one
beside `filtered.rsf` once, field by field. It is plain JSON; we print
its fields in the order that explains them:

<!-- run -->
```python
import json

prov = json.load(open('filtered.rsf.prov.json'))
for k in ('schema', 'target', 'task', 'tool', 'tool_id', 'tool_hash',
          'params'):
    print(f'{k:15s}{prov[k]}')
for s in prov['stages']:
    print(f"{'stages':15s}{s['tool_id']:16s}{s['tool_hash']}  "
          f"{len(s['params'])} params")
print(f"{'':15s}{prov['stages'][1]['params']}")
for k in ('inputs', 'output_hash', 'env', 'engine_version', 'key',
          'started', 'elapsed_s', 'host'):
    print(f'{k:15s}{prov[k]}')
```

<!-- output -->
```text
schema         gabbro.prov/1
target         filtered.rsf
task           filtered
tool           window|bandpass
tool_id        window|bandpass
tool_hash      None
params         {}
stages         window@1.0.0    build-9ca7e36e83dfbfa8264d5c4f48051fcb  46 params
stages         bandpass@1.0.0  build-2b398d93888e6d6666a067706efc5a22  5 params
               {'fhi': '30', 'flo': '5', 'nhi': '4', 'nlo': '4', 'pad': 'n'}
inputs         [{'hash': '3be271b4ae7ff4d92fb1456a1f8c64b4', 'path': 'gather.rsf'}]
output_hash    39c0f8719757399fb601b4920ec1adc7
env            {}
engine_version 3
key            7975e9e82df838259f92a81a6147397c
started        2026-09-26T15:50:10Z
elapsed_s      0.009
host           vm
```
<!-- expect: schema         gabbro.prov/1 -->
<!-- expect: tool_id        window|bandpass -->

The digests, the key and the times are those of the run this listing
was pasted from, and ours differ. Every tool writes its name and
version into the header's history line, so the digest of an RSF file
changes with each release of the tools, and the digest of a file
made on another kind of processor can differ in its last bits
(`docs/guide/provenance.md`). The names and the parameters are the
part to compare.
<!-- expect: {'fhi': '30', 'flo': '5', 'nhi': '4', 'nlo': '4', 'pad': 'n'} -->
<!-- expect: engine_version 3 -->
<!-- expect: 46 params -->

The fields fall into five groups. `docs/specs/gabbro-prov-1.md` is
the normative table; this is what each group is for.

- **What the record is.** `schema` names the format, `target` the
  output, `task` the task that made it.
- **What ran.** This is a pipeline task, so the flat tool fields defer
  to `stages`: `tool` and `tool_id` join the stage names with `|`,
  `tool_hash` is null, `params` is empty, and each stage carries its
  own `tool_id`, `tool_hash`, and `params`. The parameters are the
  canonical ones, every default filled in: we wrote `flo=5, fhi=30`,
  and the record holds `nhi`, `nlo`, and `pad` as well, so that a
  default changed later cannot change what the record means. The
  window stage records all 46 of its parameters for the same reason.
- **From what, and what came out.** `inputs` is each input by path and
  digest, in task order; `output_hash` is the digest of the output.
- **Under what.** `env` is the allowlisted environment (empty, since
  the flow allows nothing), `engine_version` the engine's, and `key`
  the digest of the six parts `docs/guide/rebuild-model.md` explains:
  the tools, the parameters, the input digests, the environment, the
  engine version, and the output path.
- **When and where.** `started`, `elapsed_s`, and `host` describe the
  run, not the result: they are in no key, and `gb repro` never
  compares them.

The file digests are BLAKE2b at 128 bits over the bytes and nothing
else, so we can check two of them with python's standard library and
no part of the engine, and the tool's identity against what the tool
says of itself:

<!-- run -->
```python
import hashlib
import json
import subprocess


def digest(path):
    return hashlib.blake2b(open(path, 'rb').read(), digest_size=16).hexdigest()


prov = json.load(open('filtered.rsf.prov.json'))
desc = json.loads(subprocess.run(['gbwindow', '--describe'],
                                 capture_output=True, text=True).stdout)
print('build-' + desc['build_hash'] == prov['stages'][0]['tool_hash'])
print(digest('gather.rsf')   == prov['inputs'][0]['hash'])
print(digest('filtered.rsf') == prov['output_hash'])
```

<!-- expect -->
```text
True
True
True
```

`tool_hash` is the tool's build hash: every tool is a name of the one
`gb` binary (tutorial 4), and the build writes into it, for each tool,
a digest of what that tool is built from (its own folder, the shared
C code, the compiler and the flags), which `--describe` reports. So
the two stages above carry two hashes, and an edit to `window` would
move the first alone. The input and output digests are those of the
whole files, since both are packed. A split file's digest is its
header's and its binary's, joined with `+`.

## Walk the ancestry

`gb lineage` answers "where did this come from" for a file on disk:
it reads the file's sidecar, then its inputs' sidecars, and so on back
to the raw data, and needs no flow file. `gbin --tree` is the same
call from the tool side, drawn as `gb plan --tree` draws a plan:

<!-- run -->
```sh
gb lineage figure.png
gbin --tree figure.png
```

<!-- expect -->
```text
gather.rsf    math|noise       header history, no sidecar
filtered.rsf  window|bandpass  sidecar: task filtered
figure.png    grey             sidecar: task figure
gather.rsf          header history, no sidecar
`-- filtered.rsf    sidecar: task filtered
    `-- figure.png  sidecar: task figure
```

A lineage plans nothing, so its drawing carries no verdict, only
where each row's record came from. `--boxy` and `--dot` draw the same
graph as boxes and as graphviz.

`gather.rsf` has no sidecar, since no task made it, so its row comes
from the history lines in its header, which every tool writes
(`docs/guide/data-model.md`):

<!-- run -->
```sh
head -n 2 gather.rsf
```

<!-- expect -->
```text
# math 1.0.0 n1:500 d1:0.004 n2:48 d2:0.025 label2:Offset unit2:km result:(1-2*(pi*20*(x1-sqrt(0.16+(x2/2)^2)))^2)*exp(-(pi*20*(x1-sqrt(0.16+(x2/2)^2)))^2)
# noise 1.0.0 seed:1 var:0.04 < -
```

The history names the tools and their parameters, with no digest and
no clock. That is less than a sidecar says, but it is inside the file
and goes with it through any copy: here it is the whole command that made the
gather.

## Prove it

`gb repro` reruns the flow in a scratch tree and compares every fresh
sidecar with the recorded one:

<!-- run -->
```sh
gb repro
echo "exit $?"
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155011
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
reproduced    filtered
reproduced    figure
reproduced    peak
repro: 3 of 3 reproduced
exit 0
```
<!-- expect: reproduced    filtered -->
<!-- expect: reproduced    figure -->
<!-- expect: reproduced    peak -->
<!-- expect: repro: 3 of 3 reproduced -->
<!-- expect: exit 0 -->

The scratch tree is a fresh directory under `.gabbro/`. It holds a
link to every file of the flow directory except the work directory,
the outputs, and their sidecars, so the rerun reads `flow.py` and `gather.rsf` through links,
by the same relative paths the record names, and writes its own
outputs beside them without touching ours. The rerun is `gb run`'s
own, with a cache of its own in the scratch tree; then each output is
judged, and `reproduced` means the fresh digest equals the recorded
one, bit for bit. When every output reproduced, the scratch tree is
removed and the exit is 0.

`--keep` keeps the scratch tree, so we can look inside:

<!-- run -->
```sh
gb repro --keep
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155013
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
reproduced    filtered
reproduced    figure
reproduced    peak
repro: 3 of 3 reproduced
scratch tree kept at /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155013
```
<!-- expect: repro: 3 of 3 reproduced -->
<!-- expect: scratch tree kept at -->

<!-- run -->
```sh
ls -AF .gabbro/repro-*/
rm -rf .gabbro/repro-*
```

<!-- expect -->
```text
.gabbro/
figure.png
figure.png.prov.json
filtered.rsf
filtered.rsf.prov.json
flow.py@
gather.rsf@
peak.txt
peak.txt.prov.json
```

`@` marks a link: the flow file and the recording are ours, read in
place, and never copied however large the data are. Everything else
is the rerun's, fresh outputs and sidecars beside a work directory of
its own. A kept tree is ours to remove, which the last line does.

## Five ways it fails

Each case below breaks one thing on purpose, reads the report, and
puts the thing back. The exit says which kind of failure it is: 1
when an output differs or has no record, 2 when `gb repro` refused to
rerun at all and wrote nothing. When anything did not reproduce, the
scratch tree is kept and its path printed, so the fresh outputs can be
inspected beside the recorded ones.

### A parameter changed

We raise the bandpass's high corner in `flow.py` and ask before
running anything:

<!-- run -->
```sh
sed -i.bak 's/fhi=30/fhi=40/' flow.py
gb repro || echo "exit $?"
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155014
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
differs       filtered  the packed file differs; stage 2 (bandpass): param fhi changed (30 -> 40)
differs       figure    the file differs; input filtered.rsf differs: upstream filtered differed first
reproduced    peak      the bytes agree although the key moved: input filtered.rsf differs: upstream filtered differed first
repro: 1 of 3 reproduced
scratch tree kept at /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155014
exit 1
```
<!-- expect: differs       filtered  the packed file differs; stage 2 (bandpass): param fhi changed (30 -> 40) -->
<!-- expect: differs       figure    the file differs; input filtered.rsf differs: upstream filtered differed first -->
<!-- expect: reproduced    peak      the bytes agree although the key moved: input filtered.rsf differs: upstream filtered differed first -->
<!-- expect: repro: 1 of 3 reproduced -->
<!-- expect: exit 1 -->

The cause is named once, where it happened: the filter's output
differs because one parameter of its second stage changed, named with
both values. The figure differs because its input did, and its line
points at the task that differed first rather than repeating the
cause. The pick is the instructive
line: its input moved, yet the time of the largest sample is 0.4 s at
either corner, so its bytes agree and it reproduced. `gb repro` judges
bytes; a moved key is a note, not a failure. `packed file` is the
report's name for any output that is one file, a picture or a text
file included.

We put the parameter back and remove the kept tree:

<!-- run -->
```sh
mv flow.py.bak flow.py
rm -rf .gabbro/repro-*
```

### A raw input changed

The sidecar records the digest of the recording, not the recording,
so before we change it we keep a copy. Then we add a little more
noise to it, as a second version of a recording might, and ask for the
report as data with `--json`, written outside the flow directory:

<!-- run -->
```sh
cp gather.rsf ../gather-05.rsf
gbnoise seed=2 var=0.01 < gather.rsf pack=y > new.rsf && mv new.rsf gather.rsf
gb repro --json > ../05-repro.json || echo "exit $?"
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155015
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
scratch tree kept at /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155015
exit 1
```
<!-- expect: exit 1 -->

With `--json` the report is a list of records on stdout, and the
rerun's own lines go to stderr, which is what we see. Each record
carries the verdict, the drift, and the task the difference came
from:

<!-- run -->
```python
import json

recs = json.load(open('../05-repro.json'))
print(sorted(recs[0]))
for r in recs:
    print(r['task'], r['verdict'], r['upstream'], r['drift'])
```

<!-- output -->
```text
['differs', 'drift', 'in_line', 'nondeterministic', 'notes', 'output', 'recorded', 'rerun', 'task', 'upstream', 'verdict']
filtered differs None ['input gather.rsf: a raw input changed on disk since the record (3be271b4ae7f -> 2204e8709720)']
figure differs filtered []
peak reproduced filtered []
```
<!-- expect: ['differs', 'drift', 'in_line', 'nondeterministic', 'notes', 'output', 'recorded', 'rerun', 'task', 'upstream', 'verdict'] -->
<!-- expect: filtered differs None ['input gather.rsf: a raw input changed on disk since the record ( -->
<!-- expect: figure differs filtered [] -->

The cause is named once, at `filtered`, the task that reads the
recording, with the first twelve hex digits of the recorded and the
present digest; every task below it names `filtered` as `upstream`.
The digest proves the recording changed and cannot give it back, so
we restore it from our copy, and the plan agrees it is the recorded
one:

<!-- run -->
```sh
cp ../gather-05.rsf gather.rsf
rm -rf .gabbro/repro-* ../gather-05.rsf ../05-repro.json
gb plan
```

<!-- expect -->
```text
ok    filtered
ok    figure
ok    peak
0 of 3 task(s) would run
```

### A nondeterministic action

A report that says when it was made is a common thing to write and a
nondeterministic computation. We keep the flow aside and give the
pick a timestamp; this is the whole of the new `flow.py`, in which the
import of `datetime` and the two lines of the stamp are new:

<!-- run -->
```sh
cp flow.py flow.py.bak
```

<!-- file: flow.py -->
```python
from datetime import datetime
from pathlib import Path
from gabbro import tools as T
from gabbro.flow import Task


def pick(inputs, output, params):
    ## the time of the largest sample on the zero-offset trace
    from gabbro.io import rsf
    f    = rsf.open(inputs[0])
    t    = f.axes[0]
    i1   = int(abs(f.array[0]).argmax())
    when = datetime.now().isoformat()
    Path(output).write_text(f'peak {t.o + i1 * t.d:.3f} s, measured {when}\n')


def build(f):
    filt = f.run('filtered.rsf', inputs=['gather.rsf'],
                 pipeline=[T.window(n1=250), T.bandpass(flo=5, fhi=30)])
    f.run('figure.png', inputs=[filt],
          pipeline=[T.grey(out='figure.png', title='filtered')])
    f.add(Task(name='peak', tool='py', inputs=[filt.output],
               output='peak.txt', action=pick))
```

We run it, so the record holds the stamped report, and then hold it
to that record. Two options serve here: a target, `peak`, reruns
that task and everything upstream of it and nothing else, and
`--into` names the scratch directory, which must be absent or empty:

<!-- run -->
```sh
gb run
gb plan
gb repro --into ../05-rerun peak || echo "exit $?"
cat peak.txt ../05-rerun/peak.txt
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
1 task(s) ran, 2 up to date
ok    filtered
ok    figure
ok    peak
0 of 3 task(s) would run
repro: rerunning 2 task(s) in /tmp/gb-home/gb-tutorials/05-rerun
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
2 task(s) ran, 0 up to date
differs       peak  the file differs; same key, different bytes: the computation is nondeterministic, or it reads something its key does not hold (a file not among its inputs, code the key does not reach)
repro: 0 of 1 reproduced
scratch tree kept at /tmp/gb-home/gb-tutorials/05-rerun
exit 1
peak 0.400 s, measured 2026-09-26T15:50:16.757638
peak 0.400 s, measured 2026-09-26T15:50:17.327608
```
<!-- expect: 1 task(s) ran, 2 up to date -->
<!-- expect: 0 of 3 task(s) would run -->
<!-- expect: differs       peak  the file differs; same key, different bytes: the computation is nondeterministic -->
<!-- expect: repro: 0 of 1 reproduced -->
<!-- expect: exit 1 -->

This is the most important finding `gb repro` makes, and the one
nothing else can. `gb plan` finds everything current, because it
compares each output with the cache's record of it and the bytes on
disk are the ones the run wrote. Only a rerun shows that the same
key, the same code on the same input with the same parameters, makes
different bytes. The two reports, printed last, differ by their
clocks. We put the flow back and run it, which records the pick
without its clock:

<!-- run -->
```sh
mv flow.py.bak flow.py
rm -rf ../05-rerun
gb run
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
1 task(s) ran, 2 up to date
```
<!-- expect: 1 task(s) ran, 2 up to date -->

### A sidecar lost

A sidecar is lost most often in a copy that takes the data and leaves
the `.prov.json` files behind. We remove the filter's:

<!-- run -->
```sh
rm filtered.rsf.prov.json
gb lineage --tree figure.png
gb repro || echo "exit $?"
```

<!-- output -->
```text
gather.rsf          header history, no sidecar
`-- filtered.rsf    header history, no sidecar
    `-- figure.png  sidecar: task figure
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155017
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
not recorded  filtered  no sidecar at filtered.rsf.prov.json
reproduced    figure
reproduced    peak
repro: 2 of 3 reproduced
scratch tree kept at /tmp/gb-home/gb-tutorials/05/.gabbro/repro-20260926-155017
exit 1
```
<!-- expect: `-- filtered.rsf    header history, no sidecar -->
<!-- expect: not recorded  filtered  no sidecar at filtered.rsf.prov.json -->
<!-- expect: reproduced    figure -->
<!-- expect: repro: 2 of 3 reproduced -->
<!-- expect: exit 1 -->

`gb lineage` falls back on the header's history lines and still finds
the recording, by the name `window` read (`< gather.rsf`), though with
no digest to say the file of that name is the one it read. `gb repro`
has nothing to hold the rerun of `filtered` to, so it says `not
recorded` and fails. The figure and the pick still reproduced: each is
held to its own sidecar, which records the digest of the
`filtered.rsf` it read, and the rerun's matched it.

`gb run` brings the sidecar back. An output whose sidecar is missing
is a reason to rebuild, the safe direction, since the sidecar is the
record that travels with the data; `gb why` says so, and the run makes
the output and its sidecar again:

<!-- run -->
```sh
rm -rf .gabbro/repro-*
gb why filtered.rsf
gb run
ls filtered.rsf*
```

<!-- output -->
```text
filtered will rebuild because:
  output filtered.rsf: its sidecar is missing
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
1 task(s) ran, 2 up to date
filtered.rsf
filtered.rsf.prov.json
```
<!-- expect: output filtered.rsf: its sidecar is missing -->
<!-- expect: 1 task(s) ran, 2 up to date -->
<!-- expect: filtered.rsf.prov.json -->

The filter's output came back byte for byte, so the figure and the
pick were not rerun.

### An output outside the flow directory

A figure written straight into a paper's directory beside the flow is
a natural thing to want, and a rerun of it could not be kept apart
from the original. We point the figure there:

<!-- run -->
```sh
sed -i.bak "s|'figure.png'|'../paper/figure.png'|g" flow.py
gb repro || echo "exit $?"
mv flow.py.bak flow.py
```

<!-- expect -->
```text
error: task figure writes ../paper/figure.png, which is not a path below the flow directory, so its rerun could not be kept inside a scratch tree; gb repro refuses the whole rerun and has written nothing
exit 2
```

The refusal comes before any scratch tree exists. An absolute output
path is refused the same way (one built from `__file__` is absolute),
and so is a parameter that names a path inside the flow directory
absolutely, which the rerun would read or write in place. The figure
belongs below the flow directory, and a copy into the paper's
directory belongs after the flow.

## What `gb repro` cannot prove

A reproduction is a strong claim with edges, and ADR 0021 states
them; in short:

- **A file read without being declared.** A tool or action that opens
  a file no `inputs=` names reads today's bytes through the scratch
  tree's links, and no record says what the bytes were. A change to
  it shows as a difference blamed on something else, or as
  nondeterminism when nothing else moved. The cure is to list it
  among the inputs.
- **What a raw input used to be.** The sidecar held the recording's
  digest, which proved it changed and could not give it back; we had a
  copy. A raw input named by an absolute path outside the flow
  directory is read in place, and one trusted by its stat
  (`trust='stat'`, `docs/guide/rebuild-model.md`) and edited with its
  size and modification time kept changes with nothing to say so.
- **That a match will last.** One rerun that agrees shows the bytes can
  be made again, not that they always will be. A race between threads,
  or a read of memory never written, that comes out the same way twice
  reads as reproduced. The clock above was caught because it changes
  every run.
- **A write it was not told about.** A write to a path a parameter
  names goes to a copy inside the scratch tree; a write to a path
  nothing names, one spelled out in an action's code, reaches the
  original through its link. `gb repro` names every file of the flow
  directory that changed while the rerun ran and exits 1, but it
  cannot prevent the write. The same watch sees anything else writing
  there while the rerun runs, `gb repro`'s own output included when it
  is redirected into the flow directory, so a report belongs outside
  it, as ours went to `../05-repro.json`.
- **A side output.** A file a tool writes through a parameter has no
  sidecar, so the rerun's copy is named in the report and held to
  nothing; only what a downstream task makes of it is compared
  (`docs/guide/provenance.md` shows one).
- **What the key leaves out.** The environment beyond the allowlist,
  the libraries the tools and the actions load, and the machine are in
  no record, so a reproduction on the machine that made the record
  proves less than one on another.

## What makes the result citable

A result is citable when a reader can rerun it and get the same
bytes, and `gb repro` is how the author and the reader both check.
That takes three things:

- **The flow file**, with any module of the flow's own that it
  imports: the whole description of the computation.
- **The sidecar tree**, every `.prov.json` the run left: the record a
  rerun is held to, with every tool by id and digest, every parameter
  with its defaults, and every input and output by digest. There is
  no lockfile beside it and no `gb lock`: the sidecar tree already
  records what a lockfile would, and a second file would be a second
  place for the two to disagree (ADR 0021).
- **The exact core version** that built the tools. The sidecars pin
  the build by digest, which proves a mismatch but cannot say which
  source to build, and between releases `gb --version` prints the
  last release's number for every build, so the version to cite is
  the commit the tools were built from, by its tag where it has one:

<!-- run -->
```sh
gb --version
git -C "$CHECKOUT" describe --tags --always
```

<!-- output -->
```text
gb 1.0.0
pin-2026-09-26-8-gfb901a2
```
<!-- expect: gb 1.0.0 -->

Tools built from a tree with uncommitted changes have no commit to
cite, and `git describe --dirty` says so by adding `-dirty`.

The recording travels beside these, or is named where a reader can
fetch it; the sidecars hold its digest, so the reader can check the
bytes before rerunning anything. With the flow, the recording, and the
sidecars in a fresh directory, and no outputs and no cache, `gb repro`
reruns everything and holds it to the record:

<!-- run -->
```sh
mkdir -p ~/gb-tutorials/05-cited
cp flow.py gather.rsf *.prov.json ~/gb-tutorials/05-cited/
cd ~/gb-tutorials/05-cited
ls
gb repro
echo "exit $?"
```

<!-- output -->
```text
figure.png.prov.json
filtered.rsf.prov.json
flow.py
gather.rsf
peak.txt.prov.json
repro: rerunning 3 task(s) in /tmp/gb-home/gb-tutorials/05-cited/.gabbro/repro-20260926-155019
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 0 up to date
reproduced    filtered
reproduced    figure
reproduced    peak
repro: 3 of 3 reproduced
exit 0
```
<!-- expect: repro: 3 of 3 reproduced -->
<!-- expect: exit 0 -->

That is the check a reader of the paper runs. A reader whose build of
the tools differs from ours gets the same verdicts wherever the bytes
agree, with a note on each tool task that its `tool_hash` moved
(`docs/guide/provenance.md` shows the line).

## Where next

- `docs/guide/provenance.md` explains the sidecar, the history line,
  `gb lineage`, and `gb repro`'s design in one place, with the cases
  this tutorial did not reach: side outputs, split outputs, a write
  through a link, and a run on a cluster.
- `docs/specs/gabbro-prov-1.md` is the sidecar's normative table, and
  ADR 0021 is the decision behind `gb repro`, its caveats included.
- `examples/README.md` lists eleven flows that the ci gate holds to
  `gb repro` after every change.
