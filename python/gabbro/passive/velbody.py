# the velbody tool: a gridded velocity field edited inside a disk, the true models of a recovery test.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e script
#             d1_models.py, a maintainer's program.
'''
the velbody tool: docs/specs/noise-synthetics-v1.md sect. 6.

run() is the tool: typed arguments in, the edited field out as a
store held in memory (ADR 0046, the amendment of 2026-12-01).
main(argv) is its command line, which the C shim (tools/velbody)
execs after validating the call against the registry: it parses, calls
run() and writes. A field on x, y and a third axis (layer,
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

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG   = 'velbody'
OPS    = ('null', 'scale', 'column')
FLOATS = ('x0', 'y0', 'rad', 'r1', 'r2', 'fac', 'amin', 'amax')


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


def run(v, *, op='null', x0=None, y0=None, rad=None, r1=None, r2=None,
        fac=None, amin=None, amax=None, coord=None, col=None):
    '''
    A gridded velocity field edited inside a disk.

    Args:
        v     (str or Store): the field: x on axis 1, y on axis 2, a third axis
        op    (str):          null, scale or column
        x0    (float):        x of the centre of the disk [m]
        y0    (float):        y of the centre of the disk [m]
        rad   (float):        the radius of the disk [m]
        r1    (float):        op=null, the inner radius of the ring the mean is taken on [m]; rad when None
        r2    (float):        op=null, the outer radius of that ring [m]
        fac   (float):        op=scale, the factor
        amin  (float):        op=scale, the least coordinate touched; no limit when None
        amax  (float):        op=scale, the greatest coordinate touched; no limit when None
        coord (str or Store): op=scale, a volume holding the coordinate; axis 3's when None
        col   (str or Store): op=column, the value of each slice

    Returns:
        (MemoryStore): the edited field, float32, on the field's three axes

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    call = dict(op=op, x0=x0, y0=y0, rad=rad, r1=r1, r2=r2, fac=fac, amin=amin, amax=amax,
                coord=None if coord is None else cliargs.name_of(coord),
                col=None if col is None else cliargs.name_of(col))
    if op not in OPS:
        fail(f'op={op} is not one of {", ".join(OPS)}')
    val, ax = sg.read_field(v, fail, 'the field')
    n3 = ax[2].n
    if op == 'column':
        if col is None:
            fail('op=column needs col=')
        cval = np.asarray(store.as_store(col).array, dtype='=f8').ravel()
        if len(cval) != n3:
            fail(f'col= holds {len(cval)} values for the field\'s {n3} slices')
        res, nsel = op_column(val, cval), int(sg.modelled(val).sum())
    else:
        x0  = float(sg.given(fail, 'x0', x0))
        y0  = float(sg.given(fail, 'y0', y0))
        rad = float(sg.given(fail, 'rad', rad))
        if rad < 0:
            fail('need rad >= 0')
        r = radius(ax, x0, y0)
        if op == 'null':
            r1 = rad if r1 is None else float(r1)
            r2 = float(sg.given(fail, 'r2', r2))
            if not (0 <= r1 < r2):
                fail('need 0 <= r1 < r2')
            ring = ((r > r1) & (r <= r2))[None] & sg.modelled(val)
            if not ring.any():
                fail(f'no cell holds a value between {r1:g} and {r2:g} m '
                     f'of ({x0:g}, {y0:g})')
            res  = op_null(val, r, rad, r1, r2)
            nsel = int(((r <= rad)[None] & sg.modelled(val)).sum())
        else:
            fac  = float(sg.given(fail, 'fac', fac))
            amin = -np.inf if amin is None else float(amin)
            amax = np.inf if amax is None else float(amax)
            if fac <= 0 or amin > amax:
                fail('need fac > 0 and amin <= amax')
            if coord is not None:
                cval, cax = sg.read_field(coord, fail, 'coord=')
                if cval.shape != val.shape or not sg.same_plane(ax, cax):
                    fail('coord= must have the field\'s axes')
            else:
                cval = np.broadcast_to(sg.centres(ax[2])[:, None, None], val.shape)
            res  = op_scale(val, r, rad, fac, cval, amin, amax)
            nsel = int((res != val).sum())
    log.info(f'op={op}, {nsel} of {int(sg.modelled(val).sum())} cell values touched')
    line = cliargs.stamp_call(PROG, call, [v])
    return store.MemoryStore(res.astype('=f4').reshape(n3, ax[1].n, ax[0].n), ax,
                             history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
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
        kw = {name: opt[name] for name in ('op', 'coord', 'col') if name in opt}
        kw.update({name: t.f(name) for name in FLOATS if name in opt})
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
