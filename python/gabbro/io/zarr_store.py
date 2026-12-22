# ChunkStore: the hypercube on Zarr v3, chunked and compressed.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements ChunkStore v1, see docs/specs/chunkstore-v1.md
'''
ChunkStore: the hypercube on Zarr v3, chunked and compressed.

One store is one Zarr v3 array holding exactly what one RSF file
holds: the samples, the axes (numbers as JSON numbers), the free
keys (numbers or strings), and the provenance lines, all
under a single attribute named after the project. The mapping and
its round-trip guarantee are docs/specs/chunkstore-v1.md; RSF stays
the canonical interchange format, and this backend is where chunked
access, compression, and object stores live (PLAN sect. 4.4).

    import gabbro.io.zarr_store as zs

    f = zs.open('shots.zarr')
    f.shape                # numpy order, last axis fastest
    f.axes                 # tuple of Axis, axis 1 first
    f.array[10:20]         # chunked reads, no full load

    with zs.create('out.zarr', axes=f.axes, dtype='float32') as g:
        g.array[:] = f.array[:]

zarr (MIT) is an optional dependency: only this module imports it,
so the core package works without it and the converter names it
when a zarr pair is asked for without it installed.
'''
from pathlib import Path

import numpy as np

import math
import numbers

from .rsf import Axis, RsfError

PKG = __name__.split('.')[0]
STORE_VERSION = 2


def _zarr():
    try:
        import zarr
    except ImportError:
        raise RsfError(
            'the zarr pairs need the zarr package (MIT; see '
            'docs/design/dependency-policy.md): pip install '
            f'{PKG}[zarr]') from None
    return zarr


def _json_float(v):
    '''a float as JSON holds it: the number, or for nan and the
    infinities the strings zarr uses for them (spec).'''
    f = float(v)
    if math.isfinite(f):
        return f
    return 'NaN' if math.isnan(f) else ('Infinity' if f > 0 else '-Infinity')


def _json_value(v):
    '''a free key's value as JSON: an integer as an int, a real as a
    float, anything else (a bool included) as its str (spec).'''
    if isinstance(v, numbers.Integral) and not isinstance(v, bool):
        return int(v)
    if isinstance(v, numbers.Real) and not isinstance(v, bool):
        return _json_float(v)
    return str(v)


def _axes_meta(axes):
    out = []
    for a in axes:
        entry = {'d': _json_float(a.d), 'o': _json_float(a.o)}
        if a.label is not None:
            entry['label'] = str(a.label)
        if a.unit is not None:
            entry['unit'] = str(a.unit)
        out.append(entry)
    return out


def _axes_from_meta(path, shape, meta):
    '''axes in RSF order from the reversed shape and the attribute
    entries; a bare array gets the RSF defaults (spec). an entry that
    does not parse is a refusal by name, not a traceback.'''
    ns = tuple(reversed(shape))
    entries = (meta or {}).get('axes', [])
    axes = []
    for i, n in enumerate(ns):
        e = entries[i] if i < len(entries) else {}
        try:
            axes.append(Axis(n=int(n),
                             d=float(e.get('d', 1.0)),
                             o=float(e.get('o', 0.0)),
                             label=e.get('label'),
                             unit=e.get('unit')))
        except (TypeError, ValueError, AttributeError) as exc:
            raise RsfError(f'{path}: axis {i + 1} of the {PKG} attribute '
                           f'does not parse ({exc}); not a store this '
                           f'reader wrote') from None
    return tuple(axes)


def _keys_from_meta(path, meta):
    '''the free keys, each a number or a string (spec); anything else
    is a refusal by name, since the RSF header it would go to holds
    strings and numbers only.'''
    keys = (meta or {}).get('keys', {})
    if not isinstance(keys, dict):
        raise RsfError(f'{path}: the {PKG} attribute keys is not a '
                       f'mapping; not a store this reader wrote')
    for k, v in keys.items():
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise RsfError(f'{path}: key {k}= holds a {type(v).__name__}, '
                           f'not a number or a string; not a store this '
                           f'reader wrote')
        if isinstance(v, int) and not -2**63 <= v < 2**63:
            raise RsfError(f'{path}: key {k}= holds an integer past a '
                           f'signed 64-bit one')
    return dict(keys)


def _history_from_meta(path, meta):
    lines = (meta or {}).get('history', [])
    if not isinstance(lines, list) or not all(isinstance(x, str)
                                              for x in lines):
        raise RsfError(f'{path}: the {PKG} attribute history is not a '
                       f'list of lines; not a store this reader wrote')
    return list(lines)


class ChunkStore:
    '''one Zarr v3 array with the project attribute; see the spec.'''

    def __init__(self, path):
        zarr = _zarr()
        self.path = Path(path)
        try:
            self._arr = zarr.open_array(str(self.path), mode='r')
        except FileNotFoundError:
            raise RsfError(f'{path}: no store there') from None
        except zarr.errors.BaseZarrError as exc:
            raise RsfError(f'{path}: not a zarr array this reader can '
                           f'open: {exc}') from None
        ## a chunk never written reads as the fill value, so a partial
        ## copy or an object-store loss would convert to a cube of the
        ## right shape with zeros where the chunk was. the spec promises
        ## the values bit for bit, so an incomplete store is refused.
        have, want = self._arr.nchunks_initialized, self._arr.nchunks
        if have < want:
            raise RsfError(f'{path}: {want - have} of {want} chunks are '
                           f'missing; the store is incomplete and would '
                           f'read as zeros there')
        meta = self._arr.attrs.get(PKG)
        if meta is not None and not isinstance(meta, dict):
            raise RsfError(f'{path}: the {PKG} attribute is not a mapping; '
                           f'not a store this reader wrote')
        self.axes = _axes_from_meta(path, self._arr.shape, meta)
        self.header = _keys_from_meta(path, meta)
        self.history = _history_from_meta(path, meta)
        self.dtype = np.dtype(self._arr.dtype)

    @property
    def shape(self):
        return tuple(self._arr.shape)

    @property
    def rsf_shape(self):
        return tuple(reversed(self._arr.shape))

    @property
    def array(self):
        return self._arr

    def __repr__(self):
        return (f'<ChunkStore {self.path.name} shape={self.shape} '
                f'{self.dtype}>')


def open(path):
    '''open a store for reading; metadata parses now, chunks load as
    sliced.'''
    return ChunkStore(path)


class ChunkWriter:
    def __init__(self, path, axes, dtype, keys, history, chunks):
        zarr = _zarr()
        self.path = Path(path)
        self.axes = tuple(
            a if isinstance(a, Axis) else Axis(*a) if isinstance(a, tuple)
            else Axis(n=int(a)) for a in axes)
        ## an axis of zero samples is a store of no samples, as an
        ## rsf file of one is (rsf-v1.md): a table of no rows, which
        ## pickphase none=empty writes, converts and comes back
        for i, a in enumerate(self.axes, start=1):
            if a.n < 0:
                raise RsfError(f'axis {i} has n={a.n}; an axis holds '
                               f'zero samples or more')
        shape = tuple(a.n for a in reversed(self.axes))
        if chunks is not None:
            if len(chunks) != len(shape):
                raise RsfError(f'chunk= names {len(chunks)} axes, the '
                               f'data has {len(shape)}')
            if any(c <= 0 for c in chunks):
                raise RsfError('a chunk of zero samples is no chunk')
            ## chunk= arrives in RSF axis order; zarr wants storage
            ## order, and a chunk larger than the axis is clipped, to
            ## one sample on an axis of none (zarr takes no chunk of 0).
            chunks = tuple(min(c, max(n, 1)) for c, n in
                           zip(reversed(chunks), shape))
        ## a fresh store replaces a previous one whole, but a path
        ## that exists and is not a zarr array is somebody's data.
        if self.path.exists() and not (self.path / 'zarr.json').exists():
            raise RsfError(f'{path} exists and is not a zarr array; '
                           f'refusing to replace it')
        self._arr = zarr.create_array(
            store=str(self.path), shape=shape, dtype=np.dtype(dtype),
            chunks=chunks if chunks is not None else 'auto',
            overwrite=True)
        self._arr.attrs[PKG] = {
            'store': STORE_VERSION,
            'axes': _axes_meta(self.axes),
            'keys': {str(k): _json_value(v) for k, v in (keys or {}).items()},
            'history': ([history] if isinstance(history, str)
                        else list(history or [])),
        }

    @property
    def shape(self):
        return tuple(self._arr.shape)

    @property
    def array(self):
        return self._arr

    def __setitem__(self, key, value):
        self._arr[key] = value

    def close(self):
        self._arr = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def create(path, axes, dtype='float32', keys=None, history=None,
           chunks=None):
    '''create a store and return a writer whose .array you fill.'''
    return ChunkWriter(path, axes, dtype, keys, history, chunks)
