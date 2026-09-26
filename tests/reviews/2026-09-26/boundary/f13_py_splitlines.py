# F13: rsf.py splits header lines with str.splitlines (rsf.py:128), which also breaks at \r, \x0b, \x0c, \x1c, \x1d, \x1e and \x85; hdr.c splits at \n only.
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
F13: rsf.py splits header lines with str.splitlines (rsf.py:128), which
also breaks at \r, \x0b, \x0c, \x1c, \x1d, \x1e and \x85; hdr.c splits
at \n only. a quoted label carrying any of them reads whole in C and
as '"a' in python. exit 1 while any of the characters disagrees.
'''
import argparse, json, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf
work = tempfile.mkdtemp(prefix='f13-')
bad  = []
for ch in (b'\r', b'\x0b', b'\x0c', b'\x1c', b'\x1d', b'\x1e'):
    path = os.path.join(work, f'h{ch[0]:02x}.rsf')
    open(path, 'wb').write(b'n1=3\nn2=2\nlabel1="a' + ch + b'b"\nesize=4\ndata_format="native_float"\n\n\x0c\x0c\x04'
                           + np.arange(1, 7, dtype='<f4').tobytes())
    py = rsf.open(path).axes[0].label
    p  = subprocess.run([os.path.join(build, 'gbin'), '--json', path], capture_output=True,
                        env={'PATH': '/usr/bin:/bin'}, timeout=10)
    c  = json.loads(p.stdout.decode('utf-8', 'replace'))['axes'][0].get('label')
    if c != py:
        bad.append(f'{ch!r}: C {c!r} py {py!r}')
print('label1="a<ch>b" disagreements: ' + ('; '.join(bad) if bad else 'none'))
sys.exit(1 if bad else 0)
