# plots: grey, wiggle, and graph over matplotlib axes.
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
units come from the store when there is one. grey and wiggle draw
picks over the section (picks=, picks2=), and graph draws points at
coordinates (points=), each from a table: n1 columns, one row each,
the columns named by a `<tool>_columns` key when it carries one, as
pickphase's picks and firstmotion's polout= do (issue #507).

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


def _num(v):
    '''a number for a message: plain, never an exponent.'''
    v = float(v)
    if v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return np.format_float_positional(v, trim='-')


def _table(f, what):
    '''a table as (rows by columns in float64, the column names or
    None): axis 1 its columns, axis 2 its rows.'''
    arr, axes = _data_axes(f)
    arr = np.asarray(arr, dtype=np.float64).reshape(-1, axes[0].n)
    ## the key that names its columns: <tool>_columns, or another
    ## ending in columns (firstmotion's polout= has _polcolumns), the
    ## one naming as many columns as the table holds
    names = None
    for k, v in (getattr(f, 'header', None) or {}).items():
        cols = str(v).strip('"').split(',')
        if k.endswith('columns') and len(cols) == arr.shape[1] and names is None:
            names = cols
    return arr, names


def _column(arr, names, want, what):
    '''the column named want of a table, or None when it has no names.'''
    if names is None:
        return None
    if want not in names:
        raise RsfError(f'{what} has no column named {want}; its columns are '
                       f'{",".join(names)}')
    return arr[:, names.index(want)]


def _picks(f, events, a1, a2, what):
    '''the trace coordinates and times of a table of picks over the
    section of axes a1 (time) and a2 (traces): its station (or trace)
    and time columns by name, or its two columns when it has no names
    (the trace's index on axis 2, the time on axis 1); a table with an
    event column gives times after each event's start, read from
    events= (pickphase's eventsout=, its start column). a pick off the
    section is refused, its row named.'''
    arr, names = _table(f, what)
    if names is None:
        if arr.shape[1] != 2:
            raise RsfError(f'{what} has {arr.shape[1]} columns and no '
                           f'_columns key naming them; give two (trace '
                           f'index, time) or a table that names station '
                           f'and time')
        idx, t, phase = arr[:, 0], arr[:, 1].copy(), np.zeros(len(arr))
    else:
        idx = (_column(arr, names, 'station', what) if 'station' in names
               else _column(arr, names, 'trace', what))
        t = _column(arr, names, 'time', what).copy()
        phase = (_column(arr, names, 'phase', what) if 'phase' in names
                 else np.zeros(len(arr)))
        if 'event' in names:
            if events is None:
                raise RsfError(f'{what} gives its times after each event\'s '
                               f'start (column event); give events=, the '
                               f'eventsout= of the tool that wrote it, for '
                               f'the starts')
            ev, en = _table(events, 'events=')
            start = _column(ev, en, 'start', 'events=')
            if start is None:
                start = ev[:, 1]
            k = _column(arr, names, 'event', what).astype(int)
            if k.size and (k.min() < 0 or k.max() >= len(start)):
                bad = int(np.flatnonzero((k < 0) | (k >= len(start)))[0])
                raise RsfError(f'{what} row {bad} names event {k[bad]}, '
                               f'past the {len(start)} rows of events=')
            t = t + start[k]
    t1 = a1.o + (a1.n - 1) * a1.d
    for r in range(len(idx)):
        if not (0 <= idx[r] < a2.n) or idx[r] != int(idx[r]):
            raise RsfError(f'{what} row {r} names trace {_num(idx[r])}, not one '
                           f'of the {a2.n} traces of the section')
        if not (min(a1.o, t1) <= t[r] <= max(a1.o, t1)):
            raise RsfError(f'{what} row {r} is at time {_num(t[r])}, outside the '
                           f'section\'s {_num(a1.o)} to {_num(t1)}')
    return a2.o + idx * a2.d, t, phase


def _overlay(ax, a1, a2, picks, picks2, events, events2):
    '''picks= in red and picks2= in blue over a section: P (phase 0) as
    a bar across its trace, any other phase as a circle.'''
    w = 0.8 * abs(a2.d) if a2.d else 1.0
    for f, ev, col, what in ((picks, events, 'tab:red', 'picks='),
                             (picks2, events2 if events2 is not None else events,
                              'tab:blue', 'picks2=')):
        if f is None:
            continue
        x, t, ph = _picks(f, ev, a1, a2, what)
        p0 = ph == 0
        ax.hlines(t[p0], x[p0] - w / 2, x[p0] + w / 2, colors=col, linewidth=1.2)
        ax.plot(x[~p0], t[~p0], linestyle='none', marker='o', mfc='none',
                mec=col, markersize=4)


def grey(f, ax=None, clip=0.99, cmap='gray_r', title=None, picks=None,
         picks2=None, events=None, events2=None):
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
    _overlay(ax, a1, a2, picks, picks2, events, events2)
    ax.set_xlabel(_label(a2, ''))
    ax.set_ylabel(_label(a1, ''))
    if title:
        ax.set_title(title)
    return ax


def wiggle(f, ax=None, clip=0.99, xcur=1.0, skip=1, fill=True,
           title=None, picks=None, picks2=None, events=None, events2=None):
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
    _overlay(ax, a1, a2, picks, picks2, events, events2)
    ax.set_ylim(t[-1] + a1.d, t[0] - a1.d)
    ax.set_xlabel(_label(a2, ''))
    ax.set_ylabel(_label(a1, ''))
    if title:
        ax.set_title(title)
    return ax


def _points(f, stations, color, event, what='points='):
    '''x, y and the colouring values of a table of points: with no
    column names, its first two columns and the third when it has one;
    with names, station's coordinates from the first two columns of
    stations= (ttfield's stations= table) and the column color= names
    (or x, y and color= of its own when it has no station column);
    event= keeps the rows of one event of a table with an event
    column, which it must name when the table holds several.'''
    arr, names = _table(f, what)
    label = None
    if names is not None and 'event' in names:
        ev = _column(arr, names, 'event', what)
        held = np.unique(ev)
        if event is None and held.size > 1:
            raise RsfError(f'{what} holds events {_num(held.min())} to '
                           f'{_num(held.max())}; name one with event=')
        if event is not None:
            if event not in held:
                raise RsfError(f'{what} holds no row of event {event}')
            arr = arr[ev == event]
    if names is None:
        if arr.shape[1] not in (2, 3):
            raise RsfError(f'{what} has {arr.shape[1]} columns and no '
                           f'_columns key naming them; give x, y and a '
                           f'value to colour by, or x and y')
        x, y = arr[:, 0], arr[:, 1]
        v = arr[:, 2] if arr.shape[1] == 3 else None
        if color is not None:
            raise RsfError(f'color= names a column, and {what} names none')
        return x, y, v, label
    if 'station' in names:
        if stations is None:
            raise RsfError(f'{what} gives stations by index (column '
                           f'station); give stations=, the station table '
                           f'whose first two columns are their x and y')
        st, _ = _table(stations, 'stations=')
        k = _column(arr, names, 'station', what).astype(int)
        if k.size and (k.min() < 0 or k.max() >= len(st)):
            bad = int(np.flatnonzero((k < 0) | (k >= len(st)))[0])
            raise RsfError(f'{what} row {bad} names station {k[bad]}, past '
                           f'the {len(st)} rows of stations=')
        x, y = st[k, 0], st[k, 1]
    else:
        x, y = _column(arr, names, 'x', what), _column(arr, names, 'y', what)
    v = None
    if color is not None:
        v, label = _column(arr, names, color, what), color
    return x, y, v, label


def graph(f, ax=None, title=None, points=None, stations=None, color=None,
          event=None, cmap='coolwarm'):
    '''values against the axis-1 coordinate, one curve per trace of
    a 2-D cube; and, with points=, points at their x and y coloured by
    a value with its scale (with no cube, the points alone, on equal
    axes, as a map). returns the matplotlib Axes.'''
    plt = _import_pyplot()
    if ax is None:
        ax = plt.figure().add_subplot()
    if f is not None:
        arr, axes = _data_axes(f)
        arr, axes = _squeeze(arr, axes, 2, 'graph')
        a1 = axes[0]
        t = _coord(a1)
        for row in arr:
            ax.plot(t, row, linewidth=1.0)
        ax.set_xlabel(_label(a1, ''))
    if points is not None:
        x, y, v, label = _points(points, stations, color, event)
        if v is None:
            ax.plot(x, y, linestyle='none', marker='o', color='black',
                    markersize=4)
        else:
            ## symmetric about zero for a value that takes zero or a
            ## negative, or one value only (a first motion: -1, 0, 1);
            ## from the least to the largest otherwise (a ratio)
            fin = v[np.isfinite(v)]
            lo, hi = (float(fin.min()), float(fin.max())) if fin.size else (0.0, 0.0)
            if lo <= 0.0 or lo == hi:
                lim = max(abs(lo), abs(hi)) or 1.0
                lo, hi = -lim, lim
            sc = ax.scatter(x, y, c=v, cmap=cmap, s=18, edgecolors='black',
                            linewidths=0.3, vmin=lo, vmax=hi)
            ax.figure.colorbar(sc, ax=ax, label=label or '')
        if f is None:
            ax.set_aspect('equal', adjustable='datalim')
            ax.set_xlabel('x')
            ax.set_ylabel('y')
    if title:
        ax.set_title(title)
    return ax
