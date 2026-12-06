#!/usr/bin/env python3
# f.map, f.fetch, and the trust story (PLAN sect.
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
f.map, f.fetch, and the trust story (PLAN sect. 6.3, 6.4, 6.5).

f.map(target, inputs, pipeline=...) fans one pipeline over N inputs:
one task per element, each with its own key, output, and sidecar,
the output rendered from a template ({stem}, {i}), the tasks tagged
with a group the array executor can submit as one sbatch --array.
The returned list feeds straight into a downstream task, because a
stack over every element is the normal next line (high fan-in is
the norm, handover sect. 2.2).

f.fetch(pattern) is the ingestion half: it resolves a glob to the
raw inputs, fails at plan time if nothing matches, and marks the
files trusted, hashed once and never rehashed, the same machinery
as --trust-inputs, so the two stories cannot drift apart. Trust is
an explicit user statement that raw data is immutable; the suite
asserts the sharp edge (an edited trusted file does not rebuild) on
purpose, because a documented blade beats a hidden one.

    tests/flow/test_map.py --build build-make
'''
import argparse
import atexit
import contextlib
import io
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'map: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import Flow, FlowError, ProcExecutor, resolve  # noqa: E402

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


def seed(path, values):
    '''a tiny float rsf file holding the given values.'''
    Path(f'{path}@').write_bytes(struct.pack(f'<{len(values)}f', *values))
    Path(path).write_text(
        f'n1={len(values)}\nd1=1\no1=0\nesize=4\n'
        f'data_format="native_float"\nin="{Path(path).name}@"\n')


def build_flow(work, trust=True, n=4):
    flow = Flow(workdir=work / '.gabbro')
    flow.resolver = resolve
    if trust:
        raws = flow.fetch(str(work / 'raw' / 's*.rsf'), trust=trust)
    else:
        raws = sorted(str(p) for p in (work / 'raw').glob('s*.rsf'))
    shots = flow.map(str(work / 'w-{stem}.rsf'), raws,
                     pipeline=[('window', {})])
    flow.run(str(work / 'stack.rsf'), inputs=shots,
             pipeline=[('add', {})])
    return flow, raws, shots


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-flowmap-')
        atexit.register(tidy, args.workdir)

    build = Path(args.build).absolute()
    if not (build / 'gbspike').exists():
        print(f'no tools in {build}; run make first', file=sys.stderr)
        return 77
    os.environ['GB_BIN'] = str(build)

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    (work / 'raw').mkdir(parents=True)
    for i in range(4):
        seed(work / 'raw' / f's{i:02d}.rsf', [float(i + 1)] * 6)

    ## ---- the surface ----------------------------------------------

    flow, raws, shots = build_flow(work)
    check('fetch resolves the glob, sorted',
          [Path(r).name for r in raws] ==
          ['s00.rsf', 's01.rsf', 's02.rsf', 's03.rsf'], repr(raws))
    check('map returns one task per input', len(shots) == 4)
    check('outputs render from the stem',
          shots[0].output.endswith('w-s00.rsf') and
          shots[3].output.endswith('w-s03.rsf'),
          repr([s.output for s in shots]))
    check('the tasks share a group',
          len({s.group for s in shots}) == 1 and shots[0].group,
          repr([s.group for s in shots]))
    check('the group members are wired to their own input',
          shots[2].inputs == [str(work / 'raw' / 's02.rsf')],
          repr(shots[2].inputs))

    ## f.result: a named group of outputs to report on, never a plot.
    outs = flow.result('all', [shots[0], str(work / 'stack.rsf')])
    check('a result is the outputs it names, tasks resolved',
          outs == [shots[0].output, str(work / 'stack.rsf')] and
          flow.results['all'] == outs, repr(outs))
    try:
        flow.result('bad', [str(work / 'nobody-makes-this.rsf')])
        check('a result naming an unmade output is refused', False,
              'no error')
    except FlowError:
        check('a result naming an unmade output is refused', True)
    try:
        flow.result('all', [shots[1]])
        check('a duplicate result name is refused', False, 'no error')
    except FlowError:
        check('a duplicate result name is refused', True)

    fresh = Flow(workdir=work / '.gabbro-err')
    fresh.resolver = resolve
    try:
        fresh.map(str(work / 'same.rsf'), raws, pipeline=[('window', {})])
        check('a template without fields is refused', False, 'no error')
    except FlowError:
        check('a template without fields is refused', True)
    try:
        fresh.fetch(str(work / 'raw' / 'nothing-*.rsf'))
        check('a fetch matching nothing is refused', False, 'no error')
    except FlowError:
        check('a fetch matching nothing is refused', True)
    try:
        fresh.fetch(str(work / 'raw' / 's*.rsf'), dataset='wz')
        check('remote datasets say not built yet', False, 'no error')
    except FlowError:
        check('remote datasets say not built yet', True)

    ## ---- execution and rebuild granularity ------------------------

    done = flow.run(executor=ProcExecutor(flow))
    check('all elements and the stack run', done == 5, f'ran {done}')
    check('every element has a sidecar',
          all(Path(f'{s.output}.prov.json').exists() for s in shots))

    flow, _, _ = build_flow(work)
    check('a second pass is a no-op',
          not any(need for _, need, _ in flow.plan()),
          repr([(t.name, r) for t, need, r in flow.plan() if need]))

    ## editing one raw element rebuilds that element and the stack,
    ## and nothing else. trust does not hide it: the file's stat
    ## moved and the digest is recomputed... no. trust means never
    ## rehashed, so this edit is exactly what trust hides. assert
    ## the sharp edge with trust on, then the rebuild with trust off.
    seed(work / 'raw' / 's02.rsf', [9.0] * 6)
    flow, _, _ = build_flow(work, trust=True)
    stale = {t.name for t, need, _ in flow.plan() if need}
    check('a trusted edit is invisible, by contract', stale == set(),
          repr(stale))
    ## --verify=hash beats trust: the escape hatch PLAN sect. 6.4
    ## names, so a replaced raw file has one verb that sees it.
    stale = {t.name for t, need, _ in flow.plan(verify='hash') if need}
    check('verify=hash sees the trusted edit',
          stale == {'w-2', 'stack'}, repr(stale))

    flow, _, _ = build_flow(work, trust=False)
    stale = {t.name for t, need, _ in flow.plan() if need}
    check('without trust the edit rebuilds element and stack',
          stale == {'w-2', 'stack'}, repr(stale))
    done = flow.run(executor=ProcExecutor(flow))
    check('the rebuild runs exactly those two', done == 2, f'ran {done}')

    ## ---- a fetched input whose binary is gone (issue #237) --------

    ## the binary of a fetched split file that a purge took makes no
    ## up-to-date task stale, under either trust: nothing needs the
    ## raw data, and check_lost, which gb plan and gb run call before
    ## anything is printed or started, passes the flow with one line
    ## on stderr. without trust
    ## the missing binary is itself a reason to run, so the flow is
    ## refused before anything starts. the binary is moved aside
    ## inside the work directory and put back.
    gone = work / 'raw' / 's01.rsf@'
    away = work / 's01.away'
    head = work / 'raw' / 's01.rsf'

    def checked(flow):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            try:
                flow.check_inputs()
                flow.check_lost()
                err = None
            except FlowError as exc:
                err = str(exc)
        return err, said.getvalue()

    for trust in (True, 'stat', False):
        flow, _, _ = build_flow(work, trust=trust)
        stale = {t.name for t, need, _ in flow.plan() if need}
        check(f'trust={trust!r}: the plan is idle and check_lost is '
              f'silent while every binary is there',
              stale == set() and checked(flow) == (None, ''),
              repr((stale, checked(flow))))
        gone.rename(away)
        try:
            flow, _, _ = build_flow(work, trust=trust)
            err, said = checked(flow)
            stale = {t.name for t, need, _ in flow.plan() if need}
            if trust:
                check(f'trust={trust!r}: a fetched input whose binary is '
                      f'gone leaves its task up to date, and check_lost '
                      f'passes with one line that names it',
                      err is None and stale == set()
                      and said.count('\n') == 1
                      and said.startswith(f'note: the binary of 1 raw '
                                          f'input(s) is gone ({head}): '),
                      repr((err, stale, said)))
            else:
                check(f'trust={trust!r}: without trust the task would run, '
                      f'and check_lost refuses the flow, naming the '
                      f'task, the header and its binary',
                      err == f'task w-1: input {head} names the binary '
                             f'{gone}, which is missing, and no task '
                             f'produces it; fetch the raw data again, or '
                             f'put the binary back before the run'
                      and stale == {'w-1', 'stack'} and said == '',
                      repr((err, stale, said)))
        finally:
            away.rename(gone)
        flow, _, _ = build_flow(work, trust=trust)
        stale = {t.name for t, need, _ in flow.plan() if need}
        check(f'trust={trust!r}: idle and silent again once the binary '
              f'is back', stale == set() and checked(flow) == (None, ''),
              repr((stale, checked(flow))))

    ## ---- trust='stat', the D-hash ruling --------------------------

    ## an unreadable binary proves the first fingerprint never opens
    ## the file; a content read would raise PermissionError.
    sdir = work / 'stat'
    sdir.mkdir()
    seed(sdir / 'a.rsf', [1.0] * 6)
    seed(sdir / 'b.rsf', [2.0] * 6)
    for name in ('a.rsf@', 'b.rsf@'):
        os.utime(sdir / name, ns=(10**18, 10**18))
    os.chmod(sdir / 'a.rsf@', 0)
    sflow = Flow(workdir=work / '.gabbro-stat')
    hits  = sflow.fetch(str(sdir / '*.rsf@'), trust='stat')
    try:
        da = sflow.cache.file_digest(hits[0], verify='trust_stat')
        check('a stat-trusted input is never read', True)
    except PermissionError as e:
        da = ''
        check('a stat-trusted input is never read', False, repr(e))
    finally:
        os.chmod(sdir / 'a.rsf@', 0o644)
    db = sflow.cache.file_digest(hits[1], verify='trust_stat')
    check('a stat digest says so', da.startswith('stat-'), da)
    check('equal size and mtime still differ by path', da != db,
          f'{da} {db}')
    check('stat trust lands in its own set',
          set(hits) == sflow.trusted_stat and not sflow.trusted,
          repr(sflow.trusted))
    try:
        sflow.fetch(str(sdir / '*.rsf@'), trust='yes')
        check('an unknown trust value is refused', False, 'no error')
    except FlowError:
        check('an unknown trust value is refused', True)
    sflow.cache.forget()
    (sdir / 'b.rsf@').write_bytes(struct.pack('<7f', *range(7)))
    check('a stat-trusted edit is invisible, by contract',
          sflow.cache.file_digest(hits[1], verify='trust_stat') == db)

    print(f'map: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
