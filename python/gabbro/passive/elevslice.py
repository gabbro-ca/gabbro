# the elevslice tool: a column model hung from its surface, read at elevations.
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
#             d1_common.py, a maintainer's program.
'''
the elevslice tool: docs/specs/noise-synthetics-v1.md sect. 7.

run() is the tool: typed arguments in, the slices out as a store
held in memory (ADR 0046, the amendment of 2026-12-01). main(argv) is
its command line, which the C shim (tools/elevslice) execs after
validating the call against the registry: it parses, calls run() and
writes. Each cell of a field on x, y and layers is a
column whose layers hang from the cell's surface (zs=), with the
thicknesses of th=, the last layer a half space. At each elevation z
of at= the cell takes the value of the layer holding the depth
zs - z; a cell whose surface lies below z, or that holds no value,
takes zero. numpy only.
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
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


def run(v, *, th=None, zs=None, at=None):
    '''
    A column model hung from its surface, read at elevations.

    Args:
        v:         the column model, a path or a store: x on axis 1, y on axis 2, layers on axis 3
        th:        the thickness of each layer of each column [m], on the model's axes (a path or a store)
        zs:        the surface elevation of each column [m], one slice on the model's x and y (a path or a store)
        at (list): the elevations to read [m]

    Returns:
        MemoryStore: one slice per elevation, float32, zero where a column holds no value there

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    call = dict(th=None if th is None else cliargs.name_of(th),
                zs=None if zs is None else cliargs.name_of(zs),
                at=None if at is None else [float(z) for z in np.atleast_1d(at)])
    sg.given(fail, 'th', th)
    sg.given(fail, 'zs', zs)
    at = [float(z) for z in np.atleast_1d(sg.given(fail, 'at', at))]
    if not at:
        fail('at= lists no elevation')
    val, ax   = sg.read_field(v, fail, 'the column model')
    tval, tax = sg.read_field(th, fail, 'th=')
    zval, zax = sg.read_field(zs, fail, 'zs=')
    if tval.shape != val.shape or not sg.same_plane(ax, tax):
        fail('th= must have the column model\'s axes')
    if zval.shape[0] != 1 or not sg.same_plane(ax, zax):
        fail('zs= must be one slice on the column model\'s x and y')
    if np.any(tval[:-1][sg.modelled(val[:-1])] < 0):
        fail('th= holds a negative thickness')
    res = np.stack([value_at(val, tval, zval[0], z) for z in at])
    res = np.where(sg.modelled(res), res, 0.0)
    even = len(at) > 1 and np.allclose(np.diff(at), at[1] - at[0])
    if len(at) == 1 or even:
        a3 = rsf.Axis(len(at), at[1] - at[0] if len(at) > 1 else 1.0, at[0],
                      'Elevation', 'm')
    else:
        a3 = rsf.Axis(len(at), 1.0, 0.0, 'Elevation index', None)
        log.info('at= is not evenly spaced; axis 3 numbers the elevations '
                 'in the order given')
    log.info(f'{len(at)} elevations from {min(at):g} to {max(at):g} m')
    line = cliargs.stamp_call(PROG, call, [v])
    return store.MemoryStore(res.astype('=f4'), [ax[0], ax[1], a3], history=[line])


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
        kw = {name: opt[name] for name in ('th', 'zs') if name in opt}
        if 'at' in opt:
            kw['at'] = t.floats('at')
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
