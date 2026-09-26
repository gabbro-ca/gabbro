# shared by the per-finding repro scripts: the build directory, a scratch directory under work/, a runner with a timeout, and the verdict line.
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
shared by the per-finding repro scripts: the build directory, a
scratch directory under work/, a runner with a timeout, and the
verdict line. every script exits 0 when the behaviour is correct and
1 when the defect is present.
'''
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rsfw                                                   # noqa: E402,F401

TIMEOUT = 10


def parse(doc):
    ap = argparse.ArgumentParser(description=doc)
    ap.add_argument('--build', default=str(Path(__file__).resolve().parents[4] / 'build-make'))
    return ap.parse_args()


class Env:
    def __init__(self, build, name='repro'):
        self.build = Path(build).resolve()
        root       = Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26'
        root.mkdir(parents=True, exist_ok=True)
        self.work  = Path(tempfile.mkdtemp(prefix=name + '-', dir=str(root)))
        self.dp    = self.work / 'datapath'
        self.dp.mkdir()
        self.env   = dict(os.environ, GB_DATAPATH=str(self.dp))
        self.env.pop('OMP_NUM_THREADS', None)

    def gb(self, tool):
        return str(self.build / f'gb{tool}')

    def run(self, argv, stdin=b'', timeout=TIMEOUT, env=None):
        '''returns (rc, stdout, stderr); rc is 'H' on a timeout and
        negative when a signal killed the tool.'''
        try:
            p = subprocess.run(argv, input=stdin, capture_output=True,
                               timeout=timeout, env=env or self.env)
            return p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired:
            return 'H', b'', b''

    def path(self, name):
        return str(self.work / name)


def crashed(rc):
    return rc == 'H' or (isinstance(rc, int) and (rc < 0 or rc >= 128))


def first_line(b):
    lines = b.decode('utf-8', 'replace').strip().splitlines()
    return lines[0] if lines else ''


def verdict(defect, evidence):
    print(('DEFECT  ' if defect else 'ok      ') + evidence)
    return 1 if defect else 0
