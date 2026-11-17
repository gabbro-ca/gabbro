#!/usr/bin/env python3
# the worked example of the 2-D bridge: a small marine survey from RSF inputs to RSF gathers.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from m8r_specfem2d (Ahmed M. Ahmed, CWP_CTEAM 826b28a), Apache-2.0, see third_party/m8r_specfem2d/MANIFEST.toml
'''
the worked example of the 2-D bridge: a small marine survey from RSF
inputs to RSF gathers.

The model, 2.4 km by 1.0 km on a 10 m grid:

    z = 0      free surface
               water: vp 1500, vs 0, rho 1000
    z ~ 300    sea floor, 40 m of relief (a cosine)
               VTI sediment: vp 1900, vs 750, rho 1900, eps 0.10, delta 0.05
    z = 650    flat
               isotropic basement: vp 2600, vs 1400, rho 2300
    z = 1000

A 10 Hz source 20 m below the surface at x = 300 m, and 80 receivers
at 12 m depth from x = 350 m to 2325 m. The sediment is anisotropic on
purpose: it is the path that exercises the taper in the absorbing pad.

    python3 tests/bridge/example_specfem2d.py <dir> <Par_file> <SOURCE>

writes the inputs and the deck in <dir> from the installation's
templates (no CPU spent: read <dir>/deck/DATA first); with
SPECFEM2D_BIN set it runs the deck and imports the gathers,
<dir>/gathers.rsf and <dir>/reccoord.rsf. docs/specs/specfem2d-bridge-v1.md
sect. 8 records a run of it.
'''
import math
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.bridge import specfem2d as sf    # noqa: E402
from gabbro.io import rsf                     # noqa: E402

NX, DX = 241, 10.0                            # [m] x from 0 to 2400
NZ, DZ = 101, 10.0                            # [m] depth from 0 to 1000, down
SEA, RELIEF, BASE = 300.0, 40.0, 650.0        # [m]
##            vp      vs     rho    eps   delta  theta
WATER = (1500.0,    0.0, 1000.0, 0.00, 0.00, 0.0)
SEDIM = (1900.0,  750.0, 1900.0, 0.10, 0.05, 0.0)
BASEM = (2600.0, 1400.0, 2300.0, 0.00, 0.00, 0.0)
SETTINGS = dict(fpeak=10.0, nt=2000, dt=0.001, hx=20.0, pad=400.0, pml=True)


def write(path, arr, axes, keys=None, dtype='float32'):
    with rsf.create(path, axes=axes, keys=keys, dtype=dtype, pack=True) as w:
        w.array[:] = arr


def inputs(d):
    '''
    The RSF inputs of the survey: one file per field on one grid,
    n1 = x, n2 = z (depth, down), the horizons in double, and the
    source and receivers as (x, depth) pairs.

    Args:
        d (Path): the folder to write them in

    Returns:
        dict: the input paths, as write_deck takes them.
    '''
    d.mkdir(parents=True, exist_ok=True)
    x     = np.arange(NX) * DX
    zz    = (np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX))
    floor = SEA + RELIEF * np.cos(2.0 * math.pi * x / (x[-1] - x[0]))
    layer = np.zeros((NZ, NX), int)
    layer[zz >= floor[None, :]] = 1
    layer[zz >= BASE] = 2
    grid  = [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(NZ, DZ, 0.0, 'z', 'm')]
    units = ('m/s', 'm/s', 'kg/m3', None, None, 'degrees')
    paths = {}
    for i, name in enumerate(('vp', 'vs', 'rho', 'eps', 'delta', 'theta')):
        paths[name] = d / f'{name}.rsf'
        write(paths[name], np.choose(layer, [WATER[i], SEDIM[i], BASEM[i]]), grid,
              {'unit': units[i]} if units[i] else None)
    ## the mesher's curves, top-down; float32 would move an interface by 1e-6 m
    paths['interfaces'] = d / 'horizons.rsf'
    write(paths['interfaces'], np.vstack([floor, np.full(NX, BASE)]),
          [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')], dtype='float64')
    paths['sou'] = d / 'sou.rsf'
    write(paths['sou'], np.array([[300.0, 20.0]]),
          [rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'), rsf.Axis(1, 1.0, 0.0, 'source')], dtype='float64')
    xr = 350.0 + 25.0 * np.arange(80)
    paths['rec'] = d / 'rec.rsf'
    write(paths['rec'], np.column_stack([xr, np.full(xr.size, 12.0)]),
          [rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'), rsf.Axis(xr.size, 1.0, 0.0, 'receiver')],
          dtype='float64')
    return paths


def main(d, par_template, source_template, run=None, log=sf._stderr):
    '''
    The example end to end: inputs, deck, and (with an installation)
    the run and the gathers.

    Args:
        d               (str) : the folder
        par_template    (str) : the installation's Par_file
        source_template (str) : the installation's SOURCE
        run             (bool): run the deck (default: when
                                SPECFEM2D_BIN is set)
        log             (fn)  : where notes go

    Returns:
        dict: the deck, as deck.json records it.
    '''
    d    = Path(d)
    p    = inputs(d)
    deck = sf.write_deck(d / 'deck', p['vp'], p['vs'], p['rho'], p['sou'], p['rec'],
                         sf.Settings(**SETTINGS), par_template, source_template,
                         eps=p['eps'], delta=p['delta'], theta=p['theta'],
                         interfaces=p['interfaces'], log=log)[0]
    if run is None:
        run = bool(os.environ.get('SPECFEM2D_BIN'))
    if run:
        sf.run_deck(d / 'deck', sf.Install.resolve(), log=log)
        sf.import_run(d / 'deck', out=d / 'gathers.rsf', reccoord=d / 'reccoord.rsf', log=log)
    return deck


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit(__doc__.split('\n\n')[-1])
    main(*sys.argv[1:])
