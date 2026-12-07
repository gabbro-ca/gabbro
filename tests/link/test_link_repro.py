#!/usr/bin/env python3
# a rebuild with no source change gives a gb of the same bytes.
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
a rebuild with no source change gives a gb of the same bytes.

Every tool is a name of the one `gb` binary and a task's key carries
the digest of `gb`, so a `gb` with new bytes reruns every tool task of
every finished flow. On macOS the linker writes each object's
modification time into the debug map of a -g link, and an object
compiled again from unchanged source gave a `gb` with other bytes
(#240). The build links with ZERO_AR_DATE=1 in the linker's
environment, which writes zero there instead.

This builds the tools afresh in a scratch build of its own, runs a
three-task flow with them, then compares the digest of `gb` and asks
`gb plan` of the finished flow after: a link again from the same
objects, one launcher object removed and compiled again, one library
object removed and compiled again, and the whole build removed and
made again (`make clean && make`). Each time `gb` keeps its digest and
the plan says `0 of 3 task(s) would run`. macOS only: elsewhere it
skips and says why. Standard library only.

    tests/link/test_link_repro.py --make make --scratch build-make/scratch/linkrepro
    tests/link/test_link_repro.py --system cmake --scratch build/scratch-linkrepro
'''
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
## the linker writes object times in whole seconds
TICK = 1.1                      # [s] wait before an object is made again

## the issue's flow: a pipeline of two tools and two tasks after it
FLOW = '''\
def build(f):
    raw = f.run('raw.rsf', pipeline=[('spike', dict(n1=200, n2=8, k1=50)),
                                     ('bandpass', dict(fhi=20))])
    sm  = f.run('smooth.rsf', inputs=[raw], pipeline=[('smooth', dict(rect1=5))])
    f.run('env.rsf', inputs=[sm], pipeline=[('envelope', {})])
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
        print(f'  FAIL {name}: {detail}')


def digest(path):
    '''
    The sha256 of a file.

    Args:
        path (Path): the file

    Returns:
        (str): the hex digest
    '''
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def clean_env():
    '''
    The environment for a build: no ZERO_AR_DATE of the caller's, so
    the build files alone must set it, and no make flags of an outer
    make, whose job server this process does not pass on.

    Returns:
        (dict): the environment
    '''
    env = dict(os.environ)
    for k in ('ZERO_AR_DATE', 'MAKEFLAGS', 'MFLAGS', 'MAKELEVEL'):
        env.pop(k, None)
    return env


def build_env():
    '''
    The environment for a build: clean_env with the system's
    directories first, so the system's cc and ar build it (an ar of
    another distribution first on PATH has written a broken libgb.a
    on macOS).

    Returns:
        (dict): the environment
    '''
    env = clean_env()
    env['PATH'] = os.pathsep.join(['/usr/bin', '/bin', env.get('PATH', '')])
    return env


class MakeBuild:
    '''the Makefile's build of the tools into a directory of its own.'''

    def __init__(self, make, build, extra):
        self.make  = make
        self.build = build
        self.extra = extra
        self.gb    = build / 'gb'

    def run(self):
        cmd = [self.make, '-C', str(ROOT), f'BUILD={self.build}', '-j4',
               'tools'] + self.extra
        return subprocess.run(cmd, capture_output=True, text=True,
                              env=build_env())

    def launcher_obj(self):
        return self.build / 'src' / 'cli' / 'main.o'

    def library_obj(self):
        return min((self.build / 'src' / 'libgb').glob('*.o'))


class CmakeBuild:
    '''the cmake build of the launcher into a directory of its own.'''

    def __init__(self, cmake, build, extra):
        self.cmake = cmake
        self.build = build
        self.extra = extra
        self.gb    = build / 'src' / 'cli' / 'gb'

    def run(self):
        env = build_env()
        if not (self.build / 'CMakeCache.txt').exists():
            cfg = [self.cmake, '-S', str(ROOT), '-B', str(self.build),
                   '-DCMAKE_BUILD_TYPE=RelWithDebInfo'] + self.extra
            p = subprocess.run(cfg, capture_output=True, text=True, env=env)
            if p.returncode:
                return p
        cmd = [self.cmake, '--build', str(self.build), '--target',
               'gb_launcher', '-j4']
        return subprocess.run(cmd, capture_output=True, text=True, env=env)

    def launcher_obj(self):
        return next(self.build.glob('src/cli/CMakeFiles/gb_launcher.dir/main.c.o'))

    def library_obj(self):
        return min(self.build.glob('src/libgb/CMakeFiles/*.dir/*.c.o'))


class Flow:
    '''the issue's flow in a folder of its own, run with the scratch gb.'''

    def __init__(self, where, gb):
        self.where = where
        self.gb    = gb
        where.mkdir(parents=True)
        (where / 'flow.py').write_text(FLOW)
        self.env = {k: v for k, v in clean_env().items()
                    if k != 'PYTHONPATH'}
        self.env['PATH']        = f'{gb.parent}{os.pathsep}{self.env["PATH"]}'
        self.env['GB_DATAPATH'] = str(where.parent / 'datapath')
        self.env['GB_PYTHONPATH'] = str(ROOT / 'python')

    def verb(self, *argv):
        return subprocess.run([str(self.gb), *argv], cwd=self.where,
                              env=self.env, capture_output=True, text=True)

    def plan_tail(self):
        p = self.verb('plan')
        lines = p.stdout.strip().splitlines()
        return lines[-1] if lines else (p.stderr.strip() or f'exit {p.returncode}')


def build_or_die(b, what):
    '''
    Run the build and stop the test when it fails.

    Args:
        b    (MakeBuild | CmakeBuild): the build
        what (str): which build this is, for the message

    Returns:
        (str): the digest of gb after it
    '''
    p = b.run()
    if p.returncode or not b.gb.exists():
        print(p.stdout[-2000:])
        print(p.stderr[-2000:])
        sys.exit(f'link_repro: the build failed ({what})')
    return digest(b.gb)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--system',  default='make', choices=['make', 'cmake'])
    ap.add_argument('--make',    default='make')
    ap.add_argument('--cmake',   default='cmake')
    ap.add_argument('--scratch', required=True,
                    help='a directory of its own; removed first')
    ap.add_argument('--keep', action='store_true',
                    help='leave the scratch build in place')
    ap.add_argument('extra', nargs='*',
                    help='further make variables or cmake -D options')
    a = ap.parse_args()

    if platform.system() != 'Darwin':
        print('link_repro: skipped: the object times in the debug map '
              'are a macOS linker matter (#240); this is '
              f'{platform.system()}')
        return 0

    scratch = Path(a.scratch).resolve()
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    build = scratch / 'build'
    if a.system == 'make':
        b = MakeBuild(a.make, build, a.extra)
    else:
        b = CmakeBuild(a.cmake, build, a.extra)

    d0   = build_or_die(b, 'the first')
    flow = Flow(scratch / 'proj', b.gb)
    p    = flow.verb('run', '--jobs', '1')
    if p.returncode:
        print(p.stdout[-2000:])
        print(p.stderr[-2000:])
        sys.exit('link_repro: the flow did not run with the first build')
    done = '0 of 3 task(s) would run'
    tail = flow.plan_tail()
    check('the finished flow plans nothing', tail == done, tail)

    def same(what, d):
        check(f'{what}: gb keeps its digest', d == d0,
              f'gb {d[:16]}, was {d0[:16]}')
        tail = flow.plan_tail()
        check(f'{what}: the finished flow plans nothing', tail == done, tail)

    b.gb.unlink()
    same('a link again from the same objects', build_or_die(b, 'relink'))

    for what, obj in (('the launcher', b.launcher_obj()),
                      ('the library',  b.library_obj())):
        time.sleep(TICK)
        obj.unlink()
        same(f'{what} object {obj.name} compiled again',
             build_or_die(b, f'{what} object again'))

    time.sleep(TICK)
    shutil.rmtree(build)
    same('the build removed and made again',
         build_or_die(b, 'the build made again'))

    if not a.keep and not fails:
        shutil.rmtree(scratch, ignore_errors=True)
    if fails:
        print(f'link_repro ({a.system}): {len(fails)} of {checks} checks '
              f'failed; the build is left in {scratch}')
        return 1
    print(f'link_repro ({a.system}): {checks} checks passed, gb {d0[:16]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
