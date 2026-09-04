#!/usr/bin/env python3
# check_link_map: nothing built here links, or references a symbol of, fftw, gsl, or readline.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

# check_link_map: nothing built here links, or references a symbol of, fftw, gsl, or readline.
'''
check_link_map: nothing built here links, or references a symbol of,
fftw, gsl, or readline.

PLAN.md sect. 7.4 gate 4. Those three are the libraries whose
licences forced the reference project onto the GPL
(docs/design/dependency-policy.md); the whole point of this project
is to never link them, and a rule nobody checks is a rule someone
breaks by accident. So every object file, archive, shared object,
and executable under a build directory is read with nm, and any
undefined symbol in the fftw_, fftwf_, fftwl_, gsl_, or readline
families fails the run; on top of that, every executable and shared
object is read with ldd (otool -L on macos) and a libfftw3, libgsl,
or libreadline in its map fails the run too. The symbol side catches
a reference before it is ever linked; the map side catches a library
that arrived through some other library.

    scripts/check_link_map.py --build build-make [--build build]
    scripts/check_link_map.py --self-test

The self-test compiles one object per prohibited family and one
clean one, and asserts the three are caught and the fourth is not;
a check that cannot fail is worse than none.
'''
import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## the prohibited families: the shared-object name a map would show,
## and the prefixes of the symbols each exports. readline's api is
## not prefixed, so its entry points are named one by one.
prohibited = {
    'fftw':     {'libs': ('libfftw3',),
                 'syms': ('fftw_', 'fftwf_', 'fftwl_', 'fftwq_')},
    'gsl':      {'libs': ('libgsl',),
                 'syms': ('gsl_',)},
    'readline': {'libs': ('libreadline',),
                 'syms': ('readline', 'rl_', 'add_history', 'read_history',
                          'write_history', 'using_history', 'history_')},
}

ELF   = b'\x7fELF'
MACHO = (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe')


def kind_of(path):
    '''object, archive, shared, exe, or None for anything nm cannot read.'''
    name = path.name
    if path.suffix == '.o':
        return 'object'
    if path.suffix == '.a':
        return 'archive'
    if path.suffix in ('.so', '.dylib') or '.so.' in name:
        return 'shared'
    try:
        with open(path, 'rb') as fp:
            magic = fp.read(4)
    except OSError:
        return None
    if magic == ELF or magic in MACHO:
        return 'exe' if os.access(path, os.X_OK) else 'shared'
    return None


def binaries(build):
    for p in sorted(build.rglob('*')):
        if p.is_symlink() or not p.is_file():
            continue
        k = kind_of(p)
        if k:
            yield p, k


def family_of_symbol(sym):
    sym = sym.lstrip('_')
    for fam, spec in prohibited.items():
        for pre in spec['syms']:
            if sym.startswith(pre):
                return fam
    return None


def family_of_lib(lib):
    base = Path(lib).name
    for fam, spec in prohibited.items():
        for pre in spec['libs']:
            if base.startswith(pre):
                return fam
    return None


def undefined_symbols(path):
    '''the symbols path needs from somewhere else, per nm. an archive
    lists every member; a member's own definitions are not undefined.'''
    p = subprocess.run(['nm', '-u', str(path)], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    syms = []
    for line in p.stdout.splitlines():
        line = line.strip()
        if not line or line.endswith(':'):
            continue
        ## "U name", or "                 U name", or bare "name" on some nm
        parts = line.split()
        syms.append(parts[-1])
    return syms


def linked_libs(path):
    '''the shared objects the loader would bring in, or None when no
    tool can say (a static executable, or no ldd on this host).'''
    if platform.system() == 'Darwin':
        tool = ['otool', '-L', str(path)]
        pat  = re.compile(r'^\s+(\S+)')
    else:
        if shutil.which('ldd') is None:
            return None
        tool = ['ldd', str(path)]
        pat  = re.compile(r'^\s*(\S+)\s+=>')
    p = subprocess.run(tool, capture_output=True, text=True)
    if p.returncode != 0:
        return None
    return [m.group(1) for m in (pat.match(l) for l in p.stdout.splitlines()) if m]


def scan(build):
    '''(problems, nscanned) over one build directory.'''
    problems = []
    n = 0
    for path, kind in binaries(build):
        n += 1
        rel  = path.relative_to(build).as_posix()
        syms = undefined_symbols(path)
        if syms is None:
            continue
        hit = {}
        for s in syms:
            fam = family_of_symbol(s)
            if fam:
                hit.setdefault(fam, s)
        for fam, s in sorted(hit.items()):
            problems.append(f'{rel}: references {s}, a {fam} symbol')
        if kind in ('exe', 'shared'):
            for lib in linked_libs(path) or []:
                fam = family_of_lib(lib)
                if fam:
                    problems.append(f'{rel}: links {lib} ({fam})')
    return problems, n


def run(builds):
    rc = 0
    for b in builds:
        build = Path(b)
        if not build.is_dir():
            print(f'{b}: no such build directory', file=sys.stderr)
            rc = 1
            continue
        problems, n = scan(build)
        if problems:
            print(f'{b}: prohibited libraries in the link map:', file=sys.stderr)
            for p in problems:
                print('  ' + p, file=sys.stderr)
            print('', file=sys.stderr)
            print('fftw, gsl, and readline are the libraries that forced the',
                  file=sys.stderr)
            print('reference project onto the gpl; this project never links them',
                  file=sys.stderr)
            print('(docs/design/dependency-policy.md). pocketfft is the fft.',
                  file=sys.stderr)
            rc = 1
        else:
            print(f'ok: {b}: {n} binaries, no fftw, gsl, or readline in the link map.')
    return rc


stubs = {
    'fftw':     'void fftw_execute(void *p);\n'
                'int use(void *p) { fftw_execute(p); return 0; }\n',
    'gsl':      'double gsl_sf_bessel_J0(double x);\n'
                'double use(double x) { return gsl_sf_bessel_J0(x); }\n',
    'readline': 'char *readline(const char *p);\n'
                'char *use(const char *p) { return readline(p); }\n',
    'clean':    '#include <math.h>\n'
                'double use(double x) { return sqrt(x); }\n',
}


def self_test():
    cc = os.environ.get('CC', 'cc')
    if shutil.which(cc) is None:
        print(f'self-test needs a c compiler ({cc})', file=sys.stderr)
        return 1
    fails = []
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for fam, src in stubs.items():
            (d / f'{fam}.c').write_text(src)
            p = subprocess.run([cc, '-c', str(d / f'{fam}.c'), '-o', str(d / f'{fam}.o')],
                               capture_output=True, text=True)
            if p.returncode != 0:
                print(f'self-test: cannot compile the {fam} stub:\n{p.stderr}',
                      file=sys.stderr)
                return 1
        problems, n = scan(d)
        if n != len(stubs):
            fails.append(f'expected {len(stubs)} objects scanned, saw {n}')
        for fam in prohibited:
            if not any(p.startswith(f'{fam}.o:') and f'a {fam} symbol' in p
                       for p in problems):
                fails.append(f'the {fam} stub was not caught (problems: {problems})')
        if any(p.startswith('clean.o:') for p in problems):
            fails.append(f'the clean stub was flagged: {problems}')
    if fails:
        print('self-test failed:', file=sys.stderr)
        for f in fails:
            print('  ' + f, file=sys.stderr)
        return 1
    print('ok: self-test: one stub per prohibited family caught, the clean one not.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', action='append', default=[],
                    help='a build directory to scan (repeatable)')
    ap.add_argument('--self-test', action='store_true',
                    help='compile one stub per prohibited family and expect each caught')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.build:
        ap.error('name at least one --build directory, or --self-test')
    return run(args.build)


if __name__ == '__main__':
    sys.exit(main())
