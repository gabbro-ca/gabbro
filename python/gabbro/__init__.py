# reproducible multidimensional data analysis.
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
# Provenance: original work.
'''
reproducible multidimensional data analysis.

    import gabbro
    f = gabbro.open('shots.rsf')     # zero-copy numpy over an rsf file

The io names are resolved lazily. gabbro.flow is standard library
only by design (ADR 0008), and an eager `from .io.rsf import ...`
here made `from gabbro import flow` pull in numpy anyway, which the
first real run of the flow ci job, which installs nothing, found
immediately.
'''
__version__ = '0.0.0'       # the one place; pyproject.toml reads it

_IO_NAMES = ('Axis', 'RsfError', 'create', 'open')

__all__ = list(_IO_NAMES) + ['__version__']


def __getattr__(name):
    if name in _IO_NAMES:
        from .io import rsf
        return getattr(rsf, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
