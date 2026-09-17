#!/usr/bin/env python3
# the pipeline DSL at the engine level, against the built tools.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the pipeline DSL at the engine level, against the built tools.

PLAN.md sect. 6.3: f.run(target, pipeline=[...]) is one DAG node
whose stages run as a single shell pipe, intermediates never on
disk, parameters validated at plan time. test_cli.py proves the same
surface through the gb launcher; this file holds the engine
accountable directly, where the key semantics can be perturbed:
stage params and stage binaries must each move the key, a stated
default must not, and a failing stage must leave nothing plausible
behind.

    tests/flow/test_pipeline.py --build build-make
'''
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import (Flow, FlowError, ProcError, ProcExecutor,  # noqa: E402
                         ToolInfo, resolve)

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


def attr(build, want, path):
    p = subprocess.run([str(Path(build) / 'gbattr'), f'want={want}',
                        str(path)], capture_output=True,
                       env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
    return p.stdout.decode().strip()


def build_flow(work, j1=2, rect1=5, extra_window=None):
    flow = Flow(workdir=work / '.gabbro')
    flow.resolver = resolve
    wp = {'n1': 400, 'j1': j1}
    if extra_window:
        wp.update(extra_window)
    wind = flow.run(str(work / 'wind.rsf'),
                    pipeline=[('spike', {'n1': 1000, 'n2': 100}),
                              ('window', wp)])
    flow.run(str(work / 'sm.rsf'), inputs=[wind],
             pipeline=[('smooth', {'rect1': rect1})])
    return flow


def chatty_child(work):
    '''the re-invoked half of the stderr test: a pipeline whose last
    stage floods stderr far past any pipe buffer before consuming its
    stdin. run in a child process so a deadlock regression is a failed
    check in the parent, never a hung suite.'''
    work.mkdir(parents=True, exist_ok=True)
    chatty = work / 'chatty'
    chatty.write_text('#!/bin/sh\n'
                      'head -c 200000 /dev/zero | tr "\\0" e >&2\n'
                      'cat\n')
    chatty.chmod(0o755)
    flow = Flow(workdir=work / '.gabbro')
    flow.resolver = resolve
    flow.tool(ToolInfo(name='chatty', tool_id='chatty@1',
                       binary=str(chatty)))
    flow.run(str(work / 'big.rsf'),
             pipeline=[('spike', {'n1': 500000, 'n2': 40}),
                       ('chatty', {})])
    flow.run(executor=ProcExecutor(flow))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default='/tmp/rsf-pipeline')
    ap.add_argument('--chatty-child', action='store_true',
                    help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.chatty_child:
        os.environ.setdefault('GB_BIN', str(Path(args.build).absolute()))
        return chatty_child(Path(args.workdir))

    build = Path(args.build).absolute()
    if not (build / 'gbspike').exists():
        print(f'no tools in {build}; run make first', file=sys.stderr)
        return 77
    ## resolution the way the launcher provides it.
    os.environ['GB_BIN'] = str(build)

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    ## declaration: one node per f.run, wired by the returned Task.
    flow = build_flow(work)
    check('f.run returns the task and wires inputs',
          flow.by_name['sm'].inputs == [str(work / 'wind.rsf')],
          str(flow.by_name['sm'].inputs))

    done = flow.run(executor=ProcExecutor(flow))
    check('both pipeline nodes run', done == 2, f'ran {done}')
    check('the values survive the pipe',
          attr(build, 'mean', work / 'sm.rsf') == '1',
          attr(build, 'mean', work / 'sm.rsf'))
    made = sorted(p.name for p in work.iterdir() if p.name != '.gabbro')
    check('only the targets are materialized',
          made == ['sm.rsf', 'sm.rsf.prov.json',
                   'wind.rsf', 'wind.rsf.prov.json'], str(made))

    done = flow.run(executor=ProcExecutor(flow))
    check('an unchanged pipeline reruns nothing', done == 0, f'ran {done}')

    ## pipelines through the pool: same decisions, same bytes.
    pw = work / 'pooled'
    pw.mkdir()
    pooled = build_flow(pw)
    done = pooled.run(executor=ProcExecutor(pooled), jobs=2)
    check('pipelines run under the pool', done == 2, f'ran {done}')
    ## the headers differ by the input paths in their history lines,
    ## so the comparison is the values, not the bytes.
    check('the pooled result carries the right values',
          attr(build, 'mean', pw / 'sm.rsf') == '1',
          attr(build, 'mean', pw / 'sm.rsf'))
    done = pooled.run(executor=ProcExecutor(pooled), jobs=2)
    check('a pooled rerun is a no-op', done == 0, f'ran {done}')

    ## a stated default is the same stage as an omitted one, int or
    ## string spelling alike: the command line renders str(v).
    flow2 = build_flow(work, extra_window={'f1': 0})
    stale = flow2.stale()
    check('a stage param stated at its default changes nothing',
          stale == set(), str(stale))

    ## a bool stated at its default is the same stage however it is
    ## spelled: the wrapper's y, a raw python True, or omitted (the
    ## declared default reads "true"). a real change still moves it.
    stale = build_flow(work, extra_window={'squeeze': 'y'}).stale()
    check('a wrapper-spelled bool default changes nothing',
          stale == set(), str(stale))
    stale = build_flow(work, extra_window={'squeeze': True}).stale()
    check('a python bool default changes nothing',
          stale == set(), str(stale))
    stale = build_flow(work, extra_window={'squeeze': False}).stale()
    check('a bool actually changing moves the key',
          stale == {'wind', 'sm'}, str(stale))

    ## a stage param change moves the key and why names the stage.
    flow3 = build_flow(work, j1=4)
    stale = flow3.stale()
    check('a stage param change stales the node and downstream',
          stale == {'wind', 'sm'}, str(stale))
    why = flow3.why('wind')
    check('why names the stage and the param',
          'stage 2 (window): param j1 changed' in why, why)

    ## a stage binary changing identity moves the key, every node
    ## that stage touches.
    flow4 = build_flow(work)
    flow4.tools['window'].binary      = None
    flow4.tools['window'].binary_hash = 'not-the-binary-that-ran'
    stale = flow4.stale()
    check('a stage binary change invalidates its node',
          'wind' in stale, str(stale))

    ## plan-time validation, with a suggestion.
    try:
        f = Flow(workdir=work / '.gabbro')
        f.resolver = resolve
        f.run(str(work / 'x.rsf'), pipeline=[('window', {'j1x': 2})])
        check('a bad stage param raises at declaration', False, 'no error')
    except FlowError as exc:
        check('a bad stage param raises at declaration', True)
        check('the error suggests the near miss', "'j1'" in str(exc),
              str(exc))

    ## a target that is also an input is refused at declaration, before
    ## any redirect can truncate it.
    try:
        f = Flow(workdir=work / '.gabbro')
        f.resolver = resolve
        f.run(str(work / 'a.rsf'), inputs=[str(work / 'a.rsf')],
              pipeline=[('smooth', {'rect1': 3})])
        check('an output that is an input raises at declaration', False,
              'no error')
    except FlowError as exc:
        check('an output that is an input raises at declaration',
              'also one of its inputs' in str(exc), str(exc))

    ## an open-parameter tool (math binds expression names to files)
    ## takes keys nobody declared; validation must defer to the tool,
    ## exactly as the C parser's reject_unknown does.
    fo = Flow(workdir=work / '.gabbro')
    fo.resolver = resolve
    try:
        fo.run(str(work / 'doubled.rsf'), inputs=[str(work / 'wind.rsf')],
               pipeline=[('math', {'expr': 'input+y',
                                   'y': str(work / 'wind.rsf')})])
        check('an open tool takes undeclared stage keys', True)
    except FlowError as exc:
        check('an open tool takes undeclared stage keys', False, str(exc))
    done = fo.run(executor=ProcExecutor(fo))
    check('the open-key stage runs',
          done == 1 and attr(build, 'mean', work / 'doubled.rsf') == '2',
          f'ran {done}, mean {attr(build, "mean", work / "doubled.rsf")}')

    ## an input a stage parameter names is a dependency, not a
    ## positional: winselect drop=idx.rsf with idx.rsf among the
    ## inputs must not see idx.rsf again as its output file.
    fn = Flow(workdir=work / '.gabbro')
    fn.resolver = resolve
    idx = fn.run(str(work / 'idx.rsf'),
                 pipeline=[('spike', {'n1': 1, 'mag': 0}),
                           ('dd', {'type': 'int'})])
    cube = fn.run(str(work / 'cube.rsf'),
                  pipeline=[('spike', {'n1': 4, 'n2': 1, 'n3': 3,
                                       'nsp': 3, 'k3': '1,2,3',
                                       'mag': '1,2,3'})])
    fn.run(str(work / 'kept.rsf'), inputs=[cube, idx],
           pipeline=[('winselect', {'keep': 100,
                                    'drop': str(work / 'idx.rsf')})])
    try:
        done = fn.run(executor=ProcExecutor(fn))
        check('a named input runs off the positional list',
              done == 3 and attr(build, 'max', work / 'kept.rsf') == '3'
              and attr(build, 'min', work / 'kept.rsf') == '2',
              f'ran {done}, kept max {attr(build, "max", work / "kept.rsf")}')
    except ProcError as exc:
        check('a named input runs off the positional list', False, str(exc))
    check('the named input is still an input of the task',
          str(work / 'idx.rsf') in fn.by_name['kept'].inputs)

    ## a stage flooding stderr past the pipe buffer must not deadlock
    ## the pipe: stderr spools to files, never to pipes nobody is
    ## draining. re-invoked as a child so a regression fails instead
    ## of hanging.
    try:
        p = subprocess.run([sys.executable, '-B', __file__,
                            '--build', str(build),
                            '--workdir', str(work / 'chatty-work'),
                            '--chatty-child'],
                           capture_output=True, text=True, timeout=60)
        check('a chatty stage cannot deadlock the pipe',
              p.returncode == 0, p.stderr.strip()[:200])
    except subprocess.TimeoutExpired:
        check('a chatty stage cannot deadlock the pipe', False,
              'deadlocked: the pipe never finished')

    ## a stage binary that vanishes between declaration and run: a
    ## ProcError naming the stage, nothing left behind, nothing still
    ## running.
    mb = Flow(workdir=work / '.gabbro')
    mb.resolver = resolve
    mb.tool(ToolInfo(name='ghost', tool_id='ghost@1',
                     binary=str(work / 'not-there')))
    mb.run(str(work / 'g.rsf'),
           pipeline=[('spike', {'n1': 10}), ('ghost', {})])
    try:
        mb.run(executor=ProcExecutor(mb))
        check('a vanished stage binary raises', False, 'no exception')
    except ProcError as exc:
        check('a vanished stage binary raises', True)
        check('the spawn error names the stage',
              'ghost' in str(exc), str(exc))
    except Exception as exc:                                  # noqa: BLE001
        check('a vanished stage binary raises', False,
              f'{type(exc).__name__}: {exc}')
        check('the spawn error names the stage', False, 'wrong type')
    check('a failed spawn leaves no output',
          not (work / 'g.rsf').exists())

    ## misuse of the two run() meanings is a clear error.
    try:
        flow.run(str(work / 'y.rsf'))
        check('a target without a pipeline is rejected', False, 'no error')
    except FlowError:
        check('a target without a pipeline is rejected', True)
    try:
        flow.run(str(work / 'y.rsf'), pipeline=[('spike', {})], jobs=2)
        check('jobs= on a declaration is rejected', False, 'no error')
    except FlowError:
        check('jobs= on a declaration is rejected', True)

    ## a failing stage: the error names it, nothing survives.
    bad = Flow(workdir=work / '.gabbro')
    bad.resolver = resolve
    bad.run(str(work / 'bad.rsf'),
            pipeline=[('spike', {'n1': 100}), ('window', {'n1': 500})])
    try:
        bad.run(executor=ProcExecutor(bad))
        check('a failing stage raises', False, 'no exception')
    except ProcError as exc:
        check('a failing stage raises', True)
        check('the error names the stage', 'stage 2 (window)' in str(exc),
              str(exc))
    check('a failing pipeline leaves no output',
          not (work / 'bad.rsf').exists() and
          not (work / 'bad.rsf.prov.json').exists())

    print(f'\npipeline: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
