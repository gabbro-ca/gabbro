# the in tool's report for a chunkstore: what gbin says, for a store.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements ChunkStore v1, see docs/specs/chunkstore-v1.md
'''
the in tool's report for a chunkstore: what gbin says, for a store.

gbin renders rsf files itself in C; when an input is a zarr store
directory it hands that one input here through the launcher's
python seam, so `gbin whatever.zarr` answers the same question in
the same shape: the axes with their numbers laid out positionally,
the element type, and the count, plus the store-only facts (the
chunk grid, the codecs, the bytes actually stored). --json emits
one object per store with the keys and history included.
'''
import json
import os
import signal
import sys
from pathlib import Path

## die silently on a closed pipe, as the C tools do: `gbin store.zarr
## | head` is a normal thing to type.
signal.signal(signal.SIGPIPE, signal.SIG_DFL)

from . import zarr_store
from .rsf import RsfError, _fmt

## the axis columns of the C report, matched so a mixed listing of
## rsf files and stores reads as one table (tools/in/main.c).
COL_D, COL_O, COL_LABEL = 19, 34, 48

## numpy dtype name to the rsf type word where one exists; a store
## may hold what rsf cannot, and then the numpy name is the truth.
TYPE_WORD = {'float32': 'float', 'int32': 'int', 'uint8': 'uchar',
             'complex64': 'complex'}


def _stored_bytes(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            total += os.path.getsize(os.path.join(root, name))
    return total


def _pad(line, col):
    return line + ' ' if len(line) >= col else line.ljust(col)


def report(path):
    f = zarr_store.open(path)
    arr = f.array
    dtype = f.dtype.name
    esize = f.dtype.itemsize
    elements = 1
    for n in f.rsf_shape:
        elements *= n

    print(f'{Path(path).name}:')
    chunks = 'x'.join(str(c) for c in reversed(arr.chunks))
    codecs = ','.join(
        c.get('name', '?') if isinstance(c, dict) else str(c)
        for c in arr.metadata.to_dict().get('codecs', []))
    print(f'    zarr v3 array, chunks of {chunks} ({codecs})')
    word = TYPE_WORD.get(dtype, dtype)
    print(f'    esize={esize} type={word}')
    for i, a in enumerate(f.axes, start=1):
        line = _pad(f'    n{i}={a.n}', COL_D)
        line = _pad(line + f'd{i}={_fmt(a.d)}', COL_O)
        line = _pad(line + f'o{i}={_fmt(a.o)}', COL_LABEL)
        if a.label is not None:
            line += f'label{i}="{a.label}" '
        if a.unit is not None:
            line += f'unit{i}="{a.unit}" '
        print(line.rstrip() + ' ')
    print(f'\t{elements} elements {elements * esize} bytes '
          f'({_stored_bytes(path)} stored)')


def report_json(path):
    f = zarr_store.open(path)
    arr = f.array
    out = {
        'file': str(path),
        'store': 'zarr',
        'dtype': f.dtype.name,
        'esize': f.dtype.itemsize,
        'axes': [{'n': a.n, 'd': _fmt(a.d), 'o': _fmt(a.o),
                  'label': a.label, 'unit': a.unit} for a in f.axes],
        'chunks': list(reversed(arr.chunks)),
        'stored_bytes': _stored_bytes(path),
        'keys': f.header,
        'history': f.history,
    }
    print(json.dumps(out))


def main(argv):
    as_json = False
    paths = []
    for tok in argv:
        if tok in ('json=y', '--json'):
            as_json = True
        elif tok in ('json=n',):
            as_json = False
        else:
            paths.append(tok)
    rc = 0
    for path in paths:
        try:
            (report_json if as_json else report)(path)
        except RsfError as exc:
            print(f'in: {exc}', file=sys.stderr)
            rc = 1
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
