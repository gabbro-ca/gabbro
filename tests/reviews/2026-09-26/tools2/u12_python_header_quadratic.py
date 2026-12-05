# U12: the python header tokenizer (python/gabbro/io/rsf.py:80-86, _TOKEN) retries the key pattern at every character of a prose line and backtracks over \S+, so one long line costs O(length^2): a 20 KB history line takes seconds, a 1 MB header ten seconds, where the C reader takes none.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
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

the time of a line is the least of RUNS reads, and a line of 20000
characters read in under FLOOR is not the defect whatever the ratio
(issue #296): the reader as it was took 1.9 s there and the reader as
it is takes 0.05 ms, so one read held up on a loaded machine gave a
ratio over 3 between two times of a few hundredths of a millisecond.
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
RUNS         = 7        # reads of one file; the least of them is its time
BUDGET       = 1.0      # [s] no further read of a file once its reads took this
FLOOR        = 0.01     # [s] the longest line read in less is not the defect


def least(read, path):
    '''
    The least wall time of one read of a file.

    Args:
        read    (callable): the reader, called with the path
        path    (str): the file to read

    Returns:
        float: the least time of up to RUNS reads, in seconds; the
        reads stop once they have taken BUDGET together.
    '''
    best, spent = float('inf'), 0.0
    for _ in range(RUNS):
        t  = time.perf_counter()
        read(path)
        dt = time.perf_counter() - t
        best, spent = min(best, dt), spent + dt
        if spent > BUDGET:
            break
    return best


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
        dt = least(rsf.open, path)
        t  = time.perf_counter()
        subprocess.run([str(root / 'build-make/gbattr'), path], capture_output=True)
        dc = time.perf_counter() - t
        times.append(dt)
        print(f'one prose line of {L:6d} chars: python rsf.open {1e3 * dt:9.3f} ms '
              f'(the least of its reads), C gbattr {1e3 * dc:.1f} ms')
    ratio = times[-1] / max(times[-2], 1e-9)
    bad   = ratio > 3.0 and times[-1] > FLOOR
    print(f'doubling the line multiplies the python time by {ratio:.1f}, and the longest line '
          f'takes {1e3 * times[-1]:.3f} ms: '
          + ('quadratic, defect present' if bad else 'linear enough'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
