#!/usr/bin/env python3
# a task on another host, against a stand-in for ssh (issue #550).
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
a task on another host, against a stand-in for ssh (issue #550, ADR
0081).

No second machine: `ssh` is a script first on PATH that runs the
command it is given here, in a directory taken as the host's home,
with the host's PATH when the test gives one and without PYTHONPATH,
so the "host" has no gabbro unless the test says. rsync is the real
one, which runs its far half through that ssh as it would through
the real one. The flows run through `python -m gabbro.flow.cli`, as gb
runs them:

- an action's inputs go, its output comes back, the host's directory
  is removed, and the sidecar names the host and its python;
- the key is the key of the same task run here: the flow with the
  host setting removed plans nothing, and a run here records the
  same key and the same bytes;
- a file the task writes through a parameter, and any other it
  writes, comes back;
- a failure keeps the host's directory and names it, and leaves no
  output here;
- an action that cannot be sent, one in a flow file whose host has
  no gabbro, a host that cannot be reached, and pack=False are
  refused in a sentence;
- gb status shows the task running on its host, gb cancel stops it
  there, and a driver killed outright stops it too;
- a host runs Host.jobs of the flow's tasks at once, and a task on a
  host takes no card of this machine's;
- sbatch refuses a task on another host before submitting anything;
- with --build, a tool's task and a pipeline run on a host that has
  the tools (Host.path) write the bytes a run here writes, and one on
  a host without them is refused naming the tool.

    python3 tests/flow/test_remote.py [--build build-make]
'''
import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE  = Path(__file__).resolve().parent
PYDIR = HERE.parent.parent / 'python'

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


## the stand-in for ssh: options are skipped, the first word left is
## the host, the rest the command, run by sh in GB_FAKE_HOME. a host
## named nohost cannot be reached, as a name that does not resolve.
FAKE_SSH = r'''#!/bin/sh
while [ $# -gt 0 ]; do
    case "$1" in
        -o|-l|-p|-i|-F|-J|-c|-m|-b|-E|-L|-R|-D|-W|-w|-O|-Q|-S) shift 2 ;;
        -*) shift ;;
        *) break ;;
    esac
done
host="$1"; shift
echo "$host" >> "$GB_FAKE_LOG"
if [ "$host" = nohost ]; then
    echo "ssh: Could not resolve hostname nohost" >&2
    exit 255
fi
cd "$GB_FAKE_HOME" || exit 255
[ -n "$GB_FAKE_PATH" ] && PATH="$GB_FAKE_PATH" && export PATH
unset PYTHONPATH
HOME="$GB_FAKE_HOME" exec /bin/sh -c "$*"
'''

## the actions, in a module beside the flow file: none imports gabbro
ACTS = '''
import os
import time
from pathlib import Path


def double(inputs, output, params):
    text = ''.join(Path(i).read_text() for i in inputs)
    Path(output).write_text(text * 2 + params['tag'])


def with_side(inputs, output, params):
    Path(params['side']).write_text('side')
    Path('extra.txt').write_text('extra')
    Path(output).write_text(Path(inputs[0]).read_text())


def read_side(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text().upper())


def boom(inputs, output, params):
    Path(output).write_text('partial')
    raise RuntimeError('injected failure')


def slow(inputs, output, params):
    t0 = time.time()
    time.sleep(params['seconds'])
    Path(output).write_text('%r %r' % (t0, time.time()))
'''

FLOW = '''
import os
from gabbro import tools as T
from gabbro.flow import Host, Resources, Task
import acts

HOST = os.environ.get('GB_TEST_HOST') or None
WHAT = os.environ.get('GB_TEST_WHAT', 'basic')
PY   = os.environ['GB_TEST_PY']
OUT  = os.environ['GB_TEST_OUTSIDE']


def mk():
    def run(inputs, output, params):
        open(output, 'w').write('x')
    return run


def in_flowfile(inputs, output, params):
    open(output, 'w').write('flowfile')


def build(f):
    f.host(Host(name='gpu', ssh='fakegpu', python=PY, workdir='gbr',
                path=os.environ.get('GB_TEST_TOOLS') or None,
                jobs=int(os.environ.get('GB_TEST_JOBS', '1'))))
    f.host(Host(name='far', ssh='nohost', python=PY))
    res = Resources(host=HOST)
    if WHAT == 'basic':
        f.add(Task(name='twice', tool='py', inputs=['in.txt', OUT],
                   output='out/twice.txt', params={'tag': 'x'},
                   action=acts.double, resources=res))
        f.add(Task(name='side', tool='py', inputs=['in.txt'],
                   output='side_out.txt', params={'side': 'side.txt'},
                   action=acts.with_side, resources=res))
        f.add(Task(name='reader', tool='py', inputs=['side.txt'],
                   output='reader.txt', action=acts.read_side))
    elif WHAT == 'boom':
        f.add(Task(name='boom', tool='py', inputs=[], output='boom.txt',
                   action=acts.boom, resources=res))
    elif WHAT == 'closure':
        f.add(Task(name='closure', tool='py', inputs=[], output='c.txt',
                   action=mk(), resources=res))
    elif WHAT == 'flowfile':
        f.add(Task(name='ff', tool='py', inputs=[], output='ff.txt',
                   action=in_flowfile, resources=res))
    elif WHAT == 'far':
        f.add(Task(name='far', tool='py', inputs=['in.txt'],
                   output='far.txt', params={'tag': 'f'},
                   action=acts.double, resources=Resources(host='far')))
    elif WHAT == 'packn':
        f.add(Task(name='packn', tool='py', inputs=[], output='p.txt',
                   action=acts.boom, resources=res, pack=False))
    elif WHAT == 'slow':
        f.add(Task(name='slow', tool='py', inputs=[], output='slow.txt',
                   params={'seconds': 60}, action=acts.slow,
                   resources=res))
    elif WHAT == 'pair':
        for i in (1, 2):
            f.add(Task(name=f'pair{i}', tool='py', inputs=[],
                       output=f'pair{i}.txt',
                       params={'seconds': 1.5, 'i': i}, action=acts.slow,
                       resources=Resources(host=HOST, gpus=1)))
    elif WHAT == 'tools':
        f.run('sp.rsf', pipeline=[T.spike(n1=40, n2=3, k1=7)],
              resources=res)
        a = f.run('a.rsf', pipeline=[T.spike(n1=50, n2=4, k1=9)])
        f.run('ws.rsf', inputs=[a],
              pipeline=[T.window(n1=30), T.scale(dscale=2)],
              resources=res)
'''


def setup(root, build):
    '''the stand-in's bin, the host's home, and the environment of a
    gb run: this python, gabbro from the tree, the stand-in first on
    PATH and the built tools after it.'''
    bindir = root / 'bin'
    bindir.mkdir()
    ssh = bindir / 'ssh'
    ssh.write_text(FAKE_SSH)
    ssh.chmod(0o755)
    home = root / 'home'
    home.mkdir()
    outside = root / 'outside.txt'
    outside.write_text('outside;')
    path = [str(bindir)]
    if build is not None:
        path.append(str(build))
    path.append(os.environ.get('PATH', '/usr/bin:/bin'))
    env = dict(os.environ)
    env.update({'PATH': os.pathsep.join(path), 'PYTHONPATH': str(PYDIR),
                'GB_FAKE_HOME': str(home),
                'GB_FAKE_LOG': str(root / 'ssh.log'),
                'GB_TEST_PY': sys.executable,
                'GB_TEST_OUTSIDE': str(outside),
                'OMP_NUM_THREADS': '1'})
    env.pop('GB_FAKE_PATH', None)
    return env, home


def flowdir(root, name):
    d = root / name
    d.mkdir()
    (d / 'flow.py').write_text(FLOW)
    (d / 'acts.py').write_text(ACTS)
    (d / 'in.txt').write_text('in;')
    return d


def gb(d, env, *args, **kw):
    return subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli',
                           *args], cwd=d, env=env, capture_output=True,
                          text=True, **kw)


def sidecar(path):
    return json.loads(Path(f'{path}.prov.json').read_text())


def leftovers(home):
    '''the task directories left on the host.'''
    top = home / 'gbr'
    return sorted(p.name for p in top.iterdir()) if top.exists() else []


def wait_for(pred, seconds):
    t = time.time() + seconds
    while time.time() < t:
        if pred():
            return True
        time.sleep(0.2)
    return pred()


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    ## a zombie of the test's own is not running
    p = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)],
                       capture_output=True, text=True)
    return p.returncode == 0 and not p.stdout.strip().startswith('Z')


def t_basic(root, env, home):
    '''inputs go, outputs and side files come back, the directory on
    the host is removed, the sidecar names the host, and the key is
    the key of a run here.'''
    d   = flowdir(root, 'basic')
    e   = dict(env, GB_TEST_HOST='gpu')
    p   = gb(d, e, 'run', '--jobs', '2')
    check('basic: the run ends well', p.returncode == 0, p.stderr)
    if p.returncode != 0:
        return
    out = (d / 'out/twice.txt').read_text() if \
        (d / 'out/twice.txt').exists() else None
    check('basic: the output came back', out == 'in;outside;in;outside;x',
          repr(out))
    check('basic: a side file came back',
          (d / 'side.txt').exists() and
          (d / 'reader.txt').read_text() == 'SIDE')
    check('basic: any other file written came back',
          (d / 'extra.txt').exists() and
          (d / 'extra.txt').read_text() == 'extra')
    check('basic: the directories on the host are removed',
          leftovers(home) == [], leftovers(home))
    check('basic: no record of a running task is left',
          not (d / '.gabbro/remote.json').exists())
    log = (root / 'ssh.log').read_text().split()
    check('basic: the ssh destination of the Host is used',
          set(log) == {'fakegpu'}, set(log))
    s = sidecar(d / 'out/twice.txt')
    check('basic: the sidecar names the host by its own name',
          s.get('host') == socket.gethostname(), s.get('host'))
    r = s.get('remote') or {}
    check('basic: the sidecar keeps the ssh destination and host name',
          r.get('ssh') == 'fakegpu' and r.get('name') == 'gpu', r)
    check('basic: the sidecar keeps the python that ran it',
          r.get('python') and r.get('executable'), r)
    check('basic: the reader, run here, names this machine',
          'remote' not in sidecar(d / 'reader.txt'))
    ## the host is not identity: removed, nothing replans
    p = gb(d, env, 'plan')
    check('basic: without the host setting nothing would run',
          p.returncode == 0 and '0 of 3 task(s) would run' in p.stdout,
          p.stdout + p.stderr)
    ## and a run here records the same key and bytes
    h = flowdir(root, 'here')
    p = gb(h, env, 'run')
    check('basic: the same flow run here ends well', p.returncode == 0,
          p.stderr)
    if p.returncode == 0:
        a, b = sidecar(d / 'out/twice.txt'), sidecar(h / 'out/twice.txt')
        check('basic: the key is the key of a run here',
              a['key'] == b['key'], (a['key'], b['key']))
        check('basic: the bytes are the bytes of a run here',
              a['output_hash'] == b['output_hash'])


def t_failure(root, env, home):
    '''a failure keeps the directory on the host and names it.'''
    d = flowdir(root, 'boom')
    p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='boom'), 'run')
    check('failure: the run fails', p.returncode == 1, p.stderr)
    check('failure: the error names the host and the cause',
          'on host gpu' in p.stderr and 'injected failure' in p.stderr,
          p.stderr)
    kept = leftovers(home)
    check('failure: the directory on the host is kept',
          any(k.startswith('boom.') for k in kept), kept)
    check('failure: the error names the kept directory',
          any(k in p.stderr for k in kept) and 'is kept' in p.stderr,
          p.stderr)
    check('failure: nothing is left at the output here',
          not (d / 'boom.txt').exists())
    f = d / '.gabbro/failed.json'
    check('failure: gb status keeps the failure',
          f.exists() and 'boom' in json.loads(f.read_text()))
    for k in kept:
        shutil.rmtree(home / 'gbr' / k)


def t_refusals(root, env, home):
    '''what cannot run on a host is refused in a sentence.'''
    d = flowdir(root, 'closure')
    p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='closure'), 'run')
    check('refuse: an action that cannot be sent',
          p.returncode == 1 and 'cannot be sent to host gpu' in p.stderr,
          p.stderr)
    ## the host's python is a new venv of this one, without gabbro: where
    ## gabbro is installed in this python (ci's floor job), an unset
    ## PYTHONPATH does not hide it
    nogb = root / 'nogabbro'
    v = subprocess.run([sys.executable, '-m', 'venv', '--without-pip',
                        str(nogb)], capture_output=True, text=True)
    if v.returncode != 0:
        print('  (the host without gabbro is skipped: no venv here)')
    else:
        d = flowdir(root, 'flowfile')
        p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='flowfile',
                       GB_TEST_PY=str(nogb / 'bin' / 'python')), 'run')
        check('refuse: an action of the flow file on a host without gabbro',
              p.returncode == 1 and 'python module gabbro' in p.stderr
              and 'defined in the flow file' in p.stderr, p.stderr)
    for k in leftovers(home):
        shutil.rmtree(home / 'gbr' / k)
    d = flowdir(root, 'far')
    p = gb(d, dict(env, GB_TEST_WHAT='far'), 'run')
    check('refuse: a host that cannot be reached',
          p.returncode == 1 and 'on host far' in p.stderr
          and 'nohost' in p.stderr, p.stderr)
    check('refuse: nothing is left at its output',
          not (d / 'far.txt').exists())
    d = flowdir(root, 'packn')
    p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='packn'), 'plan')
    check('refuse: pack=False on a host',
          p.returncode != 0 and 'pack=False' in p.stderr, p.stderr)
    d = flowdir(root, 'sbatch')
    p = gb(d, dict(env, GB_TEST_HOST='gpu'), 'run', '--executor', 'slurm')
    check('refuse: sbatch with a task on another host',
          p.returncode == 1 and 'run on another host' in p.stderr
          and not (d / '.gabbro/slurm_jobs.json').exists(), p.stderr)


def t_cancel(root, env, home):
    '''gb status shows the task on its host; gb cancel stops it there;
    a driver killed outright stops it too.'''
    d   = flowdir(root, 'slow')
    e   = dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='slow')
    rec = d / '.gabbro/remote.json'
    run = subprocess.Popen([sys.executable, '-B', '-m', 'gabbro.flow.cli',
                            'run'], cwd=d, env=e, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
    try:
        ok = wait_for(rec.exists, 60)
        check('cancel: the running task is recorded', ok)
        if not ok:
            return
        pid = json.loads(rec.read_text())['slow']['pid']
        p = gb(d, e, 'status')
        check('cancel: gb status shows it running on its host',
              p.returncode == 0 and 'running' in p.stdout
              and f'gpu pid {pid}' in p.stdout, p.stdout + p.stderr)
        p = gb(d, e, 'cancel')
        check('cancel: gb cancel says what it stopped',
              p.returncode == 0 and
              f'cancelled 1 task(s) on other hosts: slow=gpu:{pid}'
              in p.stdout, p.stdout + p.stderr)
        try:
            out, err = run.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            run.kill()
            out, err = run.communicate()
        check('cancel: the run fails, naming the signal',
              run.returncode == 1 and 'stopped by a signal' in err, err)
        check('cancel: the task no longer runs on the host',
              wait_for(lambda: not alive(pid), 10))
        check('cancel: its record is gone', not rec.exists())
        check('cancel: nothing is left at its output',
              not (d / 'slow.txt').exists())
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
    for k in leftovers(home):
        shutil.rmtree(home / 'gbr' / k)
    ## a driver that dies: the connection closes, the host stops it
    (d / '.gabbro/failed.json').unlink(missing_ok=True)
    run = subprocess.Popen([sys.executable, '-B', '-m', 'gabbro.flow.cli',
                            'run'], cwd=d, env=e, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    try:
        ok = wait_for(rec.exists, 60)
        check('kill: the running task is recorded', ok)
        if not ok:
            return
        pid = json.loads(rec.read_text())['slow']['pid']
        run.send_signal(signal.SIGKILL)
        run.wait()
        check('kill: the task stops on the host when its driver dies',
              wait_for(lambda: not alive(pid), 15))
        p = gb(d, e, 'status')
        check('kill: gb status says it ended with no result',
              'unknown' in p.stdout and 'ended with no result' in p.stdout,
              p.stdout + p.stderr)
        check('kill: and drops the record of a dead driver',
              not rec.exists())
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
    for k in leftovers(home):
        shutil.rmtree(home / 'gbr' / k)


def t_slots(root, env, home):
    '''Host.jobs tasks at once on a host, and no card of this
    machine's for a task on a host.'''
    for jobs, apart in (('1', True), ('2', False)):
        d = flowdir(root, f'pair{jobs}')
        p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='pair',
                       GB_TEST_JOBS=jobs), 'run', '--jobs', '4', '--gpus', '0')
        check(f'slots: jobs={jobs} runs, a gpus=1 task with no card here',
              p.returncode == 0, p.stderr)
        if p.returncode != 0:
            continue
        a = [float(x) for x in (d / 'pair1.txt').read_text().split()]
        b = [float(x) for x in (d / 'pair2.txt').read_text().split()]
        overlap = a[0] < b[1] and b[0] < a[1]
        check(f'slots: jobs={jobs} {"never runs two" if apart else "runs two"} '
              f'at once', overlap != apart, (a, b))


def t_tools(root, env, home, build):
    '''a tool's task and a pipeline on a host with the tools write the
    bytes of a run here; on a host without them they are refused.'''
    sysp = '/usr/bin:/bin'
    d = flowdir(root, 'notools')
    p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='tools',
                   GB_FAKE_PATH=sysp), 'run')
    check('tools: a host without the tools refuses, naming the tool',
          p.returncode == 1 and 'gbspike is not on the PATH' in p.stderr
          and 'Host(path=)' in p.stderr, p.stderr)
    for k in leftovers(home):
        shutil.rmtree(home / 'gbr' / k)
    d = flowdir(root, 'tools')
    p = gb(d, dict(env, GB_TEST_HOST='gpu', GB_TEST_WHAT='tools',
                   GB_FAKE_PATH=sysp, GB_TEST_TOOLS=str(build)), 'run')
    check('tools: a host with the tools in Host.path runs them',
          p.returncode == 0, p.stderr)
    h = flowdir(root, 'tools_here')
    q = gb(h, dict(env, GB_TEST_WHAT='tools'), 'run')
    check('tools: the same flow runs here', q.returncode == 0, q.stderr)
    if p.returncode != 0 or q.returncode != 0:
        return
    for out in ('sp.rsf', 'ws.rsf'):
        a, b = sidecar(d / out), sidecar(h / out)
        check(f'tools: {out} has the key of a run here', a['key'] == b['key'])
        check(f'tools: {out} has the bytes of a run here',
              a['output_hash'] == b['output_hash'])
    t = (sidecar(d / 'sp.rsf').get('remote') or {}).get('tools') or {}
    check('tools: the sidecar keeps the host tool\'s description',
          t.get('gbspike', {}).get('build_hash'), t)
    check('tools: the directories on the host are removed',
          leftovers(home) == [], leftovers(home))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--build', help='the build directory of the tools; '
                                    'without it the tool tasks are skipped')
    args = ap.parse_args()
    if shutil.which('rsync') is None:
        print('test_remote: skipped, no rsync on PATH')
        return 0
    build = Path(args.build).resolve() if args.build else None
    root  = Path(tempfile.mkdtemp(prefix='gb-remote-test-'))
    try:
        env, home = setup(root, build)
        t_basic(root, env, home)
        t_failure(root, env, home)
        t_refusals(root, env, home)
        t_cancel(root, env, home)
        t_slots(root, env, home)
        if build is not None:
            t_tools(root, env, home, build)
        else:
            print('  (the tool tasks are skipped: no --build)')
    finally:
        if not fails:
            shutil.rmtree(root, ignore_errors=True)
        else:
            print(f'  the run is left in {root}')
    print(f'test_remote: {checks - len(fails)} of {checks} checks passed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
