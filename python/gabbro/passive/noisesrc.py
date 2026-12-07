# the noisesrc tool: the sources of a synthetic noise field, an annulus per seed and a local source.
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
#             memsim.py, a maintainer's program.
'''
the noisesrc tool: docs/specs/noise-synthetics-v1.md sect. 4.

run() is the tool: typed arguments in, the source table out as a
store held in memory (ADR 0046, the amendment of 2026-12-01).
main(argv) is its command line, which the C shim (tools/noisesrc)
execs after validating the call against the registry: it parses, calls
run() and writes. Per seed, nsrc= positions uniform in area on
the annulus r1= to r2= about (x0=, y0=), drawn by numpy's
generator seeded with seedpos= + seed, radius then azimuth; then the
local source at (xloc=, yloc=), group 0. numpy only.
'''
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG   = 'noisesrc'
FLOATS = ('x0', 'y0', 'r1', 'r2', 'xloc', 'yloc')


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


def run(*, x0=None, y0=None, r1=None, r2=None, nsrc=1000, seeds=(1,), seedpos=1000,
        xloc=None, yloc=None):
    '''
    The source table of a noise simulation: per seed, sources uniform
    in area on an annulus, then the local source.

    Args:
        x0      (float): x of the centre of the annulus [m]
        y0      (float): y of the centre of the annulus [m]
        r1      (float): the inner radius of the annulus [m]
        r2      (float): the outer radius of the annulus [m]
        nsrc    (int):   sources per seed
        seeds   (list):  the seeds, each a group of the table, 1 or more
        seedpos (int):   offset of each seed's generator
        xloc    (float): x of the local source [m], group 0, written last; none when None
        yloc    (float): y of the local source [m]; none when None

    Returns:
        (MemoryStore): the table, float32: x [m], y [m] and group on axis 1, one source per row

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    call = dict(x0=x0, y0=y0, r1=r1, r2=r2, nsrc=nsrc, seeds=list(np.atleast_1d(seeds)),
                seedpos=seedpos, xloc=xloc, yloc=yloc)
    x0 = float(sg.given(fail, 'x0', x0))
    y0 = float(sg.given(fail, 'y0', y0))
    r1 = float(sg.given(fail, 'r1', r1))
    r2 = float(sg.given(fail, 'r2', r2))
    svals = [float(v) for v in np.atleast_1d(seeds)]
    if any(v != int(v) for v in svals):
        fail('seeds= takes integers')
    nsrc, seedpos = int(nsrc), int(seedpos)
    seeds = [int(v) for v in svals]
    if not (0 <= r1 < r2):
        fail('need 0 <= r1 < r2')
    if nsrc < 1 or not seeds or min(seeds) < 1 or len(set(seeds)) != len(seeds):
        fail('need nsrc >= 1 and distinct seeds of at least 1 (group 0 is '
             'the local source)')
    tab = annulus(x0, y0, r1, r2, nsrc, seeds, seedpos)
    haveloc = (xloc is not None) or (yloc is not None)
    if haveloc:
        if xloc is None or yloc is None:
            fail('xloc= and yloc= go together')
        tab = np.vstack([tab, [[float(xloc), float(yloc), 0.0]]])
    log.info(f'{len(seeds)} seeds of {nsrc} sources, {r1:g} to {r2:g} m '
             f'about ({x0:g}, {y0:g})' + (', and the local source' if haveloc else ''))
    axes = [rsf.Axis(3, 1.0, 0.0, None, None),
            rsf.Axis(len(tab), 1.0, 0.0, 'Source', None)]
    line = cliargs.stamp_call(PROG, call)
    return store.MemoryStore(tab.astype('=f4'), axes, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        out  = opt.get('out', opt.get('output'))
        if out is None and len(pos) == 1:
            out = pos.pop()
        if pos or opt.get('input'):
            t.fail('takes no input: it makes the source table')
        if out in (None, '-', ''):
            t.fail('the table is written to a named file: out=srcs.rsf or a positional')
        kw = {name: t.f(name) for name in FLOATS if name in opt}
        kw.update({name: t.i(name) for name in ('nsrc', 'seedpos') if name in opt})
        if 'seeds' in opt:
            kw['seeds'] = t.ints('seeds')
        with cliargs.notes_on_stderr(PROG):
            res = run(**kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, []), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
