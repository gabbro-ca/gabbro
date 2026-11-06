#!/usr/bin/env python3
# write the dascore fixtures: rsf files DASCore's writer made, run by hand.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
write the dascore fixtures: rsf files DASCore's writer made from the
patch of patch_def.py, plus MANIFEST.json recording the DASCore that
wrote them and every file's sha256.

Run by hand, never by ci, in an environment that has DASCore (MIT);
gabbro does not depend on it (the maintainer's ruling of 2026-11-05,
docs/design/ecosystem-interop.md). Regenerate after DASCore's RSF
writer changes, then rerun tests/io/test_interchange.py:

    python3 tests/io/dascore/make_fixtures.py [--out DIR] [--split]

--split adds a header with its binary beside it. DASCore's writer
names that binary by its absolute path (dev 9ccc7b2e), so the pair is a
scratch check against --out DIR and is not committed.
'''
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import dascore as dc                                          # noqa: E402
import numpy as np                                            # noqa: E402

import patch_def as pdef                                      # noqa: E402

SEPARATOR = b'\x0c\x0c\x04'


def build_patch():
    '''the fixture patch as DASCore holds it.'''
    coords = {'distance': pdef.distance(), 'time': pdef.time()}
    patch  = dc.Patch(data=pdef.data(), coords=coords,
                      dims=('distance', 'time'), attrs=dict(pdef.ATTRS))
    ## the writer of dev 5a9c1839 raises on a coordinate without units
    ## (hand-off file, DASCore side item 4), so every axis gets one.
    return patch.set_units(distance='m', time='s')


def dascore_commit():
    '''the commit and dirty flag of an editable DASCore checkout, or
    nulls for an installed wheel.'''
    root = Path(dc.__file__).resolve().parent.parent
    try:
        sha = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                             capture_output=True, text=True, check=True)
        dirty = subprocess.run(['git', '-C', str(root), 'status',
                                '--porcelain'], capture_output=True,
                               text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return sha.stdout.strip(), bool(dirty.stdout.strip())


def framing(path):
    '''how a header names its binary: separate, or inline with or
    without the separator the format requires.'''
    raw = path.read_bytes()
    if b'in="stdin"' not in raw:
        return 'separate'
    return 'inline' if SEPARATOR in raw else 'inline-no-separator'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--out', default=str(HERE), help='fixture directory')
    ap.add_argument('--split', action='store_true',
                    help='also write a header with its binary beside it')
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    patch = build_patch()
    ## relative names, written from inside the directory, so the
    ## headers carry no path of this machine.
    cwd = os.getcwd()
    os.chdir(out)
    try:
        for p in out.glob('*.rsf*'):
            p.unlink()
        patch.io.write('packed.rsf', 'rsf')
        if args.split:
            patch.io.write('split.rsf', 'rsf', data_path='split_data.rsf')
    finally:
        os.chdir(cwd)

    sha, dirty = dascore_commit()
    files = sorted(p.name for p in out.glob('*.rsf*'))
    manifest = {
        'generator':  'tests/io/dascore/make_fixtures.py',
        'generated':  time.strftime('%Y-%m-%d %H:%M %Z'),
        'dascore':    {'version': dc.__version__, 'commit': sha,
                       'dirty': dirty},
        'numpy':      np.__version__,
        'patch':      'tests/io/dascore/patch_def.py',
        'framing':    {f: framing(out / f) for f in files
                       if not f.endswith('@')},
        'sha256':     {f: hashlib.sha256((out / f).read_bytes()).hexdigest()
                       for f in files},
    }
    (out / 'MANIFEST.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
