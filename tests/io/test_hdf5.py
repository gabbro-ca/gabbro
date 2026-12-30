#!/usr/bin/env python3
# the HDF5 suite: files written from the spec and by the library, read back, and every refusal by name.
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
the HDF5 suite: files written from the spec and by the library, read
back, and every refusal by name.

Two kinds of file are read. The first is made here, by a small writer
of the suite's own written from the same specification as the reader
(docs/specs/hdf5-v1.md), which lets a case choose every field: the
versions of the messages, the sizes of offsets and lengths, the depth
of the trees, and the damage. The second is the pair of fixtures the
HDF5 library itself wrote (tests/io/hdf5, MANIFEST.json), so that the
writer here and the reader cannot share one misreading. The reader is
held to the samples, shapes, types and attributes put in, and the
converter to the axes, keys and sentences of the spec.

    python3 -B tests/io/test_hdf5.py
'''
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))
sys.path.insert(0, str(HERE / 'hdf5'))

import fixture_def as fdef                                    # noqa: E402

from gabbro.io import convert, hdf5, rsf                      # noqa: E402

FIXTURES = HERE / 'hdf5'
CHECKS   = 0
FAILED   = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def run(*argv):
    '''convert.main under captured stderr; (rc, stderr text).'''
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = convert.main([str(a) for a in argv])
    return rc, err.getvalue()


def opens(path):
    '''the sentence hdf5.open refuses a file with, or None.'''
    try:
        hdf5.open(path).close()
    except hdf5.Hdf5Error as exc:
        return str(exc)
    return None


def reads(path, name, box=None):
    '''the sentence a read is refused with, or None.'''
    try:
        with hdf5.open(path) as f:
            f[name].read(box)
    except hdf5.Hdf5Error as exc:
        return str(exc)
    return None


def cut(box):
    return tuple(slice(None) if b is None else slice(*b) for b in box)


## ---- the suite's own writer, from the spec -------------------------

def pad8(b):
    return bytes(b) + b'\0' * (-len(b) % 8)


class Writer:
    '''an HDF5 file of the first layout built in memory: addresses
    count from the superblock, which close() writes last.

    Args:
        userblock : bytes ahead of the superblock, 0 or 512 times a
                    power of two
        version   : the superblock's, 0 or 1
        noff      : bytes of an offset
        nlen      : bytes of a length
        leaf_k    : a symbol table node holds 2 * leaf_k entries
        chunk_k   : a chunk B-tree node holds 2 * chunk_k entries
    '''

    def __init__(self, userblock=0, version=0, noff=8, nlen=8, leaf_k=4,
                 chunk_k=4):
        self.userblock = userblock
        self.version   = version
        self.noff      = noff
        self.nlen      = nlen
        self.leaf_k    = leaf_k
        self.chunk_k   = chunk_k
        self.undef     = (1 << 8 * noff) - 1
        self.buf       = bytearray(24 + 4 * (version == 1) + 6 * noff + 24)
        self.root      = {}

    def off(self, n):
        return int(n).to_bytes(self.noff, 'little')

    def len_(self, n):
        return int(n).to_bytes(self.nlen, 'little')

    def put(self, data):
        '''append bytes on an 8-byte boundary; their address.'''
        self.buf += b'\0' * (-len(self.buf) % 8)
        at = len(self.buf)
        self.buf += data
        return at

    ## ---- messages ------------------------------------------------------

    def space(self, shape, ver=1, null=False):
        dims = b''.join(self.len_(n) for n in shape)
        if ver == 1:
            return bytes([1, len(shape), 0, 0]) + b'\0' * 4 + dims
        return bytes([2, len(shape), 0, 2 if null else 1]) + dims

    @staticmethod
    def dtype(dt, cls=None):
        dt  = np.dtype(dt)
        big = dt.byteorder == '>'
        n   = dt.itemsize
        if cls is not None:
            return bytes([0x10 | cls, 0, 0, 0]) + (n).to_bytes(4, 'little')
        if dt.kind == 'S':
            return bytes([0x13, 0, 0, 0]) + n.to_bytes(4, 'little')
        if dt.kind in 'iu':
            bits = (1 if big else 0) | (8 if dt.kind == 'i' else 0)
            return (bytes([0x10, bits, 0, 0]) + n.to_bytes(4, 'little')
                    + (0).to_bytes(2, 'little')
                    + (8 * n).to_bytes(2, 'little'))
        eloc, esize, msize, bias = {2: (10, 5, 10, 15), 4: (23, 8, 23, 127),
                                    8: (52, 11, 52, 1023)}[n]
        return (bytes([0x11, (1 if big else 0) | 0x20, 8 * n - 1, 0])
                + n.to_bytes(4, 'little') + (0).to_bytes(2, 'little')
                + (8 * n).to_bytes(2, 'little')
                + bytes([eloc, esize, 0, msize]) + bias.to_bytes(4, 'little'))

    @staticmethod
    def filters(ids, ver=1):
        out = bytes([ver, len(ids)]) + (b'\0' * 6 if ver == 1 else b'')
        for fid, vals in ids:
            name = b'deflate\0' if fid == 1 and ver == 1 else b''
            out += fid.to_bytes(2, 'little')
            if ver == 1 or fid >= 256:
                out += len(name).to_bytes(2, 'little')
            out += (0).to_bytes(2, 'little') + len(vals).to_bytes(2, 'little')
            out += name + b''.join(v.to_bytes(4, 'little') for v in vals)
            if ver == 1 and len(vals) % 2:
                out += b'\0' * 4
        return out

    def attr(self, name, value, ver=1):
        value = np.asarray(value)
        name  = name.encode() + b'\0'
        typ   = self.dtype(value.dtype)
        spc   = self.space(value.shape)
        head  = bytes([ver, 0]) + len(name).to_bytes(2, 'little') \
            + len(typ).to_bytes(2, 'little') + len(spc).to_bytes(2, 'little')
        if ver == 1:
            return head + pad8(name) + pad8(typ) + pad8(spc) \
                + value.tobytes()
        return head + (b'\0' if ver == 3 else b'') + name + typ + spc \
            + value.tobytes()

    def header(self, msgs, split=0, ver=1):
        '''an object header of version 1 from [(type, data)] or
        [(type, data, flags)]; split puts the messages from that one on
        in a continuation block. its address.'''
        def pack(ms):
            out = b''
            for m in ms:
                data = pad8(m[1])
                out += m[0].to_bytes(2, 'little') \
                    + len(data).to_bytes(2, 'little') \
                    + bytes([m[2] if len(m) > 2 else 0, 0, 0, 0]) + data
            return out
        nmsg = len(msgs)
        if split:
            tail = self.put(pack(msgs[split:]))
            more = len(pack(msgs[split:]))
            msgs = msgs[:split] + [(0x0010, self.off(tail) + self.len_(more))]
            nmsg += 1
        body = pack(msgs)
        if ver == 2:
            return self.put(b'OHDR' + bytes([2, 0]) + b'\0' * 26)
        return self.put(bytes([ver, 0]) + nmsg.to_bytes(2, 'little')
                        + (1).to_bytes(4, 'little')
                        + len(body).to_bytes(4, 'little') + b'\0' * 4 + body)

    ## ---- datasets ------------------------------------------------------

    def tree(self, ents, nd):
        '''a chunk B-tree over [(first index, address, bytes, mask)],
        already in order; the root's address.'''
        def key(off, size=0, mask=0):
            return size.to_bytes(4, 'little') + mask.to_bytes(4, 'little') \
                + b''.join(int(o).to_bytes(8, 'little')
                           for o in tuple(off) + (0,))
        last  = tuple(2 ** 40 for _ in range(nd))
        level = 0
        nodes = ents
        while True:
            full, group = 2 * self.chunk_k, []
            for a in range(0, len(nodes), full):
                part = nodes[a:a + full]
                body = b''.join(key(off, size, mask) + self.off(addr)
                                for off, addr, size, mask in part)
                addr = self.put(b'TREE' + bytes([1, level])
                                + len(part).to_bytes(2, 'little')
                                + self.off(self.undef) * 2 + body + key(last))
                group.append((part[0][0], addr, 0, 0))
            if len(group) == 1:
                return group[0][1]
            nodes, level = group, level + 1

    def dataset(self, name, data, chunks=None, deflate=None, shuffle=False,
                compact=False, layout_ver=3, space_ver=1, filter_ver=1,
                fill=None, fill_ver=2, attrs=None, attr_ver=1, split=0,
                skip=(), mask=None, extra=None, type_msg=None, header_ver=1,
                filter_ids=None, shared=False, space_null=False):
        '''a dataset of the array data, laid out as asked. skip names
        chunks (by their first index) left unwritten, mask the filter
        mask of every chunk; the rest overrides one message.'''
        data  = np.asarray(data)
        dt    = data.dtype
        nd    = data.ndim
        pipe  = []
        if shuffle:
            pipe.append((2, (dt.itemsize,)))
        if deflate is not None:
            pipe.append((1, (deflate,)))
        if filter_ids is not None:
            pipe = filter_ids
        msgs  = [(0x0001, self.space(data.shape, ver=space_ver,
                                     null=space_null)),
                 (0x0003, type_msg or self.dtype(dt), 2 if shared else 0)]
        if fill is not None:
            val = np.array(fill, dtype=dt).tobytes()
            if fill_ver == 0:
                msgs.append((0x0004, len(val).to_bytes(4, 'little') + val))
            elif fill_ver == 3:
                msgs.append((0x0005, bytes([3, 0x20])
                             + len(val).to_bytes(4, 'little') + val))
            else:
                msgs.append((0x0005, bytes([fill_ver, 2, 0, 1])
                             + len(val).to_bytes(4, 'little') + val))
        if compact:
            raw = data.tobytes()
            msgs.append((0x0008, bytes([3, 0])
                         + len(raw).to_bytes(2, 'little') + raw))
        elif chunks is None:
            addr = self.put(data.tobytes()) if data.size else self.undef
            if layout_ver == 3:
                lay = bytes([3, 1]) + self.off(addr) \
                    + self.len_(data.nbytes)
            else:
                lay = bytes([layout_ver, nd, 1, 0]) + b'\0' * 4 \
                    + self.off(addr) \
                    + b''.join(n.to_bytes(4, 'little') for n in data.shape)
            msgs.append((0x0008, lay))
        else:
            ents = []
            grid = [range(0, n, c) for n, c in zip(data.shape, chunks)]
            for off in np.ndindex(*[len(g) for g in grid]):
                off = tuple(g[k] for g, k in zip(grid, off))
                if off in skip:
                    continue
                blk = np.zeros(chunks, dtype=dt)
                if fill is not None:
                    blk[...] = fill
                part = data[tuple(slice(o, o + c)
                                  for o, c in zip(off, chunks))]
                blk[tuple(slice(0, n) for n in part.shape)] = part
                raw = blk.tobytes()
                bits = mask or 0
                for k, (fid, _) in enumerate(pipe):
                    if bits >> k & 1:
                        continue
                    if fid == 2:
                        raw = np.frombuffer(raw, np.uint8).reshape(
                            -1, dt.itemsize).T.tobytes()
                    elif fid == 1:
                        raw = zlib.compress(raw, pipe[k][1][0])
                ents.append((off, self.put(raw), len(raw), bits))
            root = self.tree(ents, nd) if ents else self.undef
            dims = b''.join(int(c).to_bytes(4, 'little')
                            for c in tuple(chunks) + (dt.itemsize,))
            if layout_ver == 3:
                lay = bytes([3, 2, nd + 1]) + self.off(root) + dims
            else:
                lay = bytes([layout_ver, nd + 1, 2, 0]) + b'\0' * 4 \
                    + self.off(root) + dims
            msgs.append((0x0008, lay))
            if pipe:
                msgs.append((0x000B, self.filters(pipe, ver=filter_ver)))
        for key, val in (attrs or {}).items():
            msgs.append((0x000C, self.attr(key, val, ver=attr_ver)))
        msgs += extra or []
        node = self.root
        *path, leaf = name.split('/')
        for part in path:
            node = node.setdefault(part, {})
        node[leaf] = self.header(msgs, split=split, ver=header_ver)

    ## ---- groups and the superblock ----------------------------------------

    def group(self, members):
        '''a group of {name: object header address, a dict of members,
        or None for a symbolic link}; (header, B-tree, heap) addresses.'''
        heap  = bytearray(b'\0' * 8)
        ents  = []
        for name in sorted(members):
            obj   = members[name]
            at    = len(heap)
            heap += pad8(name.encode() + b'\0')
            if isinstance(obj, dict):
                hdr, bt, hp = self.group(obj)
                ents.append(self.off(at) + self.off(hdr)
                            + (1).to_bytes(4, 'little') + b'\0' * 4
                            + pad8(self.off(bt) + self.off(hp)).ljust(16,
                                                                      b'\0'))
            elif obj is None:
                ents.append(self.off(at) + self.off(self.undef)
                            + (2).to_bytes(4, 'little') + b'\0' * 20)
            else:
                ents.append(self.off(at) + self.off(obj) + b'\0' * 24)
            ents[-1] = (at, ents[-1])
        data  = self.put(bytes(heap))
        hp    = self.put(b'HEAP' + b'\0' * 4 + self.len_(len(heap))
                         + self.len_((1 << 8 * self.nlen) - 1)
                         + self.off(data))
        full  = 2 * self.leaf_k
        kids  = []
        for a in range(0, len(ents), full):
            part = ents[a:a + full]
            node = self.put(b'SNOD' + bytes([1, 0])
                            + len(part).to_bytes(2, 'little')
                            + b''.join(e for _, e in part))
            kids.append((part[-1][0], node))
        if not kids:
            kids = [(0, self.put(b'SNOD' + bytes([1, 0, 0, 0])))]
        ## one node over the symbol table nodes, or two levels when asked
        ## for by a small leaf_k and many members
        level = 0
        while True:
            group = []
            for a in range(0, len(kids), 8):
                part = kids[a:a + 8]
                body = self.len_(0) + b''.join(self.off(addr) + self.len_(k)
                                               for k, addr in part)
                node = self.put(b'TREE' + bytes([0, level])
                                + len(part).to_bytes(2, 'little')
                                + self.off(self.undef) * 2 + body)
                group.append((part[-1][0], node))
            if len(group) == 1:
                break
            kids, level = group, level + 1
        bt  = group[0][1]
        hdr = self.header([(0x0011, self.off(bt) + self.off(hp))])
        return hdr, bt, hp

    def close(self, base=None, eof=None, sb_version=None):
        '''the file's bytes: the groups, then the superblock at the
        front. base and eof override what the superblock states.'''
        hdr, bt, hp = self.group(self.root)
        ver  = self.version if sb_version is None else sb_version
        used = self.userblock + len(self.buf)
        sb   = b'\x89HDF\r\n\x1a\n' + bytes([ver, 0, 0, 0, 0, self.noff,
                                               self.nlen, 0])
        sb  += self.leaf_k.to_bytes(2, 'little') + (16).to_bytes(2, 'little')
        sb  += b'\0' * 4
        if self.version == 1:
            sb += self.chunk_k.to_bytes(2, 'little') + b'\0' * 2
        sb  += self.off(self.userblock if base is None else base)
        sb  += self.off(self.undef)
        sb  += self.off(used if eof is None else eof)
        sb  += self.off(self.undef)
        sb  += self.off(0) + self.off(hdr) + (1).to_bytes(4, 'little') \
            + b'\0' * 4 + pad8(self.off(bt) + self.off(hp)).ljust(16, b'\0')
        self.buf[:len(sb)] = sb
        return b'\0' * self.userblock + bytes(self.buf)


def write(tmp, name, data):
    path = tmp / name
    path.write_bytes(data)
    return path


def one(tmp, name, data, wkw=None, **kw):
    '''a file of one dataset x, written as asked; its path.'''
    w = Writer(**(wkw or {}))
    w.dataset('x', data, **kw)
    return write(tmp, name, w.close())


def same(path, name, ref, what, boxes=()):
    '''a dataset read whole, by boxes and by its own tiling, against
    the array put in.'''
    with hdf5.open(path) as f:
        d = f[name]
        x = d.read()
        check(x.shape == ref.shape and x.dtype == ref.dtype.newbyteorder('=')
              and np.array_equal(x, ref), f'{what}: read whole, {x.shape} '
              f'{x.dtype} against {ref.shape} {ref.dtype}')
        for box in boxes:
            check(np.array_equal(d.read(box), ref[cut(box)]),
                  f'{what}: box {box}')
        got = np.empty(ref.shape, dtype=x.dtype)
        n   = 0
        for box in d.boxes(limit=1024):
            got[cut(box)] = d.read(box)
            n += 1
        check(np.array_equal(got, ref), f'{what}: tiled by {n} boxes')
        return d.layout, d.chunks, list(d.filters), dict(d.attrs), n


## ---- the suite's own files ---------------------------------------------

def layouts(tmp):
    '''samples whole, in the header, and in chunks; every version of
    the messages; the sizes of offsets and lengths.'''
    a = fdef.ramp((6, 50), '<f8')
    for ver in (1, 2, 3):
        p = one(tmp, f'whole{ver}.h5', a, layout_ver=ver, space_ver=1 + ver % 2)
        lay, *_ = same(p, 'x', a, f'contiguous, layout version {ver}',
                       [[(1, 3), (10, 20)], [None, (49, 50)], [(0, 0), None]])
        check(lay == 'contiguous', f'layout version {ver} is {lay}')
    p = one(tmp, 'compact.h5', a[:2, :9], compact=True)
    lay, *_ = same(p, 'x', a[:2, :9], 'compact', [[(1, 2), (3, 7)]])
    check(lay == 'compact', f'compact is {lay}')
    for ver in (1, 2, 3):
        p = one(tmp, f'chunk{ver}.h5', a, chunks=(4, 8), layout_ver=ver)
        lay, ch, *_ = same(p, 'x', a, f'chunked, layout version {ver}',
                           [[(3, 5), (7, 9)], [(5, 6), (48, 50)]])
        check((lay, ch) == ('chunked', (4, 8)), f'chunks {lay} {ch}')
    for noff, nlen in ((4, 4), (8, 4), (4, 8), (2, 2)):
        p = one(tmp, f'size{noff}{nlen}.h5', a, chunks=(4, 8), deflate=1,
                wkw={'noff': noff, 'nlen': nlen},
                attrs={'n': np.int32(7)})
        *_, attrs, _ = same(p, 'x', a, f'offsets of {noff} bytes, lengths '
                            f'of {nlen}')
        check(attrs == {'n': 7}, f'sizes {noff} {nlen}: attrs {attrs}')
    p = one(tmp, 'sb1.h5', a, chunks=(4, 8), wkw={'version': 1})
    same(p, 'x', a, 'superblock version 1')
    with hdf5.open(p) as f:
        check(f.version == 1 and f.base == 0 and f.matlab is None,
              f'superblock 1: version {f.version}, base {f.base}')
    p = one(tmp, 'scalar.h5', np.float32(3.5))
    with hdf5.open(p) as f:
        x = f['x'].read()
        check(x.shape == () and x.item() == 3.5 and list(f['x'].boxes())
              == [[]], f'a scalar: {x!r}')
    p = one(tmp, 'split.h5', a, chunks=(4, 8), deflate=2, split=2,
            attrs={'k': np.float64(2.5)})
    *_, attrs, _ = same(p, 'x', a, 'a header continued in a second block')
    check(attrs == {'k': 2.5}, f'continued header: attrs {attrs}')


def types(tmp):
    '''every whole number and IEEE float, both byte orders, with and
    without each filter, the filter message in both versions.'''
    k = 0
    for dt in ('<i1', '<u1', '<i2', '>i2', '<u2', '<i4', '>i4', '<u4',
               '<i8', '>i8', '<u8', '<f2', '<f4', '>f4', '<f8', '>f8'):
        a   = fdef.ramp((5, 103), dt)
        k  += 1
        kw  = {'shuffle': k % 2 == 0, 'deflate': 4 if k % 3 else None,
               'filter_ver': 1 + k % 2}
        p   = one(tmp, f'type{k}.h5', a, chunks=(2, 10), **kw)
        _, _, filt, *_ = same(p, 'x', a, f'{dt} {kw}',
                              [[(1, 4), (95, 103)], [(4, 5), (0, 11)]])
        want = [n for n, on in (('shuffle', kw['shuffle']),
                                ('deflate', kw['deflate'])) if on]
        check([f[1] for f in filt] == want, f'{dt}: filters {filt}')
        with hdf5.open(p) as f:
            check(f['x'].dtype == np.dtype(dt), f'{dt}: stored as '
                  f'{f["x"].dtype}')
    ## a chunk whose mask says a filter was skipped is read as stored
    a = fdef.ramp((4, 16), '<f4')
    p = one(tmp, 'mask.h5', a, chunks=(2, 8), shuffle=True, deflate=1,
            mask=0b10)
    same(p, 'x', a, 'chunks with deflate skipped by their mask')
    p = one(tmp, 'mask2.h5', a, chunks=(2, 8), shuffle=True, deflate=1,
            mask=0b01)
    same(p, 'x', a, 'chunks with shuffle skipped by their mask')


def trees(tmp):
    '''chunk trees of one, two and three levels in one, two and three
    axes, the branches a box needs and no more; chunks never written.'''
    a = fdef.ramp((1, 900), '<i2')
    p = one(tmp, 'deep.h5', a, chunks=(1, 4), wkw={'chunk_k': 2})
    same(p, 'x', a, '225 chunks, four to a node',
         [[None, (440, 460)], [None, (899, 900)]])
    with hdf5.open(p) as f:
        d = f['x']
        d.read([None, (440, 444)])
        part = len(d._nodes)
        full = len(d._chunks_in(None, None))
        check(full == 225 and part == 4 and len(d._nodes) > 60,
              f'one chunk of 225 read through {part} nodes of '
              f'{len(d._nodes)} (want 4, a path of the tree)')
    b = fdef.ramp((40, 400), '<f8')
    c = fdef.ramp((12, 30, 50), '>f4')
    rng = np.random.default_rng(3)
    for name, ref, ch in (('grid2', b, (4, 10)), ('grid3', c, (2, 5, 5))):
        p = one(tmp, f'{name}.h5', ref, chunks=ch, deflate=1)
        same(p, 'x', ref, f'{name}: a grid of chunks')
        bad = 0
        with hdf5.open(p) as f:
            for _ in range(200):
                box = []
                for n in ref.shape:
                    lo = int(rng.integers(0, n))
                    box.append((lo, int(rng.integers(lo, n + 1))))
                bad += not np.array_equal(f['x'].read(box), ref[cut(box)])
        check(bad == 0, f'{name}: {bad} of 200 random boxes differ')
    ## chunks never written read as the fill value, zero without one
    h    = np.zeros((4, 100))
    skip = {(0, 0), (2, 50), (2, 90)}
    for ver in (0, 1, 2, 3):
        ref = fdef.ramp((4, 100), '<f8')
        for o in skip:
            ref[o[0]:o[0] + 2, o[1]:o[1] + 10] = -7.5
        p = one(tmp, f'holes{ver}.h5', fdef.ramp((4, 100), '<f8'),
                chunks=(2, 10), deflate=1, fill=-7.5, fill_ver=ver,
                skip=skip)
        same(p, 'x', ref, f'holes, fill value message version {ver}',
             [[(1, 3), (45, 65)]])
    p = one(tmp, 'nofill.h5', fdef.ramp((4, 100), '<f8'), chunks=(2, 10),
            skip={(0, 0)})
    with hdf5.open(p) as f:
        check(not f['x'].read([(0, 2), (0, 10)]).any(),
              'a chunk never written, no fill value: zeros')
    w = Writer()
    w.dataset('x', h, chunks=(2, 10),
              skip={(i, j) for i in (0, 2) for j in range(0, 100, 10)})
    p = write(tmp, 'empty.h5', w.close())
    same(p, 'x', h, 'no chunk written at all')
    p = one(tmp, 'nothing.h5', np.zeros((0, 5), '<f4'))
    with hdf5.open(p) as f:
        check(f['x'].read().shape == (0, 5) and not list(f['x'].boxes()),
              'a dataset of no samples')


def groups(tmp):
    '''groups in groups, many members, attributes, and what is left
    unread: each with a note, none stopping the file.'''
    w = Writer(leaf_k=1)
    for k in range(40):
        w.dataset(f'set{k:02d}', np.arange(k + 1, dtype='<f8'))
    w.dataset('a/b/c/deep', fdef.ramp((3, 7), '<i4'), chunks=(2, 4))
    w.dataset('a/side', fdef.ramp((2, 2), '<f4'),
              attrs={'n': np.int32(5), 'v': np.array([1.5, 2.5]),
                     'unit': np.bytes_('m/s'),
                     'two': np.array([b'ab', b'cd'])})
    for ver in (2, 3):
        w.dataset(f'attr{ver}', fdef.ramp((2, 2), '<f4'), attr_ver=ver,
                  attrs={'n': np.int16(-3), 'unit': np.bytes_('s')})
    w.dataset('words', np.array([b'ab', b'cd']))
    w.dataset('table', np.zeros(3, '<f8'), type_msg=Writer.dtype('<f8', 6))
    w.dataset('later', np.zeros(3, '<f8'), header_ver=2)
    w.dataset('named', np.zeros(3, '<f8'), shared=True)
    w.dataset('null', np.zeros(3, '<f8'), space_ver=2, space_null=True)
    w.dataset('away', np.zeros(3, '<f8'), extra=[(0x0007, b'\0' * 16)])
    w.dataset('odd', np.zeros((2, 4), '<f8'), chunks=(2, 2),
              filter_ids=[(32000, (1, 2, 3))])
    w.root['soft'] = None
    w.root['type'] = w.header([(0x0003, Writer.dtype('<f8'))])
    p = write(tmp, 'groups.h5', w.close())
    with hdf5.open(p) as f:
        sets = [n for n in f.names if n.startswith('set')]
        check(sets == [f'set{k:02d}' for k in range(40)],
              f'40 members in order: {len(sets)}')
        check(all(np.array_equal(f[f'set{k:02d}'].read(),
                                 np.arange(k + 1.0)) for k in range(40)),
              'each of 40 members reads as written')
        check(np.array_equal(f['a/b/c/deep'].read(), fdef.ramp((3, 7),
                                                              '<i4'))
              and '/a/b/c/deep' in f, 'a dataset three groups down')
        at = f['a/side'].attrs
        check(at['n'] == 5 and np.array_equal(at['v'], [1.5, 2.5])
              and at['unit'] == 'm/s' and at['two'] == ['ab', 'cd'],
              f'attributes: {at}')
        for ver in (2, 3):
            check(f[f'attr{ver}'].attrs == {'n': -3, 'unit': 's'},
                  f'attribute message version {ver}: '
                  f'{f[f"attr{ver}"].attrs}')
        why = {'words': 'its samples are text',
               'table': 'its samples are compound (datatype class 6',
               'named': 'shared with other objects',
               'null': 'its dataspace is null',
               'away': 'kept in other files',
               'odd': 'went through the filter 32000 filter'}
        for name, needle in why.items():
            check(name in f.names and needle in (f[name].why or ''),
                  f'{name}: listed, why {f[name].why!r} lacks {needle!r}')
        notes = '\n'.join(f.notes)
        for name, needle in (('soft', 'it is a symbolic link'),
                             ('later', 'its object header is version 2'),
                             ('type', 'it is neither a group nor a dataset')):
            check(name not in f.names
                  and f'{name} is left unread: {needle}' in notes,
                  f'{name}: a note with {needle!r} in {notes!r}')
    for name, needle in why.items():
        got = reads(p, name) or ''
        check(f'dataset {name} is not read: ' in got and needle in got
              and 'docs/specs/hdf5-v1.md sect. 1' in got,
              f'reading {name}: {got!r}')
    got = reads(p, 'later') or ''
    check('later is not read: its object header is version 2' in got,
          f'asking for an object left unread: {got!r}')
    got = reads(p, 'nowhere') or ''
    check('holds no dataset named nowhere; its datasets are: ' in got
          and 'set00' in got, f'asking for a name not there: {got!r}')
    got = reads(p, 'set03', [(0, 9)]) or ''
    check('asks for indices 0 to 9 of axis 0, which has 4' in got,
          f'a box past the end: {got!r}')
    got = reads(p, 'set03', [None, None]) or ''
    check('names 2 axes and the dataset has 1' in got,
          f'a box of the wrong rank: {got!r}')
    ## two levels of group nodes
    w = Writer(leaf_k=1)
    for k in range(70):
        w.dataset(f'm{k:02d}', np.arange(k % 5 + 1, dtype='<i2'))
    p = write(tmp, 'wide.h5', w.close())
    with hdf5.open(p) as f:
        check(f.names == [f'm{k:02d}' for k in range(70)]
              and all(f[f'm{k:02d}'].shape == (k % 5 + 1,)
                      for k in range(70)), '70 members, two levels of nodes')


def matlab(tmp):
    '''a header block ahead of the superblock, as a MATLAB 7.3
    MAT-file has, and where addresses then count from.'''
    a    = fdef.ramp((7, 400), '<f8')
    head = fdef.MATLAB_HEAD.ljust(116) + b'\0' * 8 + b'\x00\x02IM'
    for block in (512, 1024, 2048):
        w = Writer(userblock=block)
        w.dataset('gather', a, chunks=(7, 8), deflate=3,
                  attrs={'MATLAB_class': np.bytes_('double')})
        raw = w.close()
        p   = write(tmp, f'm{block}.mat', head + raw[len(head):])
        same(p, 'gather', a, f'a header block of {block} bytes',
             [[None, (0, 16)], [(6, 7), (397, 400)]])
        with hdf5.open(p) as f:
            check(f.base == block and f.matlab == fdef.MATLAB_HEAD.decode()
                  and f['gather'].attrs == {'MATLAB_class': 'double'}
                  and not f.notes,
                  f'block {block}: base {f.base}, header {f.matlab!r}')
    ## a base address that is not where the superblock is: the
    ## superblock's place rules, and a note says so
    w = Writer(userblock=512)
    w.dataset('gather', a, chunks=(7, 8))
    p = write(tmp, 'moved.h5', w.close(base=0))
    same(p, 'gather', a, 'a stated base address of 0 under a block of 512')
    with hdf5.open(p) as f:
        check(len(f.notes) == 1 and 'states a base address of 0; addresses '
              'are counted from the superblock' in f.notes[0],
              f'a moved file: notes {f.notes}')


def damage(tmp):
    '''every refusal of a file that is not one read, or is damaged.'''
    a    = fdef.ramp((6, 40), '<f8')
    w    = Writer()
    w.dataset('x', a, chunks=(3, 8), deflate=1)
    good = w.close()
    p    = write(tmp, 'good.h5', good)
    check(opens(p) is None, 'the undamaged file opens')

    def refused(name, data, needle, read=False):
        q   = write(tmp, name, data)
        got = (reads(q, 'x') if read else opens(q)) or ''
        check(needle in got, f'{name}: {got!r} lacks {needle!r}')

    refused('text.h5', b'not hdf5 at all\n' * 40,
            'no HDF5 signature at byte 0, 512, 1024 or any doubling of it: '
            'the file is not an HDF5 file (docs/specs/hdf5-v1.md sect. 2)')
    refused('empty.h5', b'', 'the file is not an HDF5 file')
    refused('level5.mat', b'MATLAB 5.0 MAT-file, Platform: x' + b'\0' * 600,
            'the file is a level 5 MAT-file (MATLAB versions 5 to 7), which '
            'is not HDF5: gabbro.io.mat5 reads it from python')
    for ver in (2, 3):
        refused(f'sb{ver}.h5', Writer().close(sb_version=ver),
                f'its superblock is version {ver}, the layout HDF5 1.8 and '
                f'later write when asked for the latest format; versions 0 '
                f'and 1 are read. docs/specs/hdf5-v1.md sect. 6 says how to '
                f'rewrite the file in the first layout')
    refused('sb9.h5', Writer().close(sb_version=9),
            'its superblock states version 9, which no HDF5 release writes')
    refused('cut.h5', good[:len(good) - 100],
            f'is {len(good) - 100} bytes and its superblock says its data '
            f'ends at byte {len(good)}: the file is cut short, as a '
            f'download that did not finish is')
    bad = bytearray(good)
    bad[13] = 3
    refused('off3.h5', bytes(bad), 'its superblock gives 3 bytes to '
            'offsets; 2, 4 and 8 are read')
    ## a chunk that does not inflate, and one of the wrong length
    with hdf5.open(p) as f:
        addr, size, _ = f['x']._chunks_in(None, None)[(0, 0)]
    bad = bytearray(good)
    bad[addr:addr + 4] = b'\xff\xff\xff\xff'
    refused('inflate.h5', bytes(bad), 'the chunk of x at index (0, 0) does '
            'not inflate', read=True)
    w = Writer()
    w.dataset('x', a, chunks=(3, 8), deflate=1,
              type_msg=Writer.dtype('<f4'))
    refused('length.h5', w.close(), 'with samples of 8 bytes, and its type '
            'has 4: the file is damaged', read=True)
    ## a tree node and a heap that are not what their address says
    for name, sig, needle in (('tree.h5', b'TREE\x01', 'should begin a node '
                               'of the chunk B-tree of x (TREE, type 1)'),
                              ('heap.h5', b'HEAP', 'should begin the name '
                               'heap of group / (HEAP)'),
                              ('snod.h5', b'SNOD', 'should begin a node of '
                               'group / (TREE of type 0, or SNOD)')):
        at  = good.rindex(sig) if sig != b'TREE\x01' else good.index(sig)
        bad = bytearray(good)
        bad[at:at + 4] = b'XXXX'
        refused(name, bytes(bad), needle, read=name == 'tree.h5')
    ## the root group in the later layout
    w = Writer()
    w.root = {}
    raw = bytearray(w.close())
    at  = raw.index(b'\x11\x00\x10\x00')
    raw[at:at + 2] = b'\x02\x00'
    refused('links.h5', bytes(raw), 'the root group is not read: it is a '
            'group of the later layout')
    ## a layout message of the later version: listed, and refused by name
    w = Writer()
    w.dataset('x', a, extra=[(0x0008, bytes([4, 2, 0, 2, 4]) + b'\0' * 11)])
    q = write(tmp, 'layout4.h5', w.close())
    got = reads(q, 'x') or ''
    check('its data layout message is version 4, the chunk indexes and '
          'virtual datasets of HDF5 1.10 and later' in got
          and 'sect. 6 how to rewrite a file so that it is' in got,
          f'layout version 4: {got!r}')


def fixtures():
    '''the files the HDF5 library wrote: their digests, then every
    dataset against the arrays the library was given.'''
    man = json.loads((FIXTURES / 'MANIFEST.json').read_text())
    for name, digest in man['sha256'].items():
        got = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
        check(got == digest, f'{name}: sha256 differs from MANIFEST.json')
    p = FIXTURES / 'library.h5'
    for name, (shape, dtype, kw) in fdef.LIBRARY.items():
        ref = fdef.ramp(shape, dtype)
        box = [(n // 3, n - n // 4) for n in shape]
        lay, ch, filt, _, _ = same(p, name, ref, f'library.h5 {name}', [box])
        check(ch == kw.get('chunks') and lay
              == ('chunked' if 'chunks' in kw else 'contiguous'),
              f'library.h5 {name}: {lay} {ch}')
        check([f[1] for f in filt]
              == [n for n, key in (('shuffle', 'shuffle'),
                                   ('deflate', 'compression')) if key in kw],
              f'library.h5 {name}: filters {filt}')
    same(p, 'holes', fdef.holes(), 'library.h5 holes',
         [[(1, 4), (15, 100)]])
    same(p, 'never', np.zeros((3, 30), '<i4'), 'library.h5 never')
    same(p, 'again', fdef.ramp((6, 50), '<f8'), 'library.h5 a second name')
    with hdf5.open(p) as f:
        check(f.version == 0 and f.base == 0, 'library.h5 is superblock 0')
        at = f['plain'].attrs
        check(at.get('count') == 5 and at.get('unit') == 'm/s'
              and np.array_equal(at.get('pair'), [1.5, 2.5])
              and 'note' not in at, f'library.h5 attributes: {at}')
        check('its samples are text' in f['words'].why
              and 'compound' in f['table'].why
              and 'fletcher32 filter' in f['checked'].why,
              'library.h5: text, compound and fletcher32 are named')
        check(any('soft is left unread: it is a symbolic link' in n
                  for n in f.notes), f'library.h5 notes: {f.notes}')
        d = f['grid/cube']
        d.read([(0, 1), (0, 1), (0, 1)])
        part = len(d._nodes)
        d._chunks_in(None, None)
        check(part < len(d._nodes), f'library.h5 grid/cube: one chunk '
              f'through {part} nodes of {len(d._nodes)}')
    p = FIXTURES / 'matlab73.mat'
    same(p, 'gather', fdef.gather(), 'matlab73.mat gather',
         [[None, (592, 616)], [(3, 4), (1199, 1200)]])
    with hdf5.open(p) as f:
        d = f['gather']
        check(f.base == 512 and f.matlab == fdef.MATLAB_HEAD.decode()
              and d.attrs == {'MATLAB_class': 'double'}
              and d.chunks == (7, 8) and d.filters == [(1, 'deflate', (3,))],
              f'matlab73.mat: base {f.base}, {d.attrs}, {d.filters}')


## ---- the converter ---------------------------------------------------

def converter(tmp):
    '''convert from=hdf5 to=rsf: the axes, the keys, the note, and
    every refusal of sect. 5.'''
    src = FIXTURES / 'matlab73.mat'
    dst = tmp / 'gather.rsf'
    rc, err = run('from=hdf5', 'to=rsf', src, dst, 'pack=y')
    f = rsf.open(dst)
    check(rc == 0 and f.rsf_shape == (1200, 7)
          and f.data_format == 'native_double'
          and np.array_equal(np.asarray(f.array), fdef.gather()),
          f'matlab73.mat to rsf: rc {rc}, {f.rsf_shape}, {f.data_format}')
    check(all((a.d, a.o, a.label, a.unit) == (1.0, 0.0, None, None)
              for a in f.axes)
          and f.header.get('hdf5_dataset') == 'gather'
          and f.header.get('matlab_class') == 'double',
          f'matlab73.mat to rsf: axes {f.axes}, keys {f.header}')
    check(f'convert: {src}: dataset gather (float64) -> {dst} (n1=1200 '
          f'n2=7); the file states no sampling, so every axis is written '
          f'with d=1 and o=0 and no label: set them with put' in err,
          f'the note: {err!r}')
    src = FIXTURES / 'library.h5'
    for name, fmt in (('plain', 'native_double'), ('packed', 'native_short'),
                      ('grid/cube', 'native_float'),
                      ('bytes', 'native_uchar')):
        shape, dtype, _ = fdef.LIBRARY[name]
        rc, err = run('from=hdf5', 'to=rsf', src, dst, 'pack=y',
                      f'dataset={name}')
        f = rsf.open(dst)
        check(rc == 0 and f.rsf_shape == tuple(reversed(shape))
              and f.data_format == fmt
              and np.array_equal(np.asarray(f.array), fdef.ramp(shape, dtype))
              and 'matlab_class' not in f.header,
              f'library.h5 {name} to rsf: rc {rc}, {f.rsf_shape}, '
              f'{f.data_format}')
        check('left unread: it is a symbolic link' in err,
              f'library.h5 {name}: the file\'s notes on stderr: {err!r}')

    def refused(what, needle, *argv):
        rc, err = run(*argv)
        check(rc == 1 and needle in err, f'{what}: rc={rc}, {err!r} lacks '
              f'{needle!r}')

    refused('more than one dataset, none named',
            'holds 8 datasets that can be read, so dataset= must name the '
            'one to convert; its datasets are: again (6 by 50, float64); '
            'bytes (3 by 40, uint8); checked (not read: its chunks went '
            'through the fletcher32 filter',
            'from=hdf5', 'to=rsf', src, dst)
    refused('a name not in the file',
            'holds no dataset named nope; its datasets are: again, bytes',
            'from=hdf5', 'to=rsf', src, dst, 'dataset=nope')
    refused('a dataset not read',
            'dataset words is not read: its samples are text; whole '
            'numbers and IEEE floating-point numbers are read. '
            'docs/specs/hdf5-v1.md sect. 1 lists what is read',
            'from=hdf5', 'to=rsf', src, dst, 'dataset=words')
    refused('a type rsf does not hold',
            'dataset wide holds int64 samples, and an rsf file holds '
            'float32, float64, int32, int16 or uint8; read it in python '
            'with gabbro.io.hdf5 and write the type you choose',
            'from=hdf5', 'to=rsf', src, dst, 'dataset=wide')
    p = one(tmp, 'scalar2.h5', np.float32(3.5))
    refused('a scalar', 'has shape (), no cube to write',
            'from=hdf5', 'to=rsf', p, dst)
    refused('dataset= with another format',
            'dataset= names the dataset of an HDF5 file, so it is read '
            'with from=hdf5 only, not from=segy',
            'from=segy', 'to=rsf', src, dst, 'hdr=none', 'dataset=plain')
    refused('writing hdf5',
            'to=hdf5 is not a format this tool writes; the formats are '
            'rsf, segy, su, zarr', 'from=rsf', 'to=hdf5', dst, tmp / 'o.h5')
    refused('a file of the later layout',
            'its superblock is version 3',
            'from=hdf5', 'to=rsf',
            write(tmp, 'sb3.h5', Writer().close(sb_version=3)), dst)
    ## a dataset larger than one piece is written a piece at a time
    big = fdef.ramp((3, 5000), '<f4')
    p   = one(tmp, 'big.h5', big, chunks=(3, 16), deflate=1)
    old = hdf5.PIECE
    hdf5.PIECE = 4096
    try:
        rc, _ = run('from=hdf5', 'to=rsf', p, dst, 'pack=y')
    finally:
        hdf5.PIECE = old
    check(rc == 0 and np.array_equal(np.asarray(rsf.open(dst).array), big),
          'a dataset written in pieces')


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        layouts(tmp)
        types(tmp)
        trees(tmp)
        groups(tmp)
        matlab(tmp)
        damage(tmp)
        fixtures()
        converter(tmp)
    print(f'test_hdf5: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
