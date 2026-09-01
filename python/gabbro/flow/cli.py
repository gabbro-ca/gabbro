# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the command-line face of the flow engine: plan, why, run, clean.

The `gb` binary execs this module (ADR 0010), so `gb plan` and
`python3 -m gabbro.flow.cli plan` are the same command. The flow is a
user python file, flow.py by default, defining

    def build(f):    # f is a gabbro.flow.Flow
        ...

which registers tools and tasks through the engine's own API; the CLI
adds nothing to the DSL. Stdlib only, like everything in this package.
'''
import argparse
import glob
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

from . import viz
from .graph import Flow, FlowError
from .proc import ProcError, ProcExecutor, resolve

## what a task key is allowed to notice by default; a flow file can
## append to f.allowlist inside build(). PLAN sect. 6.4.
DEFAULT_ALLOWLIST = ['OMP_NUM_THREADS', 'GB_DATAPATH']


def load_flow(file, workdir):
    path = Path(file)
    if not path.exists():
        raise SystemExit(f'no flow file at {path}. a flow is a python '
                         f'file defining build(f); -f names one '
                         f'explicitly.')
    spec = importlib.util.spec_from_file_location('gb_flowfile', path)
    mod  = importlib.util.module_from_spec(spec)
    sys.modules['gb_flowfile'] = mod
    spec.loader.exec_module(mod)
    build = getattr(mod, 'build', None)
    if not callable(build):
        raise SystemExit(f'{path} defines no build(f) function')
    flow = Flow(workdir=workdir, env=dict(os.environ),
                allowlist=list(DEFAULT_ALLOWLIST))
    flow.resolver = resolve
    try:
        build(flow)
    except (FlowError, ProcError) as exc:
        ## a mistake in the flow's own description: a clear sentence,
        ## not a traceback.
        raise SystemExit(f'{path}: {exc}') from None
    if not flow.tasks:
        raise SystemExit(f'{path}: build(f) added no tasks')
    return flow


class DispatchExecutor:
    '''per task: the tool's command line when a binary is registered,
    the python action otherwise. jobs is the concurrency budget the
    engine reads (PLAN sect. 6.5).'''

    def __init__(self, flow, jobs=1):
        self.flow = flow
        self.proc = ProcExecutor(flow)
        self.jobs = max(1, jobs)

    def run(self, task):
        if task.pipeline:
            return self.proc.run(task)
        info = self.flow.tools.get(task.tool)
        if info is not None and info.binary is not None:
            self.proc.run(task)
        elif task.action is not None:
            task.action(task.inputs, task.output, task.params)
        else:
            raise ProcError(f'task {task.name}: tool {task.tool!r} has '
                            f'no binary and the task has no action')


## ---- the verbs ----------------------------------------------------------

def cmd_plan(flow, args):
    plan = flow.plan(verify=args.verify)
    if args.json:
        print(json.dumps([{'task': t.name, 'output': t.output,
                           'rebuild': need, 'reason': reason}
                          for t, need, reason in plan], indent=1))
        return 0
    if args.dot:
        ## pure dot, no summary: this output feeds a parser.
        print(viz.dot(plan, flow.by_out))
        return 0
    if args.tree or args.boxy:
        print(viz.tree(plan, flow.by_out) if args.tree
              else viz.boxy(plan, flow.by_out))
        n = sum(1 for _, need, _ in plan if need)
        print(f'{n} of {len(plan)} task(s) would run')
        return 0
    w = max((len(t.name) for t, _, _ in plan), default=0)
    n = 0
    for t, need, reason in plan:
        if need:
            n += 1
            print(f'run   {t.name:{w}}  {reason}')
        else:
            print(f'ok    {t.name}')
    print(f'{n} of {len(plan)} task(s) would run')
    return 0


def cmd_why(flow, args):
    name = args.target
    if name not in flow.by_name and name in flow.by_out:
        name = flow.by_out[name].name
    if name not in flow.by_name:
        print(f'no task or output named {args.target!r}', file=sys.stderr)
        return 2
    print(flow.why(name, verify=args.verify))
    return 0


def cmd_run(flow, args):
    if args.executor == 'slurm':
        return _run_slurm(flow, args)
    if args.executor == 'srun':
        return _run_srun(flow, args)
    try:
        done = flow.run(verify=args.verify,
                        executor=DispatchExecutor(flow, jobs=args.jobs or 1))
    except ProcError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(f'{done} task(s) ran, {len(flow.tasks) - done} up to date')
    return 0


def _run_srun(flow, args):
    '''the driver inside an allocation, one srun step per task, the
    same wavefront as the local pool against the allocation's cpus.'''
    from .slurm import SlurmError, SrunExecutor
    try:
        ex   = SrunExecutor(flow, args.file, jobs=args.jobs)
        done = flow.run(verify=args.verify, executor=ex, jobs=ex.jobs)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    except ProcError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(f'{done} task(s) ran as srun steps of job '
          f'{os.environ.get("SLURM_JOB_ID")}, '
          f'{len(flow.tasks) - done} up to date')
    return 0


def _run_slurm(flow, args):
    '''submit everything and exit; the driver does not stay alive.'''
    if args.jobs is not None:
        print('error: --jobs belongs to the local and srun executors; '
              'sbatch concurrency comes from the queue', file=sys.stderr)
        return 2
    from .slurm import SlurmArrayExecutor, SlurmError
    try:
        ids = SlurmArrayExecutor(flow, args.file,
                                 throttle=args.throttle
                                 ).submit(verify=args.verify)
    except SlurmError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    if not ids:
        print('nothing to submit; everything is up to date')
        return 0
    print(f'submitted {len(ids)} job(s): '
          + ' '.join(f'{t}={j}' for t, j in ids.items()))
    print(f'logs land in {flow.workdir}/logs/<task>/; rerun gb plan '
          f'after the queue drains to see what completed')
    return 0


def _orphans(flow):
    '''gabbro-made files no current task claims.

    a gabbro-made file is one with a .prov.json sidecar, so renaming
    a target mid-project leaves an old output this can point at; a
    file without a sidecar is somebody else's and is never touched.
    the cache directory and dot-directories are not walked.
    '''
    claimed = {Path(t.output).resolve() for t in flow.tasks}
    suffix  = '.prov.json'
    found   = []
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if not d.startswith('.')]
        for name in files:
            if not name.endswith(suffix):
                continue
            target = Path(root) / name[:-len(suffix)]
            if target.resolve() not in claimed:
                found.append(target)
    return sorted(found)


def cmd_clean(flow, args):
    if args.orphans:
        n = 0
        for t in _orphans(flow):
            for p in (t, Path(f'{t}@'), Path(f'{t}.prov.json')):
                try:
                    p.unlink()
                    n += 1
                except FileNotFoundError:
                    pass
        print(f'removed {n} orphaned file(s)')
        return 0

    tasks = flow.tasks
    if args.targets:
        wanted = set(args.targets)
        tasks  = [t for t in flow.tasks
                  if t.name in wanted or t.output in wanted]
        missed = wanted - {t.name for t in tasks} - {t.output for t in tasks}
        if missed:
            print(f'no task or output named {sorted(missed)}',
                  file=sys.stderr)
            return 2
    n = 0
    for t in tasks:
        ## the output, its payload sidecar, and its provenance sidecar
        ## go together, exactly as a failed task discards them.
        for p in (t.output, f'{t.output}@', f'{t.output}.prov.json'):
            try:
                Path(p).unlink()
                n += 1
            except FileNotFoundError:
                pass
    if args.all and not args.targets:
        shutil.rmtree(flow.workdir, ignore_errors=True)
    print(f'removed {n} file(s)'
          + (f' and {flow.workdir}' if args.all and not args.targets else ''))
    orphans = _orphans(flow)
    if orphans:
        names = ' '.join(str(t) for t in orphans)
        print(f'{len(orphans)} orphaned output(s) no current task '
              f'claims: {names}\ngb clean --orphans removes them')
    return 0


## ---- entry --------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='gb', description='flow verbs: plan, why, run, clean')
    sub = ap.add_subparsers(dest='verb', required=True)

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

    p = sub.add_parser('plan', help='what would run, and why')
    common(p)
    g = p.add_mutually_exclusive_group()
    g.add_argument('--json', action='store_true')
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

    p = sub.add_parser('run', help='bring every target up to date')
    common(p)
    p.add_argument('--jobs', type=int, default=None, metavar='N',
                   help='a budget of N cpus; a task takes its '
                        'Resources.cpus of it (default: 1 locally, '
                        'the allocation under srun)')
    p.add_argument('--executor', default='local',
                   choices=['local', 'slurm', 'srun'],
                   help='local pool; submit to SLURM and exit (mapped '
                        'groups as sbatch arrays, the rest one sbatch '
                        'each); or srun steps inside the allocation '
                        'this runs in (default: local)')
    p.add_argument('--throttle', type=int, default=None, metavar='K',
                   help='slurm only: at most K array elements '
                        'running at once (--array=0-N%%K)')
    p.set_defaults(fn=cmd_run)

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

    args = ap.parse_args(argv)
    flow = load_flow(args.file, args.workdir)
    ## the same trust set f.fetch fills, so the two stories agree.
    for pat in args.trust_inputs:
        flow.trusted.update(glob.glob(pat))
    return args.fn(flow, args)


if __name__ == '__main__':
    sys.exit(main())
