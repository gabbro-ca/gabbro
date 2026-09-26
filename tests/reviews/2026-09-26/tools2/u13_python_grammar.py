# !/usr/bin/env python3 U13: the C front end of a python-backed tool validates both grammars (gbcli_parse, src/cli/gbcli.c:115-137) and then execs the original argv; pickdisp's and raytomo's parse_args (python/gabbro/passive/pickdisp.py:61-77, raytomo.py:59-75) know only key=value, so --fmin=1 and --fmin 1 become positional files: "one correlation volume; got 2".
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
## U13: the C front end of a python-backed tool validates both
## grammars (gbcli_parse, src/cli/gbcli.c:115-137) and then execs the
## original argv; pickdisp's and raytomo's parse_args
## (python/gabbro/passive/pickdisp.py:61-77, raytomo.py:59-75) know
## only key=value, so --fmin=1 and --fmin 1 become positional files:
## "one correlation volume; got 2". plot/cli.py handles them. exit 0
## when both grammars work, 1 otherwise.
##   u13_python_grammar.py --build <dir>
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
    work  = tempfile.mkdtemp(prefix='u13-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    setup = ('gbspike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 pack=y > recs.rsf; '
             'gbspike n1=2 n2=2 nsp=4 k1=1,2,1,2 k2=1,1,2,2 mag=1,1000,8,1000 pack=y > ref.rsf; '
             'gbspike n1=401 n2=2 n3=2 nsp=1 k1=301 k2=2 k3=1 d1=0.01 o1=-2 pack=y > c.rsf; '
             'gbspike n1=6 n2=1 nsp=2 k1=2,5 mag=1,1000 pack=y > pairs.rsf; '
             'gbspike n1=1 n2=1 mag=1000 d1=1 o1=1 pack=y > cur.rsf')
    subprocess.run(['bash', '-c', setup], cwd=work, env=env, capture_output=True)
    cases = [
        ('pickdisp --fmin=1', 'gbpickdisp recs=recs.rsf ref=ref.rsf --fmin=1 fmax=6 vmin=500 vmax=2000 df=1 c.rsf out=cv.rsf'),
        ('pickdisp --fmin 1', 'gbpickdisp recs=recs.rsf ref=ref.rsf --fmin 1 fmax=6 vmin=500 vmax=2000 df=1 c.rsf out=cv.rsf'),
        ('raytomo --nx 2',    'gbraytomo pairs=pairs.rsf --nx 2 ny=1 dx=500 dy=100 ox=0 oy=-50 minrays=1 cur.rsf out=map.rsf'),
        ('window --n1 2',     'gbwindow --n1 2 c.rsf out=w.rsf pack=y'),
    ]
    bad = []
    for name, cmd in cases:
        p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env, capture_output=True, text=True)
        print(f'{name:<20} rc={p.returncode} {p.stderr.strip().splitlines()[-1][:60] if p.stderr.strip() else "ok"}')
        if p.returncode != 0 and 'got' in p.stderr:
            bad.append(name)
    print('defect present: ' + ', '.join(bad) if bad else 'both grammars reach the python tools')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
