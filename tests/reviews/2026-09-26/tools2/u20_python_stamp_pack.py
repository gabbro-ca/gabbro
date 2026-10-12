# U20: gbcli_stamp (src/cli/gbcli.c:600-606) leaves pack= and binary= out of the history line because they place bytes and are not parameters of the computation; pickdisp's and raytomo's stamp() (python/gabbro/passive/pickdisp.py:98-108, raytomo.py) skip only input, output and out, so `pack:y` lands in the line and the same computation stamps different bytes by layout.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
U20: gbcli_stamp (src/cli/gbcli.c:600-606) leaves pack= and binary=
out of the history line because they place bytes and are not
parameters of the computation; pickdisp's and raytomo's stamp()
(python/gabbro/passive/pickdisp.py:98-108, raytomo.py) skip only
input, output and out, so `pack:y` lands in the line and the same
computation stamps different bytes by layout. exit 0 when the
python stamp matches the C rule, 1 otherwise.
  u20_python_stamp_pack.py --build <dir>
'''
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
    work  = tempfile.mkdtemp(prefix='u20-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    cmd = ('gbspike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 pack=y > recs.rsf; '
           'gbspike n1=2 n2=2 nsp=4 k1=1,2,1,2 k2=1,1,2,2 mag=1,1000,8,1000 pack=y > ref.rsf; '
           'gbspike n1=401 n2=2 n3=2 nsp=1 k1=301 k2=2 k3=1 d1=0.01 o1=-2 pack=y > c.rsf; '
           'gbpickdisp recs=recs.rsf ref=ref.rsf fmin=1 fmax=6 vmin=500 vmax=2000 df=1 c.rsf out=cv.rsf pack=y 2>/dev/null; '
           'head -1 cv.rsf; gbwindow n1=2 c.rsf out=w.rsf pack=y; head -1 w.rsf')
    p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env, capture_output=True, text=True)
    lines = p.stdout.strip().splitlines()
    for l in lines:
        print(l[:100])
    bad = any(l.startswith('# pickdisp') and 'pack:' in l for l in lines)
    print('defect present: the python stamp carries pack:' if bad else 'stamps agree')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
