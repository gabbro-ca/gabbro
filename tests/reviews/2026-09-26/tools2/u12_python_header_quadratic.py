# U12: the python header tokenizer (python/gabbro/io/rsf.py:80-86, _TOKEN) retries the key pattern at every character of a prose line and backtracks over \S+, so one long line costs O(length^2): a 20 KB history line takes seconds, a 1 MB header ten seconds, where the C reader takes none.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
U12: the python header tokenizer (python/gabbro/io/rsf.py:80-86,
_TOKEN) retries the key pattern at every character of a prose line
and backtracks over \S+, so one long line costs O(length^2): a 20 KB
history line takes seconds, a 1 MB header ten seconds, where the C
reader takes none. pickdisp, raytomo and wiggle inherit it. exit 0
when doubling a line less than triples the time, 1 otherwise.
  u12_python_header_quadratic.py --root <worktree>
'''
import argparse
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    root = Path(ap.parse_args().root)
    sys.path.insert(0, str(root / 'python'))
    from gabbro.io import rsf
    work = tempfile.mkdtemp(prefix='u12-')
    times = []
    for L in (5000, 10000, 20000):
        text = '# ' + 'x' * L + '\nn1=4\nd1=1\no1=0\nesize=4\ndata_format="native_float"\nin="stdin"\n\n'
        path = f'{work}/long{L}.rsf'
        open(path, 'wb').write(text.encode() + b'\x0c\x0c\x04' + struct.pack('<4f', 1, 2, 3, 4))
        t = time.time()
        rsf.open(path)
        dt = time.time() - t
        t = time.time()
        subprocess.run([str(root / 'build-make/gbattr'), path], capture_output=True)
        dc = time.time() - t
        times.append(dt)
        print(f'one prose line of {L:6d} chars: python rsf.open {dt:6.2f} s, C gbattr {dc:.2f} s')
    ratio = times[-1] / max(times[-2], 1e-9)
    bad = ratio > 3.0
    print(f'doubling the line multiplies the python time by {ratio:.1f}: '
          + ('quadratic, defect present' if bad else 'linear enough'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
