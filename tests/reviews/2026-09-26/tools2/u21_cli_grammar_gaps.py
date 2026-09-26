# !/usr/bin/env python3 U21: two silences in the shared grammar.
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
## U21: two silences in the shared grammar. a third positional is
## never read and never refused (gbcli_output takes pos 1 and nothing
## looks at pos 2, src/cli/gbcli.c:494-500), so `gbmask min=0 in out
## typo.rsf` exits 0 as if the typo were not there; and a parameter
## given twice binds the last value with no word (gb_dict_set
## replaces, src/libgb/dict.c:268-273; docs/specs/gabbro-tool-1.md
## says nothing). exit 0 when both are refused, 1 otherwise.
##   u21_cli_grammar_gaps.py --build <dir>
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u21-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    subprocess.run(['bash', '-c', 'gbspike n1=5 pack=y > s.rsf'], cwd=work, env=env, capture_output=True)
    bad = []
    p = subprocess.run(['gbmask', 'min=0', 's.rsf', 'o.rsf', 'never_read.rsf', 'pack=y'],
                       cwd=work, env=env, capture_output=True, text=True)
    print(f'gbmask min=0 s.rsf o.rsf never_read.rsf: rc={p.returncode} {p.stderr.strip()[:60]}')
    if p.returncode == 0:
        bad.append('third positional ignored')
    q = subprocess.run(['bash', '-c', 'gbwindow n1=2 n1=3 s.rsf | gbin; echo rc=${PIPESTATUS[0]}'],
                       cwd=work, env=env, capture_output=True, text=True)
    rc = int(q.stdout.strip().split('rc=')[-1])
    n1 = [t for t in q.stdout.split() if t.startswith('n1=')]
    print(f'gbwindow n1=2 n1=3: rc={rc} output {n1[0] if n1 else "(none)"} {q.stderr.strip()[:60]}')
    if rc == 0:
        bad.append('duplicate parameter, last wins silently')
    print('defect present: ' + '; '.join(bad) if bad else 'both are refused')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
