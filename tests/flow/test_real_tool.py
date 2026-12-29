#!/usr/bin/env python3
# the engine drives the built tools, end to end.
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
the engine drives the built tools, end to end.

The 28 perturbation scenarios prove the engine's decisions are right,
and the smoke suite proves the tools are right, and neither proves
they work together: every task the scenarios execute is a python
callable. This is the missing piece, the phase 1 review's sect. 5.3.
A two-task flow, `dd` then `cp`, runs against the real binaries
through ProcExecutor, and then the incremental claims are checked
against real files: nothing reruns when nothing changed, a parameter
change rebuilds the chain and `why` names the parameter, a failing
tool leaves no output behind to be mistaken for a result, and a
changed binary identity invalidates what it built.

Standard library only, like everything under tests/flow/, so this
runs anywhere the tools do.

    tests/flow/test_real_tool.py --build build-make
'''
import argparse
import atexit
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'real_tool: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.flow import (Flow, FlowError, ProcError, ProcExecutor,  # noqa: E402
                         Task, describe, find_tool)
from gabbro.flow.graph import PYTHON_SEAM                     # noqa: E402

fails = []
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


def seed_rsf(path):
    '''a 3x2 float file of the values 1..6, no writer involved.'''
    Path(f'{path}@').write_bytes(struct.pack('<6f', *range(1, 7)))
    Path(path).write_text(
        'n1=3\nd1=0.5\no1=-1\nn2=2\nd2=2\no2=0\n'
        f'esize=4\ndata_format="native_float"\nin="{Path(path).name}@"\n')


def count_inputs(inputs, output, params):
    '''the python action of the mixed flows: how many inputs it read.'''
    Path(output).write_text(f'{len(inputs)} input(s)\n')


ROOT = HERE.parent.parent


def seam_table():
    '''tool name to python module, read from the launcher calls in
    tools/*/main.c: gbcli_python_tool hands a whole tool to the
    package, gbcli_run_python one of its inputs.'''
    out = {}
    for main_c in sorted((ROOT / 'tools').glob('*/main.c')):
        src = main_c.read_text()
        for m in re.finditer(r'gbcli_python_tool\("(\w+)",\s*"([\w.]+)"',
                             src):
            out[m.group(1)] = m.group(2)
        for m in re.finditer(r'gbcli_run_python\("([\w.]+)"', src):
            out[main_c.parent.name] = m.group(1)
    return out


_PY_HOME = {}


def py_home(work, build):
    '''where the suite puts a package that PYTHONPATH must name: the
    work folder, or, when its path holds os.pathsep (a temporary root
    of that kind), a folder of the build, since PYTHONPATH cannot name
    such a path (issue #668)'''
    if os.pathsep not in str(work):
        return work
    if 'dir' not in _PY_HOME:
        _PY_HOME['dir'] = Path(tempfile.mkdtemp(prefix='gb-realtool-py-', dir=build))
        atexit.register(tidy, str(_PY_HOME['dir']))
    return _PY_HOME['dir']


def seam_checks(work, build):
    '''a tool that runs the python package is keyed on that package's
    source as well as on its binary (review 2026-10-08): an edit to
    the module, in a copy GB_PYTHONPATH names, rebuilds what the tool
    wrote. the table the engine keys by is held to the launcher.'''
    check('the python seam table matches the launcher calls in tools/',
          seam_table() == PYTHON_SEAM, f'{seam_table()} vs {PYTHON_SEAM}')
    ## su keeps dt in a two-byte row of microseconds, so this input
    ## samples at 4 ms rather than the seed's 0.5 s.
    Path(work / 'seam.rsf@').write_bytes(struct.pack('<6f', *range(1, 7)))
    Path(work / 'seam.rsf').write_text(
        'n1=3\nd1=0.004\no1=0\nn2=2\nd2=1\no2=0\n'
        'esize=4\ndata_format="native_float"\nin="seam.rsf@"\n')
    pkg = py_home(work, build) / 'pkg'
    shutil.copytree(ROOT / 'python', pkg,
                    ignore=shutil.ignore_patterns('__pycache__'))
    saved = os.environ.get('GB_PYTHONPATH')
    os.environ['GB_PYTHONPATH'] = str(pkg)

    def sflow():
        f = Flow(workdir=work / '.seam', env=dict(os.environ))
        f.tool(describe(Path(build) / 'gbconvert'))
        f.add(Task(name='su', tool='convert', inputs=[str(work / 'seam.rsf')],
                   output=str(work / 'seam.su'),
                   params={'from': 'rsf', 'to': 'su'}))
        return f

    try:
        f = sflow()
        done = f.run(executor=ProcExecutor(f))
        check('the python-backed tool runs through the engine', done == 1,
              f'ran {done}')
        check('an untouched package leaves it up to date',
              sflow().stale() == set(), str(sflow().stale()))
        mod = pkg / 'gabbro' / 'io' / 'convert.py'
        mod.write_text(mod.read_text() + '\n## an edit\n')
        stale = sflow().stale()
        check('an edit to the module it runs rebuilds it', stale == {'su'},
              str(stale))
        why = sflow().why('su')
        check('why names the tool', 'tool changed' in why, why)
    finally:
        if saved is None:
            os.environ.pop('GB_PYTHONPATH', None)
        else:
            os.environ['GB_PYTHONPATH'] = saved


def seam_start_checks(work, build):
    '''the engine starts a python-backed tool's module itself (ADR
    0046, the amendment of 2026-12-01): the shim, whose one job is to
    start python, is not run from a flow, which is python already.
    the shim here is a stand-in that answers --describe and exits 99
    for anything else, so a task that succeeds did not run it. the
    bytes are the shell's, and the task key is what it was: the shim
    and the package's source, so a flow built before the change is
    not rebuilt by it.'''
    env  = {**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR}
    real = Path(build) / 'gbvelbody'
    pars = {'fac': 0.5, 'op': 'scale', 'rad': 10, 'x0': 0, 'y0': 0}
    p = subprocess.run([str(real)] + [f'{k}={v}' for k, v in sorted(pars.items())]
                       + [str(work / 'seed.rsf'), str(work / 'vb_shell.rsf'), 'pack=y'],
                       capture_output=True, env=env)
    check('the python-backed tool runs from the shell', p.returncode == 0,
          p.stderr.decode())
    stub = work / 'stub' / 'gbvelbody'
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then exec "{real}" '
                    f'--describe; fi\necho "the shim was run" >&2\nexit 99\n')
    stub.chmod(0o755)

    def vflow(binary, params=pars, pipe=False):
        f = Flow(workdir=work / '.vb', env=dict(os.environ))
        f.tool(describe(binary))
        if pipe:
            f.run(str(work / 'vb_pipe.rsf'), inputs=[str(work / 'seed.rsf')],
                  pipeline=[('velbody', dict(params))])
        else:
            f.add(Task(name='vb', tool='velbody', inputs=[str(work / 'seed.rsf')],
                       output=str(work / 'vb_flow.rsf'), params=dict(params)))
        return f

    f = vflow(stub)
    try:
        done, err = f.run(executor=ProcExecutor(f)), ''
    except ProcError as exc:
        done, err = 0, str(exc)
    check('a flow of a python-backed tool does not run its shim', done == 1, err)
    check('the engine\'s run writes the bytes the shell\'s does',
          (work / 'vb_flow.rsf').exists()
          and (work / 'vb_flow.rsf').read_bytes() == (work / 'vb_shell.rsf').read_bytes())
    check('the task stays up to date', vflow(stub).stale() == set(),
          str(vflow(stub).stale()))
    ## the shim reports the tool's build hash, so it is the tool; a shim
    ## of another build is another tool (ADR 0076), though not run.
    check('a shim that reports the tool\'s build hash keeps the key',
          vflow(real).stale() == set(), str(vflow(real).stale()))
    other = work / 'stub2' / 'gbvelbody'
    other.parent.mkdir()
    other.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then "{real}" '
                     f'--describe | sed \'s/"build_hash":"[0-9a-f]*"/'
                     f'"build_hash":"0123456789abcdef0123456789abcdef"/\'; '
                     f'exit; fi\necho "the shim was run" >&2\nexit 99\n')
    other.chmod(0o755)
    stale = vflow(other).stale()
    check('the shim\'s build is still in the task key, though it is not run',
          stale == {'vb'} and 'tool changed' in vflow(other).why('vb'),
          str(stale))
    f = vflow(stub, params={**pars, 'facc': 1})
    try:
        f.run(executor=ProcExecutor(f))
        err = ''
    except ProcError as exc:
        err = str(exc)
    check('a name the tool does not declare is refused as its shim refused it',
          "no option named 'facc'" in err and not (work / 'vb_flow.rsf').exists(), err)
    f = vflow(stub, pipe=True)
    try:
        f.run(executor=ProcExecutor(f))
        err = ''
    except ProcError as exc:
        err = str(exc)
    check('a pipeline stage is started the same way, and its own refusal comes back',
          'velbody: the field is written to a named file' in err
          and 'the shim was run' not in err, err)


def sibling_seam_checks(work, build):
    '''a sibling's python-backed tool (ADR 0046, the amendment of
    2026-12-19; the core's ADR 0080): its --describe names a module of
    the sibling's own package, which the engine starts itself, found
    in the sibling's checkout above the binary as the launcher finds
    it, with the core's package after it; the task is keyed on both
    packages, so an edit to the sibling's module rebuilds what it
    wrote. the sibling's tool here bears the name of a tool of the
    core's table, as a tool does while it moves to a sibling, and
    its module, not the table's, is the one run. the launcher's own
    report of the module is held first.'''
    def py_of(name):
        return describe(Path(build) / f'gb{name}').python
    check('a python-backed tool names its module and its name rule',
          py_of('velbody') == {'module': 'gabbro.passive.velbody', 'named': False}
          and py_of('grey') == {'module': 'gabbro.plot.cli', 'named': True}
          and py_of('window') is None,
          f'{py_of("velbody")}, {py_of("grey")}, {py_of("window")}')
    sib  = py_home(work, build) / 'sib'
    pkg  = sib / 'python' / 'fakesib'
    pkg.mkdir(parents=True)
    (pkg / '__init__.py').write_text('')
    mark = sib / 'ran'
    mod  = pkg / 'vb.py'
    mod.write_text(f'import sys\nfrom pathlib import Path\n'
                   f'from gabbro.passive import velbody\n'
                   f'Path({str(mark)!r}).write_text("fakesib.vb")\n'
                   f'sys.exit(velbody.main(sys.argv[1:]))\n')
    real = Path(build) / 'gbvelbody'
    stub = sib / 'build' / 'gbvelbody'
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then "{real}" '
                    f'--describe | /usr/bin/sed -e \'s/"module":"[a-z_.]*"/'
                    f'"module":"fakesib.vb"/\'; exit; fi\n'
                    f'echo "the shim was run" >&2\nexit 99\n')
    stub.chmod(0o755)
    pars  = {'fac': 0.5, 'op': 'scale', 'rad': 10, 'x0': 0, 'y0': 0}
    saved = os.environ.pop('GB_PYTHONPATH', None)
    try:
        def sflow():
            f = Flow(workdir=work / '.sib', env=dict(os.environ))
            f.tool(describe(stub))
            f.add(Task(name='vb', tool='velbody', inputs=[str(work / 'seed.rsf')],
                       output=str(work / 'vb_sib.rsf'), params=dict(pars)))
            return f
        f = sflow()
        try:
            done, err = f.run(executor=ProcExecutor(f)), ''
        except ProcError as exc:
            done, err = 0, str(exc)
        check('a sibling\'s python-backed tool runs as its module, not its shim',
              done == 1 and mark.exists(), err)
        check('it writes the bytes the core\'s tool writes from the shell',
              (work / 'vb_sib.rsf').exists()
              and (work / 'vb_sib.rsf').read_bytes() == (work / 'vb_shell.rsf').read_bytes())
        check('its task stays up to date', sflow().stale() == set(), str(sflow().stale()))
        kept = mod.read_text()
        mod.write_text(kept + '## an edit\n')
        stale = sflow().stale()
        check('an edit to the sibling\'s module rebuilds what it wrote',
              stale == {'vb'} and 'tool changed' in sflow().why('vb'), str(stale))
        mod.write_text(kept)
        check('the module as it was keeps the key it had', sflow().stale() == set(),
              str(sflow().stale()))
        ## GB_PYTHONPATH names the core's package, as the example gate
        ## sets it: the sibling's own package is still found above
        ## its binary, ahead of it, and nothing is rebuilt.
        os.environ['GB_PYTHONPATH'] = str(ROOT / 'python')
        mark.unlink()
        f = sflow()
        f.tool(describe(stub))
        (work / 'vb_sib.rsf').unlink()
        try:
            done, err = f.run(executor=ProcExecutor(f)), ''
        except ProcError as exc:
            done, err = 0, str(exc)
        check('with GB_PYTHONPATH naming the core, the sibling\'s module is still found and run',
              done == 1 and mark.exists(), err)
        os.environ.pop('GB_PYTHONPATH')
    finally:
        if saved is not None:
            os.environ['GB_PYTHONPATH'] = saved


def split_path_checks(work, build):
    '''a directory whose path holds os.pathsep cannot be named on
    PYTHONPATH, which python splits there (issue #668): GB_PYTHONPATH
    naming one, and a checkout above the binary in one, are refused
    in one line by the launcher and by the engine, never with a
    traceback, and nothing is run.'''
    sep  = os.pathsep
    rsf  = work / 'seam.rsf'
    trap = work / f'split{sep}gb'
    (trap / _pkg_name()).mkdir(parents=True)
    (trap / _pkg_name() / '__init__.py').write_text('')

    def launch(binary, env):
        return subprocess.run([str(binary), 'from=rsf', 'to=su', str(rsf),
                               str(work / 'split.su')], capture_output=True,
                              text=True, env=env)

    def one_line(p, what, d):
        err = p.stderr.strip()
        return (p.returncode == 1 and p.stdout == '' and len(err.splitlines()) == 1
                and 'Traceback' not in err and f'{what} {d}, whose path holds' in err)

    def plan_error(binary, env):
        f = Flow(workdir=work / '.split', env=env)
        f.tool(describe(binary))
        f.add(Task(name='su', tool='convert', inputs=[str(rsf)],
                   output=str(work / 'split.su'), params={'from': 'rsf', 'to': 'su'}))
        try:
            f.stale()
        except FlowError as exc:
            return str(exc)
        return ''

    env = dict(os.environ, GB_PYTHONPATH=str(trap))
    p   = launch(Path(build) / 'gbconvert', env)
    check('the launcher refuses a GB_PYTHONPATH whose path holds the separator, in one line',
          one_line(p, 'GB_PYTHONPATH names', trap), f'{p.returncode} {p.stderr!r}')
    err = plan_error(Path(build) / 'gbconvert', env)
    check('the engine refuses that GB_PYTHONPATH at plan time, naming it',
          f'GB_PYTHONPATH names {trap}, whose path holds' in err, err)
    env = dict(os.environ, GB_PYTHONPATH=f'{trap}{sep}{ROOT / "python"}')
    p   = launch(Path(build) / 'gbconvert', env)
    check('a list of GB_PYTHONPATH whose one entry holds the package still runs',
          p.returncode == 0 and (work / 'split.su').exists(), f'{p.returncode} {p.stderr!r}')

    ## a checkout whose path holds the separator: the binary, a link
    ## to it and the package's marker file, as the walk up finds them
    co = Path(os.path.realpath(work)) / f'check{sep}out'
    (co / 'bin').mkdir(parents=True)
    shutil.copy2(Path(build) / 'gb', co / 'bin' / 'gb')
    os.symlink('gb', co / 'bin' / 'gbconvert')
    cli = co / 'python' / _pkg_name() / 'flow' / 'cli.py'
    cli.parent.mkdir(parents=True)
    cli.write_text('')
    saved = os.environ.pop('GB_PYTHONPATH', None)
    try:
        env = dict(os.environ)
        p   = launch(co / 'bin' / 'gbconvert', env)
        check('the launcher refuses a checkout whose path holds the separator, in one line',
              one_line(p, 'the package is in', co / 'python'), f'{p.returncode} {p.stderr!r}')
        err = plan_error(co / 'bin' / 'gbconvert', env)
        check('the engine refuses that checkout at plan time, naming it',
              f'the package is in {co / "python"}, whose path holds' in err, err)
    finally:
        if saved is not None:
            os.environ['GB_PYTHONPATH'] = saved


def _pkg_name():
    '''the core's top-level package, as the engine names it'''
    from gabbro.flow.graph import _PACKAGE
    return _PACKAGE


def header_class_checks(work, build):
    '''the engine follows a binary into the task key where the readers
    read one (ADR 0026, the amendment of 2026-12-02; issue #164): an
    axis and in= are enough, since both readers take a header with
    neither esize nor data_format as native_float, and a text file
    that binds in= and no axis is a header to none of the three. the
    full header is the [control].'''
    from gabbro.flow.cache import Cache, rsf_binary
    d = work / 'hdrclass'
    d.mkdir()
    (d / 'm.bin').write_bytes(struct.pack('<4f', 0, 1, 2, 3))
    probe = ('import sys\nfrom gabbro.io import rsf\n'
             'rsf.open(sys.argv[1]).array.sum()\n')
    penv  = {**os.environ, 'PYTHONPATH': str(ROOT / 'python')}
    for name, text, want in (
            ('full.rsf', 'n1=4\nesize=4\ndata_format="native_float"\n'
                         'in="m.bin"\n', True),
            ('bare.rsf', 'n1=4 in="m.bin"\n', True),
            ('n2.rsf',   'n2=4 in="m.bin"\n', True),
            ('note.txt', 'in="m.bin"\nsome notes\n', False)):
        (d / name).write_text(text)
        c_reads  = subprocess.run([str(Path(build) / 'gbattr'), name], cwd=d,
                                  capture_output=True).returncode == 0
        py_reads = subprocess.run([sys.executable, '-B', '-c', probe, name],
                                  cwd=d, capture_output=True,
                                  env=penv).returncode == 0
        follows  = rsf_binary(str(d / name)) is not None
        check(f'{name}: the readers and the engine agree that it is '
              f'{"" if want else "not "}a header',
              c_reads == py_reads == follows == want,
              f'C reader {c_reads}, python reader {py_reads}, '
              f'engine {follows}')
    ## the issue's case: the binary edited behind a header with
    ## neither key moves the digest the task key is built from
    c  = Cache(d / 'probe.db')
    d1 = c.file_digest(str(d / 'bare.rsf'), verify='hash')
    (d / 'm.bin').write_bytes(struct.pack('<4f', 100, 101, 102, 103))
    d2 = c.file_digest(str(d / 'bare.rsf'), verify='hash')
    check('a binary edited behind a header with neither esize nor '
          'data_format moves its digest', d1 != d2, d1)
    c.close()


def missing_tool_checks(work, build):
    '''a tool the engine cannot find, and tools of another version
    (outside review 2026-12-01, issue #169). the messages say what a
    new user can act on: the package runs the C tools and does not
    carry them, make install builds them, and they go on PATH. a tool
    whose --describe version is not the package's is said once on
    stderr and run; the real tool says nothing [control], and nor does
    a sibling's tool, which the package does not wrap and which keeps
    its own version (ADR 0014).'''
    f = Flow(workdir=work / '.miss')
    try:
        f.run(str(work / 'x.rsf'), pipeline=[('spike', {'n1': 4})])
        err = 'no error'
    except FlowError as exc:
        err = str(exc)
    check('a flow with no resolver says how to get and find the tools',
          all(w in err for w in ('make install', 'PATH', 'resolver',
                                 'gb run')), err)
    ## three refusals, held apart (issue #242): a tool of the core
    ## whose binary is not found is told how to build the core; a tool
    ## of the passive sibling is told whose it is; a name that is no
    ## tool is told where the names are. the search is emptied for the
    ## first, since this suite has the tools built.
    empty = work / 'no-tools'
    empty.mkdir()
    saved = {k: os.environ.get(k) for k in ('GB_BIN', 'PATH')}
    os.environ['GB_BIN'] = str(empty)
    os.environ['PATH']   = str(empty)
    try:
        errs = {}
        for name in ('spike', 'in', 'xcorr', 'nosuchtool'):
            try:
                find_tool(name)
                errs[name] = 'no error'
            except ProcError as exc:
                errs[name] = str(exc)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    for name in ('spike', 'in'):
        err = errs[name]
        check(f'a core tool not found ({name}) says how to build it and '
              f'where it is looked for',
              all(w in err for w in ('make install', 'PATH', 'GB_BIN'))
              and 'not a tool of the core' not in err, err)
    err = errs['xcorr']
    check('a tool of the passive sibling not found says whose it is',
          all(w in err for w in ('not a tool of the core', 'gabbro-passive',
                                 'docs/install.md', 'PATH'))
          and 'make install' not in err, err)
    err = errs['nosuchtool']
    check('a name that is no tool says where the names are',
          all(w in err for w in ('not a tool of the core', 'gb list',
                                 'gb find'))
          and 'make install' not in err, err)
    f = Flow(workdir=work / '.miss')
    f.add(Task(name='unreg', tool='spike', inputs=[],
               output=str(work / 'unreg.rsf'), params={'n1': 4}))
    try:
        f.run(executor=ProcExecutor(f))
        err = 'no error'
    except ProcError as exc:
        err = str(exc)
    check('a task whose tool nobody registered says how to register it',
          all(w in err for w in ('make install', 'PATH', 'find_tool')), err)

    real = Path(build) / 'gbspike'
    old  = work / 'old'
    old.mkdir()
    for name in ('gbspike', 'gbcp'):
        stub = old / name
        stub.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then '
                        f'"{Path(build) / name}" --describe | /usr/bin/sed '
                        f'\'s/"version":"[^"]*"/"version":"9.9.9"/\'; '
                        f'exit 0; fi\nexit 99\n')
        stub.chmod(0o755)
    probe = ('import sys\nfrom gabbro.flow import describe\n'
             'for b in sys.argv[1:]:\n    print(describe(b).tool_id)\n')
    penv  = {**os.environ, 'PYTHONPATH': str(ROOT / 'python')}
    p = subprocess.run([sys.executable, '-B', '-c', probe, str(real)],
                       capture_output=True, text=True, env=penv)
    check('a tool of the package\'s own version is described in silence',
          p.returncode == 0 and p.stderr == '', p.stderr)
    p = subprocess.run([sys.executable, '-B', '-c', probe,
                        str(old / 'gbspike'), str(old / 'gbspike'),
                        str(old / 'gbcp')],
                       capture_output=True, text=True, env=penv)
    lines = p.stderr.strip().splitlines()
    check('tools of another version are described, and said once',
          p.returncode == 0
          and p.stdout.split() == ['spike@9.9.9', 'spike@9.9.9', 'cp@9.9.9']
          and len(lines) == 1 and lines[0].startswith('warning:')
          and '9.9.9' in lines[0], p.stderr or p.stdout)
    ## a sibling's tool: the core's describe output under a name the
    ## package has no wrapper for, at a version of its own
    sib = old / 'gbsibtool'
    sib.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then '
                   f'"{real}" --describe | /usr/bin/sed -e '
                   f'\'s/"version":"[^"]*"/"version":"0.0.0"/\' -e '
                   f'\'s/"name":"spike"/"name":"sibtool"/\'; '
                   f'exit 0; fi\nexit 99\n')
    sib.chmod(0o755)
    p = subprocess.run([sys.executable, '-B', '-c', probe, str(sib)],
                       capture_output=True, text=True, env=penv)
    check('a sibling\'s tool of its own version is described in silence',
          p.returncode == 0 and p.stdout.split() == ['sibtool@0.0.0']
          and p.stderr == '', p.stderr or p.stdout)


def default_executor_checks(work, build):
    '''a flow made and run in a script, with no flow file (issue
    #241). f.run() with no executor runs a tool task, and a flow of a
    tool task and a python action, as gb run does; the dispatcher gb
    run uses is a public name of gabbro.flow, the one gabbro.flow.cli
    names, and runs the mixed flow; it runs a task's action, as
    Task.action says, even where the tool has a binary; and
    ProcExecutor, which runs tools only, refuses a python action as
    one, with no advice to register a binary.'''
    import gabbro.flow
    from gabbro.flow import cli

    def mixed(tag, action=True, tool='py', binary=None):
        d = work / f'mixed-{tag}'
        d.mkdir()
        f = Flow(workdir=d / '.gabbro')
        f.tool(describe(binary or Path(build) / 'gbspike'))
        sp = f.add(Task(name='spike', tool='spike', inputs=[],
                        output=str(d / 'spike.rsf'), params={'n1': 8}))
        if action:
            f.add(Task(name='count', tool=tool, inputs=[sp.output],
                       output=str(d / 'count.txt'), action=count_inputs))
        return f, d

    def ran(call):
        try:
            return call(), ''
        except Exception as exc:                              # noqa: BLE001
            return 0, f'{type(exc).__name__}: {exc}'

    def text(path):
        return path.read_text() if path.exists() else ''

    f, d = mixed('tool', action=False)
    done, err = ran(lambda: f.run())
    check('f.run() with no executor runs a tool task',
          done == 1 and attr(build, 'max', d / 'spike.rsf') == '1',
          f'ran {done}: {err}')
    f, d = mixed('none')
    done, err = ran(lambda: f.run())
    check('f.run() with no executor runs a tool task and a python action',
          done == 2 and attr(build, 'max', d / 'spike.rsf') == '1'
          and text(d / 'count.txt') == '1 input(s)\n', f'ran {done}: {err}')
    check('the dispatcher is a public name of gabbro.flow, the one '
          'gabbro.flow.cli names',
          'DispatchExecutor' in gabbro.flow.__all__
          and getattr(gabbro.flow, 'DispatchExecutor', None) is
          getattr(cli, 'DispatchExecutor', 0), str(gabbro.flow.__all__))
    f, d = mixed('public')
    done, err = ran(lambda: f.run(executor=gabbro.flow.DispatchExecutor(f)))
    check('gabbro.flow.DispatchExecutor runs a tool task and a python action',
          done == 2 and attr(build, 'max', d / 'spike.rsf') == '1'
          and text(d / 'count.txt') == '1 input(s)\n', f'ran {done}: {err}')

    ## a tool whose binary fails if it is run: the task's action runs
    ## in its place, as it does with no executor
    fail = work / 'fails-if-run'
    fail.write_text(f'#!/bin/sh\nif [ "$1" = "--describe" ]; then exec '
                    f'"{Path(build) / "gbspike"}" --describe; fi\nexit 3\n')
    fail.chmod(0o755)
    f, d = mixed('both', tool='spike', binary=fail)
    f.by_name['spike'].action = count_inputs
    done, err = ran(lambda: f.run(
        executor=gabbro.flow.DispatchExecutor(f, jobs=1)))
    check('DispatchExecutor runs a task\'s action where its tool has a '
          'binary', done == 2 and text(d / 'spike.rsf') == '0 input(s)\n'
          and text(d / 'count.txt') == '1 input(s)\n', f'ran {done}: {err}')

    f, d = mixed('proc')
    try:
        f.run(executor=ProcExecutor(f))
        err = 'no error'
    except ProcError as exc:
        err = str(exc)
    check('ProcExecutor refuses a python action as one, naming the '
          'executors that run it',
          err.startswith('task count: is a python action')
          and 'f.run() with no executor' in err
          and 'gabbro.flow.DispatchExecutor' in err
          and not any(w in err for w in ('make install', 'f.tool(',
                                         'registered')), err)


def many_input_checks(work, build):
    '''a plain task of a tool whose positionals are all inputs (gbcat,
    gbadd, gbinterleave: an input of count "one or more" or "two or
    more" in --describe) is given its output by output=, not as one
    more positional the tool would read (issue #416): it runs and
    writes its result with no file of the output's name there, and
    with an older one in place, which it replaces and which is not
    recorded as the task's product.'''
    mw = work / 'many'
    mw.mkdir()
    spike = Path(build) / 'gbspike'
    for name, args in (('a', ()), ('b', ()), ('old', ('mag=5',))):
        with open(mw / f'{name}.rsf', 'wb') as fh:
            subprocess.run([str(spike), 'n1=10', 'n2=3', *args, 'pack=y'],
                           stdout=fh, check=True)
    for tool, params, want in (('cat', {'axis': 3}, '1'),
                               ('add', {}, '2'),
                               ('interleave', {'axis': 2}, '1')):
        for older in (False, True):
            out = mw / f'{tool}{"-older" if older else ""}.rsf'
            if older:
                shutil.copyfile(mw / 'old.rsf', out)
            f = Flow(workdir=mw / f'.gabbro-{out.stem}')
            f.tool(describe(Path(build) / f'gb{tool}'))
            f.add(Task(name='plain', tool=tool,
                       inputs=[str(mw / 'a.rsf'), str(mw / 'b.rsf')],
                       output=str(out), params=params))
            try:
                done, err = f.run(executor=ProcExecutor(f)), ''
            except (FlowError, ProcError) as exc:
                done, err = 0, str(exc)
            got = attr(build, 'max', out) if out.exists() else None
            check(f'a plain task of {tool} over two inputs writes its output'
                  f'{", an older file in place" if older else ""}',
                  done == 1 and got == want and f.stale() == set(),
                  f'ran {done}, max {got}: {err}')


def report_checks(work, build):
    '''a plain task of in, the report tool whose positionals are all
    inputs ("one or more" in --describe), is given its output by
    output= under the rule of issue #416, so the report is written to
    the task's output and not asked of it as one more input (issue
    #282): it runs, the file holds what the tool prints, and the next
    plan has nothing to run. attr and disfil report on one file and
    --describe does not tell them from a tool of one input and one
    output, so a plain task of either is not held here.'''
    rw = work / 'report'
    rw.mkdir()
    src = rw / 'a.rsf'
    with open(src, 'wb') as fh:
        subprocess.run([str(Path(build) / 'gbspike'), 'n1=10', 'n2=3',
                        'pack=y'], stdout=fh, check=True)
    want = subprocess.run([str(Path(build) / 'gbin'), str(src)],
                          capture_output=True, text=True).stdout
    out = rw / 'in.txt'
    f = Flow(workdir=rw / '.gabbro')
    f.tool(describe(Path(build) / 'gbin'))
    f.add(Task(name='plain', tool='in', inputs=[str(src)], output=str(out)))
    try:
        done, err = f.run(executor=ProcExecutor(f)), ''
    except (FlowError, ProcError) as exc:
        done, err = 0, str(exc)
    got = out.read_text() if out.exists() else None
    check('a plain task of in writes its report to the output',
          done == 1 and want != '' and got == want, f'ran {done}: {err}')
    check('and the next plan has nothing to run', f.stale() == set(),
          str(f.stale()))


def build_flow(work, build, dd_params):
    flow = Flow(workdir=work / '.flow')
    flow.tool(describe(Path(build) / 'gbdd'))
    flow.tool(describe(Path(build) / 'gbcp'))
    flow.add(Task(name='convert', tool='dd', inputs=[str(work / 'seed.rsf')],
                  output=str(work / 'ints.rsf'), params=dd_params))
    flow.add(Task(name='copy', tool='cp', inputs=[str(work / 'ints.rsf')],
                  output=str(work / 'copy.rsf')))
    return flow


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-realtool-')
        atexit.register(tidy, args.workdir)

    build = Path(args.build).absolute()
    if not (build / 'gbdd').exists():
        print(f'no tools in {build}; run make first', file=sys.stderr)
        return 77

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    seed_rsf(work / 'seed.rsf')

    ## first run: both tasks execute for real.
    flow = build_flow(work, build, {'type': 'int'})
    done = flow.run(executor=ProcExecutor(flow))
    check('first run executes both tasks', done == 2, f'ran {done}')
    check('the copy exists', (work / 'copy.rsf').exists())
    check('the values survived the pipeline',
          attr(build, 'mean', work / 'copy.rsf') == '3.5',
          attr(build, 'mean', work / 'copy.rsf'))
    check('the conversion happened',
          'data_format="native_int"' in
          (work / 'ints.rsf').read_bytes().split(b'\x0c\x0c\x04')[0].decode())

    ## the provenance sidecar, PLAN sect. 6.7 and
    ## docs/specs/gabbro-prov-1.md: one per output, schema versioned,
    ## restating what the cache recorded in a file that travels with
    ## the data.
    prov_path = work / 'copy.rsf.prov.json'
    check('a prov sidecar is written beside the output', prov_path.exists())
    prov = json.loads(prov_path.read_text()) if prov_path.exists() else {}
    required = {'schema', 'target', 'task', 'key', 'tool', 'tool_id',
                'tool_hash', 'params', 'inputs', 'output_hash', 'env',
                'engine_version', 'started', 'elapsed_s'}
    check('the sidecar carries every gabbro.prov/1 key',
          required <= set(prov), f'missing {sorted(required - set(prov))}')
    check('the sidecar schema is versioned',
          prov.get('schema') == 'gabbro.prov/1', str(prov.get('schema')))
    check('the sidecar names its tool', prov.get('tool') == 'cp',
          str(prov.get('tool')))
    check('the sidecar records the input digest the key used',
          prov.get('inputs', [{}])[0].get('hash') ==
          flow.cache.file_digest(str(work / 'ints.rsf')),
          str(prov.get('inputs')))

    ## second run: nothing changed, nothing may run.
    done = flow.run(executor=ProcExecutor(flow))
    check('unchanged flow reruns nothing', done == 0, f'ran {done}')

    ## params are keyed as they reach the tool: on a command line
    ## every value is text, so an int spelling, its string spelling,
    ## and a declared default stated in either python type are all
    ## the same task. a real change still moves the key.
    def wflow(params):
        f2 = Flow(workdir=work / '.flow')
        f2.tool(describe(Path(build) / 'gbwindow'))
        f2.add(Task(name='wind', tool='window',
                    inputs=[str(work / 'seed.rsf')],
                    output=str(work / 'wind.rsf'), params=params))
        return f2

    wf = wflow({'n1': 2})
    wf.run(executor=ProcExecutor(wf))
    for label, params in [
            ('a string respelling of an int param', {'n1': '2'}),
            ('a declared default stated as an int', {'n1': 2, 'j1': 1}),
            ('a bool default stated as a python bool',
             {'n1': 2, 'squeeze': True})]:
        stale = wflow(params).stale()
        check(f'{label} changes nothing', stale == set(), str(stale))
    stale = wflow({'n1': 2, 'squeeze': False}).stale()
    check('a bool actually changing moves the key',
          stale == {'wind'}, str(stale))

    ## a parameter change rebuilds the chain, and why() names it.
    flow2 = build_flow(work, build, {'type': 'float'})
    stale = flow2.stale()
    check('param change marks both stale', stale == {'convert', 'copy'},
          str(stale))
    why = flow2.why('copy')
    check('why follows the chain to the parameter',
          'upstream convert' in why and 'param type changed' in why, why)
    done = flow2.run(executor=ProcExecutor(flow2))
    check('the chain reruns', done == 2, f'ran {done}')
    check('the new copy reflects it',
          'data_format="native_float"' in
          (work / 'copy.rsf').read_bytes().split(b'\x0c\x0c\x04')[0].decode())

    ## a failing tool raises and leaves nothing behind for the engine
    ## to mistake for a result. the output exists here from the
    ## previous successful run, so this exercises the discard for
    ## real: after the failed rerun the old file, which no longer
    ## corresponds to any current key, must be gone too.
    check('the old output is present before the failure',
          (work / 'ints.rsf').exists())
    bad = build_flow(work, build, {'form': 'bogus'})
    try:
        bad.run(executor=ProcExecutor(bad))
        check('a failing tool raises', False, 'no exception')
    except ProcError as exc:
        check('a failing tool raises', True)
        check('the error names the task', 'convert' in str(exc), str(exc))
    check('no output survives the failure',
          not (work / 'ints.rsf').exists())
    check('no prov sidecar survives the failure',
          not (work / 'ints.rsf.prov.json').exists())
    check('the failure was not cached as success',
          'convert' in bad.stale())

    ## a rebuilt tool must invalidate what it built. same flow, same
    ## params, but the binary identity reports a different digest.
    flow3 = build_flow(work, build, {'type': 'float'})
    flow3.run(executor=ProcExecutor(flow3))
    flow3.tools['dd'].binary_hash = 'not-the-binary-that-ran'
    stale = flow3.stale()
    check('a changed binary invalidates its tasks', 'convert' in stale,
          str(stale))

    seam_checks(work, build)
    seam_start_checks(work, build)
    sibling_seam_checks(work, build)
    split_path_checks(work, build)
    header_class_checks(work, build)
    missing_tool_checks(work, build)
    default_executor_checks(work, build)
    many_input_checks(work, build)
    report_checks(work, build)

    print(f'\nreal_tool: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
