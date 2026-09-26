# D1: getting-started.md:25-28 says `cmake --install build --prefix ...` "places gb and the links in $PREFIX/bin"; CMakeLists.txt installs only gb, and `gb run` from that prefix cannot resolve any tool.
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
D1: getting-started.md:25-28 says `cmake --install build --prefix ...`
"places gb and the links in $PREFIX/bin"; CMakeLists.txt installs only
gb, and `gb run` from that prefix cannot resolve any tool. exit 1 while
the cmake prefix holds no tool links. (configures and builds with
cmake in a temporary directory: two to three minutes.)
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='d01-')
bld, pre = os.path.join(work, 'b'), os.path.join(work, 'p')
for cmd in (['cmake', '-S', a.root, '-B', bld], ['cmake', '--build', bld, '-j4'], ['cmake', '--install', bld, '--prefix', pre]):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        print('cmake step failed:', r.stderr.strip()[-200:]); sys.exit(2)
names = sorted(os.listdir(os.path.join(pre, 'bin')))
links = [n for n in names if n != 'gb']
print(f'cmake --install bin/ holds {len(names)} entries ({", ".join(names[:4])}{", ..." if len(names) > 4 else ""}); tool links: {len(links)}')
sys.exit(1 if not links else 0)
