#!/usr/bin/env python3
# the pipeline DSL at the engine level, against the built tools.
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
import atexit
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'pipeline: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro import tools as T                                      # noqa: E402
from gabbro.flow import (Cache, DispatchExecutor, Flow,            # noqa: E402
                         FlowError, ProcError, ProcExecutor, Task, ToolInfo,
                         describe, resolve)
from gabbro.flow import cache as cache_mod                         # noqa: E402
from gabbro.flow import graph as graph_mod                         # noqa: E402
from gabbro.flow.graph import ActionError, Interrupted             # noqa: E402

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


def stderr_kept(build, sw):
    '''a succeeded task's stderr in a local run (issue #245): said on
    the driver's stderr as the task finishes, each line led by the
    task's name, and kept whole in <workdir>/logs/<task>/, for a
    pipeline task (cat over two inputs whose origins differ) and a
    plain one (histogram dropping values) alike, side by side in the
    pool; a task that says nothing leaves nothing.'''
    sw.mkdir(parents=True)
    for name, o1 in (('a', 0), ('b', 5), ('c', 0)):
        with open(sw / f'{name}.rsf', 'wb') as fh:
            subprocess.run([str(build / 'gbspike'), 'n1=10', 'n2=3',
                            f'o1={o1}', 'pack=y'], stdout=fh, check=True)
    flow = Flow(workdir=sw / '.gabbro')
    flow.resolver = resolve
    flow.tool(resolve('histogram'))
    flow.run(str(sw / 'piped.rsf'), inputs=[str(sw / 'a.rsf'), str(sw / 'b.rsf')],
             pipeline=[('cat', {'axis': 3})])
    flow.add(Task(name='hist', tool='histogram', inputs=[str(sw / 'c.rsf')],
                  output=str(sw / 'hist.rsf'),
                  params={'n1': 4, 'min': 0, 'max': 0.5}))
    flow.run(str(sw / 'quiet.rsf'), pipeline=[('spike', {'n1': 10})])
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        done = flow.run(executor=DispatchExecutor(flow, jobs=2, gpus=0),
                        jobs=2)
    lines = sorted(said.getvalue().splitlines())
    want  = {'piped': "cat: input 2 has o1=5, the first has o1=0; the "
                      "output keeps the first's origins",
             'hist':  'histogram: 30 values outside [0, 0.5] dropped'}
    check('a succeeded task\'s stderr is said, led by the task\'s name',
          done == 3 and lines == sorted(f'{k}: {v}' for k, v in want.items()),
          f'ran {done}: {lines}')
    for task, text in want.items():
        kept = sorted((sw / '.gabbro' / 'logs' / task).glob('local-*.err'))
        check(f'{task}: its stderr is kept whole under logs/{task}/',
              len(kept) == 1 and kept[0].read_text() == text + '\n',
              str(kept))
    check('a task that says nothing leaves no log',
          not (sw / '.gabbro' / 'logs' / 'quiet').exists())

    ## a log that cannot be written does not fail a task that succeeded;
    ## the block says where it is not kept.
    (sw / 'hist.rsf').unlink()
    shutil.rmtree(sw / '.gabbro' / 'logs' / 'hist', ignore_errors=True)
    (sw / '.gabbro' / 'logs').mkdir(exist_ok=True)
    (sw / '.gabbro' / 'logs' / 'hist').write_text('in the way\n')
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        done = flow.run(executor=ProcExecutor(flow))
    lines = said.getvalue().splitlines()
    check('a log in the way is said, and the task still succeeds',
          done == 1 and len(lines) == 2
          and lines[0] == f'hist: {want["hist"]}'
          and lines[1].startswith('hist: this stderr is not kept in '),
          f'ran {done}: {lines}')


def plain_stdin(sw):
    '''a plain task does not read the stdin of whatever started the
    run (part of issue #248): its tool is started on /dev/null, as
    the first stage of a pipeline is. the driver's stdin is made a
    pipe holding a line, and a stand-in tool that copies its stdin to
    its output must write nothing.'''
    sw.mkdir(parents=True)
    grab = sw / 'grab'
    grab.write_text('#!/bin/sh\ncat > "$1"\n')
    grab.chmod(0o755)
    flow = Flow(workdir=sw / '.gabbro')
    flow.tool(ToolInfo(name='grab', tool_id='grab@1', binary=str(grab)))
    flow.add(Task(name='plain', tool='grab', inputs=[],
                  output=str(sw / 'got.txt'), params={}))
    r, w = os.pipe()
    os.write(w, b"the driver's stdin\n")
    os.close(w)
    keep = os.dup(0)
    os.dup2(r, 0)
    try:
        done = flow.run(executor=ProcExecutor(flow))
    finally:
        os.dup2(keep, 0)
        os.close(keep)
        os.close(r)
    got = (sw / 'got.txt').read_bytes()
    check('a plain task is started on an empty stdin, not the driver\'s',
          done == 1 and got == b'', f'ran {done}, its tool read {got!r}')


def whole_second():
    '''the whole second the clock is in, in ns: the time a filesystem
    that keeps whole seconds (HFS+, BeeGFS) gives a write made now.'''
    return time.time_ns() // 10**9 * 10**9


class WholeSeconds(ProcExecutor):
    '''the local executor on a filesystem that keeps whole seconds,
    simulated on any as adversarial a38 to a40 do: each output is given
    the whole second the clock is in as its task ends, the time such a
    filesystem gives the write, before the engine records it.'''

    def run(self, task, gpus=None, cpus=None):
        got = super().run(task, gpus=gpus, cpus=cpus)
        sec = whole_second()
        os.utime(task.output, ns=(sec, sec))
        return got


class Watch:
    '''what the cache did while it was watched: reads, by path, the
    times Cache.content_hash opened a file to read it in full; waits,
    the length [s] of each sleep the cache module took; and during,
    callables run one per wait, inside it, each given True before the
    sleep and False after it.'''

    def __init__(self):
        self.reads  = {}
        self.waits  = []
        self.during = []


@contextlib.contextmanager
def watched(large):
    '''the cache module watched (Watch) for the length of a block,
    every file counted as large when asked, else none: SETTLE_BYTES
    is the one thing changed, and the clock and the time rule are the
    module's own.'''
    w      = Watch()
    inside = []
    keep   = Cache.content_hash
    size   = cache_mod.SETTLE_BYTES

    def content_hash(self, path, verify='stat'):
        inside.append(path)
        try:
            return keep(self, path, verify=verify)
        finally:
            inside.pop()

    def opened(path, *args, **kw):
        if inside:
            w.reads[inside[-1]] = w.reads.get(inside[-1], 0) + 1
        return open(path, *args, **kw)

    class Clock:
        def __getattr__(self, name):
            return getattr(time, name)

        def sleep(self, secs):
            w.waits.append(secs)
            act = w.during.pop(0) if w.during else None
            if act:
                act(True)
            time.sleep(secs)
            if act:
                act(False)

    Cache.content_hash     = content_hash
    cache_mod.open         = opened
    cache_mod.time         = Clock()
    cache_mod.SETTLE_BYTES = 1 if large else 1 << 62
    try:
        yield w
    finally:
        Cache.content_hash     = keep
        cache_mod.time         = time
        cache_mod.SETTLE_BYTES = size
        del cache_mod.open


def read_once(sw):
    '''a filesystem that keeps whole seconds, and the wait that keeps
    a large fresh output from being read twice (issue #336): the stat
    tier waits for the clock to pass such a file's time by two seconds
    before it reads it, so the fingerprint keeps its time and the next
    plan reads nothing. the time rule of issue #221 is as it was: a
    time is kept only from a stat taken after the wait, and the read
    follows that stat.'''
    def kept(cache, path):
        return cache.conn.execute('SELECT mtime_ns FROM fingerprint '
                                  'WHERE path=?', (str(path),)).fetchone()

    def b2(data):
        return hashlib.blake2b(data, digest_size=16).hexdigest()

    ## a packed pipeline output and the task that reads it, run and
    ## planned twice at once. the engine records each output's digest
    ## as it is written (Cache.remember), with no time while the clock
    ## is within two seconds of the output's.
    counts = {}
    for size, large in (('large', True), ('small', False)):
        d = sw / size
        d.mkdir(parents=True)
        flow = build_flow(d)
        took = {}
        keep = flow.cache.remember

        def remember(path, digest, keep=keep, flow=flow, took=took):
            keep(path, digest)
            took[path] = (os.stat(path).st_mtime_ns, kept(flow.cache, path))

        flow.cache.remember = remember
        with watched(large) as w:
            done  = flow.run(executor=WholeSeconds(flow))
            plans = [flow.stale(), flow.stale()]
        outs = [str(d / 'wind.rsf'), str(d / 'sm.rsf')]
        check(f'[control] {size}: each output was recorded as it was '
              f'written, with a whole-second time and no time in its row',
              done == 2 and all(o in took and took[o][0] % 10**9 == 0
                                and took[o][1] == (None,) for o in outs),
              f'ran {done}: {took}')
        check(f'[control] {size}: the run and both plans leave nothing to '
              f'rebuild', plans == [set(), set()], repr(plans))
        counts[size] = ([w.reads.get(o, 0) for o in outs], list(w.waits),
                        [kept(flow.cache, o) for o in outs],
                        [(os.stat(o).st_mtime_ns,) for o in outs])
    reads, waits, rows, times = counts['large']
    check('a large fresh output with a whole-second time is read once by '
          'the stat tier, not again at the next plan',
          reads == [1, 1], f'reads of wind.rsf and sm.rsf: {reads}')
    check('each was waited for, two seconds at most',
          len(waits) >= 2 and 0 < sum(waits) <= 2 * 2.0, repr(waits))
    check('and its fingerprint keeps its time', rows == times,
          f'{rows} against {times}')
    reads, waits, rows, times = counts['small']
    check('a small one is not waited for, and is read again',
          waits == [] and reads[0] >= 2 and reads[1] >= 1,
          f'waits {waits}, reads {reads}')

    ## the time rule under the wait, at the cache. a rewrite in place
    ## at the file's size while the cache waits, given the second of
    ## the file's time as a filesystem that keeps whole seconds gives
    ## it early in the wait: the read comes after the wait, so the
    ## digest is that of the bytes on disk.
    f = sw / 'raw.bin'
    c = Cache(sw / 'probe.db')
    f.write_bytes(bytes(range(64)))
    sec = whole_second()
    os.utime(f, ns=(sec, sec))

    def early(before, sec=sec):
        if before:
            f.write_bytes(bytes(reversed(range(64))))
            os.utime(f, ns=(sec, sec))

    with watched(True) as w:
        w.during.append(early)
        got = c.content_hash(str(f))
    check('a rewrite during the wait, in the second of the file\'s time, '
          'is what is read',
          0 < sum(w.waits) <= 2.0 and got == b2(f.read_bytes())
          and kept(c, f) == (sec,),
          f'waits {w.waits}, digest {got}, on disk {b2(f.read_bytes())}, '
          f'row {kept(c, f)}')

    ## a rewrite as the wait ends has the second the clock is in then:
    ## it is what is read, its time is not kept, nothing is waited for
    ## again, and a rewrite in that second is read at the next look.
    f.write_bytes(bytes(range(64)))
    sec = whole_second()
    os.utime(f, ns=(sec, sec))
    late = []

    def at_end(before):
        if not before:
            late.append(whole_second())
            f.write_bytes(b'x' * 64)
            os.utime(f, ns=(late[0], late[0]))

    c.forget()
    with watched(True) as w:
        w.during.append(at_end)
        got = c.content_hash(str(f))
    check('a rewrite as the wait ends is read, and its time is not kept',
          0 < sum(w.waits) <= 2.0 and got == b2(b'x' * 64)
          and kept(c, f) == (None,),
          f'waits {w.waits}, digest {got}, row {kept(c, f)}')
    sec = late[0] if late else whole_second()
    f.write_bytes(b'y' * 64)
    os.utime(f, ns=(sec, sec))
    c.forget()
    with watched(False) as w:
        got = c.content_hash(str(f))
    check('so a rewrite in its second is read at the next look',
          got == b2(b'y' * 64), got)

    ## no wait where none would settle the time, or where the digest
    ## is older than the wait: a time ahead of the clock, and a digest
    ## handed to Cache.remember (adversarial a40 holds that one to a
    ## rewrite in its second).
    ahead = whole_second() + 10 * 10**9
    os.utime(f, ns=(ahead, ahead))
    c.forget()
    with watched(True) as w:
        c.content_hash(str(f))
    check('a time ahead of the clock is not waited for, nor kept',
          w.waits == [] and kept(c, f) == (None,),
          f'waits {w.waits}, row {kept(c, f)}')
    sec = whole_second()
    os.utime(f, ns=(sec, sec))
    with watched(True) as w:
        c.remember(str(f), b2(f.read_bytes()))
    check('a digest taken as the file was written is recorded without a '
          'wait, and without its time',
          w.waits == [] and kept(c, f) == (None,),
          f'waits {w.waits}, row {kept(c, f)}')
    c.close()


def second_interrupt(sw):
    '''a second interrupt that comes while the wavefront says it is
    waiting for the tasks running ends the run as one that comes
    during the wait does (issue #427): the Interrupted naming the task
    and saying it was left, its output removed, not a bare
    KeyboardInterrupt with the partial output kept. no signal is
    sent: the first interrupt is raised from the wavefront's wait once
    the task has written and holds, the second from the print of the
    waiting line, the two statements a signal would reach. the task
    is run by an executor of the test's own, in a thread of the pool
    as a python action is.'''
    sw.mkdir(parents=True)
    began, go = threading.Event(), threading.Event()
    said      = []

    class Holds:
        def run(self, task, **kw):
            Path(task.output).write_text('partial\n')
            began.set()
            go.wait(60)

    def first(*a, **k):
        began.wait(60)
        raise KeyboardInterrupt

    def second(*a, **k):
        said.append(str(a[0]) if a else '')
        raise KeyboardInterrupt

    f = Flow(workdir=sw / '.gabbro')
    f.tool(ToolInfo(name='stub', tool_id='stub@1', binary_hash='0' * 64))
    f.add(Task(name='held', tool='stub', inputs=[],
               output=str(sw / 'held.txt')))
    real = graph_mod.wait
    graph_mod.wait, graph_mod.print = first, second
    try:
        f.run(executor=Holds(), jobs=2)
        err = None
    except BaseException as exc:                              # noqa: BLE001
        err = exc
    finally:
        graph_mod.wait = real
        del graph_mod.print
        go.set()
    check('a second interrupt at the waiting line ends the run as the '
          'second interrupt does',
          isinstance(err, Interrupted) and err.running == ['held']
          and err.abandoned == ['held'] and not (sw / 'held.txt').exists()
          and len(said) == 1 and said[0].startswith('interrupted; waiting'),
          f'{type(err).__name__} {vars(err) if err else ""}, said {said}, '
          f'output kept: {(sw / "held.txt").exists()}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    ap.add_argument('--chatty-child', action='store_true',
                    help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.chatty_child:
        os.environ.setdefault('GB_BIN', str(Path(args.build).absolute()))
        return chatty_child(Path(args.workdir))
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-pipeline-')
        atexit.register(tidy, args.workdir)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'pipeline: keeps the datapath {GB_DATAPATH_DIR}')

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

    ## f.add takes the Task f.run returned as f.run does, edge and all,
    ## and refuses what is neither a path nor a Task (issue #291).
    tdir  = Path(tempfile.mkdtemp(prefix='gb-taskin-'))
    tflow = build_flow(tdir)
    tflow.add(Task(name='copy', tool='py', inputs=[tflow.by_name['wind']],
                   output=str(tdir / 'copy.rsf'),
                   action=lambda i, o, p: None))
    reasons = {t.name: r for t, _, r in tflow.plan()}
    check('Task(inputs=[task]) is the task output, with the edge',
          tflow.by_name['copy'].inputs == [str(tdir / 'wind.rsf')]
          and reasons['copy'] == 'upstream wind will rebuild',
          f'{tflow.by_name["copy"].inputs} {reasons["copy"]}')
    try:
        tflow.add(Task(name='odd', tool='py', inputs=[3], output='odd.txt'))
        got = None
    except FlowError as exc:
        got = str(exc)
    check('an input neither a path nor a Task is refused, named',
          got == 'task odd: input 3 is neither a path nor a Task; inputs '
                 'are paths, or the Task f.run returned', str(got))
    shutil.rmtree(tdir, ignore_errors=True)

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

    ## an input the first tool does not read is refused at declaration
    ## (issue #232). a pipeline's output is the redirect, so a tool
    ## that reads one input and is handed a second by position takes
    ## it for its output: before the refusal the run wrote the window
    ## of raw1 over raw2 and nothing to the target.
    raw1, raw2 = work / 'raw1.rsf', work / 'raw2.rsf'
    fr = Flow(workdir=work / '.gabbro')
    fr.resolver = resolve
    fr.run(str(raw1), pipeline=[('spike', {'n1': 8, 'mag': 1})])
    fr.run(str(raw2), pipeline=[('spike', {'n1': 8, 'mag': 5})])
    fr.run(executor=ProcExecutor(fr))
    before = raw2.read_bytes()

    fx = Flow(workdir=work / '.gabbro')
    fx.resolver = resolve
    try:
        fx.run(str(work / 'extra.rsf'), inputs=[str(raw1), str(raw2)],
               pipeline=[('window', {'n1': 2})])
        check('an input the first tool does not read raises at declaration',
              False, 'no error')
    except FlowError as exc:
        check('an input the first tool does not read raises at declaration',
              'reads one input by position' in str(exc), str(exc))
        check('the refusal names the file that would be written over',
              repr(str(raw2)) in str(exc), str(exc))
    try:
        fx.run(str(work / 'gen.rsf'), inputs=[str(raw2)],
               pipeline=[('spike', {'n1': 4})])
        check('an input handed to a generator raises at declaration',
              False, 'no error')
    except FlowError as exc:
        check('an input handed to a generator raises at declaration',
              'reads no input by position' in str(exc), str(exc))
    check('the refused input keeps its bytes', raw2.read_bytes() == before)

    ## what each kind of tool says it reads by position: one, none,
    ## two, any number, and one beside a file a parameter names.
    reads = {t: resolve(t).max_inputs
             for t in ('window', 'spike', 'convolve', 'add', 'nmo', 'math')}
    want  = {'window': 1, 'spike': 0, 'convolve': 2, 'add': None,
             'nmo': 1, 'math': 1}
    check('the positional inputs of a tool are read from --describe',
          reads == want, f'{reads}')

    ## a tool of several inputs still takes them all.
    fy = Flow(workdir=work / '.gabbro')
    fy.resolver = resolve
    fy.run(str(work / 'sum.rsf'), inputs=[str(raw1), str(raw2)],
           pipeline=[('add', {})])
    try:
        done = fy.run(executor=ProcExecutor(fy))
        check('a tool of several inputs takes them all',
              done == 1 and attr(build, 'max', work / 'sum.rsf') == '6',
              f'ran {done}, max {attr(build, "max", work / "sum.rsf")}')
    except (FlowError, ProcError) as exc:
        check('a tool of several inputs takes them all', False, str(exc))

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

    ## ---- hashing while writing (ADR 0019) --------------------------
    ## a packed pipeline output goes through the copy loop, and the
    ## digest it hands back is exactly what a read of the file gives.
    hw = work / 'hash-while-writing'
    hw.mkdir()
    hflow = build_flow(hw)
    ex    = ProcExecutor(hflow)
    got   = ex.run(hflow.by_name['wind'])
    fresh = Cache(hw / 'probe.db')
    check('a packed pipeline output returns its digest',
          isinstance(got, dict) and 'output_hash' in got, repr(got))
    check('the streamed digest is file_digest of the file',
          got and got['output_hash'] ==
          fresh.file_digest(str(hw / 'wind.rsf'), verify='hash'),
          repr(got))
    done = hflow.run(executor=ProcExecutor(hflow))
    prov = json.loads((hw / 'sm.rsf.prov.json').read_text())
    check('the engine records the streamed digest',
          done == 2 and prov['output_hash'] ==
          fresh.file_digest(str(hw / 'sm.rsf'), verify='hash'),
          repr(prov.get('output_hash')))
    check('a rerun after a streamed record is a no-op',
          hflow.run(executor=ProcExecutor(hflow)) == 0)
    check('gb plan agrees at verify=hash', hflow.stale(verify='hash') == set(),
          repr(hflow.stale(verify='hash')))

    ## the streamed record is no weaker than a read: the output
    ## rotting afterwards is still caught, by the stat tier when the
    ## edit moves the file, by verify=hash when it does not.
    wind = hw / 'wind.rsf'
    raw  = wind.read_bytes()
    st   = wind.stat()
    wind.write_bytes(raw[:-1] + bytes([raw[-1] ^ 0xff]))
    os.utime(wind, ns=(st.st_atime_ns, st.st_mtime_ns))
    check('a same-size same-mtime corruption is caught at verify=hash',
          hflow.stale(verify='hash') == {'wind', 'sm'},
          repr(hflow.stale(verify='hash')))
    wind.write_bytes(raw[: len(raw) // 2])
    check('a truncated streamed output is caught by the stat tier',
          hflow.stale() == {'wind', 'sm'}, repr(hflow.stale()))
    wind.write_bytes(raw)
    hflow.run(executor=ProcExecutor(hflow))

    ## the fallbacks read back. a split layout: the tool must see a
    ## file to place its binary by, and the digest folds the binary.
    sflow = Flow(workdir=hw / '.gabbro-split')
    sflow.resolver = resolve
    sflow.run(str(hw / 'split.rsf'), pack=False,
              pipeline=[('spike', {'n1': 10, 'n2': 3})])
    got = ProcExecutor(sflow).run(sflow.by_name['split'])
    check('a split pipeline output reads back', got is None, repr(got))
    done = sflow.run(executor=ProcExecutor(sflow))
    prov = json.loads((hw / 'split.rsf.prov.json').read_text())
    check('the split record folds the binary',
          done == 1 and '+' in prov['output_hash'] and
          prov['output_hash'] ==
          fresh.file_digest(str(hw / 'split.rsf'), verify='hash'),
          repr(prov.get('output_hash')))

    ## a plain task: the tool writes its named output itself, by
    ## seek if it likes, so the engine reads it back.
    pflow = Flow(workdir=hw / '.gabbro-plain')
    pflow.resolver = resolve
    pflow.tool(resolve('spike'))
    pflow.add(Task(name='plain', tool='spike', inputs=[],
                   output=str(hw / 'plain.rsf'),
                   params={'n1': 10}))
    got = ProcExecutor(pflow).run(pflow.by_name['plain'])
    check('a plain task reads back', got is None, repr(got))

    ## a stage that names the output itself writes it behind the
    ## redirect (out=, a side output at the target): read back.
    nflow = Flow(workdir=hw / '.gabbro-named')
    nflow.resolver = resolve
    named = hw / 'named.sh'
    named.write_text('#!/bin/sh\nfor a; do case $a in out=*) '
                     'printf "n1=1\\n" > "${a#out=}";; esac; done\n')
    named.chmod(0o755)
    nflow.tool(ToolInfo(name='named', tool_id='named@1',
                        binary=str(named)))
    nflow.run(str(hw / 'named.rsf'),
              pipeline=[('named', {'out': str(hw / 'named.rsf')})])
    got = ProcExecutor(nflow).run(nflow.by_name['named'])
    check('a stage naming the output reads back',
          got is None and (hw / 'named.rsf').read_text() == 'n1=1\n',
          repr(got))

    ## out= is universal, not declared: a tool that checks its params
    ## takes it on the last stage naming the target, and nowhere else
    nflow.tool(ToolInfo(name='decl', tool_id='decl@1', binary=str(named),
                        param_names=('n1',)))
    task = nflow.run(str(hw / 'decl.rsf'),
                     pipeline=[('decl', {'n1': 1,
                                         'out': str(hw / 'decl.rsf')})])
    check('a declared tool takes out= naming the target', task is not None)
    for what, pipe in (('another file',
                        [('decl', {'out': str(hw / 'other.rsf')})]),
                       ('a middle stage',
                        [('decl', {'out': str(hw / 'mid.rsf')}),
                         ('decl', {})])):
        try:
            nflow.run(str(hw / 'mid.rsf'), pipeline=pipe,
                      name=f'bad-{what.split()[-1]}')
            check(f'out= on {what} fails at plan time', False, 'no error')
        except FlowError as exc:
            check(f'out= on {what} fails at plan time',
                  'out= may only name' in str(exc), str(exc))

    ## a streamed file that turns out to be a header naming a
    ## binary is read back too, so the digest folds the binary.
    side = hw / 'side.bin'
    side.write_bytes(b'abcd')
    hdr  = hw / 'hdr.sh'
    hdr.write_text(f'#!/bin/sh\nprintf \'n1=4\\nesize=1\\n'
                   f'data_format="native_uchar"\\nin="{side}"\\n\'\n')
    hdr.chmod(0o755)
    nflow.tool(ToolInfo(name='hdr', tool_id='hdr@1', binary=str(hdr)))
    nflow.run(str(hw / 'hdr.rsf'), pipeline=[('hdr', {})])
    got = ProcExecutor(nflow).run(nflow.by_name['hdr'])
    check('a streamed header naming a binary reads back',
          got is None, repr(got))

    ## a stage that dies mid-stream: what it wrote is discarded and
    ## the error names the stage, exactly as with a file redirect.
    mid = hw / 'mid.sh'
    mid.write_text('#!/bin/sh\nhead -c 100000 /dev/zero\n'
                   'echo "gave up" >&2\nexit 3\n')
    mid.chmod(0o755)
    mflow = Flow(workdir=hw / '.gabbro-mid')
    mflow.resolver = resolve
    mflow.tool(ToolInfo(name='mid', tool_id='mid@1', binary=str(mid)))
    mflow.run(str(hw / 'mid.rsf'),
              pipeline=[('spike', {'n1': 10}), ('mid', {})])
    try:
        mflow.run(executor=ProcExecutor(mflow))
        check('a stage dying mid-stream raises', False, 'no exception')
    except ProcError as exc:
        check('a stage dying mid-stream raises', True)
        check('the mid-stream error names the stage',
              'stage 2 (mid) exited 3: gave up' in str(exc), str(exc))
    check('a mid-stream failure leaves no output',
          not (hw / 'mid.rsf').exists() and
          not (hw / 'mid.rsf.prov.json').exists())

    ## a stage whose stderr is not utf-8 (outside review 2026-12-01,
    ## issue #165): the exit codes decide, not the decoding. a stage
    ## that succeeded is recorded; one that failed leaves nothing and
    ## is named; a plain task and --describe report the same way.
    for rc in (0, 3):
        ff = hw / f'ff{rc}.sh'
        ff.write_text(f'#!/bin/sh\nprintf "\\377 odd\\n" >&2\ncat\n'
                      f'exit {rc}\n')
        ff.chmod(0o755)
        uflow = Flow(workdir=hw / f'.gabbro-ff{rc}')
        uflow.resolver = resolve
        uflow.tool(ToolInfo(name=f'ff{rc}', tool_id=f'ff{rc}@1',
                            binary=str(ff)))
        uflow.run(str(hw / f'ff{rc}.rsf'),
                  pipeline=[('spike', {'n1': 10}), (f'ff{rc}', {})])
        try:
            done, err = uflow.run(executor=ProcExecutor(uflow)), ''
        except Exception as exc:                              # noqa: BLE001
            done, err = 0, f'{type(exc).__name__}: {exc}'
        if rc == 0:
            check('a stage with non-utf-8 stderr that exits 0 is recorded',
                  done == 1 and uflow.stale() == set()
                  and attr(build, 'max', hw / 'ff0.rsf') == '1', err)
        else:
            check('a stage with non-utf-8 stderr that fails is named',
                  err.startswith('ProcError') and
                  'stage 2 (ff3) exited 3: � odd' in err, err)
            check('a stage with non-utf-8 stderr that fails leaves nothing',
                  not (hw / 'ff3.rsf').exists())
    fx = hw / 'ffx.sh'
    fx.write_text('#!/bin/sh\nprintf "\\377 odd\\n" >&2\nexit 3\n')
    fx.chmod(0o755)
    xflow = Flow(workdir=hw / '.gabbro-ffx')
    xflow.tool(ToolInfo(name='ffx', tool_id='ffx@1', binary=str(fx)))
    xflow.add(Task(name='ffx', tool='ffx', inputs=[],
                   output=str(hw / 'ffx.rsf')))
    for what, call in (('a plain task',
                        lambda: xflow.run(executor=ProcExecutor(xflow))),
                       ('--describe', lambda: describe(fx))):
        try:
            call()
            err = 'no exception'
        except Exception as exc:                              # noqa: BLE001
            err = f'{type(exc).__name__}: {exc}'
        check(f'{what} with non-utf-8 stderr that fails raises ProcError',
              err.startswith('ProcError') and '� odd' in err, err)

    ## a relative path holding = or starting with - (outside review
    ## 2026-12-01, issue #166) reaches the tool with ./ in front, so
    ## it reads a file and not key=value or an option: as a pipeline's
    ## positional input, and as a plain task's input and output. a
    ## plain relative path goes as it is [control].
    ew = hw / 'eq'
    for d in ('run=3', '--d', 'plain'):
        (ew / d).mkdir(parents=True)
    cwd = os.getcwd()
    os.chdir(ew)
    try:
        for d in ('plain', 'run=3', '--d'):
            eflow = Flow(workdir=ew / '.gabbro')
            eflow.resolver = resolve
            eflow.tool(resolve('cp'))
            eflow.run(f'./{d}/sp.rsf', pipeline=[('spike', {'n1': 8})],
                      name='sp')
            eflow.run(f'{d}/sm.rsf', inputs=[f'./{d}/sp.rsf'],
                      pipeline=[('smooth', {'rect1': 2})], name='sm')
            eflow.add(Task(name='cp', tool='cp', inputs=[f'{d}/sp.rsf'],
                           output=f'{d}/cp.rsf'))
            if d == 'plain':
                argv = ProcExecutor(eflow).argv(eflow.by_name['cp'])
                check('a plain relative path goes to the tool as it is',
                      argv[-3:] == ['plain/sp.rsf', 'plain/cp.rsf', 'pack=y'],
                      str(argv))
            try:
                done, err = eflow.run(executor=ProcExecutor(eflow)), ''
            except ProcError as exc:
                done, err = 0, str(exc)
            check(f'{d}/: a positional input and a named output are files',
                  done == 3 and attr(build, 'mean', ew / d / 'sm.rsf') == '1'
                  and attr(build, 'mean', ew / d / 'cp.rsf') == '1',
                  f'ran {done}: {err}')
    finally:
        os.chdir(cwd)

    ## a multi-megabyte output through the loop, values intact.
    bflow = Flow(workdir=hw / '.gabbro-big')
    bflow.resolver = resolve
    bflow.run(str(hw / 'big.rsf'),
              pipeline=[('spike', {'n1': 200000, 'n2': 40}),
                        ('window', {'j1': 2})])
    done = bflow.run(executor=ProcExecutor(bflow))
    prov = json.loads((hw / 'big.rsf.prov.json').read_text())
    ## the pipe widening is linux's fcntl, imported where it is used:
    ## the engine imports, and the copy loop runs, where there is no
    ## fcntl (outside review 2026-12-01, issue #168). the first
    ## command is the issue's.
    penv = {**os.environ, 'PYTHONPATH': str(HERE.parent.parent / 'python')}
    p = subprocess.run([sys.executable, '-B', '-c',
                        'import sys; sys.modules["fcntl"] = None; '
                        'import gabbro.flow'],
                       capture_output=True, text=True, env=penv)
    check('the engine imports without fcntl', p.returncode == 0,
          p.stderr.strip()[-200:])
    p = subprocess.run([sys.executable, '-B', '-c',
                        'import os, sys\nsys.modules["fcntl"] = None\n'
                        'from gabbro.flow.proc import stream_digest\n'
                        'r, w = os.pipe()\nos.write(w, b"abc")\nos.close(w)\n'
                        'print(stream_digest(r, sys.argv[1])[0])\n',
                        str(hw / 'nofcntl.bin')],
                       capture_output=True, text=True, env=penv)
    check('the copy loop runs without fcntl',
          p.returncode == 0 and p.stdout.strip() == '3'
          and (hw / 'nofcntl.bin').read_bytes() == b'abc',
          p.stderr.strip()[-200:])

    check('a 16 MB output streams and verifies',
          done == 1 and attr(build, 'mean', hw / 'big.rsf') == '1'
          and prov['output_hash'] ==
          fresh.file_digest(str(hw / 'big.rsf'), verify='hash'),
          f'ran {done}')

    ## a file one task writes through a stage's parameter and another
    ## lists in inputs= (issue #243): winselect keepout= writes which
    ## windows it kept, drop= reads them. the reader is declared
    ## first; the engine orders it after the writer, serial and in
    ## the pool, and after a change to the writer one run leaves the
    ## reader current. six windows of rms 1 to 6.
    sw = work / 'side'
    sw.mkdir()
    win, idx = sw / 'win.rsf', sw / 'idx.rsf'
    with open(win, 'wb') as fh:
        subprocess.run([str(build / 'gbspike'), 'n1=2', 'n2=1', 'n3=6',
                        'nsp=6', 'k3=1,2,3,4,5,6', 'mag=1,2,3,4,5,6',
                        'pack=y'], stdout=fh, check=True)

    def side_flow(keep=50, writers=1):
        f = Flow(workdir=sw / '.gabbro')
        f.resolver = resolve
        f.run(str(sw / 'loud.rsf'), inputs=[str(win), str(idx)],
              pipeline=[('winselect', dict(keep=100, drop=str(idx)))])
        for n in range(writers):
            f.run(str(sw / f'quiet{n or ""}.rsf'), inputs=[str(win)],
                  pipeline=[('winselect', dict(keep=keep,
                                               keepout=str(idx)))])
        return f

    def windows(path):
        p = subprocess.run([str(build / 'gbin'), str(path)],
                           capture_output=True, text=True)
        m = re.search(r'n3=(\d+)', p.stdout)
        return int(m.group(1)) if m else None

    for jobs in (1, 2, 2, 2):
        for p in sw.iterdir():
            if p.name == '.gabbro':
                shutil.rmtree(p)
            elif p != win:
                p.unlink()
        f = side_flow()
        try:
            done, err = f.run(executor=ProcExecutor(f), jobs=jobs), ''
        except (FlowError, ProcError) as exc:
            done, err = 0, str(exc)
        check(f'the reader of a side file, declared first, runs after its '
              f'writer (jobs={jobs})',
              done == 2 and windows(sw / 'loud.rsf') == 3, f'ran {done}: {err}')
    f = side_flow(keep=34)
    reasons = {t.name: r for t, _, r in f.plan()}
    try:
        done, err = f.run(executor=ProcExecutor(f), jobs=2), ''
    except (FlowError, ProcError) as exc:
        done, err = 0, str(exc)
    check('a change to the writer reruns the reader after it, in one run',
          reasons.get('loud') == 'upstream quiet will rebuild' and done == 2
          and side_flow(keep=34).stale() == set()
          and windows(sw / 'loud.rsf') == 4,
          f'{reasons} ran {done}: {err}')
    try:
        side_flow(writers=2).plan()
        got = 'no error'
    except FlowError as exc:
        got = str(exc)
    check('two tasks writing one file through a parameter are refused',
          got == f"tasks 'quiet' and 'quiet1' both write {idx} through a "
                 f"parameter, and task 'loud' reads it; one task per "
                 f"output", got)

    ## a plain task and an action write through a parameter as a stage
    ## does (ruled 2026-12-05): the reader, declared first, runs after
    ## either writer.
    def clear_side():
        for p in sw.iterdir():
            if p.name == '.gabbro':
                shutil.rmtree(p)
            elif p != win:
                p.unlink()

    def plain_writer():
        f = Flow(workdir=sw / '.gabbro')
        f.resolver = resolve
        f.run(str(sw / 'loud.rsf'), inputs=[str(win), str(idx)],
              pipeline=[('winselect', dict(keep=100, drop=str(idx)))])
        f.add(Task(name='quiet', tool='winselect', inputs=[str(win)],
                   output=str(sw / 'quiet.rsf'),
                   params={'keep': 50, 'keepout': str(idx)}))
        return f

    def write_side(inputs, output, params):
        Path(params['side']).write_text('side\n')
        Path(output).write_text('main\n')

    def read_side(inputs, output, params):
        Path(output).write_text(Path(inputs[0]).read_text().upper())

    def action_writer():
        f = Flow(workdir=sw / '.gabbro')
        f.resolver = resolve
        f.add(Task(name='reader', tool='py', inputs=[str(sw / 'side.txt')],
                   output=str(sw / 'read.txt'), action=read_side))
        f.add(Task(name='writer', tool='py', inputs=[],
                   output=str(sw / 'main.txt'),
                   params={'side': str(sw / 'side.txt')}, action=write_side))
        return f

    for what, make, done_ok in (
            ('a plain task', plain_writer,
             lambda: windows(sw / 'loud.rsf') == 3),
            ('an action', action_writer,
             lambda: (sw / 'read.txt').read_text() == 'SIDE\n')):
        for jobs in (1, 2):
            clear_side()
            f = make()
            try:
                done, err = f.run(executor=DispatchExecutor(f), jobs=jobs), ''
            except (FlowError, ProcError, ActionError) as exc:
                done, err = 0, str(exc)
            check(f'the reader of a file {what} writes through a parameter '
                  f'runs after it (jobs={jobs})',
                  done == 2 and done_ok() and make().stale() == set(),
                  f'ran {done}: {err}')

    ## a side output deleted is made again by its writer, as a lost
    ## output is (ruled 2026-12-05, item 11): the plan names it, the
    ## run reruns the writer, and the reader is judged on the file
    ## the writer made, the same bytes here, so it is up to date.
    clear_side()
    f = side_flow()
    f.run(executor=ProcExecutor(f))
    idx.unlink()
    f = side_flow()
    reasons = {t.name: r for t, _, r in f.plan()}
    try:
        done, err = f.run(executor=ProcExecutor(f)), ''
    except (FlowError, ProcError) as exc:
        done, err = 0, str(exc)
    check('a deleted side output reruns its writer; its reader, given '
          'the same bytes, stays current',
          reasons.get('quiet') == f'its side output {idx} is missing'
          and reasons.get('loud') == 'upstream quiet will rebuild'
          and done == 1 and idx.exists() and side_flow().stale() == set()
          and windows(sw / 'loud.rsf') == 3,
          f'{reasons} ran {done}: {err}')

    ## a writer that leaves its side file unwritten is run again by
    ## every run: its reader fails, and the next plan names the file
    def never_side(inputs, output, params):
        Path(output).write_text('main\n')

    def unwritten():
        f = Flow(workdir=sw / '.gabbro')
        f.add(Task(name='reader', tool='py', inputs=[str(sw / 'side.txt')],
                   output=str(sw / 'read.txt'), action=read_side))
        f.add(Task(name='writer', tool='py', inputs=[],
                   output=str(sw / 'main.txt'),
                   params={'side': str(sw / 'side.txt')}, action=never_side))
        return f

    clear_side()
    said = []
    for _ in range(2):
        f = unwritten()
        try:
            f.run(executor=DispatchExecutor(f), jobs=1)
        except ActionError:
            pass
        said.append({t.name: r for t, _, r in unwritten().plan()}
                    .get('writer'))
    check('a writer that leaves its side file unwritten reruns each run',
          said == [f'its side output {sw / "side.txt"} is missing'] * 2
          and (sw / 'main.txt').exists(), repr(said))

    ## a task that ran to its end with an input missing before and
    ## after it has no key (issue #295): a reader that does not read
    ## the side file its writer left unwritten, and a task whose input
    ## the task before it removed. it fails in the sentence of a
    ## failed task naming the input, its output is removed, and it is
    ## on record as failed, not as made.
    def no_read(inputs, output, params):
        Path(output).write_text('made without reading\n')

    def eats(inputs, output, params):
        Path(inputs[0]).unlink()
        Path(output).write_text('first\n')

    def unread():
        f = Flow(workdir=sw / '.gabbro')
        f.add(Task(name='reader', tool='py', inputs=[str(sw / 'side.txt')],
                   output=str(sw / 'read.txt'), action=no_read))
        f.add(Task(name='writer', tool='py', inputs=[],
                   output=str(sw / 'main.txt'),
                   params={'side': str(sw / 'side.txt')}, action=never_side))
        return f

    def eaten():
        f = Flow(workdir=sw / '.gabbro')
        f.add(Task(name='first', tool='py', inputs=[str(sw / 'extra.txt')],
                   output=str(sw / 'first.txt'), action=eats))
        f.add(Task(name='reader', tool='py',
                   inputs=[str(sw / 'first.txt'), str(sw / 'extra.txt')],
                   output=str(sw / 'read.txt'), action=no_read))
        return f

    for what, make, gone, by in (
            ('its writer left unwritten', unread, sw / 'side.txt',
             ', which task writer writes,'),
            ('the task before it removed', eaten, sw / 'extra.txt', '')):
        for jobs in (1, 2):
            clear_side()
            (sw / 'extra.txt').write_text('extra\n')
            f = make()
            try:
                f.run(executor=DispatchExecutor(f), jobs=jobs)
                err = None
            except Exception as exc:                          # noqa: BLE001
                err = exc
            fail = f.failures().get('reader', {})
            check(f'a task that does not read an input {what} fails in a '
                  f'sentence naming it, and is not recorded (jobs={jobs})',
                  isinstance(err, ActionError)
                  and str(err).startswith(f'task reader: input {gone}{by} '
                                          f'was missing before the task ran')
                  and not (sw / 'read.txt').exists()
                  and not (sw / 'read.txt.prov.json').exists()
                  and fail.get('key', '') is None
                  and 'reader' in make().stale(),
                  f'{type(err).__name__}: {err}; on record {fail}')

    ## the same of a task with no action, run by an executor of the
    ## caller's own: the error is the one a tool task fails with
    class Stub:
        def run(self, task, **kw):
            if task.name == 'first':
                (sw / 'extra.txt').unlink()
            Path(task.output).write_text('made\n')

    clear_side()
    (sw / 'extra.txt').write_text('extra\n')
    f = Flow(workdir=sw / '.gabbro')
    f.tool(ToolInfo(name='stub', tool_id='stub@1', binary_hash='0' * 64))
    f.add(Task(name='first', tool='stub', inputs=[str(sw / 'extra.txt')],
               output=str(sw / 'first.txt')))
    f.add(Task(name='reader', tool='stub',
               inputs=[str(sw / 'first.txt'), str(sw / 'extra.txt')],
               output=str(sw / 'read.txt')))
    try:
        f.run(executor=Stub())
        err = None
    except Exception as exc:                                  # noqa: BLE001
        err = exc
    check('a tool task whose input is missing before and after it fails '
          'as a tool task does, and is not recorded',
          isinstance(err, ProcError)
          and str(err).startswith(f'task reader: input {sw / "extra.txt"} '
                                  f'was missing before the task ran')
          and not (sw / 'read.txt').exists()
          and f.failures().get('reader', {}).get('key', '') is None,
          f'{type(err).__name__}: {err}')

    ## the universal options in a pipeline stage (issue #289): out= and
    ## output= are taken on the last stage naming the task's output,
    ## verbose= as a parameter like any other, which reaches the tool
    ## and the key; input=, pack= and binary= are refused, the
    ## engine's to set in a pipeline, in a sentence saying what to
    ## write instead. out= is the control, taken before as now.
    uw = work / 'universal'
    uw.mkdir()

    def uflow(**opt):
        f = Flow(workdir=uw / '.gabbro')
        f.resolver = resolve
        raw = f.run(str(uw / 'raw.rsf'),
                    pipeline=[T.spike(n1=100, n2=4, k1=50)])
        f.run(str(uw / 'sm.rsf'), inputs=[raw],
              pipeline=[T.smooth(rect1=5, **opt)])
        return f

    def refusal(**opt):
        try:
            uflow(**opt)
            return 'no error'
        except FlowError as exc:
            return str(exc)

    for opt in ('out', 'output'):
        try:
            f = uflow(**{opt: str(uw / 'sm.rsf')})
            done, err = f.run(executor=ProcExecutor(f)), ''
        except (FlowError, ProcError) as exc:
            done, err = 0, str(exc)
        check(f'{opt}= naming the task output on the last stage is taken',
              done == 2 and attr(build, 'max', uw / 'sm.rsf') == '0.2'
              and f.stale() == set(), f'ran {done}: {err}')
        shutil.rmtree(uw)
        uw.mkdir()
        got = refusal(**{opt: str(uw / 'other.rsf')})
        check(f'{opt}= naming another file is refused',
              got == f"smooth: {opt}= may only name the task output "
                     f"{str(uw / 'sm.rsf')!r}, on the last stage", got)
    try:
        f = uflow()
        f.run(executor=ProcExecutor(f))
        fv = uflow(verbose=True)
        stale = fv.stale()
        done, err = fv.run(executor=ProcExecutor(fv)), ''
    except (FlowError, ProcError) as exc:
        stale, done, err = None, 0, str(exc)
    side = json.loads((uw / 'sm.rsf.prov.json').read_text()) \
        if (uw / 'sm.rsf.prov.json').exists() else {}
    check('verbose= is taken, reaches the tool, and is part of the key',
          stale == {'sm'} and done == 1
          and side.get('stages', [{}])[0].get('params', {}).get('verbose')
          == 'y', f'{stale} ran {done}: {err}')
    for opt, val, instead in (
            ('input', str(uw / 'raw.rsf'), 'list the file in inputs= instead'),
            ('pack', True, "write f.run(..., pack=False) to split the "
                           "task's output instead"),
            ('binary', 'beside', "write f.run(..., pack=False) to split "
                                 "the task's output instead")):
        got = refusal(**{opt: val})
        check(f'{opt}= in a stage is refused as the engine\'s to set',
              got == f'smooth: {opt}= is a universal option the engine '
                     f'sets in a pipeline; {instead}', got)

    stderr_kept(build, work / 'stderr')
    plain_stdin(work / 'stdin')
    read_once(work / 'settle')
    second_interrupt(work / 'second')

    print(f'\npipeline: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
