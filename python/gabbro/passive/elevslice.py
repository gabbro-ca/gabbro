# the elevslice tool: a column model hung from its surface, read at elevations.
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
#             d1_common.py, a maintainer's program.
'''
the elevslice tool: docs/specs/noise-synthetics-v1.md sect. 7.

The C shim (tools/elevslice) validates the call against the registry
and execs this module. Each cell of a field on x, y and layers is a
column whose layers hang from the cell's surface (zs=), with the
thicknesses of th=, the last layer a half space. At each elevation z
of at= the cell takes the value of the layer holding the depth
zs - z; a cell whose surface lies below z, or that holds no value,
takes zero. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'elevslice'


## ---- the numerics, pure functions the reference test repeats ----------

def value_at(v, th, zs, z):
    '''
    The value of each column's layer holding the depth zs - z.

    Args:
        v  (array): [nl, ny, nx] layer values
        th (array): [nl, ny, nx] thicknesses [m], the last the half space
        zs (array): [ny, nx] surface elevation [m]
        z  (float): elevation [m]

    Returns:
        array: [ny, nx], nan where the surface lies below z
    '''
    top = np.concatenate([np.zeros((1,) + th.shape[1:]), np.cumsum(th[:-1], 0)], 0)
    bot = top + th
    bot[-1] = np.inf
    d   = zs - z
    lay = (top <= d[None]) & (d[None] < bot)
    k   = np.argmax(lay, axis=0)
    out = np.take_along_axis(v, k[None], 0)[0]
    return np.where((d >= 0) & lay.any(0), out, np.nan)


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
            t.fail('one column model, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the slices are written to a named file: out=s.rsf or a second '
                   'positional')
        for name in ('th', 'zs'):
            if name not in opt:
                t.fail(f'{name}= must be given')
        at = t.floats('at')
        if not at:
            t.fail('at= lists no elevation')
        v, ax   = sg.read_field(files[0], t.fail, 'the column model')
        th, tax = sg.read_field(opt['th'], t.fail, 'th=')
        zs, zax = sg.read_field(opt['zs'], t.fail, 'zs=')
        if th.shape != v.shape or not sg.same_plane(ax, tax):
            t.fail('th= must have the column model\'s axes')
        if zs.shape[0] != 1 or not sg.same_plane(ax, zax):
            t.fail('zs= must be one slice on the column model\'s x and y')
        if np.any(th[:-1][sg.modelled(v[:-1])] < 0):
            t.fail('th= holds a negative thickness')
        res = np.stack([value_at(v, th, zs[0], z) for z in at])
        res = np.where(sg.modelled(res), res, 0.0)
        even = len(at) > 1 and np.allclose(np.diff(at), at[1] - at[0])
        if len(at) == 1 or even:
            a3 = rsf.Axis(len(at), at[1] - at[0] if len(at) > 1 else 1.0, at[0],
                          'Elevation', 'm')
        else:
            a3 = rsf.Axis(len(at), 1.0, 0.0, 'Elevation index', None)
            print(f'{PROG}: at= is not evenly spaced; axis 3 numbers the elevations '
                  f'in the order given', file=sys.stderr)
        line = cliargs.stamp(PROG, opt, files)
        with rsf.create(out, [ax[0], ax[1], a3], dtype='float32', history=line,
                        pack=pack) as g:
            g.array[:] = res.astype('=f4')
        print(f'{PROG}: {len(at)} elevations from {min(at):g} to {max(at):g} m',
              file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
