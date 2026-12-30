#!/usr/bin/env python3
# the Kylylahti example's record: two minutes cut from one hour of the published recordings.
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
the Kylylahti example's record: two minutes cut from one hour of the
published recordings.

Reads one hourly gather of the Kylylahti ambient recordings (a MATLAB
7.3 file: one matrix of 994 traces of 900,000 doubles at 4 ms) with
gabbro.io.hdf5, which reads only the chunks the window needs, and
writes the window CFG names as one packed rsf file: time on axis 1,
zero at the window's first sample with epoch1 naming that instant,
and one trace per station on axis 2 in the gather's order. The
samples are the file's own, rounded to single precision. Beside it
goes the file's sha256, which check.py holds the fetched record to.
The gather is held to the sha256 its publisher gives before anything
is cut; --no-hash skips that pass over its 6.8 GB.

    python3 make_excerpt.py gather_228.02.mat [--out DIR] [--no-hash]
'''
import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

import gabbro
from gabbro.io import hdf5

## the flow's parameters, read from its source: no byte code is
## written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import CFG                                        # noqa: E402

BLOCK = 1 << 24     # [bytes] a piece of the gather hashed at a time


def digest_of(path):
    '''the sha256 of a file, read a piece at a time.'''
    h = hashlib.sha256()
    with open(path, 'rb') as fp:
        while True:
            buf = fp.read(BLOCK)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('gather',    help=f'the hourly file, {CFG["gather"]}')
    ap.add_argument('--out',     default='.', help='directory to write to')
    ap.add_argument('--no-hash', action='store_true',
                    help='do not hold the gather to its published sha256')
    args = ap.parse_args()
    c    = CFG

    if not args.no_hash:
        got = digest_of(args.gather)
        if got != c['gather_sha256']:
            sys.exit(f'make_excerpt: {args.gather} has sha256 {got}, and '
                     f'{c["gather"]} as published has '
                     f'{c["gather_sha256"]}: not the hour the example '
                     f'describes, or a download that did not finish')
    first = int(round(c['t0'] / c['dt']))
    with hdf5.open(args.gather) as f:
        d = f[c['dataset']]
        if d.shape != (c['ntr'], c['nhour']):
            sys.exit(f'make_excerpt: dataset {c["dataset"]} is '
                     f'{d.shape[0]} traces of {d.shape[1]} samples, want '
                     f'{c["ntr"]} of {c["nhour"]} (the hours from 246.09 to '
                     f'247.09 hold 993 traces and are not this example\'s)')
        tr = d.read([None, (first, first + c['nt'])]).astype(np.float32)

    out  = Path(args.out) / c['record']
    out.parent.mkdir(parents=True, exist_ok=True)
    axes = [gabbro.Axis(n=c['nt'], d=c['dt'], o=0.0, label='Time', unit='s'),
            gabbro.Axis(n=c['ntr'], d=1, o=0, label='Trace')]
    hist = f'# make_excerpt.py {c["gather"]} t0={c["t0"]:g} nt={c["nt"]}'
    with gabbro.create(out, axes, keys={'epoch1': c['epoch']}, pack=True,
                       history=hist) as w:
        w.array[:] = tr

    digest = digest_of(out)
    Path(f'{out}.sha256').write_text(f'{digest}  {out.name}\n')
    live = int(np.count_nonzero(np.abs(tr).max(axis=1)))
    print(f'wrote {out.name} and {out.name}.sha256: {tr.shape[0]} traces of '
          f'{tr.shape[1]} samples, {live} live, {out.stat().st_size} bytes')
    print(f'sha256 {digest}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
