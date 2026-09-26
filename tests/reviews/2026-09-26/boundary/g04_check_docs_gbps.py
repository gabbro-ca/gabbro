# G4: check_docs.py's hardcoded-prefix regex ((?<![A-Za-z{}])gb[a-z]+) flags ordinary words that start with the prefix ("gbps", "gbit") in a tool description.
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
G4: check_docs.py's hardcoded-prefix regex ((?<![A-Za-z{}])gb[a-z]+)
flags ordinary words that start with the prefix ("gbps", "gbit") in a
tool description. exit 1 while a description saying "gbps" fails the
gate. (runs a copy of the script over a scratch tree.)
'''
import argparse, os, shutil, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='g04-')
for d in ('scripts', 'meta', 'tools/probe'):
    os.makedirs(os.path.join(work, d))
shutil.copy(os.path.join(a.root, 'scripts/check_docs.py'), os.path.join(work, 'scripts'))
shutil.copy(os.path.join(a.root, 'meta/project.toml'), os.path.join(work, 'meta'))
open(os.path.join(work, 'tools/probe/tool.toml'), 'w').write(
    'name = "probe"\nsummary = "a probe."\ndescription = "throughput in gbps.\\n"\nusage = ["{gb}probe in.rsf"]\n'
    '[[input]]\nname = "in.rsf"\ncount = "one"\nformat = "any"\ndoc = "the input, any format."\n'
    '[[example]]\ntitle = "a probe"\ncmd = "{gb}probe in.rsf"\nexpect = "a probe line of output"\n')
p = subprocess.run(['python3', os.path.join(work, 'scripts/check_docs.py')], capture_output=True, text=True, timeout=30)
print(f'description "throughput in gbps": check_docs rc={p.returncode} ({(p.stdout + p.stderr).strip()[:110]})')
sys.exit(1 if p.returncode != 0 else 0)
