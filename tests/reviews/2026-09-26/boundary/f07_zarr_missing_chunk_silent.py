# F7: a zarr store with a chunk file missing converts to rsf with exit 0 and zeros where the chunk was; zarr_store.py never checks nchunks_initialized.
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
F7: a zarr store with a chunk file missing converts to rsf with exit 0
and zeros where the chunk was; zarr_store.py never checks
nchunks_initialized. exit 1 while the loss is silent.
'''
import argparse, glob, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf
work = tempfile.mkdtemp(prefix='f07-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
with rsf.create(os.path.join(work, 'a.rsf'), axes=[rsf.Axis(10, 0.1, 0.0), rsf.Axis(7)], pack=True) as w:
    w.array[:] = np.arange(70, dtype='f4').reshape(7, 10) + 1
gc = os.path.join(build, 'gbconvert')
subprocess.run([gc, 'from=rsf', 'to=zarr', 'chunk=4,3', os.path.join(work, 'a.rsf'), os.path.join(work, 'a.zarr')],
               check=True, env=env, timeout=60, capture_output=True)
chunks = sorted(f for f in glob.glob(os.path.join(work, 'a.zarr', 'c', '**', '*'), recursive=True) if os.path.isfile(f))
os.remove(chunks[len(chunks) // 2])
p = subprocess.run([gc, 'from=zarr', 'to=rsf', 'pack=y', os.path.join(work, 'a.zarr'), os.path.join(work, 'b.rsf')],
                   capture_output=True, text=True, env=env, timeout=60)
if p.returncode != 0:
    print('refused (correct):', p.stderr.strip()[:100]); sys.exit(0)
zeros = int((np.asarray(rsf.open(os.path.join(work, 'b.rsf')).array) == 0).sum())
print(f'one of {len(chunks)} chunk files deleted: convert rc=0, stderr={p.stderr.strip()!r}, {zeros} samples now zero (0 before)')
sys.exit(1 if zeros and not p.stderr.strip() else 0)
