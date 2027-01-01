# the command-line face of the flow engine: plan, why, run, clean,
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the command-line face of the flow engine: plan, why, run, clean,
the cluster's reporting verbs status, cancel and resources, and the
recovery verbs lineage, orphans and repro, which need no flow file.

The `gb` binary execs this module (ADR 0010), so `gb plan` and
`python3 -m gabbro.flow.cli plan` are the same command, but for the
working directory, which `gb` leaves off the front of sys.path
(load_flow puts the flow's own directory back, last). The flow is a
user python file, flow.py by default, defining

    def build(f):    # f is a gabbro.flow.Flow
        ...

which registers tools and tasks through the engine's own API; the CLI
adds nothing to the DSL. Stdlib only, like everything in this package.
'''
import argparse
import functools
import glob
import importlib.abc
import importlib.machinery
import importlib.util
import json
import linecache
import os
import platform
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

from . import lineage, repro, viz
from .. import datapath
from .graph import ActionError, Flow, FlowError, in_environment, normpath
from .lock import LockHeld, RunLock
## the dispatcher is the engine's (issue #241) and is named here too,
## so `from gabbro.flow.cli import DispatchExecutor` keeps working
from .proc import (DRIVER_CPUS, DispatchExecutor, ProcError, command,
                   local_budget, node_cpus, output_files,
                   remove_output_path, resolve)

## what a task key is allowed to notice by default: nothing. a flow
## file can append to f.allowlist inside build(). PLAN sect. 6.4.
## GB_DATAPATH is not here on purpose: it moves a binary, it never
## changes one; nor is OMP_NUM_THREADS, which the engine sets from
## Resources.cpus and which cannot change bytes either, every
## threaded tool being held to the same output at any count
## (ADR 0018).
DEFAULT_ALLOWLIST = []


def _pin_source(path, src):
    '''keep the text that was compiled as the text inspect reads for
    it. the identity walk hashes the source of what runs, and a
    helper edited after the flow loaded, before its key was taken,
    would otherwise record the new text's key against the old code's
    output (review 2026-09-26, E9). a linecache entry without an
    mtime is never dropped by checkcache.'''
    linecache.cache[str(path)] = (len(src), None, src.splitlines(True),
                                  str(path))


class _SourceLoader(importlib.machinery.SourceFileLoader):
    '''a module of the flow's own tree, compiled from its source text
    and never from __pycache__, with no bytecode written. the cache
    validates a pyc by the source's mtime and size, so an edit that
    changes neither, a one-character change within the same second,
    runs the previous module and plans up to date (review
    2026-09-26, E9). load_flow gave the flow file this treatment
    already; its imports get the same.'''

    def get_code(self, fullname):
        path = self.get_filename(fullname)
        data = self.get_data(path)
        _pin_source(path, importlib.util.decode_source(data))
        return self.source_to_code(data, path)


class _FlowTreeFinder(importlib.abc.MetaPathFinder):
    '''finds a module the ordinary path finder would, and hands one
    whose source lies under the flow's directory tree, or anywhere
    the identity walk follows (any file that is not the environment,
    review 2026-09-26, E8), to _SourceLoader, so the text the key
    hashes is the text that runs; anything else is left to the
    finders behind it.'''

    def __init__(self, root):
        self.root = root

    def find_spec(self, fullname, path=None, target=None):
        spec = importlib.machinery.PathFinder.find_spec(fullname, path,
                                                        target)
        if spec is None or not isinstance(
                spec.loader, importlib.machinery.SourceFileLoader):
            return None
        origin = Path(spec.loader.path).resolve()
        inside = origin.parent == self.root or self.root in origin.parents
        if not inside and in_environment(str(origin)):
            return None
        spec.loader = _SourceLoader(spec.loader.name, spec.loader.path)
        spec.cached = None
        return spec


def _watch_tree(root):
    '''one finder per flow tree, ahead of the path finder.'''
    if not any(isinstance(f, _FlowTreeFinder) and f.root == root
               for f in sys.meta_path):
        sys.meta_path.insert(0, _FlowTreeFinder(root))
    importlib.invalidate_caches()


def _where(exc, path):
    '''(file, line) of the innermost frame of exc that lies in the
    flow file, or of the frame it was raised from when none does: the
    place a user opens the editor at.'''
    if isinstance(exc, SyntaxError) and exc.lineno is not None:
        return exc.filename or str(path), exc.lineno
    tb   = exc.__traceback__
    hit  = None
    last = (str(path), 0)
    while tb is not None:
        last = (tb.tb_frame.f_code.co_filename, tb.tb_lineno)
        if last[0] == str(path):
            hit = last
        tb = tb.tb_next
    return hit or last


def _flow_failed(exc, path, traceback):
    '''a flow file that does not compile, or whose build(f) raises
    something of its own: one sentence, path:line: what, unless
    --traceback asked for the full trace (review 2026-10-10, P6).'''
    if traceback:
        raise exc
    file, line = _where(exc, path)
    msg = exc.msg if isinstance(exc, SyntaxError) else str(exc)
    raise SystemExit(f'{file}:{line}: {type(exc).__name__}: {msg}'
                     f' (--traceback after the verb shows the full trace)'
                     ) from None


def _flow_dirs_last(root):
    '''the flow file's directory, then the working directory, at the
    END of sys.path when they are not on it already. the launcher
    leaves the working directory off the path (PY_BOOT in
    src/cli/gbutil.c), so that a gabbro/ or a numpy.py lying in a data
    directory is never imported in place of the real one; a flow's own
    helper modules still import from beside it, after the standard
    library and everything installed. a helper named like an installed
    module therefore gives way to it, where it used to hide it.'''
    for d in (str(root), os.getcwd()):
        if d not in sys.path:
            sys.path.append(d)


def load_flow(file, workdir, traceback=False):
    path = Path(file)
    if not path.exists():
        raise SystemExit(f'no flow file at {path}. a flow is a python '
                         f'file defining build(f); -f names one '
                         f'explicitly.')
    _flow_dirs_last(path.resolve().parent)
    _watch_tree(path.resolve().parent)
    spec = importlib.util.spec_from_file_location('gb_flowfile', path)
    mod  = importlib.util.module_from_spec(spec)
    sys.modules['gb_flowfile'] = mod
    ## compile the source ourselves rather than calling exec_module. the
    ## loader validates its __pycache__ entry against the source's mtime
    ## and size, so an edit that changes neither, a one-character change
    ## made within the same second, runs the PREVIOUS flow: nothing
    ## replans, nothing rebuilds, and nothing says so. that is the
    ## silently-stale failure PLAN sect. 6.4 calls release-blocking,
    ## reached above the engine rather than inside it, which is why the
    ## adversarial suite cannot see it. get_source reads the file;
    ## get_code is what consults the cache. a flow file is read once per
    ## run, so the cache buys nothing and can cost a wrong run. the
    ## modules it imports from its own tree, and from anywhere else
    ## that is not the environment, get the same through
    ## _FlowTreeFinder.
    src = spec.loader.get_source('gb_flowfile')
    _pin_source(path, src)
    try:
        exec(compile(src, str(path), 'exec'), mod.__dict__)
    except Exception as exc:                                  # noqa: BLE001
        _flow_failed(exc, path, traceback)
    build = getattr(mod, 'build', None)
    if not callable(build):
        raise SystemExit(f'{path} defines no build(f) function')
    flow = Flow(workdir=workdir, env=dict(os.environ),
                allowlist=list(DEFAULT_ALLOWLIST))
    flow.resolver = resolve
    try:
        build(flow)
        ## the checks that need the whole flow (issues #281, #286)
        flow.validate()
    except (FlowError, ProcError) as exc:
        ## a mistake in the flow's own description: a clear sentence,
        ## not a traceback.
        raise SystemExit(f'{path}: {exc}') from None
    except Exception as exc:                                  # noqa: BLE001
        _flow_failed(exc, path, traceback)
    if not flow.tasks:
        raise SystemExit(f'{path}: build(f) added no tasks')
    return flow


## ---- the verbs ----------------------------------------------------------

def cmd_plan(flow, args):
    ## a task that cannot run stops the plan (issue #295), and so
    ## does one that would run on raw data whose binary is gone, before
    ## a line of the plan is printed (issue #237)
    flow.check_inputs()
    plan = flow.plan(verify=args.verify)
    flow.check_lost(plan)
    if args.json:
        print(json.dumps([{'task': t.name, 'output': t.output,
                           'rebuild': need, 'reason': reason}
                          for t, need, reason in plan], indent=1))
        return 0
    if args.dot:
        ## pure dot, no summary: this output feeds a parser.
        print(viz.dot(plan, flow.producers()))
        return 0
    if args.tree or args.boxy:
        print(viz.tree(plan, flow.producers()) if args.tree
              else viz.boxy(plan, flow.producers()))
        n = sum(1 for _, need, _ in plan if need)
        print(f'{n} of {len(plan)} task(s) would run')
        return 0
    n = _listing(plan)
    print(f'{n} of {len(plan)} task(s) would run')
    return 0


def _listing(plan, flow=None):
    '''the lines of gb plan, one per task, and with a flow the command
    of each task that would run under its line (gb run --dry-run,
    issue #246); the count of those that would run.'''
    w = max((len(t.name) for t, _, _ in plan), default=0)
    n = 0
    for t, need, reason in plan:
        if need:
            n += 1
            print(f'run   {t.name:{w}}  {reason}')
            if flow is not None:
                print(f'{"":{w + 8}}{command(flow, t)}')
        else:
            print(f'ok    {t.name}')
    return n


def cmd_why(flow, args):
    name = args.target
    if name not in flow.by_name and normpath(name) in flow.by_out:
        name = flow.by_out[normpath(name)].name
    if name not in flow.by_name:
        print(f'no task or output named {args.target!r}', file=sys.stderr)
        return 2
    print(flow.why(name, verify=args.verify))
    return 0


def _locked(flow, verb, fn, args):
    '''run and clean write the outputs and the cache, so one at a
    time per flow: a second is refused naming the first (lock.py).'''
    try:
        with RunLock(flow.workdir, verb):
            return fn(flow, args)
    except LockHeld as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2


def cmd_run(flow, args):
    '''gb run: every task, or the targets named and what they read,
    brought up to date; with --force the targets named, or every
    task, run again where they are up to date; with --dry-run gb
    plan's listing with each command, and nothing run (issue #246).
    the targets are named as gb repro names them.'''
    wants = list(args.names) + list(args.targets or [])
    ## a value is never given on the command line (ruled 2026-12-13,
    ## issue #246): a word holding = that names nothing is one
    for want in wants:
        if ('=' in want and want not in flow.by_name
                and normpath(want) not in flow.by_out):
            print(f'error: {want} names no task or output, and gb run '
                  f'takes no value on its command line: read it in flow.py '
                  f'from a JSON file or an environment variable, as '
                  f'docs/guide/rebuild-model.md shows under "A value from '
                  f'a file or the environment"', file=sys.stderr)
            return 2
    try:
        named = repro._chosen(flow, wants)
    except repro.Refusal as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    if wants:
        flow.only = repro._upstream(flow, named)
    if args.force:
        flow.forced = set(named)
    if args.dry_run:
        ## as gb plan, which writes nothing and takes no lock
        flow.check_inputs()
        plan = flow.plan(verify=args.verify)
        flow.check_lost(plan)
        try:
            n = _listing(plan, flow)
        except ProcError as exc:
            ## a tool with no binary: the sentence the run would stop with
            print(f'error: {exc}', file=sys.stderr)
            return 1
        print(f'{n} of {len(plan)} task(s) would run{_rest(flow)}')
        return 0
    return _locked(flow, 'run', _run, args)


def _rest(flow):
    '''the end of a run's last line under targets: the tasks they do
    not need, which the run did not look at.'''
    if flow.only is None:
        return ''
    return f', {len(flow.tasks) - len(flow.only)} not needed by the targets'


def _looked_at(flow):
    '''the count of the tasks a run looked at: every task, or the
    targets and what they read.'''
    return len(flow.tasks if flow.only is None else flow.only)


class _Saying:
    '''gb run --verbose (issue #246): the executor of the run, with
    each task's command printed on stdout as the task starts, a whole
    line at a time, since the tasks of a pool start side by side. the
    budgets the engine reads of an executor are the wrapped one's.'''

    def __init__(self, flow, inner):
        self.flow  = flow
        self.inner = inner
        self.width = max((len(t.name) for t in flow._toposort()), default=0)
        self.lock  = threading.Lock()

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def run(self, task, **kw):
        line = f'run   {task.name:{self.width}}  {command(self.flow, task)}\n'
        with self.lock:
            sys.stdout.write(line)
            sys.stdout.flush()
        return self.inner.run(task, **kw)


def _run(flow, args):
    if args.executor == 'slurm':
        return _run_slurm(flow, args)
    if args.executor == 'srun':
        return _run_srun(flow, args)
    ## the budget, said once: what --jobs asked for, or the default
    ## (ADR 0020) and where it came from.
    if args.jobs:
        jobs = max(1, args.jobs)
        print(f'local pool: {jobs} cpus (--jobs)', flush=True)
    else:
        jobs = local_budget()
        print(f'local pool: {jobs} cpus ({node_cpus()} usable here, '
              f'less {DRIVER_CPUS} for the driver); --jobs N overrides',
              flush=True)
    ex = DispatchExecutor(flow, jobs=jobs, gpus=args.gpus)
    try:
        done = flow.run(verify=args.verify,
                        executor=_Saying(flow, ex) if args.verbose else ex)
    except (FlowError, ProcError, ActionError) as exc:
        _say_failed(flow, exc)
        return 1
    print(f'{done} task(s) ran, {_looked_at(flow) - done} up to date'
          f'{_rest(flow)}')
    return 0


def _say_failed(flow, exc):
    '''the error that stopped a run in full, and the first line of
    every other task that failed in it (issue #290), which gb status
    and gb why keep saying until the task succeeds.'''
    print(f'error: {exc}', file=sys.stderr)
    others = [e for e in flow.run_errors if e is not exc]
    for e in others:
        print(f'error: {str(e).splitlines()[0]}', file=sys.stderr)
    if others:
        print(f'{len(others) + 1} task(s) failed; gb status lists them',
              file=sys.stderr)


def _run_srun(flow, args):
    '''the driver inside an allocation, one srun step per task, the
    same wavefront as the local pool against the allocation's cpus.'''
    if args.gpus is not None:
        print('error: --gpus belongs to the local pool; the cluster '
              'allocates cards from Resources.gpus', file=sys.stderr)
        return 2
    from .slurm import SlurmError, SrunExecutor
    try:
        ex   = SrunExecutor(flow, args.file, jobs=args.jobs)
        done = flow.run(verify=args.verify,
                        executor=_Saying(flow, ex) if args.verbose else ex,
                        jobs=ex.jobs)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    except (ProcError, ActionError) as exc:
        _say_failed(flow, exc)
        return 1
    print(f'{done} task(s) ran as srun steps of job '
          f'{os.environ.get("SLURM_JOB_ID")}, '
          f'{_looked_at(flow) - done} up to date{_rest(flow)}')
    return 0


def _run_slurm(flow, args):
    '''submit everything and exit; the driver does not stay alive.'''
    if args.jobs is not None:
        print('error: --jobs belongs to the local and srun executors; '
              'sbatch concurrency comes from the queue', file=sys.stderr)
        return 2
    if args.gpus is not None:
        print('error: --gpus belongs to the local pool; the cluster '
              'allocates cards from Resources.gpus', file=sys.stderr)
        return 2
    if args.verbose:
        print('error: --verbose prints each command as its task starts, '
              'and under sbatch the tasks start in their jobs; gb run '
              '--dry-run prints the commands', file=sys.stderr)
        return 2
    from .slurm import SlurmArrayExecutor, SlurmError
    ## a job that completed while its output is not visible here yet
    ## (issue #233) is not run again: nothing is submitted until its
    ## record is absorbed or, after two minutes, given up
    flow.cache.absorb_pending(flow._reconcile)
    if flow.cache.held:
        print(f'{len(flow.cache.held)} task(s) completed and their outputs '
              f'are not visible here yet: '
              + ' '.join(sorted(flow.cache.held))
              + '. nothing submitted; run this again in a minute')
        return 0
    ex = SlurmArrayExecutor(flow, args.file, throttle=args.throttle)
    try:
        ids = ex.submit(verify=args.verify)
    except (SlurmError, ActionError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    if ex.live:
        print(f'{len(ex.live)} task(s) still queued or running, not '
              f'resubmitted: '
              + ' '.join(f'{t}={j}' for t, j in sorted(ex.live.items())))
    if not ids:
        print('nothing new to submit' if ex.live
              else 'nothing to submit; everything is up to date'
              if flow.only is None
              else 'nothing to submit; the targets are up to date')
        return 0
    print(f'submitted {len(ids)} job(s): '
          + ' '.join(f'{t}={j}' for t, j in ids.items()))
    print(f'logs are written to {flow.workdir}/logs/<task>/; rerun gb plan '
          f'after the queue drains to see what completed')
    return 0


## ---- the cluster's reporting surface (PLAN sect. 6.5, 6.6) ----------

def _jobs_of(flow):
    '''{task: jobid}, each task's newest, or {}.'''
    from .slurm import load_jobs
    return load_jobs(flow.workdir)[0]


FAILED_STATES = {'FAILED', 'CANCELLED', 'TIMEOUT', 'OUT_OF_MEMORY',
                 'NODE_FAIL', 'DEADLINE', 'BOOT_FAIL', 'PREEMPTED'}


def _status_rows(flow, verify):
    '''one row per task: the cache says what is done, the queue and
    the accounting say what happened to everything else.'''
    from .slurm import queue_state
    plan = flow.plan(verify=verify)
    jobs = _jobs_of(flow)
    q    = queue_state(jobs.values())
    rows = []
    kept = flow.failures()
    fail = {t.name: flow.failure(t, None, verify)
            for t, need, _ in plan if need and t.name in kept}
    for t, need, reason in plan:
        jid  = jobs.get(t.name)
        info = q.get(jid, {}) if jid else {}
        st   = info.get('state', '')
        row  = {'task': t.name, 'jobid': jid, 'elapsed': info.get('elapsed'),
                'max_rss_mb': info.get('max_rss_mb'),
                'node': info.get('node'), 'detail': ''}
        if not need:
            row['state'] = 'done'
        elif jid is None and fail.get(t.name) is not None:
            ## a task that failed in a local run (issue #290)
            row['state']  = 'failed'
            row['detail'] = (f'in the run of {fail[t.name]["when"]}: '
                             f'{fail[t.name]["error"]}')
        elif jid is None:
            ## the plan's reason (issue #244): where nothing was ever
            ## submitted, "not submitted" tells the reader nothing
            row['state']  = 'stale'
            row['detail'] = f'not submitted; {reason}' if jobs else reason
        elif st == 'RUNNING':
            row['state'] = 'running'
        elif st == 'PENDING' and info.get('reason') == \
                'DependencyNeverSatisfied':
            row['state']  = 'failed'
            row['detail'] = 'DependencyNeverSatisfied; gb cancel reaps it'
        elif st in ('PENDING', 'REQUEUED', 'SUSPENDED', 'CONFIGURING'):
            row['state']  = 'pending'
            row['detail'] = info.get('reason') or st.lower()
        elif st in FAILED_STATES:
            row['state']  = 'failed'
            row['detail'] = (f'{st.lower()} exit {info.get("exit")}; '
                             f'see {flow.workdir}/logs/{t.group or t.name}/')
        elif st == 'COMPLETED' and t.name in flow.cache.held:
            ## the output is not visible here yet (issue #233): still
            ## pending, so a loop that waits on the queue waits on it
            row['state']  = 'pending'
            row['detail'] = 'completed; its output is not visible here yet'
        elif st == 'COMPLETED':
            row['state']  = 'unverified'
            row['detail'] = 'the job completed but no verified result ' \
                            'was recorded; gb why says more'
        else:
            row['state']  = 'unknown'
            row['detail'] = (f'not queued and no verified result; see '
                             f'{flow.workdir}/logs/{t.group or t.name}/')
        rows.append(row)
    _remote_rows(flow, rows)
    return rows


def _since(started):
    '''the time since a record's local start time, as H:MM:SS.'''
    try:
        t0 = time.mktime(time.strptime(started, '%Y-%m-%d %H:%M:%S'))
    except (TypeError, ValueError):
        return None
    s = max(0, int(time.time() - t0))
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}'


def _remote_rows(flow, rows):
    '''the rows of the tasks running on another host (issue #550):
    running while the runner's pid lives there, unknown when it has
    ended with no result or its host cannot be asked. one ssh per
    host. a record whose driver ran here and is gone is dropped.'''
    from .remote import _drop_record, load_records, probe
    recs = load_records(flow.workdir)
    if not recs:
        return
    alive = probe(recs)
    for r in rows:
        rec = recs.get(r['task'])
        if rec is None or r['state'] == 'done':
            continue
        ok, why = alive.get(r['task'], (None, 'not asked'))
        where   = f'{rec["host"]} pid {rec["pid"]}'
        r['node'] = rec.get('node') or rec['host']
        if ok:
            r['state']   = 'running'
            r['elapsed'] = _since(rec.get('started'))
            r['detail']  = f'on {where}, since {rec.get("started")}'
            continue
        r['state'] = 'unknown'
        if ok is None:
            r['detail'] = f'on {where}: {why}'
            continue
        r['detail'] = (f'its run on {where} has ended with no result '
                       f'here; its directory {rec["dir"]} on {rec["ssh"]} '
                       f'may be kept')
        drv = rec.get('driver') or {}
        if drv.get('host') == platform.node() and not _alive(drv.get('pid')):
            _drop_record(flow.workdir, r['task'])


def _alive(pid):
    '''whether a process of this machine is alive.'''
    try:
        os.kill(int(pid), 0)
    except (TypeError, ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True
    return True


def _amend_sidecars(flow, rows):
    '''sacct's facts into the sidecars of finished tasks (PLAN sect.
    6.5): the peak rss, and the job and host when a sidecar predates
    them. additions within gabbro.prov/1, never a change.'''
    n = 0
    for r in rows:
        if r['state'] != 'done' or r['jobid'] is None:
            continue
        side = Path(f'{flow.by_name[r["task"]].output}.prov.json')
        try:
            prov = json.loads(side.read_text())
        except (OSError, ValueError):
            continue
        want = {'max_rss_mb': r['max_rss_mb'], 'slurm_job': r['jobid'],
                'host': r['node']}
        add  = {k: v for k, v in want.items()
                if v not in (None, '') and prov.get(k) in (None, '')}
        if add:
            prov.update(add)
            ## written whole to a temp beside it and renamed into
            ## place, so a reader never meets a half-written sidecar
            ## and an interrupted status leaves the old one (review
            ## 2026-09-25, 2.10; ADR 0012).
            tmp = side.with_name(f'{side.name}.{os.getpid()}.tmp')
            tmp.write_text(json.dumps(prov, sort_keys=True, indent=1,
                                      default=str) + '\n')
            os.replace(tmp, side)
            n += 1
    return n


def cmd_status(flow, args):
    from .slurm import SlurmError
    try:
        rows = _status_rows(flow, args.verify)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    ## raw data whose binary is gone, in a line (issue #237)
    flow.say_lost()
    n    = _amend_sidecars(flow, rows)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    w = max((len(r['task']) for r in rows), default=0)
    for r in rows:
        cols = [f'{r["state"]:<10}', f'{r["task"]:{w}}',
                f'{r["jobid"] or "-":>12}']
        if r['state'] == 'done' and r['jobid']:
            cols.append(f'{r["elapsed"] or "":>9}')
            cols.append(f'{"" if r["max_rss_mb"] is None else str(r["max_rss_mb"]) + "M":>10}')
            cols.append(r['node'] or '')
        elif r['state'] == 'running':
            cols.append(f'{r["elapsed"] or "":>9}')
            cols.append(f'{"":>10}')
            cols.append(r['node'] or '')
            if r['detail']:
                ## a task on another host (issue #550): where, which pid
                cols.append(r['detail'])
        else:
            cols.append(r['detail'])
        print('  '.join(cols).rstrip())
    order  = ['done', 'running', 'pending', 'failed', 'unverified',
              'unknown', 'stale']
    counts = {k: sum(1 for r in rows if r['state'] == k) for k in order}
    print(', '.join(f'{v} {k}' for k, v in counts.items() if v))
    done = {r['task'] for r in rows if r['state'] == 'done'}
    for name, outs in flow.results.items():
        ok = sum(1 for o in outs if flow.by_out[o].name in done)
        print(f'result {name}: {ok} of {len(outs)} up to date')
    if n:
        print(f'{n} sidecar(s) amended from sacct')
    return 0


def _downstream(flow, names):
    '''the names plus every task that consumes them, transitively.'''
    closure = set(names)
    grew = True
    while grew:
        grew = False
        for t in flow.tasks:
            if t.name in closure:
                continue
            if any(flow.producer(i) is not None and
                   flow.producer(i).name in closure for i in t.inputs):
                closure.add(t.name)
                grew = True
    return closure


def _cancel_remote(flow, names):
    '''stop the tasks running on another host (issue #550), all of
    them or those of names: their runners are sent SIGTERM over ssh,
    which stops each task's whole process group there, and the run
    that started them fails them, keeping their directories. the
    count stopped, and whether any could not be.'''
    from .remote import cancel, load_records
    recs = load_records(flow.workdir)
    if names is not None:
        recs = {n: r for n, r in recs.items() if n in names}
    if not recs:
        return 0, False
    done = cancel(recs)
    bad  = [(n, e) for n, e in done if e]
    for n, e in bad:
        print(f'cancel {n} on {recs[n]["host"]}: {e}', file=sys.stderr)
    ok = [n for n, e in done if not e]
    if ok:
        print(f'cancelled {len(ok)} task(s) on other hosts: '
              + ' '.join(f'{n}={recs[n]["host"]}:{recs[n]["pid"]}'
                         for n in ok))
    return len(ok), bool(bad)


def cmd_cancel(flow, args):
    from .slurm import LIVE_STATES, SlurmError, base_of, cancel_jobs, \
        queue_state
    jobs  = _jobs_of(flow)
    names = None
    if args.targets:
        names = set()
        for want in args.targets:
            if want in flow.by_name:
                names.add(want)
            elif normpath(want) in flow.by_out:
                names.add(flow.by_out[normpath(want)].name)
            else:
                print(f'no task or output named {want!r}', file=sys.stderr)
                return 2
        ## a dependent of a cancelled job can never be satisfied, so
        ## it goes too: the reaping PLAN sect. 6.5 asks for.
        names = _downstream(flow, names)
    away, failed = _cancel_remote(flow, names)
    if not jobs:
        if not away and not failed:
            print('nothing submitted; no jobs to cancel')
        return 1 if failed else 0
    if names is not None:
        mine = {jobs[n] for n in names if n in jobs}
    else:
        mine = set(jobs.values())
    ## without targets, whole submissions: an array as one, but never
    ## a step's allocation, which is the user's own session.
    whole = {j: j if args.targets or '.' in j else base_of(j) for j in mine}
    ## a job the queue no longer holds has ended and is not cancelled
    ## (issue #236); one neither squeue nor sacct knows is left to
    ## scancel, which says so itself.
    try:
        q = queue_state(mine)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    ended = {j for j in mine
             if q.get(j, {}).get('state') not in (None, *LIVE_STATES)}
    ids   = sorted({whole[j] for j in mine - ended})
    gone  = sorted({whole[j] for j in ended} - set(ids))
    if not ids:
        if not away:
            print('nothing to cancel; every job has ended: ' + ' '.join(gone)
                  if gone else 'nothing to cancel')
        return 1 if failed else 0
    try:
        refused = cancel_jobs(ids)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    for jid, why in refused:
        print(f'scancel {jid}: {why}', file=sys.stderr)
    print(f'cancelled {len(ids) - len(refused)} job(s): '
          + ' '.join(j for j in ids if j not in dict(refused)))
    if gone:
        print('already ended, not cancelled: ' + ' '.join(gone))
    return 1 if refused or failed else 0


def cmd_resources(flow, args):
    '''gb resources suggest: sbatch memory and time from the peaks
    the sidecars carry (scraped by gb status); a group is sized by
    its widest and longest element. stdout only, nothing is edited.'''
    from .slurm import suggest_mem, suggest_time
    units = {}
    for t in flow.tasks:
        u = units.setdefault(t.group or t.name,
                             {'n': 0, 'peak': None, 'longest': None,
                              'res': flow.resources_of(t)})
        try:
            prov = json.loads(Path(f'{t.output}.prov.json').read_text())
        except (OSError, ValueError):
            continue
        u['n'] += 1
        rss = prov.get('max_rss_mb')
        if isinstance(rss, (int, float)):
            u['peak'] = max(u['peak'] or 0, rss)
        el = prov.get('elapsed_s')
        if isinstance(el, (int, float)):
            u['longest'] = max(u['longest'] or 0, el)
    w = max(len(u) for u in units)
    print(f'{"unit":{w}}  runs  {"peak rss":>10}  {"mem now":>8}  '
          f'{"suggest":>8}  {"longest":>8}  time now  suggest')
    for name, u in units.items():
        res = u['res']
        if not u['n']:
            print(f'{name:{w}}  no data yet; run the flow, then gb status '
                  f'once the queue drains')
            continue
        peak = u['peak']
        lng  = u['longest']
        print(f'{name:{w}}  {u["n"]:>4}  '
              f'{("-" if peak is None else f"{peak:.1f}M"):>10}  '
              f'{res.mem:>8}  '
              f'{("-" if peak is None else suggest_mem(peak)):>8}  '
              f'{("-" if lng is None else f"{lng:.1f}s"):>8}  '
              f'{res.time:>8}  '
              f'{("-" if lng is None else suggest_time(lng))}')
    return 0


def _other_flow(d, workdir, flowfile):
    '''whether directory d holds a flow of its own: a flow file, a
    .gabbro work directory, or one named as this flow's workdir.'''
    return any((d / n).exists()
               for n in {'flow.py', flowfile, '.gabbro', workdir})


def _orphans(flow, flowfile='flow.py'):
    '''gabbro-made files no current task claims.

    a gabbro-made file is one with a .prov.json sidecar, so renaming
    a target mid-project leaves an old output this can point at; a
    file without a sidecar is somebody else's and is never touched.
    the cache directory and dot-directories are not walked, and
    neither is a subdirectory holding another flow (a flow file, or
    a work directory of its own): its outputs are that flow's, not
    this one's orphans.
    '''
    claimed = {Path(t.output).resolve() for t in flow.tasks}
    suffix  = '.prov.json'
    found   = []
    wd      = Path(flow.workdir)
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if not d.startswith('.')
                   and not (Path(root) / d).resolve() == wd.resolve()
                   and not _other_flow(Path(root) / d, wd.name,
                                       Path(flowfile).name)]
        for name in files:
            if not name.endswith(suffix):
                continue
            target = Path(root) / name[:-len(suffix)]
            if target.resolve() not in claimed:
                found.append(target)
    return sorted(found)


def cmd_clean(flow, args):
    return _locked(flow, 'clean', _clean, args)


def _clean(flow, args):
    if args.orphans:
        n = 0
        for t in _orphans(flow, args.file):
            for p in output_files(t):
                n += remove_output_path(p)
        print(f'removed {n} orphaned file(s)')
        return 0

    tasks = flow.tasks
    if args.targets:
        wanted = {w for w in args.targets} | {normpath(w) for w in args.targets}
        tasks  = [t for t in flow.tasks
                  if t.name in wanted or t.output in wanted]
        missed = (set(args.targets) - {t.name for t in tasks}
                  - {t.output for t in tasks}
                  - {w for w in args.targets if normpath(w) in
                     {t.output for t in tasks}})
        if missed:
            print(f'no task or output named {sorted(missed)}',
                  file=sys.stderr)
            return 2
    n = 0
    for t in tasks:
        ## the output, its binary wherever in= put it, and its
        ## provenance sidecar go together, exactly as a failed task
        ## discards them.
        for p in output_files(t.output):
            n += remove_output_path(p)
    if args.all and not args.targets:
        shutil.rmtree(flow.workdir, ignore_errors=True)
    print(f'removed {n} file(s)'
          + (f' and {flow.workdir}' if args.all and not args.targets else ''))
    orphans = _orphans(flow, args.file)
    if orphans:
        names = ' '.join(str(t) for t in orphans)
        print(f'{len(orphans)} orphaned output(s) no current task '
              f'claims: {names}\ngb clean --orphans removes them')
    return 0


def cmd_lineage(args):
    '''the ancestry of one file from its sidecars, drawn like a plan.
    needs no flow file: the record is on disk beside the data.'''
    if not Path(args.file).exists():
        print(f'no such file: {args.file}', file=sys.stderr)
        return 2
    plan, by_out = lineage.load(args.file)
    if args.dot:
        print(viz.dot(plan, by_out))
    elif args.boxy:
        print(viz.boxy(plan, by_out, verdicts=False))
    elif args.tree:
        print(viz.tree(plan, by_out, verdicts=False))
    else:
        print(lineage.describe(args.file))
    return 0


def cmd_repro(args):
    '''rerun the flow in a scratch tree and hold every output to its
    sidecar (ADR 0021). the rerun is _run, gb run's own local path.'''
    return repro.repro(args, load_flow, _run)


def cmd_orphans(args):
    '''walk GB_DATAPATH, invert every mirrored binary to its header, and
    say which are stale. no flow file: the mirror is the record.

    --remove never trusts the mirror alone (ADR 0013, amendment of
    2026-09-26; review 2026-09-26, E14): it first reads every header
    under the current working tree for its in=, keeps any stale
    binary one of them names (a header moved to another directory
    keeps an absolute in= and still reads its binary), and prints
    what would go; only --yes deletes it.

    the reading reaches the directories read and no further (ADR
    0013, amendment of 2026-12-05; issue #239): the current one, and
    each --read DIR, which a project moved elsewhere needs. the
    listing names each of them, and where it lists a binary to go it
    says that a header moved outside them still needs its binary, at
    the end of the dry run and before the first removal under --yes.
    --read without --remove and a DIR that is not a directory are
    usage errors; nothing else is refused.

    --json with --remove (issue #421) removes what --remove does and
    says it: each record on stdout carries an action, kept, would go
    (the dry run), removed, or failed with its reason, and the lines
    that are not about one binary (the totals, the directories read,
    the warning) go to stderr, so that stdout is one json list,
    written when the removal is done. --json alone is the listing it
    was, with no action.

    a removal under --yes that fails (issue #436) is said on stderr
    and counted in the last line, and the other binaries still go;
    the exit is then 1, with --json or without, and 0 when every one
    went.

    --headers DIR asks the reverse question (issue #305): the split
    headers under DIR whose binary is missing, as a scratch purge
    leaves them. it needs no GB_DATAPATH, ignores packed files, and
    exits 1 when it finds any, 0 when it finds none.'''
    if args.yes and not args.remove:
        print('--yes confirms --remove; give both', file=sys.stderr)
        return 2
    if args.read and not args.remove:
        print('--read adds directories for --remove to read; give both',
              file=sys.stderr)
        return 2
    if args.headers is not None:
        return _missing_binaries(args)
    for d in args.read:
        if not Path(d).is_dir():
            print(f'{d}: not a directory', file=sys.stderr)
            return 2
    root =Path(args.root) if args.root else datapath.root()
    if root is None:
        print('no GB_DATAPATH set and no --root given', file=sys.stderr)
        return 2
    if not root.is_dir():
        print(f'{root}: not a directory', file=sys.stderr)
        return 2
    rows  = datapath.scan(root)
    stale = [r for r in rows if r[2] in ('orphan', 'detached')]
    ok    = [r for r in rows if r[2] == 'ok']
    other = [r for r in rows if r[2] in ('foreign', 'unreadable',
                                         'misplaced', 'renamed')]
    if args.json and not args.remove:
        print(json.dumps(_records(rows), indent=1))
        return 0
    ## under --json the records say what the lines about one binary
    ## say, and the other lines leave stdout to them.
    line = _mute   if args.json else print
    note = _stderr if args.json else print
    for b, h, st, n in stale + other:
        what = {'orphan':     'header gone:     ',
                'renamed':    'header renamed:  ',
                'detached':   'header elsewhere:',
                'foreign':    'not gabbro\'s:    ',
                'misplaced':  'work in scratch:  ',
                'unreadable': 'header unreadable:'}[st]
        line(f'{st:10s} {datapath.human(n):>8s}  {b}')
        line(f'{"":10s} {"":8s}  {what} {h if h else "(no header for it)"}')
    tot = sum(n for _, _, _, n in stale)
    note(f'{len(ok)} binaries in place, {len(stale)} stale '
         f'({datapath.human(tot)}), {len(other)} other, under {root}')
    if not args.remove:
        if stale:
            print('gb orphans --remove lists what would go, and --remove '
                  '--yes deletes it')
        return 0
    tops = [Path.cwd()]
    for d in args.read:
        d = Path(d).resolve()
        if d not in tops:
            tops.append(d)
    named = {}
    for top in tops:
        index, count = datapath.named_binaries(top)
        note(f'read {count} header(s) under {top} for their in=')
        named = {**index, **named}
    what = 'directory' if len(tops) == 1 else 'directories'
    warn = (f'a header moved outside the {what} read '
            f'({", ".join(str(t) for t in tops)}) still needs its binary, '
            f'which is then listed here; --read DIR reads the headers '
            f'under DIR as well')
    doomed = []
    done   = {}                 # binary: what was done, where not kept
    why    = {}                 # binary: why its removal failed
    for b, _, _, n in stale:
        try:
            hdr = named.get(b.resolve())
        except OSError:
            hdr = None
        if hdr is None:
            doomed.append((b, n))
            continue
        line(f'{"kept":10s} {datapath.human(n):>8s}  {b}')
        line(f'{"":10s} {"":8s}  {"named by:":17s} {hdr}')
    size = datapath.human(sum(n for _, n in doomed))
    if not args.yes:
        for b, n in doomed:
            done[b] = 'would go'
            line(f'{"would go":10s} {datapath.human(n):>8s}  {b}')
        if doomed:
            note(warn)
        note(f'{len(doomed)} stale binaries would be removed ({size}); '
             f'gb orphans --remove --yes removes them')
        if args.json:
            print(json.dumps(_records(rows, done), indent=1))
        return 0
    if doomed:
        note(warn)
    gone = 0
    for b, n in doomed:
        try:
            b.unlink()
        except FileNotFoundError:
            ## gone since the scan (a second gb orphans, a gb clean):
            ## what was asked is so, and it counts as removed
            pass
        except OSError as exc:
            print(f'cannot remove {b}: {exc}', file=sys.stderr)
            done[b] = 'failed'
            why[b]  = str(exc)
            continue
        gone += 1
        done[b] = 'removed'
        line(f'{"removed":10s} {datapath.human(n):>8s}  {b}')
    note(f'removed {gone} stale binaries'
         + (f'; {len(why)} could not be removed' if why else ''))
    if args.json:
        print(json.dumps(_records(rows, done, why), indent=1))
    return 1 if why else 0


def _mute(*args):
    '''a line gb orphans --remove --json leaves to its records.'''


def _stderr(*args):
    '''a line gb orphans --remove --json keeps off stdout.'''
    print(*args, file=sys.stderr)


def _records(rows, done=None, why=None):
    '''the listing of gb orphans --json, one record per binary of the
    mirror. under --remove (done given) each carries an action: what
    done says of its binary, and kept for any other; a failed removal
    carries its reason too.'''
    recs = []
    for b, h, st, n in rows:
        rec = {'binary': str(b), 'header': str(h) if h else None,
               'status': st, 'bytes': n}
        if done is not None:
            rec['action'] = done.get(b, 'kept')
        if why and b in why:
            rec['reason'] = why[b]
        recs.append(rec)
    return recs


def _missing_binaries(args):
    '''gb orphans --headers DIR: list the split headers under DIR whose
    binary is missing; exit 1 when there is one, 0 when there is none,
    2 on a usage error (issue #305).'''
    if args.remove or args.root:
        print('--headers walks headers and removes nothing; it takes '
              'neither --remove nor --root', file=sys.stderr)
        return 2
    top = Path(args.headers)
    if not top.is_dir():
        print(f'{top}: not a directory', file=sys.stderr)
        return 2
    rows = datapath.missing_binaries(top)
    if args.json:
        print(json.dumps([{'header': str(h), 'binary': str(b),
                           'status': 'missing'} for h, b in rows], indent=1))
        return 1 if rows else 0
    for h, b in rows:
        print(f'{"missing":10s} {h}')
        print(f'{"":10s} {"binary gone:":17s} {b}')
    print(f'{len(rows)} split header(s) whose binary is missing, under {top}')
    return 1 if rows else 0


## ---- entry --------------------------------------------------------------

HANDBACK = 0.05      # [s] wait before an interrupt python dropped is sent again

def main(argv=None):
    '''the verbs. an interrupt at any moment of them, the start
    included, ends in a line and the status of an interrupt, never in
    a traceback (issue #427). the launcher holds one that comes while
    python starts and the modules load (run_flow_verb of
    src/cli/main.c), and it is let in here, where it can be said; one
    that python would drop is handed back first (_keep_interrupt).'''
    sys.unraisablehook = _keep_interrupt
    try:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT})
        return _main(argv)
    except KeyboardInterrupt as exc:
        return _interrupted(exc, None)


def _keep_interrupt(unraisable):
    '''
    What python does with an exception it cannot raise, kept for every
    one but an interrupt.

    An interrupt that reaches the main thread while it runs a weakref's
    callback, a __del__ or the collector is raised there, and python
    prints it as "Exception ignored in" and goes on: inside the
    callback of the import system's module locks, which runs at nearly
    every import, gb plan then ran to its end at exit 0, the interrupt
    lost and its traceback printed (issue #427, seen on ci on
    2026-12-19 and 2026-12-28). The interrupt is sent to the main
    thread again, a moment later and from another thread, since one
    raised here would be raised inside this hook and dropped too. It
    wakes the main thread from a wait as a Ctrl-C does, and one that
    falls into such a callback once more comes back here.

    Args:
        unraisable: what sys.unraisablehook is handed
    '''
    if isinstance(unraisable.exc_value, KeyboardInterrupt):
        again = threading.Timer(HANDBACK, signal.pthread_kill,
                                (threading.main_thread().ident, signal.SIGINT))
        again.daemon = True
        try:
            again.start()
            return
        except RuntimeError:
            ## no thread can start while the interpreter ends
            pass
    sys.__unraisablehook__(unraisable)


def _unknown(ap, p, extra):
    '''refuse the arguments no option of the verb takes. an option is
    written in full: where one of them is the start of an option, or
    of several, the line names what to write. nothing else is said
    differently than argparse says it.'''
    for e in extra:
        stem = e.split('=', 1)[0]
        full = [s for s in p._option_string_actions
                if s.startswith('--') and s.startswith(stem)]
        if len(stem) > 2 and full:
            p.error(f'{stem} is not an option; write '
                    f'{" or ".join(full)} in full')
    ap.error(f'unrecognized arguments: {" ".join(extra)}')


def _main(argv):
    ## an option is its full name and nothing shorter (from issue
    ## #239): argparse reads a unique prefix as the option unless each
    ## parser is told not to, so a call written --re ran as --remove
    ## until --read arrived, and any option added later could end a
    ## call that ran before it.
    exact = functools.partial(argparse.ArgumentParser, allow_abbrev=False)
    ap    = exact(
        prog='gb', description='flow verbs: plan, why, run, clean, '
                               'status, cancel, resources, lineage, '
                               'orphans, repro')
    sub   = ap.add_subparsers(dest='verb', required=True,
                              parser_class=exact)

    def common(p):
        p.add_argument('-f', '--file', default='flow.py',
                       help='the flow file (default: flow.py)')
        p.add_argument('--workdir', default='.gabbro',
                       help='cache directory (default: .gabbro)')
        p.add_argument('--verify', default='stat',
                       choices=['stat', 'hash'],
                       help='trust stat fingerprints, or rehash '
                            'everything (default: stat)')
        p.add_argument('--trust-inputs', nargs='+', metavar='GLOB',
                       default=[],
                       help='raw inputs hashed once and never '
                            'rehashed; you are stating they are '
                            'immutable (PLAN sect. 6.4)')
        p.add_argument('--trust-by', default='content',
                       choices=['content', 'stat'],
                       help='the first fingerprint of a trusted '
                            'input: a read of its content, or its '
                            'stat alone (default: content)')
        p.add_argument('--traceback', action='store_true',
                       help='show the full python traceback when the '
                            'flow file fails to load, instead of one '
                            'line naming the place')

    p = sub.add_parser('plan', help='what would run, and why')
    common(p)
    g = p.add_mutually_exclusive_group()
    g.add_argument('--json', action='store_true',
                   help='one record per task on stdout: task, output, '
                        'rebuild, reason')
    g.add_argument('--tree', action='store_true',
                   help='ascii DAG, rebuild cause on each line')
    g.add_argument('--boxy', action='store_true',
                   help='layered boxes, wrapped to the terminal')
    g.add_argument('--dot',  action='store_true',
                   help='graphviz digraph on stdout')
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser('why', help='explain one rebuild')
    common(p)
    p.add_argument('target', help='a task name or an output path')
    p.set_defaults(fn=cmd_why)

    p = sub.add_parser('run', help='bring every target, or the ones '
                                   'named, up to date')
    common(p)
    p.add_argument('--jobs', type=int, default=None, metavar='N',
                   help='a budget of N cpus; a task takes its '
                        'Resources.cpus of it, cpus=0 all of it '
                        '(default: the usable cpus less 2 locally, '
                        'the allocation under srun)')
    p.add_argument('--gpus', type=int, default=None, metavar='G',
                   help='local only: a budget of G cuda devices; a '
                        'task takes Resources.gpus of it and runs '
                        'with its lease as CUDA_VISIBLE_DEVICES '
                        '(default: probe the machine)')
    p.add_argument('--executor', default='local',
                   choices=['local', 'slurm', 'srun'],
                   help='local pool; submit to SLURM and exit (mapped '
                        'groups as sbatch arrays, the rest one sbatch '
                        'each); or srun steps inside the allocation '
                        'this runs in (default: local)')
    p.add_argument('--throttle', type=int, default=None, metavar='K',
                   help='slurm only: at most K array elements '
                        'running at once (--array=0-N%%K)')
    p.add_argument('names', nargs='*', metavar='T',
                   help='task names or output paths, brought up to date '
                        'with everything upstream of them and nothing '
                        'else, before, between or after the options '
                        '(default: every task)')
    p.add_argument('--targets', nargs='+', metavar='T',
                   help='the same as naming them after the verb, as gb '
                        'clean and gb cancel take them')
    p.add_argument('--force', action='store_true',
                   help='run the targets named, or every task, again '
                        'where they are up to date, as gb clean --targets '
                        'and then gb run would; what they read runs only '
                        'if it is out of date')
    p.add_argument('--dry-run', action='store_true',
                   help='run nothing: say what would run and why, as gb '
                        'plan does, with the command of each task under '
                        'its line')
    p.add_argument('--verbose', action='store_true',
                   help='print the command of each task as it starts '
                        '(local and srun)')
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser('status', help='what the queue and the cache say '
                                      'about every task')
    common(p)
    p.add_argument('--json', action='store_true',
                   help='one record per task on stdout: state, jobid, '
                        'elapsed, max_rss_mb, node, detail')
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser('cancel', help='scancel the last submission, or '
                                      'some tasks and their dependents')
    common(p)
    p.add_argument('--targets', nargs='+', metavar='T',
                   help='only these task names or output paths, plus '
                        'everything downstream of them')
    p.set_defaults(fn=cmd_cancel)

    p = sub.add_parser('resources', help='resource advice from prior runs')
    common(p)
    p.add_argument('action', choices=['suggest'],
                   help='suggest: sbatch mem and time from the peak rss '
                        'and wall time gb status scraped')
    p.set_defaults(fn=cmd_resources)

    p = sub.add_parser('clean', help='remove outputs and their sidecars')
    common(p)
    p.add_argument('--targets', nargs='+', metavar='T',
                   help='only these task names or output paths')
    p.add_argument('--all', action='store_true',
                   help='also remove the cache directory')
    p.add_argument('--orphans', action='store_true',
                   help='remove only gabbro-made files (those with a '
                        '.prov.json) that no current task claims')
    p.set_defaults(fn=cmd_clean)

    p = sub.add_parser('lineage', help='where one file came from, from '
                                       'its sidecars; no flow file needed')
    p.add_argument('file', help='an rsf file (gbin --tree/--boxy/--dot '
                                'FILE says the same)')
    g = p.add_mutually_exclusive_group()
    g.add_argument('--tree', action='store_true', help='ascii DAG')
    g.add_argument('--boxy', action='store_true', help='layered boxes')
    g.add_argument('--dot',  action='store_true', help='graphviz digraph')
    p.set_defaults(fn=cmd_lineage)

    p = sub.add_parser('orphans', help='binaries under GB_DATAPATH whose '
                                       'header is gone or points elsewhere; '
                                       'with --headers DIR, split headers '
                                       'under DIR whose binary is gone')
    p.add_argument('--root', default=None,
                   help='the mirror root (default: $GB_DATAPATH)')
    p.add_argument('--headers', default=None, metavar='DIR',
                   help='the reverse question: list the split headers '
                        'under DIR whose binary is missing, as after a '
                        'scratch purge; packed files are ignored; exits '
                        '1 if any are found, 0 otherwise')
    p.add_argument('--remove', action='store_true',
                   help='list the stale binaries no header under the '
                        'current directory or a --read DIR names, which '
                        '--yes deletes; a binary one of those headers '
                        'names is kept')
    p.add_argument('--yes', action='store_true',
                   help='with --remove: delete what it lists, and only '
                        'that; exits 1 if one of them could not be '
                        'removed, 0 otherwise')
    p.add_argument('--read', action='append', default=[], metavar='DIR',
                   help='with --remove: read the headers under DIR as '
                        'well, such as a moved project the current '
                        'directory does not hold; give it once per '
                        'directory')
    p.add_argument('--json', action='store_true',
                   help='one record per binary on stdout: binary, '
                        'header, status, bytes; with --remove also '
                        'action, what was done to it (kept, would go, '
                        'removed, or failed with a reason), and every '
                        'other line on stderr (with --headers: header, '
                        'binary, status)')
    p.set_defaults(fn=cmd_orphans)

    p = sub.add_parser('repro', help='rerun the flow in a scratch tree and '
                                     'compare every output with its sidecar')
    p.add_argument('-f', '--file', default='flow.py',
                   help='the flow file (default: flow.py)')
    p.add_argument('--workdir', default='.gabbro',
                   help='cache directory; the scratch tree goes under it '
                        'unless --into names one (default: .gabbro)')
    p.add_argument('--jobs', type=int, default=None, metavar='N',
                   help='the rerun\'s cpu budget, as for gb run (default: '
                        'the usable cpus less 2)')
    p.add_argument('--into', default=None, metavar='DIR',
                   help='build the scratch tree in DIR, which must be '
                        'absent or empty (default: a fresh '
                        '<workdir>/repro-<time>)')
    p.add_argument('--keep', action='store_true',
                   help='keep the scratch tree even when every target '
                        'reproduced; it is always kept when one did not')
    p.add_argument('--json', action='store_true',
                   help='one record per target on stdout')
    p.add_argument('targets', nargs='*', metavar='T',
                   help='task names or output paths, rerun with '
                        'everything upstream of them, before, between or '
                        'after the options (default: every task)')
    p.set_defaults(fn=cmd_repro)

    args, extra = ap.parse_known_args(argv)
    ## the targets of gb run and gb repro may stand between their
    ## options (gb run a --jobs 1 b): argparse ends the list at the
    ## first option and leaves the words after it over, which are
    ## targets when no option is among them (decided 2026-12-13, issue
    ## #246; gb repro from issue #489)
    dest = {'run': 'names', 'repro': 'targets'}.get(args.verb)
    if (dest and extra
            and not any(e.startswith('-') for e in extra)):
        setattr(args, dest, getattr(args, dest) + extra)
        extra = []
    if extra:
        _unknown(ap, sub.choices[args.verb], extra)
    if args.verb == 'repro':
        return cmd_repro(args)
    if args.verb == 'lineage':
        return cmd_lineage(args)
    if args.verb == 'orphans':
        return cmd_orphans(args)
    flow = load_flow(args.file, args.workdir, traceback=args.traceback)
    ## the same trust set f.fetch fills, so the two stories agree.
    into = flow.trusted_stat if args.trust_by == 'stat' else flow.trusted
    ## each hit in every spelling a task may give it: ./raw.rsf,
    ## raw.rsf, and its absolute path name one file (review 2026-10-08),
    ## through a symlinked directory too (macOS's /var is /private/var,
    ## and the working directory comes back resolved).
    for pat in args.trust_inputs:
        for hit in glob.glob(pat):
            real = os.path.realpath(hit)
            into.update({normpath(hit), normpath(os.path.relpath(hit)),
                         os.path.abspath(hit), real,
                         normpath(os.path.relpath(real))})
    try:
        return args.fn(flow, args)
    except FlowError as exc:
        ## a refusal at plan time (a value the key cannot fold, an
        ## unreadable action): a sentence, not a traceback.
        print(f'error: {exc}', file=sys.stderr)
        return 1
    except KeyboardInterrupt as exc:
        return _interrupted(exc, args.verb)


def _interrupted(exc, verb):
    '''an interrupt from the keyboard, said in a line or two (issue
    #238), with the status of an interrupt. the run lock is released
    by now. a python action still running in a thread of the pool
    cannot be stopped, and the interpreter would wait for it at exit:
    its output is removed already, so the process then ends at once.'''
    run  = getattr(exc, 'running', None)
    gone = getattr(exc, 'abandoned', [])
    head = 'interrupted'
    if run:
        head += f' while {" ".join(run)} ran'
    print(head, file=sys.stderr)
    if verb == 'run':
        what = 'what finished is recorded'
        if gone:
            what += (f'; the output of {" ".join(gone)}, which did not '
                     f'finish, is removed')
        print(f'{what}. gb run continues from here', file=sys.stderr)
    if threading.active_count() > 1:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(130)
    return 130


if __name__ == '__main__':
    sys.exit(main())
