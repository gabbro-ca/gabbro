# The rebuild model and `gb why`

Updated 2026-12-06 23:13 MST

This page explains how the flow engine decides that an output is
current, what it compares to decide, how hard it looks at a file
before trusting it, and what `gb why` says for each reason a task
must run, with real output for each case. It ends with what the
engine deliberately does not track, which is as much a part of the
model as what it does. The normative pieces are elsewhere: the key's
formula in `PLAN.md` sect. 6.4 (as amended 2026-09-26), the sidecar
in `docs/specs/gabbro-prov-1.md`, and the behaviour itself in the
suites that specify it, `tests/flow/scenarios.py` and
`tests/flow/adversarial.py` (`tests/flow/README.md` is their tour).

## When a task runs

A task runs when either of two things is true, and not otherwise:

1. its key is not in the cache, or
2. its key is in the cache, but the output the cache recorded under
   it is missing or no longer hashes to what was recorded.

The second condition is what makes "change a parameter, run, change
it back" safe: the old key is found, but the file on disk holds the
other run's bytes, and the engine rebuilds instead of trusting the
key alone. At plan time, a task downstream of one that will run is
marked to run as well, without its key being computed, because its
input does not yet have the content it will have. At run time the
engine decides again after each upstream task finishes, so a producer
that rebuilds to byte-identical output spares its consumers (an
example below shows it).

A run can be interrupted at any time, with Ctrl-C or a SIGINT to its
process group, and `gb run` again continues from where it stopped:
every task that finished is recorded, and no output is left without
its record. A tool that was running takes the interrupt and its
output is removed. A python action cannot be stopped in the middle
of a pool, so the run says which tasks it waits for and records each
as it finishes; a second interrupt ends the wait and removes their
outputs. One task at a time, the action takes the interrupt where it
is and its output is removed. The run says in a line or two that it
was interrupted and what was running, and exits with status 130. An
interrupt that comes earlier, while `gb` is still starting or the flow
file is being loaded, ends any verb in the one line `interrupted`,
with the same status.

## The task key

The key is a digest of six components:

$$\begin{aligned}\text{key} = H(&\text{tool} \thinspace\Vert\thinspace \text{params} \thinspace\Vert\thinspace \text{inputs} \cr &\Vert\thinspace \text{env} \thinspace\Vert\thinspace \text{engine} \thinspace\Vert\thinspace \text{output})\end{aligned}$$

- **Tool identity**: the tool's name and version (`window@0.1.0`)
  plus its build hash, a digest of what the tool is built from (its
  own folder `tools/<name>/`, all of the shared C code, the compiler
  and the flags), which the tool reports in its `--describe`; so a
  tool rebuilt without a version bump still invalidates, and a change
  to one tool invalidates that tool alone. A tool that reports no
  build hash (a sibling package's, a third party's) is keyed by the
  digest of its binary instead. For a pipeline, one per stage. A
  tool that hands its work to the python package (`gbconvert`,
  `gbgrey`, `gbwiggle`, `gbgraph`, `gbpickdisp`, `gbraytomo`, and
  `gbin` on a chunkstore) also carries a digest of the package's
  python source, found as the launcher finds the package, so an edit
  to the python alone rebuilds what it wrote.
- **Canonical parameters**: the parameters as the tool sees them, as
  command-line text, with every declared default filled in, sorted.
  So `n1=400` and `n1=400, f1=0` are one task when `f1` defaults to 0,
  and `j1=2` and `j1='2'` are one task. For a pipeline, one set per
  stage.
- **Input digests**: the content of every input, the header and the
  binary it names (joined with `+` for a split file), taken through
  the tiers below. A directory, a zarr store say, is one input or
  output, digested by every file in it with its path inside it.
- **Environment subset**: only the variables on the flow's allowlist,
  which is empty unless the flow appends to `f.allowlist` in
  `build()`. A variable whose name looks like a secret's (`TOKEN`,
  `KEY`, `PASSW` and the like) is keyed by a digest of its value, so a
  change to it rebuilds, and the digest is all the cache and the
  sidecar record.
- **Engine version**: a constant raised only when the meaning of the
  key changes; every record made under another version misses.
- **Output**: the path the task writes, so two tasks with the same
  computation and different outputs (a duplicate element in `f.map`)
  are two keys and two records. This component joined on 2026-09-26,
  which moved the engine version to 2; the build hash took the place
  of the binary's digest on 2026-12-04, which moved it to 3:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
python3 -c "from gabbro.flow import ENGINE_VERSION; print(ENGINE_VERSION)"
```

<!-- expect -->
```text
3
```

The digests are BLAKE2b at 128 bits. Every tool is a name of the one
`gb` binary, but a tool's identity is not the digest of `gb`: it is
the tool's build hash, which the build writes into `gb` for each tool
from that tool's folder, all of `src/libgb` and `src/cli`, the
vendored fft, every header under `tools/`, the build file, and the
compiler with its version, target and flags (ADR 0076,
`docs/design/per-tool-hash.md`). Each tool reports its own:

<!-- run -->
```sh
gbwindow --describe | tr ',' '\n' | grep build_hash
```

<!-- output -->
```text
"build_hash":"9ca7e36e83dfbfa8264d5c4f48051fcb"
```
<!-- expect: "build_hash":" -->

So an edit to one tool's `main.c` reruns the tasks of that tool and
what is downstream of them, and nothing else. We checked that with a
finished flow of four tasks: `spk` (`spike`), then `win` (`window`)
and `sm` (`smooth`) on it, and `wsm` (`scale`) on `win`, planned
again after an edit to `tools/window/main.c` and a rebuild
(`tests/flow/test_tool_hash.py` does the same); this is the output,
not a block the runner repeats:

```text
ok    spk
run   win  stage 1 (window): tool changed
ok    sm
run   wsm  upstream win will rebuild
2 of 4 task(s) would run
```

The shared code is hashed into every tool whole, with no guess at
which file a tool includes: an edit to anything in `src/libgb` or
`src/cli`, another compiler, or another flag moves every tool's hash,
and every tool task reruns. A `tool.toml` edit does the same, since
it regenerates the shared registry `src/cli/tools.c`. A rebuild with
no change gives the same hashes, and so does a build of the same tree
in another directory, although that `gb` has other bytes (its debug
map holds the path of each object). On macOS a rebuild with no change
also gives the same `gb`, since the link takes `ZERO_AR_DATE=1` and
writes no object times into it (`make linkrepro` checks it; #240). A
rebuild with another compiler or other flags reruns every tool task of
a finished project; an installed build kept for the length of a
project avoids that.

## What `gb why` says, case by case

`gb why` takes a task name or an output path and prints the chain
from that task back to the first cause. We build a two-task flow over
a raw input and change one thing at a time. From the checkout root:

<!-- run -->
```sh
mkdir -p ~/gb-guide/rebuild-model/tasks && cd ~/gb-guide/rebuild-model/tasks
gbspike n1=1000 n2=10 k1=300 | gbnoise seed=1 var=0.01 pack=y > raw.rsf
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    f.allowlist.append('GB_SITE_SWITCH')
    wind = f.run('wind.rsf', inputs=['raw.rsf'],
                 pipeline=[T.window(n1=400, j1=2)])
    f.run('smooth.rsf', inputs=[wind], pipeline=[T.smooth(rect1=3)])
```

**Never run.**

<!-- run -->
```sh
gb why smooth.rsf
gb run --jobs 2
```

<!-- expect -->
```text
smooth will rebuild because:
  upstream wind will rebuild
  ... which rebuilds because:
    this task has not run before
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date
```

**A default stated explicitly** changes nothing, because the key
already held it:

<!-- run -->
```sh
sed -i.bak 's/j1=2)/j1=2, f1=0)/' flow.py
gb plan
```

<!-- expect -->
```text
ok    wind
ok    smooth
0 of 2 task(s) would run
```

**A parameter changed** is named, with its stage, old and new:

<!-- run -->
```sh
sed -i.bak 's/rect1=3/rect1=5/' flow.py
gb why smooth.rsf
gb run --jobs 2
```

<!-- expect -->
```text
smooth will rebuild because:
  stage 1 (smooth): param rect1 changed (3 -> 5)
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
```

**An input touched** but not changed costs a rehash and no rebuild:
the new modification time misses the stat fingerprint, the content
is read, and its digest is the recorded one:

<!-- run -->
```sh
touch raw.rsf
gb plan
```

<!-- expect -->
```text
ok    wind
ok    smooth
0 of 2 task(s) would run
```

**An input changed** is named with both digests, the first twelve hex
digits of each, and the chain walks down from it:

<!-- run -->
```sh
gbspike n1=1000 n2=10 k1=300 | gbnoise seed=2 var=0.01 pack=y > raw.rsf
gb why smooth.rsf
gb run --jobs 2
```

<!-- output -->
```text
smooth will rebuild because:
  upstream wind will rebuild
  ... which rebuilds because:
    input raw.rsf changed (288a2269db0d -> 53f768965d9a)
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date
```
<!-- expect: ... which rebuilds because: -->
<!-- expect: input raw.rsf changed ( -->
<!-- expect: 2 task(s) ran, 0 up to date -->

For a split input the digest has two halves, header and binary, and
the phrase names the half that moved. We make one in a flow of its
own, then change one byte of its binary in the `GB_DATAPATH` mirror,
behind a header that does not change:

<!-- run -->
```sh
mkdir -p ~/gb-guide/rebuild-model/split && cd ~/gb-guide/rebuild-model/split
gbspike n1=100 n2=4 k1=30 > raw.rsf
printf '%s\n' 'from gabbro import tools as T' '' '' 'def build(f):' \
    "    f.run('wind.rsf', inputs=['raw.rsf'], pipeline=[T.window(n1=50)])" \
    > flow.py
gb run --jobs 1
python3 -c "
from gabbro.io import rsf
p = rsf.open('raw.rsf').binary_path
data = bytearray(p.read_bytes())
data[0] ^= 0x01
p.write_bytes(data)"
gb why wind.rsf
cd ~/gb-guide/rebuild-model/tasks
```

<!-- output -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
wind will rebuild because:
  input raw.rsf changed (binary 1e4119000510 -> ca1db195b9d4)
```
<!-- expect: input raw.rsf changed (binary -->

**An allowlisted variable changed** is named, with its old and new
values (only its name when the name says it holds a secret, `TOKEN`,
`KEY`, `PASSWORD` and the like); here it was unset when `wind` ran:

<!-- run -->
```sh
GB_SITE_SWITCH=b gb why wind.rsf
```

<!-- expect -->
```text
wind will rebuild because:
  env GB_SITE_SWITCH set (b)
```

**An output corrupted** after it was recorded, or **deleted**. The
corrupted `wind` rebuilds to the bytes it had before, so at run time
`smooth`, planned to run, is spared:

<!-- run -->
```sh
printf 'x' >> wind.rsf
gb why smooth.rsf
gb run --jobs 2
rm smooth.rsf
gb why smooth.rsf
gb run --jobs 2
```

<!-- expect -->
```text
smooth will rebuild because:
  upstream wind will rebuild
  ... which rebuilds because:
    output wind.rsf does not match the cached result
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
smooth will rebuild because:
  output smooth.rsf is missing
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
```

**A sidecar lost** from a current output rebuilds it, the safe
direction: the sidecar is the record that travels with the data
(`docs/guide/provenance.md`), and one gone would otherwise never come
back:

<!-- run -->
```sh
rm smooth.rsf.prov.json
gb why smooth.rsf
gb run --jobs 2
ls smooth.rsf.prov.json
```

<!-- expect -->
```text
smooth will rebuild because:
  output smooth.rsf: its sidecar is missing
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
smooth.rsf.prov.json
```

**A stage added to a pipeline** changes its shape, and the per-stage
comparison gives way to one phrase:

<!-- run -->
```sh
old='pipeline=\[T.smooth(rect1=5)\]'
new='pipeline=[T.smooth(rect1=5), T.scale(dscale=2)]'
sed -i.bak "s/$old/$new/" flow.py
gb why smooth.rsf
```

<!-- expect -->
```text
smooth will rebuild because:
  the pipeline changed shape
```

**An output renamed** is a new task: the record is found by the
output path, so the renamed task has none. The old output stays on
disk with its sidecar; `gb clean` names such files, and `gb clean
--orphans` removes them:

<!-- run -->
```sh
sed -i.bak "s/'smooth.rsf'/'smooth2.rsf'/" flow.py
gb why smooth2.rsf
gb run --jobs 2
gb clean --orphans
```

<!-- expect -->
```text
smooth2 will rebuild because:
  this task has not run before
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
removed 2 orphaned file(s)
```

**An engine version changed** misses every record. The command line
cannot show this without a new engine, so we drive two `Flow` objects
from python with different versions:

<!-- file: engine_version.py -->
```python
from pathlib import Path
from gabbro.flow import Flow, Task


def mk(inputs, output, params):
    Path(output).write_text('x')


for ev in ('1', '2'):
    f = Flow(workdir='.ev', engine_version=ev)
    f.add(Task(name='t', tool='py', inputs=[], output='t.txt', action=mk))
    if ev == '1':
        f.run()
    else:
        print(f.why('t'))
```

<!-- run -->
```sh
python3 engine_version.py
```

<!-- expect -->
```text
t will rebuild because:
  engine_version changed
```

## Verification tiers

Hashing every input on every plan is not affordable at seismic sizes
(PLAN sect. 6.4 works the numbers for a 200 GB input), so the engine
looks at a file in tiers, and the tiers are a statement of how much
we trust the filesystem:

- **stat** (the default): each file's `(device, inode, size,
  mtime_ns)` is fingerprinted in `.gabbro/cache.db`; while the
  fingerprint matches, the digest recorded with it is reused, and when
  it misses the file is read and hashed again. A filesystem gives
  every write in one step of its clock the same time, and on one that
  keeps whole seconds (HFS+ and BeeGFS among them) a rewrite at the
  same size in the second of a fingerprint's time would keep the
  fingerprint (issue #221). A whole-second time is therefore kept in a
  fingerprint only once the clock is two seconds past it. Until then
  every look at a file under 512 MiB reads it, and so does the first
  look after, which keeps the fingerprint: such an intermediate
  output of `gb run` is read by the task that reads it, by a
  `gb plan` run at once, and by the first plan after the two seconds,
  three reads where a filesystem with finer times reads a packed
  pipeline output not at all (ADR 0019). A file of 512 MiB or more is
  waited for instead (issue #336): before the stat tier reads one
  whose time is less than two seconds old, it waits until the clock
  is two seconds past that time, two seconds at most, so the read
  ends in a fingerprint that keeps its time. Such an output is read
  once, by the first look at it, and not again at the next plan; a
  smaller one is read again because that costs less than the wait.
  A time with a fraction of a second is kept at once,
  which takes the filesystem's clock to step finer than the gap
  between a fingerprint and a later write (below).
- **hash** (`--verify hash` on any verb): every file is read and
  hashed, trusted ones included.
- **trusted** (`f.fetch(...)`, or `--trust-inputs GLOB`): a raw input
  we declare immutable is hashed once and never re-read by the stat
  tier, whatever its fingerprint does. That holds when its binary is
  gone too (a scratch purge took the binary of raw data written
  split): a task that read it stays up to date, since nothing needs
  the raw data while its outputs stand, and `gb plan`, `gb run` and
  `gb status` name such inputs in one line on stderr that begins
  `note: the binary of 2 raw input(s) is gone` and says that the
  tasks reading them cannot be rebuilt (issue #237). Once such a task
  would run for another reason, `gb plan` and `gb run` stop before
  anything runs, naming the task, why it would run, the header and
  its binary: the task could not run, and its earlier output would
  go with the failed run. An input that is not trusted makes its
  task run by being gone, so it stops them at once; so does
  `--verify hash`, which cannot rehash what is not there.
- **trusted by stat** (`f.fetch(..., trust='stat')`, or `--trust-by
  stat`): a trusted input whose first fingerprint is its stat alone
  (path, size, mtime), for an input too large to read even once per
  work directory; `--verify hash` re-stats it, still without reading
  it.

The stat tier has a documented blind spot, an edit that keeps the
size, the inode, and the modification time of a fingerprint it
trusts, which takes putting a time back or a filesystem clock that
steps coarser than the gap between the fingerprint and the edit
("What the engine does not track", below). We make one on purpose.
On a filesystem that keeps whole seconds the raw input's last
fingerprint may not be trusted yet, so we first give it an old time
and plan, which reads it again (its time moved) and keeps a
fingerprint the stat tier trusts on any filesystem:

<!-- run -->
```sh
touch -t 202601010000 raw.rsf
gb plan
```

<!-- expect -->
```text
ok    wind
ok    smooth2
0 of 2 task(s) would run
```

Then we flip the last byte of the raw input in place and put its time
back:

<!-- run -->
```python
import os

path = 'raw.rsf'
st   = os.stat(path)
data = bytearray(open(path, 'rb').read())
data[-1] ^= 0xff                        # one byte of the last sample
with open(path, 'r+b') as fh:
    fh.write(data)
os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
```

<!-- run -->
```sh
gb plan
gb plan --verify hash
gb run --jobs 2 --verify hash
```

<!-- output -->
```text
ok    wind
ok    smooth2
0 of 2 task(s) would run
run   wind     input raw.rsf changed (53f768965d9a -> 703ed4d8fcef)
run   smooth2  upstream wind will rebuild
2 of 2 task(s) would run
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date
```
<!-- expect: 0 of 2 task(s) would run -->
<!-- expect: run   wind     input raw.rsf changed ( -->
<!-- expect: 2 of 2 task(s) would run -->
<!-- expect: 1 task(s) ran, 1 up to date -->

The stat tier missed the edit, as designed, and `--verify hash`
caught it. The run then shows the decision made again at run time:
the flipped byte is in sample 1000 of the last trace, which
`window n1=400 j1=2` does not keep, so `wind` rebuilt to the same
bytes and `smooth2`, planned to run, was spared.

A trusted input is the same trade made on purpose, for every change.
In a flow of its own:

<!-- run -->
```sh
mkdir -p ~/gb-guide/rebuild-model/trusted && cd ~/gb-guide/rebuild-model/trusted
gbspike n1=1000 n2=10 k1=300 | gbnoise seed=1 var=0.01 pack=y > raw.rsf
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    raw = f.fetch('raw.rsf')
    f.run('wind.rsf', inputs=[raw], pipeline=[T.window(n1=400, j1=2)])
```

<!-- run -->
```sh
gb run --jobs 1
gbspike n1=1000 n2=10 k1=300 | gbnoise seed=7 var=0.01 pack=y > raw.rsf
gb plan
gb plan --verify hash
```

<!-- output -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
ok    wind
0 of 1 task(s) would run
run   wind  input raw.rsf changed (288a2269db0d -> 05a6df25d0db)
1 of 1 task(s) would run
```
<!-- expect: 0 of 1 task(s) would run -->
<!-- expect: run   wind  input raw.rsf changed ( -->
<!-- expect: 1 of 1 task(s) would run -->

Trust is a statement we make about the data; the engine takes us at
our word until `--verify hash`, which beats trust.

## Tasks backed by python callables

A task can run a python function instead of a tool,
`f.add(Task(..., tool='py', action=fn))`, with
`fn(inputs, output, params)`. Its `tool=` is a label, and a label
that is the name of a tool is refused when the flow is planned
(`task twice has an action, and its label tool='smooth' is the name
of the tool smooth (...); label a task with an action tool='py'`),
whatever tools the rest of the flow uses. There is no binary to digest, so the tool slot of its key is the
function's code identity: its source, and the source of what it
reaches, helper functions, classes, module constants, followed
through imports into any file that is not the environment: a module
beside the flow and a library in a sibling directory that two flows
share alike. The walk reaches a module the function names, one it
imports in its own body (which it imports when the flow is planned,
from the flow's directory if need be), and a submodule it reaches as
an attribute (`pkg.mod.f()`); a function that reads an attribute by
a name it does not spell (`getattr`, `vars`) takes each module of the
flow's code it reaches whole, its source and every function and class
in it. The environment, a module under a `site-packages` or
`dist-packages` directory, the standard library, and gabbro itself,
is named and not followed, and `gb why` on such a task ends by
listing the files of the environment its action reached. We keep a
helper in a module beside the flow:

<!-- run -->
```sh
mkdir -p ~/gb-guide/rebuild-model/actions && cd ~/gb-guide/rebuild-model/actions
gbspike n1=4 n2=2 pack=y > raw.rsf
```

<!-- file: steps.py -->
```python
SCALE = 2.0                             # the factor the summary reports in


def summary(arr):
    return f'peak {SCALE * float(abs(arr).max())}'
```

<!-- file: flow.py -->
```python
from pathlib import Path
from gabbro.flow import Task
import steps


def report(inputs, output, params):
    from gabbro.io import rsf
    arr = rsf.open(inputs[0]).array
    Path(output).write_text(steps.summary(arr) + f" {params['tag']}\n")


def build(f):
    f.add(Task(name='report', tool='py', inputs=['raw.rsf'],
               output='report.txt', params={'tag': 'a'}, action=report))
```

Editing the constant in the helper module the flow imports, which
the action reaches only through `steps.summary`, rebuilds the task.
`gb why` says that the action's code changed and names the file and
the function whose digest moved, here `steps.summary`, which reads
the constant (the record keeps a digest per function and class the
walk followed, beside the key; a record made before it kept them is
answered with the first half of the sentence alone). The action's
`Path` is the standard library's, reached and not followed:

<!-- run -->
```sh
gb run --jobs 1
cat report.txt
sed -i.bak 's/SCALE = 2.0/SCALE = 3.0/' steps.py
gb why report.txt
gb run --jobs 1
cat report.txt
```

<!-- output -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
peak 2.0 a
report will rebuild because:
  the action's code changed: steps.py (summary)
reached and not followed, the environment (installed packages, the standard library, gabbro):
  /usr/lib/python3.11/pathlib.py
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
peak 3.0 a
```
<!-- expect: peak 2.0 a -->
<!-- expect: report will rebuild because: -->
<!-- expect:   the action's code changed: steps.py (summary) -->
<!-- expect: reached and not followed, the environment (installed packages, the standard library, gabbro): -->
<!-- expect: /pathlib -->
<!-- expect: peak 3.0 a -->

The parameters of an action are keyed as the python values the
function receives, folded by one encoder into a stable form (a set
sorted, an array by its dtype, shape, and content digest). A value
whose only identity is its address in memory cannot be keyed the same
way in two processes, so it is refused at plan time, naming it:

<!-- run: refuses -->
```sh
old="params={'tag': 'a'}"
new="params={'tag': 'a', 'lock': __import__('threading').Lock()}"
sed -i.bak "s/$old/$new/" flow.py
gb plan
```

<!-- output -->
```text
error: task report: params['lock']: <unlocked _thread.lock object at 0x7fbb31e4f6c0> cannot be folded into a task key; give it a repr without an address, make it a dataclass, or keep its state in plain attributes
```
<!-- expect: cannot be folded into a task key -->

The sidecar of an action task records the code identity where a tool
task records its build hash, as `tool_hash`, prefixed `py-`. An
action needs a source file to be keyed; one defined at an interactive
prompt is refused:

<!-- run -->
```python
from pathlib import Path
from gabbro.flow import Flow, FlowError, Task


def mk(inputs, output, params):
    Path(output).write_text('x')


f = Flow(workdir='.prompt')
f.add(Task(name='t', tool='py', inputs=[], output='t.txt', action=mk))
try:
    f.plan()
except FlowError as exc:
    print(exc)
```

<!-- expect -->
```text
the action 'mk' has no retrievable source, so its task cannot be keyed; define it in a file
```

The text the walk hashes is the file's own, read from the file each
time a flow takes a key and not from python's cache of source lines,
and it is held against the code that runs: each function the walk
follows must be what that text compiles to. Under `gb` it is for the
flow file and every module it imports, since `gb plan` and `gb run`
start a process each and compile them from their text, never from a
bytecode cache. A helper the flow file loads with a loader of its own
(`importlib.util.spec_from_file_location` and `exec_module`) is read
through that cache, under `gb` too, and can be older than its file
there. A flow driven through `gabbro.flow` from
one long-lived python process (a notebook, a sweep that rewrites its
helpers) can run code that is older than its file: the file was
edited after the function was loaded, or the module was loaded again
from a bytecode cache that python took for current (a `.pyc` is told
by the size of its source and its time in whole seconds, so a file
rewritten at its own size within one second keeps its old code
through `importlib.reload`, and through a new python process too).
The engine is then unsure, and it rebuilds: the key keeps the text,
the task runs at every run, and nothing is recorded for it, in the
cache or in a sidecar, so no output of the old code stands under the
new text's key. `Flow.why` and the plan say which function it is, and
loading the file again ends it:

<!-- run -->
```python
import importlib
from pathlib import Path
from gabbro.flow import Flow, Task

text = "def mk(inputs, output, params):\n    open(output, 'w').write('first')\n"
Path('act.py').write_text(text)
import act

Path('act.py').write_text(text.replace('first', 'second'))


def session():
    f = Flow(workdir='.session')
    f.add(Task(name='t', tool='py', inputs=[], output='t.txt', action=act.mk))
    return f


f = session()
print(f.why('t'))
print(f.run(), open('t.txt').read(), sorted(f.stale()))
importlib.reload(act)
f = session()
print(f.run(), open('t.txt').read(), sorted(f.stale()))
```

<!-- expect -->
```text
t will rebuild because:
  the action's code is not the text of its file: act.py (mk); the task runs and nothing is recorded for it, so load the file again (under python -B if a bytecode cache holds its old code)
1 first ['t']
1 second []
```

Where a bytecode cache holds the old code, loading the file again
takes `python -B` (or `PYTHONDONTWRITEBYTECODE=1`), or the removal of
its `__pycache__` entry. A function whose code a tool rewrote as it
was imported is not the text of its file either, and its task runs at
every run: pytest rewrites the `assert` statements of a test module,
so an action with an `assert` in it is better kept in a module beside
the test.

An action is held to what a tool is held to. One that raises stops
the run with one line naming the task and the exception, and the
engine removes what it left at `output`. One that returns without
writing `output` stops the run with one line too,
`error: task <name>: its action returned without writing its output
<output>`, and nothing is recorded for it. One that changes the
working directory is put back and refused in one line, its output
removed: the engine names its files relative to that directory, the
run lock among them, and in a pool the directory is that of every
task running beside it.

## What the engine does not track

The engine is exact about what is in the key and blind, by decision,
to what is not. Each of these is a choice with a reason, and each is
a way to make it wrong if we do not know it:

- **Where and how a task runs.** `Resources` (cpus, memory, time,
  gpus, partition), the thread count the engine sets from
  `Resources.cpus` (`OMP_NUM_THREADS`, ADR 0018), the gpu lease
  (`CUDA_VISIBLE_DEVICES`), `GB_DATAPATH`, and a task's layout
  (`pack=`) change where bytes are computed or stored, never what
  they are, so changing any of them replans nothing. A tool whose
  output depends on its thread count breaks that contract, and is a
  bug in the tool (`test_threads` in `tests/tools/test_reference.py`
  holds every threaded tool to it).
- **The environment at large.** Only the allowlist is keyed, and it
  is empty by default; a site variable that changes a tool's output
  has to be appended to `f.allowlist` in `build()`, and `gb why` then
  names it when it moves.
- **Files a task reads without declaring them.** The engine digests
  the `inputs=` of a task and nothing else. A file a tool reads through
  a parameter (`winselect drop=idx.rsf`) must also be listed in
  `inputs=`, or editing it rebuilds nothing. A file a task writes
  through a parameter (a stage's `winselect keepout=idx.rsf`, a plain
  task's `convert hdr=hdr.rsf`, a path an action is handed in
  `params`) is that task's product once another task lists it in
  `inputs=`: the engine
  orders the reader after the writer, in the pool too, and digests the
  file after the writer has run, so a change to the writer reruns the
  reader in the same run. The file gets no record and no sidecar of
  its own, and two tasks writing one file so are refused. Deleted, it
  is made again: the plan says `its side output idx.rsf is missing`
  and the run reruns the writer, as for a lost output (the reader then
  reruns only if the file comes back different). A tool that writes
  such a file only sometimes is therefore run again by every run
  that finds the file absent.
- **Installed code an action imports.** A new numpy under an action
  is the environment, not the flow, and does not rebuild it.
- **A module named only at run time.** An action that imports a module
  by a name it computes (`importlib.import_module(name)`) reaches code
  the walk cannot see before the task runs. List that file among the
  task's `inputs=`, and an edit to it rebuilds the task.
- **A class body, or a module taken whole, under one long-lived
  process.** A flow driven from one python process, not through `gb`,
  can run code older than its file, and the engine holds each
  function it follows against the file's text (see "Tasks backed by
  python callables"). It cannot hold the rest so: the statements of a
  class body outside its methods (a class attribute), and the
  module-level statements of a module taken whole (one an action
  reads through `getattr`), run once when the module loads and leave
  no code to compare. A session that edits such a statement and does
  not load the file again records the old value's output under the
  new text's key, and `gb` then calls it up to date (seen with issue
  #338 and not fixed there). `gb plan` and `gb run` start a process
  each, compile the text they key, and are not affected.
- **The libraries a tool loads when it runs.** A tool's build hash
  covers what it is compiled from, not the C library, the maths
  library or the OpenMP runtime the system gives it at run time; the
  digest of the binary did not cover them either. After a system
  upgrade that could change a result, `gb clean` and `gb run` compute
  it again.
- **A source edit not built yet.** The build hash is written when
  `gb` is built, so an edit to a tool's source changes nothing until
  the tools are built again.
- **A tool that is not deterministic.** The model assumes the same
  inputs, parameters, and tool build make the same bytes. The tools keep
  their side of that (`gbnoise` is seeded, 0 when unseeded, and no
  header line reads a clock); a tool of our own that reads a clock or
  an unseeded random source would defeat the model silently.
- **What the stat tier cannot see.** An edit that keeps size, inode,
  and the modification time of a fingerprint it trusts, and any edit
  to a trusted input, is invisible until `--verify hash`, as shown
  above. A trusted input whose binary is gone makes no task stale
  either, but it is named, in one line on stderr. A rewrite at the same size in the second of a whole-second
  time is seen, since such a fingerprint is not trusted until the
  clock is two seconds past its time (issue #221). Keeping a trusted
  fingerprint's time takes a time put back, a filesystem whose clock
  runs more than a second behind the machine's, or a time with a
  fraction of a second from a clock that steps coarser than the gap
  between the fingerprint and the rewrite: exFAT keeps 10 ms, so a
  fingerprint taken in the 10 ms of a file's time is kept through a
  rewrite at the same size in those 10 ms. An input
  trusted by stat is never read at all: `--verify hash` re-stats it,
  so an edit that also keeps its size and modification time stays
  invisible even then (we checked: `0 of 1 task(s) would run` under
  `--verify hash` after such an edit, `1 of 1` once the file was
  touched).
- **Another flow's outputs.** `gb clean` counts every sidecar below the
  flow's directory as the flow's own, except under a subdirectory
  that holds another flow, a `flow.py` (or a file named as this
  flow's `-f`), a `.gabbro` work directory, or one named as this
  flow's `--workdir`, which it never walks. A second flow that shows
  none of these, its work directory named otherwise, has its outputs
  listed as orphans, and `gb clean --orphans` removes them. One flow
  per directory keeps the question from arising.

The last guarantee runs the other way: when the engine is unsure, it
rebuilds. A lost or corrupt cache costs a full rebuild and never a
stale result, a pending record from a cluster job is re-verified
before it is believed (ADR 0011), and the adversarial suite holds the
engine to that against the hostile cases in `tests/flow/README.md`.
Any false-negative rebuild found by anyone reopens ADR 0008.
