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
C1: the ci steps that prove the flow suites can fail must not accept
a run that merely crashed. each mutant step is taken from ci.yml's
flow job as written and run twice: with the engine name misspelled,
which must turn the step red, and with the real mutant, which must
leave it green. exit 0 when every step does both, 1 otherwise.
  c01_mutant_step_any_failure.py [--root <dir>]
'''
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


def run_step(root, script, engine, work):
    s = re.sub(r'--engine mutant-(never|always)', f'--engine {engine}', script)
    s = s.replace('/tmp/', f'{work}/')
    return subprocess.run(['bash', '-e', '-c', s], cwd=root, capture_output=True,
                           text=True, timeout=900)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
    root  = Path(ap.parse_args().root)
    wf    = yaml.safe_load((root / '.github' / 'workflows' / 'ci.yml').read_text())
    steps = [st for st in wf['jobs']['flow']['steps']
             if 'mutant-' in st.get('run', '')]
    bad = []
    for st in steps:
        work = tempfile.mkdtemp(prefix='c01-')
        typo = run_step(root, st['run'], 'mutant-nevr', work)
        real = run_step(root, st['run'], re.search(r'mutant-(never|always)', st['run']).group(0),
                        tempfile.mkdtemp(prefix='c01-'))
        ok = typo.returncode != 0 and real.returncode == 0
        print(f'{st["name"][:62]:<62} typo rc={typo.returncode} real rc={real.returncode}'
              f' {"ok" if ok else "DEFECT"}')
        if not ok:
            bad.append(st['name'])
    if len(steps) < 3:
        print(f'only {len(steps)} mutant steps found in ci.yml; expected 3')
        return 1
    print('every mutant step turns red on a crashed run and green on a rejection'
          if not bad else f'defect present in {len(bad)} step(s)')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
