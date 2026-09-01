#!/usr/bin/env python3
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
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow.cli import load_flow            # noqa: E402
from gabbro.flow.slurm import (SlurmError, SlurmSubmitExecutor,  # noqa: E402
                               worker)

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
                                   account='2506251314')))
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

SCANCEL_STUB = '''#!/bin/sh
echo "$@" >> "$(dirname "$0")/scancel.calls"
'''


def stub_bin(root):
    d = root / 'stub-bin'
    d.mkdir(parents=True)
    for name, text in (('sbatch', SBATCH_STUB), ('scancel', SCANCEL_STUB)):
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


def fresh(root, tag, bv=1):
    work = root / tag
    work.mkdir()
    os.chdir(work)
    return work, write_flow(work, bv=bv)


def main():
    root = Path(tempfile.mkdtemp(prefix='gb-slurm-'))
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

    script_b = Path('.gabbro/slurm/b.sb').read_text()
    script_c = Path('.gabbro/slurm/c.sb').read_text()
    for want in ('--cpus-per-task=4', '--mem=8G', '--time=00:10:00',
                 '--partition=geop', '--account=2506251314',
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
    check('script c omits the unset partition',
          '--partition' not in script_c, script_c)
    check('script c omits the unset account',
          '--account' not in script_c, script_c)
    check('log directories exist before the jobs run',
          Path('.gabbro/logs/b').is_dir() and Path('.gabbro/logs/c').is_dir())
    recorded = json.loads(Path('.gabbro/slurm_jobs.json').read_text())
    check('submitted jobids are recorded', recorded == ids, repr(recorded))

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

    ## ---- the worker and the pending records -----------------------

    work, flowfile = fresh(root, 'worker')
    load_flow(flowfile, '.gabbro')               # the driver plans...
    ## ...and dies here. the jobs run alone, in dependency order.
    for name in ('a', 'b', 'c', 'd'):
        worker(flowfile, '.gabbro', name)

    check('the workers built the outputs',
          all(Path(f'{t}.rsf').exists() for t in 'abcd'))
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
    data.write_text('payload')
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

    print(f'slurm: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
