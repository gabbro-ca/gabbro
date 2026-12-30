#!/usr/bin/env python3
# check_seam: a python-backed tool is a function first, and python never starts python through a shim.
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
check_seam: a python-backed tool is a function first, and python
never starts python through a shim.

The rule is ADR 0046's amendment of 2026-12-01. A tool whose C main
is one call of gbcli_python_tool hands its work to a module of the
python package. Measured on one small call, the shim cost nothing and
the second interpreter it started cost 90 of 97 ms, against 7 ms for
the same work called as a function; so the work is a function, run(),
and main(argv) and the shim are the shell's way in. This gate holds
the tree to that:

1. the engine's table of python-backed tools (PYTHON_SEAM, SEAM_NAMED
   and SEAM_BINARY of the package's flow/graph.py) says what the
   gbcli_python_tool calls of tools/*/main.c say;
2. every module of the table has main, and has run unless it is on
   NOT_YET below, the modules not yet converted, or on EXEMPT. That
   list started at sixteen and only shrinks: a module on it that has
   gained run must come off, and a name that was never on it cannot
   be added, so a new python-backed tool has run from its first
   commit. EXEMPT holds the two modules whose work is not a store
   (convert writes other formats, plot.cli draws), ruled 2026-12-02;
3. a converted run takes the page's parameters as its keyword-only
   arguments, no more and no fewer: every [[param]] of the tool's
   tool.toml, less the ones the module's OUTPUTS names (a parameter
   that names a side output is not an argument; the function returns
   that output under its name). Each keyword's default is the page's
   wherever both are literals (issue #303), by the comparison of
   scripts/check_defaults.py, which holds the C tools the same way: a
   default in words or none on the page, None in run() (run settles
   it), or an expression, is skipped and kept equal by hand, and the
   gate says how many it skipped;
4. no module of the table, and no module of the package one of them
   imports, imports subprocess or calls os.system, os.popen or an
   os.exec* or os.spawn* function: a python-backed tool imports what
   it needs and starts nothing. Nor does it build a pool that starts
   a new interpreter: a ProcessPoolExecutor needs mp_context= a fork
   context, a multiprocessing Pool or Process must come from
   get_context('fork'), and no get_context or set_start_method names
   'spawn' or 'forkserver' (spawn is the default on macOS, forkserver
   on Linux from python 3.14; each imports the caller's main module
   again). Each name counts under whatever name the module imports
   it as, and the Pool of multiprocessing.pool counts as the
   module's, unless given context= a fork context. A Manager counts
   as a Pool does and a subclass of Process as a Process; a
   SyncManager or BaseManager needs ctx= a fork context; a
   set_start_method names 'fork' as a literal; the thread pools of
   multiprocessing.dummy do not count. The rule reads syntax, not
   scope: a name bound to a fork context and to another anywhere in
   the module is the other, and a context made in another module or
   through getattr or a context class is not placed;
5. the lines the engine starts a module with (PY_BOOT of the
   package's flow/proc.py) are the launcher's (PY_BOOT of
   src/cli/gbutil.c), so the two ways in cannot drift apart;
6. every module with run is held to its command line by the function
   suite, tests/tools/test_functions.py: the suite imports the module
   and takes its run (issue 304). A new python-backed tool whose
   block was never written fails here by name, where the suite alone
   would pass with one function fewer than the tree has.

On a sibling's tree (issue #669), where a python-backed tool runs a
module of the sibling's own package (ADR 0046, the amendment of
2026-12-19), the package is the one src/cli/main.c names in
gbcli_python_package, and the tools are those whose tools/*/main.c
call gbcli_python_tool. The gate holds them to 2, 3 and 4 as it holds
the core's, with no list of modules still to convert and none exempt,
and to 6 through the tree's own tests: some file under tests/ takes
each run. 1 and 5 are the core's alone: a sibling has no table and no
engine of its own. A tree that is neither the core's nor a sibling's
is refused in one sentence.

Standard library only; nothing is imported from the package, so the
gate runs where numpy is not installed.

    scripts/check_seam.py                 the tree this file is in
    scripts/check_seam.py --root <dir>    another tree
    scripts/check_seam.py --self-test     each failure is caught
'''
import argparse
import ast
import re
import shutil
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

## one comparison of a page's default with a source's, for C and python
## alike (issue #303)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_defaults as defaults                                    # noqa: E402

## the package is named for the project, and the project's name is
## stated once, in meta/project.toml (gate 9b). --root checks another
## tree with this gate, so the name stays this tree's.
with open(Path(__file__).resolve().parent.parent / 'meta/project.toml', 'rb') as _fp:
    PACKAGE = tomllib.load(_fp)['project']['name']
_PY = f'python/{PACKAGE}'

## the modules that had no run() when the rule was made, 2026-12-01.
## never add a name: a new python-backed tool is a function from its
## first commit.
STARTED_WITH = frozenset((
    'io.convert',
    'passive.backproject', 'passive.datavec', 'passive.ddreloc',
    'passive.hypoloc', 'passive.jointvs', 'passive.membrane',
    'passive.noisecorr', 'passive.pairasym', 'passive.pickdisp',
    'passive.rayleigh', 'passive.raytomo', 'passive.recovery',
    'passive.refrhead', 'passive.srclocate',
    'plot.cli',
))

## the modules still to convert. take a name off when its module
## gains run(); the gate fails until you do.
NOT_YET = set()

## the modules whose work is not one store, so they keep main(argv)
## alone (ruled 2026-12-02, issue #197): convert writes formats other
## than rsf, and plot.cli draws through the package's plot module,
## whose functions a python caller already has.
EXEMPT = frozenset(('io.convert', 'plot.cli'))

_CALL = re.compile(r'gbcli_python_tool\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*([01])\s*,')
_STARTS = ('system', 'popen', 'posix_spawn', 'posix_spawnp', 'startfile')

## what multiprocessing and concurrent.futures export that starts a
## process or sets how one starts; a call of one is judged by this
## name, whatever name the module imports it under
_MP_NAMES = ('get_context', 'set_start_method', 'Pool', 'Process', 'Manager',
             'ProcessPoolExecutor', 'SyncManager', 'BaseManager')

## the argument that hands a context to what takes one: (keyword, position)
_CTX_ARG = {'ProcessPoolExecutor': ('mp_context', 1), 'SyncManager': ('ctx', 3),
            'BaseManager': ('ctx', 3), 'Pool': ('context', 4)}


def _literal(node):
    '''a dict, a tuple, or frozenset((...)) of constants.'''
    if (isinstance(node, ast.Call) and getattr(node.func, 'id', '') in ('frozenset', 'set')
            and len(node.args) == 1):
        return set(ast.literal_eval(node.args[0]))
    return ast.literal_eval(node)


def _assigned(tree, name):
    '''the value a module assigns to a name at its top level, or None.'''
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == name
                                                for t in node.targets):
            try:
                return _literal(node.value)
            except (ValueError, SyntaxError):
                return None
    return None


def _constants(tree, upto):
    '''the names a module binds to a literal at its top level, above
    the statement upto, each to the value it has there.'''
    out = {}
    for node in tree.body:
        if node is upto:
            break
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, SyntaxError, TypeError):
                out.pop(node.targets[0].id, None)
    return out


def _module_file(root, dotted, pkg=PACKAGE):
    base = root / 'python' / pkg / Path(*dotted.split('.'))
    if base.with_suffix('.py').is_file():
        return base.with_suffix('.py')
    if (base / '__init__.py').is_file():
        return base / '__init__.py'
    return None


def _imports(tree, dotted, is_pkg, pkg=PACKAGE):
    '''the modules of the package pkg a module of it imports, dotted
    from the package root.'''
    parts = dotted.split('.')
    here  = parts if is_pkg else parts[:-1]
    out   = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = here[:len(here) - (node.level - 1)] if node.level > 1 else here
                base = list(base) + (node.module.split('.') if node.module else [])
                out.add('.'.join(base))
                for a in node.names:
                    out.add('.'.join(base + [a.name]))
            elif node.module and node.module.split('.')[0] == pkg:
                out.add('.'.join(node.module.split('.')[1:]))
                for a in node.names:
                    out.add('.'.join(node.module.split('.')[1:] + [a.name]))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split('.')[0] == pkg:
                    out.add('.'.join(a.name.split('.')[1:]))
    return {m for m in out if m}


def _starts_a_process(tree):
    '''the ways of starting a program a module uses, by name.'''
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split('.')[0] == 'subprocess']
        elif isinstance(node, ast.ImportFrom):
            if (node.module or '').split('.')[0] == 'subprocess':
                found.append('subprocess')
            if node.module == 'os':
                found += [f'os.{a.name}' for a in node.names
                          if a.name in _STARTS or a.name.startswith(('exec', 'spawn'))]
        elif (isinstance(node, ast.Attribute) and getattr(node.value, 'id', None) == 'os'
              and (node.attr in _STARTS or node.attr.startswith(('exec', 'spawn')))):
            found.append(f'os.{node.attr}')
    return sorted(set(found))


def _bound(tree):
    '''what a module binds of multiprocessing and concurrent.futures:
    (the names of the multiprocessing module, the names of its pool
    module, and each name imported from either, to its own name). The
    pools of multiprocessing.dummy are threads, so nothing imported
    from it counts.'''
    mods, pools, alias = set(), set(), {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == 'multiprocessing.pool' and a.asname:
                    pools.add(a.asname)
                elif a.name == 'multiprocessing' or (a.name.startswith('multiprocessing.')
                                                     and not a.asname):
                    mods.add(a.asname or 'multiprocessing')
        elif (isinstance(node, ast.ImportFrom) and not node.level
              and (node.module or '').split('.')[0] in ('multiprocessing', 'concurrent')
              and not f'{node.module}.'.startswith('multiprocessing.dummy.')):
            for a in node.names:
                if node.module == 'multiprocessing' and a.name == 'pool':
                    pools.add(a.asname or a.name)
                elif a.name in _MP_NAMES:
                    alias[a.asname or a.name] = a.name
    return mods, pools, alias


def _what(node, seen):
    '''what an expression is: 'fork' for a fork context, 'other' for
    the multiprocessing module, its pool module or a context of another
    start method, None for what the gate cannot place. A name bound to
    a fork context and to another is the other.'''
    mods, pools, alias, forks, others = seen
    if node is None:
        return None
    if isinstance(node, ast.Call) and _called(node, alias) == 'get_context':
        return 'fork' if _method(node) == 'fork' else 'other'
    key = ast.unparse(node)
    if key in mods | pools | others or (isinstance(node, ast.Attribute) and node.attr == 'pool'
                                         and ast.unparse(node.value) in mods):
        return 'other'
    if key in forks:
        return 'fork'
    return None


def _handed(node, name):
    '''the context a call of name hands over, by keyword or by
    position, or None.'''
    kw, pos = _CTX_ARG[name]
    got = [k.value for k in node.keywords if k.arg == kw]
    return got[0] if got else node.args[pos] if len(node.args) > pos else None


def _called(node, alias=None):
    '''the name a call calls: f of f(...) or of x.f(...); a name
    imported under another is read as its own.'''
    f = node.func
    if isinstance(f, ast.Name):
        return (alias or {}).get(f.id, f.id)
    return f.attr if isinstance(f, ast.Attribute) else ''


def _method(node):
    '''the start method a get_context or set_start_method call names,
    None when it names none (the platform's default).'''
    args = list(node.args[:1]) + [k.value for k in node.keywords if k.arg == 'method']
    return args[0].value if args and isinstance(args[0], ast.Constant) else None


def _starts_an_interpreter(tree):
    '''the pools and processes a module builds that start a new
    interpreter, by what they are. A name is read without its scope,
    by every binding the module makes of it.'''
    mods, pools, alias = _bound(tree)
    forks, others = set(), set()
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call)
                and _called(node.value, alias) == 'get_context'):
            tgts = node.targets if isinstance(node, ast.Assign) else [node.target]
            keys = {ast.unparse(t) for t in tgts if isinstance(t, (ast.Name, ast.Attribute))}
            (forks if _method(node.value) == 'fork' else others).update(keys)
    seen  = (mods, pools, alias, forks, others)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if any((isinstance(b, ast.Name) and alias.get(b.id) == 'Process')
                   or (isinstance(b, ast.Attribute) and b.attr == 'Process'
                       and _what(b.value, seen) == 'other') for b in node.bases):
                found.append('a subclass of a multiprocessing Process not from get_context(\'fork\')')
            continue
        if not isinstance(node, ast.Call):
            continue
        name = _called(node, alias)
        meth = _method(node)
        if name in ('get_context', 'set_start_method') and meth in ('spawn', 'forkserver'):
            found.append(f"{name}('{meth}')")
        elif name == 'set_start_method' and meth != 'fork':
            found.append('set_start_method of a method other than the literal \'fork\'')
        elif name in ('ProcessPoolExecutor', 'SyncManager', 'BaseManager'):
            if _what(_handed(node, name), seen) != 'fork':
                found.append(f'a {name} without {_CTX_ARG[name][0]}= a fork context')
        elif name in ('Pool', 'Process', 'Manager'):
            f   = node.func
            ctx = _handed(node, name) if name == 'Pool' else None
            bad = (f.id in alias if isinstance(f, ast.Name) else
                   isinstance(f, ast.Attribute) and _what(f.value, seen) == 'other')
            if bad and _what(ctx, seen) != 'fork':
                found.append(f'a multiprocessing {name} not from get_context(\'fork\')')
    return sorted(set(found))


def _c_boot(text):
    '''the string PY_BOOT of the launcher, its C escapes read.'''
    m = re.search(r'PY_BOOT\[\]\s*=\s*((?:\s*"(?:[^"\\]|\\.)*")+)\s*;', text)
    if m is None:
        return None
    body = ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
    return body.replace('\\n', '\n').replace('\\"', '"').replace("\\'", "'").replace('\\\\', '\\')


def _held(suite, pkg=PACKAGE):
    '''the modules of the package pkg whose run a test file takes:
    each imported module, dotted from the package root, that the file
    names as <alias>.run.'''
    tree  = ast.parse(suite.read_text())
    alias = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            head = node.module.split('.')
            if head[0] == pkg:
                for a in node.names:
                    alias[a.asname or a.name] = '.'.join(head[1:] + [a.name])
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.asname and a.name.split('.')[0] == pkg:
                    alias[a.asname] = '.'.join(a.name.split('.')[1:])
    return {alias[n.value.id] for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr == 'run'
            and isinstance(n.value, ast.Name) and n.value.id in alias}


def _page_rules(root, converted, shimmed):
    '''rule 3: each converted run against the pages of its tools, by
    name and by default. (sentences, defaults held, defaults skipped)'''
    out, ndef, nskip = [], 0, 0
    for mod, fn, tree, rel in converted:
        if fn.args.vararg is not None or fn.args.kwarg is not None:
            out.append(f'{rel}: run() takes *args or **kwargs; its arguments are the page\'s, '
                       f'by name')
        got     = {a.arg for a in fn.args.kwonlyargs}
        outputs = set(_assigned(tree, 'OUTPUTS') or ())
        consts  = _constants(tree, fn)
        for tool in sorted(k for k, v in shimmed.items() if v == mod):
            page = root / 'tools' / tool / 'tool.toml'
            if not page.is_file():
                out.append(f'{tool}: no tools/{tool}/tool.toml to hold run() to')
                continue
            with open(page, 'rb') as fp:
                params = {p['name']: p for p in tomllib.load(fp).get('param', ())}
            for name in sorted(outputs - set(params)):
                out.append(f'{rel}: OUTPUTS names {name}, no parameter of {tool}\'s page')
            want = set(params) - outputs
            if got != want:
                out.append(f'{rel}: run() takes {sorted(got - want) or "nothing"} the page of '
                           f'{tool} does not have and lacks {sorted(want - got) or "nothing"} '
                           f'it has')
            for arg, node in zip(fn.args.kwonlyargs, fn.args.kw_defaults):
                p = params.get(arg.arg)
                if p is None or 'alias' in p:
                    continue
                said    = defaults.page_value(p['type'], p.get('default'))
                have    = None if node is None else defaults.py_value(node, consts)
                verdict = defaults.agree(p['type'], said, have)
                ndef   += verdict is not None
                nskip  += verdict is None
                if verdict is False:
                    text = ast.unparse(node)
                    if isinstance(node, ast.Name):
                        text += f' ({defaults.shown(have)})'
                    out.append(f'{rel}: run() defaults {arg.arg} to {text}, and the page of '
                               f'{tool} says default = "{p["default"]}"; make the two one '
                               f'value')
    return out, ndef, nskip


def _start_rules(root, trees, pkg=PACKAGE):
    '''rule 4: nothing a python-backed tool imports from its package
    starts a process. (sentences, the modules scanned by file)'''
    out, seen, todo = [], {}, sorted(trees)
    while todo:
        mod = todo.pop()
        if mod in seen:
            continue
        if mod in trees:
            tree, f = trees[mod]
        else:
            f = _module_file(root, mod, pkg)
            if f is None:
                continue
            tree = ast.parse(f.read_text())
        seen[mod] = f
        for how in _starts_a_process(tree):
            out.append(f'{f.relative_to(root)} uses {how}: a python-backed tool starts no '
                       f'program, it imports')
        for how in _starts_an_interpreter(tree):
            out.append(f'{f.relative_to(root)} builds {how}, which starts a new interpreter: '
                       f'a python-backed tool forks its workers')
        todo += sorted(_imports(tree, mod, f.name == '__init__.py', pkg) - set(seen))
    return out, seen


_PKG_SET = re.compile(r'gbcli_python_package\s*=\s*(GB_NAME\s*)?"(\w*)"\s*;')


def tree_kind(root):
    '''what the tree at root is: 'core' (it holds the engine's table),
    'sibling' (a launcher of its own, src/cli/main.c, or tools of its
    own, tools/*/main.c, and no table), or None.'''
    root = Path(root)
    if (root / 'python' / PACKAGE / 'flow' / 'graph.py').is_file():
        return 'core'
    if (root / 'src' / 'cli' / 'main.c').is_file() or any((root / 'tools').glob('*/main.c')):
        return 'sibling'
    return None


def sibling_package(root):
    '''the package a sibling's launcher names in gbcli_python_package
    (src/cli/main.c), GB_NAME "_active" read as the core's name and
    the suffix; None when it names none.'''
    main_c = Path(root) / 'src' / 'cli' / 'main.c'
    m = _PKG_SET.search(main_c.read_text()) if main_c.is_file() else None
    if m is None:
        return None
    return (PACKAGE if m.group(1) else '') + m.group(2)


def sibling_problems(root):
    '''problems() for a sibling's tree: rules 2, 3, 4 and 6, the last
    through any test file of the tree.'''
    root  = Path(root)
    calls = {}
    for main_c in sorted((root / 'tools').glob('*/main.c')):
        for name, tail, _ in _CALL.findall(main_c.read_text()):
            calls[name] = tail
    if not calls:
        return [], 0, 0, 0, 0, 0
    pkg = sibling_package(root)
    if pkg is None or pkg == PACKAGE:
        return [f'tools/{min(calls)}/main.c calls gbcli_python_tool and src/cli/main.c '
                f'sets no gbcli_python_package of this tree\'s own, so the tool would '
                f'run a module of the core\'s package (ADR 0046, the amendment of '
                f'2026-12-19)'], 0, 0, 0, 0, 0
    out, trees = [], {}
    for tool, mod in sorted(calls.items()):
        if mod in trees:
            continue
        f = _module_file(root, mod, pkg)
        if f is None:
            out.append(f'{tool}: tools/{tool}/main.c starts {pkg}.{mod}, which '
                       f'python/{pkg} does not hold')
            continue
        trees[mod] = (ast.parse(f.read_text()), f)
    converted = []
    for mod, (tree, f) in sorted(trees.items()):
        defs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        rel  = f.relative_to(root)
        if 'main' not in defs:
            out.append(f'{rel} has no main(argv), the command line of its tool')
        if 'run' in defs:
            converted.append((mod, defs['run'], tree, rel))
        else:
            out.append(f'{rel} has no run(): a python-backed tool is a function first '
                       f'(ADR 0046, the amendment of 2026-12-01)')
    more, ndef, nskip = _page_rules(root, converted, calls)
    out += more
    more, seen = _start_rules(root, trees, pkg)
    out += more
    held = set()
    for test in sorted((root / 'tests').rglob('*.py')):
        held |= _held(test, pkg)
    for mod, fn, tree, rel in converted:
        if mod not in held:
            out.append(f'{rel} has run() and no file under tests/ takes '
                       f'{mod.split(".")[-1]}.run: write the check that holds it to its '
                       f'command line')
    return out, len(trees), len(converted), len(seen), ndef, nskip


def problems(root, not_yet=None):
    '''(every way the tree at root breaks the rule, one sentence each;
    the modules of the table, those with run, the modules scanned, the
    defaults of run() held to a page and those skipped). a sibling's
    tree is read by sibling_problems, and a tree that is neither is
    one sentence.'''
    root    = Path(root)
    not_yet = set(NOT_YET if not_yet is None else not_yet)
    out     = []
    kind    = tree_kind(root)
    if kind == 'sibling':
        return sibling_problems(root)
    if kind is None:
        return [f'{root} is no tree this gate reads: it holds neither {_PY}/flow/graph.py '
                f'(the core\'s) nor src/cli/main.c or tools/*/main.c (a sibling\'s); give '
                f'--root a checkout of the core or of a sibling'], 0, 0, 0, 0, 0

    ## 1. the engine's table against the launcher calls
    graph = root / 'python' / PACKAGE / 'flow' / 'graph.py'
    gtree = ast.parse(graph.read_text())
    seam   = _assigned(gtree, 'PYTHON_SEAM')
    named  = _assigned(gtree, 'SEAM_NAMED')
    binary = _assigned(gtree, 'SEAM_BINARY')
    if not isinstance(seam, dict) or named is None or binary is None:
        return [f'{graph.relative_to(root)} does not assign PYTHON_SEAM, SEAM_NAMED and '
                f'SEAM_BINARY as literals'], 0, 0, 0, 0, 0
    calls, flagged = {}, set()
    for main_c in sorted((root / 'tools').glob('*/main.c')):
        for name, tail, flag in _CALL.findall(main_c.read_text()):
            calls[name] = tail
            if flag == '1':
                flagged.add(name)
    shimmed = {k: v for k, v in seam.items() if k not in binary}
    for name in sorted(set(calls) | set(shimmed)):
        if calls.get(name) != shimmed.get(name):
            out.append(f'{name}: tools/{name}/main.c starts {calls.get(name)} and PYTHON_SEAM '
                       f'says {shimmed.get(name)}')
    if flagged != set(named):
        out.append(f'SEAM_NAMED is {sorted(named)} and the calls that pass the tool\'s name '
                   f'are {sorted(flagged)}')
    for name in sorted(binary):
        if name not in seam:
            out.append(f'SEAM_BINARY names {name}, which PYTHON_SEAM does not hold')
        if name in calls:
            out.append(f'SEAM_BINARY names {name}, whose main.c is a shim')

    ## 2. main and run
    if not not_yet <= STARTED_WITH:
        out.append(f'NOT_YET holds {sorted(not_yet - STARTED_WITH)}, never on the list: a new '
                   f'python-backed tool has run() from its first commit')
    trees = {}
    for mod in sorted(set(seam.values())):
        f = _module_file(root, mod)
        if f is None:
            out.append(f'{mod}: PYTHON_SEAM names a module the package does not hold')
            continue
        trees[mod] = (ast.parse(f.read_text()), f)
    converted = []
    for mod, (tree, f) in trees.items():
        defs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        rel  = f.relative_to(root)
        if 'main' not in defs:
            out.append(f'{rel} has no main(argv), the command line of its tool')
        kept = any(seam.get(t) == mod for t in binary) and not any(
            v == mod for k, v in shimmed.items())
        if 'run' in defs:
            if mod in not_yet:
                out.append(f'{rel} has run(): take {mod} off NOT_YET in scripts/check_seam.py')
            converted.append((mod, defs['run'], tree, rel))
        elif mod not in not_yet and not kept and mod not in EXEMPT:
            out.append(f'{rel} has no run(): a python-backed tool is a function first '
                       f'(ADR 0046, the amendment of 2026-12-01)')
    for mod in sorted(not_yet - set(trees)):
        out.append(f'NOT_YET names {mod}, which is no module of PYTHON_SEAM')

    ## 3. a converted run against the pages of its tools, by name and
    ## by default
    more, ndef, nskip = _page_rules(root, converted, shimmed)
    out += more

    ## 4. nothing a python-backed tool imports starts a process
    more, seen = _start_rules(root, trees)
    out += more

    ## 5. the engine's boot lines against the launcher's
    proc = root / 'python' / PACKAGE / 'flow' / 'proc.py'
    util = root / 'src' / 'cli' / 'gbutil.c'
    mine = _assigned(ast.parse(proc.read_text()), 'PY_BOOT') if proc.is_file() else None
    his  = _c_boot(util.read_text()) if util.is_file() else None
    if mine is None or his is None:
        out.append(f'PY_BOOT is missing from {_PY}/flow/proc.py or src/cli/gbutil.c')
    elif mine != his:
        out.append(f'PY_BOOT of {_PY}/flow/proc.py is not the launcher\'s '
                   '(src/cli/gbutil.c): the engine and the shell would start a module '
                   'differently')

    ## 6. each converted run held to its command line by the suite
    suite = root / 'tests' / 'tools' / 'test_functions.py'
    held  = _held(suite) if suite.is_file() else set()
    for mod, fn, tree, rel in converted:
        if mod not in held:
            out.append(f'{rel} has run() and tests/tools/test_functions.py never takes '
                       f'{mod.split(".")[-1]}.run: write the block that holds it to its '
                       f'command line')
    return out, len(trees), len(converted), len(seen), ndef, nskip


## ---- the self-test: a small tree with each defect ----------------------

_GRAPH = '''PYTHON_SEAM = {{
    'aa': 'passive.aa',
    'bb': 'passive.bb',
    'in': 'io.info',
    'pp': 'plot.cli',
}}
SEAM_NAMED  = frozenset({named!r})
SEAM_BINARY = frozenset(('in',))
'''
_SHIM = 'int gb_tool_{n}(int argc, char **argv)\n{{\n    return gbcli_python_tool("{n}", "{m}", {f}, argc, argv);\n}}\n'
_BOOT_C = 'static const char PY_BOOT[] =\n    "import sys\\n"\n    "x = 1\\n";\n'
_BOOT_PY = 'PY_BOOT = ("import sys\\n"\n           "x = 1\\n")\n'
_PAGE = ('name = "{n}"\n[[param]]\nname = "x0"\ntype = "float"\n[[param]]\nname = "nit"\n'
         'type = "int"\ndefault = "3"\n[[param]]\nname = "sideout"\ntype = "string"\n')
_RUN  = "OUTPUTS = ('sideout',)\n\n\ndef run(v, *, nit=3, x0=None):\n    return v\n\n\ndef main(argv):\n    return 0\n"
_OLD  = 'def main(argv):\n    return 0\n'
_POOL = 'import concurrent.futures as cf\nimport multiprocessing as mp\n\n\ndef f():\n    return {}\n'
_SUITE = f'from {PACKAGE}.passive import aa, bb\n\naa.run(1)\nprint(bb.run)\n'


def _tree(tmp, **over):
    '''a tree that passes, with the files of `over` replaced.'''
    files = {
        f'{_PY}/flow/graph.py':     _GRAPH.format(named=('pp',)),
        f'{_PY}/flow/proc.py':      _BOOT_PY,
        'src/cli/gbutil.c':         _BOOT_C,
        'tools/aa/main.c':          _SHIM.format(n='aa', m='passive.aa', f=0),
        'tools/bb/main.c':          _SHIM.format(n='bb', m='passive.bb', f=0),
        'tools/pp/main.c':          _SHIM.format(n='pp', m='plot.cli', f=1),
        'tools/in/main.c':          'int gb_tool_in(void) { return 0; }\n',
        'tools/aa/tool.toml':       _PAGE.format(n='aa'),
        'tools/bb/tool.toml':       _PAGE.format(n='bb'),
        f'{_PY}/passive/aa.py':     'from . import helper\n' + _RUN,
        f'{_PY}/passive/bb.py':     _RUN,
        f'{_PY}/passive/helper.py': 'import os\n',
        f'{_PY}/io/info.py':        _OLD,
        f'{_PY}/plot/cli.py':       _OLD,
        'tests/tools/test_functions.py': _SUITE,
    }
    return _write_tree(tmp, files, over)


def _write_tree(tmp, files, over):
    '''files, with those of `over` replaced (None leaves one out),
    written into a fresh folder under tmp.'''
    files = {**files, **over}
    root  = Path(tempfile.mkdtemp(prefix='check-seam-', dir=tmp))
    for rel, text in files.items():
        if text is None:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


_SIB = f'{PACKAGE}_sib'


def _sib_tree(tmp, **over):
    '''a sibling's tree that passes, with the files of `over` replaced:
    a launcher that names its own package, and one tool that runs a
    module of it.'''
    files = {
        'src/cli/main.c':       'int main(void)\n{\n    gbcli_python_package = GB_NAME '
                                '"_sib";\n    return 0;\n}\n',
        'tools/dt/main.c':      _SHIM.format(n='dt', m='dt', f=0),
        'tools/dt/tool.toml':   _PAGE.format(n='dt'),
        'tools/st/main.c':      'int gb_tool_st(void) { return 0; }\n',
        f'python/{_SIB}/__init__.py': '',
        f'python/{_SIB}/dt.py':       'from . import helper\n' + _RUN,
        f'python/{_SIB}/helper.py':   'import os\n',
        'tests/test_dt.py':     f'from {_SIB} import dt\n\ndt.run(1)\n',
    }
    return _write_tree(tmp, files, over)


def self_test():
    tmp = tempfile.mkdtemp(prefix='check-seam-')
    ny  = {'plot.cli'}
    cases = [
        ('a tree that keeps the rule', {}, ny, 0),
        ('a shim the table does not hold',
         {'tools/cc/main.c': _SHIM.format(n='cc', m='passive.cc', f=0)}, ny, 1),
        ('a table entry with another module',
         {'tools/bb/main.c': _SHIM.format(n='bb', m='passive.other', f=0)}, ny, 1),
        ('a tool that passes its name and is not in SEAM_NAMED',
         {f'{_PY}/flow/graph.py': _GRAPH.format(named=())}, ny, 1),
        ('a module with no main', {f'{_PY}/passive/bb.py': _RUN.replace('def main', 'def other')}, ny, 1),
        ('a module with no run that is on no list', {f'{_PY}/passive/bb.py': _OLD}, ny, 1),
        ('an exempt module with no run', {}, set(), 0),
        ('a module on the list that has run', {f'{_PY}/plot/cli.py': 'def run(*, x=1):\n    return x\n\n\n' + _OLD,
                                               'tools/pp/tool.toml': 'name = "pp"\n[[param]]\nname = "x"\ntype = "int"\n',
                                               'tests/tools/test_functions.py': _SUITE + f'from {PACKAGE}.plot import cli\ncli.run\n'}, ny, 1),
        ('a name put on the list that was never on it', {f'{_PY}/passive/bb.py': _OLD}, ny | {'passive.bb'}, 1),
        ('a run with an argument the page lacks',
         {f'{_PY}/passive/bb.py': _RUN.replace('x0=None', 'x0=None, extra=1')}, ny, 1),
        ('a run that lacks a parameter of the page',
         {f'{_PY}/passive/bb.py': _RUN.replace('x0=None', 'y0=None')}, ny, 1),
        ('a run that takes **kwargs',
         {f'{_PY}/passive/bb.py': _RUN.replace('x0=None', 'x0=None, **kw')}, ny, 1),
        ('an OUTPUTS name the page lacks',
         {f'{_PY}/passive/bb.py': _RUN.replace("('sideout',)", "('sideout', 'ghost')")}, ny, 1),
        ('a run whose default is not the page\'s',
         {f'{_PY}/passive/bb.py': _RUN.replace('nit=3', 'nit=4')}, ny, 1),
        ('a run whose default is a constant of another value',
         {f'{_PY}/passive/bb.py': 'NIT = 4\n' + _RUN.replace('nit=3', 'nit=NIT')}, ny, 1),
        ('a page whose default moved and a run that did not',
         {'tools/bb/tool.toml': _PAGE.format(n='bb').replace('"3"', '"5"')}, ny, 1),
        ('a run that leaves its default to None and settles it',
         {f'{_PY}/passive/bb.py': _RUN.replace('nit=3', 'nit=None')}, ny, 0),
        ('a module that imports subprocess',
         {f'{_PY}/passive/bb.py': 'import subprocess\n' + _RUN}, ny, 1),
        ('a helper that calls os.system',
         {f'{_PY}/passive/helper.py': 'import os\n\n\ndef f():\n    os.system("gbspike")\n'}, ny, 1),
        ('a helper that calls os.execvp',
         {f'{_PY}/passive/helper.py': 'import os\n\n\ndef f():\n    os.execvp("gbspike", [])\n'}, ny, 1),
        ('a ProcessPoolExecutor without mp_context=',
         {f'{_PY}/passive/helper.py': _POOL.format('cf.ProcessPoolExecutor(max_workers=2)')}, ny, 1),
        ('a ProcessPoolExecutor with the default context',
         {f'{_PY}/passive/helper.py': _POOL.format("cf.ProcessPoolExecutor(2, mp_context=mp.get_context())")}, ny, 1),
        ('a ProcessPoolExecutor with a fork context',
         {f'{_PY}/passive/helper.py': _POOL.format("cf.ProcessPoolExecutor(2, mp_context=mp.get_context('fork'))")},
         ny, 0),
        ('a ProcessPoolExecutor with a fork context by name',
         {f'{_PY}/passive/helper.py': _POOL.format("cf.ProcessPoolExecutor(2, mp_context=ctx)")
          .replace('def f', "ctx = mp.get_context('fork')\n\n\ndef f")}, ny, 0),
        ('a multiprocessing Pool of the default context',
         {f'{_PY}/passive/helper.py': _POOL.format('mp.Pool(2)')}, ny, 1),
        ('a multiprocessing Pool imported by name',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import Pool\n' + _POOL.format('Pool(2)')}, ny, 1),
        ('a multiprocessing Pool of a fork context',
         {f'{_PY}/passive/helper.py': _POOL.format("mp.get_context('fork').Pool(2)")}, ny, 0),
        ('a multiprocessing Pool imported under another name',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import Pool as Workers\n'
          + _POOL.format('Workers(2)')}, ny, 1),
        ('a ProcessPoolExecutor imported under another name',
         {f'{_PY}/passive/helper.py': 'from concurrent.futures import ProcessPoolExecutor as Ppe\n'
          + _POOL.format('Ppe(2)')}, ny, 1),
        ('a spawn context of get_context imported under another name',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import get_context as ctx_of\n'
          + _POOL.format("ctx_of('spawn')")}, ny, 1),
        ('a fork context of get_context imported under another name',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import get_context as ctx_of\n'
          + _POOL.format("ctx_of('fork').Pool(2)")}, ny, 0),
        ('the Pool of the pool module',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import pool\n'
          + _POOL.format('pool.Pool(2)')}, ny, 1),
        ('the Pool of the pool module given a fork context',
         {f'{_PY}/passive/helper.py': 'from multiprocessing import pool\n'
          + _POOL.format("pool.Pool(2, context=mp.get_context('fork'))")}, ny, 0),
        ('a thread pool of multiprocessing.dummy',
         {f'{_PY}/passive/helper.py': 'from multiprocessing.dummy import Pool\n'
          + _POOL.format('Pool(2)')}, ny, 0),
        ('a ProcessPoolExecutor given a fork context by position',
         {f'{_PY}/passive/helper.py': _POOL.format("cf.ProcessPoolExecutor(2, mp.get_context('fork'))")},
         ny, 0),
        ('a default context bound by an annotated assignment',
         {f'{_PY}/passive/helper.py': _POOL.format('ctx.Pool(2)')
          .replace('def f', 'ctx: object = mp.get_context()\n\n\ndef f')}, ny, 1),
        ('a fork context bound by an annotated assignment',
         {f'{_PY}/passive/helper.py': _POOL.format('ctx.Pool(2)')
          .replace('def f', "ctx: object = mp.get_context('fork')\n\n\ndef f")}, ny, 0),
        ('a default context bound to an attribute',
         {f'{_PY}/passive/helper.py': _POOL.format('0') + '\n\nclass W:\n    def f(self):\n'
          '        self.ctx = mp.get_context()\n        return self.ctx.Pool(2)\n'}, ny, 1),
        ('a fork context bound to an attribute',
         {f'{_PY}/passive/helper.py': _POOL.format('0') + '\n\nclass W:\n    def f(self):\n'
          "        self.ctx = mp.get_context('fork')\n        return self.ctx.Pool(2)\n"}, ny, 0),
        ('a fork-context name bound to the default context as well',
         {f'{_PY}/passive/helper.py': _POOL.format('ctx.Pool(2)').replace(
             'def f', "ctx = mp.get_context('fork')\n\n\ndef g():\n    ctx = mp.get_context()\n"
             '    return ctx\n\n\ndef f')}, ny, 1),
        ('a start method held in a name',
         {f'{_PY}/passive/helper.py': _POOL.format('mp.set_start_method(how)')}, ny, 1),
        ('a subclass of multiprocessing Process',
         {f'{_PY}/passive/helper.py': _POOL.format('0') + '\n\nclass W(mp.Process):\n    pass\n'},
         ny, 1),
        ('a subclass of a fork context\'s Process',
         {f'{_PY}/passive/helper.py': _POOL.format('0').replace(
             'def f', "ctx = mp.get_context('fork')\n\n\nclass W(ctx.Process):\n    pass\n\n\ndef f")},
         ny, 0),
        ('a multiprocessing Manager of the default context',
         {f'{_PY}/passive/helper.py': _POOL.format('mp.Manager()')}, ny, 1),
        ('a multiprocessing Manager of a fork context',
         {f'{_PY}/passive/helper.py': _POOL.format("mp.get_context('fork').Manager()")}, ny, 0),
        ('a SyncManager without ctx=',
         {f'{_PY}/passive/helper.py': 'from multiprocessing.managers import SyncManager\n'
          + _POOL.format('SyncManager().start()')}, ny, 1),
        ('a SyncManager given ctx= a fork context',
         {f'{_PY}/passive/helper.py': 'from multiprocessing.managers import SyncManager\n'
          + _POOL.format("SyncManager(ctx=mp.get_context('fork')).start()")}, ny, 0),
        ('a multiprocessing Process of the default context',
         {f'{_PY}/passive/helper.py': _POOL.format('mp.Process(target=print)')}, ny, 1),
        ('a multiprocessing Process of a fork context by name',
         {f'{_PY}/passive/helper.py': _POOL.format("ctx.Process(target=print)")
          .replace('def f', "ctx = mp.get_context('fork')\n\n\ndef f")}, ny, 0),
        ('a context of the spawn method',
         {f'{_PY}/passive/helper.py': _POOL.format("mp.get_context('spawn')")}, ny, 1),
        ('the forkserver start method set',
         {f'{_PY}/passive/helper.py': _POOL.format("mp.set_start_method(method='forkserver')")}, ny, 1),
        ('the fork start method set',
         {f'{_PY}/passive/helper.py': _POOL.format("mp.set_start_method('fork')")}, ny, 0),
        ('a module with run() the function suite never takes',
         {'tests/tools/test_functions.py': _SUITE.replace('print(bb.run)', 'bb.main([])')}, ny, 1),
        ('a module with run() the function suite does not import',
         {'tests/tools/test_functions.py': _SUITE.replace(', bb', '')}, ny, 1),
        ('boot lines that differ from the launcher\'s',
         {f'{_PY}/flow/proc.py': _BOOT_PY.replace('x = 1', 'x = 2')}, ny, 1),
    ]
    ## a sibling's tree (issue #669), each defect once
    sib = f'python/{_SIB}'
    sib_cases = [
        ('a sibling\'s tree that keeps the rule', {}, 0),
        ('a sibling\'s tree with no python-backed tool',
         {'tools/dt/main.c': 'int gb_tool_dt(void) { return 0; }\n'}, 0),
        ('a sibling\'s module that imports subprocess',
         {f'{sib}/dt.py': 'import subprocess\n' + _RUN}, 1),
        ('a sibling\'s helper, imported relatively, that calls os.system',
         {f'{sib}/helper.py': 'import os\n\n\ndef f():\n    os.system("gbspike")\n'}, 1),
        ('a sibling\'s helper, imported by name, that starts a spawn pool',
         {f'{sib}/dt.py': f'from {_SIB} import helper\n' + _RUN,
          f'{sib}/helper.py': _POOL.format('mp.Pool(2)')}, 1),
        ('a sibling\'s module with no run',
         {f'{sib}/dt.py': _OLD}, 1),
        ('a sibling\'s run with a keyword its page does not have',
         {f'{sib}/dt.py': _RUN.replace('x0=None', 'x0=None, extra=1')}, 1),
        ('a sibling\'s run no test takes',
         {'tests/test_dt.py': f'from {_SIB} import dt\n\ndt.main([])\n'}, 1),
        ('a sibling\'s tool whose module its package does not hold',
         {'tools/dt/main.c': _SHIM.format(n='dt', m='gone', f=0)}, 1),
        ('a sibling\'s launcher that names no package of its own',
         {'src/cli/main.c': 'int main(void) { return 0; }\n'}, 1),
        ('a tree that is neither the core\'s nor a sibling\'s',
         {'src/cli/main.c': None, 'tools/dt/main.c': None, 'tools/st/main.c': None}, 1),
    ]
    bad = 0
    for what, over, not_yet, want in cases:
        root = _tree(tmp, **over)
        got  = problems(root, not_yet)[0]
        if len(got) != want:
            bad += 1
            print(f'self-test failed: {what}: {len(got)} problems, expected {want}: {got}',
                  file=sys.stderr)
    for what, over, want in sib_cases:
        got = problems(_sib_tree(tmp, **over))[0]
        if len(got) != want:
            bad += 1
            print(f'self-test failed: {what}: {len(got)} problems, expected {want}: {got}',
                  file=sys.stderr)
    shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        return 1
    print(f'ok: self-test: {len(cases) + len(sib_cases)} cases, each defect caught and the '
          f'clean trees passed.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    out, nmod, nrun, nseen, ndef, nskip = problems(args.root)
    for line in out:
        print(f'FAIL {line}')
    if out:
        print(f'{len(out)} problem(s): scripts/check_seam.py says what the rule is',
              file=sys.stderr)
        return 1
    if tree_kind(args.root) == 'sibling':
        if not nmod:
            print('ok: no tool of this tree is python-backed; nothing to hold.')
            return 0
        print(f'ok: {nmod} python-backed modules of {sibling_package(args.root)}, {nrun} '
              f'with run() held to their pages ({ndef} defaults among them, {nskip} '
              f'skipped and kept by hand) and by a test of the tree; {nseen} modules '
              f'start no program.')
        return 0
    print(f'ok: {nmod} python-backed modules, {nrun} with run() held to their pages '
          f'({ndef} defaults among them, {nskip} skipped and kept by hand) and by the '
          f'function suite, '
          f'{len(NOT_YET)} still to convert, {len(EXEMPT)} exempt; {nseen} modules start '
          f'no program; the engine and the launcher start a module the same way.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
