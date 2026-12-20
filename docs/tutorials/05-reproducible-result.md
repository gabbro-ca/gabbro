# Tutorial 5: make a result reproducible

Updated 2026-12-18 17:25 MST

In this tutorial we make a result, read the record the engine keeps
beside it, trace it back to the data it came from, and then prove it:
`gb repro` reruns the flow apart from the original and compares every
output with its record. We watch it pass, break it on purpose in the
two ways a researcher meets most, and end with what a reader needs to
reproduce the result from a paper. It takes about thirty minutes
and needs nothing beyond tutorial 1's setup, with matplotlib for the
figure as in tutorial 2.

The flow is tutorial 2's, changed in two ways a real result needs:
the gather becomes recorded data that the flow reads rather than
makes, and a python action measures one number from the filtered
gather. Every command on this page is run by the project's tests,
and every output shown is pasted from a real run.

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
rather than a tool, keyed by its code
(`docs/guide/python-cookbook.md`, A python function as a task in a
flow, explains the form).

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

Every output has a sidecar, `<output>.prov.json`, the record `gb
repro` compares a rerun with. It is plain JSON; we print the one
beside `filtered.rsf`:

<!-- run -->
```python
import json

prov = json.load(open('filtered.rsf.prov.json'))
for k in ('schema', 'target', 'task', 'tool', 'tool_id', 'tool_hash',
          'params'):
    print(f'{k:15s}{prov[k]}')
for s in prov['stages']:
    print(f"{'stages':15s}{s['tool_id']:21s}{s['tool_hash']}  "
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
stages         window@0.2.0.dev0    build-9ca7e36e83dfbfa8264d5c4f48051fcb  46 params
stages         bandpass@0.2.0.dev0  build-2b398d93888e6d6666a067706efc5a22  7 params
               {'design': 'cascade', 'fhi': '30', 'flo': '5', 'nhi': '4', 'nlo': '4', 'pad': 'n', 'passes': '1'}
inputs         [{'hash': '3be271b4ae7ff4d92fb1456a1f8c64b4', 'path': 'gather.rsf'}]
output_hash    39c0f8719757399fb601b4920ec1adc7
env            {}
engine_version 4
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
<!-- expect: {'design': 'cascade', 'fhi': '30', 'flo': '5', 'nhi': '4', 'nlo': '4', 'pad': 'n', 'passes': '1'} -->
<!-- expect: engine_version 4 -->
<!-- expect: 46 params -->

The record says what ran (each stage of the pipeline by name,
version and build hash, the digest of what that tool is built from,
with its parameters), from
what (each input by path and digest), what came out (`output_hash`),
and the `key` the engine computed from those. The parameters are the
canonical ones, every default filled in: we wrote `flo=5, fhi=30`,
and the record holds `nhi`, `nlo` and `pad` as well, so that a
default changed later cannot change what the record means. `started`,
`elapsed_s` and `host` describe the run, not the result, and `gb
repro` never compares them. The guide reads every field and says why
it is there (`docs/guide/provenance.md`, What the sidecar records,
and why); `docs/specs/gabbro-prov-1.md` is the normative table.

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
where each row's record came from. `gather.rsf` has no sidecar, since
no task made it, so its row comes from the history lines in its
header, which every tool writes (tutorial 2 showed them with `head`):
they name the tools and their parameters, with no digest, and go with
the file through any copy. `--boxy` and `--dot` draw the same graph
as boxes and as graphviz.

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

The rerun happens in a scratch tree, a fresh directory under
`.gabbro/` that links the flow file and the recording rather than
copying them, so the rerun reads them in place, however large the
data are, and writes its own outputs without touching ours.
`reproduced` means the fresh digest equals the recorded one, bit for
bit. When every output reproduced, the scratch tree is removed and
the exit is 0; `gb repro --keep` keeps it to look inside. The guide
describes the tree (`docs/guide/provenance.md`, The shadow tree).

## Two ways it fails

Each case below breaks one thing on purpose, reads the report, and
puts the thing back. The exit says which kind of failure it is: 1
when an output differs or has no record, 2 when `gb repro` refused to
rerun at all and wrote nothing. When anything did not reproduce, the
scratch tree is kept and its path printed, so the fresh outputs can be
inspected beside the recorded ones. The guide has the other verdicts
and refusals (`docs/guide/provenance.md`, The verdicts and the exit,
and Containment). One refusal is worth knowing before we meet it:
every output must be below the flow directory, so a figure written
straight into a paper's directory (`../paper/figure.png`) or by an
absolute path is refused before anything runs, with exit 2. The copy
into the paper's directory belongs after the flow.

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
The pick reproduced all the same: its input moved, yet the largest
sample is still at 0.4 s, so its bytes agree, and `gb repro` judges
bytes. The digest proves the recording changed and cannot give it
back, so we restore it from our copy, and the plan agrees it is the
recorded one:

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

A report that says when it was made is common, and it is a
nondeterministic computation. We keep the flow aside:

<!-- run -->
```sh
cp flow.py flow.py.bak
```

Then we give the pick a timestamp, saving this as the new `flow.py`;
the import of `datetime` and the two lines of the stamp are what
changed:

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

We run it, so the record holds the stamped report, and then compare
a rerun with that record. Naming a task, `peak`, reruns that task and
everything upstream of it and nothing else, and `--into` names the
scratch directory, which must be absent or empty:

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

## What `gb repro` cannot prove

A passing check has edges, and two matter from the first day. A file
a tool or an action reads without its being named in `inputs=` is in
no record, so a change to it shows as a difference blamed on
something else, or as nondeterminism: every file a task reads belongs
among its inputs. And the environment beyond what the flow allows,
the libraries the tools load, and the machine are in no key, so a
reproduction on the machine that made the record proves less than
one on another. The guide has the whole list
(`docs/guide/provenance.md`, What `gb repro` cannot prove).

## What makes the result citable

A result is citable when a reader can rerun it and get the same
bytes, and `gb repro` is how the author and the reader both check.
That takes three things:

- **The flow file**, with any module of the flow's own that it
  imports: the whole description of the computation.
- **The sidecar tree**, every `.prov.json` the run left: the record a
  rerun is compared with, with every tool by id and digest, every
  parameter with its defaults, and every input and output by digest.
- **The exact core version** that built the tools. The sidecars hold
  the build's digest, which proves a mismatch but cannot say which
  source to build. Between releases `gb --version` prints the next
  release's number with `.dev0` on the end, the same for every build
  of main, so the version to cite is the commit the tools were built
  from, by its tag where it has one:

<!-- run -->
```sh
gb --version
git -C "$CHECKOUT" describe --tags --always
```

<!-- output -->
```text
gb 0.2.0.dev0
pin-2026-09-26-8-gfb901a2
```
<!-- expect: gb 0.2.0.dev0 -->

Tools built from a tree with uncommitted changes have no commit to
cite, and `git describe --dirty` says so by adding `-dirty`.

The recording travels beside these, or is named where a reader can
fetch it; the sidecars hold its digest, so the reader can check the
bytes before rerunning anything. With the flow, the recording, and the
sidecars in a fresh directory, and no outputs and no cache, `gb repro`
reruns everything and compares it with the record:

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
  `gb lineage`, and `gb repro` in one place, with the cases this
  tutorial did not reach: a changed parameter, a lost sidecar, side
  outputs, split outputs, a write through a link, and a run on a
  cluster.
- `docs/specs/gabbro-prov-1.md` is the sidecar's normative table.
- `examples/README.md` lists eleven flows that the project's tests
  hold to `gb repro` after every change.
