# F14: libgb stops reading a header at GB_HDR_MAX (1 MiB, hdr.h) and then reports "header has no in= key" or "declares no axes"; rsf.py has no cap (HEADER_MAX at rsf.py:67 is never used) and reads the file.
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
F14: libgb stops reading a header at GB_HDR_MAX (1 MiB, hdr.h) and then
reports "header has no in= key" or "declares no axes"; rsf.py has no
cap (HEADER_MAX at rsf.py:67 is never used) and reads the file. exit 1
while the two disagree or the C message does not name the limit.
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
work = tempfile.mkdtemp(prefix='f14-')
path = os.path.join(work, 'h.rsf')
line = b'# ' + b'x' * 61 + b'\n'
prose = line * ((1 << 20) // len(line) + 2)
open(path, 'wb').write(b'n1=3\nn2=2\nesize=4\ndata_format="native_float"\n' + prose + b'\n\x0c\x0c\x04'
                       + np.arange(1, 7, dtype='<f4').tobytes())
try:
    py = f'reads {rsf.open(path).rsf_shape}'
except Exception as exc:
    py = f'refuses ({type(exc).__name__}: {exc!s:.50})'
p = subprocess.run([os.path.join(build, 'gbin'), path], capture_output=True, text=True,
                   env={'PATH': '/usr/bin:/bin'}, timeout=20)
c = 'reads' if p.returncode == 0 else f'refuses ({p.stderr.strip()[:60]})'
print(f'{len(prose) // 1024} KiB header: C {c}; python {py}')
named = 'MiB' in p.stderr or 'limit' in p.stderr or 'too long' in p.stderr or 'large' in p.stderr
sys.exit(1 if (py.startswith('reads') != c.startswith('reads')) or (p.returncode != 0 and not named) else 0)
