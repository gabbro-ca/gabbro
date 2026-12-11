#!/usr/bin/env python3
# check_abi: libgb's public headers, its export list, and the built libraries agree.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_abi: libgb's public headers, its export list, and the built
libraries agree.

The c library's public surface (docs/versioning.md sect. 2.3) is
written down once, as src/libgb/libgb.sym: one function per line,
every name carrying the c prefix of meta/project.toml. This gate
holds four things to it:

1. the public headers (src/libgb/include/<prefix>/*.h) declare
   exactly the listed functions, no more and no fewer;
2. every listed name carries the c prefix;
3. the static library (--static) defines every listed name, and
   every global symbol it defines carries the prefix, so a program
   that links it meets no clash (the vendored fft's entry points are
   renamed by the build for this);
4. the shared library (--shared) exports exactly the listed
   functions, nothing internal.

The first two need no build and run with the policy gates; the last
two run after a build.

    scripts/check_abi.py                                    the list and the headers
    scripts/check_abi.py --static build-make/libgb.a        and the archive
    scripts/check_abi.py --shared build/src/libgb           and the shared library in a directory
    scripts/check_abi.py --self-test                        each failure is caught
'''
import argparse
import platform
import re
import subprocess
import sys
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
    _project = tomllib.load(_fp)['project']
C_PREFIX  = _project['c_prefix']                       # gb_
C_LIBRARY = _project['c_library']                      # libgb
INC_DIR   = f'src/libgb/include/{C_PREFIX.rstrip("_")}'
SYM_LIST  = f'src/libgb/{C_LIBRARY}.sym'


def declared(texts):
    '''
    The functions a set of header texts declares.

    Args:
        texts (list): the text of each header

    Returns:
        set: every prefixed name followed by an opening parenthesis,
            outside comments and preprocessor lines.
    '''
    names = set()
    call  = re.compile(rf'\b({re.escape(C_PREFIX)}\w+)\s*\(')
    for t in texts:
        t = re.sub(r'/\*.*?\*/', ' ', t, flags=re.S)
        t = re.sub(r'^\s*#.*?(?<!\\)$', ' ', t, flags=re.M | re.S)
        names |= set(call.findall(t))
    return names


def listed(text):
    '''
    The names of an export list: one per line, # lines and blanks skipped.

    Args:
        text (str): the list's text

    Returns:
        list: the names in file order.
    '''
    return [l.strip() for l in text.splitlines()
            if l.strip() and not l.lstrip().startswith('#')]


def nm_defined(path, dynamic):
    '''
    The global code symbols a library defines, per nm.

    Args:
        path    (Path): an archive or a shared library
        dynamic (bool): read the dynamic table (an elf shared library)

    Returns:
        set: names with the mach-o leading underscore removed, or None
            when nm cannot read the file.
    '''
    darwin = platform.system() == 'Darwin'
    cmd    = ['nm', '-g']
    cmd   += ['-U'] if darwin else ['--defined-only']
    if dynamic and not darwin:
        cmd.append('-D')
    p = subprocess.run(cmd + [str(path)], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    out = set()
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) != 3 or parts[1] not in 'TW':
            continue
        name = parts[2]
        if darwin and name.startswith('_'):
            name = name[1:]
        out.add(name.split('@')[0])
    return out


def check_list(decl, names):
    '''the problems of the list against the headers.'''
    probs = []
    for n in sorted(set(names) - decl):
        probs.append(f'{SYM_LIST} lists {n}, which no public header declares')
    for n in sorted(decl - set(names)):
        probs.append(f'{INC_DIR}/ declares {n}, which {SYM_LIST} does not list')
    for n in sorted(n for n in set(names) if not n.startswith(C_PREFIX)):
        probs.append(f'{SYM_LIST} lists {n}, without the prefix {C_PREFIX}')
    dups = sorted({n for n in names if names.count(n) > 1})
    for n in dups:
        probs.append(f'{SYM_LIST} lists {n} more than once')
    return probs


def check_static(defined, names, where):
    '''the problems of an archive against the list.'''
    probs = []
    for n in sorted(set(names) - defined):
        probs.append(f'{where} does not define {n}, which {SYM_LIST} lists')
    for n in sorted(n for n in defined if not n.startswith(C_PREFIX)):
        probs.append(f'{where} defines {n}, a global symbol without the prefix {C_PREFIX}')
    return probs


def check_shared(exported, names, where):
    '''the problems of a shared library against the list.'''
    probs = []
    for n in sorted(set(names) - exported):
        probs.append(f'{where} does not export {n}, which {SYM_LIST} lists')
    for n in sorted(exported - set(names)):
        probs.append(f'{where} exports {n}, which {SYM_LIST} does not list')
    return probs


def find_shared(d):
    '''the shared library in a directory, its real file and not a link.'''
    pats = (f'{C_LIBRARY}.*.dylib', f'{C_LIBRARY}.dylib', f'{C_LIBRARY}.so.*', f'{C_LIBRARY}.so')
    for pat in pats:
        for p in sorted(Path(d).glob(pat)):
            if p.is_file() and not p.is_symlink():
                return p
    return None


def run(static, shared):
    decl  = declared([p.read_text() for p in sorted((repo_root / INC_DIR).glob('*.h'))])
    names = listed((repo_root / SYM_LIST).read_text())
    probs = check_list(decl, names)
    done  = [f'{len(names)} functions in {SYM_LIST} and {INC_DIR}/']
    if static:
        got = nm_defined(Path(static), dynamic=False)
        if got is None:
            probs.append(f'{static}: nm cannot read it')
        else:
            probs += check_static(got, names, static)
            done.append(f'{static} ({len(got)} global symbols)')
    if shared:
        lib = find_shared(shared)
        if lib is None:
            probs.append(f'{shared}: no {C_LIBRARY} shared library in it')
        else:
            got = nm_defined(lib, dynamic=True)
            if got is None:
                probs.append(f'{lib}: nm cannot read it')
            else:
                probs += check_shared(got, names, str(lib))
                done.append(f'{lib} ({len(got)} exported)')
    if probs:
        for p in probs:
            print(f'FAIL {p}', file=sys.stderr)
        print('the c api is the list, the headers and the libraries at once '
              '(docs/versioning.md sect. 2.3).', file=sys.stderr)
        return 1
    print('ok: ' + '; '.join(done) + ' agree.')
    return 0


def self_test():
    '''each check fails on the one defect it exists for, and passes a clean case.'''
    a, b  = f'{C_PREFIX}open', f'{C_PREFIX}close'
    names = [a, b]
    hdr   = f'/* {C_PREFIX}gone(x) in a comment */\nint {a}(void);\nvoid\n{b} (int f);\n#define {C_PREFIX}mac(x) x\n'
    cases = [
        ('clean headers',           check_list(declared([hdr]), names),                              0),
        ('an undeclared name',      check_list(declared([hdr]), names + [f'{C_PREFIX}extra']),       1),
        ('an unlisted declaration', check_list(declared([hdr + f'int {C_PREFIX}new(void);']), names), 1),
        ('an unprefixed name',      check_list(declared([hdr + 'int raw(void);']), names + ['raw']), 2),
        ('a clean archive',         check_static({a, b, f'{C_PREFIX}internal'}, names, 'lib.a'),     0),
        ('an unprefixed symbol',    check_static({a, b, 'cfft_forward'}, names, 'lib.a'),            1),
        ('a missing definition',    check_static({a}, names, 'lib.a'),                               1),
        ('a clean shared library',  check_shared({a, b}, names, 'lib.so'),                           0),
        ('an internal export',      check_shared({a, b, f'{C_PREFIX}internal'}, names, 'lib.so'),    1),
    ]
    bad = [(what, len(got), want) for what, got, want in cases if len(got) != want]
    if bad:
        for what, got, want in bad:
            print(f'self-test failed: {what}: {got} problems, expected {want}', file=sys.stderr)
        return 1
    print(f'ok: self-test: {len(cases)} cases, each defect caught and each clean case passed.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--static',    help='the archive to hold to the list')
    ap.add_argument('--shared',    help='a directory holding the shared library')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    return run(args.static, args.shared)


if __name__ == '__main__':
    sys.exit(main())
