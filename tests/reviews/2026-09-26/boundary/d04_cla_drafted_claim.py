# F33: CONTRIBUTING.md:87-88 says the CLA text "will live in CLA/ICLA.md and CLA/CCLA.md once drafted" and README.md:106-108 that a CLA "will follow"; both drafts exist (CLA/README.md: "DRAFT.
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
F33: CONTRIBUTING.md:87-88 says the CLA text "will live in CLA/ICLA.md
and CLA/CCLA.md once drafted" and README.md:106-108 that a CLA "will
follow"; both drafts exist (CLA/README.md: "DRAFT. Not yet in force").
exit 1 while the files exist and the sentences still say "once drafted".
'''
import argparse, os, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
have  = all(os.path.exists(os.path.join(a.root, 'CLA', f)) for f in ('ICLA.md', 'CCLA.md'))
stale = 'once drafted' in open(os.path.join(a.root, 'CONTRIBUTING.md')).read()
print(f'CLA/ICLA.md and CLA/CCLA.md exist: {have}; CONTRIBUTING.md still says "once drafted": {stale}')
sys.exit(1 if have and stale else 0)
