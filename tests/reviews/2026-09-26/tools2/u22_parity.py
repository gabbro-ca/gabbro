# U22: sentences in tool.toml that the code does not keep.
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
U22: sentences in tool.toml that the code does not keep.
  stretch: "A spectrum-less inverse (no recorded keys) needs rule=,
    power=, and n1= said again": only n1= is required, rule and
    power silently take pow and 2 (main.c:261-278). the sentence
    was reworded to the code on 2026-09-26 (only n1= is needed;
    rule= and power= default to the forward's pow and 2), so the
    case now holds the description to that: an inverse with n1=
    alone must run.
  math: "x1..x9 the coordinates": a coordinate past the frame's
    last axis is silently 0 (main.c:325).
  threshold: "value=0 changes nothing under either mode and is
    refused": value=nan changes nothing and is accepted (main.c:92-102).
  scale: dscale= and rscale= "same as dscale" given together: dscale
    wins with no word (main.c:90).
  psd: "A d1 of zero or less is refused": d1=inf passes and the
    output frequency axis gets d1=0 (main.c:146,205).
exit 0 when every sentence holds, 1 otherwise.
  u22_parity.py --build <dir>
'''
import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')

CASES = [
    ('stretch inverse without rule= power=',
     'gbspike n1=4 d1=1 o1=1 | gbstretch | gbwindow | gbput stretch_n=4 | gbstretch inv=y n1=4 | gbin',
     lambda rc, out, err: rc != 0),
    ('math x5 on a 2-D frame',
     'gbspike n1=3 n2=2 | gbmath result="x5+7" | gbdisfil',
     lambda rc, out, err: rc == 0 and '7' in out),
    ('threshold value=nan',
     'gbspike n1=3 | gbthreshold value=nan | gbdisfil',
     lambda rc, out, err: rc == 0),
    ('scale dscale=2 rscale=3',
     'gbspike n1=1 | gbscale dscale=2 rscale=3 | gbdisfil',
     lambda rc, out, err: rc == 0),
    ('psd on d1=inf',
     'gbspike n1=8 | gbput d1=inf | gbpsd | gbin',
     lambda rc, out, err: rc == 0 and 'd1=0' in out),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    build = ap.parse_args().build
    work  = tempfile.mkdtemp(prefix='u22-')
    env   = dict(os.environ, PATH=f'{build}:{os.environ["PATH"]}', GB_DATAPATH=work)
    bad = []
    for name, cmd, silent in CASES:
        p = subprocess.run(['bash', '-c', cmd + '; echo rc=${PIPESTATUS[-2]}'], cwd=work, env=env,
                           capture_output=True, text=True)
        rc  = int(p.stdout.strip().split('rc=')[-1])
        out = p.stdout
        hit = silent(rc, out, p.stderr)
        line = out.strip().splitlines()[0][:50] if out.strip().splitlines() else p.stderr.strip()[:50]
        print(f'{name:<36} {"as documented" if not hit else "CONTRADICTS the description"}: rc={rc} {line}')
        if hit:
            bad.append(name)
    print(f'defect present: {len(bad)} sentences the code does not keep' if bad else 'descriptions hold')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
