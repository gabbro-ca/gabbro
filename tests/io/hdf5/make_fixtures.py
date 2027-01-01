#!/usr/bin/env python3
# write the hdf5 fixtures: files the HDF5 library made, run by hand.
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
write the hdf5 fixtures: files the HDF5 library made, run by hand.

The files hold the arrays of fixture_def.py; MANIFEST.json records the
h5py and HDF5 that wrote them and every file's sha256.

Run by hand, never by ci, in an environment that has h5py
(BSD-3-Clause); gabbro does not depend on it, and its reader was
written from the format specification alone (docs/specs/hdf5-v1.md).
The suite's own writer and the reader could share one misreading of
that page; these files are the check against the library itself.
Regenerate only to add a case, then rerun tests/io/test_hdf5.py:

    python3 tests/io/hdf5/make_fixtures.py [--out DIR]

library.h5 is what the library writes when asked for nothing special
(superblock 0): datasets whole and in chunks, filtered and not, in
both byte orders, in a group, one with chunks never written, and
objects the reader leaves unread. matlab73.mat has the layout
observed on a MATLAB 7.3 MAT-file of doubles (the 512-byte header
block, chunks of every row by 8 columns, gzip level 3, the
MATLAB_class attribute); MATLAB did not write it.
'''
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent.parent / 'scripts'))

import h5py                                                   # noqa: E402
import numpy as np                                            # noqa: E402

import check_no_m8r as gate                                   # noqa: E402
import fixture_def as fdef                                    # noqa: E402


def flagged(path):
    '''the names the no-m8r gate would flag in a file's bytes read as
    text, as the gate reads every tracked file.'''
    text = path.read_text(errors='ignore')
    return [m.group(0) for line in text.splitlines()
            for m in gate.regex.finditer(line)
            if m.group(0) not in gate.allow_identifiers]


def library(path):
    with h5py.File(path, 'w') as f:
        for name, (shape, dtype, kw) in fdef.LIBRARY.items():
            f.create_dataset(name, data=fdef.ramp(shape, dtype), **kw)
        f['plain'].attrs['count'] = np.int32(5)
        f['plain'].attrs['pair']  = np.array([1.5, 2.5])
        f['plain'].attrs['unit']  = np.bytes_('m/s')
        f['plain'].attrs['note']  = 'a variable-length string'
        shape, chunks = fdef.HOLES
        d = f.create_dataset('holes', shape=shape, dtype='<f8', chunks=chunks,
                             fillvalue=fdef.FILL, compression='gzip')
        for (a, b), (c, e), val in fdef.HOLES_BOXES:
            d[a:b, c:e] = val
        f.create_dataset('never', shape=(3, 30), dtype='<i4', chunks=(1, 10))
        f['words'] = np.array([b'ab', b'cd'])
        f['table'] = np.zeros(3, dtype=[('a', '<f4'), ('b', '<i4')])
        f['soft']  = h5py.SoftLink('/plain')
        f['again'] = f['plain']
        f.create_dataset('checked', data=fdef.ramp((4, 20), '<f8'),
                         chunks=(2, 10), fletcher32=True)


def matlab73(path):
    with h5py.File(path, 'w', userblock_size=512) as f:
        d = f.create_dataset('gather', data=fdef.gather(), **fdef.GATHER[2])
        d.attrs['MATLAB_class'] = np.bytes_('double')
    with open(path, 'r+b') as fp:
        fp.write(fdef.MATLAB_HEAD.ljust(116) + b'\0' * 8 + b'\x00\x02IM')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--out', default=str(HERE), help='directory to write to')
    args = ap.parse_args()
    out  = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    library(out / 'library.h5')
    matlab73(out / 'matlab73.mat')
    names = ('library.h5', 'matlab73.mat')
    for n in names:
        hits = flagged(out / n)
        if hits:
            sys.exit(f'make_fixtures: the bytes of {n}, read as text, spell '
                     f'{hits}, which scripts/check_no_m8r.py flags; change '
                     f'the data a little (GATHER_STEP in fixture_def.py for '
                     f'matlab73.mat) and run again')
    man   = {
        'generator': 'tests/io/hdf5/make_fixtures.py',
        'generated': time.strftime('%Y-%m-%d %H:%M %Z'),
        'h5py':      h5py.__version__,
        'hdf5':      h5py.version.hdf5_version,
        'numpy':     np.__version__,
        'contents':  'tests/io/hdf5/fixture_def.py',
        'sha256':    {n: hashlib.sha256((out / n).read_bytes()).hexdigest()
                      for n in names},
    }
    (out / 'MANIFEST.json').write_text(json.dumps(man, indent=2) + '\n')
    for n in names:
        print(f'wrote {n}: {(out / n).stat().st_size} bytes, sha256 '
              f'{man["sha256"][n]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
