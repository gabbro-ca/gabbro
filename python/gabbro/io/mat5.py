# MATLAB level 5 MAT-files from Python: numbers, text, cells and structs, read only.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements the MATLAB level 5 MAT-file format, see docs/specs/mat5-v1.md
'''
MATLAB level 5 MAT-files from Python: numbers, text, cells and
structs, read only.

A level 5 MAT-file (what MATLAB's save writes by default, versions 5
to 7) is a 128-byte header and then one data element a variable: a
tag (a type and a byte count) and the data, a whole variable often
deflated. A variable is an array: its flags and class, its
dimensions, its name, then its values, or for a cell array and a
struct its members, each an array again. This module reads numeric,
logical and text arrays, cell arrays and structs, in either byte
order, and nothing else: docs/specs/mat5-v1.md gives every field read
and every refusal. It needs numpy and python's zlib. A version 7.3
MAT-file is HDF5, and gabbro.io.hdf5 reads it.

    from gabbro.io import mat5

    m = mat5.read('coordinates.mat')    # {name: value}
    m['REC_3D_good']                    # a (994, 2) float64 array
    m['rec_pegs'][0, 0]                 # '101': a cell array is an
                                        # object array of its members
    with mat5.open('coordinates.mat') as f:
        f.header            # the header's text
        f.names             # the variables, in the file's order
        f.info['road_1']    # ('double', (37, 2))
        f['road_1']         # its value
        f.notes             # sentences about what was left unread

An array has MATLAB's shape, whatever the order of its bytes in the
file. Text of one row is a str, of more rows a list of str. A struct
of one element is a dict of its fields, of more an object array of
dicts.
'''
import builtins
import os
import zlib

import numpy as np

SPEC       = 'docs/specs/mat5-v1.md'
HEADER     = 128                    # [bytes] the header
TEXT       = 116                    # [bytes] its text
LEVEL_5    = b'MATLAB 5.0 MAT-file'
LEVEL_73   = b'MATLAB 7.3 MAT-file'
VERSION    = 0x0100                 # the header's version word
## the types of a data element (spec sect. 2): numpy's letters for the
## numbers, then the three kinds read apart
TYPES      = {1: 'i1', 2: 'u1', 3: 'i2', 4: 'u2', 5: 'i4', 6: 'u4',
              7: 'f4', 9: 'f8', 12: 'i8', 13: 'u8'}
MATRIX     = 14                     # miMATRIX: an array
COMPRESSED = 15                     # miCOMPRESSED: a deflated element
UTF8       = 16                     # text, UTF-8
UTF16      = 17                     # text, UTF-16
UTF32      = 18                     # text, UTF-32
## the classes of an array (spec sect. 3)
CLASSES    = {1: 'cell', 2: 'struct', 3: 'object', 4: 'char', 5: 'sparse',
              6: 'double', 7: 'single', 8: 'int8', 9: 'uint8', 10: 'int16',
              11: 'uint16', 12: 'int32', 13: 'uint32', 14: 'int64',
              15: 'uint64', 16: 'function handle', 17: 'opaque'}
NUMERIC    = {6: 'f8', 7: 'f4', 8: 'i1', 9: 'u1', 10: 'i2', 11: 'u2',
              12: 'i4', 13: 'u4', 14: 'i8', 15: 'u8'}
CELL, STRUCT, CHAR = 1, 2, 4
COMPLEX    = 0x08                   # flag: an imaginary part follows
LOGICAL    = 0x02                   # flag: the numbers are true and false


class Mat5Error(ValueError):
    pass


def fail(msg):
    raise Mat5Error(msg)


class _Unread:
    '''why an array was not read.'''

    def __init__(self, cls, why):
        self.cls = cls
        self.why = why


def _count(shape):
    n = 1
    for k in shape:
        n *= k
    return n


class File:
    '''a level 5 MAT-file, read whole.

    Attributes:
        path   : the file's name
        header : the text of its header
        order  : the byte order of its numbers, '<' or '>'
        names  : the variables read, in the file's order
        info   : {name: (class, shape)} of each
        unread : {name: why} of the variables not read
        notes  : sentences about what was left unread
    '''

    def __init__(self, path):
        self.path   = os.fspath(path)
        self.notes  = []
        self.info   = {}
        self.unread = {}
        self._vals  = {}
        with builtins.open(self.path, 'rb') as fp:
            buf = fp.read()
        self._head(buf)
        at = HEADER
        while at + 8 <= len(buf):
            at = self._variable(buf, at)
        if at != len(buf):
            fail(f'{self.path}: {len(buf) - at} bytes after the last '
                 f'variable are not a data element: the file is cut short '
                 f'or damaged')

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def names(self):
        return list(self._vals)

    def __contains__(self, name):
        return name in self._vals

    def __getitem__(self, name):
        if name in self._vals:
            return self._vals[name]
        if name in self.unread:
            fail(f'{self.path}: variable {name} is not read: '
                 f'{self.unread[name]} ({SPEC} sect. 1)')
        held = ', '.join(self._vals) or 'none'
        fail(f'{self.path} holds no variable named {name}; its variables '
             f'are: {held}')

    def values(self):
        '''the variables read: {name: value}.'''
        return dict(self._vals)

    ## ---- the header (spec sect. 2) -------------------------------------

    def _head(self, buf):
        if buf.startswith(LEVEL_73):
            fail(f'{self.path}: the file is a version 7.3 MAT-file, which '
                 f'is HDF5 and not the level 5 format; gabbro.io.hdf5 and '
                 f'convert from=hdf5 read it ({SPEC} sect. 2)')
        mark = bytes(buf[126:128])
        if len(buf) < HEADER or mark not in (b'IM', b'MI'):
            fail(f'{self.path}: bytes 127 and 128 are not the letters M '
                 f'and I that close the header of a level 5 MAT-file: the '
                 f'file is not one (a level 4 file has no header and is '
                 f'not read; {SPEC} sect. 2)')
        self.order  = '<' if mark == b'IM' else '>'
        self._end   = 'little' if self.order == '<' else 'big'
        self.header = bytes(buf[:TEXT]).split(b'\0')[0].decode(
            'ascii', 'replace').strip()
        version     = int.from_bytes(buf[124:126], self._end)
        if version != VERSION:
            fail(f'{self.path}: its header states version '
                 f'{version:#06x}, and 0x0100 is the one read '
                 f'({SPEC} sect. 2)')
        sub = bytes(buf[TEXT:124])
        ## the offset of the subsystem data, MATLAB's own: zeros or
        ## blanks when there is none
        self._subsys = None if sub.strip(b' \0') == b'' \
            else int.from_bytes(sub, self._end)

    ## ---- data elements (spec sect. 2) ----------------------------------

    def _u(self, buf, at, n):
        if at + n > len(buf):
            fail(f'{self.path}: a field of {n} bytes at byte {at} of an '
                 f'element runs past its {len(buf)} bytes: the file is '
                 f'cut short or damaged')
        return int.from_bytes(buf[at:at + n], self._end)

    def _tag(self, buf, at):
        '''a tag: (type, bytes of data, where the data starts, where
        the next element starts). a small element keeps its data in
        the tag's second half.'''
        word = self._u(buf, at, 4)
        if word >> 16:
            n = word >> 16
            if n > 4:
                fail(f'{self.path}: a small data element states {n} bytes '
                     f'and holds 4 at most: the file is damaged')
            return word & 0xFFFF, n, at + 4, at + 8
        n = self._u(buf, at + 4, 4)
        if at + 8 + n > len(buf):
            fail(f'{self.path}: an element at byte {at} states {n} bytes '
                 f'of data and {len(buf) - at - 8} follow: the file is '
                 f'cut short or damaged')
        return word, n, at + 8, at + 8 + (n + 7) // 8 * 8

    def _numbers(self, buf, at, what):
        '''the numbers of a subelement, as numpy reads its type, and
        where the next subelement starts.'''
        typ, n, d, nxt = self._tag(buf, at)
        if typ not in TYPES:
            fail(f'{self.path}: {what} is a data element of type {typ}, '
                 f'not numbers: the file is damaged or of a kind not '
                 f'read ({SPEC} sect. 2)')
        dt = np.dtype(self.order + TYPES[typ])
        if n % dt.itemsize:
            fail(f'{self.path}: {what} is {n} bytes of numbers of '
                 f'{dt.itemsize} bytes each: the file is damaged')
        return np.frombuffer(buf, dtype=dt, count=n // dt.itemsize,
                             offset=d), nxt

    def _variable(self, buf, at):
        '''read the variable at a byte of the file; where the next is.'''
        typ, n, d, _ = self._tag(buf, at)
        nxt = d + n
        if at == self._subsys:
            return nxt
        if typ == COMPRESSED:
            try:
                body = zlib.decompress(bytes(buf[d:d + n]))
            except zlib.error as exc:
                fail(f'{self.path}: the variable at byte {at} does not '
                     f'inflate ({exc}): the file is damaged')
            typ, n, d, _ = self._tag(body, 0)
            body = body[d:d + n]
        else:
            body = buf[d:d + n]
        if typ != MATRIX:
            self.notes.append(f'{self.path}: a data element of type {typ} '
                              f'at byte {at} is not an array and is '
                              f'passed')
            return nxt
        name, cls, shape, val = self._array(body, f'the variable at byte '
                                            f'{at}')
        if isinstance(val, _Unread):
            self.unread[name] = val.why
            self.notes.append(f'{self.path}: variable {name} is left '
                              f'unread: {val.why}')
        else:
            self._vals[name] = val
            self.info[name]  = (cls, shape)
        return nxt

    ## ---- arrays (spec sect. 3) -----------------------------------------

    def _array(self, buf, what):
        '''an array element's data: (name, class, shape, value), the
        value an _Unread when its class is not one read.'''
        if len(buf) == 0:
            return '', 'double', (0, 0), np.zeros((0, 0))
        flags, at = self._numbers(buf, 0, f'the flags of {what}')
        if flags.dtype.itemsize != 4 or flags.size < 2:
            fail(f'{self.path}: the flags of {what} are not two 32-bit '
                 f'words: the file is damaged')
        code = int(flags[0]) & 0xFF
        bits = int(flags[0]) >> 8 & 0xFF
        dims, at = self._numbers(buf, at, f'the dimensions of {what}')
        shape    = tuple(int(n) for n in dims)
        raw, at  = self._numbers(buf, at, f'the name of {what}')
        name     = raw.tobytes().split(b'\0')[0].decode('utf-8', 'replace')
        what     = f'variable {name}' if name else what
        cls      = CLASSES.get(code, f'class {code}')
        if any(n < 0 for n in shape):
            fail(f'{self.path}: {what} states the dimensions {shape}: the '
                 f'file is damaged')
        if code in NUMERIC:
            val = self._numeric(buf, at, code, bits, shape, what)
        elif code == CHAR:
            val = self._text(buf, at, shape, what)
        elif code == CELL:
            val = np.empty(_count(shape), dtype=object)
            for k in range(val.size):
                val[k], at = self._member(buf, at, f'member {k + 1} of '
                                          f'{what}')
            val = val.reshape(shape, order='F')
        elif code == STRUCT:
            val = self._struct(buf, at, shape, what)
        else:
            val = _Unread(cls, f'it is of class {cls}; numbers, logicals, '
                               f'text, cell arrays and structs are read')
        return name, cls, shape, val

    def _member(self, buf, at, what):
        '''an array inside a cell or a struct: its value, None with a
        note when its class is not read, and where the next starts.'''
        typ, n, d, nxt = self._tag(buf, at)
        if typ != MATRIX:
            fail(f'{self.path}: {what} is a data element of type {typ}, '
                 f'not an array: the file is damaged')
        _, _, _, val = self._array(buf[d:d + n], what)
        if isinstance(val, _Unread):
            self.notes.append(f'{self.path}: {what} is left as None: '
                              f'{val.why}')
            val = None
        return val, nxt

    def _numeric(self, buf, at, code, bits, shape, what):
        '''numbers of the array's class: the file may hold them in a
        smaller type, which is widened here.'''
        dt        = np.dtype(NUMERIC[code])
        real, at  = self._numbers(buf, at, f'the values of {what}')
        if real.size != _count(shape):
            fail(f'{self.path}: {what} is {" by ".join(map(str, shape))} '
                 f'and holds {real.size} values: the file is damaged')
        val = real.astype(dt)
        if bits & COMPLEX:
            imag, at = self._numbers(buf, at, f'the imaginary part of '
                                     f'{what}')
            if imag.size != real.size:
                fail(f'{self.path}: {what} holds {real.size} real and '
                     f'{imag.size} imaginary values: the file is damaged')
            val = val.astype('c8' if dt == np.dtype('f4') else 'c16')
            val.imag = imag
        if bits & LOGICAL:
            val = val != 0
        return val.reshape(shape, order='F')

    def _text(self, buf, at, shape, what):
        '''a text array: a str for one row or none, a list of str for
        more.'''
        typ, n, d, _ = self._tag(buf, at) if at < len(buf) else (2, 0, 0, 0)
        raw  = bytes(buf[d:d + n])
        rows = shape[0] if shape else 0
        cols = _count(shape[1:]) if shape else 0
        if typ == UTF8:
            ## characters of one to four bytes: taken apart first, so
            ## that rows are cut between characters
            text  = raw.decode('utf-8', 'replace')
            code  = 'utf-32-le'
            units = np.array([ord(c) for c in text], dtype='<u4')
            if rows > 1 and units.size != rows * cols:
                fail(f'{self.path}: {what} is text of {rows} rows in a '
                     f'coding of varying width, which has no rows to cut: '
                     f'not read ({SPEC} sect. 3)')
        elif typ in (1, 2):
            code  = 'latin-1'
            units = np.frombuffer(raw, dtype='u1')
        elif typ in (3, 4, UTF16):
            code  = 'utf-16-le' if self.order == '<' else 'utf-16-be'
            units = np.frombuffer(raw, dtype=self.order + 'u2')
        elif typ in (5, 6, UTF32):
            code  = 'utf-32-le' if self.order == '<' else 'utf-32-be'
            units = np.frombuffer(raw, dtype=self.order + 'u4')
        else:
            fail(f'{self.path}: the characters of {what} are a data '
                 f'element of type {typ}, which is not text: the file is '
                 f'damaged')
        if rows <= 1:
            return units.tobytes().decode(code, 'replace')
        if units.size != rows * cols:
            fail(f'{self.path}: {what} is {rows} by {cols} characters and '
                 f'holds {units.size}: the file is damaged')
        grid = units.reshape((rows, cols), order='F')
        return [np.ascontiguousarray(row).tobytes().decode(code, 'replace')
                for row in grid]

    def _struct(self, buf, at, shape, what):
        '''a struct: a dict of its fields when it has one element, an
        object array of dicts otherwise.'''
        width, at = self._numbers(buf, at, f'the field name length of '
                                  f'{what}')
        raw, at   = self._numbers(buf, at, f'the field names of {what}')
        width     = int(width[0]) if width.size else 0
        raw       = raw.tobytes()
        if width <= 0 or len(raw) % width:
            if raw:
                fail(f'{self.path}: the field names of {what} are '
                     f'{len(raw)} bytes in names of {width}: the file is '
                     f'damaged')
            width = 1
        names = [raw[k:k + width].split(b'\0')[0].decode('utf-8', 'replace')
                 for k in range(0, len(raw), width)]
        out   = np.empty(_count(shape), dtype=object)
        for k in range(out.size):
            one = {}
            for field in names:
                one[field], at = self._member(buf, at, f'field {field} of '
                                              f'{what}')
            out[k] = one
        if out.size == 1:
            return out[0]
        return out.reshape(shape, order='F')


def open(path):                     # noqa: A001, the module's verb
    '''read a level 5 MAT-file.

    Args:
        path (str): the file

    Returns:
        (File): its variables, their classes and shapes, and the notes
    '''
    return File(path)


def read(path):
    '''the variables of a level 5 MAT-file.

    Args:
        path (str): the file

    Returns:
        (dict): {name: value} of every variable read
    '''
    return File(path).values()
