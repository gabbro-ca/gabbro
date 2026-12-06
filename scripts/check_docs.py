#!/usr/bin/env python3
# check_docs: the documentation coverage gate, PLAN.md sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_docs: the documentation coverage gate, PLAN.md sect. 7.5.3.

Every tool.toml must carry a summary, a description, at least one
usage line, at least one [[input]] block (a generator declares one
with count "none"), at least one [[example]] whose expect is a line
of at least eight characters (a shorter one is a digit or a key
name that any output contains) and whose cmd has no line over 80
characters (a command per line, a long list broken with a
backslash), and a doc of more than one word on
every [[param]]; a description or a doc that names the reference
package, or that hardcodes the cli prefix before a tool name instead
of {gb}, fails too. codegen refuses most of this as well; this gate
exists so the rule is stated in one place and fails by name.

A tool whose main.c names an Algorithm: in its header took its method
from a published source, so its tool.toml must carry references, the
list the manual prints; without it the attribution reaches no reader
(the 2026-10-10 review, C1).

A parameter that names a file says so in its [[param]], file = "in"
for a file the tool reads and file = "out" for one it writes, since
the command line holds such files to the same-file rule by that key
(issue #306): without it a call can write over a file one of its own
parameters reads, at exit 0. The gate takes its evidence from the
source, as the survey of that issue did. In a C tool, a string
parameter whose gbcli_str() value reaches gb_open_read is read, and
one that reaches gb_open_write or gbcli_output_named is written,
directly, through the variable it is assigned to, or through an
array of names. In a python-backed tool, a keyword of the module's
run() documented as (str or Store), the package's form for a file or
a store read, is read, and a name in the module's OUTPUTS is written.
A parameter with that evidence and without the key of that direction
fails by name. A key the source gives no evidence for is the author's
statement and is let through (a picture's out=, a directory); a
module with no run() gives none for what it reads (convert). The
files read through a parameter that carry no key yet are named in
WAITING below, with the reason.

    scripts/check_docs.py [--root DIR]
    scripts/check_docs.py --self-test     the gate fails a tool it should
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

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    CLI_PREFIX = tomllib.load(_fp)['project']['cli_prefix']

## the reference package, by either of its names, in prose meant for
## our users (the m8r-differences page is where that discussion lives)
reference = re.compile(r'\b(?:madagascar|m8r)\b', re.IGNORECASE)

EXPECT_MIN = 8          # [chars] the shortest expect that names a line
CMD_WIDTH  = 80         # [chars] the longest line of an example's cmd

fails = []


def fail(where, msg):
    fails.append(f'{where}: {msg}')


## a main.c header line naming the method's published source
ALGORITHM = re.compile(r'^\s*\*\s*Algorithm:', re.M)


def cites_algorithm(tool_dir):
    '''does the tool's main.c carry an Algorithm: header line?'''
    main_c = tool_dir / 'main.c'
    return main_c.is_file() and ALGORITHM.search(main_c.read_text()) is not None


## ---- the file key of a parameter (issue #306) ------------------------

## the launcher call of a python-backed tool, and the getter of a
## string parameter's value in a C tool
SEAM = re.compile(r'gbcli_python_tool\(\s*"[^"]+"\s*,\s*"([^"]+)"')
GETS = r'gbcli_str\s*\(\s*&?\w+\s*,\s*"(\w+)"'


def c_files(src):
    '''the parameters a C tool opens as files, by its main.c.

    Args:
        src (str): the text of main.c

    Returns:
        (set, set): the names read (the value reaches gb_open_read)
                    and written (gb_open_write, gbcli_output_named)
    '''
    reads  = set(re.findall(r'gb_open_read\s*\(\s*' + GETS, src))
    writes = set(re.findall(r'gb_open_write\s*\(\s*' + GETS, src))
    for var, key in re.findall(r'(\w+)\s*=\s*' + GETS, src):
        if re.search(r'gb_open_read\s*\(\s*%s\b' % re.escape(var), src):
            reads.add(key)
        if re.search(r'gb_open_write\s*\(\s*%s\b' % re.escape(var), src):
            writes.add(key)
    named   = r'gbcli_output_named\s*\(\s*&?\w+\s*,\s*'
    writes |= set(re.findall(named + r'"(\w+)"', src))
    ## the names in an array the call indexes (eikonal's okey[q])
    for arr in set(re.findall(named + r'(\w+)\s*\[', src)):
        m = re.search(r'\b%s\s*\[[^\]]*\]\s*=\s*\{([^}]*)\}' % re.escape(arr), src)
        if m:
            writes |= set(re.findall(r'"(\w+)"', m.group(1)))
    return reads, writes


def py_files(text):
    '''the parameters a python-backed tool opens as files, by its
    module.

    Args:
        text (str): the text of the module

    Returns:
        (set, set): the names read (a keyword of run() documented as
                    (str or Store)) and written (the module's OUTPUTS)
    '''
    reads, writes = set(), set()
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and \
                any(getattr(t, 'id', '') == 'OUTPUTS' for t in node.targets):
            try:
                writes |= set(ast.literal_eval(node.value))
            except ValueError:
                pass
        if isinstance(node, ast.FunctionDef) and node.name == 'run':
            doc    = ast.get_docstring(node) or ''
            reads |= set(re.findall(r'^\s*(\w+)\s*\((?:str or Store|Store or str)\b',
                                    doc, re.M))
    return reads, writes


def file_evidence(root, tool_dir):
    '''the parameters of a tool that its source opens as files.

    Args:
        root     (Path): the tree
        tool_dir (Path): tools/<name>

    Returns:
        (set, set, str): the names read, the names written, and the
                         file the evidence is in, for the message
    '''
    main_c = tool_dir / 'main.c'
    if not main_c.is_file():
        return set(), set(), ''
    src  = main_c.read_text()
    seam = SEAM.search(src)
    if seam is None:
        return (*c_files(src), 'main.c')
    tail = '/'.join(seam.group(1).split('.')) + '.py'
    mods = sorted((root / 'python').glob('*/' + tail))
    if not mods:
        return set(), set(), ''
    return (*py_files(mods[0].read_text()), str(mods[0].relative_to(root)))


## the files read through a parameter that carry no key yet, by
## tool. each is read whole before its tool opens an output, so a call
## that names one as its output gives the right result today, and the
## key would refuse that call: whether it does waits on the
## maintainer's word (asked 2026-12-06). the gate lets these through
## by name, and fails a name here that has the key or that the source
## no longer reads, so the table cannot outlive its reason.
WAITING = {
    'backproject': ('recs',),
    'beamsteer':   ('recs',),
    'datavec':     ('eik', 'eikscat', 'eikhits', 'eikgroup', 'tomo',
                    'checker', 'holes', 'recs', 'hv', 'dem', 'array',
                    'mode1', 'lines'),
    'ddreloc':     ('ttp', 'tts', 'ground', 'hypo', 'pairhypo', 'pairs'),
    'dispersion':  ('x',),
    'eikonal':     ('recs', 'ref'),
    'elevslice':   ('th', 'zs'),
    'ftan':        ('recs', 'ref'),
    'hypoloc':     ('ttp', 'tts', 'ground', 'hypo'),
    'jointvs':     ('start', 'cells', 'init', 'initk', 'funcs', 'vpfix'),
    'membrane':    ('recs', 'srcs'),
    'noisecorr':   ('srcs',),
    'offgather':   ('recs',),
    'pairasym':    ('recs',),
    'pickdisp':    ('recs', 'ref'),
    'pickheatmap': ('pairs', 'recs'),
    'raytomo':     ('pairs',),
    'recovery':    ('ref', 'rec0', 'ref0'),
    'refrhead':    ('fold', 'column', 'split', 'splitfold'),
    'srclocate':   ('recs',),
    'ttfield':     ('stations',),
    'velbody':     ('coord', 'col'),
    'volgrid':     ('top', 'dem'),
    'vsgate':      ('ref', 'top', 'reftop', 'sens'),
    'winselect':   ('drop',),
    'zerocross':   ('recs',),
}


def check_files(root, toml_path, t, where):
    '''every parameter the source opens as a file carries the file key
    of that direction, or is one of WAITING; the failures go to
    fails.'''
    reads, writes, src = file_evidence(root, toml_path.parent)
    wait = set(WAITING.get(toml_path.parent.name, ())) if root == repo_root else set()
    have = {p.get('name'): p for p in t.get('param', [])}
    for name in sorted(wait):
        if name not in reads or 'file' in have.get(name, {}):
            fail(where, f'param {name!r} is in WAITING of scripts/check_docs.py and '
                        f'{"has the file key" if name in reads else "is not read as a file"}; '
                        f'take it out of the table')
    for p in t.get('param', []):
        name = p.get('name')
        if p.get('type') != 'string' or (name in reads and name in writes):
            continue
        for kind, found, verb in (('in', reads, 'reads'), ('out', writes, 'writes')):
            if kind == 'in' and name in wait and 'file' not in p:
                continue
            if name in found and p.get('file') != kind:
                has = f'file = "{p["file"]}"' if 'file' in p else 'no file key'
                fail(where, f'param {name!r} names a file the tool {verb} ({src}) '
                            f'and its [[param]] has {has}; write file = "{kind}", '
                            f'by which the command line refuses a call that would '
                            f'write over the file')


def check_tree(root):
    '''every tool.toml under root against the rules; the failures go to
    fails, and the count of tools checked comes back.'''
    ## the cli prefix followed by one of this tree's tool names, spelled
    ## out instead of {gb}; a word that merely begins with the prefix
    ## (gbps, gbyte) is prose.
    names = sorted((p.name for p in root.glob('tools/*') if p.is_dir()),
                   key=len, reverse=True)
    hardcoded = re.compile(rf'(?<![A-Za-z{{}}]){re.escape(CLI_PREFIX)}'
                           rf'(?:{"|".join(map(re.escape, names))})\b')
    n = 0
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        n += 1
        where = toml_path.relative_to(root)
        with open(toml_path, 'rb') as fp:
            t = tomllib.load(fp)
        for key in ('summary', 'description'):
            if not str(t.get(key, '')).strip():
                fail(where, f'no {key}')
        if not t.get('usage'):
            fail(where, 'no usage lines')
        if not t.get('input'):
            fail(where, 'no [[input]] block (a generator declares count = "none")')
        if not t.get('example'):
            fail(where, 'no [[example]] block')
        if cites_algorithm(toml_path.parent) and not t.get('references'):
            fail(where, 'main.c names an Algorithm: source but the tool.toml '
                        'has no references; add the citation there, where the '
                        'manual prints it')
        for e in t.get('example', []):
            want = str(e.get('expect', '')).strip()
            if not want:
                fail(where, f'example {e.get("title")!r} has an empty expect')
            elif len(want) < EXPECT_MIN:
                fail(where, f'example {e.get("title")!r} expects {want!r}, '
                            f'shorter than {EXPECT_MIN} characters; expect '
                            f'the whole line the tool prints')
            for line in str(e.get('cmd', '')).split('\n'):
                if len(line) > CMD_WIDTH:
                    fail(where, f'example {e.get("title")!r} has a cmd line '
                                f'of {len(line)} characters, over '
                                f'{CMD_WIDTH}; write a command per line and '
                                f'break a long list with a backslash')
        for p in t.get('param', []):
            doc = str(p.get('doc', '')).strip()
            if not doc:
                fail(where, f'param {p.get("name")!r} has no doc')
            elif len(doc.split()) < 2:
                fail(where, f'param {p.get("name")!r} doc is one word: {doc!r}')
        check_files(root, toml_path, t, where)
        prose = [t.get('description', '')] + list(t.get('usage', []))
        prose += [e.get('cmd', '') + ' ' + e.get('title', '') for e in t.get('example', [])]
        prose += [str(p.get('doc', '')) for p in t.get('param', [])]
        for text in prose:
            if hardcoded.search(text):
                fail(where, f'the cli prefix is spelled out instead of {{gb}} in {text.strip()[:50]!r}')
            if reference.search(text):
                fail(where, f'the reference package is named in {text.strip()[:50]!r}; '
                            f'that discussion belongs in docs/m8r-differences.md')
    return n


TOOL_TOML = '''name    = "foo"
summary = "Do foo."
usage   = ["{gb}foo < in.rsf > out.rsf"]
description = "Does foo, at length."

[[input]]
name   = "in.rsf"
count  = "one"
format = "any"
doc    = "the data"

[[example]]
title  = "foo runs"
cmd    = "{gb}foo"
expect = "a line long enough"
'''

MAIN_C = '''/* the foo tool.
 *
 * Provenance: original work.
 * Algorithm:  Someone (1999), Some Journal, 1, 1-2.
 */
'''


## a C tool that reads tab= and writes side= and more=, and a
## python-backed one that does the same, for the file key's cases
FILES_C = '''/* the foo tool.
 *
 * Provenance: original work.
 */
static const char *const okey[] = { "more" };
int gb_tool_foo(int argc, char **argv)
{
    const char *tpath = gbcli_str(&a, "tab", NULL);

    if (gbcli_output_named(&a, "side", &spath, &e) != 0 ||
        gbcli_output_named(&a, okey[0], &mpath, &e) != 0) return 1;
    tf = gb_open_read(tpath, &e);
}
'''

FILES_SEAM = '''/* the foo tool.
 *
 * Provenance: original work.
 */
int gb_tool_foo(int argc, char **argv)
{
    return gbcli_python_tool("foo", "sub.foo", 0, argc, argv);
}
'''

FILES_PY = """OUTPUTS = ('side', 'more')


def run(data, tab=None, n=1):
    '''
    Does foo.

    Args:
        data (str or Store): the data
        tab  (str or Store): a table
        n    (int):          a count
    '''
"""


def files_toml(tab=None, side=None, more=None):
    '''the stand-in tool.toml with three string parameters and one
    int, each file key as given.'''
    out = TOOL_TOML
    for name, kind in (('tab', tab), ('side', side), ('more', more)):
        key  = f'file = "{kind}"\n' if kind else ''
        out += f'\n[[param]]\nname = "{name}"\ntype = "string"\n{key}doc  = "a file named"\n'
    return out + '\n[[param]]\nname = "n"\ntype = "int"\ndoc  = "a count kept"\n'


def self_test():
    '''a tool whose main.c names an Algorithm: fails without references
    and passes with them; one whose main.c names none passes without;
    an example cmd with a line over 80 characters fails, and the same
    command over several lines passes; a parameter the source opens
    as a file fails without the file key of its direction, in a C
    tool and in a python-backed one, and passes with it.

    Returns:
        0 when every case holds, 1 otherwise
    '''
    work = Path(tempfile.mkdtemp(prefix='gb-check-docs-'))
    tool = work / 'tools/foo'
    tool.mkdir(parents=True)
    (tool / 'tool.toml').write_text(TOOL_TOML)
    (tool / 'main.c').write_text(MAIN_C)

    def run():
        fails.clear()
        check_tree(work)
        return list(fails)

    without = run()
    ## at the top of the file, as a key after [[example]] would be the example's
    (tool / 'tool.toml').write_text('references = ["Someone (1999)"]\n' + TOOL_TOML)
    with_refs = run()
    (tool / 'tool.toml').write_text(TOOL_TOML)
    (tool / 'main.c').write_text(MAIN_C.replace(' * Algorithm:  Someone (1999), Some Journal, 1, 1-2.\n', ''))
    no_algo = run()
    long_cmd = '{gb}foo ' + ' '.join(f'k{i}=1' for i in range(20))
    (tool / 'tool.toml').write_text(TOOL_TOML.replace('"{gb}foo"', f'"{long_cmd}"'))
    one_line = run()
    split = long_cmd[:40] + ' \\\n    ' + long_cmd[41:]
    (tool / 'tool.toml').write_text(TOOL_TOML.replace('"{gb}foo"', f"'''\n{split}'''"))
    two_lines = run()

    ## the file key: a planted parameter of each kind, in C and in python
    keyed = {}
    mod   = work / 'python/pkg/sub/foo.py'
    mod.parent.mkdir(parents=True)
    mod.write_text(FILES_PY)
    for lang, main_c in (('C', FILES_C), ('python', FILES_SEAM)):
        (tool / 'main.c').write_text(main_c)
        for what, kw in (('none',  {}),
                         ('all',   {'tab': 'in', 'side': 'out', 'more': 'out'}),
                         ('wrong', {'tab': 'out', 'side': 'out', 'more': 'out'}),
                         ('part',  {'tab': 'in', 'side': 'out'})):
            (tool / 'tool.toml').write_text(files_toml(**kw))
            keyed[lang, what] = run()
    fails.clear()
    shutil.rmtree(work, ignore_errors=True)
    cases = [('an Algorithm: line without references fails, by name',
              any('no references' in f for f in without), without),
             ('the same tool with references passes', not with_refs, with_refs),
             ('a tool with no Algorithm: line needs none', not no_algo, no_algo),
             ('an example cmd line over 80 characters fails, by name',
              any('cmd line of' in f for f in one_line), one_line),
             ('the same cmd over two lines passes', not two_lines, two_lines)]
    for lang in ('C', 'python'):
        none, part = keyed[lang, 'none'], keyed[lang, 'part']
        cases += [
            (f'a {lang} tool that opens three parameters as files fails without the file key, each by name',
             len(none) == 3 and any("param 'tab' names a file the tool reads" in f
                                    and 'has no file key; write file = "in"' in f for f in none)
             and any("param 'side' names a file the tool writes" in f for f in none)
             and any("param 'more' names a file the tool writes" in f for f in none), none),
            (f'the same {lang} tool with the three keys passes',
             not keyed[lang, 'all'], keyed[lang, 'all']),
            (f'a key of the wrong direction on a file the {lang} tool reads fails, the key named',
             len(keyed[lang, 'wrong']) == 1 and 'has file = "out"; write file = "in"' in keyed[lang, 'wrong'][0],
             keyed[lang, 'wrong']),
            (f'one parameter of the {lang} tool left without its key fails alone',
             len(part) == 1 and "param 'more'" in part[0], part)]
    for name, ok, why in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            print('\n'.join(why), file=sys.stderr)
    return 0 if all(ok for _, ok, _ in cases) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--root', default=str(repo_root), metavar='DIR',
                    help='check a sibling tree (ADR 0014); the cli prefix '
                         "stays the core's")
    ap.add_argument('--self-test', action='store_true',
                    help='the gate fails a tool it should and passes one it should')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    root = Path(args.root).resolve()
    n = check_tree(root)
    if fails:
        for f in fails:
            print(f'FAIL {f}')
        return 1
    print(f'ok: {n} tools documented: summary, description, usage, inputs, '
          f'examples, every parameter.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
