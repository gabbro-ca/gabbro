#!/usr/bin/env python3
# the Kylylahti example's geometry tables, written from the set's coordinates file.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the Kylylahti example's geometry tables, written from the set's
coordinates file.

Reads Kylylahti_array_coordinates.mat, one of the supporting files of
the Kylylahti ambient recordings (a MATLAB level 5 file: the 994
station positions, the peg name of each, two road outlines and the
mine's fence), and writes the two tables kept beside this script:
stations.csv, a row per station in the order of the recordings'
columns (peg, line, x, y), and outlines.csv, a row per point of each
outline (name, point, x, y). The numbers are written as MATLAB's
shortest text that reads back to the same double, so the tables hold
the file's values exactly. Prints each table's sha256, the numbers
CFG['tables'] of flow.py takes.

    python3 make_tables.py Kylylahti_array_coordinates.mat [--out DIR]
'''
import argparse
import hashlib
import sys
from pathlib import Path

from gabbro.io import mat5

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

OUTLINES = ('road_1', 'road_2', 'mine_fence')   # the file's own names


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('coords', help='Kylylahti_array_coordinates.mat, from '
                                   'the set\'s Supporting files')
    ap.add_argument('--out',  default='.', help='directory to write to')
    args = ap.parse_args()
    c    = CFG

    digest = hashlib.sha256(Path(args.coords).read_bytes()).hexdigest()
    if digest != c['coords_sha256']:
        sys.exit(f'make_tables: {args.coords} has sha256 {digest}, and the '
                 f'file the set publishes has {c["coords_sha256"]}: not the '
                 f'file the example describes')
    m    = mat5.read(args.coords)
    xy   = m['REC_3D_good']
    pegs = [str(p) for p in m['rec_pegs'][:, 0]]
    if xy.shape != (c['ntr'], 2) or len(pegs) != c['ntr']:
        sys.exit(f'make_tables: {xy.shape[0]} positions and {len(pegs)} '
                 f'pegs, want {c["ntr"]} of each')

    ## a peg is the line's number, then the station's place on it in
    ## two digits: 101 is the first of line 1, 1960 the last of 19
    rows = ['peg,line,x,y']
    rows += [f'{peg},{int(peg[:-2])},{x!r},{y!r}'
             for peg, (x, y) in zip(pegs, xy.tolist())]
    outs = ['name,point,x,y']
    for name in OUTLINES:
        outs += [f'{name},{k},{x!r},{y!r}'
                 for k, (x, y) in enumerate(m[name].tolist())]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, lines in ((c['stations'], rows), (c['outlines'], outs)):
        text = '\n'.join(lines) + '\n'
        (out / name).write_text(text)
        print(f'wrote {name}: {len(lines) - 1} rows, sha256 '
              f'{hashlib.sha256(text.encode()).hexdigest()}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
