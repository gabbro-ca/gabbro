# the submit-and-exit SLURM executor (PLAN sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the submit-and-exit SLURM executor (PLAN sect. 6.5, ADR 0011).

SlurmSubmitExecutor walks the plan, emits one sbatch per task that
needs rebuilding with --dependency=afterok on the already-submitted
producers, and exits. The driver does not stay alive: this is the
mode that survives a dropped SSH session. Each job runs this module
as a worker, which executes exactly one task and records completion
without ever opening the shared cache.db; sqlite locking is not
trustworthy on the shared filesystems clusters run flows on, so the
cache keeps a single writer, the driving process. A worker instead
drops one atomic json record into <workdir>/pending/, and the next
driving-side invocation absorbs it after re-verifying the output
digest (Cache.absorb_pending). Killing the driver mid-run therefore
loses no work, and resuming skips completed tasks.

Resources map to #SBATCH directives in a per-task script under
<workdir>/slurm/, which a user can read and resubmit by hand; the
dependency wiring rides the sbatch argv, since it is
submission-specific, and so does every value a task's Resources
states (sbatch_options), since the command line beats the site's
SBATCH_* environment and the #SBATCH lines do not. Beside each script
is its job manifest, one json line per array element (one line for a
plain job): the task and the input paths gb run planned for it. The
worker reloads the flow on the compute node, and a glob (f.fetch)
matching differently there would hand the task other inputs than the
plan showed, so it refuses when they differ (review 2026-09-26,
E25). Jobs requeue on NODE_FAIL and PREEMPTED (the
--requeue directive) and never on their own nonzero exit;
--kill-on-invalid-dep reaps dependents of a cancelled producer even
on sites without kill_invalid_depend. stdout and stderr are written to
<workdir>/logs/<task>/, never the flow directory.

A pipeline task runs as one shell pipe inside its single job, so a
pipeline node cannot span nodes; spread work across jobs by making
tasks, not stages.

Inside a job or a step the task runs through ProcExecutor, which
exports OMP_NUM_THREADS and GB_CPUS from the task's Resources.cpus
(ADR 0018), the same number --cpus-per-task and -c asked slurm for,
so a tool uses the cores its task was given and no more, and holds
numpy's BLAS to one thread (proc.BLAS_VARS and proc.PY_THREADS,
issue #435). A task that takes
all of the budget (cpus=0, ADR 0020) is an exclusive node under
sbatch and a step of the whole budget under srun. A packed pipeline
output is hashed as the job or step writes it (ADR 0019): the worker
records that digest, and the step prints it for the driver.

SrunExecutor is the other shape (PLAN sect. 6.5): the driver runs
inside an allocation (salloc, or an sbatch script that calls gb run
--executor srun) and dispatches each task as one `srun --exclusive
-n1 -N1 -c<cpus>` step, the wavefront pool of Flow._run_pool
admitting steps against the allocation's cpus. The driver stays
alive and records every result on the driving thread, exactly as a
local run does; a step writes the output and nothing else. Lower
latency than sbatch, better for many short tasks, and it dies with
the allocation. Step ids and hosts ride into the sidecars.
'''
import argparse
import json
import os
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .graph import ActionError, unsure_reason
from .proc import ProcError, ProcExecutor

## the worker and the step are this interpreter run on -m, which puts
## the working directory, the flow's own, first on sys.path: a gabbro/
## or a numpy.py lying there would run on the compute node in place of
## the real one. -P leaves the directory off (python 3.11, the
## package's floor; an older interpreter has no such option and runs
## as before), and load_flow puts the flow's directory back, last.
_SAFE = ['-P'] if sys.version_info >= (3, 11) else []


class SlurmError(RuntimeError):
    '''a refusal from the cluster side of the engine, reported as one
    sentence by gb run: sbatch missing from PATH or failing, a
    submission outside an allocation under --executor srun, or a job
    script the site would not take. str(exc) is the sentence; nothing
    else is carried.'''


def _launch(argv, **kw):
    '''subprocess.run, with a site command that is not on PATH a
    sentence rather than a traceback (review 2026-10-10, P3): a flow
    run with --executor slurm on a laptop, or on a cluster node
    without the client tools, ends in one line naming the command.'''
    try:
        return subprocess.run(argv, **kw)
    except FileNotFoundError:
        raise SlurmError(f'{argv[0]}: not found on PATH; is this a submit '
                         f'host?') from None


def slurm_job_id():
    '''this process's job as sacct and squeue name it: A_i inside an
    array element, J.S inside a step, J in a plain job, None outside
    slurm altogether.'''
    env = os.environ
    aj, at = env.get('SLURM_ARRAY_JOB_ID'), env.get('SLURM_ARRAY_TASK_ID')
    if aj and at:
        return f'{aj}_{at}'
    jid = env.get('SLURM_JOB_ID')
    if not jid:
        return None
    step = env.get('SLURM_STEP_ID', '')
    return f'{jid}.{step}' if step.isdigit() else jid


def allocation_cpus(env=None):
    '''the cpus this allocation holds, from SLURM_JOB_CPUS_PER_NODE
    ("24", "8(x2),4"); 1 when the variable is absent or unreadable.'''
    env  = os.environ if env is None else env
    spec = env.get('SLURM_JOB_CPUS_PER_NODE', '')
    total = 0
    for part in spec.split(','):
        m = re.fullmatch(r'(\d+)(?:\(x(\d+)\))?', part.strip())
        if m:
            total += int(m.group(1)) * int(m.group(2) or 1)
    return max(1, total)


def base_of(jobid):
    '''the submission a jobid belongs to: A for A_i, J for J.S.'''
    return jobid.split('_')[0].split('.')[0]


def rss_mb(text):
    '''sacct's MaxRSS ("1144K", "2.5G", a bare count of KB) in MB,
    or None for an empty field.'''
    t = text.strip()
    if not t:
        return None
    units = {'K': 1 / 1024, 'M': 1.0, 'G': 1024.0, 'T': 1024.0 ** 2}
    unit  = units.get(t[-1].upper())
    try:
        val = float(t[:-1]) if unit is not None else float(t) / 1024
    except ValueError:
        return None
    return round(val * (unit if unit is not None else 1.0), 2)


## sacct's compressed array row: 66_[0,2-3%2], a step suffix after it
_ARRAY_ROW = re.compile(r'^(\d+)_\[([^\]]*)\](.*)$')


def expand_ids(jobid):
    '''the element ids of sacct's compressed array row: 66_[0,2-3%2]
    is 66_0, 66_2 and 66_3 (an index list of numbers and ranges, a
    range's :step honoured, the %throttle dropped), as sacct reports
    the pending or cancelled elements of an array in one row. any
    other id is itself.'''
    m = _ARRAY_ROW.match(jobid)
    if m is None:
        return [jobid]
    base, spec, tail = m.groups()
    out = []
    for part in spec.split('%')[0].split(','):
        rng, _, step = part.strip().partition(':')
        lo, _, hi = rng.partition('-')
        try:
            a, b, k = int(lo), int(hi or lo), int(step or 1)
        except ValueError:
            return [jobid]
        out.extend(f'{base}_{i}{tail}' for i in range(a, b + 1, max(1, k)))
    return out or [jobid]


def sbatch_options(res):
    '''the sbatch command-line options for what a task's Resources
    states: sbatch takes its command line over its input environment
    (SBATCH_PARTITION, SBATCH_ACCOUNT and the like) and that over the
    script's #SBATCH lines, so a value the flow states wins over the
    site's environment, and a default, left to the #SBATCH lines,
    gives way to it. gpus=0 asks for nothing.'''
    out = []
    for name in res.stated():
        v = getattr(res, name)
        if name == 'cpus':
            out.append('--exclusive' if res.takes_all
                       else f'--cpus-per-task={max(1, v)}')
        elif name == 'gpus':
            if v:
                out.append(f'--gpus={v}')
        elif v is not None:
            out.append(f'--{name}={v}')
    return out


def queue_user():
    '''the user whose jobs squeue lists: USER or LOGNAME, as a login
    shell sets them, else the process's own passwd entry, so a cron
    job or a bare container with neither set still reads its queue.'''
    user = os.environ.get('USER') or os.environ.get('LOGNAME')
    if user:
        return user
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return ''


def queue_state(jobids, sacct='sacct', squeue='squeue'):
    '''what slurm knows about these jobs: {jobid: {state, reason,
    exit, elapsed, max_rss_mb, node}}, sacct for the history and
    the peak rss, squeue for the live state on top. a site may lack
    either (no accounting storage, an aged-out job) and then the
    answer is what the other knows; a jobid neither knows is absent.
    a command missing from PATH is a SlurmError naming it, not a
    traceback (outside review 2026-10-15, N6).
    the queue is read per user, never per id: squeue rejects a whole
    request when one id has aged out of the controller.'''
    ids = [j for j in jobids if j]
    if not ids:
        return {}
    bases = sorted({base_of(j) for j in ids})
    info  = {}
    p = _launch([sacct, '-n', '-P', '-j', ','.join(bases),
                 '--format=JobID,State,ExitCode,Elapsed,MaxRSS,'
                 'NodeList'], capture_output=True, text=True)
    if p.returncode == 0:
        rows = {}
        for line in p.stdout.splitlines():
            f = line.split('|')
            if len(f) >= 6:
                for jid in expand_ids(f[0]):
                    rows[jid] = [jid] + f[1:]
        for j in ids:
            ## the peak lives on the steps (.batch, or the step
            ## itself), the state on the job row.
            peak = [rss_mb(f[4]) for rid, f in rows.items()
                    if rid == j or rid.startswith(f'{j}.')]
            peak = [v for v in peak if v is not None]
            main = rows.get(j)
            if main is None and not peak:
                continue
            d = {'max_rss_mb': max(peak) if peak else None}
            if main is not None:
                d.update(state=main[1].split()[0], exit=main[2],
                         elapsed=main[3], node=main[5], reason='')
            info[j] = d
    p = _launch([squeue, '-h', '-r', '-u', queue_user(),
                 '-o', '%i|%T|%M|%R'],
                capture_output=True, text=True)
    if p.returncode == 0:
        wanted = set(ids)
        for line in p.stdout.splitlines():
            f = line.split('|')
            if len(f) < 4 or f[0] not in wanted:
                continue
            jid, state, elapsed, reason = f[:4]
            d = info.setdefault(jid, {'max_rss_mb': None, 'exit': ''})
            d.update(state=state, elapsed=elapsed)
            if state == 'PENDING':
                d['reason'] = reason.strip('()')
            else:
                d['reason'] = ''
                d['node']   = reason
    return info


## a job in one of these states is still the queue's: its task is
## not resubmitted, and a task downstream of it waits on it
LIVE_STATES = {'PENDING', 'RUNNING', 'REQUEUED', 'SUSPENDED', 'CONFIGURING',
               'COMPLETING', 'RESIZING'}


def live_jobs(jobs, sacct='sacct', squeue='squeue'):
    '''{task: jobid} for the jobs of a prior submission the queue
    still holds (review 2026-09-25, 2.7): a task whose job is queued
    or running is not submitted again. a site without the commands,
    or without the ids, knows nothing, and nothing is live.'''
    if not jobs:
        return {}
    try:
        q = queue_state(jobs.values(), sacct=sacct, squeue=squeue)
    except SlurmError:
        return {}
    return {t: j for t, j in jobs.items()
            if q.get(j, {}).get('state') in LIVE_STATES}


def load_jobs(workdir):
    '''(jobs, history) from <workdir>/slurm_jobs.json: the newest
    jobid per task, and the older ids each task had. the file is
    appended to, never overwritten (review 2026-09-25, 2.7); the
    flat form of earlier versions reads as jobs alone.'''
    try:
        d = json.loads((Path(workdir) / 'slurm_jobs.json').read_text())
    except (OSError, ValueError):
        return {}, {}
    if not isinstance(d, dict):
        return {}, {}
    if 'jobs' in d and isinstance(d['jobs'], dict):
        hist = d.get('history')
        return dict(d['jobs']), dict(hist) if isinstance(hist, dict) else {}
    return {k: v for k, v in d.items() if isinstance(v, str)}, {}


def manifest_line(task):
    '''one line of a job manifest: the task and the input paths the
    driver planned for it, as json (review 2026-09-26, E25).'''
    return json.dumps({'task': task.name, 'inputs': list(task.inputs)},
                      sort_keys=True)


def planned(manifest, index=0):
    '''(task name, planned input paths) from line `index` of a job
    manifest; a manifest that cannot be read that far is a refusal.'''
    try:
        rec = json.loads(Path(manifest).read_text().splitlines()[index])
        name, inputs = rec['task'], rec['inputs']
    except (OSError, ValueError, IndexError, KeyError, TypeError) as exc:
        raise SlurmError(f'the job manifest {manifest} has no readable '
                         f'line {index} ({type(exc).__name__})') from None
    if not isinstance(name, str) or not isinstance(inputs, list):
        raise SlurmError(f'the job manifest {manifest} line {index} names '
                         f'no task and inputs')
    return name, [str(i) for i in inputs]


def check_inputs(task, want):
    '''refuse, naming the task and the first path that differs, when
    the flow reloaded here hands the task other inputs than the driver
    planned: a glob (f.fetch) that matches a file which appeared or
    went since gb run would shift every f.map element onto another
    input, and the job would compute what the plan never showed
    (review 2026-09-26, E25).'''
    got = list(task.inputs)
    if got == want:
        return
    diff = next(((i, w, g) for i, (w, g) in enumerate(zip(want, got))
                 if w != g), None)
    if diff is not None:
        i, w, g = diff
        what = f'input {i + 1} is {g} where gb run planned {w}'
    elif len(got) > len(want):
        what = f'it has input {got[len(want)]}, which gb run did not plan'
    else:
        what = f'it lacks input {want[len(got)]}, which gb run planned'
    raise SlurmError(f'task {task.name}: the flow reloaded on this node '
                     f'gives it other inputs than gb run planned: {what}; '
                     f'nothing was run (a glob such as f.fetch matches '
                     f'differently now); run gb run again to plan afresh')


def max_array_size(scontrol='scontrol', fallback=1000):
    '''the site's MaxArraySize from `scontrol show config`: the
    number of elements one array may hold (its indices run from 0 to
    one less, per slurm.conf). the fallback when scontrol is absent
    or says nothing (review 2026-09-25, 2.10).'''
    if shutil.which(scontrol) is None:
        return fallback
    try:
        p = subprocess.run([scontrol, 'show', 'config'],
                           capture_output=True, text=True)
    except OSError:
        return fallback
    m = re.search(r'^MaxArraySize\s*=\s*(\d+)', p.stdout, re.M)
    return int(m.group(1)) if p.returncode == 0 and m else fallback


def cancel_jobs(jobids, scancel='scancel'):
    '''scancel each id; the ids that refused, with the reason.'''
    refused = []
    for jid in jobids:
        p = _launch([scancel, str(jid)], capture_output=True, text=True)
        if p.returncode != 0:
            refused.append((jid, p.stderr.strip()))
    return refused


def suggest_mem(peak_mb):
    '''sbatch --mem from a measured peak: a quarter of headroom,
    rounded up to 64M, whole G above 4G.'''
    mb = max(64, -(-int(peak_mb * 1.25) // 64) * 64)
    return f'{mb}M' if mb < 4096 else f'{-(-mb // 1024)}G'


def suggest_time(seconds):
    '''sbatch --time from a measured wall time: half again as much,
    rounded up to a minute, never under five.'''
    s = max(300, -(-int(seconds * 1.5) // 60) * 60)
    return f'{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}'


def _where():
    '''where this process runs, for the sidecar.'''
    extra = {'host': socket.gethostname()}
    jid   = slurm_job_id()
    if jid:
        extra['slurm_job'] = jid
    return extra


def refuse_away(flow, plan):
    '''refuse a submission that would run a task on another host
    (Resources.host, issue #550): a job on a compute node cannot be
    counted on to reach another machine by ssh, nor should it hold
    its node while a task runs elsewhere. before anything is
    submitted.'''
    away = [t.name for t, need, _ in plan
            if need and flow.host_of(t) is not None]
    if away:
        raise SlurmError(f'task(s) {" ".join(away)} run on another host '
                         f'(Resources.host), which a batch job does not '
                         f'reach; run them with gb run or gb run --executor '
                         f'srun, or drop host= to run them as jobs')


class SlurmSubmitExecutor:
    '''one sbatch per rebuilding task, then exit. the plan is read
    against the queue as well as the cache: a task whose job from an
    earlier submission is still queued or running is not submitted
    again, and what depends on it waits on that job (review
    2026-09-25, 2.7); submit() leaves those in `live`.'''

    def __init__(self, flow, flowfile, sbatch='sbatch', scancel='scancel',
                 sacct='sacct', squeue='squeue'):
        self.flow     = flow
        self.flowfile = Path(flowfile).absolute()
        self.sbatch   = sbatch
        self.scancel  = scancel
        self.sacct    = sacct
        self.squeue   = squeue
        self.live     = {}

    def _still_queued(self, workdir, rebuild):
        '''the rebuilding tasks whose earlier job the queue holds.'''
        jobs, _ = load_jobs(workdir)
        self.live = live_jobs({t: j for t, j in jobs.items() if t in rebuild},
                              sacct=self.sacct, squeue=self.squeue)
        return self.live

    def submit(self, verify='stat'):
        '''submit the rebuild set less what the queue still holds;
        {task name: jobid} of what was submitted now. a failed sbatch
        cancels everything queued by this call and raises, leaving
        the site queue as it was found.'''
        flow    = self.flow
        workdir = Path(flow.workdir)
        flow.check_inputs()                      # issue #295
        plan    = flow.plan(verify=verify)
        flow.check_lost(plan)                    # issue #237
        refuse_away(flow, plan)                  # issue #550
        live    = self._still_queued(workdir, {t.name for t, need, _ in plan
                                               if need})
        jobids  = dict(live)
        try:
            for task, need, _ in plan:
                if not need or task.name in live:
                    continue
                self._submit_one(task, self._deps_of(task, jobids),
                                 workdir, jobids)
        except SlurmError:
            self._cancel({j.split('_')[0] for t, j in jobids.items()
                          if t not in live})
            raise
        self._record(workdir, jobids)
        return {t: j for t, j in jobids.items() if t not in live}

    def _deps_of(self, task, jobids):
        '''producer jobids, whole arrays: a member id A_i collapses
        to its array A, because PLAN sect. 6.5 prefers afterok on
        the array over element-precise dependency chains.'''
        deps = []
        for i in task.inputs:
            p = self.flow.producer(i)
            if p is not None and p.name in jobids:
                base = jobids[p.name].split('_')[0]
                if base not in deps:
                    deps.append(base)
        return deps

    def _submit_one(self, task, deps, workdir, jobids):
        (workdir / 'logs' / task.name).mkdir(parents=True, exist_ok=True)
        sdir = workdir / 'slurm'
        sdir.mkdir(parents=True, exist_ok=True)
        manifest = sdir / f'{task.name}.manifest'
        manifest.write_text(manifest_line(task) + '\n')
        script = sdir / f'{task.name}.sb'
        script.write_text(self._script(task, workdir, manifest))
        jobids[task.name] = self._sbatch(deps, script,
                                         self.flow.resources_of(task))

    def _sbatch(self, deps, script, res):
        '''submit one script; what its Resources states rides the
        argv as well as its #SBATCH lines (sbatch_options).'''
        argv = [self.sbatch, '--parsable']
        if deps:
            argv.append('--dependency=afterok:' + ':'.join(deps))
        argv += sbatch_options(res)
        argv.append(str(script))
        p = _launch(argv, capture_output=True, text=True)
        if p.returncode != 0:
            raise SlurmError(f'sbatch failed for {script.name}: '
                             f'{p.stderr.strip()}')
        return p.stdout.strip().split(';')[0]

    @staticmethod
    def _record(workdir, jobids):
        '''the newest jobid per task into slurm_jobs.json, a task's
        earlier ids kept under history: the file is appended to,
        never overwritten (review 2026-09-25, 2.7).'''
        if not jobids:
            return
        jobs, hist = load_jobs(workdir)
        for t, j in jobids.items():
            old = jobs.get(t)
            if old is not None and old != j:
                hist.setdefault(t, [])
                if old not in hist[t]:
                    hist[t].append(old)
            jobs[t] = j
        (Path(workdir) / 'slurm_jobs.json').write_text(
            json.dumps({'jobs': jobs, 'history': hist}, sort_keys=True,
                       indent=1) + '\n')

    def _script(self, task, workdir, manifest):
        logdir = (workdir / 'logs' / task.name).absolute()
        ds = self._directives(f'gb:{task.name}',
                              self.flow.resources_of(task),
                              f'{logdir}/%j.out', f'{logdir}/%j.err')
        return self._sh(ds, f'--task {shlex.quote(task.name)} --manifest '
                            f'{shlex.quote(str(manifest.absolute()))}')

    def _directives(self, jobname, res, out, err):
        '''the #SBATCH lines; every value shell-quoted, so a flow
        directory or a task name with a space survives sbatch's own
        parse of the line (review 2026-09-25, 2.10). sbatch strips
        these quotes the way a shell does: on Wendian's Slurm 26.05.4
        (2026-10-13, jobs 2659781 and 2659893, the review of
        2026-10-10, P19) a script with nothing on sbatch's command
        line ran as 'gb:p19 a b' and as "gb:it's p19", the second
        quoted '"'"' by shlex, each writing its log into the directory
        with the space or the apostrophe. the argv of _sbatch carries
        the same options unquoted as well, and wins over these lines.'''
        q  = shlex.quote
        ds = [f'--job-name={q(jobname)}',
              f'--chdir={q(str(Path.cwd()))}',
              f'--output={q(out)}',
              f'--error={q(err)}',
              ## all of the budget is the node: exclusive, and the
              ## worker's OMP_NUM_THREADS is what the node holds.
              '--exclusive' if res.takes_all
              else f'--cpus-per-task={max(1, res.cpus)}',
              f'--mem={q(str(res.mem))}',
              f'--time={q(str(res.time))}',
              '--requeue',
              '--kill-on-invalid-dep=yes']
        if res.gpus:
            ds.append(f'--gpus={q(str(res.gpus))}')
        if res.partition:
            ds.append(f'--partition={q(str(res.partition))}')
        if res.constraint:
            ds.append(f'--constraint={q(str(res.constraint))}')
        if res.account:
            ds.append(f'--account={q(str(res.account))}')
        return ds

    def _sh(self, ds, select):
        '''the job script: directives, then the worker on one task.
        select is the worker's arguments naming the task and its job
        manifest, already shell-quoted.'''
        pydir = Path(__file__).resolve().parent.parent.parent
        return '\n'.join(
            ['#!/bin/sh'] + [f'#SBATCH {d}' for d in ds] +
            [f'export PYTHONPATH={shlex.quote(str(pydir))}'
             f'"${{PYTHONPATH:+:$PYTHONPATH}}"',
             f'exec {shlex.quote(sys.executable)} '
             f'{" ".join(["-B"] + _SAFE)} -m gabbro.flow.slurm'
             f' --worker --flow {shlex.quote(str(self.flowfile))}'
             f' --workdir '
             f'{shlex.quote(str(Path(self.flow.workdir).absolute()))}'
             f' {select}',
             ''])

    def _cancel(self, jobids):
        for jid in jobids:
            subprocess.run([self.scancel, str(jid)], capture_output=True)


class SlurmArrayExecutor(SlurmSubmitExecutor):
    '''grouped tasks (f.map) as one sbatch --array per chunk,
    everything else one sbatch each (PLAN sect. 6.5).

    a group's chunk stays within the site's MaxArraySize, read from
    `scontrol show config` (1001 on the probed site) and 1000 where
    scontrol is absent; each chunk carries a manifest mapping
    SLURM_ARRAY_TASK_ID to a task name and the input paths gb run
    planned for it, and a resumed group renumbers densely over only
    the elements still missing.
    dependencies take afterok on the array as a whole; a group is
    submitted only after every producer of every member, so a
    2000-element map lands as two submissions plus whatever feeds
    it.'''

    def __init__(self, flow, flowfile, sbatch='sbatch',
                 scancel='scancel', throttle=None, max_array=None,
                 scontrol='scontrol', sacct='sacct', squeue='squeue'):
        super().__init__(flow, flowfile, sbatch=sbatch, scancel=scancel,
                         sacct=sacct, squeue=squeue)
        self.throttle  = throttle
        if max_array is None:
            max_array = max_array_size(scontrol)
        self.max_array = max(1, int(max_array))

    def submit(self, verify='stat'):
        flow    = self.flow
        workdir = Path(flow.workdir)
        flow.check_inputs()                      # issue #295
        plan    = flow.plan(verify=verify)
        flow.check_lost(plan)                    # issue #237
        refuse_away(flow, plan)                  # issue #550
        rebuild = {t.name for t, need, _ in plan if need}
        live    = self._still_queued(workdir, rebuild)
        jobids  = dict(live)
        ## units are atomic submissions, a whole group or one task,
        ## in plan order; a unit goes out once every producer of
        ## every member has a jobid or needs no rebuild. a member the
        ## queue still holds leaves its group and keeps its job.
        units, grouped = [], {}
        for t, need, _ in plan:
            if not need or t.name in live:
                continue
            if t.group:
                if t.group not in grouped:
                    grouped[t.group] = []
                    units.append((t.group, grouped[t.group]))
                grouped[t.group].append(t)
            else:
                units.append((None, [t]))
        try:
            pending = units
            while pending:
                left, moved = [], False
                for unit in pending:
                    gname, members = unit
                    deps = self._unit_deps(gname, members, jobids,
                                           rebuild)
                    if deps is None:
                        left.append(unit)
                        continue
                    if gname is None:
                        self._submit_one(members[0], deps, workdir,
                                         jobids)
                    else:
                        self._submit_group(gname, members, deps,
                                           workdir, jobids)
                    moved = True
                if pending and not moved:
                    raise SlurmError('submission deadlock; the flow '
                                     'has a dependency cycle')
                pending = left
        except SlurmError:
            self._cancel({j.split('_')[0] for t, j in jobids.items()
                          if t not in live})
            raise
        self._record(workdir, jobids)
        return {t: j for t, j in jobids.items() if t not in live}

    def _unit_deps(self, gname, members, jobids, rebuild):
        '''whole-array producer jobids for a unit, or None while a
        producer is not yet submitted.'''
        names = {m.name for m in members}
        deps  = []
        for m in members:
            for i in m.inputs:
                p = self.flow.producer(i)
                if p is None or p.name not in rebuild:
                    continue
                if p.name in names:
                    if len(names) > 1:
                        raise SlurmError(
                            f'array group {gname!r} depends on '
                            f'itself; split the map')
                    continue
                if p.name not in jobids:
                    return None
                base = jobids[p.name].split('_')[0]
                if base not in deps:
                    deps.append(base)
        return deps

    def _submit_group(self, group, members, deps, workdir, jobids):
        (workdir / 'logs' / group).mkdir(parents=True, exist_ok=True)
        sdir = workdir / 'slurm'
        sdir.mkdir(parents=True, exist_ok=True)
        logdir = (workdir / 'logs' / group).absolute()
        for ci in range(0, len(members), self.max_array):
            chunk    = members[ci:ci + self.max_array]
            ix       = ci // self.max_array
            manifest = sdir / f'{group}@{ix}.manifest'
            manifest.write_text(''.join(manifest_line(m) + '\n'
                                        for m in chunk))
            spec = f'0-{len(chunk) - 1}'
            if self.throttle:
                spec += f'%{int(self.throttle)}'
            ds = self._directives(f'gb:{group}',
                                  self.flow.resources_of(chunk[0]),
                                  f'{logdir}/%A_%a.out',
                                  f'{logdir}/%A_%a.err')
            ds.append(f'--array={shlex.quote(spec)}')
            script = sdir / f'{group}@{ix}.sb'
            script.write_text(self._sh(
                ds, f'--manifest {shlex.quote(str(manifest.absolute()))}'
                    f' --index "$SLURM_ARRAY_TASK_ID"'))
            base = self._sbatch(deps, script,
                                self.flow.resources_of(chunk[0]))
            for k, m in enumerate(chunk):
                jobids[m.name] = f'{base}_{k}'


class SrunExecutor:
    '''the driver inside an allocation, one srun step per task.

    plugs into Flow.run(executor=..., jobs=...) like the local pool:
    `jobs` is the cpu budget the wavefront admits against, defaulting
    to the allocation's cpus, and each step asks for the task's
    Resources.cpus (and gpus) with --exclusive, so slurm itself keeps
    steps off each other's cores and defers one that does not fit.
    mem, time, partition, account, and constraint are properties of
    the allocation, not of a step, and are not passed. run() returns
    the step id and host for the sidecar; the driving thread records
    the result, a step writes the output and nothing else.'''

    def __init__(self, flow, flowfile, jobs=None, srun='srun'):
        if not os.environ.get('SLURM_JOB_ID'):
            raise SlurmError('not inside a slurm allocation; run under '
                             'salloc, or sbatch a script that calls '
                             'gb run --executor srun')
        self.flow     = flow
        self.flowfile = Path(flowfile).absolute()
        self.srun     = srun
        self.jobs     = max(1, int(jobs)) if jobs else allocation_cpus()
        self.jobids   = {}
        self._lock    = threading.Lock()

    def run(self, task, cpus=None):
        ## a task on another host runs there from this driver, not as a
        ## step of the allocation (issue #550)
        if self.flow.host_of(task) is not None:
            from .remote import RemoteExecutor
            return RemoteExecutor(self.flow).run(task)
        res    = self.flow.resources_of(task)
        wd     = Path(self.flow.workdir).absolute()
        logdir = wd / 'logs' / task.name
        logdir.mkdir(parents=True, exist_ok=True)
        ## a task taking all of the budget is handed it at admission
        ## (ADR 0020); the step asks slurm for that many and tells
        ## the step process, whose tools then run on them.
        if not cpus:
            cpus = self.jobs if res.takes_all else max(1, res.cpus)
        argv = [self.srun, '--exclusive', '-n1', '-N1',
                f'-c{cpus}', f'--job-name=gb:{task.name}']
        if res.gpus:
            argv.append(f'--gpus={res.gpus}')
        pydir = Path(__file__).resolve().parent.parent.parent
        env   = dict(os.environ)
        env['PYTHONPATH'] = str(pydir) + (
            ':' + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
        argv += [sys.executable, '-B', *_SAFE, '-m', 'gabbro.flow.slurm',
                 '--step',
                 '--flow', str(self.flowfile), '--workdir', str(wd),
                 '--task', task.name, '--cpus', str(cpus)]
        p = subprocess.run(argv, capture_output=True, text=True, env=env)
        ## the step announces itself on its first stdout line, so the
        ## logs and the sidecar can name it even when it then fails;
        ## its last line carries the output digest when the step
        ## hashed the output as it wrote it (ADR 0019).
        m     = re.search(r'^gb-step job=(\S+) host=(\S+)$', p.stdout, re.M)
        jid   = m.group(1) if m else f'{os.environ["SLURM_JOB_ID"]}.unknown'
        host  = m.group(2) if m else None
        mh    = re.search(r'^gb-step hash=([0-9a-f]+)$', p.stdout, re.M)
        (logdir / f'{jid}.out').write_text(p.stdout)
        (logdir / f'{jid}.err').write_text(p.stderr)
        if p.returncode != 0:
            ProcExecutor._discard(task.output)
            tail = p.stderr.strip().splitlines()
            raise ProcError(f'task {task.name}: srun step {jid} exited '
                            f'{p.returncode}: '
                            f'{tail[-1] if tail else "(no stderr)"}; '
                            f'see {logdir}/{jid}.err')
        with self._lock:
            self.jobids[task.name] = jid
            SlurmSubmitExecutor._record(wd, self.jobids)
        extra = {'slurm_job': jid}
        if host:
            extra['host'] = host
        if mh:
            extra['output_hash'] = mh.group(1)
        return extra


def _load_private(flowfile, workdir, task_name):
    '''the flow rebuilt against a private scratch cache, so nothing
    inside a job touches the shared cache.db; the tempdir it lives
    in, for the caller to remove.'''
    from .cli import load_flow
    tmp  = tempfile.mkdtemp(prefix='gb-worker-')
    flow = load_flow(flowfile, tmp)
    task = flow.by_name.get(task_name)
    if task is None:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SlurmError(f'no task named {task_name!r} in {flowfile}')
    return flow, task, tmp


def step(flowfile, workdir, task_name, cpus=None):
    '''execute one task under srun and nothing else: the driver that
    launched the step is alive and records the result itself. the
    first stdout line names the step and host for it, the last the
    output digest when the step hashed the output as it wrote it
    (ADR 0019). cpus is the count the driver asked slurm for, the
    thread count of a task that takes all of the budget.'''
    from .cli import DispatchExecutor
    where = _where()
    print(f'gb-step job={where.get("slurm_job", "none")} '
          f'host={where["host"]}', flush=True)
    flow, task, tmp = _load_private(flowfile, workdir, task_name)
    try:
        Path(task.output).parent.mkdir(parents=True, exist_ok=True)
        try:
            extra = DispatchExecutor(flow).run(task, cpus=cpus)
        except BaseException:
            ProcExecutor._discard(task.output)
            raise
        if isinstance(extra, dict) and extra.get('output_hash'):
            print(f'gb-step hash={extra["output_hash"]}', flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def worker(flowfile, workdir, task_name=None, manifest=None, index=0):
    '''execute one task inside a job and record completion.

    the flow is rebuilt against a private scratch cache, so nothing
    here touches the shared cache.db; the completion record arrives in
    <workdir>/pending/ by atomic rename. a failing task discards its
    output and sidecars and leaves no record, exactly as a local run
    leaves nothing plausible behind. with a job manifest (every job
    gb run submits has one), the task is line `index` of it, and a
    reloaded task whose inputs differ from the ones planned there is
    refused before anything is written (review 2026-09-26, E25);
    task_name, when given too, must be the one the line names. a
    task whose input is missing when the job starts runs without its
    key parts, as it does in a local run, and the key is taken once
    it has finished; with the input missing still it fails in the
    sentence of Flow._unkeyed, which main prints in one line (issue
    #295). a task whose action ran code that is not the text of its
    file (a helper the flow loads through a bytecode cache python
    took for current) has run and is not recorded, as Flow._record
    leaves it, and the job's log says so in the plan's words (issue
    #338).'''
    from .cli import DispatchExecutor
    workdir = Path(workdir)
    want    = None
    if manifest is not None:
        name, want = planned(manifest, index)
        if task_name is not None and task_name != name:
            raise SlurmError(f'the job names task {task_name} but line '
                             f'{index} of its manifest names {name}')
        task_name = name
    flow, task, tmp = _load_private(flowfile, workdir, task_name)
    try:
        if want is not None:
            check_inputs(task, want)
        Path(task.output).parent.mkdir(parents=True, exist_ok=True)
        ## the key parts before the task runs, as the driver takes
        ## them (graph._decide): under sbatch the window between
        ## submit and completion is the whole job, and a binary
        ## rebuilt or an input replaced inside it must not be
        ## recorded as accounted for (review 2026-09-25, 2.1). with
        ## an input missing there are none to take, and the task runs
        ## without them, as _decide lets it.
        flow.cache.forget()
        try:
            parts = flow._parts(task, 'stat')
        except FileNotFoundError:
            parts = None
        t0 = time.time()
        try:
            extra = DispatchExecutor(flow).run(task)
        except BaseException:
            ProcExecutor._discard(task.output)
            raise
        wall_ms = int((time.time() - t0) * 1000)
        ## the key of a task that ran without its parts is taken now,
        ## as Flow._record takes it; with the input missing still the
        ## job fails in the engine's sentence and records nothing.
        if parts is None:
            flow.cache.forget()
            try:
                parts = flow._parts(task, 'stat')
            except FileNotFoundError as exc:
                raise flow._unkeyed(task, exc.filename) from None
        ## code that is not the text its key was taken from (issue
        ## #338): the task has run, and no record and no sidecar is
        ## written for it, as Flow._record leaves it, so the next plan
        ## that loads the file afresh rebuilds.
        doubt = flow._unsure.get(task.name)
        if doubt:
            flow._leave_unrecorded(task)
            print(f'task {task.name}: ' + unsure_reason(doubt),
                  file=sys.stderr)
            return
        ## the digest taken as the output was written (ADR 0019),
        ## else a read of the file; the driver re-verifies either
        ## when it absorbs the record.
        out_hash = (extra or {}).get('output_hash') or \
            flow.cache.file_digest(task.output, verify='hash')
        flow._write_prov(task, parts, out_hash, t0, wall_ms, _where())
        rec = {'schema':      'gabbro.pending/1',
               'task':        task.name,
               'output':      str(task.output),
               'key':         flow._key(parts),
               'output_hash': out_hash,
               'inputs':      list(task.inputs),
               'parts':       parts,
               'wall_ms':     wall_ms,
               'started':     time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                            time.gmtime(t0))}
        ## the temp name carries the pid: two workers with one key (a
        ## resubmission racing its predecessor) must not interleave
        ## their writes into one file the driver then discards as
        ## invalid, losing both completions (review 2026-09-26, E23).
        pend = workdir / 'pending'
        pend.mkdir(parents=True, exist_ok=True)
        tmpf = pend / f'.{rec["key"]}.{os.getpid()}.tmp'
        tmpf.write_text(json.dumps(rec, sort_keys=True, indent=1,
                                   default=str) + '\n')
        os.replace(tmpf, pend / f'{rec["key"]}.json')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='gabbro.flow.slurm',
        description='the worker half of the SLURM executor')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--worker', action='store_true',
                      help='run one task and record completion (a '
                           'batch job)')
    mode.add_argument('--step', action='store_true',
                      help='run one task and nothing else (an srun '
                           'step; the driver records it)')
    ap.add_argument('--flow', required=True, help='the flow file')
    ap.add_argument('--workdir', default='.gabbro')
    ap.add_argument('--task', default=None, help='the task to run')
    ap.add_argument('--manifest', default=None,
                    help='worker only: the job manifest, one json line '
                         'per array element naming the task and the input '
                         'paths gb run planned for it; the worker refuses '
                         'a task whose reloaded inputs differ')
    ap.add_argument('--index', type=int, default=0,
                    help='worker only: the manifest line to run, the '
                         'array task id (default: 0)')
    ap.add_argument('--cpus', type=int, default=None,
                    help='step only: the cpus the driver asked for')
    args = ap.parse_args(argv)
    if args.task is None and (args.step or args.manifest is None):
        ap.error('--task is required, or --manifest for a worker')
    try:
        if args.worker:
            worker(args.flow, args.workdir, args.task, args.manifest,
                   args.index)
        else:
            step(args.flow, args.workdir, args.task, cpus=args.cpus)
    except (SlurmError, ProcError, ActionError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
