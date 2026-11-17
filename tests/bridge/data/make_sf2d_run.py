#!/usr/bin/env python3
# the small stored SPECFEM2D run of the 2-D bridge suite, made once with a real solver.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the small stored SPECFEM2D run of the 2-D bridge suite, made once
with a real solver.

Writes sf2d_run/: a deck of a clean geometry (a 1500 m/s water layer
600 m deep over a solid, the source and four receivers at 300 m
depth, so the direct wave is isolated for half a period either side
of its arrival), run by the SPECFEM2D of SPECFEM2D_BIN, from the
installation's own Par_file and SOURCE (SPECFEM2D_DATA, the folder
holding them). What is kept is the solver's output (its ASCII
pressure seismograms, OUTPUT_FILES/*.PRE.semp, program output: text,
so no byte of it can spell an identifier the no-m8r gate looks for,
and the import's ASCII path is the one it takes; each line's trailing
blanks stripped, every number as written) and, of DATA/, only
what the import reads: STATIONS as the bridge wrote it, and the
Par_file and SOURCE reduced to the key = value lines the import
reads, so no installation's text is committed. deck.json keeps the
two numbers the import takes from it (ZTOP and t0). The suite checks
the stored run against what the geometry says (the moveout, the
water speed, the receivers), so it is a known answer without a
solver. Run once; the output is committed.

    SPECFEM2D_BIN=... SPECFEM2D_DATA=... python3 tests/bridge/data/make_sf2d_run.py
'''
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent / 'python'))

from gabbro.bridge import specfem2d as sf    # noqa: E402
from gabbro.io import rsf                     # noqa: E402

## the geometry, which tests/bridge/test_specfem2d.py repeats
NX, DX, NZ, DZ = 49, 25.0, 33, 25.0           # [m] a 1200 m by 800 m grid
SEA, SX, SZ    = 600.0, 200.0, 300.0          # [m] sea floor, source x and depth
VW             = 1500.0                       # [m/s] the water
RX             = 300.0 + 100.0 * np.arange(4) # [m] receiver x, at depth SZ
FPEAK, NT, DT  = 10.0, 480, 0.001             # [Hz], samples, [s]
PAR_KEYS       = ('DT', 'NSTEP', 'NTSTEP_BETWEEN_OUTPUT_SAMPLE', 'USER_T0', 'seismotype',
                  'save_binary_seismograms_single', 'save_binary_seismograms_double',
                  'save_ASCII_seismograms')
SOURCE_KEYS    = ('f0', 'time_function_type', 'tshift')


def write(path, arr, axes, keys=None, dtype='float32'):
    with rsf.create(path, axes=axes, keys=keys, dtype=dtype, pack=True) as w:
        w.array[:] = arr


def inputs(d):
    '''the RSF inputs of the geometry in d; returns the receivers [n, 2].'''
    lay = ((np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX)) >= SEA).astype(int)
    grid = [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(NZ, DZ, 0.0, 'z', 'm')]
    for name, vals, unit in (('vp', [VW, 2000.0], 'm/s'), ('vs', [0.0, 900.0], 'm/s'),
                             ('rho', [1000.0, 2000.0], 'kg/m3')):
        write(d / f'{name}.rsf', np.choose(lay, vals), grid, {'unit': unit})
    write(d / 'horizons.rsf', np.full((1, NX), SEA),
          [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(1, 1.0, 0.0, 'horizon')], dtype='float64')
    write(d / 'sou.rsf', np.array([[SX, SZ]]),
          [rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'), rsf.Axis(1, 1.0, 0.0, 'source')], dtype='float64')
    rec = np.column_stack([RX, np.full(RX.size, SZ)])
    write(d / 'rec.rsf', rec,
          [rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'), rsf.Axis(RX.size, 1.0, 0.0, 'receiver')],
          dtype='float64')
    return rec


def reduced(path, keys):
    '''the key = value lines of a parameter file that the import reads.'''
    par = sf.read_par(path)
    return ''.join('%-32s= %s\n' % (k, par[k]) for k in keys if k in par)


def main():
    data = os.environ.get('SPECFEM2D_DATA')
    if not data:
        raise SystemExit('make_sf2d_run: set SPECFEM2D_DATA to the folder of the '
                         'installation\'s Par_file and SOURCE, and SPECFEM2D_BIN')
    inst = sf.Install.resolve()
    out  = HERE / 'sf2d_run'
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inputs(tmp)
        sett = sf.Settings(fpeak=FPEAK, nt=NT, dt=DT, hx=DX, pad=300.0,
                           par={'save_ASCII_seismograms': '.true.',
                                'save_binary_seismograms_single': '.false.'})
        sf.write_deck(tmp / 'deck', tmp / 'vp.rsf', tmp / 'vs.rsf', tmp / 'rho.rsf',
                      tmp / 'sou.rsf', tmp / 'rec.rsf', sett, Path(data, 'Par_file'),
                      Path(data, 'SOURCE'), interfaces=tmp / 'horizons.rsf')
        sf.run_deck(tmp / 'deck', inst)
        deck = tmp / 'deck'
        if out.exists():
            shutil.rmtree(out)
        (out / 'DATA').mkdir(parents=True)
        (out / 'OUTPUT_FILES').mkdir()
        shutil.copyfile(deck / 'DATA' / 'STATIONS', out / 'DATA' / 'STATIONS')
        (out / 'DATA' / 'Par_file').write_text(reduced(deck / 'DATA' / 'Par_file', PAR_KEYS))
        (out / 'DATA' / 'SOURCE').write_text(reduced(deck / 'DATA' / 'SOURCE', SOURCE_KEYS))
        ## the solver's lines, their trailing blanks stripped (the lint
        ## hooks strip them too); every number is as the solver wrote it
        for f in sorted((deck / 'OUTPUT_FILES').glob('*.PRE.semp')):
            text = ''.join(line.rstrip() + '\n' for line in f.read_text().splitlines())
            (out / 'OUTPUT_FILES' / f.name).write_text(text)
        man = json.loads((deck / 'deck.json').read_text())
        (out / 'deck.json').write_text(json.dumps({'ZTOP': man['ZTOP'], 't0': man['t0']},
                                                  indent=1) + '\n')
    print(f'make_sf2d_run: wrote {out}')


if __name__ == '__main__':
    main()
