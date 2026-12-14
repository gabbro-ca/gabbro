#!/usr/bin/env python3
# check_defaults: the default a tool's manual prints is the default it computes with.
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
check_defaults: the default a tool's manual prints is the default it
computes with.

A parameter's default is written twice (issue #303): as the `default`
of its [[param]] in tools/<name>/tool.toml, which gb doc, --help,
--describe and the task key of the flow engine read, and as the last
argument of the getter that reads it in the tool's C source,
gbcli_int(&a, "n", 3), which is the value the tool computes with when
n= is left out. No getter reads the table. This gate pairs the two
wherever both are literals, and fails on a pair that differs:

1. a C tool's source is the .c and .h files of tools/<name>/ and the
   functions of src/cli/*.c it calls, so f#= and j#= of cut and window
   are held to gbcli_axis_window. A tool whose main.c calls
   gbcli_python_tool is not read here: check 3 of scripts/check_seam.py
   holds the default of each run() keyword to its page, by the
   comparison of this file;
2. a getter's key is a string literal, or a buffer the nearest
   snprintf above it filled from a format with one %d: a family of
   per-axis keys, "n%d" for n1 to n9 and "n%dout" for n1out to n9out;
3. its default argument is a literal when it is a number, a string,
   NULL, true or false (stdbool's 1 and 0), a #define of one in the
   same files, one of these under a cast (a whole type truncates
   toward zero as C does, so (int)0.5 is 0), another getter (the value
   that one gives when its own key is left out too), or `ax == 1 ? a :
   b` over the axis a family's snprintf names. Any other argument is a
   default the source derives, and is skipped, as is a declared
   default in words ("the input's n1", a string with a space in it) or
   none at all. What is skipped is kept equal by hand, and the gate
   says how many it skipped. A literal default the page declares and
   no getter names fails: the tool does not read the parameter, or
   reads it under a key this gate cannot name, and either way the
   page states a value the source does not show;
4. every getter of a key is held, one under gbcli_has too: its
   argument is never used, so it costs nothing to keep equal, and a
   reader of the source is not shown two values. NULL or "" states no
   default (the source settles what is not given, or gbcli_str reads
   a number's text for a message). none in tool.toml, the tree's word
   for unset, agrees with NULL, "" or none and differs from any other
   string; a 0 read against it is the tool's mark for "not given",
   and is skipped, and any other number differs from it. A bool's
   default is read in any letter case (y, Y, TRUE).

Standard library only.

    scripts/check_defaults.py                 the tree this file is in
    scripts/check_defaults.py --root <dir>    another tree
    scripts/check_defaults.py --all           every pair, and those skipped
    scripts/check_defaults.py --self-test     each kind of difference is caught
'''
import argparse
import ast
import collections
import math
import operator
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

GETTER = re.compile(r'\bgbcli_(int|float|str|bool)\s*\(')
CALLED = re.compile(r'\b([A-Za-z_]\w*)\s*\(')
SEAM   = re.compile(r'\bgbcli_python_tool\s*\(')
NUM    = re.compile(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
C_INT  = re.compile(r'([+-]?)\s*0(?:[xX]([0-9a-fA-F]+)|([0-7]+))[uUlL]*')
C_NUM  = re.compile(r'([+-]?)\s*((?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)[fFlLuU]*')
C_STR  = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
C_CAST = re.compile(r'\(\s*(int|long|double|float|unsigned|int64_t|size_t)\s*\)\s*(.+)')
DEFINE = re.compile(r'^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+(.+?)[ \t]*$', re.M)
TERN   = re.compile(r'\(?\s*(\w+)\s*(==|!=|<=|>=|<|>)\s*([0-9]+)\s*\)?\s*\?\s*(.+?)\s*:\s*(.+)')
FILL   = r'\bsnprintf\s*\(\s*{}\s*,[^;]*?,\s*"([A-Za-z0-9_]*)%d([A-Za-z0-9_]*)"\s*,\s*(\w+)\s*\)'
OPS    = {'==': operator.eq, '!=': operator.ne, '<=': operator.le,
          '>=': operator.ge, '<': operator.lt, '>': operator.gt}
TRUE   = {'y', 'yes', 'true', '1'}
FALSE  = {'n', 'no', 'false', '0'}

## one getter call: where it is, the call as written, which getter,
## the key it names (a name, or the (stem, tail) of a family), the
## variable of a family's snprintf, its default argument and the
## #defines in force
Read = collections.namedtuple('Read', 'where call getter key var arg defines')

## one parameter held to one getter, or skipped: what was found
## ('agrees', 'DIFFERS', or why it was skipped), the tool, the
## parameter, its declared default, and the getter with the value it
## computes with
Row = collections.namedtuple('Row', 'verdict tool name default where call have')


## ---- the values two defaults are compared in ------------------------

def text_value(text):
    '''
    A default written as text, in one spelling.

    Args:
        text (str): a declared default, or a string literal of a source

    Returns:
        tuple or str: () for none or empty (the tree's word for unset),
        a tuple of floats for a number or a comma list of numbers, else
        the text
    '''
    text = text.strip()
    if text in ('', 'none'):
        return ()
    parts = [p.strip() for p in text.split(',')]
    if all(NUM.fullmatch(p) for p in parts):
        return tuple(float(p) for p in parts)
    return text


def page_value(ptype, default):
    '''
    The value a declared default states, in text_value's spelling.

    Args:
        ptype   (str): the parameter's type in tool.toml
        default (str): its default, or None

    Returns:
        tuple or str: the value, or None for a default in words or none
        at all, which states nothing to hold a source to
    '''
    if default is None:
        return None
    word = default.strip()
    if ptype == 'bool':
        low = word.lower()
        return (1.0,) if low in TRUE else (0.0,) if low in FALSE else None
    if word == 'none':
        return ()
    if ptype in ('int', 'float'):
        return (float(word),) if NUM.fullmatch(word) else None
    if ptype == 'string' and re.search(r'\s', word):
        return None
    return text_value(word)


def py_value(node, consts=None):
    '''
    The value a python default states, in text_value's spelling.

    Args:
        node   (ast.expr): the default of a keyword of run()
        consts (dict):     the module's names bound to constants

    Returns:
        tuple or str: the value, or None when it is not a literal
    '''
    if isinstance(node, ast.Name) and node.id in (consts or {}):
        val = consts[node.id]
    else:
        try:
            val = ast.literal_eval(node)
        except (ValueError, SyntaxError, TypeError):
            return None
    if val is None:
        return ()
    if isinstance(val, (bool, int, float)):
        return (float(val),)
    if isinstance(val, str):
        return text_value(val)
    if isinstance(val, (list, tuple)) and all(isinstance(v, (int, float)) for v in val):
        return tuple(float(v) for v in val)
    return None


def agree(ptype, said, have, kind=None):
    '''
    Whether a declared default and a source's are one value (rule 4).

    Args:
        ptype (str):          the parameter's type in tool.toml
        said  (tuple or str): page_value of the declared default
        have  (tuple or str): the source's value (c_value, py_value)
        kind  (str):          the type the source reads it as, int,
                              float, bool or string; ptype by default

    Returns:
        bool: True or False, or None when the two are not a pair to
        hold: no value to hold, NULL or None on the source's side, or a
        0 marking "not given" where the page says none
    '''
    if said is None or have is None:
        return None
    if have == () and said != ():
        return None
    if said == () and have != () and (kind or ptype) in ('int', 'float'):
        return None if isinstance(have, tuple) and not any(have) else False
    if ptype == 'bool':
        if isinstance(have, str):
            have = (1.0,) if have in TRUE else (0.0,) if have in FALSE else have
        elif len(have) == 1:
            have = (1.0,) if have[0] else (0.0,)
    return said == have


## ---- reading C ------------------------------------------------------

def _literal_end(text, k):
    '''the offset just past the string or character literal at k.'''
    q, j = text[k], k + 1
    while j < len(text) and text[j] not in (q, '\n'):
        j += 2 if text[j] == '\\' else 1
    return j + 1


def blank_comments(text):
    '''
    A C text with its comments blanked and its literals and line breaks
    kept, so an offset into it stays on its line.

    Args:
        text (str): the file

    Returns:
        str: the text, of the same length
    '''
    out, k = [], 0
    while k < len(text):
        if text[k] in '"\'':
            j = _literal_end(text, k)
            out.append(text[k:j])
            k = j
        elif text.startswith('/*', k):
            j = text.find('*/', k + 2)
            j = len(text) if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', text[k:j]))
            k = j
        elif text.startswith('//', k):
            j = text.find('\n', k)
            j = len(text) if j < 0 else j
            out.append(' ' * (j - k))
            k = j
        else:
            out.append(text[k])
            k += 1
    return ''.join(out)


def call_args(text, k):
    '''
    The arguments of the call whose ( is just before k.

    Args:
        text (str): C with its comments blanked
        k    (int): the offset just past the (

    Returns:
        tuple: (the top-level arguments, each with its spaces made
        single, and the offset just past the closing paren)
    '''
    args, cur, depth = [], [], 1
    while k < len(text):
        c = text[k]
        if c in '"\'':
            j = _literal_end(text, k)
            cur.append(text[k:j])
            k = j
            continue
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                break
        elif c == ',' and depth == 1:
            args.append(' '.join(''.join(cur).split()))
            cur = []
            k += 1
            continue
        cur.append(c)
        k += 1
    args.append(' '.join(''.join(cur).split()))
    return args, k + 1


def _wrapped(arg):
    '''whether the ( that starts arg closes at its end.'''
    depth = 0
    for i, c in enumerate(arg):
        depth += c == '('
        depth -= c == ')'
        if depth == 0:
            return i == len(arg) - 1
    return False


def key_of(arg, before):
    '''
    What a getter's key argument names.

    Args:
        arg    (str): the argument as written
        before (str): the text above the call, where its snprintf is

    Returns:
        tuple: (a name, None) for a string literal; ((stem, tail), the
        variable that fills %d) for a buffer of a family; (None, None)
        when the key cannot be named
    '''
    m = C_STR.fullmatch(arg)
    if m:
        return m.group(1), None
    if not re.fullmatch(r'\w+', arg):
        return None, None
    fills = re.findall(FILL.format(re.escape(arg)), before)
    if not fills:
        return None, None
    stem, tail, var = fills[-1]
    return (stem, tail), var


def c_value(arg, defines, axis=None, var=None, seen=()):
    '''
    The value a getter's default argument states (rule 3).

    Args:
        arg     (str):  the argument as written
        defines (dict): the #defines in force, name to text
        axis    (int):  the axis of the family key being paired, or None
        var     (str):  the variable that axis is in the family's snprintf
        seen    (tuple): the #defines already expanded

    Returns:
        tuple or str: the value in text_value's spelling, or None when
        the argument is not a literal
    '''
    arg = arg.strip()
    m   = C_CAST.fullmatch(arg)
    if m:
        ## a cast to a whole type truncates toward zero, as C does:
        ## (int)0.5 is 0 (issue #489); an unsigned of a negative is
        ## left as a default the source derives
        val = c_value(m.group(2), defines, axis, var, seen)
        if m.group(1) in ('double', 'float'):
            return val
        if (not isinstance(val, tuple) or len(val) != 1
                or (m.group(1) in ('unsigned', 'size_t') and val[0] < 0)):
            return None
        return (float(math.trunc(val[0])),)
    while arg[:1] == '(' and _wrapped(arg):
        arg = arg[1:-1].strip()
    if arg == 'NULL':
        return ()
    if arg in ('true', 'false'):
        ## stdbool's two macros
        return (1.0,) if arg == 'true' else (0.0,)
    m = C_STR.fullmatch(arg)
    if m:
        return text_value(m.group(1))
    m = C_INT.fullmatch(arg)
    if m:
        ## hexadecimal, or octal as C reads a leading 0: 010 is 8
        val = int(m.group(2), 16) if m.group(2) else int(m.group(3), 8)
        return (float(-val if m.group(1) == '-' else val),)
    m = C_NUM.fullmatch(arg)
    if m:
        return (float(m.group(1) + m.group(2)),)
    if arg in defines and arg not in seen:
        return c_value(defines[arg], defines, axis, var, seen + (arg,))
    m = GETTER.match(arg)
    if m:
        args, end = call_args(arg, m.end())
        if end >= len(arg) and len(args) == 3:
            return c_value(args[2], defines, axis, var, seen)
    m = TERN.fullmatch(arg)
    if m and axis is not None and m.group(1) == var:
        hit = OPS[m.group(2)](axis, int(m.group(3)))
        return c_value(m.group(4) if hit else m.group(5), defines, axis, var, seen)
    return None


def c_reads(text, defines, rel, line0=0):
    '''
    Every getter call of a C text.

    Args:
        text    (str):  C with its comments blanked
        defines (dict): the #defines in force
        rel     (str):  the file, for the reports
        line0   (int):  the lines of the file above the text

    Returns:
        list: a Read per call of three arguments
    '''
    out = []
    for m in GETTER.finditer(text):
        args, _ = call_args(text, m.end())
        if len(args) != 3:
            continue
        key, var = key_of(args[1], text[:m.start()])
        line     = line0 + text.count('\n', 0, m.start()) + 1
        call     = f'gbcli_{m.group(1)}({", ".join(args)})'
        out.append(Read(f'{rel}:{line}', call, m.group(1), key, var, args[2], defines))
    return out


def c_functions(text):
    '''
    The function definitions at the top level of a C text.

    Args:
        text (str): C with its comments blanked

    Returns:
        dict: name to (the offset of its body's {, the body)
    '''
    out, depth, last, k = {}, 0, 0, 0
    head, start = '', 0
    while k < len(text):
        c = text[k]
        if c in '"\'':
            k = _literal_end(text, k)
            continue
        if depth == 0 and c == '#' and text[text.rfind('\n', 0, k) + 1:k].strip() == '':
            ## a preprocessor line, its continuations with it
            while True:
                j = text.find('\n', k)
                if j < 0 or text[j - 1] != '\\':
                    break
                k = j + 1
            k = last = len(text) if j < 0 else j + 1
            continue
        if c == '{':
            if depth == 0:
                head, start = text[last:k], k
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                m = re.search(r'(\w+)\s*\([^{};=]*\)\s*$', head)
                if m:
                    out[m.group(1)] = (start, text[start:k + 1])
                last = k + 1
        elif c == ';' and depth == 0:
            last = k + 1
        k += 1
    return out


def _defines(text):
    return dict(DEFINE.findall(text))


def library(root):
    '''
    The functions of src/cli/*.c and what each reads.

    Args:
        root (Path): the tree

    Returns:
        dict: name to (its Reads with a named key, the functions it calls)
    '''
    out = {}
    for path in sorted((root / 'src' / 'cli').glob('*.c')):
        text = blank_comments(path.read_text())
        defs = _defines(text)
        rel  = path.relative_to(root).as_posix()
        for name, (start, body) in c_functions(text).items():
            reads = [r for r in c_reads(body, defs, rel, text.count('\n', 0, start))
                     if r.key is not None]
            out[name] = (reads, set(CALLED.findall(body)) - {name})
    return out


def tool_reads(tool_dir, root, lib):
    '''
    Every getter a C tool runs (rule 1).

    Args:
        tool_dir (Path): tools/<name>
        root     (Path): the tree
        lib      (dict): library(root)

    Returns:
        tuple: (its own Reads, the Reads of the src/cli functions it
        calls), or None for a python-backed tool
    '''
    texts = {p: blank_comments(p.read_text()) for p in sorted(tool_dir.iterdir())
             if p.suffix in ('.c', '.h')}
    if any(SEAM.search(t) for t in texts.values()):
        return None
    defs = {}
    for t in texts.values():
        defs.update(_defines(t))
    own, todo = [], set()
    for p, t in texts.items():
        own  += c_reads(t, defs, p.relative_to(root).as_posix())
        todo |= set(CALLED.findall(t)) & set(lib)
    seen = set()
    while todo:
        f = todo.pop()
        seen.add(f)
        todo |= (lib[f][1] & set(lib)) - seen
    return own, [r for f in sorted(seen) for r in lib[f][0]]


def key_axis(key, name):
    '''
    Whether a Read's key names a parameter.

    Args:
        key  (str or tuple): a name, or the (stem, tail) of a family
        name (str):          the parameter

    Returns:
        tuple: (True, the axis of a family or None) or (False, None)
    '''
    if isinstance(key, str):
        return key == name, None
    if key is None:
        return False, None
    m = re.fullmatch(re.escape(key[0]) + '([1-9])' + re.escape(key[1]), name)
    return (True, int(m.group(1))) if m else (False, None)


def _params(path):
    with open(path, 'rb') as fp:
        return [p for p in tomllib.load(fp).get('param', []) if 'alias' not in p]


## ---- the gate -------------------------------------------------------

def shown(val):
    '''
    A value in text_value's spelling, written as a page would write it.

    Args:
        val (tuple or str): the value

    Returns:
        str: none, the text, or the numbers with commas between
    '''
    if val == ():
        return 'none'
    if isinstance(val, str):
        return val
    return ','.join(str(int(v)) if v.is_integer() else repr(v) for v in val)


def pair(tool, p, reads, rows, cnt):
    '''
    Hold one parameter's declared default to every getter that reads
    it, adding a Row per pair, or one saying why it was skipped, and
    the counts.

    Args:
        tool  (str):     the tool
        p     (dict):    its [[param]]
        reads (list):    the Reads that may name it
        rows  (list):    the Rows so far
        cnt   (Counter): the pairs and the parameters skipped, by kind
    '''
    name, default = p['name'], p.get('default')
    said = page_value(p['type'], default)
    hits = []
    for r in reads:
        named, axis = key_axis(r.key, name)
        if named:
            hits.append((r, axis))
    why = 'words' if said is None else 'unread' if not hits else None
    held, unset = False, False
    for r, axis in ([] if why else hits):
        have    = c_value(r.arg, r.defines, axis, r.var)
        kind    = 'string' if r.getter == 'str' else r.getter
        verdict = agree(p['type'], said, have, kind)
        unset  |= have is not None and verdict is None
        if verdict is not None:
            held = True
            cnt['calls'] += 1
            rows.append(Row('agrees' if verdict else 'DIFFERS', tool, name, default,
                            r.where, r.call, have))
    if why is None and not held:
        why = 'unset' if unset else 'derived'
    cnt[why or 'pairs'] += 1
    if why:
        ## a literal no getter names is a value the source does not show
        loud = 'UNREAD' if why == 'unread' and said != () else why
        rows.append(Row(loud, tool, name, default, '', '', None))


def problems(root):
    '''
    Every pair of the tree at root whose two defaults differ.

    Args:
        root (Path): the tree

    Returns:
        tuple: (one sentence per failure, every Row, the counts)
    '''
    root = Path(root)
    lib  = library(root)
    rows, cnt = [], collections.Counter()
    for toml in sorted(root.glob('tools/*/tool.toml')):
        got = tool_reads(toml.parent, root, lib)
        if got is None:
            continue
        own, called = got
        cnt['tools'] += 1
        cnt['loose'] += sum(1 for r in own if r.key is None)
        for p in _params(toml):
            pair(toml.parent.name, p, own + called, rows, cnt)
    out = [f'{r.where}: {r.call} computes with {r.name}={shown(r.have)} when {r.name}= '
           f'is left out, and tools/{r.tool}/tool.toml says default = "{r.default}"; '
           f'make the two one value' for r in rows if r.verdict == 'DIFFERS']
    out += [f'tools/{r.tool}/tool.toml says default = "{r.default}" for {r.name}=, and no '
            f'getter of the tool reads {r.name}=; read it with that default, or drop the '
            f'default the source does not show' for r in rows if r.verdict == 'UNREAD']
    return out, rows, cnt


## ---- the self-test: a small tree with each kind of difference -------

_LIB  = '''int lib_window(const gb_args *a, int ax)
{
    char jkey[16];

    snprintf(jkey, sizeof jkey, "j%d", ax);
    return gbcli_int(a, jkey, 1);
}
'''
_PAGE = '''name = "aa"
[[param]]
name = "n"
type = "int"
default = "3"
[[param]]
name = "scale"
type = "float"
default = "1.5"
[[param]]
name = "mode"
type = "enum"
choices = ["fast", "slow"]
default = "fast"
[[param]]
name = "taper"
type = "string"
default = "none"
[[param]]
name = "flo"
type = "float"
default = "none"
[[param]]
name = "flag"
type = "bool"
default = "y"
[[param]]
name = "rate"
type = "float"
default = "2"
[[param]]
name = "rscale"
type = "float"
default = "1"
[[param]]
name = "dscale"
type = "float"
default = "1"
[[param]]
name = "nout"
type = "int"
default = "the input's n1"
[[param]]
name = "lag"
type = "int"
default = "0"
'''
_FAMILY = ''.join(f'[[param]]\nname = "d{i}"\ntype = "float"\ndefault = "{d}"\n'
                  f'[[param]]\nname = "j{i}"\ntype = "int"\ndefault = "1"\n'
                  for i, d in ((1, '0.004'), (2, '0.1')))
_MAIN = '''#define RATE 2.0

int gb_tool_aa(int argc, char **argv)
{
    gb_args a;
    char    dkey[16];
    int     ax, lag = 0;

    gbcli_parse(&a, gb_tool_find("aa"), argc, argv, &e);
    n     = gbcli_int(&a, "n", 3);
    scale = gbcli_float(&a, "scale", 1.5);
    mode  = gbcli_str(&a, "mode", "fast");
    taper = gbcli_str(&a, "taper", NULL);
    flo   = gbcli_float(&a, "flo", 0.0);
    flag  = gbcli_bool(&a, "flag", 1);
    rate  = gbcli_float(&a, "rate", RATE);
    ds    = gbcli_float(&a, "dscale", gbcli_float(&a, "rscale", 1.0));
    nout  = gbcli_int(&a, "nout", n - 1);
    text  = gbcli_str(&a, "n", "");
    if (gbcli_has(&a, "lag")) lag = gbcli_int(&a, "lag", 0);
    for (ax = 1; ax <= 2; ax++) {
        snprintf(dkey, sizeof dkey, "d%d", ax);
        d[ax] = gbcli_float(&a, dkey, ax == 1 ? 0.004 : 0.1);
        lib_window(&a, ax);
    }
    return 0;
}
'''
_SHIM = 'int gb_tool_pp(int argc, char **argv)\n{\n    return gbcli_python_tool("pp", "passive.pp", 0, argc, argv);\n}\n'


def _tree(tmp, **over):
    '''a tree that passes, with the files of `over` replaced.'''
    files = {
        'src/cli/lib.c':          _LIB,
        'tools/aa/tool.toml':     _PAGE + _FAMILY,
        'tools/aa/main.c':        _MAIN,
        'tools/pp/tool.toml':     'name = "pp"\n[[param]]\nname = "n"\ntype = "int"\ndefault = "7"\n',
        'tools/pp/main.c':        _SHIM,
    }
    files.update(over)
    root = Path(tempfile.mkdtemp(prefix='check-defaults-', dir=tmp))
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


def self_test():
    '''
    Each kind of difference planted in a copy of a small tree that
    passes, and each caught; the forms the gate skips pass.

    Returns:
        int: 0 when every case holds, 1 otherwise
    '''
    tmp = tempfile.mkdtemp(prefix='check-defaults-')

    def main_with(old, new):
        '''the tool's main.c with one text replaced, which must be there.'''
        if old not in _MAIN:
            raise ValueError(f'the self-test tool has no {old!r}')
        return {'tools/aa/main.c': _MAIN.replace(old, new)}

    cases = [
        ('a tree whose defaults agree, and a python-backed tool it leaves to check_seam',
         {}, 0),
        ('an int the page says 3 and the getter reads with 4',
         main_with('"n", 3)', '"n", 4)'), 1),
        ('an octal literal, 011 being 9', main_with('"n", 3)', '"n", 011)'), 1),
        ('a hexadecimal literal of the page\'s value',
         main_with('"n", 3)', '"n", 0x3)'), 0),
        ('a float of another value', main_with('1.5)', '2.5)'), 1),
        ('an enum of another choice', main_with('"fast")', '"slow")'), 1),
        ('a string the page says none and the getter gives a value',
         main_with('"taper", NULL)', '"taper", "hann")'), 1),
        ('a bool the page says y and the getter reads with 0',
         main_with('"flag", 1)', '"flag", 0)'), 1),
        ('a #define of another value', main_with('RATE 2.0', 'RATE 2.5'), 1),
        ('a getter whose default is another getter of another value',
         main_with('"rscale", 1.0)', '"rscale", 2.0)'), 2),
        ('a family whose ternary gives axis 2 another value',
         main_with(': 0.1)', ': 0.2)'), 1),
        ('a dead default under gbcli_has of another value',
         main_with('"lag", 0)', '"lag", 1)'), 1),
        ('a src/cli function the tool calls, reading a family of another value',
         {'src/cli/lib.c': _LIB.replace('jkey, 1)', 'jkey, 2)')}, 2),
        ('a page whose default moved and a source that did not',
         {'tools/aa/tool.toml': (_PAGE + _FAMILY).replace('"3"', '"7"')}, 1),
        ('a derived default, a default in words and the text of a number',
         main_with('"n", 3)', '"n", argc)'), 0),
        ('a getter with no default where the page has one',
         main_with('"mode", "fast")', '"mode", NULL)'), 0),
        ('a bool the page says y and the getter reads with false',
         main_with('"flag", 1)', '"flag", false)'), 1),
        ('a bool the page says y and the getter reads with true',
         main_with('"flag", 1)', '"flag", true)'), 0),
        ('a bool the page spells FALSE and the getter reads with 1',
         {'tools/aa/tool.toml': (_PAGE + _FAMILY).replace('default = "y"', 'default = "FALSE"')}, 1),
        ('a float the page says none and the getter reads with 5',
         main_with('"flo", 0.0)', '"flo", 5.0)'), 1),
        ('a literal default the page declares and no getter reads',
         {'tools/aa/tool.toml': _PAGE + _FAMILY + '[[param]]\nname = "gap"\ntype = "int"\ndefault = "2"\n'}, 1),
        ('a float the page says 1.5 and the getter reads with (int)1.5, which is 1',
         main_with('"scale", 1.5)', '"scale", (int)1.5)'), 1),
        ('an int the page says 3 and the getter reads with (int)3.9, which is 3',
         main_with('"n", 3)', '"n", (int)3.9)'), 0),
        ('an int the page says 0 and the getter reads with (long)(-0.5), which is 0',
         main_with('"lag", 0)', '"lag", (long)(-0.5))'), 0),
        ('a float read with (double)1.5, a cast that keeps the value',
         main_with('"scale", 1.5)', '"scale", (double)1.5)'), 0),
        ('a none the page declares and no getter reads, the word for unset',
         {'tools/aa/tool.toml': _PAGE + _FAMILY + '[[param]]\nname = "gap"\ntype = "int"\ndefault = "none"\n'}, 0),
    ]
    bad = 0
    for what, over, want in cases:
        got = problems(_tree(tmp, **over))[0]
        if len(got) != want:
            bad += 1
            print(f'self-test failed: {what}: {len(got)} problems, expected {want}: {got}',
                  file=sys.stderr)
    shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        return 1
    print(f'ok: self-test: {len(cases)} cases, each difference caught and each form '
          f'skipped passed.')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--root', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--all', action='store_true', help='print every pair')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    out, rows, cnt = problems(args.root)
    if args.all:
        for r in rows:
            print(f'{r.verdict:8s} {r.tool:12s} {r.name:10s} "{r.default}"'
                  + (f'  {r.where}: {r.call}' if r.where else ''))
    for line in out:
        print(f'FAIL {line}')
    if out:
        print(f'{len(out)} problem(s): scripts/check_defaults.py says what the rule is',
              file=sys.stderr)
        return 1
    skip = cnt['words'] + cnt['unset'] + cnt['derived'] + cnt['unread']
    print(f'ok: {cnt["pairs"]} declared defaults of {cnt["tools"]} C tools agree with the '
          f'{cnt["calls"]} getters that read them; {skip} skipped and kept by hand: '
          f'{cnt["words"]} in words or none, {cnt["unset"]} unset on one side, '
          f'{cnt["derived"]} the source derives, {cnt["unread"]} no getter names; '
          f'{cnt["loose"]} getter calls have a key this gate cannot name.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
