#!/usr/bin/env python3
# the install, held to what it places and what it takes away again.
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
the install, held to what it places and what it takes away again.

make install into a scratch prefix that already holds a stale link of
the launcher (a tool since removed), another tree's link and an
unrelated file: the stale link goes (issue 310), the others stay, and
the modulefile puts this prefix's bin on PATH. make uninstall then
leaves nothing of ours (issue 267). the same with DESTDIR, and the
build directory's own links after `make tools`. With --cmake, a cmake
build is installed with `cmake --install DIR --prefix P`: its
modulefile names P/bin, not the prefix cmake was configured with
(issue 300), the stale link goes, and install_manifest.txt names every
file and link it placed, so removing those leaves nothing of ours.
With both, the two trees are compared: they differ by the shared libgb
and its versioned names, which cmake installs (GB_SHARED) and make
does not, and docs/guide/setup-details.md says so (issue 299); and by
what the cmake build was told to leave out, read from its cache: the
archive, which cmake installs only with GB_INSTALL_STATIC=ON or
GB_SHARED=OFF, and the python package with GB_INSTALL_PYTHON=OFF
(issue #472).

Nothing is installed outside a temporary directory (TMPDIR). stdlib
only.

    python3 -B tests/install/test_install.py --build build-make
    python3 -B tests/install/test_install.py --cmake build --no-make [--cmake-bin cmake]
    python3 -B tests/install/test_install.py --build build-make --cmake build    both, compared
    ctest --test-dir build -R install_prefix     the same, from ctest
'''
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

checks = 0
fails  = 0


def check(name, ok, detail=''):
    '''count one check; print it when it fails.'''
    global checks, fails
    checks += 1
    if not ok:
        fails += 1
        print(f'FAIL {name}\n  {detail}', file=sys.stderr)


def meta(key):
    '''
    One value of meta/project.toml.

    Args:
        key (str): the key, e.g. 'cli_prefix'

    Returns:
        (str): its quoted value
    '''
    for line in (ROOT / 'meta' / 'project.toml').read_text().splitlines():
        head, _, rest = line.partition('=')
        if head.strip() == key:
            return rest.split('"')[1]
    raise SystemExit(f'test_install: no {key} in meta/project.toml')


CLI  = meta('cli_prefix')
NAME = meta('name')


def tool_names():
    '''the tools of the registry, one per tools/<name>/tool.toml.'''
    return sorted(p.parent.name for p in (ROOT / 'tools').glob('*/tool.toml'))


def plant(top):
    '''
    What a prefix holds before the install: a stale link of the
    launcher, another tree's link and file, another version's
    modulefile.

    Args:
        top (Path): the prefix as the files are found (DESTDIR included)

    Returns:
        (set): the paths of the foreign entries, relative to top
    '''
    bin_ = top / 'bin'
    mod  = top / 'share' / 'modulefiles' / NAME
    bin_.mkdir(parents=True, exist_ok=True)
    mod.mkdir(parents=True, exist_ok=True)
    (bin_ / f'{CLI}zzstale').symlink_to(CLI)
    (bin_ / f'{CLI}zzother').symlink_to(f'/elsewhere/{CLI}')
    (bin_ / 'othertool').write_text('#!/bin/sh\n')
    (mod / '0.0.0').write_text('#%Module1.0\n')
    return {f'bin/{CLI}zzother', 'bin/othertool', f'share/modulefiles/{NAME}/0.0.0'}


def entries(top):
    '''every file and link under top, relative to it.'''
    out = set()
    for d, dirs, files in os.walk(top):
        for n in files + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            out.add(os.path.relpath(os.path.join(d, n), top))
    return out


def held(tag, top, prefix):
    '''
    The checks of an install over a planted prefix.

    Args:
        tag    (str):  what installed it, for the messages
        top    (Path): the prefix as the files are found
        prefix (str):  the prefix as the install was told it
    '''
    bin_  = top / 'bin'
    links = sorted(p.name[len(CLI):] for p in bin_.iterdir()
                   if p.is_symlink() and os.readlink(p) == CLI)
    check(f'{tag}: {CLI} installed', (bin_ / CLI).is_file() and not (bin_ / CLI).is_symlink())
    check(f'{tag}: one link per tool and no other', links == tool_names(),
          f'extra {sorted(set(links) - set(tool_names()))}, '
          f'missing {sorted(set(tool_names()) - set(links))}')
    check(f'{tag}: the stale link taken away', not os.path.lexists(bin_ / f'{CLI}zzstale'))
    check(f'{tag}: another tree\'s link left alone', os.path.islink(bin_ / f'{CLI}zzother'))
    mods = [p for p in (top / 'share' / 'modulefiles' / NAME).iterdir() if p.name != '0.0.0']
    line = [x for x in mods[0].read_text().splitlines() if x.startswith('prepend-path')] if len(mods) == 1 else []
    check(f'{tag}: the modulefile puts this prefix on PATH', line == [f'prepend-path PATH {prefix}/bin'],
          f'{line} for prefix {prefix}')


def make(args, env=None):
    '''run make in the checkout; stop the suite if it fails.'''
    r = subprocess.run([os.environ.get('MAKE', 'make'), '-s', '--no-print-directory'] + args,
                       cwd=ROOT, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        check(f'make {" ".join(args)}', False, r.stderr.strip()[-400:])
    return r


def by_make(build, work):
    '''make install and make uninstall, plain and with DESTDIR; what the
    plain install placed, relative to its prefix.'''
    placed = set()
    for tag in ('make install', 'make install DESTDIR'):
        if tag.endswith('DESTDIR'):
            dest   = work / 'dest'
            prefix = '/opt/gbtest'
            top    = Path(str(dest) + prefix)
            extra  = [f'DESTDIR={dest}']
        else:
            prefix = str(work / 'prefix')
            top    = Path(prefix)
            extra  = []
        foreign = plant(top)
        if make(['install', f'BUILD={build}', f'PREFIX={prefix}'] + extra).returncode != 0:
            return placed
        held(tag, top, prefix)
        if not extra:
            placed = entries(top) - foreign
        make(['uninstall', f'BUILD={build}', f'PREFIX={prefix}'] + extra)
        left = entries(top) - foreign
        check(f'{tag}: make uninstall leaves no file of ours', not left, sorted(left)[:10])
        check(f'{tag}: make uninstall leaves what was not ours', entries(top) == foreign,
              sorted(foreign - entries(top)))

    ## the build directory's own links
    bdir = ROOT / build
    (bdir / f'{CLI}zzstale').symlink_to(CLI)
    (bdir / f'{CLI}zzother').symlink_to(f'/elsewhere/{CLI}')
    try:
        make(['tools', f'BUILD={build}'])
        check('make tools: the stale link in the build directory taken away',
              not os.path.lexists(bdir / f'{CLI}zzstale'))
        check('make tools: another tree\'s link in the build directory left alone',
              os.path.islink(bdir / f'{CLI}zzother'))
    finally:
        for n in ('zzstale', 'zzother'):
            if os.path.lexists(bdir / f'{CLI}{n}'):
                os.unlink(bdir / f'{CLI}{n}')
    return placed


def by_cmake(cbuild, cmake, work):
    '''cmake --install --prefix, and the manifest it writes; what it
    placed, relative to its prefix.'''
    prefix  = str(work / 'cmake-prefix')
    top     = Path(prefix)
    foreign = plant(top)
    r = subprocess.run([cmake, '--install', str(cbuild), '--prefix', prefix],
                       capture_output=True, text=True)
    if r.returncode != 0:
        check('cmake --install', False, r.stderr.strip()[-400:])
        return set()
    held('cmake --install --prefix', top, prefix)
    names = {os.path.relpath(x, prefix) for x in (Path(cbuild) / 'install_manifest.txt').read_text().split('\n') if x}
    ours  = entries(top) - foreign
    check('cmake --install: the manifest names every file and link placed', ours == names,
          f'not named {sorted(ours - names)[:10]}, named and absent {sorted(names - ours)[:10]}')
    return ours


## the shared library cmake installs and make does not (GB_SHARED in
## src/libgb/CMakeLists.txt): lib/libgb.so, libgb.so.0,
## libgb.so.0.1.0, or the same names in .dylib
SHARED_RE = r'lib/{lib}(\.so(\.\d+)*|(\.\d+)*\.dylib)'
## the sentence of docs/getting-started.md that names the difference
PAGE_SAYS = 'also places the shared libgb'


def cache_on(cbuild, key, default):
    '''
    Whether a cmake build's cache turns an option on.

    Args:
        cbuild  (Path): the cmake build directory
        key     (str):  the option, e.g. 'GB_INSTALL_STATIC'
        default (bool): its value when the cache does not name it

    Returns:
        (bool): the option's value
    '''
    for line in (cbuild / 'CMakeCache.txt').read_text().splitlines():
        if line.startswith(f'{key}:'):
            return line.partition('=')[2].strip().upper() in ('1', 'ON', 'TRUE', 'YES', 'Y')
    return default


def compared(made, cmade, archive, python):
    '''
    The two install trees differ by the shared library and by what the
    cmake build was told to leave out, and the page names the shared
    library (issues 299, #472).

    Args:
        made    (set):  what make install placed, relative to its prefix
        cmade   (set):  what cmake --install placed, relative to its prefix
        archive (bool): whether the cmake build installs the archive
        python  (bool): whether the cmake build installs the python package
    '''
    import re
    lib    = meta('c_library')
    shared = re.compile(SHARED_RE.format(lib=re.escape(lib)) + '$')
    check('cmake installs the archive exactly when asked', (f'lib/{lib}.a' in cmade) == archive,
          f'GB_INSTALL_STATIC or no GB_SHARED: {archive}')
    check('cmake installs the python package exactly when asked',
          any(x.startswith(f'lib/{NAME}/python/') for x in cmade) == python,
          f'GB_INSTALL_PYTHON: {python}')
    made   = {x for x in made if (archive or x != f'lib/{lib}.a')
              and (python or not x.startswith(f'lib/{NAME}/'))}
    extra  = sorted(cmade - made)
    check('make and cmake install the same tree, but for the shared library',
          not (made - cmade) and all(shared.match(x) for x in extra),
          f'make alone {sorted(made - cmade)[:10]}, cmake alone '
          f'{[x for x in extra if not shared.match(x)][:10]}')
    check('cmake installs the shared library', any(shared.match(x) for x in extra),
          f'cmake alone {extra[:10]}')
    page = (ROOT / 'docs' / 'guide' / 'setup-details.md').read_text()
    check('docs/guide/setup-details.md names the shared library the cmake install adds',
          PAGE_SAYS in ' '.join(page.split()), f'no sentence holding {PAGE_SAYS!r}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--build', default='build-make', help='the make build directory')
    ap.add_argument('--cmake', default=None, help='a configured and built cmake build directory')
    ap.add_argument('--cmake-bin', default='cmake', help='the cmake that installs it')
    ap.add_argument('--no-make', action='store_true', help='leave the make install out')
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix='gb-install-'))
    try:
        made = cmade = None
        if not a.no_make:
            made = by_make(a.build, work)
        if a.cmake:
            cmade = by_cmake(Path(a.cmake).resolve(), a.cmake_bin, work)
        if made and cmade:
            cbuild = Path(a.cmake).resolve()
            compared(made, cmade,
                     cache_on(cbuild, 'GB_INSTALL_STATIC', False) or not cache_on(cbuild, 'GB_SHARED', True),
                     cache_on(cbuild, 'GB_INSTALL_PYTHON', True))
    finally:
        if fails:
            print(f'test_install: left in {work}', file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)
    print(f'test_install: {checks} checks, {fails} failed')
    sys.exit(1 if fails or not checks else 0)


if __name__ == '__main__':
    main()
