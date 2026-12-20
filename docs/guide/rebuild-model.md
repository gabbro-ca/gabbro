# The rebuild model and `gb why`

Updated 2026-12-18 22:21 MST

This page explains when the flow engine runs a task, what it compares
to decide, and what `gb why` says for each reason, with real output
for each case. It ends with what the engine does not track, which
matters as much as what it does.

## When a task runs

A task runs when either of two things is true, and not otherwise,
unless `gb run --force` asks for it again ("One target, a task
again, and the commands" below):

1. its key is not in the cache, or
2. its key is in the cache, but the output the cache recorded under
   it is missing or no longer hashes to what was recorded.

The second condition makes "change a parameter, run, change it back"
safe: the old key is found, but the file on disk holds the other
run's bytes, so the engine rebuilds. A task downstream of one that
will run is planned to run too; at run time the engine decides again
after each upstream task finishes, so a producer that rebuilds to the
same bytes spares its consumers (an example below shows it).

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

The key is a digest of six parts:

$$\begin{aligned}\text{key} = H(&\text{tool} \thinspace\Vert\thinspace \text{params} \thinspace\Vert\thinspace \text{inputs} \cr &\Vert\thinspace \text{env} \thinspace\Vert\thinspace \text{engine} \thinspace\Vert\thinspace \text{output})\end{aligned}$$

- **Tool identity**: the tool's name and version (`window@0.2.0.dev0`)
  and its build hash, a digest of what the tool is built from (its own
  folder `tools/<name>/`, all of the shared C code, the compiler and
  the flags), one per stage of a pipeline; so a rebuilt tool reruns
  its tasks, and a change to one tool reruns that tool's alone. A tool
  that reports no build hash (a sibling package's, a third party's)
  is keyed by the digest of its binary instead. A tool whose work is done in
  python (`gbconvert`, `gbgrey`, `gbwiggle`, `gbgraph`, `gbpickdisp`,
  `gbraytomo`, and `gbin` on a chunkstore) also carries a digest of
  the package's python source.
- **Canonical parameters**: the parameters as command-line text, every
  declared default filled in, sorted, one set per stage. So `n1=400`
  and `n1=400, f1=0` are one task when `f1` defaults to 0, and so are
  `j1=2` and `j1='2'`.
- **Input digests**: the content of every input, header and binary
  (joined with `+` for a split file), taken through the tiers below. A
  directory, a zarr store say, is digested file by file, with the
  paths inside it.
- **Environment subset**: only the variables on the flow's allowlist,
  empty unless `build()` appends to `f.allowlist`. A variable whose
  name looks like a secret's (`TOKEN`, `KEY`, `PASSW` and the like)
  is keyed and recorded by a digest of its value.
- **Engine version**: a number raised only when the meaning of the
  key changes; every record made under another version misses, and
  `gb why` says `engine_version changed`. It is 4 since 2026-12-14,
  when the values of a class body and of a module taken whole joined
  an action's identity (issue #424).
- **Output**: the path the task writes, so two tasks with the same
  computation and different outputs are two keys and two records.

Every tool is a name of the one `gb` binary, but a tool's identity
is its build hash, which the build writes into `gb` for each tool and
the tool reports in its `--describe` (ADR 0076,
`docs/design/per-tool-hash.md`):

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
gbwindow --describe | tr ',' '\n' | grep build_hash
```

<!-- output -->
```text
"build_hash":"9ca7e36e83dfbfa8264d5c4f48051fcb"
```
<!-- expect: "build_hash":" -->

So an edit to one tool's `main.c` reruns the tasks of that tool and
what is downstream of them, and nothing else. A finished flow of four
tasks, `spk` (`spike`), then `win` (`window`) and `sm` (`smooth`) on
it, and `wsm` (`scale`) on `win`, planned again after an edit to
`tools/window/main.c` and a rebuild (`tests/flow/test_tool_hash.py`
does the same; not a block the runner repeats):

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
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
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
values (only its name when the name says it holds a secret); here it
was unset when `wind` ran:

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

## Verification tiers

Hashing every input on every plan is not affordable at seismic sizes,
so the engine looks at a file in tiers:

- **stat** (the default): each file's device, inode, size and
  modification time are kept in `.gabbro/cache.db` as a fingerprint;
  while the fingerprint matches, the digest recorded with it is
  reused, and when it misses the file is read and hashed again. On a
  filesystem that keeps whole-second times (HFS+ and BeeGFS among
  them) a fingerprint is trusted only once the clock is two seconds
  past its time, so a rewrite in the same second is still seen; a
  file of 512 MiB or more is waited for, two seconds at most, rather
  than read twice (issue #336).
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
  stat`): a trusted input fingerprinted by its stat alone (path,
  size, modification time) and never read, for an input too large to
  read even once; `--verify hash` re-stats it, still without reading
  it.

A trusted input is a statement we make about the data, and the engine
takes us at our word until `--verify hash`. In a flow of its own:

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

The plain plan trusted the file we rewrote; `--verify hash` read it.

## Tasks backed by python callables

A task can run a python function instead of a tool,
`f.add(Task(..., tool='py', action=fn))`, with
`fn(inputs, output, params)`. Its `tool=` is a label, and a label that
is the name of a tool is refused when the flow is planned. The
tool part of its key is then the function's code: its source and the
source of what it reaches (helper functions, classes, module
constants), followed through imports into the flow's own files,
beside the flow or in a sibling directory. A function that looks
names up by a string it computes (`getattr`, `vars`) takes each
module it reaches whole. Installed packages, the standard library and
gabbro are the environment: named, not followed, and listed at the
end of `gb why`. A module of the environment is not asked for a
builtin name the code loads (`str`, `max`), so a file reached only
through one (`gabbro.open`, `np.max`) is not listed; a module of
the flow's own code is asked for every name. We keep a helper in a
module beside the flow:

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

Editing the helper's constant, which the action reaches only through
`steps.summary`, rebuilds the task; `gb why` names the file and the
function whose digest moved, and lists the standard library's
`pathlib` as reached and not followed:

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

An action's parameters are keyed as the python values it receives
(a set sorted, an array by its dtype, shape, and content digest). A
value whose only identity is its address in memory is refused at plan
time, by name:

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

An action needs a source file to be keyed; one defined at an
interactive prompt is refused:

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

A class body outside its methods (a class attribute) and the top
level of a module taken whole (one an action reads through `getattr`)
leave no code to hold against their text: python ran them once, when
the module loaded. Their values are keyed instead, as they are in the
process taking the key, beside the text, as a module constant the
action names always was (issue #424). A session that edits such a
statement and does not load the file again keeps the old value, and
its key then holds the new text with the old value, which `gb`, whose
process reads both new, never takes: the session's record is true of
what ran, and `gb` rebuilds. Here a class attribute is edited and the
session keeps the instance it loaded:

<!-- file: cls.py -->
```python
class Writer:
    TAG = 'first'

    def __call__(self, inputs, output, params):
        open(output, 'w').write(self.TAG)


action = Writer()
```

<!-- file: values.py -->
```python
from gabbro.flow import Task
from cls import action


def build(f):
    f.add(Task(name='t', tool='py', inputs=[], output='v.txt', action=action))
```

<!-- run -->
```python
from pathlib import Path
from gabbro.flow import Flow, Task
import cls


def session():
    f = Flow(workdir='.values')
    f.add(Task(name='t', tool='py', inputs=[], output='v.txt',
               action=cls.action))
    return f


print(session().run(), open('v.txt').read())
text = Path('cls.py').read_text()
Path('cls.py').write_text(text.replace("'first'", "'second'"))
f = session()
print(f.why('t').splitlines()[1].strip())
print(f.run(), open('v.txt').read(), sorted(f.stale()))
```

<!-- expect -->
```text
1 first
the action's code changed: cls.py (Writer)
1 first []
```

<!-- run -->
```sh
gb plan -f values.py --workdir .values
```

<!-- expect -->
```text
run   t  the action's code changed: cls.py (Writer)
1 of 1 task(s) would run
```

A value the key cannot fold (a lock, a random generator whose repr
carries its address) is not refused there, since the code does not
name it: the engine cannot tell a session's old value from the
text's, so it is unsure, and the task runs at every run with nothing
recorded for it. The plan names the value: `the action reaches a
value that cannot be folded into its key: steps.py (Writer.lock, a
_thread.lock)`. A dunder name (`__doc__`, `__slots__`), what abc
keeps in a class, a property and any other descriptor are left out:
python makes them, or they are code of their class.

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

## One target, a task again, and the commands

`gb run` brings every task up to date. Targets, task names or output
paths named after the verb or under `--targets` (as `gb clean` and
`gb cancel` take them), before, between or after the options (`gb run
a.rsf --jobs 1 b.rsf`), limit it to those tasks and everything
upstream of them. The rest of the flow is not looked at, so an input
missing from a branch the targets do not need stops nothing, and a
name no task has is refused at exit 2 before anything runs. In a
directory of its own, with the tools on `PATH` as above:

<!-- run -->
```sh
mkdir -p ~/gb-guide/rebuild-model/targets && cd ~/gb-guide/rebuild-model/targets
gbspike n1=1000 n2=10 k1=300 | gbnoise seed=1 var=0.01 pack=y > raw.rsf
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    wind = f.run('wind.rsf', inputs=['raw.rsf'],
                 pipeline=[T.window(n1=400, j1=2)])
    f.run('smooth.rsf', inputs=[wind], pipeline=[T.smooth(rect1=3)])
    f.run('env.rsf', inputs=[wind], pipeline=[T.envelope()])
```

<!-- run -->
```sh
gb run --jobs 2 smooth.rsf
```

<!-- expect -->
```text
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date, 1 not needed by the targets
```

`--force` runs the targets named, or every task when none is named,
again where they are up to date, as `gb clean --targets` and then
`gb run` would; what they read runs only if it is out of date. The
task runs under the key it had and its result is recorded as any run
records it, so where its bytes come out the same the tasks that read
it stay up to date. Nothing is removed before the task starts: a run
refused before then leaves every output in place, and one that fails
removes the output as any failed task does. There is no `-B`: make's
`-B` remakes every prerequisite of a target as well, which `--force`
does not.

<!-- run -->
```sh
gb run --jobs 2 --force smooth.rsf
gb plan
```

<!-- expect -->
```text
local pool: 2 cpus (--jobs)
1 task(s) ran, 1 up to date, 1 not needed by the targets
ok    wind
ok    smooth
run   env     this task has not run before
1 of 3 task(s) would run
```

`--dry-run` runs nothing and takes no lock: it prints what `gb plan`
prints, with the command of each task that would run under its line,
and with targets or `--force` it lists what that run would do.
`--verbose` prints each task's command as the task starts, beside a
local run or an srun one; under sbatch the tasks start in their jobs,
and `--verbose` is refused there. The command is the task's tool line
as a shell takes it: each tool by its binary, the stages of a pipeline
joined by `|` and the last one's output sent to the target by `>`. A
python action runs inside `gb run`, and is named instead.

<!-- run -->
```sh
gb run --dry-run --force smooth.rsf
gb run --jobs 2 --verbose
```

<!-- output -->
```text
ok    wind
run   smooth  it is up to date, and --force runs it again
              /home/you/gabbro/build-make/gbsmooth rect1=3 wind.rsf pack=y > smooth.rsf
1 of 2 task(s) would run, 1 not needed by the targets
local pool: 2 cpus (--jobs)
run   env     /home/you/gabbro/build-make/gbenvelope wind.rsf pack=y > env.rsf
1 task(s) ran, 2 up to date
```
<!-- expect: run   smooth  it is up to date, and --force runs it again -->
<!-- expect: gbsmooth rect1=3 wind.rsf pack=y > smooth.rsf -->
<!-- expect: 1 of 2 task(s) would run, 1 not needed by the targets -->
<!-- expect: gbenvelope wind.rsf pack=y > env.rsf -->
<!-- expect: 1 task(s) ran, 2 up to date -->

Typed by hand in the flow's directory, the command writes what the
task writes:

<!-- run -->
```sh
cp smooth.rsf kept.rsf
gb run --dry-run --force smooth.rsf | grep gbsmooth > again.sh
sh again.sh && cmp smooth.rsf kept.rsf && echo the same bytes
```

<!-- expect -->
```text
the same bytes
```

### A value from a file or the environment

*Changed 2026-12-13 22:22 MST (issue #246, ruled by the maintainer 2026-12-13):
`gb run` takes no value on its command line. A word holding `=` that
names no task or output, `gb run rect1=5` say, is refused at exit 2.*

A value that changes from one run to the next is read in `flow.py`,
from a JSON file beside it or from an environment variable, so that
every verb (`gb plan`, `gb why`, `gb status`, `gb repro`) loads the
flow `gb run` ran. The value reaches the key through the parameter it
sets: a change to it runs again exactly the tasks that use it, and
`gb why` names the parameter. The flow above, with `rect1` read so:

<!-- file: par.json -->
```json
{"rect1": 3}
```

<!-- file: flow.py -->
```python
import json
import os
from pathlib import Path

from gabbro import tools as T

par = json.loads(Path(__file__).with_name('par.json').read_text())
par['rect1'] = int(os.environ.get('RECT1', par['rect1']))


def build(f):
    wind = f.run('wind.rsf', inputs=['raw.rsf'],
                 pipeline=[T.window(n1=400, j1=2)])
    f.run('smooth.rsf', inputs=[wind],
          pipeline=[T.smooth(rect1=par['rect1'])])
    f.run('env.rsf', inputs=[wind], pipeline=[T.envelope()])
```

<!-- run: refuses -->
```sh
gb run rect1=5
```

<!-- expect: names no task or output, and gb run takes no value on its command line -->

With nothing changed nothing would run; the variable set for one
verb, or the same value written to the file, moves the parameter:

<!-- run -->
```sh
gb plan
RECT1=5 gb why smooth.rsf
echo '{"rect1": 5}' > par.json
gb run --jobs 2
```

<!-- expect -->
```text
ok    wind
ok    smooth
ok    env
0 of 3 task(s) would run
smooth will rebuild because:
  stage 1 (smooth): param rect1 changed (3 -> 5)
local pool: 2 cpus (--jobs)
1 task(s) ran, 2 up to date
```

A variable is seen only by a verb started with it set, so a value
kept there is exported once in the project's shell, as `GB_DATAPATH`
is, and every verb then reads the same flow.

## What the engine does not track

The engine is exact about what is in the key and blind to what is
not. Each of these is a way to get a stale result without knowing it:

- **Where and how a task runs.** `Resources`, the thread count
  (`OMP_NUM_THREADS`), the gpu lease (`CUDA_VISIBLE_DEVICES`),
  `GB_DATAPATH`, and `pack=` change where bytes are computed or
  stored, never what they are, so changing them replans nothing. A
  tool whose output depends on its thread count is a bug in the tool.
  *Changed 2026-12-13 22:11 MST (issue #435, ruled by the maintainer
  2026-12-13): numpy's BLAS is held to one thread in every task, so a
  python tool's dense algebra does not move with `cpus` either, except
  over an OpenBLAS built on OpenMP, which reads `OMP_NUM_THREADS`
  alone. There a change of `cpus` can move the last bits of a python
  tool's float64 factorizations, the library's rounding and not a bug
  in the tool, and it still replans nothing
  (`docs/guide/resources-and-executors.md`).*
  *Changed 2026-12-13 23:28 MST (issue #435, decided on the
  maintainer's rules 2026-12-13): that exception is closed: a
  python-backed tool's process gets `OMP_NUM_THREADS=1` as well, and
  its pool reads the task's cpus from `GB_CPUS` (ADR 0018).*
- **The environment at large.** Only the allowlist is keyed, and it
  is empty by default; a site variable that changes a tool's output
  belongs in `f.allowlist`.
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
  the engine cannot see before the task runs. List that file among
  the task's `inputs=`, and an edit to it rebuilds the task.
- **A class body, or a module taken whole, under one long-lived
  process.** A flow driven from one python process (a script, a
  notebook) can run code older than its file, and the engine holds
  each function it follows against the file's text. It cannot hold
  the rest so: a class attribute, and the module-level statements of
  a module taken whole (one an action reads through `getattr`), run
  once when the module loads. A session that edits such a statement
  and does not load the file again records the old value's output
  under the new text's key (issue #338). `gb plan` and `gb run` start
  a process each and are not affected.
  *Fixed 2026-12-14 15:29 MST (issue #424, course 1, ruled by the
  maintainer 2026-12-14): the values of a class body and of a module
  taken whole are keyed as they are, beside their text, so such a
  session takes a key of its own and `gb` rebuilds (Tasks backed by
  python callables, above). `ENGINE_VERSION` went from 3 to 4, so
  every record made before misses once.*
- **The libraries a tool loads when it runs.** A tool's build hash
  covers what it is compiled from, not the C library, the maths
  library or the OpenMP runtime the system gives it at run time.
  After a system upgrade that could change a result, `gb clean` and
  `gb run` compute it again.
- **A source edit not built yet.** The build hash is written when
  `gb` is built, so an edit to a tool's source changes nothing until
  the tools are built again.
- **A tool that is not deterministic.** The model assumes the same
  inputs, parameters, and tool build make the same bytes. The tools keep
  their side of that (`gbnoise` is seeded, 0 when unseeded, and no
  header line reads a clock); a tool of our own that reads a clock or
  an unseeded random source would defeat the model silently.
- **What the stat tier cannot see.** An edit that keeps a file's
  size, its inode, and the modification time of a trusted fingerprint
  is invisible until `--verify hash`. It takes a time put back by hand
  (`touch -t`, `os.utime`), a filesystem whose clock runs more than a
  second behind the machine's, or a clock that steps coarser than the
  gap between fingerprint and edit (exFAT keeps 10 ms). Any edit to a
  trusted input is invisible until `--verify hash`, and an input
  trusted by stat is never read even then.
- **Another flow's outputs.** `gb clean` counts every sidecar below the
  flow's directory as the flow's own, except under a subdirectory
  that holds another flow (a `flow.py`, a file named as this flow's
  `-f`, a `.gabbro` work directory, or one named as this flow's
  `--workdir`). A second flow below that shows none of these has its
  outputs listed as orphans, and `gb clean --orphans` removes them.
  One flow per directory keeps the question from arising.

The other direction is guaranteed: when the engine is unsure, it
rebuilds. A lost or corrupt cache costs a full rebuild and never a
stale result.
