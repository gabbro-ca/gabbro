# F5: rsf -> segy accepts d1 <= 0, writes a rev 2 file with xhdt <= 0 and a message about "the two-byte microsecond field", and its own reader then refuses the file.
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
F5: rsf -> segy accepts d1 <= 0, writes a rev 2 file with xhdt <= 0
and a message about "the two-byte microsecond field", and its own
reader then refuses the file. exit 1 while the write succeeds.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf
work = tempfile.mkdtemp(prefix='f05-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
bad  = 0
for d1 in (0.0, -0.002):
    src = os.path.join(work, f'd{d1}.rsf'); dst = src + '.sgy'
    with rsf.create(src, axes=[rsf.Axis(8, d1, 0.0), rsf.Axis(3)], pack=True) as w:
        w.array[:] = 1.0
    p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=rsf', 'to=segy', 'hdr=none', src, dst],
                       capture_output=True, text=True, env=env, timeout=60)
    q = subprocess.run([os.path.join(build, 'gbconvert'), 'from=segy', 'to=rsf', 'hdr=none', dst, dst + '.rsf'],
                       capture_output=True, text=True, env=env, timeout=60) if p.returncode == 0 else None
    print(f'd1={d1}: write rc={p.returncode} ({p.stderr.strip()[:60]}); '
          f'read back rc={q.returncode if q else "n/a"} ({q.stderr.strip()[:60] if q else ""})')
    bad += p.returncode == 0 and (q is None or q.returncode != 0)
sys.exit(1 if bad else 0)
