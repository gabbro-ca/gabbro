# F6: segy-v1.md (byte order) says "the reader says which order it settled on"; a little-endian file without the rev 2 constant converts with an empty stderr.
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
F6: segy-v1.md (byte order) says "the reader says which order it
settled on"; a little-endian file without the rev 2 constant converts
with an empty stderr. exit 1 while nothing is said.
'''
import argparse, os, struct, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import segy
work = tempfile.mkdtemp(prefix='f06-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
nt, ns = 3, 8
reel = bytearray(400)
for name, val in (('hdt', 2000), ('hns', ns), ('format', 5), ('rmajor', 1)):
    _, first, width, kind = next(r for r in segy.REEL_ROWS if r[0] == name)
    reel[first - 3201:first - 3201 + width] = val.to_bytes(width, 'little')
blocks = b''
for t in range(nt):
    h = bytearray(segy._encode_trace_headers(segy._minimal_headers(1, ns, 2000), 1)[0].tobytes())
    for _, first, width in segy.TRACE_ROWS:
        h[first - 1:first - 1 + width] = h[first - 1:first - 1 + width][::-1]
    blocks += bytes(h) + np.arange(ns, dtype='<f4').tobytes()
path = os.path.join(work, 'le.sgy')
open(path, 'wb').write(segy.encode_text('C 1 little', True) + bytes(reel) + blocks)
p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=segy', 'to=rsf', 'hdr=none', path,
                    os.path.join(work, 'le.rsf')], capture_output=True, text=True, env=env, timeout=60)
said = 'little' in p.stderr.lower() or 'endian' in p.stderr.lower() or 'byte order' in p.stderr.lower()
print(f'little-endian file, no constant: rc={p.returncode}, stderr={p.stderr.strip()!r}, order stated: {said}')
sys.exit(0 if said or p.returncode != 0 else 1)
