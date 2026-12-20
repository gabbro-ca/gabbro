# a task on another host, reached by ssh.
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
a task on another host, reached by ssh (issue #550, ADR 0081).

A task whose Resources name a host (`Resources(host='gpu')`, a Host the
flow registered with f.host(), or an ssh destination as it is) runs
there, from the driver of the local pool or of srun steps:

1. a directory of its own is made on the host, under Host.workdir;
2. the task's inputs go there by rsync, each at the path the task
   names it by under work/ (a path outside the flow's directory under
   ext/, and the task told the new one), with the runner
   (remote_runner.py) and what to run (task.json); a python action
   also takes the source of the modules of the flow it was loaded with
   and itself, pickled, with its parameters;
3. the runner runs it over ssh, saying its pid first, which
   .gabbro/remote.json keeps for gb status and gb cancel while it
   runs;
4. every file the task wrote comes back by rsync into a directory
   under the workdir, and is moved into place;
5. the host's directory is removed. On a failure it is kept, and the
   error names it.

The task key is untouched: what ran is the code and the inputs the key
was taken from, wherever it ran. The host is lineage: the sidecar's
`host` is the host's own name, and `remote` holds the ssh destination,
the python and the packages the action imported, or each tool's
description, and the cards nvidia-smi names there.

Transport is the ssh and rsync on PATH, nothing else; a host needs
python3 and rsync, and gabbro's tools only for a tool's task.
'''
import dataclasses
import json
import os
import pickle
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .graph import ActionError, in_environment, seam_of
from .proc import BLAS_VARS, PY_THREADS, ProcError, ProcExecutor

RUNNER  = Path(__file__).with_name('remote_runner.py')
RECORDS = 'remote.json'             # under the workdir: tasks running away
SSH_OPT = ['-o', 'BatchMode=yes']   # never a prompt for a password
_LOCK   = threading.Lock()          # the records file, within a driver


class RemoteError(ProcError):
    '''a task on another host that could not be started, run, or
    brought back: one sentence naming the task and the host.'''


## ---- the record of what runs where -------------------------------------

def load_records(workdir):
    '''{task: record} of the tasks running on another host now: host,
    ssh, dir, pid, started, and the driver's host and pid.'''
    try:
        d = json.loads((Path(workdir) / RECORDS).read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write_records(workdir, d):
    f = Path(workdir) / RECORDS
    if not d:
        f.unlink(missing_ok=True)
        return
    tmp = f.with_name(f'{f.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(d, sort_keys=True, indent=1) + '\n')
    os.replace(tmp, f)


def _put_record(workdir, name, rec):
    with _LOCK:
        d = load_records(workdir)
        d[name] = rec
        _write_records(workdir, d)


def _drop_record(workdir, name):
    with _LOCK:
        d = load_records(workdir)
        if d.pop(name, None) is not None:
            _write_records(workdir, d)


def _ssh(dest, command, ssh='ssh', timeout=None, **kw):
    '''run one command on a host; the CompletedProcess.'''
    return subprocess.run([ssh, *SSH_OPT, dest, command],
                          stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, **kw)


def probe(records, ssh='ssh'):
    '''{task: (alive, detail)} for each record: alive True when its
    pid still runs on its host, False when it does not, None when the
    host cannot be asked (detail says why). one ssh per host.'''
    by_host = {}
    for name, r in records.items():
        by_host.setdefault(r['ssh'], []).append(name)
    out = {}
    for dest, names in by_host.items():
        pids = ' '.join(str(int(records[n]['pid'])) for n in names)
        cmd  = f'for p in {pids}; do kill -0 $p 2>/dev/null && echo $p; done'
        try:
            p = _ssh(dest, cmd, ssh=ssh, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            for n in names:
                out[n] = (None, f'cannot reach {dest}: {exc}')
            continue
        if p.returncode not in (0, 1):
            why = (p.stderr.strip().splitlines() or [f'exit {p.returncode}'])
            for n in names:
                out[n] = (None, f'cannot reach {dest}: {why[-1]}')
            continue
        live = set(p.stdout.split())
        for n in names:
            out[n] = (str(int(records[n]['pid'])) in live, '')
    return out


def cancel(records, ssh='ssh'):
    '''send SIGTERM to each record's runner on its host, which stops
    the task's whole process group; [(task, error or None)].'''
    done = []
    for name, r in sorted(records.items()):
        try:
            p = _ssh(r['ssh'], f'kill -TERM {int(r["pid"])}', ssh=ssh,
                     timeout=30)
            err = None if p.returncode == 0 else \
                (p.stderr.strip() or f'exit {p.returncode}')
        except (OSError, subprocess.SubprocessError) as exc:
            err = str(exc)
        done.append((name, err))
    return done


## ---- the executor --------------------------------------------------------

def _home_rel(path):
    '''a path on the host as ssh and rsync take it: ~/ dropped, since
    both start in the home directory.'''
    s = str(path)
    return s[2:] if s.startswith('~/') else s


class RemoteExecutor:
    '''runs a task on the host its Resources name (the module's
    docstring has the steps). run() returns the facts for the
    sidecar; the engine reads the output back and records it.'''

    def __init__(self, flow, ssh='ssh', rsync='rsync'):
        self.flow  = flow
        self.ssh   = ssh
        self.rsync = rsync

    ## ---- where each file goes ---------------------------------------

    @staticmethod
    def _place(path):
        '''a local path's place in the task's directory on the host,
        and how the task names it from work/, its working directory:
        a path inside this directory goes under work/ by its path from
        here; any other goes under ext/ by its absolute path.'''
        a   = os.path.abspath(str(path))
        rel = os.path.relpath(a, os.getcwd())
        if rel == '.':
            return 'work', '.'
        if not rel.startswith('..'):
            return f'work/{rel}', rel
        a = a.lstrip('/')
        return f'ext/{a}', f'../ext/{a}'

    def _mapper(self, task):
        '''{local spelling: spelling on the host} of every path the task
        names: its inputs, its output, and what it writes through a
        parameter that another task reads (Flow.side_outputs). any
        other string parameter goes as it is: a path on the host, say.'''
        names  = list(task.inputs) + [task.output]
        names += [p for p, t in self.flow.side_outputs().items() if t is task]
        return {n: self._place(n)[1] for n in names}

    @staticmethod
    def _swap(value, m):
        '''the value with each string a path of m swapped for its
        spelling on the host, through lists, tuples and dicts.'''
        if isinstance(value, str):
            return m.get(os.path.normpath(value), m.get(value, value))
        if isinstance(value, list):
            return [RemoteExecutor._swap(v, m) for v in value]
        if isinstance(value, tuple):
            return tuple(RemoteExecutor._swap(v, m) for v in value)
        if isinstance(value, dict):
            return {k: RemoteExecutor._swap(v, m) for k, v in value.items()}
        return value

    ## ---- what to run -------------------------------------------------

    def _code(self):
        '''(the flow file's place, the import roots' places, every
        source file to send): the python files of the modules loaded
        here that are not the environment (in_environment), the flow
        file among them, each at its place by _place.'''
        files, roots, flowfile = set(), set(), None
        for name, mod in list(sys.modules.items()):
            f = getattr(mod, '__file__', None)
            if (name == '__main__' or not f or not str(f).endswith('.py')
                    or in_environment(f)):
                continue
            fp = Path(f).resolve()
            if not fp.is_file():
                continue
            files.add(str(fp))
            if name == 'gb_flowfile':
                flowfile = self._place(fp)[0]
                continue
            depth = name.count('.') + (fp.name == '__init__.py')
            roots.add(self._place(fp.parents[depth])[0])
        return flowfile, sorted(roots), sorted(files)

    def _spec(self, task, host):
        '''(task.json as a dict, {bundle file: bytes} of the pickles)
        for the task, its paths spelled as on the host.'''
        res  = self.flow.resources_of(task)
        m    = self._mapper(task)
        cpus = 0 if res.takes_all else max(1, res.cpus)
        spec = {'schema': 'gabbro.remote/1', 'task': task.name,
                'inputs': [m[i] for i in task.inputs],
                'output': m[task.output], 'cpus': cpus,
                'path': host.path,
                'env': {**dict.fromkeys(BLAS_VARS, '1'),
                        'OMP_NUM_THREADS': str(cpus or 1),
                        'GB_CPUS': str(cpus or 1)}}
        blobs = {}
        if task.action is not None and not task.pipeline:
            spec['kind'] = 'action'
            try:
                blobs['action.pkl'] = pickle.dumps(task.action, protocol=4)
            except Exception as exc:                          # noqa: BLE001
                raise ActionError(
                    task.name, f'its action cannot be sent to host '
                    f'{host.name} ({exc}); an action that runs on another '
                    f'host is imported there by its name, so it is a '
                    f'function at the top level of a module (the flow file '
                    f'or a module beside it), or an instance of a class '
                    f'defined so') from None
            try:
                blobs['params.pkl'] = pickle.dumps(
                    self._swap(task.params, m), protocol=4)
            except Exception as exc:                          # noqa: BLE001
                raise ActionError(task.name, f'its params cannot be sent '
                                  f'to host {host.name}: {exc}') from None
            flowfile, roots, files = self._code()
            spec['flowfile'] = flowfile
            spec['paths']    = roots
            spec['module']   = getattr(task.action, '__module__', None)
            return spec, blobs, files
        spec['kind'] = 'tool'
        shadow = dataclasses.replace(
            task, inputs=[m[i] for i in task.inputs], output=m[task.output],
            params=self._swap(task.params, m),
            pipeline=(None if not task.pipeline else
                      [(t, self._swap(ps, m)) for t, ps in task.pipeline]))
        proc = ProcExecutor(self.flow)
        if shadow.pipeline:
            argvs, _ = proc._stages(shadow, shim=True)
            tools    = [t for t, _ in shadow.pipeline]
            spec['pipe'] = True
        else:
            argvs = [proc._start(shadow, shim=True)[0]]
            tools = [shadow.tool]
            spec['pipe'] = False
        ## each program by its name, found on the host's PATH
        spec['stages']    = [[os.path.basename(str(a[0]))]
                             + [str(x) for x in a[1:]] for a in argvs]
        ## a python-backed tool's threads held to the task's, a
        ## sibling's among them (its --describe names its module)
        spec['stage_env'] = [dict(PY_THREADS) if seam_of(t, self.flow._tool_named(t)) else {}
                             for t in tools]
        return spec, blobs, []

    ## ---- the steps -----------------------------------------------------

    def _fail(self, task, host, text):
        cls = ActionError if (task.action is not None and
                              not task.pipeline) else RemoteError
        return (cls(task.name, f'on host {host.name}: {text}')
                if cls is ActionError else
                cls(f'task {task.name}: on host {host.name}: {text}'))

    def _mkdir(self, task, host):
        safe = ''.join(c if c.isalnum() or c in '-_.' else '_'
                       for c in task.name) or 'task'
        top  = shlex.quote(_home_rel(host.workdir))
        p = _ssh(host.dest, f'mkdir -p -- {top} && mktemp -d '
                            f'{top}/{shlex.quote(safe)}.XXXXXXXX',
                 ssh=self.ssh)
        if p.returncode != 0 or not p.stdout.strip():
            raise self._fail(task, host, f'cannot make a directory under '
                             f'{host.workdir} by ssh to {host.dest} (exit '
                             f'{p.returncode}): {p.stderr.strip()}')
        return p.stdout.strip().splitlines()[-1]

    def _rsync(self, task, host, args, what, kept=None):
        argv = [self.rsync, '-a', '-e', ' '.join([self.ssh, *SSH_OPT]),
                *args]
        p = subprocess.run(argv, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True)
        if p.returncode != 0:
            raise self._fail(task, host, f'rsync of {what} failed (exit '
                             f'{p.returncode}): {p.stderr.strip()}'
                             + (f'; its directory {kept} on {host.dest} is '
                                f'kept' if kept else ''))

    def _send(self, task, host, rdir, spec, blobs, code):
        '''the runner, task.json, the pickles, the inputs and the code
        into the task's directory on the host.'''
        dest = f'{host.dest}:{rdir}/'
        with tempfile.TemporaryDirectory(prefix='gb-remote-') as stage:
            st = Path(stage)
            (st / 'work').mkdir()
            (st / 'ext').mkdir()
            shutil.copyfile(RUNNER, st / 'gb_remote.py')
            (st / 'task.json').write_text(json.dumps(spec, indent=1) + '\n')
            for name, data in blobs.items():
                (st / name).write_bytes(data)
            self._rsync(task, host, [f'{stage}/', dest], 'the task file')
            here, away = [], []
            for f in list(task.inputs) + list(code):
                place = self._place(f)[0]
                if place == 'work':
                    ## the flow's directory itself is no input to send
                    continue
                if place.startswith('work/'):
                    here.append(place[len('work/'):])
                else:
                    away.append(place[len('ext/'):])
            for root, rel, files in (('.', 'work', here), ('/', 'ext', away)):
                if not files:
                    continue
                lst = st / f'{rel}.list'
                lst.write_text(''.join(f'{x}\n' for x in sorted(set(files))))
                ## -L: an input that is a link goes as the file it names;
                ## -r: a directory (a store) goes whole, which
                ## --files-from does not imply
                self._rsync(task, host, ['-r', '-L', f'--files-from={lst}',
                                         f'{root}/' if root == '.' else root,
                                         f'{dest}{rel}/'],
                            'the inputs')

    def _start(self, host, rdir):
        py = host.python
        py = (f'"$HOME"/{shlex.quote(py[2:])}' if py.startswith('~/')
              else shlex.quote(py))
        cmd  = f'cd {shlex.quote(rdir)} && exec {py} -B gb_remote.py'
        errf = tempfile.TemporaryFile()
        ## stderr spools to a file, never to a pipe nobody drains
        return subprocess.Popen([self.ssh, *SSH_OPT, host.dest, cmd],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=errf), errf

    def _fetch(self, task, host, rdir, wrote):
        '''the files the task wrote, into a directory under the
        workdir and then into place; the output last.'''
        if not wrote:
            return
        tmp = Path(self.flow.workdir) / 'remote' / \
            f'{task.name}.{os.getpid()}.{threading.get_ident()}'
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        try:
            lst = tmp.with_name(tmp.name + '.list')
            lst.write_text(''.join(f'{w}\n' for w in wrote))
            self._rsync(task, host, [f'--files-from={lst}',
                                     f'{host.dest}:{rdir}/', f'{tmp}/'],
                        'the outputs', kept=rdir)
            out   = self._place(task.output)[0]
            later = []
            for w in wrote:
                if w == out or w.startswith(out + '/'):
                    later.append(w)
                    continue
                self._move(tmp / w, self._local(w))
            if later:
                ## the output, a file or a directory, whole
                local = Path(task.output)
                ProcExecutor._discard(task.output)
                self._move(tmp / out, local)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            Path(f'{tmp}.list').unlink(missing_ok=True)

    @staticmethod
    def _local(place):
        '''the local path of a place in the task's directory.'''
        if place.startswith('work/'):
            return Path(place[len('work/'):])
        return Path('/' + place[len('ext/'):])

    @staticmethod
    def _move(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        try:
            os.replace(src, dst)
        except OSError:
            shutil.move(str(src), str(dst))

    def _remove(self, host, rdir):
        '''the task's directory on the host; a failure is said, not
        raised: the result is here.'''
        p = _ssh(host.dest, f'rm -rf -- {shlex.quote(rdir)}', ssh=self.ssh)
        if p.returncode != 0:
            return (f'its directory {rdir} on {host.dest} was not '
                    f'removed: {p.stderr.strip()}')
        return None

    def run(self, task, gpus=None, cpus=None):
        '''run one task on its host; the facts for the sidecar. a
        failure leaves nothing at the output here and keeps the
        task's directory on the host, which the error names.'''
        host = self.flow.host_of(task)
        spec, blobs, code = self._spec(task, host)
        rdir = self._mkdir(task, host)
        wd   = self.flow.workdir
        try:
            self._send(task, host, rdir, spec, blobs, code)
        except BaseException:
            ## nothing ran there yet
            ProcExecutor._discard(task.output)
            self._remove(host, rdir)
            raise
        t0   = time.time()
        proc, errf = self._start(host, rdir)
        pid, facts = None, None
        try:
            for raw in proc.stdout:
                line = raw.decode(errors='replace').rstrip('\n')
                if line.startswith('gb-remote pid=') and pid is None:
                    pid, _, name = line[len('gb-remote pid='):].partition(
                        ' host=')
                    _put_record(wd, task.name, {
                        'host': host.name, 'ssh': host.dest, 'dir': rdir,
                        'pid': int(pid), 'node': name,
                        'started': time.strftime('%Y-%m-%d %H:%M:%S',
                                                 time.localtime(t0)),
                        'driver': {'host': platform.node(),
                                   'pid': os.getpid()}})
                elif line.startswith('gb-remote facts='):
                    facts = json.loads(line[len('gb-remote facts='):])
            rc = proc.wait()
        except BaseException:
            ## an interrupt here reached ssh too, whose channel closing
            ## stops the task on the host (remote_runner's watch)
            proc.kill()
            proc.wait()
            errf.close()
            _drop_record(wd, task.name)
            ProcExecutor._discard(task.output)
            raise
        finally:
            if proc.stdin is not None:
                proc.stdin.close()
        _drop_record(wd, task.name)
        errf.seek(0)
        err = errf.read()
        errf.close()
        if rc != 0 or facts is None:
            ProcExecutor._discard(task.output)
            log  = self._log(task, err)
            tail = err.decode(errors='replace').strip().splitlines()
            what = (f'{host.python} did not start there' if rc == 127 and
                    pid is None else f'exited {rc}')
            raise self._fail(task, host, f'{what}: '
                             f'{tail[-1] if tail else "(no stderr)"}; its '
                             f'directory {rdir} on {host.dest} is kept'
                             + (f'; the log is {log}' if log else ''))
        try:
            self._fetch(task, host, rdir, facts.pop('wrote', []))
        except BaseException:
            ProcExecutor._discard(task.output)
            raise
        if not os.path.lexists(task.output):
            raise self._fail(task, host, f'it ended well and wrote no '
                             f'{task.output}; its directory {rdir} on '
                             f'{host.dest} is kept')
        notes = self._tool_notes(task, host, facts)
        gone  = self._remove(host, rdir)
        if gone:
            notes.append(gone)
        chunk = err + b''.join(f'{n}\n'.encode() for n in notes)
        ProcExecutor(self.flow)._keep_stderr(task, [chunk])
        facts['ssh']  = host.dest
        facts['name'] = host.name
        return {'host': facts.pop('host', host.dest), 'remote': facts}

    def _tool_notes(self, task, host, facts):
        '''a line for each tool the host runs that is not this
        machine's build: the record is keyed by this machine's tool,
        and the sidecar names the host's.'''
        have  = facts.get('tools') or {}
        notes = []
        for t in spec_tools(task) if have else []:
            info = self.flow.tools.get(t)
            name = (os.path.basename(str(info.binary))
                    if info is not None and info.binary else t)
            mine   = getattr(info, 'build_hash', None)
            theirs = have.get(name, {}).get('build_hash')
            if mine and theirs and mine != theirs:
                notes.append(f'host {host.name} runs {name} build {theirs} '
                             f'and this machine build {mine}; the record '
                             f'is keyed by this machine\'s, and the sidecar '
                             f'names the host\'s')
        return notes

    def _log(self, task, err):
        '''the whole stderr of a task that failed on its host, kept
        under the workdir; the path, or None when it was blank.'''
        if not err.strip():
            return None
        logdir = Path(self.flow.workdir) / 'logs' / task.name
        logdir.mkdir(parents=True, exist_ok=True)
        path = logdir / f'remote-{time.strftime("%Y%m%dT%H%M%S")}.err'
        n = 1
        while path.exists():
            n += 1
            path = logdir / (f'remote-{time.strftime("%Y%m%dT%H%M%S")}'
                             f'-{n}.err')
        path.write_bytes(err)
        return path


def spec_tools(task):
    '''the tools a tool's task runs, in order.'''
    if task.pipeline:
        return [t for t, _ in task.pipeline]
    return [task.tool]
