# F16: an ascii_float file whose body holds fewer tokens than the header declares: gbattr reports statistics over what it got and gbdd writes a short binary under a full-size header, both exit 0 (the binary guard skips ascii by design, file.c binary_bytes_guard); rsf.py refuses.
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
F16: an ascii_float file whose body holds fewer tokens than the header
declares: gbattr reports statistics over what it got and gbdd writes a
short binary under a full-size header, both exit 0 (the binary guard
skips ascii by design, file.c binary_bytes_guard); rsf.py refuses.
a named-file variant of review 4.2. exit 1 while gbdd exits 0.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
work  = tempfile.mkdtemp(prefix='f16-')
path  = os.path.join(work, 'short.rsf')
open(path, 'wb').write(b'n1=3\nn2=2\nesize=4\ndata_format="ascii_float"\n\n\x0c\x0c\x04' + b'1 2 3 4\n')
env = {'PATH': '/usr/bin:/bin', 'GB_DATAPATH': os.path.join(work, 'dp')}
p = subprocess.run([os.path.join(build, 'gbdd'), 'data_format=native_float', 'pack=y', path,
                    os.path.join(work, 'out.rsf')], capture_output=True, text=True, env=env, timeout=10)
q = subprocess.run([os.path.join(build, 'gbattr'), 'want=total', path], capture_output=True, text=True, env=env, timeout=10)
print(f'6 declared, 4 present: gbdd rc={p.returncode} ({p.stderr.strip()[:50]!r}); gbattr rc={q.returncode} total={q.stdout.strip()}')
sys.exit(1 if p.returncode == 0 else 0)
