#!/usr/bin/env python3
# Resources and the pool's admission control (PLAN sect.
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
Resources and the pool's admission control (PLAN sect. 6.5).

A task states what it needs (cpus, mem, time, gpus, partition,
constraint, account), per task with a flow-level default, and the
pool weighs Resources.cpus against the --jobs budget when admitting
work. Resources never enter the task key: they change where a task
runs, never its bytes.

The concurrency checks run action-backed tasks whose only job is to
record how many of them were inside the pool at once, so the suite
needs no built tools and no cluster.

    tests/flow/test_resources.py
'''
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import (ALL_CPUS, Flow, FlowError, Resources,    # noqa: E402
                         Task, ToolInfo, local_budget, node_cpus)

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


class gauge:
    '''counts how many gauged actions are running at once. the key
    folds what an action reaches, and refuses a lock (an address, not
    a value); a gauge is bookkeeping, not an input, and says so with
    a repr the key can fold.'''

    def __init__(self):
        self.cur  = 0
        self.peak = 0
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)

    def __repr__(self):
        return 'gauge'

    def action(self, dur=0.25, expect=None, hold=False):
        '''an action that holds until `expect` actions run at once
        (the overlap the test asserts, synchronised rather than
        timed), or for `dur` seconds when the test asserts that no
        overlap happens, which only a hold can show. a test that
        asserts both, an overlap of `expect` and none beyond it,
        gives hold=True: the actions wait for the overlap and then
        hold, so a late start cannot hide the overlap and a task
        admitted beyond it is still seen (issue #445).'''
        def act(inputs, output, params):
            with self.cond:
                self.cur  = self.cur + 1
                self.peak = max(self.peak, self.cur)
                self.cond.notify_all()
                if expect is not None:
                    self.cond.wait_for(lambda: self.peak >= expect,
                                       timeout=10.0)
            if expect is None or hold:
                time.sleep(dur)
            with self.cond:
                self.cur = self.cur - 1
            Path(output).write_text('x')
        return act


def pool_flow(work, n, res, g, flow_res=None, expect=None, hold=False):
    '''n independent gauged tasks, each asking for `res`.'''
    flow = Flow(workdir=work / '.gabbro')
    if flow_res is not None:
        flow.resources = flow_res
    for i in range(n):
        flow.add(Task(name=f't{i}', tool='gauge', inputs=[],
                      output=str(work / f't{i}.rsf'),
                      action=g.action(expect=expect, hold=hold),
                      resources=res))
    return flow


def run_pool(work, n, res, jobs, flow_res=None, expect=None):
    '''(done, peak); expect is the overlap the actions wait for
    when the test asserts one, None when it asserts there is none.'''
    g = gauge()
    flow = pool_flow(work, n, res, g, flow_res=flow_res, expect=expect)
    done = flow.run(jobs=jobs)
    return done, g.peak


def main():
    work = Path(tempfile.mkdtemp(prefix='gb-resources-'))
    try:
        return body(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def body(work):
    ## the dataclass and its defaults, the shape the executors map to
    ## sbatch flags later in the ladder.
    r = Resources()
    check('cpus defaults to 1',            r.cpus == 1)
    check('mem defaults to 4G',            r.mem == '4G')
    check('time defaults to an hour',      r.time == '01:00:00')
    check('gpus default to 0',             r.gpus == 0)
    check('partition defaults to None',    r.partition is None)
    check('constraint defaults to None',   r.constraint is None)
    check('account defaults to None',      r.account is None)

    ## a flow carries a default and a task without resources gets it.
    flow = Flow(workdir=work / '.gabbro-defaults')
    check('a flow has a Resources default',
          isinstance(flow.resources, Resources))
    t = Task(name='bare', tool='x', inputs=[], output='o.rsf')
    check('a bare task carries no resources of its own',
          t.resources is None)
    check('resources_of falls back to the flow default',
          flow.resources_of(t) is flow.resources)
    t2 = Task(name='own', tool='x', inputs=[], output='p.rsf',
              resources=Resources(cpus=3))
    check('resources_of prefers the task\'s own',
          flow.resources_of(t2).cpus == 3)

    ## the pipeline DSL attaches resources at declaration.
    flow = Flow(workdir=work / '.gabbro-decl')
    flow.tool(ToolInfo(name='fake', tool_id='fake@0', param_names=()))
    task = flow.run(str(work / 'd.rsf'), pipeline=[('fake', {})],
                    resources=Resources(cpus=3, partition='geop'))
    check('f.run(pipeline=...) attaches resources',
          task.resources is not None and task.resources.cpus == 3,
          repr(task.resources))
    ## and the executing call refuses them, like executor= and jobs=.
    try:
        flow.run(resources=Resources())
        check('flow.run() rejects resources=', False, 'no error')
    except FlowError:
        check('flow.run() rejects resources=', True)

    ## admission control. --jobs N is a budget of N cpus; a task takes
    ## Resources.cpus of it. four single-cpu tasks fill a budget of 4.
    done, peak = run_pool(work / 'a', 4, None, jobs=4, expect=4)
    check('cpus=1 tasks fill the budget', done == 4 and peak == 4,
          f'done {done} peak {peak}')

    ## two cpus each against a budget of 2: strictly one at a time.
    done, peak = run_pool(work / 'b', 3, Resources(cpus=2), jobs=2)
    check('cpus=2 tasks serialize under --jobs 2',
          done == 3 and peak == 1, f'done {done} peak {peak}')

    ## a task wider than the whole budget still runs, alone.
    done, peak = run_pool(work / 'c', 2, Resources(cpus=8), jobs=2)
    check('a task wider than the budget runs alone',
          done == 2 and peak == 1, f'done {done} peak {peak}')

    ## the flow-level default governs tasks that state nothing.
    done, peak = run_pool(work / 'd', 3, None, jobs=2,
                          flow_res=Resources(cpus=2))
    check('the flow default drives admission',
          done == 3 and peak == 1, f'done {done} peak {peak}')

    ## and a task's own resources override that default.
    done, peak = run_pool(work / 'e', 4, Resources(cpus=1), jobs=4,
                          flow_res=Resources(cpus=4), expect=4)
    check('per-task resources override the flow default',
          done == 4 and peak == 4, f'done {done} peak {peak}')

    ## the serial path ignores resources entirely.
    done, peak = run_pool(work / 'f', 2, Resources(cpus=8), jobs=1)
    check('serial execution is untouched', done == 2 and peak == 1,
          f'done {done} peak {peak}')

    ## ---- the local budget default (ADR 0020) -----------------------
    ## the node's usable cpus less two for the driver, bounded by a
    ## slurm allocation and by the cgroup cpuset when those are
    ## smaller; never under one.
    check('cpus=0 spells all of the budget',
          Resources(cpus=0).takes_all and Resources(cpus=ALL_CPUS).takes_all
          and not Resources().takes_all and not Resources(cpus=8).takes_all)
    cg = work / 'cgroup'
    (cg / 'slurm' / 'job_7').mkdir(parents=True)
    (cg / 'cpuset' / 'slurm' / 'job_7').mkdir(parents=True)
    procfile = work / 'proc-cgroup'
    nocg     = work / 'no-cgroup'
    check('the node count is the core count when nothing bounds it',
          node_cpus(env={}, cgroup=str(nocg), procfile=str(nocg),
                    cores=32) == 32)
    check('the default budget is the cores less two',
          local_budget(env={}, cgroup=str(nocg), procfile=str(nocg),
                       cores=32) == 30)
    check('SLURM_CPUS_ON_NODE bounds the count',
          node_cpus(env={'SLURM_CPUS_ON_NODE': '8'}, cgroup=str(nocg),
                    procfile=str(nocg), cores=32) == 8)
    check('a slurm count larger than the node does not raise it',
          node_cpus(env={'SLURM_CPUS_ON_NODE': '64'}, cgroup=str(nocg),
                    procfile=str(nocg), cores=32) == 32)
    check('an unreadable slurm count is ignored',
          node_cpus(env={'SLURM_CPUS_ON_NODE': 'lots'}, cgroup=str(nocg),
                    procfile=str(nocg), cores=32) == 32)
    ## salloc <cmd> runs the command without SLURM_CPUS_ON_NODE: the
    ## allocation still bounds it, through the first node's count in
    ## SLURM_JOB_CPUS_PER_NODE, but only inside a job.
    salloc = {'SLURM_JOB_ID': '12', 'SLURM_JOB_CPUS_PER_NODE': '4(x2)'}
    check('under salloc the first node\'s count bounds the count',
          node_cpus(env=salloc, cgroup=str(nocg), procfile=str(nocg),
                    cores=32) == 4 and
          node_cpus(env={'SLURM_JOB_ID': '12',
                         'SLURM_JOB_CPUS_PER_NODE': '6,4(x2)'},
                    cgroup=str(nocg), procfile=str(nocg), cores=32) == 6)
    check('SLURM_CPUS_ON_NODE still wins over the per-node list',
          node_cpus(env={**salloc, 'SLURM_CPUS_ON_NODE': '3'},
                    cgroup=str(nocg), procfile=str(nocg), cores=32) == 3)
    check('outside a job the per-node list is ignored',
          node_cpus(env={'SLURM_JOB_CPUS_PER_NODE': '4'}, cgroup=str(nocg),
                    procfile=str(nocg), cores=32) == 32)
    check('an unreadable per-node list is ignored',
          node_cpus(env={'SLURM_JOB_ID': '12',
                         'SLURM_JOB_CPUS_PER_NODE': 'many'},
                    cgroup=str(nocg), procfile=str(nocg), cores=32) == 32)
    procfile.write_text('0::/slurm/job_7\n')
    (cg / 'slurm' / 'job_7' / 'cpuset.cpus.effective').write_text('0-3,8,10-11\n')
    check('a cgroup v2 cpuset bounds the count',
          node_cpus(env={}, cgroup=str(cg), procfile=str(procfile),
                    cores=32) == 7)
    procfile.write_text('3:cpuset:/slurm/job_7\n1:memory:/x\n')
    (cg / 'cpuset' / 'slurm' / 'job_7' / 'cpuset.cpus').write_text('4-5\n')
    check('a cgroup v1 cpuset bounds the count',
          node_cpus(env={}, cgroup=str(cg), procfile=str(procfile),
                    cores=32) == 2)
    check('the smallest bound wins',
          node_cpus(env={'SLURM_CPUS_ON_NODE': '3'}, cgroup=str(cg),
                    procfile=str(procfile), cores=32) == 2)
    (cg / 'cpuset' / 'slurm' / 'job_7' / 'cpuset.cpus').write_text('junk\n')
    check('an unreadable cpuset is ignored',
          node_cpus(env={}, cgroup=str(cg), procfile=str(procfile),
                    cores=32) == 32)
    check('the budget never drops under one',
          local_budget(env={}, cgroup=str(nocg), procfile=str(nocg),
                       cores=1) == 1 and
          local_budget(env={'SLURM_CPUS_ON_NODE': '2'}, cgroup=str(nocg),
                       procfile=str(nocg), cores=32) == 1)
    check('the real probe answers at least one',
          node_cpus() >= 1 and local_budget() >= 1)

    ## ---- all of the budget (ADR 0020) --------------------------------
    ## an all-budget task admits only when nothing else runs, and
    ## nothing else is admitted beside it; the ordinary tasks around
    ## it still overlap with each other.
    class watch:
        '''records, for the all-budget action, how many gauged
        actions were running while it ran.'''

        def __init__(self, g):
            self.g     = g
            self.alone = None

        def action(self, inputs, output, params):
            with self.g.lock:
                self.g.cur  = self.g.cur + 1
                self.g.peak = max(self.g.peak, self.g.cur)
                at_start = self.g.cur
            time.sleep(0.5)
            with self.g.lock:
                at_end = self.g.cur
                self.g.cur = self.g.cur - 1
            self.alone = at_start == 1 and at_end == 1
            Path(output).write_text('x')

    ## the ordinary tasks wait until three run at once and then hold,
    ## so a late start cannot hide their overlap (issue #445).
    g    = gauge()
    w    = watch(g)
    flow = Flow(workdir=work / 'all' / '.gabbro')
    for i in range(3):
        flow.add(Task(name=f'o{i}', tool='gauge', inputs=[],
                      output=str(work / 'all' / f'o{i}.rsf'),
                      action=g.action(expect=3, hold=True)))
    flow.add(Task(name='wide', tool='gauge', inputs=[],
                  output=str(work / 'all' / 'wide.rsf'),
                  action=w.action, resources=Resources(cpus=0)))
    for i in range(3, 6):
        flow.add(Task(name=f'o{i}', tool='gauge', inputs=[],
                      output=str(work / 'all' / f'o{i}.rsf'),
                      action=g.action(expect=3, hold=True)))
    done = flow.run(jobs=3)
    check('an all-budget task runs among ordinary ones',
          done == 7, f'done {done}')
    check('the all-budget task ran alone', w.alone is True, repr(w.alone))
    check('the ordinary tasks still overlapped', g.peak == 3, g.peak)

    ## the budget reaches the task's tools as OMP_NUM_THREADS: the
    ## whole pool under the pool, one under the serial path.
    from gabbro.flow.proc import ProcExecutor, detect_gpus
    wscript = work / 'wthr.sh'
    wscript.write_text('#!/bin/sh\nfor last; do :; done\n'
                       'printf "%s" "$OMP_NUM_THREADS" > "$last"\n')
    wscript.chmod(0o755)
    wflow = Flow(workdir=work / '.gabbro-wthr')
    wflow.tool(ToolInfo(name='wthr', tool_id='wthr@0', binary=str(wscript)))
    wflow.add(Task(name='all', tool='wthr', inputs=[],
                   output=str(work / 'wthr_all.txt'),
                   resources=Resources(cpus=0)))
    wflow.add(Task(name='one', tool='wthr', inputs=[],
                   output=str(work / 'wthr_one.txt')))
    done = wflow.run(executor=ProcExecutor(wflow), jobs=5)
    check('an all-budget task runs its tool on the whole budget',
          done == 2 and (work / 'wthr_all.txt').read_text() == '5'
          and (work / 'wthr_one.txt').read_text() == '1',
          (work / 'wthr_all.txt').read_text())
    for p in (work / 'wthr_all.txt', work / 'wthr_one.txt'):
        p.unlink()
    wflow2 = Flow(workdir=work / '.gabbro-wthr2')
    wflow2.tool(ToolInfo(name='wthr', tool_id='wthr@0', binary=str(wscript)))
    wflow2.add(Task(name='all', tool='wthr', inputs=[],
                    output=str(work / 'wthr_all.txt'),
                    resources=Resources(cpus=0)))
    done = wflow2.run(executor=ProcExecutor(wflow2), jobs=1)
    check('under the serial path the budget is one',
          done == 1 and (work / 'wthr_all.txt').read_text() == '1',
          (work / 'wthr_all.txt').read_text())
    ## with no pool at all (an sbatch worker on an exclusive node)
    ## the task takes the node.
    env = ProcExecutor(wflow2)._env_for(wflow2.by_name['all'], None)
    check('without a budget an all-budget task takes the node',
          env.get('OMP_NUM_THREADS') == str(node_cpus()),
          env.get('OMP_NUM_THREADS'))

    ## ---- the gpu budget (docs/design/gpu-device-story.md) ----------

    ## a second budget beside cpus: four gpus=1 tasks against two
    ## cards run two at a time, though the cpu budget would admit all.
    ## the first two wait for each other and every task then holds,
    ## so a late start cannot hide the pair and a third task beside
    ## it is still seen (issue #445).
    g = gauge()
    flow = pool_flow(work / 'g', 4, Resources(gpus=1), g, expect=2,
                     hold=True)
    done = flow.run(jobs=4, gpus=2)
    check('gpus=1 tasks pair up on two cards',
          done == 4 and g.peak == 2, f'done {done} peak {g.peak}')

    ## no gpu budget stated, no executor tokens: gpus are not weighed.
    ## the three wait for each other, so a late start cannot hide the
    ## overlap.
    g = gauge()
    flow = pool_flow(work / 'h', 3, Resources(gpus=1), g, expect=3)
    done = flow.run(jobs=3)
    check('without a budget the gpu ask is not weighed',
          done == 3 and g.peak == 3, f'done {done} peak {g.peak}')

    ## a task asking for more cards than the pool has is refused at
    ## plan time, never queued forever: cpus oversubscribe, cards do
    ## not.
    flow = pool_flow(work / 'i', 1, Resources(gpus=4), gauge())
    try:
        flow.run(jobs=2, gpus=2)
        check('gpus over capacity refused at plan time', False,
              'no error')
    except FlowError as exc:
        check('gpus over capacity refused at plan time',
              'gpus=4' in str(exc) and 'has 2' in str(exc), str(exc))

    ## and the serial path refuses it identically.
    flow = pool_flow(work / 'j', 1, Resources(gpus=1), gauge())
    try:
        flow.run(jobs=1, gpus=0)
        check('the serial path refuses too', False, 'no error')
    except FlowError:
        check('the serial path refuses too', True)

    ## leases: concurrent gpu tasks hold disjoint device tokens, and
    ## a task gets exactly Resources.gpus of them.
    class lease_exec:
        '''an executor that records the leases it is handed.'''

        def __init__(self, tokens, jobs=4):
            self.gpu_tokens = tokens
            self.jobs       = jobs
            self.seen       = []
            self.active     = set()
            self.overlap    = False
            self.lock       = threading.Lock()

        def run(self, task, gpus=None):
            held = set(gpus or ())
            with self.lock:
                if held & self.active:
                    self.overlap = True
                self.active |= held
                self.seen.append(tuple(gpus) if gpus else None)
            time.sleep(0.2)
            with self.lock:
                self.active -= held
            Path(task.output).write_text('x')

    def lease_flow(sub, n, res, ex):
        flow = Flow(workdir=work / sub / '.gabbro')
        for i in range(n):
            flow.add(Task(name=f't{i}', tool='x', inputs=[],
                          output=str(work / sub / f't{i}.rsf'),
                          resources=res))
        return flow

    ex   = lease_exec(['0', '1', '2'])
    flow = lease_flow('k', 3, Resources(gpus=1), ex)
    done = flow.run(executor=ex)
    held = [s for s in ex.seen if s is not None]
    check('every gpu task ran under a one-card lease',
          done == 3 and len(held) == 3 and
          all(len(s) == 1 for s in held), repr(ex.seen))
    check('concurrent leases never share a card', not ex.overlap)

    ## a two-card ask leases two tokens; the serial path leases from
    ## the front of the free list.
    ex   = lease_exec(['0', '1'], jobs=1)
    flow = lease_flow('l', 1, Resources(gpus=2), ex)
    done = flow.run(executor=ex, jobs=1)
    check('the serial path leases the whole ask',
          done == 1 and ex.seen == [('0', '1')], repr(ex.seen))

    ## a cpu task under the same executor carries no lease.
    ex   = lease_exec(['0'])
    flow = lease_flow('m', 2, None, ex)
    done = flow.run(executor=ex)
    check('cpu tasks carry no lease',
          done == 2 and ex.seen == [None, None], repr(ex.seen))

    ## the lease reaches a subprocess as CUDA_VISIBLE_DEVICES and the
    ## task's cpus as OMP_NUM_THREADS and GB_CPUS, whatever the shell
    ## had, and the variable each BLAS reads ahead of it or in its
    ## place is 1 at any cpus (issue #435); no lease leaves the lease
    ## variable as the shell had it. none is in the default key
    ## allowlist (ADR 0018).
    from gabbro.flow.cli import DEFAULT_ALLOWLIST
    from gabbro.flow import keys
    blas  = ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'VECLIB_MAXIMUM_THREADS')
    shell = dict.fromkeys(('OMP_NUM_THREADS', 'GB_CPUS') + blas, '64')
    eflow = Flow(workdir=work / '.gabbro-env')
    pe    = ProcExecutor(eflow, env=shell)
    t4    = Task(name='t4', tool='x', inputs=[], output='o.rsf',
                 resources=Resources(cpus=4))
    t1    = Task(name='t1', tool='x', inputs=[], output='o.rsf')
    env   = pe._env_for(t4, ['1', '3'])
    check('a lease exports CUDA_VISIBLE_DEVICES',
          env.get('CUDA_VISIBLE_DEVICES') == '1,3')
    check('the task cpus export OMP_NUM_THREADS over the shell value',
          env.get('OMP_NUM_THREADS') == '4')
    check('the task cpus export GB_CPUS over the shell value',
          env.get('GB_CPUS') == '4', env.get('GB_CPUS'))
    check('each BLAS variable is one thread over the shell value',
          all(env.get(v) == '1' for v in blas),
          {v: env.get(v) for v in blas})
    env = pe._env_for(t1, None)
    check('no lease leaves the lease variable as the shell had it',
          env.get('CUDA_VISIBLE_DEVICES') == pe.env.get('CUDA_VISIBLE_DEVICES'))
    check('the flow default cpus export one thread',
          env.get('OMP_NUM_THREADS') == '1' and env.get('GB_CPUS') == '1')
    check('the flow default cpus hold each BLAS to one thread too',
          all(env.get(v) == '1' for v in blas),
          {v: env.get(v) for v in blas})
    check('the thread count is not in the default key allowlist',
          not set(shell) & set(DEFAULT_ALLOWLIST) and
          keys.env_subset(DEFAULT_ALLOWLIST, dict.fromkeys(shell, '8')) == {})

    ## and a real subprocess sees it over a shell that set all four: a
    ## script standing in for a tool writes its thread counts into the
    ## output.
    script = work / 'thr.sh'
    script.write_text('#!/bin/sh\nfor last; do :; done\n'
                      'printf "%s %s %s %s %s" "$OMP_NUM_THREADS" '
                      '"$OPENBLAS_NUM_THREADS" "$MKL_NUM_THREADS" '
                      '"$VECLIB_MAXIMUM_THREADS" "$GB_CPUS" > "$last"\n')
    script.chmod(0o755)
    sflow = Flow(workdir=work / '.gabbro-thr')
    sflow.tool(ToolInfo(name='thr', tool_id='thr@0', binary=str(script)))
    sflow.add(Task(name='a', tool='thr', inputs=[],
                   output=str(work / 'thr_a.txt'),
                   resources=Resources(cpus=3)))
    sflow.add(Task(name='b', tool='thr', inputs=[],
                   output=str(work / 'thr_b.txt')))
    done = sflow.run(executor=ProcExecutor(sflow, env=shell))
    check('a tool subprocess runs with its task cpus as threads',
          done == 2 and (work / 'thr_a.txt').read_text() == '3 1 1 1 3'
          and (work / 'thr_b.txt').read_text() == '1 1 1 1 1',
          [(work / f'thr_{n}.txt').read_text() for n in 'ab'
           if (work / f'thr_{n}.txt').exists()])

    ## a python-backed tool (graph.PYTHON_SEAM) is started as its
    ## module, here a stand-in for raytomo's in a package GB_PYTHONPATH
    ## names: its process holds OMP_NUM_THREADS to 1, which an
    ## OpenBLAS built on OpenMP reads alone, and reads its pool's
    ## count from GB_CPUS (issue #435, decided 2026-12-13).
    pkg = work / 'seam_pkg'
    (pkg / 'gabbro' / 'passive').mkdir(parents=True)
    (pkg / 'gabbro' / '__init__.py').write_text('')
    (pkg / 'gabbro' / 'passive' / '__init__.py').write_text('')
    (pkg / 'gabbro' / 'passive' / 'raytomo.py').write_text(
        'import os, sys\n'
        'open(sys.argv[-1], "w").write(" ".join(os.environ.get(v, "-") for v in\n'
        '    ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "GB_CPUS")))\n')
    pflow = Flow(workdir=work / '.gabbro-seam')
    pflow.tool(ToolInfo(name='raytomo', tool_id='raytomo@0', binary=str(script)))
    for n, c in (('c', 3), ('d', 1)):
        pflow.add(Task(name=n, tool='raytomo', inputs=[],
                       output=str(work / f'thr_{n}.txt'),
                       resources=Resources(cpus=c)))
    done = pflow.run(executor=ProcExecutor(pflow, env={**shell, 'GB_PYTHONPATH': str(pkg)}))
    got  = [(work / f'thr_{n}.txt').read_text() for n in 'cd'
            if (work / f'thr_{n}.txt').exists()]
    check('a python-backed tool runs on one OpenMP thread and reads its cpus from GB_CPUS',
          done == 2 and got == ['1 1 3', '1 1 1'], f'{done} {got}')

    ## detection: a preset CUDA_VISIBLE_DEVICES is the outer lease
    ## and wins over any probe.
    import os
    prior = os.environ.get('CUDA_VISIBLE_DEVICES')
    os.environ['CUDA_VISIBLE_DEVICES'] = '2,3'
    try:
        check('a preset visible-devices list is the capacity',
              detect_gpus() == ['2', '3'], repr(detect_gpus()))
        os.environ['CUDA_VISIBLE_DEVICES'] = ''
        check('an empty preset means zero cards',
              detect_gpus() == [], repr(detect_gpus()))
    finally:
        if prior is None:
            del os.environ['CUDA_VISIBLE_DEVICES']
        else:
            os.environ['CUDA_VISIBLE_DEVICES'] = prior

    ## plan time: device=cuda against a build without cuda fails in
    ## _check_params, not at hour six.
    flow = Flow(workdir=work / '.gabbro-dev')
    flow.tool(ToolInfo(name='devt', tool_id='devt@0',
                       param_names=('device',),
                       device={'kinds': ['cpu', 'cuda'],
                               'cuda_built': False}))
    try:
        flow.run(str(work / 'n.rsf'),
                 pipeline=[('devt', {'device': 'cuda'})])
        check('device=cuda on a cpu-only build fails at plan time',
              False, 'no error')
    except FlowError as exc:
        check('device=cuda on a cpu-only build fails at plan time',
              'without cuda' in str(exc), str(exc))
    flow2 = Flow(workdir=work / '.gabbro-dev2')
    flow2.tool(ToolInfo(name='devt', tool_id='devt@0',
                        param_names=('device',),
                        device={'kinds': ['cpu', 'cuda'],
                                'cuda_built': True}))
    task = flow2.run(str(work / 'o.rsf'),
                     pipeline=[('devt', {'device': 'cuda'})])
    check('device=cuda on a cuda build plans fine', task is not None)

    ## gpus= is an executing-call argument, like executor= and jobs=.
    try:
        flow2.run(str(work / 'p.rsf'),
                  pipeline=[('devt', {})], gpus=1)
        check('gpus= is refused on a declaration', False, 'no error')
    except FlowError:
        check('gpus= is refused on a declaration', True)

    print(f'resources: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
