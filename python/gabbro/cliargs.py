# the argument grammar the C front end validates, bound in python.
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
the argument grammar the C front end validates, bound in python.

The launcher (src/cli/gbcli.c) accepts key=value, --key value,
--key=value, -i and -o, refuses an unknown name against the
registry, and then execs a python tool with the original argv. Each
python tool binds the same grammar here, once, so a form --help
advertises cannot fail with a sentence about file counts (the
2026-09-26 review, U13), and stamps its history line with the same
skip list as the C tools, so the same computation writes the same
header bytes by either implementation (U20). Standard library only:
the flow engine's rule (ADR 0008) holds for anything a tool imports
before numpy.

The C front end's same-file rule is bound here too (gbcli_output in
src/cli/gbcli.c): parse_args refuses a destination that is also an
input, in the C tools' sentence, before a tool opens anything. A
python tool used to read its input whole and write over it at exit
0, where every C tool refused. Bound here, the rule holds for
gb<tool>, gb <tool> and python -m alike. A tool hands parse_args its
name, and the files its parameters name are held to the rule by the
table generated from the tool.toml files (fileparams.py; the file
key of a [[param]], issue #306): a file a parameter reads is an
input, and a file a parameter writes is held to the rule the C tools
have for theirs (gbcli_output_named), it may be no input and not the
output.

    from gabbro import cliargs
    opt, pos = cliargs.parse_args(argv, bools={'fill'}, fail=fail,
                                  doc=__doc__, tool=PROG)
    line     = cliargs.stamp('wiggle', opt, files)

Run as a module, a tool has no manual page of its own, so --help
and -h print the module's docstring and exit (review 2026-10-10,
P15); the launcher renders the manual for `gb <tool> --help`.

A python-backed tool is a function first (ADR 0046, the amendment of
2026-12-01): run() does the work on typed arguments and main(argv) is
the command line over it. Two things here serve that split. What a
tool used to print on stderr, its function reports on notes(prog), a
standard logger, and main wraps its call in notes_on_stderr(prog), so
the command line prints the same lines and a python caller hears
nothing it did not ask for. stamp_call() writes the history line of a
call made from python, in the form stamp() writes for a command line.
'''
import contextlib
import os
import re
import stat
import string
import sys

## the options every tool honours (gabbro-tool-1.md); the bools among
## them never take the next token.
UNIVERSAL_BOOLS = {'pack', 'verbose'}
UNIVERSAL       = UNIVERSAL_BOOLS | {'input', 'output', 'out', 'binary'}

## what the C stamp leaves out of the history line (gbcli.c): none of
## these is a parameter of the computation.
STAMP_SKIP = {'input', 'output', 'out', 'pack', 'binary'}

## the names by which the grammar itself routes a file. a tool's own
## parameter of one of these names (grey's out=, the picture) is the
## destination output_clash resolves, and no side output.
ROUTES = ('input', 'output', 'out')

_KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def _is_long(tok):
    '''--name, as the C front end has it: a bare -- is a value.'''
    return tok.startswith('--') and len(tok) > 2


def _fail(msg):
    raise ValueError(msg)


_SWAP  = str.maketrans(string.ascii_letters, string.ascii_uppercase + string.ascii_lowercase)
_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def _folds_by(d, name):
    '''whether the entry name of the directory d is found by its name
    with the case of its ASCII letters swapped, as one file: True,
    False, or None when it cannot tell (folds_by of gbcli.c).'''
    swap = name.translate(_SWAP)
    if swap == name:
        return None
    try:
        a = os.lstat(os.path.join(d, name))
    except (OSError, ValueError):
        return None
    try:
        b = os.lstat(os.path.join(d, swap))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return None
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def _folds_case(d):
    '''whether the directory d looks names up without regard to case
    (folds_case of gbcli.c, in the same order): asked of the first of
    its entries whose name has an ASCII letter, and when none has, of
    d by its own name in its parent. nothing is written to find out,
    and False when nothing tells.'''
    try:
        with os.scandir(d) as it:
            for k, e in enumerate(it):
                if k >= 256:
                    break
                f = _folds_by(d, e.name)
                if f is not None:
                    return f
    except (OSError, ValueError):
        pass
    try:
        head, tail = os.path.split(os.path.realpath(d, strict=True))
    except (OSError, ValueError):
        return False
    return bool(tail) and _folds_by(head, tail) is True


def _same_file(x, y):
    '''the same file, as same_file of gbcli.c has it: by name, after
    resolving links, or as one regular file by device and inode (a
    hard link, or a name the file system finds without regard to
    case). two names of which no file is there yet are one file when
    they are one name in one directory, or names alike but for the
    case of their ASCII letters in a directory that does not tell
    case apart (macOS's own disks). a file that is not there is no
    clash with one that is.'''
    if x == y:
        return True
    try:
        rx, ry = os.path.realpath(x, strict=True), os.path.realpath(y, strict=True)
    except (OSError, ValueError):
        pass
    else:
        if rx == ry:
            return True
        try:
            a, b = os.stat(rx), os.stat(ry)
        except (OSError, ValueError):
            return False
        return (stat.S_ISREG(a.st_mode) and stat.S_ISREG(b.st_mode)
                and (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino))
    if os.path.lexists(x) or os.path.lexists(y):
        return False
    dx, bx = os.path.split(x)
    dy, by = os.path.split(y)
    if not bx or bx.translate(_LOWER) != by.translate(_LOWER):
        return False
    try:
        a, b = os.stat(dx or '.'), os.stat(dy or '.')
    except (OSError, ValueError):
        return False
    if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
        return False
    return bx == by or _folds_case(dx or '.')


def _same_as_stdin(path):
    '''the file on standard input, by device and inode, when stdin is
    a file at all: `tool out=x.rsf < x.rsf` names the input nowhere
    the positionals can see (same_as_stdin of gbcli.c).'''
    try:
        si = os.fstat(0)
        sp = os.stat(path)
    except (OSError, ValueError):
        return False
    return (stat.S_ISREG(si.st_mode)
            and (sp.st_dev, sp.st_ino) == (si.st_dev, si.st_ino))


def _same_as_stdout(path):
    '''the file standard output is redirected to, by device and inode,
    when stdout is a file at all: the shell makes it before the tool
    starts, so `tool qout=s.rsf > s.rsf` names one file twice (issue
    #610, same_as_stdout of gbcli.c).'''
    try:
        so = os.fstat(1)
        sp = os.stat(path)
    except (OSError, ValueError):
        return False
    return (stat.S_ISREG(so.st_mode)
            and (sp.st_dev, sp.st_ino) == (so.st_dev, so.st_ino))


def file_params(tool):
    '''the parameters of a tool that name a file, by the table
    generated from the tool.toml files (fileparams.py): the file key
    of each [[param]], as the C front end reads it from the registry.

    Args:
        tool: the tool's name, or None

    Returns:
        (reads, writes, lone): the parameters that name a file the
        tool reads, those that name one it writes, and whether the
        tool reads no file by position, so that one positional alone
        is its output; two empty tuples and False for a tool the
        table does not hold
    '''
    if tool is None:
        return (), (), False
    from .fileparams import FILE_PARAMS, NO_INPUT
    files = FILE_PARAMS.get(tool, {})
    return (tuple(k for k, v in files.items() if v == 'in' and k not in ROUTES),
            tuple(k for k, v in files.items() if v == 'out' and k not in ROUTES),
            tool in NO_INPUT)


def output_clash(opt, pos, reads=(), lone=False):
    '''the destination of a call that is also one of its inputs, or
    None: the C front end's rule (gbcli_output) under the python
    tools' reading of a command line. the destination is output= or
    out=, or the last positional when two or more files are named;
    the inputs are input= and the other positionals, the file on
    standard input, and the file each parameter of reads names (recs=,
    coord=). a - is the standard output and clashes with nothing.

    Args:
        opt:   the options parse_args bound
        pos:   the positionals parse_args kept
        reads: the tool's parameters that name a file it reads
        lone:  the tool reads no file by position (datavec), so one
               positional alone is its output, which no parameter's
               file may be

    Returns:
        the destination as the call spelled it, or None
    '''
    files = ([opt['input']] if opt.get('input') else []) + list(pos)
    dsts  = [opt[k] for k in ('output', 'out') if opt.get(k)]
    if not dsts and len(files) > 1:
        dsts = [files.pop()]
    named = [opt[k] for k in reads if opt.get(k)]
    for dst in dsts:
        if dst == '-':
            continue
        if any(_same_file(f, dst) for f in files + named) or _same_as_stdin(dst):
            return dst
    if lone and not dsts and len(pos) == 1 and not opt.get('input') and pos[0] != '-':
        if any(_same_file(f, pos[0]) for f in named):
            return pos[0]
    return None


def side_clash(opt, pos, outputs, reads=()):
    '''the first side output of a call that is also one of its inputs
    or its output, or None: the C front end's rule for an output a
    parameter names (gbcli_output_named). the file may be no
    positional (the inputs and the primary output alike), not input=,
    output= or out=, not the file on standard input or, when the
    primary output goes there, the one standard output is redirected
    to, and not the file a parameter of
    reads names, and not the file of a side output
    before it in outputs: two side outputs that name one file could
    never both be given, and the second written won at exit 0
    (`qout=x.rsf tierout=x.rsf`). a - is no file and clashes with
    nothing. `hypoloc picks.rsf hypo.rsf
    residout=picks.rsf` ran at exit 0 and left the residuals where
    the picks were (found with issue #282).

    Args:
        opt:     the options parse_args bound
        pos:     the positionals parse_args kept
        outputs: the tool's parameters that name a side output
        reads:   the tool's parameters that name a file it reads

    Returns:
        (the parameter, its value as the call spelled it), or None
    '''
    files  = [opt[k] for k in ROUTES if opt.get(k)] + list(pos)
    files += [opt[k] for k in reads if opt.get(k)]
    ## standard output carries the primary output only when no file
    ## takes it (stdout_carries_output of gbcli.c)
    given = ([opt['input']] if opt.get('input') else []) + list(pos)
    prim  = next((opt[k] for k in ('output', 'out') if opt.get(k)), None)
    if prim is None and len(given) > 1:
        prim = given[-1]
    to_stdout = prim is None or prim == '-'
    for key in outputs:
        dst = opt.get(key)
        if not dst or dst == '-':
            continue
        if (any(_same_file(f, dst) for f in files) or _same_as_stdin(dst)
                or (to_stdout and _same_as_stdout(dst))):
            return key, dst
        files.append(dst)
    return None


def parse_args(argv, bools=(), known=None, fail=_fail, doc=None, outputs=(),
               tool=None):
    '''(options dict, positionals) from argv under the C grammar.

    Args:
        argv:  the tool's arguments, the program name already gone
        bools: the tool's bool parameter names; a bool never takes
               the next token, any other --key takes it unless it is
               itself a long option
        known: the tool's other parameter names, when an unknown
               --key should be refused here (the C front end refuses
               it first for a launched tool); None binds anything
        fail:  called with the message on a refusal: a malformed
               option, or a destination that is also an input
               (output_clash), which no tool may write over
        doc:   the text --help and -h print before exiting 0, as the
               C front end accepts them; None refuses them like any
               unknown option
        outputs: parameters that name a side output, for a tool the
               generated table does not hold (one of another tree);
               the file of each is held to side_clash
        tool:  the tool's name: the files its parameters name are
               held to the same-file rule by the generated table
               (file_params), those it reads as inputs and those it
               writes as side outputs

    Returns:
        opt: name to value, the last binding winning; a bare --key
             binds 'y'; -i and -o bind input and output
        pos: every other token, in order
    '''
    bools = set(bools) | UNIVERSAL_BOOLS
    opt, pos = {}, []
    k = 0
    while k < len(argv):
        tok = argv[k]
        if doc is not None and tok in ('--help', '-h'):
            print(doc.strip())
            raise SystemExit(0)
        if tok in ('-i', '-o'):
            key = 'input' if tok == '-i' else 'output'
            if k + 1 >= len(argv):
                fail(f'{tok} needs a value')
            k += 1
            opt[key] = argv[k]
        elif _is_long(tok):
            name, eq, val = tok[2:].partition('=')
            if (known is not None and name not in known
                    and name not in bools and name not in UNIVERSAL):
                fail(f'unknown option --{name}')
            if eq:
                opt[name] = val
            elif (name not in bools and k + 1 < len(argv)
                    and not _is_long(argv[k + 1])):
                k += 1
                opt[name] = argv[k]
            else:
                opt[name] = 'y'
        else:
            m = _KEY.match(tok)
            if m and m.end() < len(tok) and tok[m.end()] == '=':
                opt[tok[:m.end()]] = tok[m.end() + 1:]
            else:
                pos.append(tok)
        k += 1
    ## a tool cannot read and overwrite one file: the C tools' rule and
    ## their sentence, here before a python tool opens anything
    reads, writes, lone = file_params(tool)
    dst = output_clash(opt, pos, reads, lone)
    if dst is not None:
        fail(f"output '{dst}' is also an input; a tool cannot read and "
             f"overwrite one file. write to another name, then mv")
    side = side_clash(opt, pos, writes + tuple(k for k in outputs if k not in writes), reads)
    if side is not None:
        fail(f"{side[0]}='{side[1]}' is also an input or the output; a tool "
             f"cannot read and overwrite one file, or write one file twice. "
             f"write to another name, then mv")
    return opt, pos


def stamp(prog, opt, inputs):
    '''the history line the C tools write (rsf-v1.md, the gabbro
    history line): the tool, its version, every parameter as name:value
    with any = turned to : and any newline or tab a space, then the
    inputs after a <. The universal options and the output are left
    out, as the C stamp leaves them out. the version is the launcher's,
    or the package's when the tool runs without it.'''
    from . import __version__
    ver = os.environ.get('GB_TOOL_VERSION', __version__)
    parts = [f'# {prog} {ver}']
    for name, val in opt.items():
        if name in STAMP_SKIP:
            continue
        tok = f'{name}:{val}'.replace('=', ':')
        parts.append(tok.replace('\n', ' ').replace('\t', ' '))
    if inputs:
        parts.append('<')
        parts += [str(p) for p in inputs]
    return ' '.join(parts)


def notes(prog):
    '''the logger a tool's function reports on: the lines its
    command line prints on stderr beside the result (a count, a
    caution). a python caller attaches a handler to gabbro.tool.<prog>,
    or to gabbro.tool for every tool, to hear them.'''
    import logging
    return logging.getLogger(f'{__package__}.tool.{prog}')


@contextlib.contextmanager
def notes_on_stderr(prog):
    '''within the block, what the tool's function reports is printed
    on stderr as "<prog>: <line>", the lines the command line always
    printed. main(argv) wraps its call of run() in this.'''
    import logging

    class _Lines(logging.Handler):
        def emit(self, record):
            print(f'{prog}: {record.getMessage()}', file=sys.stderr)

    log   = notes(prog)
    lines = _Lines(level=logging.INFO)
    was   = (log.level, log.propagate)
    log.addHandler(lines)
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        yield log
    finally:
        log.removeHandler(lines)
        log.setLevel(was[0])
        log.propagate = was[1]


def spell(val):
    '''a typed value as a command line spells it: a bool as y or n,
    a sequence joined by commas, a float by its shortest digits with
    an integral one bare, anything else by str().'''
    if isinstance(val, bool):
        return 'y' if val else 'n'
    if isinstance(val, (list, tuple)):
        return ','.join(spell(v) for v in val)
    if isinstance(val, float):
        f = float(val)
        if f == f and abs(f) < 1e16 and f == int(f):
            return str(int(f))
        return repr(f)
    return str(val)


def stamp_call(prog, values, inputs=()):
    '''the history line of a tool called as a function: stamp() over
    the typed arguments that were given (None is not given), in the
    order of the mapping. an input is named by its path, a store by
    the path it was read from, and one held in memory as (memory).'''
    opt = {k: spell(v) for k, v in values.items() if v is not None}
    return stamp(prog, opt, [name_of(i) for i in inputs])


def os_line(exc):
    '''an OSError as the sentence a tool prints after its name: the
    file and the reason (issue #395). a missing file, a folder and a
    file we may not read are said in words, anything else as the
    system names it.'''
    if isinstance(exc, FileNotFoundError):
        why = 'no such file'
    elif isinstance(exc, IsADirectoryError):
        why = 'is a folder'
    elif isinstance(exc, PermissionError):
        why = 'permission denied'
    else:
        why = exc.strerror or str(exc)
    return f'{exc.filename}: {why}' if exc.filename is not None else why


def name_of(src):
    '''how a stamp names an input or a file-valued argument.'''
    if isinstance(src, (str, os.PathLike)):
        return str(src)
    path = getattr(src, 'path', None)
    return str(path) if path is not None else '(memory)'
