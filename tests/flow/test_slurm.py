#!/usr/bin/env python3
# the SLURM submitter, against a stubbed sbatch (PLAN sect.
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
the SLURM submitter, against a stubbed sbatch (PLAN sect. 6.5).

SlurmSubmitExecutor walks the plan, emits one sbatch per task that
needs rebuilding with --dependency=afterok wiring on the argv, maps
Resources to #SBATCH directives in a per-task script a user could
resubmit by hand, submits everything, and exits. The jobs run a
worker that never opens the shared cache.db (sqlite over a shared
filesystem is not a thing this project does): it executes one task
against a private scratch cache and drops an atomic completion
record into <workdir>/pending/, which the next driving-side
invocation absorbs after re-verifying the output digest. A record
that fails verification is discarded, which costs a rebuild, never
a stale result.

No SLURM anywhere near this suite: sbatch and scancel are stub
scripts that record their argv and hand back counting jobids.

    tests/flow/test_slurm.py
'''
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow.cli import load_flow            # noqa: E402
from gabbro.flow.proc import ProcError                          # noqa: E402
from gabbro.flow.slurm import (SlurmArrayExecutor, SlurmError,   # noqa: E402
                               SlurmSubmitExecutor, worker)

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


FLOWFILE = '''
from pathlib import Path
from gabbro.flow import Resources, Task


def mk(salt):
    def run(inputs, output, params):
        data = '|'.join(Path(i).read_text() for i in inputs)
        Path(output).write_text(f'{data}|{salt}|{sorted(params.items())}')
    return run


def build(f):
    f.add(Task(name='a', tool='mk', inputs=[], output='a.rsf',
               params={'v': 1}, action=mk('a')))
    f.add(Task(name='b', tool='mk', inputs=['a.rsf'], output='b.rsf',
               params={'v': %(bv)d}, action=mk('b'),
               resources=Resources(cpus=4, mem='8G', time='00:10:00',
                                   partition='geop',
                                   account='acct0001')))
    f.add(Task(name='c', tool='mk', inputs=['b.rsf'], output='c.rsf',
               params={'v': 1}, action=mk('c'),
               resources=Resources(gpus=2, constraint='v100')))
    ## params keep every key distinct: the engine keys tasks by what
    ## they compute, not what they are named (adversarial a14 covers
    ## the rename hazard), so a twin of task a would share its key.
    f.add(Task(name='d', tool='mk', inputs=[], output='d.rsf',
               params={'v': 7}, action=mk('d')))
'''

FAILFILE = '''
from gabbro.flow import Task


def build(f):
    def bad(inputs, output, params):
        from pathlib import Path
        Path(output).write_text('partial')
        raise RuntimeError('injected failure')
    f.add(Task(name='x', tool='mk', inputs=[], output='x.rsf',
               action=bad))
'''

## a task whose input is missing when its job starts (issue #295):
## the task before the reader removes a file both name, and the
## mender writes its own missing input as it runs.
GONEFLOW = '''
from pathlib import Path
from gabbro.flow import Task


def eats(inputs, output, params):
    Path(inputs[0]).unlink()
    Path(output).write_text('first')


def no_read(inputs, output, params):
    Path(output).write_text('made without reading')


def mends(inputs, output, params):
    Path(inputs[0]).write_text('put back')
    Path(output).write_text('mended')


def build(f):
    f.add(Task(name='first', tool='py', inputs=['extra.txt'],
               output='first.txt', action=eats))
    f.add(Task(name='reader', tool='py', inputs=['first.txt', 'extra.txt'],
               output='read.txt', action=no_read))
    f.add(Task(name='mender', tool='py', inputs=['late.txt'],
               output='mended.txt', action=mends))
'''

## an action in a helper the flow file loads with a loader of its own,
## which reads python's bytecode cache where an import of the flow's
## tree is compiled from its text (issue #338).
ACT_TPL = ("from pathlib import Path\n\n\n"
           "def action(inputs, output, params):\n"
           "    Path(output).write_text('algorithm v%d')\n")

BYPATHFLOW = '''
import importlib.util
from pathlib import Path
from gabbro.flow import Task

spec  = importlib.util.spec_from_file_location(
    'steps', Path(__file__).with_name('steps.py'))
steps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(steps)


def build(f):
    f.add(Task(name='t1', tool='py', inputs=[], output='out.txt',
               action=steps.action))
'''

## a pipeline over a cat shim, so a worker and a step have a packed
## output to hash as they write it (ADR 0019).
STREAMFLOW = '''
from pathlib import Path
from gabbro.flow import Resources, Task, ToolInfo


def build(f):
    f.tool(ToolInfo(name='pass', tool_id='pass@1',
                    binary=str(Path('pass.sh').absolute()),
                    param_names=()))
    f.run('copy.txt', inputs=['seed.txt'], pipeline=[('pass', {})])
'''

## a file one stage writes through a parameter and another task reads
## (issue #243): the reader, declared first, waits on the writer's job.
SIDEFLOW = '''
from pathlib import Path
from gabbro.flow import ToolInfo


def build(f):
    f.tool(ToolInfo(name='pass', tool_id='pass@1',
                    binary=str(Path('pass.sh').absolute()),
                    param_names=()))
    f.run('loud.txt', inputs=['seed.txt', 'idx.txt'],
          pipeline=[('pass', {'drop': 'idx.txt'})])
    f.run('quiet.txt', inputs=['seed.txt'],
          pipeline=[('pass', {'keepout': 'idx.txt'})])
'''

## an all-budget task beside it: a script standing in for a tool
## writes its thread count into the output (ADR 0020), and the one
## thread OpenBLAS is told (issue #435).
ALLTASK = '''
    wide = Path('wide.sh').absolute()
    wide.write_text('#!/bin/sh\\nfor last; do :; done\\n'
                    'printf "%s %s" "$OMP_NUM_THREADS" '
                    '"$OPENBLAS_NUM_THREADS" > "$last"\\n')
    wide.chmod(0o755)
    f.tool(ToolInfo(name='wide', tool_id='wide@1', binary=str(wide)))
    f.add(Task(name='wide', tool='wide', inputs=[], output='wide.txt',
               resources=Resources(cpus=0)))
'''

## a mapped flow: four raw files fanned through one pipeline, a
## stack over every element, and an unrelated loner. the pipeline
## tool is a cat shim, so no built tools are needed.
MAPFLOW = '''
from pathlib import Path
from gabbro.flow import Task, ToolInfo


def build(f):
    f.tool(ToolInfo(name='pass', tool_id='pass@1',
                    binary=str(Path('pass.sh').absolute()),
                    param_names=()))
    raws  = f.fetch('raw/s*.txt')
    shots = f.map('w-{stem}.rsf', raws, pipeline=[('pass', {})])
    f.run('stack.rsf', inputs=shots, pipeline=[('pass', {})])
    f.add(Task(name='lone', tool='mk', inputs=[], output='lone.rsf',
               params={'v': 1},
               action=lambda i, o, p: Path(o).write_text('x')))
    f.result('shots', shots)
'''


## a glob fanned through f.map and stacked whole, over a cat shim: the
## shape whose elements a raw file appearing between submit and run
## would shift (review 2026-09-26, E25).
GLOBFLOW = '''
from pathlib import Path
from gabbro.flow import ToolInfo


def build(f):
    f.tool(ToolInfo(name='pass', tool_id='pass@1',
                    binary=str(Path('pass.sh').absolute()),
                    param_names=()))
    raws = f.fetch('raw/*.txt')
    f.map('out/{i}.txt', raws, pipeline=[('pass', {})], name='cp')
    f.run('all.txt', inputs=raws, pipeline=[('pass', {})])
'''


def tree_state(top, skip):
    '''every path under top but the directory skip, with the digest and
    mtime of every file: what a verb that may write only inside skip
    is held to.'''
    out = {}
    for dirpath, dirnames, files in os.walk(top):
        rel = Path(dirpath).relative_to(top)
        if rel == Path('.'):
            dirnames[:] = [d for d in dirnames if d != skip]
        for d in dirnames:
            out[f'{rel / d}/'] = None
        for f in files:
            q  = Path(dirpath) / f
            st = q.stat()
            out[str(rel / f)] = (hashlib.blake2b(q.read_bytes()).hexdigest(),
                                 st.st_mtime_ns)
    return out


def map_dir(root, tag):
    work, flowfile = fresh(root, tag)
    flowfile.write_text(MAPFLOW)
    sh = work / 'pass.sh'
    sh.write_text('#!/bin/sh\ncat "$@"\n')
    sh.chmod(0o755)
    (work / 'raw').mkdir()
    for i in range(4):
        (work / 'raw' / f's{i:02d}.txt').write_text(f'shot {i}\n')
    return work, flowfile


SBATCH_STUB = '''#!/bin/sh
dir=$(dirname "$0")
n=$(cat "$dir/count" 2>/dev/null || echo 100)
echo "$@" >> "$dir/sbatch.calls"
if [ -f "$dir/fail_at" ] && [ "$n" -eq "$(cat "$dir/fail_at")" ]; then
    echo "sbatch: error: injected" >&2
    exit 1
fi
echo $((n + 1)) > "$dir/count"
echo "$n"
'''

## an sbatch that runs the job script to completion before it hands
## back the jobid, so a worker's record is on disk when submit returns.
SBATCH_RUN_STUB = '''#!/bin/sh
dir=$(dirname "$0")
n=$(cat "$dir/count" 2>/dev/null || echo 100)
echo "$@" >> "$dir/sbatch.calls"
echo $((n + 1)) > "$dir/count"
for last; do :; done
sh "$last" > "$dir/job.$n.log" 2>&1
echo "$n"
'''

## a trusted raw input (f.fetch), for the key the worker takes of it.
TRUSTFLOW = '''
from pathlib import Path
from gabbro.flow import Task


def act(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text() + '|'
                            + str(params['v']))


def build(f):
    raw = f.fetch('raw.txt')
    f.add(Task(name='t', tool='py', inputs=[raw], output='out.txt',
               params={'v': %d}, action=act))
'''

SCANCEL_STUB = '''#!/bin/sh
echo "$@" >> "$(dirname "$0")/scancel.calls"
'''

## srun records its argv, hands the step a counting SLURM_STEP_ID,
## and execs the command after the options, so the step really runs.
SRUN_STUB = '''#!/bin/sh
dir=$(dirname "$0")
n=$(cat "$dir/steps" 2>/dev/null || echo 0)
echo $((n + 1)) > "$dir/steps"
echo "$@" >> "$dir/srun.calls"
while [ $# -gt 0 ] && [ "${1#-}" != "$1" ]; do shift; done
SLURM_STEP_ID=$n exec "$@"
'''


## sacct and squeue replay canned text, or fail on demand, so status
## can be driven through every combination of what a site offers.
SACCT_STUB = '''#!/bin/sh
dir=$(dirname "$0")
echo "$@" >> "$dir/sacct.calls"
if [ -f "$dir/sacct.fail" ]; then
    echo "sacct: error: no accounting storage" >&2
    exit 1
fi
cat "$dir/sacct.out" 2>/dev/null
'''

SQUEUE_STUB = '''#!/bin/sh
dir=$(dirname "$0")
echo "$@" >> "$dir/squeue.calls"
if [ -f "$dir/squeue.fail" ]; then
    echo "squeue: error: injected" >&2
    exit 1
fi
cat "$dir/squeue.out" 2>/dev/null
'''

## scontrol show config: the probed site's cap, or what a test wrote
## into max_array beside the stub.
SCONTROL_STUB = '''#!/bin/sh
dir=$(dirname "$0")
echo "Configuration data as of 2026-09-26"
echo "MaxArraySize            = $(cat "$dir/max_array" 2>/dev/null || echo 1001)"
echo "MaxJobCount             = 10000"
'''


@contextlib.contextmanager
def env_of(env):
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def stub_bin(root):
    d = root / 'stub-bin'
    d.mkdir(parents=True)
    for name, text in (('sbatch', SBATCH_STUB), ('scancel', SCANCEL_STUB),
                       ('sbatch-run', SBATCH_RUN_STUB), ('srun', SRUN_STUB),
                       ('sacct', SACCT_STUB), ('squeue', SQUEUE_STUB),
                       ('scontrol', SCONTROL_STUB)):
        p = d / name
        p.write_text(text)
        p.chmod(0o755)
    return d


def write_flow(work, bv=1):
    f = work / 'flow.py'
    f.write_text(FLOWFILE % {'bv': bv})
    return f


def calls(stub, name):
    p = stub / f'{name}.calls'
    return p.read_text().splitlines() if p.exists() else []


def members(manifest):
    '''the task names of a job manifest, in element order: one json
    object per line, the task and the input paths the driver planned
    for it (review 2026-09-26, E25). None when a line is not that.'''
    try:
        return [json.loads(line)['task']
                for line in Path(manifest).read_text().splitlines() if line]
    except (ValueError, KeyError, TypeError):
        return None


def fresh(root, tag, bv=1):
    work = root / tag
    work.mkdir()
    os.chdir(work)
    return work, write_flow(work, bv=bv)


def main():
    ## resolved, as the engine records paths: macos hands out /var/...
    ## for a directory that lives under /private/var/...
    root = Path(tempfile.mkdtemp(prefix='gb-slurm-')).resolve()
    cwd  = os.getcwd()
    try:
        return body(root)
    finally:
        os.chdir(cwd)
        shutil.rmtree(root, ignore_errors=True)


def body(root):
    ## ---- submission -----------------------------------------------

    work, flowfile = fresh(root, 'submit')
    stub = stub_bin(work)
    flow = load_flow(flowfile, '.gabbro')
    flow.run()                                   # everything up to date

    ## nothing to do submits nothing.
    ex = SlurmSubmitExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                             scancel=str(stub / 'scancel'))
    check('nothing to do submits nothing',
          ex.submit() == {} and calls(stub, 'sbatch') == [])

    ## perturb b: b and c rebuild, a and d stay.
    write_flow(work, bv=2)
    flow = load_flow(flowfile, '.gabbro')
    ex   = SlurmSubmitExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                               scancel=str(stub / 'scancel'))
    ids  = ex.submit()
    got  = calls(stub, 'sbatch')
    check('one sbatch per rebuilding task', sorted(ids) == ['b', 'c'],
          repr(ids))
    check('two submissions on the wire', len(got) == 2, repr(got))
    check('b depends on nothing', '--dependency' not in got[0], got[0])
    check('c depends on b via afterok',
          f'--dependency=afterok:{ids["b"]}' in got[1], got[1])

    ## a value a task's Resources states rides the sbatch command line,
    ## which beats sbatch's input environment (SBATCH_PARTITION and the
    ## like), which beats the script's #SBATCH lines; a default stays an
    ## #SBATCH line alone, for the environment to override.
    for want in ('--cpus-per-task=4', '--mem=8G', '--time=00:10:00',
                 '--partition=geop', '--account=acct0001'):
        check(f'b states {want} on the sbatch command line',
              f' {want} ' in f' {got[0]} ', got[0])
    check('c states its gpus and constraint on the command line',
          ' --gpus=2 ' in f' {got[1]} ' and ' --constraint=v100 ' in
          f' {got[1]} ', got[1])
    check('c leaves its defaults to the script\'s #SBATCH lines',
          '--mem' not in got[1] and '--time' not in got[1]
          and '--cpus-per-task' not in got[1], got[1])

    script_b = Path('.gabbro/slurm/b.sb').read_text()
    script_c = Path('.gabbro/slurm/c.sb').read_text()
    for want in ('--cpus-per-task=4', '--mem=8G', '--time=00:10:00',
                 '--partition=geop', '--account=acct0001',
                 '--requeue', '--kill-on-invalid-dep=yes',
                 '--job-name=gb:b'):
        check(f'script b carries {want}', f'#SBATCH {want}\n' in script_b)
    check('script b logs under .gabbro/logs/b/',
          '/.gabbro/logs/b/' in script_b, script_b)
    check('script b runs the worker on task b',
          '--worker' in script_b and '--task b' in script_b, script_b)
    check('script b names the flow file',
          str(flowfile) in script_b, script_b)
    check('script c asks for its gpus', '#SBATCH --gpus=2\n' in script_c)
    check('script c asks for its constraint',
          '#SBATCH --constraint=v100\n' in script_c)
    ## a script names its flow and logs under the temp folder, whose path
    ## may hold any word, so a flag it must not carry is looked for past it
    check('script c omits the unset partition',
          '--partition' not in script_c.replace(str(root), ''), script_c)
    check('script c omits the unset account',
          '--account' not in script_c.replace(str(root), ''), script_c)
    check('log directories exist before the jobs run',
          Path('.gabbro/logs/b').is_dir() and Path('.gabbro/logs/c').is_dir())
    recorded = json.loads(Path('.gabbro/slurm_jobs.json').read_text())
    check('submitted jobids are recorded', recorded['jobs'] == ids,
          repr(recorded))

    ## the plan is read against the queue too (review 2026-09-25,
    ## 2.7): b's job is still pending, so a second gb run submits c
    ## alone, waiting on b's live job, and the jobs file keeps c's
    ## earlier id under history rather than forgetting it.
    (stub / 'squeue.out').write_text(f'{ids["b"]}|PENDING|0:00|(Priority)\n')
    flow = load_flow(flowfile, '.gabbro')
    ex   = SlurmSubmitExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                               scancel=str(stub / 'scancel'),
                               sacct=str(stub / 'sacct'),
                               squeue=str(stub / 'squeue'))
    again = ex.submit()
    got   = calls(stub, 'sbatch')
    check('a task still queued is not resubmitted',
          sorted(again) == ['c'] and ex.live == {'b': ids['b']},
          f'{again} live={ex.live}')
    check('one more submission on the wire', len(got) == 3, repr(got))
    check('the resubmitted dependent waits on the live job',
          f'--dependency=afterok:{ids["b"]}' in got[2], got[2])
    recorded = json.loads(Path('.gabbro/slurm_jobs.json').read_text())
    check('the jobs file keeps the newest id per task',
          recorded['jobs'] == {'b': ids['b'], 'c': again['c']},
          repr(recorded))
    check('and the earlier id under history',
          recorded['history'] == {'c': [ids['c']]}, repr(recorded))
    from gabbro.flow.slurm import load_jobs
    check('load_jobs reads the newest ids',
          load_jobs('.gabbro')[0] == recorded['jobs'])
    (stub / 'squeue.out').unlink()

    ## a failing sbatch cancels what was already queued.
    write_flow(work, bv=3)
    flow = load_flow(flowfile, '.gabbro')
    ex   = SlurmSubmitExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                               scancel=str(stub / 'scancel'))
    n = int((stub / 'count').read_text())
    (stub / 'fail_at').write_text(str(n + 1))    # second submission dies
    try:
        ex.submit()
        check('a failed sbatch raises', False, 'no error')
    except SlurmError:
        check('a failed sbatch raises', True)
    check('the already-queued job is cancelled',
          any(str(n) in line for line in calls(stub, 'scancel')),
          repr(calls(stub, 'scancel')))

    ## a flow directory with a space (review 2026-09-25, 2.10): every
    ## #SBATCH value is shell-quoted, so each line parses to one token
    ## and --chdir names the directory exactly.
    import shlex
    work, flowfile = fresh(root, 'flow dir')
    stub = stub_bin(work)
    flow = load_flow(flowfile, '.gabbro')
    SlurmSubmitExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                        scancel=str(stub / 'scancel')).submit()
    lines = [l for l in Path('.gabbro/slurm/b.sb').read_text().splitlines()
             if l.startswith('#SBATCH ')]
    toks  = [shlex.split(l[len('#SBATCH '):]) for l in lines]
    check('every #SBATCH line parses to one token',
          all(len(t) == 1 for t in toks), repr(lines))
    flat = [t[0] for t in toks if t]
    check('--chdir names the flow directory with its space',
          f'--chdir={work}' in flat, repr(flat))
    check('--output keeps the space and the %j',
          any(t.startswith('--output=') and t.endswith('/flow dir/.gabbro/'
                                                       'logs/b/%j.out')
              for t in flat), repr(flat))

    ## ---- the worker and the pending records -----------------------

    work, flowfile = fresh(root, 'worker')
    load_flow(flowfile, '.gabbro')               # the driver plans...
    ## ...and dies here. the jobs run alone, in dependency order,
    ## as array elements would.
    with env_of({**os.environ, 'SLURM_ARRAY_JOB_ID': '77',
                 'SLURM_ARRAY_TASK_ID': '3', 'SLURM_JOB_ID': '80'}):
        for name in ('a', 'b', 'c', 'd'):
            worker(flowfile, '.gabbro', name)

    check('the workers built the outputs',
          all(Path(f'{t}.rsf').exists() for t in 'abcd'))
    prov = json.loads(Path('a.rsf.prov.json').read_text())
    check('the sidecar names the array element that ran the task',
          prov.get('slurm_job') == '77_3', repr(prov.get('slurm_job')))
    check('the sidecar names the host',
          prov.get('host') == socket.gethostname(), repr(prov.get('host')))
    check('every output carries its prov sidecar',
          all(Path(f'{t}.rsf.prov.json').exists() for t in 'abcd'))
    pend = sorted(Path('.gabbro/pending').glob('*.json'))
    check('one pending record per task', len(pend) == 4,
          repr([p.name for p in pend]))

    flow = load_flow(flowfile, '.gabbro')
    plan = flow.plan()
    check('a fresh driver absorbs the records and skips everything',
          not any(need for _, need, _ in plan),
          repr([(t.name, r) for t, need, r in plan if need]))
    check('absorbed records are consumed',
          not list(Path('.gabbro/pending').glob('*.json')))
    check('a rerun has nothing to do', flow.run() == 0)

    ## a record that fails verification is dropped: a rebuild, never
    ## a stale result.
    work, flowfile = fresh(root, 'tamper')
    load_flow(flowfile, '.gabbro')
    for name in ('a', 'b', 'c', 'd'):
        worker(flowfile, '.gabbro', name)
    rec_path = next(p for p in Path('.gabbro/pending').glob('*.json')
                    if json.loads(p.read_text())['task'] == 'c')
    rec = json.loads(rec_path.read_text())
    rec['output_hash'] = 'not the digest of anything'
    rec_path.write_text(json.dumps(rec))
    (Path('.gabbro/pending') / 'garbage.json').write_text('not json {')

    flow  = load_flow(flowfile, '.gabbro')
    stale = {t.name for t, need, _ in flow.plan() if need}
    check('a tampered record costs its task a rebuild', stale == {'c'},
          repr(stale))
    check('a tampered record never reaches the cache',
          flow.cache.get_task(rec['key']) is None)
    check('tampered and garbage records are discarded',
          not list(Path('.gabbro/pending').glob('*.json')))

    ## a record whose output is not visible here yet (issue #233): on
    ## an NFS home a file a compute node wrote can be out of sight of
    ## the login node for tens of seconds. the record is kept, not
    ## dropped, and absorbed once the output shows; one kept past
    ## VISIBLE_WAIT is given up, and said.
    from gabbro.flow import cache as cachemod
    work, flowfile = fresh(root, 'late')
    load_flow(flowfile, '.gabbro')
    for name in ('a', 'b', 'c', 'd'):
        worker(flowfile, '.gabbro', name)
    hide = Path('hidden-c.rsf')
    os.replace('c.rsf', hide)
    flow = load_flow(flowfile, '.gabbro')
    plan = {t.name: (need, r) for t, need, r in flow.plan()}
    check('a record whose output is out of sight is kept',
          len(list(Path('.gabbro/pending').glob('*.json'))) == 1
          and flow.cache.held == {'c'}, repr(flow.cache.held))
    check('the plan says why the held task would run',
          plan['c'][0] and 'not visible here yet' in plan['c'][1],
          repr(plan['c']))
    os.replace(hide, 'c.rsf')
    flow = load_flow(flowfile, '.gabbro')
    stale = {t.name for t, need, _ in flow.plan() if need}
    check('the kept record is absorbed once the output shows',
          stale == set() and not flow.cache.held
          and not list(Path('.gabbro/pending').glob('*.json')),
          repr(stale))
    work, flowfile = fresh(root, 'gone')
    load_flow(flowfile, '.gabbro')
    for name in ('a', 'b', 'c', 'd'):
        worker(flowfile, '.gabbro', name)
    os.unlink('c.rsf')
    rec = next(p for p in Path('.gabbro/pending').glob('*.json')
               if json.loads(p.read_text())['task'] == 'c')
    old_time = rec.stat().st_mtime - cachemod.VISIBLE_WAIT - 5
    os.utime(rec, (old_time, old_time))
    flow = load_flow(flowfile, '.gabbro')
    err  = io.StringIO()
    with contextlib.redirect_stderr(err):
        stale = {t.name for t, need, _ in flow.plan() if need}
    check('a record kept past the wait is given up, and the task reruns',
          stale == {'c'} and not flow.cache.held
          and not list(Path('.gabbro/pending').glob('*.json')),
          repr(stale))
    check('giving a record up is said, naming the task and the output',
          'task c: its job completed' in err.getvalue()
          and 'c.rsf' in err.getvalue(), err.getvalue())
    late = Path('late.txt')
    timer = threading.Timer(0.3, late.write_text, args=('now\n',))
    timer.start()
    try:
        st = cachemod.await_visible(str(late), wait=10)
        check('a waited stat finds a file that shows late',
              st.st_size == 4, repr(st.st_size))
    except FileNotFoundError:
        check('a waited stat finds a file that shows late', False,
              'not found')
    timer.join()
    try:
        cachemod.await_visible('never.txt', wait=0.3)
        check('a waited stat gives up on a file that never shows', False,
              'found')
    except FileNotFoundError:
        check('a waited stat gives up on a file that never shows', True)

    ## a worker hashing a packed pipeline output as it writes it
    ## (ADR 0019): the record carries that digest, and it is what
    ## the driver's own read computes, so the record absorbs.
    work = root / 'stream'
    work.mkdir()
    os.chdir(work)
    (work / 'pass.sh').write_text('#!/bin/sh\ncat "$@"\n')
    (work / 'pass.sh').chmod(0o755)
    (work / 'seed.txt').write_text('the bytes of a packed output\n')
    streamfile = work / 'flow.py'
    streamfile.write_text(STREAMFLOW)
    flow = load_flow(streamfile, '.gabbro')
    worker(streamfile, '.gabbro', 'copy')
    rec = json.loads(next(Path('.gabbro/pending').glob('*.json')).read_text())
    from gabbro.flow import Cache
    probe = Cache(work / 'probe.db')
    check('the worker records the streamed digest',
          rec['output_hash'] ==
          probe.file_digest(str(work / 'copy.txt'), verify='hash'),
          repr(rec['output_hash']))
    flow = load_flow(streamfile, '.gabbro')
    n = flow.cache.absorb_pending()
    check('the driver absorbs a streamed record', n == 1, repr(n))
    check('the streamed record reads as up to date',
          not any(need for _, need, _ in flow.plan()),
          repr([(t.name, r) for t, need, r in flow.plan() if need]))

    ## a trusted input replaced on disk (review 2026-09-26, 1.3): the
    ## driver keys it by the digest it recorded at first sight, the
    ## worker by reading the file, and the record was written under a key
    ## the driver never computed, so every gb run --executor slurm
    ## resubmitted the task. the driver now adopts the worker's digest
    ## of a trusted input when the record differs in nothing else.
    work = root / 'trusted'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    (work / 'raw.txt').write_text('version A\n')
    trustfile = work / 'flow.py'
    trustfile.write_text(TRUSTFLOW % 1)
    env = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    with env_of(env):
        flow = load_flow(trustfile, '.gabbro')
        flow.run()                              # records the trusted digest
        (work / 'raw.txt').write_text('version B, longer\n')
        trustfile.write_text(TRUSTFLOW % 2)     # a param edit: a rebuild
        flow = load_flow(trustfile, '.gabbro')
        ids  = SlurmSubmitExecutor(flow, trustfile,
                                   sbatch=str(stub / 'sbatch-run'),
                                   scancel=str(stub / 'scancel')).submit()
        check('the replaced trusted input is submitted once',
              sorted(ids) == ['t'], repr(ids))
        check('the worker ran the task on the new content',
              (work / 'out.txt').read_text() == 'version B, longer\n|2',
              repr((work / 'out.txt').read_text() if
                   (work / 'out.txt').exists() else None))
        flow = load_flow(trustfile, '.gabbro')
        stale = {t.name for t, need, _ in flow.plan() if need}
        check('the driver absorbs the record under its own key',
              stale == set(), repr(stale))
        from gabbro.flow import Cache
        probe = Cache(work / 'probe.db')
        check('the trusted fingerprint now carries the worker\'s digest',
              flow.cache.content_hash(str(work / 'raw.txt'), verify='trust')
              == probe.content_hash(str(work / 'raw.txt'), verify='hash'))
        again = SlurmSubmitExecutor(flow, trustfile,
                                    sbatch=str(stub / 'sbatch-run'),
                                    scancel=str(stub / 'scancel')).submit()
        check('a second gb run submits nothing', again == {}, repr(again))
        check('verify=hash agrees',
              not any(need for _, need, _ in flow.plan(verify='hash')))

    ## the reader of a file another task's stage writes through a
    ## parameter waits on the writer's job, one sbatch per task and
    ## in the array executor alike (issue #243).
    for kind, cls in (('submit', SlurmSubmitExecutor),
                      ('array', SlurmArrayExecutor)):
        work = root / f'side-{kind}'
        work.mkdir()
        os.chdir(work)
        stub = stub_bin(work)
        (work / 'pass.sh').write_text('#!/bin/sh\ncat "$@"\n')
        (work / 'pass.sh').chmod(0o755)
        (work / 'seed.txt').write_text('seed\n')
        (work / 'flow.py').write_text(SIDEFLOW)
        flow = load_flow(work / 'flow.py', '.gabbro')
        ids  = cls(flow, work / 'flow.py', sbatch=str(stub / 'sbatch'),
                   scancel=str(stub / 'scancel')).submit()
        got  = calls(stub, 'sbatch')
        loud = next((l for l in got if 'loud.sb' in l), '')
        check(f'{kind}: the reader of a side file waits on its writer',
              sorted(ids) == ['loud', 'quiet']
              and f'--dependency=afterok:{ids["quiet"]}' in loud,
              f'{ids} {got}')

    ## ---- the array executor ---------------------------------------

    work, flowfile = map_dir(root, 'array')
    stub = stub_bin(work)
    flow = load_flow(flowfile, '.gabbro')
    ex   = SlurmArrayExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                              scancel=str(stub / 'scancel'))
    ids  = ex.submit()
    got  = calls(stub, 'sbatch')
    check('a mapped group is one sbatch',
          len(got) == 3 and sorted(ids) ==
          ['lone', 'stack', 'w-0', 'w-1', 'w-2', 'w-3'],
          f'{len(got)} calls: {sorted(ids)}')
    base = ids['w-0'].split('_')[0]
    check('members share the array id, element-indexed',
          [ids[f'w-{i}'] for i in range(4)] ==
          [f'{base}_{i}' for i in range(4)], repr(ids))
    script = Path('.gabbro/slurm/w@0.sb').read_text()
    check('the array directive covers every element',
          '#SBATCH --array=0-3\n' in script, script)
    check('the script indexes the manifest by array task id',
          'SLURM_ARRAY_TASK_ID' in script and 'w@0.manifest' in script,
          script)
    check('the manifest lists the members in order',
          members('.gabbro/slurm/w@0.manifest') ==
          ['w-0', 'w-1', 'w-2', 'w-3'])
    check('array logs land per group, element-indexed',
          '/.gabbro/logs/w/%A_%a.out' in script and
          Path('.gabbro/logs/w').is_dir(), script)
    stack_line = next(l for l in got if 'stack.sb' in l)
    check('the stack waits on the array as a whole',
          f'--dependency=afterok:{base}' in stack_line and
          f'{base}_' not in stack_line, stack_line)
    lone_line = next(l for l in got if 'lone.sb' in l)
    check('the loner depends on nothing', '--dependency' not in lone_line,
          lone_line)

    ## a throttle rides the array directive.
    work, flowfile = map_dir(root, 'throttle')
    stub = stub_bin(work)
    flow = load_flow(flowfile, '.gabbro')
    SlurmArrayExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                       scancel=str(stub / 'scancel'),
                       throttle=2).submit()
    check('the throttle rides the array directive',
          '#SBATCH --array=0-3%2\n' in
          Path('.gabbro/slurm/w@0.sb').read_text())

    ## a group larger than the site's MaxArraySize chunks; the cap is
    ## read from scontrol show config, 1000 where there is no scontrol.
    work, flowfile = map_dir(root, 'chunk')
    stub = stub_bin(work)
    (stub / 'max_array').write_text('3\n')
    flow = load_flow(flowfile, '.gabbro')
    ex   = SlurmArrayExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                              scancel=str(stub / 'scancel'),
                              scontrol=str(stub / 'scontrol'))
    check('MaxArraySize is read from scontrol', ex.max_array == 3,
          repr(ex.max_array))
    check('without scontrol the cap falls back to 1000',
          SlurmArrayExecutor(flow, flowfile, sbatch=str(stub / 'sbatch'),
                             scancel=str(stub / 'scancel'),
                             scontrol=str(stub / 'no-such-scontrol')
                             ).max_array == 1000)
    ids  = ex.submit()
    m0 = members('.gabbro/slurm/w@0.manifest')
    m1 = members('.gabbro/slurm/w@1.manifest')
    check('a wide group chunks below MaxArraySize',
          m0 == ['w-0', 'w-1', 'w-2'] and m1 == ['w-3'],
          f'{m0} {m1}')
    b0 = ids['w-0'].split('_')[0]
    b1 = ids['w-3'].split('_')[0]
    stack_line = next(l for l in calls(stub, 'sbatch') if 'stack.sb' in l)
    check('the stack waits on every chunk',
          f':{b0}' in stack_line and f':{b1}' in stack_line, stack_line)

    ## resume: completed elements leave the array, which renumbers.
    work, flowfile = map_dir(root, 'arresume')
    stub = stub_bin(work)
    load_flow(flowfile, '.gabbro')
    for name in ('w-1', 'w-3'):
        worker(flowfile, '.gabbro', name)
    flow = load_flow(flowfile, '.gabbro')
    ids  = ex = SlurmArrayExecutor(flow, flowfile,
                                   sbatch=str(stub / 'sbatch'),
                                   scancel=str(stub / 'scancel')).submit()
    check('resume submits only the missing elements',
          sorted(ids) == ['lone', 'stack', 'w-0', 'w-2'], repr(sorted(ids)))
    check('the resumed array renumbers densely',
          members('.gabbro/slurm/w@0.manifest') ==
          ['w-0', 'w-2'] and '#SBATCH --array=0-1\n' in
          Path('.gabbro/slurm/w@0.sb').read_text())

    ## the worker's temp record carries its pid (review 2026-09-26,
    ## E23): two workers with one key must never share a temp name.
    work, flowfile = fresh(root, 'tmpname')
    load_flow(flowfile, '.gabbro')
    from gabbro.flow import slurm as slurm_mod
    moved = []
    real_replace = slurm_mod.os.replace

    def spy_replace(src, dst):
        moved.append(Path(src).name)
        return real_replace(src, dst)

    slurm_mod.os.replace = spy_replace
    try:
        worker(flowfile, '.gabbro', 'a')
    finally:
        slurm_mod.os.replace = real_replace
    check('the worker\'s temp record name carries the pid',
          len(moved) == 1 and moved[0].startswith('.')
          and moved[0].endswith(f'.{os.getpid()}.tmp'), repr(moved))
    check('the record lands under its key',
          len(list(Path('.gabbro/pending').glob('*.json'))) == 1
          and not list(Path('.gabbro/pending').glob('.*.tmp')))

    ## gb plan writes into the work directory and nowhere else (review
    ## 2026-09-26, E19, as ruled): it absorbs the pending records and
    ## inserts fingerprint rows there, and the flow directory outside
    ## it is byte for byte what it was, under .gabbro and --workdir.
    env = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    for wd in ('.gabbro', 'cachedir'):
        work, flowfile = fresh(root, f'planwrites{wd}')
        load_flow(flowfile, wd)
        for name in ('a', 'b', 'c', 'd'):
            worker(flowfile, wd, name)
        before = tree_state(work, wd)
        p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli',
                            'plan', '--workdir', wd], cwd=work, env=env,
                           capture_output=True, text=True)
        check(f'gb plan --workdir {wd} absorbs the pending records',
              p.returncode == 0 and '0 of 4 task(s) would run' in p.stdout
              and not list((work / wd / 'pending').glob('*.json')),
              p.stdout + p.stderr)
        after = tree_state(work, wd)
        check(f'gb plan writes nothing outside {wd}', after == before,
              repr(sorted(k for k in set(before) | set(after)
                          if before.get(k) != after.get(k))))

    ## the module entry point, as a job script would call it.
    work, flowfile = fresh(root, 'entry')
    load_flow(flowfile, '.gabbro')
    env = {**os.environ,
           'PYTHONPATH': str(HERE.parent.parent / 'python')}
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.slurm',
                        '--worker', '--flow', str(flowfile),
                        '--workdir', '.gabbro', '--task', 'a'],
                       capture_output=True, env=env, cwd=work)
    check('the module entry runs a task', p.returncode == 0,
          p.stderr.decode())
    check('and drops its pending record',
          len(list(Path('.gabbro/pending').glob('*.json'))) == 1)

    ## a failing task leaves nothing plausible behind: no output, no
    ## sidecar, no completion record.
    work = root / 'failing'
    work.mkdir()
    os.chdir(work)
    failfile = work / 'flow.py'
    failfile.write_text(FAILFILE)
    load_flow(failfile, '.gabbro')
    try:
        worker(failfile, '.gabbro', 'x')
        check('a failing task raises out of the worker', False, 'no error')
    except Exception:
        check('a failing task raises out of the worker', True)
    check('a failing task leaves no output behind',
          not Path('x.rsf').exists())
    check('a failing task leaves no pending record',
          not list(Path('.gabbro/pending').glob('*.json')))

    ## a job whose task has an input missing when it starts (issue
    ## #295): the worker takes the key parts before the task runs, and
    ## the read of the missing file ended the job in a traceback in
    ## its log. it ends in one line, the engine's sentence for a task
    ## that ran with an input missing before and after it, at the exit
    ## status of a failed task, with no output and no record; a task
    ## whose input is there once it has run is recorded with the key
    ## taken then, as in a local run.
    work = root / 'input-gone'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    env  = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    gonefile = work / 'flow.py'
    gonefile.write_text(GONEFLOW)
    (work / 'extra.txt').write_text('extra')
    (work / 'late.txt').write_text('late')
    flow = load_flow(gonefile, '.gabbro')
    ids  = SlurmSubmitExecutor(flow, gonefile, sbatch=str(stub / 'sbatch'),
                               scancel=str(stub / 'scancel')).submit()
    check('the flow with an input a task removes submits three jobs',
          sorted(ids) == ['first', 'mender', 'reader'], repr(ids))

    def gone_job(name):
        return subprocess.run(['sh', f'.gabbro/slurm/{name}.sb'], cwd=work,
                              env=env, capture_output=True, text=True)

    def gone_recs():
        return sorted(json.loads(q.read_text())['task']
                      for q in Path('.gabbro/pending').glob('*.json'))

    ## the job of a task that fails, for its exit status
    failed = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.slurm',
                             '--worker', '--flow', str(failfile),
                             '--workdir', '.gabbro', '--task', 'x'],
                            cwd=failfile.parent, env=env,
                            capture_output=True, text=True)
    p = gone_job('first')
    check('the job that removes the input runs',
          p.returncode == 0 and not Path('extra.txt').exists()
          and gone_recs() == ['first'], p.stderr)
    p = gone_job('reader')
    check('a job whose input is missing before and after its task ends '
          'in one line, the engine\'s sentence naming the task and the '
          'input',
          p.stderr == 'error: task reader: input extra.txt was missing '
                      'before the task ran and is missing after it, so '
                      'nothing is recorded and its output read.txt is '
                      'removed; put the file in place, or take it out of '
                      'inputs= if the task does not read it\n',
          p.stderr)
    check('at the exit status of a job whose task failed',
          failed.returncode == 1 and 'injected failure' in failed.stderr
          and p.returncode == failed.returncode,
          f'{p.returncode} and {failed.returncode}: {failed.stderr}')
    check('and it leaves no output, no sidecar and no record',
          not Path('read.txt').exists()
          and not Path('read.txt.prov.json').exists()
          and gone_recs() == ['first'], repr(gone_recs()))
    (work / 'extra.txt').write_text('extra')
    p = gone_job('reader')
    check('[control] the same job with the input in place is recorded',
          p.returncode == 0 and p.stderr == ''
          and gone_recs() == ['first', 'reader'], p.stderr)
    (work / 'late.txt').unlink()
    p = gone_job('mender')
    check('a job whose input appears while its task runs is recorded',
          p.returncode == 0 and p.stderr == ''
          and Path('mended.txt.prov.json').exists()
          and gone_recs() == ['first', 'mender', 'reader'], p.stderr)
    flow = load_flow(gonefile, '.gabbro')
    need = sorted(t.name for t, n, _ in flow.plan() if n)
    check('and the driver takes its record: nothing is left to run',
          need == [] and gone_recs() == [], f'{need} {gone_recs()}')

    ## a job whose action runs code that is not the text of its file
    ## (issue #338): a helper the flow file loads with a loader of its
    ## own is read through python's bytecode cache, and one rewritten
    ## at its own size within a second keeps its old code there, in a
    ## new process too. the driver says so in its plan and records
    ## nothing for such a task; the worker recorded it under the new
    ## text's key, with a sidecar, and a later gb that read no stale
    ## cache called the old code's output up to date. the job runs
    ## the task, writes no record and no sidecar, removes the sidecar
    ## of the result it replaced, and says why in its log.
    work = root / 'old-code'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    env  = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    env.pop('PYTHONDONTWRITEBYTECODE', None)
    codefile = work / 'flow.py'
    codefile.write_text(BYPATHFLOW)
    mod = work / 'steps.py'
    sec = (int(os.stat(work).st_mtime) - 5) * 10**9
    mod.write_text(ACT_TPL % 1)
    os.utime(mod, ns=(sec, sec))

    def code_job():
        flow = load_flow(codefile, '.gabbro')
        why  = {t.name: r for t, need, r in flow.plan() if need}
        ids  = SlurmSubmitExecutor(flow, codefile,
                                   sbatch=str(stub / 'sbatch'),
                                   scancel=str(stub / 'scancel')).submit()
        p    = None
        if 't1' in ids:
            p = subprocess.run(['sh', '.gabbro/slurm/t1.sb'], cwd=work,
                               env=env, capture_output=True, text=True)
        return why, p

    def code_recs():
        return [q.name for q in Path('.gabbro/pending').glob('*.json')]

    ## a python that imports the helper leaves its bytecode behind, as
    ## a session or a test that used it does
    subprocess.run([sys.executable, '-c', 'import steps'], cwd=work, env=env)
    why, p = code_job()
    check('[control] the job of code that is its text is recorded',
          p is not None and p.returncode == 0 and p.stderr == ''
          and Path('out.txt').read_text() == 'algorithm v1'
          and len(code_recs()) == 1 and Path('out.txt.prov.json').exists(),
          f'{why} {p and p.stderr}')
    mod.write_text(ACT_TPL % 2)
    os.utime(mod, ns=(sec + 5 * 10**8, sec + 5 * 10**8))
    subprocess.run([sys.executable, '-B', '-c',
                    'import steps; steps.action([], "probe.txt", {})'],
                   cwd=work, env=env)
    check('[control] python takes the bytecode cache of the rewritten '
          'helper for current',
          Path('probe.txt').exists()
          and Path('probe.txt').read_text() == 'algorithm v1')
    said = ("the action's code is not the text of its file: steps.py "
            "(action); the task runs and nothing is recorded for it, so "
            "load the file again (under python -B if a bytecode cache "
            "holds its old code)")
    why, p = code_job()
    check('[control] the driver plans the task of the old code as one '
          'it is unsure of',
          why.get('t1') == said, repr(why))
    check('the job of an action whose code is not its text runs the '
          'task and says in its log that nothing is recorded',
          p is not None and p.returncode == 0
          and Path('out.txt').read_text() == 'algorithm v1'
          and p.stderr == f'task t1: {said}\n', p and p.stderr)
    check('it writes no record and no sidecar, and the sidecar of the '
          'result it replaced is removed',
          code_recs() == [] and not Path('out.txt.prov.json').exists(),
          f'{code_recs()} {Path("out.txt.prov.json").exists()}')
    ## gb after the cache is gone: the text is the code again
    shutil.rmtree(work / '__pycache__', ignore_errors=True)
    why, p = code_job()
    check('a later gb that reads no stale cache rebuilds the task, and '
          'its job runs the new code and is recorded',
          't1' in why and why['t1'] != said and p is not None
          and p.returncode == 0 and p.stderr == ''
          and Path('out.txt').read_text() == 'algorithm v2'
          and len(code_recs()) == 1 and Path('out.txt.prov.json').exists(),
          f'{why} {p and p.stderr} {Path("out.txt").read_text()!r}')
    why, p = code_job()
    check('and nothing is left to run', why == {} and p is None, repr(why))

    ## the first real cluster run found this: filesystems like the
    ## scratch Lustre hand out device and inode numbers past 2^63,
    ## and sqlite integers are signed 64-bit, so the fingerprint
    ## insert overflowed inside the worker. the values must wrap
    ## through two's complement, losslessly, both when stored and
    ## when compared.
    from gabbro.flow import Cache
    from gabbro.flow import cache as cache_mod

    class u64_stat_shim:
        def __getattr__(self, k):
            return getattr(os, k)

        @staticmethod
        def stat(p):
            st = os.stat(p)
            s  = types.SimpleNamespace(st_size=st.st_size,
                                       st_mtime_ns=st.st_mtime_ns)
            s.st_dev = (1 << 63) + 5
            s.st_ino = (1 << 64) - 3
            return s

    work = root / 'bigino'
    work.mkdir()
    data = work / 'x.dat'
    data.write_text('binary')
    cache = Cache(work / 'cache.db')
    saved = cache_mod.os
    cache_mod.os = u64_stat_shim()
    try:
        d1 = cache.content_hash(str(data))
        check('u64 dev and inode numbers do not overflow the cache',
              isinstance(d1, str) and len(d1) == 32, repr(d1))
        row = cache.conn.execute(
            'SELECT dev, inode FROM fingerprint WHERE path=?',
            (str(data),)).fetchone()
        check('the fingerprint stores them wrapped, losslessly',
              row == ((1 << 63) + 5 - (1 << 64), (1 << 64) - 3 - (1 << 64)),
              repr(row))
        cache.forget()
        check('the wrapped fingerprint still matches on reread',
              cache.content_hash(str(data)) == d1)
    except OverflowError as exc:
        check('u64 dev and inode numbers do not overflow the cache',
              False, str(exc))
    finally:
        cache_mod.os = saved
        cache.close()

    ## the job manifest carries the planned inputs (review 2026-09-26,
    ## E25): the worker reloads the flow on the node, where f.fetch
    ## globs again, and a raw file that appeared since gb run shifts
    ## every f.map element onto another input. the job refuses,
    ## naming the task and the first differing path, and writes
    ## nothing; an unchanged glob runs as planned.
    work = root / 'reglob'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    env  = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    (work / 'pass.sh').write_text('#!/bin/sh\ncat "$@"\n')
    (work / 'pass.sh').chmod(0o755)
    (work / 'raw').mkdir()
    for n in 'bcd':
        (work / 'raw' / f'{n}.txt').write_text(f'shot {n}\n')
    (work / 'flow.py').write_text(GLOBFLOW)
    flow = load_flow(work / 'flow.py', '.gabbro')
    ids  = SlurmArrayExecutor(flow, work / 'flow.py',
                              sbatch=str(stub / 'sbatch'),
                              scancel=str(stub / 'scancel')).submit()
    check('the glob flow submits an array and a job',
          sorted(ids) == ['all', 'cp-0', 'cp-1', 'cp-2'], repr(ids))
    try:
        rows = [json.loads(l) for l in
                Path('.gabbro/slurm/cp@0.manifest').read_text().splitlines()]
        one  = json.loads(Path('.gabbro/slurm/all.manifest').read_text())
    except (OSError, ValueError) as exc:
        rows, one = [], {'error': str(exc)}
    check('the array manifest carries each element\'s planned inputs',
          rows == [{'task': f'cp-{i}', 'inputs': [f'raw/{n}.txt']}
                   for i, n in enumerate('bcd')], repr(rows))
    check('a plain job carries a manifest of its own',
          one == {'task': 'all',
                  'inputs': ['raw/b.txt', 'raw/c.txt', 'raw/d.txt']},
          repr(one))

    def job(script, index=None):
        e = dict(env)
        if index is not None:
            e['SLURM_ARRAY_TASK_ID'] = str(index)
        return subprocess.run(['sh', script], cwd=work, env=e,
                              capture_output=True, text=True)

    def pending():
        return sorted(Path('.gabbro/pending').glob('*.json'))

    p = job('.gabbro/slurm/cp@0.sb', 0)
    check('an element whose glob is unchanged runs as planned',
          p.returncode == 0 and Path('out/0.txt').exists()
          and Path('out/0.txt').read_text() == 'shot b\n', p.stderr)
    check('and records its completion', len(pending()) == 1,
          repr(pending()))
    (work / 'raw' / 'a.txt').write_text('shot a\n')    # sorts first
    p = job('.gabbro/slurm/cp@0.sb', 1)
    check('an element whose reloaded input moved is refused',
          p.returncode != 0 and 'task cp-1' in p.stderr
          and 'raw/b.txt' in p.stderr and 'raw/c.txt' in p.stderr,
          p.stderr)
    check('the refused element writes no output',
          not Path('out/1.txt').exists())
    p = job('.gabbro/slurm/all.sb')
    check('a plain job whose glob grew is refused, naming the new path',
          p.returncode != 0 and 'task all' in p.stderr
          and 'raw/a.txt' in p.stderr, p.stderr)
    check('the refused job writes no output', not Path('all.txt').exists())
    check('a refused job leaves no pending record', len(pending()) == 1,
          repr(pending()))
    flow  = load_flow(work / 'flow.py', '.gabbro')
    stale = {t.name for t, need, _ in flow.plan() if need}
    check('the next plan takes the grown glob afresh, the element '
          'completed before it grew included',
          stale == {'cp-0', 'cp-1', 'cp-2', 'cp-3', 'all'}, repr(stale))

    ## ---- the srun executor ----------------------------------------
    ## the driver inside an allocation, one srun step per task, the
    ## driving thread recording (PLAN sect. 6.5). the stub srun hands
    ## each step a step id and runs it locally.
    from gabbro.flow.slurm import SrunExecutor, allocation_cpus

    work, flowfile = fresh(root, 'srun')
    stub = stub_bin(work)
    flow = load_flow(flowfile, '.gabbro')
    outside = {k: v for k, v in os.environ.items()
               if not k.startswith('SLURM_')}
    with env_of(outside):
        try:
            SrunExecutor(flow, flowfile, srun=str(stub / 'srun'))
            check('srun outside an allocation is refused', False, 'no error')
        except SlurmError:
            check('srun outside an allocation is refused', True)
    inside = {**outside, 'SLURM_JOB_ID': '4242',
              'SLURM_JOB_CPUS_PER_NODE': '8(x2),4'}
    with env_of(inside):
        check('the budget is the allocation cpus', allocation_cpus() == 20,
              repr(allocation_cpus()))
        ex = SrunExecutor(flow, flowfile, srun=str(stub / 'srun'))
        check('the executor defaults to that budget', ex.jobs == 20, ex.jobs)
        ran = flow.run(executor=ex, jobs=ex.jobs)
    check('every task ran as a step', ran == 4, f'ran {ran}')
    got    = calls(stub, 'srun')
    line_a = next((l for l in got if '--task a' in l), '')
    line_b = next((l for l in got if '--task b' in l), '')
    line_c = next((l for l in got if '--task c' in l), '')
    for want in ('--exclusive', '-n1', '-N1', '-c4', '--job-name=gb:b'):
        check(f'step b carries {want}', f' {want} ' in f' {line_b} ', line_b)
    check('step a takes one cpu', ' -c1 ' in f' {line_a} ', line_a)
    check('step c asks for its gpus', ' --gpus=2 ' in f' {line_c} ', line_c)
    ## a step's line names its flow under the temp folder, whose path may
    ## hold any word, so a flag it must not carry is looked for past it
    bare_a, bare_b = (s.replace(str(root), '') for s in (line_a, line_b))
    check('step a asks for no gpus', '--gpus' not in bare_a, line_a)
    check('a step never carries batch-only resources',
          '--mem' not in bare_b and '--partition' not in bare_b, line_b)
    check('the step runs the step mode on its task',
          ' --step ' in f' {line_b} ' and '--worker' not in bare_b, line_b)
    check('the step is told its cpus', ' --cpus 4' in f' {line_b} ', line_b)
    prov = json.loads(Path('b.rsf.prov.json').read_text())
    check('the sidecar carries the step id',
          re.fullmatch(r'4242\.\d+', prov.get('slurm_job', '')) is not None,
          repr(prov.get('slurm_job')))
    check('the sidecar carries the step host',
          prov.get('host') == socket.gethostname(), repr(prov.get('host')))
    check('step logs land under .gabbro/logs/<task>/',
          list(Path('.gabbro/logs/b').glob('4242.*.out')) != [],
          repr(list(Path('.gabbro/logs').rglob('*'))))
    jobs = json.loads(Path('.gabbro/slurm_jobs.json').read_text())['jobs']
    check('steps are recorded per task',
          sorted(jobs) == ['a', 'b', 'c', 'd'] and
          jobs['b'] == prov['slurm_job'], repr(jobs))
    flow = load_flow(flowfile, '.gabbro')
    with env_of(inside):
        ex = SrunExecutor(flow, flowfile, srun=str(stub / 'srun'), jobs=2)
        check('an explicit budget wins', ex.jobs == 2)
        check('a second pass is a no-op',
              flow.run(executor=ex, jobs=ex.jobs) == 0)

    ## an all-budget task (ADR 0020): the step asks for the whole
    ## budget and tells the step process, and a streamed output's
    ## digest comes back on the step's last line (ADR 0019) for the
    ## driver to record.
    work = root / 'srunall'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    (work / 'pass.sh').write_text('#!/bin/sh\ncat "$@"\n')
    (work / 'pass.sh').chmod(0o755)
    (work / 'seed.txt').write_text('the bytes of a packed output\n')
    allfile = work / 'flow.py'
    allfile.write_text(STREAMFLOW + ALLTASK)
    flow = load_flow(allfile, '.gabbro')
    with env_of({**inside, 'OPENBLAS_NUM_THREADS': '64'}):
        ex  = SrunExecutor(flow, allfile, srun=str(stub / 'srun'), jobs=6)
        ran = flow.run(executor=ex, jobs=ex.jobs)
    check('the all-budget flow ran as steps', ran == 2, f'ran {ran}')
    got      = calls(stub, 'srun')
    line_all = next((l for l in got if '--task wide' in l), '')
    check('an all-budget step asks for the whole budget',
          ' -c6 ' in f' {line_all} ' and ' --cpus 6' in f' {line_all} ',
          line_all)
    check('the all-budget step ran its tool on the budget, its BLAS on one',
          (work / 'wide.txt').read_text() == '6 1',
          (work / 'wide.txt').read_text())
    from gabbro.flow import Cache
    probe = Cache(work / 'probe.db')
    prov  = json.loads(Path('copy.txt.prov.json').read_text())
    check('the driver records the digest the step streamed',
          prov['output_hash'] ==
          probe.file_digest(str(work / 'copy.txt'), verify='hash'),
          repr(prov.get('output_hash')))
    log = next(Path('.gabbro/logs/copy').glob('4242.*.out')).read_text()
    check('the step printed the digest it streamed',
          f'gb-step hash={prov["output_hash"]}' in log, log)
    flow = load_flow(allfile, '.gabbro')
    with env_of(inside):
        ex = SrunExecutor(flow, allfile, srun=str(stub / 'srun'), jobs=6)
        check('the streamed step result reads as up to date',
              flow.run(executor=ex, jobs=ex.jobs) == 0)

    ## and under sbatch an all-budget task is an exclusive node.
    work = root / 'sbatchall'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    (work / 'pass.sh').write_text('#!/bin/sh\ncat "$@"\n')
    (work / 'pass.sh').chmod(0o755)
    (work / 'seed.txt').write_text('x\n')
    (work / 'flow.py').write_text(STREAMFLOW + ALLTASK)
    flow = load_flow(work / 'flow.py', '.gabbro')
    SlurmSubmitExecutor(flow, work / 'flow.py',
                        sbatch=str(stub / 'sbatch'),
                        scancel=str(stub / 'scancel')).submit()
    script_w = Path('.gabbro/slurm/wide.sb').read_text()
    check('an all-budget job asks for an exclusive node',
          '#SBATCH --exclusive\n' in script_w and
          '--cpus-per-task' not in script_w.replace(str(root), ''), script_w)
    script_c = Path('.gabbro/slurm/copy.sb').read_text()
    check('an ordinary job still asks for its cpus',
          '#SBATCH --cpus-per-task=1\n' in script_c, script_c)

    ## a failing step: the error names the step and carries its
    ## stderr, and nothing plausible is left behind.
    work = root / 'srunfail'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    failfile = work / 'flow.py'
    failfile.write_text(FAILFILE)
    flow = load_flow(failfile, '.gabbro')
    with env_of(inside):
        ex = SrunExecutor(flow, failfile, srun=str(stub / 'srun'))
        try:
            flow.run(executor=ex, jobs=ex.jobs)
            check('a failing step raises', False, 'no error')
        except ProcError as exc:
            check('a failing step raises', True)
            check('the error carries the step stderr',
                  'injected failure' in str(exc), str(exc))
    check('a failing step leaves no output behind',
          not Path('x.rsf').exists() and not Path('x.rsf.prov.json').exists())

    ## [control] the same missing input under srun (issue #295): the
    ## step takes no key, the driver does once the step has finished
    ## (Flow._record), and the run ends in the same sentence.
    work = root / 'srun-input-gone'
    work.mkdir()
    os.chdir(work)
    stub = stub_bin(work)
    (work / 'flow.py').write_text(GONEFLOW)
    (work / 'extra.txt').write_text('extra')
    (work / 'late.txt').write_text('late')
    flow = load_flow(work / 'flow.py', '.gabbro')
    with env_of(inside):
        ex = SrunExecutor(flow, work / 'flow.py', srun=str(stub / 'srun'),
                          jobs=1)
        try:
            flow.run(executor=ex, jobs=ex.jobs)
            err = None
        except Exception as exc:                              # noqa: BLE001
            err = exc
    check('[control] a step whose input is missing before and after it '
          'fails in the same sentence',
          str(err).startswith('task reader: input extra.txt was missing '
                              'before the task ran and is missing after it')
          and not Path('read.txt').exists()
          and 'reader' in flow.failures(),
          f'{type(err).__name__}: {err}')

    ## ---- gb status, gb cancel, gb resources suggest ---------------
    ## the reporting surface over a submitted flow. the cache is the
    ## truth about results, squeue the live queue, sacct the history
    ## and the peak rss it scrapes into the sidecars; either slurm
    ## source may be missing (no accounting on a site) and status
    ## still answers from what is left.
    from gabbro.flow import cli as flow_cli
    from gabbro.flow.slurm import suggest_mem, suggest_time

    def gb(*argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                rc = flow_cli.main(list(argv))
            except SystemExit as exc:
                rc = exc.code
        return rc, out.getvalue()

    def line_of(text, name):
        return next((l for l in text.splitlines()
                     if re.match(rf'\S+\s+{re.escape(name)}\s', l)), '')

    work, flowfile = map_dir(root, 'status')
    stub = stub_bin(work)
    with env_of({**os.environ,
                 'PATH': f'{stub}:{os.environ.get("PATH", "")}'}):
        flow = load_flow(flowfile, '.gabbro')
        ids  = SlurmArrayExecutor(flow, flowfile,
                                  sbatch=str(stub / 'sbatch'),
                                  scancel=str(stub / 'scancel')).submit()
        base, sid, lid = ids['w-0'].split('_')[0], ids['stack'], ids['lone']
        ## the elements ran and dropped records; the stack failed;
        ## the loner waits in the queue.
        for i in range(4):
            with env_of({**os.environ, 'SLURM_ARRAY_JOB_ID': base,
                         'SLURM_ARRAY_TASK_ID': str(i)}):
                worker(flowfile, '.gabbro', f'w-{i}')
        rss  = ['1144K', '2048K', '5G', '512K']
        rows = []
        for i in range(4):
            rows.append(f'{base}_{i}|COMPLETED|0:0|00:00:01||n1')
            rows.append(f'{base}_{i}.batch|COMPLETED|0:0|00:00:01|{rss[i]}|n1')
            rows.append(f'{base}_{i}.extern|COMPLETED|0:0|00:00:01||n1')
        rows.append(f'{sid}|FAILED|1:0|00:00:00||n2')
        rows.append(f'{sid}.batch|FAILED|1:0|00:00:00|900K|n2')
        (stub / 'sacct.out').write_text('\n'.join(rows) + '\n')
        (stub / 'squeue.out').write_text(f'{lid}|PENDING|0:00|(Priority)\n')

        rc, out = gb('status')
        check('status exits 0', rc == 0, out)
        for i in range(4):
            check(f'status shows w-{i} done',
                  line_of(out, f'w-{i}').startswith('done'), out)
        check('status shows the failed stack with its exit code',
              line_of(out, 'stack').startswith('failed') and
              '1:0' in line_of(out, 'stack'), out)
        check('status shows the queued loner with its reason',
              line_of(out, 'lone').startswith('pending') and
              'Priority' in line_of(out, 'lone'), out)

        ## neither USER nor LOGNAME set (a cron job, a bare container):
        ## the queue is read for the process's own user, from its
        ## passwd entry, never for an empty name.
        import pwd
        me = pwd.getpwuid(os.getuid()).pw_name
        with env_of({k: v for k, v in os.environ.items()
                     if k not in ('USER', 'LOGNAME')}):
            rc, bare = gb('status')
        asked = calls(stub, 'squeue')[-1] if calls(stub, 'squeue') else ''
        check('without USER or LOGNAME squeue is asked for the process\'s '
              'user', f' -u {me} ' in f' {asked} ', asked)
        check('and the queued loner still reads pending',
              line_of(bare, 'lone').startswith('pending'), bare)
        check('status shows where an element ran',
              'n1' in line_of(out, 'w-0'), out)
        check('status sums it up', '4 done, 1 pending, 1 failed' in out, out)
        check('status reports each result',
              'shots: 4 of 4 up to date' in out, out)
        check('status scrapes peak rss into the sidecars',
              json.loads(Path('w-s02.rsf.prov.json').read_text()
                         ).get('max_rss_mb') == 5120.0 and
              json.loads(Path('w-s00.rsf.prov.json').read_text()
                         ).get('max_rss_mb') == 1.12,
              repr([json.loads(Path(f'w-s0{i}.rsf.prov.json').read_text()
                               ).get('max_rss_mb') for i in range(4)]))
        check('a failed task gets no sidecar to amend',
              not Path('stack.rsf.prov.json').exists())
        check('sidecars are amended by rename, no temp left beside them',
              not list(Path('.').glob('*.prov.json.*.tmp')))

        rc, out = gb('status', '--json')
        try:
            rows = {r['task']: r for r in json.loads(out)}
            check('status --json is one row per task',
                  sorted(rows) == ['lone', 'stack', 'w-0', 'w-1', 'w-2',
                                   'w-3'] and
                  rows['w-2']['max_rss_mb'] == 5120.0 and
                  rows['stack']['state'] == 'failed' and
                  rows['lone']['jobid'] == lid, out)
        except (ValueError, KeyError, TypeError) as exc:
            check('status --json is one row per task', False,
                  f'{exc}: {out}')

        ## a dependent whose producer died sits in the queue forever
        ## on a site without kill_invalid_depend: status names it.
        (stub / 'squeue.out').write_text(
            f'{lid}|PENDING|0:00|(DependencyNeverSatisfied)\n')
        rc, out = gb('status')
        check('a never-satisfiable dependency is reported as failed',
              line_of(out, 'lone').startswith('failed') and
              'DependencyNeverSatisfied' in line_of(out, 'lone'), out)
        (stub / 'squeue.out').write_text(f'{lid}|PENDING|0:00|(Priority)\n')

        ## no accounting: the cache still knows what completed, the
        ## queue still knows what waits, and the rest is unknown.
        (stub / 'sacct.fail').write_text('')
        rc, out = gb('status')
        check('status survives a site without sacct', rc == 0, out)
        check('without sacct the cache still says done',
              line_of(out, 'w-1').startswith('done'), out)
        check('without sacct a vanished job is unknown, not failed',
              line_of(out, 'stack').startswith('unknown'), out)
        check('without sacct the queue still says pending',
              line_of(out, 'lone').startswith('pending'), out)
        (stub / 'squeue.fail').write_text('')
        rc, out = gb('status')
        check('status survives without squeue either', rc == 0 and
              line_of(out, 'lone').startswith('unknown'), out)
        (stub / 'sacct.fail').unlink()
        (stub / 'squeue.fail').unlink()

        ## jobs that have all ended: nothing is cancelled, with or
        ## without targets, and the count says so (issue #236).
        (stub / 'squeue.out').write_text('')
        (stub / 'sacct.out').write_text(
            (stub / 'sacct.out').read_text()
            + f'{lid}|COMPLETED|0:0|00:00:01||n1\n')
        for argv in ((), ('--targets', 'w-1')):
            rc, out = gb('cancel', *argv)
            check(f'cancel{"".join(" " + a for a in argv)} of ended jobs cancels none',
                  rc == 0 and not calls(stub, 'scancel') and
                  out.startswith('nothing to cancel; every job has ended')
                  and 'cancelled' not in out, out)

        ## cancel one element: its job and everything downstream of
        ## it go, the unrelated loner stays. the element runs and the
        ## two behind it wait, so the queue holds all three.
        (stub / 'squeue.out').write_text(
            f'{base}_1|RUNNING|0:10|n1\n'
            f'{sid}|PENDING|0:00|(Dependency)\n'
            f'{lid}|PENDING|0:00|(Priority)\n')
        rc, out = gb('cancel', '--targets', 'w-1')
        got = calls(stub, 'scancel')
        check('cancel --targets exits 0', rc == 0, out)
        check('cancelling an element cancels exactly that element',
              f'{base}_1' in got and base not in got, repr(got))
        check('and reaps its dependents', sid in got, repr(got))
        check('but not the unrelated loner', lid not in got, repr(got))
        rc, out = gb('cancel', '--targets', 'nope')
        check('cancelling an unknown target is an error', rc == 2)
        (stub / 'scancel.calls').unlink()
        rc, out = gb('cancel')
        got = calls(stub, 'scancel')
        check('a bare cancel cancels every submission, arrays whole',
              sorted(got) == sorted([base, sid, lid]), repr(got))
        check('cancel says what it did',
              f'{len(got)} job(s)' in out, out)
        ## one live job of three: one is counted, and the ended two
        ## are named as such.
        (stub / 'scancel.calls').unlink()
        (stub / 'squeue.out').write_text(f'{lid}|PENDING|0:00|(Priority)\n')
        rc, out = gb('cancel')
        check('cancel counts only the jobs the queue held',
              calls(stub, 'scancel') == [lid] and
              f'cancelled 1 job(s): {lid}\n' in out and
              f'already ended, not cancelled: {base} {sid}' in out,
              repr(calls(stub, 'scancel')) + out)

        ## suggestions from the scraped peaks: the widest element
        ## sets the group's memory, the longest its time.
        rc, out = gb('resources', 'suggest')
        check('resources suggest exits 0', rc == 0, out)
        unit  = lambda name: next((l for l in out.splitlines()
                                   if l.startswith(f'{name} ')), '')
        check('the group suggests from its widest element',
              '7G' in unit('w') and '00:05:00' in unit('w'), out)
        check('a unit without a run says so',
              'no data' in unit('stack'), out)
    check('suggested memory rounds up with headroom',
          (suggest_mem(3000), suggest_mem(10), suggest_mem(5120)) ==
          ('3776M', '64M', '7G'),
          repr((suggest_mem(3000), suggest_mem(10), suggest_mem(5120))))
    check('suggested time rounds up to minutes with headroom',
          (suggest_time(100), suggest_time(400), suggest_time(3700)) ==
          ('00:05:00', '00:10:00', '01:33:00'),
          repr((suggest_time(100), suggest_time(400), suggest_time(3700))))

    ## a cancelled array's elements come back from sacct as one
    ## compressed row, 66_[0,2-3%2]: its index list, ranges and
    ## %throttle are expanded into the elements, which then read as
    ## the failures they are, not unknown.
    from gabbro.flow.slurm import expand_ids
    check('a compressed array row expands into its elements',
          expand_ids('66_[0,2-3%2]') == ['66_0', '66_2', '66_3']
          and expand_ids('7_[4]') == ['7_4']
          and expand_ids('7_[1-5:2]') == ['7_1', '7_3', '7_5']
          and expand_ids('66_3') == ['66_3'] and expand_ids('81') == ['81'],
          repr([expand_ids(j) for j in ('66_[0,2-3%2]', '7_[4]',
                                        '7_[1-5:2]')]))
    work, flowfile = map_dir(root, 'compressed')
    stub = stub_bin(work)
    with env_of({**os.environ,
                 'PATH': f'{stub}:{os.environ.get("PATH", "")}'}):
        flow = load_flow(flowfile, '.gabbro')
        ids  = SlurmArrayExecutor(flow, flowfile,
                                  sbatch=str(stub / 'sbatch'),
                                  scancel=str(stub / 'scancel')).submit()
        base = ids['w-0'].split('_')[0]
        (stub / 'sacct.out').write_text(
            f'{base}_[0,2-3%2]|CANCELLED by 1000|0:0|00:00:00||None '
            f'assigned\n'
            f'{base}_1|CANCELLED by 1000|0:0|00:00:04||n1\n')
        rc, out = gb('status')
        for i in range(4):
            check(f'the compressed row\'s element w-{i} reads failed',
                  line_of(out, f'w-{i}').startswith('failed')
                  and 'cancelled' in line_of(out, f'w-{i}'), out)

    print(f'slurm: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
