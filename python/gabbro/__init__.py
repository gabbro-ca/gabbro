# reproducible multidimensional data analysis.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
reproducible multidimensional data analysis.

    import gabbro
    f = gabbro.open('shots.rsf')     # zero-copy numpy over an rsf file

A python-backed tool is a function first (ADR 0046, the amendment of
2026-12-01): gabbro.passive.velbody.run(f, op='scale', ...) returns
its result as a store held in memory, and refuses with ToolError.

The io names are resolved lazily. gabbro.flow is standard library
only by design (ADR 0008), and an eager `from .io.rsf import ...`
here made `from gabbro import flow` pull in numpy anyway, which the
first real run of the flow ci job, which installs nothing, found
immediately.
'''
__version__ = '0.2.0.dev0'       # the one place; pyproject.toml reads it

_IO_NAMES = ('Axis', 'RsfError', 'create', 'open')

__all__ = list(_IO_NAMES) + ['ToolError', '__version__']


class ToolError(ValueError):
    '''a tool's refusal, raised by its function: one sentence, the
    words the command line prints after the tool's name. public
    attributes: tool (the tool's name). standard library only, so the
    flow engine's import stays free of numpy.'''

    def __init__(self, tool, message):
        super().__init__(message)
        self.tool = tool


def __getattr__(name):
    if name in _IO_NAMES:
        from .io import rsf
        return getattr(rsf, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
