# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
reproducible multidimensional data analysis.

    import gabbro
    f = gabbro.open('shots.rsf')     # zero-copy numpy over an rsf file
'''
from .io.rsf import Axis, RsfError, create, open      # noqa: A004

__all__ = ['Axis', 'RsfError', 'create', 'open']
