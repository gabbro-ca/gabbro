#!/usr/bin/env python3
# the level 5 MAT-file suite: files written from the spec and by scipy, read back, and every refusal by name.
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
the level 5 MAT-file suite: files written from the spec and by scipy,
read back, and every refusal by name.

Two kinds of file are read. The first is made here, by a small writer
of the suite's own written from the same description as the reader
(docs/specs/mat5-v1.md), which lets a case choose every field: the
byte order, the type a variable's numbers are stored in, whether it
is deflated, and the damage. The second is the fixture scipy saved
(tests/io/mat5, MANIFEST.json), so that the writer here and the
reader cannot share one misreading. The reader is held to the values,
shapes, classes and sentences of the spec.

    python3 -B tests/io/test_mat5.py
'''
import hashlib
import json
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))
sys.path.insert(0, str(HERE / 'mat5'))

import fixture_def as fdef                                    # noqa: E402

from gabbro.io import mat5                                    # noqa: E402

FIXTURES = HERE / 'mat5'
CHECKS   = 0
FAILED   = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def opens(path):
    '''the sentence mat5.open refuses a file with, or None.'''
    try:
        mat5.open(path)
    except mat5.Mat5Error as exc:
        return str(exc)
    return None


def equal(a, b):
    '''are two values, as the reader returns them, the same: type,
    shape and every member.'''
    if isinstance(a, dict) or isinstance(b, dict):
        return isinstance(a, dict) and isinstance(b, dict) \
            and list(a) == list(b) and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, (str, list)) or isinstance(b, (str, list)):
        return type(a) is type(b) and a == b
    if a is None or b is None:
        return a is b
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape or a.dtype != b.dtype:
        return False
    if a.dtype == object:
        return all(equal(x, y) for x, y in zip(a.ravel(), b.ravel()))
    return bool(np.array_equal(a, b))


## ---- the suite's own writer, from the spec -------------------------

TYPE  = {'i1': 1, 'u1': 2, 'i2': 3, 'u2': 4, 'i4': 5, 'u4': 6, 'f4': 7,
         'f8': 9, 'i8': 12, 'u8': 13}
CLASS = {'f8': 6, 'f4': 7, 'i1': 8, 'u1': 9, 'i2': 10, 'u2': 11, 'i4': 12,
         'u4': 13, 'i8': 14, 'u8': 15}


class Writer:
    '''a level 5 MAT-file built in memory.

    Args:
        order    : '<' or '>', the byte order of every number
        compress : deflate each variable, as save does by default
        small    : use the small data element form where it fits
    '''

    def __init__(self, order='<', compress=False, small=True):
        self.order    = order
        self.end      = 'little' if order == '<' else 'big'
        self.compress = compress
        self.small    = small
        self.parts    = []

    def tag(self, typ, data, small=None):
        '''a data element: the small form when its data is 1 to 4
        bytes, else the tag and the data padded to 8 bytes.'''
        data  = bytes(data)
        small = self.small if small is None else small
        if small and 0 < len(data) <= 4:
            return (len(data) << 16 | typ).to_bytes(4, self.end) \
                + data.ljust(4, b'\0')
        return typ.to_bytes(4, self.end) + len(data).to_bytes(4, self.end) \
            + data + b'\0' * (-len(data) % 8)

    def nums(self, arr, kind):
        '''numbers as a data element of the type kind names, in
        column order.'''
        arr = np.asarray(arr)
        return self.tag(TYPE[kind], arr.astype(self.order + kind).tobytes(
            order='F'))

    def matrix(self, name, code, shape, body, bits=0, dims_kind='i4'):
        '''an array element: flags, dimensions, name, then its body.'''
        flags = np.array([bits << 8 | code, 0], dtype=self.order + 'u4')
        return self.tag(14, self.tag(6, flags.tobytes(), small=False)
                        + self.nums(np.array(shape), dims_kind)
                        + self.tag(1, name.encode())
                        + body, small=False)

    def numeric(self, name, arr, store=None, logical=False):
        '''a numeric array, its numbers stored as given or in a
        smaller type; complex when the array is.'''
        arr  = np.asarray(arr)
        cplx = arr.dtype.kind == 'c'
        kind = ('f4' if arr.dtype == np.complex64 else 'f8') if cplx \
            else 'u1' if arr.dtype == bool else arr.dtype.str[1:]
        store = store or kind
        body  = self.nums(arr.real if cplx else arr, store)
        if cplx:
            body += self.nums(arr.imag, store)
        bits  = (0x08 if cplx else 0) | (0x02 if logical or arr.dtype
                                         == bool else 0)
        return self.matrix(name, CLASS[kind], arr.shape, body, bits=bits)

    def text(self, name, val, coding='u2'):
        '''a text array from a str or a list of rows of one length.'''
        rows = [val] if isinstance(val, str) else list(val)
        ncol = len(rows[0]) if rows else 0
        if coding == 'utf8':
            body = self.tag(16, ''.join(rows).encode('utf-8'))
            ncol = len(''.join(rows).encode('utf-8'))
        else:
            grid = np.array([[ord(c) for c in r] for r in rows],
                            dtype=np.int64).reshape(len(rows), ncol)
            body = self.nums(grid, coding)
        shape = (len(rows), ncol) if ncol else (0, 0)
        return self.matrix(name, 4, shape, body)

    def value(self, name, val):
        '''any value the reader returns, as an element.'''
        if isinstance(val, bytes):
            return val
        if isinstance(val, (str, list)):
            return self.text(name, val)
        if isinstance(val, dict):
            return self.struct(name, [val], (1, 1))
        val = np.asarray(val)
        if val.dtype == object:
            body = b''.join(self.value('', v)
                            for v in val.ravel(order='F'))
            return self.matrix(name, 1, val.shape, body)
        return self.numeric(name, val)

    def struct(self, name, items, shape, width=32):
        '''a struct array of dicts that share their fields.'''
        fields = list(items[0]) if items else []
        names  = b''.join(f.encode().ljust(width, b'\0') for f in fields)
        body   = self.tag(5, np.array([width],
                                      dtype=self.order + 'i4').tobytes())
        body  += self.tag(1, names)
        for one in items:
            for f in fields:
                body += self.value('', one[f])
        return self.matrix(name, 2, shape, body)

    def add(self, name, val, compress=None, **kw):
        '''append a variable; kw goes to numeric() or text().'''
        if kw.get('coding'):
            elem = self.text(name, val, **kw)
        elif kw:
            elem = self.numeric(name, val, **kw)
        else:
            elem = self.value(name, val)
        self.raw(elem, compress)

    def raw(self, elem, compress=None):
        '''append an element as it stands, deflated or not.'''
        if self.compress if compress is None else compress:
            data = zlib.compress(elem)
            elem = (15).to_bytes(4, self.end) \
                + len(data).to_bytes(4, self.end) + data
        self.parts.append(elem)

    def close(self, text=b'MATLAB 5.0 MAT-file, written by the suite',
              version=0x0100, subsys=b'\0' * 8, mark=None):
        mark = mark or (b'IM' if self.order == '<' else b'MI')
        return text.ljust(116, b' ') + subsys \
            + version.to_bytes(2, self.end) + mark + b''.join(self.parts)


def write(tmp, name, data):
    path = tmp / name
    path.write_bytes(data)
    return path


## ---- the suite's own files -----------------------------------------

def values(tmp):
    '''every class read, in both byte orders, deflated and not, with
    and without the small element form.'''
    var = fdef.variables()
    for order in '<>':
        for compress in (False, True):
            for small in (True, False):
                w = Writer(order=order, compress=compress, small=small)
                for name, val in var.items():
                    w.add(name, val)
                tag = f'order {order}, deflated {compress}, small {small}'
                p   = write(tmp, f'all{order == "<"}{compress}{small}.mat',
                            w.close())
                with mat5.open(p) as f:
                    check(f.names == list(var) and f.order == order
                          and not f.notes and not f.unread,
                          f'{tag}: names {f.names}, notes {f.notes}')
                    for name, val in var.items():
                        check(equal(f[name], val), f'{tag}: {name} reads '
                              f'{f[name]!r}, want {val!r}')
                check(equal(mat5.read(p), var), f'{tag}: read() gives the '
                      f'same dict')
    with mat5.open(p) as f:
        check(f.info['coords'] == ('double', (6, 2))
              and f.info['pegs'] == ('cell', (5, 1))
              and f.info['site'] == ('struct', (1, 1))
              and f.info['rows'] == ('char', (3, 3))
              and f.info['flags'] == ('uint8', (2, 2))
              and f.header == 'MATLAB 5.0 MAT-file, written by the suite',
              f'info and header: {f.info}, {f.header!r}')
        check('coords' in f and 'nope' not in f, 'in')


def storage(tmp):
    '''numbers kept in a smaller type than their class, every class,
    text in each coding, and arrays of more than one struct.'''
    w = Writer()
    whole = np.arange(12.0).reshape(3, 4) - 5
    for kind in ('u1', 'i1', 'i2', 'u2', 'i4', 'f4'):
        ref = whole if kind[0] != 'u' else np.abs(whole)
        w.add(f'd_{kind}', ref, store=kind)
    for kind in ('i1', 'u1', 'i2', 'u2', 'i4', 'u4', 'i8', 'u8', 'f4', 'f8'):
        w.add(f'c_{kind}', fdef.ramp((2, 3), kind))
    w.add('z4', (fdef.ramp((2, 2), 'f4') + 2j).astype('c8'))
    w.add('z8', np.arange(4.0).reshape(2, 2) * (1 - 1j), store='i2')
    w.add('lg', np.array([[1, 0, 2]], dtype='f8'), logical=True)
    w.add('t8', 'plain', coding='u1')
    w.add('tu', 'déjà vu', coding='utf8')
    w.add('t16', 'déjà vu', coding='u2')
    w.add('t32', 'wide', coding='u4')
    w.add('r8', ['ab', 'cd'], coding='u1')
    w.raw(w.text('tnone', ''))
    w.raw(w.matrix('ru', 4, (2, 2), w.tag(16, 'déjà'.encode())))
    w.raw(w.struct('two', [{'a': np.array([[1.0]]), 'b': 'x'},
                           {'a': np.array([[2.0]]), 'b': 'y'}], (1, 2)))
    w.raw(w.struct('bare', [{}], (1, 1)))
    w.raw(w.struct('none', [], (0, 0)))
    w.raw(w.matrix('big', 6, (2, 2), w.nums(np.arange(4.0), 'f8'),
                   dims_kind='i4'))
    p = write(tmp, 'storage.mat', w.close())
    with mat5.open(p) as f:
        for kind in ('u1', 'i1', 'i2', 'u2', 'i4', 'f4'):
            ref = whole if kind[0] != 'u' else np.abs(whole)
            check(equal(f[f'd_{kind}'], ref), f'doubles stored as {kind}: '
                  f'{f[f"d_{kind}"]!r}')
        for kind in ('i1', 'u1', 'i2', 'u2', 'i4', 'u4', 'i8', 'u8', 'f4',
                     'f8'):
            check(equal(f[f'c_{kind}'], fdef.ramp((2, 3), kind)),
                  f'class of {kind}')
        check(f['z4'].dtype == np.complex64 and equal(
            f['z4'], (fdef.ramp((2, 2), 'f4') + 2j).astype('c8')),
            'complex single')
        check(equal(f['z8'], np.arange(4.0).reshape(2, 2) * (1 - 1j)),
              'complex double stored as int16')
        check(equal(f['lg'], np.array([[True, False, True]])),
              f'logical of class double: {f["lg"]!r}')
        check((f['t8'], f['tu'], f['t16'], f['t32'], f['r8'], f['tnone'])
              == ('plain', 'déjà vu', 'déjà vu', 'wide', ['ab', 'cd'], '')
              and f['ru'] == ['dj', 'éà'],
              f'text codings: {f["t8"]!r} {f["tu"]!r} {f["t16"]!r} '
              f'{f["t32"]!r} {f["r8"]!r} {f["tnone"]!r}')
        two = f['two']
        check(two.shape == (1, 2) and two[0, 1] == {'a': np.array([[2.0]]),
                                                    'b': 'y'}
              and equal(two[0, 0]['a'], np.array([[1.0]])),
              f'a struct of two: {two!r}')
        check(f['bare'] == {} and f['none'].shape == (0, 0)
              and f.info['none'] == ('struct', (0, 0)),
              f'structs with nothing in them: {f["bare"]!r} {f["none"]!r}')
        check(equal(f['big'], np.arange(4.0).reshape((2, 2), order='F')),
              f'column order: {f["big"]!r}')


def unread(tmp):
    '''what is left unread, each with a sentence; and the elements
    that are passed.'''
    w = Writer()
    w.add('good', np.array([[1.0, 2.0]]))
    w.raw(w.matrix('sp', 5, (3, 3), b''))
    w.raw(w.matrix('obj', 3, (1, 1), b''))
    w.raw(w.matrix('fh', 16, (1, 1), b''))
    w.raw(w.matrix('op', 17, (1, 1), b''))
    w.raw(w.matrix('odd', 99, (1, 1), b''))
    cell = np.empty((1, 3), dtype=object)
    cell[0, 0] = 'kept'
    cell[0, 1] = w.matrix('', 5, (2, 2), b'')
    cell[0, 2] = w.tag(14, b'', small=False)
    w.add('mixed', cell)
    w.raw(w.tag(9, np.arange(3.0).tobytes()))
    p = write(tmp, 'unread.mat', w.close())
    with mat5.open(p) as f:
        check(f.names == ['good', 'mixed'], f'names: {f.names}')
        for name, cls in (('sp', 'sparse'), ('obj', 'object'),
                          ('fh', 'function handle'), ('op', 'opaque'),
                          ('odd', 'class 99')):
            want = (f'it is of class {cls}; numbers, logicals, text, cell '
                    f'arrays and structs are read')
            check(f.unread.get(name) == want
                  and f'{p}: variable {name} is left unread: {want}'
                  in f.notes, f'{name}: {f.unread.get(name)!r}')
            try:
                f[name]
                check(False, f'{name} was read')
            except mat5.Mat5Error as exc:
                check(str(exc) == f'{p}: variable {name} is not read: '
                      f'{want} (docs/specs/mat5-v1.md sect. 1)',
                      f'asking for {name}: {exc}')
        mixed = f['mixed']
        check(mixed[0, 0] == 'kept' and mixed[0, 1] is None
              and equal(mixed[0, 2], np.zeros((0, 0))),
              f'a cell with a sparse member and an empty one: {mixed!r}')
        check(f'{p}: member 2 of variable mixed is left as None: it is of '
              f'class sparse; numbers, logicals, text, cell arrays and '
              f'structs are read' in f.notes, f'member note: {f.notes}')
        check(any('a data element of type 9 at byte' in n
                  and 'is not an array and is passed' in n for n in f.notes),
              f'a bare element: {f.notes}')
        try:
            f['nowhere']
            check(False, 'nowhere was read')
        except mat5.Mat5Error as exc:
            check(str(exc) == f'{p} holds no variable named nowhere; its '
                  f'variables are: good, mixed', f'a name not there: {exc}')
    ## the subsystem data MATLAB keeps for its own objects is passed in
    ## silence: the header says where it is
    w = Writer()
    w.add('good', np.array([[1.0]]))
    at = 128 + len(w.parts[0])
    w.raw(w.matrix('', 9, (1, 8), w.nums(np.arange(8), 'u1')))
    p = write(tmp, 'subsys.mat', w.close(subsys=at.to_bytes(8, 'little')))
    with mat5.open(p) as f:
        check(f.names == ['good'] and not f.notes,
              f'subsystem data: names {f.names}, notes {f.notes}')


def damage(tmp):
    '''every refusal of a file that is not one read, or is damaged.'''
    w = Writer()
    w.add('x', fdef.ramp((4, 3), 'f8'))
    good = w.close()
    check(opens(write(tmp, 'good.mat', good)) is None, 'the file opens')

    def refused(name, data, needle):
        got = opens(write(tmp, name, data)) or ''
        check(needle in got, f'{name}: {got!r} lacks {needle!r}')

    refused('hdf5.mat', b'MATLAB 7.3 MAT-file, Platform: x' + b'\0' * 600,
            'the file is a version 7.3 MAT-file, which is HDF5 and not the '
            'level 5 format; gabbro.io.hdf5 and convert from=hdf5 read it '
            '(docs/specs/mat5-v1.md sect. 2)')
    for name, data in (('text.mat', b'x = [1 2 3];\n' * 40),
                       ('short.mat', good[:100]), ('empty.mat', b''),
                       ('level4.mat', b'\0' * 20 + b'x\0' + b'\0' * 200)):
        refused(name, data, 'bytes 127 and 128 are not the letters M and I '
                'that close the header of a level 5 MAT-file: the file is '
                'not one (a level 4 file has no header and is not read; '
                'docs/specs/mat5-v1.md sect. 2)')
    refused('version.mat', Writer().close(version=0x0200),
            'its header states version 0x0200, and 0x0100 is the one read')
    refused('cut.mat', good[:-9], 'states 144 bytes of data and 135 '
            'follow: the file is cut short or damaged')
    refused('tail.mat', good + b'\0' * 5, '5 bytes after the last variable '
            'are not a data element: the file is cut short or damaged')
    w = Writer(compress=True)
    w.add('x', fdef.ramp((4, 3), 'f8'))
    bad = bytearray(w.close())
    bad[140:144] = b'\xff\xff\xff\xff'
    refused('inflate.mat', bytes(bad), 'the variable at byte 128 does not '
            'inflate')
    w = Writer()
    w.raw(w.matrix('x', 6, (4, 3), w.nums(np.arange(11.0), 'f8')))
    refused('count.mat', w.close(), 'variable x is 4 by 3 and holds 11 '
            'values: the file is damaged')
    w = Writer()
    w.raw(w.matrix('z', 6, (1, 2), w.nums(np.arange(2.0), 'f8')
                   + w.nums(np.arange(3.0), 'f8'), bits=0x08))
    refused('imag.mat', w.close(), 'variable z holds 2 real and 3 '
            'imaginary values: the file is damaged')
    w = Writer()
    w.raw(w.matrix('t', 4, (2, 3), w.nums(np.arange(5), 'u2')))
    refused('chars.mat', w.close(), 'variable t is 2 by 3 characters and '
            'holds 5: the file is damaged')
    w = Writer()
    w.raw(w.matrix('t', 4, (2, 3), w.tag(16, 'déjà'.encode())))
    refused('rows.mat', w.close(), 'variable t is text of 2 rows in a '
            'coding of varying width, which has no rows to cut: not read')
    w = Writer()
    w.raw(w.matrix('c', 1, (1, 1), w.tag(9, np.arange(2.0).tobytes())))
    refused('member.mat', w.close(), 'member 1 of variable c is a data '
            'element of type 9, not an array: the file is damaged')
    w = Writer()
    w.raw(w.tag(14, w.tag(14, b'', small=False), small=False))
    refused('flags.mat', w.close(), 'the flags of the variable at byte 128 '
            'is a data element of type 14, not numbers')
    w = Writer()
    w.raw(w.matrix('x', 6, (2, -1), b''))
    refused('dims.mat', w.close(), 'variable x states the dimensions '
            '(2, -1): the file is damaged')


def fixture():
    '''the file scipy saved: its digest, then every variable against
    the values scipy was given.'''
    man = json.loads((FIXTURES / 'MANIFEST.json').read_text())
    for name, digest in man['sha256'].items():
        got = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        check(got == digest, f'{name}: sha256 differs from MANIFEST.json')
    var = fdef.variables()
    with mat5.open(FIXTURES / 'saved.mat') as f:
        check(sorted(f.names) == sorted(var) and not f.notes
              and f.order == '<' and f.header.startswith(
                  'MATLAB 5.0 MAT-file'),
              f'saved.mat: names {f.names}, notes {f.notes}')
        for name, val in var.items():
            check(equal(f[name], val), f'saved.mat {name}: reads '
                  f'{f[name]!r}, want {val!r}')
        check(f.info['whole'] == ('double', (3, 4))
              and f.info['flags'] == ('uint8', (2, 2))
              and f.info['pegs'] == ('cell', (5, 1)),
              f'saved.mat info: {f.info}')


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        values(tmp)
        storage(tmp)
        unread(tmp)
        damage(tmp)
        fixture()
    print(f'test_mat5: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
