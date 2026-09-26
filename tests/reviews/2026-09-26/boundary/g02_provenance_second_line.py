# G2: check_provenance.py takes the first provenance line it finds (prov_re.search) and never looks further, so a file carrying a conforming line followed by a second one that says copied from a gpl program passes the gate.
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
G2: check_provenance.py takes the first provenance line it finds
(prov_re.search) and never looks further, so a file carrying a
conforming line followed by a second one that says copied from a
gpl program passes the gate. exit 1 while the gate accepts it.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='g02-')
os.makedirs(os.path.join(work, 'src'))
open(os.path.join(work, 'src', 'x.py'), 'w').write(
    '# x.\n#\n# SPDX-License-Identifier: Apache-2.0\n# SPDX-FileCopyrightText: 2026 The gabbro authors\n'
    '# Provenance: original work.\n# Provenance: copied from a gpl program\n')
p = subprocess.run(['python3', os.path.join(a.root, 'scripts/check_provenance.py'), '--root', work],
                   capture_output=True, text=True, timeout=30)
print(f'second Provenance line "copied from a gpl program": gate rc={p.returncode} ({(p.stdout + p.stderr).strip().splitlines()[-1][:70]})')
sys.exit(1 if p.returncode == 0 else 0)
