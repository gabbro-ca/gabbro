# Provenance and `gb repro`

Updated 2026-12-11 12:03 MST

Every output a flow makes carries a record of how it was made. This
page shows what the record holds, how `gb lineage` reads it back, what
is left when it is lost, what a cluster adds to it, and how `gb repro`
reruns a flow and holds every output to its record, with each way it
refuses and what it cannot prove. In daily use: for a figure found
weeks later, `gb lineage --tree figure.png` shows what it was made
from, and `figure.png.prov.json` holds the parameters. The sidecar's
normative table is `docs/specs/gabbro-prov-1.md`.

To follow along, from the root of a built checkout:

<!-- session: slurm -->
<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/provenance/qc/data && cd ~/gb-guide/provenance/qc
```

The outputs below that involve SLURM come from a real one-node
cluster (SLURM 23.11.4, with accounting); the project's checks run
the same blocks against a stubbed scheduler.

Most of the page uses one small flow, a quality-control step on
windowed data. Eight windows of a signal whose amplitude grows from
one window to the next are raw data the flow reads; `winselect` keeps
the quieter half and writes which windows it kept to a side output
through `keepout=`, `stack` sums the kept windows into a split output,
and a python action counts them:

<!-- run -->
```sh
gbmath n1=100 n2=4 n3=8 d3=1 result="(1+x3)*sin(0.3*x1+x2)" \
    | gbnoise seed=3 var=0.1 pack=y > data/windows.rsf
```

<!-- file: flow.py -->
```python
from pathlib import Path
from gabbro import tools as T
from gabbro.flow import Task


def count(inputs, output, params):
    from gabbro.io import rsf
    n = rsf.open(inputs[0]).axes[2].n
    Path(output).write_text(f'{n} windows kept\n')


def build(f):
    kept = f.run('out/kept.rsf', inputs=['data/windows.rsf'],
                 pipeline=[T.winselect(keep=50, keepout='out/kept-index.rsf')])
    f.run('out/stack.rsf', inputs=[kept], pipeline=[T.stack(axis=3)],
          pack=False)
    f.add(Task(name='count', tool='py', inputs=[kept.output],
               output='out/count.txt', action=count))
```

<!-- run -->
```sh
gb run --jobs 2
cat out/count.txt
```

<!-- expect -->
```text
local pool: 2 cpus (--jobs)
3 task(s) ran, 0 up to date
4 windows kept
```

## What the sidecar records, and why

Every output a flow makes gets one sidecar beside it,
`<output>.prov.json`, written by the engine when the task finishes.
`docs/specs/gabbro-prov-1.md` lists every field. What matters in
use:

- **It goes with the output.** `gb lineage` and `gb repro` read
  sidecars and never the cache (`.gabbro/cache.db`), so a directory of
  results copied with its sidecars carries its own record.
- **It holds the parts of the key, not only the key.** Each tool by
  name and version (`tool_id`) and by the digest of what it was built
  from (`tool_hash`, `build-` and the build hash its `--describe`
  reports; the digest of its binary for a tool that reports none),
  per stage; the parameters with every default filled
  in; each input by path and digest. That is what lets `gb repro` name
  a parameter, a tool build, or an input as the cause of a difference.
  For a tool task the flat fields name the pipeline as a whole: `tool`
  and `tool_id` join the stage names with `|` (`spike|scale`),
  `tool_hash` is null, and `params` is empty; each entry of `stages`
  carries its own `tool_id`, `tool_hash`, and parameters, every
  default filled in.
- **Its digests are of content**: BLAKE2b at 128 bits of the bytes,
  of the file, or for a split file of the header and of the binary,
  joined with `+`. A python action has no binary, and its
  `tool_hash` is its code identity, `py-` and a digest. Two of the
  digests can be checked with python's `hashlib` alone, and the tool's
  against what the tool says of itself:

<!-- run -->
```python
import hashlib, json, subprocess


def b2(path):
    return hashlib.blake2b(open(path, 'rb').read(), digest_size=16).hexdigest()


kept  = json.load(open('out/kept.rsf.prov.json'))
stage = kept['stages'][0]
print(kept['tool'], kept['tool_id'], kept['tool_hash'], kept['params'])
print(stage['tool_id'], sorted(stage['params']))
print('input ', kept['inputs'][0]['hash'] == b2('data/windows.rsf'))
print('output', kept['output_hash'] == b2('out/kept.rsf'))
desc  = json.loads(subprocess.run(['gbwinselect', '--describe'],
                                  capture_output=True, text=True).stdout)
print('tool  ', stage['tool_hash'] == 'build-' + desc['build_hash'])
for name in ('out/stack.rsf', 'out/count.txt'):
    prov = json.load(open(name + '.prov.json'))
    print(name, prov['tool'], prov['tool_hash'], prov['output_hash'])
```

<!-- output -->
```text
winselect winselect None {}
winselect@0.2.0.dev0 ['keep', 'keepout', 'lta', 'mem', 'stat', 'thresh']
input  True
output True
tool   True
out/stack.rsf stack None d2d97ae09444d11f5fd0299a5578c01b+b7d022a22a475bc8670b75011f5cd171
out/count.txt py py-9c6779cc6ddb12dbb5fed2196e9c3f08 4f88650504508f7b5b3cf3fa4cb3e37d
```
<!-- expect: winselect winselect None {} -->
<!-- expect: winselect@0.2.0.dev0 ['keep', 'keepout', 'lta', 'mem', 'stat', 'thresh'] -->
<!-- expect: input  True -->
<!-- expect: output True -->
<!-- expect: tool   True -->
<!-- expect: out/stack.rsf stack None -->
<!-- expect: out/count.txt py py- -->

- **It keeps facts about the run apart from the result.** `started`,
  `elapsed_s`, and `host`, and on a cluster `slurm_job` and
  `max_rss_mb`, are in no key and never compared by `gb repro`, so a
  result made on a cluster reproduces on a laptop of the same kind of
  processor. Across kinds it may not, bit for bit: a compiler for
  arm64 (an Apple-silicon Mac) fuses a multiply and an add into one
  rounding where one for x86-64 (most clusters) rounds twice, so the
  numerical tools can write outputs that differ in their last bits,
  and `gb repro` reports them as differing.
- **It describes the bytes beside it.** A task that fails removes its
  output, its binary, and its sidecar together, and `gb clean` removes
  all three.

## The history line, for when the sidecar is lost

Every tool also writes one line into the header of what it writes,
`# tool version params < inputs` (`docs/guide/data-model.md`). It
travels inside the file, so after a copy that loses the sidecar it
still says which tools made the file, with which parameters, from
which named inputs. We move two sidecars aside:

<!-- run -->
```sh
head -n 4 out/stack.rsf
mkdir -p ../aside
mv out/stack.rsf.prov.json out/count.txt.prov.json ../aside/
gb lineage out/stack.rsf
gb lineage out/count.txt
mv ../aside/*.prov.json out/
```

<!-- expect -->
```text
# math 0.2.0.dev0 n1:100 n2:4 n3:8 d3:1 result:(1+x3)*sin(0.3*x1+x2)
# noise 0.2.0.dev0 seed:3 var:0.1 < -
# winselect 0.2.0.dev0 keep:50 keepout:out/kept-index.rsf < data/windows.rsf
# stack 0.2.0.dev0 axis:3 < out/kept.rsf
data/windows.rsf  math|noise           header history, no sidecar
out/kept.rsf      winselect            sidecar: task kept
out/stack.rsf     math|noise|winselect|stack header history, no sidecar
out/count.txt  (raw)                raw: no record
```

The history is enough to find the ancestry and make the file again,
and is less than a sidecar in three ways. It has no digests, so it
cannot say the file of that name is the one that was read. It
flattens: `stack.rsf`'s node carries the whole chain, where its
sidecar would have drawn one step. And a file with no header, a
picture or the text file here, has nothing to fall back on: without
its sidecar it is a leaf with no record.

## `gb lineage`

`gb lineage FILE` walks from one file to the raw data: the file's
sidecar names its inputs, their sidecars name theirs, and a file with
no sidecar contributes its history lines, or is a leaf when it has
neither. It needs no flow file and loads none, and works from any
directory. With no option it lists the ancestors; `--tree`, `--boxy`,
and `--dot` draw them as `gb plan` does, and `gbin --tree FILE` (or
`--boxy`, `--dot`) is the same call from the tool side:

<!-- run -->
```sh
gb lineage --tree out/stack.rsf
```

<!-- expect -->
```text
data/windows.rsf       header history, no sidecar
`-- out/kept.rsf       sidecar: task kept
    `-- out/stack.rsf  sidecar: task stack
```

A lineage draws the record as it stands and verifies nothing: had the
raw windows been replaced since, the drawing would be the same. To
hold a file to its record, we use `gb plan --verify hash` against the
cache, or `gb repro` against the sidecars.

## `gb status` amends the record

A sidecar is written once, by the engine, with one exception: on a
cluster, `gb status` adds what only the scheduler knows once the job
is over, the peak memory `sacct` reports, as `max_rss_mb`, and
touches nothing else (the job itself already recorded the node and
the job id). It is the input to `gb resources suggest`
(`docs/guide/resources-and-executors.md`). In a flow directory of its
own:

<!-- run -->
```sh
mkdir -p ~/gb-guide/provenance/cluster && cd ~/gb-guide/provenance/cluster
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    raw = f.run('raw.rsf', pipeline=[T.spike(n1=1000, n2=10, k1=300),
                                     T.noise(seed=1, var=0.01)])
    f.run('smooth.rsf', inputs=[raw], pipeline=[T.smooth(rect1=5)])
```

<!-- run -->
```sh
gb run --executor slurm
ids=$(python3 -c "import json; print(','.join(
    json.load(open('.gabbro/slurm_jobs.json'))['jobs'].values()))")
while squeue -h -j "$ids" 2>/dev/null | grep -q .; do sleep 5; done
gb plan
```

<!-- output -->
```text
submitted 2 job(s): raw=159 smooth=160
logs are written to .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
ok    raw
ok    smooth
0 of 2 task(s) would run
```
<!-- expect: 0 of 2 task(s) would run -->

<!-- run -->
```sh
gb status
```

<!-- output -->
```text
done        raw              159   00:00:00       3.36M  vm
done        smooth           160   00:00:00       3.35M  vm
2 done
2 sidecar(s) amended from sacct
```
<!-- expect: 2 done -->
<!-- expect: sidecar(s) amended from sacct -->

<!-- run -->
```python
import json

prov = json.load(open('smooth.rsf.prov.json'))
print({k: prov.get(k) for k in ('host', 'slurm_job', 'max_rss_mb')})
```

<!-- output -->
```text
{'host': 'vm', 'slurm_job': '160', 'max_rss_mb': 3.35}
```

None of the three is in the key or compared by `gb repro`, so the
cluster's results reproduce on the machine in front of us, under
the local pool:

<!-- run -->
```sh
gb repro --jobs 2
```

<!-- output -->
```text
repro: rerunning 2 task(s) in /tmp/gb-home/gb-guide/provenance/cluster/.gabbro/repro-20260926-155027
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date
reproduced    raw
reproduced    smooth
repro: 2 of 2 reproduced
```
<!-- expect: reproduced    raw -->
<!-- expect: reproduced    smooth -->
<!-- expect: repro: 2 of 2 reproduced -->

## `gb repro`

`gb repro [-f flow.py] [--jobs N] [--into DIR] [--keep] [--json]
[targets...]` reruns the flow apart from the original and holds every
output to its sidecar. A target is a task name or an output path, and
is rerun with everything upstream of it and nothing else; none means
every task. A task whose sidecar is lost is still rerun, and is
reported `not recorded`, since there is nothing to hold it to; the
tasks below it are compared as usual.

The engine never changes directory, so every path in a flow is
relative to the directory `gb` runs in. `gb repro` reruns in a
scratch tree laid out like the flow directory, so the rerun uses the
same relative paths as the original (and writes the same history
lines), never overwrites what it is held to, and never copies the raw
data.

### The shadow tree

The scratch tree is a fresh `.gabbro/repro-<time>`, or the `--into`
directory, which must be absent or empty. Every entry of the flow
directory is linked into it except the work directory and the
outputs with their binaries and sidecars; a directory holding any of
those is made real and mirrored the same way, one level down. The
tree is removed when everything reproduced, unless we `--keep` it:

<!-- run -->
```sh
cd ~/gb-guide/provenance/qc
gb repro --jobs 2 --keep
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-guide/provenance/qc/.gabbro/repro-20260926-155027
local pool: 2 cpus (--jobs)
3 task(s) ran, 0 up to date
reproduced    kept
reproduced    stack  the header differs only in its in= line (split layout)
reproduced    count
repro: 3 of 3 reproduced
side outputs: out/kept-index.rsf; the rerun wrote them through parameters, not as task outputs, so they have no sidecars and gb repro does not compare them
scratch tree kept at /tmp/gb-home/gb-guide/provenance/qc/.gabbro/repro-20260926-155027
```
<!-- expect: reproduced    kept -->
<!-- expect: reproduced    stack  the header differs only in its in= line (split layout) -->
<!-- expect: reproduced    count -->
<!-- expect: repro: 3 of 3 reproduced -->
<!-- expect: side outputs: out/kept-index.rsf; the rerun wrote them through parameters, not as task outputs, so they have no sidecars and gb repro does not compare them -->

<!-- run -->
```sh
(cd .gabbro/repro-* && ls -AF . out)
```

<!-- expect -->
```text
.:
.gabbro/
data@
flow.py@
out/

out:
count.txt
count.txt.prov.json
kept-index.rsf
kept.rsf
kept.rsf.prov.json
stack.rsf
stack.rsf.prov.json
```

`data` holds no output, so it is one link, and the raw windows are
read in place however large they are. `out` holds outputs, so it is
real, and everything in it is the rerun's. `kept-index.rsf` is a copy:
a file a parameter names inside the flow directory, and that is not a
declared output, is copied rather than linked, so a tool may read or
write it without touching the original.

### Side outputs and split outputs

The report above carries two notes. The side output `kept-index.rsf`
was written through a parameter, so it has no sidecar: `gb repro`
names it and compares nothing, and only what a downstream task makes
of it is held to a record.

`stack.rsf` is split, and its header's `in=` names its binary under
the `GB_DATAPATH` mirror of the header's own path, which differs in
the scratch tree. So a split output counts as reproduced when its
binary matches and its two headers agree once `in=` is struck from
both, and the report says so. A kept tree is ours to remove, and its
split binaries stay in the mirror after we remove it:

<!-- run -->
```sh
rm -rf .gabbro/repro-*
gb orphans | grep -A1 '/.gabbro/repro-' |
    sed "s|$GB_DATAPATH|\$GB_DATAPATH|g; s|$PWD|\$PWD|g"
```

<!-- output -->
```text
orphan         1.6K  $GB_DATAPATH$PWD/.gabbro/repro-20260926-155027/out/stack.rsf@
                     header gone:      $PWD/.gabbro/repro-20260926-155027/out/stack.rsf
1 binaries in place, 1 stale (1.6K), 0 other, under $GB_DATAPATH
```
<!-- expect: header gone: -->

`gb orphans --remove --yes` deletes them, with every other stale
binary under `GB_DATAPATH` that no header under the current directory
names (`docs/guide/data-model.md`).

### Containment

`gb repro` itself writes nothing under the flow directory. It refuses
before anything runs, in one sentence, with exit 2 and no scratch
tree left behind, when:

- an output is an absolute path or climbs out with `..` (an output
  path built from `__file__` is absolute, and is refused the same
  way);
- a parameter names a path inside the flow directory absolutely;
- a raw input or a parameter path climbs out with `..` (from the
  scratch tree it would name another file);
- the `--into` directory is neither absent nor empty;
- the flow loaded in the scratch tree declares other tasks, outputs,
  or inputs than it does in the flow directory.

<!-- run -->
```sh
sed -i.bak "s|'out/stack.rsf'|'../stack.rsf'|" flow.py
gb repro || echo "exit $?"
sed "s|'out/stack.rsf'|str(Path(__file__).parent / 'out/stack.rsf')|" \
    flow.py.bak > flow.py
(gb repro 2>&1 || echo "exit $?") | sed "s|$PWD|\$PWD|"
mv flow.py.bak flow.py
old="keepout='out/kept-index.rsf'"
new="keepout=str(Path('out/kept-index.rsf').absolute())"
sed -i.bak "s|$old|$new|" flow.py
gb repro || echo "exit $?"
mv flow.py.bak flow.py
mkdir -p ../busy && touch ../busy/x
gb repro --into ../busy || echo "exit $?"
```

<!-- output -->
```text
error: task stack writes ../stack.rsf, which is not a path below the flow directory, so its rerun could not be kept inside a scratch tree; gb repro refuses the whole rerun and has written nothing
exit 2
error: task stack writes $PWD/out/stack.rsf, which is not a path below the flow directory, so its rerun could not be kept inside a scratch tree; gb repro refuses the whole rerun and has written nothing
exit 2
error: task kept names /tmp/gb-home/gb-guide/provenance/qc/out/kept-index.rsf in keepout=, a path inside the flow directory given absolutely, so its rerun would read or write the original there; gb repro refuses the whole rerun and has written nothing
exit 2
error: --into ../busy is not empty; gb repro builds its scratch tree only in an absent or empty directory
exit 2
```
<!-- expect: error: task stack writes ../stack.rsf, which is not a path below the flow directory, so its rerun could not be kept inside a scratch tree; gb repro refuses the whole rerun and has written nothing -->
<!-- expect: error: task stack writes $PWD/out/stack.rsf, which is not a path below the flow directory -->
<!-- expect: in keepout=, a path inside the flow directory given absolutely, so its rerun would read or write the original there; gb repro refuses the whole rerun and has written nothing -->
<!-- expect: error: --into ../busy is not empty; gb repro builds its scratch tree only in an absent or empty directory -->

The last check catches a build that reads what it writes. A flow that
globs its own outputs to decide its tasks declares one graph where
the outputs exist and another in a scratch tree, where they do not:

<!-- run -->
```sh
mkdir -p ~/gb-guide/provenance/glob && cd ~/gb-guide/provenance/glob
```

<!-- file: flow.py -->
```python
import glob
from gabbro import tools as T


def build(f):
    for k in (2, 5):
        f.run(f'part/k{k}.rsf', pipeline=[T.spike(n1=10, k1=k)])
    parts = sorted(glob.glob('part/*.rsf'))
    if parts:
        f.run('all.rsf', inputs=parts, pipeline=[T.add()])
```

<!-- run -->
```sh
gb run --jobs 2
gb run --jobs 2
gb repro || echo "exit $?"
```

<!-- expect -->
```text
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date
local pool: 2 cpus (--jobs)
1 task(s) ran, 2 up to date
error: the flow declares another graph in the scratch tree than here (task all is missing there); its build depends on files it writes, so it cannot be rerun apart from them
exit 2
```

The two runs show the flaw on their own: the first declared two
tasks, the second three.

### The verdicts and the exit

Each target gets one line, in `gb plan`'s idiom (verdict, task,
reason), then the tally `repro: N of M reproduced`:

| verdict | when |
|---|---|
| `reproduced` | the fresh output digest equals the recorded one, or a split output differs only in its header's `in=` line |
| `differs` | anything else, with the half that moved and why |
| `not recorded` | the task has no sidecar, or one that cannot be read |

A `differs` line names what moved (the header, the binary, or both;
the packed file; or the layout, split in one and packed in the
other), then the cause. When the key did not move, the cause is `same
key, different bytes: the computation is nondeterministic, or it
reads something its key does not hold`, a file it was not given as an
input or code the key does not reach. Otherwise it is the parts of the
key that drifted: `tool_id` or `tool_hash`, a parameter by name and
stage with both values, a raw input changed on disk, `env`, or
`engine_version`. A difference inherited from upstream is named once,
at the task that differed first, and every descendant points at it. A
`reproduced` line whose key moved says what moved, as a note. On a
split output, a changed parameter moves both halves:

<!-- run -->
```sh
cd ~/gb-guide/provenance/qc
sed -i.bak 's/axis=3/axis=2/' flow.py
gb repro --jobs 2 || echo "exit $?"
mv flow.py.bak flow.py
```

<!-- output -->
```text
repro: rerunning 3 task(s) in /tmp/gb-home/gb-guide/provenance/qc/.gabbro/repro-20260926-155029
local pool: 2 cpus (--jobs)
3 task(s) ran, 0 up to date
reproduced    kept
differs       stack  the header and the binary differ; stage 1 (stack): param axis changed (3 -> 2)
reproduced    count
repro: 2 of 3 reproduced
side outputs: out/kept-index.rsf; the rerun wrote them through parameters, not as task outputs, so they have no sidecars and gb repro does not compare them
scratch tree kept at /tmp/gb-home/gb-guide/provenance/qc/.gabbro/repro-20260926-155029
exit 1
```
<!-- expect: differs       stack  the header and the binary differ; stage 1 (stack): param axis changed (3 -> 2) -->
<!-- expect: repro: 2 of 3 reproduced -->
<!-- expect: exit 1 -->

`pack=` is in no key, so a flow edited from `pack=False` to
`pack=True` for a task reports `the layout differs (split in one,
packed in the other)` and says the flow now asks for another layout
than the record has, rather than calling the computation
nondeterministic.

A lost sidecar reads `not recorded`, and the tasks below it still
reproduce:

<!-- run -->
```sh
mv out/kept.rsf.prov.json ../kept.rsf.prov.json
gb repro --jobs 2 > ../report.txt 2>&1 || echo "exit $?"
grep -e '^not recorded' -e '^reproduced' -e '^repro: [0-9]' ../report.txt
mv ../kept.rsf.prov.json out/
```

<!-- expect -->
```text
exit 1
not recorded  kept   no sidecar at out/kept.rsf.prov.json
reproduced    stack  the header differs only in its in= line (split layout)
reproduced    count
repro: 2 of 3 reproduced
```

The exit is 0 when every target reproduced, 1 when any differs or is
not recorded, and 2 for a refusal or a usage error, a flow that does
not load included. When anything did not reproduce, the scratch tree
is kept and its path printed. `--json` prints the report on stdout as
one record per target (the verdict, the half that moved, the drift,
the upstream task, the notes, and the recorded and fresh keys and
digests); the rerun's own lines go to stderr.

### Watching the flow directory

Before the rerun and after it, `gb repro` lists every file and link
under the flow directory (less the work directory and the scratch
tree) by size, modification time, and inode; any change is named on
stderr and makes the exit 1. It is the one defence against a write
nothing declared, such as an action that appends to a log by a name
spelled in its code:

<!-- run -->
```sh
mkdir -p ~/gb-guide/provenance/watch && cd ~/gb-guide/provenance/watch
```

<!-- file: flow.py -->
```python
from pathlib import Path
from gabbro.flow import Task


def note(inputs, output, params):
    with open('log.txt', 'a') as log:
        log.write('ran\n')
    Path(output).write_text('done\n')


def build(f):
    f.add(Task(name='note', tool='py', inputs=[], output='note.txt',
               action=note))
```

<!-- run -->
```sh
gb run --jobs 1
gb repro --jobs 1 > report.txt 2>&1 || echo "exit $?"
grep -e 'repro:' -e warning report.txt
cat log.txt
```

<!-- output -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
exit 1
repro: rerunning 1 task(s) in /tmp/gb-home/gb-guide/provenance/watch/.gabbro/repro-20260926-155029
repro: 1 of 1 reproduced
warning: 1 file(s) under /tmp/gb-home/gb-guide/provenance/watch changed while the rerun ran: log.txt. a task that writes a file no output or parameter names writes the original through the scratch tree's link to it; something else working here would show the same
ran
ran
```
<!-- expect: repro: 1 of 1 reproduced -->
<!-- expect: changed while the rerun ran: log.txt. a task -->
<!-- expect: exit 1 -->

The output reproduced, and the run failed anyway: `log.txt` exists
in the flow directory, so the scratch tree links it, and the rerun's
append went through the link into the original, which now holds two
lines. `report.txt` grew in the flow directory too, but it is `gb
repro`'s own output, which the watch leaves out.

### What it costs

A repro is a full rerun of the selected tasks and everything upstream
of them; targets bound it, and there is no comparison without
running. Each file a parameter names is copied whole, which is cheap
for side outputs and tables and not for a large file passed by
parameter rather than as an input.

## What `gb repro` cannot prove

A reproduction is a strong claim with edges:

- **An undeclared read.** A file opened by a tool or action and named
  by no input is read through the links as it is now, and no record
  holds its digest; a change to it is blamed on something else, or
  reads as nondeterminism.
- **A raw input's past.** A raw input has no sidecar; its digest lives
  in its consumer's, which proves a change and cannot undo it. A raw
  input outside the flow directory, named absolutely, is read in
  place, and one trusted by its stat and edited with its size and
  modification time kept changes with nothing to say so.
- **Nondeterminism that agrees this time.** One matching rerun shows
  the bytes can be made again, not that they always will be.
- **A write through a path nothing names.** It reaches the original
  through its link, as above; `gb repro` names it afterwards and
  cannot prevent it.
- **A side output.** It is named and never compared.
- **What the key leaves out.** The environment beyond the allowlist,
  the libraries a tool or an action loads, and the machine are in no
  record, so a reproduction on the machine that made the record proves
  less than one on another.

A different build of the tools is in the record, as `tool_hash`, and
does not by itself fail a reproduction: the verdict follows the bytes,
and the moved hash is a note. A tool's `tool_hash` is its build hash
(ADR 0076), which moves with its own source, the shared C code, the
compiler and the flags, and not with the bytes of `gb` alone. This is
one line of the report when a flow of two tasks (`spike`, then
`window`) is held to a build of the same tree made with `CFLAGS=-O1`
(not a block the runner repeats):

```text
reproduced    win  the bytes agree although the key moved: stage 1 (window): tool_hash build-e86c69 -> build-383971: the window build (its source, compiler or flags) changed since the record
```

That is why the core version belongs in a citation beside the flow
and the sidecars: the digest proves a build differs, and only the
version says which source to build.
