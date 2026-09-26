# one gb run at a time per flow (docs/design/pet-peeves.md, 15).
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
one gb run at a time per flow (docs/design/pet-peeves.md, 15).

Two runs on one flow would plan against the same cache and write
the same outputs at once. The second is refused, not queued: a
concurrent run is nearly always a stale terminal or a script
submitted twice, a silent wait reads as a hang, the local pool
already has --jobs for parallelism, and the submit-and-exit
executor has nothing to wait for.

The lock is a file created atomically in the workdir, beside the
cache, holding who took it: host, pid, start time, command. It is
removed when the run ends, however it ends. A lock whose pid is
dead on this host is taken over with a note. A lock from another
host cannot be checked from here and is honoured; the refusal
names the host and the file, and removing the file by hand is the
whole recovery. Reporting verbs never take the lock, so gb plan
and gb status answer while a run is live. Cluster workers never
take it either: they never open the cache (ADR 0011).
'''
import json
import os
import signal
import socket
import sys
import time
from pathlib import Path

LOCK = 'run.lock'


class LockHeld(Exception):
    pass


class RunLock:
    def __init__(self, workdir, verb, argv=None):
        self.path = Path(workdir) / LOCK
        self.verb = verb
        self.argv = list(sys.argv[1:] if argv is None else argv)
        self.held = False
        self._prev = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ## the record is written in full to a private file and then
        ## linked into place: the link is atomic and fails if the name
        ## exists, so a second run never sees a lock that is there but
        ## not yet written (the playground caught that window once).
        tmp = self.path.with_name(f'{LOCK}.{os.getpid()}')
        tmp.write_text(json.dumps(
            {'host':    socket.gethostname(),
             'pid':     os.getpid(),
             'started': time.strftime('%Y-%m-%d %H:%M:%S'),
             'command': 'gb ' + ' '.join(self.argv)}))
        try:
            for attempt in (0, 1):
                try:
                    os.link(tmp, self.path)
                except FileExistsError:
                    holder, ino = self._holder()
                    if attempt == 0 and self._dead(holder):
                        self._take_over(holder, ino)
                        continue
                    raise LockHeld(self._message(holder))
                self.held = True
                break
        finally:
            tmp.unlink(missing_ok=True)
        if self.held:
            ## a SIGTERM (scancel, a closed terminal's hangup follow-up)
            ## must release the lock like any other exit does.
            if signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
                self._prev = signal.signal(signal.SIGTERM, _terminate)
            return
        raise LockHeld(self._message(self._holder()[0]))

    def _take_over(self, holder, ino):
        '''move a dead holder's lock out of the way. two runs that both
        read the dead pid would each unlink and each link, the second
        unlink removing the first's fresh lock, and both would hold
        the flow (review 2026-09-26, 1.8). a rename is atomic and
        succeeds for one of them: the other finds the name gone, and
        its link then either takes the free name or meets the
        winner's live lock. the file moved is checked by inode
        against the one whose pid was read; a newer lock linked in
        between is put back and left to the second attempt.'''
        stale = self.path.with_name(f'{LOCK}.stale.{os.getpid()}')
        try:
            os.rename(self.path, stale)
        except FileNotFoundError:
            return
        try:
            moved = os.stat(stale).st_ino == ino
        except OSError:
            moved = False
        if moved:
            print(f'note: {self.path} was left by pid {holder["pid"]} on '
                  f'{holder["host"]}, which is no longer running; taking '
                  f'over', file=sys.stderr)
        else:
            try:
                os.link(stale, self.path)
            except FileExistsError:
                pass
        stale.unlink(missing_ok=True)

    def release(self):
        if not self.held:
            return
        self.held = False
        if self._prev is not None:
            signal.signal(signal.SIGTERM, self._prev)
            self._prev = None
        self.path.unlink(missing_ok=True)

    def _holder(self):
        '''who holds the lock, and the inode of the file that says so,
        read together so a takeover can tell the file it read from
        one linked since.'''
        try:
            with open(self.path) as f:
                text = f.read()
                ino  = os.fstat(f.fileno()).st_ino
            d = json.loads(text)
            return {'host':    str(d.get('host', '?')),
                    'pid':     int(d['pid']),
                    'started': str(d.get('started', '?')),
                    'command': str(d.get('command', '?'))}, ino
        except (OSError, ValueError, KeyError, TypeError):
            return {'host': '?', 'pid': None, 'started': '?',
                    'command': '?'}, None

    def _dead(self, holder):
        '''only a pid on this host can be checked; anywhere else, and
        an unreadable lock, count as alive.'''
        if holder['pid'] is None or holder['host'] != socket.gethostname():
            return False
        try:
            os.kill(holder['pid'], 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        return False

    def _message(self, holder):
        if holder['pid'] is None:
            return (f'another gb run may hold this flow: {self.path} '
                    f'exists but cannot be read; remove it if no run '
                    f'is live')
        where = (f'pid {holder["pid"]} on {holder["host"]}, '
                 f'since {holder["started"]}')
        if holder['host'] != socket.gethostname():
            tail = (f'that is another host, so it cannot be checked '
                    f'from here; if it is dead, remove {self.path}')
        else:
            tail = f'wait for it, or if it is dead remove {self.path}'
        return (f'another gb run holds this flow: {holder["command"]} '
                f'({where}); {tail}')


def _terminate(signum, frame):
    raise SystemExit(128 + signum)
