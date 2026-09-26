# F18: a link named <prefix><name> where name is not a tool (a stale link from a removed tool) silently becomes the launcher: `gbfoo n1=5` says "no tool named 'n1=5'" (main.c argv[0] dispatch falls through to the verb dispatch).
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
F18: a link named <prefix><name> where name is not a tool (a stale
link from a removed tool) silently becomes the launcher: `gbfoo n1=5`
says "no tool named 'n1=5'" (main.c argv[0] dispatch falls through to
the verb dispatch). exit 1 while the stale name is not itself named.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
work  = tempfile.mkdtemp(prefix='f18-')
link  = os.path.join(work, 'gbnosuchtool')
os.symlink(os.path.join(build, 'gb'), link)
p = subprocess.run([link, 'n1=5'], capture_output=True, text=True, env={'PATH': '/usr/bin:/bin'}, timeout=10)
print(f'gbnosuchtool n1=5: rc={p.returncode} stderr={p.stderr.strip()[:80]!r}')
sys.exit(0 if 'nosuchtool' in p.stderr else 1)
