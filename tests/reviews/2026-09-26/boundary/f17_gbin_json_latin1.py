# F17: gbin --json copies a label's bytes into the output unescaped (tools/in/main.c json_str), so a latin-1 label yields a document that is not UTF-8 and no strict JSON parser accepts.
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
F17: gbin --json copies a label's bytes into the output unescaped
(tools/in/main.c json_str), so a latin-1 label yields a document that
is not UTF-8 and no strict JSON parser accepts. exit 1 while
json.loads on the bytes fails.
'''
import argparse, json, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
work  = tempfile.mkdtemp(prefix='f17-')
path  = os.path.join(work, 'h.rsf')
open(path, 'wb').write(b'n1=3\nn2=2\nlabel1="\xc5"\nesize=4\ndata_format="native_float"\n\n\x0c\x0c\x04'
                       + np.arange(1, 7, dtype='<f4').tobytes())
p = subprocess.run([os.path.join(build, 'gbin'), '--json', path], capture_output=True,
                   env={'PATH': '/usr/bin:/bin'}, timeout=10)
try:
    json.loads(p.stdout); ok = True; note = 'parses'
except (UnicodeDecodeError, json.JSONDecodeError) as exc:
    ok = False; note = f'{type(exc).__name__}: {exc!s:.60}'
print(f'label1="\\xc5" (latin-1): gbin --json rc={p.returncode}, output {note}')
sys.exit(0 if ok else 1)
