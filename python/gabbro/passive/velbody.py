# the velbody tool: a gridded velocity field edited inside a disk, the true models of a recovery test.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e script
#             d1_models.py, a maintainer's program.
'''
the velbody tool: docs/specs/noise-synthetics-v1.md sect. 6.

The C shim (tools/velbody) validates the call against the registry
and execs this module. A field on x, y and a third axis (layer,
elevation or frequency); a cell holds a value when it is finite and
above zero, and no operation touches the others. op=null replaces
every cell within rad= of (x0=, y0=), slice by slice along axis 3, by
the geometric mean of the cells r1= < r <= r2= from the same point;
op=scale multiplies the cells within rad= whose coordinate lies in
[amin=, amax=] by fac=, the coordinate being axis 3's or, with
coord=, that of the same sample of a second volume; op=column sets
every cell of slice k to the k-th value of col=. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'velbody'
OPS  = ('null', 'scale', 'column')


## ---- the numerics, pure functions the reference test repeats ----------

def radius(ax, x0, y0):
    '''[ny, nx] distance of every cell centre from (x0, y0).'''
    x = sg.centres(ax[0])
    y = sg.centres(ax[1])
    return np.hypot(x[None, :] - x0, y[:, None] - y0)


def op_null(v, r, rad, r1, r2):
    '''the cells within rad replaced by the ring's geometric mean, per slice.'''
    v    = v.copy()
    ok   = sg.modelled(v)
    disk = (r <= rad)[None, :, :] & ok
    ring = ((r > r1) & (r <= r2))[None, :, :] & ok
    for k in range(v.shape[0]):
        if disk[k].any() and ring[k].any():
            v[k][disk[k]] = np.exp(np.mean(np.log(v[k][ring[k]])))
    return v


def op_scale(v, r, rad, fac, coord, amin, amax):
    '''the cells within rad whose coordinate lies in [amin, amax], times fac.'''
    ok  = sg.modelled(v)
    sel = ok & (r <= rad)[None, :, :] & (coord >= amin) & (coord <= amax)
    return np.where(sel, v * fac, v)


def op_column(v, col):
    '''every cell of slice k set to col[k].'''
    ok = sg.modelled(v)
    return np.where(ok, np.asarray(col, float)[:, None, None], v)


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out  = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one field, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the field is written to a named file: out=v.rsf or a second '
                   'positional')
        op = t.choice('op', OPS, 'null')
        v, ax = sg.read_field(files[0], t.fail, 'the field')
        n3 = ax[2].n
        if op == 'column':
            if 'col' not in opt:
                t.fail('op=column needs col=')
            col = np.asarray(rsf.open(opt['col']).array, dtype='=f8').ravel()
            if len(col) != n3:
                t.fail(f'col= holds {len(col)} values for the field\'s {n3} slices')
            res, nsel = op_column(v, col), int(sg.modelled(v).sum())
        else:
            x0, y0 = t.f('x0'), t.f('y0')
            rad    = t.f('rad')
            if rad < 0:
                t.fail('need rad >= 0')
            r = radius(ax, x0, y0)
            if op == 'null':
                r1 = t.f('r1', rad)
                r2 = t.f('r2')
                if not (0 <= r1 < r2):
                    t.fail('need 0 <= r1 < r2')
                ring = ((r > r1) & (r <= r2))[None] & sg.modelled(v)
                if not ring.any():
                    t.fail(f'no cell holds a value between {r1:g} and {r2:g} m '
                           f'of ({x0:g}, {y0:g})')
                res  = op_null(v, r, rad, r1, r2)
                nsel = int(((r <= rad)[None] & sg.modelled(v)).sum())
            else:
                fac  = t.f('fac')
                amin = t.f('amin', -np.inf)
                amax = t.f('amax', np.inf)
                if fac <= 0 or amin > amax:
                    t.fail('need fac > 0 and amin <= amax')
                if 'coord' in opt:
                    coord, cax = sg.read_field(opt['coord'], t.fail, 'coord=')
                    if coord.shape != v.shape or not sg.same_plane(ax, cax):
                        t.fail('coord= must have the field\'s axes')
                else:
                    coord = np.broadcast_to(sg.centres(ax[2])[:, None, None], v.shape)
                res  = op_scale(v, r, rad, fac, coord, amin, amax)
                nsel = int((res != v).sum())
        line = cliargs.stamp(PROG, opt, files)
        with rsf.create(out, ax, dtype='float32', history=line, pack=pack) as g:
            g.array[:] = res.astype('=f4').reshape(g.array.shape)
        print(f'{PROG}: op={op}, {nsel} of {int(sg.modelled(v).sum())} cell values '
              f'touched', file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
