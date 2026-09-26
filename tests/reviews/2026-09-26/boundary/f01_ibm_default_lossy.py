# F1: rsf -> segy defaults to format 1 (IBM) for float data and rounds fresh float32 values silently; segy-v1.md's table calls code 1 "exact both ways".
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
F1: rsf -> segy defaults to format 1 (IBM) for float data and rounds
fresh float32 values silently; segy-v1.md's table calls code 1 "exact
both ways". exit 1 while the default write changes any sample.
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
from gabbro.io import rsf, segy
work = tempfile.mkdtemp(prefix='f01-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
rng  = np.random.default_rng(1)
vals = (rng.standard_normal(4000) * 1e-3).astype('f4').reshape(4, 1000)
with rsf.create(os.path.join(work, 'a.rsf'), axes=[rsf.Axis(1000, 0.002, 0.0), rsf.Axis(4)], pack=True) as w:
    w.array[:] = vals
p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=rsf', 'to=segy', 'hdr=none',
                    os.path.join(work, 'a.rsf'), os.path.join(work, 'a.sgy')],
                   capture_output=True, text=True, env=env, timeout=60)
if p.returncode != 0:
    print('convert failed:', p.stderr.strip()[:120]); sys.exit(1)
g       = segy.open(os.path.join(work, 'a.sgy'))
changed = int((g.data != vals).sum())
warned  = 'round' in p.stderr.lower() or 'ibm' in p.stderr.lower()
print(f'default write is format {g.format}; {changed} of {vals.size} float32 samples changed; '
      f'stderr said so: {warned}')
sys.exit(0 if changed == 0 or warned else 1)
