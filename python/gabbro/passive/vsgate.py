#!/usr/bin/env python3
# the vsgate tool: two shear-velocity volumes compared at elevations, the gates of a joint inversion.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the vsgate tool: docs/specs/joint-vs-v1.md sect. 4.

The C shim (tools/vsgate) validates the call against the registry and
execs this module. Two fields on (layer, x, y), as jointvs writes them,
are read at each elevation of at= in the layer whose top is the deepest
at or above it (the top layer where the surface lies below it), and
compared over the cells both hold: the count, the correlation of the
lateral anomaly ln(v / median), the median ratio, the share within tol=
of 1, and the same correlation over the cells at or above the
sensitivity floor. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'vsgate'
AT   = [900.0, 500.0, 0.0, -500.0, -1000.0, -1500.0, -2000.0, -3000.0]


def cells_of(path, fail, what):
    '''a (layer, x, y) field as (cells, layers) in the file's x-fastest order, and its axes'''
    f = rsf.open(path)
    if len(f.axes) < 1:
        fail(f'{what} has no axes')
    n = [ax.n for ax in f.axes] + [1, 1]
    a = np.asarray(f.array, '=f8').reshape(n[2] * n[1], n[0])
    return a, [ax.n for ax in f.axes], f


def at_elev(v, top, z):
    '''each cell's value in the layer whose top is the deepest at or above z [m]; the top layer above the surface'''
    j = np.clip((top >= z).sum(axis=1) - 1, 0, v.shape[1] - 1)
    return v[np.arange(len(v)), j], j


def corr(a, b):
    '''the Pearson correlation of two samples, nan for fewer than 3'''
    return float(np.corrcoef(a, b)[0, 1]) if len(a) >= 3 else np.nan


def compare(va, vb, ta, tb, sens, floor, at, tol):
    '''rows (elevation, cells, correlation, median ratio, share within tol, cells above floor, their correlation)'''
    both = np.all(sg.modelled(va), axis=1) & np.all(sg.modelled(vb), axis=1)
    rows = []
    for z in at:
        a, ja = at_elev(va[both], ta[both], z)
        b, _  = at_elev(vb[both], tb[both], z)
        n     = len(a)
        if n == 0:
            rows.append([z, 0] + [np.nan] * 5)
            continue
        la, lb = np.log(a / np.median(a)), np.log(b / np.median(b))
        r      = a / b
        row    = [z, n, corr(la, lb), float(np.median(r)), float(np.mean(np.abs(r - 1) <= tol))]
        if sens is None:
            row += [np.nan, np.nan]
        else:
            hi = sens[both][np.arange(n), ja] >= floor
            row += [int(hi.sum()), corr(la[hi], lb[hi]) if hi.sum() > 10 else np.nan]
        rows.append(row)
    return np.array(rows, float)


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__)
        t     = sg.Tool(PROG, opt)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one volume, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the table is written to a named file: out=t.rsf or a second positional')
        for name in ('ref', 'top'):
            if name not in opt:
                t.fail(f'{name}= must be given')
        at  = t.floats('at', AT)
        if not at:
            t.fail('at= lists no elevation')
        tol = t.f('tol', 0.05)
        if tol <= 0:
            t.fail('tol= must be positive')
        va, na, fa = cells_of(files[0], t.fail, 'the input')
        shapes = {'ref=': opt['ref'], 'top=': opt['top'], 'reftop=': opt.get('reftop', opt['top'])}
        if opt.get('sens'):
            shapes['sens='] = opt['sens']
        got = {}
        for what, path in shapes.items():
            arr, n, _ = cells_of(path, t.fail, what)
            if n != na:
                t.fail(f'{what} must have the input\'s axes: {n} against {na}')
            got[what] = arr
        sens, floor = got.get('sens='), np.nan
        if sens is not None:
            if 'floor' in opt:
                floor = t.f('floor')
            else:
                key = rsf.RsfFile(files[0]).header.get('jointvs_sens_floor')
                if key is None:
                    t.fail('sens= is given and the input carries no jointvs_sens_floor: give floor=')
                floor = float(str(key).strip('"'))
        tab  = compare(va, got['ref='], got['top='], got['reftop='], sens, floor, at, tol)
        line = cliargs.stamp(PROG, opt, files)
        with rsf.create(out, [rsf.Axis(7, 1.0, 0.0, 'elevation, cells, correlation, median ratio, share within tol, '
                                       'cells above floor, correlation above floor', None),
                              rsf.Axis(len(at), 1.0, 0.0, 'elevation', None)],
                        dtype='float64', history=line, keys={'vsgate_tol': f'{tol:g}', 'vsgate_floor': f'{floor:g}'},
                        pack=pack) as g:
            g.array[:] = tab.astype('=f8')
        for r in tab:
            print('%s: %6.0f m  cells %4d  corr %5.2f  median ratio %.3f  within %g%% %4.0f%%  above floor %s corr %5.2f'
                  % (PROG, r[0], r[1], r[2], r[3], 100 * tol, 100 * r[4], '%4d' % r[5] if np.isfinite(r[5]) else '   -', r[6]),
                  file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
