# F15: rsf.parse_header's token regex backtracks over every prefix of a long word, so a prose line of N word characters costs O(N^2): 40 kB took 16.7 s here.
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
F15: rsf.parse_header's token regex backtracks over every prefix of a
long word, so a prose line of N word characters costs O(N^2): 40 kB
took 16.7 s here. exit 1 while doubling the length quadruples the time.
'''
import argparse, os, sys, time
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io import rsf
def cost(n):
    text = 'n1=3\n' + 'x' * n + '\n'
    t = time.perf_counter(); rsf.parse_header(text); return time.perf_counter() - t
t1, t2 = cost(8000), cost(16000)
print(f'one prose word of 8000 chars: {t1:.3f} s; 16000 chars: {t2:.3f} s; ratio {t2 / max(t1, 1e-9):.1f}')
sys.exit(1 if t2 > 3.0 * t1 and t2 > 0.2 else 0)
