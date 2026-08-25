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
'''
import hashlib
import os
import sqlite3
import time

CHUNK = 1 << 20


class Cache:
    def __init__(self, path):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript('''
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
        self.conn.commit()
        ## within one plan() a path is asked about repeatedly. the
        ## fingerprint check is cheap but a syscall each time is not
        ## free at five thousand nodes.
        self._memo = {}

    def close(self):
        self.conn.close()

    def forget(self):
        '''drop the in-process memo. the on-disk cache is untouched.'''
        self._memo.clear()

    def content_hash(self, path, verify='stat'):
        '''digest of a file's contents. raises FileNotFoundError if it
        is not there, which is a real answer and not a cache miss.'''
        memo_key = (path, verify)
        if verify == 'stat' and memo_key in self._memo:
            return self._memo[memo_key]

        st  = os.stat(path)
        row = self.conn.execute(
            'SELECT dev,inode,size,mtime_ns,content_hash '
            'FROM fingerprint WHERE path=?', (path,)).fetchone()

        if verify == 'stat' and row is not None and tuple(row[:4]) == (
                st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns):
            self._memo[memo_key] = row[4]
            return row[4]

        h = hashlib.blake2b(digest_size=16)
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(CHUNK), b''):
                h.update(chunk)
        digest = h.hexdigest()

        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, digest))
        self.conn.commit()
        self._memo[(path, 'stat')] = digest
        return digest

    def get_task(self, key):
        row = self.conn.execute(
            'SELECT output, output_hash, parts, wall_ms FROM task '
            'WHERE task_key=?', (key,)).fetchone()
        return row

    def put_task(self, key, output, output_hash, parts, wall_ms):
        self.conn.execute(
            'INSERT OR REPLACE INTO task VALUES(?,?,?,?,?,?)',
            (key, output, output_hash, parts, wall_ms, int(time.time())))
        self.conn.execute(
            'INSERT OR REPLACE INTO recent VALUES(?,?,?)',
            (output, key, parts))
        self.conn.commit()

    def get_recent(self, output):
        '''the key and components this output was last built with,
        whatever they were. used only to explain a miss.'''
        return self.conn.execute(
            'SELECT task_key, parts FROM recent WHERE output=?',
            (output,)).fetchone()
