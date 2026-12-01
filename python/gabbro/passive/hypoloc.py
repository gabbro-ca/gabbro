# the hypoloc tool: absolute earthquake locations in 3D travel-time fields, from one start or several.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py
#             and the MTUQ script reloc_multistart.py, a maintainer's
#             program; Gauss-Newton location after Geiger (1912),
#             Bulletin of Saint Louis University 8:60-71; the biweight
#             after Beaton and Tukey (1974), Technometrics 16(2):147-185,
#             doi:10.1080/00401706.1974.10489171.
'''
the hypoloc tool: docs/specs/earthquake-location-v1.md sect. 4.

The C shim (tools/hypoloc) validates the call against the registry and
execs this module. Every event is located at once by weighted
Gauss-Newton on its P and S travel times in the fields ttfield wrote,
its origin-time shift free, the weights reweighted by Tukey's biweight
from the third iteration, each step capped, halved where the misfit
grows, and kept below the ground and on the grid of the fields. With
zstarts= it runs from several start depths and keeps per event the
converged start of lowest median absolute residual; the depths of the
starts that fit about as well bound a systematic depth error. numpy
only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import hypocore as hc

PROG  = 'hypoloc'
NCOL  = 13


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            hc.fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        hc.fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        hc.fail(f'{name}= takes an integer, not {opt[name]!r}')


def loc_par(opt):
    '''the absolute location's constants from the options, sect. 4'''
    par = dict(max_iter=geti(opt, 'maxiter', 20), step_tol_m=getf(opt, 'steptol', 5.0),
               rw_from=geti(opt, 'rwfrom', 3), biweight_c=getf(opt, 'biweight', 4.685),
               below_m=getf(opt, 'below', 25.0), max_step_m=getf(opt, 'maxstep', 500.0),
               mad_floor=getf(opt, 'madfloor', 0.1))
    if par['max_iter'] < 1 or par['rw_from'] < 1:
        hc.fail('need maxiter and rwfrom at least 1')
    if not np.isfinite(par['below_m']):
        hc.fail('below= must be finite')
    if not (par['step_tol_m'] > 0 and par['biweight_c'] > 0 and par['max_step_m'] > 0
            and par['mad_floor'] > 0):
        hc.fail('need steptol, biweight, maxstep and madfloor positive')
    return par


def check_starts(model, tab, zs, cat):
    '''
    Refuse a start the fields hold no time for, sect. 4 item 8: an x or
    y off the grid of ttp=, a depth below its last node, a column of
    ground= with no ground. A coordinate within the rounding of the
    float table of a face is on it. A start above the ground is not
    refused: it is put on the ground limit.

    Args:
        model (Model): travel times, with the ground top
        tab   (array): (n_ev, >= 3) hypo=, x, y and depth [m]
        zs    (list):  the depths of zstarts= [m]
        cat   (bool):  whether hypo='s own depths are a start
    '''
    lo, hi = model.fp.box()
    eps    = np.spacing(np.abs(np.r_[lo, hi]).astype('=f4')).reshape(2, 3).max(0)
    for a, name in ((0, 'x'), (1, 'y')):
        off = (tab[:, a] < lo[a] - eps[a]) | (tab[:, a] > hi[a] + eps[a])
        if off.any():
            k = int(np.argmax(off))
            hc.fail(f'event {k} of hypo= starts off the grid of ttp= in {name}: {tab[k, a]:g} m is not within '
                    f'{lo[a]:g} to {hi[a]:g} m')
    zb   = -lo[2]                                           # [m] depth of the last node
    deep = [z for z in zs if z > zb + eps[2]]
    if deep:
        hc.fail(f'zstarts= holds a start off the grid of ttp= in depth: {deep[0]:g} m is below its last node '
                f'at {zb:g} m')
    off = tab[:, 2] > zb + eps[2]
    if cat and off.any():
        k = int(np.argmax(off))
        hc.fail(f'event {k} of hypo= starts off the grid of ttp= in depth: {tab[k, 2]:g} m is below its last '
                f'node at {zb:g} m')
    gone = ~np.isfinite(model.z_top(tab[:, 0], tab[:, 1]))
    if gone.any():
        k = int(np.argmax(gone))
        hc.fail(f'event {k} of hypo= starts over a column of ground= with no ground, at x = {tab[k, 0]:g} m '
                f'and y = {tab[k, 1]:g} m')


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=hc.fail, doc=__doc__)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            hc.fail('one picks table, named: the input is read whole')
        if out in (None, '-', ''):
            hc.fail('the locations are written to a named file: out=hypo.rsf or a second positional')
        if 'hypo' not in opt:
            hc.fail('hypo= must be given, the start positions')
        air   = getf(opt, 'air', 0.0)
        par   = loc_par(opt)
        tol   = getf(opt, 'tol', 0.002)
        cat   = opt.get('catalog', 'y').lower() in ('y', '1', 'true', 'yes')
        zs    = []
        if opt.get('zstarts'):
            try:
                zs = [float(v) for v in opt['zstarts'].split(',')]
            except ValueError:
                hc.fail(f'zstarts= takes a comma list of depths, not {opt["zstarts"]!r}')
        if not zs and not cat:
            hc.fail('catalog=n needs zstarts=: there would be no start')
        if not tol >= 0:
            hc.fail('tol= must not be negative')

        model = hc.open_model(opt, getf, air)
        ## next to the ground surface the vertical derivative is read from the ground, sect. 4 item 1
        model.onesided = True
        picks = hc.read_picks(files[0], model)
        tab   = hc.read_table(opt['hypo'], 3, 'hypo=')
        n_ev  = len(tab)
        if picks['iev'].max() >= n_ev:
            hc.fail(f'the picks name event {picks["iev"].max()}, beyond the {n_ev} of hypo=')
        npk  = np.bincount(picks['iev'], minlength=n_ev)
        if (npk < 4).any():
            k = int(np.argmax(npk < 4))
            hc.fail(f'event {k} has {npk[k]} pick{"" if npk[k] == 1 else "s"}: every event of hypo= needs four, '
                    'one for each unknown')
        ## two stations give two distances and leave a circle, whatever the count of their picks
        nst  = np.bincount(np.unique(picks['iev'] * model.fp.nsta + picks['ista']) // model.fp.nsta, minlength=n_ev)
        if (nst < 3).any():
            k = int(np.argmax(nst < 3))
            hc.fail(f'event {k} has picks at {nst[k]} station{"" if nst[k] == 1 else "s"}: every event of hypo= needs '
                    'three')
        check_starts(model, tab, zs, cat)
        xy     = tab[:, :2]
        starts = [np.full(n_ev, -z) for z in zs] + ([-tab[:, 2]] if cat else [])
        res    = hc.locate_multi(model, picks, xy, starts, par, n_ev, tol)

        p   = res['pos']
        row = np.stack([p[:, 0], p[:, 1], -p[:, 2], res['tau'], res['rms_s'], res['misfit_s'],
                        res['n_used'], res['n_iter'], res['conv'], res['clamped'], res['start'],
                        -res['z_hi'], -res['z_lo']], -1)
        hc.finite_rows(row)
        line = cliargs.stamp(PROG, opt, files)
        axes = [rsf.Axis(NCOL, 1.0, 0.0, None, None), rsf.Axis(n_ev, 1.0, 0.0, 'Event', None)]
        keys = {'hypoloc_columns': 'x,y,depth,tau,rms,misfit,nused,niter,conv,clamped,start,zshallow,zdeep'}
        with rsf.create(out, axes, dtype='float32', keys=keys, history=line, pack=pack) as g:
            g.array[:] = row.astype('=f4')
        if opt.get('residout'):
            with rsf.create(opt['residout'], [rsf.Axis(len(picks['tt']), 1.0, 0.0, 'Pick', None)],
                            dtype='float32', history=line, pack=pack) as g:
                g.array[:] = res['resid'].astype('=f4')
        rng = -res['z_lo'] - -res['z_hi']
        msg = (f'{PROG}: {n_ev} events, {len(picks["tt"])} picks, {len(starts)} start'
               f'{"s" if len(starts) > 1 else ""}; converged {int(res["conv"].sum())}, '
               f'median misfit {np.median(res["misfit_s"]):.4f} s')
        if res['void'].any():
            msg += f'; {int(res["void"].sum())} beside a column with no ground, not marked converged'
        if len(starts) > 1:
            msg += f'; systematic depth range median {np.median(rng):.0f} m, over 100 m for {int((rng > 100).sum())}'
        print(msg, file=sys.stderr)
        return 0
    except (OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
