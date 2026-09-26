# F8: convert from=zarr on a zarr group, or on an array whose attribute keys hold a list, ends in a python traceback (convert.py main catches four exception types; rsf._fmt(list) raises TypeError).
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
F8: convert from=zarr on a zarr group, or on an array whose attribute
keys hold a list, ends in a python traceback (convert.py main catches
four exception types; rsf._fmt(list) raises TypeError). exit 1 while
either case prints a traceback.
'''
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument('--root',  default=str(Path(__file__).resolve().parents[4]))
ap.add_argument('--build', default=None)
a = ap.parse_args()
build = a.build or os.path.join(a.root, 'build-make')
sys.path.insert(0, os.path.join(a.root, 'python'))
import zarr
work = tempfile.mkdtemp(prefix='f08-')
env  = dict(os.environ, GB_DATAPATH=os.path.join(work, 'dp'))
zarr.create_group(os.path.join(work, 'grp.zarr'), overwrite=True)
z = zarr.create_array(store=os.path.join(work, 'lst.zarr'), shape=(3, 4), dtype='f4', overwrite=True); z[:] = 1.0
z.attrs['gabbro'] = {'store': 1, 'axes': [{'d': '0.5', 'o': '0'}], 'keys': {'tags': ['a', 'b']}, 'history': []}
bad = 0
for name in ('grp.zarr', 'lst.zarr'):
    p = subprocess.run([os.path.join(build, 'gbconvert'), 'from=zarr', 'to=rsf', 'pack=y',
                        os.path.join(work, name), os.path.join(work, name + '.rsf')],
                       capture_output=True, text=True, env=env, timeout=60)
    tb = 'Traceback' in p.stderr
    last = p.stderr.strip().splitlines()[-1][:90] if p.stderr.strip() else ''
    print(f'{name}: rc={p.returncode} traceback={tb} last line: {last}')
    bad += tb
sys.exit(1 if bad else 0)
