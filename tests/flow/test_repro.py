#!/usr/bin/env python3
# gb repro, driven through the built gb binary.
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
gb repro, driven through the built gb binary.

ADR 0021: gb repro reruns a flow in a scratch tree of links and holds
every output to the sidecar a real run left beside it. This suite
holds it to its verdicts (reproduced, differs with the half and the
key part that moved, not recorded), its refusals, its target
selection, and above all to the rule that the flow directory is never
written: every gb repro here runs between two digests of the whole
tree (content and mtime of every file), which must agree whatever the
outcome. Every call goes through the launcher, so the C dispatch is
exercised each time; the flows drive real tools from the build.

    tests/flow/test_repro.py --build build-make
'''
import argparse
import atexit
import hashlib
import json
import os
import re
import shutil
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
        print(f'flow_repro: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where split-layout outputs put their binaries during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

## the package itself, for the mirror's rule; the tools are run by path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'python'))
from gabbro.flow.cache import settled

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


## tools, a pipeline, a python action from a helper module, an output
## in a subdirectory, and a split layout with a consumer. the action
## writes whether its module was imported from the cwd, so a helper
## that did not resolve through the scratch tree's links differs.
DETFLOW = '''\
import os
from gabbro import tools as T
from gabbro.flow import Task, describe
from helper import summarize

BUILD = os.environ['GB_TEST_BUILD']

def build(f):
    f.tool(describe(BUILD + '/gbdd'))
    f.tool(describe(BUILD + '/gbcp'))
    f.add(Task(name='convert', tool='dd', inputs=['seed.rsf'],
               output='ints.rsf', params={'type': 'int'}))
    f.add(Task(name='copy', tool='cp', inputs=['ints.rsf'],
               output='copy.rsf'))
    wind = f.run('wind.rsf', pipeline=[T.spike(n1=100, n2=10),
                                       T.window(n1=40, j1=2)])
    f.run('out/sm.rsf', inputs=[wind], pipeline=[T.smooth(rect1=3)])
    f.add(Task(name='stats', tool='py', inputs=['wind.rsf'],
               output='stats.txt', action=summarize))
    f.run('split.rsf', inputs=[wind], pipeline=[T.smooth(rect1=2)],
          pack=False)
    f.run('after.rsf', inputs=['split.rsf'], pipeline=[T.smooth(rect1=2)])
'''

## one packed output, then the same flow asking for a split one.
LAYOUTFLOW = '''\
from gabbro import tools as T

def build(f):
    f.run('spk.rsf', pipeline=[T.spike(n1=16)], pack=PACK)
'''

HELPER = '''\
import hashlib
from pathlib import Path

def summarize(inputs, output, params):
    h = hashlib.sha256(Path(inputs[0]).read_bytes()).hexdigest()
    Path(output).write_text(f'{h} {Path(__file__).parent == Path.cwd()}\\n')
'''

## an action that writes new bytes every time, a consumer of it, and
## an honest neighbour.
NOISYFLOW = '''\
import os
from pathlib import Path
from gabbro.flow import Task

def noisy(inputs, output, params):
    Path(output).write_bytes(os.urandom(32))

def relay(inputs, output, params):
    Path(output).write_bytes(Path(inputs[0]).read_bytes())

def steady(inputs, output, params):
    Path(output).write_text('steady\\n')

def build(f):
    f.add(Task(name='noisy', tool='py', inputs=[], output='noisy.bin',
               action=noisy))
    f.add(Task(name='relay', tool='py', inputs=['noisy.bin'],
               output='relay.bin', action=relay))
    f.add(Task(name='steady', tool='py', inputs=[], output='steady.txt',
               action=steady))
'''

## a split rsf output of random bytes: the header differs from the
## record's only in its in= line, the binary truly.
SPLITNOISY = '''\
import os
from pathlib import Path
from gabbro.flow import Task

def splitnoise(inputs, output, params):
    b = Path(output + '@')
    b.write_bytes(os.urandom(16))
    Path(output).write_text('n1=4\\nesize=4\\ndata_format="native_float"\\n'
                            f'in="{b.resolve()}"\\n')

def build(f):
    f.add(Task(name='split', tool='py', inputs=[], output='split.rsf',
               action=splitnoise))
'''

## two tools in a chain from one raw input.
CHAINFLOW = '''\
import os
from gabbro.flow import Task, describe

BUILD = os.environ['GB_TEST_BUILD']

def build(f):
    f.tool(describe(BUILD + '/gbdd'))
    f.tool(describe(BUILD + '/gbcp'))
    f.add(Task(name='convert', tool='dd', inputs=['seed.rsf'],
               output='ints.rsf', params={'type': 'int'}))
    f.add(Task(name='copy', tool='cp', inputs=['ints.rsf'],
               output='copy.rsf'))
'''

## a tool registered from a wrapper outside the flow directory, which
## the suite rewrites between the record and the rerun.
TOOLFLOW = '''\
import os
from gabbro.flow import Task, describe

BUILD = os.environ['GB_TEST_BUILD']

def build(f):
    f.tool(describe(os.environ['GB_TEST_WRAP']))
    f.tool(describe(BUILD + '/gbcp'))
    f.add(Task(name='scale', tool='scale', inputs=['seed.rsf'],
               output='scaled.rsf', params={'dscale': 2}))
    f.add(Task(name='copy', tool='cp', inputs=['scaled.rsf'],
               output='copy.rsf'))
'''

## a rebuilt tool reports another build hash (ADR 0076), which the
## wrappers stand in for by rewriting the one the tool reports.
REBUILT   = ('if [ "$1" = "--describe" ]; then "{build}/gbscale" --describe | '
             'sed \'s/"build_hash":"[0-9a-f]*"/"build_hash":"'
             '0123456789abcdef0123456789abcdef"/\'; exit; fi\n')
WRAP_SAME = '#!/bin/sh\nexec "{build}/gbscale" "$@"\n'
WRAP_NOTE = ('#!/bin/sh\n# rebuilt, same behaviour\n' + REBUILT
             + 'exec "{build}/gbscale" "$@"\n')
WRAP_MOVE = '''\
#!/bin/sh
## rebuilt, and now it scales by three whatever it is asked
''' + REBUILT + '''\
for a in "$@"; do
    shift
    case "$a" in dscale=*) a=dscale=3 ;; esac
    set -- "$@" "$a"
done
exec "{build}/gbscale" "$@"
'''

## a chain and an independent task, for target selection.
PICKFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    text = ''.join(Path(i).read_text() for i in inputs)
    Path(output).write_text(text + params['tag'] + '\\n')

def build(f):
    f.add(Task(name='a', tool='mk', inputs=[], output='a.txt',
               params={'tag': 'a'}, action=mk))
    f.add(Task(name='b', tool='mk', inputs=['a.txt'], output='b.txt',
               params={'tag': 'b'}, action=mk))
    f.add(Task(name='c', tool='mk', inputs=['b.txt'], output='c.txt',
               params={'tag': 'c'}, action=mk))
    f.add(Task(name='d', tool='mk', inputs=[], output='d.txt',
               params={'tag': 'd'}, action=mk))
'''

## raw data found by f.fetch globs, content-trusted and stat-trusted,
## each fanned out by f.map.
FETCHFLOW = '''\
from gabbro import tools as T

def build(f):
    raw  = f.fetch('raw/*.rsf')
    slow = f.fetch('big/*.rsf', trust='stat')
    f.map('maps/{stem}-w.rsf', raw, pipeline=[T.window(n1=2)])
    f.map('maps/{stem}-s.rsf', slow, pipeline=[T.window(n1=3)],
          name='slow')
'''

## side outputs parameters name (detrend trendout=), from a plain
## task and from pipeline stages, packed and split; one is read back
## by an action through a parameter, as the wa_dnr chain reads its
## fold, and the action also reads a raw table no task declares.
SIDEFLOW = '''\
import os
from pathlib import Path
from gabbro import tools as T
from gabbro.flow import Task, describe

BUILD = os.environ['GB_TEST_BUILD']

def weigh(inputs, output, params):
    trend = Path(params['trend']).read_bytes()
    table = Path(params['table']).read_text()
    Path(output).write_text(f'{len(trend)} {table}')

def build(f):
    f.tool(describe(BUILD + '/gbdetrend'))
    f.add(Task(name='plain', tool='detrend', inputs=['seed.rsf'],
               output='resid.rsf',
               params={'type': 'gauss', 'smooth': 0.5,
                       'trendout': 'trend_a.rsf'}))
    wind = f.run('piped.rsf', pipeline=[
        T.spike(n1=50, n2=3),
        T.detrend(type='gauss', smooth=0.02, trendout='side/trend_b.rsf')])
    f.run('split.rsf', inputs=[wind], pack=False, pipeline=[
        T.detrend(type='gauss', smooth=0.02, trendout='trend_c.rsf')])
    f.add(Task(name='weigh', tool='py', inputs=['resid.rsf'],
               output='weight.txt', action=weigh,
               params={'trend': 'trend_a.rsf', 'table': 'raw/table.txt'}))
'''

## a parameter naming a path inside the flow directory absolutely,
## which no scratch tree can keep a write away from.
PINFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(params['log']).write_text('x\\n')
    Path(output).write_text('x\\n')

def build(f):
    f.add(Task(name='pinned', tool='mk', inputs=[], output='pinned.txt',
               params={'log': str(Path('pinned.log').resolve())},
               action=mk))
'''

## outputs that cannot be kept inside a scratch tree.
ABSFLOW = '''\
import os
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x\\n')

def build(f):
    f.add(Task(name='far', tool='mk', inputs=[],
               output=os.environ['GB_TEST_OUTSIDE'] + '/far.txt', action=mk))
'''

UPFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x\\n')

def build(f):
    f.add(Task(name='up', tool='mk', inputs=[], output='../escaped.txt',
               action=mk))
'''

## a raw input and a parameter path climbing out of the flow directory:
## from the scratch tree each would name another file.
CLIMBIN = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text())

def build(f):
    f.add(Task(name='climbin', tool='mk', inputs=['../shared/raw.txt'],
               output='copy.txt', action=mk))
'''

CLIMBPARAM = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text(Path(params['src']).read_text())

def build(f):
    f.add(Task(name='climbparam', tool='mk', inputs=[], output='copy.txt',
               params={'src': '../shared/raw.txt'}, action=mk))
'''

FILEFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x\\n')

def build(f):
    f.add(Task(name='anchored', tool='mk', inputs=[],
               output=str(Path(__file__).resolve().parent / 'anchored.txt'),
               action=mk))
'''

## a build that globs its own outputs: another graph in a tree where
## the outputs are absent.
GLOBFLOW = '''\
import glob
from pathlib import Path
from gabbro.flow import Task

def relay(inputs, output, params):
    Path(output).write_text(Path(inputs[0]).read_text())

def build(f):
    for p in sorted(glob.glob('parts/*.txt')):
        f.add(Task(name=Path(p).stem, tool='py', inputs=[p],
                   output=p[:-4] + '.x.txt', action=relay))
'''

## an output below a regular file: the one parent the shadow tree
## cannot make real, so the way to the output in the scratch tree is
## a link to the original, which the scratch-side check must refuse.
LINKFLOW = '''\
from pathlib import Path
from gabbro.flow import Task

def mk(inputs, output, params):
    Path(output).write_text('x\\n')

def build(f):
    f.add(Task(name='under', tool='mk', inputs=[], output='plain/x.txt',
               action=mk))
'''

## an action that writes a file no output and no parameter names.
LEAKFLOW = '''\
import time
from pathlib import Path
from gabbro.flow import Task

def leaky(inputs, output, params):
    Path('side.log').write_text(f'{time.time_ns()}\\n')
    Path(output).write_text('ok\\n')

def build(f):
    f.add(Task(name='leaky', tool='py', inputs=[], output='leaky.txt',
               action=leaky))
'''

## a filesystem that keeps whole seconds, simulated on any: the action
## gives each file it writes the whole second it wrote it in, as HFS+
## does. the log no output or parameter names is rewritten at its own
## size with that second in it; the side output a parameter names gets
## its own bytes again.
WHOLEFLOW = '''\
import os
import time
from pathlib import Path
from gabbro.flow import Task

def note(inputs, output, params):
    ## a write in a file's second keeps that second, as a filesystem
    ## that keeps whole seconds gives it: the log's own, else the clock's
    log = Path('runs.txt')
    sec = (log.stat().st_mtime_ns if log.exists() else time.time_ns()) // 10**9
    n   = int(log.read_text().split()[1]) if log.exists() else 0
    for path, text in (('runs.txt', f'run {n + 1} {sec}\\n'),
                       (params['side'], 'side\\n'), (output, 'done\\n')):
        Path(path).write_text(text)
        os.utime(path, ns=(sec * 10**9, sec * 10**9))

def build(f):
    f.add(Task(name='note', tool='py', inputs=[], output='note.txt',
               params={'side': 'side.txt'}, action=note))
'''

## an action that waits out two and a half seconds when the flow
## directory holds slow.txt, so a rerun can outlast the two seconds in
## which a whole-second time is one a later write could share.
SLOWFLOW = '''\
import os
import time
from pathlib import Path
from gabbro.flow import Task
from gabbro.flow.cache import settled

def mk(inputs, output, params):
    slow = Path('slow.txt')
    if slow.exists():
        began = time.time_ns()
        ## wait until the time of slow.txt has settled, so the census
        ## after the rerun may keep it; the stamp says when
        while not settled(slow.stat().st_mtime_ns, time.time_ns()):
            time.sleep(0.05)
        stamp = os.environ.get('GB_TEST_SLOW_STAMP')
        if stamp:
            Path(stamp).write_text(f'{began} {time.time_ns()}\\n')
    Path(output).write_text('done\\n')

def build(f):
    f.add(Task(name='slow', tool='py', inputs=[], output='slow_out.txt',
               action=mk))
'''


def seed_rsf(path, values=range(1, 7)):
    '''a 3x2 float file of the given values, no writer involved.'''
    Path(f'{path}@').write_bytes(struct.pack('<6f', *values))
    Path(path).write_text(
        'n1=3\nd1=0.5\no1=-1\nn2=2\nd2=2\no2=0\n'
        f'esize=4\ndata_format="native_float"\nin="{Path(path).name}@"\n')


def snapshot(root):
    '''every file and link under root: a file by the digest of its
    content and its mtime, a link by its target. the scratch trees gb
    repro keeps under .gabbro are its own and are left out.'''
    out = {}
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, root)
        keep = []
        for x in dirs:
            if rel == '.gabbro' and x.startswith('repro-'):
                continue
            if os.path.islink(os.path.join(d, x)):
                files.append(x)
            else:
                keep.append(x)
        dirs[:] = keep
        for x in files:
            p = os.path.join(d, x)
            r = os.path.relpath(p, root)
            if os.path.islink(p):
                out[r] = ('link', os.readlink(p))
            else:
                h = hashlib.sha256(Path(p).read_bytes()).hexdigest()
                out[r] = (h, os.stat(p).st_mtime_ns)
    return out


def binary_of(header):
    '''the binary a split header names, or None.'''
    m = re.search(r'in="([^"]+)"', Path(header).read_text(errors='replace'))
    return Path(m.group(1)) if m and m.group(1) != 'stdin' else None


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def changed(a, b):
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def mirror_dir(d):
    '''the GB_DATAPATH mirror of directory d, as ADR 0013 lays it out:
    the writer's own rule (gabbro.datapath.place, which the recovery
    suite holds to the C writer's table) with the passwd home.'''
    from gabbro import datapath
    sub = datapath.place(Path(d).resolve(), datapath.home())
    return Path(GB_DATAPATH_DIR).resolve() / sub


def scratches(root):
    return sorted((Path(root) / '.gabbro').glob('repro-*'))


def kept(stdout_or_err):
    m = re.search(r'scratch tree kept at (\S+)', stdout_or_err)
    return Path(m.group(1)) if m else None


def line(stdout, verdict, task):
    '''the report line for one task, or empty.'''
    n = len(verdict.split())
    for ln in stdout.splitlines():
        f = ln.split()
        if ln.startswith(verdict) and len(f) > n and f[n] == task:
            return ln
    return ''


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-flowrepro-')
        atexit.register(tidy, args.workdir)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'flow_repro: keeps the datapath {GB_DATAPATH_DIR}')

    build = Path(args.build).absolute()
    gb    = build / 'gb'
    if not gb.exists():
        print(f'no gb in {build}; run make first', file=sys.stderr)
        return 77

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    ## the environment the verbs get: no PYTHONPATH, no hint of the
    ## repo beyond what the binary can discover from its own path.
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    env['GB_TEST_BUILD'] = str(build)
    env['GB_DATAPATH']   = GB_DATAPATH_DIR

    def gb_run(cwd, *argv, expect=0):
        p = subprocess.run([str(gb), *argv], cwd=cwd, env=env,
                           capture_output=True, text=True)
        check(f'{cwd.name}: gb {" ".join(argv)} exits {expect}',
              p.returncode == expect,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        return p

    def repro(cwd, *argv, expect=0, untouched=True):
        '''gb repro between two digests of the flow directory.'''
        before = snapshot(cwd)
        p      = gb_run(cwd, 'repro', *argv, expect=expect)
        after  = snapshot(cwd)
        if untouched:
            check(f'{cwd.name}: gb repro {" ".join(argv)} leaves every file '
                  f'under the flow directory as it was',
                  before == after, repr(changed(before, after)))
        p.moved = changed(before, after)
        return p

    def flowdir(name, text, seed=True):
        d = work / name
        d.mkdir()
        if seed:
            seed_rsf(d / 'seed.rsf')
        (d / 'flow.py').write_text(text)
        return d

    ## ---- the launcher --------------------------------------------------

    p = subprocess.run([str(gb), 'repro', '--help'], env=env, cwd=work,
                       capture_output=True, text=True)
    check('gb repro --help exits 0 through the launcher', p.returncode == 0,
          p.stderr)
    check('gb repro --help names its options',
          all(o in p.stdout for o in ('--into', '--keep', '--json',
                                      '--jobs', 'task names or output '
                                      'paths')), p.stdout)
    p = subprocess.run([str(gb)], env=env, cwd=work, capture_output=True,
                       text=True)
    check('the launcher usage lists repro', 'repro' in p.stderr, p.stderr)

    ## ---- a deterministic flow reproduces -------------------------------

    det = flowdir('det', DETFLOW)
    (det / 'helper.py').write_text(HELPER)
    gb_run(det, 'run', '--jobs', '2')
    check('the helper saw its own directory as the cwd in the real run',
          (det / 'stats.txt').read_text().split()[1] == 'True',
          (det / 'stats.txt').read_text())

    p = repro(det)
    for t in ('convert', 'copy', 'wind', 'sm', 'stats', 'split', 'after'):
        check(f'det: {t} reproduced', line(p.stdout, 'reproduced', t) != '',
              p.stdout)
    check('det: the tally', 'repro: 7 of 7 reproduced' in p.stdout, p.stdout)
    check('det: a split layout reproduces modulo its in= line',
          'in= line' in line(p.stdout, 'reproduced', 'split'), p.stdout)
    check('det: the scratch tree is removed when everything reproduced',
          scratches(det) == [] and kept(p.stdout) is None,
          repr(scratches(det)))
    left = [q for q in Path(GB_DATAPATH_DIR).rglob('*@')
            if '/.gabbro/repro-' in str(q)]
    check('det: the scratch split binary leaves the GB_DATAPATH mirror too',
          left == [], repr(left))
    check('det: the empty mirror directories above the scratch tree go too',
          mirror_dir(det).is_dir()
          and not (mirror_dir(det) / '.gabbro').exists(),
          repr(sorted(str(q) for q in mirror_dir(det).rglob('*'))))

    p = repro(det, '--json', '--jobs', '2')
    try:
        rows = json.loads(p.stdout)
        check('det: --json is a list of records, one per task',
              [r['task'] for r in rows] ==
              ['convert', 'copy', 'wind', 'sm', 'stats', 'split', 'after'],
              p.stdout)
        check('det: --json says reproduced for each',
              all(r['verdict'] == 'reproduced' for r in rows), p.stdout)
        split = [r for r in rows if r['task'] == 'split'][0]
        check('det: --json marks the in= only header', split['in_line'],
              repr(split))
        check('det: --json carries both digests',
              split['recorded']['output_hash'] != split['rerun']['output_hash']
              and '+' in split['recorded']['output_hash'], repr(split))
    except ValueError as exc:
        check('det: --json is json', False, f'{exc}: {p.stdout[:200]}')

    p = repro(det, '--keep')
    r = kept(p.stdout)
    check('det: --keep keeps the tree and says where',
          r is not None and r.is_dir(), p.stdout)
    if r is not None and r.is_dir():
        check('det: raw inputs, the flow, and the helper are links',
              all((r / n).is_symlink() for n in
                  ('seed.rsf', 'seed.rsf@', 'flow.py', 'helper.py')),
              repr(sorted(os.listdir(r))))
        check('det: outputs and sidecars are real files in the tree',
              all((r / n).is_file() and not (r / n).is_symlink() for n in
                  ('ints.rsf', 'ints.rsf.prov.json', 'out/sm.rsf',
                   'stats.txt')), repr(sorted(os.listdir(r))))
        check('det: a directory holding an output is real',
              (r / 'out').is_dir() and not (r / 'out').is_symlink())
        check('det: the scratch flow has its own work directory',
              (r / '.gabbro' / 'cache.db').is_file()
              and not (r / '.gabbro').is_symlink())
        check('det: the helper ran from the scratch tree',
              (r / 'stats.txt').read_text() == (det / 'stats.txt').read_text())
        kept_bin = [q for q in Path(GB_DATAPATH_DIR).rglob('*@')
                    if '/.gabbro/repro-' in str(q)]
        check('det: a kept tree keeps its split binary in the mirror',
              len(kept_bin) == 1, repr(kept_bin))
        for q in kept_bin:
            q.unlink()
        shutil.rmtree(r)

    ## --into: a directory outside the flow, absent or empty; never a
    ## full one.
    into = work / 'elsewhere' / 'r1'
    p = repro(det, '--into', str(into))
    check('det: --into a fresh directory reproduces and removes it',
          'repro: 7 of 7' in p.stdout and not into.exists(), p.stdout)
    check('det: --into makes nothing under the flow directory',
          scratches(det) == [], repr(scratches(det)))
    full = work / 'full'
    full.mkdir()
    (full / 'keepme').write_text('mine\n')
    p = repro(det, '--into', str(full), expect=2)
    check('det: --into a non-empty directory is refused',
          'not empty' in p.stderr and (full / 'keepme').read_text() == 'mine\n'
          and sorted(os.listdir(full)) == ['keepme'], p.stderr)
    empty = work / 'empty'
    empty.mkdir()
    p = repro(det, '--into', str(empty))
    check('det: --into an empty directory leaves it empty',
          empty.is_dir() and os.listdir(empty) == [], repr(os.listdir(empty)))

    ## --into through a linked parent (macOS's /var is one): the rerun
    ## sees the same physical cwd a module's __file__ names.
    target = work / 'linked-target'
    target.mkdir()
    (work / 'linked').symlink_to(target)
    p = repro(det, '--into', str(work / 'linked' / 'r3'))
    check('det: --into under a linked parent reproduces and removes it',
          'repro: 7 of 7' in p.stdout and not (target / 'r3').exists(),
          p.stdout)

    ## a report redirected into the flow directory is gb repro's own
    ## output, not a write of the rerun.
    rep = det / 'report.txt'
    with open(rep, 'w') as fh:
        p = subprocess.run([str(gb), 'repro'], cwd=det, env=env, stdout=fh,
                           stderr=subprocess.PIPE, text=True)
    check('det: gb repro > report.txt in the flow directory exits 0',
          p.returncode == 0 and 'repro: 7 of 7' in rep.read_text(),
          f'exit {p.returncode}: {p.stderr.strip()}')
    rep.unlink()

    ## pack= is in no key: a layout changed since the record differs,
    ## and is never called nondeterministic.
    lay = flowdir('layout', LAYOUTFLOW.replace('PACK', 'True'), seed=False)
    gb_run(lay, 'run')
    (lay / 'flow.py').write_text(LAYOUTFLOW.replace('PACK', 'False'))
    p = repro(lay, expect=1)
    ln = line(p.stdout, 'differs', 'spk')
    check('layout: a changed pack= differs by layout, not nondeterminism',
          'layout differs' in ln and 'pack= is in no key' in ln
          and 'nondeterministic' not in ln, p.stdout)
    shutil.rmtree(kept(p.stdout) or lay / '.gabbro' / 'none', ignore_errors=True)

    ## ---- target selection ----------------------------------------------

    p = repro(det, '--keep', 'copy')
    r = kept(p.stdout)
    check('targets: one line for the one target',
          'repro: 1 of 1 reproduced' in p.stdout
          and line(p.stdout, 'reproduced', 'copy') != ''
          and line(p.stdout, 'reproduced', 'convert') == '', p.stdout)
    if r is not None:
        check('targets: the upstream closure ran',
              (r / 'ints.rsf').is_file() and (r / 'copy.rsf').is_file())
        check('targets: nothing outside the closure ran',
              not any((r / n).exists() for n in
                      ('wind.rsf', 'stats.txt', 'out/sm.rsf', 'split.rsf')),
              repr(sorted(os.listdir(r))))
        shutil.rmtree(r)
    p = repro(det, 'out/sm.rsf')
    check('targets: an output path names its task',
          'repro: 1 of 1 reproduced' in p.stdout
          and line(p.stdout, 'reproduced', 'sm') != '', p.stdout)
    ## targets before, between and after the options, as gb run takes
    ## them (issue #489)
    p = repro(det, 'copy', '--jobs', '1', 'out/sm.rsf')
    check('targets: a target after an option is a target too',
          'repro: 2 of 2 reproduced' in p.stdout
          and line(p.stdout, 'reproduced', 'copy') != ''
          and line(p.stdout, 'reproduced', 'sm') != '', p.stdout)
    p = repro(det, 'copy', '--jobs', '1', '--nosuch', 'sm', expect=2)
    check('targets: an unknown option among them is still refused',
          '--nosuch' in p.stderr, p.stderr)
    p = repro(det, 'nosuch', expect=2)
    check('targets: an unknown target is refused by name',
          'nosuch' in p.stderr and scratches(det) == [], p.stderr)

    ## ---- not recorded --------------------------------------------------

    side = det / 'copy.rsf.prov.json'
    held = side.read_bytes()
    side.unlink()
    p = repro(det, expect=1)
    check('not recorded: a missing sidecar is named',
          'no sidecar at copy.rsf.prov.json'
          in line(p.stdout, 'not recorded', 'copy'), p.stdout)
    check('not recorded: the rest still reproduce',
          'repro: 6 of 7 reproduced' in p.stdout, p.stdout)
    r = kept(p.stdout)
    check('not recorded: the scratch tree is kept',
          r is not None and r.is_dir(), p.stdout)
    if r is not None:
        shutil.rmtree(r)
    side.write_bytes(held)
    side = det / 'ints.rsf.prov.json'
    held = side.read_bytes()
    side.unlink()
    p = repro(det, 'copy', expect=1)
    check('not recorded: an unrecorded upstream of a target is a failure',
          line(p.stdout, 'not recorded', 'convert') != ''
          and line(p.stdout, 'reproduced', 'copy') != ''
          and 'repro: 1 of 2 reproduced' in p.stdout, p.stdout)
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)
    side.write_bytes(held)

    ## ---- nondeterminism ------------------------------------------------

    noisy = flowdir('noisy', NOISYFLOW, seed=False)
    gb_run(noisy, 'run')
    p = repro(noisy, expect=1)
    ln = line(p.stdout, 'differs', 'noisy')
    check('noisy: the random action differs with the same key',
          'same key, different bytes: the computation is nondeterministic'
          in ln, p.stdout)
    check('noisy: a single file that is not rsf is the file, not a packed '
          'one', 'the file differs' in ln and 'packed' not in ln, ln)
    check('noisy: its consumer points at it, not at itself',
          'upstream noisy differed first' in line(p.stdout, 'differs', 'relay')
          and 'nondeterministic' not in line(p.stdout, 'differs', 'relay'),
          p.stdout)
    check('noisy: the honest task reproduced',
          line(p.stdout, 'reproduced', 'steady') != '', p.stdout)
    check('noisy: the tally', 'repro: 1 of 3 reproduced' in p.stdout,
          p.stdout)
    r = kept(p.stdout)
    check('noisy: the scratch tree is kept for inspection',
          r is not None and (r / 'noisy.bin').is_file(), p.stdout)
    if r is not None:
        shutil.rmtree(r)
    p = repro(noisy, '--json', expect=1)
    try:
        rows = {r['task']: r for r in json.loads(p.stdout)}
        check('noisy: --json flags the nondeterminism',
              rows['noisy']['nondeterministic'] and
              rows['noisy']['differs'] == 'file' and
              rows['noisy']['recorded']['key'] == rows['noisy']['rerun']['key'],
              repr(rows['noisy']))
        check('noisy: --json names the root cause upstream',
              rows['relay']['upstream'] == 'noisy'
              and not rows['relay']['nondeterministic'], repr(rows['relay']))
        check('noisy: --json keeps stdout pure json',
              'scratch tree kept' in p.stderr, p.stderr)
        r = kept(p.stderr)
        if r is not None:
            shutil.rmtree(r)
    except (ValueError, KeyError) as exc:
        check('noisy: --json is json', False, f'{exc}: {p.stdout[:200]}')

    ## a nondeterministic split output: its headers differ only in in=,
    ## so the report names the binary, not the header and the binary.
    sn = flowdir('splitnoisy', SPLITNOISY, seed=False)
    gb_run(sn, 'run')
    p  = repro(sn, expect=1)
    ln = line(p.stdout, 'differs', 'split')
    check('splitnoisy: the part that truly differs is the binary',
          'the binary differs' in ln and 'header' not in ln
          and 'nondeterministic' in ln, p.stdout)
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)

    ## ---- a raw input changed after the record --------------------------

    chain = flowdir('chain', CHAINFLOW)
    gb_run(chain, 'run')
    (chain / 'seed.rsf@').write_bytes(struct.pack('<6f', *range(7, 13)))
    p = repro(chain, expect=1)
    ln = line(p.stdout, 'differs', 'convert')
    check('input: the changed raw input is named as the cause',
          'input seed.rsf: a raw input changed on disk since the record' in ln
          and 'binary' in ln, p.stdout)
    ## the report names its scratch tree under the work directory, whose
    ## path may hold any word, so the word is looked for past it
    check('input: not called nondeterministic',
          'nondeterministic' not in p.stdout.replace(str(work), ''), p.stdout)
    check('input: the descendant points at the root cause',
          'upstream convert differed first' in line(p.stdout, 'differs',
                                                    'copy'), p.stdout)
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)
    seed_rsf(chain / 'seed.rsf')
    (chain / 'flow.py').write_text(CHAINFLOW.replace("'int'", "'float'"))
    p = repro(chain, expect=1)
    check('params: a parameter changed since the record is named',
          'param type changed (int -> float)'
          in line(p.stdout, 'differs', 'convert'), p.stdout)
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)

    ## ---- a tool binary changed after the record ------------------------

    wrap = work / 'wrap' / 'gbscale'
    wrap.parent.mkdir()
    wrap.write_text(WRAP_SAME.format(build=build))
    wrap.chmod(0o755)
    env['GB_TEST_WRAP'] = str(wrap)
    tool = flowdir('tool', TOOLFLOW)
    gb_run(tool, 'run')
    wrap.write_text(WRAP_NOTE.format(build=build))
    p = repro(tool)
    ln = line(p.stdout, 'reproduced', 'scale')
    check('tool: a rebuilt binary with the same bytes out reproduces, and '
          'says the key moved',
          'the bytes agree although the key moved' in ln
          and 'tool_hash' in ln and 'scale build' in ln, p.stdout)
    wrap.write_text(WRAP_MOVE.format(build=build))
    p = repro(tool, expect=1)
    ln = line(p.stdout, 'differs', 'scale')
    check('tool: a rebuilt binary that moves the bytes is the named cause',
          'tool_hash' in ln and 'the scale build (its source, compiler or '
          'flags) changed since the record' in ln
          and 'nondeterministic' not in ln, p.stdout)
    check('tool: its consumer points upstream',
          'upstream scale differed first' in line(p.stdout, 'differs', 'copy'),
          p.stdout)
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)

    ## ---- f.fetch globs find raw data through the links -----------------

    fetch = flowdir('fetch', FETCHFLOW, seed=False)
    for sub, n in (('raw', 3), ('big', 2)):
        (fetch / sub).mkdir()
        for i in range(n):
            seed_rsf(fetch / sub / f'{sub}{i}.rsf',
                     [float(i + k) for k in range(6)])
    gb_run(fetch, 'run')
    p = repro(fetch, '--keep')
    check('fetch: every mapped element reproduces through the globs',
          'repro: 5 of 5 reproduced' in p.stdout, p.stdout)
    r = kept(p.stdout)
    if r is not None:
        check('fetch: the raw directories are links',
              (r / 'raw').is_symlink() and (r / 'big').is_symlink()
              and not (r / 'maps').is_symlink(),
              repr(sorted(os.listdir(r))))
        shutil.rmtree(r)

    ## ---- side outputs a parameter names --------------------------------

    side = flowdir('side', SIDEFLOW)
    (side / 'side').mkdir()
    (side / 'side' / 'readme.txt').write_text('not an output\n')
    (side / 'raw').mkdir()
    (side / 'raw' / 'table.txt').write_text('7 11 13\n')
    (side / 'raw' / 'other.txt').write_text('unread\n')
    gb_run(side, 'run')
    check('side: the real run wrote every side output',
          all((side / n).is_file() for n in
              ('trend_a.rsf', 'side/trend_b.rsf', 'trend_c.rsf')),
          repr(sorted(os.listdir(side))))
    c_bin  = binary_of(side / 'trend_c.rsf')
    c_hash = digest(c_bin) if c_bin is not None else None
    check('side: the split side output has its binary in the mirror',
          c_bin is not None and c_bin.is_file(), repr(c_bin))
    p = repro(side)
    check('side: side outputs written by a plain task and by pipeline '
          'stages leave the originals alone and reproduce',
          'repro: 4 of 4 reproduced' in p.stdout and not p.moved, p.stdout)
    note = [ln for ln in p.stdout.splitlines() if ln.startswith('side outputs:')]
    check('side: the report names the side outputs once',
          len(note) == 1 and all(n in note[0] for n in
                                 ('trend_a.rsf', 'side/trend_b.rsf',
                                  'trend_c.rsf'))
          and 'no sidecars' in note[0], p.stdout)
    check('side: a file a parameter names and the rerun only read is no '
          'side output', note and 'table.txt' not in note[0], p.stdout)
    check('side: the original split side output keeps its binary',
          c_bin is not None and c_bin.is_file()
          and digest(c_bin) == c_hash, repr(c_bin))
    left = [q for q in Path(GB_DATAPATH_DIR).rglob('*@')
            if '/side/.gabbro/repro-' in str(q)]
    check('side: the scratch side output binary leaves the mirror too',
          left == [], repr(left))

    p = repro(side, '--keep', '--json')
    try:
        check('side: --json stays one record per target',
              [r['task'] for r in json.loads(p.stdout)] ==
              ['plain', 'piped', 'split', 'weigh'], p.stdout)
    except ValueError as exc:
        check('side: --json is json', False, f'{exc}: {p.stdout[:200]}')
    check('side: --json puts the side-output note on stderr',
          'side outputs:' in p.stderr and 'side outputs:' not in p.stdout,
          p.stderr)
    r = kept(p.stderr)
    if r is not None:
        check('side: a file a parameter names is a copy, not a link',
              all((r / n).is_file() and not (r / n).is_symlink() for n in
                  ('raw/table.txt', 'trend_a.rsf', 'side/trend_b.rsf')),
              repr(sorted(os.listdir(r))))
        check('side: its directory is real and its neighbours are links',
              (r / 'raw').is_dir() and not (r / 'raw').is_symlink()
              and (r / 'raw' / 'other.txt').is_symlink()
              and (r / 'side' / 'readme.txt').is_symlink())
        check('side: the undeclared raw table was found and read',
              (r / 'weight.txt').read_text().endswith('7 11 13\n'),
              (r / 'weight.txt').read_text())
        for q in Path(GB_DATAPATH_DIR).rglob('*@'):
            if '/side/.gabbro/repro-' in str(q):
                q.unlink()
        shutil.rmtree(r)

    ## ---- refusals: exit 2, nothing written -----------------------------

    pin = flowdir('pin', PINFLOW, seed=False)
    p = repro(pin, expect=2)
    check('refuse pin: an absolute parameter path into the flow directory '
          'is refused by task and parameter',
          'task pinned names' in p.stderr and 'log=' in p.stderr, p.stderr)
    check('refuse pin: nothing written',
          not (pin / 'pinned.log').exists() and not (pin / '.gabbro').exists(),
          repr(os.listdir(pin)))

    outside = work / 'outside'
    outside.mkdir()
    env['GB_TEST_OUTSIDE'] = str(outside)
    for name, text, what, gone in (
            ('abs', ABSFLOW, 'far', outside / 'far.txt'),
            ('up', UPFLOW, 'up', work / 'escaped.txt'),
            ('anchored', FILEFLOW, 'anchored', work / 'anchored' /
             'anchored.txt')):
        d = flowdir(name, text, seed=False)
        p = repro(d, expect=2)
        check(f'refuse {name}: the task and the path are named',
              f'task {what} writes' in p.stderr
              and 'Traceback' not in p.stderr.replace(str(work), ''),
              p.stderr)
        check(f'refuse {name}: nothing written anywhere',
              not gone.exists() and not (d / '.gabbro').exists()
              and os.listdir(outside) == [], repr(os.listdir(d)))

    ## a relative input or parameter path climbing out of the flow
    ## directory resolves from the scratch tree to another file: refused
    ## before anything exists, by task and path, as an output is.
    (work / 'shared').mkdir()
    (work / 'shared' / 'raw.txt').write_text('shared\n')
    for name, text, what in (('climbin', CLIMBIN, 'climbin reads'),
                             ('climbparam', CLIMBPARAM, 'climbparam names')):
        d = flowdir(name, text, seed=False)
        gb_run(d, 'run')
        p = repro(d, expect=2)
        check(f'refuse {name}: the task and the climbing path are named',
              f'task {what} ../shared/raw.txt' in p.stderr
              and 'Traceback' not in p.stderr, p.stderr)
        check(f'refuse {name}: nothing made', scratches(d) == [],
              repr(scratches(d)))

    p = repro(det, '-f', 'nosuch.py', expect=2)
    check('refuse: a flow file that is not there is a usage error',
          'no flow file' in p.stderr and scratches(det) == [], p.stderr)

    link = flowdir('link', LINKFLOW, seed=False)
    (link / 'plain').write_text('a file, not a directory\n')
    (link / '.gabbro').mkdir()
    p = repro(link, expect=2)
    check('refuse link: an output reached through a link is refused by the '
          'scratch-side check', 'task under would write plain/x.txt'
          in p.stderr and 'outside the scratch tree' in p.stderr, p.stderr)
    check('refuse link: the scratch tree is removed',
          scratches(link) == [], repr(scratches(link)))

    glob_ = flowdir('glob', GLOBFLOW, seed=False)
    (glob_ / 'parts').mkdir()
    (glob_ / 'parts' / 'a.txt').write_text('a\n')
    gb_run(glob_, 'run')
    p = repro(glob_, expect=2)
    check('refuse glob: a build that reads its own outputs is refused',
          'another graph' in p.stderr and scratches(glob_) == [], p.stderr)

    ## ---- a write no parameter names is caught, not prevented -----------

    leak = flowdir('leak', LEAKFLOW, seed=False)
    gb_run(leak, 'run')
    p = repro(leak, expect=1, untouched=False)
    check('leak: the file written through a link is named',
          'side.log' in p.stderr and 'no output or parameter names'
          in p.stderr, p.stderr)
    check('leak: that file and nothing else moved', p.moved == ['side.log'],
          repr(p.moved))
    r = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)

    ## ---- a filesystem that keeps whole seconds (issue #221) ------------
    ## a gb repro run in the second of gb run, on a filesystem that keeps
    ## whole seconds. the record's files are given a whole second ahead
    ## of the clock, which cache.settled holds unsettled however long gb
    ## repro takes to start (issue #409), and the rerun writes the log in
    ## the log's own second, as such a filesystem gives a write in a
    ## file's second: the log keeps size, time and inode and is told by
    ## its content, the side output's copy keeps all of those and its
    ## bytes, and is told by the time gb repro gave it.
    wd  = flowdir('whole', WHOLEFLOW, seed=False)
    ran = subprocess.run([str(gb), 'run'], cwd=wd, env=env,
                         capture_output=True, text=True)
    sec = time.time_ns() // 10**9 + 60
    for n in ('runs.txt', 'side.txt'):
        if (wd / n).exists():
            os.utime(wd / n, ns=(sec * 10**9, sec * 10**9))
    before = snapshot(wd)
    p      = subprocess.run([str(gb), 'repro'], cwd=wd, env=env,
                            capture_output=True, text=True)
    done   = time.time_ns()
    moved  = changed(before, snapshot(wd))
    r      = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)
    log = (wd / 'runs.txt').read_text().split() if (
        wd / 'runs.txt').exists() else []
    check('whole: gb run exits 0', ran.returncode == 0, ran.stderr.strip())
    check('[control] whole: the time of the record was not settled when gb '
          'repro ended, so neither census could keep it',
          not settled(sec * 10**9, done), f'{sec} at {done}')
    check('[control] whole: the rerun rewrote the log in the second its '
          'record was given', log[2:] == [str(sec)], f'{log} for {sec}')
    when = (wd / 'runs.txt').stat().st_mtime_ns if log else None
    check('[control] whole: the log keeps a whole-second time',
          when is not None and when % 10**9 == 0, str(when))
    check('whole: gb repro exits 1', p.returncode == 1,
          f'exit {p.returncode}: {p.stderr.strip()}')
    check('whole: the log rewritten at its size in its second is named',
          'changed while the rerun ran: runs.txt' in p.stderr, p.stderr)
    check('whole: that file and nothing else moved', moved == ['runs.txt'],
          repr(moved))
    note = [ln for ln in p.stdout.splitlines() if ln.startswith('side outputs:')]
    check('whole: the side output written with its own bytes in its '
          'second is named', len(note) == 1 and 'side.txt' in note[0],
          p.stdout)

    ## ---- a rerun longer than the two seconds (issue #221) --------------
    ## a file whose time a later write could share when the rerun starts
    ## is held by its content before the rerun and after it, however
    ## long the rerun lasts. slow.txt is given a whole second ahead of
    ## the clock, by a margin of three times what gb run took here, so
    ## the census before the rerun cannot keep its time however slowly
    ## gb repro starts on a loaded machine (issue #408), and the rerun
    ## waits until that time has settled, so the census after it can.
    ## the rerun stamps when it began and ended, and the controls hold
    ## the stamps to that time with cache.settled itself. a census that
    ## held slow.txt by its lstat alone after the rerun would compare
    ## its digest with nothing and name it.
    slow  = flowdir('slow', SLOWFLOW, seed=False)
    t0    = time.time_ns()
    ran   = subprocess.run([str(gb), 'run'], cwd=slow, env=env,
                           capture_output=True, text=True)
    ahead = min(30, max(4, -(-3 * (time.time_ns() - t0) // 10**9)))  # [s]
    sec   = (time.time_ns() // 10**9 + ahead) * 10**9
    (slow / 'slow.txt').write_text('wait\n')
    os.utime(slow / 'slow.txt', ns=(sec, sec))
    stamp = work / 'slow.stamp'
    before = snapshot(slow)
    p      = subprocess.run([str(gb), 'repro'], cwd=slow,
                            env=dict(env, GB_TEST_SLOW_STAMP=str(stamp)),
                            capture_output=True, text=True)
    moved  = changed(before, snapshot(slow))
    r      = kept(p.stdout)
    if r is not None:
        shutil.rmtree(r)
    began, ended = ([int(x) for x in stamp.read_text().split()]
                    if stamp.exists() else (None, None))
    check('slow: gb run exits 0', ran.returncode == 0, ran.stderr.strip())
    check('[control] slow: the rerun began while the time of slow.txt was '
          'not settled, so the census before it held the file by its content',
          began is not None and not settled(sec, began),
          f'began {(began - sec) / 1e9:.2f} s after the time slow.txt was '
          f'given' if began else 'no stamp')
    check('[control] slow: the rerun ended once that time had settled, so '
          'the census after it could keep it',
          ended is not None and settled(sec, ended),
          f'ended {(ended - sec) / 1e9:.2f} s after that time' if ended
          else 'no stamp')
    check('slow: gb repro exits 0', p.returncode == 0,
          f'exit {p.returncode}: {p.stderr.strip()}')
    check('slow: a file left alone through a rerun longer than two '
          'seconds is not named',
          'changed while the rerun ran' not in p.stderr, p.stderr)
    check('slow: nothing under the flow directory moved', moved == [],
          repr(moved))

    ## ---- the census holds a link by its target (issue #221) ------------
    ## a link retargeted to a name of the same length keeps its size, and
    ## its inode where the filesystem gives the number back, so while its
    ## time could be shared the census holds it by its target too. where
    ## a new link gets a new inode (APFS, HFS+) no case run through gb
    ## can tell the target was read, so the census is asked directly.
    from gabbro.flow import repro as rp
    cen = work / 'census'
    cen.mkdir()
    sec = time.time_ns() // 10**9 * 10**9
    for name, when in (('fresh', sec), ('old', sec - 10 * 10**9)):
        os.symlink('aaaa', cen / name)
        os.utime(cen / name, ns=(when, when), follow_symlinks=False)
    held = rp._census(str(cen), set())
    check('census: a link whose time a later write could share is held '
          'by its target', held.get(str(cen / 'fresh'), ())[3:] == ('aaaa',),
          repr(held))
    check('[control] census: a link whose time is settled is held by its '
          'lstat alone', held.get(str(cen / 'old'), ())[3:] == (None,),
          repr(held))

    print(f'\nflow_repro: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
