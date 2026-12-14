# The reasoning behind the guide

Updated 2026-12-14 15:29 MST

Until 2026-12-03 the five guide pages on the format and the flow
engine (`docs/guide/data-model.md`, `axis-ordering.md`,
`rebuild-model.md`, `resources-and-executors.md`, `provenance.md`)
carried, beside what a user does and meets, the reasons the engine
and the format were built as they are, the decision records and plan
sections behind them, and the tests that hold them. A trial with ten
new users found that a reader needs about 5,500 of the guide's 14,500
words in the first month, and the pages were cut toward that. This
file keeps what was cut, page by page, so nothing of the record is
lost; the guide pages remain the statement of the behaviour.

`docs/design/` is kept off the site (`exclude_docs` in `mkdocs.yml`).
The blocks below were run as part of the guide pages, and their
outputs are pasted from those runs; `tests/docs/run_tutorials.py` no
longer runs them.

## The data model (`docs/guide/data-model.md`)

**Where the page stands.** The page is an explanation, not the rules:
the format's normative statement is `docs/specs/rsf-v1.md`, the
sidecar's `docs/specs/gabbro-prov-1.md`, and where the page and a spec
differ, the spec is right and the page has a bug.

**The separator bytes**, shown from python on a packed file:

```python
raw = open('spikes.rsf', 'rb').read()
cut = raw.index(b'\x0c\x0c\x04')
print(raw[cut - 3:cut + 3])
print(len(raw) - cut - 3, 'bytes of binary: 8 floats of 4 bytes')
```

```text
b'"\n\n\x0c\x0c\x04'
32 bytes of binary: 8 floats of 4 bytes
```

**The layout rule.** Why a per-user scratch directory is the right
root for split binaries, and the rule's table, are in ADR 0013 and in
`docs/getting-started.md` (The file format).

**Why the history line is safe in a header.** Every `=` in it becomes
`:`, so no token binds a key. It carries no clock, working directory,
or user, so the same command writes the same bytes, which the flow
engine's content digests depend on. The output is never named, since
the file knows its own name. A line another program wrote, prose
followed by `key=value` tokens, is kept verbatim and binds nothing
(`docs/specs/rsf-v1.md`, the gabbro history line).

**The python reader.** `gabbro.io.rsf` is a second, independent
implementation of the format, held to the C library by
`tests/io/crosscheck.py` (ADR 0009). The two readers share every
refusal `docs/specs/rsf-v1.md` lists.

## Axis ordering (`docs/guide/axis-ordering.md`)

The page is the third of three places the convention appears, after
tutorial 1 (python) and tutorial 4 (C), because a transposed index is
the most common bug of this kind of code and the least visible. The
convention is recorded in `docs/specs/rsf-v1.md` ("Axis 1 is
fastest-varying (contiguous on disk)"), in the docstrings of
`python/gabbro/io/rsf.py` and of the storage interface
(`python/gabbro/io/store.py`), and in ADR 0022.

## The rebuild model (`docs/guide/rebuild-model.md`)

**Where it is specified.** The key's formula is `PLAN.md` sect. 6.4
(as amended 2026-09-26); the sidecar is `docs/specs/gabbro-prov-1.md`;
the behaviour is specified by the suites `tests/flow/scenarios.py`
and `tests/flow/adversarial.py`, and `tests/flow/README.md` is their
tour.

**The output in the key.** The output path joined the key on
2026-09-26, which moved the engine version to 2; the build hash took
the place of the binary's digest on 2026-12-04, which moved it to 3;
the values of a class body and of a module taken whole joined an
action's identity on 2026-12-14, which moved it to 4 (issue #424):

```sh
python3 -c "from gabbro.flow import ENGINE_VERSION; print(ENGINE_VERSION)"
```

```text
4
```

The digests are BLAKE2b at 128 bits. The build hash is made from the
tool's folder, all of `src/libgb` and `src/cli`, the vendored fft,
every header under `tools/`, the build file, and the compiler with its
version, target and flags (ADR 0076, `docs/design/per-tool-hash.md`).

**An engine version changed** misses every record. The command line
cannot show this without a new engine, so the page drove two `Flow`
objects from python with different versions:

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

```text
t will rebuild because:
  engine_version changed
```

(The trial of 2026-12-03 found that this now also prints the
"reached and not followed, the environment" lines.)

**The tiers.** Hashing every input on every plan is not affordable at
seismic sizes; `PLAN.md` sect. 6.4 works the numbers for a 200 GB
input. The tiers are a statement of how much we trust the filesystem.
A filesystem gives every write in one step of its clock the same
time, and on one that keeps whole seconds (HFS+ and BeeGFS among
them) a rewrite at the same size in the second of a fingerprint's
time would keep the fingerprint (issue #221). A whole-second time is
therefore kept in a fingerprint only once the clock is two seconds
past it. Until then every look at a file under 512 MiB reads it, and
so does the first look after, which keeps the fingerprint: such an
intermediate output of `gb run` is read by the task that reads it, by
a `gb plan` run at once, and by the first plan after the two seconds,
three reads where a filesystem with finer times reads a packed
pipeline output not at all (ADR 0019). A file of 512 MiB or more is
waited for instead (issue #336): before the stat tier reads one whose
time is less than two seconds old, it waits until the clock is two
seconds past that time, two seconds at most, so the read ends in a
fingerprint that keeps its time. Such an output is read once, by the
first look at it, and not again at the next plan; a smaller one is
read again because that costs less than the wait. A time with a fraction of a second is kept at once,
which takes the filesystem's clock to step finer than the gap between
a fingerprint and a later write.

**The stat tier's blind spot, made on purpose.** An edit that keeps
the size, the inode, and the modification time of a fingerprint the
stat tier trusts takes putting a time back, or a filesystem clock
that steps coarser than the gap between the fingerprint and the edit.
On a filesystem that keeps whole seconds the raw input's last
fingerprint may not be trusted yet, so the page first gave it an old
time and planned, which reads it again and keeps a fingerprint the
stat tier trusts on any filesystem, then flipped the last byte in
place and put the time back:

```sh
touch -t 202601010000 raw.rsf
gb plan
```

```text
ok    wind
ok    smooth2
0 of 2 task(s) would run
```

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

```sh
gb plan
gb plan --verify hash
gb run --jobs 2 --verify hash
```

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

The stat tier missed the edit, as designed, and `--verify hash`
caught it. The run then shows the decision made again at run time:
the flipped byte is in sample 1000 of the last trace, which `window
n1=400 j1=2` does not keep, so `wind` rebuilt to the same bytes and
`smooth2`, planned to run, was spared.

For an input trusted by stat, an edit that also keeps its size and
modification time stays invisible under `--verify hash`: we checked,
`0 of 1 task(s) would run` under `--verify hash` after such an edit,
`1 of 1` once the file was touched. exFAT keeps 10 ms, so a
fingerprint taken in the 10 ms of a file's time is kept through a
rewrite at the same size in those 10 ms.

**The walk of an action's code.** The walk reaches a module the
function names, one it imports in its own body (which it imports
when the flow is planned, from the flow's directory if need be), and
a submodule it reaches as an attribute (`pkg.mod.f()`); a function
that reads an attribute by a name it does not spell (`getattr`,
`vars`) takes each module of the flow's code it reaches whole, its
source and every function and class in it. An action's parameters
are folded by one encoder. The sidecar of an action task records the
code identity where a tool task records its build hash, as
`tool_hash`, prefixed `py-`.

**What the engine does not track, and the reasons.** Each item is a
choice with a reason. The thread count stays out of the key because
every threaded tool is held to the same output bytes at any thread
count (ADR 0018; `test_threads` in `tests/tools/test_reference.py`).
An action's file under one long-lived process keeping its identity
through a same-size rewrite in the second of the last plan is
adversarial case a16, seen with its temp root on HFS+ with issue #221
and not fixed there. A pending record from a cluster job is
re-verified before it is believed (ADR 0011). The adversarial suite
holds the engine to rebuilding when unsure against the hostile cases
in `tests/flow/README.md`, and any false-negative rebuild found by
anyone sends ADR 0008 back for a new decision.

## Resources and executors (`docs/guide/resources-and-executors.md`)

**The decisions.** ADR 0011 (submit and exit), ADR 0012 (srun and the
reporting verbs), ADR 0018 (the thread count), ADR 0019 (the two cpus
the driver keeps, for hashing outputs as they are written), ADR 0020
(the local budget, the rules of `cpus=0`), with
`tests/flow/test_resources.py` holding the pool to them.

**The budget under `salloc`.** The probe bounds the budget inside a
SLURM job or step, where `SLURM_CPUS_ON_NODE` is set. It does not
under `salloc` running a command directly: on a site configured as
the project's test cluster, that command runs on the host we
submitted from, where the variable is not set:

```sh
salloc -n1 -c2 --time=00:05:00 python3 -c "
from gabbro.flow import node_cpus, local_budget
print('salloc', node_cpus(), local_budget())"
salloc -n1 -c2 --time=00:05:00 srun python3 -c "
from gabbro.flow import node_cpus, local_budget
print('step  ', node_cpus(), local_budget())"
```

```text
salloc: Granted job allocation 96
salloc 4 2
salloc: Relinquishing job allocation 96
salloc: Granted job allocation 97
step   2 1
salloc: Relinquishing job allocation 97
```

**The thread-count demonstration** registers a stand-in tool that
writes the count it was given into its output, breaking on purpose
the contract that a threaded tool writes the same bytes at any count,
so the number shows.

**Submit and exit.** Each script is submitted with `sbatch
--parsable`, and each job runs a worker that executes one task
against a private cache, which is why there is no early cutoff
between jobs (ADR 0011). On the test cluster, with an input edited
in a sample `window` drops, the sbatch run ran both jobs and the srun
and local runs each printed `1 task(s) ran ... 1 up to date`.

**Partition precedence.** `sbatch` takes its command line over its
input environment variables, and those over the script's `#SBATCH`
lines, so `gb` passes every value a task's `Resources` states on the
`sbatch` command line as well as in the script, and leaves a value
the task did not state (a default) to the `#SBATCH` line alone, which
the variable overrides. On the test cluster, with a second partition
`other`, a task declaring `Resources(partition='other')` and
submitted with `SBATCH_PARTITION=ci` exported ran in `other`:

```python
from gabbro import tools as T
from gabbro.flow import Resources


def build(f):
    f.run('part.rsf', pipeline=[T.spike(n1=10)],
          resources=Resources(partition='other'))
```

```sh
SBATCH_PARTITION=ci gb run --executor slurm -f part.py
id=$(python3 -c "import json; print(
    json.load(open('.gabbro/slurm_jobs.json'))['jobs']['part'])")
while squeue -h -j "$id" 2>/dev/null | grep -q .; do sleep 2; done
sacct -X -n -P -o JobID,JobName,Partition -j "$id"
```

```text
submitted 1 job(s): part=191
logs land in .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
191|gb:part|other
```

(The stubbed scheduler the checks use has no partitions.)

**Arrays.** `MaxArraySize` is read from `scontrol show config`;
`--throttle K` adds `%K` to the array; the array waits on all its
producers with one `afterok`.

**The two executors are opposites on purpose**: under `sbatch` the
driver may die and nothing is lost; under `srun` the steps are the
driver's children.

**`gb status`** trusts the cache before the queue (ADR 0012). The
elements of an array removed while waiting come back from `sacct` as
one compressed row (`66_[0,2-3%2]`), which `gb status` expands into
its elements. In a shell with neither `USER` nor `LOGNAME` set it
reads the queue for the process's own user. On the test cluster, `gb
cancel` without targets on four recordings, the array of four that
filtered them, and their mean printed `cancelled 6 job(s): 90 91 92
93 94 95`.

**`gb resources suggest`**, its two rules at a few sizes (the
suggestion is advice, never a key):

```sh
python3 -c "
from gabbro.flow.slurm import suggest_mem, suggest_time
print([suggest_mem(mb) for mb in (3.5, 1000, 5000)])
print([suggest_time(s) for s in (10, 1000, 7200)])"
```

```text
['64M', '1280M', '7G']
['00:05:00', '00:25:00', '03:00:00']
```

**Limits.** A pipeline cannot span nodes by `PLAN.md` sect. 6.5.

## Provenance and `gb repro` (`docs/guide/provenance.md`)

**The decisions.** `gb lineage` is ADR 0010's addendum of 2026-09-02,
`gb status` amending a sidecar is ADR 0012, and `gb repro` with its
edges is ADR 0021.

**Why the sidecar has the shape it has.**

- It is beside the output, not in the cache: `.gabbro/cache.db` is the
  engine's working memory for one flow directory, while the sidecar
  goes wherever the output goes. Tutorial 5 reproduced a copy holding
  only the flow, the recording, and the sidecars, with no outputs and
  no cache.
- It holds the parts of the key, not only the key, because a key says
  that something changed and its parts say what. The parameters are
  the canonical ones, every default filled in, so a default changed
  later cannot change what an old record means.
- It grows without lying. A key may be added within `gabbro.prov/1`,
  and a consumer ignores keys it does not know; changing the meaning
  of a key takes `gabbro.prov/2`. The cluster keys arrived that way.

**The history line** exists for the day the sidecar is gone, and
carries no clock, user, or directory so that the same command writes
the same bytes.

**`gb lineage` from anywhere.** A sidecar names its inputs as the flow
did, relative to the directory the flow ran in, and `gb lineage`
finds that directory from the sidecar's own path and the target it
records. The page showed that a lineage verifies nothing by replacing
the raw windows and putting them back:

```sh
cp data/windows.rsf ../windows.keep
gbnoise seed=4 var=0.1 < ../windows.keep pack=y > data/windows.rsf
gb lineage --tree out/stack.rsf
gb plan
cp ../windows.keep data/windows.rsf
```

```text
data/windows.rsf       header history, no sidecar
`-- out/kept.rsf       sidecar: task kept
    `-- out/stack.rsf  sidecar: task stack
run   kept   input data/windows.rsf changed (68a572c3fb28 -> 0db8f4ff5afa)
run   stack  upstream kept will rebuild
run   count  upstream kept will rebuild
3 of 3 task(s) would run
```

**`gb status` before it amends.** Read before `gb status` ran, the
sidecar of a cluster task holds the node and the job id the job's own
worker recorded, and no peak memory:

```python
import json

prov = json.load(open('smooth.rsf.prov.json'))
print({k: prov.get(k) for k in ('host', 'slurm_job', 'max_rss_mb')})
```

```text
{'host': 'vm', 'slurm_job': '160', 'max_rss_mb': None}
```

**Four facts shaped `gb repro`** (ADR 0021). A header's history lines
carry each input path as it was written, so an output made from other
path strings hashes differently even when every sample agrees. The
engine never changes directory, so every path is relative to where
`gb` runs. A split output's digest covers its header, and the
header's `in=` names where the binary went. And the raw data may be
hundreds of gigabytes. A rerun in place would overwrite what it is
held to, a copy of the flow directory would copy the data, and a
rerun from other paths would differ in every header for no reason
worth reporting. So the rerun happens in a shadow tree.

**The shadow tree in detail.** The scratch tree itself is left out of
what is linked, the flow directory's own modules are imported afresh
through the links, and the flow is run by `gb run`'s own local path. A
file a parameter names is copied rather than linked because a tool
may read it (a table, `fold=`) or write it (`keepout=`), and a copy
serves both: a read finds the same bytes, and a write goes to the
copy, not to the original.

**The split output's two headers**, as the page showed them:

```sh
grep -h '^in=' out/stack.rsf .gabbro/repro-*/out/stack.rsf |
    sed "s|$GB_DATAPATH|\$GB_DATAPATH|; s|$PWD|\$PWD|"
```

```text
in="$GB_DATAPATH$PWD/out/stack.rsf@"
in="$GB_DATAPATH$PWD/.gabbro/repro-20260926-155027/out/stack.rsf@"
```

**A flow that globs its own outputs** cannot be rerun apart from its
outputs, and `gb repro` says so rather than reporting differences.

**The layout note.** A flow edited from `pack=False` to `pack=True`
is not called nondeterministic although the key is the same, because
the layout is the flow's setting; `tests/flow/test_repro.py` holds
this.
