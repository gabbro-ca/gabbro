# P3: the version is stated in three unrelated places (CMakeLists.txt project VERSION, src/cli/gbcli.h GB_VERSION, python/gabbro/__init__.py __version__, which pyproject.toml reads as its dynamic version) and nothing checks they agree; all read 0.0.0 today by coincidence.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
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
     ## the source moved to the public gb/version.h on 2026-11-09
     ## (docs/versioning.md sect. 1); the property held is the same.
     'src/libgb/include/gb/version.h': grab('src/libgb/include/gb/version.h', r'#define GB_VERSION\s+"([^"]+)"'),
     'python/gabbro/__init__.py': grab('python/gabbro/__init__.py', r"^__version__\s*=\s*'([^']+)'")}
print(' '.join(f'{k}={val}' for k, val in v.items()))
## between releases the string ends in .devN, which cmake cannot take,
## so cmake's copy is the string without it (docs/versioning.md sect.
## 1, ruled 2026-12-15); the property held is the same.
src = v['src/libgb/include/gb/version.h'] or ''
if v['CMakeLists.txt'] == re.sub(r'\.dev\d+$', '', src):
    v['CMakeLists.txt'] = src
sys.exit(0 if len(set(v.values())) == 1 and None not in v.values() else 1)
