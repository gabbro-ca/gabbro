# the rsf header grammar, once: what the C reader binds, bound here.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
the rsf header grammar, once: what the C reader binds, bound here.

The reader (io/rsf.py), the flow engine's task key (flow/cache.py),
gb orphans (datapath.py), gb lineage and gb repro all have to agree on
what a header says, and in particular on which binary an in= names.
Each once carried its own rule, and they drifted: the key read in=
anywhere on any line where the reader binds only a line whose first
token is a key, and the key refused any non-ASCII byte where the
reader decodes it (review 2026-10-10, P1 and P2). This module is the
one grammar, mirrored from src/libgb/hdr.c and held to it by
tests/io/crosscheck.py; every other module imports it and parses
nothing of its own. Standard library only, so the flow engine's rule
(ADR 0008) holds.
'''
import re

SEPARATOR  = b'\x0c\x0c\x04'
MAX_DIM    = 9                # GB_MAX_DIM, the axes both readers hold
HEADER_MAX = 1 << 20          # [bytes] GB_HDR_MAX, the C reader's buffer
KEY_MAX    = 256              # [chars] a longer key is prose to the C reader

## the C grammar (src/libgb/hdr.c), mirrored: a key is a run of key
## characters less any leading digits, starting where no key character
## precedes it; blanks may sit around the "="; a value is a quoted body
## or a bare run to the next C-locale whitespace. the lookbehind is
## what keeps the scan linear: no position inside a word can start a
## key, so a prose word costs one pass, not one pass per character.
_TOKEN = re.compile(r'''
    (?<![A-Za-z0-9_]) [0-9]*
    ([A-Za-z_][A-Za-z0-9_]*)        # key
    [ \t]*=[ \t]*
    ( "(?:[^"\\]|\\.)*"
    | '(?:[^'\\]|\\.)*'
    | [^ \t\n\v\f\r]+ )
''', re.VERBOSE)

## a line binds only when its first non-blank character opens a
## key= token, as src/libgb/hdr.c classifies it: a line that opens
## with prose and carries tokens later is another program's command
## line, kept as history and bound to nothing, and a '# ' line is
## gabbro's own stamp (docs/specs/rsf-v1.md).
_KEY_AT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*[ \t]*=')

## the axis keys, for the structural test below.
_AXES = tuple(f'n{i}' for i in range(1, MAX_DIM + 1))

## a value the grammar reads back from a bare token as itself: not
## empty, no C-locale whitespace, no quote to open it (gb_hdr_value_bare)
_BARE = re.compile(r'''[^ \t\n\v\f\r"'][^ \t\n\v\f\r]*''')


class RsfError(Exception):
    pass


class Bare(str):
    '''a header value the header gave bare, a str of the same text. a
    writer handed it back writes it bare again, as it was read, so a
    key carried from one header to the next keeps its form (issue
    #708); any other str is written quoted.'''
    __slots__ = ()


def is_bare(v):
    '''whether v is to be written bare: a Bare that is still one bare
    token, as every value the reader takes from a bare token is.'''
    return isinstance(v, Bare) and _BARE.fullmatch(v) is not None


def _unescape(body, quote):
    out, i = [], 0
    while i < len(body):
        if body[i] == '\\' and i + 1 < len(body) and body[i + 1] in ('\\', quote):
            out.append(body[i + 1])
            i += 2
        else:
            out.append(body[i])
            i += 1
    return ''.join(out)


def parse_header(text):
    '''key/value bindings, last assignment winning.

    A header is both metadata and a provenance log: each tool appends
    its command line, so a key may be assigned many times and the final
    binding is the effective one. Prose that parses as nothing is
    skipped rather than rejected. Matched one line at a time, so an
    unterminated quote spoils at most its own line; a line ends at a
    newline and nothing else, as in the C reader, so a form feed or a
    carriage return inside a quoted value stays inside it. A NUL byte
    is refused by name: a header is text, and the C reader's strings
    would cut the token there. A value read from a bare token is a
    Bare, a str of its text that a writer writes bare again.
    '''
    at = text.find('\x00')
    if at >= 0:
        raise RsfError(f'header holds a NUL byte at offset {at}; a header '
                       f'is text')
    out = {}
    for line in text.split('\n'):
        lead = line.lstrip(' \t')
        if lead.startswith('# ') or not _KEY_AT.match(lead):
            continue
        for key, raw in _TOKEN.findall(line):
            if len(key) >= KEY_MAX:
                continue
            if raw[:1] in ('"', "'") and raw[-1:] == raw[:1] and len(raw) >= 2:
                out[key] = _unescape(raw[1:-1], raw[0])
            else:
                out[key] = Bare(raw)
    return out


def decode(raw):
    '''header bytes as text: UTF-8, which is what both gabbro writers
    emit, with latin-1 as the fallback so a byte from an older tool
    reads as one character rather than as a refusal.'''
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('latin-1')


def is_header(hdr):
    '''whether parsed bindings carry the structure a real header
    cannot lack: an axis (any of n1..n9, as the reader opens it)
    bound alongside in= (ADR 0026). this is what keeps a text file
    that merely mentions in= from being treated as a header, and it
    tightens on structure only, never on the binary's state. esize
    and data_format are not asked for: both readers take a header
    with neither as native_float, so the engine follows its binary
    too (ADR 0026, the amendment of 2026-12-02; issue #164).'''
    return any(k in hdr for k in _AXES) and 'in' in hdr


def in_value(text):
    '''the in= binding of a header's text, unquoted, or None when it
    binds none: the reader's own rule, so the engine, gb orphans and
    the reader never disagree about which binary a header names.'''
    return parse_header(text).get('in')
