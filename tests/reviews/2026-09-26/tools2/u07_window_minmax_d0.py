# U7: gbcli_axis_window (src/cli/gbcli.c:367,397) consults min<k>= and max<k>= only when the axis has d != 0, so on an axis with d=0 both are ignored and the whole axis is kept, exit 0; the description promises a window that selects nothing is refused.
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
U7: gbcli_axis_window (src/cli/gbcli.c:367,397) consults min<k>= and
max<k>= only when the axis has d != 0, so on an axis with d=0 both
are ignored and the whole axis is kept, exit 0; the description
promises a window that selects nothing is refused. exit 0 when
refused, 1 when the bound is ignored.
  u07_window_minmax_d0.py --build <dir>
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
    work  = tempfile.mkdtemp(prefix='u07-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    bad = False
    for bound in ('min1=5', 'max1=-1'):
        p = subprocess.run(['bash', '-c', f'gbspike n1=5 d1=0 | gbwindow {bound} | gbin; echo rc=${{PIPESTATUS[1]}}'],
                           cwd=work, env=env, capture_output=True, text=True)
        rc = int(p.stdout.strip().split('rc=')[-1])
        n1 = [t for t in p.stdout.split() if t.startswith('n1=')]
        print(f'window {bound} on an axis with d1=0: rc={rc}, output {n1[0] if n1 else "(none)"}')
        if rc == 0 and n1 and n1[0] == 'n1=5':
            bad = True
    print('defect present: the bound is silently ignored' if bad else 'refused or honoured')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
