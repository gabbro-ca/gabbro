# C3: ADR 0014 pins "the gates that police" a sibling with the core; the passive ci.yml runs two of the core's policy gates.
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
C3: ADR 0014 pins "the gates that police" a sibling with the core; the
passive ci.yml runs two of the core's policy gates. exit 1 while any
of the core gates named below is absent from the passive workflow.
'''
import argparse, os, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--passive', default=os.environ.get('GB_PASSIVE_ROOT', str(Path(__file__).resolve().parents[5] / 'gabbro-passive')))
a = ap.parse_args()
text  = open(os.path.join(a.passive, '.github/workflows/ci.yml')).read() + open(os.path.join(a.passive, 'Makefile')).read()
gates = ['check_provenance.py', 'check_no_m8r.py', 'check_third_party.py', 'stamp_headers.py',
         'check_hardcoded_name.py', 'check_docs.py', 'test_examples.py', 'codegen.py']
missing = [g for g in gates if g not in text]
print(f'passive ci and Makefile name {len(gates) - len(missing)} of {len(gates)} core gates; missing: {missing}')
sys.exit(1 if missing else 0)
