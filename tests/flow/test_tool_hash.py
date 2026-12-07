#!/usr/bin/env python3
# each tool of the core is keyed by its build hash, what it is built from.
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
each tool of the core is keyed by its build hash, what it is built from.

A tool's identity in a task key was the digest of the whole `gb`
binary, so a change to one tool reran every tool task of every flow
(#240). The build now writes a hash per tool (src/toolhash/toolhash.c,
ADR 0076, docs/design/per-tool-hash.md), `--describe` reports it, and
the engine keys the tool by it. This builds the tools from a scratch
copy of the tree and holds, case by case:

1. every tool reports a build hash, no two alike, and the hash is the
   design's digest, recomputed here from the files;
2. an edit to one tool's main.c moves its hash and no other;
3. an edit to a shared file moves every hash, and so does a flag;
4. a rebuild with no change keeps every hash, and so does a build of
   the same tree in another directory;
5. a finished flow reruns only the task of the edited tool and what is
   downstream of it;
6. a python-backed tool's identity moves with its module;
7. a tool that reports no build hash is keyed by its binary's digest,
   never by nothing.

Standard library only; needs make and a C compiler.

    tests/flow/test_tool_hash.py --scratch build-make/scratch/toolhash
'''
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'python'))

from gabbro.flow import Flow, Task, describe               # noqa: E402
from gabbro.flow.cache import Cache                         # noqa: E402

## what the copy of the tree holds: what `make tools` reads
COPY  = ('Makefile', 'meta', 'src', 'tools', 'third_party/pocketfft')
## what toolhash hashes into every tool under the Makefile
SHARED = ('src/libgb', 'src/cli', 'third_party/pocketfft',
          'meta/project.toml', 'Makefile')
ROW   = re.compile(r'\{ "([^"]+)", "([0-9a-f]{32})" \}')
## make 3.81, macOS's, compares file times in whole seconds, so an edit
## in the second of the last build can be missed by any object of the
## tree; each build here waits as long as a person editing would
TICK  = 1.1                     # [s] wait before each build
## the project's name, which leads the digest's text
NAME  = re.search(r'^name\s*=\s*"([^"]+)"',
                  (ROOT / 'meta' / 'project.toml').read_text(), re.M).group(1)

## a flow of three tasks: window and smooth on their own, and one
## downstream of window
FLOW = '''\
def build(f):
    f.run('spk.rsf', pipeline=[('spike', dict(n1=64, n2=4, k1=20))])
    w = f.run('win.rsf', inputs=['spk.rsf'], pipeline=[('window', dict(n1=32))])
    f.run('sm.rsf', inputs=['spk.rsf'], pipeline=[('smooth', dict(rect1=3))])
    f.run('wsm.rsf', inputs=[w], pipeline=[('scale', dict(dscale=2))])
'''

fails  = []
checks = 0


def check(name, ok, detail=''):
    '''
    Count a check and print it when it fails.

    Args:
        name   (str): what was checked
        ok     (bool): whether it held
        detail (str): what was seen, printed on failure

    Returns:
        None
    '''
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {str(detail)[:1500]}')


def build_env():
    '''
    The environment for a build: the system's directories first, so the
    system's cc and ar build it, and no make flags of an outer make.

    Returns:
        (dict): the environment
    '''
    env = {k: v for k, v in os.environ.items()
           if k not in ('MAKEFLAGS', 'MFLAGS', 'MAKELEVEL')}
    env['PATH'] = os.pathsep.join(['/usr/bin', '/bin', env.get('PATH', '')])
    return env


def copy_tree(dst):
    '''
    Copy what `make tools` reads, every file git knows of or would add.

    Args:
        dst (Path): the folder to copy into

    Returns:
        (Path): dst
    '''
    p = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-co',
                        '--exclude-standard', '--', *COPY],
                       capture_output=True, text=True, check=True)
    for rel in p.stdout.splitlines():
        src = ROOT / rel
        if not src.is_file():
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
    return dst


def make(tree, build, *extra):
    '''
    Build the tools of a tree into a folder and read its hash table.

    Args:
        tree  (Path): the copy of the tree
        build (Path): the build folder
        extra (str): further make variables

    Returns:
        (dict): tool name to build hash
    '''
    time.sleep(TICK)
    p = subprocess.run(['make', '-C', str(tree), f'BUILD={build}', '-j8',
                        'tools', *extra], capture_output=True, text=True,
                       env=build_env())
    if p.returncode:
        print(p.stdout[-3000:])
        print(p.stderr[-3000:])
        sys.exit('tool_hash: the build failed')
    table = dict(ROW.findall((build / 'tool_hashes.c').read_text()))
    desc  = json.loads(subprocess.run([str(build / 'gbwindow'), '--describe'],
                                      capture_output=True, text=True).stdout)
    check(f'the gb of {build.name} links the table it wrote',
          desc.get('build_hash') == table.get('window'),
          f'{desc.get("build_hash")} vs {table.get("window")}')
    return table


def sha(data):
    return hashlib.sha256(data).hexdigest()


def files_under(tree, rel, only_h=False):
    '''every file toolhash takes from rel: dot names and tests folders
    skipped, as src/toolhash/toolhash.c skips them.'''
    top = tree / rel
    if top.is_file():
        return [rel]
    out = []
    for dirpath, dirs, names in os.walk(top):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'tests']
        for n in names:
            if n.startswith('.') or (only_h and not n.endswith('.h')):
                continue
            out.append(str(Path(dirpath, n).relative_to(tree)))
    return out


def expected_hash(tree, build, name):
    '''
    A tool's build hash as the design states it, computed here.

    Args:
        tree  (Path): the copy of the tree
        build (Path): its build folder, which holds toolhash.cfg
        name  (str): the tool

    Returns:
        (str): 32 hex digits
    '''
    paths = set()
    for rel in SHARED:
        paths.update(files_under(tree, rel))
    for d in sorted((tree / 'tools').iterdir()):
        if d.is_dir() and not d.name.startswith('.'):
            paths.update(files_under(tree, f'tools/{d.name}', only_h=True))
    paths.update(files_under(tree, f'tools/{name}'))
    text = f'{NAME}.toolhash/1\n'
    text += f'config {sha((build / "toolhash.cfg").read_bytes())}\n'
    for rel in sorted(paths):
        text += f'{rel} {sha((tree / rel).read_bytes())}\n'
    text += f'tool {name}\n'
    return sha(text.encode())[:32]


def moved(a, b):
    return sorted(k for k in a if a[k] != b.get(k))


def append(path, text):
    path.write_text(path.read_text() + text)


class Proj:
    '''the flow above in a folder of its own, run with a build's gb.'''

    def __init__(self, where, build):
        self.where = where
        where.mkdir(parents=True)
        (where / 'flow.py').write_text(FLOW)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ('PYTHONPATH', 'MAKEFLAGS')}
        self.env['PATH']          = f'{build}{os.pathsep}{self.env["PATH"]}'
        self.env['GB_DATAPATH']   = str(where.parent / 'datapath')
        self.env['GB_PYTHONPATH'] = str(ROOT / 'python')
        self.gb = build / 'gb'

    def verb(self, *argv):
        return subprocess.run([str(self.gb), *argv], cwd=self.where,
                              env=self.env, capture_output=True, text=True)

    def plan(self):
        '''the names of the tasks that would run, and the plan's text.'''
        out = self.verb('plan').stdout
        runs = {ln.split()[1] for ln in out.splitlines()
                if ln.startswith('run ')}
        return runs, out


def fallback_checks(work, build):
    '''a tool with no build_hash in its --describe is keyed by its
    binary's digest; with one, by build-<hash>.'''
    stub = work / 'gbstubtool'
    stub.write_text('#!/bin/sh\necho \'{"schema":"gabbro.tool/1",'
                    '"name":"stubtool","version":"9.9","params":[]}\'\n')
    stub.chmod(0o755)
    info  = describe(stub)
    cache = Cache(str(work / '.fallback'))
    ident = info.identity_hash(cache)
    check('7. a tool with no build hash reports none', info.build_hash is None,
          info.build_hash)
    check('7. it is keyed by its binary digest, not by nothing',
          ident is not None and ident == cache.content_hash(str(stub)),
          ident)
    info = describe(build / 'gbwindow')
    check('7. a core tool is keyed by its build hash',
          info.identity_hash(cache) == f'build-{info.build_hash}',
          info.identity_hash(cache))


def seam_checks(work, build):
    '''a python-backed tool keeps the package digest beside its build
    hash, and an edit to its module rebuilds what it wrote.'''
    seam = work / 'seam'
    seam.mkdir()
    (seam / 'in.rsf@').write_bytes(bytes(24))
    (seam / 'in.rsf').write_text(
        'n1=3\nd1=0.004\no1=0\nn2=2\nd2=1\no2=0\n'
        'esize=4\ndata_format="native_float"\nin="in.rsf@"\n')
    pkg = work / 'pkg'
    shutil.copytree(ROOT / 'python', pkg,
                    ignore=shutil.ignore_patterns('__pycache__'))
    env = dict(os.environ, GB_PYTHONPATH=str(pkg))

    def flow():
        f = Flow(workdir=seam / '.gb', env=env)
        f.tool(describe(build / 'gbconvert'))
        f.add(Task(name='su', tool='convert', inputs=[str(seam / 'in.rsf')],
                   output=str(seam / 'out.su'),
                   params={'from': 'rsf', 'to': 'su'}))
        return f

    def ident_of(f):
        task = next(t for t in f.tasks if t.name == 'su')
        return f._parts(task, 'stat')['tool']['binary']

    ident = ident_of(flow())
    check('6. a python-backed tool is keyed by build hash and package',
          ident.startswith('build-') and '+py-' in ident, ident)
    mod = pkg / 'gabbro' / 'io' / 'convert.py'
    append(mod, '\n## an edit\n')
    after = ident_of(flow())
    check('6. an edit to its module moves its identity',
          after != ident and after.split('+')[0] == ident.split('+')[0],
          f'{ident} -> {after}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--scratch', required=True,
                    help='a directory of its own; removed first')
    ap.add_argument('--keep', action='store_true',
                    help='leave the scratch trees in place')
    a = ap.parse_args()

    scratch = Path(a.scratch).resolve()
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    tree  = copy_tree(scratch / 'tree')
    build = tree / 'build-make'

    ## 1. distinct, and the design's digest
    base = make(tree, build)
    names = sorted(p.parent.name for p in (tree / 'tools').glob('*/tool.toml'))
    check('1. every tool has a build hash', sorted(base) == names,
          sorted(set(names) ^ set(base)))
    check('1. no two tools share one', len(set(base.values())) == len(base),
          len(set(base.values())))
    desc = json.loads(subprocess.run([str(build / 'gbwindow'), '--describe'],
                                     capture_output=True, text=True).stdout)
    check('1. --describe reports the table\'s hash',
          desc.get('build_hash') == base['window'], desc.get('build_hash'))
    for name in ('window', 'eikonal', 'grey'):
        want = expected_hash(tree, build, name)
        check(f'1. {name}\'s hash is the design\'s digest',
              base.get(name) == want, f'{base.get(name)} vs {want}')

    ## 4. no change: an object again, the build again, another directory
    proj = Proj(scratch / 'proj', build)
    p = proj.verb('run', '--jobs', '1')
    check('5. the flow runs', p.returncode == 0, p.stderr)
    runs, out = proj.plan()
    check('5. the finished flow plans nothing', runs == set(), out)
    (build / 'tools' / 'window' / 'main.o').unlink()
    again = make(tree, build)
    check('4. an object compiled again keeps every hash', again == base,
          moved(base, again))
    other = copy_tree(scratch / 'elsewhere' / 'tree')
    there = make(other, other / 'build-make')
    check('4. the tree built in another directory keeps every hash',
          there == base, moved(base, there))
    shutil.rmtree(scratch / 'elsewhere')

    ## 2. one tool's edit, and 5. what the flow then reruns
    win = tree / 'tools' / 'window' / 'main.c'
    keep = win.read_text()
    append(win, '\n/* an edit */\n')
    edit = make(tree, build)
    check('2. an edit to window moves window\'s hash alone',
          moved(base, edit) == ['window'], moved(base, edit))
    runs, out = proj.plan()
    check('5. the flow reruns the window task and its downstream only',
          runs == {'win', 'wsm'}, out)
    check('5. the reason is the tool', 'tool changed' in out, out)
    print('the plan after an edit to tools/window/main.c:')
    print('\n'.join('    ' + ln for ln in out.strip().splitlines()))
    p = proj.verb('run', '--jobs', '1')
    runs, out = proj.plan()
    check('5. run again, the flow is up to date', runs == set(), out)
    win.write_text(keep)
    back = make(tree, build)
    check('4. the edit undone gives the first hashes', back == base,
          moved(base, back))
    p = proj.verb('run', '--jobs', '1')

    ## 3. a shared edit, and a flag
    for rel in ('src/libgb/dict.c', 'src/cli/gbutil.c'):
        f = tree / rel
        keep = f.read_text()
        append(f, '\n/* an edit */\n')
        edit = make(tree, build)
        check(f'3. an edit to {rel} moves every hash',
              len(moved(base, edit)) == len(base),
              f'{len(moved(base, edit))} of {len(base)}')
        runs, out = proj.plan()
        check(f'5. after an edit to {rel} the flow reruns every task',
              runs == {'spk', 'win', 'sm', 'wsm'}, out)
        f.write_text(keep)
    make(tree, build)
    flag = make(tree, tree / 'build-flag', 'CFLAGS=-DGB_TOOLHASH_PROBE=1')
    check('3. another flag moves every hash',
          len(moved(base, flag)) == len(base),
          f'{len(moved(base, flag))} of {len(base)}')
    werr = make(tree, tree / 'build-werror', 'WERROR=1')
    check('3. WERROR=1, which changes no code, keeps every hash',
          werr == base, moved(base, werr))

    work = Path(tempfile.mkdtemp(prefix='gb-toolhash-', dir=scratch))
    seam_checks(work, build)
    fallback_checks(work, build)

    if not a.keep and not fails:
        shutil.rmtree(scratch, ignore_errors=True)
    if fails:
        print(f'tool_hash: {len(fails)} of {checks} checks failed; the '
              f'trees are left in {scratch}')
        return 1
    print(f'tool_hash: {checks} checks passed ({len(base)} tools)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
