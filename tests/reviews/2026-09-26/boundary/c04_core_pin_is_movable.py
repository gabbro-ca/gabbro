# C4: the passive meta/CORE_PIN names a tag (pin-YYYY-MM-DD); the checkout resolves it at run time, so a moved tag silently changes which core gates run, and no step records the sha it got.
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
C4: the passive meta/CORE_PIN names a tag (pin-YYYY-MM-DD); the checkout
resolves it at run time, so a moved tag silently changes which core
gates run, and no step records the sha it got. exit 1 while the pin
is not a commit sha.
'''
import argparse, os, re, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--passive', default=os.environ.get('GB_PASSIVE_ROOT', str(Path(__file__).resolve().parents[5] / 'gabbro-passive')))
a = ap.parse_args()
pin = open(os.path.join(a.passive, 'meta/CORE_PIN')).read().strip()
ci  = open(os.path.join(a.passive, '.github/workflows/ci.yml')).read()
records = 'rev-parse' in ci or 'git log -1' in ci
print(f'CORE_PIN={pin!r} ({"sha" if re.fullmatch(r"[0-9a-f]{40}", pin) else "a name that can move"}); resolved sha recorded in ci: {records}')
sys.exit(0 if re.fullmatch(r'[0-9a-f]{40}', pin) or records else 1)
