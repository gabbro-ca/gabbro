# the storage interface every backend answers to.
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
the storage interface every backend answers to (PLAN sect. 4.4).

A store is one hypercube with its metadata: the axes in RSF order,
the shape in numpy order (reversed, last axis fastest), the free
header keys, the provenance lines, and the samples as an array. RSF
is the canonical interchange backend (gabbro.io.rsf.RsfFile, a
virtual subclass registered below); ChunkStore
(gabbro.io.zarr_store) is the chunked one. Code that reads either
should ask for this interface and nothing more.

MemoryStore is the same interface over an array held in memory: what
a python-backed tool's function returns (ADR 0046, the amendment of
2026-12-01). as_store() takes a path or a store, which is what such a
function accepts for each input, and write() puts any store to an rsf
file.
'''
import os
import re
from abc import ABC, abstractmethod

import numpy as np

from . import rsf
from .rsf import Axis, RsfFile


class Store(ABC):
    '''one hypercube: axes, keys, history, samples.'''

    @property
    @abstractmethod
    def axes(self):
        '''tuple of Axis, axis 1 (the fast axis) first.'''

    @property
    @abstractmethod
    def shape(self):
        '''numpy order: reversed axes, the last axis fastest.'''

    @property
    @abstractmethod
    def rsf_shape(self):
        '''(n1, n2, ...) in the on-disk convention.'''

    @property
    @abstractmethod
    def header(self):
        '''the free keys, a mapping of str to str.'''

    @property
    @abstractmethod
    def history(self):
        '''the provenance lines, oldest first.'''

    @property
    @abstractmethod
    def array(self):
        '''the samples, indexable in numpy order.'''


## RsfFile predates this interface and satisfies it structurally;
## registering it keeps isinstance(f, Store) honest without giving
## the canonical reader an inheritance it does not need. ChunkStore
## registers the same way (its module defers the zarr import, so
## this costs nothing when zarr is absent).
from .zarr_store import ChunkStore                            # noqa: E402

Store.register(RsfFile)
Store.register(ChunkStore)


class MemoryStore(Store):
    '''one hypercube held in memory: an array, its axes, its free
    keys and its history lines. public attributes: axes (a tuple of
    Axis, axis 1 first), shape (numpy order, the array's), rsf_shape,
    header (the free keys, str to str), history (the stamp lines,
    oldest first), array, dtype, ndim and size. indexing the store
    indexes the array.'''

    def __init__(self, array, axes, header=None, history=()):
        self._array = np.asarray(array)
        self._axes  = tuple(
            a if isinstance(a, Axis) else Axis(*a) if isinstance(a, tuple)
            else Axis(n=int(a)) for a in axes)
        want = tuple(a.n for a in reversed(self._axes))
        if self._array.shape != want:
            raise ValueError(f'the array is shaped {self._array.shape} and '
                             f'the axes say {want} (numpy order, the last '
                             f'axis fastest)')
        self._header  = {str(k): v for k, v in (header or {}).items()}
        self._history = ([history] if isinstance(history, str)
                         else list(history or ()))

    @property
    def axes(self):
        return self._axes

    @property
    def shape(self):
        return self._array.shape

    @property
    def rsf_shape(self):
        return tuple(a.n for a in self._axes)

    @property
    def header(self):
        return self._header

    @property
    def history(self):
        return list(self._history)

    @property
    def array(self):
        return self._array

    @property
    def dtype(self):
        return self._array.dtype

    @property
    def ndim(self):
        return len(self._axes)

    @property
    def size(self):
        return int(self._array.size)

    def __getitem__(self, key):
        return self._array[key]

    def __array__(self, dtype=None, copy=None):
        if dtype is None and not copy:
            return self._array
        return np.array(self._array, dtype=dtype, copy=True if copy else None)

    def __repr__(self):
        return f'<MemoryStore shape={self.shape} {self.dtype}>'


def as_store(src):
    '''
    The store behind a tool function's input.

    Args:
        src (str or Store): a path to an rsf file, or anything answering
                            the Store interface (what gabbro.open
                            returns, a MemoryStore, a ChunkStore)

    Returns:
        (Store): src itself, or the file opened for reading
    '''
    if isinstance(src, (str, os.PathLike)):
        return rsf.open(src)
    if isinstance(src, Store):
        return src
    raise TypeError(f'an input is a path or a store (gabbro.open, '
                    f'gabbro.io.store.MemoryStore), not {type(src).__name__}')


## keys a written header derives from the axes and the samples;
## carrying them from another store would point it at the wrong shape
## or the wrong binary (the rule of gabbro.io.convert).
_OWN_KEY = re.compile(r'^(in|esize|data_format|(n|d|o|label|unit)[1-9])$')


def write(path, store, history=None, keys=None, pack=None, binary=None):
    '''
    Put any store to an rsf file.

    Args:
        path    (str):  the header, or the one packed file
        store   (Store): what to write: its axes, its samples at their
                        own type, its free keys
        history (list): the stamp lines to write; None writes the
                        store's own
        keys    (dict): free keys written after the store's, a later
                        one winning
        pack    (bool): one self-contained file, as rsf.create takes it
        binary  (str):  'beside', as rsf.create takes it

    Returns:
        (str): the path written
    '''
    arr   = np.asarray(store.array)
    lines = list(store.history) if history is None else history
    free  = {k: v for k, v in dict(store.header).items()
             if not _OWN_KEY.match(k)}
    free.update(keys or {})
    with rsf.create(path, store.axes, dtype=arr.dtype.newbyteorder('='),
                    keys=free or None, pack=pack, binary=binary,
                    history=lines) as w:
        w.array[:] = arr.reshape(w.array.shape)
    return path
