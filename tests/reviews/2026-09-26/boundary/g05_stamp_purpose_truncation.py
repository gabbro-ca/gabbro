# G5: stamp_headers.py derives a headerless file's purpose line with first_sentence, which cuts at the first ".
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
G5: stamp_headers.py derives a headerless file's purpose line with
first_sentence, which cuts at the first ". ", so a docstring reading
"the gate, PLAN.md sect. 7.5.3." is stamped as "the gate, PLAN.md
sect." exit 1 while the stamped purpose is truncated. (runs copies of
the scripts inside a scratch git repository.)
'''
import argparse, os, shutil, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='g05-')
for d in ('scripts', 'meta', 'src'):
    os.makedirs(os.path.join(work, d))
for s in ('stamp_headers.py', 'gbheader.py'):
    shutil.copy(os.path.join(a.root, 'scripts', s), os.path.join(work, 'scripts'))
shutil.copy(os.path.join(a.root, 'meta/project.toml'), os.path.join(work, 'meta'))
subprocess.run(['git', 'init', '-q', work], check=True)
target = os.path.join(work, 'src', 'fresh.py')
open(target, 'w').write("'''the coverage gate, PLAN.md sect. 7.5.3.\n\nmore prose.\n'''\nx = 1\n")
p = subprocess.run(['python3', os.path.join(work, 'scripts/stamp_headers.py'), target], capture_output=True, text=True, timeout=60)
first = open(target).readline().strip()
print(f'stamped purpose line: {first!r}')
sys.exit(1 if first.endswith('sect.') else 0)
