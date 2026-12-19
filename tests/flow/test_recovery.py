#!/usr/bin/env python3
# the recovery kit, driven through the built gb binary: gb orphans and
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
the recovery kit, driven through the built gb binary: gb orphans and
gb lineage (ADR 0013, docs/getting-started.md "four-point practice").

Neither verb needs a flow file. gb orphans walks GB_DATAPATH, inverts
every mirrored binary to the header it belongs to, and says which are
stale: orphan (header gone), detached (header now names another
binary), plus what is under the root and should not be (a header:
misplaced; anything else: foreign), and what is in use at the wrong
mirror path (renamed: a header beside the inverted path names the
binary). --remove lists the stale ones no header under the working
tree or a --read DIR names, and --remove --yes deletes those and only
those. gb
lineage draws the ancestry of one file from its
provenance sidecars, falling back to the header's history line, with
the same renderers gb plan uses.

    tests/flow/test_recovery.py --build build-make
'''
import argparse
import atexit
import json
import os
import pwd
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
        print(f'recovery: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## the mirror root for this run; every named output's binary lands here
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

## the package itself, for the mirror's rule; the tools are run by path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'python'))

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


## the same chain with its outputs in a subdirectory of the flow.
SUBFLOW = FLOWFILE.replace("output='ints.rsf'", "output='sub/ints.rsf'") \
                  .replace("inputs=['ints.rsf']", "inputs=['sub/ints.rsf']") \
                  .replace("output='copy.rsf'", "output='sub/copy.rsf'")


## the mirror's rule with a home the test sets (ADR 0013 and its
## amendments of 2026-12-02 and 2026-12-03, issue #174): home,
## directory, the binary of a.rsf under the root /dp.
## src/libgb/tests/test_file.c holds the C writer to this same table, so
## C and python give one answer. a home of / holds only / itself, since
## a directory under the home has a slash after it; a home of '' stands
## for none.
MIRROR_ROWS = [
    ('/home/u',   '/home/u',          '/dp/myhome/a.rsf@'),
    ('/home/u',   '/home/u/x',        '/dp/myhome/x/a.rsf@'),
    ('/home/u',   '/home/u/myhome/x', '/dp/myhome/myhome/x/a.rsf@'),
    ('/home/u',   '/myhome',          '/dp/myhome_/a.rsf@'),
    ('/home/u',   '/myhome/x',        '/dp/myhome_/x/a.rsf@'),
    ('/home/u',   '/myhome_/x',       '/dp/myhome__/x/a.rsf@'),
    ('/home/u',   '/myhome__',        '/dp/myhome___/a.rsf@'),
    ('/home/u',   '/myhomework/x',    '/dp/myhomework/x/a.rsf@'),
    ('/home/u',   '/myhome_x/y',      '/dp/myhome_x/y/a.rsf@'),
    ('/home/u',   '/data/myhome/x',   '/dp/data/myhome/x/a.rsf@'),
    ('/home/u',   '/home/u2/x',       '/dp/home/u2/x/a.rsf@'),
    ('/home/u',   '/',                '/dp/a.rsf@'),
    ('/myhome/u', '/myhome/u/x',      '/dp/myhome/x/a.rsf@'),
    ('/myhome/u', '/myhome/v',        '/dp/myhome_/v/a.rsf@'),
    ('/myhome/u', '/myhome',          '/dp/myhome_/a.rsf@'),
    ('/',         '/',                '/dp/myhome/a.rsf@'),
    ('/',         '/x',               '/dp/x/a.rsf@'),
    ('/',         '/myhome',          '/dp/myhome_/a.rsf@'),
    ('/',         '/myhome/x',        '/dp/myhome_/x/a.rsf@'),
    ('',          '/home/u/x',        '/dp/home/u/x/a.rsf@'),
    ('',          '/myhome/x',        '/dp/myhome_/x/a.rsf@'),
]


def mirror_rule(work):
    '''the python writer's mirror against the table, with a home the
    test sets: every row where the table says, no two directories
    under one home in one place, and invert giving each header back;
    then mirror and invert themselves on $HOME/x/a.rsf and a real
    top-level /myhome/x/a.rsf, which shared <root>/myhome/x before
    the amendment. no /myhome is made: a path is resolved, not
    created, and only the root is written.'''
    from gabbro import datapath
    keep = datapath.home
    root = (work / 'mirror_rule' / 'dp')
    root.mkdir(parents=True)
    root = root.resolve()
    try:
        got = []
        for hm, d, want in MIRROR_ROWS:
            rel = datapath.place(Path(d), Path(hm) if hm else None)
            got.append(str(Path('/dp') / rel / 'a.rsf@'))
            check(f'mirror of {d} under the home {hm or "(none)"}',
                  got[-1] == want, f'{got[-1]}, want {want}')
            datapath.home = (lambda hm=hm: Path(hm)) if hm else (lambda: Path('/no/home'))
            back = datapath.invert(root / rel / 'a.rsf@', root)
            check(f'invert gives {d}/a.rsf back under the home {hm or "(none)"}',
                  back == Path(d) / 'a.rsf', f'{back}')
        same = [(MIRROR_ROWS[i][1], MIRROR_ROWS[j][1], got[i])
                for i in range(len(got)) for j in range(i + 1, len(got))
                if MIRROR_ROWS[i][0] == MIRROR_ROWS[j][0] and got[i] == got[j]]
        check('no two directories under one home share a place', not same,
              repr(same))

        hm = (work / 'mirror_rule' / 'home')
        (hm / 'x').mkdir(parents=True)
        hm = hm.resolve()
        datapath.home = lambda: hm
        inside,  _ = datapath.mirror(hm / 'x' / 'a.rsf', root)
        outside, _ = datapath.mirror(Path('/myhome/x/a.rsf'), root)
        check('$HOME/x/a.rsf and /myhome/x/a.rsf have two binaries',
              inside != outside, f'{inside}, {outside}')
        check('and invert gives each its own header',
              datapath.invert(inside, root) == hm / 'x' / 'a.rsf'
              and datapath.invert(outside, root) == Path('/myhome/x/a.rsf'),
              f'{datapath.invert(inside, root)}, {datapath.invert(outside, root)}')
    finally:
        datapath.home = keep


## a sitecustomize for the python gb starts: with RECOVERY_PASSWD set,
## pwd.getpwuid finds no entry ('none') or one whose home is what
## follows 'home:', the empty string included, so gb orphans runs as a
## user the machine has no entry for and no uid is changed.
PASSWD_SITE = '''\
import os
import pwd

PW = os.environ.get('RECOVERY_PASSWD')
if PW is not None:
    def getpwuid(uid):
        if not PW.startswith('home:'):
            raise KeyError(f'getpwuid(): uid not found: {uid}')
        return pwd.struct_passwd(('u', '*', uid, 0, '', PW[5:], '/bin/sh'))
    pwd.getpwuid = getpwuid
'''


## a sitecustomize for the python gb starts: with RECOVERY_RACE set,
## every binary under the mirror is unlinked once gb orphans has read
## the headers, as a second gb orphans or a gb clean between the scan
## and the unlink would (issue #436).
RACE_SITE = '''\
import os
from pathlib import Path

if os.environ.get('RECOVERY_RACE'):
    from gabbro import datapath
    real = datapath.named_binaries
    def named_binaries(top='.'):
        got = real(top)
        for b in Path(os.environ['GB_DATAPATH']).rglob('*.rsf@'):
            b.unlink()
        return got
    datapath.named_binaries = named_binaries
'''


def passwd(hm):
    '''a pwd.getpwuid that finds no entry when hm is None, else one
    whose home is hm as given, the empty string included.'''
    def getpwuid(uid):
        if hm is None:
            raise KeyError(f'getpwuid(): uid not found: {uid}')
        return pwd.struct_passwd(('u', '*', uid, 0, '', str(hm), '/bin/sh'))
    return getpwuid


def home_lookup(work, gb, env):
    '''home() itself, the step that turns the passwd entry into the
    home the rule takes, asked as the C writer asks it
    (src/libgb/file.c, plan_mirror; issue #219): no entry, an empty
    home and a home realpath cannot resolve are no home, so a split
    write goes to the directory's absolute path under the root, where
    C puts it, and does not end in a KeyError or take the working
    directory for the home. a binary under <root>/myhome then reads
    back to no header: invert refuses it, and gb orphans reports it
    unreadable, never stale, so --remove --yes keeps it. the entry is
    replaced in this process and in the python gb orphans starts.'''
    from gabbro import datapath
    keep = pwd.getpwuid
    here = os.getcwd()
    base = work / 'home_lookup'
    (base / 'home' / 'x').mkdir(parents=True)
    (base / 'link').symlink_to(base / 'home')
    (base / 'dp').mkdir()
    (base / 'cwd').mkdir()
    real  = (base / 'home').resolve()
    hroot = (base / 'dp').resolve()
    mine  = hroot / 'myhome' / 'x' / 'a.rsf@'
    flat  = Path(f'{hroot}{real}') / 'x' / 'a.rsf@'

    def ask(fn, *argv):
        '''what fn returns, or the exception it raises.'''
        try:
            return fn(*argv)
        except Exception as e:
            return e

    try:
        pwd.getpwuid = passwd(base / 'link')
        got = ask(datapath.home)
        check('[control] home() is the passwd entry\'s home, resolved',
              got == real, f'{got!r}, want {real}')
        for label, hm in (('no passwd entry', None), ('an empty home', ''),
                          ('a home that does not resolve', base / 'absent')):
            pwd.getpwuid = passwd(hm)
            got = ask(datapath.home)
            check(f'{label} is no home', got is None, f'{got!r}')

        ## a split write asked in the header's own directory, which an
        ## empty home was taken for
        os.chdir(real / 'x')
        for tag, label, hm, want in (('[control] ', 'a home', base / 'link', mine),
                                     ('', 'no passwd entry', None, flat),
                                     ('', 'an empty home', '', flat)):
            pwd.getpwuid = passwd(hm)
            got = ask(datapath.mirror, Path('a.rsf'), hroot)
            got = got[0] if isinstance(got, tuple) else got
            check(f'{tag}with {label} the binary of a.rsf goes where C puts it',
                  got == want, f'{got!r}, want {want}')
        os.chdir(here)

        mine.write_bytes(bytes(16))
        pwd.getpwuid = passwd(base / 'link')
        got = ask(datapath.invert, mine, hroot)
        check('[control] with a home a binary under myhome reads back to '
              'its header', got == real / 'x' / 'a.rsf', f'{got!r}')
        pwd.getpwuid = passwd(None)
        got = ask(datapath.invert, mine, hroot)
        check('with no home invert refuses a binary under myhome with a '
              'ValueError, which gb repro passes over',
              isinstance(got, ValueError), f'{got!r}')
    finally:
        pwd.getpwuid = keep
        os.chdir(here)

    ## gb orphans from a directory with no header in it, where an
    ## orphan goes with --remove --yes: the [control], with a home,
    ## lists the same binary to go.
    (base / 'site').mkdir()
    (base / 'site' / 'sitecustomize.py').write_text(PASSWD_SITE)

    def orphans(pw, *argv):
        e = dict(env, PYTHONPATH=str(base / 'site'), RECOVERY_PASSWD=pw)
        return subprocess.run([str(gb), 'orphans', '--root', str(hroot), *argv],
                              cwd=base / 'cwd', env=e, capture_output=True,
                              text=True)

    p = orphans(f'home:{base / "link"}', '--remove')
    check('[control] with a home gb orphans --remove lists the binary under '
          'myhome to go, its header gone',
          p.returncode == 0 and 'would go' in p.stdout and str(mine) in p.stdout
          and str(real / 'x' / 'a.rsf') in p.stdout, p.stdout + p.stderr)
    for label, pw in (('no passwd entry', 'none'), ('an empty home', 'home:'),
                      ('a home that does not resolve',
                       f'home:{base / "absent"}')):
        mine.write_bytes(bytes(16))
        p    = orphans(pw)
        line = next((l for l in p.stdout.splitlines() if str(mine) in l), '')
        check(f'with {label} gb orphans reports the binary under myhome '
              f'unreadable, not stale, without a traceback',
              p.returncode == 0 and 'Traceback' not in p.stderr
              and line.startswith('unreadable') and '0 stale' in p.stdout,
              p.stdout + p.stderr)
        p = orphans(pw, '--json')
        try:
            rows = json.loads(p.stdout)
        except ValueError:
            rows = []
        check(f'with {label} gb orphans --json gives it no header',
              [(r['binary'], r['header'], r['status']) for r in rows]
              == [(str(mine), None, 'unreadable')], p.stdout + p.stderr)
        p = orphans(pw, '--remove', '--yes')
        check(f'with {label} gb orphans --remove --yes keeps it',
              p.returncode == 0 and 'removed 0 stale' in p.stdout
              and mine.exists(), p.stdout + p.stderr)


def seed_rsf(path):
    '''a 3x2 float file of the values 1..6, no writer involved.'''
    Path(f'{path}@').write_bytes(struct.pack('<6f', *range(1, 7)))
    Path(path).write_text(
        'n1=3\nd1=0.5\no1=-1\nn2=2\nd2=2\no2=0\n'
        f'esize=4\ndata_format="native_float"\nin="{Path(path).name}@"\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    args = ap.parse_args()
    auto = args.workdir is None
    if auto:
        args.workdir = tempfile.mkdtemp(prefix='gb-flowrecover-')
        atexit.register(tidy, args.workdir)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'recovery: keeps the datapath {GB_DATAPATH_DIR}')

    build = Path(args.build).absolute()
    gb    = build / 'gb'
    if not gb.exists():
        print(f'no gb in {build}; run make first', file=sys.stderr)
        return 77

    work = Path(args.workdir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    root = Path(GB_DATAPATH_DIR).resolve()

    mirror_rule(work)

    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    env['GB_TEST_BUILD'] = str(build)
    env['GB_DATAPATH']   = GB_DATAPATH_DIR

    home_lookup(work, gb, env)

    def run(*argv, expect=0, cwd=work, env=env):
        p = subprocess.run([str(gb), *argv], cwd=cwd, env=env,
                           capture_output=True, text=True)
        check(f'gb {" ".join(argv)} exits {expect}', p.returncode == expect,
              f'exit {p.returncode}: {p.stderr.strip() or p.stdout.strip()}')
        return p

    def tool(name, *argv, out=None, cwd=work):
        '''a tool by hand; out= is a shell redirect, which the layout
        rule treats as a named output.'''
        with (open(out, 'wb') if out else open(os.devnull, 'wb')) as fh:
            p = subprocess.run([str(build / f'gb{name}'), *argv], cwd=cwd,
                               env=env, stdout=fh, stderr=subprocess.PIPE,
                               text=False)
        check(f'gb{name} {" ".join(argv)} exits 0', p.returncode == 0,
              p.stderr.decode().strip())
        return p

    def binaries():
        return sorted(p for p in root.rglob('*') if p.is_file())

    ## ---- gb orphans -----------------------------------------------------

    ## a named output puts its binary at the mirror of the header's
    ## own directory, under the home or not (ADR 0013; ci's temp root
    ## is under the home on a self-hosted runner, #207); the walk finds
    ## it and says it is in place.
    from gabbro import datapath
    spikes = work / 'spikes.rsf'
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=spikes)
    mirrored = binaries()
    want     = root / datapath.place(work.resolve(), datapath.home()) / 'spikes.rsf@'
    check('the binary landed under the root', len(mirrored) == 1,
          repr(mirrored))
    check('the mirror is the header\'s own path',
          mirrored and mirrored[0] == want, f'{mirrored}, want {want}')
    p = run('orphans')
    check('orphans: one in place, none stale',
          '1 binaries in place, 0 stale' in p.stdout, p.stdout)
    p = run('orphans', '--json')
    rows = json.loads(p.stdout)
    check('orphans --json inverts the binary to the header',
          len(rows) == 1 and rows[0]['status'] == 'ok'
          and Path(rows[0]['header']).resolve() == spikes.resolve(),
          p.stdout)

    ## the header goes: the binary is an orphan, named with its size
    ## and the header it belonged to; --remove lists it, and --remove
    ## --yes takes it and only it (review 2026-09-26, E14).
    spikes.unlink()
    p = run('orphans')
    check('a binary whose header is gone is an orphan',
          'orphan' in p.stdout and 'header gone' in p.stdout
          and str(spikes.resolve()) in p.stdout and '1 stale' in p.stdout,
          p.stdout)
    check('orphans says how to remove', '--remove' in p.stdout, p.stdout)
    check('orphans without --remove removes nothing', len(binaries()) == 1)
    p = run('orphans', '--remove')
    check('orphans --remove without --yes is a dry run naming what '
          'would go', 'would go' in p.stdout and str(mirrored[0]) in p.stdout
          and '--yes' in p.stdout and len(binaries()) == 1, p.stdout)
    run('orphans', '--yes', expect=2)
    check('--yes alone removes nothing', len(binaries()) == 1)
    p = run('orphans', '--remove', '--yes')
    check('orphans --remove --yes takes the orphan',
          'removed 1 stale' in p.stdout and not binaries(), p.stdout)

    ## a split header moved to another directory keeps its absolute
    ## in= and reads its binary, which the mirror calls an orphan: the
    ## index of every header under the working tree names it, so
    ## --remove --yes keeps it (review 2026-09-26, E14), in a
    ## dot-directory too.
    (work / 'a').mkdir()
    (work / 'b' / '.deep').mkdir(parents=True)
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'a' / 'x.rsf')
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'a' / 'y.rsf')
    (work / 'a' / 'x.rsf').rename(work / 'b' / 'x.rsf')
    (work / 'a' / 'y.rsf').rename(work / 'b' / '.deep' / 'y.rsf')
    p = run('orphans')
    check('the mirror alone calls a moved header\'s binary an orphan',
          '2 stale' in p.stdout, p.stdout)
    p = run('orphans', '--remove', '--yes')
    check('--remove --yes keeps a binary a moved header names',
          'removed 0 stale' in p.stdout and len(binaries()) == 2
          and p.stdout.count('named by') == 2
          and str((work / 'b' / 'x.rsf').resolve()) in p.stdout, p.stdout)
    for hdr in (work / 'b' / 'x.rsf', work / 'b' / '.deep' / 'y.rsf'):
        p = run('attr', str(hdr))
        check(f'the moved header {hdr.name} still reads its binary',
              p.returncode == 0, p.stderr)
    shutil.rmtree(work / 'a')
    shutil.rmtree(work / 'b')
    p = run('orphans', '--remove', '--yes')
    check('with the moved headers gone their binaries go',
          'removed 2 stale' in p.stdout and not binaries(), p.stdout)

    ## a whole project moved (mv proj proj_moved), and gb orphans
    ## --remove run from a sibling directory: no header of the moved
    ## project is under the directory read, so the mirror's orphans
    ## are all listed to go. the listing names the directory it read
    ## and says that a header moved outside it still needs its
    ## binary, at the end of the dry run and before the first removal
    ## under --yes; --read DIR, once per directory, has a moved
    ## project read as well, and its binaries are kept. nothing is
    ## refused: a project no --read names still loses its binaries
    ## to --yes (issue #239, ADR 0013 amended 2026-12-05).
    side = work / 'side'
    side.mkdir()
    for name in ('proj', 'more'):
        (work / name / 'sub').mkdir(parents=True)
        tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / name / 'shot.rsf')
        tool('spike', 'n1=8', 'n2=2', 'k1=4',
             out=work / name / 'sub' / 'cmp.rsf')
        (work / name).rename(work / f'{name}_moved')
    proj = (work / 'proj_moved').resolve()
    more = (work / 'more_moved').resolve()
    held = binaries()
    warn = 'still needs its binary'
    p    = run('orphans', '--remove', cwd=side)
    said = next((l for l in p.stdout.splitlines() if warn in l), '')
    check('[control] from a sibling directory every binary of a moved '
          'project is listed to go',
          p.stdout.count('would go') == 4 and len(held) == 4, p.stdout)
    check('the dry run there names the directory it read',
          f'header(s) under {side.resolve()} for their in=' in p.stdout,
          p.stdout)
    check('the dry run there says a header moved outside the directory '
          'read still needs its binary, and names --read DIR',
          str(side.resolve()) in said and '--read DIR' in said, p.stdout)
    check('the dry run says so after the last binary it lists and removes '
          'nothing', warn in p.stdout and 'would go' not in
          p.stdout[p.stdout.index(warn):] and binaries() == held, p.stdout)
    p    = run('orphans', '--remove', '--read', str(proj), cwd=side)
    said = next((l for l in p.stdout.splitlines() if warn in l), '')
    check('--remove --read DIR reads the moved project too and keeps its '
          'binaries',
          f'header(s) under {proj} for their in=' in p.stdout
          and p.stdout.count('named by') == 2
          and str(proj / 'sub' / 'cmp.rsf') in p.stdout, p.stdout)
    check('the project no --read names is still listed, with both '
          'directories read named in the warning',
          p.stdout.count('would go') == 2 and str(side.resolve()) in said
          and str(proj) in said, p.stdout)
    p = run('orphans', '--remove', '--read', str(proj),
            '--read', '../more_moved', cwd=side)
    check('--read is given once per directory, relative or absolute: with '
          'both moved projects named nothing is listed to go',
          'would go' not in p.stdout and p.stdout.count('named by') == 4
          and f'header(s) under {more} for their in=' in p.stdout
          and '0 stale binaries would be removed' in p.stdout, p.stdout)
    check('a listing with nothing to go carries no warning',
          warn not in p.stdout, p.stdout)
    p = run('orphans', '--remove', '--yes', '--read', str(proj),
            '--read', str(more), cwd=side)
    check('--remove --yes with both named removes nothing',
          'removed 0 stale' in p.stdout and binaries() == held, p.stdout)
    for hdr in (proj / 'shot.rsf', more / 'sub' / 'cmp.rsf'):
        p = run('attr', str(hdr))
        check(f'{hdr.parent.name}/{hdr.name} of a moved project still '
              f'reads its binary', p.returncode == 0, p.stderr)
    p = run('orphans', '--read', str(proj), expect=2, cwd=side)
    check('--read without --remove is refused in a sentence',
          'give both' in p.stderr and 'Traceback' not in p.stderr, p.stderr)
    p = run('orphans', '--remove', '--yes', '--read', str(work / 'absent'),
            expect=2, cwd=side)
    check('a --read that is not a directory is refused before anything is '
          'removed', 'not a directory' in p.stderr and binaries() == held,
          p.stderr)
    p    = run('orphans', '--remove', '--yes', '--read', str(proj), cwd=side)
    mdir = root / datapath.place(work.resolve() / 'proj', datapath.home())
    left = [b for b in binaries() if mdir in b.parents]
    check('--remove --yes says the same before its first removal',
          warn in p.stdout and '\nremoved ' in p.stdout
          and p.stdout.index(warn) < p.stdout.index('\nremoved '), p.stdout)
    check('--remove --yes keeps the binaries of the project --read names '
          'and takes those of the one it does not',
          'removed 2 stale' in p.stdout and len(left) == 2
          and binaries() == left, p.stdout)
    for d in (proj, more, side):
        shutil.rmtree(d)
    run('orphans', '--remove', '--yes')
    check('the moved projects are cleared away', not binaries(),
          repr(binaries()))

    ## --remove with --json (issue #421) does what --remove does and
    ## says it: stdout is one json list whose records carry the four
    ## keys of --json and an action, would go in the dry run and
    ## removed under --yes, kept for a binary in place and for one a
    ## header under a directory read names; a removal that fails is
    ## failed with its reason. the totals, the directories read and
    ## the warning go to stderr. --json alone is as it was [control].
    jside = work / 'jside'
    jside.mkdir()
    (work / 'jproj').mkdir()
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'jproj' / 'shot.rsf')
    (work / 'jproj').rename(work / 'jproj_moved')
    jproj = (work / 'jproj_moved').resolve()
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'jgone.rsf')
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'jstay.rsf')
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'jlive.rsf')
    (work / 'jgone.rsf').unlink()
    (work / 'jstay.rsf').unlink()
    mdir  = root / datapath.place(work.resolve(), datapath.home())
    jgone = mdir / 'jgone.rsf@'
    jstay = mdir / 'jstay.rsf@'
    jlive = mdir / 'jlive.rsf@'
    jshot = mdir / 'jproj' / 'shot.rsf@'
    held  = binaries()
    keys  = {'binary', 'header', 'status', 'bytes'}

    def listed(p):
        '''stdout as records by binary, or nothing if it is not one
        json list.'''
        try:
            return {Path(r['binary']): r for r in json.loads(p.stdout)}
        except (ValueError, TypeError, KeyError):
            return {}

    def acts(recs):
        return {b.name: r.get('action') for b, r in recs.items()}

    p    = run('orphans', '--remove', '--json', '--read', str(jproj),
               cwd=jside)
    recs = listed(p)
    check('--remove --json is a dry run whose records say what would go '
          'and what is kept, in place or named under a --read DIR',
          acts(recs) == {'jgone.rsf@': 'would go', 'jstay.rsf@': 'would go',
                         'jlive.rsf@': 'kept', 'shot.rsf@': 'kept'}
          and set(recs) == {jgone, jstay, jlive, jshot}, p.stdout)
    check('its records keep the four keys of --json and add the action',
          bool(recs) and all(set(r) == keys | {'action'}
                             for r in recs.values())
          and recs.get(jshot, {}).get('status') == 'orphan'
          and recs.get(jlive, {}).get('status') == 'ok', p.stdout)
    check('the dry run removes nothing and says the rest on stderr: the '
          'directories read, the warning, the total',
          binaries() == held
          and f'header(s) under {jproj} for their in=' in p.stderr
          and warn in p.stderr
          and '2 stale binaries would be removed' in p.stderr, p.stderr)

    ## a removal that fails: the directory of the mirror cannot be
    ## written, so nothing in it can go, and the exit is 1 (issue
    ## #436). a root user's unlink ignores the mode, and the check
    ## then says it is skipped.
    if os.geteuid() == 0:
        print('recovery: skips the failed removal of --remove --json as '
              'root, whose unlink ignores a read-only directory')
    else:
        mdir.chmod(0o555)
        try:
            p = run('orphans', '--remove', '--yes', '--json', '--read',
                    str(jproj), expect=1, cwd=jside)
        finally:
            mdir.chmod(0o755)
        recs = listed(p)
        check('a removal that fails is failed in its record, with the '
              'reason, and the binary remains',
              acts(recs).get('jgone.rsf@') == 'failed'
              and bool(recs.get(jgone, {}).get('reason'))
              and set(recs.get(jgone, {})) == keys | {'action', 'reason'}
              and 'cannot remove' in p.stderr and binaries() == held,
              p.stdout + p.stderr)
        check('the last line, on stderr, counts the removals that failed',
              p.stderr.rstrip().splitlines()[-1:]
              == ['removed 0 stale binaries; 2 could not be removed'],
              p.stderr)

    p    = run('orphans', '--remove', '--yes', '--json', '--read',
               str(jproj), cwd=jside)
    recs = listed(p)
    check('--remove --yes --json removes what --remove --yes removes and '
          'its records say so',
          acts(recs) == {'jgone.rsf@': 'removed', 'jstay.rsf@': 'removed',
                         'jlive.rsf@': 'kept', 'shot.rsf@': 'kept'}
          and binaries() == sorted([jlive, jshot]), p.stdout + p.stderr)
    check('it says the warning and the total on stderr, and stdout is the '
          'list alone',
          warn in p.stderr and 'removed 2 stale binaries' in p.stderr
          and p.stdout.lstrip().startswith('[')
          and p.stdout.rstrip().endswith(']'), p.stdout + p.stderr)
    p    = run('orphans', '--json', cwd=jside)
    recs = listed(p)
    check('[control] --json alone carries the four keys, no action, and '
          'says nothing on stderr',
          bool(recs) and all(set(r) == keys for r in recs.values())
          and p.stderr == '', p.stdout + p.stderr)
    (work / 'jlive.rsf').unlink()
    shutil.rmtree(jproj)
    shutil.rmtree(jside)
    run('orphans', '--remove', '--yes')
    check('the binaries of the --json checks are cleared away',
          not binaries(), repr(binaries()))

    ## without --json a removal that fails ends in exit 1 as well
    ## (issue #436): it is named on stderr and counted in the last
    ## line, and every other stale binary still goes, here one in a
    ## subdirectory of the mirror, which can be written. once nothing
    ## fails, the last line and the exit are what they were [control].
    if os.geteuid() == 0:
        print('recovery: skips the failed removal of --remove --yes as '
              'root, whose unlink ignores a read-only directory')
    else:
        (work / 'fsub').mkdir()
        tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'fstuck.rsf')
        tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'fsub' / 'ffree.rsf')
        (work / 'fstuck.rsf').unlink()
        (work / 'fsub' / 'ffree.rsf').unlink()
        fstuck = mdir / 'fstuck.rsf@'
        ffree  = mdir / 'fsub' / 'ffree.rsf@'
        both   = binaries()
        mdir.chmod(0o555)
        try:
            p = run('orphans', '--remove', '--yes', expect=1)
        finally:
            mdir.chmod(0o755)
        check('[control] two stale binaries, one in a directory that '
              'cannot be written', both == sorted([fstuck, ffree]),
              repr(both))
        check('a removal that fails is named on stderr, the other binary '
              'still goes, and the last line counts both',
              f'cannot remove {fstuck}' in p.stderr
              and binaries() == [fstuck]
              and p.stdout.rstrip().splitlines()[-1:]
              == ['removed 1 stale binaries; 1 could not be removed'],
              p.stdout + p.stderr)
        p = run('orphans', '--remove', '--yes')
        check('[control] with nothing failing the last line is as it was, '
              'at exit 0',
              p.stdout.rstrip().splitlines()[-1:]
              == ['removed 1 stale binaries'] and not binaries(),
              p.stdout + p.stderr)
        (work / 'fsub').rmdir()

    ## a stale binary already gone when its unlink comes (removed by
    ## another process after the scan) counts as removed, at exit 0
    ## (issue #436): what was asked is so.
    site = work / 'race_site'
    site.mkdir()
    (site / 'sitecustomize.py').write_text(RACE_SITE)
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=work / 'race.rsf')
    (work / 'race.rsf').unlink()
    gone = binaries()
    p = run('orphans', '--remove', '--yes',
            env=dict(env, PYTHONPATH=str(site), RECOVERY_RACE='1'))
    check('[control] one stale binary before the race', len(gone) == 1,
          repr(gone))
    check('a binary gone before its unlink is counted removed, not failed',
          'cannot remove' not in p.stderr and not binaries()
          and p.stdout.rstrip().splitlines()[-1:]
          == ['removed 1 stale binaries'], p.stdout + p.stderr)
    shutil.rmtree(site)

    ## the header is renamed with mv, the documented route: its in=
    ## still names the binary, so the binary is in use at the wrong
    ## mirror path, reported as renamed and never removed.
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=spikes)
    moved = work / 'moved.rsf'
    spikes.rename(moved)
    p = run('orphans')
    check('a renamed header\'s binary is reported renamed, not stale',
          'renamed' in p.stdout and 'header renamed' in p.stdout
          and str(moved.resolve()) in p.stdout and '0 stale' in p.stdout,
          p.stdout)
    p = run('orphans', '--remove', '--yes')
    check('orphans --remove leaves a renamed header\'s binary alone',
          'removed 0 stale' in p.stdout and len(binaries()) == 1, p.stdout)
    p = run('in', str(moved))
    check('the renamed header still opens', p.returncode == 0, p.stderr)
    moved.unlink()
    run('orphans', '--remove', '--yes')
    check('after the rename is undone the binary is gone', not binaries())

    ## the header is rewritten packed: the old binary is detached,
    ## because the header now names another (in="stdin").
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=spikes)
    tool('spike', 'n1=8', 'n2=2', 'k1=4', 'pack=y', out=spikes)
    p = run('orphans')
    check('a binary its header no longer names is detached',
          'detached' in p.stdout and 'header elsewhere' in p.stdout
          and '1 stale' in p.stdout, p.stdout)
    p = run('orphans', '--remove', '--yes')
    check('orphans --remove takes the detached binary',
          'removed 1 stale' in p.stdout and not binaries(), p.stdout)
    check('the packed header is untouched', spikes.exists()
          and b'in="stdin"' in spikes.read_bytes())

    ## a header the library reads is a header the walk reads (review
    ## 2026-09-26, 1.5): in= on a line with other keys, and in= in
    ## single quotes, both open with gbattr and are both in place,
    ## not unreadable and not detached, which --remove would delete.
    for label, name, rewrite in (
            ('mid-line', 'one.rsf',
             lambda ls: [' '.join(l for l in ls if not l.startswith('#'))]),
            ('single-quoted', 'two.rsf',
             lambda ls: [l.replace('in="', "in='").replace('@"', "@'")
                         for l in ls])):
        hdr = work / name
        tool('spike', 'n1=10', 'pack=n', out=hdr)
        hdr.write_text('\n'.join(rewrite(hdr.read_text().splitlines()))
                       + '\n')
        p = run('attr', str(hdr))
        check(f'a header with {label} in= opens', p.returncode == 0, p.stderr)
        p = run('orphans')
        line = next((l for l in p.stdout.splitlines() if name in l), '')
        check(f'a header with {label} in= is in place',
              'stale' in p.stdout and '0 stale' in p.stdout
              and not line.startswith(('unreadable', 'detached')),
              p.stdout)
        p = run('orphans', '--remove', '--yes')
        check(f'--remove leaves a header with {label} in= its binary',
              'removed 0 stale' in p.stdout and len(binaries()) == 1,
              p.stdout)
        hdr.unlink()
        run('orphans', '--remove', '--yes')
    check('the in= parsing headers are cleared away', not binaries())

    ## what is under the root and should not be: a header is work in
    ## scratch (misplaced), anything else is not gabbro's (foreign).
    ## neither is ever removed.
    tool('spike', 'n1=8', 'n2=2', 'k1=4', out=spikes)
    (root / 'notes.txt').write_text('mine\n')
    (root / 'work.rsf').write_bytes(
        b'n1=6\nesize=4\ndata_format="native_float"\nin="stdin"\n'
        b'\x0c\x0c\x04' + struct.pack('<6f', *range(1, 7)))
    p = run('orphans')
    check('a foreign file is reported and counted as other',
          'foreign' in p.stdout and 'notes.txt' in p.stdout
          and 'not gabbro' in p.stdout, p.stdout)
    check('a header under the root is misplaced',
          'misplaced' in p.stdout and 'work.rsf' in p.stdout
          and 'work in scratch' in p.stdout, p.stdout)
    check('the in-place binary is still counted',
          '1 binaries in place, 0 stale' in p.stdout and '2 other' in p.stdout,
          p.stdout)
    p = run('orphans', '--remove', '--yes')
    check('--remove with nothing stale removes nothing',
          'removed 0 stale' in p.stdout and (root / 'notes.txt').exists()
          and (root / 'work.rsf').exists(), p.stdout)
    (root / 'notes.txt').unlink()
    (root / 'work.rsf').unlink()

    ## a <name>@ that is a symbolic link is no writer's (both refuse to
    ## write through one): invert reads it by its own path, and the
    ## walk reports it foreign with no header, never under its
    ## target's header and never stale, whether it points at a binary
    ## under the root, at a file outside it, or at nothing; --remove
    ## --yes never takes it or what it points at, and still takes an
    ## orphan target by its own path (issues #327, #339). the header
    ## whose binary is replaced by a link is in a directory of its own,
    ## so no header beside the orphan names it.
    here = work.resolve()
    mdir = root / datapath.place(here, datapath.home())
    kept = mdir / 'spikes.rsf@'
    gone = mdir / 'gone.rsf@'
    live = work / 'live' / 'x.rsf'
    live.parent.mkdir()
    tool('spike', 'n1=8', out=work / 'gone.rsf')
    tool('spike', 'n1=8', out=live)
    (work / 'gone.rsf').unlink()
    (work / 'outside.bin').write_bytes(bytes(64))
    mlive = root / datapath.place(live.parent.resolve(), datapath.home())
    links = {'live': (mlive / 'x.rsf@', gone, live.resolve()),
             'twin': (mdir / 'twin.rsf@', kept, here / 'twin.rsf'),
             'away': (mdir / 'away.rsf@', work / 'outside.bin', here / 'away.rsf'),
             'lost': (mdir / 'lost.rsf@', work / 'missing.bin', here / 'lost.rsf')}
    links['live'][0].unlink()
    for ln, to, _ in links.values():
        ln.symlink_to(to)
    check('[control] the header whose binary is now a link reads through it',
          run('attr', str(live)).returncode == 0)
    for label, (ln, _, hdr) in links.items():
        try:
            got = datapath.invert(ln, root)
        except ValueError as e:
            got = e
        check(f'invert reads the {label} link by its own path',
              got == hdr, f'{got!r}, want {hdr}')
    p = run('orphans')
    check('gb orphans over links reports them, with no traceback',
          'Traceback' not in p.stderr and '1 binaries in place, 1 stale'
          in p.stdout and '4 other' in p.stdout, p.stdout + p.stderr)
    p = run('orphans', '--json')
    try:
        rows = {r['binary']: (r['header'], r['status'])
                for r in json.loads(p.stdout)}
    except ValueError:
        rows = {}
    check('[control] the binaries the links point at are judged by their '
          'own paths', rows.get(str(kept)) == (str(here / 'spikes.rsf'), 'ok')
          and rows.get(str(gone)) == (str(here / 'gone.rsf'), 'orphan'),
          p.stdout + p.stderr)
    for label, (ln, _, _) in links.items():
        check(f'the {label} link is foreign, with no header',
              rows.get(str(ln)) == (None, 'foreign'), p.stdout + p.stderr)
    p = run('orphans', '--remove', '--yes')
    check('--remove --yes keeps an orphan a live header names through a link',
          'removed 0 stale' in p.stdout and 'named by' in p.stdout
          and gone.exists(), p.stdout + p.stderr)
    (work / 'empty').mkdir()
    p = run('orphans', '--remove', '--yes', cwd=work / 'empty')
    check('[control] --remove --yes where no header names it takes the '
          'orphan by its own path', 'removed' in p.stdout
          and not gone.exists(), p.stdout + p.stderr)
    check('--remove --yes there takes only the orphan',
          'removed 1 stale' in p.stdout, p.stdout + p.stderr)
    check('--remove --yes takes no link and nothing a link points at',
          all(os.path.lexists(ln) for ln, _, _ in links.values())
          and kept.exists() and (work / 'outside.bin').exists(),
          p.stdout + p.stderr)
    for ln, _, _ in links.values():
        ln.unlink(missing_ok=True)
    shutil.rmtree(work / 'live')
    (work / 'outside.bin').unlink()
    (work / 'empty').rmdir()
    gone.unlink(missing_ok=True)
    check('the links are cleared away', binaries() == [kept], repr(binaries()))

    ## --root names the mirror explicitly; without either, a clear
    ## error, not a traceback.
    bare = {k: v for k, v in env.items() if k != 'GB_DATAPATH'}
    p = run('orphans', '--root', str(root), env=bare)
    check('--root stands in for GB_DATAPATH',
          '1 binaries in place, 0 stale' in p.stdout, p.stdout)
    p = run('orphans', expect=2, env=bare)
    check('neither GB_DATAPATH nor --root is a clear error',
          'GB_DATAPATH' in p.stderr and 'Traceback' not in p.stderr, p.stderr)
    p = run('orphans', '--root', str(work / 'absent'), expect=2)
    check('a --root that is not a directory is refused',
          'not a directory' in p.stderr, p.stderr)

    ## a scratch purge removes the binaries and leaves the headers:
    ## --headers DIR lists the split headers under DIR whose binary is
    ## gone, ignores a packed file, and says by its exit status whether
    ## it found any (issue #305).
    purge = work / 'purge'
    (purge / 'sub').mkdir(parents=True)
    tool('spike', 'n1=8', out=purge / 'a.rsf')
    tool('spike', 'n1=8', out=purge / 'sub' / 'b.rsf')
    tool('spike', 'n1=8', 'pack=y', out=purge / 'c.rsf')
    p = run('orphans', '--headers', str(purge))
    check('--headers before the purge finds nothing',
          '0 split header(s)' in p.stdout, p.stdout)
    gone = [b for b in binaries()
            if b.name in ('a.rsf@', 'b.rsf@') and 'purge' in str(b)]
    check('the two split headers have binaries under the root',
          len(gone) == 2, repr(binaries()))
    for b in gone:
        b.unlink()
    p = run('orphans', '--headers', str(purge), expect=1)
    check('--headers after the purge lists the two split headers',
          'missing' in p.stdout and str(purge / 'a.rsf') in p.stdout
          and str(purge / 'sub' / 'b.rsf') in p.stdout
          and '2 split header(s)' in p.stdout, p.stdout)
    ## the listing names headers and binaries under the temp folder, whose
    ## path may hold any word, so the packed file is looked for past it
    check('--headers ignores the packed file',
          'c.rsf' not in p.stdout.replace(tempfile.gettempdir(), ''),
          p.stdout)
    p = run('orphans', '--headers', str(purge), '--json', expect=1,
            env=bare)
    rows = json.loads(p.stdout)
    check('--headers --json needs no GB_DATAPATH and names both',
          sorted(Path(r['header']).name for r in rows) == ['a.rsf', 'b.rsf'],
          p.stdout)
    run('orphans', '--headers', str(purge), '--remove', expect=2)
    run('orphans', '--headers', str(work / 'absent'), expect=2)
    shutil.rmtree(purge)

    ## ---- gb lineage -----------------------------------------------------

    fdir = work / 'flow'
    fdir.mkdir()
    seed_rsf(fdir / 'seed.rsf')
    (fdir / 'flow.py').write_text(FLOWFILE)
    run('run', cwd=fdir)

    ## the chain from the sidecars: copy <- ints <- seed, the seed a
    ## leaf with no record.
    p = run('lineage', 'copy.rsf', cwd=fdir)
    lines = p.stdout.splitlines()
    check('lineage lists every ancestor, in dependency order',
          [l.split()[0] for l in lines] == ['seed.rsf', 'ints.rsf', 'copy.rsf'],
          p.stdout)
    check('lineage names the task from the sidecar',
          any('sidecar: task copy' in l for l in lines)
          and any('sidecar: task convert' in l for l in lines), p.stdout)
    check('the raw input is a leaf with no record',
          any(l.startswith('seed.rsf') and 'raw' in l for l in lines),
          p.stdout)

    p = run('lineage', '--tree', 'copy.rsf', cwd=fdir)
    check('lineage --tree draws the chain',
          'copy.rsf' in p.stdout and 'ints.rsf' in p.stdout
          and 'seed.rsf' in p.stdout and '`-- ' in p.stdout, p.stdout)
    p = run('lineage', '--boxy', 'copy.rsf', cwd=fdir)
    check('lineage --boxy draws boxes',
          '| copy.rsf' in p.stdout and '| seed.rsf' in p.stdout, p.stdout)
    p = run('lineage', '--dot', 'copy.rsf', cwd=fdir)
    check('lineage --dot is a digraph with the edges',
          p.stdout.startswith('digraph')
          and '"ints.rsf" -> "copy.rsf"' in p.stdout
          and '"seed.rsf" -> "ints.rsf"' in p.stdout, p.stdout)

    ## a lineage is not a plan: no verdict on a row or in a box (the
    ## tutorial 5 writers' rough edge).
    p = run('lineage', '--tree', 'copy.rsf', cwd=fdir)
    check('lineage --tree prints no plan verdict',
          not any(re.search(r'\s(ok|run)\s', l + ' ')
                  for l in p.stdout.splitlines()), p.stdout)
    p = run('lineage', '--boxy', 'copy.rsf', cwd=fdir)
    check('lineage --boxy prints no plan verdict',
          '| ok' not in p.stdout and '| run' not in p.stdout, p.stdout)

    ## a straight edge between boxes whose centres are a column apart
    ## is a straight arrow, not a ++ jog.
    tool('window', 'n1=2', 'pack=y', str(fdir / 'seed.rsf'),
         out=fdir / 'hand10.rsf')
    p = run('lineage', '--boxy', 'hand10.rsf', cwd=fdir)
    check('lineage --boxy draws a straight edge without a jog',
          '++' not in p.stdout and '| hand10.rsf' in p.stdout, p.stdout)

    ## a tool chain longer than twenty characters keeps the reasons in
    ## one column.
    chain = fdir / 'chain.rsf'
    chain.write_bytes(
        b'# math 0.0.0 n1:6 < seed.rsf\n'
        b'# noise 0.0.0 seed:3 < -\n'
        b'# window 0.0.0 n1:6 < -\n'
        b'# bandpass 0.0.0 flo:1 < -\n'
        b'n1=6\nesize=4\ndata_format="native_float"\nin="stdin"\n'
        b'\x0c\x0c\x04' + struct.pack('<6f', *range(1, 7)))
    p = run('lineage', 'chain.rsf', cwd=fdir)
    rows = p.stdout.splitlines()
    cols = [l.find(r) for l, r in zip(rows, ('raw: no record',
                                             'header history'))]
    check('the plain listing aligns past a twenty-character tool chain',
          len(rows) == 2 and -1 not in cols and cols[0] == cols[1],
          p.stdout)

    ## a file made by hand has no sidecar; the header's history line
    ## still says which tool and which input.
    tool('window', 'n1=2', 'pack=y', str(fdir / 'seed.rsf'),
         out=fdir / 'hand.rsf')
    p = run('lineage', 'hand.rsf', cwd=fdir)
    check('a file without a sidecar is read from its history line',
          'header history, no sidecar' in p.stdout
          and 'window' in p.stdout and 'seed.rsf' in p.stdout, p.stdout)

    ## a parameter value holding ' < ' (review 2026-09-26, E27): the
    ## input list is what follows the last ' < ' that reads as names.
    expr = fdir / 'expr.rsf'
    expr.write_bytes(
        b'# math 0.0.0 expr="a < b" < seed.rsf\n'
        b'# clip 0.0.0 clip:1 < -\n'
        b'n1=6\nesize=4\ndata_format="native_float"\nin="stdin"\n'
        b'\x0c\x0c\x04' + struct.pack('<6f', *range(1, 7)))
    p = run('lineage', 'expr.rsf', cwd=fdir)
    heads = [l.split()[0] for l in p.stdout.splitlines()]
    check('lineage reads the input past a parameter holding " < "',
          heads == ['seed.rsf', 'expr.rsf'] and 'math|clip' in p.stdout,
          p.stdout)

    p = run('lineage', 'seed.rsf', cwd=fdir)
    check('a raw file is one line, raw', p.stdout.strip().count('\n') == 0
          and 'raw' in p.stdout, p.stdout)
    p = run('lineage', 'absent.rsf', cwd=fdir, expect=2)
    check('a missing file is a clear error',
          'absent.rsf' in p.stderr and 'Traceback' not in p.stderr, p.stderr)

    ## a lineage asked from elsewhere: paths are shown relative to
    ## the cwd when under it, absolute otherwise.
    p = run('lineage', str(fdir / 'copy.rsf'), cwd=work)
    check('lineage from a parent directory shows relative paths',
          'flow/copy.rsf' in p.stdout and 'flow/seed.rsf' in p.stdout,
          p.stdout)

    ## an output in a subdirectory, asked from outside the flow: the
    ## inputs its sidecar records are relative to the directory the
    ## flow ran in, which the sidecar's own path less its target names
    ## (the tutorial 5 writers' rough edge).
    sdir = work / 'subflow'
    sdir.mkdir()
    seed_rsf(sdir / 'seed.rsf')
    (sdir / 'flow.py').write_text(SUBFLOW)
    run('run', cwd=sdir)
    p = run('lineage', str(sdir / 'sub' / 'copy.rsf'), cwd=work)
    check('lineage of an output in a subdirectory, from outside the '
          'flow, finds every recorded input',
          'missing' not in p.stdout and 'subflow/sub/ints.rsf' in p.stdout
          and 'subflow/seed.rsf' in p.stdout, p.stdout)

    print(f'\nrecovery: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
