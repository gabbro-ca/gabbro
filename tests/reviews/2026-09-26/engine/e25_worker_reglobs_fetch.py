# !/usr/bin/env python3 E25: a worker re-executes the flow file, so f.fetch's glob is expanded again on the compute node.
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

#!/usr/bin/env python3
## E25: a worker re-executes the flow file, so f.fetch's glob is expanded
## again on the compute node. a raw file that appeared between submit
## and run shifts every f.map index: the worker for element 1 reads a
## different file than the driver planned, and records that under its
## own key. exit 1 when the worker's output is not the planned element.
import json, os, shutil, subprocess, sys
import tempfile
from pathlib import Path
ROOT = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[4])
WORK = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26' / 'e25'
if WORK.exists():
    shutil.rmtree(WORK)
(WORK / 'raw').mkdir(parents=True)
for n in ('b', 'c', 'd'):
    (WORK / 'raw' / f'{n}.txt').write_text(f'shot {n}\n')
(WORK / 'stub').mkdir()
(WORK / 'stub' / 'sbatch').write_text('#!/bin/sh\ndir=$(dirname "$0")\nn=$(cat "$dir/count" 2>/dev/null || echo 100)\n'
                                      'echo $((n + 1)) > "$dir/count"\nfor last; do :; done\ncp "$last" "$dir/script.$n"\necho "$n"\n')
(WORK / 'stub' / 'sbatch').chmod(0o755)
(WORK / 'stub' / 'scancel').write_text('#!/bin/sh\nexit 0\n')
(WORK / 'stub' / 'scancel').chmod(0o755)
(WORK / 'flow.py').write_text('''
from pathlib import Path
from gabbro.flow import Task
def build(f):
    raws = f.fetch('raw/*.txt')
    f.map('out/{i}.txt', raws, pipeline=[('cp', {})], name='cp')
''')
## a cp tool the resolver can find, described minimally
(WORK / 'bin').mkdir()
(WORK / 'bin' / 'gbcp').write_text('#!/bin/sh\nif [ "$1" = "--describe" ]; then echo \'{"name":"cp","version":"1","params":[],"universal":[]}\'; exit 0; fi\nif [ -n "$2" ]; then cat "$1" > "$2"; else cat "$1"; fi\n')
(WORK / 'bin' / 'gbcp').chmod(0o755)
env = {**os.environ, 'PYTHONPATH': f'{ROOT}/python', 'GB_BIN': str(WORK / 'bin'), 'GB_PREFIX': 'gb',
       'PATH': f'{WORK}/stub:{os.environ.get("PATH", "")}'}
def gb(*argv):
    p = subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.cli', *argv], cwd=WORK,
                       capture_output=True, text=True, env=env)
    return (p.stdout + p.stderr).strip().splitlines()
planned = [l for l in gb('plan', '--json') if '"output"' in l or '"task"' in l]
gb('run', '--executor', 'slurm')                      # submitted, jobs not yet run
(WORK / 'raw' / 'a.txt').write_text('shot a\n')       # a new raw file sorts first
## the queued job for element 1 now runs: the worker re-globs
subprocess.run([sys.executable, '-B', '-m', 'gabbro.flow.slurm', '--worker', '--flow', 'flow.py',
                '--workdir', '.gabbro', '--task', 'cp-1'], cwd=WORK, env=env, capture_output=True)
got = (WORK / 'out' / '1.txt').read_text().strip() if (WORK / 'out' / '1.txt').exists() else None
print(f'driver planned cp-1 from raw/c.txt; after raw/a.txt appeared the worker wrote out/1.txt = {got!r}')
sys.exit(1 if got != 'shot c' else 0)
