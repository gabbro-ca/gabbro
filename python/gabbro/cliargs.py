# the argument grammar the C front end validates, bound in python.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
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

    from gabbro import cliargs
    opt, pos = cliargs.parse_args(argv, bools={'fill'}, fail=fail,
                                  doc=__doc__)
    line     = cliargs.stamp('wiggle', opt, files)

Run as a module, a tool has no manual page of its own, so --help
and -h print the module's docstring and exit (review 2026-10-10,
P15); the launcher renders the manual for `gb <tool> --help`.
'''
import os
import re

## the options every tool honours (gabbro-tool-1.md); the bools among
## them never take the next token.
UNIVERSAL_BOOLS = {'pack', 'verbose'}
UNIVERSAL       = UNIVERSAL_BOOLS | {'input', 'output', 'out', 'binary'}

## what the C stamp leaves out of the history line (gbcli.c): none of
## these is a parameter of the computation.
STAMP_SKIP = {'input', 'output', 'out', 'pack', 'binary'}

_KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def _is_long(tok):
    '''--name, as the C front end has it: a bare -- is a value.'''
    return tok.startswith('--') and len(tok) > 2


def _fail(msg):
    raise ValueError(msg)


def parse_args(argv, bools=(), known=None, fail=_fail, doc=None):
    '''(options dict, positionals) from argv under the C grammar.

    Args:
        argv:  the tool's arguments, the program name already gone
        bools: the tool's bool parameter names; a bool never takes
               the next token, any other --key takes it unless it is
               itself a long option
        known: the tool's other parameter names, when an unknown
               --key should be refused here (the C front end refuses
               it first for a launched tool); None binds anything
        fail:  called with the message on a refusal
        doc:   the text --help and -h print before exiting 0, as the
               C front end accepts them; None refuses them like any
               unknown option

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
    return opt, pos


def stamp(prog, opt, inputs):
    '''the history line the C tools write (rsf-v1.md, the gabbro
    history line): the tool, its version, every parameter as name:value
    with any = turned to : and any newline or tab a space, then the
    inputs after a <. The universal options and the output are left
    out, as the C stamp leaves them out.'''
    ver = os.environ.get('GB_TOOL_VERSION', '0.0.0')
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
