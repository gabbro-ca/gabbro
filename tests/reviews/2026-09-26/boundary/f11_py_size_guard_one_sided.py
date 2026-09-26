# F11: rsf.py refuses only a binary shorter than declared (rsf.py:269, `have < want`); libgb refuses any size mismatch (file.c binary_bytes_guard, `have != want`).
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
# Provenance: original work.
'''
F11: rsf.py refuses only a binary shorter than declared (rsf.py:269,
`have < want`); libgb refuses any size mismatch (file.c
binary_bytes_guard, `have != want`). a packed file whose header
declares 3x1 over a 24-byte binary reads in python and is refused by
gbattr. exit 1 while the two disagree.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf
work = tempfile.mkdtemp(prefix='f11-')
path = os.path.join(work, 'h.rsf')
open(path, 'wb').write(b'n1=3\nn2=1\nesize=4\ndata_format="native_float"\n\n\x0c\x0c\x04'
                       + np.arange(1, 7, dtype='<f4').tobytes())
try:
    py = f'reads {np.asarray(rsf.open(path).array).ravel().tolist()}'
except Exception as exc:
    py = f'refuses ({type(exc).__name__})'
p = subprocess.run([os.path.join(build, 'gbattr'), 'want=mean', path], capture_output=True, text=True,
                   env={'PATH': '/usr/bin:/bin'}, timeout=10)
c = 'reads' if p.returncode == 0 else f'refuses ({p.stderr.strip()[:60]})'
print(f'header declares 12 bytes over a 24-byte binary: python {py}; C {c}')
sys.exit(1 if py.startswith('reads') != c.startswith('reads') else 0)
