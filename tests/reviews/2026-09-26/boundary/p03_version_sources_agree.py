# P3: the version is stated in three unrelated places (CMakeLists.txt project VERSION, src/cli/gbcli.h GB_VERSION, python/gabbro/__init__.py __version__, which pyproject.toml reads as its dynamic version) and nothing checks they agree; all read 0.0.0 today by coincidence.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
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
P3: the version is stated in three unrelated places (CMakeLists.txt
project VERSION, src/cli/gbcli.h GB_VERSION, python/gabbro/__init__.py
__version__, which pyproject.toml reads as its dynamic version)
and nothing checks they agree; all read 0.0.0 today by coincidence.
exit 1 when any two differ.
'''
import argparse, os, re, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
def grab(rel, pat):
    m = re.search(pat, open(os.path.join(a.root, rel)).read(), re.M)
    return m.group(1) if m else None
v = {'CMakeLists.txt': grab('CMakeLists.txt', r'project\([^)]*VERSION\s+([0-9.]+)'),
     'src/cli/gbcli.h': grab('src/cli/gbcli.h', r'#define GB_VERSION "([^"]+)"'),
     'python/gabbro/__init__.py': grab('python/gabbro/__init__.py', r"^__version__\s*=\s*'([^']+)'")}
print(' '.join(f'{k}={val}' for k, val in v.items()))
sys.exit(0 if len(set(v.values())) == 1 and None not in v.values() else 1)
