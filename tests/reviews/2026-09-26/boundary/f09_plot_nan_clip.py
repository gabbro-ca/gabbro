# F9: one NaN sample makes grey's clip quantile NaN, so the colour scale falls back to (0, 1) whatever the data's amplitude (plot/__init__.py _clip_value and the lo/hi test).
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
F9: one NaN sample makes grey's clip quantile NaN, so the colour scale
falls back to (0, 1) whatever the data's amplitude (plot/__init__.py
_clip_value and the lo/hi test). exit 1 while the scale is wrong.
'''
import argparse, os, sys
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser()
ap.add_argument('--root', default=str(Path(__file__).resolve().parents[4]))
a = ap.parse_args()
os.environ.setdefault('MPLBACKEND', 'Agg')
sys.path.insert(0, os.path.join(a.root, 'python'))
from gabbro.io.rsf import Axis
import gabbro.plot as gp
arr = (np.sin(np.arange(200)) * 1e-6).astype('f4').reshape(4, 50)
arr[1, 7] = np.nan
class Cube:
    axes  = (Axis(50, 0.004, 0.0, 'Time', 's'), Axis(4, 10.0, 0.0, 'Offset', 'm'))
    array = arr
ax  = gp.grey(Cube())
lo, hi = ax.images[0].get_clim()
print(f'data amplitude 1e-6 with one NaN: clim=({lo}, {hi})')
sys.exit(1 if hi >= 0.5 or lo == 0.0 else 0)
