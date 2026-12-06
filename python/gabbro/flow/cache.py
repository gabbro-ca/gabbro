# the content cache, and the tiering that makes it usable at seismic
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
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

A filesystem gives every write in one step of its clock the same
time, and the step is its own: nanoseconds on APFS, 10 ms on exFAT,
a whole second on HFS+. A fingerprint taken in the step of the file's
time is kept through a rewrite in place at the same size in that
step, with nothing put back, a false-negative rebuild (issue #221,
ADR 0008). A whole-second time is therefore kept in a fingerprint
only once the clock is two seconds past it (settled()); until then
the row holds the digest without a time, which no stat matches, so
the next look reads the file and stores its fingerprint afresh. A
time with a fraction of a second is kept at once, which takes the
step to be finer than the gap between a fingerprint and a later
write; where it is coarser (exFAT), such a rewrite is still missed
until verify='hash'.

Where every time is a whole second, a look within two seconds of a
file's time reads it and still keeps no time, so the file is read
again at the next look. Before a file of SETTLE_BYTES (512 MiB) or
more is read, the stat tier therefore waits until the clock is
SETTLE_NS past the file's time, two seconds at most, then stats the
file and reads it (await_settled, issue #336): the fingerprint keeps
its time, and the file is read once, not again at the next plan. The
time rule is as it was. The time kept is that of a stat taken after
the wait, with the clock two seconds past it, and the read follows
that stat, so a rewrite during the wait is what is read and a rewrite
after it moves the time. A smaller file is not waited for, since
reading it again costs less than the wait: the line is where a read
at 250 MB/s, the rate of a 60 GB output read in four minutes, lasts
as long as the longest wait, and it is a constant here, not a
setting. remember() does not wait either: its digest was taken as the
file was written, before any wait, so a rewrite during the wait in
the second of the file's time would be kept under the digest of the
bytes it replaced. Its row gets no time, and the first look reads the
file, once.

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
binding in= alongside an axis, as the readers ask of a header, so an
opaque binary input costs one bounded read and a coincidental in= in
prose classifies nothing. Structure is the only gate; binary state never
declassifies a header (the phase 3 gate's size-equality ruling).
'''
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from ..header import HEADER_MAX, SEPARATOR, decode, is_header, parse_header

CHUNK     = 1 << 20
HDR_MAX   = HEADER_MAX       # GB_HDR_MAX in src/libgb/hdr.h: a header the
                             # library reads is a header the key follows
## how long an output a job has written may stay out of sight here
## (issue #233). on a home served by NFS a file a compute node has just
## written can be invisible by name on the login node for tens of
## seconds (21.7 s measured on wendian, 59 s seen), so a completion
## record whose output cannot be found yet is kept and tried again at
## the next driving verb, and an output the srun driver must stat is
## waited for, each for this long before it is given up out loud.
VISIBLE_WAIT = 120.0          # [s]
SETTLE_NS = 2 * 10**9        # [ns] how far the clock passes a whole-second
                             # time before that time tells a later write
SETTLE_BYTES = 1 << 29       # [B] the size from which a file is waited
                             # for until its time has settled (#336)


def settled(mtime_ns, now_ns):
    '''whether a fingerprint taken at now_ns may keep the file's time
    mtime_ns, that is, whether a write after now_ns would move that
    time (issue #221). a filesystem that keeps whole seconds gives
    every write in one second the same time, so a whole-second time
    may be kept only once the clock is SETTLE_NS past it: the second
    it names, and one more for a filesystem clock up to a second
    behind this one or a filesystem that keeps two-second times. a
    time with a fraction of a second may be kept at once, which takes
    the filesystem's clock to step finer than the gap between the
    fingerprint and a later write; where it steps coarser (exFAT keeps
    10 ms), a write in the step of mtime_ns keeps that time.'''
    return mtime_ns % 10**9 != 0 or mtime_ns + SETTLE_NS <= now_ns


def await_visible(path, wait=None):
    '''
    The stat of a file another node has just written, waited for.

    On NFS a file written by a compute node can be invisible by name
    here for tens of seconds (issue #233); a stat that finds nothing is
    tried again, more slowly each time, for up to `wait` seconds
    (VISIBLE_WAIT when not given) before the FileNotFoundError is let
    through.

    Args:
        path (str):   the file
        wait (float): [s] how long to keep trying

    Returns:
        os.stat_result: the file's stat.
    '''
    wait  = VISIBLE_WAIT if wait is None else wait
    until = time.monotonic() + wait
    pause = 0.05
    while True:
        try:
            return os.stat(path)
        except FileNotFoundError:
            if time.monotonic() + pause > until:
                raise
        time.sleep(pause)
        pause = min(pause * 2, 2.0)


def await_settled(path, st, now_ns):
    '''
    The stat of a file about to be read, taken once its time has
    settled when the file is large (issue #336).

    A file of SETTLE_BYTES or more whose whole-second time the clock
    has not yet passed by SETTLE_NS is waited for, at most SETTLE_NS,
    and its stat and the clock are taken again, so that the row the
    read ends in keeps its time (_kept) and the file is not read again
    at the next look. Any other file comes back as given: a small one,
    one whose time has settled, and one whose time is ahead of the
    clock, which no wait this short would settle. The time rule is
    settled()'s, unchanged: the caller keeps the time only through
    _kept, with the stat and the clock returned here, and reads the
    file after this returns.

    Args:
        path (str):          the file
        st (os.stat_result): its stat, taken after now_ns
        now_ns (int):        [ns] the clock before that stat

    Returns:
        tuple: the stat and the clock [ns] to take a fingerprint with.
    '''
    left = st.st_mtime_ns + SETTLE_NS - now_ns
    if (st.st_size < SETTLE_BYTES or settled(st.st_mtime_ns, now_ns)
            or left > SETTLE_NS):
        return st, now_ns
    stop = time.monotonic() + SETTLE_NS / 1e9
    while True:
        left = st.st_mtime_ns + SETTLE_NS - time.time_ns()   # [ns]
        room = stop - time.monotonic()                       # [s]
        if left <= 0 or room <= 0:
            break
        time.sleep(min(left / 1e9, room))
    now_ns = time.time_ns()
    return os.stat(path), now_ns


def _kept(st, now_ns):
    '''the time a fingerprint row keeps for a stat taken at now_ns:
    the file's, or None while that time could still be shared by a
    later write (settled). no stat matches a row without a time, so
    the next look at the file reads it.'''
    return st.st_mtime_ns if settled(st.st_mtime_ns, now_ns) else None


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
    if len(head) > HDR_MAX or SEPARATOR in head or b'\x00' in head:
        return None
    ## the reader's grammar and the reader's decoding (gabbro.header):
    ## a key binds only as the first token of a line, and a non-ascii
    ## byte in a unit or a label is a character, not a reason to leave
    ## the binary out of the key (review 2026-10-10, P1 and P2). the
    ## structural test is is_header: an axis and in=, what the readers
    ## ask of a header (issue #164), so a coincidental in= in prose
    ## classifies nothing, and binary state never declassifies a
    ## header (the phase 3 gate's size-equality ruling).
    hdr = parse_header(decode(head))
    if not is_header(hdr):
        return None
    val = hdr['in']
    if val == 'stdin' or val == '':
        return None
    q = Path(val)
    return q if q.is_absolute() else p.parent / q


class Cache:
    '''the content cache behind a flow: one sqlite file holding the
    stat fingerprints and content digests of every file the engine
    has looked at, the record of every task by its key, and the last
    key each output was built with. content_hash() and file_digest()
    are the tiers described above; get_task(), put_task() and
    get_recent() are the task record; absorb_pending() folds in what
    cluster workers wrote beside it. public attributes: path (the
    sqlite file) and conn (its connection).'''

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
        ## task names whose completion record absorb_pending kept
        ## because the output could not be found yet (issue #233)
        self.held  = set()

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
        that moved gets a fresh stat digest. a fingerprint is stored
        with its time only once settled() allows it; until then it is
        stored without one, and the stat tier reads the file at its
        next look (issue #221). a file of SETTLE_BYTES or more is
        therefore waited for before it is read, two seconds at most,
        until its time has settled (await_settled, issue #336), so it
        is read once and its fingerprint keeps its time.'''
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

        now = time.time_ns()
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
            st, now = await_settled(path, st, now)
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(CHUNK), b''):
                    h.update(chunk)
            digest = h.hexdigest()

        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, _i64(st.st_dev), _i64(st.st_ino),
             st.st_size, _kept(st, now), digest))
        self.conn.commit()
        self._memo[(path, 'stat')] = digest
        return digest

    def remember(self, path, digest):
        '''record a digest taken from the bytes as the file was
        written (ADR 0019) under the file's current fingerprint,
        exactly as content_hash would have after reading it back, so
        the next stat-tier lookup hits without a read; like
        content_hash, without the time until settled() allows it,
        when the next lookup reads the file. nothing is waited for
        here, as content_hash waits before a read (issue #336): the
        digest is older than any wait, so a rewrite during one, in
        the second of the file's time, would be kept under it. the
        caller vouches that every byte of the file passed through its
        digest and that the file is self-contained (no binary to fold
        in).'''
        now = time.time_ns()
        st  = await_visible(path)
        self.conn.execute(
            'INSERT OR REPLACE INTO fingerprint VALUES(?,?,?,?,?,?)',
            (path, _i64(st.st_dev), _i64(st.st_ino),
             st.st_size, _kept(st, now), digest))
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
        side = self.binary_of(path)
        if side is None:
            return head
        return f'{head}+{self.content_hash(str(side), verify=verify)}'

    def binary_of(self, path):
        '''the binary an rsf header names, or None (rsf_binary), read
        from the header once per plan: file_digest() folds it in, and
        the engine asks afterwards whether the binary of a raw input
        is still there (issue #237) without a second read.'''
        memo_key = ('sidecar', path)
        if memo_key not in self._memo:
            self._memo[memo_key] = rsf_binary(path)
        return self._memo[memo_key]

    def knows_binary(self, path):
        '''whether this plan has already read path for its binary.'''
        return ('sidecar', path) in self._memo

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
        self.held = set()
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
            missing = False
            try:
                have = self.file_digest(outp, verify='hash')
            except FileNotFoundError:
                have, missing = None, True
            except OSError:
                have = None
            ## an output not found may only be out of sight yet (issue
            ## #233): the record is kept for VISIBLE_WAIT from the time
            ## the worker wrote it, and given up after that, out loud.
            ## an output found with other bytes is discarded at once.
            if missing:
                try:
                    age = time.time() - p.stat().st_mtime
                except FileNotFoundError:
                    continue
                if age < VISIBLE_WAIT:
                    self.held.add(name or outp)
                    continue
                print(f'note: task {name}: its job completed, but its '
                      f'output {outp} has not been found here for '
                      f'{age:.0f} s; its record is given up and the task '
                      f'will run again', file=sys.stderr)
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
