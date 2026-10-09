# the content cache, and the tiering that makes it usable at seismic
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated October 2026.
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
the content cache, and the tiering that makes it usable at seismic
scale.

Hashing a 200 GB input on every `run` is not a cache, it is a slow
copy. PLAN.md sect. 6.4 specifies three tiers:

  1. a stat fingerprint, (dev, inode, size, mtime_ns), remembered in
     sqlite. if it matches, the previously computed digest is reused
     and the file is never opened.
  2. a full content hash, computed only when the fingerprint misses.
  3. verify='hash', which skips tier 1 and rehashes regardless.

Tier 1 is a deliberate trade, and it has a blind spot: a file whose
content changes while its size and mtime stay identical will be missed.
Perturbation scenario 06 exercises exactly that, and asserts the
contract, which is that verify='hash' must catch what verify='stat'
may not. Pretending the blind spot does not exist would be worse than
having it.

BLAKE2b at 128 bits, from the standard library. PLAN names xxHash3 for
speed; that is a dependency, and tier 1 means full hashing is rare
enough that it has not earned one yet.

An rsf file is two files. The header names its binary with in=, and a
digest of the header alone certifies nothing about the bytes a tool
will actually read, which is how a binary edited behind an unchanged
header becomes a stale result nobody is told about. file_digest()
therefore resolves the sidecar and folds it in: the header in full,
the binary through the same tiering as any input (PLAN sect. 6.4).
Detection is conservative and structural: a small all-text file
binding in= alongside n1 and esize or data_format, so an opaque
binary input costs one bounded read and a coincidental in= in prose
classifies nothing. Structure is the only gate; binary state never
declassifies a header (the phase 3 gate's size-equality ruling).
'''
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

CHUNK     = 1 << 20
HDR_MAX   = 1 << 20          # GB_HDR_MAX in src/libgb/hdr.h: a header the
                             # library reads is a header the key follows
SEPARATOR = b'\x0c\x0c\x04'  # in=stdin: binary inline after this


def digester():
    '''the digest every content hash uses: blake2b at 128 bits. one
    definition, so a digest taken from the bytes as a file is written
    (proc.py's copy loop, ADR 0019) is the digest content_hash would
    compute by reading the file back.'''
    return hashlib.blake2b(digest_size=16)


def _i64(v):
    '''a u64 wrapped into sqlite's signed integer range, losslessly.
    scratch filesystems (lustre, at least) hand out device and inode
    numbers past 2^63, and the raw value overflows the bind.'''
    return v - (1 << 64) if v >= (1 << 63) else v

_IN_KEY = re.compile(r'''\bin[ \t]*=[ \t]*("[^"]*"|'[^']*'|\S+)''')

## a real header cannot lack its structure: n1, and esize or
## data_format, must be bound alongside in= before a file is treated
## as a header (the phase 3 gate's ruling). this kills the
## coincidental-text false positive. classification tightens on
## structure only, never on binary state: gating on binary size
## would let a truncated binary declassify its own header and
## reopen the hole scenarios a03/a04 closed.
_N1_KEY  = re.compile(r'\bn1[ \t]*=')
_FMT_KEY = re.compile(r'\b(esize|data_format)[ \t]*=')


def rsf_binary(path):
    '''the binary file an rsf header points at, or None.

    None means the path is self-contained: an opaque binary, an inline
    in=stdin file (whose binary the plain content hash already
    covers), no in= binding, or text without the structural keys that
    make it a header. a returned path may not exist, and the caller
    must treat that as a real answer, not skip it.
    '''
    p = Path(path)
    try:
        with open(p, 'rb') as f:
            head = f.read(HDR_MAX + 1)
    except OSError:
        return None
    if len(head) > HDR_MAX or SEPARATOR in head:
        return None
    try:
        text = head.decode('ascii')
    except UnicodeDecodeError:
        return None
    if not all(c.isprintable() or c in '\n\r\t' for c in text):
        return None
    if not (_N1_KEY.search(text) and _FMT_KEY.search(text)):
        return None
    val = in_value(text)
    if val is None or val == 'stdin' or val == '':
        return None
    q = Path(val)
    return q if q.is_absolute() else p.parent / q


def in_value(text):
    '''the in= binding of a header's text, unquoted, or None when it
    binds none: anywhere on a line, double- or single-quoted or bare,
    the last binding winning as history accumulates. the one parser
    for the key (rsf_binary) and for gb orphans (datapath), so the
    two never disagree about which binary a header names (review
    2026-09-26, 1.5).'''
    hits = _IN_KEY.findall(text)
    if not hits:
        return None
    val = hits[-1]
    if val[:1] in ('"', "'") and val[-1:] == val[:1]:
        val = val[1:-1]
    return val


class Cache:
    def __init__(self, path):
        self.path = str(path)
        try:
            self.conn = self._open()
        except sqlite3.DatabaseError:
            ## a corrupt cache may cost time, never correctness and
            ## never a crash. move it aside and start empty, which
            ## makes every task key a miss, which is a full rebuild.
            ## out loud: a silent full rebuild reads as a hang on
            ## real data.
            for extra in (f'{self.path}-wal', f'{self.path}-shm'):
                try:
                    os.unlink(extra)
                except FileNotFoundError:
                    pass
            os.replace(self.path, f'{self.path}.corrupt')
            print(f'warning: {self.path} was unreadable and was moved '
                  f'to {self.path}.corrupt; everything will rebuild',
                  file=sys.stderr)
            self.conn = self._open()
        ## within one plan() a path is asked about repeatedly. the
        ## fingerprint check is cheap but a syscall each time is not
        ## free at five thousand nodes.
        self._memo = {}

    def _open(self):
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript('''
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS fingerprint(
                path         TEXT PRIMARY KEY,
                dev          INTEGER,
                inode        INTEGER,
                size         INTEGER,
                mtime_ns     INTEGER,
                content_hash TEXT
            );
            CREATE TABLE IF NOT EXISTS task(
                task_key     TEXT PRIMARY KEY,
                output       TEXT,
                output_hash  TEXT,
                parts        TEXT,
                wall_ms      INTEGER,
                ts           INTEGER
            );
            -- the task table is keyed by the task key, so when a key
            -- changes there is nothing there to compare against. this
            -- remembers the last key each output was built with, which
            -- is what lets `why` say that j1 changed from 2 to 4
            -- instead of only that the key did not match.
            CREATE TABLE IF NOT EXISTS recent(
                output   TEXT PRIMARY KEY,
                task_key TEXT,
                parts    TEXT
            );
            ''')
            conn.commit()
        except sqlite3.DatabaseError:
            conn.close()
            raise
        return conn

    def close(self):
        self.conn.close()

    def forget(self):
        '''drop the in-process memo. the on-disk cache is untouched.'''
        self._memo.clear()

    def content_hash(self, path, verify='stat'):
        '''digest of a file's contents. raises FileNotFoundError if it
        is not there, which is a real answer and not a cache miss.
        verify='trust' returns a previously recorded digest without
        even a stat: the never-rehashed tier of PLAN sect. 6.4, for
        raw data the user has declared immutable. an unseen trusted
        file is hashed once, like any other. verify='trust_stat' is
        the same tier with a stat-only first fingerprint: an unseen
        file gets a digest of its path, size, and mtime and is never
        read, so a 124 GB cube costs a stat instead of minutes.
        verify='restat' is the trust_stat tier's answer to
        --verify=hash: the file is stat'ed and never read; one whose
        fingerprint still matches keeps its recorded digest, one
        that moved gets a fresh stat digest.'''
        memo_key = (path, 'stat')
        if verify not in ('hash', 'restat') and memo_key in self._memo:
            return self._memo[memo_key]
        if verify in ('trust', 'trust_stat'):
            row = self.conn.execute(
                'SELECT content_hash FROM fingerprint WHERE path=?',
                (path,)).fetchone()
            if row is not None:
                self._memo[memo_key] = row[0]
                return row[0]

        st  = os.stat(path)
        row = self.conn.execute(
            'SELECT dev,inode,size,mtime_ns,content_hash '
            'FROM fingerprint WHERE path=?', (path,)).fetchone()

        if verify in ('stat', 'restat') and row is not None and tuple(row[:4]) == (
                _i64(st.st_dev), _i64(st.st_ino),
                st.st_size, st.st_mtime_ns):
            self._memo[memo_key] = row[4]
            return row[4]

        h = digester()
        if verify in ('trust_stat', 'restat'):
            ## never the content: the user said it is immutable. the
            ## path is in, since two cubes can share size and mtime.
            h.update(f'{os.path.abspath(path)}\0{st.st_size}\0'
                     f'{st.st_mtime_ns}'.encode())
            digest = 'stat-' + h.hexdigest()
        else:
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(CHUNK), b''):
                    h.update(chunk)
            digest = h.hexdigest()

        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, _i64(st.st_dev), _i64(st.st_ino),
             st.st_size, st.st_mtime_ns, digest))
        self.conn.commit()
        self._memo[(path, 'stat')] = digest
        return digest

    def remember(self, path, digest):
        '''record a digest taken from the bytes as the file was
        written (ADR 0019) under the file's current fingerprint,
        exactly as content_hash would have after reading it back, so
        the next stat-tier lookup hits without a read. the caller
        vouches that every byte of the file passed through its
        digest and that the file is self-contained (no binary to
        fold in).'''
        st = os.stat(path)
        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, _i64(st.st_dev), _i64(st.st_ino),
             st.st_size, st.st_mtime_ns, digest))
        self.conn.commit()
        self._memo[(path, 'stat')] = digest

    def file_digest(self, path, verify='stat'):
        '''digest of everything the file stands for: the file itself,
        plus the binary when it is an rsf header. this is the
        digest the engine keys and verifies with, so that a binary
        edited behind an unchanged header can never read as up to
        date. raises FileNotFoundError for a named-but-missing binary,
        which is a real answer, exactly as for the file itself. a
        directory, a zarr store say, is digested whole (tree_digest).'''
        if os.path.isdir(path):
            return self.tree_digest(path, verify=verify)
        head = self.content_hash(path, verify=verify)
        memo_key = ('sidecar', path)
        if memo_key in self._memo:
            side = self._memo[memo_key]
        else:
            side = rsf_binary(path)
            self._memo[memo_key] = side
        if side is None:
            return head
        return f'{head}+{self.content_hash(str(side), verify=verify)}'

    def tree_digest(self, path, verify='stat'):
        '''digest of a directory standing as one input or output, a
        zarr store say (review 2026-10-08): every file under it, by
        its path relative to the directory and its content digest
        through the tiers, in sorted order, so a file added, removed,
        renamed, or edited anywhere in it moves the digest.'''
        h    = digester()
        root = Path(path)
        for d, dirs, files in os.walk(root):
            dirs.sort()
            for name in sorted(files):
                f = Path(d) / name
                h.update(f'{f.relative_to(root).as_posix()}\0'
                         f'{self.content_hash(str(f), verify=verify)}\0'
                         .encode())
        return 'tree-' + h.hexdigest()

    def get_task(self, key):
        try:
            row = self.conn.execute(
                'SELECT output, output_hash, parts, wall_ms FROM task '
                'WHERE task_key=?', (key,)).fetchone()
        except sqlite3.DatabaseError:
            ## an unreadable record is a miss, and a miss is a rebuild.
            ## the safe direction, never the silent one.
            return None
        return row

    def put_task(self, key, output, output_hash, parts, wall_ms):
        self.conn.execute(
            'INSERT OR REPLACE INTO task VALUES(?,?,?,?,?,?)',
            (key, output, output_hash, parts, wall_ms, int(time.time())))
        self.conn.execute(
            'INSERT OR REPLACE INTO recent VALUES(?,?,?)',
            (output, key, parts))
        self.conn.commit()

    def absorb_pending(self, reconcile=None):
        '''fold completion records written by out-of-process workers
        into the cache. cluster jobs never open this sqlite file
        (its locking is not trustworthy on the shared filesystems
        flows run on, so the cache keeps a single writer); each
        worker drops one json record beside it instead, and the
        driving side folds them in here, re-verifying the output
        digest first. a record that does not verify is discarded,
        which costs a rebuild, never a stale result. reconcile, when
        given, is callable(task name, key, parts, input paths) ->
        (key, parts): the driver's chance to bring its own view of a
        task in line with the worker's before the record is stored (a
        trusted input the worker read afresh, graph.Flow._reconcile).'''
        pend = Path(self.path).parent / 'pending'
        if not pend.is_dir():
            return 0
        n = 0
        for p in sorted(pend.glob('*.json')):
            try:
                rec   = json.loads(p.read_text())
                key   = rec['key']
                outp  = rec['output']
                want  = rec['output_hash']
                parts = rec['parts']
                wall  = int(rec['wall_ms'])
                name  = rec.get('task')
                ins   = rec.get('inputs')
            except (OSError, ValueError, KeyError, TypeError):
                p.unlink(missing_ok=True)
                continue
            try:
                have = self.file_digest(outp, verify='hash')
            except (FileNotFoundError, OSError):
                have = None
            if have == want and reconcile is not None:
                key, parts = reconcile(name, key, parts, ins)
            if have == want:
                self.put_task(key, outp, want,
                              json.dumps(parts, sort_keys=True,
                                         default=str), wall)
                n += 1
            p.unlink(missing_ok=True)
        return n

    def get_recent(self, output):
        '''the key and components this output was last built with,
        whatever they were. used only to explain a miss.'''
        try:
            return self.conn.execute(
                'SELECT task_key, parts FROM recent WHERE output=?',
                (output,)).fetchone()
        except sqlite3.DatabaseError:
            return None
