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
    '''the in= of a header, or None when unreadable.'''
    try:
        with open(header, 'rb') as f:
            head = f.read(64 * 1024).split(b'\x0c\x0c\x04', 1)[0]
        text = head.decode('ascii')
    except (OSError, UnicodeDecodeError):
        return None
    val = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('in='):
            val = line[3:].strip().strip('"')
    return val


def scan(root):
    '''every binary under the root, classified: (binary, header,
    status, size). status is one of
        ok        the header exists and its in= names this binary
        orphan    the header is gone
        detached  the header exists but names another binary
        misplaced a header or sidecar, i.e. work living under the root
        foreign   anything else that is not a mirrored binary
    '''
    root = Path(root).resolve()
    out  = []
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
                out.append((b, h, 'orphan', size))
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
