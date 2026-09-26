# G3: check_third_party.py's "NOTICE names the upstream" test is a case-folded substring test (`name.lower() not in notice_text.lower()`), so a NOTICE that never mentions the upstream passes when its name is inside another word.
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
G3: check_third_party.py's "NOTICE names the upstream" test is a
case-folded substring test (`name.lower() not in notice_text.lower()`),
so a NOTICE that never mentions the upstream passes when its name is
inside another word. exit 1 while a tree named "vend" passes against a
NOTICE reading "prevendor".
'''
import argparse, hashlib, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='g03-')
tp = os.path.join(work, 'third_party', 'vend'); os.makedirs(tp)
open(os.path.join(tp, 'v.c'), 'w').write('int v(void) { return 0; }\n')
open(os.path.join(tp, 'LICENSE'), 'w').write('MIT\n')
def h(n): return hashlib.sha256(open(os.path.join(tp, n), 'rb').read()).hexdigest()
open(os.path.join(tp, 'MANIFEST.toml'), 'w').write(
    '[upstream]\nname = "vend"\nurl = "https://example.invalid"\ncommit = "abc"\nlicense = "MIT"\n'
    'license_file = "LICENSE"\ncopyright = "2020 x"\nfetched = "2026-01-01"\n'
    f'[[file]]\npath = "v.c"\nsha256 = "{h("v.c")}"\n[[file]]\npath = "LICENSE"\nsha256 = "{h("LICENSE")}"\n')
open(os.path.join(work, 'NOTICE'), 'w').write('gabbro\nprevendor material only\n')
p = subprocess.run(['python3', os.path.join(a.root, 'scripts/check_third_party.py'), '--root', work],
                   capture_output=True, text=True, timeout=30)
print(f'NOTICE "prevendor" for upstream "vend": gate rc={p.returncode} ({(p.stdout + p.stderr).strip().splitlines()[-1][:80]})')
sys.exit(1 if p.returncode == 0 else 0)
