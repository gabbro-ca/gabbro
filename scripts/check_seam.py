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
   that output under its name);
4. no module of the table, and no module of the package one of them
   imports, imports subprocess or calls os.system, os.popen or an
   os.exec* or os.spawn* function: a python-backed tool imports what
   it needs and starts nothing;
5. the lines the engine starts a module with (PY_BOOT of the
   package's flow/proc.py) are the launcher's (PY_BOOT of
   src/cli/gbutil.c), so the two ways in cannot drift apart;
6. every module with run is held to its command line by the function
   suite, tests/tools/test_functions.py: the suite imports the module
   and takes its run (issue 304). A new python-backed tool whose
   block was never written fails here by name, where the suite alone
   would pass with one function fewer than the tree has.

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
import tomllib
from pathlib import Path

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
NOT_YET = {
    'passive.jointvs', 'passive.rayleigh',
}

## the modules whose work is not one store, so they keep main(argv)
## alone (ruled 2026-12-02, issue #197): convert writes formats other
## than rsf, and plot.cli draws through the package's plot module,
## whose functions a python caller already has.
EXEMPT = frozenset(('io.convert', 'plot.cli'))

_CALL = re.compile(r'gbcli_python_tool\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*([01])\s*,')
_STARTS = ('system', 'popen', 'posix_spawn', 'posix_spawnp', 'startfile')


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


def _module_file(root, dotted):
    base = root / 'python' / PACKAGE / Path(*dotted.split('.'))
    if base.with_suffix('.py').is_file():
        return base.with_suffix('.py')
    if (base / '__init__.py').is_file():
        return base / '__init__.py'
    return None


def _imports(tree, dotted, is_pkg):
    '''the modules of the package a module imports, dotted from the
    package root.'''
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
            elif node.module and node.module.split('.')[0] == PACKAGE:
                out.add('.'.join(node.module.split('.')[1:]))
                for a in node.names:
                    out.add('.'.join(node.module.split('.')[1:] + [a.name]))
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split('.')[0] == PACKAGE:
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


def _c_boot(text):
    '''the string PY_BOOT of the launcher, its C escapes read.'''
    m = re.search(r'PY_BOOT\[\]\s*=\s*((?:\s*"(?:[^"\\]|\\.)*")+)\s*;', text)
    if m is None:
        return None
    body = ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
    return body.replace('\\n', '\n').replace('\\"', '"').replace("\\'", "'").replace('\\\\', '\\')


def _held(suite):
    '''the modules of the package whose run a test file takes: each
    imported module, dotted from the package root, that the file names
    as <alias>.run.'''
    tree  = ast.parse(suite.read_text())
    alias = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            head = node.module.split('.')
            if head[0] == PACKAGE:
                for a in node.names:
                    alias[a.asname or a.name] = '.'.join(head[1:] + [a.name])
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.asname and a.name.split('.')[0] == PACKAGE:
                    alias[a.asname] = '.'.join(a.name.split('.')[1:])
    return {alias[n.value.id] for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and n.attr == 'run'
            and isinstance(n.value, ast.Name) and n.value.id in alias}


def problems(root, not_yet=None):
    '''(every way the tree at root breaks the rule, one sentence each;
    the modules of the table, those with run, the modules scanned).'''
    root    = Path(root)
    not_yet = set(NOT_YET if not_yet is None else not_yet)
    out     = []

    ## 1. the engine's table against the launcher calls
    graph = root / 'python' / PACKAGE / 'flow' / 'graph.py'
    gtree = ast.parse(graph.read_text())
    seam   = _assigned(gtree, 'PYTHON_SEAM')
    named  = _assigned(gtree, 'SEAM_NAMED')
    binary = _assigned(gtree, 'SEAM_BINARY')
    if not isinstance(seam, dict) or named is None or binary is None:
        return [f'{graph.relative_to(root)} does not assign PYTHON_SEAM, SEAM_NAMED and '
                f'SEAM_BINARY as literals'], 0, 0, 0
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

    ## 3. a converted run against the pages of its tools
    for mod, fn, tree, rel in converted:
        if fn.args.vararg is not None or fn.args.kwarg is not None:
            out.append(f'{rel}: run() takes *args or **kwargs; its arguments are the page\'s, '
                       f'by name')
        got     = {a.arg for a in fn.args.kwonlyargs}
        outputs = set(_assigned(tree, 'OUTPUTS') or ())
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

    ## 4. nothing a python-backed tool imports starts a process
    seen, todo = {}, sorted(trees)
    while todo:
        mod = todo.pop()
        if mod in seen:
            continue
        if mod in trees:
            tree, f = trees[mod]
        else:
            f = _module_file(root, mod)
            if f is None:
                continue
            tree = ast.parse(f.read_text())
        seen[mod] = f
        for how in _starts_a_process(tree):
            out.append(f'{f.relative_to(root)} uses {how}: a python-backed tool starts no '
                       f'program, it imports')
        todo += sorted(_imports(tree, mod, f.name == '__init__.py') - set(seen))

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
    return out, len(trees), len(converted), len(seen)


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
_PAGE = 'name = "{n}"\n[[param]]\nname = "x0"\ntype = "float"\n[[param]]\nname = "sideout"\ntype = "string"\n'
_RUN  = "OUTPUTS = ('sideout',)\n\n\ndef run(v, *, x0=None):\n    return v\n\n\ndef main(argv):\n    return 0\n"
_OLD  = 'def main(argv):\n    return 0\n'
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
    files.update(over)
    root = Path(tempfile.mkdtemp(prefix='check-seam-', dir=tmp))
    for rel, text in files.items():
        if text is None:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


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
        ('a module that imports subprocess',
         {f'{_PY}/passive/bb.py': 'import subprocess\n' + _RUN}, ny, 1),
        ('a helper that calls os.system',
         {f'{_PY}/passive/helper.py': 'import os\n\n\ndef f():\n    os.system("gbspike")\n'}, ny, 1),
        ('a helper that calls os.execvp',
         {f'{_PY}/passive/helper.py': 'import os\n\n\ndef f():\n    os.execvp("gbspike", [])\n'}, ny, 1),
        ('a module with run() the function suite never takes',
         {'tests/tools/test_functions.py': _SUITE.replace('print(bb.run)', 'bb.main([])')}, ny, 1),
        ('a module with run() the function suite does not import',
         {'tests/tools/test_functions.py': _SUITE.replace(', bb', '')}, ny, 1),
        ('boot lines that differ from the launcher\'s',
         {f'{_PY}/flow/proc.py': _BOOT_PY.replace('x = 1', 'x = 2')}, ny, 1),
    ]
    bad = 0
    for what, over, not_yet, want in cases:
        root = _tree(tmp, **over)
        got  = problems(root, not_yet)[0]
        if len(got) != want:
            bad += 1
            print(f'self-test failed: {what}: {len(got)} problems, expected {want}: {got}',
                  file=sys.stderr)
    shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        return 1
    print(f'ok: self-test: {len(cases)} cases, each defect caught and the clean tree passed.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    out, nmod, nrun, nseen = problems(args.root)
    for line in out:
        print(f'FAIL {line}')
    if out:
        print(f'{len(out)} problem(s): scripts/check_seam.py says what the rule is',
              file=sys.stderr)
        return 1
    print(f'ok: {nmod} python-backed modules, {nrun} with run() held to their pages and '
          f'by the function suite, '
          f'{len(NOT_YET)} still to convert, {len(EXEMPT)} exempt; {nseen} modules start '
          f'no program; the engine and the launcher start a module the same way.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
