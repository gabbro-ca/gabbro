# where a split output's binary goes, and how to walk back from it.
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
where a split output's binary goes, and how to walk back from it.

The mirror under GB_DATAPATH is invertible by construction (ADR 0013):
a header under the user's home maps to <root>/myhome/<rest>/<name>@,
anything else to <root>/<real absolute dir>/<name>@, a first component
of myhome, alone or followed by underscores, taking one underscore
more outside the home (issue #174), and both steps undo exactly. That
is what makes "where is my binary" a lookup and "what is orphaned" a
walk rather than a guess. With no home (no passwd entry, an empty home,
or one realpath cannot resolve, where the C writer finds none) every
directory is anything else, and a binary under <root>/myhome reads
back to no header (issue #219). The C writer states the same rule in
src/libgb/file.c (gb_mirror_path); this is the python side, shared by
rsf.create and by gb orphans. Standard library only.
'''
import os
import pwd
from pathlib import Path

from .header import HEADER_MAX, SEPARATOR, decode, in_value

HOME_TAG = 'myhome'
WARNING  = ('is under GB_DATAPATH, where binaries live and work does not; '
            'keep headers and scripts in a backed-up directory')


def root():
    '''GB_DATAPATH as a resolved Path, or None when unset.'''
    r = os.environ.get('GB_DATAPATH')
    return Path(r) if r else None


class NoHome(ValueError):
    '''a binary under <root>/myhome asked back with no home. a
    ValueError, so what passes over invert's other refusals (gb repro)
    passes over this one too (issue #219).'''


def home():
    '''the home as the C writer finds it (src/libgb/file.c,
    plan_mirror): the passwd entry's home as realpath resolves it, or
    None when there is no entry, its home is empty, or realpath cannot
    resolve it, so the two writers put one header's binary in one
    place (issue #219, ADR 0013 amended 2026-12-03). the rule (place)
    takes None as no home.'''
    try:
        hm = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return None
    if not hm:
        return None
    try:
        return Path(os.path.realpath(hm, strict=True))
    except OSError:
        return None


def _tagged(part):
    '''whether a first component is the home tag alone or followed by
    underscores: outside the home it takes one underscore more.'''
    return part.startswith(HOME_TAG) and not part[len(HOME_TAG):].strip('_')


def place(hdir, hm):
    '''where the mirror puts the resolved directory hdir, relative to
    the root, with hm the resolved home or None: myhome and the rest
    for a directory under the home, the directory's own parts for any
    other (ADR 0013), except that outside the home a first part of
    myhome, alone or followed by underscores, takes one underscore
    more, so a real /myhome/x goes to myhome_/x and never meets
    $HOME/x (issue #174, ADR 0013 amended 2026-12-02). under the home
    means the home itself or a path with a slash after it, as in C, so
    a home of / holds only / (ADR 0013 amended 2026-12-03). the
    writer's rule apart from the writer and the passwd entry;
    src/libgb/file.c states it too (gb_mirror_path), and
    src/libgb/tests/test_file.c and tests/flow/test_recovery.py hold
    the two to one table.'''
    if hm is not None and (hdir == hm or str(hdir).startswith(str(hm) + '/')):
        return Path(HOME_TAG) / hdir.relative_to(hm)
    parts = hdir.parts[1:]
    if parts and _tagged(parts[0]):
        parts = (parts[0] + '_',) + parts[1:]
    return Path(*parts)


def mirror(header, root):
    '''(binary path, note): where the binary of `header` goes under
    `root`, and a warning when the header itself sits under the root,
    which is where binaries live and not where work belongs. the root
    is created and resolved; the header's directory is resolved.'''
    root = Path(root)
    if not root.is_absolute():
        raise ValueError(f'GB_DATAPATH must be an absolute path, not {str(root)!r}')
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    hdr  = Path(header)
    hdir = hdr.resolve().parent
    note = WARNING if (hdir == root or root in hdir.parents) else None
    sub  = place(hdir, home())
    out  = root / sub / (hdr.name + '@')
    ## made one by one and each held to being a directory and not a
    ## symbolic link, as the C writer does (mirror_dirs): the path
    ## mirrors a resolved one, so no link belongs in it, and one
    ## planted under a root someone else can write to would send the
    ## binary wherever it points.
    d = root
    for part in sub.parts:
        d = d / part
        try:
            os.mkdir(d)
        except FileExistsError:
            pass
        if d.is_symlink():
            raise ValueError(f"'{d}' under GB_DATAPATH is a symbolic link, "
                             f"and a binary is never written through one")
        if not d.is_dir():
            raise ValueError(f"'{d}' under GB_DATAPATH is not a directory")
    return out, note


def invert(binary, root):
    '''the header a mirrored binary belongs to, exactly. a binary under
    <root>/myhome reads back through the home, so with no home (home()
    is None) it reads back to no header and is refused with NoHome
    (issue #219). the path read is the binary's own: its directory is
    resolved and its name is kept, so a symbolic link at the name
    reads back to the header its own path names, never its target's
    (issues #327, #339).'''
    b   = Path(binary)
    rel = (b.parent.resolve() / b.name).relative_to(Path(root).resolve())
    if not rel.name.endswith('@'):
        raise ValueError(f'{binary} is not a mirrored binary')
    name = rel.name[:-1]
    if rel.parts[0] == HOME_TAG:
        hm = home()
        if hm is None:
            raise NoHome(f'{binary} is under {HOME_TAG}, which reads back '
                         f'through the home, and there is no home: no '
                         f'passwd entry, an empty home, or one that does '
                         f'not resolve')
        return hm / Path(*rel.parts[1:-1]) / name
    parts = rel.parts[:-1]
    if parts and _tagged(parts[0]):
        parts = (parts[0][:-1],) + parts[1:]
    return Path('/') / Path(*parts) / name


def _read_in_value(header):
    '''the in= of a header, or None when unreadable or unbound. the
    parser is the reader's (gabbro.header), as it is the key's, so a
    live binary is never reported detached and a prose line that
    mentions in= binds nothing (review 2026-09-26, 1.5; review
    2026-10-10, P2). named apart from gabbro.header.in_value, which
    parses text and never touches a file (outside review
    2026-10-15, N10).'''
    try:
        with open(header, 'rb') as f:
            head = f.read(HEADER_MAX).split(SEPARATOR, 1)[0]
    except OSError:
        return None
    if b'\x00' in head:
        return None
    return in_value(decode(head))


def _claimant(binary, hdir, memo):
    '''a header in the directory the mirror inverts to whose in=
    names this binary, or None. `mv a.rsf b.rsf` keeps the in=
    inside b.rsf, so a.rsf@ is in use whatever the mirror path says;
    without this a renamed header's binary read as an orphan and
    --remove deleted it (review 2026-09-25, 4.1). one directory
    listing per directory, memoized across the walk.'''
    if hdir not in memo:
        table = {}
        try:
            entries = sorted(os.scandir(hdir), key=lambda e: e.name)
        except OSError:
            entries = []
        for e in entries:
            if e.name.endswith('@') or e.name.endswith('.prov.json'):
                continue
            try:
                if not e.is_file():
                    continue
            except OSError:
                continue
            inv = _read_in_value(Path(e.path))
            if inv is None or inv == 'stdin':
                continue
            target = Path(inv) if os.path.isabs(inv) else Path(e.path).parent / inv
            try:
                table[target.resolve()] = Path(e.path)
            except OSError:
                continue
        memo[hdir] = table
    try:
        return memo[hdir].get(binary.resolve())
    except OSError:
        return None


def named_binaries(top='.'):
    '''every binary a readable header under `top` names, and how many
    headers were read: ({resolved binary: header}, count). a header
    is recognised by its structure (ADR 0026: n1, esize or
    data_format, and in=, the key's own test), wherever it sits and
    whatever its name, dot-directories included; a file larger than
    a header can be is not read, and a packed file names no binary.
    symlinked directories are not followed, so a link cycle cannot
    loop. this is the index `gb orphans --remove` consults before it
    removes anything: a binary any readable header names is in use,
    whatever the mirror says (review 2026-09-26, E14).'''
    from .flow.cache import rsf_binary
    out, n = {}, 0
    for dirpath, dirnames, files in os.walk(top):
        dirnames.sort()
        for name in sorted(files):
            p = Path(dirpath) / name
            try:
                if not p.is_file() or p.stat().st_size > HEADER_MAX:
                    continue
            except OSError:
                continue
            b = rsf_binary(p)
            if b is None:
                continue
            n += 1
            try:
                out.setdefault(b.resolve(), p.resolve())
            except OSError:
                continue
    return out, n


def missing_binaries(top='.'):
    '''every split header under `top` whose binary is missing, the
    reverse of what scan answers: after a scratch purge the binaries
    under GB_DATAPATH are gone and their headers are left (issue
    #305). a list of (header, binary), both as found, sorted by the
    walk. a header is recognised as named_binaries recognises one; a
    packed file names no binary and is never listed. symlinked
    directories are not followed.

    Args:
        top (str): the directory to walk.

    Returns:
        (list): (header, binary) pairs, one per header whose binary
            does not exist.
    '''
    from .flow.cache import rsf_binary
    out = []
    for dirpath, dirnames, files in os.walk(top):
        dirnames.sort()
        for name in sorted(files):
            p = Path(dirpath) / name
            try:
                if not p.is_file() or p.stat().st_size > HEADER_MAX:
                    continue
            except OSError:
                continue
            b = rsf_binary(p)
            if b is not None and not b.exists():
                out.append((p, b))
    return out


def scan(root):
    '''every binary under the root, classified: (binary, header,
    status, size). status is one of
        ok         the header exists and its in= names this binary
        renamed    the header at the mirror's path is gone, but another
                   header beside it names this binary (mv keeps in=)
        orphan     the header is gone and nothing beside it names this
        detached   the header exists but names another binary
        unreadable the header's in= cannot be read; or, with no home,
                   a binary under <root>/myhome, which reads back to
                   no header (issue #219)
        misplaced  a header or sidecar, i.e. work living under the root
        foreign    anything else that is not a mirrored binary, a
                   <name>@ that is a symbolic link among them: no
                   writer makes one (issues #327, #339)
    only orphan and detached are stale. a renamed header's binary is
    in use and sits at the wrong mirror path; the header's in= is the
    record, the mirror is the index. a binary under myhome with no
    home is never stale: its header may be under the home of the
    entry that wrote it, so --remove never takes it.
    '''
    root  = Path(root).resolve()
    out   = []
    claim = {}
    for dirpath, dirnames, files in os.walk(root):
        dirnames.sort()
        for name in sorted(files):
            b = Path(dirpath) / name
            try:
                size = b.stat().st_size
            except OSError:
                size = 0
            if not name.endswith('@'):
                kind = 'misplaced' if (name.endswith('.rsf') or
                                       name.endswith('.prov.json')) else 'foreign'
                out.append((b, None, kind, size))
                continue
            ## a <name>@ that is a symbolic link is no writer's: it is
            ## reported by its own path and never inverted or stale, and
            ## a target under the root is judged where the walk finds it
            if b.is_symlink():
                out.append((b, None, 'foreign', size))
                continue
            try:
                h = invert(b, root)
            except NoHome:
                out.append((b, None, 'unreadable', size))
                continue
            if not h.exists():
                c = _claimant(b, h.parent, claim)
                out.append((b, c, 'renamed', size) if c is not None
                           else (b, h, 'orphan', size))
                continue
            inv = _read_in_value(h)
            if inv is None:
                out.append((b, h, 'unreadable', size))
            elif inv == 'stdin':
                out.append((b, h, 'detached', size))
            else:
                target = Path(inv) if os.path.isabs(inv) else h.parent / inv
                try:
                    same = target.resolve() == b.resolve()
                except OSError:
                    same = False
                out.append((b, h, 'ok' if same else 'detached', size))
    return out


def human(n):
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if n < 1024 or unit == 'T':
            return f'{n:.0f}{unit}' if unit == 'B' else f'{n:.1f}{unit}'
        n /= 1024
