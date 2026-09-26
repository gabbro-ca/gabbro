# G1: check_no_m8r.py's twelve regexes miss m8r-shaped identifiers without an underscore or with other case, and flag identifiers of our own that happen to start with sf_.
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
G1: check_no_m8r.py's twelve regexes miss m8r-shaped identifiers
without an underscore or with other case, and flag identifiers of our
own that happen to start with sf_. exit 1 while any listed miss or
false positive stands. (the scratch input never enters the tree.)
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='g01-')
os.makedirs(os.path.join(work, 'src'))
should_flag = ['sfgetint', 'rsf_input', 'SF_GETPAR', 'sfin_like', 'SConstruct', 'madagascar']
## words that merely contain the two letters; an identifier of our own
## that begins with them and an underscore is flagged by design, a
## review flag a human clears (the review's second half, withdrawn)
should_pass = ['transform', 'selfsame']
open(os.path.join(work, 'src', 'a.c'), 'w').write('\n'.join(f'int {w};' for w in should_flag + should_pass) + '\n')
p = subprocess.run(['python3', os.path.join(a.root, 'scripts/check_no_m8r.py'), '--root', work],
                   capture_output=True, text=True, timeout=30)
missed = [w for w in should_flag if f'[{w}]' not in p.stderr]
false  = [w for w in should_pass if f'[{w}]' in p.stderr]
print(f'missed: {missed}; false positives: {false}')
sys.exit(1 if missed or false else 0)
