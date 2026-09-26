# C1: ci.yml:380-398 treats any nonzero exit of the mutant-engine runs as "ok: rejected": a typo in the flag, a wrong cwd, a missing module all pass the step.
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
C1: ci.yml:380-398 treats any nonzero exit of the mutant-engine runs as
"ok: rejected": a typo in the flag, a wrong cwd, a missing module all
pass the step. reproduces the step's shell logic with a misspelled
engine name. exit 1 while the step logic would print ok.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
work = tempfile.mkdtemp(prefix='c01-')
step = ('if python3 -B tests/flow/run_scenarios.py --engine mutant-nevr --workdir "$W" > "$W/log" 2>&1; then '
        'echo "the suite passed an engine that reports everything up to date"; exit 1; fi; echo "ok: rejected."')
p = subprocess.run(['bash', '-c', step], cwd=a.root, capture_output=True, text=True, env=dict(os.environ, W=work), timeout=120)
log = open(os.path.join(work, 'log')).read().strip().splitlines()[-1:] if os.path.exists(os.path.join(work, 'log')) else []
print(f'--engine mutant-nevr (typo): step rc={p.returncode}, prints {p.stdout.strip()!r}; the log says {log}')
sys.exit(1 if p.returncode == 0 else 0)
