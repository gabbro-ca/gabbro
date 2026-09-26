# !/usr/bin/env python3 U8: smooth's reflect() (main.c:37-44) folds an index back into the axis one overhang at a time, so a rect far wider than the axis costs O(rect / n) per lag per sample: rect1=1000000 on five samples does about 1e12 steps and never returns.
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
## U8: smooth's reflect() (main.c:37-44) folds an index back into the
## axis one overhang at a time, so a rect far wider than the axis costs
## O(rect / n) per lag per sample: rect1=1000000 on five samples does
## about 1e12 steps and never returns. exit 0 when it finishes or
## refuses within the timeout, 1 when it hangs.
##   u08_smooth_rect_hang.py --build <dir>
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
    work  = tempfile.mkdtemp(prefix='u08-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    p = subprocess.run(['bash', '-c', 'gbspike n1=5 | timeout 10 gbsmooth rect1=1000000 out=o.rsf pack=y; echo rc=${PIPESTATUS[1]}'],
                       cwd=work, env=env, capture_output=True, text=True)
    rc = int(p.stdout.strip().split('rc=')[-1])
    print(f'smooth rect1=1000000 on n1=5: {"timed out after 10 s" if rc == 124 else f"rc={rc}"}')
    print('defect present' if rc == 124 else 'finishes or refuses')
    return 1 if rc == 124 else 0


if __name__ == '__main__':
    sys.exit(main())
