# F12: a NUL byte inside a header value: libgb's dict copies values with strlen (dict.c dup_str) so n1=3<NUL>9 reads as 3; rsf.py keeps the byte and raises a bare ValueError.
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
F12: a NUL byte inside a header value: libgb's dict copies values with
strlen (dict.c dup_str) so n1=3<NUL>9 reads as 3; rsf.py keeps the
byte and raises a bare ValueError. exit 1 while they disagree.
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
work = tempfile.mkdtemp(prefix='f12-')
path = os.path.join(work, 'h.rsf')
open(path, 'wb').write(b'n1=3\x009\nn2=2\nesize=4\ndata_format="native_float"\n\n\x0c\x0c\x04'
                       + np.arange(1, 7, dtype='<f4').tobytes())
try:
    py = f'n1={rsf.open(path).rsf_shape[0]}'
except Exception as exc:
    py = f'{type(exc).__name__}: {exc!s:.40}'
p = subprocess.run([os.path.join(build, 'gbin', ), '--json', path], capture_output=True, text=True,
                   env={'PATH': '/usr/bin:/bin'}, timeout=10)
c = f'n1={json.loads(p.stdout)["axes"][0]["n"]}' if p.returncode == 0 else f'refuses ({p.stderr.strip()[:50]})'
print(f'n1=3<NUL>9: C says {c}; python says {py}')
sys.exit(1 if (c == 'n1=3') != (py == 'n1=3') else 0)
