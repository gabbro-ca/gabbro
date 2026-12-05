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

A function's result too large for memory is held in a temporary file
(ruled 2026-12-02): result_array() gives zeros in memory up to half
of mem_budget(), the C tools' memory budget, and beyond it zeros in
an unlinked temporary file, mapped, so the command line's memory use
is what it was when it wrote straight into its output. The file is
made where TMPDIR names (python's tempfile.gettempdir()): on a node
whose /tmp is small, point TMPDIR at a scratch file system.
'''
import os
import re
import tempfile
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


## ---- the memory budget, as the C tools have it (src/cli/gbutil.c) ----

_NUM = re.compile(r'\s*[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')


def _atof(text):
    '''the number text starts with, 0 when none, as C's atof reads it.'''
    m = _NUM.match(text)
    return float(m.group(0)) if m else 0.0


def _limit_file(path):
    '''one cgroup limit file: a byte count, or -1 for "max", the huge
    sentinels of no limit, or no file.'''
    try:
        with open(path) as fp:
            line = fp.readline()
    except OSError:
        return -1
    m = re.match(r'\s*[+-]?\d+', line)
    if m is None:
        return -1
    v = int(m.group(0))
    return -1 if (v <= 0 or v >= 1 << 62) else v


def _cgroup_limit():
    '''the cgroup's memory limit, walking from the process's own group
    to the root so a limit set on a parent is found; v2 names the
    group on a "0::" line of /proc/self/cgroup, v1 on a memory line.'''
    try:
        with open('/proc/self/cgroup') as fp:
            lines = fp.read().splitlines()
    except OSError:
        return -1
    group, v2 = '', False
    for line in lines:
        if line.startswith('0::'):
            group, v2 = line[3:], True
            break
        at = line.find(':memory:')
        if at < 0:
            at = line.find(',memory:')
        if at >= 0:
            group = line[line.index(':', at + 1) + 1:]
            break
    if not group:
        return -1
    while True:
        lim = _limit_file(f'/sys/fs/cgroup{group}/memory.max' if v2 else
                          f'/sys/fs/cgroup/memory{group}/memory.limit_in_bytes')
        if lim > 0 or not group or '/' not in group:
            return lim
        group = group[:group.rindex('/')]


def _slurm_limit():
    '''the slurm job's memory: SLURM_MEM_PER_NODE in MB, else
    SLURM_MEM_PER_CPU times SLURM_CPUS_ON_NODE; -1 when not set.'''
    node = os.environ.get('SLURM_MEM_PER_NODE', '')
    cpu  = os.environ.get('SLURM_MEM_PER_CPU', '')
    ncpu = os.environ.get('SLURM_CPUS_ON_NODE', '')
    mb   = 0.0
    if node:
        mb = _atof(node)
    elif cpu and ncpu:
        mb = _atof(cpu) * _atof(ncpu)
    return int(mb * 1048576.0) if mb > 0.0 else -1


def _physical_limit():
    '''the machine's physical memory in bytes, -1 when not known.'''
    try:
        pages, psize = os.sysconf('SC_PHYS_PAGES'), os.sysconf('SC_PAGE_SIZE')
    except (AttributeError, ValueError, OSError):
        return -1
    return pages * psize if pages > 0 and psize > 0 else -1


def mem_budget():
    '''
    The memory a tool may use, in bytes: the C tools' budget
    (gbcli_mem_budget, src/cli/gbutil.c) without their mem= option.
    The smallest of the physical memory, the cgroup's limit and the
    slurm job's, 8 GB when none is known, times 0.7, at least 64 MB.

    Returns:
        (int): the budget [bytes]
    '''
    lim = _physical_limit()
    for lv in (_cgroup_limit(), _slurm_limit()):
        if lv > 0 and (lim < 0 or lv < lim):
            lim = lv
    if lim < 0:
        lim = 8 << 30
    return max(int(lim * 0.7), 64 << 20)


def result_array(shape, dtype):
    '''
    Zeros for a function's result: in memory when the array is at most
    half of mem_budget(), else in a temporary file under
    tempfile.gettempdir() (TMPDIR; point it at scratch where /tmp is
    small), unlinked at once and mapped read and write, so the
    operating system pages it and nothing is left behind.

    Args:
        shape (tuple): the array's shape, numpy order
        dtype (str or numpy.dtype): the array's type

    Returns:
        (numpy.ndarray): zeros, a numpy.memmap when held in a file
    '''
    dt     = np.dtype(dtype)
    nbytes = int(np.prod(shape, dtype=np.int64)) * dt.itemsize
    if nbytes <= mem_budget() // 2:
        return np.zeros(shape, dt)
    with tempfile.TemporaryFile(dir=tempfile.gettempdir()) as fp:
        fp.truncate(nbytes)
        return np.memmap(fp, dtype=dt, mode='r+', shape=tuple(shape))
