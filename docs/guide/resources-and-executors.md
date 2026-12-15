# Resources and executors

Updated 2026-12-14 00:49 MST

This page explains how a flow says what its tasks need, how the local
pool spends a machine's cores on them, how the same flow runs on
SLURM as submitted jobs or as steps inside an allocation, and the
verbs that report on a cluster run, with where each stops. Tutorial 3
walks through the cluster half with a real queue.

To follow along, from the root of a built checkout:

<!-- session: slurm -->
<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/resources && cd ~/gb-guide/resources
```

The outputs below that involve SLURM come from a real one-node
cluster (SLURM 23.11.4, with accounting); the project's checks run
the same blocks against a stubbed scheduler.

## Resources

A task declares what it needs with `Resources`, per task (the
`resources=` of `f.run`, `f.map`, or a `Task`) or for the whole flow
(`f.resources = Resources(...)` inside `build()`, which every task
that states nothing takes). The defaults:

<!-- run -->
```sh
python3 -c "from gabbro.flow import Resources; print(Resources())"
```

<!-- expect -->
```text
Resources(cpus=1, mem='4G', time='01:00:00', gpus=0, partition=None, constraint=None, account=None)
```

`mem` and `time` use `sbatch`'s own spellings. **Resources never enter
the task key**: they change where a task runs, not what it writes, so
editing them rebuilds nothing (`docs/guide/rebuild-model.md`).

## The local budget

`gb run` with the local executor runs tasks in a pool against a
budget of cpus: the cpus this process may use less two, never under
one (the two are the driver's). The usable cpus are the smallest of
the core count, the scheduler's affinity mask, the cgroup's cpuset,
and `SLURM_CPUS_ON_NODE` when it is set:

<!-- run -->
```sh
python3 -c "
from gabbro.flow import node_cpus, local_budget
print(node_cpus(), local_budget())"
```

<!-- output -->
```text
4 2
```

`gb run` says which budget it took on its first line, and `--jobs N`
replaces it. A task takes its `Resources.cpus` of the budget, a task
wider than the budget runs alone, and `Resources(cpus=0)` takes all
of it: it starts only when nothing else runs, and nothing starts
beside it.

On a shared machine, a login node say, we give `--jobs`, or the run
takes all but two of its cpus. Inside a SLURM job or step
`SLURM_CPUS_ON_NODE` bounds the budget, but a command `salloc` runs
directly may run on the host we submitted from, where the variable is
not set; a local run belongs inside the allocation's step or batch
job, and the srun executor below is built for that.

## The thread count follows cpus

The engine sets `OMP_NUM_THREADS` and `GB_CPUS` for every process a
task runs to its `Resources.cpus`, over whatever the shell had, and to
the whole budget for `cpus=0`. The threaded C tools write the same
bytes at any count. The BLAS that numpy calls for a python tool's
dense algebra does not: at another thread count it can round a
factorization differently in the last bits. So the engine holds it to
one thread in every task, whatever the cpus: it sets
`OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `VECLIB_MAXIMUM_THREADS`
to 1, over the shell's too, the variables OpenBLAS and MKL read ahead
of `OMP_NUM_THREADS` and Accelerate (which numpy's wheels for an
Apple-silicon Mac are built on) reads in its place. An OpenBLAS built
on OpenMP, as conda-forge's for a Mac is, reads only
`OMP_NUM_THREADS`, so a python-backed tool (one that runs the python
package, `gbraytomo` or `gbrayleigh` say) gets `OMP_NUM_THREADS=1`
as well, and with any of the four libraries it writes the same bytes
at any `cpus`. Its cores are those of its own pool where it has one:
`gbraytomo` and `gbjointvs` start as many worker processes as
`GB_CPUS` says (outside `gb run`, as `OMP_NUM_THREADS` says), so they
keep their speed. We show the counts with a program that is not a
gabbro tool, a shell script registered with `f.tool` that writes them
into its output; such a program is started as a C tool is:

<!-- run -->
```sh
mkdir -p threads && cd threads
printf '%s\n' '#!/bin/sh' 'for last; do :; done' \
    'printf "%s %s %s\n" "$OMP_NUM_THREADS" "$OPENBLAS_NUM_THREADS" \' \
    '    "$GB_CPUS" > "$last"' \
    > threads.sh
chmod +x threads.sh
```

<!-- file: flow.py -->
```python
from pathlib import Path
from gabbro.flow import Resources, Task, ToolInfo


def build(f):
    f.tool(ToolInfo(name='threads', tool_id='threads@1',
                    binary=str(Path('threads.sh').absolute())))
    for cpus in (1, 3, 0):
        f.add(Task(name=f'cpus{cpus}', tool='threads', inputs=[],
                   output=f'cpus{cpus}.txt',
                   resources=Resources(cpus=cpus)))
```

<!-- run -->
```sh
OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 GB_CPUS=16 gb run --jobs 4
head cpus*.txt
```

<!-- expect -->
```text
local pool: 4 cpus (--jobs)
3 task(s) ran, 0 up to date
==> cpus0.txt <==
4 1 4

==> cpus1.txt <==
1 1 1

==> cpus3.txt <==
3 1 3
```

The shell's 16 reached none of them: each got its `cpus` as
`OMP_NUM_THREADS` and `GB_CPUS`, `cpus=0` the budget of four, and the
BLAS one thread. A python-backed tool in the same tasks would have
read `1` in the first column and the same `cpus` in the third. A
python action runs inside the driver and is not given a count; it
manages its own threads.

## One run at a time per flow

`gb run` and `gb clean` take a lock, `.gabbro/run.lock`, holding the
host, the pid, the start time, and the command. A second run on the
same flow is refused, naming the first, while `gb plan` and `gb
status` still answer. The example waits for the first run to hold the
lock file, not a fixed time, and its task `wait` holds the flow for 15
s, so a second `gb run` that starts slowly on a busy machine still
finds it held (#410):

<!-- run -->
```sh
mkdir -p ~/gb-guide/resources/pool && cd ~/gb-guide/resources/pool
```

<!-- file: flow.py -->
```python
import time
from pathlib import Path
from gabbro import tools as T
from gabbro.flow import Resources, Task

cpus = 2                                # threads for the smoothing


def wait(inputs, output, params):
    time.sleep(params['seconds'])
    Path(output).write_text('waited\n')


def build(f):
    f.run('smooth.rsf', pipeline=[T.spike(n1=1000, n2=10), T.smooth(rect1=5)],
          resources=Resources(cpus=cpus))
    f.add(Task(name='wait', tool='py', inputs=[], output='wait.txt',
               params={'seconds': 15}, action=wait))
```

<!-- run -->
```sh
gb run --jobs 2 > first.log &
for i in $(seq 100); do [ -e .gabbro/run.lock ] && break; sleep 0.2; done
gb run --jobs 2 || echo "refused, exit $?"
gb plan
wait
cat first.log
```

<!-- output -->
```text
error: another gb run holds this flow: gb run --jobs 2 (pid 20160 on vm, since 2026-09-26 14:42:06); wait for it, or if it is dead remove .gabbro/run.lock
refused, exit 2
ok    smooth
run   wait    this task has not run before
1 of 2 task(s) would run
local pool: 2 cpus (--jobs)
2 task(s) ran, 0 up to date
```
<!-- expect: another gb run holds this flow -->
<!-- expect: refused, exit 2 -->
<!-- expect: 2 task(s) ran, 0 up to date -->

A lock left by a run that died on this host is taken over by the next
run, with a note; one from another host cannot be checked from here
and is honoured until we remove the file. Changing `cpus` afterwards
replans nothing, as promised above:

<!-- run -->
```sh
sed -i.bak 's/^cpus = 2 /cpus = 3 /' flow.py
gb plan
```

<!-- expect -->
```text
ok    smooth
ok    wait
0 of 2 task(s) would run
```

## SLURM, submit and exit

`gb run --executor slurm` plans, writes one job script per task that
needs rebuilding under `.gabbro/slurm/`, submits each with
`--dependency=afterok` on its producers' jobs, records the ids in
`.gabbro/slurm_jobs.json`, and exits. Each job runs one task, writes
the output and its sidecar, and leaves a completion record in
`.gabbro/pending/`; the next `gb plan`, `gb why`, or `gb run` checks
each record against its output and takes it into the cache. Logs go
to `.gabbro/logs/<task>/`, never the flow directory. `Resources`
become `#SBATCH` lines:

| `Resources` | job script |
|---|---|
| `cpus=N` | `--cpus-per-task=N` |
| `cpus=0` | `--exclusive`, the whole node, in place of `--cpus-per-task` |
| `mem`, `time` | `--mem`, `--time` |
| `gpus=N` (when not 0) | `--gpus=N` |
| `partition`, `constraint`, `account` (when set) | the same names |

Every script also carries `--requeue` (a job lost to a node failure or
a preemption is requeued; a nonzero exit never is) and
`--kill-on-invalid-dep=yes` (a job whose producer failed or was
cancelled is removed rather than left waiting). We submit a two-task
flow and read the lines back:

<!-- run -->
```sh
mkdir -p ~/gb-guide/resources/slurm && cd ~/gb-guide/resources/slurm
```

<!-- file: flow.py -->
```python
from gabbro import tools as T
from gabbro.flow import Resources


def build(f):
    f.resources = Resources(mem='500M', time='00:10:00')
    wind = f.run('wind.rsf', pipeline=[T.spike(n1=1000, n2=10), T.window(n1=400)],
                 resources=Resources(cpus=2, mem='1G', time='00:05:00'))
    f.run('smooth.rsf', inputs=[wind], pipeline=[T.smooth(rect1=5)],
          resources=Resources(cpus=0))
```

<!-- run -->
```sh
gb run --executor slurm
grep -e '--cpus' -e '--exclusive' -e '--mem' -e '--time' \
    .gabbro/slurm/wind.sb .gabbro/slurm/smooth.sb
```

<!-- output -->
```text
submitted 2 job(s): wind=98 smooth=99
logs are written to .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
.gabbro/slurm/wind.sb:#SBATCH --cpus-per-task=2
.gabbro/slurm/wind.sb:#SBATCH --mem=1G
.gabbro/slurm/wind.sb:#SBATCH --time=00:05:00
.gabbro/slurm/smooth.sb:#SBATCH --exclusive
.gabbro/slurm/smooth.sb:#SBATCH --mem=4G
.gabbro/slurm/smooth.sb:#SBATCH --time=01:00:00
```
<!-- expect: submitted 2 job(s): wind= -->
<!-- expect: .gabbro/slurm/wind.sb:#SBATCH --cpus-per-task=2 -->
<!-- expect: .gabbro/slurm/smooth.sb:#SBATCH --exclusive -->
<!-- expect: .gabbro/slurm/smooth.sb:#SBATCH --mem=4G -->

The second task shows one thing to know about the flow default: a
task that states its own `Resources` replaces the flow's whole, field
by field from the defaults, so `smooth`, which gave only `cpus=0`,
asked for the default 4G and one hour rather than the flow's 500M and
ten minutes.

Partition and account are properties of a site, so
`docs/getting-started.md` sets them once per shell with
`SBATCH_PARTITION` and `SBATCH_ACCOUNT`. A value a task's `Resources`
states wins over such a variable, since `gb` passes it on the `sbatch`
command line; a value the task leaves at its default is written only
as an `#SBATCH` line, which the variable overrides.

`f.map` groups go out as one `sbatch --array` per group, cut at the
site's `MaxArraySize`; `--throttle K` lets at most K elements run at
once. Running `gb run --executor slurm` again while jobs are still
queued submits only what is neither done nor queued, and says which
it left alone (from a flow of one slow task; not a block the runner
repeats):

```text
1 task(s) still queued or running, not resubmitted: slow=36
nothing new to submit
```

Tutorial 3 shows arrays, the throttle, a cancel, and a resume on a
real queue.

## SLURM, srun steps inside an allocation

`gb run --executor srun` runs inside an allocation we hold (`salloc`,
or an `sbatch` script that runs `gb run`), keeps the driver alive, and
starts each task as a step, `srun --exclusive -n1 -N1 -c<cpus>`, with
the local pool's scheduling against the allocation's cpus
(`SLURM_JOB_CPUS_PER_NODE`, or `--jobs`). The driver records every
result itself, and there is no queue wait between tasks. Memory,
time, partition and account are the allocation's, not a step's, and
are not passed. Outside an allocation it refuses:

<!-- run: refuses -->
```sh
env -u SLURM_JOB_ID gb run --executor srun
```

<!-- output -->
```text
error: not inside a slurm allocation; run under salloc, or sbatch a script that calls gb run --executor srun
```
<!-- expect: not inside a slurm allocation -->

Under `sbatch` the driver may die and nothing is lost; under `srun`
the steps are the driver's children, so it must stay up. Long work
suits the first, many short tasks the second.

## A pipeline of your own inside a SLURM job

A SLURM job or step may start its tasks with SIGPIPE ignored, as the
cluster gabbro is tested on does, and a shell cannot give back a
signal it was started with ignored. Inside such a task, a stage of a
pipeline whose reader has gone (a later `head`, a `window` that has
its rows, or a stage that refused its input) is not ended quietly by
the signal, as it is in a shell started the usual way: its next write
fails, and it says so, in a line that ends with `Broken pipe`, and
exits 1.

gabbro's tools do not leave this to the shell. `gb` gives SIGPIPE its
default action back as each tool starts, called by name (`gb spike`)
or by link (`gbspike`), so a tool whose reader has gone ends without
a word inside a job as it does outside one. A flow is not affected
either: `gb run` starts each stage with SIGPIPE's default action under
every executor.

Two kinds of stage are outside that. A python-backed tool (`gbgrey`,
`gbrayleigh` and the others whose manual says so) behaves the same in
a job as out of one for a reason of its own: python ignores SIGPIPE
itself as it starts, wherever it is started, so what `gb` does to the
signal changes nothing for it. A stage that is not gabbro's (`cat`,
`awk`, a script of your own) meets the signal as the job left it, and
inside a job says `Broken pipe`. That line is harmless when a later
stage stopped on purpose; when one refused, its own message, printed
before, names the cause. To run a pipeline script of your own with
the default action inside a job, start it through GNU `env`
(coreutils 8.31 or later):

```sh
srun -n1 env --default-signal=PIPE bash pipeline.sh
```

or, where `env` is older, through python3:

```sh
srun -n1 python3 -c 'import os, signal, sys
signal.signal(signal.SIGPIPE, signal.SIG_DFL)
os.execvp(sys.argv[1], sys.argv[1:])' bash pipeline.sh
```

## Reporting: status, cancel, resources suggest

**`gb status`** answers per task. A task the plan would not run is
`done`; for the rest it reads `squeue` (for the user in `USER` or
`LOGNAME`) and `sacct`:

| state | meaning |
|---|---|
| `running`, `pending` | in the queue (`pending` with SLURM's reason) |
| `failed` | with the exit and the log directory; for a task that failed in a local run, `in the run of <time>: <error>` |
| `unverified` | SLURM says completed, but no verified result exists: the output is missing or is not the one the job recorded, and the task runs again at the next `gb run`. On an NFS home a result asked for in the first seconds after its job ends reads this way too (tutorial 3) |
| `unknown` | neither the queue nor the accounting knows it |
| `stale` | no job of it was submitted, with the reason `gb plan` gives for running it (`output wind.rsf is missing`; after `not submitted;` in a flow that has submitted jobs before) |

A flow run only in the local pool has no job ids, so every task it
would run reads `stale` with its reason. A task that failed in a local
run (the pool, or srun steps) has no job and no log directory: the
engine keeps its error, with the time, in `.gabbro/failed.json` until
the task next succeeds or its key moves, and `gb status` shows it
`failed`, while a task the run never started stays `stale`. For a
task with no earlier result, `gb why` and `gb plan` give that error as
the reason it runs again, and `gb run` names every task that failed,
the first in full and each other by its first line.

Where the site keeps accounting, `gb status` also writes each
finished job's peak memory into its sidecar as `max_rss_mb`
(`docs/guide/provenance.md`), and `--json` prints the rows as data.
The elements of an array removed while waiting read as cancelled; an
element `gb cancel` removed itself may have no accounting row and
reads `unknown`, as tutorial 3 shows.

**`gb cancel`** without targets cancels the newest job of every task,
an array as one id. With `--targets`, it cancels those tasks' jobs
and every job downstream of them, which could never start. It asks the queue first
and cancels only the jobs it still holds, pending, running and the
like; a job that has ended is named on a line of its own, `already
ended, not cancelled: ...`, and when every one has ended it prints
`nothing to cancel; every job has ended: ...` and cancels nothing.

**`gb resources suggest`** reads the sidecars and prints `sbatch`
values per task, or per mapped group by its widest and longest
element: memory a quarter over the peak, rounded up to 64M (whole G
above 4G), and time half again the longest wall time, rounded up to a
minute, never under five. It prints and edits nothing. The peaks come
from `sacct`'s sampling, so a job shorter than the site's sampling
interval under-reports, which the floors absorb.

## Where a task's output goes

A tool that warns does so on stderr and still exits 0, and the warning
may say the output is not what we meant. Each executor keeps a task's
stderr, and says where:

| executor | stderr of a task that succeeds | stderr of a task that fails | a python action's `print` |
|---|---|---|---|
| local pool (`gb run`, `f.run()`) | printed as the task finishes, each line led by the task's name, and kept whole in `.gabbro/logs/<task>/local-<time>.err` | in the error `gb run` prints, and in `.gabbro/failed.json` | the terminal |
| srun steps (`--executor srun`) | `.gabbro/logs/<task>/<step>.err`, each line led by the task's name | its last line in the error `gb run` prints, which names that file | `.gabbro/logs/<task>/<step>.out` |
| sbatch jobs (`--executor slurm`) | `.gabbro/logs/<task>/<job>.err`, each line led by the task's name | the same file; `gb status` names its directory | `.gabbro/logs/<task>/<job>.out` |

A tool's stdout is the output of a pipeline's stage: the next stage
reads it, and the last one's is the task's output. A plain task's tool
writes its output by name, and what it prints on stdout is not kept.
A task that writes nothing on stderr leaves no log. Two tasks whose
tools warn, run side by side:

<!-- run -->
```sh
mkdir -p ~/gb-guide/resources/stderr && cd ~/gb-guide/resources/stderr
gbspike n1=10 n2=3 o1=0 pack=y > a.rsf
gbspike n1=10 n2=3 o1=5 pack=y > b.rsf
```

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    a = f.fetch('a.rsf')
    b = f.fetch('b.rsf')
    f.run('piped.rsf', inputs=[a, b], pipeline=[T.cat(axis=3)])
    f.run('hist.rsf', inputs=[a], pipeline=[T.histogram(n1=4, min=0, max=0.5)])
```

<!-- run -->
```sh
gb run --jobs 2
cat .gabbro/logs/piped/local-*.err
```

<!-- output -->
```text
local pool: 2 cpus (--jobs)
piped: cat: input 2 has o1=5, the first has o1=0; the output keeps the first's origins
hist: histogram: 30 values outside [0, 0.5] dropped
2 task(s) ran, 0 up to date
cat: input 2 has o1=5, the first has o1=0; the output keeps the first's origins
```
<!-- expect: piped: cat: input 2 has o1=5 -->
<!-- expect: hist: histogram: 30 values outside [0, 0.5] dropped -->
<!-- expect: 2 task(s) ran, 0 up to date -->

The two tasks finish in either order, and each one's lines come out
together.

## Limits

- A pipeline is one shell pipe inside one job or step; it cannot span
  nodes.
- A step carries no memory limit of its own; a task that outgrows the
  allocation's share is the allocation's problem.
- Under `sbatch` a job runs its task even when its producer rebuilt to
  identical bytes, since a job's private cache cannot see earlier
  results; local and srun runs do spare the consumer.
- The flow directory and its inputs must be visible from the compute
  nodes, since each job imports the flow file there.
