# HDF5 from Python: numeric datasets of the first file layout, MATLAB 7.3 files too, read only.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements the HDF5 file format, the first layout, see docs/specs/hdf5-v1.md
'''
HDF5 from Python: numeric datasets of the first file layout, MATLAB
7.3 files too, read only.

An HDF5 file is a superblock, a tree of groups and, for each dataset,
an object header that states its shape, its sample type and where its
samples are: in one run of bytes, or in chunks found through a B-tree,
each chunk compressed or not. This module reads the first layout of
all that (superblock versions 0 and 1, version 1 object headers,
groups kept in symbol tables, chunks indexed by a version 1 B-tree),
which is what the HDF5 library writes unless told otherwise and what
MATLAB writes as a version 7.3 MAT-file, and nothing else:
docs/specs/hdf5-v1.md gives every field read and every refusal. It
needs numpy and python's zlib. No other reader's source was consulted.

    from gabbro.io import hdf5

    with hdf5.open('gather.mat') as f:
        f.matlab            # the MAT-file header's text, or None
        f.names             # the datasets, by path: ['gather']
        d = f['gather']
        d.shape             # (994, 900000), the last axis fastest
        d.dtype             # float64
        d.chunks            # (994, 8), or None when not chunked
        d.attrs             # {'MATLAB_class': 'double'}
        x = d.read([None, (0, 15000)])  # a box: every index of the
                            # first axis, the first 15000 of the second
        for box in d.boxes():           # the whole of it, a piece at
            y = d.read(box)             # a time
        f.notes             # sentences about what was left unread
'''
import builtins
import os
import zlib
from itertools import product

import numpy as np

SIGNATURE = b'\x89HDF\r\n\x1a\n'    # the first 8 bytes of a superblock
MATLAB_73 = b'MATLAB 7.3 MAT-file'  # a version 7.3 MAT-file's first bytes
MATLAB_5  = b'MATLAB 5.0 MAT-file'  # a level 5 MAT-file's, not HDF5
SPEC      = 'docs/specs/hdf5-v1.md'

## the header messages read (spec sect. 4); every other type is passed
MSG_SPACE    = 0x0001               # dataspace: the shape
MSG_LINKINFO = 0x0002               # a group of the later layout
MSG_TYPE     = 0x0003               # datatype: the sample type
MSG_FILL_OLD = 0x0004               # fill value, the first form
MSG_FILL     = 0x0005               # fill value
MSG_EXTERNAL = 0x0007               # samples kept in other files
MSG_LAYOUT   = 0x0008               # data layout: where the samples are
MSG_FILTERS  = 0x000B               # filter pipeline
MSG_ATTR     = 0x000C               # attribute
MSG_CONT     = 0x0010               # object header continuation
MSG_SYMTAB   = 0x0011               # symbol table: a group

SHARED   = 0x02                     # message flag: the data is elsewhere
DEFLATE  = 1                        # filter: zlib's deflate
SHUFFLE  = 2                        # filter: bytes of the samples regrouped
FILTERS  = {1: 'deflate', 2: 'shuffle', 3: 'fletcher32', 4: 'szip',
            5: 'nbit', 6: 'scaleoffset'}
CLASSES  = {0: 'fixed-point', 1: 'floating-point', 2: 'time', 3: 'string',
            4: 'bit field', 5: 'opaque', 6: 'compound', 7: 'reference',
            8: 'enumerated', 9: 'variable-length', 10: 'array',
            11: 'complex'}
## the IEEE layouts a floating-point type must state, by its bytes:
## bit offset, precision, exponent location and size, mantissa
## location and size, exponent bias, sign location
IEEE     = {2: (0, 16, 10, 5, 0, 10, 15, 15),
            4: (0, 32, 23, 8, 0, 23, 127, 31),
            8: (0, 64, 52, 11, 0, 52, 1023, 63)}
PIECE    = 1 << 26                  # [bytes] what boxes() aims a box at


class Hdf5Error(ValueError):
    pass


def fail(msg):
    raise Hdf5Error(msg)


def _u(buf, at, n):
    '''the unsigned little-endian whole number of n bytes at a byte.'''
    if at + n > len(buf):
        fail(f'a field of {n} bytes at byte {at} runs past the '
             f'{len(buf)} bytes of its block: the file is damaged')
    return int.from_bytes(buf[at:at + n], 'little')


def _pad8(n):
    return (n + 7) // 8 * 8


def _count(shape):
    n = 1
    for k in shape:
        n *= k
    return n


## ---- the messages of an object header (spec sect. 4) ----------------

def _space(d, nlen):
    '''a dataspace message: (shape, why), why naming a space that holds
    nothing to read.'''
    ver, rank = d[0], d[1]
    if ver == 1:
        at, why = 8, None
    elif ver == 2:
        at, why = 4, None
        if d[3] == 2:
            why = 'its dataspace is null: it holds no samples'
    else:
        fail(f'a dataspace message of version {ver}; versions 1 and 2 '
             f'are read ({SPEC} sect. 4)')
    return tuple(_u(d, at + k * nlen, nlen) for k in range(rank)), why


def _type(d):
    '''a datatype message: (numpy dtype, why), the dtype None and why
    naming the type when it is not one read.'''
    cls, ver = d[0] & 0x0F, d[0] >> 4
    bits     = _u(d, 1, 3)
    size     = _u(d, 4, 4)
    if cls == 0:
        order = '>' if bits & 1 else '<'
        kind  = 'i' if bits & 8 else 'u'
        if size not in (1, 2, 4, 8) or _u(d, 8, 2) != 0 \
                or _u(d, 10, 2) != 8 * size:
            return None, (f'a whole number of {size} bytes with '
                          f'{_u(d, 10, 2)} bits in use from bit '
                          f'{_u(d, 8, 2)}')
        return np.dtype(f'{order}{kind}{size}'), None
    if cls == 1:
        lay = (_u(d, 8, 2), _u(d, 10, 2), d[12], d[13], d[14], d[15],
               _u(d, 16, 4), (bits >> 8) & 0xFF)
        if bits & 0x40 or size not in IEEE or lay != IEEE[size] \
                or (bits >> 4) & 3 != 2:
            return None, (f'a floating-point number of {size} bytes that '
                          f'is not IEEE 754 in either byte order')
        return np.dtype(f'{">" if bits & 1 else "<"}f{size}'), None
    if cls == 3:
        return np.dtype(f'S{size}'), 'text'
    name = CLASSES.get(cls, f'class {cls}')
    return None, f'{name} (datatype class {cls}, version {ver})'


def _layout(d, noff, nlen):
    '''a data layout message, as a dict: kind (compact, contiguous or
    chunked) and where the samples are; or why, when it is not read.'''
    ver = d[0]
    if ver in (1, 2):
        rank, cls = d[1], d[2]
        at        = 8
        addr      = None
        if cls != 0:
            addr = _u(d, at, noff)
            at  += noff
        dims = [_u(d, at + 4 * k, 4) for k in range(rank)]
        at  += 4 * rank
        if cls == 0:
            n = _u(d, at, 4)
            return {'kind': 'compact', 'data': bytes(d[at + 4:at + 4 + n])}
        if cls == 1:
            return {'kind': 'contiguous', 'addr': addr, 'size': None}
        if cls == 2:
            return {'kind': 'chunked', 'addr': addr,
                    'chunks': tuple(dims[:-1]), 'elem': dims[-1]}
    elif ver == 3:
        cls = d[1]
        if cls == 0:
            n = _u(d, 2, 2)
            return {'kind': 'compact', 'data': bytes(d[4:4 + n])}
        if cls == 1:
            return {'kind': 'contiguous', 'addr': _u(d, 2, noff),
                    'size': _u(d, 2 + noff, nlen)}
        if cls == 2:
            rank = d[2]
            dims = [_u(d, 3 + noff + 4 * k, 4) for k in range(rank)]
            return {'kind': 'chunked', 'addr': _u(d, 3, noff),
                    'chunks': tuple(dims[:-1]), 'elem': dims[-1]}
    elif ver == 4:
        return {'why': 'its data layout message is version 4, the chunk '
                       'indexes and virtual datasets of HDF5 1.10 and '
                       'later'}
    else:
        fail(f'a data layout message of version {ver}; versions 1 to 3 '
             f'are read ({SPEC} sect. 4)')
    return {'why': f'its data layout is class {cls}, which is none of '
                   f'compact, contiguous and chunked'}


def _filters(d):
    '''a filter pipeline message: [(id, name, client values)], in the
    order the writer applied them.'''
    ver, n = d[0], d[1]
    if ver not in (1, 2):
        fail(f'a filter pipeline message of version {ver}; versions 1 and '
             f'2 are read ({SPEC} sect. 4)')
    at  = 8 if ver == 1 else 2
    out = []
    for _ in range(n):
        fid = _u(d, at, 2)
        at += 2
        nname = 0
        if ver == 1 or fid >= 256:
            nname = _u(d, at, 2)
            at   += 2
        ncd = _u(d, at + 2, 2)
        at += 4
        if ver == 1:
            nname = _pad8(nname)
        at  += nname
        vals = tuple(_u(d, at + 4 * k, 4) for k in range(ncd))
        at  += 4 * ncd
        if ver == 1 and ncd % 2:
            at += 4
        out.append((fid, FILTERS.get(fid, f'filter {fid}'), vals))
    return out


def _fill(typ, d):
    '''the bytes of a fill value message's value, or None when it
    states none.'''
    if typ == MSG_FILL_OLD:
        n = _u(d, 0, 4)
        return bytes(d[4:4 + n]) if n else None
    ver = d[0]
    if ver == 1 or (ver == 2 and d[3] == 1):
        at = 4
    elif ver == 3 and d[1] & 0x20:
        at = 2
    else:
        return None
    n = _u(d, at, 4)
    return bytes(d[at + 4:at + 4 + n]) if n else None


def _attr(d, nlen):
    '''an attribute message: (name, value), or None when its type or
    shape is not one read. text comes back as str, one number as a
    python number, more as an array.'''
    ver = d[0]
    if ver not in (1, 2, 3) or (ver > 1 and d[1] & 3):
        return None
    nname, ntype, nspace = _u(d, 2, 2), _u(d, 4, 2), _u(d, 6, 2)
    step  = _pad8 if ver == 1 else (lambda n: n)
    at    = 9 if ver == 3 else 8
    name  = bytes(d[at:at + nname]).split(b'\0')[0].decode('utf-8',
                                                           'replace')
    at   += step(nname)
    dtype, why = _type(d[at:at + ntype])
    at   += step(ntype)
    shape, null = _space(d[at:at + nspace], nlen)
    at   += step(nspace)
    if dtype is None or null:
        return None
    n   = _count(shape)
    raw = bytes(d[at:at + n * dtype.itemsize])
    if len(raw) != n * dtype.itemsize:
        return None
    val = np.frombuffer(raw, dtype=dtype).reshape(shape)
    if why == 'text':
        text = [v.split(b'\0')[0].decode('utf-8', 'replace')
                for v in val.ravel()]
        return name, text[0] if not shape else text
    val = val.astype(dtype.newbyteorder('='))
    return name, val.item() if not shape else val


## ---- a dataset -------------------------------------------------------

class Dataset:
    '''one dataset of a file: what its object header states, and its
    samples on demand.

    Attributes:
        name    : its path in the file, groups joined by /
        shape   : its sizes, the last axis the fastest in storage
        dtype   : numpy's type of a sample as stored, None when the
                  type is not one read
        layout  : compact, contiguous or chunked
        chunks  : a chunk's sizes, None when not chunked
        filters : [(id, name, client values)], as written
        attrs   : its attributes that are numbers or text
        why     : None, or why read() refuses it
    '''

    def __init__(self, file, name, msgs):
        self.file    = file
        self.name    = name
        self.shape   = None
        self.dtype   = None
        self.layout  = None
        self.chunks  = None
        self.filters = []
        self.attrs   = {}
        self.why     = None
        self._lay    = None
        self._fill   = None
        self._index  = None
        self._nodes  = {}
        f            = file
        try:
            self._messages(msgs, f)
        except IndexError:
            fail('a message of its header is cut short: the file is '
                 'damaged')
        for fid, fname, _ in self.filters:
            if fid not in (DEFLATE, SHUFFLE):
                self._no(f'its chunks went through the {fname} filter; '
                         f'deflate and shuffle are the filters read')
        if self.layout == 'chunked' and self.shape is not None \
                and len(self.chunks) != len(self.shape):
            self._no(f'its chunks have {len(self.chunks)} axes and its '
                     f'shape {len(self.shape)}: the file is damaged')

    def _messages(self, msgs, f):
        '''take what the header's messages state.'''
        for typ, flags, d in msgs:
            if flags & SHARED and typ in (MSG_SPACE, MSG_TYPE, MSG_FILTERS,
                                          MSG_FILL, MSG_FILL_OLD):
                if typ in (MSG_SPACE, MSG_TYPE, MSG_FILTERS):
                    self._no('a message of its header is shared with other '
                             'objects (a committed datatype, or the shared '
                             'message table)')
                continue
            if typ == MSG_SPACE:
                self.shape, null = _space(d, f.nlen)
                if null:
                    self._no(null)
            elif typ == MSG_TYPE:
                self.dtype, why = _type(d)
                if why:
                    self.dtype = None
                    self._no(f'its samples are {why}; whole numbers and '
                             f'IEEE floating-point numbers are read')
            elif typ == MSG_LAYOUT:
                self._lay = _layout(d, f.noff, f.nlen)
                if 'why' in self._lay:
                    self._no(self._lay['why'])
                else:
                    self.layout = self._lay['kind']
                    self.chunks = self._lay.get('chunks')
            elif typ == MSG_FILTERS:
                self.filters = _filters(d)
            elif typ in (MSG_FILL, MSG_FILL_OLD):
                self._fill = _fill(typ, d) or self._fill
            elif typ == MSG_EXTERNAL:
                self._no('its samples are kept in other files (an external '
                         'file list)')
            elif typ == MSG_ATTR and not flags & SHARED:
                try:
                    got = _attr(d, f.nlen)
                except (Hdf5Error, IndexError, ValueError):
                    got = None
                if got is not None:
                    self.attrs[got[0]] = got[1]

    def _no(self, why):
        if self.why is None:
            self.why = why

    @property
    def ndim(self):
        return len(self.shape)

    def __repr__(self):
        return (f'<hdf5 dataset {self.name}: shape {self.shape}, '
                f'{self.dtype}, {self.layout}>')

    def _box(self, box):
        '''(first index, one past the last) on every axis of a box.'''
        if box is None:
            box = [None] * self.ndim
        box = list(box)
        if len(box) != self.ndim:
            fail(f'{self.file.path}: a box for {self.name} names '
                 f'{len(box)} axes and the dataset has {self.ndim} '
                 f'(shape {self.shape}); give one (first, past-last) pair '
                 f'or None for each')
        lo, hi = [], []
        for k, (b, n) in enumerate(zip(box, self.shape)):
            a, z = (0, n) if b is None else (int(b[0]), int(b[1]))
            if not 0 <= a <= z <= n:
                fail(f'{self.file.path}: a box for {self.name} asks for '
                     f'indices {a} to {z} of axis {k}, which has {n}; a '
                     f'pair is (first, one past the last), counted from 0')
            lo.append(a)
            hi.append(z)
        return lo, hi

    def boxes(self, limit=PIECE):
        '''boxes that tile the dataset, for reading it a piece at a time.

        Each box is cut across one axis (the one with the most chunks,
        on chunk edges; the first axis when not chunked) and holds
        about limit bytes of samples, one chunk at the least.

        Args:
            limit (int): [bytes] the samples a box aims to hold

        Yields:
            a box, as read() takes it
        '''
        if self.why:
            fail(self._refusal())
        total = _count(self.shape) * self.dtype.itemsize
        if not self.shape:
            yield []
            return
        if total == 0:
            return
        ax, unit = 0, 1
        if self.layout == 'chunked':
            ax   = max(range(self.ndim),
                       key=lambda k: -(-self.shape[k] // self.chunks[k]))
            unit = self.chunks[ax]
        per  = total // self.shape[ax]
        step = max(1, limit // (per * unit)) * unit
        for a in range(0, self.shape[ax], step):
            box     = [None] * self.ndim
            box[ax] = (a, min(a + step, self.shape[ax]))
            yield box

    def _refusal(self):
        return (f'{self.file.path}: dataset {self.name} is not read: '
                f'{self.why}. {SPEC} sect. 1 lists what is read, and '
                f'sect. 6 how to rewrite a file so that it is')

    def read(self, box=None):
        '''the samples of a box of the dataset, in the machine's byte
        order.

        Args:
            box (list): for each axis, (first index, one past the
                last) or None for all of it; None for the whole dataset

        Returns:
            (numpy.ndarray): the samples, shaped as the box
        '''
        if self.why:
            fail(self._refusal())
        lo, hi = self._box(box)
        dims   = tuple(z - a for a, z in zip(lo, hi))
        dtype  = self.dtype.newbyteorder('=')
        cut    = tuple(slice(a, z) for a, z in zip(lo, hi))
        f      = self.file
        nbytes = _count(self.shape) * self.dtype.itemsize
        if self.layout == 'compact':
            raw = self._lay['data']
            if len(raw) != nbytes:
                fail(f'{f.path}: dataset {self.name} is {nbytes} bytes by '
                     f'its shape and type, and its header holds '
                     f'{len(raw)}: the file is damaged')
            arr = np.frombuffer(raw, dtype=self.dtype).reshape(self.shape)
            return arr[cut].astype(dtype)
        if self.layout == 'contiguous':
            addr = self._lay['addr']
            if addr == f.undef or nbytes == 0:
                return self._blank(dims, dtype)
            f.span(addr, nbytes, f'the samples of {self.name}')
            if not self.shape:
                raw = f.at(addr, nbytes, f'the sample of {self.name}')
                return np.frombuffer(raw, dtype=self.dtype).astype(
                    dtype).reshape(())
            arr = np.memmap(f.path, dtype=self.dtype, mode='r',
                            offset=f.base + addr, shape=self.shape)
            return np.array(arr[cut], dtype=dtype)
        return self._read_chunks(lo, hi, dims, dtype)

    def _blank(self, dims, dtype):
        '''a box of the fill value: zero when the file states none.'''
        out = np.zeros(dims, dtype=dtype)
        if self._fill is not None and len(self._fill) == dtype.itemsize:
            out[...] = np.frombuffer(self._fill, dtype=self.dtype)[0]
        return out

    def _node(self, addr):
        '''a node of the chunk B-tree: (level, the first index of each
        entry on every axis, [(address, bytes as stored, filter
        mask)]), read once and kept.'''
        got = self._nodes.get(addr)
        if got is not None:
            return got
        f    = self.file
        nd   = self.ndim
        rec  = np.dtype([('size', '<u4'), ('mask', '<u4'),
                         ('off', '<u8', (nd + 1,)),
                         ('addr', f'<u{f.noff}')])
        what = f'a node of the chunk B-tree of {self.name}'
        head = f.at(addr, 8 + 2 * f.noff, what)
        if head[:4] != b'TREE' or head[4] != 1:
            fail(f'{f.path}: byte {f.base + addr} should begin {what} '
                 f'(TREE, type 1) and holds {bytes(head[:5])!r}: the file '
                 f'is damaged')
        n    = _u(head, 6, 2)
        ents = np.frombuffer(f.at(addr + 8 + 2 * f.noff, n * rec.itemsize,
                                  what), dtype=rec)
        offs = [tuple(o) for o in ents['off'][:, :nd].tolist()]
        if head[5] == 0:
            for off in offs:
                if any(o % c for o, c in zip(off, self.chunks)):
                    fail(f'{f.path}: a chunk of {self.name} starts at '
                         f'index {off}, off the grid of its chunk size '
                         f'{self.chunks}: the file is damaged')
        got = (head[5], offs, list(zip(ents['addr'].tolist(),
                                       ents['size'].tolist(),
                                       ents['mask'].tolist())))
        self._nodes[addr] = got
        return got

    def _chunks_in(self, first, last):
        '''where the chunks written are, from the B-tree: {a chunk's
        first index on every axis: (address, bytes as stored, filter
        mask)} for every chunk from first to last in the tree's order,
        and perhaps more.

        A node's entries are in the order of their indices, the first
        axis counting most (spec sect. 3), so only the branches that
        can hold a chunk from first to last are read. A node met out
        of that order ends the shortcut: the whole tree is then walked.
        '''
        f = self.file
        if self._lay['addr'] == f.undef:
            return {}
        if self._index is not None:
            return self._index
        out   = {}
        todo  = [self._lay['addr']]
        seen  = set()
        whole = first is None
        while todo:
            addr = todo.pop()
            if addr in seen:
                fail(f'{f.path}: the chunk B-tree of {self.name} points '
                     f'at its node at byte {addr} twice: the file is '
                     f'damaged')
            seen.add(addr)
            level, offs, ents = self._node(addr)
            if not whole and any(a >= b for a, b in zip(offs, offs[1:])):
                self._index = self._chunks_in(None, None)
                return self._index
            for k, (off, ent) in enumerate(zip(offs, ents)):
                if level == 0:
                    if whole or first <= off <= last:
                        out[off] = ent
                    continue
                ## child k holds the chunks from its key to the next
                ## one's; the first child is taken to reach back to
                ## the start
                if whole:
                    todo.append(ent[0])
                    continue
                past = k + 1 < len(offs) and offs[k + 1] <= first
                if not (past or (k > 0 and off > last)):
                    todo.append(ent[0])
        if whole:
            self._index = out
        return out

    def _unfilter(self, raw, mask, where):
        '''a chunk's bytes as stored back to its samples' bytes: the
        filters undone last first, each skipped where its bit of the
        chunk's mask is set.'''
        for k in range(len(self.filters) - 1, -1, -1):
            if mask >> k & 1:
                continue
            fid = self.filters[k][0]
            if fid == DEFLATE:
                try:
                    raw = zlib.decompress(raw)
                except zlib.error as exc:
                    fail(f'{self.file.path}: the chunk of {self.name} at '
                         f'index {where} does not inflate ({exc}): the '
                         f'file is damaged')
            elif fid == SHUFFLE:
                ## written as every sample's first byte, then every
                ## second byte, and so on: back to sample order
                n = self.dtype.itemsize
                if n > 1 and len(raw) % n == 0:
                    raw = np.frombuffer(raw, dtype=np.uint8).reshape(
                        n, -1).T.tobytes()
        return raw

    def _read_chunks(self, lo, hi, dims, dtype):
        f     = self.file
        ch    = self.chunks
        if self._lay['elem'] != self.dtype.itemsize or 0 in ch:
            fail(f'{f.path}: the chunks of {self.name} are of size {ch} '
                 f'with samples of {self._lay["elem"]} bytes, and its type '
                 f'has {self.dtype.itemsize}: the file is damaged')
        want  = _count(ch) * self.dtype.itemsize
        out   = np.empty(dims, dtype=dtype)
        blank = self._blank((), dtype)
        grid  = [range(a // c, -(-z // c)) if z > a else range(0)
                 for a, z, c in zip(lo, hi, ch)]
        if not all(grid):
            return out
        index = self._chunks_in(tuple(g[0] * c for g, c in zip(grid, ch)),
                                tuple(g[-1] * c for g, c in zip(grid, ch)))
        for cell in product(*grid):
            off = tuple(k * c for k, c in zip(cell, ch))
            dst = tuple(slice(max(a, o) - a, min(z, o + c) - a)
                        for a, z, o, c in zip(lo, hi, off, ch))
            ent = index.get(off)
            if ent is None:
                out[dst] = blank
                continue
            addr, size, mask = ent
            raw = f.at(addr, size, f'the chunk of {self.name} at index '
                       f'{off}')
            raw = self._unfilter(raw, mask, off)
            if len(raw) != want:
                fail(f'{f.path}: the chunk of {self.name} at index {off} '
                     f'holds {len(raw)} bytes once its filters are undone '
                     f'and a chunk of {ch} samples is {want}: the file is '
                     f'damaged')
            blk = np.frombuffer(raw, dtype=self.dtype).reshape(ch)
            src = tuple(slice(max(a, o) - o, min(z, o + c) - o)
                        for a, z, o, c in zip(lo, hi, off, ch))
            out[dst] = blk[src]
        return out


## ---- a file ----------------------------------------------------------

class File:
    '''an HDF5 file open for reading.

    Attributes:
        path    : the file's name
        matlab  : the text of a MATLAB 7.3 MAT-file's header, or None
        version : the superblock's version, 0 or 1
        base    : [bytes] where the superblock is; every address in the
                  file counts from here
        names   : the datasets, by path, in the order of each group's
                  own table
        notes   : sentences about objects and fields left unread
    '''

    def __init__(self, path):
        self.path     = os.fspath(path)
        self.notes    = []
        self.matlab   = None
        self.datasets = {}
        self.unread   = {}
        self._fp      = builtins.open(self.path, 'rb')
        try:
            self.size = os.fstat(self._fp.fileno()).st_size
            root      = self._superblock()
            self._group(root, '', set())
        except BaseException:
            self._fp.close()
            raise

    def close(self):
        self._fp.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    @property
    def names(self):
        return list(self.datasets)

    def __contains__(self, name):
        return name.strip('/') in self.datasets

    def __getitem__(self, name):
        key = name.strip('/')
        if key in self.datasets:
            return self.datasets[key]
        if key in self.unread:
            fail(f'{self.path}: {key} is not read: {self.unread[key]}. '
                 f'{SPEC} sect. 1 lists what is read')
        held = ', '.join(self.datasets) or 'none'
        fail(f'{self.path} holds no dataset named {name}; its datasets '
             f'are: {held}')

    ## ---- bytes ---------------------------------------------------------

    def span(self, addr, n, what):
        '''refuse a run of bytes the file does not hold.'''
        if addr == self.undef:
            fail(f'{self.path}: {what} has no address (the undefined '
                 f'address): the file is damaged')
        if self.base + addr + n > self.size:
            fail(f'{self.path}: {what} should be the {n} bytes from byte '
                 f'{self.base + addr}, and the file ends at byte '
                 f'{self.size}: it is cut short or damaged')

    def at(self, addr, n, what):
        '''n bytes at an address, which counts from the superblock.'''
        self.span(addr, n, what)
        self._fp.seek(self.base + addr)
        return self._fp.read(n)

    ## ---- the superblock (spec sect. 2) ---------------------------------

    def _superblock(self):
        '''find and read the superblock; the address of the root
        group's object header.'''
        fp   = self._fp
        head = fp.read(128)
        if head.startswith(MATLAB_73):
            self.matlab = head[:116].decode('ascii', 'replace').strip()
        at = 0
        while True:
            fp.seek(at)
            if fp.read(8) == SIGNATURE:
                break
            at = 512 if at == 0 else 2 * at
            if at + 8 > self.size:
                kind = 'a level 5 MAT-file (MATLAB versions 5 to 7), ' \
                       'which is not HDF5: gabbro.io.mat5 reads it from ' \
                       'python' if head.startswith(MATLAB_5) else \
                       'not an HDF5 file'
                fail(f'{self.path}: no HDF5 signature at byte 0, 512, 1024 '
                     f'or any doubling of it: the file is {kind} '
                     f'({SPEC} sect. 2)')
        self.base = at
        fp.seek(at + 8)
        sb  = fp.read(128)
        ver = sb[0] if sb else 255
        if ver in (2, 3):
            fail(f'{self.path}: its superblock is version {ver}, the '
                 f'layout HDF5 1.8 and later write when asked for the '
                 f'latest format; versions 0 and 1 are read. {SPEC} sect. '
                 f'6 says how to rewrite the file in the first layout')
        if ver not in (0, 1):
            fail(f'{self.path}: its superblock states version {ver}, '
                 f'which no HDF5 release writes: the file is damaged')
        self.version = ver
        self.noff    = sb[5]
        self.nlen    = sb[6]
        for what, n in (('offsets', self.noff), ('lengths', self.nlen)):
            if n not in (2, 4, 8):
                fail(f'{self.path}: its superblock gives {n} bytes to '
                     f'{what}; 2, 4 and 8 are read ({SPEC} sect. 2)')
        self.undef = (1 << 8 * self.noff) - 1
        p      = 16 + (4 if ver == 1 else 0)
        stored = _u(sb, p, self.noff)
        eof    = _u(sb, p + 2 * self.noff, self.noff)
        if stored != at:
            self.notes.append(
                f'{self.path}: its superblock is at byte {at} and states '
                f'a base address of {stored}; addresses are counted from '
                f'the superblock, as the format says of a file whose '
                f'contents were moved')
        if eof != self.undef and eof > self.size:
            fail(f'{self.path} is {self.size} bytes and its superblock '
                 f'says its data ends at byte {eof}: the file is cut '
                 f'short, as a download that did not finish is')
        entry = p + 4 * self.noff
        return _u(sb, entry + self.noff, self.noff)

    ## ---- object headers and groups (spec sects. 3 and 4) ---------------

    def _header(self, addr, what):
        '''the messages of a version 1 object header and its
        continuation blocks: [(type, flags, data)].'''
        pre = self.at(addr, 16, f'the object header of {what}')
        if pre[:4] == b'OHDR':
            fail('its object header is version 2, the layout HDF5 1.8 '
                 'and later write when asked for the latest format')
        if pre[0] != 1:
            fail(f'its object header states version {pre[0]}, and '
                 f'version 1 is the one read')
        nmsg   = _u(pre, 2, 2)
        blocks = [(addr + 16, _u(pre, 8, 4))]
        msgs   = []
        while blocks and len(msgs) < nmsg:
            at, n = blocks.pop(0)
            buf   = self.at(at, n, f'the object header of {what}')
            p     = 0
            while p + 8 <= n and len(msgs) < nmsg:
                typ, size, flags = _u(buf, p, 2), _u(buf, p + 2, 2), buf[p + 4]
                if p + 8 + size > n:
                    fail(f'a message of its object header runs past the '
                         f'header\'s {n} bytes: the file is damaged')
                data = buf[p + 8:p + 8 + size]
                if typ == MSG_CONT:
                    blocks.append((_u(data, 0, self.noff),
                                   _u(data, self.noff, self.nlen)))
                msgs.append((typ, flags, data))
                p += 8 + size
        return msgs

    def _members(self, btree, heap, what):
        '''the entries of a group: [(name, object header address or
        None for a symbolic link)], from its B-tree, its symbol table
        nodes and its heap of names.'''
        o, n = self.noff, self.nlen
        head = self.at(heap, 8 + 2 * n + o, f'the name heap of {what}')
        if head[:4] != b'HEAP':
            fail(f'{self.path}: byte {self.base + heap} should begin the '
                 f'name heap of {what} (HEAP) and holds '
                 f'{bytes(head[:4])!r}: the file is damaged')
        names = self.at(_u(head, 8 + 2 * n, o), _u(head, 8, n),
                        f'the names of {what}')
        out   = []
        todo  = [btree]
        seen  = set()
        while todo:
            addr = todo.pop(0)
            if addr in seen:
                fail(f'{self.path}: the B-tree of {what} points at byte '
                     f'{addr} twice: the file is damaged')
            seen.add(addr)
            sig = self.at(addr, 8, f'a node of {what}')
            if sig[:4] == b'SNOD':
                nsym = _u(sig, 6, 2)
                size = 2 * o + 24
                body = self.at(addr + 8, nsym * size, f'the entries of '
                               f'{what}')
                for k in range(nsym):
                    e    = body[k * size:(k + 1) * size]
                    off  = _u(e, 0, o)
                    name = names[off:].split(b'\0')[0].decode('utf-8',
                                                              'replace')
                    link = _u(e, 2 * o, 4) == 2
                    out.append((name, None if link else _u(e, o, o)))
            elif sig[:4] == b'TREE' and sig[4] == 0:
                nent = _u(sig, 6, 2)
                body = self.at(addr + 8 + 2 * o, nent * (n + o) + n,
                               f'a node of {what}')
                todo.extend(_u(body, n + k * (n + o), o)
                            for k in range(nent))
            else:
                fail(f'{self.path}: byte {self.base + addr} should begin '
                     f'a node of {what} (TREE of type 0, or SNOD) and '
                     f'holds {bytes(sig[:5])!r}: the file is damaged')
        return out

    def _group(self, addr, prefix, seen):
        '''walk a group: its datasets into self.datasets, its groups
        walked in turn, everything else into self.unread and notes.'''
        what = f'group /{prefix.rstrip("/")}'
        seen.add(addr)
        try:
            msgs = self._header(addr, what)
        except Hdf5Error as exc:
            if not prefix:
                fail(f'{self.path}: the root group is not read: {exc}. '
                     f'{SPEC} sect. 6 says how to rewrite the file in '
                     f'the first layout')
            raise
        table = [d for typ, _, d in msgs if typ == MSG_SYMTAB]
        if not table:
            why = 'it is a group of the later layout (links kept in its ' \
                  'header or a fractal heap), which HDF5 1.8 and later ' \
                  'write when asked for the latest format' \
                if any(typ == MSG_LINKINFO for typ, _, _ in msgs) else \
                'its header holds no symbol table'
            if not prefix:
                fail(f'{self.path}: the root group is not read: {why}. '
                     f'{SPEC} sect. 6 says how to rewrite the file in '
                     f'the first layout')
            fail(why)
        btree = _u(table[0], 0, self.noff)
        heap  = _u(table[0], self.noff, self.noff)
        for name, at in self._members(btree, heap, what):
            path = prefix + name
            if at is None:
                self._skip(path, 'it is a symbolic link, and links are '
                                 'not followed')
                continue
            if at in seen:
                self._skip(path, 'it is a second name of a group already '
                                 'walked')
                continue
            try:
                sub = self._header(at, path)
            except Hdf5Error as exc:
                self._skip(path, str(exc))
                continue
            kinds = {typ for typ, _, _ in sub}
            if MSG_SYMTAB in kinds or MSG_LINKINFO in kinds:
                try:
                    self._group(at, path + '/', seen)
                except Hdf5Error as exc:
                    self._skip(path, str(exc))
            elif {MSG_SPACE, MSG_TYPE, MSG_LAYOUT} <= kinds:
                try:
                    self.datasets[path] = Dataset(self, path, sub)
                except Hdf5Error as exc:
                    self._skip(path, str(exc))
            else:
                self._skip(path, 'it is neither a group nor a dataset (a '
                                 'committed datatype, perhaps)')

    def _skip(self, path, why):
        self.unread[path] = why
        self.notes.append(f'{self.path}: {path} is left unread: {why}')


def open(path):                     # noqa: A001, the module's verb
    '''open an HDF5 file of the first layout for reading.

    Args:
        path (str): the file, a MATLAB 7.3 MAT-file or any HDF5 file

    Returns:
        (File): the file, its datasets listed; close it, or use it in
            a with statement
    '''
    return File(path)
