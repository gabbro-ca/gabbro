#!/usr/bin/env python3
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import (Flow, FlowError, ProcError, ProcExecutor,  # noqa: E402
                         resolve)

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
                       env={**os.environ, 'DATAPATH': ''})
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default='/tmp/rsf-pipeline')
    args = ap.parse_args()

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

    ## a stated default is the same stage as an omitted one, int or
    ## string spelling alike: the command line renders str(v).
    flow2 = build_flow(work, extra_window={'f1': 0})
    stale = flow2.stale()
    check('a stage param stated at its default changes nothing',
          stale == set(), str(stale))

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
