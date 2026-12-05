# the noise-simulation tools' shared parameters, grids and tables.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the pieces membrane, noisecorr, noisesrc, velbody and recovery share
(docs/specs/noise-synthetics-v1.md sect. 2): the parameter readers
with the tools' refusals, the gridded field on x, y and a third axis,
its cell centres, and the source table. numpy only.

Each of these tools is a function first (ADR 0046, the amendment of
2026-12-01): run() refuses through refusal(prog), which raises
gabbro.ToolError, and reads each input through read_field or
read_table, which take a path or a store. Tool is the command line's
side: it turns the strings of main(argv) into the typed arguments.
'''
import numpy as np

from .. import ToolError
from ..io import rsf
from ..io.store import as_store


class Tool:
    '''the parameter readers of one tool, its name on every refusal.'''

    def __init__(self, prog, opt):
        self.prog = prog
        self.opt  = opt

    def fail(self, msg):
        raise rsf.RsfError(msg)

    def has(self, name):
        return name in self.opt

    def f(self, name, default=None):
        '''a float; must be given when default is None.'''
        if name not in self.opt:
            if default is None:
                self.fail(f'{name}= must be given')
            return default
        try:
            return float(self.opt[name])
        except ValueError:
            self.fail(f'{name}= takes a number, not {self.opt[name]!r}')

    def i(self, name, default=None):
        '''an integer; must be given when default is None.'''
        if name not in self.opt:
            if default is None:
                self.fail(f'{name}= must be given')
            return default
        try:
            return int(self.opt[name])
        except ValueError:
            self.fail(f'{name}= takes an integer, not {self.opt[name]!r}')

    def floats(self, name, default=None):
        '''a comma-separated list of numbers; must be given when default
        is None.'''
        if name not in self.opt:
            if default is None:
                self.fail(f'{name}= must be given')
            return list(default)
        try:
            return [float(v) for v in self.opt[name].split(',') if v.strip()]
        except ValueError:
            self.fail(f'{name}= takes numbers separated by commas, not '
                      f'{self.opt[name]!r}')

    def ints(self, name, default=None):
        '''a comma-separated list of integers.'''
        vals = self.floats(name, default)
        if any(v != int(v) for v in vals):
            self.fail(f'{name}= takes integers')
        return [int(v) for v in vals]

    def choice(self, name, choices, default):
        val = self.opt.get(name, default)
        if val not in choices:
            self.fail(f'{name}={val} is not one of {", ".join(choices)}')
        return val


def refusal(prog):
    '''the refusal of a tool's function: fail(msg) raises ToolError
    with the sentence the command line prints after the tool's name.'''
    def fail(msg):
        raise ToolError(prog, msg)
    return fail


def given(fail, name, val):
    '''an argument that has no default must be given.'''
    if val is None:
        fail(f'{name}= must be given')
    return val


def centres(ax):
    '''sample coordinates of one axis.'''
    return ax.o + ax.d * np.arange(ax.n)


def read_field(path, fail, what='the input'):
    '''
    A gridded field: x on axis 1, y on axis 2, a third axis (frequency,
    layer or elevation) on axis 3.

    Args:
        path:            rsf file, or a store
        fail (callable): the tool's refusal
        what (str):      the field's name in a refusal

    Returns:
        tuple: values [n3, ny, nx] float64, the three axes
    '''
    src = as_store(path)
    ax  = list(src.axes)
    if len(ax) > 3 and int(np.prod([a.n for a in ax[3:]])) > 1:
        fail(f'{what} has more than three axes')
    hdr = src.header
    while len(ax) < 3:
        i = len(ax) + 1
        ax.append(rsf.Axis(1, float(hdr.get(f'd{i}', 1.0)), float(hdr.get(f'o{i}', 0.0)),
                           hdr.get(f'label{i}'), hdr.get(f'unit{i}')))
    if np.dtype(src.dtype).kind == 'c':
        fail(f'{what} must be real')
    val = np.asarray(src.array, dtype='=f8').reshape(ax[2].n, ax[1].n, ax[0].n)
    return val, ax[:3]


def same_plane(ax, bx, tol=1e-6):
    '''do two fields share their x and y axes?'''
    for a, b in zip(ax[:2], bx[:2]):
        if a.n != b.n:
            return False
        span = max(abs(a.d) * a.n, 1.0)
        if abs(a.o - b.o) > tol * span or abs(a.d - b.d) > tol * abs(a.d):
            return False
    return True


def read_table(path, ncol, fail, what):
    '''a float table with at least ncol columns on axis 1, rows on axis 2,
    from a path or a store.'''
    src = as_store(path)
    n1  = src.axes[0].n
    if n1 < ncol:
        fail(f'{what} needs n1 >= {ncol}, not {n1}')
    return np.asarray(src.array, dtype='=f8').reshape(-1, n1)


def modelled(v):
    '''the samples that hold a value: finite and above zero.'''
    return np.isfinite(v) & (v > 0)
