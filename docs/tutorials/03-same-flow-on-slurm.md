# Tutorial 3: run the same flow on SLURM without changing it

Updated 2026-12-03 22:37 MST

In this tutorial we take the `flow.py` as tutorial 2 left it and run
it, unchanged, on a SLURM cluster: we submit it and let the driver
exit, watch the queue, and let the next plan take in what the jobs
did. Then we
fan a pipeline out over several inputs with `f.map`, which becomes one
job array, throttle it, cancel part of it, and resume. Last, we run
the same flow again as `srun` steps inside an allocation. It takes
about forty-five minutes on an idle cluster, and longer where a job
waits in the queue.

**Where the output shown here came from.** Every output below was
pasted from a run against a real SLURM 23.11.4 cluster of one node (4
cpus, 16 GB), with `slurmctld`, `slurmd`, and `slurmdbd` keeping
accounting in MariaDB, set up by hand in a container on 2026-09-26
from the one-node configuration the ci slurm job uses. In ci, the
same blocks run against a stubbed scheduler (`tests/docs/run_tutorials.py`)
whose `sbatch` runs each job to completion before it returns: ci
checks that every command works and prints its stable lines, but a
stub has no queue, so the job ids, the timings, and every state other
than done are the real cluster's alone.

## Before we start

We need a cluster where we can `sbatch`, and a flow directory the
compute nodes can see: the jobs import the flow file and read and
write its outputs where it lives, so it belongs in home or a project
directory, not in a login node's `/tmp`. Partition and account are
facts about the site, not the flow; if the site needs them, we set
them once per shell (`docs/getting-started.md`, A first flow):

```sh
export SBATCH_PARTITION=PARTITION SBATCH_ACCOUNT=ACCOUNT
export SALLOC_PARTITION=PARTITION SALLOC_ACCOUNT=ACCOUNT
```

with the site's names in place of the two words in capitals. `sbatch`
reads the first pair and `salloc`, which the last section uses, reads
the second: with only the first set, `salloc` asks for the default
partition and charges the default account.

Three more things are true of a shared cluster and of no laptop:

- **A login node is shared.** Plain `gb run` takes every cpu of the
  node it is on but two, so on a login node we say `gb run --jobs 2`,
  or submit (`--executor slurm`), which runs nothing there.
- **The data goes where the flow is.** A flow's outputs are packed,
  one file each, into the flow directory, which here is in home and
  counts against its quota. For large outputs we set `f.pack = False`
  in `build(f)`: the headers stay in the flow directory and the
  binaries go to `GB_DATAPATH` on scratch (`docs/getting-started.md`,
  A first flow).
- **A home served by NFS shows new files late.** A file a compute
  node has just written can stay invisible on the login node for up to
  a minute, and the engine does not yet wait for it (issue 233 in the
  project's tracker). Two notes below say what that does to this
  tutorial; a flow directory on a parallel filesystem does not have
  the problem.

The cluster above needed neither variable. From the root of the built
checkout, we set up as before and copy tutorial 2's flow as that
tutorial left it (its two edits included):

<!-- session: slurm -->
<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-tutorials/03 && cd ~/gb-tutorials/03
cp ../02/flow.py .
```

The jobs inherit the environment `gb run` submits them from, which
is `sbatch`'s default; that is how they find the tools, through the
launcher's `GB_BIN` or through `PATH`.

## Submit, and let the driver exit

`--executor slurm` plans the flow as `gb run` always does, then
submits one `sbatch` per task that needs rebuilding, each waiting on
its producers with `--dependency=afterok`, and exits:

<!-- run -->
```sh
gb run --executor slurm
```

<!-- output -->
```text
submitted 3 job(s): gather=59 filtered=60 figure=61
logs are written to .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
```
<!-- expect: submitted 3 job(s): gather= -->

Nothing of ours is running now. Each job runs a worker that executes
exactly one task, writes its output and sidecar, and drops a record
into `.gabbro/pending/`; it never opens the cache, which has one
writer, the driver (ADR 0011). We can close the terminal here and
lose nothing.

The job scripts are ordinary files, and they are where the task's
`Resources` become `#SBATCH` lines. This flow states none, so every
task takes the defaults, one cpu, 4 GB, one hour:

<!-- run -->
```sh
grep -e '--cpus' -e '--mem' -e '--time' -e '--requeue' -e '--kill' \
    .gabbro/slurm/filtered.sb
```

<!-- expect -->
```text
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=01:00:00
#SBATCH --requeue
#SBATCH --kill-on-invalid-dep=yes
```

`--requeue` lets SLURM requeue a job lost to a node failure or a
preemption (a nonzero exit is never requeued), and
`--kill-on-invalid-dep=yes` removes a job whose producer failed or
was cancelled instead of leaving it waiting forever.

## Watch the queue

`gb status` answers per task from the cache first and the scheduler
second: a task the plan would not run is `done` whatever the queue
says, and only for the rest does it ask `squeue` and `sacct`:

<!-- run -->
```sh
squeue -u "$USER"
gb status
```

<!-- output -->
```text
             JOBID PARTITION     NAME     USER ST       TIME  NODES NODELIST(REASON)
                61        ci gb:figur     root PD       0:00      1 (Dependency)
                60        ci gb:filte     root PD       0:00      1 (Dependency)
                59        ci gb:gathe     root PD       0:00      1 (None)
running     gather              59       0:01              vm
pending     filtered            60  Dependency
pending     figure              61  Dependency
1 running, 2 pending
```

Once our jobs have left the queue, the next driving verb (`gb plan`,
`gb why`, `gb run`) absorbs the records the jobs left: it hashes each
output again, folds the ones that match into the cache, and discards
any that do not, which costs a rebuild and never a stale result. We
wait until `gb status` shows none of our tasks pending or running,
then plan:

<!-- run -->
```sh
while gb status | grep -qE '^(pending|running) '; do sleep 5; done
gb plan
gb status
```

<!-- output -->
```text
ok    gather
ok    filtered
ok    figure
0 of 3 task(s) would run
done        gather              59   00:00:01       3.46M  vm
done        filtered            60   00:00:00       3.48M  vm
done        figure              61   00:00:01        3.6M  vm
3 done
```
<!-- expect: 0 of 3 task(s) would run -->
<!-- expect: 3 done -->

The loop asks `gb status`, which looks up this flow's jobs and no
others, so an interactive allocation or another flow's jobs in our
queue do not keep it waiting, as `squeue -u "$USER"` would. Where the
site keeps accounting, `gb status` also writes each job's peak memory
into its sidecar (`max_rss_mb`), which is what `gb resources suggest`
reads later.

**On an NFS home**, wait a minute after the queue drains before the
first `gb status` or `gb plan`, where the loop above does not. Asked
in the first seconds after a short job ends, either one finds the job
finished and its output not yet visible, drops the job's record, and
from then on reports the task as `unverified` and the plan as `run
... this task has not run before`, although the output and its
sidecar are in the directory and correct. Nothing is lost but the
record: the next `gb run --executor slurm` runs that task again.

A resubmission now finds nothing to do:

<!-- run -->
```sh
gb run --executor slurm
```

<!-- expect -->
```text
nothing to submit; everything is up to date
```

That is the whole of "without changing it": the flow file that ran
on the laptop in tutorial 2 ran here as three jobs, and the cache
agrees with what they made.

## Fan out: `f.map` becomes one array

Most real flows apply one pipeline to many inputs, one shot gather
after another. `f.map` declares that: one task per element, each with
its own key, output, and sidecar, grouped so that the SLURM executor
submits the group as one `sbatch --array` rather than one job each.
We write a second flow in a directory of its own, beside tutorial
3's rather than inside it: `gb clean` counts every sidecar below the
flow's directory as that flow's business, so a flow inside another
flow's directory would have its outputs listed as the outer flow's
orphans. It records the
gather four times with independent noise, filters every recording in
one map, and averages the four; averaging $N$ recordings with
independent noise divides the noise's standard deviation by
$\sqrt{N}$, so the mean is twice as clean as any one of them.

<!-- run -->
```sh
mkdir -p ~/gb-tutorials/03-map && cd ~/gb-tutorials/03-map
```

<!-- file: flow.py -->
```python
from gabbro import tools as T

## the gather of tutorial 2, recorded nrec times with independent noise
tx     = 'sqrt(0.16+(x2/2)^2)'          # [s] t0 = 0.4 s, v = 2 km/s
arg    = f'(pi*20*(x1-{tx}))^2'         # ricker argument at 20 Hz
ricker = f'(1-2*{arg})*exp(-{arg})'
nrec   = 4                              # recordings


def build(f):
    recs = [f.run(f'rec{i}.rsf',
                  pipeline=[T.math(n1=500, d1=0.004, n2=48, d2=0.025,
                                   label2='Offset', unit2='km',
                                   result=ricker),
                            T.noise(seed=i, var=0.04)])
            for i in range(1, nrec + 1)]
    filt = f.map('filt-{stem}.rsf', recs,
                 pipeline=[T.window(n1=250), T.bandpass(flo=5, fhi=30)])
    f.run('mean.rsf', inputs=filt, pipeline=[T.add(scale=str(1 / nrec))])
    f.result('mean', ['mean.rsf'])
```

`f.map` names its tasks after the group and the element's index
(`filt-0` to `filt-3`) and its outputs from the template
(`filt-rec1.rsf` to `filt-rec4.rsf`). `f.result` names a group of
outputs that `gb status` reports on. We submit with a throttle of two,
so at most two elements of the array run at once:

<!-- run -->
```sh
gb run --executor slurm --throttle 2
grep -e '--array' .gabbro/slurm/filt@0.sb
squeue -u "$USER"
```

<!-- output -->
```text
submitted 9 job(s): rec1=174 rec2=175 rec3=176 rec4=177 filt-0=178_0 filt-1=178_1 filt-2=178_2 filt-3=178_3 mean=179
logs are written to .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
#SBATCH --array=0-3%2
             JOBID PARTITION     NAME     USER ST       TIME  NODES NODELIST(REASON)
               179        ci  gb:mean     root PD       0:00      1 (Dependency)
       178_[0-3%2]        ci  gb:filt     root PD       0:00      1 (None)
               177        ci  gb:rec4     root PD       0:00      1 (None)
               176        ci  gb:rec3     root PD       0:00      1 (None)
               175        ci  gb:rec2     root PD       0:00      1 (None)
               174        ci  gb:rec1     root PD       0:00      1 (None)
```
<!-- expect: submitted 9 job(s): rec1= -->
<!-- expect: #SBATCH --array=0-3%2 -->

Nine tasks went out as six submissions: four plain jobs for the
recordings, one array of four for the filter, and one job for the
mean. The array waits on all four recordings together, with one
`afterok` on the array as a whole, and the mean waits on the array.
Arrays are cut at the site's `MaxArraySize` (read from `scontrol`),
so a map over ten thousand gathers is ten submissions, not ten
thousand.

## Cancel part of it, and resume

We change our mind about the second recording. `gb cancel --targets`
cancels the jobs of the tasks named and of everything downstream of
them, since a job waiting on a cancelled producer could never start.
On an idle cluster these jobs run for about a second each, so the
command has to follow the submission at once to find anything still
queued; typed a few seconds later it reports jobs that had already
finished, and the table below then shows every task done:

<!-- run -->
```sh
gb cancel --targets rec2.rsf
```

<!-- output -->
```text
cancelled 3 job(s): 175 178_1 179
```
<!-- expect: cancel -->

Three jobs: the recording, its element of the array, and the mean.
`gb cancel` asks the queue first and cancels only what it still
holds. On an idle cluster the jobs may have ended before we typed the
command; it then cancels nothing and says so, `nothing to cancel;
every job has ended: 175 178_1 179`, the status below reads `done`
for every task, and the resume has nothing to submit. A job that had
ended beside others that had not is named on a line of its own,
`already ended, not cancelled`.
The scheduler then goes one step further than the three we asked for.
The array waits on all four recordings as one dependency, so when
`rec2` is gone the array's dependency can never be met and
`--kill-on-invalid-dep` removes the array's other three elements as
well:

<!-- run -->
```sh
while gb status | grep -qE '^(pending|running) '; do sleep 5; done
gb status
```

<!-- output -->
```text
done        rec1             174   00:00:01       3.26M  vm
failed      rec2             175  cancelled exit 0:0; see .gabbro/logs/rec2/
done        rec3             176   00:00:01       3.34M  vm
done        rec4             177   00:00:01       3.27M  vm
failed      filt-0         178_0  cancelled exit 0:0; see .gabbro/logs/filt/
unknown     filt-1         178_1  not queued and no verified result; see .gabbro/logs/filt/
failed      filt-2         178_2  cancelled exit 0:0; see .gabbro/logs/filt/
failed      filt-3         178_3  cancelled exit 0:0; see .gabbro/logs/filt/
failed      mean             179  cancelled exit 0:0; see .gabbro/logs/mean/
3 done, 5 failed, 1 unknown
result mean: 0 of 1 up to date
```

Two things in that table are worth reading carefully. The recordings
that finished are `done`, from the cache, and stay done. The three
elements the scheduler removed while they waited come back from
`sacct` as one compressed row for the whole array (here
`178_[0,2-3%2]|CANCELLED`), which `gb status` expands into its
elements, so they read as cancelled. The element `gb cancel` removed
itself, `filt-1`, has no row in `sacct` at all on this cluster, so
`gb status` says what it does know, that nothing is queued and
nothing was recorded: `unknown`. The verdict that matters is the same
either way: none of them is done.

Resuming is running the same command again. The plan decides what is
missing and submits only that:

<!-- run -->
```sh
gb run --executor slurm --throttle 2
while gb status | grep -qE '^(pending|running) '; do sleep 5; done
gb plan
gb status
```

<!-- output -->
```text
submitted 6 job(s): rec2=180 filt-0=181_0 filt-1=181_1 filt-2=181_2 filt-3=181_3 mean=182
logs are written to .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
ok    rec1
ok    rec2
ok    rec3
ok    rec4
ok    filt-0
ok    filt-1
ok    filt-2
ok    filt-3
ok    mean
0 of 9 task(s) would run
done        rec1             174   00:00:01       3.26M  vm
done        rec2             180   00:00:01       3.37M  vm
done        rec3             176   00:00:01       3.34M  vm
done        rec4             177   00:00:01       3.27M  vm
done        filt-0         181_0   00:00:00       3.33M  vm
done        filt-1         181_1   00:00:00       3.26M  vm
done        filt-2         181_2   00:00:00       3.21M  vm
done        filt-3         181_3   00:00:00       3.23M  vm
done        mean             182   00:00:00       3.21M  vm
9 done
result mean: 1 of 1 up to date
```
<!-- expect: 0 of 9 task(s) would run -->
<!-- expect: 9 done -->
<!-- expect: result mean: 1 of 1 up to date -->

The three recordings that had finished were not resubmitted; the one
we cancelled was, with the whole array and the mean behind it.

## Size the next run from this one

`gb resources suggest` reads the peak memory `gb status` scraped into
the sidecars and the wall times the engine recorded, and prints
`sbatch` values with headroom, per task or per mapped group (sized by
its widest and longest element):

<!-- run -->
```sh
gb resources suggest
```

<!-- output -->
```text
unit  runs    peak rss   mem now   suggest   longest  time now  suggest
rec1     1        3.3M        4G       64M      0.0s  01:00:00  00:05:00
rec2     1        3.4M        4G       64M      0.0s  01:00:00  00:05:00
rec3     1        3.3M        4G       64M      0.0s  01:00:00  00:05:00
rec4     1        3.3M        4G       64M      0.0s  01:00:00  00:05:00
filt     4        3.3M        4G       64M      0.0s  01:00:00  00:05:00
mean     1        3.2M        4G       64M      0.0s  01:00:00  00:05:00
```
<!-- expect: unit  runs    peak rss   mem now   suggest   longest  time now  suggest -->

The suggestion is printed, never applied; putting it into the flow
is a `Resources(mem='64M', time='00:05:00')` we write ourselves.
These jobs last about a second, no longer than the accounting's
sampling interval (one second on this cluster), so the peaks shown, a
few MB for a python worker, are under-reported; the floors (64M, five
minutes) are what absorb that.

## The same flow as srun steps inside an allocation

The other way to use a cluster is to hold an allocation and run the
driver inside it: `--executor srun` keeps the driver alive and starts
each task as an `srun` step, the local pool's scheduling with the
allocation's cpus as the budget. It suits many short tasks, where
queueing one job per task costs more than the tasks. We clean
tutorial 2's flow and run it that way:

<!-- run -->
```sh
cd ~/gb-tutorials/03
gb clean
salloc -n1 -c4 --time=00:10:00 gb run --executor srun
gb status
```

<!-- output -->
```text
removed 6 file(s)
salloc: Granted job allocation 74
3 task(s) ran as srun steps of job 74, 0 up to date
salloc: Relinquishing job allocation 74
done        gather            74.0   00:00:00       3.32M  vm
done        filtered          74.1   00:00:01        3.3M  vm
done        figure            74.2   00:00:00        3.2M  vm
3 done
3 sidecar(s) amended from sacct
```
<!-- expect: 3 task(s) ran as srun steps of job -->
<!-- expect: 3 done -->

At many sites a command given to `salloc` runs on the node `salloc`
was typed on, the login node, while the steps run on the allocation's
node. **On an NFS home** that driver can look for an output the step
has just written, not see it yet, and stop with a traceback that ends
`FileNotFoundError: [Errno 2] No such file or directory:
'gather.rsf'`. It did so every time on the cluster where this note
was made. Running the driver inside a batch job, on the node that
writes the files, avoids it; this script ran there, from the same
home, and the flow was up to date afterwards:

```sh
#!/bin/sh
#SBATCH --job-name=gb-driver
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --time=00:10:00
#SBATCH --output=driver-%j.out
gb run --executor srun
```

It is submitted with `sbatch` from the flow directory, from a shell
where `gb` is on `PATH` and the partition and account are set as
above. `--cpus-per-task` is the budget the steps share, so a larger
flow asks for more, and the memory and the time are the whole run's.

The two executors are opposites on purpose. Under `sbatch` the driver
exits and nothing is lost if the login session drops; under `srun`
the steps are the driver's children, so it has to stay up (inside
`salloc`, or inside an `sbatch` script that runs `gb run --executor
srun`), and in return there is no queue wait between tasks and no
record to absorb, since the driver records each result itself. The
step ids (`74.0` and on) go into the sidecars as the job that made
each output.

## Where next

- `docs/guide/resources-and-executors.md` covers `Resources`, the
  local budget, the thread count, and every executor in one place.
- `docs/tutorials/04-first-tool.md` writes a new tool, which a flow
  can call the moment it is built.
