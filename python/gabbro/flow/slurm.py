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
                (workdir / 'logs' / task.name).mkdir(parents=True,
                                                     exist_ok=True)
                sdir = workdir / 'slurm'
                sdir.mkdir(parents=True, exist_ok=True)
                script = sdir / f'{task.name}.sb'
                script.write_text(self._script(task, workdir))
                deps = [jobids[flow.by_out[i].name] for i in task.inputs
                        if i in flow.by_out
                        and flow.by_out[i].name in jobids]
                argv = [self.sbatch, '--parsable']
                if deps:
                    argv.append('--dependency=afterok:' + ':'.join(deps))
                argv.append(str(script))
                p = subprocess.run(argv, capture_output=True, text=True)
                if p.returncode != 0:
                    raise SlurmError(f'sbatch failed for task '
                                     f'{task.name}: {p.stderr.strip()}')
                jobids[task.name] = p.stdout.strip().split(';')[0]
        except SlurmError:
            self._cancel(jobids.values())
            raise
        if jobids:
            (workdir / 'slurm_jobs.json').write_text(
                json.dumps(jobids, sort_keys=True, indent=1) + '\n')
        return jobids

    def _script(self, task, workdir):
        res    = self.flow.resources_of(task)
        logdir = (workdir / 'logs' / task.name).absolute()
        ds = [f'--job-name=gb:{task.name}',
              f'--chdir={Path.cwd()}',
              f'--output={logdir}/%j.out',
              f'--error={logdir}/%j.err',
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
        pydir = Path(__file__).resolve().parent.parent.parent
        return '\n'.join(
            ['#!/bin/sh'] + [f'#SBATCH {d}' for d in ds] +
            [f'export PYTHONPATH={shlex.quote(str(pydir))}'
             f'"${{PYTHONPATH:+:$PYTHONPATH}}"',
             f'exec {shlex.quote(sys.executable)} -B -m gabbro.flow.slurm'
             f' --worker --flow {shlex.quote(str(self.flowfile))}'
             f' --workdir {shlex.quote(str(workdir.absolute()))}'
             f' --task {shlex.quote(task.name)}',
             ''])

    def _cancel(self, jobids):
        for jid in jobids:
            subprocess.run([self.scancel, str(jid)], capture_output=True)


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
