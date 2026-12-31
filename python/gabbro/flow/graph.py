# the DAG, the plan, and the explanation.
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
the DAG, the plan, and the explanation.

PLAN.md sect. 6. The invariant this exists to hold is the one sect. 10
calls release-blocking: never report a target up to date when it is
not. Everything here is arranged around that, and the two rules it
produces are worth stating outright.

**A cache hit is not enough.** A key found in the cache says only that
this task once produced something. The output has to still be there and
still hash to what was recorded, or the answer is rebuild. Without that
check, changing a parameter, running, and changing it back reports up
to date while the file on disk holds the other run's bytes. That is
perturbation scenario 23 and it is the sharpest false negative here.

**Rebuild propagates at plan time.** If an upstream task will run, its
consumers are flagged without computing their keys, because their
inputs do not exist yet in the form they will have. This is what lets
`plan` show the whole set that will run rather than the first layer of
it.
'''
import __future__
import ast
import builtins
import difflib
import dis
import functools
import glob as globmod
import importlib
import importlib.util
import inspect
import json
import linecache
import platform
import os
import re
import sys
import sysconfig
import time
import warnings
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, fields
from pathlib import Path
from stat import S_ISREG

from . import keys
from .cache import HDR_MAX, Cache, await_visible, digester, rsf_binary


class FlowError(ValueError):
    '''a mistake in the flow's own description: an unknown parameter,
    a malformed pipeline, a name collision. raised at plan time, which
    is the point (PLAN sect. 6.3): a typo fails before anything runs,
    not at hour six.'''


class ActionError(RuntimeError):
    '''a python action raised: the task's name, the exception's type
    and its message in one sentence, the way a failed tool is
    reported, so the cli prints a line and not a traceback (review
    2026-09-26, E28). the original is the cause. a sentence of the
    engine's own (an action that wrote no output) is passed as text.'''

    def __init__(self, task, exc):
        what = exc if isinstance(exc, str) else \
            f'{type(exc).__name__}: {exc}'
        super().__init__(f'task {task}: {what}')
        self.task = task


class Interrupted(KeyboardInterrupt):
    '''a run stopped from the keyboard (issue #238): the tasks that
    were running when the interrupt came, and those of them still
    running when the engine stopped waiting (their outputs removed),
    so the cli says what was stopped in a line and not a traceback.'''

    def __init__(self, running, abandoned=()):
        super().__init__()
        self.running   = list(running)
        self.abandoned = list(abandoned)


class _Pool(ThreadPoolExecutor):
    '''the wavefront's threads. a with block left by an interrupt does
    not wait at its end for every thread with nothing said, as the
    base class does: it raises what on_interrupt returns, which the
    wavefront sets, and shuts down without waiting (issue #238).'''
    on_interrupt = None

    def __exit__(self, kind, exc, tb):
        if (kind is not None and issubclass(kind, KeyboardInterrupt)
                and self.on_interrupt is not None):
            try:
                err = self.on_interrupt()
            finally:
                self.shutdown(wait=False, cancel_futures=True)
            raise err from None
        return super().__exit__(kind, exc, tb)


def run_action(task):
    '''call a task's action in-process; what it raises is named, and
    what it left at its output is removed as a failed tool's is
    (review 2026-10-08), since a partial file would read as data.
    an action that changed the working directory is put back and
    refused (issue #279): the engine names its files relative to that
    directory, the run lock among them, and in a pool the directory
    is every task's. an action that returned without writing its
    output is refused in one sentence (issue #280), as a tool that
    exits 0 and writes nothing is.'''
    from .proc import ProcExecutor
    here = os.getcwd()
    try:
        task.action(task.inputs, task.output, task.params)
    except BaseException as exc:
        if os.getcwd() != here:
            os.chdir(here)
        ProcExecutor._discard(task.output)
        if isinstance(exc, Exception):
            raise ActionError(task.name, exc) from exc
        raise
    went = os.getcwd()
    if went != here:
        os.chdir(here)
        ProcExecutor._discard(task.output)
        raise ActionError(task.name, f'its action changed the working '
                                     f'directory (to {went}); the engine '
                                     f'put it back and removed the output. '
                                     f'an action must not change directory')
    if not os.path.lexists(task.output):
        raise ActionError(task.name, f'its action returned without writing '
                                     f'its output {task.output}')


def positional_inputs(inputs, params):
    '''the inputs of a task that reach its tool by position: the
    first always, and after it every input except one a parameter
    already names (winselect drop=, xcorr recs=), which the tool
    reads through that parameter. listing such a file among the
    inputs makes it a dependency and hashes it into the key without
    also handing it to the tool a second time, where it would be in
    the output slot. the first input is exempt so a tool reading its
    data twice (math y=in.rsf over stdin in.rsf) keeps its stream.'''
    named = {os.path.normpath(str(v)) for v in params.values()
             if isinstance(v, str) and v}
    ins = [str(p) for p in inputs]
    return ins[:1] + [p for p in ins[1:]
                      if os.path.normpath(p) not in named]


def names_its_output(inputs):
    '''whether a tool reads every positional as an input, from the
    inputs of its --describe (issue #416): one read by position whose
    count has no upper end, "one or more" (gbcat, gbadd) or "two or
    more" (gbinterleave). such a tool has no place among its
    positionals for an output, so a plain task names it output=.'''
    for q in inputs or ():
        if '=' in str(q.get('name', '')):
            continue
        if q.get('count') not in ('none', 'one', 'one or none'):
            return True
    return False


def max_positional_inputs(inputs):
    '''how many inputs a tool reads by position, from the inputs of
    its --describe: None when that cannot be said (no declaration, or
    a count with no upper end). an input whose name is key=file
    (nmo's vel=vrms.rsf, math's name=file.rsf) is read through that
    parameter and is not counted.'''
    if not inputs:
        return None
    n = 0
    for q in inputs:
        if '=' in str(q.get('name', '')):
            continue
        count = q.get('count')
        if count == 'none':
            continue
        if count in ('one', 'one or none'):
            n += 1
        else:
            return None
    return n


## the universal options a pipeline stage may not carry, the engine's
## to set there, each with what to write instead (issue #289)
_SPLIT       = "write f.run(..., pack=False) to split the task's output instead"
_STAGE_SETS  = {'input':  'list the file in inputs= instead',
                'pack':   _SPLIT,
                'binary': _SPLIT}

## universal options that are no parameter: each makes a tool say
## something about itself instead of running
_NOT_PARAMS  = frozenset(('help', 'version', 'describe'))

## what the plan says of a task whose job completed while its output is
## not yet visible here (issue #233)
HELD_REASON = ('its job completed, and its output is not visible here '
               'yet; the record is kept for two minutes, so ask again')

## what the plan says of a task whose action runs code that is not the
## text of its file (issue #338); %s is the code, named as gb why
## names it
UNSURE_REASON = ("the action's code is not the text of its file: %s; the "
                 "task runs and nothing is recorded for it, so load the "
                 "file again (under python -B if a bytecode cache holds "
                 "its old code)")

## what the plan says of a task whose action reaches a value of a
## class body, or of a module taken whole, that cannot be folded into
## its key (issue #424); %s names the values
UNKEYED_REASON = ("the action reaches a value that cannot be folded into "
                  "its key: %s; the task runs and nothing is recorded for "
                  "it, so give the value a repr without an address, make it "
                  "a dataclass, or keep its state in plain attributes")


def unsure_reason(doubt):
    '''what the plan says of a task the engine is unsure of. doubt is
    (kind, name) pairs: 'code' for code that is not the text of its
    file (UNSURE_REASON), 'value' for a value the key cannot fold
    (UNKEYED_REASON).'''
    code  = [n for k, n in doubt if k == 'code']
    value = [n for k, n in doubt if k == 'value']
    out   = ([UNSURE_REASON % ', '.join(code)] if code else []) \
        + ([UNKEYED_REASON % ', '.join(value)] if value else [])
    return '; '.join(out)

## what the plan says of a task that is up to date and that gb run
## --force runs again (issue #246)
FORCED_REASON = 'it is up to date, and --force runs it again'


@dataclass
class ToolInfo:
    '''what the engine knows about a tool, ordinarily read from
    `<tool> --describe` (PLAN sect. 5.2).'''
    name:        str
    tool_id:     str  = ''
    binary:      str  = None    # path, hashed lazily through the cache
    binary_hash: str  = None    # or a digest supplied outright
    build_hash:  str  = None    # --describe's build_hash: what the
                                # tool is built from (ADR 0076)
    defaults:    dict = field(default_factory=dict)
    param_names: tuple = None   # declared params; None or () skips checks
    layout:      bool  = False  # declares pack=; the engine may pass it
    universal:   tuple = ()     # --describe's universal option names
    device:      dict  = None   # --describe's device object: kinds and
                                # cuda_built; None means cpu-only
    max_inputs:  int   = None   # inputs read by position; None is no
                                # limit known (a tool of several inputs,
                                # a hand-built ToolInfo)
    named_output: bool = False  # positionals are all inputs: a plain
                                # task's output goes by output= (#416)
    python:      dict  = None   # --describe's python: the module a
                                # python-backed tool runs and whether
                                # it is handed its name; None for a C
                                # tool or a binary that does not say

    def identity_hash(self, cache, verify='stat'):
        '''the tool's identity: a digest supplied outright; else
        `build-<build_hash>` when the tool reports what it is built
        from, so a change to one tool of gb moves that tool alone
        (#240, ADR 0076); else the binary's digest, for a tool that
        reports none (a sibling's, a third party's, an older gb).
        None for a tool with no binary, or one not there yet, which a
        run reaches only to fail at the spawn naming it and whose key
        changes once it exists (review 2026-09-26, 1.10, the binary
        built while a task runs). a binary that is there and cannot
        be read is refused: it may still run (an execute-only file)
        while a key without it would not see it replaced (outside
        review 2026-10-15, N7).'''
        if self.binary_hash is not None:
            return self.binary_hash
        if self.build_hash:
            return f'build-{self.build_hash}'
        if self.binary is None:
            return None
        try:
            return cache.content_hash(self.binary, verify=verify)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise FlowError(f'tool {self.name}: its binary {self.binary} '
                            f'cannot be hashed ({exc.strerror or exc}); a '
                            f'task key without it would miss the binary '
                            f'being replaced') from None


ALL_CPUS = 0    # Resources(cpus=ALL_CPUS): the whole budget, alone
'''Resources(cpus=ALL_CPUS): the task takes the whole cpu budget and
runs alone (ADR 0020).'''


def normpath(path):
    '''a path as the graph keys it: one spelling per file, so that
    `./work/a.txt`, `work/a.txt` and `work/../work/a.txt` name one
    edge (review 2026-09-25, 2.5). lexical, like os.path.normpath.'''
    return os.path.normpath(str(path))


def _co_names(code):
    '''every name a code object and its nested code objects load.'''
    names = set(code.co_names) | set(code.co_freevars)
    for c in code.co_consts:
        if hasattr(c, 'co_code'):
            names |= _co_names(c)
    return names


def _closure_values(fn):
    '''a function's closure, name to value; empty for anything else.'''
    code = getattr(fn, '__code__', None)
    cells = getattr(fn, '__closure__', None)
    if code is None or not cells:
        return {}
    out = {}
    for name, cell in zip(code.co_freevars, cells):
        try:
            out[name] = cell.cell_contents
        except ValueError:          # an empty cell
            continue
    return out


def _is_code(val):
    '''what the identity walk follows rather than folds.'''
    return (inspect.isfunction(val) or inspect.isclass(val)
            or inspect.ismethod(val))


## the environment, which the identity walk names and never follows
## (review 2026-09-26, E8): an installed package sits under a
## site-packages or dist-packages directory, a virtualenv's included;
## the standard library under the interpreter's own directories; and
## gabbro itself, which an action calls into the way it calls numpy.
## a tool that runs gabbro's python is keyed on that code through
## PYTHON_SEAM below, not through the walk.
_ENV_PARTS = frozenset(('site-packages', 'dist-packages'))

## the tools whose binary hands the work to the python package (the
## python seam, ADR 0046), each with the module it runs; gbin runs
## io.info for a chunkstore. such a tool's identity is its binary and
## the package's python source (review 2026-10-08), so editing the
## module rebuilds what it wrote. tests/flow/test_real_tool.py holds
## this table to the calls in tools/*/main.c.
PYTHON_SEAM = {
    'backproject': 'passive.backproject',
    'convert':     'io.convert',
    'datavec':     'passive.datavec',
    'ddreloc':     'passive.ddreloc',
    'elevslice':   'passive.elevslice',
    'geometry':    'geometry',
    'graph':       'plot.cli',
    'grey':        'plot.cli',
    'hypoloc':     'passive.hypoloc',
    'in':          'io.info',
    'jointvs':     'passive.jointvs',
    'membrane':    'passive.membrane',
    'noisecorr':   'passive.noisecorr',
    'noisesrc':    'passive.noisesrc',
    'pairasym':    'passive.pairasym',
    'pickdisp':    'passive.pickdisp',
    'rayleigh':    'passive.rayleigh',
    'raytomo':     'passive.raytomo',
    'recovery':    'passive.recovery',
    'refrhead':    'passive.refrhead',
    'srclocate':   'passive.srclocate',
    'velbody':     'passive.velbody',
    'vsgate':      'passive.vsgate',
    'volgrid':     'passive.volgrid',
    'wiggle':      'plot.cli',
}

## the tools of the table whose module serves several and is handed
## the tool's own name ahead of its arguments (the 1 in their
## gbcli_python_tool call), and the one whose binary does its own
## work and only reaches python for a chunk store. the engine starts
## every other tool of the table as its module, never through the
## shim (ADR 0046, the amendment of 2026-12-01; proc.seam_start);
## scripts/check_seam.py holds both sets to tools/*/main.c.
SEAM_NAMED  = frozenset(('graph', 'grey', 'wiggle'))
SEAM_BINARY = frozenset(('in',))

_PACKAGE = __name__.split('.')[0]


def unsplit(what, d):
    '''
    A directory a child python is to import a package from through
    PYTHONPATH, refused when its path holds the separator python
    splits that list at: the package there is never imported, and the
    tool would end in a traceback or run another copy (issue #668).
    gbutil.c's refuse_split says the same for the launcher.

    Args:
        what (str):  what names the directory, as the refusal begins
        d    (Path): the directory

    Returns:
        Path: d

    Raises:
        FlowError: d's path holds os.pathsep
    '''
    if os.pathsep in str(d):
        sep = os.pathsep
        raise FlowError(f"{what} {d}, whose path holds '{sep}'; PYTHONPATH "
                        f"is split at '{sep}', so python cannot import the "
                        f"package from there: move it to a path without "
                        f"'{sep}' (docs/install.md)")
    return d


def _split_package(pkg):
    '''the directory $GB_PYTHONPATH means when its separators are a
    path's: a run of two or more of its entries, joined back, that
    holds the core's package, as gbutil.c's split_package finds it.
    None for an ordinary list.'''
    parts = pkg.split(os.pathsep)
    for i in range(len(parts)):
        for j in range(i + 2, len(parts) + 1):
            d = Path(os.pathsep.join(parts[i:j]))
            if (d / _PACKAGE / '__init__.py').is_file():
                return d
    return None


def seam_package(binary, env=None):
    '''the directory the launcher puts first on PYTHONPATH for a
    python-backed tool, found as gbutil.c's pkg_pythonpath finds it:
    $GB_PYTHONPATH when set, else a checkout's <root>/python or an
    installed prefix's <prefix>/lib/<name>/python within four levels
    above the binary's real location, else the package this engine
    imports, which is the one a pip install serves. a directory of
    the first two whose path holds os.pathsep is refused (unsplit).'''
    pkg = (env or {}).get('GB_PYTHONPATH') or os.environ.get('GB_PYTHONPATH')
    if pkg:
        ## a sibling's tools name two directories, the core's and the
        ## sibling's: the first that holds the package is the one
        ## python imports it from.
        parts = [Path(d) for d in pkg.split(os.pathsep) if d] or [Path(pkg)]
        for d in parts:
            if (d / _PACKAGE / 'flow' / 'cli.py').is_file():
                return d.resolve()
        whole = _split_package(pkg)
        if whole is not None:
            unsplit('GB_PYTHONPATH names', whole)
        return parts[0].resolve()
    if binary:
        for d in list(Path(os.path.realpath(binary)).parents)[:4]:
            for cand in (d / 'python', d / 'lib' / _PACKAGE / 'python'):
                if (cand / _PACKAGE / 'flow' / 'cli.py').is_file():
                    return unsplit('the package is in', cand.resolve())
    return Path(__file__).resolve().parents[2]


def seam_of(tool, info):
    '''
    What a python-backed tool runs, or None for a tool whose binary
    does the work.

    Args:
        tool (str):      the name the flow knows the tool by
        info (ToolInfo): what its binary said of itself

    Returns:
        (module, named, package) or None: the module its --describe
        names (a sibling's tool's among them; ADR 0046, the amendment
        of 2026-12-19), else for a binary that does not say, the
        core's table; whether the module is handed the tool's name
        first; and the module's top-level package
    '''
    py = getattr(info, 'python', None)
    if py and py.get('module'):
        mod = str(py['module'])
        return mod, bool(py.get('named')), mod.split('.')[0]
    name = info.name if info.name in PYTHON_SEAM else tool
    if name not in PYTHON_SEAM or name in SEAM_BINARY:
        return None
    return f'{_PACKAGE}.{PYTHON_SEAM[name]}', name in SEAM_NAMED, _PACKAGE


def sibling_package(top, binary, env=None):
    '''
    The directory a sibling's python package is imported from, found
    as gbutil.c's pkg_pythonpath finds it for a sibling's launcher.

    Args:
        top    (str):  the sibling's top-level package
        binary (str):  the tool's binary
        env    (dict): the environment the task runs in

    Returns:
        (Path or None, list): the first directory that holds
        <top>/__init__.py, among a checkout's <root>/python within four
        levels above the binary's real location, the entries of
        $GB_PYTHONPATH (the core's package, as for the core's tools),
        the task's PYTHONPATH and this interpreter's path (a pip
        install); and the directories the launcher would put first on
        PYTHONPATH, the checkout's then $GB_PYTHONPATH's
    '''
    env  = env or {}
    pkg  = env.get('GB_PYTHONPATH') or os.environ.get('GB_PYTHONPATH')
    head = []
    if binary:
        for d in list(Path(os.path.realpath(binary)).parents)[:4]:
            if (d / 'python' / top / '__init__.py').is_file():
                head = [unsplit("the tool's package is in", d / 'python')]
                break
    if pkg:
        head += [Path(d) for d in pkg.split(os.pathsep) if d]
    rest = env.get('PYTHONPATH') or os.environ.get('PYTHONPATH') or ''
    for d in head + [Path(d) for d in rest.split(os.pathsep) if d] \
            + [Path(d) for d in sys.path if d]:
        if (d / top / '__init__.py').is_file():
            return d.resolve(), head
    return None, head


def _env_roots():
    '''the directories that are the environment as a whole: gabbro's
    own package and the interpreter's standard library.'''
    paths = sysconfig.get_paths()
    roots = {Path(__file__).resolve().parents[1]}
    for k in ('stdlib', 'platstdlib'):
        if paths.get(k):
            roots.add(Path(paths[k]).resolve())
    return tuple(sorted(roots))


_ENV_ROOTS = _env_roots()


@functools.lru_cache(maxsize=None)
def in_environment(file):
    '''whether a source file is the environment rather than the flow:
    under a site-packages or dist-packages directory, under the
    standard library, or inside gabbro. a module with no file (a
    builtin) is the environment too. every other file is the flow's
    code, wherever it sits, and the identity walk follows it.'''
    if not file:
        return True
    fp = Path(file).resolve()
    if _ENV_PARTS & set(fp.parts):
        return True
    return any(r == fp or r in fp.parents for r in _ENV_ROOTS)


def _source_name(obj, file, root):
    '''how a followed file is named in the digest, beside its source
    text. a file in the action's own tree is named by its path
    relative to that tree, as it always was, so the same flow keys
    the same on a laptop and on the cluster. a file outside the tree
    is named by the module its code was defined in: its absolute
    path moves with every checkout, and its path relative to the
    tree moves whenever the shared code sits elsewhere relative to
    the flow (a lab library on PYTHONPATH, a sibling directory on
    one machine and a site directory on another), while the module
    name is fixed by the flow's own imports, and the source text
    beside it says what the code is.'''
    fp = Path(file).resolve()
    if fp.parent == root or root in fp.parents:
        return str(fp.relative_to(root))
    return f'module {getattr(obj, "__module__", "?")}'


## the compiler flags a code object keeps of its module's __future__
## imports; nested_scopes shares its bit with a flag every nested
## function carries
_FUTURE = functools.reduce(
    lambda a, b: a | b,
    (getattr(__future__, n).compiler_flag
     for n in __future__.all_feature_names if n != 'nested_scopes'))

## (file, future flags) to (text, {(name, first line): [code objects]}):
## what a source text compiles to, kept for the life of the process
## and replaced when the file's text is another, so a text is compiled
## once however many functions, tasks and flows ask (issue #338)
_COMPILED = {}


def _compiled(file, text, flags):
    '''the code objects a source text compiles to, by name and first
    line. compiled as the code that runs was: with the __future__
    features that code carries (a text run by exec inherits its
    caller's, a notebook cell an earlier cell's) and a top-level
    await let through, which a notebook allows. a text that does not
    compile gives none. the warnings of the compiler were given when
    the text was first loaded and are not given again.'''
    memo = _COMPILED.get((file, flags))
    if memo is not None and memo[0] == text:
        return memo[1]
    table = {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            top = compile(text, file, 'exec',
                          flags | ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
                          dont_inherit=True)
    except (SyntaxError, ValueError):
        top = None
    for c in (_codes(top) if top is not None else ()):
        table.setdefault((c.co_name, c.co_firstlineno), []).append(c)
    _COMPILED[(file, flags)] = (text, table)
    return table


class _Texts:
    '''the source text one identity walk reads, and the code it found
    that is not that text.

    the text is the file's own (issue #333). inspect reads through
    python's linecache, which keeps a file's lines while the file's
    size and time are the ones it read; where times are whole seconds
    a file rewritten at its own size in the second of its last read
    keeps its old lines until the process ends. so the first time a
    walk asks for a file, an entry that carries a time is dropped and
    the file read again. an entry with no time is left: it is the
    text a loader compiled and stored as such (cli._pin_source, a
    notebook's cell), not a reading of a file.

    the text is then held against what runs (issue #338): a
    function's code object must be one the text compiles to. it is
    not when the file was edited after the function was loaded, or
    when a module was loaded again from a bytecode cache that python
    took for current (a .pyc is told by its source's size and
    whole-second time). the key keeps the text, and the function is
    named in `stale`, for the engine to run its task without
    recording it (the ruling on #338, 2026-12-03).'''

    def __init__(self):
        self.fresh  = set()     # the files this walk has read
        self.stale  = set()     # code that is not the text of its file
        self.tables = {}        # (file, flags) to (its lines, _compiled)

    def source(self, obj, file):
        '''inspect.getsource(obj), over the text of `file` as it is
        now; raises what getsource raises.'''
        if file and file not in self.fresh:
            self.fresh.add(file)
            entry = linecache.cache.get(file)
            if entry is not None and not (len(entry) == 4
                                          and entry[1] is None):
                linecache.cache.pop(file, None)
        return inspect.getsource(obj)

    def check(self, fn, file, name):
        '''hold a function whose source was just read against the
        text of its file, and name it in `stale` when its code is not
        what that text compiles to.'''
        code  = fn.__code__
        flags = code.co_flags & _FUTURE
        lines = linecache.getlines(file)
        held  = self.tables.get((file, flags))
        if held is None or held[0] is not lines:
            held = (lines, _compiled(file, ''.join(lines), flags))
            self.tables[(file, flags)] = held
        if not any(c == code for c in
                   held[1].get((code.co_name, code.co_firstlineno), ())):
            self.stale.add(name)


class _Ledger:
    '''the identity digest of an action, and beside it one digest per
    function or class the walk folded, under the name gb why gives it
    (issue #292): every byte goes to both, the second filed under the
    code being walked when it was folded. the identity is the first
    alone, so a key is what it was. `texts` reads the source the walk
    folds (_Texts).'''

    def __init__(self):
        self.h       = digester()
        self.cur     = 'the action'
        self.per     = {}
        self.texts   = _Texts()
        self.unkeyed = set()    # values of a text the key cannot fold

    def update(self, data):
        self.h.update(data)
        if self.cur not in self.per:
            self.per[self.cur] = digester()
        self.per[self.cur].update(data)

    def hexdigest(self):
        return self.h.hexdigest()

    def sources(self):
        '''{name: digest} of each part of the code folded.'''
        return {k: v.hexdigest() for k, v in sorted(self.per.items())}


def _label(obj):
    '''how code is named inside a folded value: the stand-in the
    digest sees where the walk later hashes the code itself.'''
    return {'__code__': keys._name(obj)}


def _in_process(obj):
    '''code met inside a value the action memo folds: its name and
    its identity in this process, which is all the memo ever told two
    functions apart by. the memo lives no longer than its Flow.'''
    return {'__code__': keys._name(obj), 'id': id(obj)}


_MISSING = object()


def _place(value, root, home=None):
    '''a path the identity walk meets in a value, named so that the
    same flow keys the same in two directories (a checkout moved, gb
    repro's scratch tree): an absolute path inside the action's tree
    by its path relative to the tree; one beside the module holding
    the value (a shared helper reading its own __file__) by that
    module's name and its path relative to the module's directory;
    None for any other, which is folded as it is. an os.PathLike
    keeps its class.'''
    s = os.fspath(value)
    if not isinstance(s, str) or not os.path.isabs(s):
        return None
    real = Path(os.path.realpath(s))
    if real == root or root in real.parents:
        out = {'__tree__': str(real.relative_to(root))}
    elif home is not None and (real == home[1] or home[1] in real.parents):
        out = {'__beside__': home[0], 'path': str(real.relative_to(home[1]))}
    else:
        return None
    if not isinstance(value, str):
        out['class'] = type(value).__name__
    return out


def _home(module, file):
    '''(module name, its directory) for _place; None without a file.'''
    if not file:
        return None
    return module, Path(file).resolve().parent


def _fold(name, val, h, code, root=None, home=None):
    '''fold one named value into the digest, code inside it handed
    to the walk and a path inside the tree named by _place; an
    unfoldable value is a refusal naming it.'''
    place = None if root is None else (lambda v: _place(v, root, home))
    try:
        c = keys.canonical(val, code=code, label=name, place=place)
    except keys.Unfoldable as exc:
        raise FlowError(f'the action reaches {exc}; a task cannot be keyed '
                        f'on it') from None
    h.update(f'{name}={json.dumps(c, sort_keys=True)}\0'.encode())


## what python writes into a class's namespace as it makes the class,
## not a statement of its body: abc keeps its registry there
_MADE = frozenset(('_abc_impl',))


def _values_of(space):
    '''the values a class body or a module's top level left in its
    namespace (issue #424), (name, value) in name order: not code,
    which the walk follows and holds against its text, not a module,
    and not a descriptor (a property, a slot), whose behaviour is
    code of its class. a dunder name is python's own (__module__,
    __doc__, __file__, __builtins__) or a protocol hook, and is left
    out with what python makes (_MADE).'''
    for name, v in sorted(space.items()):
        if (name.startswith('__') and name.endswith('__')) or name in _MADE:
            continue
        if isinstance(v, (staticmethod, classmethod)) or _is_code(v) \
                or inspect.ismodule(v):
            continue
        if hasattr(type(v), '__get__') and not callable(v):
            continue
        yield name, v


def _fold_values(where, label, space, h, code, root, home):
    '''fold the values of a class body or of a module taken whole as
    they are in this process, beside the text the walk hashed (issue
    #424, course 1): a session that edited the text and holds the old
    value takes a key of its own, which gb, reading the new value,
    never computes. a value the key cannot fold is not refused, since
    the code never names it: it joins the ledger's unkeyed, and its
    task runs without a record, as code that is not its text does
    (issue #338).'''
    place = None if root is None else (lambda p: _place(p, root, home))
    for name, v in _values_of(space):
        try:
            c = keys.canonical(v, code=code, label=f'{label}.{name}',
                               place=place)
        except keys.Unfoldable:
            h.unkeyed.add(('value', f'{where} ({label}.{name}, a '
                                    f'{keys._name(v)})'))
            h.update(f'{label}.{name} unfoldable\0'.encode())
            continue
        h.update(f'{label}.{name}={json.dumps(c, sort_keys=True)}\0'
                 .encode())


## names that read an attribute the code does not spell (review
## 2026-10-08): a function that uses one reaches any attribute of a
## module it names, so a module of the flow's code it reaches is
## hashed whole and every function and class defined there followed.
_DYNAMIC = frozenset(('getattr', 'vars', '__dict__', '__getattribute__',
                      'attrgetter', 'methodcaller', 'globals',
                      'import_module', '__import__'))

## the builtin names (issue #552): a module of the environment is not
## asked for them. code that loads the builtin `str` beside `np` had
## the walk ask numpy for `np.str`, on which numpy 2 warns at every
## plan. the walk names a module of the environment's code and does
## not follow it, so no key moves unless such a module hands out the
## flow's own code under a builtin name; `gb why` no longer names a
## file of the environment reached only through one (`gabbro.open`).
_BUILTIN_NAMES = frozenset(vars(builtins))


def _codes(code):
    '''a code object and every code object nested in it.'''
    yield code
    for c in code.co_consts:
        if hasattr(c, 'co_code'):
            yield from _codes(c)


def _const_of(ins):
    '''the constant an instruction loads, or _MISSING.'''
    if ins.opname in ('LOAD_CONST', 'LOAD_SMALL_INT'):
        return ins.argval
    return _MISSING


def _imports_in(code):
    '''(name, level, fromlist) for every import statement in a code
    object and the code nested in it: the two constants an import
    loads before IMPORT_NAME are its level and its fromlist.'''
    out = []
    for c in _codes(code):
        prev = []
        for ins in dis.get_instructions(c):
            if ins.opname == 'IMPORT_NAME':
                level = _const_of(prev[0]) if len(prev) == 2 else 0
                names = _const_of(prev[1]) if len(prev) == 2 else None
                out.append((ins.argval,
                            level if isinstance(level, int) else 0,
                            names if isinstance(names, tuple) else ()))
            prev = (prev + [ins])[-2:]
    return out


def _import_target(full, anchor):
    '''(module, origin) for a module an import statement in walked code
    names: from sys.modules, or found as the code would find it here
    and, failing that, from the directory of the file that holds the
    code, which is where a flow's own module sits. a module of the
    environment is found and not imported, (None, its origin, '' for
    a builtin); one that cannot be found is (None, None).'''
    mod = sys.modules.get(full)
    if mod is not None:
        return mod, getattr(mod, '__file__', None)
    added = False
    try:
        try:
            spec = importlib.util.find_spec(full)
        except (ImportError, ValueError):
            spec = None
        if spec is None and anchor and anchor not in sys.path:
            sys.path.insert(0, anchor)
            added = True
            importlib.invalidate_caches()
            try:
                spec = importlib.util.find_spec(full)
            except (ImportError, ValueError):
                spec = None
        if spec is None:
            return None, None
        origin = (spec.origin or '') if spec.has_location else ''
        if in_environment(origin):
            return None, origin
        try:
            return importlib.import_module(full), origin
        except Exception:                                     # noqa: BLE001
            return None, origin
    finally:
        if added:
            sys.path.remove(anchor)


def _fold_whole(mod, mfile, h, root, out, code):
    '''a module of the flow's code reached by a function that reads
    attributes it does not spell: its source text, named as
    _source_name names a file, every function and class defined in
    it, to follow, and its module-level values as they are
    (_fold_values).'''
    try:
        src = h.texts.source(mod, inspect.getsourcefile(mod))
    except (OSError, TypeError):
        return
    fp   = Path(mfile).resolve()
    name = (str(fp.relative_to(root)) if fp.parent == root
            or root in fp.parents else f'module {mod.__name__}')
    h.update(f'{name}\0{src}\0'.encode())
    for _attr, v in sorted(vars(mod).items()):
        if _is_code(v) and getattr(v, '__module__', None) == mod.__name__:
            out.append(v)
    _fold_values(name, mod.__name__, vars(mod), h, code, root,
                 _home(mod.__name__, mfile))


def _walk_module(label, mod, names, ctx, seen):
    '''a module a function reaches, looked into for the attributes the
    same code loads, so `steps.helper()` is followed like a bare
    `helper()`, `steps.SCALE` folded like a bare `SCALE`, and
    `pkg.mod.f()` walked through the submodule; a module of the
    environment keeps its attributes, and its file joins `skipped`;
    it is not asked for a builtin name (`str`, `max`; issue #552),
    while a module of the flow's code is asked for every name, its
    own `max` or `filter` included.

    Args:
        label : the name the digest gives the module's attributes
        mod   : the module
        names : every name the function's code loads
        ctx   : (h, root, code, skipped, out, whole), the walk's state
        seen  : ids of the modules this function has walked

    Returns:
        None; the code to follow is appended to ctx's out
    '''
    if id(mod) in seen:
        return
    seen.add(id(mod))
    h, root, code, skipped, out, whole = ctx
    mfile  = getattr(mod, '__file__', None)
    inside = not in_environment(mfile)
    if mfile and not inside:
        skipped.add(str(Path(mfile).resolve()))
    for attr in sorted(names):
        if not inside and attr in _BUILTIN_NAMES:
            continue
        v = getattr(mod, attr, _MISSING)
        if v is _MISSING:
            continue
        if _is_code(v):
            out.append(v)
        elif inspect.ismodule(v):
            if not in_environment(getattr(v, '__file__', None)):
                _walk_module(f'{label}.{attr}', v, names, ctx, seen)
        elif inside:
            _fold(f'{label}.{attr}', v, h, code, root,
                  _home(mod.__name__, mfile))
    if whole and inside and mfile:
        _fold_whole(mod, mfile, h, root, out, code)


def _walk_imports(fn, names, ctx, seen):
    '''the modules a function imports in its own body, which are not
    in its globals (review 2026-10-08): each is walked as a module it
    names is, and what `from m import x` binds is followed or folded
    as a global would be. a module that cannot be found when planning
    is named in the digest and in `skipped`.'''
    h, root, code, skipped, out, _whole = ctx
    pkg    = fn.__globals__.get('__package__') or ''
    anchor = fn.__globals__.get('__file__')
    anchor = str(Path(anchor).resolve().parent) if anchor else None
    for name, level, fromlist in _imports_in(fn.__code__):
        try:
            full = (importlib.util.resolve_name('.' * level + name, pkg)
                    if level else name)
        except (ImportError, ValueError):
            full = None
        mod, origin = (_import_target(full, anchor) if full
                       else (None, None))
        if mod is None:
            if origin and os.path.isfile(origin):
                skipped.add(str(Path(origin).resolve()))
            elif origin is None:
                h.update(f'import {full or name} unresolved\0'.encode())
                skipped.add(f'{full or name} (not importable when '
                            f'planning)')
            continue
        _walk_module(full, mod, names, ctx, seen)
        if not fromlist and '.' in full:
            top = sys.modules.get(full.split('.')[0])
            if top is not None:
                _walk_module(top.__name__, top, names, ctx, seen)
        inside = not in_environment(getattr(mod, '__file__', None))
        for item in fromlist:
            if item == '*':
                continue
            v = getattr(mod, item, _MISSING)
            if v is _MISSING:
                v = _import_target(f'{full}.{item}', anchor)[0] or _MISSING
            if v is _MISSING:
                continue
            if _is_code(v):
                out.append(v)
            elif inspect.ismodule(v):
                _walk_module(f'{full}.{item}', v, names, ctx, seen)
            elif inside:
                _fold(f'{full}.{item}', v, h, code, root,
                      _home(mod.__name__, getattr(mod, '__file__', None)))


def _reached(fn, h, root, code, skipped):
    '''what a function reaches by name: the functions and classes
    to follow, in a stable order, with every value it names folded
    into the digest as it goes (code inside a value, a dispatch
    table say, goes to the walk through `code`). a module it names,
    or imports in its own body, is walked by _walk_module; a function
    that reads attributes it does not spell (getattr and its kin)
    takes the modules of the flow's code it reaches whole.'''
    names   = _co_names(fn.__code__)
    scope   = dict(fn.__globals__)
    scope.update(_closure_values(fn))
    home    = _home(fn.__module__, fn.__globals__.get('__file__'))
    out     = []
    seen    = set()
    ctx     = (h, root, code, skipped, out, not _DYNAMIC.isdisjoint(names))
    for name in sorted(names):
        if name not in scope:
            continue
        val = scope[name]
        if _is_code(val):
            out.append(val)
        elif inspect.ismodule(val):
            _walk_module(name, val, names, ctx, seen)
        else:
            _fold(name, val, h, code, root, home)
    _walk_imports(fn, names, ctx, seen)
    ## popped from the end: reverse so the walk reads in name order
    out.reverse()
    return out


def _unwrap_action(fn):
    '''the function or class whose source file anchors the walk.'''
    while isinstance(fn, functools.partial):
        fn = fn.func
    if inspect.ismethod(fn):
        fn = fn.__func__
    if not (inspect.isfunction(fn) or inspect.isclass(fn)):
        fn = type(fn)
    return fn


def _instance_of(fn):
    '''the instance an action carries: a bound method's self, or the
    callable object itself; None for a plain function or class.'''
    while isinstance(fn, functools.partial):
        fn = fn.func
    if inspect.ismethod(fn):
        return fn.__self__
    if inspect.isfunction(fn) or inspect.isclass(fn):
        return None
    return fn


@dataclass(init=False)
class Resources:
    '''what a task needs to run (PLAN sect. 6.5), attached per task
    with a flow-level default. never part of the task key: resources
    change where a task runs, not its bytes.

    cpus=0 (ALL_CPUS) declares that the task takes all of the cpu
    budget (ADR 0020): the local pool admits it only when nothing
    else is running, nothing else is admitted beside it, and its
    tools run on the whole budget (OMP_NUM_THREADS); an srun step
    asks for the budget, an sbatch job for an exclusive node. for
    the tail of a run and for a tool that scales across the node.

    what a flow states is told apart from a default (stated()): under
    sbatch a stated value rides the command line, which beats the
    site's SBATCH_* environment, while a default is an #SBATCH line
    the environment may override.

    host names another machine the task runs on, reached by ssh
    (issue #550, ADR 0081): a Host the flow registered with f.host(),
    or an ssh destination taken as it is. like every field here it
    moves the work and not the bytes, so it never enters the key;
    the sidecar names where the task ran.'''
    cpus:       int = 1             # 0 means all of the budget
    mem:        str = '4G'          # sbatch --mem syntax
    time:       str = '01:00:00'    # sbatch --time syntax
    gpus:       int = 0
    partition:  str = None
    constraint: str = None
    account:    str = None
    host:       str = None          # a Host's name, or an ssh destination

    def __init__(self, *args, **kw):
        names = [f.name for f in fields(Resources)]
        if len(args) > len(names):
            raise TypeError(f'Resources() takes at most {len(names)} '
                            f'arguments, not {len(args)}')
        given = dict(zip(names, args))
        for k, v in kw.items():
            if k not in names:
                raise TypeError(f'Resources() got an unexpected keyword '
                                f'argument {k!r}')
            if k in given:
                raise TypeError(f'Resources() got multiple values for '
                                f'argument {k!r}')
            given[k] = v
        for f in fields(Resources):
            setattr(self, f.name, given.get(f.name, f.default))
        self._given = frozenset(given)

    def stated(self):
        '''the fields the flow states, in field order: each one given
        when this was made, and any whose value is not the default
        (set on it afterwards, say).'''
        return [f.name for f in fields(self)
                if f.name in self._given or getattr(self, f.name) != f.default]

    @property
    def takes_all(self):
        '''cpus=0: the whole budget, alone.'''
        return self.cpus == ALL_CPUS


@dataclass
class Host:
    '''another machine a flow's tasks run on, reached by ssh (issue
    #550, ADR 0081): the name Resources(host=) gives, and how to
    reach and use the machine. registered with f.host(); a host a
    task names and the flow never registered is Host(name=that name),
    the defaults below. none of it enters a task key.

    Attributes:
        name (str): what Resources(host=) names.
        ssh (str): the ssh destination (a name of ~/.ssh/config, or
            user@machine); None takes name.
        workdir (str): the directory on the host under which each
            task gets one of its own, relative to the host's home
            unless absolute.
        python (str): the interpreter on the host that starts a task
            there and runs a python action; it needs the standard
            library only, and what the action imports.
        path (str): directories put in front of the host's PATH for a
            tool's task, where gabbro's tools are; None leaves PATH.
        jobs (int): how many of the flow's tasks run on the host at
            once.
    '''
    name:    str
    ssh:     str = None
    workdir: str = '.gabbro-remote'
    python:  str = 'python3'
    path:    str = None
    jobs:    int = 1

    @property
    def dest(self):
        '''the ssh destination.'''
        return self.ssh or self.name


@dataclass
class Task:
    '''one step of a flow: a tool run on its inputs to write one
    output, or a python callable run in the tool's place. a flow takes
    it through f.add(Task(...)).

    Attributes:
        name (str): unique in the flow; plan(), why() and the cli
            name the task by it.
        tool (str): the name of a tool the flow knows, registered
            with f.tool() or found by its resolver.
        inputs (list): the paths the task reads.
        output (str): the one path the task writes.
        params (dict): the tool's parameters by name, as its manual
            names them; part of the task key.
        action (callable): run in-process in place of the tool's
            binary, as action(inputs, output, params), with the three
            fields above; it writes output itself. with no binary
            registered for the tool, the callable's code is the tool
            part of the key, so editing it reruns the task.
        pipeline (list): stages [(tool, params), ...] run as one shell
            pipe with no intermediate on disk; when set, tool and
            params are unused and each stage is keyed apart.
        resources (Resources): what the task needs to run; None takes
            the flow's default.
        group (str): set by f.map(); one sbatch --array per group.
        pack (bool): whether the output is one file with its binary
            inline; None takes the flow's default (True).
    '''
    name:     str
    tool:     str
    inputs:   list
    output:   str
    params:   dict    = field(default_factory=dict)
    action:   object  = None    # callable(inputs, output, params)
    ## a pipeline task is one node whose stages run as a single shell
    ## pipe, intermediates never on disk (PLAN sect. 6.3). when set,
    ## `params` is unused and the key is computed per stage.
    pipeline: list    = None    # [(tool_name, params), ...]
    resources: Resources = None # None means the flow's default
    group:    str     = None    # set by f.map; one sbatch --array
    pack:     object  = None    # None means the flow's default (True)


class Flow:
    '''a flow: the tasks of one project, their tools, and the content
    cache that decides what reruns. build(f) in a flow file fills one
    through tool(), add(), run() (the pipeline form), map() and
    fetch(); plan(), why(), stale() and run() then answer against the
    cache. public attributes: workdir (the .gabbro directory), cache
    (the Cache in it), tasks (in declaration order), by_name and
    by_out (task lookups by name and by output path), tools (name to
    ToolInfo), env and allowlist (what a task key may notice of the
    environment), resources (the default Resources), pack (the
    default output layout), trusted and trusted_stat (inputs hashed
    once), results (named result sets), engine_version, only and
    forced (the tasks a run is limited to and the tasks it runs again
    when they are up to date, which gb run's targets and --force set).'''

    def __init__(self, workdir, env=None, allowlist=(),
                 engine_version=keys.ENGINE_VERSION):
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.cache   = Cache(self.workdir / 'cache.db')
        self.tasks   = []
        self.by_name = {}
        self.by_out  = {}
        self.tools   = {}
        ## the machines a task may run on by Resources(host=), by name
        ## (issue #550); f.host() fills it
        self.hosts   = {}
        self.env     = dict(env or {})
        self.allowlist      = list(allowlist)
        self.engine_version = engine_version
        ## what tasks that state nothing get; a flow file may replace
        ## it inside build(f).
        self.resources      = Resources()
        ## how an output is laid out: packed, one file with the binary
        ## inline, unless a task or the flow says pack=False, in which
        ## case the header is the target and the binary goes to the
        ## GB_DATAPATH mirror (the same rule as every tool by hand).
        ## never part of a task key: it changes where bytes sit, not
        ## what they are.
        self.pack           = True
        ## paths hashed once and never rehashed (PLAN sect. 6.4):
        ## f.fetch and --trust-inputs both land here, so their trust
        ## stories cannot drift apart. exact path strings.
        ## trusted_stat is the same tier, first fingerprint by stat.
        self.trusted        = set()
        self.trusted_stat   = set()
        ## an action-backed task's code identity, memoized per code
        ## object: getsource tokenizes, and a plan asks per task.
        ## each entry is (identity, the files of the environment the
        ## walk reached and did not follow, the code it found that is
        ## not the text of its file); _skipped collects the second
        ## while environment_of asks for them, _doubt the third for
        ## the key _parts is taking.
        self._action_ids    = {}
        self._doubt         = set()
        ## task name to the code its last key found that is not the
        ## text of its file (issue #338), and the values of a class
        ## body or a module taken whole it could not fold (issue
        ## #424), as (kind, name) pairs: such a task runs, and
        ## nothing is recorded for it
        self._unsure        = {}
        ## an action identity's digests per function and class, what
        ## a record keeps beside its key so gb why can name the code
        ## that moved (issue #292)
        self._action_srcs   = {}
        self._skipped       = None
        ## a python-backed tool's package digest, per package directory
        ## and tier: a plan asks per task, and the package is the same.
        self._seam_ids      = {}
        ## callable(tool_name) -> ToolInfo, for pipelines naming tools
        ## nobody registered. the cli wires proc.resolve in; a bare
        ## engine has none and says so.
        self.resolver = None
        ## side_outputs(), a path a task writes through a parameter to
        ## that task; None until asked, dropped by add (issue #243)
        self._side = None
        ## an action's label to the binary the resolver found for it,
        ## or None (issue #281)
        self._label_bins = {}
        ## f.result: name -> [output paths], the reporting surface
        ## gb status reads (PLAN sect. 6.3). never a plot.
        self.results  = {}
        ## the errors of the tasks that failed in this run, in the
        ## order they failed: the first is raised, and the cli names
        ## the others (issue #290)
        self.run_errors = []
        ## the names of the tasks a plan and a run are limited to, or
        ## None for every task, and of the tasks that run when they
        ## are up to date (issue #246): gb run's targets with what
        ## they read, and its --force. neither enters a key or a
        ## record, and a forced task records what any run of it does.
        self.only   = None
        self.forced = set()

    ## ---- construction ---------------------------------------------

    def tool(self, info: ToolInfo):
        self.tools[info.name] = info
        return info

    def host(self, info: Host):
        '''register a machine tasks may run on (issue #550): a task
        whose Resources name it runs there by ssh. returns the Host.'''
        if not isinstance(info, Host):
            raise FlowError(f'f.host() takes a Host, not {info!r}')
        if not info.name or not isinstance(info.name, str):
            raise FlowError('a Host needs a name, what Resources(host=) '
                            'gives')
        if int(info.jobs) < 1:
            raise FlowError(f'host {info.name}: jobs={info.jobs}; a host '
                            f'runs at least one task at a time')
        self.hosts[info.name] = info
        return info

    def host_of(self, task):
        '''the Host a task runs on, or None for this machine: the one
        registered under the name its Resources give, else a Host of
        that name, reached as an ssh destination with the defaults.'''
        name = self.resources_of(task).host
        if not name:
            return None
        return self.hosts.get(name) or Host(name=name)

    def add(self, task: Task):
        '''one task per output: two tasks naming one file would race
        for it, and both records would vouch for whichever finished
        last (review 2026-09-26, 1.6). refused here, naming both. the
        task's paths are normalised first, so an edge is matched by
        the file and not by its spelling (review 2026-09-25, 2.5):
        `./work/a.txt` and `work/a.txt` are one file. one task per
        name too: a second task under a taken name would shadow the
        first in the registry and drop it from the plan without a
        word (outside review 2026-10-15, M2). an input may be the
        Task that produces it, taken as its output with the edge, as
        f.run takes it (issue #291); anything that is neither a path
        nor a Task is refused, naming it, rather than spelled into a
        file name.'''
        ins = []
        for i in task.inputs:
            if isinstance(i, Task):
                i = i.output
            elif not isinstance(i, (str, os.PathLike)):
                raise FlowError(f'task {task.name}: input {i!r} is neither '
                                f'a path nor a Task; inputs are paths, or '
                                f'the Task f.run returned')
            ins.append(normpath(i))
        task.inputs = ins
        task.output = normpath(task.output)
        other = self.by_name.get(task.name)
        if other is not None:
            raise FlowError(f'a task named {task.name!r} already exists '
                            f'(it produces {other.output}); task names '
                            f'are unique')
        other = self.by_out.get(task.output)
        if other is not None:
            raise FlowError(f'tasks {other.name!r} and {task.name!r} both '
                            f'produce {task.output}; one task per output')
        self.tasks.append(task)
        self.by_name[task.name] = task
        self.by_out[task.output] = task
        self._side = None
        return task

    def _tool_of(self, task):
        return self._tool_named(task.tool)

    def resources_of(self, task):
        '''the task's own resources, or the flow default. public
        because every executor that places work needs the answer.'''
        return task.resources if task.resources is not None \
            else self.resources

    def pack_of(self, task):
        '''whether the task's output is packed: its own say, else the
        flow's.'''
        return bool(task.pack if task.pack is not None else self.pack)

    def _tool_named(self, name):
        return self.tools.get(name, ToolInfo(name=name, tool_id=name))

    ## ---- the pipeline DSL (PLAN sect. 6.3) --------------------------

    def fetch(self, pattern, dataset=None, trust=True):
        '''raw inputs into the flow (PLAN sect. 6.3): resolve a glob
        or a single path, fail at plan time when nothing is there,
        and mark the files trusted, hashed once and never rehashed
        by the stat tier, the same machinery as --trust-inputs
        (PLAN sect. 6.4). trust is the user stating the data is
        immutable; an edit behind it is invisible to plan and run
        until --verify=hash, which rehashes everything, trust
        included (the escape hatch PLAN sect. 6.4 names; review
        2026-09-25, 2.3). a trusted header whose binary is gone
        makes no task stale either, and is named in a line on stderr
        (issue #237, check_lost). fetch(..., trust=False) exists
        for data that may move. trust='stat' makes the first
        fingerprint a stat (path, size, mtime) instead of a read of
        the content (PLAN sect. 6.4, the D-hash ruling): for inputs
        too large to read once per work directory. returns the sorted
        matches as a list
        for a glob, the single path otherwise. remote datasets are
        not built yet.'''
        if dataset is not None:
            raise FlowError('remote datasets are not built yet; '
                            'fetch takes a local path or glob')
        pat  = str(pattern)
        hits = sorted(normpath(h) for h in globmod.glob(pat))
        if not hits:
            raise FlowError(f'fetch matched nothing at {pat!r}')
        if trust == 'stat':
            self.trusted_stat.update(hits)
        elif trust is True:
            self.trusted.update(hits)
        elif trust is not False:
            raise FlowError(f'fetch trust= takes True, False, or '
                            f"'stat', not {trust!r}")
        return hits if any(c in pat for c in '*?[') else hits[0]

    def map(self, target, inputs, *, pipeline, name=None,
            resources=None, pack=None):
        '''one pipeline over N inputs, one task per element (PLAN
        sect. 6.5): each element gets its own key, output, and
        sidecar, with the output rendered from a template ({stem} is
        the element's first input stem, {i} its index). an element
        may be one input or a tuple of them; each task still has one
        output (the multi-output design item, handover sect. 2.2, is
        noted, not built). returns the tasks in input order, ready to
        feed a downstream stack. the tasks share a group, which the
        array executor submits as one sbatch --array.'''
        tmpl = str(target)
        if '{' not in tmpl:
            raise FlowError('map needs a target template with {stem} '
                            'or {i}, so each element gets its own '
                            'output')
        group = name or (re.sub(r'\{[^}]*\}', '', Path(tmpl).stem)
                         .strip('-_.') or 'map')
        elems = []
        for i, el in enumerate(inputs):
            ins   = list(el) if isinstance(el, (list, tuple)) else [el]
            first = ins[0]
            stem  = Path(first.output if isinstance(first, Task)
                         else str(first)).stem
            elems.append((tmpl.format(stem=stem, i=i), ins))
        outs = [o for o, _ in elems]
        if len(set(outs)) != len(outs):
            raise FlowError(f'the map template {tmpl!r} renders '
                            f'duplicate outputs; add {{i}}')
        return [self._declare(out, ins, pipeline, f'{group}-{i}',
                              resources, group=group, pack=pack)
                for i, (out, ins) in enumerate(elems)]

    def result(self, name, outputs):
        '''a named group of outputs to report on (PLAN sect. 6.3):
        gb status says how many of a result's outputs are up to date,
        and nothing else is made of it. never a plot (sect. 5.7).
        outputs are paths or the Tasks that produce them, and every
        one must be produced by this flow; returns the paths.'''
        if isinstance(outputs, (str, Task)):
            outputs = [outputs]
        outs = [normpath(o.output if isinstance(o, Task) else o)
                for o in outputs]
        if not outs:
            raise FlowError(f'result {name!r} names no outputs')
        if name in self.results:
            raise FlowError(f'a result named {name!r} already exists')
        for o in outs:
            if o not in self.by_out:
                raise FlowError(f'result {name!r} names {o}, which no '
                                f'task produces')
        self.results[name] = outs
        return outs

    def _declare(self, target, inputs, pipeline, name, resources,
                 group=None, pack=None):
        stages = []
        for s in pipeline:
            if isinstance(s, str):
                s = (s, {})
            try:
                tool, params = s
            except (TypeError, ValueError):
                raise FlowError(f'a pipeline stage is (tool, params) or '
                                f'a bare tool name, not {s!r}') from None
            ## a python bool renders as the y/n the wrappers use, so
            ## a raw dict and a wrapper call spell the same stage the
            ## same way. only bool objects: a string stays whatever
            ## the caller typed.
            stages.append((str(tool),
                           {k: ('y' if v is True else
                                'n' if v is False else v)
                            for k, v in (params or {}).items()}))

        ins    = [normpath(i.output if isinstance(i, Task) else i)
                  for i in inputs]
        target = normpath(target)
        if target in ins:
            raise FlowError(f'task output {target!r} is also one of its '
                            f'inputs; a task cannot read and overwrite '
                            f'one file. give the output another name')

        for i, (tool, params) in enumerate(stages):
            if tool not in self.tools:
                ## what a new user can act on (issue #169): the package
                ## runs the C tools and does not carry them.
                if self.resolver is None:
                    raise FlowError(
                        f'pipeline names tool {tool!r}, which is not '
                        f'registered and this flow has no resolver. the '
                        f'python package runs the C tools and does not '
                        f'carry them: build and install them with make '
                        f'install (docs/install.md) and put them on PATH, '
                        f'then run the flow with gb run, which finds them '
                        f'itself, or set f.resolver = gabbro.flow.resolve; '
                        f'f.tool(describe(<binary>)) registers one by hand')
                self.tool(self.resolver(tool))
            ## out= and output= are every tool's universal option, not
            ## a declared param: the last stage may name the task's
            ## output with either and write it by seek (the executor
            ## keeps the redirect); issue #289 for output=
            for opt in ('out', 'output'):
                if opt not in params:
                    continue
                if i != len(stages) - 1 or \
                        normpath(params[opt]) != target:
                    raise FlowError(f'{tool}: {opt}= may only name the '
                                    f'task output {target!r}, on the '
                                    f'last stage')
                params = {k: v for k, v in params.items() if k != opt}
            self._check_params(tool, self.tools[tool], params, stage=True)

        tname = name or Path(target).stem
        self._check_positionals(tname, stages, ins)
        if tname in self.by_name:
            raise FlowError(f'a task named {tname!r} already exists; '
                            f'pass name= to disambiguate')
        return self.add(Task(name=tname,
                             tool='|'.join(t for t, _ in stages),
                             inputs=ins, output=target,
                             pipeline=stages, resources=resources,
                             group=group, pack=pack))

    def validate(self):
        '''the checks that need the whole flow, made once build(f) has
        returned (the cli's load_flow) and again before a plan, a why
        and a run, so that none depends on the order of the lines of
        build(f). a plain task, with no action, has its tool resolved
        as a pipeline stage has, when the flow has a resolver, and its
        parameters checked against the tool's interface (issue #286).
        a task with an action whose label is the name of a tool is
        refused, whatever the rest of the flow uses (issue #281): the
        run would start the tool and never call the function. the
        files tasks write through a parameter are found afresh, and
        two writers of one are refused (issue #243).'''
        self._side = None
        self.side_outputs()
        for t in self.tasks:
            ## a task on another host writes its output there and the
            ## engine brings the file back (issue #550): a split
            ## layout's binary is in a mirror of that host's
            if self.host_of(t) is not None and not self.pack_of(t):
                raise FlowError(f'task {t.name} runs on host '
                                f'{self.host_of(t).name} with pack=False; '
                                f'a task on another host writes its '
                                f'output packed, so leave pack= at its '
                                f'default for it')
            if t.pipeline:
                continue
            if t.action is not None:
                binary = self._binary_of_label(t.tool)
                if binary is not None:
                    raise FlowError(f'task {t.name} has an action, and its '
                                    f'label tool={t.tool!r} is the name of '
                                    f'the tool {t.tool} ({binary}); label a '
                                    f"task with an action tool='py'")
                continue
            if self.resolver is None:
                continue
            if t.tool not in self.tools:
                self.tool(self.resolver(t.tool))
            self._check_params(t.tool, self.tools[t.tool], t.params)

    @staticmethod
    def _param_paths(task):
        '''the values that may name a file a task writes through a
        parameter (issue #243): every string parameter of its
        pipeline's stages, or of a plain task or an action (a tool's
        convert hdr=, a second file a function writes).'''
        dicts = [ps for _, ps in task.pipeline] if task.pipeline else \
            [task.params]
        return [normpath(v) for d in dicts for v in d.values()
                if isinstance(v, str) and v]

    def side_outputs(self):
        '''{path: the task that writes it through a parameter} (issue
        #243): a file in some task's inputs= that no task outputs and
        that is the value of a string parameter of another task (of
        a stage, a plain task or an action), which does not list it
        among its own inputs. that task is the file's producer: its
        readers are ordered after it and digest the file after it
        ran. two tasks writing one file so are refused, naming both
        and a reader.'''
        if self._side is not None:
            return self._side
        read = {}
        for t in self.tasks:
            for i in t.inputs:
                read.setdefault(i, t)
        side = {}
        for t in self.tasks:
            for p in self._param_paths(t):
                if p not in read or p in self.by_out or p in t.inputs:
                    continue
                other = side.get(p)
                if other is not None and other is not t:
                    raise FlowError(f'tasks {other.name!r} and {t.name!r} '
                                    f'both write {p} through a parameter, '
                                    f'and task {read[p].name!r} reads it; '
                                    f'one task per output')
                side[p] = t
        self._side = side
        return side

    def producer(self, path):
        '''the task that makes a path: its output, else the file its
        stage writes through a parameter (side_outputs); None for a
        file no task makes.'''
        task = self.by_out.get(path)
        return task if task is not None else self.side_outputs().get(path)

    def producers(self):
        '''{path: task} of every file a task makes, its outputs and
        the files written through a parameter: the edges the graph
        draws.'''
        return {**self.side_outputs(), **self.by_out}

    def _binary_of_label(self, label):
        '''the binary of the tool a label names, in a flow with a
        resolver, as gb gives every flow: registered with a binary,
        or, when not registered, found by the resolver (memoised per
        label; a resolver that finds nothing means no tool). a tool
        registered by a digest alone, as the test adapters register
        theirs, is no binary. a flow with no resolver, a bare engine
        whose own run calls an action whatever its label (the
        adversarial suite's stand-ins for a tool), names none.'''
        if self.resolver is None:
            return None
        info = self.tools.get(label)
        if info is not None:
            return info.binary
        if label not in self._label_bins:
            from .proc import ProcError
            try:
                found = self.resolver(label).binary
            except (ProcError, FlowError, OSError):
                found = None
            self._label_bins[label] = found
        return self._label_bins[label]

    def _check_positionals(self, tname, stages, ins):
        '''plan-time refusal of an input the first tool of a pipeline
        does not read (issue #232). a pipeline's output is the
        redirect, so its first tool is given the task's inputs by
        position and nothing after them: one more than the tool reads
        is in its output slot, and the tool writes its result over
        that file, a fetched one included, and nothing to the
        target.'''
        tool = stages[0][0]
        most = self.tools[tool].max_inputs
        if most is None:
            return
        named = {}
        for _, ps in stages:
            named.update(ps)
        pos = positional_inputs(ins, named)
        if len(pos) <= most:
            return
        reads = ('no input' if most == 0 else
                 'one input' if most == 1 else f'{most} inputs')
        extra = ', '.join(repr(p) for p in pos[most:])
        raise FlowError(
            f'task {tname}: {tool} reads {reads} by position and '
            f'inputs= hands it {len(pos)}: {extra} would be taken as '
            f'its output and written over. a file the tool reads '
            f'through a parameter is named by that parameter and '
            f'listed in inputs= as well; a file it does not read does '
            f'not belong in inputs=')

    @staticmethod
    def _check_params(tool, info, params, stage=False):
        '''plan-time validation: a typo fails here, not at hour six of
        a cluster job. only for tools that declare parameters; a tool
        declaring none (the open-parameter tools, and hand-built
        ToolInfos) is checked by the tool itself at runtime. a
        universal option the tool lists passes as a declared one does
        (issue #289), except in a pipeline stage, where the engine
        places the input and lays out the output: there input=,
        pack= and binary= are refused, open tools included, saying
        what to write instead.'''
        uni = set(info.universal or ()) - _NOT_PARAMS
        if stage:
            for k in params:
                if k in uni and k in _STAGE_SETS:
                    raise FlowError(f'{tool}: {k}= is a universal option '
                                    f'the engine sets in a pipeline; '
                                    f'{_STAGE_SETS[k]}')
        known = info.param_names
        if not known:
            return
        for k in params:
            if k not in known and k not in uni:
                close = difflib.get_close_matches(k, known, n=1)
                hint  = f'; did you mean {close[0]!r}' if close else ''
                raise FlowError(f'{tool} has no parameter {k!r}{hint}')
        ## device=cuda against a build without cuda fails here, at
        ## plan time, not at hour six on the cluster
        ## (docs/design/gpu-device-story.md).
        if (params.get('device') == 'cuda' and info.device is not None
                and not info.device.get('cuda_built')):
            raise FlowError(f'{tool} was built without cuda; '
                            f'device=cuda cannot be satisfied by this '
                            f'install (device=auto falls back, '
                            f'device=cpu drops the requirement)')

    ## ---- keys ------------------------------------------------------

    def _parts(self, task, verify):
        '''the six components, as data, so that `why` can say which
        one moved rather than only that the key did. a pipeline task
        carries a list per stage in the tool and params slots, so that
        any stage's binary or parameter moving moves the key.'''
        if task.pipeline:
            infos = [self._tool_named(t) for t, _ in task.pipeline]
            tool_part = [
                keys.tool_identity(info.tool_id or t,
                                   self._tool_ident(t, info, verify))
                for (t, _), info in zip(task.pipeline, infos)]
            ## a stage's params reach the tool as text on a command
            ## line, so the key sees exactly that rendering: stating
            ## j1=1 as an int and the declared default '1' are the
            ## same stage.
            params_part = [
                keys.canonical_params(keys.cli_params(p),
                                      keys.cli_params(info.defaults))
                for (_, p), info in zip(task.pipeline, infos)]
        else:
            info = self._tool_of(task)
            ## the code the walks below find that is not the text of
            ## its file, for _decide and _record (issue #338)
            self._doubt = set()
            ## a registered binary is the tool's identity; a task
            ## backed by a python callable and no binary is identified
            ## by the callable's code (PLAN sect. 6.3), so that
            ## editing the function rebuilds what it wrote.
            if (task.action is not None and info.binary is None
                    and info.binary_hash is None):
                ident = self._action_identity(task.action)
            else:
                ident = self._tool_ident(task.tool, info, verify)
            tool_part = keys.tool_identity(info.tool_id or task.tool,
                                           ident)
            ## the same rule for a plain task: a registered binary
            ## sees text, so the key does too; an action-backed task
            ## (no binary) receives python objects and is keyed raw.
            if info.binary is not None:
                params_part = keys.canonical_params(
                    keys.cli_params(task.params),
                    keys.cli_params(info.defaults))
            else:
                params_part = self._fold_params(
                    task, keys.canonical_params(task.params, info.defaults))
            self._unsure[task.name] = tuple(sorted(self._doubt))
        ## the output path is a component too (review 2026-09-25,
        ## 2.6): two tasks with the same computation and different
        ## outputs (a duplicate element in f.map) would share one key
        ## and one record, and plan and run would disagree forever.
        return {
            'engine_version': self.engine_version,
            'tool':   tool_part,
            'params': params_part,
            'inputs': [self.cache.file_digest(
                           p, verify=self._verify_of(p, verify))
                       for p in task.inputs],
            'env':    keys.env_subset(self.allowlist, self.env),
            'output': task.output,
        }

    def _tool_ident(self, name, info, verify):
        '''a tool's identity hash (ToolInfo.identity_hash: its build
        hash, or its binary's digest), and for a tool that runs
        gabbro's python (PYTHON_SEAM) the digest of that package's
        source beside it, `<identity>+py-<package>`, so a python-only
        edit rebuilds what the tool wrote.'''
        ident = info.identity_hash(self.cache, verify)
        if ident is None:
            return ident
        seam = seam_of(name, info)
        if seam is not None and seam[2] != _PACKAGE:
            ## a sibling's tool runs its own package and imports the
            ## core's: an edit to either rebuilds what it wrote.
            root, _ = sibling_package(seam[2], info.binary, self.env)
            own = (self._package_identity(root, seam[2], verify)
                   if root is not None else 'none')
            return (f'{ident}+py-{self._seam_identity(info.binary, verify)}'
                    f'+py-{seam[2]}-{own}')
        if seam is None and (info.name not in PYTHON_SEAM
                             and name not in PYTHON_SEAM):
            return ident
        return f'{ident}+py-{self._seam_identity(info.binary, verify)}'

    def _seam_identity(self, binary, verify):
        '''the digest of the core's package a python-backed tool
        runs (_package_identity), found as its launcher finds it.'''
        return self._package_identity(seam_package(binary, self.env),
                                      _PACKAGE, verify)

    def _package_identity(self, root, top, verify):
        '''a digest of every python source file of the package top
        under root, each by its path inside the package directory and
        its content, read through the cache's tiers; memoized per
        directory, package and tier.'''
        memo = self._seam_ids.get((root, top, verify))
        if memo is not None:
            return memo
        h = digester()
        for f in sorted((root / top).rglob('*.py')):
            try:
                d = self.cache.content_hash(str(f), verify=verify)
            except OSError:
                d = 'unreadable'
            h.update(f'{f.relative_to(root).as_posix()}\0{d}\0'.encode())
        ident = h.hexdigest()
        self._seam_ids[(root, top, verify)] = ident
        return ident

    def _verify_of(self, path, verify):
        '''the tier a path is read at: trusted paths never rehash
        under the stat tier, but --verify=hash beats trust (PLAN
        sect. 6.4: it forces a full rehash of everything). a
        trust='stat' path is re-stat'ed rather than read, so a 124 GB
        cube that has not moved keeps its stat digest and one that
        has is seen.'''
        p = str(path)
        if p in self.trusted_stat:
            return 'restat' if verify == 'hash' else 'trust_stat'
        if p in self.trusted:
            return 'hash' if verify == 'hash' else 'trust'
        return verify

    def _fold_params(self, task, params):
        '''an action-backed task's parameters in canonical form: the
        callable receives python objects, and the key sees each one
        folded by the same encoder the identity walk uses (review
        2026-09-26, 1.2), so an array is keyed by its bytes, a set
        in a stable order, a function by its identity, and an object
        that cannot be folded is refused here, naming it.'''
        try:
            return keys.canonical(params, code=self._code_stand_in,
                                  label='params')
        except keys.Unfoldable as exc:
            raise FlowError(f'task {task.name}: {exc}') from None

    def _code_stand_in(self, obj):
        '''code met inside a parameter value: its identity when its
        source is in reach, its name otherwise (an installed package
        is the environment, not the flow, and is named, not followed).'''
        try:
            file = inspect.getsourcefile(_unwrap_action(obj))
        except TypeError:
            file = None
        if not file:
            return _label(obj)
        if in_environment(file):
            if self._skipped is not None:
                self._skipped.add(str(Path(file).resolve()))
            return _label(obj)
        return {'__code__': self._action_identity(obj)}

    def environment_of(self, task):
        '''the files of the environment an action-backed task's
        identity walk reached and did not follow, sorted: what `gb
        why` names so that a user sees which code the key leaves to
        engine_version and the installed packages (review
        2026-09-26, E8). () for a task backed by a tool binary.'''
        info = self._tool_of(task)
        if (task.pipeline or task.action is None or info.binary is not None
                or info.binary_hash is not None):
            return ()
        self._skipped = set()
        try:
            self._action_identity(task.action)
            self._fold_params(task, keys.canonical_params(task.params,
                                                          info.defaults))
            return tuple(sorted(self._skipped))
        finally:
            self._skipped = None

    def _action_identity(self, fn):
        '''a python callable's code identity, for the tool slot of an
        action-backed task (PLAN sect. 6.3; review 2026-09-25, 2.2;
        review 2026-09-26, 1.1): a digest of the callable's source
        text and of everything it reaches in the flow's own code,
        followed recursively: the functions and classes it names,
        wherever their files sit; its defaults and closure; a module
        attribute it reads; every value it names, folded by
        keys.canonical (a container by its members, an ndarray by its
        bytes, a set sorted, a dataclass by its fields, an instance
        by its state), with code found inside a value followed too;
        beside the text of a class and of a module taken whole, the
        values that text left, as they are (_fold_values, issue
        #424). a callable instance is its state and its class; a
        bound method keeps its instance; a decorator's wrapper is
        hashed by its own text before the wrapped function is
        followed. editing the
        function, a helper it calls, or a constant it reads rebuilds
        its output; editing an unrelated task in the same file does
        not.

        the boundary is the environment, not a directory (review
        2026-09-26, E8): a helper in a sibling directory shared by
        two flows is the flows' code and is followed, while a file
        under a site-packages or dist-packages directory, the
        standard library, and gabbro itself are the environment and
        are named, not followed (in_environment; engine_version and
        the tool binaries cover gabbro, and `gb why` lists the files
        of the environment a task reached). the callable's own text
        is always hashed. a followed file is named beside its text
        by its path relative to the callable's directory when it is
        inside that tree, and by its module name when it is outside,
        so that the same flow keys the same when the checkout moves
        (_source_name says why); a path it reads, one made from
        __file__ say, is folded the same way (_place). a callable
        with no retrievable
        source, or one that reaches a value the encoder cannot fold,
        is refused at plan time. memoized per code object, partial
        arguments, closure, and instance state: getsource tokenizes,
        and a plan asks per task. the memo folds those values as the
        key does (keys.canonical: an array by its bytes, an object by
        its state), never by repr(), which numpy shortens past 1000
        elements, so a second task of the same function never takes
        the first's identity and an array changed in place is seen
        (outside review 2026-12-01, issue #163).'''
        target = _unwrap_action(fn)
        inst   = _instance_of(fn)
        partials = []
        part     = fn
        while isinstance(part, functools.partial):
            partials.append((part.args, part.keywords))
            part = part.func
        closure  = _closure_values(target)
        state    = keys._state(inst) if inst is not None else None
        try:
            memo_key = (getattr(target, '__code__', target),
                        json.dumps(keys.canonical([partials, closure, state],
                                                  code=_in_process,
                                                  label='action'),
                                   sort_keys=True))
        except keys.Unfoldable:
            ## the walk below refuses the same value, naming it
            memo_key = None
        memo = self._action_ids.get(memo_key)
        if memo is not None:
            if self._skipped is not None:
                self._skipped.update(memo[1])
            self._doubt.update(memo[2])
            return memo[0]
        h = _Ledger()
        try:
            file = inspect.getsourcefile(target)
            h.texts.source(target, file)
        except (OSError, TypeError) as exc:
            raise FlowError(
                f'the action {getattr(fn, "__name__", fn)!r} has no '
                f'retrievable source, so its task cannot be keyed; '
                f'define it in a file') from exc
        if not file:
            raise FlowError(
                f'the action {getattr(fn, "__name__", fn)!r} has no '
                f'source file, so its task cannot be keyed')
        root    = Path(file).resolve().parent
        seen    = set()
        skipped = set()
        stack   = [fn]

        def code(obj):
            stack.append(obj)
            return _label(obj)

        while stack:
            obj = stack.pop()
            if id(obj) in seen:
                continue
            seen.add(id(obj))
            if isinstance(obj, functools.partial):
                h.cur = 'the partial arguments'
                _fold('partial', (obj.args, obj.keywords), h, code, root)
                stack.append(obj.func)
            elif inspect.ismethod(obj):
                stack.append(obj.__func__)
                stack.append(obj.__self__)
            elif inspect.isfunction(obj) or inspect.isclass(obj):
                self._fold_code(obj, root, h, stack, code, skipped,
                                obj is target)
            else:
                ## a callable instance, or the instance behind a bound
                ## method: its state now, its class through the walk.
                h.cur = f'the state of its {type(obj).__name__}'
                _fold('self', keys._state(obj) or {}, h, code, root)
                stack.append(type(obj))
        ident = 'py-' + h.hexdigest()
        stale = frozenset(('code', n) for n in h.texts.stale) \
            | frozenset(h.unkeyed)
        self._action_srcs[ident] = h.sources()
        if memo_key is not None:
            self._action_ids[memo_key] = (ident, frozenset(skipped), stale)
        if self._skipped is not None:
            self._skipped.update(skipped)
        self._doubt.update(stale)
        return ident

    @staticmethod
    def _fold_code(obj, root, h, stack, code, skipped, anchor=False):
        '''one function or class of the walk: its source named by
        _source_name (a wrapper's own text, never the wrapped
        function's, which is followed instead), then what it reaches.
        code of the environment contributes nothing and its file
        joins `skipped`; the anchor, the callable the task names, is
        always hashed, so two installed callables never share an
        identity.'''
        fn = inspect.isfunction(obj)
        try:
            f = inspect.getsourcefile(obj)
        except TypeError:
            return
        if not f:
            return
        if not anchor and in_environment(f):
            skipped.add(str(Path(f).resolve()))
            return
        try:
            src = h.texts.source(obj.__code__ if fn else obj, f)
        except (OSError, TypeError):
            return
        name  = _source_name(obj, f, root)
        h.cur = f'{name} ({obj.__qualname__})'
        h.update(f'{name}\0{src}\0'.encode())
        if fn:
            h.texts.check(obj, f, h.cur)
            wrapped = getattr(obj, '__wrapped__', None)
            if wrapped is not None:
                stack.append(wrapped)
            _fold('defaults', (obj.__defaults__, obj.__kwdefaults__), h,
                  code, root, _home(obj.__module__,
                                    obj.__globals__.get('__file__')))
            stack.extend(_reached(obj, h, root, code, skipped))
        else:
            for _attr, member in sorted(vars(obj).items()):
                if isinstance(member, (staticmethod, classmethod)):
                    member = member.__func__
                if inspect.isfunction(member):
                    stack.append(member)
            stack.extend(b for b in obj.__bases__ if b is not object)
            _fold_values(name, obj.__qualname__, vars(obj), h, code, root,
                         _home(obj.__module__, f))

    def _key(self, parts):
        return keys.key_of_parts(parts)

    ## ---- ordering --------------------------------------------------

    def _toposort(self):
        order, seen = [], set()

        def visit(t):
            if t.name in seen:
                return
            seen.add(t.name)
            for inp in t.inputs:
                producer = self.producer(inp)
                if producer is not None:
                    visit(producer)
            order.append(t)

        for t in self.tasks:
            visit(t)
        if self.only is not None:
            order = [t for t in order if t.name in self.only]
        return order

    ## ---- the decision ----------------------------------------------

    def _explain_miss(self, task, parts):
        '''a key that is not in the cache means either this task has
        never run, or something about it moved. saying which thing moved
        is the whole point of `why`; "no cached result" is a true
        statement that helps nobody.'''
        row = self.cache.get_recent(task.output)
        if row is None:
            fail = self.failure(task, parts)
            if fail is not None:
                return (f'it failed in the last run, at {fail["when"]}: '
                        f'{fail["error"]}')
            return 'this task has not run before'
        try:
            old = json.loads(row[1])
        except (TypeError, ValueError):
            return 'the previous result cannot be read'
        changed = keys.explain_difference(old, parts, inputs=task.inputs,
                                          sources=self._code_sources(parts))
        if not changed:
            return 'the task key changed'
        return '; '.join(changed)

    def _code_sources(self, parts):
        '''the digests per function and class of an action-backed
        task's code, for its record and gb why (issue #292); None for
        any other task.'''
        tool = parts.get('tool')
        if not isinstance(tool, dict):
            return None
        return self._action_srcs.get(tool.get('binary'))

    def _reason(self, task, will_rebuild, verify):
        '''why this task must run, or None if it need not.'''
        return self._decide(task, will_rebuild, verify)[0]

    def _upstream(self, task, will_rebuild):
        '''the first producer of the task's inputs that will rebuild,
        or None: the one fact `why` follows, carried as a task rather
        than recovered from the reason's prose, since a task named
        from an output stem may hold a space (review 2026-09-26,
        1.7).'''
        for inp in task.inputs:
            producer = self.producer(inp)
            if producer is not None and producer.name in will_rebuild:
                return producer
        return None

    def _upstreams(self, task, will_rebuild):
        '''every producer of the task's inputs that will rebuild, in
        input order: all of them are the reason, so a task over
        several is not explained by the first alone.'''
        out = []
        for inp in task.inputs:
            producer = self.producer(inp)
            if (producer is not None and producer.name in will_rebuild
                    and producer not in out):
                out.append(producer)
        return out

    def _decide(self, task, will_rebuild, verify):
        '''(why this task must run, or None) and the key parts that
        decided it. the parts are computed once, here, before the
        task runs, and they are what _record stores: a key taken
        after the run describes the inputs and the binary as they
        are then, not as the task read them, so a binary rebuilt or
        an input replaced while the task ran would be recorded as
        already accounted for and never rerun (review 2026-09-25,
        2.1). the parts are None when the decision needed none.'''
        ups = [p.name for p in self._upstreams(task, will_rebuild)]
        if ups:
            names = ups[0] if len(ups) == 1 else \
                f'{", ".join(ups[:-1])} and {ups[-1]}'
            return f'upstream {names} will rebuild', None

        for inp in task.inputs:
            if self.producer(inp) is None and not Path(inp).exists():
                return (f'input {inp} is missing and no task produces it',
                        None)

        try:
            parts = self._parts(task, verify)
        except FileNotFoundError as exc:
            return f'input {exc.filename} is missing', None

        ## an action whose code is not the text the key was taken
        ## from: the engine is unsure, so the task runs (issue #338)
        doubt = self._unsure.get(task.name)
        if doubt:
            return unsure_reason(doubt), parts

        ## a file the task writes through a parameter that a reader
        ## needs is its product too (side_outputs): gone, it is made
        ## again by running the task, as a lost output is
        for path, writer in self.side_outputs().items():
            if writer is task and not Path(path).exists():
                return f'its side output {path} is missing', parts

        cached = self.cache.get_task(self._key(parts))
        if cached is None:
            return self._explain_miss(task, parts), parts

        out_path, want_hash, _old_parts, _wall = cached
        ## the recorded result must be for this task's output, not
        ## just this key (adversarial a14). the key carries the output
        ## path since engine version 2, so this is a check on the
        ## record, kept because it is cheap and independent.
        if out_path != str(task.output):
            return (f'the recorded result is {out_path}, '
                    f'not {task.output}'), parts
        if not Path(out_path).exists():
            return f'output {out_path} is missing', parts

        ## a key match is not enough. the file has to be the file this
        ## key produced, binary included, or a parameter
        ## changed and changed back leaves the wrong bytes in place
        ## forever.
        try:
            have_hash = self.cache.file_digest(out_path, verify=verify)
        except FileNotFoundError as exc:
            return f'output {exc.filename} is missing', parts
        if have_hash != want_hash:
            return (f'output {out_path} does not match the cached result',
                    parts)

        ## the sidecar is the record that travels with the data (PLAN
        ## sect. 6.7); one lost from a current output would never come
        ## back, so its loss is a rebuild, the safe direction.
        side = Path(f'{out_path}.prov.json')
        if not side.exists():
            return f'output {out_path}: its sidecar is missing', parts
        ## and one that does not describe the output on disk, garbled
        ## or another result's, is no record of it (review 2026-10-08).
        ## its key is not compared: a cluster worker writes the key it
        ## took from its own cache, which the driver may re-key.
        try:
            prov = json.loads(side.read_text())
        except (OSError, ValueError):
            prov = None
        if (not isinstance(prov, dict)
                or prov.get('schema') != 'gabbro.prov/1'
                or prov.get('output_hash') != want_hash):
            return (f'output {out_path}: its sidecar does not describe '
                    f'it', parts)

        ## up to date, and asked for again (issue #246): it runs under
        ## the parts just taken, as it would after gb clean
        if task.name in self.forced:
            return FORCED_REASON, parts
        return None, parts

    def _reconcile(self, name, key, parts, inputs=None):
        '''a pending record against the driver's own view of the task
        (review 2026-09-26, 1.3). a trusted input is never re-read
        here: the driver keys it by the digest it recorded at first
        sight. the sbatch worker keys it from a private empty cache,
        which reads the file, so an input replaced on disk gives the
        worker a key the driver never computes, and the driver
        resubmits the task on every run until --verify=hash. when the
        record's parts differ from the driver's in nothing but a
        trusted input's digest, the driver adopts the worker's digest
        as that input's fingerprint (the one re-read trust permits,
        which --verify=hash would have made) and stores the record
        under the key it then computes, which is the worker's. any
        other difference leaves the record as the worker wrote it,
        which is a miss and a rebuild, as before.

        only for the same file: `inputs` are the input paths the
        worker ran on, and a record whose paths are not the driver's
        task's is never adopted. a glob (f.fetch) that matches a new
        file after the job ran puts another file at the same
        position of the same task, and adopting the old file's
        digest for it would call the old output current (review
        2026-09-26, E25).'''
        task = self.by_name.get(name)
        if task is None or not isinstance(parts, dict):
            return key, parts
        if inputs != task.inputs:
            return key, parts
        try:
            mine = self._parts(task, 'stat')
        except (FileNotFoundError, FlowError):
            return key, parts
        theirs = parts.get('inputs')
        if not (isinstance(theirs, list) and len(theirs) == len(task.inputs)
                and {k for k in set(mine) | set(parts)
                     if mine.get(k) != parts.get(k)} == {'inputs'}):
            return key, parts
        for path, have, want in zip(task.inputs, mine['inputs'], theirs):
            if have == want:
                continue
            if path not in self.trusted and path not in self.trusted_stat:
                return key, parts
            if not self._adopt(path, want):
                return key, parts
        self.cache.forget()
        mine = self._parts(task, 'stat')
        if mine != parts:
            return key, parts
        return self._key(mine), mine

    def _adopt(self, path, digest):
        '''a worker's digest of a trusted input becomes the driver's
        fingerprint of it: the header's, and its binary's when the
        digest carries one. False when the shape does not fit.'''
        side  = rsf_binary(path)
        halves = str(digest).split('+')
        files  = [path] + ([str(side)] if side is not None else [])
        if len(halves) != len(files):
            return False
        try:
            for f, d in zip(files, halves):
                self.cache.remember(f, d)
        except OSError:
            return False
        return True

    def check_inputs(self):
        '''refuse a flow in which a task reads a file that is missing
        and that no task produces (issue #295), naming the first such
        input in dependency order: gb plan says so and exits 1, and
        gb run starts nothing, where it used to run every task before
        the one that cannot. plan() itself does not refuse, so that
        gb status and gb why still report on such a flow. a header
        that is there while its binary is gone is check_lost's.'''
        self.validate()
        for t in self._toposort():
            for inp in t.inputs:
                if self.producer(inp) is None and not Path(inp).exists():
                    raise FlowError(f'task {t.name}: input {inp} is missing '
                                    f'and no task produces it, as its '
                                    f'output or through a parameter naming '
                                    f'it; correct the name in inputs=, or '
                                    f'put the file in place before the run')

    def check_lost(self, plan=None, verify='stat'):
        '''refuse a flow in which a task that would run reads a
        header that no task produces whose binary is gone (issue
        #237: raw data written split, after a purge of the datapath),
        before anything is printed as a plan, started or submitted:
        that task would be started, fail at the tool, and take its
        earlier output with it, and nothing makes raw data again.
        where every task that reads such a header is up to date the
        flow passes as it did, since nothing needs the raw data, and
        one line on stderr names the inputs (say_lost).

        plan is the plan the caller has just made (gb plan, the slurm
        submitters): each binary's name is then taken from that
        plan's memo, and the check costs one stat per raw input and
        no second read of its header. gb run makes no plan before it
        starts, so with none given the headers are read here, and the
        plan is made only when a binary is gone.'''
        if plan is None:
            self.cache.forget()
        lost = self.lost_inputs()
        if not lost:
            return
        if plan is None:
            plan = self.plan(verify=verify)
        why = {t.name: reason for t, need, reason in plan if need}
        for t, inp, side in lost:
            if t.name not in why:
                continue
            ## a reason that is the missing binary itself (an input
            ## that is not trusted, or --verify hash) is not said twice
            runs = (':' if str(side) in why[t.name]
                    else f' would run ({why[t.name]}), and its')
            raise FlowError(f'task {t.name}{runs} input {inp} names the '
                            f'binary {side}, which is missing, and no task '
                            f'produces it; fetch the raw data again, or put '
                            f'the binary back before the run')
        self.say_lost(lost)

    def lost_inputs(self):
        '''[(task, input, binary)] for every header that no task
        produces whose binary is not there, in dependency order. the
        binary's name is the one the plan read from the header
        (Cache.binary_of), so after a plan this is one stat of each
        binary. a raw input the plan has not read is read now, when
        it is a regular file no longer than a header may be.'''
        lost = []
        for t in self._toposort():
            for inp in t.inputs:
                if self.producer(inp) is not None:
                    continue
                if not self.cache.knows_binary(inp):
                    try:
                        st = os.stat(inp)
                    except OSError:
                        continue
                    if not S_ISREG(st.st_mode) or st.st_size > HDR_MAX:
                        continue
                side = self.cache.binary_of(inp)
                if side is not None and not side.exists():
                    lost.append((t, inp, side))
        return lost

    def say_lost(self, lost=None):
        '''one line on stderr for the raw inputs whose binary is gone
        (issue #237), the first three by name: the tasks that read
        them are not made stale by it, and cannot be rebuilt.'''
        if lost is None:
            lost = self.lost_inputs()
        names = list(dict.fromkeys(inp for _, inp, _ in lost))
        if not names:
            return
        more = (f' and {len(names) - 3} more' if len(names) > 3 else '')
        print(f'note: the binary of {len(names)} raw input(s) is gone '
              f'({", ".join(names[:3])}{more}): the tasks that read them '
              f'cannot be rebuilt until the raw data is fetched again or '
              f'the binaries are put back; gb orphans --headers DIR lists '
              f'such headers', file=sys.stderr, flush=True)

    def plan(self, verify='stat'):
        '''[(task, needs_rebuild, reason)] in dependency order.'''
        self.validate()
        self.cache.absorb_pending(self._reconcile)
        self.cache.forget()
        out, will_rebuild = [], set()
        for t in self._toposort():
            reason = self._reason(t, will_rebuild, verify)
            if reason is not None:
                will_rebuild.add(t.name)
                ## a record kept because its output is not visible here
                ## yet (issue #233) is said for what it is
                if t.name in self.cache.held:
                    reason = HELD_REASON
            out.append((t, reason is not None, reason))
        return out

    def stale(self, verify='stat'):
        return {t.name for t, need, _ in self.plan(verify=verify) if need}

    ## ---- explanation -------------------------------------------------

    def why(self, name, verify='stat'):
        '''the causal chain, not just the verdict. PLAN sect. 6.4 makes
        this a feature rather than a debugging aid. for a task backed
        by a python action it ends with the files of the environment
        the action reached and the key does not follow (review
        2026-09-26, E8), named, so a user knows which code an edit
        to would rebuild nothing.'''
        if name not in self.by_name:
            return f'no task named {name}'

        self.validate()
        self.cache.absorb_pending(self._reconcile)
        reasons, will_rebuild = {}, set()
        for t in self._toposort():
            r = self._reason(t, will_rebuild, verify)
            reasons[t.name] = r
            if r is not None:
                will_rebuild.add(t.name)

        env  = self.environment_of(self.by_name[name])
        tail = []
        if env:
            tail = ['reached and not followed, the environment '
                    '(installed packages, the standard library, gabbro):']
            tail += [f'  {f}' for f in env]
        if reasons.get(name) is None:
            return '\n'.join([f'{name} is up to date'] + tail)

        lines  = [f'{name} will rebuild because:']
        indent = '  '
        seen   = set()
        cur    = name
        while cur is not None and cur not in seen:
            seen.add(cur)
            lines.append(f'{indent}{reasons[cur]}')
            nxt = None
            up  = self._upstream(self.by_name[cur], will_rebuild)
            if up is not None:
                nxt = up.name
                lines.append(f'{indent}... which rebuilds because:')
                indent += '  '
            cur = nxt
        return '\n'.join(lines + tail)

    ## ---- execution ---------------------------------------------------

    def run(self, target=None, *, inputs=(), pipeline=None, name=None,
            resources=None, pack=None, verify='stat', executor=None,
            jobs=None, gpus=None):
        '''two meanings, split by the first argument (PLAN sect. 6.3).

        **inside build(f), with a target: declare a pipeline task.**

            wind = f.run('wind.rsf',
                         pipeline=[('spike',  dict(n1=1000, n2=100)),
                                   ('window', dict(n1=400, j1=2))])
            f.run('sm.rsf', inputs=[wind],
                  pipeline=[('smooth', dict(rect1=5))])

        one DAG node per call: the stages run as a single shell pipe
        and the intermediates never touch disk. stages are (tool,
        params) pairs, exactly what the generated gabbro.tools
        wrappers return, or bare tool names. inputs may be paths or
        the Task another f.run returned; the first is the stream, and
        a later one a stage parameter names (winselect drop=, xcorr
        recs=) is a dependency the tool reads through that parameter,
        kept off the positional list. params are validated against
        each tool's declared
        interface here, at plan time. returns the Task.

        **with no target: bring every target up to date.** this is the
        engine's execution entry, what `gb run` calls; a flow file
        never calls it, and a script or a notebook does. returns the
        count of tasks that ran. executor= runs each task; with none,
        a DispatchExecutor runs a flow of both kinds as `gb run` does,
        a tool task through its binary and a python action
        in-process, against jobs= cpus (one task at a time when not
        stated) and gpus= cards (none budgeted when not stated).
        `f.run(executor=DispatchExecutor(f))` takes the budgets of
        `gb run`, the node's usable cpus less two and the cards it
        finds. ProcExecutor runs tool tasks only (issue #241).
        '''
        if target is None and pipeline is None:
            if resources is not None or pack is not None:
                raise FlowError('resources= and pack= belong to a task '
                                'declaration, not to the executing call')
            return self._bring_up_to_date(verify, executor, jobs, gpus)
        if target is None or not pipeline:
            raise FlowError('f.run(target, pipeline=[...]) declares a '
                            'task; flow.run() with no arguments '
                            'executes the flow')
        if executor is not None or jobs is not None or gpus is not None:
            raise FlowError('executor=, jobs=, and gpus= belong to the '
                            'executing call, not to a task declaration')
        return self._declare(target, inputs, pipeline, name, resources,
                             pack=pack)

    def _bring_up_to_date(self, verify, executor, jobs, gpus=None):
        '''one pass in dependency order. by the time a task is reached
        its inputs are final, so its own state is the whole question
        and no upstream propagation is needed here. recomputing the
        entire plan after every task would be quadratic and would
        answer nothing the single check does not.

        concurrency is a property of the executor (PLAN sect. 6.5), so
        jobs defaults to the executor's own `jobs` attribute; an
        explicit argument overrides it. jobs above 1 runs the wavefront
        of _run_pool, which makes the same per-task decision this loop
        does. gpus works the same way for the second budget
        (docs/design/gpu-device-story.md): explicit argument, else the
        executor's own `gpus`; None on both means no gpu budgeting,
        which is the cluster executors' case (slurm allocates cards
        itself) and the pure-action flows'.
        '''
        self.check_inputs()
        self.check_lost(verify=verify)
        self.cache.absorb_pending(self._reconcile)
        self.run_errors = []
        if jobs is None:
            jobs = getattr(executor, 'jobs', 1)
        tokens = self._gpu_tokens(executor, gpus)
        if executor is None:
            ## the default (issue #241): gb run's dispatcher, which runs
            ## a tool task's binary and a python action in-process,
            ## within the budgets taken above as they always were with
            ## no executor, so nothing is probed for them.
            from .proc import DispatchExecutor
            executor = DispatchExecutor(self, jobs=jobs,
                                        gpus=len(tokens or ()))
        ## refused at plan time, not queued forever: a card the pool
        ## does not have never materializes.
        if tokens is not None:
            for t in self._toposort():
                g = self._gpus_here(t)
                if g > len(tokens):
                    raise FlowError(
                        f'task {t.name} needs gpus={g} but the pool '
                        f'has {len(tokens)}; run where the cards are, '
                        f'or drop the requirement (a device=cpu tool '
                        f'needs no gpu)')
        if jobs > 1:
            return self._run_pool(verify, executor, int(jobs), tokens)

        done = 0
        for task in self._toposort():
            ## an upstream task that just ran changed a file this one
            ## reads, so the memoized fingerprints are stale.
            self.cache.forget()
            reason, parts = self._decide(task, set(), verify)
            if reason is None:
                continue

            Path(task.output).parent.mkdir(parents=True, exist_ok=True)
            ## serial: the whole gpu budget is free, so a gpu task
            ## leases from the front of it; the cpu budget is one.
            res   = self.resources_of(task)
            g     = self._gpus_here(task)
            lease = tokens[:g] if (tokens is not None and g > 0) else None
            t0 = time.time()
            try:
                extra = self._execute(task, executor, lease,
                                      1 if res.takes_all else None)
            except KeyboardInterrupt:
                ## the task took the interrupt where it was; what it
                ## wrote is partial (issue #238)
                from .proc import ProcExecutor
                ProcExecutor._discard(task.output)
                raise Interrupted([task.name], [task.name]) from None
            except Exception as exc:
                self._failed(task, parts, exc)
                raise
            wall_ms = int((time.time() - t0) * 1000)
            err = self._record(task, parts, t0, wall_ms, extra)
            if err is not None:
                self._failed(task, parts, err)
                raise err
            done += 1
        return done

    @staticmethod
    def _gpu_tokens(executor, gpus):
        '''the pool's leasable device tokens, or None when no gpu
        budget applies. an explicit gpus= wins; otherwise an executor
        that owns tokens (the local pool) supplies them; a bare count
        becomes indices.'''
        if gpus is not None:
            return [str(i) for i in range(max(0, int(gpus)))]
        tokens = getattr(executor, 'gpu_tokens', None)
        if tokens is not None:
            return list(tokens)
        return None

    def _gpus_here(self, task):
        '''the cards a task leases from this machine's budget: its
        Resources.gpus, or none for a task on another host, whose
        cards are that host's (issue #550).'''
        if self.host_of(task) is not None:
            return 0
        return max(0, self.resources_of(task).gpus)

    def _execute(self, task, executor, gpu_lease=None, cpus=None):
        '''run one task through the executor. an executor may return a
        dict of provenance facts only it knows (where the task ran,
        under which slurm step), plus output_hash when it digested
        the output as it was written (ADR 0019); the facts ride into
        the sidecar and nowhere else. a gpu lease goes to executors
        that take one (the ProcExecutor family), and so does the cpu
        budget of a task that takes all of it (ADR 0020); an
        action-backed task runs in-process and gets neither.'''
        kw = {}
        if gpu_lease:
            kw['gpus'] = gpu_lease
        if cpus is not None:
            kw['cpus'] = cpus
        extra = executor.run(task, **kw)
        return extra if isinstance(extra, dict) else None

    def _record(self, task, parts, t0, wall_ms, extra=None):
        '''remember what the task produced under its key: the digest
        the executor took as the output was written, when it did
        (ADR 0019), else a read of the file. `parts` are the key
        parts _decide computed before the task ran; never recomputed
        here, where the inputs and the binary may already be
        something else. None only when the decision to run was made
        without them (a named input missing), which no successful
        task can have read; the key is then taken now, as the best
        that is left. with the input missing still there is no key to
        take: nothing is recorded, and the error the task fails with
        is returned (_unkeyed), where a task recorded returns None.'''
        self.cache.forget()
        if parts is None:
            try:
                parts = self._parts(task, 'stat')
            except FileNotFoundError as exc:
                return self._unkeyed(task, exc.filename)
        if self._unsure.get(task.name):
            self._leave_unrecorded(task)
            return None
        extra    = dict(extra or {})
        out_hash = extra.pop('output_hash', None)
        if out_hash is not None:
            self.cache.remember(task.output, out_hash)
        else:
            ## an srun step writes on another node, and on NFS the
            ## output can be out of sight here for a while (issue #233)
            await_visible(task.output)
            out_hash = self.cache.file_digest(task.output, verify='hash')
        ## the record keeps an action's digests per source beside the
        ## parts, outside the key (issue #292)
        srcs   = self._code_sources(parts)
        stored = parts if srcs is None else {**parts, 'sources': srcs}
        self.cache.put_task(
            self._key(parts), task.output, out_hash,
            json.dumps(stored, sort_keys=True, default=str), wall_ms)
        self._write_prov(task, parts, out_hash, t0, wall_ms, extra)
        d = self.failures()
        if d.pop(task.name, None) is not None:
            self._write_failures(d)
        return None

    def _unkeyed(self, task, gone):
        '''the error of a task that ran to its end with the input
        `gone` missing before it and after it, so that what it wrote
        has no key (an action that does not read a file a task before
        it removed, or one its writer was to write through a parameter
        and did not): the sentence of a failed task, of the class a
        task of its kind fails with, and its output removed, as a
        failed task's is.'''
        from .proc import ProcError, ProcExecutor
        ProcExecutor._discard(task.output)
        made = self.producer(gone)
        by   = '' if made is None else f', which task {made.name} writes,'
        text = (f'input {gone}{by} was missing before the task ran and '
                f'is missing after it, so nothing is recorded and its '
                f'output {task.output} is removed; put the file in '
                f'place, or take it out of inputs= if the task does not '
                f'read it')
        if task.action is not None:
            return ActionError(task.name, text)
        return ProcError(f'task {task.name}: {text}')

    def _leave_unrecorded(self, task):
        '''a task that ran code the engine could not tell from its
        key (issue #338): its output stays, and nothing says it is
        the key's. no record is kept, and the sidecar of the result
        it replaced is removed, since a sidecar describes the run
        that made the bytes beside it and none is written for this
        one; the next plan, here or under gb, finds no record and
        rebuilds. a failure on record is cleared: the task ran.'''
        Path(f'{task.output}.prov.json').unlink(missing_ok=True)
        d = self.failures()
        if d.pop(task.name, None) is not None:
            self._write_failures(d)

    ## ---- failures (issue #290) ---------------------------------------

    def _failures_file(self):
        return self.workdir / 'failed.json'

    def failures(self):
        '''{task name: {output, key, when, error}} of the tasks whose
        last run failed and that have not succeeded since: what gb
        status and gb why say of a local failure, which leaves no job
        and no log behind it.'''
        try:
            d = json.loads(self._failures_file().read_text())
        except (OSError, ValueError):
            return {}
        return d if isinstance(d, dict) else {}

    def failure(self, task, parts=None, verify='stat'):
        '''the failure on record for a task, or None: none is kept, or
        the task now names another output or has another key (its
        code, parameters or inputs moved since). a key that cannot be
        taken now (an input missing) leaves the record standing.'''
        fail = self.failures().get(task.name)
        if not isinstance(fail, dict) or fail.get('output') != task.output:
            return None
        if fail.get('key') is None:
            return fail
        if parts is None:
            try:
                parts = self._parts(task, verify)
            except (OSError, FlowError):
                return fail
        return fail if self._key(parts) == fail['key'] else None

    def _write_failures(self, d):
        f   = self._failures_file()
        tmp = f.with_name(f'{f.name}.{os.getpid()}.tmp')
        if not d:
            f.unlink(missing_ok=True)
            return
        tmp.write_text(json.dumps(d, sort_keys=True, indent=1) + '\n')
        os.replace(tmp, f)

    def _failed(self, task, parts, exc):
        '''a task failed: its error joins this run's, and is kept under
        the workdir until the task next succeeds or its key moves.'''
        self.run_errors.append(exc)
        text = str(exc)
        pre  = f'task {task.name}: '
        d    = self.failures()
        d[task.name] = {
            'output': task.output,
            'key':    self._key(parts) if parts is not None else None,
            'when':   time.strftime('%Y-%m-%d %H:%M:%S'),
            'error':  text[len(pre):] if text.startswith(pre) else text,
        }
        self._write_failures(d)

    def _run_pool(self, verify, executor, jobs, gpu_tokens=None):
        '''the wavefront: admit any task whose producers are settled,
        within a budget of `jobs` cpus.

        admission weighs Resources.cpus (PLAN sect. 6.5): a task takes
        its declared cpus out of the budget, so --jobs means cpus, and
        tasks declaring nothing (cpus=1) behave as a plain task count.
        a task wider than the whole budget is admitted only when it
        can run alone, never starved out. a task that takes all of
        the budget (cpus=0, ADR 0020) is the budget's width: admitted
        only when nothing is running, nothing admitted beside it, and
        told the budget so its tools run on the whole of it.

        gpus are the second budget (docs/design/gpu-device-story.md):
        a task takes Resources.gpus concrete device tokens as a lease,
        exported to its subprocess as CUDA_VISIBLE_DEVICES, and admits
        only when both budgets fit. unlike cpus, a gpu ask over the
        whole capacity was already refused before this ran: cpus
        oversubscribe, cards do not. gpu_tokens None means no gpu
        budgeting (the cluster case, and pure-action flows).

        a task on another host (Resources.host, issue #550) takes
        neither budget here, whose cpus and cards are this machine's:
        its host's own count of slots (Host.jobs) admits it, and the
        pool has a thread for each of those slots beside the budget.

        every cache decision and every record happens on this thread;
        the workers only execute tasks, so the sqlite connection is
        never shared. a failure stops admission, drains what is in
        flight (finished work is recorded, not wasted), marks
        everything downstream of the failure as unrunnable, and then
        raises the first error, exactly as the serial loop raises its
        only one.
        '''
        order     = self._toposort()
        made      = self.producers()
        producers = {t.name: {made[i].name for i in t.inputs if i in made}
                     for t in order}
        pending      = list(order)
        done, failed = set(), set()
        running      = {}   # future -> (task, t0, cpus, lease, parts)
        first_err    = None
        ran          = 0
        used         = 0                   # cpus in flight
        free_gpu     = list(gpu_tokens or ())
        ## the slots of each host a task names, and those in use
        slots        = {}
        for t in order:
            h = self.host_of(t)
            if h is not None:
                slots[h.name] = max(1, int(h.jobs))
        on_host      = dict.fromkeys(slots, 0)
        here         = 0                   # tasks in flight on this machine

        with _Pool(max_workers=jobs + sum(slots.values())) as pool:
            pool.on_interrupt = lambda: self._interrupted(running)
            while pending or running:
                before = len(pending)
                if first_err is None:
                    left = []
                    for t in pending:
                        ups  = producers[t.name]
                        res  = self.resources_of(t)
                        h    = self.host_of(t)
                        if h is not None:
                            cpus, g = 0, 0
                            fits    = on_host[h.name] < slots[h.name]
                        else:
                            cpus = jobs if res.takes_all else max(1, res.cpus)
                            g    = (max(0, res.gpus)
                                    if gpu_tokens is not None else 0)
                            fits = ((not here or used + cpus <= jobs)
                                    and g <= len(free_gpu))
                        if ups & failed:
                            failed.add(t.name)
                        elif ups <= done and fits:
                            self.cache.forget()
                            reason, parts = self._decide(t, set(), verify)
                            if reason is None:
                                done.add(t.name)
                            else:
                                Path(t.output).parent.mkdir(
                                    parents=True, exist_ok=True)
                                lease           = free_gpu[:g] or None
                                free_gpu        = free_gpu[g:]
                                fut = pool.submit(self._execute, t,
                                                  executor, lease,
                                                  cpus if (res.takes_all
                                                           and h is None)
                                                  else None)
                                running[fut] = (t, time.time(), cpus,
                                                lease, parts)
                                used += cpus
                                if h is not None:
                                    on_host[h.name] += 1
                                else:
                                    here += 1
                        else:
                            left.append(t)
                    pending = left

                if running:
                    finished, _ = wait(running, return_when=FIRST_COMPLETED)
                    for fut in finished:
                        t, t0, cpus, lease, parts = running.pop(fut)
                        used -= cpus
                        h = self.host_of(t)
                        if h is not None:
                            on_host[h.name] -= 1
                        else:
                            here -= 1
                        if lease:
                            free_gpu.extend(lease)
                        wall_ms = int((time.time() - t0) * 1000)
                        try:
                            extra, err = fut.result(), None
                        except Exception as exc:
                            err = exc
                        if err is None:
                            err = self._record(t, parts, t0, wall_ms, extra)
                        if err is not None:
                            failed.add(t.name)
                            self._failed(t, parts, err)
                            if first_err is None:
                                first_err = err
                            continue
                        done.add(t.name)
                        ran += 1
                elif first_err is not None:
                    break
                elif pending and len(pending) == before:
                    raise RuntimeError(
                        f'{len(pending)} task(s) unreachable; the flow '
                        f'has a dependency cycle')

        if first_err is not None:
            raise first_err
        return ran

    def _interrupted(self, running):
        '''what an interrupt of the wavefront leaves (issue #238). a
        tool took the interrupt with the process group and fails, its
        output removed; a python action cannot be stopped in its
        thread, so the tasks running are waited for, said in a line,
        and recorded when they finish. a second interrupt ends the
        wait, and what is still running has its output removed; one
        that comes while the wait is being said ends it the same way
        (issue #427). returns the Interrupted the cli reports.'''
        names = [t.name for t, *_ in running.values()]
        left  = dict(running)
        try:
            if not all(f.done() for f in left):
                print(f'interrupted; waiting for the task(s) running to '
                      f'finish: {" ".join(names)} (interrupt again to stop '
                      f'without them)', file=sys.stderr, flush=True)
            for fut in list(left):
                t, t0, _, _, parts = left[fut]
                try:
                    extra = fut.result()
                except Exception:
                    del left[fut]
                    continue
                self._record(t, parts, t0, int((time.time() - t0) * 1000),
                             extra)
                del left[fut]
        except KeyboardInterrupt:
            pass
        from .proc import ProcExecutor
        for t, *_ in left.values():
            ProcExecutor._discard(t.output)
        return Interrupted(names, [t.name for t, *_ in left.values()])

    def _write_prov(self, task, parts, out_hash, t0, wall_ms, extra=None):
        '''one .prov.json sidecar per output, schema gabbro.prov/1.

        the sidecar restates what the cache recorded, in a file that
        travels with the data instead of living in .gabbro/cache.db.
        see docs/specs/gabbro-prov-1.md; PLAN sect. 6.7 is the sketch
        it descends from. gb status is its first consumer, so it
        stays versioned, like the describe schema. `host` is where
        the task ran; extra is what an executor knows beyond that
        (its slurm job or step), phase 4 additions per the spec.
        '''
        prov = {
            'schema':         'gabbro.prov/1',
            'target':         str(task.output),
            'task':           task.name,
            'key':            self._key(parts),
            'tool':           task.tool,
            'inputs':         [{'path': str(p), 'hash': h}
                               for p, h in zip(task.inputs, parts['inputs'])],
            'output_hash':    out_hash,
            'env':            parts['env'],
            'engine_version': parts['engine_version'],
            'started':        time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                            time.gmtime(t0)),
            'elapsed_s':      wall_ms / 1000.0,
            'host':           platform.node(),
        }
        prov.update(extra or {})
        if task.pipeline:
            ## a pipeline task's truth is per stage; the single-tool
            ## keys keep their types (see the spec's stages rule).
            prov['tool_id']   = task.tool
            prov['tool_hash'] = None
            prov['params']    = {}
            prov['stages']    = [
                {'tool': t, 'tool_id': ti['id'], 'tool_hash': ti['binary'],
                 'params': p}
                for (t, _), ti, p in zip(task.pipeline, parts['tool'],
                                         parts['params'])]
        else:
            prov['tool_id']   = parts['tool']['id']
            prov['tool_hash'] = parts['tool']['binary']
            prov['params']    = parts['params']
        Path(f'{task.output}.prov.json').write_text(
            json.dumps(prov, sort_keys=True, indent=1, default=str) + '\n')
