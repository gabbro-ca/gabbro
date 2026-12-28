#!/usr/bin/env python3
# test_examples: every [[example]] in every tool.toml runs, and prints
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
test_examples: every [[example]] in every tool.toml runs, and prints
what it says it prints.

PLAN.md sect. 7.5.2: a documented example that does not run is a bug
of the same severity as a segfault, so the manuals' examples are
executed here and in ci rather than trusted. Each example is a shell
command (the {gb} placeholder is the cli prefix) run in a fresh
directory with the built tools first on PATH and a private
GB_DATAPATH, under bash -e -o pipefail so no command in a pipe or a
chain can fail unseen. `expect` is matched against whole lines of
stdout, whitespace runs collapsed, every line of a multi-line expect
in order; an example marked `refuses = true` must exit nonzero with
`expect` a whole line of its stderr. The tool under test must appear
in its own command. A substring, a stray `; echo`, or a failing
middle command no longer passes (the 2026-09-26 review, U18). An
example that needs an optional extra says so with `needs = ["zarr"]`
and is skipped out loud, not failed, where the module is absent.

--flows runs the reproducible examples instead (PLAN.md sect. 7.5.5):
each directory under the named one is a flow, and must hold flow.py,
README.md, and check.py. It is copied to a fresh directory, less
anything a run of it left behind, with the built tools first on PATH,
a private GB_DATAPATH, and GB_PYTHONPATH (and PYTHONPATH, for
check.py) on this tree's python/. There the gate runs, in order:
`gb plan`; `gb run`; `python3 check.py`, which asserts the example's
claim on its outputs and exits nonzero when the claim fails; `gb plan
--json --verify hash`, which must show nothing to run; and `gb
repro`, which must exit 0, every target reproduced bit for bit. The
first step to fail fails the example, reported with its stderr, and
its directory is kept. The examples need numpy and matplotlib, and
the mode is skipped out loud without them, as the plot suite is;
--require-deps makes a missing one a failure instead, so a ci runner
that lost its packages cannot pass by skipping. An example that reads
a record kept outside the repository names the environment variables
it needs at module level of its flow.py, `NEEDS_ENV = ('GB_X',)`; where
one is unset or empty the example is skipped out loud, and
--require-data makes that a failure, for a runner that holds the data.

    scripts/test_examples.py --build build-make [--tool window]
    scripts/test_examples.py --build build-make --flows examples [--only NAME]
    scripts/test_examples.py --build build-make --flows examples --require-deps
    scripts/test_examples.py --build build-make --flows examples --require-data
    scripts/test_examples.py --self-test      prove both gates can fail
'''
import argparse
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    _META = tomllib.load(_fp)['project']
CLI_PREFIX = _META['cli_prefix']

## the flow mode: what an example directory holds, what the gate
## leaves out of its copy (the engine's work directory, byte-code
## caches), and how long one step may take.
FLOW_FILES   = ('flow.py', 'README.md', 'check.py')
FLOW_SKIP    = (f'.{_META["name"]}', '__pycache__')
FLOW_DEPS    = ('numpy', 'matplotlib')
FLOW_TIMEOUT = 300          # [s] one step of one example


def norm(line):
    return ' '.join(line.split())


def matches(want, text):
    '''every line of want, whitespace-normalised, as consecutive whole
    lines of text; blank lines on either side are not lines.'''
    wl = [norm(x) for x in want.split('\n') if norm(x)]
    tl = [norm(x) for x in text.split('\n') if norm(x)]
    n  = len(wl)
    return bool(wl) and any(tl[i:i + n] == wl for i in range(len(tl) - n + 1))


def missing_needs(example):
    '''the python modules an example declares with needs = [...] that
    are not installed; the example is skipped out loud, as the flow
    gate skips without numpy, instead of failing on an absent extra.'''
    return [m for m in example.get('needs', [])
            if importlib.util.find_spec(m) is None]


def missing_env(src):
    '''
    The environment variables an example's flow.py names in a
    module-level NEEDS_ENV that are unset or empty. The flow is parsed,
    never imported, so an example that refuses without its data is
    still read.

    Args:
        src (Path): the example directory

    Returns:
        list: the names, in the order the flow gives them.
    '''
    flow = Path(src) / 'flow.py'
    if not flow.exists():
        return []
    for node in ast.parse(flow.read_text()).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == 'NEEDS_ENV'):
            need = ast.literal_eval(node.value)
            need = (need,) if isinstance(need, str) else need
            return [v for v in need if not os.environ.get(v)]
    return []


def run_example(build, tool, cmd, want, refuses):
    '''(ok, p) for one example: the command under the strict shell,
    the tool named in it, the expect a whole line of the right stream.'''
    if not re.search(rf'{re.escape(CLI_PREFIX)}(?: +|){re.escape(tool)}\b', cmd):
        return False, None
    work = tempfile.mkdtemp(prefix='gb-example-')
    env  = dict(os.environ,
                PATH=f'{build}:{os.environ.get("PATH", "")}',
                GB_DATAPATH=tempfile.mkdtemp(prefix='gb-datapath-'))
    p = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', cmd], cwd=work,
                       env=env, capture_output=True, text=True)
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(env['GB_DATAPATH'], ignore_errors=True)
    if refuses:
        return p.returncode != 0 and matches(want, p.stderr), p
    return p.returncode == 0 and matches(want, p.stdout), p


## the wrong commands the old gate passed; each must fail now.
SELF_TEST = [
    ('a substring of a line',
     'spike', '{gb}spike n1=6 k1=2 mag=3 | {gb}disfil', '3            0', False),
    ('an echo after the tool',
     'spike', '{gb}spike n1=abc; echo "0:             0            3"',
     '0:             0            3', False),
    ('a failing middle command',
     'cp', '{gb}spike n1=4 pack=y > a.rsf; {gb}cp a.rsf b.rsf; false; {gb}in b.rsf',
     'n1=4           d1=0.004       o1=0          label1="Time" unit1="s"', False),
    ('a failing head of a pipe',
     'disfil', '{gb}spike n1=abc | {gb}disfil; echo "0:             0"',
     '0:             0', False),
    ('the tool absent from its own example',
     'window', 'echo "0:             0"', '0:             0', False),
    ('a refusal fragment',
     'window', '{gb}spike n1=4 | {gb}window n1=5', 'more than the axis', True),
]


def self_test(build):
    bad = []
    for title, tool, cmd, want, refuses in SELF_TEST:
        ok, _p = run_example(build, tool, cmd.replace('{gb}', CLI_PREFIX),
                             want, refuses)
        if ok:
            bad.append(title)
    ## and a right one still passes, so the gate is not simply broken.
    ok, p = run_example(build, 'spike', f'{CLI_PREFIX}spike n1=6 k1=2 mag=3 | '
                        f'{CLI_PREFIX}disfil',
                        '0:             0            3            0            0            0',
                        False)
    if not ok:
        bad.append('a correct example (stdout was ' + repr(p.stdout[:80] if p else None) + ')')
    ## an example's needs: an absent module is named, a present one is not.
    if missing_needs({'needs': ['gb_no_such_module', 'json']}) != ['gb_no_such_module']:
        bad.append('needs = [...] did not name exactly the absent module')
    for b in bad:
        print(f'FAIL self-test: {b} passed the gate', file=sys.stderr)
    if bad:
        return 1
    print(f'ok: self-test: {len(SELF_TEST)} wrong commands refused, one right '
          f'one accepted.')
    return 0


## ---- flow examples (PLAN.md sect. 7.5.5) ------------------------------

def made_by_a_run(src, names):
    '''the names copytree leaves out of an example: the engine's work
    directory, byte-code caches, and every file a flow made (one with
    a .prov.json sidecar beside it) with its sidecar, so a run made in
    place never reaches the copy.'''
    made = {n for n in names if n in FLOW_SKIP or n.endswith('.prov.json')}
    return made | {n for n in names if f'{n}.prov.json' in names}


def flow_env(build, datapath):
    '''the environment of every step: the built tools first on PATH,
    a private GB_DATAPATH, and this tree's python/ for gb
    (GB_PYTHONPATH) and for check.py (PYTHONPATH).'''
    pkg = str(repo_root / 'python')
    old = os.environ.get('PYTHONPATH', '')
    return dict(os.environ,
                PATH=f'{build}:{os.environ.get("PATH", "")}',
                GB_DATAPATH=datapath,
                GB_PYTHONPATH=pkg,
                PYTHONPATH=f'{pkg}:{old}' if old else pkg)


def flow_steps(build):
    '''(step, argv) in the order the gate runs them; argv[0] is
    shown as its basename in a report.'''
    gb = str(build / CLI_PREFIX)
    return [('plan',  [gb, 'plan']),
            ('run',   [gb, 'run']),
            ('check', [sys.executable, 'check.py']),
            ('idle',  [gb, 'plan', '--json', '--verify', 'hash']),
            ('repro', [gb, 'repro'])]


def shown(argv):
    '''a command line as a report prints it.'''
    return ' '.join([Path(argv[0]).name] + argv[1:])


def idle_problem(stdout):
    '''why a plan after the run and the check is not idle, or None.'''
    try:
        rows = json.loads(stdout)
    except ValueError:
        return 'gb plan --json printed no json'
    busy = [f'{r["task"]} ({r["reason"]})' for r in rows if r.get('rebuild')]
    return f'would run again: {"; ".join(busy)}' if busy else None


def tail(text, nlines=15):
    '''the last lines of a stream, indented for the report.'''
    lines = text.strip().splitlines()[-nlines:]
    return '\n'.join(f'    {x}' for x in lines) if lines else '    (empty)'


def run_flow_example(build, src, timeout=FLOW_TIMEOUT, keep=True):
    '''one example directory through the five steps, in a copy.

    Args:
        build   : directory holding gb and the built tools
        src     : the example directory
        timeout : [s] the most one step may take
        keep    : keep the copy for inspection when a step fails

    Returns:
        dict with step (the step that failed, None when all passed),
        detail (why, with the step's streams), times (step to
        seconds), and work (the copy, when kept)
    '''
    out = {'step': None, 'detail': '', 'times': {}, 'work': None}
    missing = [n for n in FLOW_FILES if not (src / n).is_file()]
    if missing:
        out.update(step='layout', detail=f'missing {", ".join(missing)}')
        return out
    scratch  = tempfile.mkdtemp(prefix='gb-flow-')
    datapath = tempfile.mkdtemp(prefix='gb-datapath-')
    work     = Path(scratch) / src.name
    shutil.copytree(src, work, ignore=made_by_a_run)
    env = flow_env(build, datapath)
    for step, argv in flow_steps(build):
        t0 = time.monotonic()
        try:
            p = subprocess.run(argv, cwd=work, env=env, capture_output=True,
                               text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            out.update(step=step, detail=f'timed out after {timeout} s\n'
                                         f'  $ {shown(argv)}')
            break
        out['times'][step] = time.monotonic() - t0
        why = f'exit {p.returncode}' if p.returncode != 0 else None
        if why is None and step == 'idle':
            why = idle_problem(p.stdout)
        if why is not None:
            out.update(step=step, detail=f'{why}\n  $ {shown(argv)}\n'
                                         f'  stderr:\n{tail(p.stderr)}\n'
                                         f'  stdout:\n{tail(p.stdout)}')
            break
    if out['step'] is not None and keep:
        out['work'] = str(work)
    else:
        shutil.rmtree(scratch, ignore_errors=True)
    shutil.rmtree(datapath, ignore_errors=True)
    return out


def flow_dirs(root, only=None):
    '''the example directories under root, sorted; hidden ones and
    byte-code caches are not examples.'''
    dirs = sorted(d for d in root.iterdir() if d.is_dir()
                  and not d.name.startswith('.') and d.name not in FLOW_SKIP)
    return [d for d in dirs if only is None or d.name == only]


def run_flows(build, root, only=None, timeout=FLOW_TIMEOUT,
              require_deps=False, deps=FLOW_DEPS, require_data=False):
    '''every example under root through run_flow_example, one line
    each, then the summary; 1 when any failed or none was found. a
    missing dependency skips out loud, or, under require_deps, fails;
    an unset variable of an example's NEEDS_ENV skips that example out
    loud, or, under require_data, fails it.'''
    missing = [m for m in deps if importlib.util.find_spec(m) is None]
    if missing and require_deps:
        print(f'flow examples: FAILED ({" and ".join(missing)} not '
              f'installed, and --require-deps says a skip is a failure: '
              f'pip install {" ".join(missing)})', file=sys.stderr)
        return 1
    if missing:
        print(f'flow examples: SKIPPED ({" and ".join(missing)} not '
              f'installed; the examples read their outputs with numpy and '
              f'draw with matplotlib: pip install {" ".join(missing)})')
        return 0
    dirs = flow_dirs(root, only)
    if not dirs:
        print(f'no example directory {"named " + only + " " if only else ""}'
              f'under {root}', file=sys.stderr)
        return 1
    width   = max(len(d.name) for d in dirs)
    failed  = 0
    skipped = 0
    t0      = time.monotonic()
    for d in dirs:
        unset = missing_env(d)
        if unset and require_data:
            failed += 1
            print(f'FAIL {d.name:<{width}}  {" and ".join(unset)} not set, '
                  f'and --require-data says a skip is a failure')
            continue
        if unset:
            skipped += 1
            print(f'SKIP {d.name:<{width}}  ({" and ".join(unset)} not set; '
                  f'the example reads a record that is not in the '
                  f'repository, see its README)')
            continue
        r     = run_flow_example(build, d, timeout)
        total = sum(r['times'].values())
        steps = ', '.join(f'{k} {v:.1f}' for k, v in r['times'].items())
        if r['step'] is None:
            print(f'ok   {d.name:<{width}}  {total:5.1f} s  ({steps})')
            continue
        failed += 1
        print(f'FAIL {d.name:<{width}}  at {r["step"]}: {r["detail"]}')
        if r['work']:
            print(f'  kept: {r["work"]}')
    print(f'flow examples: {len(dirs) - skipped} run, {failed} failed, '
          + (f'{skipped} skipped, ' if skipped else '')
          + f'{time.monotonic() - t0:.1f} s')
    return 1 if failed else 0


## broken examples the flow gate must fail, each at the step that
## should catch it, and one sound example it must pass. stdlib and
## the built tools only, so the self-test needs neither numpy nor
## matplotlib.
_PKG = _META['name']

FLOW_GOOD = f'''\
from {_PKG} import tools as T


def build(f):
    f.run('twos.rsf', pipeline=[T.spike(n1=8, mag=2)])
'''

FLOW_FAILS = f'''\
from {_PKG} import tools as T


def build(f):
    f.run('twos.rsf', pipeline=[T.spike(n1=8, mag=2), T.window(n1=20)])
'''

FLOW_NOISY = f'''\
import os
from pathlib import Path

from {_PKG}.flow import Task


def noisy(inputs, output, params):
    Path(output).write_bytes(os.urandom(16))


def build(f):
    f.add(Task(name='noisy', tool='py', inputs=[], output='noisy.bin',
               action=noisy))
'''

CHECK_MAX = f'''\
import subprocess
import sys

out = subprocess.run(['{CLI_PREFIX}', 'attr', 'want=max', 'twos.rsf'],
                     capture_output=True, text=True, check=True).stdout
sys.exit(0 if abs(float(out) - {{want}}) < 1e-6 else 1)
'''

## keeps size, inode and mtime: only a plan that rehashes can see it
CHECK_TAMPER = '''\
import os
from pathlib import Path

p    = Path('twos.rsf')
st   = p.stat()
b    = bytearray(p.read_bytes())
b[-1] ^= 1
with open(p, 'r+b') as fp:
    fp.write(b)
os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
'''

CHECK_SIZE = '''\
import sys
from pathlib import Path

sys.exit(0 if Path('noisy.bin').stat().st_size == 16 else 1)
'''

README = '# a throwaway example for the self-test\n'

FLOW_NEEDS = 'NEEDS_ENV = (\'GB_SELF_TEST_NO_SUCH_VAR\',)\n\n' + FLOW_GOOD

FLOW_SELF_TEST = [
    ('a missing check.py', 'layout',
     {'flow.py': FLOW_GOOD, 'README.md': README}),
    ('a check whose claim fails', 'check',
     {'flow.py': FLOW_GOOD, 'README.md': README,
      'check.py': CHECK_MAX.format(want=3)}),
    ('a flow whose run fails', 'run',
     {'flow.py': FLOW_FAILS, 'README.md': README,
      'check.py': CHECK_MAX.format(want=2)}),
    ('a check that edits an output behind its stat', 'idle',
     {'flow.py': FLOW_GOOD, 'README.md': README, 'check.py': CHECK_TAMPER}),
    ('a nondeterministic python action', 'repro',
     {'flow.py': FLOW_NOISY, 'README.md': README, 'check.py': CHECK_SIZE}),
    ('a sound example', None,
     {'flow.py': FLOW_GOOD, 'README.md': README,
      'check.py': CHECK_MAX.format(want=2)}),
]


def flow_self_test(build):
    '''each broken example fails at its own step, the sound one passes.'''
    bad  = []
    root = Path(tempfile.mkdtemp(prefix='gb-flow-self-'))
    try:
        for i, (title, want, files) in enumerate(FLOW_SELF_TEST):
            src = root / f'case{i}'
            src.mkdir()
            for name, text in files.items():
                (src / name).write_text(text)
            r = run_flow_example(build, src, keep=False)
            if r['step'] == want:
                continue
            got = 'passed' if r['step'] is None else f'failed at {r["step"]}'
            bad.append(f'{title}: {got}, wanted '
                       f'{"a pass" if want is None else "a failure at " + want}'
                       f'\n  {r["detail"]}')
    finally:
        shutil.rmtree(root, ignore_errors=True)
    ## a missing dependency skips out loud, and fails under
    ## --require-deps, before any example is looked for.
    with open(os.devnull, 'w') as null:
        out, err = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = null
        try:
            skip = run_flows(build, root, deps=('gb_no_such_module',))
            need = run_flows(build, root, deps=('gb_no_such_module',),
                             require_deps=True)
        finally:
            sys.stdout, sys.stderr = out, err
    if (skip, need) != (0, 1):
        bad.append(f'a missing dependency: exit {skip} without '
                   f'--require-deps (want 0, a skip), {need} with it '
                   f'(want 1)')
    ## an example whose NEEDS_ENV names an unset variable is skipped,
    ## and failed under --require-data. its flow and check need neither
    ## numpy nor matplotlib, so the case asks for no dependency: with the
    ## default ones it was skipped for a missing matplotlib before its
    ## NEEDS_ENV was read, and failed (issue #665)
    root = Path(tempfile.mkdtemp(prefix='gb-flow-self-'))
    try:
        src = root / 'needs'
        src.mkdir()
        for name, text in (('flow.py', FLOW_NEEDS), ('README.md', README),
                           ('check.py', CHECK_MAX.format(want=2))):
            (src / name).write_text(text)
        os.environ.pop('GB_SELF_TEST_NO_SUCH_VAR', None)
        with open(os.devnull, 'w') as null:
            out, err = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = null
            try:
                skip = run_flows(build, root, deps=())
                need = run_flows(build, root, deps=(), require_data=True)
            finally:
                sys.stdout, sys.stderr = out, err
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if (skip, need) != (0, 1):
        bad.append(f'an unset NEEDS_ENV variable: exit {skip} without '
                   f'--require-data (want 0, a skip), {need} with it '
                   f'(want 1)')
    for b in bad:
        print(f'FAIL flow self-test: {b}', file=sys.stderr)
    if bad:
        return 1
    print(f'ok: flow self-test: {len(FLOW_SELF_TEST) - 1} broken examples '
          f'failed at the step that catches each, one sound one passed.')
    print('ok: a missing dependency skips the flows out loud, and fails '
          'them under --require-deps.')
    print('ok: an unset NEEDS_ENV variable skips its example out loud, and '
          'fails it under --require-data.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--tool', default=None, help='only this tool')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='run a sibling tree\'s examples (ADR 0014): '
                         'its tools/ globbed, --build still the one '
                         'directory whose binaries are on PATH')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--self-test', action='store_true',
                    help='the wrong commands the old gate passed must fail, '
                         'and so must broken flow examples')
    ap.add_argument('--flows', default=None, metavar='DIR',
                    help='run every flow example under DIR instead of the '
                         'tool.toml examples')
    ap.add_argument('--only', default=None, metavar='NAME',
                    help='with --flows: only this example')
    ap.add_argument('--timeout', type=float, default=FLOW_TIMEOUT,
                    metavar='S', help='with --flows: the most one step of '
                                      'one example may take (default: '
                                      '%(default)s)')
    ap.add_argument('--require-deps', action='store_true',
                    help='with --flows: a missing numpy or matplotlib '
                         'fails the gate instead of skipping it')
    ap.add_argument('--require-data', action='store_true',
                    help='with --flows: an example whose NEEDS_ENV variable '
                         'is unset fails instead of being skipped')
    args = ap.parse_args()

    root  = Path(args.root).resolve() if args.root else repo_root
    build = Path(args.build).resolve()
    if (args.flows or not args.root) and not (build / CLI_PREFIX).exists():
        print(f'no {CLI_PREFIX} in {build}; run make first', file=sys.stderr)
        return 77
    if args.self_test:
        rc_tool = self_test(build)
        rc_flow = flow_self_test(build)
        return 1 if rc_tool or rc_flow else 0
    if args.flows:
        return run_flows(build, Path(args.flows).resolve(), args.only,
                         args.timeout, args.require_deps,
                         require_data=args.require_data)

    total = failed = skipped = 0
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        with open(toml_path, 'rb') as fp:
            t = tomllib.load(fp)
        if args.tool and t['name'] != args.tool:
            continue
        for e in t.get('example', []):
            missing = missing_needs(e)
            if missing:
                skipped += 1
                print(f'SKIP {t["name"]}: {e["title"]} ({" and ".join(missing)} '
                      f'not installed; the example needs it: '
                      f'pip install {" ".join(missing)})')
                continue
            total += 1
            cmd  = e['cmd'].replace('{gb}', CLI_PREFIX)
            want = e['expect'].replace('{gb}', CLI_PREFIX)
            ok, p = run_example(build, t['name'], cmd, want,
                                bool(e.get('refuses')))
            if not ok:
                failed += 1
                if p is None:
                    print(f'FAIL {t["name"]}: {e["title"]}\n  $ {cmd}\n'
                          f'  the tool under test is not in its own example')
                    continue
                print(f'FAIL {t["name"]}: {e["title"]}\n'
                      f'  $ {cmd}\n  wanted (a whole line): {want!r}\n'
                      f'  exit {p.returncode}\n'
                      f'  stdout: {p.stdout.strip()[:300]!r}\n'
                      f'  stderr: {p.stderr.strip()[:300]!r}')
            elif args.verbose:
                print(f'ok   {t["name"]}: {e["title"]}')
    print(f'examples: {total} run, {failed} failed'
          + (f', {skipped} skipped' if skipped else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
