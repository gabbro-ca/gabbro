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
<workdir>/slurm/, which a user can read and resubmit by hand; only
the dependency wiring rides the sbatch argv, since it is
submission-specific. Jobs requeue on NODE_FAIL and PREEMPTED (the
--requeue directive) and never on their own nonzero exit;
--kill-on-invalid-dep reaps dependents of a cancelled producer even
on sites without kill_invalid_depend. stdout and stderr land in
<workdir>/logs/<task>/, never the flow directory.

A pipeline task runs as one shell pipe inside its single job, so a
pipeline node cannot span nodes; spread work across jobs by making
tasks, not stages.
'''
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .proc import ProcError, ProcExecutor


class SlurmError(RuntimeError):
    pass


class SlurmSubmitExecutor:
    '''one sbatch per rebuilding task, then exit.'''

    def __init__(self, flow, flowfile, sbatch='sbatch', scancel='scancel'):
        self.flow     = flow
        self.flowfile = Path(flowfile).absolute()
        self.sbatch   = sbatch
        self.scancel  = scancel

    def submit(self, verify='stat'):
        '''submit the whole rebuild set; {task name: jobid}. a failed
        sbatch cancels everything queued so far and raises, leaving
        the site queue as it was found.'''
        flow    = self.flow
        workdir = Path(flow.workdir)
        jobids  = {}
        try:
            for task, need, _ in flow.plan(verify=verify):
                if not need:
                    continue
                self._submit_one(task, self._deps_of(task, jobids),
                                 workdir, jobids)
        except SlurmError:
            self._cancel({j.split('_')[0] for j in jobids.values()})
            raise
        self._record(workdir, jobids)
        return jobids

    def _deps_of(self, task, jobids):
        '''producer jobids, whole arrays: a member id A_i collapses
        to its array A, because PLAN sect. 6.5 prefers afterok on
        the array over element-precise dependency chains.'''
        deps = []
        for i in task.inputs:
            p = self.flow.by_out.get(i)
            if p is not None and p.name in jobids:
                base = jobids[p.name].split('_')[0]
                if base not in deps:
                    deps.append(base)
        return deps

    def _submit_one(self, task, deps, workdir, jobids):
        (workdir / 'logs' / task.name).mkdir(parents=True, exist_ok=True)
        sdir = workdir / 'slurm'
        sdir.mkdir(parents=True, exist_ok=True)
        script = sdir / f'{task.name}.sb'
        script.write_text(self._script(task, workdir))
        jobids[task.name] = self._sbatch(deps, script)

    def _sbatch(self, deps, script):
        argv = [self.sbatch, '--parsable']
        if deps:
            argv.append('--dependency=afterok:' + ':'.join(deps))
        argv.append(str(script))
        p = subprocess.run(argv, capture_output=True, text=True)
        if p.returncode != 0:
            raise SlurmError(f'sbatch failed for {script.name}: '
                             f'{p.stderr.strip()}')
        return p.stdout.strip().split(';')[0]

    @staticmethod
    def _record(workdir, jobids):
        if jobids:
            (workdir / 'slurm_jobs.json').write_text(
                json.dumps(jobids, sort_keys=True, indent=1) + '\n')

    def _script(self, task, workdir):
        logdir = (workdir / 'logs' / task.name).absolute()
        ds = self._directives(f'gb:{task.name}',
                              self.flow.resources_of(task),
                              f'{logdir}/%j.out', f'{logdir}/%j.err')
        return self._sh(ds, [], shlex.quote(task.name))

    def _directives(self, jobname, res, out, err):
        ds = [f'--job-name={jobname}',
              f'--chdir={Path.cwd()}',
              f'--output={out}',
              f'--error={err}',
              f'--cpus-per-task={max(1, res.cpus)}',
              f'--mem={res.mem}',
              f'--time={res.time}',
              '--requeue',
              '--kill-on-invalid-dep=yes']
        if res.gpus:
            ds.append(f'--gpus={res.gpus}')
        if res.partition:
            ds.append(f'--partition={res.partition}')
        if res.constraint:
            ds.append(f'--constraint={res.constraint}')
        if res.account:
            ds.append(f'--account={res.account}')
        return ds

    def _sh(self, ds, pre, taskref):
        '''the job script: directives, any preamble lines, then the
        worker on one task. taskref is already shell-quoted or a
        shell expansion the preamble defined.'''
        pydir = Path(__file__).resolve().parent.parent.parent
        return '\n'.join(
            ['#!/bin/sh'] + [f'#SBATCH {d}' for d in ds] + pre +
            [f'export PYTHONPATH={shlex.quote(str(pydir))}'
             f'"${{PYTHONPATH:+:$PYTHONPATH}}"',
             f'exec {shlex.quote(sys.executable)} -B -m gabbro.flow.slurm'
             f' --worker --flow {shlex.quote(str(self.flowfile))}'
             f' --workdir '
             f'{shlex.quote(str(Path(self.flow.workdir).absolute()))}'
             f' --task {taskref}',
             ''])

    def _cancel(self, jobids):
        for jid in jobids:
            subprocess.run([self.scancel, str(jid)], capture_output=True)


class SlurmArrayExecutor(SlurmSubmitExecutor):
    '''grouped tasks (f.map) as one sbatch --array per chunk,
    everything else one sbatch each (PLAN sect. 6.5).

    a group's chunk stays below the site's MaxArraySize (1001 on the
    probed site, so the default 1000 fits anywhere sane), each chunk
    carries a manifest mapping SLURM_ARRAY_TASK_ID to a task name,
    and a resumed group renumbers densely over only the elements
    still missing. dependencies take afterok on the array as a
    whole; a group is submitted only after every producer of every
    member, so a 2000-element map lands as two submissions plus
    whatever feeds it.'''

    def __init__(self, flow, flowfile, sbatch='sbatch',
                 scancel='scancel', throttle=None, max_array=1000):
        super().__init__(flow, flowfile, sbatch=sbatch, scancel=scancel)
        self.throttle  = throttle
        self.max_array = max(1, int(max_array))

    def submit(self, verify='stat'):
        flow    = self.flow
        workdir = Path(flow.workdir)
        jobids  = {}
        plan    = flow.plan(verify=verify)
        rebuild = {t.name for t, need, _ in plan if need}
        ## units are atomic submissions, a whole group or one task,
        ## in plan order; a unit goes out once every producer of
        ## every member has a jobid or needs no rebuild.
        units, grouped = [], {}
        for t, need, _ in plan:
            if not need:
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
            self._cancel({j.split('_')[0] for j in jobids.values()})
            raise
        self._record(workdir, jobids)
        return jobids

    def _unit_deps(self, gname, members, jobids, rebuild):
        '''whole-array producer jobids for a unit, or None while a
        producer is not yet submitted.'''
        names = {m.name for m in members}
        deps  = []
        for m in members:
            for i in m.inputs:
                p = self.flow.by_out.get(i)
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
            manifest.write_text('\n'.join(m.name for m in chunk) + '\n')
            spec = f'0-{len(chunk) - 1}'
            if self.throttle:
                spec += f'%{int(self.throttle)}'
            ds = self._directives(f'gb:{group}',
                                  self.flow.resources_of(chunk[0]),
                                  f'{logdir}/%A_%a.out',
                                  f'{logdir}/%A_%a.err')
            ds.append(f'--array={spec}')
            pre = ['name=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" '
                   + shlex.quote(str(manifest.absolute())) + ')']
            script = sdir / f'{group}@{ix}.sb'
            script.write_text(self._sh(ds, pre, '"$name"'))
            base = self._sbatch(deps, script)
            for k, m in enumerate(chunk):
                jobids[m.name] = f'{base}_{k}'


def worker(flowfile, workdir, task_name):
    '''execute one task inside a job and record completion.

    the flow is rebuilt against a private scratch cache, so nothing
    here touches the shared cache.db; the completion record lands in
    <workdir>/pending/ by atomic rename. a failing task discards its
    output and sidecars and leaves no record, exactly as a local run
    leaves nothing plausible behind.'''
    from .cli import DispatchExecutor, load_flow
    workdir = Path(workdir)
    tmp     = tempfile.mkdtemp(prefix='gb-worker-')
    try:
        flow = load_flow(flowfile, tmp)
        task = flow.by_name.get(task_name)
        if task is None:
            raise SlurmError(f'no task named {task_name!r} in {flowfile}')
        Path(task.output).parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        try:
            DispatchExecutor(flow).run(task)
        except BaseException:
            ProcExecutor._discard(task.output)
            raise
        wall_ms = int((time.time() - t0) * 1000)
        flow.cache.forget()
        parts    = flow._parts(task, 'stat')
        out_hash = flow.cache.file_digest(task.output, verify='hash')
        flow._write_prov(task, parts, out_hash, t0, wall_ms)
        rec = {'schema':      'gabbro.pending/1',
               'task':        task.name,
               'output':      str(task.output),
               'key':         flow._key(parts),
               'output_hash': out_hash,
               'parts':       parts,
               'wall_ms':     wall_ms,
               'started':     time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                            time.gmtime(t0))}
        pend = workdir / 'pending'
        pend.mkdir(parents=True, exist_ok=True)
        tmpf = pend / f'.{rec["key"]}.tmp'
        tmpf.write_text(json.dumps(rec, sort_keys=True, indent=1,
                                   default=str) + '\n')
        os.replace(tmpf, pend / f'{rec["key"]}.json')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='gabbro.flow.slurm',
        description='the worker half of the SLURM executor')
    ap.add_argument('--worker', action='store_true',
                    help='run one task and record completion')
    ap.add_argument('--flow', required=True, help='the flow file')
    ap.add_argument('--workdir', default='.gabbro')
    ap.add_argument('--task', required=True, help='the task to run')
    args = ap.parse_args(argv)
    if not args.worker:
        ap.error('only --worker mode exists here; submission is '
                 'gb run --executor slurm')
    try:
        worker(args.flow, args.workdir, args.task)
    except (SlurmError, ProcError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
