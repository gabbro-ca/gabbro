#!/usr/bin/env python3
# the vsgate tool: two shear-velocity volumes compared at elevations, the gates of a joint inversion.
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
the vsgate tool: docs/specs/joint-vs-v1.md sect. 4.

run() is the tool: typed arguments in, the table out as a store held
in memory (ADR 0046, the amendment of 2026-12-01). main(argv) is its
command line, which the C shim (tools/vsgate) execs after validating
the call against the registry: it parses, calls run() and writes. Two
fields on (layer, x, y), as jointvs writes them, are read at each
elevation of at= in the layer whose top is the deepest at or above it
(the top layer where the surface lies below it), and compared over the
cells both hold: the count, the correlation of the lateral anomaly
ln(v / median), the median ratio, the share within tol= of 1, and the
same correlation over the cells at or above the sensitivity floor.
numpy only.

run() reports one line per elevation on the logger at INFO, the lines
the command line prints.
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG = 'vsgate'
AT   = (900.0, 500.0, 0.0, -500.0, -1000.0, -1500.0, -2000.0, -3000.0)
COLS = ('elevation, cells, correlation, median ratio, share within tol, '
        'cells above floor, correlation above floor')


def cells_of(src, fail, what):
    '''a (layer, x, y) field, a path or a store, as (cells, layers) in the x-fastest order, its axes' sizes, and the store'''
    f = store.as_store(src)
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


def run(v, *, ref=None, top=None, reftop=None, sens=None, floor=None, at=AT, tol=0.05):
    '''
    Two shear-velocity volumes compared at elevations: the gates of a
    joint inversion.

    Args:
        v      (str or Store): the volume compared: layers on axis 1, x and y on axes 2 and 3, as jointvs writes it
        ref    (str or Store): the volume compared against, on the input's axes
        top    (str or Store): the input's layer tops, elevation [m], on its axes (jointvs topout=)
        reftop (str or Store): the layer tops of ref, on the input's axes [m]; top when None
        sens   (str or Store): the input's sensitivity on its axes (jointvs sensout=); none when None
        floor  (float):        the sensitivity floor of sens; the input's jointvs_sens_floor when None
        at     (list):         the elevations compared [m]
        tol    (float):        the band about a ratio of 1

    Returns:
        (MemoryStore): float64, n1 = 7 (elevation [m], cells, correlation, median ratio, share within tol, cells above the floor, correlation above it), the elevations on axis 2, nan where a statistic has too few cells; the keys vsgate_tol and vsgate_floor

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    at   = AT if at is None else at
    call = dict(ref=None if ref is None else cliargs.name_of(ref),
                top=None if top is None else cliargs.name_of(top),
                reftop=None if reftop is None else cliargs.name_of(reftop),
                sens=None if sens is None else cliargs.name_of(sens),
                floor=floor, at=[float(z) for z in np.atleast_1d(at)], tol=tol)
    sg.given(fail, 'ref', ref)
    sg.given(fail, 'top', top)
    at = [float(z) for z in np.atleast_1d(at)]
    if not at:
        fail('at= lists no elevation')
    tol = float(tol)
    if tol <= 0:
        fail('tol= must be positive')
    va, na, fa = cells_of(v, fail, 'the input')
    fields = {'ref=': ref, 'top=': top, 'reftop=': top if reftop is None else reftop}
    if sens is not None:
        fields['sens='] = sens
    got = {}
    for what, src in fields.items():
        arr, n, _ = cells_of(src, fail, what)
        if n != na:
            fail(f'{what} must have the input\'s axes: {n} against {na}')
        got[what] = arr
    sval, flo = got.get('sens='), np.nan
    if sval is not None:
        if floor is not None:
            flo = float(floor)
        else:
            key = fa.header.get('jointvs_sens_floor')
            if key is None:
                fail('sens= is given and the input carries no jointvs_sens_floor: give floor=')
            flo = float(str(key).strip('"'))
    tab = compare(va, got['ref='], got['top='], got['reftop='], sval, flo, at, tol)
    for r in tab:
        log.info('%6.0f m  cells %4d  corr %5.2f  median ratio %.3f  within %g%% %4.0f%%  above floor %s corr %5.2f'
                 % (r[0], r[1], r[2], r[3], 100 * tol, 100 * r[4],
                    '%4d' % r[5] if np.isfinite(r[5]) else '   -', r[6]))
    axes = [rsf.Axis(7, 1.0, 0.0, COLS, None), rsf.Axis(len(at), 1.0, 0.0, 'elevation', None)]
    line = cliargs.stamp_call(PROG, call, [v])
    return store.MemoryStore(tab.astype('=f8'), axes,
                             header={'vsgate_tol': f'{tol:g}', 'vsgate_floor': f'{flo:g}'},
                             history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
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
        kw = {name: opt[name] for name in ('ref', 'top', 'reftop') if name in opt}
        if opt.get('sens'):
            kw['sens'] = opt['sens']
        kw.update({name: t.f(name) for name in ('floor', 'tol') if name in opt})
        if 'at' in opt:
            kw['at'] = t.floats('at')
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
