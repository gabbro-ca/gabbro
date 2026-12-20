# the seam between the engine and a real tool.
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
the seam between the engine and a real tool.

Until this existed, everything the engine ever executed was a python
callable writing a mock binary, so the library, the tools, and the
engine were three separately correct components with no integration
between any of them, and that gap was invisible in every test result
(phase 1 review, sect. 5.3). This is the code that turns a Task into
`gbdd type=int a.rsf b.rsf` and runs it.

Two pieces. describe() reads a tool's own `--describe` report and
builds the ToolInfo the engine hashes into the task key, which is what
ToolInfo's docstring always said would ordinarily happen; the declared
parameter defaults come along, so stating a default and omitting it
produce the same key. ProcExecutor plugs into Flow.run(executor=...)
and runs each task as its tool's command line: parameters in key=value
form, then the inputs, then the output, which is the grammar every
tool shares. DispatchExecutor runs a flow of both kinds, a python
action in-process and every other task through ProcExecutor: the local
pool of gb run, and what Flow.run runs a flow with when given no
executor (issue #241).

A task that fails must not leave a plausible output behind: the engine
hashes whatever file is present, and a partial binary with a healthy
header would be recorded as this key's result and reported up to date
forever after. So on any failure the output and its sidecar are
removed before the error is raised. A task that succeeds and wrote on
stderr has it said on the driver's stderr, each line led by the task's
name, and kept whole under <workdir>/logs/<task>/ (_keep_stderr, issue
#245): a tool's warning is never thrown away.

A packed pipeline output is hashed as it is written (ADR 0019): the
last stage's stdout goes through a copy loop in the driver that
writes the file and digests the bytes as they pass, and the digest
rides back to the engine so a 60 GB output is never read a second
time. Everything else (a split layout, a stage that names the output
itself, a plain task whose tool writes its own file) is read back.

A python-backed tool (graph.PYTHON_SEAM) is not run through its
binary: the binary is a shim whose one job is to start python, and
the engine is python already (ADR 0046, the amendment of 2026-12-01).
seam_start() gives the command and the environment the shim would
have given, and the executor starts the tool's module itself, in a
process of its own as before. The task key is untouched: the tool's
identity is still its binary and its package's source.
'''
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import keys
from .cache import digester, rsf_binary
from .graph import (PYTHON_SEAM, ToolInfo, max_positional_inputs,
                    names_its_output, positional_inputs, run_action,
                    seam_of, seam_package, sibling_package)

## what the launcher hands python in place of `-m <module>`: PY_BOOT
## of src/cli/gbutil.c, line for line (scripts/check_seam.py holds the
## two to each other). the module is run as -m runs it, with the
## working directory taken off the front of sys.path first, so a
## gabbro/ or a numpy.py lying in a data directory is never imported,
## and an exception that escapes the module is one line naming the
## tool (GB_TOOL): an old python, a missing package, a missing file.
PY_BOOT = ("import sys, os\n"
           "if sys.path and sys.path[0] == '':\n"
           "    del sys.path[0]\n"
           "mod = sys.argv.pop(1)\n"
           "tool = os.environ.pop('GB_TOOL', '') or os.environ.get('GB_PREFIX', 'gb')\n"
           "here = '%s (python %d.%d.%d)' % ((sys.executable,) + tuple(sys.version_info[:3]))\n"
           "def say(msg):\n"
           "    print('%s: %s' % (tool, msg), file=sys.stderr)\n"
           "    sys.exit(1)\n"
           "try:\n"
           "    import runpy\n"
           "    runpy.run_module(mod, run_name='__main__', alter_sys=True)\n"
           "except (SystemExit, KeyboardInterrupt):\n"
           "    raise\n"
           "except Exception as exc:\n"
           "    if sys.version_info < (3, 11):\n"
           "        say('needs python 3.11 or newer, and the python3 found is ' + here +"
           " '; set GB_PYTHON to a newer one (docs/install.md)')\n"
           "    if isinstance(exc, ImportError) and getattr(exc, 'name', None):\n"
           "        pkg = exc.name.split('.')[0]\n"
           "        say('needs the python package %s, which ' % pkg + here +"
           " ' lacks: python3 -m pip install %s (docs/install.md),"
           " or set GB_PYTHON to a python3 that has it' % pkg)\n"
           "    if isinstance(exc, FileNotFoundError):\n"
           "        say('%s: no such file' % (exc.filename or exc))\n"
           "    raise\n")

## the options every tool takes, which a tool's declared parameters
## do not list (gabbro.cliargs.UNIVERSAL and the launcher's own three).
_UNIVERSAL = frozenset(('pack', 'verbose', 'input', 'output', 'out',
                        'binary', 'help', 'version', 'describe'))

COPY_BUF    = 1 << 20   # [bytes] the copy loop's read buffer
DRIVER_CPUS = 2         # cores the local budget leaves the driver
CGROUP_ROOT = '/sys/fs/cgroup'
PROC_CGROUP = '/proc/self/cgroup'

## the variables a BLAS reads its thread count from ahead of
## OMP_NUM_THREADS (OpenBLAS's, MKL's) or in its place (Accelerate's,
## which numpy's wheels for an Apple-silicon Mac are built on). every
## task gets 1 in each, so the bytes of a python tool's dense algebra
## do not depend on its cpus (issue #435, ruled 2026-12-13). an
## OpenBLAS built on OpenMP reads OMP_NUM_THREADS alone, so a
## python-backed tool's process gets PY_THREADS over the task's count
## as well, and sizes its own pool from GB_CPUS (decided 2026-12-13).
BLAS_VARS  = ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
              'VECLIB_MAXIMUM_THREADS')
PY_THREADS = {'OMP_NUM_THREADS': '1'}


class ProcError(RuntimeError):
    '''a tool that could not be found, described or run, or a task
    whose tool failed: one message naming the task or the binary and
    what went wrong.'''


## the tool versions already said to differ from the package's, so
## each is said once in a process (issue #169)
_VERSIONS_SAID = set()

## one task's stderr block at a time on the driver's stderr: the tasks
## of the local pool finish side by side (issue #245)
_SAY_LOCK = threading.Lock()


def _say_version(binary, name, version):
    '''say once on stderr when a tool of the core is not the package's
    version: the C tools and the python package are built and
    installed apart, so they can drift. a tool the package has no
    wrapper for is a sibling's, versioned with its own repository
    (ADR 0014), and is not compared. a flag, never a refusal, and
    nothing of it enters a task key (the tool's version is in its
    tool_id already).'''
    from .. import __version__
    from .. import tools as wrappers
    if not version or version == __version__ or version in _VERSIONS_SAID:
        return
    wrapper = getattr(wrappers, name or '', None)
    if getattr(wrapper, '__module__', None) != wrappers.__name__:
        return
    _VERSIONS_SAID.add(version)
    print(f'warning: the tools are version {version} ({binary}) and the '
          f'python package is {__version__}; install both from one '
          f'release, or build both from one checkout', file=sys.stderr)


def describe(binary):
    '''a ToolInfo built from what the tool says about itself. a tool
    of the core whose version is not the package's is said once on
    stderr.'''
    p = subprocess.run([str(binary), '--describe'], capture_output=True)
    if p.returncode != 0:
        raise ProcError(f'{binary} --describe failed: '
                        f'{p.stderr.decode(errors="replace").strip()}')
    try:
        d = json.loads(p.stdout)
    except ValueError as exc:
        raise ProcError(f'{binary} --describe is not json: {exc}') from None
    _say_version(binary, d.get('name'), d.get('version'))
    ## bool defaults normalize to the y/n the wrappers put on a
    ## command line, so stating one is the same stage as omitting it
    ## whatever the tool.toml spelling ("true") was. the type is
    ## known here, so no string param can be caught by this.
    defaults = {}
    for q in d.get('params', ()):
        v = q.get('default')
        if v is None:
            continue
        if q.get('type') == 'bool':
            v = 'y' if str(v)[:1].lower() in ('y', 't', '1') else 'n'
        defaults[q['name']] = v
    ## an open-parameter tool takes keys nobody declared, so its
    ## stage params cannot be validated from the declaration; empty
    ## param_names defers them to the tool, like the C parser does.
    names = () if d.get('open') else tuple(q['name']
                                           for q in d.get('params', ()))
    ## a tool that declares pack= among its universal options takes
    ## the engine's layout choice; anything else (a hand-built
    ## ToolInfo, a stub) is not told where to put bytes.
    layout = any(q.get('name') == 'pack' for q in d.get('universal', ()))
    return ToolInfo(name=d['name'],
                    tool_id=f"{d['name']}@{d.get('version', '')}",
                    binary=str(binary),
                    defaults=defaults,
                    param_names=names,
                    layout=layout,
                    universal=tuple(q['name']
                                    for q in d.get('universal', ())),
                    device=d.get('device'),
                    max_inputs=max_positional_inputs(d.get('inputs')),
                    named_output=names_its_output(d.get('inputs')),
                    build_hash=d.get('build_hash') or None,
                    python=d.get('python') or None)


def detect_gpus():
    '''the visible cuda devices, as the tokens CUDA_VISIBLE_DEVICES
    would name them (docs/design/gpu-device-story.md sect. 2).

    a preset CUDA_VISIBLE_DEVICES is the outer lease and wins;
    otherwise `nvidia-smi -L` counts the cards. the engine links no
    cuda: no nvidia-smi and no cards are both an empty list, never an
    error, because a machine without a gpu is a configuration, not a
    failure.'''
    preset = os.environ.get('CUDA_VISIBLE_DEVICES')
    if preset is not None:
        return [t.strip() for t in preset.split(',') if t.strip()]
    smi = shutil.which('nvidia-smi')
    if smi is None:
        return []
    try:
        p = subprocess.run([smi, '-L'], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if p.returncode != 0:
        return []
    lines = p.stdout.decode(errors='replace').splitlines()
    return [str(i) for i, ln in enumerate(lines)
            if ln.strip().startswith('GPU ')]


def stream_digest(fd, path, bufsize=COPY_BUF):
    '''copy a stream into a file, digesting the bytes as they pass:
    (bytes written, digest). the digest is Cache.content_hash's own
    (cache.digester), over exactly the bytes written, so for a file
    nothing else touched it is what a read-back would compute.

    the reads come off a pipe, so each returns what the pipe holds:
    64 KB on macos, up to the buffer here on linux once the pipe is
    widened to it. the buffer is allocated once; a fresh allocation
    per read cost a third of the throughput when measured. fcntl is
    imported here and only here: where there is none (windows) the
    pipe keeps its size and the engine still imports (issue #168).'''
    try:
        import fcntl
    except ImportError:
        fcntl = None
    if hasattr(fcntl, 'F_SETPIPE_SZ'):
        try:
            fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, bufsize)
        except OSError:
            pass
    h   = digester()
    buf = bytearray(bufsize)
    mv  = memoryview(buf)
    src = io.FileIO(fd, 'rb', closefd=False)
    n   = 0
    with open(path, 'wb', buffering=0) as out:
        while True:
            k = src.readinto(mv)
            if not k:
                break
            v = mv[:k]
            h.update(v)
            while v:
                v = v[out.write(v):]
            n += k
    return n, h.hexdigest()


def _cpulist_size(text):
    '''the count of a cpuset list ("0-3,8,10-11"), or None for
    anything unreadable.'''
    n = 0
    for part in text.split(','):
        part = part.strip()
        if not part:
            continue
        lo, _, hi = part.partition('-')
        try:
            first = int(lo)
            n    += (int(hi) - first + 1) if hi else 1
        except ValueError:
            return None
    return n or None


def cpuset_size(root=CGROUP_ROOT, procfile=PROC_CGROUP):
    '''the cpus of this process's cgroup cpuset, from the cgroup
    named in /proc/self/cgroup: v2's cpuset.cpus.effective under the
    unified hierarchy, else v1's cpuset.cpus under the cpuset
    controller. None when there is no cgroup to read (macos, a
    container without the files), which is a real answer, not a
    failure.'''
    try:
        lines = Path(procfile).read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        f = line.split(':', 2)
        if len(f) != 3:
            continue
        hier, ctrls, path = f
        if hier == '0' and ctrls == '':
            cand = Path(root, path.lstrip('/'), 'cpuset.cpus.effective')
        elif 'cpuset' in ctrls.split(','):
            cand = Path(root, 'cpuset', path.lstrip('/'), 'cpuset.cpus')
        else:
            continue
        try:
            n = _cpulist_size(cand.read_text())
        except OSError:
            continue
        if n:
            return n
    return None


def node_cpus(env=None, cgroup=CGROUP_ROOT, procfile=PROC_CGROUP,
              cores=None):
    '''the cpus this process may use: the node's cores, bounded by
    the scheduler's affinity mask, the cgroup cpuset, and a slurm
    allocation's SLURM_CPUS_ON_NODE, whichever is smallest; never
    under 1. `salloc <cmd>` runs the command without
    SLURM_CPUS_ON_NODE, so inside a job (SLURM_JOB_ID set) without
    it the first node's count in SLURM_JOB_CPUS_PER_NODE ("4",
    "4(x2)", "8,4(x2)") bounds it instead (ADR 0020, amendment of
    2026-09-26). `cores` stands in for os.cpu_count and the affinity
    mask, for tests.'''
    env   = os.environ if env is None else env
    cands = [cores if cores is not None else (os.cpu_count() or 1)]
    if cores is None and hasattr(os, 'sched_getaffinity'):
        try:
            cands.append(len(os.sched_getaffinity(0)))
        except OSError:
            pass
    cs = cpuset_size(cgroup, procfile)
    if cs:
        cands.append(cs)
    on_node = env.get('SLURM_CPUS_ON_NODE', '').strip()
    if on_node.isdigit() and int(on_node) > 0:
        cands.append(int(on_node))
    elif env.get('SLURM_JOB_ID'):
        per  = env.get('SLURM_JOB_CPUS_PER_NODE', '').split(',')[0].strip()
        m    = re.fullmatch(r'(\d+)(?:\(x\d+\))?', per)
        if m and int(m.group(1)) > 0:
            cands.append(int(m.group(1)))
    return max(1, min(cands))


def local_budget(env=None, cgroup=CGROUP_ROOT, procfile=PROC_CGROUP,
                 cores=None):
    '''the local pool's default cpu budget (ADR 0020): the node's
    usable cpus less DRIVER_CPUS, which the driver and its copy
    loops keep; never under 1.'''
    return max(1, node_cpus(env, cgroup, procfile, cores) - DRIVER_CPUS)


## the tools of the passive sibling (ADR 0014), which the core's pages
## send a reader to: the tools a flow most often names and does not find
SIBLING_TOOLS = {'xcorr':       'gabbro-passive',
                 'hvsr':        'gabbro-passive',
                 'ellipticity': 'gabbro-passive',
                 'arraybeam':   'gabbro-passive'}


def core_tool(tool):
    '''is the name one of the core's own tools? read from the
    generated wrappers, which hold one function per registry tool (a
    name that is a python keyword takes an underscore there); None
    when the wrappers cannot be imported and it cannot be said.'''
    try:
        from .. import tools as wrappers
    except ImportError:
        return None
    if not tool or tool.startswith('_'):
        return False
    return callable(getattr(wrappers, tool, None)
                    or getattr(wrappers, f'{tool}_', None))


def find_tool(tool):
    '''the binary for a tool name nobody registered.

    the launcher exports GB_BIN (its own directory, where the tool
    symlinks live) and GB_PREFIX before it execs this module, so
    `gb run` resolves tools from its own build without any PATH
    setup. run as plain python, the generated gabbro.tools carries
    the same prefix, and PATH is the fallback.
    '''
    prefix = os.environ.get('GB_PREFIX')
    if not prefix:
        try:
            from ..tools import CLI_PREFIX as prefix
        except ImportError:
            prefix = ''
    name   = f'{prefix}{tool}'
    bindir = os.environ.get('GB_BIN')
    if bindir:
        cand = Path(bindir) / name
        if os.access(cand, os.X_OK):
            return str(cand)
    hit = shutil.which(name)
    if hit:
        return hit
    ## what a reader can act on differs with whose tool it is (issue
    ## #242): the sentence of #169 below tells one who has built the
    ## core to build the core, which is no help for a tool of another
    ## package or for a name that is no tool at all.
    where = f'looked for {name} in $GB_BIN and on PATH'
    pkg   = SIBLING_TOOLS.get(tool)
    if pkg is not None:
        raise ProcError(f'no binary found for tool {tool!r}: {where}. '
                        f'{tool} is not a tool of the core: it is one of '
                        f'the tools of {pkg}, a package of its own. build '
                        f'that package beside the core and put its build '
                        f'directory on PATH (docs/install.md)')
    if core_tool(tool) is False:
        raise ProcError(f'no binary found for tool {tool!r}: {where}. '
                        f'{tool} is not a tool of the core: gb list names '
                        f'those and gb find <word> searches them. a tool '
                        f'of another package is found once that package '
                        f'is built and its tools are on PATH')
    ## what a new user can act on (issue #169)
    raise ProcError(f'no binary found for tool {tool!r}: looked for '
                    f'{name} in $GB_BIN and on PATH. the python package '
                    f'runs the C tools and does not carry them: build and '
                    f'install them with make install (docs/install.md), '
                    f'then put the bin directory of the install on PATH '
                    f'or name it in GB_BIN')


def seam_start(tool, info, env):
    '''
    How a python-backed tool is started without its shim.

    Args:
        tool (str):      the name the flow knows the tool by
        info (ToolInfo): what its binary said of itself
        env  (dict):     the environment the task runs in

    Returns:
        None for a tool whose binary does the work; else (head, add):
        the words that take the binary's place on the command line,
        and what the shim would have added to the environment before
        it started python: where its tools live and what they are
        called (GB_BIN, GB_PREFIX), its version for the history line
        (GB_TOOL_VERSION), and the package it serves first on
        PYTHONPATH, which is the package the task key hashes. a
        sibling's tool (the module its --describe names is in another
        package; ADR 0046, the amendment of 2026-12-19) has its own
        package found as its launcher finds it, and the core's after
        it, the one this engine imports and keys.
    '''
    seam = seam_of(tool, info)
    if seam is None:
        return None
    module, named, top = seam
    if top == __package__.split('.')[0]:
        name = info.name if info.name in PYTHON_SEAM else tool
        pkgs = [str(seam_package(info.binary, env))]
    else:
        name = info.name or tool
        _, head = sibling_package(top, info.binary, env)
        pkgs = [str(d) for d in head] + [str(seam_package(None, env))]
    py   = env.get('GB_PYTHON') or sys.executable
    head = [py, '-B', '-c', PY_BOOT, module]
    if named:
        head.append(name)
    add = {'GB_TOOL': name}
    if info.binary:
        real = os.path.realpath(info.binary)
        base = os.path.basename(str(info.binary))
        add['GB_BIN'] = os.path.dirname(real)
        if base.endswith(name) and len(base) > len(name):
            add['GB_PREFIX'] = base[:-len(name)]
    version = (info.tool_id or '').partition('@')[2]
    if version:
        add['GB_TOOL_VERSION'] = version
    old = env.get('PYTHONPATH')
    add['PYTHONPATH'] = ':'.join(pkgs + ([old] if old else []))
    return head, add


def cli_path(path):
    '''a path as the engine hands it to a tool on a command line. a
    relative path that holds = or starts with - takes ./ in front, so
    the tool reads a file and not key=value or an option (outside
    review 2026-12-01, issue #166); any other path goes as it is, and
    the history line a tool writes of it is what it was.'''
    s = str(path)
    if not os.path.isabs(s) and ('=' in s or s.startswith('-')):
        return f'./{s}'
    return s


def shown(argv):
    '''a command line as an error names it: the launcher's lines of
    python, which no reader wants in a message, by a word.'''
    return ' '.join('<boot>' if a == PY_BOOT else str(a) for a in argv)


def command(flow, task):
    '''
    The command a task runs, as a shell takes it (issue #246).

    Args:
        flow (Flow): the flow the task is in
        task (Task): one of its tasks

    Returns:
        str: for a tool's task, its command line: each tool by its
        binary, a python-backed one by the shim the engine starts it
        without, the stages of a pipeline joined by | and the last
        one's stdout sent to the output by >, every word quoted where
        a shell would split it, so that typed in the flow's directory
        it writes what the task writes; for a python action, which
        runs inside gb run, its name. a task on another host (issue
        #550) is led by `on host <name>: `.
    '''
    host = flow.host_of(task)
    on   = '' if host is None else f'on host {host.name}: '
    if task.action is not None and not task.pipeline:
        name = keys._name(task.action)
        if name.startswith('gb_flowfile.'):
            name = name[len('gb_flowfile.'):]
        return f'{on}python action {name}'
    return on + ProcExecutor(flow).command(task)


def resolve(tool):
    '''find_tool plus describe: the resolver the cli hands the engine
    so a pipeline may name any built tool without registration.'''
    return describe(find_tool(tool))


def output_files(output):
    '''the files an output stands for: the header, the binary it
    names (in the mirror, or beside it), and the provenance sidecar.
    what a failed task discards and what gb clean removes.'''
    from .cache import rsf_binary

    paths = [Path(output)]
    side  = rsf_binary(str(output))
    if side is not None:
        paths.append(Path(side))
    paths.append(Path(f'{output}@'))
    paths.append(Path(f'{output}.prov.json'))
    return paths


def remove_output_path(path):
    '''remove one path an output stands for: a directory, a zarr store
    say, as a tree (review 2026-10-08), anything else as a file. True
    when something was there to remove.'''
    p = Path(path)
    try:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink()
    except FileNotFoundError:
        return False
    return True


class ProcExecutor:
    '''runs each task as its tool's command line.

    every output is laid out by the same rule as a tool run by hand:
    the task's pack (flow.pack_of) is passed to the tool as pack=y or
    pack=n, so a packed output is one file and a split one has its
    header at the target and its binary in the GB_DATAPATH mirror,
    which the tool refuses to write without GB_DATAPATH. the engine
    never decides placement on its own and never reads DATAPATH.
    '''

    def __init__(self, flow, env=None):
        self.flow = flow
        self.env  = {**os.environ, **(env or {})}

    def _env_for(self, task, gpus=None, cpus=None):
        '''the task environment: OMP_NUM_THREADS and GB_CPUS are the
        task's Resources.cpus, so a task's cpus declaration is what
        its tools use whatever the shell had (a python-backed tool
        takes OMP_NUM_THREADS=1 over it in _head, and its pool reads
        GB_CPUS); each of BLAS_VARS is 1, so numpy's BLAS in a python
        tool runs on one thread at any cpus; and the pool's gpu lease
        is CUDA_VISIBLE_DEVICES so concurrent gpu tasks never share a
        card by accident. none enters the task key (the same
        exclusion as GB_DATAPATH; ADR 0018): they move work, and the
        threaded tools write the same bytes at any count. a task that
        takes all of the budget (cpus=0) is told the budget at
        admission; run without a pool (an sbatch job on an exclusive
        node) it takes the node.'''
        res = self.flow.resources_of(task)
        if cpus is None:
            cpus = node_cpus() if res.takes_all else res.cpus
        cpus = str(max(1, int(cpus)))
        env  = {**self.env, **dict.fromkeys(BLAS_VARS, '1'),
                'OMP_NUM_THREADS': cpus, 'GB_CPUS': cpus}
        if gpus:
            env['CUDA_VISIBLE_DEVICES'] = ','.join(gpus)
        return env

    def _pack_arg(self, task, info):
        '''the layout argument for a tool that declares pack=; nothing
        for one that does not.'''
        if not getattr(info, 'layout', False):
            return []
        return ['pack=y' if self.flow.pack_of(task) else 'pack=n']

    @staticmethod
    def positionals(inputs, params):
        '''the inputs that go on the command line by position
        (graph.positional_inputs has the rule, which the plan-time
        check of a pipeline's first tool shares), each spelled by
        cli_path.'''
        return [cli_path(p) for p in positional_inputs(inputs, params)]

    def _head(self, task, tool, info, params):
        '''what starts a tool, and what its environment gains: the
        binary and nothing, or for a python-backed tool its module
        and what the shim would have set (seam_start), with
        PY_THREADS over the task's count: its BLAS on one thread
        whatever library numpy is built on, its pool sized from
        GB_CPUS (issue #435). the shim also refused a name the
        registry does not hold before it started python; with no
        shim in the way the engine refuses it here, for a tool that
        declares its parameters.'''
        seam = seam_start(tool, info, self.env)
        if seam is None:
            return [info.binary], {}
        if info.param_names:
            for k in params:
                if k not in info.param_names and k not in _UNIVERSAL:
                    ## as when the shim exited 1: nothing is left at
                    ## the output to be taken for this task's result.
                    self._discard(task.output)
                    raise ProcError(f'task {task.name}: {tool} has no '
                                    f'option named {k!r}')
        head, add = seam
        return head, {**add, **PY_THREADS}

    def argv(self, task):
        return self._start(task)[0]

    @staticmethod
    def _unregistered(task, tool):
        '''a task naming a tool with no binary registered: what a new
        user can act on (issue #169).'''
        return ProcError(f'task {task.name}: no binary registered for tool '
                         f'{tool!r}; f.tool(describe(find_tool({tool!r}))) '
                         f'registers it once the C tools, which the python '
                         f'package does not carry, are built and installed '
                         f'with make install (docs/install.md) and on PATH')

    @staticmethod
    def _python_action(task):
        '''a python action, which has no binary to register: the
        executors that run it (issue #241).'''
        return ProcError(f'task {task.name}: is a python action, and '
                         f'ProcExecutor runs tools only; run the flow with '
                         f'the default executor (f.run() with no executor) '
                         f'or with gabbro.flow.DispatchExecutor')

    def command(self, task):
        '''the command line of a tool's task as a shell takes it
        (proc.command says the form).'''
        if not task.pipeline:
            return shlex.join(map(str, self._start(task, shim=True)[0]))
        argvs, _ = self._stages(task, shim=True)
        return (' | '.join(shlex.join(map(str, a)) for a in argvs)
                + ' > ' + shlex.quote(str(task.output)))

    def _start(self, task, shim=False):
        '''(argv, env additions) of a plain task; with shim, the tool
        started by its binary, whatever runs behind it, and nothing
        added (command).'''
        info = self.flow.tools.get(task.tool)
        if info is None or info.binary is None:
            if task.action is not None:
                raise self._python_action(task)
            raise self._unregistered(task, task.tool)
        ## the same rendering the key saw: text, bools as y/n.
        rendered = keys.cli_params(task.params)
        head, add = (([info.binary], {}) if shim
                     else self._head(task, task.tool, info, rendered))
        ## a tool whose positionals are all inputs would read the
        ## output as one more (issue #416): it is named output= instead
        out = ([f'output={task.output}'] if info.named_output
               else [cli_path(task.output)])
        return (head +
                [f'{k}={v}' for k, v in sorted(rendered.items())] +
                self.positionals(task.inputs, rendered) +
                out + self._pack_arg(task, info)), add

    def run(self, task, gpus=None, cpus=None):
        '''run one task; for a pipeline whose output was hashed as
        it was written, {'output_hash': digest} for the engine to
        record (ADR 0019), else None and the engine reads the
        output back. a task whose Resources name a host runs there
        (issue #550, remote.py), and the facts of that run come back
        for the sidecar.'''
        if self.flow.host_of(task) is not None:
            from .remote import RemoteExecutor
            return RemoteExecutor(self.flow).run(task)
        if task.pipeline:
            return self._run_pipe(task, gpus=gpus, cpus=cpus)
        argv, add = self._start(task)
        ## on /dev/null, as a pipeline's first stage is: a tool must
        ## not read the stdin of whatever started the run (issue #248)
        p = subprocess.run(argv, capture_output=True,
                           stdin=subprocess.DEVNULL,
                           env={**self._env_for(task, gpus, cpus), **add})
        if p.returncode != 0:
            self._discard(task.output)
            raise ProcError(f'task {task.name}: {shown(argv)} '
                            f'exited {p.returncode}: '
                            f'{p.stderr.decode(errors="replace").strip()}')
        if not Path(task.output).exists():
            raise ProcError(f'task {task.name}: exited 0 but wrote '
                            f'no {task.output}')
        self._keep_stderr(task, [p.stderr])
        return None

    def _keep_stderr(self, task, chunks):
        '''what a succeeded task wrote on stderr, one chunk of bytes
        per stage (issue #245): nothing when it is blank; else kept
        whole in <workdir>/logs/<task>/local-<time>.err, beside the
        logs a SLURM job keeps there, and said on the driver's stderr
        as one block, each line with the task's name in front, since
        tasks finish side by side. the path kept, or None.'''
        if not b''.join(chunks).strip():
            return None
        lines = [f'{task.name}: {line}'
                 for c in chunks if c.strip()
                 for line in c.decode(errors='replace').rstrip().splitlines()]
        logdir = Path(self.flow.workdir) / 'logs' / task.name
        stamp  = time.strftime('%Y%m%dT%H%M%S')
        path   = None
        try:
            logdir.mkdir(parents=True, exist_ok=True)
            ## a rerun inside the same second never writes over a log
            n = 1
            while path is None:
                name = f'local-{stamp}' + (f'-{n}' if n > 1 else '') + '.err'
                try:
                    with open(logdir / name, 'xb') as fh:
                        fh.write(b''.join(chunks))
                    path = logdir / name
                except FileExistsError:
                    n += 1
        except OSError as exc:
            lines.append(f'{task.name}: this stderr is not kept in '
                         f'{logdir}: {exc}')
        with _SAY_LOCK:
            sys.stderr.write(''.join(f'{line}\n' for line in lines))
            sys.stderr.flush()
        return path

    def streams(self, task):
        '''whether the task's output is hashed as it is written (ADR
        0019): a pipeline whose last stage writes a packed output to
        stdout, so every byte passes through the copy loop. a split
        layout needs the redirect to be a file the tool can place its
        binary by, and a stage that names the output itself (out=, or
        a side output at the target) writes it behind the redirect,
        by seek; both keep the file redirect and read back. any doubt
        reads back.'''
        if not task.pipeline or not self.flow.pack_of(task):
            return False
        out = os.path.normpath(str(task.output))
        return not any(isinstance(v, str) and os.path.normpath(v) == out
                       for _, ps in task.pipeline for v in ps.values())

    def _stages(self, task, shim=False):
        '''the argv and the environment additions of each stage of a
        pipeline task (_run_pipe says what each one gets); with shim,
        each tool started by its binary and nothing added (command).'''
        argvs = []
        adds  = []
        for i, (tool, params) in enumerate(task.pipeline):
            info = self.flow.tools.get(tool)
            if info is None or info.binary is None:
                raise self._unregistered(task, tool)
            head, add = (([info.binary], {}) if shim
                         else self._head(task, tool, info, params))
            adds.append(add)
            argv = (head +
                    [f'{k}={v}' for k, v in sorted(params.items())])
            if i == 0:
                named = {}
                for _, ps in task.pipeline:
                    named.update(ps)
                argv += self.positionals(task.inputs, named)
            if i == len(task.pipeline) - 1:
                argv += self._pack_arg(task, info)
            argvs.append(argv)
        return argvs, adds

    @staticmethod
    def _abort(procs, errfs):
        '''kill what is running, reap it, drop the stderr spools.'''
        for p in procs:
            p.kill()
        for p in procs:
            p.wait()
        for ef in errfs:
            ef.close()

    def _run_pipe(self, task, gpus=None, cpus=None):
        '''the whole point of a pipeline task: one shell pipe, the
        intermediates never on disk. the first stage gets the task's
        inputs as positionals (less any a stage parameter names, see
        positionals), the last writes stdout into the output
        and carries the task's pack=, so the redirect is laid out
        exactly as a named output would be. a packed output comes
        through a pipe and the copy loop (streams), which writes the
        file and hands back its digest; a split one is a plain file
        redirect. any stage failing discards
        the output, because a partial file with a healthy header would
        be recorded as this key's result.'''
        argvs, adds = self._stages(task)
        stream = self.streams(task)
        procs  = []
        errfs  = []
        out    = None
        try:
            if not stream:
                out = open(task.output, 'wb')
            prev = subprocess.DEVNULL
            for i, argv in enumerate(argvs):
                last = i == len(argvs) - 1
                ## stderr spools to a temp file, never to a pipe
                ## nobody is draining yet: a stage flooding a
                ## 64 KB pipe buffer would stop consuming stdin
                ## and deadlock the whole pipe.
                ef = tempfile.TemporaryFile()
                errfs.append(ef)
                p = subprocess.Popen(
                    argv, stdin=prev,
                    stdout=subprocess.PIPE if (stream or not last) else out,
                    stderr=ef,
                    env={**self._env_for(task, gpus, cpus), **adds[i]})
                if prev is not subprocess.DEVNULL:
                    prev.close()
                prev = p.stdout
                procs.append(p)
        except OSError as exc:
            ## a stage that cannot start: kill what did start, leave
            ## nothing plausible behind, and name the stage.
            self._abort(procs, errfs)
            if out is not None:
                out.close()
            self._discard(task.output)
            i = len(procs)
            raise ProcError(f'task {task.name}: cannot start stage '
                            f'{i + 1} ({task.pipeline[i][0]}): '
                            f'{exc}') from None
        if out is not None:
            out.close()
        n = digest = None
        if stream:
            ## the copy loop drains the last stage until it closes
            ## its stdout; a write that fails (disk full) kills the
            ## pipe and leaves nothing plausible behind.
            try:
                n, digest = stream_digest(procs[-1].stdout.fileno(),
                                          task.output)
            except OSError as exc:
                self._abort(procs, errfs)
                self._discard(task.output)
                raise ProcError(f'task {task.name}: cannot write '
                                f'{task.output}: {exc}') from None
            procs[-1].stdout.close()
        rcs  = [p.wait() for p in procs]
        raws = []
        ## a tool's stderr is whatever bytes it wrote: undecodable ones
        ## are replaced, so the exit codes decide and a failure is
        ## named and discarded as any other (issue #165).
        for ef in errfs:
            ef.seek(0)
            raws.append(ef.read())
            ef.close()
        errs = [r.decode(errors='replace').strip() for r in raws]

        if any(rcs):
            self._discard(task.output)
            ## a stage killed by SIGPIPE died because its consumer
            ## did; blame the stage that failed on its own account
            ## when there is one.
            culprits = [i for i, rc in enumerate(rcs) if rc not in (0, -13)]
            i  = culprits[0] if culprits else rcs.index(
                next(rc for rc in rcs if rc))
            raise ProcError(
                f'task {task.name}: stage {i + 1} '
                f'({task.pipeline[i][0]}) exited {rcs[i]}: {errs[i]}')
        size = Path(task.output).stat().st_size
        if size == 0:
            self._discard(task.output)
            raise ProcError(f'task {task.name}: the pipeline exited 0 '
                            f'but wrote nothing to {task.output}')
        self._keep_stderr(task, raws)
        ## the digest stands only when the file is exactly the bytes
        ## that passed through the loop, and is self-contained: a
        ## file some stage also wrote by name, or a header pointing
        ## at a binary, is read back like any other output.
        if stream and n == size and rsf_binary(task.output) is None:
            return {'output_hash': digest}
        return None

    @staticmethod
    def _discard(output):
        ## the binary and the provenance sidecar go with the header: a
        ## surviving .prov.json would describe a result that no longer
        ## exists, and a surviving binary in the mirror is an orphan.
        for path in output_files(output):
            remove_output_path(path)


class DispatchExecutor:
    '''runs a flow of tool tasks and python actions alike, choosing
    per task: a task with a python action runs it in-process, as
    Task.action says, and every other task, a pipeline or a tool, runs
    as its tool's command line through ProcExecutor. the local pool of
    gb run, and what f.run() runs a flow with when it is given no
    executor (issue #241).

    jobs is the cpu budget the engine reads (PLAN sect. 6.5), the
    node's usable cpus less two when not stated (ADR 0020); gpus is
    the second budget, a count of cards whose leasable tokens are
    probed from the machine when not stated
    (docs/design/gpu-device-story.md).
    '''

    def __init__(self, flow, jobs=None, gpus=None):
        self.flow = flow
        self.proc = ProcExecutor(flow)
        self.jobs = max(1, int(jobs)) if jobs else local_budget()
        if gpus is None:
            self.gpu_tokens = detect_gpus()
        else:
            self.gpu_tokens = [str(i) for i in range(max(0, int(gpus)))]
        self.gpus = len(self.gpu_tokens)

    def run(self, task, gpus=None, cpus=None):
        '''run one task: what ProcExecutor.run returns for a tool's
        task, None for a python action; a task of either kind whose
        Resources name a host runs there (issue #550), and the facts
        of that run come back for the sidecar.'''
        if self.flow.host_of(task) is not None:
            from .remote import RemoteExecutor
            return RemoteExecutor(self.flow).run(task)
        if task.action is not None and not task.pipeline:
            ## an action runs in-process; the lease has nowhere to
            ## go, and an action that drives a gpu manages its own.
            run_action(task)
            return None
        return self.proc.run(task, gpus=gpus, cpus=cpus)
