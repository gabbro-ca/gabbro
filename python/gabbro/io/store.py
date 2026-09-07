# the storage interface every backend answers to.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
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
the storage interface every backend answers to (PLAN sect. 4.4).

A store is one hypercube with its metadata: the axes in RSF order,
the shape in numpy order (reversed, last axis fastest), the free
header keys, the provenance lines, and the samples as an array. RSF
is the canonical interchange backend (gabbro.io.rsf.RsfFile, a
virtual subclass registered below); ChunkStore
(gabbro.io.zarr_store) is the chunked one. Code that reads either
should ask for this interface and nothing more.
'''
from abc import ABC, abstractmethod

from .rsf import RsfFile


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
