#!/usr/bin/env python3
# write the mat5 fixture: a file scipy saved, run by hand.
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
write the mat5 fixture: a file scipy saved, run by hand.

The file holds the variables of fixture_def.py; MANIFEST.json records
the scipy that wrote it and its sha256.

Run by hand, never by ci, in an environment that has scipy
(BSD-3-Clause); gabbro.io.mat5 does not use it, and was written from
the format's published description (docs/specs/mat5-v1.md). The
suite's own writer and the reader could share one misreading of that
description; this file is the check against another writer.
Regenerate only to add a case, then rerun tests/io/test_mat5.py:

    python3 tests/io/mat5/make_fixtures.py [--out DIR]

saved.mat is level 5, each variable deflated, as MATLAB's save writes
by default. MATLAB did not write it.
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

import numpy as np                                            # noqa: E402
import scipy                                                  # noqa: E402
from scipy.io import savemat                                  # noqa: E402

import check_no_m8r as gate                                   # noqa: E402
import fixture_def as fdef                                    # noqa: E402


def flagged(path):
    '''the names the no-m8r gate would flag in a file's bytes read as
    text, as the gate reads every tracked file.'''
    text = path.read_text(errors='ignore')
    return [m.group(0) for line in text.splitlines()
            for m in gate.regex.finditer(line)
            if m.group(0) not in gate.allow_identifiers]


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--out', default=str(HERE), help='directory to write to')
    args = ap.parse_args()
    out  = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    var  = fdef.variables()
    var['rows'] = np.array(var['rows'])
    path = out / 'saved.mat'
    savemat(path, var, format='5', do_compression=True)
    hits = flagged(path)
    if hits:
        sys.exit(f'make_fixtures: the bytes of {path.name}, read as text, '
                 f'spell {hits}, which scripts/check_no_m8r.py flags; '
                 f'change the data a little in fixture_def.py and run '
                 f'again')
    man = {
        'generator': 'tests/io/mat5/make_fixtures.py',
        'generated': time.strftime('%Y-%m-%d %H:%M %Z'),
        'scipy':     scipy.__version__,
        'numpy':     np.__version__,
        'contents':  'tests/io/mat5/fixture_def.py',
        'sha256':    {path.name: hashlib.sha256(path.read_bytes()).hexdigest()},
    }
    (out / 'MANIFEST.json').write_text(json.dumps(man, indent=2) + '\n')
    print(f'wrote {path.name}: {path.stat().st_size} bytes, sha256 '
          f'{man["sha256"][path.name]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
