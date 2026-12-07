#!/usr/bin/env python3
# codegen: the tool.toml files are the single source of truth.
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
codegen: the tool.toml files are the single source of truth.

PLAN.md sect. 5.1. Each tool declares its interface once, in
tools/<name>/tool.toml, and everything that used to repeat it is
generated: the parameter tables and registry (src/cli/tools.c), the
per-tool prototypes (src/cli/tools_decl.h), and the tool list for
both build systems (src/cli/tools.mk, src/cli/tools.cmake), the
python table of the parameters that name a file, and the
site's reference pages (docs/tools/*.md, the tool index
docs/tools/tools.json, and the C api page docs/api/c.md, which is
drawn from libgb's public headers rather than a tool.toml). The
universal options live in src/cli/universal.toml.

The generated files are committed, so the build stays what it claims
to be, a c99 compiler and make and nothing else; python is needed
only to change a tool's interface. `--check` regenerates into memory
and fails if any committed file differs, which is the ci gate that
makes editing a generated file by hand a failed build instead of a
silent fork.

    scripts/codegen.py              regenerate in place
    scripts/codegen.py --check      verify committed files are current
    scripts/codegen.py --root DIR   regenerate a sibling tree (ADR
                                    0014), its headers dated from its
                                    own git history, the whole of it (a
                                    shallow checkout, or a tree that is
                                    not the top of a checkout of its
                                    own, keeps the months its headers
                                    state); with --check, verify it
    scripts/codegen.py --root DIR --institution TEXT --holder NAME
                       --license SPDX
                                    a tree of someone else's: its
                                    generated headers state these and
                                    not the project's (issue #308), on
                                    every run and under --check; an
                                    institution of '' is none. unset,
                                    each is the project's, as the
                                    siblings need. with a holder or a
                                    license of its own, the registry
                                    says after its header which part
                                    of it is the project's, under the
                                    project's license
    scripts/codegen.py --self-test  --check in a copy that is no git
                                    checkout, as a source tarball is;
                                    the refusals a tool.toml earns by
                                    name, a description too long for
                                    one c string among them; one pass
                                    idempotent in a clone; a sibling
                                    under --root dated
                                    from its own history, and its
                                    shallow clone and copy with no .git
                                    keeping the months they state; a
                                    tree under --root that states an
                                    institution, a holder and a license
                                    of its own, or no institution, and
                                    whose registry says which part of
                                    it is the project's

Tools are emitted in alphabetical order, and every list this script
writes agrees by construction; scripts/check_build_lists.py keeps
holding the result to the hand-maintained source lists around it.
'''
import argparse
import datetime
import json
import keyword
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

import gbheader as H

repo_root = Path(__file__).resolve().parent.parent

with open(Path(__file__).resolve().parent.parent / 'meta/project.toml',
          'rb') as _fp:
    _project   = tomllib.load(_fp)['project']
    CLI_PREFIX = _project['cli_prefix']
    PKG_NAME   = _project['name']

## the optional extras of the python package, {module: extra}, so an
## example that needs a module names the extra that brings it
with open(repo_root / 'pyproject.toml', 'rb') as _fp:
    EXTRAS = {re.match(r'[A-Za-z0-9_.-]+', req).group(0).lower(): extra
              for extra, reqs in tomllib.load(_fp)['project']
              .get('optional-dependencies', {}).items() for req in reqs}

NOTICE = ('generated by scripts/codegen.py from the tool.toml files.\n'
          ' * do not edit; change a tool.toml and regenerate.')
## the same two lines as the header module renders them, after the
## Provenance line of every generated file.
GENERATED_NOTE = ('generated by scripts/codegen.py from the tool.toml files.',
                  'do not edit; change a tool.toml and regenerate.')
## what of a registry is the project's own, whichever tree it is
## written for: the lines that begin the second notice of a tree with
## a holder or a license of its own (H.core_notice, ruled 2026-12-06)
CORE_PART = ("the universal options and the code around the tools' tables (the",
             'layout of the registry, gb_tool_find and gb_param_find) are from',
             f'{PKG_NAME}, written into every registry by its scripts/codegen.py,',
             f"and are under {PKG_NAME}'s license whatever the lines above state:")

TYPES = {'int', 'float', 'string', 'bool', 'enum'}

## the keys each table may carry. anything else is refused by name: a
## misspelling (defualt = used to drop a default with only a STALE as
## the signal) or a key in the wrong table, references inside [device]
## or a [[param]] above all, which the registry never saw and the
## manual never printed (the 2026-10-10 review, T4 and C1).
KEYS = {
    'the file':    {'name', 'summary', 'usage', 'description', 'input',
                    'example', 'param', 'references', 'open_params', 'device'},
    '[[param]]':   {'name', 'type', 'default', 'doc', 'alias', 'choices',
                    'file'},
    '[[input]]':   {'name', 'count', 'format', 'doc'},
    '[[example]]': {'title', 'cmd', 'expect', 'refuses', 'needs'},
    '[device]':    {'kinds'},
}


def fail(msg):
    print(f'codegen: {msg}', file=sys.stderr)
    sys.exit(1)


## a name the cli grammar can bind (gbcli.c); a default is a string,
## either prose describing what is derived ("the input's n1") or a
## literal that must parse as the parameter's type.
NAME_RE  = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
INT_RE   = re.compile(r'[+-]?[0-9]+')
NUM_RE   = re.compile(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
BOOLS    = {'y', 'n', 'yes', 'no', 'true', 'false', '1', '0'}


def check_keys(table, kind, where):
    '''refuse any key a table of this kind does not carry.

    Args:
        table : the toml table, a dict
        kind  : a key of KEYS, named as the toml spells the table
        where : the file, for the message

    Returns:
        None; a stray key ends the run naming the file, the table,
        and the key
    '''
    if not isinstance(table, dict):
        fail(f'{where}: {kind} is not a table')
    for key in sorted(set(table) - KEYS[kind]):
        if key == 'references':
            fail(f'{where}: references is inside {kind}; it belongs at '
                 f'the top of the file, beside description, where the '
                 f'registry and the manual read it')
        fail(f'{where}: {kind} carries an unknown key {key!r} (one of '
             f'{sorted(KEYS[kind])})')


def read_toml(path, where):
    '''the file parsed, or a refusal naming it instead of a traceback.'''
    try:
        with open(path, 'rb') as fp:
            return tomllib.load(fp)
    except tomllib.TOMLDecodeError as exc:
        fail(f'{where}: not valid toml: {exc}')


def default_ok(ptype, default):
    '''does a default parse as its type? prose (anything that is not
    number-shaped) documents a derived default and is not parsed.'''
    if ptype == 'bool':
        return default in BOOLS
    if ptype == 'int':
        return bool(INT_RE.fullmatch(default)) or not NUM_RE.fullmatch(default)
    if ptype == 'float':
        if NUM_RE.fullmatch(default):
            return True
        try:
            float(default)
            return False                # a spelling float() takes but the cli does not
        except ValueError:
            return True                 # prose
    return True


## what the file key of a [[param]] may say: the parameter names a
## file the tool reads, or one it writes (docs/specs, issue #306). the
## command line holds each to the same-file rule by it.
FILE_KINDS = ('in', 'out')


def load_params(table, where, choices=None, files=None):
    '''the (name, type, default, doc) rows of a [[param]] table. an
    enum's choices, when declared, land in the choices dict by name,
    and the file key of a parameter that names a file in the files
    dict.

    Args:
        table   (dict): the parsed tool.toml
        where   (Path): the file, for messages
        choices (dict): filled with name -> list of values, or None
        files   (dict): filled with name -> 'in' or 'out', or None

    Returns:
        list: one 4-tuple per param, in declaration order
    '''
    out  = []
    seen = set()
    if choices is None:
        choices = {}
    if files is None:
        files = {}
    for p in table.get('param', []):
        check_keys(p, '[[param]]', where)
        for key in ('name', 'alias' if 'alias' in p else 'type', 'doc'):
            if key not in p:
                fail(f'{where}: a param lacks {key!r}')
        name = p['name']
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            fail(f'{where}: param name {name!r} is not one the cli can '
                 f'bind ([A-Za-z_][A-Za-z0-9_]*)')
        if name in seen:
            fail(f'{where}: param {name!r} is declared twice')
        seen.add(name)
        ## an alias is another name for a param declared beside it: no
        ## type or default of its own, the target's name in the
        ## default slot, and the cli binds the two as one key.
        if 'alias' in p:
            if 'type' in p or 'default' in p:
                fail(f'{where}: alias {name!r} takes its type and default '
                     f'from {p["alias"]!r}; declare neither')
            if 'file' in p:
                fail(f'{where}: alias {name!r} names the file {p["alias"]!r} '
                     f'names; write file = on {p["alias"]!r} alone')
            out.append((name, 'alias', p['alias'], p['doc']))
            continue
        if p['type'] not in TYPES:
            fail(f"{where}: param {name!r} has unknown type "
                 f"{p['type']!r} (one of {sorted(TYPES)})")
        default = p.get('default')
        if p['type'] == 'bool' and default is None:
            fail(f"{where}: bool param {name!r} needs a default")
        if default is not None:
            if not isinstance(default, str):
                fail(f'{where}: param {name!r} default {default!r} is a toml '
                     f'{type(default).__name__}; write it as a string')
            if not default_ok(p['type'], default):
                fail(f"{where}: param {name!r} default {default!r} does not "
                     f"parse as {p['type']}")
        ## an enum names its values: a list of distinct strings the
        ## cli holds the value to at parse time (the 2026-10-10 review,
        ## T6). a default outside the list is the word none alone, the
        ## tree's spelling of "unset, and the tool says what it needs".
        if 'choices' in p:
            ch = p['choices']
            if p['type'] != 'enum':
                fail(f"{where}: param {name!r} has choices but is a "
                     f"{p['type']}, not an enum")
            if (not isinstance(ch, list) or not ch or
                    not all(isinstance(c, str) and c for c in ch)):
                fail(f'{where}: param {name!r} choices must be a non-empty '
                     f'list of strings')
            if len(set(ch)) != len(ch):
                fail(f'{where}: param {name!r} lists a choice twice')
            if default is not None and default not in ch and default != 'none':
                fail(f'{where}: param {name!r} default {default!r} is not '
                     f'one of its choices')
            choices[name] = ch
        ## a parameter that names a file says so, and whether the tool
        ## reads it or writes it: the value is a path, so the type is
        ## string (issue #306).
        if 'file' in p:
            if p['file'] not in FILE_KINDS:
                fail(f'{where}: param {name!r} has file = {p["file"]!r}; '
                     f'write file = "in" for a file the tool reads or '
                     f'file = "out" for one it writes')
            if p['type'] != 'string':
                fail(f"{where}: param {name!r} has file = {p['file']!r} "
                     f"and the type {p['type']}; a parameter that names "
                     f'a file is a string')
            files[name] = p['file']
        out.append((name, p['type'], default, p['doc']))
    kinds = {q[0]: q[1] for q in out}
    for name, ptype, target, _ in out:
        if ptype == 'alias' and kinds.get(target) in (None, 'alias'):
            fail(f'{where}: alias {name!r} names {target!r}, which is not '
                 f'a param declared beside it')
    return out


def kind_of(params, p):
    '''the type a param takes: its own, or its target's for an alias.'''
    if p[1] != 'alias':
        return p[1]
    return next(q[1] for q in params if q[0] == p[2])


## a tool may never take the name of a gb subcommand: the launcher
## dispatches verbs before tool lookup, so the collision would shadow
## the tool silently. ADR 0010 reserves the flow verbs alongside the
## discovery verbs that predate it; ADR 0012 adds the cluster's
## reporting verbs; lineage and orphans joined the launcher later,
## and repro after them (ADR 0021).
## this is the one list: src/cli/main.c's flow_verbs table is held
## to FLOW_VERBS by check_verbs, and the completion's verb list comes
## from RESERVED, so a verb added in one place fails the build until
## it is in the other.
FLOW_VERBS      = ('plan', 'why', 'run', 'clean', 'status', 'cancel',
                   'resources', 'lineage', 'orphans', 'repro')
DISCOVERY_VERBS = ('list', 'doc', 'find')
RESERVED        = set(FLOW_VERBS) | set(DISCOVERY_VERBS)


def check_verbs(root):
    '''main.c dispatches exactly the verbs codegen reserves.'''
    text = (root / 'src/cli/main.c').read_text()
    m = re.search(r'flow_verbs\[\]\s*=\s*\{([^}]*)\}', text)
    if m is None:
        fail('src/cli/main.c: no flow_verbs[] table to hold to FLOW_VERBS')
    c_verbs = set(re.findall(r'"([^"]+)"', m.group(1)))
    if c_verbs != set(FLOW_VERBS):
        fail(f'src/cli/main.c flow_verbs {sorted(c_verbs)} does not match '
             f'codegen FLOW_VERBS {sorted(FLOW_VERBS)}; the lists must agree')
    for verb in DISCOVERY_VERBS:
        if not re.search(rf'strcmp\(argv\[1\],\s*"{verb}"\)', text):
            fail(f'src/cli/main.c does not dispatch the reserved verb '
                 f'{verb!r}; DISCOVERY_VERBS and main.c must agree')


COUNTS  = {'none', 'one', 'one or none', 'one or more', 'two or more',
           'any number'}

## the device story (docs/design/gpu-device-story.md): a tool with a
## cuda backend declares [device] kinds = ["cpu", "cuda"], and this
## parameter is generated onto it. cpu is never optional: it is the
## reference the agreement gate holds the kernel to.
DEVICE_KINDS = {'cpu', 'cuda'}
DEVICE_DOC   = ('backend: auto runs the gpu when one is usable, else '
                'the cpu with a stderr notice; cuda requires the gpu '
                'or refuses; cpu forces the cpu path')


def load_device(t, where):
    d = t.get('device')
    if d is None:
        return None
    check_keys(d, '[device]', where)
    kinds = d.get('kinds')
    if (not isinstance(kinds, list) or not kinds
            or not all(isinstance(k, str) for k in kinds)):
        fail(f'{where}: [device] needs kinds, a non-empty list of strings')
    for k in kinds:
        if k not in DEVICE_KINDS:
            fail(f'{where}: device kind {k!r} is not one of '
                 f'{sorted(DEVICE_KINDS)}')
    if len(kinds) != len(set(kinds)):
        fail(f'{where}: device kinds repeat')
    if 'cpu' not in kinds:
        fail(f'{where}: device kinds must include cpu; the cpu backend '
             f'is the reference the agreement gate holds the kernel to')
    if set(kinds) == {'cpu'}:
        fail(f'{where}: a [device] table declaring only cpu is the '
             f'default; remove the table')
    return ','.join(kinds)


def expand(text):
    '''the {gb} placeholder in prose, usage, and examples is the cli
    prefix, so the toml never hardcodes it and the rename stays one
    constant.'''
    return text.replace('{gb}', CLI_PREFIX)


def load_text(t, key, where, required=True):
    v = t.get(key)
    if v is None:
        if required:
            fail(f'{where}: missing {key!r}')
        return None
    if not isinstance(v, str) or not v.strip():
        fail(f'{where}: {key!r} must be non-empty text')
    return v.strip('\n') + '\n' if key == 'description' else v.strip()


## c99 guarantees a string literal of 4095 characters after
## concatenation (5.2.4.1), and every build compiles the registry with
## -Wpedantic, with -Werror in ci, so a longer description fails the
## build of every tool, in a generated file (issue #412).
C_STRING_MAX = 4095


def c_length(text):
    '''the length of text as the c compiler counts the literal that
    gen_tools_c writes for it: one per byte of its utf-8, {gb} as the
    cli prefix, each line with its newline.'''
    return sum(len(expand(line + chr(10)).encode()) for line in text.splitlines())


def check_length(name, desc, where):
    '''refuse a description past what one c string literal may hold,
    naming the tool and its length, here and not at compile time.'''
    n = c_length(desc)
    if n > C_STRING_MAX:
        fail(f'{where}: the description of {name} is {n} characters as '
             f'the c compiler counts them, {n - C_STRING_MAX} past the '
             f'{C_STRING_MAX} that c99 guarantees a string literal, and '
             f'src/cli/tools.c would not compile under -Wpedantic '
             f'-Werror; shorten it by {n - C_STRING_MAX} or more')


def load_usage(t, where):
    u = t.get('usage')
    if not isinstance(u, list) or not u or not all(isinstance(x, str) and x.strip() for x in u):
        fail(f'{where}: usage must be a non-empty list of command lines')
        return []
    return [x.strip() for x in u]


def load_inputs(t, where):
    out = []
    for i in t.get('input', []):
        check_keys(i, '[[input]]', where)
        for key in ('name', 'count', 'format', 'doc'):
            if key not in i:
                fail(f'{where}: an input lacks {key!r}')
        if i.get('count') not in COUNTS:
            fail(f"{where}: input {i.get('name')!r} has count "
                 f"{i.get('count')!r} (one of {sorted(COUNTS)})")
        out.append({'name': i['name'], 'count': i['count'],
                    'format': i['format'], 'doc': i['doc']})
    if not out:
        fail(f'{where}: no [[input]] block; a generator declares one '
             f"with count = 'none'")
    return out


def load_examples(t, where):
    out = []
    for e in t.get('example', []):
        check_keys(e, '[[example]]', where)
        for key in ('title', 'cmd', 'expect'):
            if key not in e:
                fail(f'{where}: an example lacks {key!r}')
        if not isinstance(e.get('refuses', False), bool):
            fail(f'{where}: example refuses must be a bool')
        needs = e.get('needs', [])
        if not isinstance(needs, list) or not all(isinstance(x, str) for x in needs):
            fail(f'{where}: example needs must be a list of module names')
        out.append({'title': e['title'], 'cmd': e['cmd'].strip(),
                    'expect': e['expect'], 'refuses': bool(e.get('refuses')),
                    'needs': needs})
    if not out:
        fail(f'{where}: no [[example]] block; every tool carries at least '
             f'one, and ci runs it')
    return out


def needs_doc(needs, pkg=PKG_NAME):
    '''what an example that needs python modules says to its reader:
    each module and how to install it, the extra that brings it named
    when the package has one. pkg is the package's name as written.'''
    out = []
    for m in needs:
        extra = EXTRAS.get(m.lower())
        how   = f'pip install {m}'
        if extra:
            how += f', or the {extra} extra: pip install {pkg}[{extra}]'
        out.append(f'{m} ({how})')
    return '; '.join(out) or None


def load_references(t, where):
    r = t.get('references', [])
    if not isinstance(r, list) or not all(isinstance(x, str) for x in r):
        fail(f'{where}: references must be a list of strings')
        return []
    return [x.strip() for x in r]


def load_tools(root=None):
    root  = root or repo_root
    tools = []
    for toml_path in sorted(root.glob('tools/*/tool.toml')):
        where = toml_path.relative_to(root)
        t     = read_toml(toml_path, where)
        check_keys(t, 'the file', where)
        for key in ('name', 'summary'):
            if key not in t:
                fail(f'{where}: missing {key!r}')
        if t['name'] != toml_path.parent.name:
            fail(f"{where}: name {t['name']!r} does not match its directory")
        if t['name'] in RESERVED:
            fail(f"{where}: {t['name']!r} is a gb subcommand and cannot "
                 f'name a tool (ADR 0010)')
        if not isinstance(t.get('open_params', False), bool):
            fail(f'{where}: open_params must be a bool')
        choices = {}
        files   = {}
        params  = load_params(t, where, choices, files)
        device  = load_device(t, where)
        ## device= belongs to the [device] table alone: generated with
        ## it, reserved without it, so a cpu-only tool refuses the key
        ## instead of accepting and ignoring it.
        if any(p[0] == 'device' for p in params):
            fail(f"{where}: 'device' is generated from the [device] "
                 f'table (docs/design/gpu-device-story.md); do not '
                 f'declare it by hand')
        if device is not None:
            params = params + [('device', 'string', 'auto', DEVICE_DOC)]
        desc = load_text(t, 'description', where) or ''
        check_length(t['name'], desc, where)
        tools.append({
            'name':        t['name'],
            'summary':     t['summary'],
            'usage':       load_usage(t, where),
            'description': desc,
            'inputs':      load_inputs(t, where),
            'params':      params,
            'examples':    load_examples(t, where),
            'references':  load_references(t, where),
            'open':        1 if t.get('open_params') else 0,
            'device':      device,
            'choices':     choices,
            'files':       files,
        })
    if not tools:
        fail('no tool.toml files found under tools/')
    return tools


def load_universal(files=None):
    path = repo_root / 'src/cli/universal.toml'
    return load_params(read_toml(path, path.relative_to(repo_root)),
                       path.relative_to(repo_root), files=files)


def cstr(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def cprefixed(s):
    '''a c literal in which {gb} becomes the GB_CLI_PREFIX macro by
    literal concatenation, so the binary carries the prefix it was
    built with and the toml never hardcodes it.'''
    parts = s.split('{gb}')
    lits  = []
    for i, part in enumerate(parts):
        if i > 0:
            lits.append('GB_CLI_PREFIX')
        if part or i == 0 or i == len(parts) - 1:
            lits.append(cstr(part).replace('\n', '\\n'))
    return ' '.join(lits)


def c_or_null(s):
    return 'NULL' if s is None else cstr(s)


def c_named(s):
    '''a c literal, or NULL, in which each NUL of s becomes the GB_NAME
    macro by literal concatenation, so the package name is never
    hardcoded in the generated c.'''
    return 'NULL' if s is None else ' GB_NAME '.join(cstr(p) for p in s.split(chr(0)))


def param_rows(params, indent, choices=None, files=None):
    '''one { name, type, default, doc, choices, file } row per param,
    doc wrapped. the first three columns align within each table; an
    enum with choices carries them as a fifth member, the comma list
    the cli splits, and a parameter that names a file carries in or
    out as a sixth; every other row carries NULL there, spelled out,
    since the strict build warns on a member left to omission.'''
    wn = max(len(cstr(p[0])) for p in params) + 1
    wt = max(len(cstr(p[1])) for p in params) + 1
    wd = max(len(c_or_null(p[2])) for p in params) + 2
    rows = []
    for name, typ, default, doc in params:
        head = (f'{indent}{{ {cstr(name) + ",":<{wn}} {cstr(typ) + ",":<{wt}} '
                f'{c_or_null(default) + ",":<{wd}}')
        ch   = (f', {cstr(",".join(choices[name]))}'
                if choices and name in choices else ', NULL')
        ch  += f', {cstr(files[name])}' if files and name in files else ', NULL'
        body = f'{cstr(doc)}{ch} }},'
        if len(head) + len(body) <= 79:
            rows.append(head + body)
        else:
            rows.append(head.rstrip())
            ## wrap the doc string across adjacent literals.
            words, lines, cur = doc.split(), [], ''
            for w in words:
                cand = (cur + ' ' + w).strip()
                if len(cand) > 60 and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = cand
            if cur:
                lines.append(cur)
            for i, ln in enumerate(lines):
                tail = ch + ' },' if i == len(lines) - 1 else ''
                text = ln + (' ' if i < len(lines) - 1 else '')
                rows.append(f'{indent}  {cstr(text)}{tail}')
    return rows


def gen_tools_c(tools, universal, root, uni_files=None):
    ## in a tree with a holder or a license of its own the header says
    ## which part of the file is the project's, and under what license
    note = GENERATED_NOTE + H.core_notice(CORE_PART, Path(__file__))
    out  = [H.header(root / 'src/cli/tools.c',
                     'the tool registry: every tool, its parameters, its '
                     'manual, generated from the tool.toml files.',
                     extra=note).rstrip('\n')]
    out.append('#include <string.h>')
    out.append('')
    ## the prototypes first, named directly, and only then the
    ## registry types: a quoted include resolves beside the
    ## including file, so in a sibling tree (ADR 0014) tools.h
    ## chains to the core\'s prototypes; loading the tree\'s own
    ## tools_decl.h first claims the include guard, and the chained
    ## copy becomes the no-op. in the core the two are one file.
    out.append('#include "tools_decl.h"')
    out.append('#include "tools.h"')
    out.append('')
    out.append('const gb_param gb_universal_params[] = {')
    out += param_rows(universal, '    ', files=uni_files)
    out.append('};')
    out.append('const int gb_universal_count =')
    out.append('    (int)(sizeof gb_universal_params / '
               'sizeof gb_universal_params[0]);')
    out.append('')
    for t in tools:
        name, params = t['name'], t['params']
        if not params:
            ## iso c99 forbids an empty array; a null row with a zero
            ## count in the registry stands in for one.
            out.append(f'static const gb_param params_{name}[] = {{')
            out.append('    { NULL, NULL, NULL, NULL, NULL, NULL },')
            out.append('};')
        else:
            out.append(f'static const gb_param params_{name}[] = {{')
            out += param_rows(params, '    ', t['choices'], t['files'])
            out.append('};')
        ## the prose, the usage lines, the inputs, the examples, and
        ## the references: what --help, gb doc, and --describe print.
        ## the cli prefix is spliced in as the macro, never as text.
        out.append(f'static const char desc_{name}[] =')
        for i, line in enumerate(t['description'].splitlines()):
            end = ';' if i == len(t['description'].splitlines()) - 1 else ''
            out.append(f'    {cprefixed(line + chr(10))}{end}')
        out.append(f'static const char *const usage_{name}[] = {{')
        for line in t['usage']:
            out.append(f'    {cprefixed(line)},')
        out.append('};')
        out.append(f'static const gb_input inputs_{name}[] = {{')
        for i in t['inputs']:
            out.append(f'    {{ {cstr(i["name"])}, {cstr(i["count"])}, '
                       f'{cstr(i["format"])},')
            out.append(f'      {cprefixed(i["doc"])} }},')
        out.append('};')
        out.append(f'static const gb_example examples_{name}[] = {{')
        for e in t['examples']:
            out.append(f'    {{ {cprefixed(e["title"])},')
            out.append(f'      {cprefixed(e["cmd"])},')
            out.append(f'      {cprefixed(e["expect"])}, '
                       f'{1 if e["refuses"] else 0},')
            out.append(f'      {c_or_null(",".join(e["needs"]) or None)}, '
                       f'{c_named(needs_doc(e["needs"], chr(0)))} }},')
        out.append('};')
        if t['references']:
            out.append(f'static const char *const refs_{name}[] = {{')
            for r in t['references']:
                out.append(f'    {cstr(r)},')
            out.append('};')
        out.append('')
    out.append('#define NP(a) (int)(sizeof (a) / sizeof (a)[0])')
    out.append('')
    out.append('const gb_tool gb_tools[] = {')
    wname = max(len(t['name']) for t in tools) + 3
    for t in tools:
        name  = t['name']
        count = f'NP(params_{name})' if t['params'] else '0'
        out.append(f'    {{ {cstr(name) + ",":<{wname}}{cstr(t["summary"])},')
        out.append(f'      desc_{name}, usage_{name}, NP(usage_{name}),')
        out.append(f'      params_{name}, {count},')
        out.append(f'      inputs_{name}, NP(inputs_{name}),')
        out.append(f'      examples_{name}, NP(examples_{name}),')
        refs = f'refs_{name}, NP(refs_{name})' if t['references'] else 'NULL, 0'
        out.append(f'      {refs}, {t["open"]}, gb_tool_{name}, '
                   f'{c_or_null(t["device"])} }},')
    out.append('};')
    out.append('')
    out.append('const int gb_tool_count = '
               '(int)(sizeof gb_tools / sizeof gb_tools[0]);')
    out.append('')
    out.append('const gb_tool *gb_tool_find(const char *name)')
    out.append('{')
    out.append('    int i;')
    out.append('')
    out.append('    if (name == NULL) return NULL;')
    out.append('    for (i = 0; i < gb_tool_count; i++) {')
    out.append('        if (strcmp(gb_tools[i].name, name) == 0) '
               'return &gb_tools[i];')
    out.append('    }')
    out.append('    return NULL;')
    out.append('}')
    out.append('')
    out.append('const gb_param *gb_param_find(const gb_tool *tool, '
               'const char *name)')
    out.append('{')
    out.append('    int i;')
    out.append('')
    out.append('    if (name == NULL) return NULL;')
    out.append('')
    out.append('    if (tool != NULL) {')
    out.append('        for (i = 0; i < tool->nparams; i++) {')
    out.append('            if (tool->params[i].name != NULL &&')
    out.append('                strcmp(tool->params[i].name, name) == 0)')
    out.append('                return &tool->params[i];')
    out.append('        }')
    out.append('    }')
    out.append('    for (i = 0; i < gb_universal_count; i++) {')
    out.append('        if (strcmp(gb_universal_params[i].name, name) == 0)')
    out.append('            return &gb_universal_params[i];')
    out.append('    }')
    out.append('    return NULL;')
    out.append('}')
    return '\n'.join(out) + '\n'


def gen_decl_h(tools, root):
    out = [H.header(root / 'src/cli/tools_decl.h',
                    'one prototype per tool, generated from the tool.toml '
                    'files.', extra=GENERATED_NOTE).rstrip('\n')]
    out.append('#ifndef GB_TOOLS_DECL_H')
    out.append('#define GB_TOOLS_DECL_H')
    out.append('')
    wname = max(len(t['name']) for t in tools)
    for t in tools:
        name = t['name']
        out.append(f'int gb_tool_{name:<{wname}}(int argc, char **argv);')
    out.append('')
    out.append('#endif /* GB_TOOLS_DECL_H */')
    return '\n'.join(out) + '\n'


def gen_mk(tools, root):
    names = ' '.join(t['name'] for t in tools)
    return (H.header(root / 'src/cli/tools.mk',
                     'the tool list for make, generated from the tool.toml '
                     'files.', extra=GENERATED_NOTE)
            + f'TOOL_NAMES = {names}\n')


def gen_cmake(tools, root):
    names = ' '.join(t['name'] for t in tools)
    return (H.header(root / 'src/cli/tools.cmake',
                     'the tool list for cmake, generated from the tool.toml '
                     'files.', extra=GENERATED_NOTE)
            + f'set(GB_TOOL_NAMES {names})\n')


def cell(text):
    '''a markdown table cell: a bar inside it would open a column. the
    entity renders as a bar under GFM and CommonMark alike, and a
    reader that counts bars to find the columns still finds four.'''
    return text.replace('|', '&#124;')


def gen_doc_md(t, sibling=False):
    name, params = t['name'], t['params']
    out = []
    out.append(f'<!-- {NOTICE.splitlines()[0]}')
    out.append('     do not edit; change the tool.toml and regenerate. -->')
    out.append('')
    out.append(f'# {CLI_PREFIX}{name}')
    out.append('')
    out.append(t['summary'])
    out.append('')
    out.append('```sh')
    for line in t['usage']:
        out.append(expand(line))
    out.append('```')
    out.append('')
    out.append(expand(t['description']).rstrip('\n'))
    out.append('')
    out.append('## Inputs')
    out.append('')
    out.append('| input | count | format | meaning |')
    out.append('|---|---|---|---|')
    for i in t['inputs']:
        out.append(f'| `{i["name"]}` | {i["count"]} | {i["format"]} | '
                   f'{cell(expand(i["doc"]))} |')
    out.append('')
    if params:
        out.append('## Parameters')
        out.append('')
        out.append('| parameter | type | default | meaning |')
        out.append('|---|---|---|---|')
        for pname, ptype, pdef, pdoc in params:
            if ptype == 'alias':
                out.append(f'| `{pname}=` | alias of `{pdef}=` | `-` | '
                           f'{cell(pdoc)} |')
                continue
            dv = cell(pdef) if pdef is not None else '`-`'
            if pname in t['files']:
                ptype += f', file {t["files"][pname]}'
            out.append(f'| `{pname}=` | {ptype} | {dv} | {cell(pdoc)} |')
        out.append('')
    if t['open']:
        out.append('Any other key is accepted; the text above says what '
                   'they mean here.')
        out.append('')
    out.append('## Examples')
    out.append('')
    ## the gate is the core's script; a sibling (ADR 0014) runs it from
    ## the core checkout its pin names, and its page says so.
    gate = ("the core's `scripts/test_examples.py`, run from the core "
            'checkout at the pin' if sibling else '`scripts/test_examples.py`')
    out.append('Every example below runs in ci with `GB_DATAPATH` set, and '
               f'prints what it says it prints ({gate}).')
    out.append('')
    for e in t['examples']:
        out.append(f'**{expand(e["title"])}**')
        out.append('')
        if e['needs']:
            out.append(f'Needs {needs_doc(e["needs"])}.')
            out.append('')
        out.append('```sh')
        out.append(expand(e['cmd']))
        out.append('```')
        out.append('')
        what = 'refuses with' if e['refuses'] else 'prints'
        out.append(f'{what}:')
        out.append('')
        out.append('```')
        out.append(expand(e['expect']))
        out.append('```')
        out.append('')
    if t['references']:
        out.append('## References')
        out.append('')
        for r in t['references']:
            out.append(f'- {r}')
        out.append('')
    out.append(f'Every tool also takes the universal options '
               f'(`{CLI_PREFIX}{name} --help` lists them); '
               f'`{CLI_PREFIX}{name} --describe` emits this whole '
               f'reference as json, `{CLI_PREFIX} doc {name}` prints it.')
    return '\n'.join(out) + '\n'


def tools_preamble(root):
    '''what a sibling says about its tools before the table: its
    tools/README.md after the first heading (building, device=, what
    the tests hold each tool to), or nothing when it has none.'''
    readme = root / 'tools/README.md'
    if not readme.is_file():
        return ''
    lines = readme.read_text().splitlines()
    head  = next((i for i, l in enumerate(lines) if l.startswith('# ')), None)
    return '\n'.join(lines[head + 1:]).strip('\n') if head is not None else ''


def gen_docs_index(tools, searchable=False, root=None):
    out = []
    out.append(f'<!-- {NOTICE.splitlines()[0]}')
    out.append('     do not edit; change a tool.toml and regenerate. -->')
    out.append('')
    out.append('# The tools')
    out.append('')
    ## under --root the sibling's own tools/README.md opens the page
    preamble = tools_preamble(root) if root is not None else ''
    if preamble:
        out.append(preamble)
        out.append('')
    if searchable:
        ## the site's tool index (PLAN sect. 7.6.2) fills this from
        ## tools.json; the table below is what a reader without
        ## javascript, or on the forge, sees.
        out.append('<div class="gb-tool-index" data-index="tools.json" '
                   'data-synonyms="../theme/synonyms.json"></div>')
        out.append('')
    out.append('| tool | summary |')
    out.append('|---|---|')
    for t in tools:
        out.append(f'| [{CLI_PREFIX}{t["name"]}]({t["name"]}.md) | {t["summary"]} |')
    return '\n'.join(out) + '\n'


def gen_tools_json(tools):
    '''the aggregated --describe of every tool, as the site's tool index
    reads it: the fields a search needs, with the values each binary's
    --describe prints (scripts/check_site.py holds the two equal).'''
    rows = []
    for t in tools:
        ## an alias reports the type of the parameter it stands for
        kinds  = {p[0]: p[1] for p in t['params'] if p[1] != 'alias'}
        params = [{'name': p[0], 'type': kinds[p[2]] if p[1] == 'alias'
                   else p[1]} for p in t['params']]
        for row in params:
            if row['name'] in t['files']:
                row['file'] = t['files'][row['name']]
        rows.append({
            'name':        t['name'],
            'binary':      CLI_PREFIX + t['name'],
            'summary':     t['summary'],
            'description': expand(t['description']),
            'params':      params,
            'page':        f'{t["name"]}.md',
        })
    doc = {'schema': f'{PKG_NAME}.toolindex/1', 'tools': rows}
    return json.dumps(doc, indent=1, ensure_ascii=False) + '\n'


CAPI_DIR = 'src/libgb/include'


def gen_capi(root):
    '''the C api page: each public header under CAPI_DIR, its opening
    comment's first sentence as the summary and its declarations as
    the header states them. the header is the reference; this page
    only shows it (doxygen is GPL-2.0, dependency-policy.md).'''
    out = ['<!-- generated by scripts/codegen.py from the public headers.',
           '     do not edit; change a header and regenerate. -->',
           '',
           '# The C API',
           '',
           'libgb is the C library under every tool: it reads and writes '
           'the RSF container and never exits, prints, or keeps global '
           'state. Its public headers are below, each as it is written; '
           'the comments in them are the reference.',
           '']
    for hdr in sorted((root / CAPI_DIR).glob('gb/*.h')):
        lines = hdr.read_text().splitlines()
        ## the opening comment: its first line is the summary, the rest
        ## is authorship and licence, which LICENSE and NOTICE carry.
        end     = next(i for i, l in enumerate(lines) if '*/' in l)
        summary = lines[0].removeprefix('/*').strip()
        body    = lines[end + 1:]
        guard   = re.compile(r'#(ifndef|define|endif)\s*(/\*\s*)?GB_\w+_H\b')
        cxx     = {'#ifdef __cplusplus', 'extern "C" {', '}', '#endif'}
        keep, i = [], 0
        while i < len(body):
            l = body[i]
            if guard.match(l.strip()):
                i += 1
                continue
            if l.strip() == '#ifdef __cplusplus' and i + 2 < len(body) \
                    and body[i + 2].strip() == '#endif' \
                    and {body[i + 1].strip()} <= cxx:
                i += 3
                continue
            keep.append(l)
            i += 1
        while keep and not keep[0].strip():
            keep.pop(0)
        while keep and not keep[-1].strip():
            keep.pop()
        rel = hdr.relative_to(root / CAPI_DIR)
        out += [f'## `#include <{rel}>`', '',
                summary[0].upper() + summary[1:], '',
                '```c', *keep, '```', '']
    return '\n'.join(out).rstrip('\n') + '\n'


def gen_python(tools, universal):
    out = [H.header(repo_root / f'python/{PKG_NAME}/tools/__init__.py',
                    'typed wrappers over the tool inventory, generated from '
                    'the tool.toml files.', extra=GENERATED_NOTE).rstrip('\n')]
    out.append("\'\'\'")
    out.append('typed wrappers over the tool inventory, PLAN sect. 5.1.')
    out.append('')
    out.append('Each function checks its keyword arguments against the')
    out.append("tool's declared parameters, by name and by type, and")
    out.append('returns the (name, params) pair the flow api and its')
    out.append("pipelines consume. A value is taken where the tool's own")
    out.append('parser takes it as the flow sends it (src/libgb/fmt.c,')
    out.append('src/cli/gbcli.c), so a wrong one is found as the flow is')
    out.append('planned: an int or float parameter refuses a value of')
    out.append("another type (a bool, python's or numpy's, is never a")
    out.append("number); an int takes an integer, python's or numpy's,")
    out.append('or a string of digits, within the 32-bit int the tools')
    out.append('read, and becomes an int; a float takes a number or a')
    out.append('string whose text the tools read whole as one (decimal')
    out.append('or hexadecimal, inf or nan, finite in a double), passed')
    out.append("on as given; a bool takes True or False, python's or")
    out.append("numpy's, and becomes y or n, or takes one of the tools'")
    out.append('spellings y, n, yes, no, true, false, 1, 0 in any case,')
    out.append('passed on as given; a string parameter passes through as')
    out.append('given. The universal options (input, output, out, pack,')
    out.append('verbose, binary) are accepted by every function. As a')
    out.append('stage of a pipeline a function may carry out= or output=')
    out.append("on the last stage, naming the task's output, and")
    out.append('verbose=; input=, pack= and binary= the engine sets')
    out.append('there itself, and the plan refuses them: list the file')
    out.append('in inputs=, or write f.run(..., pack=False). Tools')
    out.append('with open parameters (put, math) take extra keywords')
    out.append('as-is.')
    ## the names python reserves, spelled with the pep8 trailing
    ## underscore, listed from the inventory so the list stays whole
    kw_tools  = [t['name'] for t in tools if keyword.iskeyword(t['name'])]
    kw_params = [(t['name'], p[0]) for t in tools for p in t['params']
                 if keyword.iskeyword(p[0])]
    if kw_tools or kw_params:
        said = [f'the {n} tool is {n}_()' for n in kw_tools] + \
               [f"{t}'s {n}= is {t}({n}_=...)" for t, n in kw_params]
        text = ('A tool or a parameter named like a python keyword takes '
                'a trailing underscore here and keeps its own name on '
                'the command line: ' + ', '.join(said[:-1]) +
                (' and ' if len(said) > 1 else '') + said[-1] + '.')
        out.append('')
        out += textwrap.wrap(text, 60)
    out.append("\'\'\'")
    out.append('import numbers')
    out.append('import re')
    out.append('import sys')
    out.append('')
    out.append('## the cli prefix from meta/project.toml: what a tool name')
    out.append('## becomes on disk (window -> the prefixed binary). the flow')
    out.append("## engine's binary resolution reads this when the launcher's")
    out.append('## GB_PREFIX is not in the environment.')
    out.append(f"CLI_PREFIX = '{CLI_PREFIX}'")
    out.append('')
    out.append('')
    ## the tools' own grammar, which _coerce holds a value to (issue
    ## #167): gb_parse_int, gb_parse_double and parse_bool.
    out.append("## the tools' own grammar (src/libgb/fmt.c, src/cli/gbcli.c):")
    out.append('## an int is digits with an optional sign, within the 32-bit')
    out.append('## int (the int returned drops a plus sign, which the tools')
    out.append('## refuse as typed); a float is a token strtod reads whole in the C')
    out.append('## locale, blanks other than a newline about it; a bool is')
    out.append('## one of eight spellings, in any case.')
    out.append("_INT   = re.compile(r'[+-]?[0-9]+')")
    out.append(r"_FLOAT = re.compile(r'[ \t\v\f\r]*[+-]?(?:'")
    out.append(r"                    r'(?P<hex>0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*"
               r"|\.[0-9a-fA-F]+)'")
    out.append(r"                    r'(?:[pP][+-]?[0-9]+)?)'")
    out.append(r"                    r'|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'")
    out.append(r"                    r'|(?P<word>(?i:inf(?:inity)?"
               r"|nan(?:\([0-9A-Za-z_]*\))?)))'")
    out.append(r"                    r'[ \t\v\f\r]*')")
    out.append("_BOOLS = {'y', 'n', 'yes', 'no', 'true', 'false', '1', '0'}")
    out.append('_I32   = 1 << 31')
    out.append('')
    out.append('')
    out.append('def _npbool(val):')
    out.append("    '''numpy's bool, which can exist only once numpy is")
    out.append('    loaded: the wrappers import nothing past the standard')
    out.append("    library.'''")
    out.append("    np = sys.modules.get('numpy')")
    out.append('    return np is not None and isinstance(val, np.bool_)')
    out.append('')
    out.append('')
    out.append('def _number(val):')
    out.append("    '''whether the tools read str(val), the text a flow sends,")
    out.append("    as a float: all of it, finite unless it spells inf or nan.'''")
    out.append('    try:')
    out.append('        text = str(val)')
    out.append('    except ValueError:')
    out.append('        return False')
    out.append('    m = _FLOAT.fullmatch(text)')
    out.append('    if m is None:')
    out.append('        return False')
    out.append("    if m['word']:")
    out.append('        return True')
    out.append(r"    text = text.strip(' \t\v\f\r')")
    out.append('    try:')
    out.append("        num = float.fromhex(text) if m['hex'] else float(text)")
    out.append('    except (OverflowError, ValueError):')
    out.append('        return False')
    out.append("    return abs(num) != float('inf')")
    out.append('')
    out.append('')
    out.append('def _coerce(name, key, val, kind):')
    out.append("    if kind == 'bool':")
    out.append('        if isinstance(val, bool) or _npbool(val):')
    out.append("            return 'y' if val else 'n'")
    out.append('        if isinstance(val, str) and val.isascii() and \\')
    out.append('                val.lower() in _BOOLS:')
    out.append('            return val')
    out.append("        raise TypeError(f'{name}(): {key}= is a bool, not {val!r}')")
    out.append("    if kind not in ('int', 'float'):")
    out.append('        return val')
    out.append('    if isinstance(val, bool) or _npbool(val):')
    out.append("        raise TypeError(f'{name}(): {key}= is {kind}, not a bool')")
    out.append("    if kind == 'int':")
    out.append('        if isinstance(val, numbers.Integral) or (')
    out.append('                isinstance(val, str) and _INT.fullmatch(val)):')
    out.append('            try:')
    out.append('                num = int(val)')
    out.append('            except ValueError:')
    out.append('                num = _I32')
    out.append('            if -_I32 <= num < _I32:')
    out.append('                return num')
    out.append("            raise TypeError(f'{name}(): {key}={val!r} is outside '")
    out.append("                            f'the 32-bit int the tools read')")
    out.append("        raise TypeError(f'{name}(): {key}= is an int, not {val!r}')")
    out.append("    if kind == 'float':")
    out.append('        if isinstance(val, (numbers.Real, str)) and _number(val):')
    out.append('            return val')
    out.append("        raise TypeError(f'{name}(): {key}= is a float, not {val!r}')")
    out.append('    return val')
    out.append('')
    out.append('')
    out.append('def _pack(name, kw, kinds, extra=None):')
    out.append('    params = {}')
    out.append('    for key, val in kw.items():')
    out.append('        if val is not None:')
    out.append('            params[key] = _coerce(name, key, val, kinds[key])')
    out.append('    for key, val in (extra or {}).items():')
    out.append('        if val is not None:')
    out.append("            params[key] = ('y' if val else 'n') if isinstance(val, bool) else val")
    out.append('    return name, params')
    ## the universal options every tool honours (src/cli/universal.toml),
    ## less the three that end a run before any computation, and less
    ## any the tool declares itself (the plot tools' out=).
    uni = [p for p in universal if p[0] not in ('help', 'version', 'describe')]
    for t in tools:
        name, summary, open_ = t['name'], t['summary'], t['open']
        own    = {p[0] for p in t['params']}
        params = t['params'] + [p for p in uni if p[0] not in own]
        ## a tool named like a python keyword gets the pep8 trailing
        ## underscore: the in tool becomes in_.
        fname = name + '_' if keyword.iskeyword(name) else name
        out.append('')
        out.append('')
        if True:
            out.append(f'def {fname}(')
            if params:
                out.append('    *,')
            for p in params:
                ## a parameter named like a python keyword gets the
                ## same pep8 trailing underscore as a tool would:
                ## convert's from= becomes from_. the cli name is
                ## what _pack receives, so the tool sees from=.
                arg = p[0] + '_' if keyword.iskeyword(p[0]) else p[0]
                out.append(f'    {arg}=None,')
            if open_:
                out.append('    **extra')
            out.append('):')
        renamed = [p[0] for p in params if keyword.iskeyword(p[0])]
        note    = ''.join(f' The parameter {n}= is {n}_ here, as {n} is '
                          f'a python keyword.' for n in renamed)
        if fname != name:
            note = f' Named {fname} here, as {name} is a python keyword.' + note
        out.append(f"    \'\'\'{summary} see docs/tools/{name}.md.{note}\'\'\'")
        out.append(f"    return _pack('{name}', {{")
        for p in params:
            arg = p[0] + '_' if keyword.iskeyword(p[0]) else p[0]
            out.append(f"        '{p[0]}': {arg},")
        out.append('    }, {')
        for p in params:
            out.append(f"        '{p[0]}': '{kind_of(params, p)}',")
        out.append('    }' + (', extra)' if open_ else ')'))
    out.append('')
    return '\n'.join(out) + '\n'


def gen_fileparams(tools):
    '''the python table of the parameters that name a file: for each
    tool that has one, its parameters whose [[param]] carries the file
    key, and in or out. the command line of a python-backed tool holds
    them to the same-file rule by it (the package's cliargs), as the C
    front end does by the registry (issue #306).'''
    out = [H.header(repo_root / f'python/{PKG_NAME}/fileparams.py',
                    'the parameters of each tool that name a file, '
                    'generated from the tool.toml files.',
                    extra=GENERATED_NOTE).rstrip('\n')]
    out.append("'''")
    out.append('the parameters of each tool that name a file.')
    out.append('')
    out.append("FILE_PARAMS holds, for every tool with such a parameter, the")
    out.append("parameter's name and 'in' for a file the tool reads or 'out'")
    out.append('for one it writes: the file key of its [[param]] in the')
    out.append("tool's tool.toml (the tool schema under docs/specs). The")
    out.append('command line holds each to the same-file rule by it')
    out.append('(cliargs.parse_args with tool=), as the C front end does by')
    out.append('the registry. NO_INPUT names the tools that read no file by')
    out.append('position (every [[input]] read by position has the count')
    out.append('none): one positional alone is the output of such a tool.')
    out.append('Standard library only, and nothing imported.')
    out.append("'''")
    out.append('')
    out.append('FILE_PARAMS = {')
    for t in tools:
        if not t['files']:
            continue
        out.append(f"    '{t['name']}': {{")
        wk = max(len(k) for k in t['files']) + 3
        for p in t['params']:
            if p[0] in t['files']:
                key = f"'{p[0]}':"
                out.append(f"        {key:<{wk}} '{t['files'][p[0]]}',")
        out.append('    },')
    out.append('}')
    out.append('')
    out.append('NO_INPUT = (')
    for t in tools:
        if all(i['count'] == 'none' for i in t['inputs'] if '=' not in i['name']):
            out.append(f"    '{t['name']}',")
    out.append(')')
    return '\n'.join(out) + '\n'


def gen_bash_completion(tools):
    out = [H.header(repo_root / 'completions/gb.bash',
                    f'bash completion for {CLI_PREFIX} and every tool, '
                    'generated from the tool.toml files.',
                    extra=GENERATED_NOTE, style='#').rstrip('\n')]
    out.append('')
    out.append(f'## source this file for {CLI_PREFIX} and '
               f'{CLI_PREFIX}<tool> completion in bash; zsh users run')
    out.append('## `autoload -U +X bashcompinit && bashcompinit` first.')
    out.append('')
    names = ' '.join(t['name'] for t in tools)
    out.append(f'_{CLI_PREFIX}_tools="{names}"')
    out.append('')
    out.append(f'_{CLI_PREFIX}_params() {{')
    out.append('    case "$1" in')
    for t in tools:
        name, params = t['name'], t['params']
        keys = ' '.join(f'{p[0]}=' for p in params)
        out.append(f'    {name}) echo "{keys}" ;;')
    out.append('    esac')
    out.append('}')
    out.append('')
    ## the values an enum takes, as key=value words, so that a key
    ## typed up to its = completes to one of them.
    out.append(f'_{CLI_PREFIX}_choices() {{')
    out.append('    case "$1:$2" in')
    for t in tools:
        for pname, vals in t['choices'].items():
            words = ' '.join(f'{pname}={v}' for v in vals)
            out.append(f'    {t["name"]}:{pname}) echo "{words}" ;;')
    out.append('    esac')
    out.append('}')
    out.append('')
    out.append(f'_{CLI_PREFIX}_complete() {{')
    out.append('    local cur=${COMP_WORDS[COMP_CWORD]}')
    out.append('    local base=${COMP_WORDS[0]##*/}')
    out.append(f'    local tool=${{base#{CLI_PREFIX}}}')
    out.append('')
    verbs = ' '.join(sorted(RESERVED))
    out.append('    if [ "$base" = "$tool" ] || [ -z "$tool" ]; then')
    out.append('        if [ "$COMP_CWORD" -eq 1 ]; then')
    out.append('            COMPREPLY=($(compgen -W '
               f'"$_{CLI_PREFIX}_tools {verbs}" -- "$cur"))')
    out.append('            return')
    out.append('        fi')
    out.append('        tool=${COMP_WORDS[1]}')
    out.append('    fi')
    out.append('    case "$cur" in')
    out.append('    *=*)')
    out.append(f'        local vals=$(_{CLI_PREFIX}_choices "$tool" '
               '"${cur%%=*}")')
    out.append('        if [ -n "$vals" ]; then')
    out.append('            COMPREPLY=($(compgen -W "$vals" -- "$cur"))')
    out.append('            return')
    out.append('        fi ;;')
    out.append('    esac')
    out.append('    COMPREPLY=($(compgen -f -W '
               f'"$(_{CLI_PREFIX}_params "$tool")" -- "$cur"))')
    out.append('}')
    out.append('')
    out.append(f'complete -o nospace -o filenames -F '
               f'_{CLI_PREFIX}_complete {CLI_PREFIX}')
    for t in tools:
        name = t['name']
        out.append(f'complete -o nospace -o filenames -F '
                   f'_{CLI_PREFIX}_complete {CLI_PREFIX}{name}')
    return '\n'.join(out) + '\n'


def self_test():
    '''--check in a copy of the files git tracks, with no .git beside
    them, as a source tarball has: it passes on the tree as it is and
    still fails on a stale generated file, so a header's months are
    taken from the header there, and nothing else is let through.
    then the refusals a tool.toml earns by name: a references key
    inside a [[param]] or [device], an unknown key, a file key that is
    neither in nor out or that is on a parameter of another type than
    string, and a file that is not toml, each ending the run with the
    file named and no traceback;
    and a description past the 4095 characters of one c99 string
    literal, refused with the tool and its length, one of 4095 let
    through (issue #412).
    then, in a fresh clone of this checkout, one pass of codegen after
    a tool.toml edit leaves --check green (the 2026-10-10 review, D1).
    last, a sibling under --root dates its generated files from its
    own history, and keeps the months they state where it has none or
    only part of it (self_test_root).

    Returns:
        0 when every case holds, 1 otherwise
    '''
    work  = Path(tempfile.mkdtemp(prefix='gb-codegen-'))
    files = subprocess.run(['git', 'ls-files', '-z'], cwd=repo_root,
                           capture_output=True, check=True).stdout
    for rel in files.decode().split('\0'):
        if rel and (repo_root / rel).is_file():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(repo_root / rel, work / rel)

    def run(where, *args):
        p = subprocess.run([sys.executable, '-B', 'scripts/codegen.py', *args],
                           cwd=where, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    rc, out = run(work, '--check')
    whole   = rc == 0
    mk      = work / 'src/cli/tools.mk'
    mk.write_text(mk.read_text() + '\n')
    rc, out2 = run(work, '--check')
    stale   = rc == 1 and 'STALE src/cli/tools.mk' in out2
    mk.write_text(mk.read_text()[:-1])
    cases = [('--check passes in a tree that is no git checkout', whole, out),
             ('and still fails a stale generated file there', stale, out2)]

    ## the refusals, each on a copy of one tool.toml, put back after.
    toml = work / 'tools/window/tool.toml'
    text = toml.read_text()
    for name, edit, want in (
            ('references inside a [[param]] is refused, the file named',
             text.replace('[[param]]\nname = "n1"', '[[param]]\nreferences = ["x"]\nname = "n1"', 1),
             'tools/window/tool.toml: references is inside [[param]]'),
            ('references inside [device] is refused, the file named',
             text + '\n[device]\nkinds = ["cpu", "cuda"]\nreferences = ["x"]\n',
             'tools/window/tool.toml: references is inside [device]'),
            ('an unknown key is refused by name',
             text.replace('default = "all that remain"', 'defualt = "all that remain"', 1),
             "tools/window/tool.toml: [[param]] carries an unknown key 'defualt'"),
            ('a file key that is neither in nor out is refused with the two it may be',
             text.replace('[[param]]\nname = "rows"', '[[param]]\nfile = "both"\nname = "rows"', 1),
             'tools/window/tool.toml: param \'rows\' has file = \'both\'; write '
             'file = "in" for a file the tool reads or file = "out" for one it writes'),
            ('a file key on a parameter that is no string is refused',
             text.replace('[[param]]\nname = "n1"', '[[param]]\nfile = "in"\nname = "n1"', 1),
             "tools/window/tool.toml: param 'n1' has file = 'in' and the type int; "
             'a parameter that names a file is a string'),
            ('a file that is not toml is refused, the file named, no traceback',
             text + '\n[[param]\n', 'tools/window/tool.toml: not valid toml')):
        toml.write_text(edit)
        rc, out3 = run(work, '--check')
        cases.append((name, rc == 1 and want in out3 and 'Traceback' not in out3, out3))

    ## a description is held to the 4095 characters of one c99 string
    ## literal, counted as the compiler counts them (issue #412): one
    ## line of x, then {gb}window, which the compiler reads as the
    ## prefix, and one letter of two utf-8 bytes, then the newline.
    ## at 4095 it is let through (the generated files are then stale,
    ## nothing more), at 4096 refused with the tool and the length
    def long_desc(n):
        pad  = n - len(f' {CLI_PREFIX}window \u00e9\n'.encode())
        body = 'x' * pad + ' {gb}window \u00e9'
        return re.sub(r'description = """\n.*?"""',
                      lambda m: f'description = """\n{body}\n"""', text,
                      count=1, flags=re.S)

    toml.write_text(long_desc(C_STRING_MAX), encoding='utf-8')
    rc, out3 = run(work, '--check')
    cases.append(('a description of 4095 characters, as the c compiler '
                  'counts them, is not refused',
                  rc == 1 and 'STALE src/cli/tools.c' in out3
                  and 'the description of' not in out3, out3))
    toml.write_text(long_desc(C_STRING_MAX + 1), encoding='utf-8')
    for name, args in (('--check', ('--check',)), ('a run', ())):
        rc, out3 = run(work, *args)
        cases.append((f'a description of 4096 is refused by {name}, the tool '
                      'and its length named',
                      rc == 1 and 'tools/window/tool.toml: the description '
                      'of window is 4096 characters' in out3
                      and '1 past the 4095' in out3
                      and 'wrote' not in out3 and 'Traceback' not in out3,
                      out3))
    toml.write_text(text)
    shutil.rmtree(work, ignore_errors=True)

    ## one pass is idempotent where the months come from git: a clone
    ## of this checkout, a summary edited, codegen, then --check.
    clone = Path(tempfile.mkdtemp(prefix='gb-codegen-clone-'))
    p = subprocess.run(['git', 'clone', '--quiet', '--shared', str(repo_root),
                        str(clone)], capture_output=True, text=True)
    if p.returncode != 0:
        cases.append(('one pass in a fresh clone leaves --check green',
                      False, 'git clone failed: ' + p.stderr))
    else:
        ## the generator under test, not the one the clone's HEAD has
        for rel in ('scripts/codegen.py', 'scripts/gbheader.py'):
            shutil.copy2(repo_root / rel, clone / rel)
        toml = clone / 'tools/window/tool.toml'
        toml.write_text(toml.read_text().replace(
            'summary = "Keep a portion of a hypercube."',
            'summary = "Keep a portion of a hypercube, say."', 1))
        rc1, out4 = run(clone)
        rc2, out5 = run(clone, '--check')
        cases.append(('one pass in a fresh clone leaves --check green',
                      rc1 == 0 and rc2 == 0, out4 + out5))
    shutil.rmtree(clone, ignore_errors=True)
    cases += self_test_root()

    for name, ok, why in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
        if not ok:
            print(why.strip(), file=sys.stderr)
    return 0 if all(ok for _, ok, _ in cases) else 1


## the one tool of the sibling that self_test_root makes
SIB_TOML = '''\
name    = "sibdemo"
summary = "Copy a hypercube."
usage   = ["{gb}sibdemo < in.rsf > out.rsf"]
description = """
Copies its input to its output, scaled.
"""

[[input]]
name   = "in"
count  = "one"
format = "rsf"
doc    = "the hypercube to copy"

[[param]]
name    = "scale"
type    = "float"
default = "1"
doc     = "the factor every sample is multiplied by"

[[example]]
title  = "a copy"
cmd    = "{gb}sibdemo < in.rsf > out.rsf"
expect = ""
'''


def self_test_root():
    '''--root on a sibling of one tool (ADR 0014, issue #202). its first
    commit is dated February 2001, a month the core's history cannot
    have, and a second commit of today holds a make gen at a pin move.
    its generated files then carry the months of its own history, the
    first and the last commit touching each, and --check passes on
    them; a commit of another month to the core's own generated files
    leaves it current; and one pass of codegen after a tool.toml edit
    leaves --check green, with no edit by hand. then the sibling as
    committed, cloned at depth 1 as ci checks it out: its history is
    cut, so the headers keep the months they state, the run says so,
    --check passes, and one pass after a tool.toml edit keeps the
    written month and updates only the file it changes. last, the same
    as files with no .git, which keep the months they state too; in
    both, a stale file still fails [control]. the core is a fresh
    clone of this checkout with the generator under test, so its
    history can take a commit; each run is the sibling's make gen or
    make check, from its root with --root .

    Returns:
        list: one (name, ok, why) per case
    '''
    core = Path(tempfile.mkdtemp(prefix='gb-codegen-core-'))
    sib  = Path(tempfile.mkdtemp(prefix='gb-codegen-sibling-'))
    cut  = Path(tempfile.mkdtemp(prefix='gb-codegen-shallow-'))
    bare = Path(tempfile.mkdtemp(prefix='gb-codegen-nogit-'))
    own  = Path(tempfile.mkdtemp(prefix='gb-codegen-own-'))
    flat = Path(tempfile.mkdtemp(prefix='gb-codegen-own-nogit-'))
    rels = ('src/cli/tools.c', 'src/cli/tools_decl.h', 'src/cli/tools.mk',
            'src/cli/tools.cmake')
    ## git as this test sets it up, whatever the caller's environment
    ## says, and the month names in english
    env  = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['LC_ALL'] = 'C'

    def git(where, *args, date=None):
        when = {'GIT_AUTHOR_DATE': date, 'GIT_COMMITTER_DATE': date} if date else {}
        p    = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null',
                               '-c', 'commit.gpgsign=false', *args], cwd=where,
                              capture_output=True, text=True, env=env | when)
        if p.returncode != 0:
            raise RuntimeError(f'git {" ".join(args)}: {p.stderr.strip()}')
        return p.stdout

    def gen(*args, where=sib):
        p = subprocess.run([sys.executable, '-B', str(core / 'scripts/codegen.py'),
                            '--root', '.', *args], cwd=where, capture_output=True,
                           text=True, env=env)
        return p.returncode, p.stdout + p.stderr

    def months(rel):
        '''the months rel's header states, and those of the first and
        the last of the sibling's own commits touching it.'''
        log = git(sib, 'log', '--format=%ad', '--date=format:%B %Y', '--',
                  rel).splitlines()
        return H.stated_months(sib / rel), ((log[-1], log[0]) if log else None)

    try:
        git(repo_root, 'clone', '--quiet', '--shared', str(repo_root), str(core))
        for rel in ('scripts/codegen.py', 'scripts/gbheader.py'):
            shutil.copy2(repo_root / rel, core / rel)
        (sib / 'tools/sibdemo').mkdir(parents=True)
        (sib / 'tools/sibdemo/tool.toml').write_text(SIB_TOML)
        git(sib, 'init', '-q')
        for where in (sib, core):
            git(where, 'config', 'user.name', 'Pat Sibling')
            git(where, 'config', 'user.email', 'pat@example.org')
        gen()
        git(sib, 'add', '-A')
        git(sib, 'commit', '-q', '-m', 'first', date='2001-02-15T12:00:00+0000')
        gen()
        git(sib, 'add', '-A')
        git(sib, 'commit', '-q', '--allow-empty', '-m', 'make gen at a pin move')

        rc, out = gen('--check')
        got     = {rel: months(rel) for rel in rels}
        cases   = [('--root: the generated files carry the months of the '
                    "sibling's own history, and --check passes on them",
                    rc == 0 and all(l is not None and s == l
                                    and l[0] == 'February 2001'
                                    for s, l in got.values()),
                    out + repr(got))]
        ## with no flag beside --root the header is the project's, as
        ## its siblings carry it (issue #308)
        head    = (sib / 'src/cli/tools.c').read_text()
        cases.append(("--root with no flag beside it: the header states "
                      "the project's institution, holder and license",
                      ' * Written by Pat Sibling, Center for Wave Phenomena,\n'
                      ' * Colorado School of Mines, February 2001.\n' in head
                      and f' * Copyright 2001 {H.HOLDER}\n *\n'
                      ## REUSE-IgnoreStart: a header under test, not this file's own
                      ' * SPDX-License-Identifier: Apache-2.0\n'
                      f' * SPDX-FileCopyrightText: 2001 {H.HOLDER}\n' in head,
                      ## REUSE-IgnoreEnd
                      head[:600]))
        cases.append(('--root with no flag beside it: the registry carries '
                      'no second notice, its header ending as before',
                      H.split(head, 'c')[1].endswith(
                          ' * Provenance: original work.\n'
                          ' * generated by scripts/codegen.py from the '
                          'tool.toml files.\n'
                          ' * do not edit; change a tool.toml and '
                          'regenerate.\n */\n'), head[:900]))

        ## the core moves on: its own generated files take a commit of
        ## another month, which the sibling's months must not follow
        for rel in rels:
            with open(core / rel, 'a') as fp:
                fp.write('/* later */\n' if rel.endswith(('.c', '.h'))
                         else '## later\n')
        git(core, 'add', *rels)
        git(core, 'commit', '-q', '-m', 'later', date='2001-06-15T12:00:00+0000')
        rc, out = gen('--check')
        cases.append(("--root: a commit of another month to the core's own "
                      'generated files leaves the sibling current',
                      rc == 0, out))

        ## a tool.toml edit in the sibling, one make gen, make check
        toml = sib / 'tools/sibdemo/tool.toml'
        toml.write_text(toml.read_text().replace(
            'summary = "Copy a hypercube."',
            'summary = "Copy a hypercube, scaled."', 1))
        rc1, out1 = gen()
        rc2, out2 = gen('--check')
        now       = datetime.date.today().strftime('%B %Y')
        stated    = H.stated_months(sib / 'src/cli/tools.c')
        cases.append(('--root: one pass after a tool.toml edit leaves '
                      "--check green, the months still the sibling's",
                      rc1 == 0 and 'wrote src/cli/tools.c' in out1
                      and rc2 == 0 and stated == ('February 2001', now),
                      out1 + out2 + repr(stated)))

        ## the sibling as committed, at depth 1, as ci checks it out
        ## (actions/checkout's default), and as files with no .git
        git(sib, 'clone', '-q', '--depth', '1', f'file://{sib}', str(cut))
        ## a clone keeps none of sib's config, and the caller's git may
        ## have no identity of its own to commit with
        git(cut, 'config', 'user.name', 'Pat Sibling')
        git(cut, 'config', 'user.email', 'pat@example.org')
        shutil.copytree(cut, bare, ignore=shutil.ignore_patterns('.git'),
                        dirs_exist_ok=True)
        rc, out = gen('--check', where=cut)
        cases.append(('--root: a shallow clone keeps the months its headers '
                      'state, says so, and --check passes',
                      rc == 0 and 'shallow' in out, out))
        mk = cut / 'src/cli/tools.mk'
        mk.write_text(mk.read_text() + '\n')
        rc, out = gen('--check', where=cut)
        mk.write_text(mk.read_text()[:-1])
        cases.append(('--root: a stale generated file in the shallow clone '
                      'still fails --check', rc == 1
                      and 'STALE src/cli/tools.mk' in out, out))

        ## one make gen there after a tool.toml edit: the written month
        ## is kept, and only the file it changes is updated this month.
        ## the updated months are first set back to June 2001 by hand,
        ## so that the move to this month shows
        for rel in rels:
            p = cut / rel
            p.write_text(p.read_text().replace(f'Updated {now}.',
                                               'Updated June 2001.', 1))
        git(cut, 'commit', '-q', '-a', '-m', 'updated months set back')
        toml = cut / 'tools/sibdemo/tool.toml'
        toml.write_text(toml.read_text().replace(
            'summary = "Copy a hypercube."',
            'summary = "Copy a hypercube, scaled."', 1))
        rc1, out1 = gen(where=cut)
        rc2, out2 = gen('--check', where=cut)
        stated    = {rel: H.stated_months(cut / rel) for rel in rels}
        cases.append(('--root: one pass after a tool.toml edit in the '
                      'shallow clone keeps the written month, the changed '
                      'file updated this month',
                      rc1 == 0 and rc2 == 0
                      and stated['src/cli/tools.c'] == ('February 2001', now)
                      and stated['src/cli/tools.mk'] == ('February 2001',
                                                         'June 2001'),
                      out1 + out2 + repr(stated)))

        rc, out = gen('--check', where=bare)
        cases.append(('--root: a copy of the sibling with no .git keeps '
                      'the months its headers state, and --check passes',
                      rc == 0, out))
        mk = bare / 'src/cli/tools.mk'
        mk.write_text(mk.read_text() + '\n')
        rc, out = gen('--check', where=bare)
        cases.append(('--root: a stale generated file in the copy with no '
                      '.git still fails --check', rc == 1
                      and 'STALE src/cli/tools.mk' in out, out))
        cases += self_test_owner(own, flat, rels, git, gen)
    except RuntimeError as exc:
        cases = [('--root: the sibling and its core are set up', False,
                  str(exc))]
    finally:
        for where in (core, sib, cut, bare, own, flat):
            shutil.rmtree(where, ignore_errors=True)
    return cases


def self_test_owner(own, flat, rels, git, gen):
    '''--root on a tool tree of someone else's (issue #308): with
    --institution, --holder and --license its generated files state
    those and none of the project's three values, on every run and
    under --check, and without the flags the project's are what
    --check expects [control]. the registry alone holds text of the
    project's, and says so in a second notice after its header: which
    part, and that it is under the project's license (ruled
    2026-12-06); a holder or a license of the tree's own brings the
    notice, an institution alone does not. an institution of '' gives
    a header that goes from the author to the month, which fields()
    reads; the author a file names is kept when the institution
    changes under it; and a copy with no .git keeps the months such a
    header states, in either form. the tree is committed in February
    2001, as the sibling is, so a month that is not read back shows.

    Args:
        own     (Path): an empty directory, for the tree
        flat    (Path): an empty directory, for its copy with no .git
        rels   (tuple): the generated files that carry a c or make header
        git (callable): git as self_test_root sets it up
        gen (callable): the generator under test, from a tree's root

    Returns:
        list: one (name, ok, why) per case
    '''
    mine  = ('--institution', 'Example Geophysics, Anytown',
             '--holder', 'Pat Outsider', '--license', 'MIT')
    (own / 'tools/sibdemo').mkdir(parents=True)
    (own / 'tools/sibdemo/tool.toml').write_text(SIB_TOML)
    git(own, 'init', '-q')
    git(own, 'config', 'user.name', 'Pat Sibling')
    git(own, 'config', 'user.email', 'pat@example.org')
    gen('--author', 'Pat Outsider', *mine, where=own)
    git(own, 'add', '-A')
    git(own, 'commit', '-q', '-m', 'first', date='2001-02-15T12:00:00+0000')
    gen(*mine, where=own)
    git(own, 'add', '-A')
    git(own, 'commit', '-q', '--allow-empty', '-m', 'make gen again')

    now      = datetime.date.today().strftime('%B %Y')
    theirs   = (H.INSTITUTE.split(', ', 1)[1], H.HOLDER, H.LICENSE)
    purpose  = ('the tool registry: every tool, its parameters, its '
                'manual, generated from the tool.toml files.')
    tail     = (' * Updated %s.\n *\n * Copyright 2001 Pat Outsider\n *\n'
                ## REUSE-IgnoreStart: a header under test, not this file's own
                ' * SPDX-License-Identifier: MIT\n'
                ' * SPDX-FileCopyrightText: 2001 Pat Outsider\n'
                ## REUSE-IgnoreEnd
                ' * Provenance: original work.\n' % now)
    ## the end of the registry's header: the note every generated file
    ## carries, alone, or followed by the second notice
    plain    = ' * do not edit; change a tool.toml and regenerate.\n */\n'
    notice   = (plain[:-len(' */\n')] + ' *\n'
                " * the universal options and the code around the tools' "
                'tables (the\n'
                ' * layout of the registry, gb_tool_find and gb_param_find) '
                'are from\n'
                f' * {PKG_NAME}, written into every registry by its '
                'scripts/codegen.py,\n'
                f" * and are under {PKG_NAME}'s license whatever the lines "
                'above state:\n'
                ## REUSE-IgnoreStart: a header under test, not this file's own
                ' * SPDX-License-Identifier: Apache-2.0\n'
                f' * SPDX-FileCopyrightText: 2026 {H.HOLDER}\n'
                ## REUSE-IgnoreEnd
                ' */\n')
    rc, out  = gen('--check', *mine, where=own)
    text     = {rel: (own / rel).read_text() for rel in rels}
    reg      = text['src/cli/tools.c']
    rest     = [text[rel] for rel in rels[1:]] + [reg.replace(notice, '', 1)]
    want     = (f'/* {purpose}\n *\n'
                ' * Written by Pat Outsider, Example Geophysics,\n'
                ' * Anytown, February 2001.\n' + tail)
    cases    = [('--root with --institution, --holder and --license: the '
                 "generated files state them, none of the project's "
                 "outside the registry's second notice, and --check "
                 'passes with the same flags',
                 rc == 0 and reg.startswith(want)
                 and not any(v in t for v in theirs for t in rest),
                 out + reg[:600])]
    head     = H.split(reg, 'c')[1]
    cases.append(('--root with --holder and --license: the registry says '
                  "after its header which part of it is the project's, "
                  "under the project's license",
                  head.endswith(notice), head))
    rc, out  = gen('--check', where=own)
    cases.append(("--root: without the flags the project's values are "
                  'what --check expects, and that tree is stale',
                  rc == 1 and 'STALE src/cli/tools.c' in out, out))
    shutil.copytree(own, flat, ignore=shutil.ignore_patterns('.git'),
                    dirs_exist_ok=True)
    rc, out  = gen('--check', *mine, where=flat)
    cases.append(('--root: a copy with no .git of a tree with its own '
                  'institution keeps the months its headers state',
                  rc == 0, out))

    ## no institution, and no --author: git would name Pat Sibling,
    ## and the header already there names Pat Outsider
    none     = ('--institution', '') + mine[2:]
    rc1, out1 = gen(*none, where=own)
    rc2, out2 = gen('--check', *none, where=own)
    got      = (own / 'src/cli/tools.c').read_text()
    want     = (f'/* {purpose}\n *\n'
                ' * Written by Pat Outsider, February 2001.\n' + tail)
    _, head, _ = H.split(got, 'c')
    cases.append(("--root --institution '': the header goes from the "
                  'author to the month, the author kept, fields() '
                  'reads it, and --check passes',
                  rc1 == 0 and rc2 == 0 and got.startswith(want)
                  and H.fields(head, 'c')[:2] == (purpose, 'original work.'),
                  out1 + out2 + got[:600]))
    shutil.copytree(own, flat, ignore=shutil.ignore_patterns('.git'),
                    dirs_exist_ok=True)
    rc, out  = gen('--check', *none, where=flat)
    cases.append(('--root: a copy with no .git of a tree with no '
                  'institution keeps the months its headers state',
                  rc == 0, out))

    ## which trees carry the second notice: one whose holder or license
    ## is its own. an institution alone leaves both the project's, and
    ## the header then states them for the whole file
    for flags, has in ((('--holder', 'Pat Outsider'), True),
                       (('--license', 'MIT'), True),
                       (('--institution', 'Example Geophysics'), False)):
        rc1, out1 = gen(*flags, where=flat)
        rc2, out2 = gen('--check', *flags, where=flat)
        head      = H.split((flat / 'src/cli/tools.c').read_text(), 'c')[1]
        cases.append((f'--root {flags[0]} alone: the registry carries '
                      + ('the second notice' if has else 'no second notice')
                      + ', and --check passes',
                      rc1 == 0 and rc2 == 0
                      and head.endswith(notice if has else plain),
                      out1 + out2 + head))
    return cases


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--check', action='store_true',
                    help='fail if any committed generated file is stale')
    ap.add_argument('--self-test', action='store_true',
                    help='run --check in a copy of the tracked files with '
                         'no .git, as a source tarball has')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='generate for a sibling tree (ADR 0014): its '
                         'tools/ in, its src/cli and docs/tools out, the '
                         'headers dated from its own git history, the '
                         'whole of it: in a shallow checkout '
                         '(actions/checkout at its default depth of 1) '
                         'they keep the months they state, not checked, '
                         'and the run says so; a tree that is not the '
                         'top of a git checkout of its own keeps them as '
                         'a source tarball does. the universal '
                         "params and the cli prefix stay the core's, and "
                         'python wrappers and completions are not '
                         'generated there')
    ap.add_argument('--author', default=None, metavar='NAME',
                    help='the author a new generated file names; unset, '
                         'git config user.name. a file already written '
                         'keeps its own')
    H.add_owner_flags(ap)
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.author:
        H.set_author(args.author)
    H.use_owner_flags(ap, args)

    out_root  = Path(args.root).resolve() if args.root else repo_root
    if args.root:
        ## a sibling's generated files date from its own history, as
        ## its other files do under stamp_headers.py --root (issue #202).
        ## a shallow checkout has only part of it, so there each header
        ## keeps the months it states, and the run says so
        H.set_root(out_root)
        if H.shallow():
            H.keep_months()
            print(f'codegen: {out_root} is a shallow git checkout, so the '
                  'months its generated headers state are kept, not '
                  'checked against its history; fetch the whole history '
                  '(git fetch --unshallow, or fetch-depth: 0 for '
                  'actions/checkout) to check them', file=sys.stderr)
    check_verbs(repo_root)
    tools     = load_tools(out_root)
    uni_files = {}
    universal = load_universal(uni_files)

    ## a sibling tool must not shadow a core tool: the binaries share
    ## the cli prefix and the user's PATH, so a name collision would
    ## resolve by install order, silently.
    if args.root:
        core_names = {t['name'] for t in load_tools(repo_root)}
        for t in tools:
            if t['name'] in core_names:
                fail(f"sibling tool {t['name']!r} collides with the core "
                     f'registry tool of the same name')

    ## each target as a thunk: a file whose content is about to change
    ## is rendered a second time, dated this month, so the written
    ## header is the one --check computes once the file is dirty.
    targets = {
        'src/cli/tools.c':      lambda: gen_tools_c(tools, universal, out_root, uni_files),
        'src/cli/tools_decl.h': lambda: gen_decl_h(tools, out_root),
        'src/cli/tools.mk':     lambda: gen_mk(tools, out_root),
        'src/cli/tools.cmake':  lambda: gen_cmake(tools, out_root),
        'docs/tools/index.md':  lambda: gen_docs_index(tools, searchable=not args.root,
                                                        root=out_root if args.root else None),
    }
    if not args.root:
        targets[f'python/{PKG_NAME}/tools/__init__.py'] = lambda: gen_python(tools, universal)
        targets[f'python/{PKG_NAME}/fileparams.py']     = lambda: gen_fileparams(tools)
        targets['completions/gb.bash'] = lambda: gen_bash_completion(tools)
        targets['docs/tools/tools.json'] = lambda: gen_tools_json(tools)
        targets['docs/api/c.md']         = lambda: gen_capi(repo_root)
    for t in tools:
        targets[f'docs/tools/{t["name"]}.md'] = (lambda t=t: gen_doc_md(t, sibling=bool(args.root)))

    stale = []
    ## a renamed or deleted tool must not leave its page behind.
    for md in sorted((out_root / 'docs/tools').glob('*.md')) \
            if (out_root / 'docs/tools').exists() else []:
        rel = str(md.relative_to(out_root))
        if rel not in targets:
            if args.check:
                stale.append(rel + ' (orphaned)')
            else:
                md.unlink()
                print(f'removed {rel}')
    for rel, gen in targets.items():
        path = out_root / rel
        have = path.read_text() if path.exists() else None
        want = gen()
        if have == want:
            continue
        if not args.check and have is not None:
            ## the write makes the file dirty, so date it as dirty now;
            ## the same month is what the check after it will compute.
            H.mark_changed(path)
            want = gen()
            if have == want:
                continue
        if args.check:
            stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(want)
            print(f'wrote {rel}')

    if args.check:
        if stale:
            for rel in stale:
                print(f'STALE {rel}: does not match the tool.toml files',
                      file=sys.stderr)
            print('run scripts/codegen.py and commit the result',
                  file=sys.stderr)
            return 1
        print(f'ok: generated files are current '
              f'({len(tools)} tools, {len(universal)} universal params).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
