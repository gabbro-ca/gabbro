# F4: rsf -> segy with hdr=none rounds o1 to whole milliseconds for delrt and never uses tscal; o1=0.0004 s becomes delrt=0, silently.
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
F4: rsf -> segy with hdr=none rounds o1 to whole milliseconds for
delrt and never uses tscal; o1=0.0004 s becomes delrt=0, silently.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf, segy
work = tempfile.mkdtemp(prefix='f04-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
with rsf.create(os.path.join(work, 'a.rsf'), axes=[rsf.Axis(8, 0.002, 0.0004), rsf.Axis(3)], pack=True) as w:
    w.array[:] = 1.0
p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=rsf', 'to=segy', 'hdr=none',
                    os.path.join(work, 'a.rsf'), os.path.join(work, 'a.sgy')],
                   capture_output=True, text=True, env=env, timeout=60)
if p.returncode != 0:
    print('refused (correct):', p.stderr.strip()[:100]); sys.exit(0)
h     = segy.open(os.path.join(work, 'a.sgy')).headers[0]
delrt = int(h[segy.TRACE_NAMES['delrt'] - 1]); tscal = int(h[segy.TRACE_NAMES['tscal'] - 1])
back  = delrt * (1.0 if tscal == 0 else (tscal if tscal > 0 else -1.0 / tscal)) * 1e-3
print(f'o1=0.0004 -> delrt={delrt} tscal={tscal} -> o1 reads back as {back}; stderr {p.stderr.strip()!r}')
sys.exit(1 if abs(back - 0.0004) > 1e-9 and not p.stderr.strip() else 0)
