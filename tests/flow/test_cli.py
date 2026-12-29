#!/usr/bin/env python3
# the flow verbs, driven through the built gb binary.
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
the flow verbs, driven through the built gb binary.

Phase 3 exit criterion 3 (PLAN.md sect. 8): gb plan, gb why, gb run,
gb clean exist as commands. ADR 0010 decides their shape: the C
launcher execs `python3 -m gabbro.flow.cli`, locating the package
relative to its own real path, so the verbs must work from a clean
checkout with stdlib python only, from any working directory, with no
installation and no PYTHONPATH. That last claim is exactly what this
test exercises: every gb invocation here runs with the flow directory
as cwd and an environment that never mentions the repo.

    tests/flow/test_cli.py --build build-make
'''
import argparse
import atexit
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'flow_cli: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


FLOWFILE = '''\
import os
import re
from gabbro.flow import Task, describe

BUILD = os.environ['GB_TEST_BUILD']

def build(f):
    f.tool(describe(BUILD + '/gbdd'))
    f.tool(describe(BUILD + '/gbcp'))
    f.add(Task(name='convert', tool='dd', inputs=['seed.rsf'],
               output='ints.rsf', params={'type': '%(dd_type)s'}))
    f.add(Task(name='copy', tool='cp', inputs=['ints.rsf'],
               output='copy.rsf'))
'''


## two python-action tasks that each wait for the other's marker
## before writing their output: only a scheduler that truly has both
## in flight at once can finish, so this deadlocks (and times out
## into failure) under a serial engine claiming to be parallel.
PARFLOW = '''\
import os
import re
import time
from gabbro.flow import Task

def _mk(me, other):
    def action(inputs, output, params):
        open(me, 'w').write('here')
        for _ in range(100):
            if os.path.exists(other):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError('no rendezvous: scheduler is serial')
        open(output, 'w').write('ok')
    return action

def build(f):
    f.add(Task(name='a', tool='pya', inputs=[], output='a.out',
               action=_mk('a.here', 'b.here')))
    f.add(Task(name='b', tool='pyb', inputs=[], output='b.out',
               action=_mk('b.here', 'a.here')))
'''

## a failing task with a dependent behind it.
FAILFLOW = '''\
import os
import re
from gabbro.flow import Task, describe

BUILD = os.environ['GB_TEST_BUILD']

def build(f):
    f.tool(describe(BUILD + '/gbdd'))
    f.add(Task(name='bad', tool='dd', inputs=['seed.rsf'],
               output='f1.rsf', params={'type': 'nonsense'}))
    f.add(Task(name='after', tool='dd', inputs=['f1.rsf'],
               output='f2.rsf', params={'type': 'int'}))
'''

## two tasks naming one output: refused at declaration, naming both.
TWINFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.add(Task(name='first', tool='mk', inputs=[], output='same.rsf',
               params={'v': 1}, action=mk))
    f.add(Task(name='second', tool='mk', inputs=[], output='same.rsf',
               params={'v': 2}, action=mk))
'''

## a task named from an output stem that holds a space, and its
## consumer: why must follow the chain by the graph, not by prose.
SPACEFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.add(Task(name=Path('my file.rsf').stem, tool='mk', inputs=[],
               output='my file.rsf', params={'v': 1}, action=mk))
    f.add(Task(name='stack', tool='mk', inputs=['my file.rsf'],
               output='stack.rsf', params={'v': 2}, action=mk))
'''

## a python action that raises, beside an independent chain that
## finishes: the pool records what completed and names the failure.
BOOMFLOW = '''\
import os
import time
from pathlib import Path
from gabbro.flow import Task

def ok(inputs, output, params):
    ## in flight until the failure has happened: a marks it on disk
    ## before raising, so c is still running when the pool stops
    ## admitting, whatever the machine's speed
    for _ in range(500):
        if os.path.exists('a.failed'):
            break
        time.sleep(0.01)
    Path(output).write_text('ok')

def bad(inputs, output, params):
    Path('a.failed').write_text('')
    raise RuntimeError('boom')

def build(f):
    f.add(Task(name='a', tool='py', inputs=[], output='a.txt', action=bad))
    f.add(Task(name='b', tool='py', inputs=['a.txt'], output='b.txt',
               action=ok))
    f.add(Task(name='c', tool='py', inputs=[], output='c.txt', action=ok))
    f.add(Task(name='d', tool='py', inputs=['c.txt'], output='d.txt',
               action=ok))
'''

## a diamond with two sinks: both children consume both roots, so the
## connector art needs stubs, buses, a crossing, and two v's.
DIAMOND = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.add(Task(name='wind', tool='mk', inputs=[], output='wind.rsf',
               params={'v': 1}, action=mk))
    f.add(Task(name='noise', tool='mk', inputs=[], output='noise.rsf',
               params={'v': 2}, action=mk))
    f.add(Task(name='sm', tool='mk', inputs=['wind.rsf', 'noise.rsf'],
               output='sm.rsf', params={'v': 3}, action=mk))
    f.add(Task(name='cat', tool='mk', inputs=['wind.rsf', 'noise.rsf'],
               output='cat.rsf', params={'v': 4}, action=mk))
'''

## a chain with a layer-skipping edge: a feeds b and also c, which
## sits two layers down. the skip edge rides a margin lane.
SKIPFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.add(Task(name='a', tool='mk', inputs=[], output='a.rsf',
               params={'v': 1}, action=mk))
    f.add(Task(name='b', tool='mk', inputs=['a.rsf'], output='b.rsf',
               params={'v': 2}, action=mk))
    f.add(Task(name='c', tool='mk', inputs=['a.rsf', 'b.rsf'],
               output='c.rsf', params={'v': 3}, action=mk))
'''

## the pipeline DSL of PLAN sect. 6.3: stages from the generated
## wrappers, tools resolved by the launcher, nothing registered.
PIPEFLOW = '''\
from gabbro import tools as T

def build(f):
    wind = f.run('wind.rsf',
                 pipeline=[T.spike(n1=1000, n2=100),
                           T.window(n1=400, j1=%(j1)d)])
    f.run('sm.rsf', inputs=[wind],
          pipeline=[T.smooth(rect1=%(rect1)d)])
'''


def seed_rsf(path):
    '''a 3x2 float file of the values 1..6, no writer involved.'''
    Path(f'{path}@').write_bytes(struct.pack('<6f', *range(1, 7)))
    Path(path).write_text(
        'n1=3\nd1=0.5\no1=-1\nn2=2\nd2=2\no2=0\n'
        f'esize=4\ndata_format="native_float"\nin="{Path(path).name}@"\n')


## a task over two producers, both edited.
MULTIFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(tag):
    def run(inputs, output, params):
        Path(output).write_text(tag + ''.join(Path(i).read_text()
                                              for i in inputs))
    return run

def build(f):
    for n in ('a', 'b'):
        f.add(Task(name=n, tool='mk', inputs=[], output=n + '.txt',
                   params={'v': %d}, action=mk(n)))
    f.add(Task(name='c', tool='mk', inputs=['a.txt', 'b.txt'],
               output='c.txt', action=mk('c')))
'''


def every_upstream(gb, env):
    '''a task with several inputs names every upstream that will
    rebuild as its reason, in plan and plan --tree alike (the example
    writers' rough edge).'''
    work = Path(tempfile.mkdtemp(prefix='gb-multi-'))
    try:
        (work / 'flow.py').write_text(MULTIFLOW % 1)
        subprocess.run([str(gb), 'run', '--jobs', '1'], cwd=work, env=env,
                       capture_output=True, text=True)
        (work / 'flow.py').write_text(MULTIFLOW % 2)
        for argv in (('plan',), ('plan', '--tree')):
            p = subprocess.run([str(gb), *argv], cwd=work, env=env,
                               capture_output=True, text=True)
            line = next((l for l in p.stdout.splitlines()
                         if 'upstream' in l and ' c ' in f' {l} '), '')
            check(f'gb {" ".join(argv)} names every upstream that will '
                  f'rebuild', 'upstream a and b will rebuild' in line,
                  p.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a plain task beside a pipeline (issue #286): STAGE is the same tool
## and parameters as the plain task's, so both are planned alike
PLAINFLOW = '''\
from pathlib import Path
from gabbro.flow import Task


def mk(inputs, output, params):
    Path(output).write_bytes(Path(inputs[0]).read_bytes()[:4])


def build(f):
    raw = f.run('raw.rsf', pipeline=[('spike', dict(n1=100, n2=4, k1=50))])
    if %(plain)r:
        f.add(Task(name='sm', tool=%(tool)r, inputs=[raw.output],
                   output='sm.rsf', params={%(param)r: 5}))
    else:
        f.run('sm.rsf', inputs=[raw], pipeline=[(%(tool)r, {%(param)r: 5})])
    f.add(Task(name='head', tool='py', inputs=[raw.output],
               output='head.txt', action=mk))
'''


def plain_tasks(gb, env):
    '''a plain task, a Task with no action, is planned as a pipeline
    stage is (issue #286): its tool is resolved with no f.tool line,
    and a tool nobody has or a parameter the tool does not have stops
    gb plan and gb run with the pipeline's sentence before anything
    runs. a task with an action labelled py plans and runs [control].'''
    work = Path(tempfile.mkdtemp(prefix='gb-plain-'))
    try:
        def gb_in(argv, **fill):
            for f in work.iterdir():
                if f.is_dir():
                    shutil.rmtree(f)
                elif f.name != 'flow.py':
                    f.unlink()
            (work / 'flow.py').write_text(PLAINFLOW % fill)
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        p = gb_in(('run', '--jobs', '1'), plain=True, tool='smooth',
                  param='rect1')
        check('a plain task with no f.tool line resolves its tool and runs',
              p.returncode == 0 and (work / 'sm.rsf').exists()
              and (work / 'head.txt').exists(),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        for what, tool, param in (('a tool nobody has', 'smoth', 'rect1'),
                                  ('a parameter the tool does not have',
                                   'smooth', 'rect1x')):
            pipe = gb_in(('plan',), plain=False, tool=tool, param=param)
            for verb in (('plan',), ('run', '--jobs', '1')):
                p = gb_in(verb, plain=True, tool=tool, param=param)
                check(f'a plain task with {what}: gb {verb[0]} stops with '
                      f'the pipeline\'s sentence, nothing run',
                      p.returncode == 1 and pipe.returncode == 1
                      and p.stderr == pipe.stderr and pipe.stderr
                      and not (work / 'raw.rsf').exists(),
                      f'exit {p.returncode}: {p.stderr.strip()} | '
                      f'pipeline: {pipe.stderr.strip()}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a task with an action labelled as a tool (issue #281): STAGE ends
## the pipeline of raw, which uses that tool or does not
LABELFLOW = '''\
from gabbro.flow import Task


def double(inputs, output, params):
    from pathlib import Path
    Path(output).write_text(str(2 * len(Path(inputs[0]).read_bytes())))


def build(f):
    raw = f.run('raw.rsf', pipeline=[('spike', dict(n1=100, n2=4, k1=50)),
                                     %(stage)s])
    f.add(Task(name='twice', tool=%(label)r, inputs=[raw.output],
               output='twice.txt', action=double))
'''


def action_labels(gb, env):
    '''a task with an action whose tool= label is the name of a tool
    is refused at plan time in one sentence naming the task, the
    label and the tool, whether or not a pipeline of the flow uses
    that tool (issue #281); the label py plans, and the run calls the
    function [control].'''
    work = Path(tempfile.mkdtemp(prefix='gb-label-'))
    try:
        def gb_in(argv, **fill):
            for f in work.iterdir():
                if f.is_dir():
                    shutil.rmtree(f)
                elif f.name != 'flow.py':
                    f.unlink()
            (work / 'flow.py').write_text(LABELFLOW % fill)
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        smooth = "('smooth', dict(rect1=1))"
        p = gb_in(('run', '--jobs', '1'), label='py', stage=smooth)
        raw = (work / 'raw.rsf').read_bytes() \
            if (work / 'raw.rsf').exists() else b''
        check('a task with an action labelled py runs its function',
              p.returncode == 0 and raw
              and (work / 'twice.txt').read_text() == str(2 * len(raw)),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        got = {}
        for uses, stage in (('uses', smooth),
                            ('does not use', "('scale', dict(dscale=1))")):
            for verb in (('plan',), ('run', '--jobs', '1')):
                p = gb_in(verb, label='smooth', stage=stage)
                got[uses, verb[0]] = p.stderr
                check(f'an action labelled smooth, the flow {uses} smooth: '
                      f'gb {verb[0]} refuses it, nothing run',
                      p.returncode == 1 and not (work / 'raw.rsf').exists()
                      and all(w in p.stderr for w in (
                          'task twice has an action', "tool='smooth'",
                          'the tool smooth', "tool='py'")),
                      f'exit {p.returncode}: {p.stderr.strip()}')
        check('the refusal does not depend on what the flow uses',
              len(set(got.values())) == 1, repr(got))
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a task whose input is missing and made by no task (issue #295),
## declared after a task that would otherwise run first
NOSUCHFLOW = '''\
def build(f):
    f.run('raw.rsf', pipeline=[('spike', dict(n1=100, n2=4, k1=50))])
    f.run('sm.rsf', inputs=['nosuch.rsf'],
          pipeline=[('smooth', dict(rect1=5))])
'''


def missing_inputs(gb, env):
    '''gb plan exits 1 on a flow in which a task's input is missing
    and no task produces it, naming the task and the file, and gb run
    starts nothing, serial or in the pool (issue #295); gb why still
    reports on it.'''
    work = Path(tempfile.mkdtemp(prefix='gb-nosuch-'))
    try:
        (work / 'flow.py').write_text(NOSUCHFLOW)
        want = ('task sm: input nosuch.rsf is missing and no task produces '
                'it, as its output or through a parameter naming it; '
                'correct the name in inputs=, or put the file in place '
                'before the run')
        for argv in (('plan',), ('plan', '--tree'), ('run', '--jobs', '1'),
                     ('run', '--jobs', '2')):
            p = subprocess.run([str(gb), *argv], cwd=work, env=env,
                               capture_output=True, text=True)
            check(f'gb {" ".join(argv)} refuses an input no task makes, '
                  f'nothing run',
                  p.returncode == 1 and want in p.stderr
                  and not (work / 'raw.rsf').exists(),
                  f'exit {p.returncode}: {p.stderr.strip()}')
        p = subprocess.run([str(gb), 'why', 'sm'], cwd=work, env=env,
                           capture_output=True, text=True)
        check('gb why still reports on such a flow',
              p.returncode == 0 and 'nosuch.rsf is missing' in p.stdout,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## one pipeline, for the calls that only need a flow to plan.
ONEFLOW = '''\
def build(f):
    f.run('raw.rsf', pipeline=[('spike', dict(n1=100, n2=4, k1=50))])
'''


def options_in_full(gb, env):
    '''an option of a flow verb is written in full (from issue #239):
    the start of one is refused at exit 2 before anything is read or
    run, in one line that names the option or options it starts, with
    a value given after = or after a space, and whether one option
    or several begin that way. the option in full runs [control], and
    an argument that starts no option gets argparse's own line
    [control].'''
    work = Path(tempfile.mkdtemp(prefix='gb-full-'))
    try:
        (work / 'flow.py').write_text(ONEFLOW)
        mirror = work / 'mirror'
        mirror.mkdir()

        def gb_in(*argv):
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        for argv, stem, full in (
                (('plan', '--js'), '--js', ('--json',)),
                (('plan', '--verif=stat'), '--verif', ('--verify',)),
                (('plan', '--work', '.gabbro'), '--work', ('--workdir',)),
                (('run', '--job', '1'), '--job', ('--jobs',)),
                (('clean', '--al'), '--al', ('--all',)),
                (('lineage', '--tre', 'raw.rsf'), '--tre', ('--tree',)),
                (('repro', '--kee'), '--kee', ('--keep',)),
                (('orphans', '--root', str(mirror), '--rem'), '--rem',
                 ('--remove',)),
                (('orphans', '--root', str(mirror), '--re'), '--re',
                 ('--remove', '--read')),
                (('orphans', '--h'), '--h', ('--help', '--headers'))):
            p    = gb_in(*argv)
            said = [ln for ln in p.stderr.splitlines()
                    if not ln.startswith(('usage:', ' '))]
            want = (f'gb {argv[0]}: error: {stem} is not an option; write '
                    f'{" or ".join(full)} in full')
            check(f'gb {argv[0]} {stem}: the start of an option is '
                  f'refused in one line naming {" and ".join(full)}, '
                  f'nothing run',
                  p.returncode == 2 and said == [want] and p.stdout == ''
                  and not (work / 'raw.rsf').exists()
                  and not (work / '.gabbro').exists(),
                  f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')

        p = gb_in('plan', '--json')
        check('gb plan --json, the option in full, runs [control]',
              p.returncode == 0 and json.loads(p.stdout)[0]['task'] == 'raw',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('orphans', '--root', str(mirror), '--remove')
        check('gb orphans --remove, the option in full, runs [control]',
              p.returncode == 0 and 'would be removed' in p.stdout,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('plan', '--nonesuch')
        check('an argument that starts no option gets argparse\'s line '
              '[control]',
              p.returncode == 2 and p.stderr.rstrip().endswith(
                  'gb: error: unrecognized arguments: --nonesuch'),
              f'exit {p.returncode}: {p.stderr.strip()}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## three tools in a line, a python action off the first, and a task
## reading a file no task makes, which a run of the whole flow refuses
## and a run of a target that does not need it never looks at (issue
## #246)
OPTFLOW = '''\
from pathlib import Path
from gabbro.flow import Task


def head(inputs, output, params):
    Path(output).write_bytes(Path(inputs[0]).read_bytes()[:4])


def build(f):
    raw = f.run('raw.rsf', pipeline=[('spike', dict(n1=200, n2=8, k1=50))])
    sm  = f.run('smooth.rsf', inputs=[raw],
                pipeline=[('smooth', dict(rect1=5))])
    f.run('env.rsf', inputs=[sm], pipeline=[('envelope', {})])
    f.add(Task(name='head', tool='py', inputs=[raw.output],
               output='head.txt', action=head))
    f.run('far.rsf', inputs=['nosuch.rsf'],
          pipeline=[('smooth', dict(rect1=3))])
'''


def run_options(gb, env):
    '''gb run's targets, --force, --dry-run and --verbose (issue
    #246). a target, named after the verb or under --targets, by its
    output or its task's name, runs with what it reads and nothing
    else, and a task it does not need is not looked at; a name no
    task has is refused at exit 2, a value given as key=value in a
    sentence of its own (ruled 2026-12-13), and -B is not taken.
    --force runs an up-to-date task again under the key and record it
    had, its producer only when out of date, and a forced task that
    rebuilds to the same bytes spares what reads it. --dry-run is gb plan's listing with each command
    under its line, and runs nothing; --verbose prints each command as
    its task starts, and is refused under sbatch. a printed command,
    typed by hand, writes the bytes the task wrote.'''
    work = Path(tempfile.mkdtemp(prefix='gb-runopt-'))
    try:
        (work / 'flow.py').write_text(OPTFLOW)
        outs = ('raw.rsf', 'smooth.rsf', 'env.rsf', 'head.txt', 'far.rsf')

        def gb_in(*argv):
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        def last(p):
            lines = p.stdout.strip().splitlines()
            return lines[-1] if lines else ''

        def made():
            return {o for o in outs if (work / o).exists()}

        def keys_of():
            return {o: json.loads((work / f'{o}.prov.json').read_text())['key']
                    for o in outs if (work / f'{o}.prov.json').exists()}

        def by_hand(cmd):
            return subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', cmd],
                                  cwd=work, env=env, capture_output=True,
                                  text=True)

        ## one target, and what it reads
        p = gb_in('run', '--jobs', '1', 'smooth.rsf')
        check('gb run T brings T and what it reads up to date, and nothing '
              'else, past a task whose input is missing',
              p.returncode == 0 and made() == {'raw.rsf', 'smooth.rsf'}
              and last(p) == '2 task(s) ran, 0 up to date, '
                             '3 not needed by the targets',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout} '
              f'{sorted(made())}')
        p = gb_in('run', '--jobs', '1', '--targets', 'smooth', 'head')
        check('gb run --targets takes task names, and runs only what is '
              'out of date',
              p.returncode == 0 and made() == {'raw.rsf', 'smooth.rsf',
                                               'head.txt'}
              and last(p) == '1 task(s) ran, 2 up to date, '
                             '2 not needed by the targets',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        ## targets and options intermixed (decided 2026-12-13): a word
        ## after an option is a target, an unknown option among them
        ## is refused as before
        p = gb_in('run', 'smooth.rsf', '--jobs', '1', 'head')
        check('gb run takes a target after an option as one more target',
              p.returncode == 0
              and last(p) == '0 task(s) ran, 3 up to date, '
                             '2 not needed by the targets',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('run', 'smooth.rsf', '--jobs', '1', 'head', '--bogus')
        check('an unknown option among the targets is refused at exit 2',
              p.returncode == 2 and p.stdout == ''
              and 'unrecognized arguments: head --bogus' in p.stderr,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        ## a value is not taken on the command line (ruled 2026-12-13)
        nope = ('error: rect1=9 names no task or output, and gb run takes '
                'no value on its command line: read it in flow.py from a '
                'JSON file or an environment variable, as '
                'docs/guide/rebuild-model.md shows under "A value from a '
                'file or the environment"')
        for argv in (('rect1=9',), ('--targets', 'smooth', 'rect1=9'),
                     ('smooth', '--verbose', 'rect1=9')):
            p = gb_in('run', '--jobs', '1', *argv)
            check(f'gb run {" ".join(argv)}: a value on the command line is '
                  f'refused at exit 2 in one sentence naming it and the page '
                  f'that reads one, nothing run',
                  p.returncode == 2 and p.stdout == ''
                  and p.stderr.strip() == nope
                  and made() == {'raw.rsf', 'smooth.rsf', 'head.txt'},
                  f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        for argv, what in ((('nosuch',), 'a name no task has'),
                           (('smooth.rsf', '--targets', 'nosuch'),
                            'a name no task has under --targets')):
            p = gb_in('run', '--jobs', '1', *argv)
            bad = [a for a in argv if a != '--targets'][-1]
            check(f'gb run refuses {what} at exit 2, naming it, nothing run',
                  p.returncode == 2 and p.stdout == ''
                  and p.stderr.strip() == f'error: no task or output named '
                                          f'{bad!r}'
                  and made() == {'raw.rsf', 'smooth.rsf', 'head.txt'},
                  f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('run', '-B')
        check('gb run -B is not taken, at exit 2',
              p.returncode == 2 and p.stderr.rstrip().endswith(
                  'gb: error: unrecognized arguments: -B'),
              f'exit {p.returncode}: {p.stderr.strip()}')
        p = gb_in('run', '--jobs', '1')
        check('gb run of the whole flow still refuses the missing input '
              '[control]',
              p.returncode == 1 and 'input nosuch.rsf is missing' in p.stderr
              and 'env.rsf' not in made(),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        seed_rsf(work / 'nosuch.rsf')
        p = gb_in('run', '--jobs', '2')
        check('gb run with no target brings every task up to date '
              '[control]',
              p.returncode == 0 and made() == set(outs)
              and last(p) == '2 task(s) ran, 3 up to date',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')

        ## --force: run again, under the key and record it had
        keys0 = keys_of()
        bytes0 = {o: (work / o).read_bytes() for o in outs}
        p = gb_in('run', '--dry-run', '--force', 'smooth.rsf')
        check('gb run --dry-run --force T says T would run again, its '
              'producer not',
              p.returncode == 0 and 'ok    raw' in p.stdout
              and 'run   smooth  it is up to date, and --force runs it '
                  'again' in p.stdout
              and last(p) == '1 of 2 task(s) would run, 3 not needed by '
                             'the targets',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('run', '--jobs', '1', '--force', 'smooth.rsf')
        check('gb run --force T runs T again when it is up to date, and '
              'its producer not',
              p.returncode == 0
              and last(p) == '1 task(s) ran, 1 up to date, '
                             '3 not needed by the targets',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('run', '--jobs', '1')
        check('a forced task that rebuilt to the same bytes spares what '
              'reads it',
              p.returncode == 0 and last(p) == '0 task(s) ran, 5 up to date',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('run', '--jobs', '2', '--force')
        check('gb run --force runs every task again',
              p.returncode == 0 and last(p) == '5 task(s) ran, 0 up to date',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        p = gb_in('plan')
        check('a forced run leaves every key and every output as it was, '
              'and the flow up to date',
              p.returncode == 0 and keys_of() == keys0
              and {o: (work / o).read_bytes() for o in outs} == bytes0
              and last(p) == '0 of 5 task(s) would run',
              f'{p.stdout} {keys_of()} {keys0}')

        ## --dry-run: the plan with each command, nothing run
        (work / 'env.rsf').unlink()
        p = gb_in('run', '--dry-run')
        lines = p.stdout.splitlines()
        at    = next((i for i, ln in enumerate(lines)
                      if ln.startswith('run   env')), None)
        cmd   = lines[at + 1] if at is not None and at + 1 < len(lines) \
            else ''
        check('gb run --dry-run is the plan with the command under each '
              'task that would run, and runs nothing',
              p.returncode == 0 and at is not None
              and cmd.startswith(' ' * 14) and 'gbenvelope' in cmd
              and cmd.rstrip().endswith('smooth.rsf pack=y > env.rsf')
              and 'ok    smooth' in lines
              and last(p) == '1 of 5 task(s) would run'
              and not (work / 'env.rsf').exists(),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        q = by_hand(cmd)
        check('the dry run\'s command, typed by hand, writes the task\'s '
              'output', q.returncode == 0 and (work / 'env.rsf').exists()
              and (work / 'env.rsf').read_bytes() == bytes0['env.rsf'],
              f'exit {q.returncode}: {q.stderr.strip()}')

        ## --verbose: each command as its task starts
        p = gb_in('run', '--jobs', '2', '--force', '--verbose')
        said = {ln.split()[1]: ln[14:] for ln in p.stdout.splitlines()
                if ln.startswith('run   ')}
        check('gb run --verbose prints the command of each task as it '
              'starts',
              p.returncode == 0 and set(said) == {'raw', 'smooth', 'env',
                                                  'head', 'far'}
              and said['head'] == 'python action head'
              and said['smooth'].endswith('raw.rsf pack=y > smooth.rsf')
              and last(p) == '5 task(s) ran, 0 up to date',
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
        for name, out in (('raw', 'raw.rsf'), ('smooth', 'smooth.rsf'),
                          ('far', 'far.rsf')):
            (work / out).unlink(missing_ok=True)
            q = by_hand(said.get(name, 'false'))
            check(f'the command --verbose printed for {name}, typed by '
                  f'hand, writes its output',
                  q.returncode == 0 and (work / out).exists()
                  and (work / out).read_bytes() == bytes0[out],
                  f'exit {q.returncode}: {q.stderr.strip()}')
        p = gb_in('run', '--executor', 'slurm', '--verbose')
        check('gb run --verbose is refused under sbatch, naming the dry '
              'run, nothing submitted',
              p.returncode == 2 and p.stdout == ''
              and 'gb run --dry-run prints the commands' in p.stderr
              and not (work / '.gabbro' / 'slurm').exists(),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')

        ## a target whose name holds = is a target, not a value
        (work / 'eq.py').write_text(
            "def build(f):\n"
            "    f.run('a=1.rsf', pipeline=[('spike', dict(n1=10))])\n")
        p = gb_in('run', '-f', 'eq.py', '--workdir', '.gabbro-eq',
                  '--jobs', '1', 'a=1.rsf')
        check('a target whose name holds = and names a task runs [control]',
              p.returncode == 0 and (work / 'a=1.rsf').exists()
              and last(p).startswith('1 task(s) ran, 0 up to date'),
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## raw data brought in with f.fetch, under the trust and with the
## smoothing length the test names (issue #237)
FETCHFLOW = '''\
def build(f):
    shots = f.fetch('rawdata/shot*.rsf', trust=%r)
    sm    = f.map('sm-{i}.rsf', shots, pipeline=[('smooth', dict(rect1=%d))])
    f.run('stack.rsf', inputs=sm, pipeline=[('cat', dict(axis=3)),
                                            ('stack', dict(axis=3))])
'''


def purged_raw_data(gb, env):
    '''a fetched input whose binary is gone (issue #237): raw data
    written split has its binary under the datapath, a purge takes
    it, and no task makes it again. while every task that reads it is
    up to date nothing needs it: gb plan, gb run and gb status say on
    stdout what they said before the purge, at the same exit status,
    and one line on stderr names the inputs. once a task that reads
    it would run (a parameter changed), gb plan exits 1 and gb run
    starts nothing, in one sentence that names the task, why it would
    run, the header and its binary, and every finished output is
    still there with its bytes and its sidecar, with nothing recorded
    as failed: the run started the task, which failed at the tool and
    took its earlier output with it. an input that is not trusted
    makes its task run by being gone, so it is refused at once, where
    the same run lost the output. the binary is moved aside inside
    the work directory and put back.'''
    verbs = (('plan',), ('run', '--jobs', '1'), ('status',))
    for trust in (True, 'stat', False):
        work = Path(tempfile.mkdtemp(prefix='gb-purged-')).resolve()
        try:
            (work / 'rawdata').mkdir()
            (work / 'datapath').mkdir()
            for i in (1, 2):
                binary = work / 'datapath' / f'shot{i}.rsf@'
                binary.write_bytes(struct.pack('<40f', *range(40)))
                (work / 'rawdata' / f'shot{i}.rsf').write_text(
                    'n1=20\nd1=1\no1=0\nn2=2\nd2=1\no2=0\nesize=4\n'
                    f'data_format="native_float"\nin="{binary}"\n')
            (work / 'flow.py').write_text(FETCHFLOW % (trust, 5))

            def gb_in(*argv):
                return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                      capture_output=True, text=True)

            def made():
                return {f.name: f.read_bytes() for f in sorted(work.iterdir())
                        if f.name.startswith(('sm-', 'stack.'))}

            p = gb_in('run', '--jobs', '1')
            check(f'trust={trust!r}: the flow over fetched raw data runs',
                  p.returncode == 0 and '3 task(s) ran' in p.stdout,
                  f'exit {p.returncode}: {p.stderr.strip() or p.stdout}')
            was    = {v: gb_in(*v) for v in verbs}
            before = made()
            check(f'trust={trust!r}: it is up to date, three outputs each '
                  f'with its sidecar, and nothing on stderr',
                  '0 of 3' in was[verbs[0]].stdout
                  and '0 task(s) ran, 3 up to date' in was[verbs[1]].stdout
                  and '3 done' in was[verbs[2]].stdout and len(before) == 6
                  and not any(p.stderr or p.returncode for p in was.values()),
                  repr([(p.returncode, p.stdout, p.stderr)
                        for p in was.values()]))

            gone = work / 'datapath' / 'shot1.rsf@'
            away = work / 'shot1.away'
            head = 'rawdata/shot1.rsf'
            note = (f'note: the binary of 1 raw input(s) is gone ({head}): '
                    f'the tasks that read them cannot be rebuilt until the '
                    f'raw data is fetched again or the binaries are put '
                    f'back; gb orphans --headers DIR lists such headers\n')
            tail = (f'input {head} names the binary {gone}, which is '
                    f'missing, and no task produces it; fetch the raw data '
                    f'again, or put the binary back before the run')
            gone.rename(away)
            try:
                if trust:
                    ## nothing else changed: as before the purge, and
                    ## the one line
                    for v in verbs:
                        p = gb_in(*v)
                        check(f'trust={trust!r}: gb {" ".join(v)} after the '
                              f'purge says on stdout what it said before, '
                              f'at the same exit status, with one line on '
                              f'stderr',
                              p.stdout == was[v].stdout and p.returncode == 0
                              and p.stderr == note and made() == before,
                              f'exit {p.returncode}: {p.stdout}{p.stderr}')
                    ## a task that reads it would run: refused
                    (work / 'flow.py').write_text(FETCHFLOW % (trust, 7))
                    want = (f'error: task sm-0 would run (stage 1 (smooth): '
                            f'param rect1 changed (5 -> 7)), and its {tail}')
                else:
                    want = f'error: task sm-0: {tail}'
                for argv in (('plan',), ('plan', '--tree'),
                             ('run', '--jobs', '1'), ('run', '--jobs', '2')):
                    p = gb_in(*argv)
                    check(f'trust={trust!r}: gb {" ".join(argv)} refuses '
                          f'a flow in which a task that would run reads an '
                          f'input whose binary is gone, nothing started '
                          f'and nothing removed',
                          p.returncode == 1 and want in p.stderr.splitlines()
                          and made() == before,
                          f'exit {p.returncode}: {p.stderr.strip()} '
                          f'{sorted(made())}')
                p = gb_in('status')
                ## a line names the binary under the work directory, whose
                ## path may hold any word, so the word is looked for past it
                check(f'trust={trust!r}: gb status still reports, and '
                      f'nothing is recorded as failed',
                      p.returncode == 0 and 'stale' in p.stdout
                      and 'failed' not in p.stdout.replace(str(work), '')
                      and p.stderr == note,
                      f'exit {p.returncode}: {p.stdout}{p.stderr}')
                p = gb_in('why', 'sm-0')
                check(f'trust={trust!r}: and so does gb why',
                      p.returncode == 0 and 'sm-0 will rebuild because'
                      in p.stdout,
                      f'exit {p.returncode}: {p.stdout}{p.stderr}')
            finally:
                away.rename(gone)
                (work / 'flow.py').write_text(FETCHFLOW % (trust, 5))
            for v in verbs:
                p = gb_in(*v)
                check(f'trust={trust!r}: gb {" ".join(v)} with the binary '
                      f'back is up to date and says nothing on stderr',
                      p.stdout == was[v].stdout and p.returncode == 0
                      and p.stderr == '' and made() == before,
                      f'exit {p.returncode}: {p.stdout}{p.stderr}')
        finally:
            shutil.rmtree(work, ignore_errors=True)


## a task keyed on two allowlisted variables, one named as a secret.
ENVFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.allowlist += ['GB_SITE_SWITCH', 'GB_SITE_TOKEN']
    f.add(Task(name='t', tool='py', inputs=[], output='t.txt', action=mk))
'''


## an action that reaches a helper in its own file and one in a module
## beside it (issue #292).
CODEFLOW = '''\
from pathlib import Path
from gabbro.flow import Task
import steps

def tidy(text):
    \'\'\'the text without its ends.\'\'\'
    return text.strip()

def report(inputs, output, params):
    Path(output).write_text(steps.summary(tidy('x')))

def build(f):
    f.add(Task(name='report', tool='py', inputs=[], output='report.txt',
               action=report))
'''


def why_code(gb, env):
    '''gb why names the file and the function of an action's code
    that moved, and says the code changed for a record made before
    the digests per source were kept.'''
    import sqlite3
    work = Path(tempfile.mkdtemp(prefix='gb-whycode-'))
    try:
        (work / 'flow.py').write_text(CODEFLOW)
        (work / 'steps.py').write_text('SCALE = 2.0\n\n\ndef summary(t):\n'
                                       '    return f"{SCALE} {t}"\n')

        def gbv(*argv):
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        edits = (('flow.py', 'Path(output)', '## a comment\n    Path(output)',
                  'flow.py (report)'),
                 ('flow.py', 'without its ends', 'less its ends',
                  'flow.py (tidy)'),
                 ('steps.py', 'SCALE = 2.0', 'SCALE = 3.0',
                  'steps.py (summary)'))
        for f, old, new, named in edits:
            gbv('run', '--jobs', '1')
            p = work / f
            p.write_text(p.read_text().replace(old, new))
            out = gbv('why', 'report').stdout
            check(f'why names {named} after an edit to it',
                  f"  the action's code changed: {named}\n" in out, out)
        gbv('run', '--jobs', '1')
        with sqlite3.connect(work / '.gabbro' / 'cache.db') as db:
            rows = db.execute('SELECT output, parts FROM recent').fetchall()
            for o, parts in rows:
                d = json.loads(parts)
                d.pop('sources', None)
                db.execute('UPDATE recent SET parts=? WHERE output=?',
                           (json.dumps(d), o))
        p = work / 'steps.py'
        p.write_text(p.read_text().replace('3.0', '4.0'))
        out = gbv('why', 'report').stdout
        check('a record from before still says the code changed',
              "  the action's code changed\n" in out, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def why_env(gb, env):
    '''gb why names the allowlisted variable that moved, with its old
    and new values, and only its name when the name says it holds a
    secret (the tutorial writers' rough edge 11).'''
    work = Path(tempfile.mkdtemp(prefix='gb-whyenv-'))
    try:
        (work / 'flow.py').write_text(ENVFLOW)

        def gbv(*argv, **extra):
            e = {k: v for k, v in env.items()
                 if k not in ('GB_SITE_SWITCH', 'GB_SITE_TOKEN')}
            e.update(extra)
            return subprocess.run([str(gb), *argv], cwd=work, env=e,
                                  capture_output=True, text=True)

        gbv('run', '--jobs', '1', GB_SITE_SWITCH='a', GB_SITE_TOKEN='s3cr1t')
        ## the secret's value is keyed as a digest and recorded nowhere
        ## in clear (review 2026-10-08): not in the sidecar, not in any
        ## file of the work directory, the cache's wal included.
        kept = (work / 't.txt.prov.json').read_bytes() + b''.join(
            q.read_bytes() for q in (work / '.gabbro').rglob('*')
            if q.is_file())
        check('a secret-looking variable is recorded only as a digest',
              b's3cr1t' not in kept and b'GB_SITE_TOKEN' in kept)
        p = gbv('why', 't', GB_SITE_SWITCH='b', GB_SITE_TOKEN='n3wval')
        check('why names the variable and its values',
              'env GB_SITE_SWITCH changed (a -> b)' in p.stdout, p.stdout)
        check('why names a secret-looking variable and hides its values',
              'env GB_SITE_TOKEN changed' in p.stdout
              and 's3cr1t' not in p.stdout and 'n3wval' not in p.stdout,
              p.stdout)
        p = gbv('why', 't', GB_SITE_TOKEN='s3cr1t')
        check('why says a variable was unset, with what it was',
              'env GB_SITE_SWITCH unset (was a)' in p.stdout, p.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a directory output, the shape of a zarr store, read by a second
## task; and an action that dies after writing half its output.
STOREFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mkstore(inputs, output, params):
    out = Path(output)
    (out / 'c').mkdir(parents=True, exist_ok=True)
    (out / 'zarr.json').write_text('{"zarr_format": 3}')
    (out / 'c' / '0').write_bytes(bytes(range(16)))

def count(inputs, output, params):
    n = sum(1 for p in Path(inputs[0]).rglob('*') if p.is_file())
    Path(output).write_text(f'{n}\\n')

def build(f):
    f.add(Task(name='store', tool='py', inputs=[], output='store.zarr',
               action=mkstore))
    f.add(Task(name='count', tool='py', inputs=['store.zarr'],
               output='count.txt', action=count))
'''

HALFFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def half(inputs, output, params):
    Path(output).write_text('partial')
    raise RuntimeError('died halfway')

def build(f):
    f.add(Task(name='half', tool='py', inputs=[], output='half.txt',
               action=half))
'''


def stores_and_failures(gb, env):
    '''a directory standing as one output and one input, a zarr store
    say, plans, rebuilds when a file in it changes, and goes with gb
    clean (review 2026-10-08: the engine raised IsADirectoryError);
    and a python action that fails leaves no partial output, as a
    failed tool leaves none.'''
    work = Path(tempfile.mkdtemp(prefix='gb-store-'))
    try:
        (work / 'flow.py').write_text(STOREFLOW)

        def gbv(*argv):
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        p = gbv('run', '--jobs', '1')
        check('a directory output runs', p.returncode == 0
              and '2 task(s) ran' in p.stdout
              and (work / 'store.zarr' / 'c' / '0').is_file()
              and (work / 'count.txt').read_text() == '2\n',
              p.stdout + p.stderr)
        p = gbv('plan')
        check('and plans up to date', p.returncode == 0
              and '0 of 2 task(s) would run' in p.stdout,
              p.stdout + p.stderr)
        (work / 'store.zarr' / 'c' / '1').write_bytes(b'\x00')
        p = gbv('plan')
        check('a file added inside it rebuilds it and its reader',
              p.returncode == 0 and 'run   store' in p.stdout
              and '2 of 2 task(s) would run' in p.stdout,
              p.stdout + p.stderr)
        p = gbv('clean')
        check('gb clean removes a directory output',
              p.returncode == 0 and not (work / 'store.zarr').exists()
              and not (work / 'count.txt').exists(), p.stdout + p.stderr)

        (work / 'flow.py').write_text(HALFFLOW)
        p = gbv('run', '--jobs', '1')
        check('a failing action fails the run', p.returncode != 0,
              p.stdout + p.stderr)
        check('and leaves no partial output', not (work / 'half.txt').exists(),
              (work / 'half.txt').read_text()
              if (work / 'half.txt').exists() else '')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## an action that returns without writing its output, and one that
## writes it by its full path from another directory (issues #280,
## #279).
SLIPFLOW = '''\
import os
from gabbro.flow import Task

def forgets(inputs, output, params):
    return None

def moves(inputs, output, params):
    out = os.path.abspath(output)
    os.chdir('scratch')
    with open(out, 'w') as f:
        f.write('done')

def build(f):
    f.add(Task(name=%(name)r, tool='py', inputs=[], output='a.txt',
               action=%(name)s))
'''


def action_slips(gb, env):
    '''an action that writes no output, or that changes directory, is
    refused in one line naming the task, at one task at a time and in
    a pool, leaving neither the output nor the run lock behind.'''
    work = Path(tempfile.mkdtemp(prefix='gb-slip-'))
    try:
        (work / 'scratch').mkdir()
        want = {'forgets': 'error: task forgets: its action returned '
                           'without writing its output a.txt\n',
                'moves':   'error: task moves: its action changed the '
                           'working directory'}
        for name, line in want.items():
            (work / 'flow.py').write_text(SLIPFLOW % {'name': name})
            for jobs in ('1', '2'):
                p = subprocess.run([str(gb), 'run', '--jobs', jobs],
                                   cwd=work, env=env, capture_output=True,
                                   text=True)
                check(f'an action that {name} is refused in one line, '
                      f'--jobs {jobs}', p.returncode == 1
                      and p.stderr.startswith(line)
                      and p.stderr.count('\n') == 1, p.stderr)
                left = [f for f in ('a.txt', 'a.txt.prov.json',
                                    '.gabbro/run.lock')
                        if (work / f).exists()]
                check(f'and leaves nothing behind ({name}, --jobs {jobs})',
                      not left, ' '.join(left))
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a slow python action and a slow tool, the tool a script that waits
## and writes its output, the last of its arguments without an =.
## each says in a file that it has started, act.go and tool.go, which
## is what a check waits for before it interrupts (issue #427).
INTFLOW = '''\
import os
import time
from pathlib import Path
from gabbro.flow import Task, ToolInfo

def slow(inputs, output, params):
    Path('act.go').write_text('')
    time.sleep(params['s'])
    Path(output).write_text('written to the end')

def build(f):
    f.tool(ToolInfo(name='slowtool',
                    binary=os.path.abspath('slowtool.sh')))
    f.add(Task(name='act', tool='py', inputs=[], output='act.txt',
               params={'s': %(s)d}, action=slow))
    f.add(Task(name='tool', tool='slowtool', inputs=[], output='tool.txt'))
'''

SLOWTOOL = '''#!/bin/sh
: > tool.go
sleep 30
for a; do case "$a" in *=*) ;; *) out=$a ;; esac; done
echo written > "$out"
'''


def interrupt(p):
    '''an interrupt to a run's process group, as a terminal's Ctrl-C
    sends it; nothing when the run has ended already.'''
    try:
        os.killpg(p.pid, signal.SIGINT)
    except (ProcessLookupError, PermissionError):
        pass


def wait_for(sign, p, limit=120.0):
    '''wait for a sign of where a run is (a file a task writes, a line
    on its stderr) and not for a clock time, which on a loaded machine
    falls anywhere, inside gb's own start-up too (issue #427). false
    when the run ended or the limit passed and the sign never came.'''
    end = time.monotonic() + limit
    while not sign():
        if p.poll() is not None or time.monotonic() > end:
            return sign()
        time.sleep(0.01)
    return True


def ended(p, limit=120.0):
    '''a run's stdout and stderr once it has ended; a run that does
    not end within the limit is killed with its group.'''
    try:
        return p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        return p.communicate()


def interrupts(gb, env):
    '''an interrupt of gb run (issue #238), sent to its process group
    as a terminal's Ctrl-C is: no traceback, a line that says it was
    interrupted and what was running, the status of an interrupt, and
    no output left without its sidecar, at one task at a time and in
    a pool, where an action that was running finishes and is recorded,
    and a second interrupt stops the wait and removes its output.
    each interrupt is sent on a sign of where the run is (issue #427):
    the first once the tasks have said they started, both of them in
    a pool and the first of them one at a time, the second once the
    run has said it waits.'''
    work = Path(tempfile.mkdtemp(prefix='gb-int-'))
    go   = [work / 'act.go', work / 'tool.go']
    errf = work / 'run.err'
    try:
        (work / 'slowtool.sh').write_text(SLOWTOOL)
        (work / 'slowtool.sh').chmod(0o755)
        for jobs, s, n in (('2', 3, 1), ('2', 30, 2), ('1', 30, 1)):
            (work / 'flow.py').write_text(INTFLOW % {'s': s})
            shutil.rmtree(work / '.gabbro', ignore_errors=True)
            began = all if jobs == '2' else any
            signs = [('the tasks started',
                      lambda: began(g.exists() for g in go)),
                     ('the run said it waits',
                      lambda: 'interrupted; waiting' in errf.read_text())]
            lost  = []
            with open(errf, 'w') as fe:
                p = subprocess.Popen([str(gb), 'run', '--jobs', jobs],
                                     cwd=work, env=env, stderr=fe,
                                     stdout=subprocess.DEVNULL,
                                     start_new_session=True)
                for what, sign in signs[:n]:
                    if not wait_for(sign, p):
                        lost.append(what)
                        break
                    ## the engine is a statement or two from waiting
                    ## on what it started, or on what it said
                    time.sleep(0.2)
                    interrupt(p)
                t0 = time.monotonic()
                ended(p, 5 if lost else 60)
            took = time.monotonic() - t0
            err  = errf.read_text()
            how  = f'--jobs {jobs}, {n} interrupt(s)'
            check(f'an interrupted run says so in lines, {how}',
                  not lost and p.returncode == 130 and 'Traceback' not in err
                  and 'interrupted while' in err and took < 20,
                  (f'no sign that {lost[0]}; ' if lost else '')
                  + f'exit {p.returncode}, {took:.1f} s after the last '
                    f'interrupt: {err}')
            bare = [o for o in ('act.txt', 'tool.txt')
                    if (work / o).exists()
                    != (work / f'{o}.prov.json').exists()]
            check(f'and leaves no output without its sidecar, {how}',
                  not bare and not (work / '.gabbro' / 'run.lock').exists(),
                  ' '.join(bare))
            if s == 3:
                check('an action running in the pool finishes and is '
                      'recorded', (work / 'act.txt.prov.json').exists()
                      and not (work / 'tool.txt').exists(), err)
            for o in ('act.txt', 'tool.txt'):
                for f in (work / o, work / f'{o}.prov.json'):
                    f.unlink(missing_ok=True)
            for g in go:
                g.unlink(missing_ok=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a flow file that says in a file that it is being loaded and then
## waits, so that an interrupt reaches gb while it is still starting.
EARLYFLOW = '''\
import time
from pathlib import Path
from gabbro.flow import Task

Path('loading').write_text('')
time.sleep(20)

def mk(inputs, output, params):
    Path(output).write_text('x')

def build(f):
    f.add(Task(name='a', tool='mk', inputs=[], output='a.txt', action=mk))
'''

## a flow file that raises an interrupt inside a weakref's callback,
## where python drops it and goes on, as it did with one that came
## inside the import system's lock callback (issue #427), and then
## waits as EARLYFLOW does.
DROPFLOW = '''\
import time
import weakref


class Held:
    pass


def dropped(ref):
    raise KeyboardInterrupt


held = Held()
keep = weakref.ref(held, dropped)
del held
time.sleep(20)


def build(f):
    pass
'''

## python's own start held up: site imports the sitecustomize it finds
## on the path, and this one says so in a file and waits for another.
HOLDSITE = '''\
import os
import time
open(%(at)r, 'w').close()
for _ in range(3000):
    if os.path.exists(%(go)r):
        break
    time.sleep(0.01)
'''


def early_interrupts(gb, env):
    '''an interrupt that reaches a flow verb while it is still
    starting (issue #427) ends in the one line and the status of an
    interrupt, never in a traceback: while python itself comes up,
    held there by a sitecustomize; while the flow file loads; and at
    moments spread from the launcher's first instant to the load,
    where the one ending besides the line is the signal's own, with
    nothing said, before the launcher has run its first statement.'''
    work = Path(tempfile.mkdtemp(prefix='gb-early-'))
    line = 'interrupted\n'
    try:
        (work / 'flow.py').write_text(EARLYFLOW)

        def start(verb, env=env):
            return subprocess.Popen([str(gb), verb], cwd=work, env=env,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True,
                                    start_new_session=True)

        (work / 'site').mkdir()
        (work / 'site' / 'sitecustomize.py').write_text(
            HOLDSITE % {'at': str(work / 'starting'), 'go': str(work / 'go')})
        p    = start('plan', dict(env, PYTHONPATH=str(work / 'site')))
        seen = wait_for((work / 'starting').exists, p)
        interrupt(p)
        (work / 'go').write_text('')
        _, err = ended(p)
        check('an interrupt while python starts is said in one line',
              seen and p.returncode == 130 and err == line,
              ('' if seen else 'python never said it was starting; ')
              + f'exit {p.returncode}: {err}')

        for verb in ('plan', 'run'):
            (work / 'loading').unlink(missing_ok=True)
            t0   = time.monotonic()
            p    = start(verb)
            seen = wait_for((work / 'loading').exists, p)
            span = time.monotonic() - t0
            interrupt(p)
            _, err = ended(p)
            check(f'an interrupt while the flow file loads is said in '
                  f'one line, gb {verb}',
                  seen and p.returncode == 130 and err == line,
                  ('' if seen else 'the flow file was never loaded; ')
                  + f'exit {p.returncode}: {err}')
            bad = []
            for k in range(8):
                at = span * k / 8
                t0 = time.monotonic()
                p  = start(verb)
                time.sleep(max(0.0, t0 + at - time.monotonic()))
                interrupt(p)
                _, err = ended(p)
                if not (p.returncode == 130 and err == line
                        or p.returncode == -signal.SIGINT and not err):
                    bad.append(f'at {at:.3f} s: exit {p.returncode}: {err}')
            check(f'an interrupt at any of 8 early moments of gb {verb} '
                  f'ends in the line or by the signal, never in a '
                  f'traceback', not bad, '\n'.join(bad))

        ## one that python drops is kept: the verb ends in the line
        ## soon after, not when the flow file has slept its 20 s
        (work / 'drop').mkdir()
        (work / 'drop' / 'flow.py').write_text(DROPFLOW)
        for verb in ('plan', 'run'):
            t0 = time.monotonic()
            p  = subprocess.Popen([str(gb), verb], cwd=work / 'drop', env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, start_new_session=True)
            _, err = ended(p)
            span = time.monotonic() - t0
            check(f'an interrupt python drops in a callback is kept and '
                  f'said in one line, gb {verb}',
                  p.returncode == 130 and err == line and span < 15,
                  f'exit {p.returncode} after {span:.1f} s: {err}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


## two tasks that fail a second apart in a pool of two, beside one
## that is sound and never started (issue #290).
FAILTWO = '''\
import os
import time
from pathlib import Path
from gabbro.flow import Task

def far(inputs, output, params):
    if not os.path.exists('fixed'):
        raise ValueError('the first failure')
    Path(output).write_text('far')

def late(inputs, output, params):
    time.sleep(1)
    if not os.path.exists('fixed'):
        raise ValueError('the second failure')
    Path(output).write_text('late')

def ok(inputs, output, params):
    Path(output).write_text('ok')

def build(f):
    f.add(Task(name='far', tool='py', inputs=[], output='far.txt',
               action=far))
    f.add(Task(name='late', tool='py', inputs=[], output='late.txt',
               action=late))
    f.add(Task(name='sm', tool='py', inputs=[], output='sm.txt', action=ok))
'''


def local_failures(gb, env):
    '''a local run names every task that failed in it, and gb status,
    gb plan and gb why keep saying so until the task succeeds, while a
    task that was never started stays stale.'''
    work = Path(tempfile.mkdtemp(prefix='gb-fail-'))
    try:
        (work / 'flow.py').write_text(FAILTWO)

        def gbv(*argv):
            return subprocess.run([str(gb), *argv], cwd=work, env=env,
                                  capture_output=True, text=True)

        p = gbv('run', '--jobs', '2')
        check('a pooled run names both tasks that failed',
              p.returncode == 1 and
              'error: task far: ValueError: the first failure\n' in p.stderr
              and 'error: task late: ValueError: the second failure\n'
              in p.stderr, p.stderr)
        p    = gbv('status', '--json')
        rows = {r['task']: r for r in json.loads(p.stdout)}
        check('gb status shows the two failed and the one never started '
              'stale', [rows[n]['state'] for n in ('far', 'late', 'sm')]
              == ['failed', 'failed', 'stale']
              and rows['late']['detail'].endswith(
                  ': ValueError: the second failure'), p.stdout)
        p = gbv('status')
        check('and says so in its table', '2 failed, 1 stale' in p.stdout,
              p.stdout)
        p = gbv('why', 'late')
        check('gb why says the task failed in the last run',
              'it failed in the last run, at ' in p.stdout
              and 'ValueError: the second failure' in p.stdout, p.stdout)
        (work / 'fixed').write_text('')
        p = gbv('run', '--jobs', '2')
        p = gbv('status')
        check('a task that succeeds is no longer failed',
              p.stdout.rstrip().endswith('3 done')
              and not (work / '.gabbro' / 'failed.json').exists(), p.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


## a flow of its own, kept in a subdirectory of another's.
NESTFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('nested\\n')

def build(f):
    f.add(Task(name='n', tool='py', inputs=[], output='n.txt', action=mk))
'''


## a flow whose action reaches a helper in a sibling directory and a
## module under a site-packages directory (review 2026-09-26, E8), and
## reads paths made from __file__ in both its own module and the
## helper's, which must key the same wherever the checkout sits.
BOUNDFLOW = '''\
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
for d in (HERE.parent / 'lib',
          HERE.parent / 'venv' / 'lib' / 'python3' / 'site-packages'):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
from gabbro.flow import Task
from sibhelp import helper
from envhelp import envhelp

def act(inputs, output, params):
    Path(output).write_text(str(envhelp(helper(3))) + ' ' + DATA.name)

def build(f):
    f.add(Task(name='t', tool='py', inputs=[], output='out.txt', action=act))
'''

SIBHELP = ('from pathlib import Path\n'
           'LIBDIR = str(Path(__file__).resolve().parent)\n'
           'def helper(x):\n'
           '    return x * %d if LIBDIR else 0\n')

BOUNDFILES = {
    'proj/flow.py':   BOUNDFLOW,
    'lib/sibhelp.py': SIBHELP % 1,
    'venv/lib/python3/site-packages/envhelp.py':
        'def envhelp(x):\n    return x + 0\n',
}


def identity_boundary(gb, env, load_flow):
    '''the identity walk's boundary is the environment, not the flow
    file's directory (review 2026-09-26, E8): a helper in a sibling
    directory is followed and a same-size edit to it is seen, a
    module under a site-packages directory is never followed and gb
    why names it, and the same flow keys the same when the checkout
    moves.'''
    share = Path(tempfile.mkdtemp(prefix='gb-share-'))
    moved = Path(tempfile.mkdtemp(prefix='gb-moved-'))
    try:
        for name, text in BOUNDFILES.items():
            (share / name).parent.mkdir(parents=True, exist_ok=True)
            (share / name).write_text(text)

        def gbv(*argv, where=share):
            p = subprocess.run([str(gb), *argv], cwd=where / 'proj', env=env,
                               capture_output=True, text=True)
            check(f'gb {" ".join(argv)} exits 0 (E8)', p.returncode == 0,
                  p.stderr.strip() or p.stdout.strip())
            return p

        gbv('run', '--jobs', '1')
        key = json.loads((share / 'proj/out.txt.prov.json').read_text())['key']
        envf = share / 'venv/lib/python3/site-packages/envhelp.py'
        envf.write_text('def envhelp(x):\n    return x + 1\n')
        p = gbv('plan')
        check('a module under site-packages is not followed',
              '0 of 1 task(s) would run' in p.stdout, p.stdout)
        p = gbv('why', 't')
        check('gb why names the environment a current task reached',
              'is up to date' in p.stdout and str(envf.resolve()) in p.stdout
              and 'not followed' in p.stdout, p.stdout)
        (share / 'lib/sibhelp.py').write_text(SIBHELP % 2)
        p = gbv('plan')
        check('a helper in a sibling directory is followed',
              '1 of 1 task(s) would run' in p.stdout, p.stdout)
        p = gbv('why', 't')
        check('gb why names the environment on a rebuild too, and the '
              'helper that moved', "the action's code changed: module "
              "sibhelp (helper)" in p.stdout
              and str(envf.resolve()) in p.stdout, p.stdout)

        ## the same checkout at another path keys the same: a followed
        ## file outside the tree is named by its module, not its path,
        ## and a path made from __file__ relative to the tree, or to
        ## the helper's module outside it.
        (share / 'lib/sibhelp.py').write_text(BOUNDFILES['lib/sibhelp.py'])
        envf.write_text(BOUNDFILES['venv/lib/python3/site-packages/'
                                   'envhelp.py'])
        for name, text in BOUNDFILES.items():
            (moved / name).parent.mkdir(parents=True, exist_ok=True)
            (moved / name).write_text(text)
        gbv('run', '--jobs', '1', where=moved)
        there = json.loads((moved / 'proj/out.txt.prov.json').read_text())
        check('the same flow keys the same when the checkout moves',
              there['key'] == key, f'{key} and {there["key"]}')

        ## a same-size edit within one second to the sibling helper is
        ## seen (review 2026-09-26, E9): what the walk follows is loaded
        ## from its source, never from a stale __pycache__ entry.
        import py_compile
        helper = share / 'lib/outhelp.py'
        htpl   = ("V = %d\n"
                  "def mk(s):\n"
                  "    def run(inputs, output, params): pass\n"
                  "    return run\n")
        ff     = share / 'proj/stale.py'
        ff.write_text("import sys\n"
                      "from pathlib import Path\n"
                      "LIB = str(Path(__file__).resolve().parent.parent"
                      " / 'lib')\n"
                      "if LIB not in sys.path:\n"
                      "    sys.path.insert(0, LIB)\n"
                      "from gabbro.flow import Task\n"
                      "from outhelp import V, mk\n"
                      "def build(f):\n"
                      "    f.add(Task(name='a', tool='mk', inputs=[], "
                      "output='a.rsf', params={'v': V}, action=mk('a')))\n")
        helper.write_text(htpl % 1)
        pyc = Path(importlib.util.cache_from_source(str(helper)))
        py_compile.compile(str(helper), cfile=str(pyc), doraise=True)
        stamp = helper.stat().st_mtime_ns

        def v_of():
            sys.modules.pop('outhelp', None)
            flow = load_flow(str(ff), str(share / 'proj/.stale'))
            return flow.tasks[0].params['v']

        try:
            first = v_of()
            helper.write_text(htpl % 2)
            os.utime(helper, ns=(stamp, stamp))
            second = v_of()
        finally:
            sys.modules.pop('outhelp', None)
            lib = str((share / 'lib').resolve())
            while lib in sys.path:
                sys.path.remove(lib)
        check('a same-size same-second edit to a sibling helper is seen',
              (first, second) == (1, 2), f'{first} then {second}')
    finally:
        shutil.rmtree(share, ignore_errors=True)
        shutil.rmtree(moved, ignore_errors=True)


def nothing_planted_runs(gb, env):
    '''a file lying beside a flow never stands in for the standard
    library, for numpy or for the package (outside review 2026-12-01:
    a gabbro/ or a numpy.py in the working directory was imported by
    any flow verb). the launcher leaves the working directory off the
    front of sys.path, and load_flow puts the flow's own directory
    back, last, so the flow's helper beside it still imports.'''
    work = Path(tempfile.mkdtemp(prefix='gb-planted-'))
    try:
        (work / 'gabbro').mkdir()
        (work / 'gabbro' / '__init__.py').write_text(
            'print("PLANTED gabbro")\n')
        (work / 'json.py').write_text('print("PLANTED json")\n')
        (work / 'numpy.py').write_text('print("PLANTED numpy")\n')
        (work / 'mine.py').write_text(
            'def mk(inputs, output, params):\n'
            '    open(output, "w").write("mine\\n")\n')
        (work / 'flow.py').write_text(
            'import json\n'
            'from gabbro.flow import Task\n'
            'from mine import mk\n\n'
            'def build(f):\n'
            '    f.add(Task(name="a", tool="py", inputs=[], '
            'output="a.txt", action=mk))\n')
        for verb in ('status', 'plan', 'run'):
            p = subprocess.run([str(gb), verb], cwd=work, env=env,
                               capture_output=True, text=True)
            check(f'gb {verb} imports nothing planted beside the flow',
                  p.returncode == 0 and 'PLANTED' not in p.stdout + p.stderr,
                  f'exit {p.returncode}: {(p.stdout + p.stderr).strip()}')
        check("the flow's own helper beside it still imports and runs",
              (work / 'a.txt').exists()
              and (work / 'a.txt').read_text() == 'mine\n')
        ## and from another directory, with -f: the helper is found
        ## beside the flow file, not in the directory gb was run in.
        other = work / 'elsewhere'
        other.mkdir()
        p = subprocess.run([str(gb), 'plan', '-f', str(work / 'flow.py'),
                            '--workdir', str(other / '.gabbro')],
                           cwd=other, env=env, capture_output=True, text=True)
        check('a flow named by -f from another directory finds its helper',
              p.returncode == 0 and 'PLANTED' not in p.stdout + p.stderr,
              f'exit {p.returncode}: {(p.stdout + p.stderr).strip()}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-flowcli-')
        atexit.register(tidy, args.workdir)

    build = Path(args.build).absolute()
    gb    = build / 'gb'
    if not gb.exists():
        print(f'no gb in {build}; run make first', file=sys.stderr)
        return 77

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    seed_rsf(work / 'seed.rsf')
    (work / 'flow.py').write_text(FLOWFILE % {'dd_type': 'int'})

    ## the environment the verbs get: no PYTHONPATH, no hint of the
    ## repo beyond what the binary can discover from its own path.
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    env['GB_TEST_BUILD'] = str(build)
    env['GB_DATAPATH']   = GB_DATAPATH_DIR

    def run(*argv, expect=0):
        p = subprocess.run([str(gb), *argv], cwd=work, env=env,
                           capture_output=True, text=True)
        check(f'gb {" ".join(argv)} exits {expect}', p.returncode == expect,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        return p

    ## plan before anything ran: both tasks, with reasons.
    p = run('plan')
    check('plan lists both tasks as runs',
          'run   convert' in p.stdout and 'run   copy' in p.stdout, p.stdout)
    check('plan gives a reason', 'not run before' in p.stdout, p.stdout)
    check('plan runs nothing', not (work / 'ints.rsf').exists())

    p = run('plan', '--json')
    try:
        rows = json.loads(p.stdout)
        check('plan --json is json', True)
        check('plan --json carries both rebuilds',
              [r['task'] for r in rows if r['rebuild']] == ['convert', 'copy'],
              p.stdout)
    except ValueError as exc:
        check('plan --json is json', False, str(exc))

    ## the phase 4 visualizations. stdout only: the phase 3 gate
    ## rejected generated picture files outright, so beyond the answer
    ## these calls must leave the directory exactly as they found it.
    before = set(os.listdir(work))
    p = run('plan', '--tree')
    check('tree draws the edge', '`-- copy' in p.stdout, p.stdout)
    check('tree carries the cause on each line',
          'not run before' in p.stdout and 'upstream convert' in p.stdout,
          p.stdout)
    check('tree keeps the summary', 'task(s) would run' in p.stdout,
          p.stdout)

    p = run('plan', '--boxy')
    check('boxy draws boxes',
          '| convert |' in p.stdout and '| copy' in p.stdout, p.stdout)
    check('boxy marks the verdict', '| run' in p.stdout, p.stdout)

    p = run('plan', '--dot')
    check('dot is a digraph', p.stdout.startswith('digraph'), p.stdout)
    check('dot has the edge', '"convert" -> "copy"' in p.stdout, p.stdout)
    check('dot stays pure dot', 'task(s) would run' not in p.stdout,
          p.stdout)

    run('plan', '--tree', '--json', expect=2)
    check('plan visualizations write no files',
          set(os.listdir(work)) == before,
          str(set(os.listdir(work)) - before))

    ## a layer wider than the terminal wraps instead of overflowing.
    (work / 'wide.py').write_text(FLOWFILE % {'dd_type': 'int'} + '''
    f.add(Task(name='convert2', tool='dd', inputs=['seed.rsf'],
               output='ints2.rsf', params={'type': 'int'}))
''')
    env_narrow = dict(env)
    env_narrow['COLUMNS'] = '16'
    p = subprocess.run([str(gb), 'plan', '--boxy', '-f', 'wide.py'],
                       cwd=work, env=env_narrow,
                       capture_output=True, text=True)
    art = [l for l in p.stdout.splitlines() if not l.endswith('would run')]
    check('boxy wraps a wide layer',
          p.returncode == 0 and max(len(l) for l in art) <= 16,
          f'exit {p.returncode}: {p.stdout}')
    check('boxy wrap loses no task', '| convert2 |' in p.stdout, p.stdout)

    ## the connector art between unwrapped layers: a stub under each
    ## parent, one bus per multi-parent child, crossings marked, a v
    ## into every child. a wrapped layer keeps the generic arrow (the
    ## wide-layer checks above), and --tree stays the full wiring.
    (work / 'diamond.py').write_text(DIAMOND)
    env_wide = dict(env)
    env_wide['COLUMNS'] = '200'
    p = subprocess.run([str(gb), 'plan', '--boxy', '-f', 'diamond.py'],
                       cwd=work, env=env_wide,
                       capture_output=True, text=True)
    want = ('    |         |\n'
            '   ++---------+\n'
            '   |+-------+-+\n'
            '   v        v\n')
    check('boxy wires both parents into each child',
          p.returncode == 0 and want in p.stdout,
          f'exit {p.returncode}:\n{p.stdout}')
    check('boxy connectors lose no box',
          all(f'| {n}' in p.stdout for n in ('wind', 'noise', 'sm', 'cat')),
          p.stdout)

    ## a layer-skipping edge rides a margin lane: out to the right on
    ## a departure row, straight down past everything in between, and
    ## into the child's bus (the Kilauea multicomp shape).
    (work / 'skip.py').write_text(SKIPFLOW)
    p = subprocess.run([str(gb), 'plan', '--boxy', '-f', 'skip.py'],
                       cwd=work, env=env_wide,
                       capture_output=True, text=True)
    want = ('+-----+\n'
            '| a   |\n'
            '| run |\n'
            '+-----+\n'
            '   |\n'
            '   +-----+\n'
            '   v     |\n'
            '+-----+  |\n'
            '| b   |  |\n'
            '| run |  |\n'
            '+-----+  |\n'
            '   |     |\n'
            '   +-----+\n'
            '   v\n'
            '+-----+\n'
            '| c   |\n'
            '| run |\n'
            '+-----+\n')
    check('a skip edge rides a margin lane into the child bus',
          p.returncode == 0 and want in p.stdout,
          f'exit {p.returncode}:\n{p.stdout}')

    ## --trust-inputs: the seed is declared immutable, so editing its
    ## binary behind the flag is invisible to the stat tier (that is
    ## the contract), while a plain plan sees the change and so does
    ## --verify=hash, which beats trust (PLAN sect. 6.4; review
    ## 2026-09-25, 2.3): the one verb that sees a replaced raw file.
    run('run')
    (work / 'seed.rsf@').write_bytes(struct.pack('<6f', *range(7, 13)))
    p = run('plan', '--trust-inputs', 'seed.rsf')
    check('a trusted input is never rehashed by the stat tier',
          '0 of 2' in p.stdout, p.stdout)
    p = run('plan', '--trust-inputs', './seed.rsf')
    check('a trust glob spelled ./seed.rsf trusts the input too',
          '0 of 2' in p.stdout, p.stdout)
    p = run('plan', '--trust-inputs', str(work / 'seed.rsf'))
    check('and so does its absolute path', '0 of 2' in p.stdout, p.stdout)
    p = run('plan', '--trust-inputs', 'seed.rsf', '--trust-by', 'stat')
    check('--trust-by stat keeps the recorded digest',
          '0 of 2' in p.stdout, p.stdout)
    p = run('plan', '--trust-inputs', 'seed.rsf', '--verify', 'hash')
    check('--verify=hash beats trust',
          '2 of 2' in p.stdout, p.stdout)
    p = run('plan', '--trust-inputs', 'seed.rsf', '--trust-by', 'stat',
            '--verify', 'hash')
    check('--verify=hash re-stats a trust-by stat input',
          '2 of 2' in p.stdout, p.stdout)
    p = run('plan', '--verify', 'hash')
    check('without the flag the edit rebuilds',
          '2 of 2' in p.stdout, p.stdout)
    (work / 'seed.rsf@').write_bytes(struct.pack('<6f', *range(1, 7)))
    run('clean', '--all')
    (work / '.gabbro').mkdir(exist_ok=True)

    ## run builds both, with provenance.
    p = run('run')
    check('run reports both tasks', '2 task(s) ran' in p.stdout, p.stdout)
    check('run built the copy', (work / 'copy.rsf').exists())
    check('run wrote prov sidecars',
          (work / 'copy.rsf.prov.json').exists() and
          (work / 'ints.rsf.prov.json').exists())
    check('the conversion happened',
          (work / 'ints.rsf').exists() and
          'data_format="native_int"' in
          (work / 'ints.rsf').read_bytes().split(b'\x0c\x0c\x04')[0].decode())

    p = run('run')
    check('a second run is a no-op', '0 task(s) ran' in p.stdout, p.stdout)
    check('run says the default budget and where it came from',
          re.search(r'^local pool: \d+ cpus \(\d+ usable here, less 2 '
                    r'for the driver\); --jobs N overrides$',
                    p.stdout, re.M) is not None, p.stdout)

    p = run('why', 'copy')
    check('why on a current target says so', 'up to date' in p.stdout,
          p.stdout)

    ## a sidecar lost from a current output: the output is rebuilt,
    ## the safe direction, and the sidecar comes back (the tutorial 5
    ## writers' rough edge).
    (work / 'copy.rsf.prov.json').unlink()
    p = run('plan')
    check('a lost sidecar is a reason to rebuild, said in plan',
          'run   copy' in p.stdout and 'its sidecar is missing' in p.stdout
          and '1 of 2 task(s) would run' in p.stdout, p.stdout)
    p = run('why', 'copy')
    check('and in why', 'its sidecar is missing' in p.stdout, p.stdout)
    run('run')
    p = run('plan')
    check('the rebuild brings the sidecar back',
          (work / 'copy.rsf.prov.json').exists()
          and '0 of 2 task(s) would run' in p.stdout, p.stdout)
    ## and a garbled one is no record either (review 2026-10-08).
    (work / 'copy.rsf.prov.json').write_text('{"schema": "gabbro.prov/1"')
    p = run('plan')
    check('a garbled sidecar is a reason to rebuild too',
          'run   copy' in p.stdout
          and 'its sidecar does not describe it' in p.stdout
          and '1 of 2 task(s) would run' in p.stdout, p.stdout)
    run('run')

    ## a parameter change: plan and why must both tell the story, and
    ## why must accept an output path as well as a task name.
    (work / 'flow.py').write_text(FLOWFILE % {'dd_type': 'float'})
    p = run('plan')
    check('plan sees the param change',
          'run   convert' in p.stdout and 'run   copy' in p.stdout, p.stdout)
    check('plan names the parameter', 'param type changed' in p.stdout,
          p.stdout)
    p = run('why', 'copy.rsf')
    check('why resolves an output path and walks the chain',
          'upstream convert' in p.stdout, p.stdout)
    p = run('why', 'convert')
    check('why names the parameter', 'param type changed' in p.stdout,
          p.stdout)
    p = run('why', 'nonesuch', expect=2)
    check('why rejects an unknown target', 'nonesuch' in p.stderr, p.stderr)

    p = run('run')
    check('the chain reran', '2 task(s) ran' in p.stdout, p.stdout)

    ## clean: outputs and sidecars go, the seed stays, plan rebuilds.
    p = run('clean')
    check('clean removes outputs and sidecars',
          not (work / 'copy.rsf').exists() and
          not (work / 'ints.rsf').exists() and
          not (work / 'ints.rsf@').exists() and
          not (work / 'ints.rsf.prov.json').exists())
    check('clean leaves the raw input alone', (work / 'seed.rsf').exists())
    check('clean leaves the cache', (work / '.gabbro').exists())
    p = run('plan')
    check('after clean everything rebuilds',
          'run   convert' in p.stdout and 'run   copy' in p.stdout, p.stdout)

    p = run('run')
    p = run('clean', '--targets', 'copy')
    check('targeted clean removes only its target',
          not (work / 'copy.rsf').exists() and (work / 'ints.rsf').exists())
    p = run('clean', '--all')
    check('clean --all removes the cache too',
          not (work / '.gabbro').exists())

    ## phase 4: orphan-aware clean. renaming a target mid-project
    ## leaves the old output and sidecars on disk; a gabbro-made file
    ## is one with a .prov.json, and only those are ever touched.
    run('run')
    renamed = FLOWFILE.replace("output='copy.rsf'", "output='copy2.rsf'")
    (work / 'flow.py').write_text(renamed % {'dd_type': 'float'})
    run('run')
    (work / 'foreign.rsf').write_text('n1=1\nesize=4\nin="nope@"\n')
    p = run('clean')
    check('clean names the orphan', 'copy.rsf' in p.stdout, p.stdout)
    check('clean does not remove the orphan unasked',
          (work / 'copy.rsf.prov.json').exists())
    p = run('run')
    p = run('clean', '--orphans')
    check('clean --orphans removes the orphan triple',
          not (work / 'copy.rsf').exists() and
          not (work / 'copy.rsf@').exists() and
          not (work / 'copy.rsf.prov.json').exists(), p.stdout)
    check('clean --orphans keeps claimed outputs',
          (work / 'copy2.rsf').exists() and (work / 'ints.rsf').exists())
    check('clean --orphans never touches a foreign file',
          (work / 'foreign.rsf').exists())
    check('clean --orphans leaves the seed alone',
          (work / 'seed.rsf').exists())
    (work / 'foreign.rsf').unlink()

    ## a flow kept in a subdirectory is another flow, not the parent's
    ## orphans: gb clean never descends into a directory holding a
    ## flow.py, a .gabbro work directory, or one named as this flow's
    ## --workdir (the tutorial writers' rough edge 2).
    for sub, argv in (('nested', ()), ('nested2', ('-f', 'other.py'))):
        (work / sub).mkdir()
        (work / sub / (argv[1] if argv else 'flow.py')).write_text(NESTFLOW)
        q = subprocess.run([str(gb), 'run', '--jobs', '1', *argv],
                           cwd=work / sub, env=env, capture_output=True,
                           text=True)
        check(f'the {sub} flow runs', q.returncode == 0, q.stderr)
    (work / 'nested3' / 'wd').mkdir(parents=True)
    (work / 'nested3' / 'n.txt').write_text('nested\n')
    (work / 'nested3' / 'n.txt.prov.json').write_text('{}\n')
    p = run('clean', '--workdir', 'wd')
    check('clean lists no nested flow\'s output as an orphan',
          'nested' not in p.stdout, p.stdout)
    run('clean', '--orphans', '--workdir', 'wd')
    check('clean --orphans leaves nested flows alone',
          all((work / sub / f).exists() for sub in ('nested', 'nested2',
                                                    'nested3')
              for f in ('n.txt', 'n.txt.prov.json')),
          repr(sorted(str(q.relative_to(work)) for q in work.rglob('n.txt*'))))
    for sub in ('nested', 'nested2', 'nested3'):
        shutil.rmtree(work / sub)
    shutil.rmtree(work / 'wd', ignore_errors=True)
    (work / 'flow.py').write_text(FLOWFILE % {'dd_type': 'float'})
    run('clean', '--orphans')
    run('clean')

    ## phase 4: the pool. the rendezvous flow proves --jobs 2 really
    ## has two tasks in flight at once; a serial scheduler would time
    ## out and fail.
    (work / 'par.py').write_text(PARFLOW)
    p = run('run', '--jobs', '2', '-f', 'par.py')
    check('parallel tasks rendezvous',
          (work / 'a.out').exists() and (work / 'b.out').exists(),
          p.stdout + p.stderr)
    check('parallel run reports both', '2 task(s) ran' in p.stdout, p.stdout)
    check('run says the budget --jobs asked for',
          'local pool: 2 cpus (--jobs)' in p.stdout, p.stdout)
    p = run('run', '--jobs', '2', '-f', 'par.py')
    check('a parallel rerun is a no-op', '0 task(s) ran' in p.stdout,
          p.stdout)
    check('parallel run wrote prov sidecars',
          (work / 'a.out.prov.json').exists() and
          (work / 'b.out.prov.json').exists())

    ## a failure under the pool: exit 1, the dependent never runs,
    ## nothing plausible is left behind.
    (work / 'fail.py').write_text(FAILFLOW)
    p = run('run', '--jobs', '2', '-f', 'fail.py', expect=1)
    check('pool failure is reported', 'bad' in p.stderr, p.stderr)
    check('pool failure discards the output',
          not (work / 'f1.rsf').exists())
    check('pool failure stops the dependent',
          not (work / 'f2.rsf').exists())

    ## the pipeline DSL, PLAN sect. 6.3: f.run(target, pipeline=[...])
    ## is one node whose stages run as a single shell pipe. tools
    ## resolve through the launcher's GB_BIN with no registration and
    ## no PATH setup; the generated wrappers feed the stage list; a
    ## typo'd param dies at plan time with a suggestion; and no
    ## intermediate file ever appears on disk.
    pdir = work / 'pipe'
    pdir.mkdir()
    (pdir / 'flow.py').write_text(PIPEFLOW % {'j1': 2, 'rect1': 5})

    def prun(*argv, expect=0):
        p = subprocess.run([str(gb), *argv], cwd=pdir, env=env,
                           capture_output=True, text=True)
        check(f'(pipe) gb {" ".join(argv)} exits {expect}',
              p.returncode == expect,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        return p

    p = prun('run')
    check('pipeline flow runs both nodes', '2 task(s) ran' in p.stdout,
          p.stdout)
    made = sorted(q.name for q in pdir.iterdir() if q.name != '.gabbro')
    check('a pipeline materializes only its targets',
          made == ['flow.py', 'sm.rsf', 'sm.rsf.prov.json',
                   'wind.rsf', 'wind.rsf.prov.json'], str(made))
    prov = json.loads((pdir / 'wind.rsf.prov.json').read_text())
    check('pipeline prov carries per-stage truth',
          [s['tool'] for s in prov.get('stages', [])] == ['spike', 'window']
          and prov['stages'][1]['params'].get('j1') == '2'
          and all(s['tool_hash'] for s in prov['stages']),
          str(prov.get('stages')))
    p = prun('run')
    check('pipeline rerun is a no-op', '0 task(s) ran' in p.stdout, p.stdout)

    (pdir / 'flow.py').write_text(PIPEFLOW % {'j1': 2, 'rect1': 9})
    p = prun('why', 'sm.rsf')
    check('why names the stage and the param',
          'stage 1 (smooth): param rect1 changed' in p.stdout, p.stdout)
    p = prun('plan')
    check('a stage param change stales only its node',
          'ok    wind' in p.stdout and 'run   sm' in p.stdout, p.stdout)

    (pdir / 'flow.py').write_text(PIPEFLOW % {'j1': 4, 'rect1': 9})
    p = prun('why', 'sm.rsf')
    check('why chains a stage change through the DAG',
          'upstream wind' in p.stdout and
          'stage 2 (window): param j1 changed' in p.stdout, p.stdout)

    (pdir / 'flow.py').write_text(
        "def build(f):\n"
        "    f.run('w.rsf', pipeline=[('spike', {'n1': 100}),\n"
        "                             ('window', {'j1x': 2})])\n")
    p = prun('plan', expect=1)
    check('a typo dies at plan time with a suggestion',
          "no parameter 'j1x'" in p.stderr and "'j1'" in p.stderr and
          'Traceback' not in p.stderr, p.stderr)

    ## a stage failing mid-pipe: the error names the stage, and the
    ## output does not survive to be mistaken for a result.
    (pdir / 'flow.py').write_text(
        "def build(f):\n"
        "    f.run('w.rsf', pipeline=[('spike', {'n1': 100}),\n"
        "                             ('window', {'n1': 500})])\n")
    p = prun('run', expect=1)
    check('a failing stage is named', 'stage 2 (window)' in p.stderr,
          p.stderr)
    check('a failing pipeline leaves no output',
          not (pdir / 'w.rsf').exists() and
          not (pdir / 'w.rsf.prov.json').exists())

    ## phase 4: the reporting verbs dispatch through the launcher
    ## like the four before them. over a locally run flow, status
    ## answers from the cache alone, cancel has nothing to cancel,
    ## and suggest has wall times but no peak rss to work from.
    rdir = work / 'report'
    rdir.mkdir()
    seed_rsf(rdir / 'seed.rsf')
    (rdir / 'flow.py').write_text(FLOWFILE % {'dd_type': 'int'})

    def rrun(*argv, expect=0):
        p = subprocess.run([str(gb), *argv], cwd=rdir, env=env,
                           capture_output=True, text=True)
        check(f'gb {" ".join(argv)} exits {expect}', p.returncode == expect,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        return p

    p = rrun('status')
    check('status before a run reports both tasks stale',
          sum(l.startswith('stale') for l in p.stdout.splitlines()) == 2
          and '2 stale' in p.stdout, p.stdout)
    rrun('run')
    p = rrun('status')
    check('status after a local run reports both tasks done',
          p.stdout.count('done') >= 2 and '2 done' in p.stdout, p.stdout)
    p = rrun('cancel')
    check('cancel with nothing submitted says so',
          'nothing' in p.stdout.lower(), p.stdout)
    p = rrun('resources', 'suggest')
    check('suggest covers every task',
          'convert' in p.stdout and 'copy' in p.stdout, p.stdout)
    check('suggest has a wall time but no peak rss to suggest from',
          '00:05:00' in p.stdout and '-' in p.stdout, p.stdout)

    ## a stale row of a flow that never submitted gives the plan's
    ## reason, in the table and in --json alike (issue #244).
    def stale_detail(task):
        p = rrun('status', '--json')
        row = next(r for r in json.loads(p.stdout) if r['task'] == task)
        return row['state'], row['detail'], rrun('status').stdout
    rrun('clean')
    st, det, out = stale_detail('convert')
    check('after gb clean a stale row says the output is missing',
          (st, det) == ('stale', 'output ints.rsf is missing')
          and 'output ints.rsf is missing' in out
          and 'not submitted' not in out, f'{st} {det}: {out}')
    rrun('run')
    (rdir / 'flow.py').write_text(FLOWFILE % {'dd_type': 'bogus'})
    st, det, out = stale_detail('convert')
    check('after an edit a stale row says what changed',
          (st, det) == ('stale', 'param type changed (int -> bogus)')
          and 'upstream convert will rebuild' in out, f'{st} {det}: {out}')
    ## once the run refuses it, the task reads failed with its error
    ## (issue #290) and the task after it stays stale behind it.
    rrun('run', expect=1)
    st, det, out = stale_detail('convert')
    cst, cdet, _ = stale_detail('copy')
    check('after a refused run the row says failed, and the next stale',
          st == 'failed' and det.startswith('in the run of ')
          and 'type=bogus' in det and cst == 'stale'
          and 'upstream convert will rebuild' in cdet,
          f'{st} {det} / {cst} {cdet}: {out}')

    ## pet-peeve 15: one gb run at a time per flow. a lock file in
    ## the workdir names the holder; a second run or a clean is
    ## refused, a plan is not. a lock whose pid is dead on this host
    ## is taken over; one from another host cannot be checked and is
    ## honoured until removed by hand.
    lock = work / '.gabbro' / 'run.lock'
    host = socket.gethostname()

    def hold(pid, where=host):
        lock.write_text(json.dumps({'host': where, 'pid': pid,
                                    'started': '2026-09-03 00:00:00',
                                    'command': 'gb run --jobs 4'}))

    hold(os.getpid())
    p = run('run', expect=2)
    check('a live lock refuses a second run',
          'another gb run holds this flow' in p.stderr
          and str(os.getpid()) in p.stderr and 'run.lock' in p.stderr,
          p.stderr)
    p = run('clean', expect=2)
    check('a live lock refuses a clean', 'another gb run' in p.stderr,
          p.stderr)
    p = run('plan')
    check('a live lock does not stop a plan', 'task(s) would run' in p.stdout,
          p.stdout)
    p = run('run', '--dry-run')
    check('a live lock does not stop gb run --dry-run (issue #246)',
          'task(s) would run' in p.stdout, p.stdout)
    check('the refusal leaves the lock in place', lock.exists())

    dead = subprocess.Popen(['true'])
    dead.wait()
    hold(dead.pid)
    p = run('run')
    check('a dead lock on this host is taken over',
          'no longer running' in p.stderr and 'taking over' in p.stderr,
          p.stderr)
    check('a finished run leaves no lock', not lock.exists())

    ## two runs racing on a dead lock (review 2026-09-26, 1.8): each
    ## reads the dead holder, and with unlink-then-link each linked its
    ## own after the other's unlink, two holders. the window is widened
    ## by a sleep inside _dead and nothing else is patched.
    race = (
        "import os, sys, time\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from gabbro.flow import lock\n"
        "real = lock.RunLock._dead\n"
        "def slow(self, holder):\n"
        "    r = real(self, holder)\n"
        "    time.sleep(1.0)\n"
        "    return r\n"
        "lock.RunLock._dead = slow\n"
        "rl = lock.RunLock(sys.argv[1], 'run', argv=[])\n"
        "try:\n"
        "    rl.acquire()\n"
        "    print('held', os.getpid(), flush=True)\n"
        "    time.sleep(2.0)\n"
        "    rl.release()\n"
        "except lock.LockHeld:\n"
        "    print('refused', os.getpid())\n")
    hold(dead.pid)
    pydir = str(Path(__file__).resolve().parents[2] / 'python')
    procs = [subprocess.Popen([sys.executable, '-B', '-c', race,
                               str(work / '.gabbro'), pydir],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, env=dict(env, PYTHONPATH=pydir))
             for _ in range(2)]
    outs = [q.communicate()[0].strip() for q in procs]
    check('two runs racing on a dead lock leave exactly one holder',
          sorted(o.split()[0] for o in outs) == ['held', 'refused'],
          repr(outs))
    check('the race leaves no lock behind', not lock.exists())

    hold(dead.pid, where='elsewhere.example')
    p = run('run', expect=2)
    check('a lock from another host is honoured',
          'elsewhere.example' in p.stderr and 'another host' in p.stderr,
          p.stderr)
    lock.unlink()

    lock.write_text('not json')
    p = run('run', expect=2)
    check('an unreadable lock is still a lock',
          'cannot be read' in p.stderr and 'run.lock' in p.stderr, p.stderr)
    lock.unlink()

    ## the launcher found via PATH, argv[0] a bare name, must still
    ## locate the package: the `export PATH=.../build-make` usage of
    ## docs/getting-started.md. this failed before the launcher
    ## resolved itself through PATH the way execvp had.
    env2 = dict(env)
    env2['PATH'] = f'{build}:{env2.get("PATH", "")}'
    p = subprocess.run(['gb', 'plan'], cwd=work, env=env2,
                       capture_output=True, text=True)
    check('gb found via PATH finds the engine',
          p.returncode == 0 and 'task(s) would run' in p.stdout,
          f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')

    ## two tasks with one output would race for it and both records
    ## would vouch for whichever finished last (review 2026-09-26,
    ## 1.6): refused when the second is added, naming both tasks.
    (work / 'twin.py').write_text(TWINFLOW)
    p = run('plan', '-f', 'twin.py', expect=1)
    check('a second task naming an existing output is refused',
          "'first'" in p.stderr and "'second'" in p.stderr
          and 'same.rsf' in p.stderr and 'Traceback' not in p.stderr,
          p.stderr)
    check('the refusal builds nothing', not (work / 'same.rsf').exists())

    ## a producer named 'my file' (review 2026-09-26, 1.7): why on
    ## its consumer walks to it by the graph.
    (work / 'space.py').write_text(SPACEFLOW)
    p = run('why', 'stack', '-f', 'space.py')
    check('why follows a producer whose name holds a space',
          'upstream my file will rebuild' in p.stdout
          and '... which rebuilds because:' in p.stdout
          and 'not run before' in p.stdout, p.stdout + p.stderr)
    p = run('why', 'my file.rsf', '-f', 'space.py')
    check('why resolves an output path with a space',
          p.stdout.startswith('my file will rebuild'), p.stdout)

    ## an action that raises (review 2026-09-26, E28): one line naming
    ## the task, the type and the message, exit 1, no traceback; the
    ## independent chain still completes and is recorded.
    (work / 'boom.py').write_text(BOOMFLOW)
    p = run('run', '--jobs', '3', '-f', 'boom.py', expect=1)
    check('an action\'s exception is one line naming the task',
          'error: task a: RuntimeError: boom' in p.stderr
          and 'Traceback' not in p.stderr, p.stderr)
    check('the dependent of the failure never ran',
          not (work / 'b.txt').exists())
    p = run('plan', '-f', 'boom.py')
    check('the work in flight at the failure was recorded',
          'ok    c' in p.stdout, p.stdout)
    p = run('run', '-f', 'boom.py', expect=1)
    check('the serial path names the task the same way',
          'error: task a: RuntimeError: boom' in p.stderr
          and 'Traceback' not in p.stderr, p.stderr)

    ## a missing flow file is a clear error, not a traceback.
    p = subprocess.run([str(gb), 'plan', '-f', 'absent.py'], cwd=work,
                       env=env, capture_output=True, text=True)
    check('a missing flow file is a clear error',
          p.returncode != 0 and 'absent.py' in p.stderr and
          'Traceback' not in p.stderr,
          f'exit {p.returncode}: {p.stderr.strip()}')

    ## --executor slurm where no sbatch is on PATH (review 2026-10-10,
    ## P3): one sentence naming the command, not a traceback. PATH is
    ## an empty directory so the check holds on a submit host too; the
    ## launcher finds its interpreter through GB_PYTHON. boom.py always
    ## has work to submit, since its task a fails every run.
    nopath = work / 'empty-path'
    nopath.mkdir(exist_ok=True)
    env3 = dict(env, PATH=str(nopath), GB_PYTHON=sys.executable)
    p = subprocess.run([str(gb), 'run', '--executor', 'slurm', '-f',
                        'boom.py'], cwd=work, env=env3,
                       capture_output=True, text=True)
    check('no sbatch on PATH is one sentence',
          p.returncode == 1 and
          'sbatch: not found on PATH; is this a submit host?' in p.stderr
          and 'Traceback' not in p.stderr,
          f'exit {p.returncode}: {p.stderr.strip()}')

    ## a flow file that does not compile, or whose build(f) raises
    ## something of its own, is reported as path:line: what (review
    ## 2026-10-10, P6); --traceback after the verb keeps the trace.
    (work / 'broken.py').write_text('from gabbro.flow import Task\n'
                                    'def build(f)\n    pass\n')
    p = run('plan', '-f', 'broken.py', expect=1)
    check('a flow that does not compile names its line',
          'broken.py:2: SyntaxError' in p.stderr
          and 'Traceback' not in p.stderr, p.stderr)
    (work / 'raises.py').write_text('from gabbro.flow import Task\n'
                                    'def build(f):\n'
                                    '    raise KeyError("station")\n')
    p = run('plan', '-f', 'raises.py', expect=1)
    check('a build that raises names its line',
          "raises.py:3: KeyError: 'station'" in p.stderr
          and 'Traceback' not in p.stderr, p.stderr)
    p = run('plan', '-f', 'raises.py', '--traceback', expect=1)
    check('--traceback keeps the full trace',
          'Traceback' in p.stderr and "KeyError: 'station'" in p.stderr,
          p.stderr)

    ## a same-size edit inside one second must still be seen. the loader
    ## validates its __pycache__ entry by source mtime and size, so
    ## exec_module here ran the PREVIOUS flow and nothing replanned: a
    ## silently stale run, PLAN sect. 6.4's release-blocking failure
    ## reached above the engine. load_flow compiles the source itself.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
    from gabbro.flow.cli import load_flow as _load_flow
    tpl = ("\nfrom gabbro.flow import Task\n"
           "def mk(s):\n"
           "    def run(inputs, output, params): pass\n"
           "    return run\n"
           "def build(f):\n"
           "    f.add(Task(name='a', tool='mk', inputs=[], output='a.rsf',\n"
           "               params={'v': %d}, action=mk('a')))\n")
    stale = Path(tempfile.mkdtemp(prefix='gb-stale-'))
    try:
        ff = stale / 'flow.py'
        def _v():
            t = _load_flow(str(ff), str(stale / '.gabbro')).tasks
            t = list(t.values()) if hasattr(t, 'values') else list(t)
            return t[0].params['v']
        ff.write_text(tpl % 1)
        first = _v()
        ff.write_text(tpl % 2)          # same size, same second
        second = _v()
        check('a same-size flow edit within one second is seen, not cached',
              (first, second) == (1, 2), f'{first} then {second}')
        check('loading a flow writes no __pycache__',
              not (stale / '__pycache__').exists(),
              repr(list(stale.iterdir())))

        ## the same for a helper the flow imports (review 2026-09-26,
        ## E9): a __pycache__ entry from an earlier plain-python
        ## import, validated by the source's mtime and size, serves
        ## the stale module to a same-size same-second edit. the
        ## flow's own tree is compiled from source, never from the
        ## cache, and the cache is left as it was.
        import py_compile
        helper = stale / 'helper.py'
        htpl   = ("V = %d\n"
                  "def mk(s):\n"
                  "    def run(inputs, output, params): pass\n"
                  "    return run\n")
        ftpl   = ("from gabbro.flow import Task\n"
                  "from helper import V, mk\n"
                  "def build(f):\n"
                  "    f.add(Task(name='a', tool='mk', inputs=[], "
                  "output='a.rsf', params={'v': V}, action=mk('a')))\n")
        helper.write_text(htpl % 1)
        ff.write_text(ftpl)
        pyc = Path(importlib.util.cache_from_source(str(helper)))
        py_compile.compile(str(helper), cfile=str(pyc), doraise=True)
        stamp = helper.stat().st_mtime_ns
        sys.path.insert(0, str(stale))
        try:
            first = _v()
            helper.write_text(htpl % 2)          # same size
            os.utime(helper, ns=(stamp, stamp))  # same second, exactly
            sys.modules.pop('helper', None)
            second = _v()
            check('a same-size same-second helper edit is seen, not the '
                  'stale pyc', (first, second) == (1, 2),
                  f'{first} then {second}')
            check('loading a flow leaves the helper pyc as it was',
                  pyc.exists() and pyc.stat().st_mtime_ns >= stamp, '')
            ## a helper edited after the flow loaded, before the key
            ## was taken: the key describes the code that ran, and a
            ## fresh load of the new text keys differently.
            sys.modules.pop('helper', None)
            flow = _load_flow(str(ff), str(stale / '.gabbro'))
            t    = flow.tasks[0]
            k_loaded = flow._key(flow._parts(t, 'stat'))
            helper.write_text(htpl.replace('pass', 'print(1)') % 2)
            os.utime(helper, ns=(stamp + 2 * 10**9, stamp + 2 * 10**9))
            flow.cache.forget()
            flow._action_ids.clear()
            k_after = flow._key(flow._parts(t, 'stat'))
            sys.modules.pop('helper', None)
            fresh = _load_flow(str(ff), str(stale / '.gabbro'))
            k_fresh = fresh._key(fresh._parts(fresh.tasks[0], 'stat'))
            check('the key follows the loaded helper, not the disk',
                  k_after == k_loaded and k_fresh != k_loaded,
                  f'{k_loaded[:8]} {k_after[:8]} {k_fresh[:8]}')
        finally:
            sys.path.remove(str(stale))
            sys.modules.pop('helper', None)
    finally:
        shutil.rmtree(stale, ignore_errors=True)

    identity_boundary(gb, env, _load_flow)
    why_env(gb, env)
    why_code(gb, env)
    stores_and_failures(gb, env)
    action_slips(gb, env)
    local_failures(gb, env)
    every_upstream(gb, env)
    plain_tasks(gb, env)
    action_labels(gb, env)
    missing_inputs(gb, env)
    options_in_full(gb, env)
    run_options(gb, env)
    purged_raw_data(gb, env)
    nothing_planted_runs(gb, env)
    interrupts(gb, env)
    early_interrupts(gb, env)

    print(f'\nflow_cli: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
