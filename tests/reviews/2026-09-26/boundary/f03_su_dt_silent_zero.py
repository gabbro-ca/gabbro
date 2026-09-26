# F3: rsf -> su with d1 >= 0.032768 s writes dt=0 in every trace header silently (convert.py rsf_to_su, segy._minimal_headers); su -> rsf then refuses "no sample interval".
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
F3: rsf -> su with d1 >= 0.032768 s writes dt=0 in every trace header
silently (convert.py rsf_to_su, segy._minimal_headers); su -> rsf then
refuses "no sample interval". SU's own layout declares dt unsigned.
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
from gabbro.io import rsf, su, segy
work = tempfile.mkdtemp(prefix='f03-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
with rsf.create(os.path.join(work, 'a.rsf'), axes=[rsf.Axis(8, 0.04, 0.0), rsf.Axis(3)], pack=True) as w:
    w.array[:] = 1.0
p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=rsf', 'to=su', 'hdr=none',
                    os.path.join(work, 'a.rsf'), os.path.join(work, 'a.su')],
                   capture_output=True, text=True, env=env, timeout=60)
if p.returncode != 0:
    print('refused (correct):', p.stderr.strip()[:100]); sys.exit(0)
dt = int(su.open(os.path.join(work, 'a.su')).headers[0, segy.TRACE_NAMES['dt'] - 1])
print(f'd1=0.04 s wrote trace dt={dt} with exit 0 and stderr {p.stderr.strip()!r}')
sys.exit(1 if dt == 0 and not p.stderr.strip() else 0)
