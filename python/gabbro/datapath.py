# where a split output's binary goes, and how to walk back from it.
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
'''
where a split output's binary goes, and how to walk back from it.

The mirror under GB_DATAPATH is invertible by construction (ADR 0013):
a header under the user's home maps to <root>/myhome/<rest>/<name>@,
anything else to <root>/<real absolute dir>/<name>@, and both steps
undo exactly. That is what makes "where is my binary" a lookup and
"what is orphaned" a walk rather than a guess. The C writer states the
same rule in src/libgb/file.c (plan_mirror); this is the python side,
shared by rsf.create and by gb orphans. Standard library only.
'''
import os
import pwd
from pathlib import Path

HOME_TAG = 'myhome'
WARNING  = ('DONT WORK HERE! correct practice is to work in a project, '
            'home, or other backed-up directory. DONT LOSE YOUR '
            'SCRIIIIIPPPPTTTTSSSSSSSSS!')


def root():
    '''GB_DATAPATH as a resolved Path, or None when unset.'''
    r = os.environ.get('GB_DATAPATH')
    return Path(r) if r else None


def home():
    return Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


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
    hm   = home()
    try:
        sub = Path(HOME_TAG) / hdir.relative_to(hm)
    except ValueError:
        sub = Path(*hdir.parts[1:])
    out = root / sub / (hdr.name + '@')
    out.parent.mkdir(parents=True, exist_ok=True)
    return out, note


def invert(binary, root):
    '''the header a mirrored binary belongs to, exactly.'''
    rel = Path(binary).resolve().relative_to(Path(root).resolve())
    if not rel.name.endswith('@'):
        raise ValueError(f'{binary} is not a mirrored binary')
    name = rel.name[:-1]
    if rel.parts[0] == HOME_TAG:
        return home() / Path(*rel.parts[1:-1]) / name
    return Path('/') / Path(*rel.parts[:-1]) / name


def _in_value(header):
    '''the in= of a header, or None when unreadable or unbound. the
    parser is the key's (flow.cache.in_value): mid-line and
    single-quoted bindings the library reads are read here too, so a
    live binary is never reported detached (review 2026-09-26, 1.5).
    imported on the call, since the flow package imports this one.'''
    from .flow.cache import in_value
    try:
        with open(header, 'rb') as f:
            head = f.read(1 << 20).split(b'\x0c\x0c\x04', 1)[0]
        text = head.decode('ascii')
    except (OSError, UnicodeDecodeError):
        return None
    return in_value(text)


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
            inv = _in_value(Path(e.path))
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
    from .flow.cache import HDR_MAX, rsf_binary
    out, n = {}, 0
    for dirpath, dirnames, files in os.walk(top):
        dirnames.sort()
        for name in sorted(files):
            p = Path(dirpath) / name
            try:
                if not p.is_file() or p.stat().st_size > HDR_MAX:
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


def scan(root):
    '''every binary under the root, classified: (binary, header,
    status, size). status is one of
        ok        the header exists and its in= names this binary
        renamed   the header at the mirror's path is gone, but another
                  header beside it names this binary (mv keeps in=)
        orphan    the header is gone and nothing beside it names this
        detached  the header exists but names another binary
        misplaced a header or sidecar, i.e. work living under the root
        foreign   anything else that is not a mirrored binary
    only orphan and detached are stale. a renamed header's binary is
    in use and sits at the wrong mirror path; the header's in= is the
    record, the mirror is the index.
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
            h = invert(b, root)
            if not h.exists():
                c = _claimant(b, h.parent, claim)
                out.append((b, c, 'renamed', size) if c is not None
                           else (b, h, 'orphan', size))
                continue
            inv = _in_value(h)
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
