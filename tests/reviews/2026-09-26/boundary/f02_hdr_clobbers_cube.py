# F2: convert from=segy hdr=X where X is also the output cube: the table overwrites the cube, exit 0.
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
F2: convert from=segy hdr=X where X is also the output cube: the
table overwrites the cube, exit 0. exit 1 while that is accepted.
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
work = tempfile.mkdtemp(prefix='f02-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
segy.write(os.path.join(work, 'a.sgy'), np.ones((3, 8), 'f4'), reel=dict(hdt=2000), fmt=5)
out = os.path.join(work, 'out.rsf')
p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=segy', 'to=rsf', f'hdr={out}',
                    os.path.join(work, 'a.sgy'), out], capture_output=True, text=True, env=env, timeout=60)
if p.returncode != 0:
    print('refused:', p.stderr.strip()[:100]); sys.exit(0)
f = rsf.open(out)
print(f'exit 0; {out} now holds {f.rsf_shape} {f.data_format} (the cube was (8, 3) native_float)')
sys.exit(1 if f.rsf_shape[0] == 92 else 0)
