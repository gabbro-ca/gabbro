# the half of a task on another host that runs on that host.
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
the half of a task on another host that runs on that host (issue #550,
ADR 0081).

The engine copies this file into the task's directory on the host,
beside task.json (what to run), the task's inputs under work/ and
ext/, and for a python action the action and its parameters pickled,
and starts it there over ssh as `python3 -B gb_remote.py` in that
directory. It imports nothing of gabbro and needs the standard library
alone, of python 3.6 or newer, so a host needs gabbro only for a
tool's task.

Two processes. The parent says its pid on its first stdout line, so
gb status and gb cancel can find it, and starts the child in a session
of its own. It stops the child's whole process group when the driver
goes (its stdin, the ssh channel, closes: an interrupt, a dead driver,
a dropped connection) or when it is sent SIGTERM (gb cancel). When the
child ends it says, on its last stdout line, the facts of the run:
the host's name, its platform, the python and the packages the action
imported or the tools' own descriptions, the cards nvidia-smi names,
and every file the task wrote, which the engine then brings back. The
child runs the task in work/, as the flow's directory: a tool's
command line or pipeline, each program found on the host's PATH, or
the action called as the engine calls it, action(inputs, output,
params). Its stdout goes to stderr, so a print of an action is kept
with the task's log and the protocol lines stay alone on stdout.
'''
import json
import os
import pickle
import platform
import shutil
import signal
import socket
import subprocess
import sys
import sysconfig
import threading
import time
import traceback

SPEC  = 'task.json'
FACTS = 'facts.json'
ROOTS = ('work', 'ext')     # where the task's files are, in the bundle


def say(line):
    '''one protocol line on stdout, whole.'''
    sys.stdout.write(line + '\n')
    sys.stdout.flush()


def snapshot(roots):
    '''{path: (size, mtime)} of every file under the roots, the
    bytecode caches aside.'''
    seen = {}
    for r in roots:
        for dp, dns, fns in os.walk(r):
            dns[:] = [d for d in dns if d != '__pycache__']
            for fn in fns:
                p = os.path.join(dp, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                seen[p] = (st.st_size, st.st_mtime_ns)
    return seen


def gpus():
    '''the cards nvidia-smi names, as "name, driver" lines; [] when
    there is no nvidia-smi or it fails.'''
    smi = shutil.which('nvidia-smi')
    if smi is None:
        return []
    try:
        p = subprocess.run([smi, '--query-gpu=name,driver_version',
                            '--format=csv,noheader'],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           universal_newlines=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if p.returncode != 0:
        return []
    return [line.strip() for line in p.stdout.splitlines() if line.strip()]


def child_env(spec):
    '''the environment of the task: the engine's thread counts, the
    whole of this host's cpus for a task that takes all of them, and
    Host.path in front of PATH.'''
    env = dict(os.environ)
    env.update(spec.get('env') or {})
    if spec.get('cpus') == 0:
        n = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') \
            else (os.cpu_count() or 1)
        env['OMP_NUM_THREADS'] = env['GB_CPUS'] = str(n)
    if spec.get('path'):
        env['PATH'] = spec['path'] + os.pathsep + env.get('PATH', '')
    return env


def parent(here):
    '''start the child, watch the driver and the signals, and say the
    facts when it ends. returns the exit code.'''
    with open(SPEC) as fh:
        spec = json.load(fh)
    before = snapshot(ROOTS)
    proc   = []
    lock   = threading.Lock()

    def stop(code, why):
        ## the child's whole group: a tool's pipeline, or an action's
        ## own subprocesses, go with it
        with lock:
            sys.stderr.write(why + '\n')
            sys.stderr.flush()
            if proc and proc[0].poll() is None:
                try:
                    os.killpg(proc[0].pid, signal.SIGTERM)
                except OSError:
                    pass
                for _ in range(50):
                    if proc[0].poll() is not None:
                        break
                    time.sleep(0.1)
                else:
                    try:
                        os.killpg(proc[0].pid, signal.SIGKILL)
                    except OSError:
                        pass
            os._exit(code)

    signal.signal(signal.SIGTERM, lambda s, f: stop(
        143, 'stopped by a signal on this host (gb cancel, or a kill)'))
    say('gb-remote pid=%d host=%s' % (os.getpid(), socket.gethostname()))

    def watch():
        try:
            while sys.stdin.buffer.read(65536):
                pass
        except (OSError, ValueError):
            pass
        stop(129, 'the connection to the driver closed; the task is stopped')

    threading.Thread(target=watch, daemon=True).start()
    with lock:
        proc.append(subprocess.Popen(
            [sys.executable, '-B', os.path.join(here, 'gb_remote.py'),
             '--child'],
            stdin=subprocess.DEVNULL, stdout=sys.stderr.fileno(),
            env=child_env(spec), start_new_session=True))
    rc = proc[0].wait()
    facts = {}
    try:
        with open(FACTS) as fh:
            facts = json.load(fh)
    except (OSError, ValueError):
        pass
    facts['host']     = socket.gethostname()
    facts['platform'] = platform.platform()
    facts['gpus']     = gpus()
    if rc == 0:
        after = snapshot(ROOTS)
        facts['wrote'] = sorted(p for p, s in after.items()
                                if before.get(p) != s)
    say('gb-remote facts=' + json.dumps(facts, sort_keys=True))
    return rc


def stdlib(name, mod):
    '''whether a top-level module is the interpreter's own.'''
    names = getattr(sys, 'stdlib_module_names', None)
    if names is not None and name in names:
        return True
    f = getattr(mod, '__file__', None)
    if not f:
        return True
    f   = os.path.realpath(f)
    lib = os.path.realpath(sysconfig.get_paths()['stdlib'])
    return f.startswith(lib + os.sep) and 'site-packages' not in f \
        and 'dist-packages' not in f


def version_of(name, mod):
    '''a package's version: its __version__, else what its
    distribution says, else None.'''
    v = getattr(mod, '__version__', None)
    if isinstance(v, str):
        return v
    try:
        from importlib import metadata
    except ImportError:
        return None
    try:
        return metadata.version(name)
    except Exception:                                         # noqa: BLE001
        pass
    try:
        for dist in metadata.packages_distributions().get(name, []):
            return metadata.version(dist)
    except Exception:                                         # noqa: BLE001
        pass
    return None


def run_action(spec, bundle):
    '''import and call the action; the packages it brought in, with
    their versions, are the facts.'''
    import importlib.abc
    import importlib.util

    flowfile = spec.get('flowfile')

    class FlowFile(importlib.abc.MetaPathFinder):
        '''the flow file under the name the driver loaded it by.'''

        def find_spec(self, fullname, path=None, target=None):
            if fullname == 'gb_flowfile' and flowfile:
                return importlib.util.spec_from_file_location(
                    'gb_flowfile', os.path.join(bundle, flowfile))
            return None

    sys.meta_path.insert(0, FlowFile())
    sys.path[:0] = [os.path.join(bundle, r) for r in spec.get('paths', [])]
    before = set(sys.modules)
    try:
        with open(os.path.join(bundle, 'action.pkl'), 'rb') as fh:
            action = pickle.load(fh)
        with open(os.path.join(bundle, 'params.pkl'), 'rb') as fh:
            params = pickle.load(fh)
    except ImportError as exc:
        name = getattr(exc, 'name', None) or str(exc)
        hint = ''
        if spec.get('module') == 'gb_flowfile':
            hint = ('; an action defined in the flow file brings the flow '
                    "file's imports with it, gabbro.flow among them, and "
                    'one in a module beside the flow file brings only its '
                    'own')
        sys.stderr.write('the action needs the python module %s, which %s '
                         'on %s does not have: install it there, or give '
                         'Host(python=) an interpreter that has it%s\n'
                         % (name, sys.executable, socket.gethostname(), hint))
        return 3
    action(list(spec['inputs']), spec['output'], params)
    if not os.path.lexists(spec['output']):
        sys.stderr.write('its action returned without writing its output '
                         '%s\n' % spec['output'])
        return 1
    pkgs = {}
    for name in sorted({n.split('.')[0] for n in set(sys.modules) - before}):
        mod = sys.modules.get(name)
        f   = getattr(mod, '__file__', None) if mod is not None else None
        if mod is None or stdlib(name, mod) or name == 'gb_flowfile' or \
                (f and os.path.realpath(f).startswith(bundle + os.sep)):
            continue
        pkgs[name] = version_of(name, mod)
    with open(os.path.join(bundle, FACTS), 'w') as fh:
        json.dump({'python': platform.python_version(),
                   'executable': sys.executable, 'packages': pkgs}, fh)
    return 0


def run_tools(spec, bundle):
    '''the tool's command line, or the pipeline's stages with the last
    one's stdout to the output; each program on this host's PATH, and
    what its --describe says of it is the facts.'''
    stages = spec['stages']
    tools  = {}
    for argv in stages:
        prog = argv[0]
        if prog in tools:
            continue
        where = shutil.which(prog)
        if where is None:
            sys.stderr.write('%s is not on the PATH of %s (%s): install '
                             "gabbro's tools there, or name their directory "
                             'in Host(path=)\n'
                             % (prog, socket.gethostname(),
                                os.environ.get('PATH', '')))
            return 3
        fact = {'path': where}
        try:
            p = subprocess.run([where, '--describe'], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL,
                               universal_newlines=True, timeout=60)
            d = json.loads(p.stdout) if p.returncode == 0 else {}
            for k in ('tool_id', 'build_hash', 'version'):
                if d.get(k):
                    fact[k] = d[k]
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        tools[prog] = fact
    envs  = spec.get('stage_env') or [{}] * len(stages)
    procs = []
    out   = open(spec['output'], 'wb') if spec.get('pipe') else None
    prev  = subprocess.DEVNULL
    for i, argv in enumerate(stages):
        last = i == len(stages) - 1
        env  = dict(os.environ)
        env.update(envs[i])
        p = subprocess.Popen(
            argv, stdin=prev,
            stdout=(out if last and out is not None else
                    subprocess.DEVNULL if last else subprocess.PIPE),
            env=env)
        if prev is not subprocess.DEVNULL:
            prev.close()
        prev = p.stdout
        procs.append(p)
    rcs = [p.wait() for p in procs]
    if out is not None:
        out.close()
    if any(rcs):
        bad = [i for i, rc in enumerate(rcs) if rc not in (0, -13)]
        i   = bad[0] if bad else next(i for i, rc in enumerate(rcs) if rc)
        sys.stderr.write('stage %d (%s) exited %d\n'
                         % (i + 1, stages[i][0], rcs[i]))
        return 1
    with open(os.path.join(bundle, FACTS), 'w') as fh:
        json.dump({'python': platform.python_version(),
                   'executable': sys.executable, 'tools': tools}, fh)
    return 0


def child(bundle):
    '''the task, in work/.'''
    with open(os.path.join(bundle, SPEC)) as fh:
        spec = json.load(fh)
    os.chdir(os.path.join(bundle, 'work'))
    ## the engine makes the output's directory before a task runs
    os.makedirs(os.path.dirname(spec['output']) or '.', exist_ok=True)
    try:
        if spec['kind'] == 'tool':
            return run_tools(spec, bundle)
        return run_action(spec, bundle)
    except Exception as exc:                                  # noqa: BLE001
        traceback.print_exc()
        sys.stderr.write('%s: %s\n' % (type(exc).__name__, exc))
        return 1


def main():
    here = os.path.dirname(os.path.realpath(__file__))
    os.chdir(here)
    if sys.argv[1:] == ['--child']:
        return child(here)
    rc = parent(here)
    ## the watch thread is in a read of stdin, which an interpreter
    ## shutting down would wait on: the parent leaves at once
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)


if __name__ == '__main__':
    sys.exit(main())
