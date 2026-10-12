# C5: the c-core job pip-installs numpy, zarr, matplotlib and hypothesis into whatever python the self-hosted runner has (no venv, ci.yml:220, 243, 252, 286), so the installs persist across runs and the package's "works without zarr / matplotlib" path is never exercised in ci.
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
C5: the c-core job pip-installs numpy, zarr, matplotlib and hypothesis
into whatever python the self-hosted runner has (no venv, ci.yml:220,
243, 252, 286), so the installs persist across runs and the package's
"works without zarr / matplotlib" path is never exercised in ci.
exit 1 while a bare `pip install` appears outside a venv step.
'''
import argparse, os, re, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
ci = open(os.path.join(a.root, '.github/workflows/ci.yml')).read()
bare = [l.strip() for l in ci.splitlines() if re.search(r'python3 -m pip install', l)]
venv = bool(re.search(r'-m venv|virtualenv |/activate', ci))
print(f'{len(bare)} bare pip installs, venv mentioned: {venv}; e.g. {bare[:2]}')
sys.exit(1 if bare and not venv else 0)
