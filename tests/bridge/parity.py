#!/usr/bin/env python3
# parity of the SPECFEM3D import with Green's functions another program made of the same runs.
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
parity of the SPECFEM3D import with Green's functions another program
made of the same runs.

Imports each position of an existing run folder with
gabbro.bridge.specfem3d.import_position and compares every trace,
sample for sample, with the SAC file of the same station, component
and source in a reference folder (the layout gabbro.bridge.mtuq
writes, <ref>/<position>/<net.sta.loc>.<C>.<source>.sac), and the
first sample time and the interval with the SAC header's b and delta.
The json config names:

    {"runs": "<folder of run folders>", "station_map": "<csv>",
     "ref": "<folder of position folders>", "network": "KI",
     "m0_unit": 1e13, "f_unit": 1e10, "tol": 1e-6,
     "positions": [{"name": ..., "lat": ..., "lon": ..., "depth_km": ...}],
     "keep": "<folder to keep the imported cubes in, optional>"}

It prints, per position, the traces compared, how many are identical
to the bit, and the worst difference relative to the trace's peak;
it exits 1 when any exceeds tol or a time axis differs.

    python3 -B tests/bridge/parity.py --config parity.json
'''
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'python'))

from gabbro.bridge import specfem3d as sf              # noqa: E402
from gabbro.io import rsf, sac                         # noqa: E402


def compare(cube, ref, smap, sources):
    '''every trace of one position against its reference SAC file.'''
    f = rsf.open(cube)
    with f:
        gf  = np.asarray(f.array)
        hdr = {k: str(v).strip('"') for k, v in f.header.items()}
    rec = list(zip(*(hdr[x].split(',') for x in ('source_t0', 'source_dt', 'source_n', 'source_k0'))))
    n, same, worst, tbad = 0, 0, 0.0, 0
    for i, s in enumerate(smap):
        for j, src in enumerate(sources):
            t0, dt, nt, k0 = float(rec[j][0]), float(rec[j][1]), int(rec[j][2]), int(rec[j][3])
            for c, comp in enumerate(sf.COMPS):
                tr = sac.read(Path(ref) / f'{s["id"]}.{comp}.{src}.sac')
                x  = gf[i, j, c, k0:k0 + nt]
                ## the file's words against the cube's as four-byte
                ## floats: read returns each word's shortest decimal
                ## (#287), which numpy 1 compares with a float32 in
                ## double precision
                if (len(tr.data) != nt or abs(np.float32(tr.header['b']) - np.float32(t0)) > 1e-6
                        or np.float32(tr.header['delta']) != np.float32(dt)):
                    tbad += 1
                    continue
                n    += 1
                same += int(np.array_equal(x, tr.data))
                pk    = float(np.abs(tr.data).max()) or 1.0
                worst = max(worst, float(np.abs(x - tr.data).max()) / pk)
    return n, same, worst, tbad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--config', required=True)
    a   = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text())
    tol = float(cfg.get('tol', 1e-6))
    smap = sf.read_station_map(cfg['station_map'])
    ok  = True
    with tempfile.TemporaryDirectory(prefix='gb-parity-') as td:
        keep = Path(cfg.get('keep') or td)
        keep.mkdir(parents=True, exist_ok=True)
        for q in cfg['positions']:
            cube = keep / f'{q["name"]}.rsf'
            sf.import_position(cfg['runs'], q, cfg['station_map'], cube,
                               network=cfg['network'], m0_unit=cfg['m0_unit'],
                               f_unit=cfg['f_unit'])
            n, same, worst, tbad = compare(cube, Path(cfg['ref']) / q['name'], smap, sf.SOURCES)
            good = tbad == 0 and worst <= tol
            ok  &= good
            print(f'{q["name"]}: {n} traces, {same} identical to the bit, worst '
                  f'|difference| / peak {worst:.2e} (tol {tol:.0e}), {tbad} time '
                  f'axes differ: {"PASS" if good else "FAIL"}', flush=True)
    print('parity: ' + ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
