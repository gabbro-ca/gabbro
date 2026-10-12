# F19: gbcli_parse has no `--` terminator: a file whose name starts with two dashes cannot be named at all (`--x.rsf` is "no option named 'x.rsf'"), and `--` itself is opened as a file.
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
F19: gbcli_parse has no `--` terminator: a file whose name starts with
two dashes cannot be named at all (`--x.rsf` is "no option named
'x.rsf'"), and `--` itself is opened as a file. exit 1 while `--` does
not end option parsing.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
work  = tempfile.mkdtemp(prefix='f19-')
env   = {'PATH': '/usr/bin:/bin', 'GB_DATAPATH': os.path.join(work, 'dp')}
src   = os.path.join(work, '--odd.rsf')
subprocess.run([os.path.join(build, 'gbspike'), 'n1=4', 'pack=y', 'out=' + src], check=True, env=env, timeout=10, capture_output=True)
os.chdir(work)
p = subprocess.run([os.path.join(build, 'gbin'), '--', '--odd.rsf'], capture_output=True, text=True, env=env, timeout=10)
print(f'gbin -- --odd.rsf: rc={p.returncode} stderr={p.stderr.strip()[:70]!r}')
sys.exit(0 if p.returncode == 0 else 1)
