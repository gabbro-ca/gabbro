# plots: grey, wiggle, and graph over matplotlib axes.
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
plots: grey, wiggle, and graph over matplotlib axes.

Graphics is deliberately not this project's problem (PLAN sect.
5.7): these three functions draw a hypercube onto a matplotlib Axes
and return it, and everything else (styling, saving, composing) is
matplotlib's own, fully exposed. matplotlib is an optional
dependency imported only here and in the cli module, so the core
package never needs it.

Each function takes an open store (gabbro.open, or a ChunkStore) or
a bare numpy array, in numpy axis order; axis 1 of the RSF
convention is the last, fast axis, drawn as time running downward
in grey and wiggle and as the abscissa in graph. Axis labels and
units come from the store when there is one.

    import gabbro, gabbro.plot as gp
    ax = gp.grey(gabbro.open('stack.rsf'), clip=0.98)
    ax.figure.savefig('stack.png')
'''
import sys

import numpy as np

from ..io.rsf import Axis, RsfError


def _import_pyplot():
    try:
        import matplotlib
    except ImportError:
        pkg = __name__.split('.')[0]
        raise RsfError(
            'plotting needs the matplotlib package (BSD-compatible; '
            f'see docs/design/dependency-policy.md): pip install '
            f'{pkg}[plot]') from None
    ## the library never chooses a backend: a notebook keeps its
    ## interactive one, and the cli sets MPLBACKEND=Agg before this
    ## import so a tool never tries to open a window (PLAN sect. 5.4).
    del matplotlib
    import matplotlib.pyplot as plt
    return plt


def _data_axes(f):
    '''(array, axes) from a store or a bare array.'''
    if hasattr(f, 'axes') and hasattr(f, 'array'):
        arr = np.asarray(f.array[:])
        return arr, tuple(f.axes)
    arr = np.asarray(f)
    return arr, tuple(Axis(n=n) for n in reversed(arr.shape))


def _squeeze(arr, axes, want, what):
    '''drop length-1 axes; refuse a hypercube with more than `want`
    live axes, naming the window tool as the way down.'''
    keep = [i for i, a in enumerate(axes) if a.n > 1]
    if len(keep) > want:
        raise RsfError(
            f'{what} draws a {want}-axis cube and this one has '
            f'{len(keep)} live axes; window it down first')
    axes = tuple(axes[i] for i in keep) or (axes[0],)
    arr = arr.reshape(tuple(a.n for a in reversed(axes)))
    while len(axes) < want:
        axes = axes + (Axis(n=1),)
        arr = arr.reshape((1,) + arr.shape)
    return arr, axes


def _coord(a):
    return a.o + a.d * np.arange(a.n)


def _label(a, fallback):
    if a.label is None:
        return fallback
    return f'{a.label} ({a.unit})' if a.unit else a.label


def _finite(arr):
    '''the finite samples, flat, with the rest counted on stderr: a
    NaN in a quantile is NaN, so one dead sample would otherwise
    collapse the scale to the fallback and draw a blank picture.'''
    mask = np.isfinite(arr)
    nbad = arr.size - int(np.count_nonzero(mask))
    if nbad:
        print(f'{nbad} of {arr.size} samples are NaN or infinite and are '
              f'left out of the amplitude scale', file=sys.stderr)
    return arr[mask]


def _clip_value(vals, clip):
    '''the clip= quantile of the finite amplitudes (from _finite).'''
    if not 0 < clip <= 1:
        raise RsfError(f'clip= is a fraction of the amplitude '
                       f'distribution, above 0 and at most 1, '
                       f'not {clip}')
    c = float(np.quantile(np.abs(vals), clip)) if vals.size else 0.0
    return c if c > 0 else 1.0


def grey(f, ax=None, clip=0.99, cmap='gray_r', title=None):
    '''a 2-D cube as an image: axis 1 down, axis 2 across, the color
    scale clipped at the clip= quantile of the amplitudes and
    symmetric about zero when the data carries both signs (zero is
    the middle grey); one-signed data (an envelope, a chirp stack)
    runs zero to the clip instead, so zero is the background. dark
    is positive under the default map. returns the matplotlib Axes.'''
    plt = _import_pyplot()
    arr, axes = _data_axes(f)
    arr, axes = _squeeze(arr, axes, 2, 'grey')
    a1, a2 = axes[0], axes[1]
    vals = _finite(arr)
    c  = _clip_value(vals, clip)
    lo = -c if (vals.size and vals.min() < 0 and vals.max() > 0) else 0.0
    if ax is None:
        ax = plt.figure().add_subplot()
    ax.imshow(arr.T, cmap=cmap, vmin=lo, vmax=c, aspect='auto',
              origin='upper', interpolation='nearest',
              extent=(a2.o, a2.o + a2.n * a2.d,
                      a1.o + a1.n * a1.d, a1.o))
    ax.set_xlabel(_label(a2, ''))
    ax.set_ylabel(_label(a1, ''))
    if title:
        ax.set_title(title)
    return ax


def wiggle(f, ax=None, clip=0.99, xcur=1.0, skip=1, fill=True,
           title=None):
    '''a 2-D cube as wiggle traces: each trace a curve at its axis-2
    coordinate, time down, positive lobes filled. xcur= is the
    excursion of a clipped amplitude in trace spacings; skip= draws
    every skip-th trace. returns the matplotlib Axes.'''
    plt = _import_pyplot()
    arr, axes = _data_axes(f)
    arr, axes = _squeeze(arr, axes, 2, 'wiggle')
    a1, a2 = axes[0], axes[1]
    if skip < 1:
        raise RsfError(f'skip= draws every skip-th trace and must be '
                       f'1 or more, not {skip}')
    c = _clip_value(_finite(arr), clip)
    spacing = abs(a2.d) * skip if a2.d != 0 else 1.0
    scale = xcur * spacing / c
    t = _coord(a1)
    if ax is None:
        ax = plt.figure().add_subplot()
    for i in range(0, a2.n, skip):
        x0 = a2.o + i * a2.d
        tr = x0 + np.clip(arr[i], -c, c) * scale
        ax.plot(tr, t, color='black', linewidth=0.5)
        if fill:
            ax.fill_betweenx(t, x0, tr, where=tr > x0,
                             color='black', linewidth=0)
    ax.set_ylim(t[-1] + a1.d, t[0] - a1.d)
    ax.set_xlabel(_label(a2, ''))
    ax.set_ylabel(_label(a1, ''))
    if title:
        ax.set_title(title)
    return ax


def graph(f, ax=None, title=None):
    '''values against the axis-1 coordinate, one curve per trace of
    a 2-D cube. returns the matplotlib Axes.'''
    plt = _import_pyplot()
    arr, axes = _data_axes(f)
    arr, axes = _squeeze(arr, axes, 2, 'graph')
    a1 = axes[0]
    t = _coord(a1)
    if ax is None:
        ax = plt.figure().add_subplot()
    for row in arr:
        ax.plot(t, row, linewidth=1.0)
    ax.set_xlabel(_label(a1, ''))
    if title:
        ax.set_title(title)
    return ax
