# Tutorial 3: run the same flow on SLURM without changing it

Updated 2026-09-26 08:47 MDT

In this tutorial we take the `flow.py` of tutorial 2, unchanged, and
run it on a SLURM cluster: we submit it and let the driver exit, watch
the queue, and let the next plan take in what the jobs did. Then we
fan a pipeline out over several inputs with `f.map`, which becomes one
job array, throttle it, cancel part of it, and resume. Last, we run
the same flow again as `srun` steps inside an allocation. It takes
about twenty minutes on an idle cluster.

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
export SBATCH_PARTITION=<partition> SBATCH_ACCOUNT=<account>
```

The cluster above needed neither. From the root of the built
checkout, we set up as before and copy tutorial 2's flow, unchanged:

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
logs land in .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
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
grep -e '--cpus' -e '--mem' -e '--time' -e '--requeue' -e '--kill' .gabbro/slurm/filtered.sb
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

Once the queue is empty, the next driving verb (`gb plan`, `gb why`,
`gb run`) absorbs the records the jobs left: it hashes each output
again, folds the ones that match into the cache, and discards any
that do not, which costs a rebuild and never a stale result. We wait
for our jobs to leave the queue, then plan:

<!-- run -->
```sh
while squeue -h -u "$USER" | grep -q .; do sleep 5; done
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
3 sidecar(s) amended from sacct
```
<!-- expect: 0 of 3 task(s) would run -->
<!-- expect: 3 done -->

The loop waits for every job of ours, so on an account with other
work in the queue we watch `gb status` instead. Where the site keeps
accounting, `gb status` also writes each job's peak memory into its
sidecar (`max_rss_mb`), which is what `gb resources suggest` reads
later. A resubmission now finds nothing to do:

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
submitted 9 job(s): rec1=62 rec2=63 rec3=64 rec4=65 filt-0=66_0 filt-1=66_1 filt-2=66_2 filt-3=66_3 mean=67
logs land in .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
#SBATCH --array=0-3%2
             JOBID PARTITION     NAME     USER ST       TIME  NODES NODELIST(REASON)
                67        ci  gb:mean     root PD       0:00      1 (Dependency)
        66_[0-3%2]        ci  gb:filt     root PD       0:00      1 (None)
                65        ci  gb:rec4     root PD       0:00      1 (None)
                64        ci  gb:rec3     root PD       0:00      1 (None)
                63        ci  gb:rec2     root PD       0:00      1 (None)
                62        ci  gb:rec1     root PD       0:00      1 (None)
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
them, since a job waiting on a cancelled producer could never start:

<!-- run -->
```sh
gb cancel --targets rec2.rsf
```

<!-- output -->
```text
cancelled 3 job(s): 63 66_1 67
```
<!-- expect: cancelled 3 job(s): -->

Three jobs: the recording, its element of the array, and the mean.
The scheduler then goes one step further than the three we asked for.
The array waits on all four recordings as one dependency, so when
`rec2` is gone the array's dependency can never be met and
`--kill-on-invalid-dep` removes the array's other three elements as
well:

<!-- run -->
```sh
while squeue -h -u "$USER" | grep -q .; do sleep 5; done
gb status
```

<!-- output -->
```text
done        rec1              62   00:00:00       3.52M  vm
failed      rec2              63  cancelled exit 0:0; see .gabbro/logs/rec2/
done        rec3              64   00:00:00        3.5M  vm
done        rec4              65   00:00:00       3.53M  vm
unknown     filt-0          66_0  not queued and no verified result; see .gabbro/logs/filt/
unknown     filt-1          66_1  not queued and no verified result; see .gabbro/logs/filt/
unknown     filt-2          66_2  not queued and no verified result; see .gabbro/logs/filt/
unknown     filt-3          66_3  not queued and no verified result; see .gabbro/logs/filt/
failed      mean              67  cancelled exit 0:0; see .gabbro/logs/mean/
3 done, 2 failed, 4 unknown
result mean: 0 of 1 up to date
3 sidecar(s) amended from sacct
```

Two things in that table are worth reading carefully. The recordings
that finished are `done`, from the cache, and stay done. The array's
elements say `unknown` rather than cancelled: `sacct` reports the
elements removed while waiting as one compressed row for the whole
array (here `66_[0,2-3%2]|CANCELLED`), which `gb status` does not
expand, so
it finds no row for each element and says what it does know, that
nothing is queued and nothing was recorded. The verdict that matters
is the same either way: none of them is done.

Resuming is running the same command again. The plan decides what is
missing and submits only that:

<!-- run -->
```sh
gb run --executor slurm --throttle 2
while squeue -h -u "$USER" | grep -q .; do sleep 5; done
gb plan
gb status
```

<!-- output -->
```text
submitted 6 job(s): rec2=68 filt-0=69_0 filt-1=69_1 filt-2=69_2 filt-3=69_3 mean=70
logs land in .gabbro/logs/<task>/; rerun gb plan after the queue drains to see what completed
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
done        rec1              62   00:00:00       3.52M  vm
done        rec2              68   00:00:00       3.59M  vm
done        rec3              64   00:00:00        3.5M  vm
done        rec4              65   00:00:00       3.53M  vm
done        filt-0          69_0   00:00:00       3.62M  vm
done        filt-1          69_1   00:00:00       3.52M  vm
done        filt-2          69_2   00:00:01       3.51M  vm
done        filt-3          69_3   00:00:01       3.64M  vm
done        mean              70   00:00:00       3.64M  vm
9 done
result mean: 1 of 1 up to date
6 sidecar(s) amended from sacct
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
rec1     1        3.5M        4G       64M      0.0s  01:00:00  00:05:00
rec2     1        3.6M        4G       64M      0.0s  01:00:00  00:05:00
rec3     1        3.5M        4G       64M      0.0s  01:00:00  00:05:00
rec4     1        3.5M        4G       64M      0.0s  01:00:00  00:05:00
filt     4        3.6M        4G       64M      0.0s  01:00:00  00:05:00
mean     1        3.6M        4G       64M      0.0s  01:00:00  00:05:00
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
