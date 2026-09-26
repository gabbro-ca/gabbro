# F34: ADR 0006:97-100 says the parity test against the reference is "@pytest.mark.parity, local-only"; no such marker exists anywhere (the parity check is scripts/parity_in.py).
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
F34: ADR 0006:97-100 says the parity test against the reference is
"@pytest.mark.parity, local-only"; no such marker exists anywhere
(the parity check is scripts/parity_in.py). exit 1 while the ADR
names a marker the tree does not carry.
'''
import argparse, os, subprocess, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
adr = open(os.path.join(a.root, 'docs/adr/0006-rsf-output-compatibility.md')).read()
p = subprocess.run(['grep', '-rl', 'mark.parity', os.path.join(a.root, 'tests'), os.path.join(a.root, 'scripts'),
                    os.path.join(a.root, 'python')], capture_output=True, text=True)
files = p.stdout.split()
print(f'ADR names @pytest.mark.parity: {"pytest.mark.parity" in adr}; files carrying the marker: {files or "none"}')
sys.exit(1 if 'pytest.mark.parity' in adr and not files else 0)
