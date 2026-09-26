# !/usr/bin/env python3 U14: docs/phase-5-handoff.md:166-169 says anything a tool prints goes through gb_fmt_double, never %g or %e, and that a tool printing %g is a regression.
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
## U14: docs/phase-5-handoff.md:166-169 says anything a tool prints
## goes through gb_fmt_double, never %g or %e, and that a tool printing
## %g is a regression. eleven of the 34 tools and src/cli/gbutil.c:210
## print %g in 24 messages; wavelet prints freq=1e+07 and 5e+06, and
## offgather prints its derived default doff at six digits (123.457)
## while the header carries the value it binned with
## (d3=123.456787109375), so retyping the printed doff= changes the
## bins. exit 0 when no %g survives, 1 otherwise.
##   u14_exponent_messages.py --build <dir> [--root <worktree>]
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
DEFAULT_ROOT  = str(Path(__file__).resolve().parents[4])
MINE = ['mask', 'math', 'mutter', 'nmo', 'noise', 'offgather', 'pad', 'pickdisp', 'pickpanel',
        'psd', 'put', 'pwd', 'pwsmooth', 'quantile', 'raytomo', 'resamp', 'reverse', 'rotate',
        'scale', 'slant', 'smooth', 'sort', 'spike', 'spray', 'stack', 'stretch', 'taper',
        'threshold', 'transp', 'velan', 'wavelet', 'wiggle', 'window', 'winselect']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    ap.add_argument('--root',  default=DEFAULT_ROOT)
    args  = ap.parse_args()
    root  = Path(args.root)
    work  = tempfile.mkdtemp(prefix='u14-')
    env   = dict(os.environ, PATH=f'{args.build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    hits  = {}
    for tool in MINE:
        src = (root / 'tools' / tool / 'main.c').read_text()
        n   = len(re.findall(r'%[0-9.]*[ge]', src))
        if n:
            hits[tool] = n
    n_cli = len(re.findall(r'%[0-9.]*[ge]', (root / 'src/cli/gbutil.c').read_text()))
    print(f'%g or %e in main.c of {len(hits)} of the 34 tools ({sum(hits.values())} uses): '
          + ' '.join(f'{k}:{v}' for k, v in hits.items()) + f'; src/cli/gbutil.c: {n_cli}')
    p = subprocess.run(['gbwavelet', 'n1=10', 'd1=0.0000001', 'freq=10000000'], cwd=work, env=env,
                       capture_output=True, text=True)
    print('wavelet prints:', p.stderr.strip())
    cmd = ('gbspike n1=2 n2=3 nsp=3 k1=1,1,1 k2=1,2,3 mag=0,123.456789,1000 pack=y > r3.rsf; '
           'gbspike n1=3 n2=3 n3=3 | gboffgather recs=r3.rsf out=g.rsf pack=y; strings g.rsf | grep ^d3=')
    q = subprocess.run(['bash', '-c', cmd], cwd=work, env=env, capture_output=True, text=True)
    print('offgather says:', q.stderr.strip(), '| header:', q.stdout.strip())
    bad = 'e+' in p.stderr or bool(hits)
    print('defect present' if bad else 'no exponent or %g output')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
