# RSF from Python, with zero-copy arrays.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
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
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
RSF from Python, with zero-copy arrays.

This is a second, independent implementation of the format that
`src/libgb/` implements in C. That is deliberate and it has a price,
both recorded in ADR 0009.

The short version: an RSF file is an ASCII header plus a raw binary
binary, and NumPy already has the fast path for the second half. Going
through C to hand a buffer back to `np.memmap` would add a build
dependency and a compiled artifact per platform without making the
array access any faster. The cost is that the header grammar exists
twice and can drift, which is why `tests/io/crosscheck.py` runs both
implementations over the same files and asserts they agree.

**Axis order is the footgun.** The on-disk convention is that axis 1
varies fastest. NumPy's convention is that the *last* axis varies
fastest. So `shape` is reversed relative to `n1, n2, n3`, and
`rsf_shape` is there for when you want the on-disk order. Getting this
wrong makes every downstream bug a transpose.

    import gabbro.io.rsf as rsf

    f = rsf.open('shots.rsf')
    f.shape            # (n3, n2, n1)  numpy order
    f.rsf_shape        # (n1, n2, n3)  on-disk order
    f.axes[0]          # Axis for n1, whatever the numpy order says
    arr = f[:, :, 100:400]           # a view, no copy
'''
import builtins
import math
import os
import re
import sys
import warnings
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import numpy as np

SEPARATOR  = b'\x0c\x0c\x04'
MAX_DIM    = 9
HEADER_MAX = 1 << 20        # [bytes] GB_HDR_MAX, the C reader's buffer
KEY_MAX    = 256            # [chars] a longer key is prose to the C reader
INT_MAX    = 1 << 31        # the C reader's int; a count past it is refused
INT64_MAX  = (1 << 63) - 1  # the C reader's int64_t; a shape past it is refused

## data_format to a numpy dtype. '=' is host order, which is what
## native_ means; '>' is big-endian, which is what xdr_ means.
DTYPES = {
    'native_float':   np.dtype('=f4'),
    'native_int':     np.dtype('=i4'),
    'native_complex': np.dtype('=c8'),
    'native_uchar':   np.dtype('=u1'),
    'xdr_float':      np.dtype('>f4'),
    'ascii_float':    np.dtype('=f4'),   # nominal; the binary is text
}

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
_INT = re.compile(r'-?[0-9]+')

## a line binds only when its first non-blank character opens a
## key= token, as src/libgb/hdr.c classifies it: a line that opens
## with prose and carries tokens later is another program's command
## line, kept as history and bound to nothing, and a '# ' line is
## gabbro's own stamp (docs/specs/rsf-v1.md).
_KEY_AT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*[ \t]*=')


class RsfLayoutWarning(UserWarning):
    '''binary='beside' was asked for; filter this to silence it.'''


class RsfError(Exception):
    pass


@dataclass(frozen=True)
class Axis:
    n:     int
    d:     float = 1.0
    o:     float = 0.0
    label: str   = None
    unit:  str   = None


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
    would cut the token there.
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
                out[key] = raw
    return out


def _decode(raw):
    '''header bytes as text: UTF-8, which is what both gabbro writers
    emit, with latin-1 as the fallback so a byte from an older tool
    reads as one character rather than as a refusal.'''
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('latin-1')


def _read_header(path):
    '''header text and the binary offset, when the binary is inline,
    read from the front of the file only as far as the separator
    (review 2026-10-08): opening a packed file costs its header, not
    its size. a header that runs past the cap with no separator in it
    is refused there, without reading on to find where it ends.'''
    raw = bytearray()
    sep = len(SEPARATOR)
    with builtins.open(path, 'rb') as fh:
        while True:
            chunk = fh.read(1 << 16)    # [bytes] one read of the header
            start = max(0, len(raw) - sep + 1)
            raw  += chunk
            idx   = raw.find(SEPARATOR, start)
            if idx >= 0:
                _cap_guard(path, raw, idx + sep)
                return _decode(bytes(raw[:idx])), idx + sep
            if not chunk:
                _cap_guard(path, raw, None)
                return _decode(bytes(raw)), None
            if len(raw) > HEADER_MAX:
                raise RsfError(f'{path}: the header runs past {HEADER_MAX} '
                               f'bytes, the 1 MiB cap the readers share')


def _cap_guard(path, raw, inline):
    '''the C reader buffers a header in HEADER_MAX bytes: a packed
    header must fit there with its separator, and a split header file
    past it is parsed only up to it. both are refused here by name, so
    no header the C tools cannot read whole reads under python.'''
    used = len(raw) if inline is None else inline
    if used > HEADER_MAX:
        raise RsfError(f'{path}: the header runs {used} bytes, past the '
                       f'{HEADER_MAX}-byte (1 MiB) cap the readers share')


def _int_value(path, key, text):
    '''an integer header value, refused by name when it is not one or
    does not fit the C reader's int; what that reader falls back from
    silently is a typo here, not a shape.'''
    body = text
    if not _INT.fullmatch(body):
        raise RsfError(f'{path}: {key}={text!r} is not an integer')
    if len(body.lstrip('-')) > 10 or not -INT_MAX <= int(body) < INT_MAX:
        raise RsfError(f'{path}: {key}={body} does not fit a 32-bit '
                       f'integer')
    return int(body)


def _num(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


class RsfFile:
    def __init__(self, path):
        self.path = Path(path)
        text, inline = _read_header(self.path)

        self.header = parse_header(text)
        self._text = text
        self.data_format = self.header.get('data_format', 'native_float')
        if self.data_format not in DTYPES:
            raise RsfError(f'unsupported data_format {self.data_format!r}')
        self.dtype = DTYPES[self.data_format]

        ndim = 0
        for i in range(1, MAX_DIM + 1):
            v = self.header.get(f'n{i}')
            if v is None:
                continue
            if _int_value(path, f'n{i}', v) < 0:
                raise RsfError(f'{path}: n{i}={v.strip()} is negative; an '
                               f'axis holds zero or more samples')
            ndim = i
        if ndim == 0:
            raise RsfError(f'{path}: header declares no axes')

        self.axes = tuple(
            Axis(n=int(self.header.get(f'n{i}', 1)),
                 d=_num(self.header.get(f'd{i}'), 1.0),
                 o=_num(self.header.get(f'o{i}'), 0.0),
                 label=self.header.get(f'label{i}'),
                 unit=self.header.get(f'unit{i}'))
            for i in range(1, ndim + 1))

        ## esize is recorded but the format's width is what is read;
        ## an integer esize that disagrees is refused by name, as the C
        ## reader refuses it at open, since a raw copy must not change
        ## it. a value that is not an integer is ignored by both; ascii
        ## has no fixed width and its esize is held to nothing.
        esize  = self.header.get('esize', '')
        stated = int(esize) if _INT.fullmatch(esize) else None
        if (stated is not None and stated != self.dtype.itemsize
                and self.data_format != 'ascii_float'):
            raise RsfError(f'{path}: esize={stated} disagrees with '
                           f'{self.data_format}, {self.dtype.itemsize} bytes '
                           f'per element')
        if self.data_format == 'ascii_float':
            self.esize = 0
        else:
            self.esize = stated if stated and stated > 0 else self.dtype.itemsize

        ## the C reader's shape guard, at open as there: an element
        ## count past int64 is refused, and so is a byte count for a
        ## format of fixed width (rsf-v1.md, the hostile headers).
        count = 1
        for a in self.axes:
            count *= a.n
        if count > INT64_MAX:
            raise RsfError(f'{path}: the product of n1..n{ndim} overflows '
                           f'int64')
        if count * self.esize > INT64_MAX:
            raise RsfError(f'{path}: the byte count of n1..n{ndim} at '
                           f'{self.esize} bytes per element overflows int64')

        self._inline_offset = inline
        self._binary_path  = None if inline is not None else self._binary_file()
        self._array = None

    ## ---- binary location ------------------------------------------

    def _binary_file(self):
        in_val = self.header.get('in')
        if in_val is None:
            raise RsfError(f'{self.path}: header has no in= key')
        if in_val == 'stdin':
            raise RsfError(f'{self.path}: in=stdin but no binary separator')
        p = Path(in_val)
        ## a relative in= is resolved against the header's own
        ## directory, so that moving the pair together keeps it working.
        return p if p.is_absolute() else self.path.parent / p

    @property
    def binary_path(self):
        '''the binary, or the header file itself when inline.'''
        return self._binary_path or self.path

    @property
    def binary_offset(self):
        return self._inline_offset or 0

    ## ---- shape ------------------------------------------------------

    @property
    def history(self):
        '''the provenance lines of the header: the lines that start
        with the "# " stamp convention, oldest first. prose to the
        parser, but the part of the header a conversion carries.'''
        return [line.rstrip() for line in self._text.split('\n')
                if line.startswith('# ')]

    @property
    def rsf_shape(self):
        '''(n1, n2, ...) as the file states it, axis 1 fastest.'''
        return tuple(a.n for a in self.axes)

    @property
    def shape(self):
        '''numpy order: reversed, so the last axis is the fast one.'''
        return tuple(a.n for a in reversed(self.axes))

    @property
    def size(self):
        n = 1
        for a in self.axes:
            n *= a.n
        return n

    @property
    def ndim(self):
        return len(self.axes)

    ## ---- data --------------------------------------------------------

    @property
    def array(self):
        '''the binary as a numpy array in numpy axis order.

        Memory-mapped and read-only for the fixed-width formats, so
        slicing costs nothing and a file larger than memory is fine.
        ascii_float has no fixed element width, so it is parsed once
        and held; that is not zero-copy and cannot be.
        '''
        if self._array is None:
            self._array = self._load()
        return self._array

    def _load(self):
        if self.data_format == 'ascii_float':
            with builtins.open(self.binary_path, 'rb') as fh:
                fh.seek(self.binary_offset)
                text = fh.read().decode('latin-1')
            flat = np.array(text.split(), dtype='=f4')
            if flat.size < self.size:
                raise RsfError(f'{self.path}: binary holds {flat.size} '
                               f'elements, header declares {self.size}')
            return flat[:self.size].reshape(self.shape)

        ## exactly the bytes the header declares, as the C guard has
        ## it: a longer binary is a header describing some other file.
        want = self.size * self.dtype.itemsize
        have = os.path.getsize(self.binary_path) - self.binary_offset
        if have != want:
            where = '(inline)' if self._binary_path is None else self.binary_path
            raise RsfError(
                f"{self.path}: binary '{where}' holds {have} bytes, header "
                f'declares {want}')

        return np.memmap(self.binary_path, dtype=self.dtype, mode='r',
                         offset=self.binary_offset, shape=self.shape)

    def __getitem__(self, key):
        return self.array[key]

    def __array__(self, dtype=None, copy=None):
        '''numpy's array protocol: the read-only map itself unless a
        dtype or copy=True asks for new memory, which is then
        writable; copy=False refuses a conversion that would copy.'''
        a = self.array
        if dtype is not None and np.dtype(dtype) != a.dtype:
            if copy is False:
                raise ValueError(f'{self.path}: reading {a.dtype} as '
                                 f'{np.dtype(dtype)} needs a copy')
            return a.astype(dtype)
        if copy:
            return np.array(a, copy=True)
        return a

    def close(self):
        arr = self._array
        self._array = None
        if isinstance(arr, np.memmap):
            del arr

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __repr__(self):
        return (f'<RsfFile {self.path.name} shape={self.shape} '
                f'{self.data_format}>')


def open(path):
    '''open an RSF file. the header is read now, the binary lazily.'''
    return RsfFile(path)


## ---- writing ---------------------------------------------------------

def _fmt(v):
    '''shortest decimal that reads back as the same value.

    python's repr is already shortest-round-trip. the adjustment is
    that an integral float reprs as "100.0" where the C writer emits
    "100"; both parse identically, and matching keeps diffs between the
    two implementations quiet. see ADR 0006.

    Two cases the integral shortcut gets wrong, both found by the
    property suite rather than by the corpus, which contains neither:

    -0.0 is integral, and int(-0.0) is 0, so the shortcut would write
    "0" and lose the sign. The C writer keeps it, so this was real
    drift between the two implementations.

    inf and nan are not integral and int() raises on them outright.
    The writer emits them rather than rejecting them, per ADR 0006, so
    they have to survive.
    '''
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    f = float(v)
    if not math.isfinite(f):
        return repr(f)                          # inf, -inf, nan
    if f == 0.0:
        return '-0' if math.copysign(1.0, f) < 0 else '0'
    if f == int(f) and abs(f) < 1e16:
        return str(int(f))
    r = repr(f)
    ## repr is shortest round-trip but switches to exponent form for
    ## the very small and the very large; gabbro never writes that
    ## form (ADR 0006, amended 2026-09-03). Decimal re-lays the same
    ## digits out positionally, exactly, matching the C writer.
    if 'e' in r:
        return format(Decimal(r), 'f')
    return r


def _quote(s):
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


def create(path, axes, dtype='float32', data_format=None, keys=None,
           pack=None, binary=None, history=None):
    '''write a header and return a writer whose .array you fill.

    where the binary goes is the one rule every writer shares (the
    tools' pack= and binary=, docs/getting-started.md): pack=True is
    one self-contained file; otherwise the header is at `path` and
    the binary sits in the GB_DATAPATH mirror, and with no GB_DATAPATH
    the call is refused; binary='beside' is the rare escape that puts
    `<path>@` next to the header, and says so.

    history is a prose line (or list of lines) written ahead of the
    keys, the "# tool version params < inputs" stamp of the C tools;
    prose parses as nothing, so a reader is unaffected.

    used as `with rsf.create(...) as w:`, a block that raises removes
    the header and the binary the writer made.
    '''
    return RsfWriter(path, axes, dtype, data_format, keys, pack, binary,
                     history)


class RsfWriter:
    def __init__(self, path, axes, dtype, data_format, keys,
                 pack=None, binary=None, history=None):
        self.history = ([history] if isinstance(history, str)
                        else list(history or []))
        self.path = Path(path)
        self.axes = tuple(
            a if isinstance(a, Axis) else Axis(*a) if isinstance(a, tuple)
            else Axis(n=int(a)) for a in axes)

        if data_format is None:
            dt = np.dtype(dtype)
            for name, cand in DTYPES.items():
                if name != 'ascii_float' and cand == dt:
                    data_format = name
                    break
            else:
                raise RsfError(f'no data_format for dtype {dt}')
        if data_format == 'ascii_float':
            raise RsfError("data_format='ascii_float' has no fixed element "
                           "width and this writer maps a binary; write a "
                           "binary format and run dd data_format=ascii_float")
        if data_format not in DTYPES:
            raise RsfError(f'unsupported data_format {data_format!r}')
        self.data_format = data_format
        self.dtype = DTYPES[data_format]
        self.keys  = dict(keys or {})

        for i, a in enumerate(self.axes, start=1):
            if a.n <= 0:
                raise RsfError(f'axis {i} has n={a.n}; every axis needs '
                               f'at least one sample')
        if pack is not None and binary is not None:
            raise RsfError('pack= and binary= are one choice; pass one')
        if binary is not None and binary != 'beside':
            raise RsfError("binary= takes 'beside' and nothing else; "
                           "a packed file is pack=True")
        root = os.environ.get('GB_DATAPATH')
        if binary == 'beside':
            self.binary = self.path.with_name(self.path.name + '@')
            self.in_val = self.binary.name
            warnings.warn(f'{self.path}: binary=beside: the binary will '
                          f'sit next to the header as a second file; a '
                          f'packed file (pack=True) is one file and cannot '
                          f'be orphaned', RsfLayoutWarning, stacklevel=3)
        elif pack:
            self.binary = None
            self.in_val = 'stdin'
        else:
            if not root:
                raise RsfError(
                    f"no GB_DATAPATH for the binary of '{path}': set "
                    f"GB_DATAPATH to a scratch directory, or pack=True "
                    f"for one self-contained file (binary='beside' puts "
                    f"it next to the header)")
            from .. import datapath
            try:
                self.binary, note = datapath.mirror(self.path, root)
            except ValueError as exc:
                raise RsfError(str(exc)) from None
            self.in_val = str(self.binary)
            if note:
                warnings.warn(f'{self.path}: {note}', RsfLayoutWarning,
                              stacklevel=3)

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_header()
        nbytes = int(np.prod(self.shape)) * self.dtype.itemsize
        if self.binary is None:
            ## packed: the header text, a blank line, the separator,
            ## then the binary, exactly the bytes a tool writes to a
            ## pipe. the file is sized first so the map can be r+.
            with builtins.open(self.path, 'ab') as f:
                f.write(b'\n' + SEPARATOR)
                off = f.tell()
            with builtins.open(self.path, 'r+b') as f:
                f.truncate(off + nbytes)
            self._array = np.memmap(self.path, dtype=self.dtype, mode='r+',
                                    offset=off, shape=self.shape)
        else:
            self._array = np.memmap(self.binary, dtype=self.dtype,
                                    mode='w+', shape=self.shape)

    @property
    def shape(self):
        return tuple(a.n for a in reversed(self.axes))

    @property
    def array(self):
        return self._array

    def __setitem__(self, key, value):
        self._array[key] = value

    def _write_header(self):
        out = []
        ## history prose first, then free keys, shape last: later
        ## assignments win, so the declared shape cannot be shadowed
        ## by a stray key.
        for line in self.history:
            if '\n' in line:
                raise RsfError('a history line is one line')
            out.append(line)
        for k, v in self.keys.items():
            out.append(f'{k}={_quote(v)}' if isinstance(v, str)
                       else f'{k}={_fmt(v)}')
        for i, a in enumerate(self.axes, start=1):
            out.append(f'n{i}={a.n}')
            out.append(f'd{i}={_fmt(a.d)}')
            out.append(f'o{i}={_fmt(a.o)}')
            if a.label is not None:
                out.append(f'label{i}={_quote(a.label)}')
            if a.unit is not None:
                out.append(f'unit{i}={_quote(a.unit)}')
        out.append(f'esize={self.dtype.itemsize}')
        out.append(f'data_format={_quote(self.data_format)}')
        out.append(f'in={_quote(self.in_val)}')
        self.path.write_text('\n'.join(out) + '\n', encoding='utf-8')

    def close(self):
        if self._array is not None:
            self._array.flush()
            self._array = None

    def discard(self):
        '''drop what this writer made, the header and a binary of its
        own: a block that failed must not leave a full-size file of
        zeros under a healthy header, which a reader takes for data
        (the C tools' gb_discard).'''
        self._array = None
        for p in (self.path, self.binary):
            if p is not None:
                Path(p).unlink(missing_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, kind, *exc):
        if kind is not None:
            self.discard()
        else:
            self.close()
        return False
