# !/usr/bin/env python3 U9: a refusal after gb_open_write leaves the output behind.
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
## U9: a refusal after gb_open_write leaves the output behind. no tool
## and no library routine unlinks it (grep unlink src tools: only
## winselect's scratch file). three routes: (1) gb_copy_meta refusing a
## negative axis after the header file was created, a 0-byte header
## (mask, math, noise, pad, scale, spray, stack); (2) "the input ended
## early" after rows were written, a truncated packed output (math,
## pad, psd, spray, stack, transp, window); (3) a side output that
## cannot be created after the main output is complete (offgather
## foldout=, pickpanel qout=, winselect keepout=). exit 0 when nothing
## is left behind, 1 otherwise.
##   u09_partial_output_left.py --build <dir>
import argparse
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
SEP = b'\x0c\x0c\x04'


def hdr(n1, n2, binary):
    return (f'n1={n1}\nn2={n2}\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n').encode() + SEP + binary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u09-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    full  = struct.pack('<32f', *range(32))
    cases = [
        ('mask n1<0',            ['gbmask', 'min=0'],         hdr(-8, 4, full)),
        ('stack n1<0',           ['gbstack', 'axis=2'],       hdr(-8, 4, full)),
        ('pad trunc',            ['gbpad', 'end1=1'],         hdr(8, 4, full[:40])),
        ('window trunc',         ['gbwindow', 'f1=1', 'n1=2'], hdr(8, 4, full[:40])),
        ('pickpanel qout=""',    ['gbpickpanel', 'qout='],    hdr(8, 4, full)),
        ('winselect keepout=""', ['gbwinselect', 'keepout=', 'keep=50'], hdr(8, 4, full)),
    ]
    left = []
    for name, args, stdin in cases:
        out = os.path.join(work, 'o.rsf')
        if os.path.exists(out):
            os.unlink(out)
        p = subprocess.run(args + ['out=o.rsf', 'pack=y'], cwd=work, env=env, input=stdin, capture_output=True)
        size = os.path.getsize(out) if os.path.exists(out) else None
        print(f'{name:<22} rc={p.returncode} output left: {size if size is not None else "no"} bytes  {p.stderr.decode().strip()[:50]}')
        if p.returncode != 0 and size is not None:
            left.append(name)
    print('defect present: ' + ', '.join(left) if left else 'no output left behind a refusal')
    return 1 if left else 0


if __name__ == '__main__':
    sys.exit(main())
