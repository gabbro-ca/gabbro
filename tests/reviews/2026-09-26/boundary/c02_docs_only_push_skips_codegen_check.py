# C2: ci.yml:32-34 paths-ignore docs/** and *.md, but docs/tools/*.md is generated and `codegen.py --check` refuses a hand edit to it; a push that edits only a manual skips ci and lands the drift green.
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
C2: ci.yml:32-34 paths-ignore docs/** and *.md, but docs/tools/*.md is
generated and `codegen.py --check` refuses a hand edit to it; a push
that edits only a manual skips ci and lands the drift green. exit 1
while codegen --check refuses such an edit (that is, while the ignore
rule hides a failing gate).
'''
import argparse, os, re, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='c02-')
subprocess.run(['git', 'clone', '-q', a.root, work], check=True, timeout=120)
with open(os.path.join(work, 'docs/tools/window.md'), 'a') as fh:
    fh.write('\nhand edit\n')
p = subprocess.run(['python3', 'scripts/codegen.py', '--check'], cwd=work, capture_output=True, text=True, timeout=120)
ci = open(os.path.join(a.root, '.github/workflows/ci.yml')).read()
ignored = bool(re.search(r"paths-ignore:\s*\n\s*- 'docs/\*\*'", ci))
print(f'hand edit to docs/tools/window.md: codegen --check rc={p.returncode} ({p.stdout.strip().splitlines()[0][:60] if p.stdout.strip() else ""}); '
      f'ci paths-ignore docs/**: {ignored}')
sys.exit(1 if p.returncode != 0 and ignored else 0)
