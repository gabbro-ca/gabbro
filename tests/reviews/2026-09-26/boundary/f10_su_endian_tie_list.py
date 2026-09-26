# F10: the SU byte-order tie (review 4.3) beyond ns=2048: every sample count whose byte-swap also lays the file out in whole records for every trace count is misread silently by a little-endian host.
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
F10: the SU byte-order tie (review 4.3) beyond ns=2048: every sample
count whose byte-swap also lays the file out in whole records for
every trace count is misread silently by a little-endian host. prints
the list and checks ns=3840; exit 1 while a big-endian ns=3840 file
reads as ns=15.
'''
import argparse, os, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import su
def swap16(n):
    return ((n & 0xff) << 8) | (n >> 8)
always = []
for ns in range(1, 32768):
    s = swap16(ns)
    if s <= 0 or s == ns:
        continue
    blk, blk_s = 240 + 4 * ns, 240 + 4 * s
    if blk % blk_s == 0:
        always.append((ns, s))
print('big-endian ns misread for every trace count on a little host:',
      ' '.join(f'{ns}->{s}' for ns, s in always))
work = tempfile.mkdtemp(prefix='f10-')
path = os.path.join(work, 'be.su')
su.write(path, np.ones((3, 3840), 'f4'), little=False)
f = su.open(path)
print(f'ns=3840 big-endian, 3 traces, no endian= given: read as little={f.little} ns={f.ns} ntraces={f.ntraces}')
sys.exit(1 if f.ns != 3840 else 0)
