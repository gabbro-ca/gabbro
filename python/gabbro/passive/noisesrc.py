# the noisesrc tool: the sources of a synthetic noise field, an annulus per seed and a local source.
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
#             memsim.py, a maintainer's program.
'''
the noisesrc tool: docs/specs/noise-synthetics-v1.md sect. 4.

The C shim (tools/noisesrc) validates the call against the registry
and execs this module. Per seed, nsrc= positions uniform in area on
the annulus r1= to r2= about (x0=, y0=), drawn by numpy's
generator seeded with seedpos= + seed, radius then azimuth; then the
local source at (xloc=, yloc=), group 0. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import simgrid as sg

PROG = 'noisesrc'


def annulus(x0, y0, r1, r2, nsrc, seeds, seedpos):
    '''
    Source positions uniform in area on an annulus, per seed.

    Args:
        x0, y0     (float): the centre [m]
        r1, r2     (float): the radii [m]
        nsrc       (int):   sources per seed
        seeds      (list):  the seeds, each a group
        seedpos    (int):   offset of each seed's generator

    Returns:
        array: [len(seeds) * nsrc, 3] x [m], y [m], group
    '''
    out = []
    for s in seeds:
        rng = np.random.default_rng(seedpos + s)
        r   = np.sqrt(rng.uniform(r1 ** 2, r2 ** 2, nsrc))
        th  = rng.uniform(0.0, 2.0 * np.pi, nsrc)
        out.append(np.column_stack([x0 + r * np.cos(th), y0 + r * np.sin(th),
                                    np.full(nsrc, float(s))]))
    return np.concatenate(out) if out else np.zeros((0, 3))


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        out  = opt.get('out', opt.get('output'))
        if out is None and len(pos) == 1:
            out = pos.pop()
        if pos or opt.get('input'):
            t.fail('takes no input: it makes the source table')
        if out in (None, '-', ''):
            t.fail('the table is written to a named file: out=srcs.rsf or a positional')
        x0, y0  = t.f('x0'), t.f('y0')
        r1      = t.f('r1')
        r2      = t.f('r2')
        nsrc    = t.i('nsrc', 1000)
        seeds   = t.ints('seeds', [1])
        seedpos = t.i('seedpos', 1000)
        if not (0 <= r1 < r2):
            t.fail('need 0 <= r1 < r2')
        if nsrc < 1 or not seeds or min(seeds) < 1 or len(set(seeds)) != len(seeds):
            t.fail('need nsrc >= 1 and distinct seeds of at least 1 (group 0 is '
                   'the local source)')
        tab = annulus(x0, y0, r1, r2, nsrc, seeds, seedpos)
        haveloc = ('xloc' in opt) or ('yloc' in opt)
        if haveloc:
            if not ('xloc' in opt and 'yloc' in opt):
                t.fail('xloc= and yloc= go together')
            tab = np.vstack([tab, [[t.f('xloc'), t.f('yloc'), 0.0]]])
        line = cliargs.stamp(PROG, opt, [])
        axes = [rsf.Axis(3, 1.0, 0.0, None, None),
                rsf.Axis(len(tab), 1.0, 0.0, 'Source', None)]
        with rsf.create(out, axes, dtype='float32', history=line, pack=pack) as g:
            g.array[:] = tab.astype('=f4')
        print(f'{PROG}: {len(seeds)} seeds of {nsrc} sources, {r1:g} to {r2:g} m '
              f'about ({x0:g}, {y0:g})' + (', and the local source' if haveloc else ''),
              file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
